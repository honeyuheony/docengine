"""파일별 검토 화면(docengine review): 폴더 안 문서의 쪽 보기와 파싱 출력(markdown·청크·OKF 요소·정본)을 나란히 보인다.

127.0.0.1 전용 로컬 도구다. 변환은 engines.run의 엔진 프로세스(메모리 상한) 한 번으로 모든 출력을 만든다.
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import math
import os
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from docengine.engines import EXTENSIONS, EngineOptions, run
from docengine.errors import ERROR_CODES, ErrorCode, ParseError
from docengine.server import Gate, InFlight

REPO_ROOT = Path(__file__).resolve().parents[3]
#: 기본 뷰어 화면 빌드 산출물(npm --prefix viewer run build). 검토 화면은 이것을 그대로 내주고 iframe으로 띄운다.
VIEWER_APP = REPO_ROOT / "viewer" / "dist" / "app"
STATIC = Path(__file__).resolve().parent / "static"
#: viewer/tests/viewer.test.mjs의 엄격한 CSP(REQ-UI-008)와 같다. 화면이 이 서버 밖으로 요청을 보내지 못하게 한다.
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; "
    "frame-src 'self'; frame-ancestors 'self'"
)
SECURITY_HEADERS = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost"})
SAFE_METHODS = frozenset({"GET", "HEAD"})
RESULTS_ENV, MIB_ENV = "DOCENGINE_REVIEW_MAX_RESULTS", "DOCENGINE_REVIEW_MAX_MIB"
#: 검증 안 됨: 검토 지적의 예시값. 큰 hwp 7건을 열면 RSS가 62→406MiB로 늘었다는 측정만 있고 이 값으로 다시 재지 않았다.
DEFAULT_MAX_RESULTS, DEFAULT_MAX_MIB = 16, 512
READABLE_SUFFIXES = frozenset(suffix for suffixes in EXTENSIONS.values() for suffix in suffixes)
PARTS = ("markdown", "chunks", "okf", "canonical")
_MEDIA_TYPES = {
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".html": "text/html; charset=utf-8",
}
_PART_MEDIA = {"markdown": "text/markdown; charset=utf-8", "chunks": "application/json", "okf": "application/json"}


@dataclass(frozen=True)
class Converted:
    format: str
    page_count: int
    #: 뷰 패키지 파일(정본 제외). 뷰어가 /pkg/<token>/ 아래에서 읽는다.
    package: dict[str, bytes]
    markdown: str
    chunks_json: str
    okf_json: str
    #: docparse source_kind_of가 모르는 확장자면 그 사실을 적는다. 출력은 같은 조립 규칙으로 만든다.
    okf_note: str
    canonical_json: str


@dataclass(frozen=True)
class Entry:
    #: (크기, 수정 시각 ns, 상태 변경 시각 ns). 권한만 고쳐도 상태 변경 시각이 바뀌어 다시 변환한다.
    stamp: tuple[int, int, int]
    seconds: float
    token: str
    converted: Converted | None = None
    error_code: str | None = None
    error_message: str | None = None
    #: 보관한 출력의 파이썬 객체 크기 합(sys.getsizeof). 프로세스 RSS는 할당기 사정으로 이보다 크다.
    bytes_held: int = 0


def _bytes_held(converted: Converted) -> int:
    texts = (converted.markdown, converted.chunks_json, converted.okf_json, converted.canonical_json)
    return sum(map(sys.getsizeof, converted.package.values())) + sum(map(sys.getsizeof, texts))


def _limit_from_env(name: str, default: float, scale: int = 1) -> int:
    """scale이 1이면 정수 개수, 아니면 단위(MiB 등) 수를 받아 scale을 곱한다."""
    raw = os.environ.get(name)
    if raw is None:
        return int(default * scale)
    try:
        value = float(raw) if scale > 1 else int(raw)
    except ValueError:
        value = 0
    if not (math.isfinite(value) and value > 0):
        raise ValueError(f"{name} 값은 0보다 큰 {'정수' if scale == 1 else '수'}여야 한다(지금 {raw!r})")
    return int(value * scale)


def _json_value(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    raise TypeError(f"{type(value).__name__} 형은 JSON으로 쓸 수 없다")


def _okf_outputs(data: bytes, filename: str, canonical: Any, images: Any) -> tuple[str, str, str]:
    """(OKF 문서 JSON, docparse chunk_document 청크 JSON, 안내). 조립 실패는 화면에 보이도록 JSON의 error로 낸다."""
    from docparse import chunk_document
    from docparse.assemble import document_from_canonical
    from docparse.extractors.select import UnknownFormatError, source_kind_of

    try:
        source_kind_of(filename)
        note = ""
    except UnknownFormatError:
        note = "docparse 0.4.0 확장자 표(source_kind_of)에 없는 형식이다. build_document와 같은 조립 규칙으로 만든 출력이다."
    try:
        document = document_from_canonical(data, canonical, images, filename)
        chunks = chunk_document(document)
    except Exception as error:  # noqa: BLE001  # 쪽 보기와 다른 출력은 살리고, 실패는 탭에 그대로 보인다
        failed = json.dumps({"error": f"{type(error).__name__}: {error}"}, ensure_ascii=False)
        return failed, failed, note
    okf = json.dumps(dataclasses.asdict(document), ensure_ascii=False, default=_json_value)
    chunk_list = json.dumps([dataclasses.asdict(c) for c in chunks], ensure_ascii=False, default=_json_value)
    return okf, chunk_list, note


def _review_outputs(data: bytes, filename: str, canonical: Any, images: Any) -> Converted:
    """엔진 프로세스 안에서 정본 하나로 검토 화면의 출력을 모두 만든다."""
    from docengine import api

    okf, chunks, note = _okf_outputs(data, filename, canonical, images)
    return Converted(
        format=canonical.metadata.format.value if canonical.metadata.format else "unknown",
        page_count=len(canonical.pages or ()),
        package=dict(api.build_package(canonical, images, include_canonical=False)),
        markdown=api.to_markdown(canonical),
        chunks_json=chunks,
        okf_json=okf,
        okf_note=note,
        canonical_json=api.to_json(canonical),
    )


def convert_file(path: Path, filename: str) -> Converted:
    data = path.read_bytes()
    stream = run(
        data, filename, EngineOptions(), finish=partial(_review_outputs, data, filename), deliver_canonical=False
    )
    try:
        converted: Converted = stream.finished()
        return converted
    finally:
        stream.close()


class ReviewStore:
    """폴더의 파일 목록과 변환 결과. 결과는 메모리에만 두고, 개수·크기 상한을 넘으면 가장 오래 고르지 않은 것부터 버린다."""

    def __init__(
        self,
        folder: Path,
        max_active: int = 2,
        max_waiting: int = 8,
        max_results: int | None = None,
        max_bytes: int | None = None,
    ) -> None:
        self.folder = folder.resolve()
        self.max_results = _limit_from_env(RESULTS_ENV, DEFAULT_MAX_RESULTS) if max_results is None else max_results
        self.max_bytes = (
            _limit_from_env(MIB_ENV, DEFAULT_MAX_MIB, scale=1024 * 1024) if max_bytes is None else max_bytes
        )
        #: 고른 순서(오래된 것이 앞). 목록 조회는 순서를 바꾸지 않는다.
        self._entries: OrderedDict[str, Entry] = OrderedDict()
        self._by_token: dict[str, str] = {}
        self._lock = threading.Lock()
        self._gate = Gate(max_active, max_waiting)
        self._in_flight = InFlight()

    def scan(self) -> list[str]:
        """하위 폴더까지 읽을 수 있는 확장자의 파일을 폴더 기준 상대 경로(/ 구분)로 돌려준다. 숨긴 파일·폴더와 폴더 밖을 가리키는 링크는 뺀다."""
        found = []
        for root, folders, files in os.walk(self.folder):
            folders[:] = sorted(f for f in folders if not f.startswith("."))
            for name in files:
                path = Path(root) / name
                if name.startswith(".") or path.suffix.lower() not in READABLE_SUFFIXES or not path.is_file():
                    continue
                if not path.resolve().is_relative_to(self.folder):
                    continue
                found.append(path.relative_to(self.folder).as_posix())
        return sorted(found)

    def path_of(self, file_id: str) -> Path:
        """목록에 있는 id만 받는다. 목록 밖 경로(../ 등)를 받으면 KeyError를 낸다."""
        if file_id not in self.scan():
            raise KeyError(file_id)
        return self.folder / PurePosixPath(file_id)

    def entry(self, file_id: str) -> Entry | None:
        """보관한 결과가 지금 파일과 같을 때만 돌려준다."""
        with self._lock:
            found = self._entries.get(file_id)
        if found is None:
            return None
        try:
            return found if _stamp(self.folder / PurePosixPath(file_id)) == found.stamp else None
        except FileNotFoundError:
            return None

    def by_token(self, token: str) -> Entry | None:
        with self._lock:
            file_id = self._by_token.get(token)
            return self._entries.get(file_id) if file_id is not None else None

    def convert(self, file_id: str) -> Entry:
        path = self.path_of(file_id)
        stamp = _stamp(path)
        if (kept := self.entry(file_id)) is not None:
            with self._lock:
                if file_id in self._entries:
                    self._entries.move_to_end(file_id)
            return kept
        return self._in_flight.run(f"{file_id}\0{stamp}", lambda: self._convert(file_id, path, stamp))

    def _convert(self, file_id: str, path: Path, stamp: tuple[int, int, int]) -> Entry:
        token = hashlib.sha256(f"{file_id}\0{stamp}".encode()).hexdigest()[:16]
        started = time.monotonic()
        with self._gate.slot():
            try:
                converted = convert_file(path, path.name)
                entry = Entry(stamp, time.monotonic() - started, token, converted=converted,
                              bytes_held=_bytes_held(converted))  # fmt: skip
            except ParseError as error:
                entry = Entry(stamp, time.monotonic() - started, token, error_code=error.code.value,
                              error_message=error.message)  # fmt: skip
            except Exception as error:  # noqa: BLE001  # engines.worker와 같이 처리하지 않은 예외는 ENGINE_CRASH로 목록에 남긴다
                entry = Entry(stamp, time.monotonic() - started, token, error_code=ErrorCode.ENGINE_CRASH.value,
                              error_message=_outside_engine_message(file_id, error))  # fmt: skip
        with self._lock:
            previous = self._entries.get(file_id)
            if previous is not None:
                self._by_token.pop(previous.token, None)
            self._entries[file_id] = entry
            self._entries.move_to_end(file_id)
            self._by_token[token] = file_id
            self._drop_beyond_limits()
        return entry

    def _drop_beyond_limits(self) -> None:
        """방금 넣은 결과 하나는 크기 상한을 넘어도 남긴다(지금 보는 파일이다). _lock을 쥔 채 부른다."""
        held = sum(entry.bytes_held for entry in self._entries.values())
        while len(self._entries) > 1 and (len(self._entries) > self.max_results or held > self.max_bytes):
            _, dropped = self._entries.popitem(last=False)
            self._by_token.pop(dropped.token, None)
            held -= dropped.bytes_held


def _stamp(path: Path) -> tuple[int, int, int]:
    info = path.stat()
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _outside_engine_message(file_id: str, error: Exception) -> str:
    """OSError 메시지에는 서버 쪽 절대 경로가 들어가므로 strerror만 쓴다."""
    if isinstance(error, OSError) and error.strerror:
        return (
            f"{file_id} 파일을 읽지 못했다({type(error).__name__}: {error.strerror}). 파일 권한을 확인한 뒤 다시 고른다"
        )
    return f"{file_id} 파일을 변환하다 처리하지 않은 예외로 멈췄다: {type(error).__name__}: {error}"


def _summary(file_id: str, entry: Entry | None) -> dict[str, Any]:
    summary: dict[str, Any] = {"id": file_id, "name": PurePosixPath(file_id).name, "status": "new"}
    summary["suffix"] = PurePosixPath(file_id).suffix.lower().lstrip(".")
    if entry is None:
        return summary
    summary["seconds"] = round(entry.seconds, 3)
    if entry.converted is None:
        return summary | {"status": "failed", "error": entry.error_code, "message": entry.error_message}
    converted = entry.converted
    return summary | {
        "status": "done",
        "format": converted.format,
        "pages": converted.page_count,
        "token": entry.token,
        "okf_note": converted.okf_note,
    }


class _SecurityHeaders:
    """라우터의 404·405까지 모든 응답에 붙인다. 처리 안 된 500은 이 바깥(ServerErrorMiddleware)에서 나가 _server_error가 붙인다."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_secured(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(SECURITY_HEADERS)
            await send(message)

        await self.app(scope, receive, send_secured)


