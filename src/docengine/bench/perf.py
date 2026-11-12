"""성능·서버 지표(TH-51~58) 측정: 표본 문서로 패키지를 만들고 변환 서버와 기본 뷰어 화면을 띄워 perf.json을 낸다.

thresholds 항목은 docengine.bench.report의 기준값 항목과 같은 모양(status·value·threshold·measured_as·note)이다.
"""

from __future__ import annotations

import collections
import datetime
import functools
import gzip
import http.server
import json
import os
import platform
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

from docengine.bench.corpus import REPO_ROOT, CorpusDocument, load_manifest
from docengine.engines import EngineOptions, run
from docengine.errors import ParseError
from docengine.link import find_text
from docengine.model import TEXT_BLOCK_KINDS, Clip, GlyphRun, Image, iter_all_elements, iter_draw_items, to_json
from docengine.package import build_package, search_package

PERF_FORMAT = "docengine.bench.perf/1"
MACHINE_NOTE = "기준 장비가 아닌 개발 기계에서 잰 값이다."
PERF_THRESHOLDS = ("TH-51", "TH-52", "TH-53", "TH-54", "TH-55", "TH-56", "TH-57", "TH-58")
VIEWER_APP = REPO_ROOT / "viewer" / "dist" / "app"
#: TH-51 「≤ 1.0초」.
TH51_MAX_SECONDS = 1.0
#: TH-52 자체 조판·PDF·이미지 형식 기준: 10쪽 이하 첫 쪽 / 문서 전체 / 상한 / 500쪽 이상 첫 쪽(초).
TH52_LIMITS = (3.0, 30.0, 300.0, 5.0)
TH52_SMALL_PAGES = 10
TH52_LARGE_PAGES = 500
#: TH-53 「≤ 0.3초 / ≤ 300ms」.
TH53_LIMITS = (0.3, 0.3)
#: TH-54 형식 묶음별 건/시간 기준. office는 OFFICE_FORMATS를 합친 값이다.
TH54_TARGETS = {"hwp5": 360.0, "pdf": 120.0, "office": 120.0}
OFFICE_FORMATS = frozenset({"docx", "xlsx", "pptx", "doc", "xls", "ppt"})
#: TH-55 「≤ 0.1%」.
TH55_MAX_ERROR_RATE = 0.001
#: TH-55 동시 작업 수 식의 상수: 메모리에서 뺄 4GiB와 문서 하나의 RSS 상한(TH-61 「≤ 2GiB」).
RESERVED_MEMORY = 4 * 1024**3
DOCUMENT_RSS_MAX = 2 * 1024**3
#: TH-56 「≤ 100KB/쪽」. 저장소의 다른 크기 시험(TH-18)처럼 1KB를 1024바이트로 본다.
TH56_MAX_KB = 100.0
#: TH-57 「≥ 80%」.
TH57_MIN_RETENTION = 0.8
#: TH-58 「≥ 99%」와 문서마다 고르는 알려진 단어 수.
TH58_MIN_RECALL = 0.99
TH58_WORDS = 50
#: 문서 자체 문제로 나는 오류. TH-55 오류율에서 뺀다.
DOCUMENT_ERRORS = frozenset({"UNSUPPORTED_FORMAT", "ENCRYPTED", "CORRUPT", "LIMIT_EXCEEDED", "TOO_LARGE"})
#: 변환 서버 상한(300초)보다 조금 길게 잡은 HTTP 대기 시간.
HTTP_TIMEOUT_SECONDS = 330.0
SERVER_START_SECONDS = 60.0
VIEWER_WAIT_MS = 60_000
VIEWPORT = {"width": 1280, "height": 800}
_WORD = re.compile(r"\w{2,}")
_SERVE = (
    "import sys, uvicorn\n"
    "from docengine.server import ServerConfig, create_app\n"
    "config = ServerConfig(max_active=int(sys.argv[2]), max_waiting=int(sys.argv[3]))\n"
    "uvicorn.run(create_app(config), host='127.0.0.1', port=int(sys.argv[1]), log_level='warning')\n"
)
# 쪽 그림(img.art)이 load된 뒤 다음 화면 갱신 시각을 쪽 번호별로 남긴다(기준은 그 문서의 탐색 시작).
_SHOWN_SCRIPT = """
window.__deShown = {};
new MutationObserver((records) => {
  for (const record of records) for (const node of record.addedNodes) {
    if (!(node instanceof HTMLImageElement) || !node.classList.contains("art")) continue;
    const page = Number(node.closest(".page")?.dataset.page);
    const mark = () => requestAnimationFrame(() => { if (!(page in window.__deShown)) window.__deShown[page] = performance.now(); });
    if (node.complete && node.naturalWidth > 0) mark(); else node.addEventListener("load", mark, { once: true });
  }
}).observe(document, { childList: true, subtree: true });
"""
# 쪽 번호 칸에 쪽을 넣어 이동하고, 그 쪽 그림이 보인 뒤 한 화면 갱신까지 걸린 시간(ms)을 돌려준다.
_MOVE_SCRIPT = """
async (target) => {
  const start = performance.now();
  const input = document.getElementById("page");
  input.value = String(target);
  input.dispatchEvent(new Event("change"));
  while (!(target in window.__deShown)) await new Promise((resolve) => requestAnimationFrame(resolve));
  await new Promise((resolve) => requestAnimationFrame(resolve));
  return performance.now() - start;
}
"""