class _LocalOnly:
    """DNS 재바인딩(외부 이름이 127.0.0.1을 가리킴)으로 문서를 읽거나 다른 출처 페이지가 변환을 일으키는 것을 막는다."""

    def __init__(self, app: ASGIApp, port: int | None) -> None:
        self.app = app
        self.port = port

    def _host_allowed(self, host: str) -> bool:
        name, _, port = host.lower().partition(":")
        if name not in LOOPBACK_NAMES:
            return False
        if self.port is None:
            return port == "" or port.isdigit()
        return port == str(self.port)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if not self._host_allowed(host):
            message = f"검토 서버는 Host {host!r}를 받지 않는다. http://127.0.0.1:<포트>/로 연다"
            await JSONResponse({"error": "BAD_HOST", "message": message}, 400)(scope, receive, send)
            return
        # 브라우저는 다른 출처로 보내는 POST에 늘 Origin을 붙이므로, Origin 없는 요청은 브라우저 밖(curl 등)으로 보고 받는다.
        origin = headers.get("origin")
        if scope["method"] not in SAFE_METHODS and origin is not None and origin.lower() != f"http://{host.lower()}":
            message = f"다른 출처({origin})의 {scope['method']} 요청은 받지 않는다. 검토 화면에서 다시 고른다"
            await JSONResponse({"error": "BAD_ORIGIN", "message": message}, 403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


async def _server_error(request: Request, error: Exception) -> Response:
    """예외 내용은 서버 로그(ServerErrorMiddleware가 다시 올린다)에만 남기고 응답에는 넣지 않는다."""
    message = "검토 서버가 처리하지 않은 예외로 멈췄다. 서버 로그를 본다"
    return JSONResponse({"error": "INTERNAL_ERROR", "message": message}, 500, headers=SECURITY_HEADERS)


def _not_found(message: str) -> Response:
    return JSONResponse({"error": "NOT_FOUND", "message": message}, 404)


def create_review_app(folder: Path, viewer_app: Path = VIEWER_APP, port: int | None = None) -> Starlette:
    """port를 주면 Host에 그 포트가 있어야 한다. None이면 127.0.0.1·localhost의 어느 포트든 받는다(시험용)."""
    store = ReviewStore(folder)

    async def index(request: Request) -> Response:
        return FileResponse(STATIC / "index.html", media_type="text/html; charset=utf-8")

    async def static(request: Request) -> Response:
        name = request.path_params["name"]
        if name not in {"review.js", "review.css"}:
            return _not_found(f"{name}: 검토 화면 파일이 아니다")
        return FileResponse(STATIC / name)

    async def viewer(request: Request) -> Response:
        name = request.path_params["name"]
        if name not in {"index.html", "app.js", "app.css"}:
            return _not_found(f"{name}: 뷰어 화면 파일이 아니다")
        return FileResponse(viewer_app / name)

    async def files(request: Request) -> Response:
        listed = [_summary(file_id, store.entry(file_id)) for file_id in await run_in_threadpool(store.scan)]
        return JSONResponse({"folder": store.folder.name, "files": listed})

    async def convert(request: Request) -> Response:
        file_id = request.query_params.get("id", "")
        try:
            entry = await run_in_threadpool(store.convert, file_id)
        except KeyError:
            return _not_found(f"목록에 없는 파일이다: {file_id}")
        except ParseError as error:
            # 대기열이 찼을 때(BUSY)만 여기로 온다. 변환 실패는 Entry에 담겨 목록에 보인다.
            status = ERROR_CODES[error.code].http_status
            return JSONResponse({"error": error.code.value, "message": error.message}, status)
        return JSONResponse(_summary(file_id, entry))

    async def part(request: Request) -> Response:
        file_id, name = request.query_params.get("id", ""), request.path_params["part"]
        entry = store.entry(file_id)
        if name not in PARTS or entry is None or entry.converted is None:
            return _not_found(f"{file_id}의 {name} 출력이 없다. 먼저 변환한다")
        converted = entry.converted
        if name == "canonical":
            return Response(converted.canonical_json, media_type="application/json")
        body = {"markdown": converted.markdown, "chunks": converted.chunks_json, "okf": converted.okf_json}[name]
        return Response(body, media_type=_PART_MEDIA[name])

    async def package_file(request: Request) -> Response:
        entry = store.by_token(request.path_params["token"])
        path = request.path_params["path"]
        if entry is None or entry.converted is None or path not in entry.converted.package:
            return _not_found(f"뷰 패키지에 없는 파일이다: {path}")
        media = _MEDIA_TYPES.get(PurePosixPath(path).suffix, "application/octet-stream")
        return Response(entry.converted.package[path], media_type=media)

    return Starlette(
        middleware=[Middleware(_SecurityHeaders), Middleware(_LocalOnly, port=port)],
        exception_handlers={Exception: _server_error},
        routes=[
            Route("/", index, methods=["GET"]),
            Route("/static/{name}", static, methods=["GET"]),
            Route("/app/{name}", viewer, methods=["GET"]),
            Route("/api/files", files, methods=["GET"]),
            Route("/api/convert", convert, methods=["POST"]),
            Route("/api/part/{part}", part, methods=["GET"]),
            Route("/pkg/{token}/{path:path}", package_file, methods=["GET"]),
        ],
    )