@dataclass(frozen=True)
class PerfOptions:
    samples: int = 30
    repeats: int = 5
    load_seconds: float = 1800.0
    #: 0이면 TH-55 식으로 이 기계의 값을 정한다.
    concurrency: int = 0
    scale_seconds: float = 120.0
    #: TH-57에서 서버 프로세스 하나가 동시에 처리하는 문서 수(클라이언트 수도 같다).
    scale_jobs: int = 1
    seed: int = 0
    #: 이번 실행에서 측정할 지표. 나머지는 unmeasured로 둔다.
    only: frozenset[str] = frozenset(PERF_THRESHOLDS)


def parse_only(text: str) -> frozenset[str]:
    """`TH-57,TH-55` 같은 쉼표 목록을 지표 id 집합으로 바꾼다. 모르는 id가 있으면 ValueError."""
    chosen = frozenset(part.strip().upper() for part in text.split(",") if part.strip())
    unknown = sorted(chosen - set(PERF_THRESHOLDS))
    if not chosen or unknown:
        raise ValueError(f"측정할 지표는 {', '.join(PERF_THRESHOLDS)} 중에서 고른다(받은 값: {text!r})")
    return chosen


@dataclass
class Prepared:
    """표본 문서 하나를 프로세스 안에서 변환·패키지한 결과. 문서 글은 담지 않는다."""

    document: CorpusDocument
    index: int
    format: str = "unknown"
    pages: int = 0
    seconds: float = 0.0
    error: str | None = None
    package_dir: Path | None = None
    canonical_path: Path | None = None
    glyph_only_pages: list[int] = field(default_factory=list)
    no_image_pages: list[int] = field(default_factory=list)
    words: tuple[int, int] = (0, 0)


def machine_info() -> dict[str, Any]:
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    cpu = platform.processor() or platform.machine()
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        found = re.search(r"^model name\s*:\s*(.+)$", cpuinfo.read_text(encoding="utf-8"), re.MULTILINE)
        if found:
            cpu = found.group(1).strip()
    return {"logical_cores": os.cpu_count(), "memory_bytes": memory, "cpu": cpu, "platform": platform.platform()}


def auto_concurrency(cores: int, memory_bytes: int) -> int:
    """TH-55의 min(논리 코어 수 × 2, (메모리 − 4GiB) ÷ 2GiB). 1보다 작으면 1."""
    return max(1, min(cores * 2, (memory_bytes - RESERVED_MEMORY) // DOCUMENT_RSS_MAX))


def p95(values: Sequence[float]) -> float | None:
    """가장 가까운 순위 방식의 95번째 백분위수."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, -(-95 * len(ordered) // 100))
    return ordered[rank - 1]


class TarProgress:
    """받은 바이트를 차례로 넣으면 끝까지 받은 tar 항목 이름을 돌려준다(USTAR, 긴 이름 접두어 없음)."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._offset = 0
        self.finished = False

    def feed(self, chunk: bytes) -> list[str]:
        self._buffer += chunk
        completed: list[str] = []
        while not self.finished and len(self._buffer) >= self._offset + 512:
            header = bytes(self._buffer[self._offset : self._offset + 512])
            if header == bytes(512):
                self.finished = True
                break
            name = header[:100].split(b"\0", 1)[0].decode("utf-8")
            size = int(header[124:136].split(b"\0", 1)[0].strip() or b"0", 8)
            end = self._offset + 512 + -(-size // 512) * 512
            if len(self._buffer) < end:
                break
            completed.append(name)
            self._offset = end
        return completed


def select_documents(manifest: Path, root: Path, samples: int, seed: int) -> list[CorpusDocument]:
    documents = load_manifest(manifest, root)
    if samples <= 0 or samples >= len(documents):
        return documents
    return random.Random(seed).sample(documents, samples)


def _page_kinds(canonical: Any) -> tuple[list[int], list[int]]:
    """(그림·선·면 없이 글자만 그린 쪽, 그림만 없는 쪽) 번호 목록."""
    glyph_only, no_image = [], []
    for page in canonical.pages or ():
        items = [item for item in iter_draw_items(page.items) if not isinstance(item, Clip)]
        glyphs = any(isinstance(item, GlyphRun) for item in items)
        if glyphs and all(isinstance(item, GlyphRun) for item in items):
            glyph_only.append(page.page)
        if glyphs and not any(isinstance(item, Image) for item in items):
            no_image.append(page.page)
    return glyph_only, no_image


def _known_words(canonical: Any, rng: random.Random) -> list[str]:
    """문서 모델의 읽는 차례(본문·각주)에서 find_text로 찾히는 두 글자 이상 단어를 최대 TH58_WORDS개 고른다."""
    candidates = sorted(
        {
            word
            for element in iter_all_elements(canonical.document)
            if element.kind in TEXT_BLOCK_KINDS and element.text
            for word in _WORD.findall(element.text)
        }
    )
    rng.shuffle(candidates)
    known: list[str] = []
    for word in candidates:
        if len(known) >= TH58_WORDS:
            break
        if find_text(canonical, word):
            known.append(word)
    return known


def prepare(document: CorpusDocument, index: int, workdir: Path, seed: int) -> Prepared:
    """정본 변환과 패키지 생성 시간(TH-54)을 측정하고, 패키지(TH-51·53)와 정본(TH-53)을 workdir에 쓴다."""
    prepared = Prepared(document, index)
    data = document.path.read_bytes()
    started = time.perf_counter()
    try:
        stream = run(data, document.path.name, EngineOptions(password=document.password))
        canonical = stream.result()
        images = dict(stream.images)
        files = build_package(canonical, images)
    except ParseError as error:
        prepared.error = error.code.value
        return prepared
    prepared.seconds = time.perf_counter() - started
    prepared.format = canonical.metadata.format.value if canonical.metadata.format else "unknown"
    prepared.pages = len(canonical.pages or ())
    prepared.package_dir = workdir / "pkg" / str(index)
    for name, content in files:
        target = prepared.package_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    prepared.canonical_path = workdir / "canonical" / f"{index}.json"
    prepared.canonical_path.parent.mkdir(parents=True, exist_ok=True)
    prepared.canonical_path.write_text(to_json(canonical), encoding="utf-8")
    prepared.glyph_only_pages, prepared.no_image_pages = _page_kinds(canonical)
    known = _known_words(canonical, random.Random(f"{seed}:{document.doc_id}"))
    contents = dict(files)
    prepared.words = (sum(bool(search_package(contents, word)) for word in known), len(known))
    return prepared


def page_package_bytes(package_dir: Path, page: int) -> int:
    """쪽 파일과 글 층을 파일마다 gzip으로 압축한 크기의 합(HTTP 압축 전송과 같은 단위)."""
    number = f"{page:04d}"
    return sum(
        len(gzip.compress((package_dir / name).read_bytes(), mtime=0))
        for name in (f"pages/{number}.svg", f"text/{number}.json")
    )


# --- 변환 서버 ---


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def _machine_load() -> str:
    """서버 시작 실패가 기계 전체의 부하 탓인지 가릴 수 있게 load average와 남은 메모리를 적는다."""
    parts = []
    loadavg = Path("/proc/loadavg")
    if loadavg.is_file():
        parts.append(f"load average {' '.join(loadavg.read_text(encoding='utf-8').split()[:3])}")
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        found = re.search(r"^MemAvailable:\s*(\d+) kB", meminfo.read_text(encoding="utf-8"), re.MULTILINE)
        if found:
            parts.append(f"MemAvailable {int(found.group(1)) // 1024}MB")
    return ", ".join(parts) or "기계 부하를 읽지 못했다"


class ServerProcess:
    """uvicorn으로 띄운 변환 서버 프로세스 하나. 동시 처리 수와 대기열 상한을 정해 띄운다."""

    def __init__(self, max_active: int, max_waiting: int, log_dir: Path) -> None:
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self._log = log_dir / f"server-{self.port}.log"
        self._args = [sys.executable, "-c", _SERVE, str(self.port), str(max_active), str(max_waiting)]
        self._process: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> Self:
        with self._log.open("wb") as log:
            self._process = subprocess.Popen(self._args, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + SERVER_START_SECONDS
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(
                    f"변환 서버가 시작하지 못하고 끝났다: {self._log.read_text(errors='replace')[-2000:]}"
                )
            try:
                with urllib.request.urlopen(f"{self.base}/v1/health", timeout=2) as response:
                    if response.status == 200:
                        return self
            except OSError:
                time.sleep(0.1)
        state = _machine_load()
        self.__exit__(None, None, None)
        raise RuntimeError(
            f"변환 서버 프로세스가 살아 있었지만 {SERVER_START_SECONDS}초 안에 응답하지 않았다({state}). 기록: {self._log}"
        )

    def __exit__(self, *_: object) -> None:
        if self._process is None:
            return
        self._process.terminate()
        try:
            self._process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=10)


def _multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes]]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    body = bytearray()
    for name, value in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    for name, (filename, content) in files.items():
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        body += content + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return bytes(body), f"multipart/form-data; boundary={boundary}"


@dataclass(frozen=True)
class Exchange:
    """HTTP 요청 하나의 결과. error는 서버 오류 코드나 연결 실패(CONNECTION)다."""

    seconds: float
    first_page_seconds: float | None = None
    error: str | None = None


def _post(base: str, path: str, fields: dict[str, str], files: dict[str, tuple[str, bytes]]) -> Exchange:
    body, content_type = _multipart(fields, files)
    request = urllib.request.Request(f"{base}{path}", data=body, headers={"Content-Type": content_type})
    started = time.perf_counter()
    first_page = None
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            progress = TarProgress() if response.headers.get_content_type() == "application/x-tar" else None
            while chunk := response.read(65536):
                if progress is None or first_page is not None:
                    continue
                if {"pages/0001.svg", "pages/0001.png"} & set(progress.feed(chunk)):
                    first_page = time.perf_counter() - started
    except urllib.error.HTTPError as error:
        detail = error.read()
        try:
            code = str(json.loads(detail)["error"])
        except (ValueError, KeyError):
            code = f"HTTP_{error.code}"
        return Exchange(time.perf_counter() - started, None, code)
    except OSError as error:
        return Exchange(time.perf_counter() - started, None, f"CONNECTION:{type(error).__name__}")
    return Exchange(time.perf_counter() - started, first_page)


def convert_request(base: str, document: CorpusDocument) -> Exchange:
    fields = {"outputs": "package"}
    if document.password:
        fields["password"] = document.password
    # 파일 이름은 형식 판별의 확장자로만 쓰이므로, 한글 이름 대신 확장자만 남겨 multipart 머리를 ASCII로 둔다.
    return _post(base, "/v1/convert", fields, {"file": (f"document{document.path.suffix}", document.path.read_bytes())})


def render_request(base: str, canonical: bytes, page: int) -> Exchange:
    return _post(base, "/v1/render", {"page": str(page), "format": "svg"}, {"canonical": ("canonical.json", canonical)})


# --- 기본 뷰어 화면 ---


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return


@dataclass
class ViewerTimes:
    first_shown: list[float] = field(default_factory=list)
    moves: list[float] = field(default_factory=list)
    unchecked: dict[str, str] = field(default_factory=dict)


def chromium_path() -> Path:
    from docengine.bench.browser import DEFAULT_CHROMIUM

    return Path(os.environ.get("DOCENGINE_CHROMIUM", DEFAULT_CHROMIUM))


def measure_viewer(prepared: Sequence[Prepared], workdir: Path, repeats: int, seed: int) -> ViewerTimes:
    """기본 뷰어 화면을 headless chromium으로 열어 첫 쪽 표시(TH-51)와 쪽 이동(TH-53 앞쪽)을 측정한다."""
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    shutil.copytree(VIEWER_APP, workdir / "app", dirs_exist_ok=True)
    handler = functools.partial(_QuietHandler, directory=str(workdir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_address[1]}"
    times = ViewerTimes()
    rng = random.Random(seed)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=str(chromium_path()))
            try:
                for item in prepared:
                    url = f"{origin}/app/index.html?package=/pkg/{item.index}/"
                    try:
                        _measure_document(browser, url, item.pages, repeats, rng, times)
                    except PlaywrightError as error:
                        # 문서 하나가 화면에 뜨지 않으면 그 문서를 검사불가로 세고 나머지 문서를 계속 측정한다.
                        times.unchecked[item.document.doc_id] = str(error).splitlines()[0]
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return times


def _measure_document(browser: Any, url: str, pages: int, repeats: int, rng: random.Random, times: ViewerTimes) -> None:
    for attempt in range(max(1, repeats)):
        # 새 context마다 HTTP 캐시가 비어 있어 매번 처음 여는 상황이 된다.
        context = browser.new_context(viewport=VIEWPORT)
        try:
            page = context.new_page()
            page.add_init_script(_SHOWN_SCRIPT)
            page.goto(url)
            page.wait_for_function("() => 1 in window.__deShown", timeout=VIEWER_WAIT_MS, polling="raf")
            times.first_shown.append(float(page.evaluate("window.__deShown[1]")) / 1000)
            if attempt == 0 and pages > 1:
                page.wait_for_selector("body[data-ready=true]", timeout=VIEWER_WAIT_MS)
                current = 1
                for _ in range(repeats):
                    target = rng.choice([number for number in range(1, pages + 1) if number != current])
                    times.moves.append(float(page.evaluate(_MOVE_SCRIPT, target)) / 1000)
                    current = target
        finally:
            context.close()


# --- 부하 ---


@dataclass
class LoadResult:
    requests: int = 0
    successes: int = 0
    errors: collections.Counter[str] = field(default_factory=collections.Counter)
    document_errors: collections.Counter[str] = field(default_factory=collections.Counter)
    elapsed: float = 0.0


def drive_load(bases: Sequence[str], clients: int, seconds: float, documents: Sequence[CorpusDocument]) -> LoadResult:
    """클라이언트마다 문서를 차례로 보내며 seconds 동안 변환을 요청한다. 클라이언트 i는 bases[i % 서버 수]로 보낸다."""
    result = LoadResult()
    lock = threading.Lock()
    started = time.monotonic()
    deadline = started + seconds
    finished_at = [started]

    def client(number: int) -> None:
        base = bases[number % len(bases)]
        position = number
        while time.monotonic() < deadline:
            exchange = convert_request(base, documents[position % len(documents)])
            position += 1
            with lock:
                result.requests += 1
                finished_at[0] = max(finished_at[0], time.monotonic())
                if exchange.error is None:
                    result.successes += 1
                elif exchange.error in DOCUMENT_ERRORS:
                    result.document_errors[exchange.error] += 1
                else:
                    result.errors[exchange.error] += 1

    with ThreadPoolExecutor(max_workers=clients) as pool:
        for future in [pool.submit(client, number) for number in range(clients)]:
            future.result()
    result.elapsed = finished_at[0] - started
    return result


# --- 기준값 항목 ---

MEASURED = {
    "TH-51": "기본 뷰어 화면(viewer/dist/app)을 headless chromium으로 열어 첫 쪽 그림이 load된 뒤 첫 화면 갱신까지 걸린 시간 p95",
    "TH-52": "변환 서버(동시 처리 1)에 한 건씩 /v1/convert(package)를 보내 tar 응답에서 pages/0001이 다 도착한 시간과 응답 끝 시간",
    "TH-53": "뷰어 쪽 번호 칸으로 무작위 쪽에 이동해 그 쪽 그림이 보인 뒤 한 화면 갱신까지의 시간 p95 / 정본을 /v1/render(svg)로 보내 한 쪽을 받기까지의 시간 p95",
    "TH-54": "문서마다 정본 변환(엔진 별도 프로세스)과 뷰 패키지 생성을 한 번에 하나씩 차례로 한 시간으로 낸 형식별 건/시간",
    "TH-55": "동시 처리 수를 정한 변환 서버 하나에 같은 수의 클라이언트가 부하 시간 동안 /v1/convert를 보낸 오류율(문서 자체 오류 제외)",
    "TH-56": "그림·선·면 없이 글자만 그린 쪽의 쪽 SVG와 글 층 JSON을 파일마다 gzip으로 압축한 크기의 평균(KB=1024바이트)",
    "TH-57": "한 기계에서 변환 서버 프로세스 1개와 3개에 같은 수의 클라이언트를 붙여 측정한 성공 건/초의 대당 값 비율",
    "TH-58": "문서마다 문서 모델 본문·각주에서 find_text로 찾히는 단어 최대 50개를 패키지 search.json 검색으로 찾은 비율",
}


def _base(item: dict[str, Any]) -> dict[str, Any]:
    return {key: item.get(key) for key in ("metric", "applies_to", "target")}


def _unmeasured(item: dict[str, Any], reason: str) -> dict[str, Any]:
    return _base(item) | {"status": "unmeasured", "reason": reason}


def _judged(item: dict[str, Any], passed: bool, value: Any, threshold: Any, note: str, **extra: Any) -> dict[str, Any]:
    return _base(item) | {"status": "pass" if passed else "fail", "value": value, "threshold": threshold,
                          "measured_as": MEASURED[item["id"]], "note": note} | extra  # fmt: skip


def _unchecked_note(unchecked: dict[str, str]) -> str:
    return f" 화면에 뜨지 않아 검사불가로 뺀 문서 {len(unchecked)}건." if unchecked else ""


def th51_entry(item: dict[str, Any], viewer: ViewerTimes | None, reason: str) -> dict[str, Any]:
    if viewer is None or not viewer.first_shown:
        return _unmeasured(item, reason or "첫 쪽 표시를 측정한 문서가 없다.")
    value = p95(viewer.first_shown)
    assert value is not None
    note = (
        "뷰어 성능 표본이 따로 정해져 있지 않아 이번 표본 문서를 썼다. 실제 브라우저 대신 headless chromium에서 측정했고,"
        " 패키지는 같은 기계의 로컬 HTTP 서버에서 받았다(네트워크 지연 없음)." + _unchecked_note(viewer.unchecked)
    )
    return _judged(item, value <= TH51_MAX_SECONDS, value, TH51_MAX_SECONDS, note, samples=len(viewer.first_shown))


def th52_entry(item: dict[str, Any], exchanges: Sequence[tuple[Prepared, Exchange]]) -> dict[str, Any]:
    done = [(prepared, exchange) for prepared, exchange in exchanges if exchange.error is None]
    if not done:
        return _unmeasured(item, "변환 서버에서 끝까지 변환한 문서가 없다.")
    small = [e.first_page_seconds for p, e in done if p.pages <= TH52_SMALL_PAGES and e.first_page_seconds is not None]
    large = [e.first_page_seconds for p, e in done if p.pages >= TH52_LARGE_PAGES and e.first_page_seconds is not None]
    totals = [exchange.seconds for _, exchange in done]
    timeouts = sum(exchange.error == "TIMEOUT" for _, exchange in exchanges)
    first_p95, total_p95, large_p95 = p95(small), p95(totals), p95(large)
    limits = TH52_LIMITS
    passed = total_p95 is not None and total_p95 <= limits[1] and max(totals) < limits[2] and timeouts == 0
    passed = passed and (first_p95 is None or first_p95 <= limits[0]) and (large_p95 is None or large_p95 <= limits[3])
    missing = []
    if first_p95 is None:
        missing.append(f"{TH52_SMALL_PAGES}쪽 이하 문서의 첫 쪽")
    if large_p95 is None:
        missing.append(f"{TH52_LARGE_PAGES}쪽 이상 문서의 첫 쪽")
    note = "조판 백엔드가 없어 모든 문서에 자체 조판 기준을 적용했다."
    if missing:
        note += f" 표본에 해당 문서가 없어 측정하지 못한 부분: {', '.join(missing)}."
    failed = len(exchanges) - len(done)
    if failed:
        note += f" 변환에 실패한 문서 {failed}건은 시간에 넣지 않았다."
    return _judged(item, passed, first_p95, list(limits), note, first_page_p95=first_p95, total_p95=total_p95,
                   max_seconds=max(totals), large_first_page_p95=large_p95, timeouts=timeouts,
                   samples=[len(small), len(totals), len(large)])  # fmt: skip


def th53_entry(
    item: dict[str, Any], viewer: ViewerTimes | None, renders: Sequence[Exchange], reason: str
) -> dict[str, Any]:
    move_p95 = p95(viewer.moves) if viewer else None
    rendered = [exchange.seconds for exchange in renders if exchange.error is None]
    render_p95 = p95(rendered)
    if move_p95 is None and render_p95 is None:
        return _unmeasured(item, reason or "쪽 이동과 쪽 보기 생성을 측정한 표본이 없다.")
    passed = all(value is not None and value <= limit for value, limit in zip((move_p95, render_p95), TH53_LIMITS))
    note = (
        "쪽 이동은 headless chromium에서 측정했고, 이미 앞뒤 쪽 미리 받기로 받아 둔 쪽으로 가면 화면 이동 시간만 든다."
        " 쪽 보기 생성은 같은 기계의 변환 서버에 정본 JSON을 올리는 시간과 정본 읽기 시간을 포함한다. value는 쪽 이동 p95다."
    )
    if move_p95 is None:
        note += " 표본이 모두 한 쪽짜리라 쪽 이동을 측정하지 못했다."
    failed = len(renders) - len(rendered)
    if failed:
        note += f" 쪽 보기 요청 {failed}건이 실패했다."
    if viewer:
        note += _unchecked_note(viewer.unchecked)
    return _judged(item, passed, move_p95, list(TH53_LIMITS), note, move_p95=move_p95, render_p95=render_p95,
                   samples=[len(viewer.moves) if viewer else 0, len(rendered)])  # fmt: skip


def _format_group(fmt: str) -> str:
    return "office" if fmt in OFFICE_FORMATS else fmt


def th54_entry(item: dict[str, Any], prepared: Sequence[Prepared]) -> dict[str, Any]:
    seconds: collections.defaultdict[str, float] = collections.defaultdict(float)
    counts: collections.Counter[str] = collections.Counter()
    for entry in prepared:
        if entry.error is None:
            seconds[_format_group(entry.format)] += entry.seconds
            counts[_format_group(entry.format)] += 1
    rates = {group: counts[group] / seconds[group] * 3600 for group in counts if seconds[group] > 0}
    judged = {group: rate for group, rate in rates.items() if group in TH54_TARGETS}
    if not judged:
        return _unmeasured(item, "기준이 있는 형식(hwp5·pdf·오피스)의 문서를 변환하지 못했다.")
    absent = [group for group in TH54_TARGETS if group not in judged]
    note = (
        "이해 출력(markdown·청크)이 아직 없어 정본 변환과 뷰 패키지 생성 시간만 측정했다."
        " 문서를 한 번에 하나씩 처리했으므로 코어 하나를 쓴 처리량으로 본다(엔진은 문서마다 새 프로세스로 뜬다)."
    )
    if absent:
        note += f" 표본에 없어 측정하지 못한 형식: {', '.join(absent)}."
    passed = all(rate >= TH54_TARGETS[group] for group, rate in judged.items())
    return _judged(item, passed, rates, {group: TH54_TARGETS[group] for group in judged}, note,
                   documents=dict(counts))  # fmt: skip


def th55_entry(
    item: dict[str, Any], load: LoadResult | None, concurrency: int, options: PerfOptions, distinct: int
) -> dict[str, Any]:
    if load is None or load.requests - sum(load.document_errors.values()) == 0:
        return _unmeasured(item, "부하를 줄 문서가 없거나 끝난 요청이 없다.")
    counted = load.requests - sum(load.document_errors.values())
    rate = sum(load.errors.values()) / counted
    note = f"동시 작업 수 {concurrency}, 부하 시간 {options.load_seconds:g}초."
    if options.load_seconds < 1800:
        note += " 기준의 30분보다 짧게 줄여 측정했다."
    if concurrency > distinct:
        note += (
            f" 표본 문서({distinct}건)가 동시 작업 수보다 적어, 같은 문서가 동시에 들어오면 서버가 한 번만 변환하고"
            " 결과를 나눠 준다(REQ-SRV-025). 그만큼 실제 부하가 낮다."
        )
    return _judged(item, rate <= TH55_MAX_ERROR_RATE, rate, TH55_MAX_ERROR_RATE, note, requests=load.requests,
                   errors=dict(load.errors), document_errors=dict(load.document_errors), concurrency=concurrency,
                   hit_total=[sum(load.errors.values()), counted])  # fmt: skip


def th56_entry(item: dict[str, Any], prepared: Sequence[Prepared]) -> dict[str, Any]:
    glyph_only = [page_package_bytes(p.package_dir, n) for p in prepared if p.package_dir for n in p.glyph_only_pages]
    no_image = [page_package_bytes(p.package_dir, n) for p in prepared if p.package_dir for n in p.no_image_pages]
    if not glyph_only:
        return _unmeasured(item, "표본에 그림·선·면 없이 글자만 그린 쪽이 없다.")
    value = sum(glyph_only) / len(glyph_only) / 1024
    note = "그림이 들어 있는 쪽은 뺐다. 참고로 선·면은 있고 그림만 없는 쪽의 평균은 no_image_kb에 있다."
    no_image_kb = sum(no_image) / len(no_image) / 1024 if no_image else None
    return _judged(item, value <= TH56_MAX_KB, value, TH56_MAX_KB, note, pages=len(glyph_only),
                   no_image_kb=no_image_kb, no_image_pages=len(no_image))  # fmt: skip


def th57_entry(item: dict[str, Any], single: LoadResult | None, triple: LoadResult | None, jobs: int) -> dict[str, Any]:
    if single is None or triple is None or single.successes == 0 or single.elapsed <= 0 or triple.elapsed <= 0:
        return _unmeasured(item, "서버 1개 부하에서 끝난 변환이 없다.")
    one = single.successes / single.elapsed
    each = triple.successes / triple.elapsed / 3
    value = each / one
    note = (
        f"서버 3대 대신 한 기계에서 서버 프로세스 3개를 띄워 측정했다(프로세스마다 동시 처리 {jobs}, 클라이언트 {jobs}개)."
        " 세 프로세스가 같은 기계의 CPU·메모리를 나눠 쓰므로 실제 3대보다 낮게 나올 수 있다."
    )
    return _judged(item, value >= TH57_MIN_RETENTION, value, TH57_MIN_RETENTION, note, single_per_second=one,
                   triple_per_server_per_second=each,
                   errors=[sum(single.errors.values()), sum(triple.errors.values())])  # fmt: skip


def th58_entry(item: dict[str, Any], prepared: Sequence[Prepared]) -> dict[str, Any]:
    found = sum(p.words[0] for p in prepared)
    known = sum(p.words[1] for p in prepared)
    if known == 0:
        return _unmeasured(item, "알려진 단어를 고를 문서가 없다.")
    value = found / known
    note = (
        "원문 글 대신 문서 모델(정본)의 본문·각주 글을 원문으로 보고, 거기서 find_text로 찾히는 단어를 문서마다"
        f" 최대 {TH58_WORDS}개 골랐다."
    )
    return _judged(item, value >= TH58_MIN_RECALL, value, TH58_MIN_RECALL, note, hit_total=[found, known])


# --- 실행 ---


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _timed(label: str, step: Callable[[], Any]) -> Any:
    started = time.monotonic()
    _log(f"[perf] {label} 시작")
    value = step()
    _log(f"[perf] {label} 끝 ({time.monotonic() - started:.1f}초)")
    return value


@dataclass
class _Measurements:
    prepared: list[Prepared]
    conversions: list[tuple[Prepared, Exchange]] = field(default_factory=list)
    renders: list[Exchange] = field(default_factory=list)
    viewer: ViewerTimes | None = None
    viewer_reason: str = ""
    load: LoadResult | None = None
    single: LoadResult | None = None
    triple: LoadResult | None = None


def _measure_server(measured: _Measurements, ok: list[Prepared], workdir: Path, options: PerfOptions) -> None:
    rng = random.Random(options.seed)
    with ServerProcess(1, 1, workdir) as server:
        for entry in measured.prepared:
            measured.conversions.append((entry, convert_request(server.base, entry.document)))
        for entry in ok:
            assert entry.canonical_path is not None
            canonical = entry.canonical_path.read_bytes()
            for _ in range(options.repeats):
                measured.renders.append(render_request(server.base, canonical, rng.randint(1, entry.pages)))


def _measure_viewer_or_reason(measured: _Measurements, ok: list[Prepared], workdir: Path, options: PerfOptions) -> None:
    if not (VIEWER_APP / "index.html").is_file():
        measured.viewer_reason = (
            f"기본 뷰어 화면 빌드 산출물 {VIEWER_APP}이 없다. viewer에서 npm run build를 먼저 한다."
        )
    elif not chromium_path().is_file():
        measured.viewer_reason = f"chromium 실행 파일 {chromium_path()}이 없다. DOCENGINE_CHROMIUM으로 위치를 준다."
    else:
        measured.viewer = measure_viewer(ok, workdir, options.repeats, options.seed)


def _measure_load(measured: _Measurements, documents: list[CorpusDocument], workdir: Path, options: PerfOptions,
                  concurrency: int) -> None:  # fmt: skip
    with ServerProcess(concurrency, concurrency, workdir) as server:
        measured.load = drive_load([server.base], concurrency, options.load_seconds, documents)


def _measure_scaling(measured: _Measurements, documents: list[CorpusDocument], workdir: Path,
                     options: PerfOptions) -> None:  # fmt: skip
    jobs = options.scale_jobs
    with ServerProcess(jobs, jobs, workdir) as server:
        measured.single = drive_load([server.base], jobs, options.scale_seconds, documents)
    with (
        ServerProcess(jobs, jobs, workdir) as first,
        ServerProcess(jobs, jobs, workdir) as second,
        ServerProcess(jobs, jobs, workdir) as third,
    ):
        bases = [first.base, second.base, third.base]
        measured.triple = drive_load(bases, jobs * 3, options.scale_seconds, documents)


NOT_SELECTED = "이번 실행에서 재지 않았다."


@dataclass
class _Stages:
    """측정 단계를 차례로 돌리고, 실패한 단계는 지표마다 사유로 남긴 채 다음 단계로 넘어간다."""

    workdir: Path
    out: Path
    only: frozenset[str]
    #: 지표 id → 그 지표를 내는 단계가 실패한 사유.
    reasons: dict[str, str] = field(default_factory=dict)
    failures: list[dict[str, Any]] = field(default_factory=list)

    def run(self, name: str, label: str, thresholds: tuple[str, ...], step: Callable[[Path], None]) -> None:
        if not self.only & set(thresholds):
            return
        logs = self.workdir / "logs" / name
        logs.mkdir(parents=True, exist_ok=True)
        try:
            _timed(label, lambda: step(logs))
        except Exception as error:  # noqa: BLE001 - 한 단계가 실패해도 나머지 지표는 perf.json에 남긴다
            kept = _keep_server_logs(logs, self.out / "server-logs" / name)
            reason = f"{label} 단계가 실패했다: {type(error).__name__}: {error}"
            reason += f" 남긴 서버 기록: {', '.join(kept)}" if kept else " 남은 서버 기록이 없다."
            _log(f"[perf] {reason}")
            self.failures.append({"stage": name, "thresholds": list(thresholds), "reason": reason})
            for th in thresholds:
                self.reasons.setdefault(th, reason)


def _keep_server_logs(logs: Path, target: Path) -> list[str]:
    kept = []
    for log in sorted(logs.glob("server-*.log")):
        target.mkdir(parents=True, exist_ok=True)
        kept.append(str(shutil.copy2(log, target / log.name)))
    return kept


def run_perf(
    manifest: Path, root: Path, out: Path, corpus: str, options: PerfOptions, thresholds: list[dict[str, Any]]
) -> dict[str, Any]:
    """표본을 고르고 options.only의 지표를 측정해 out/perf.json에 쓴다. 실패한 단계는 built["failures"]에 남긴다."""
    machine = machine_info()
    concurrency = options.concurrency or auto_concurrency(machine["logical_cores"] or 1, machine["memory_bytes"])
    documents = select_documents(manifest, root, options.samples, options.seed)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="docengine-perf-") as temporary:
        workdir = Path(temporary)
        stages = _Stages(workdir, out, options.only)
        measured = _Measurements([])

        def prepare_all(_: Path) -> None:
            measured.prepared = [
                prepare(document, index, workdir, options.seed) for index, document in enumerate(documents)
            ]

        # 변환·패키지 결과(ok 문서)가 다른 모든 단계의 입력이라 어느 지표를 고르든 먼저 돌린다.
        stages.run("prepare", "변환·패키지(TH-54·56·58)", PERF_THRESHOLDS, prepare_all)
        ok = [entry for entry in measured.prepared if entry.error is None]
        ok_documents = [entry.document for entry in ok]
        stages.run("server", "변환 서버 최초 변환·쪽 보기(TH-52·53)", ("TH-52", "TH-53"),
                   lambda logs: _measure_server(measured, ok, logs, options))  # fmt: skip
        stages.run("viewer", "뷰어(TH-51·53)", ("TH-51", "TH-53"),
                   lambda logs: _measure_viewer_or_reason(measured, ok, workdir, options))  # fmt: skip
        if ok_documents:
            stages.run("load", "부하(TH-55)", ("TH-55",),
                       lambda logs: _measure_load(measured, ok_documents, logs, options, concurrency))  # fmt: skip
            stages.run("scaling", "서버 1·3개(TH-57)", ("TH-57",),
                       lambda logs: _measure_scaling(measured, ok_documents, logs, options))  # fmt: skip
        by_id = {item["id"]: item for item in thresholds}
        prepared = measured.prepared
        compute: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "TH-51": lambda item: th51_entry(item, measured.viewer, measured.viewer_reason),
            "TH-52": lambda item: th52_entry(item, measured.conversions),
            "TH-53": lambda item: th53_entry(item, measured.viewer, measured.renders, measured.viewer_reason),
            "TH-54": lambda item: th54_entry(item, prepared),
            "TH-55": lambda item: th55_entry(item, measured.load, concurrency, options, len(ok_documents)),
            "TH-56": lambda item: th56_entry(item, prepared),
            "TH-57": lambda item: th57_entry(item, measured.single, measured.triple, options.scale_jobs),
            "TH-58": lambda item: th58_entry(item, prepared),
        }
        entries = {}
        for th in PERF_THRESHOLDS:
            if th not in options.only:
                entries[th] = _unmeasured(by_id[th], NOT_SELECTED)
            elif th in stages.reasons:
                entries[th] = _unmeasured(by_id[th], stages.reasons[th])
            else:
                entries[th] = compute[th](by_id[th])
    built = {
        "format": PERF_FORMAT,
        "created": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "machine": machine,
        "note": MACHINE_NOTE,
        "context": {
            "corpus": corpus,
            "manifest": str(manifest),
            "samples": len(documents),
            "repeats": options.repeats,
            "load_seconds": options.load_seconds,
            "concurrency": concurrency,
            "scale_seconds": options.scale_seconds,
            "scale_jobs": options.scale_jobs,
            "seed": options.seed,
            "only": sorted(options.only),
        },
        "thresholds": entries,
        "failures": stages.failures,
        "documents": [_document_record(entry, measured) for entry in prepared],
    }
    (out / "perf.json").write_text(json.dumps(built, ensure_ascii=False, indent=1), encoding="utf-8")
    return built


def _document_record(entry: Prepared, measured: _Measurements) -> dict[str, Any]:
    exchange = next((e for p, e in measured.conversions if p is entry), None)
    return {
        "doc_id": entry.document.doc_id,
        "format": entry.format,
        "pages": entry.pages,
        "convert_package_seconds": round(entry.seconds, 4),
        "error": entry.error,
        "server_seconds": round(exchange.seconds, 4) if exchange else None,
        "server_first_page_seconds": exchange.first_page_seconds if exchange else None,
        "server_error": exchange.error if exchange else None,
        "viewer_unchecked": (measured.viewer.unchecked.get(entry.document.doc_id) if measured.viewer else None),
        "glyph_only_pages": len(entry.glyph_only_pages),
        "words_found_known": list(entry.words),
    }


def iter_summary(built: dict[str, Any]) -> Iterator[str]:
    for th in PERF_THRESHOLDS:
        entry = built["thresholds"][th]
        yield f"{th}: {entry['status']} value={entry.get('value')} threshold={entry.get('threshold')}"
