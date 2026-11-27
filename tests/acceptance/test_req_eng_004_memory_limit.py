"""REQ-ENG-004: 엔진과 출력 생성 프로세스는 형식별 주소 공간 상한 아래에서 돌고, 넘으면 그 프로세스만 끝나 LIMIT_EXCEEDED가 된다.

폭탄 입력은 memory_bombs.py가 만든다. 명령줄과 변환 서버는 바깥 주소 공간 한도를 건 별도 프로세스로 띄운다.
"""

import io
import itertools
import json
import os
import shlex
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from memory_bombs import BOMBS, OUTER_ADDRESS_SPACE_KIB, docx_long_element_name, limit_outer_address_space
from numpy_engines import NumpyImportingEngine
from PIL import Image, ImageDraw, ImageFont
from test_req_eng_001_engine_interface import PDF_BYTES, canonical_of
from test_req_eng_030_ocr import MODEL_FOLDER, needs_models
from test_req_srv_023_streaming import LiveServer, wait_until

import docengine.server
from docengine.bench.docengine_adapter import DEFAULT_SOFFICE_COMMAND
from docengine.bench.perf import _multipart
from docengine.engines import CappedCall, Engine, EngineContext, EngineOptions, EngineRegistry, EngineRun, run
from docengine.engines import run as engines_run
from docengine.engines.detect import detect
from docengine.engines.image.models import MODEL_DIR_ENV
from docengine.engines.limits import MEMORY_LIMIT_ENV, LimitGuard, limits_for, memory_limit_bytes
from docengine.engines.ooxml import parse_part
from docengine.engines.render.backends import LibreOfficeBackend
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode
from docengine.server import ServerConfig

MIB = 1 << 20
#: TH-61: 문서 하나를 처리하는 프로세스의 최대 RSS 2GiB. 명령줄·서버 프로세스는 정본을 받지 않으므로 이 안에 든다.
TH61_MIB = 2048
#: 자식 프로세스의 최대 RSS를 낸다. RUSAGE_CHILDREN은 기다린 자식 가운데 가장 큰 값이다.
CLI_SCRIPT = """
import json, resource, sys
from docengine import cli
code = cli.main(sys.argv[1:])
print(json.dumps({"exit": code, "caller": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
                  "children": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024}))
"""
#: 서버 프로세스 자신에 바깥 주소 공간 한도를 건 뒤 docengine serve를 띄운다. 스레드를 띄우는 부모에서 preexec_fn을 쓰지 않으려고 둔다.
SERVE_SCRIPT = """
import resource, sys
resource.setrlimit(resource.RLIMIT_AS, (int(sys.argv[1]),) * 2)
from docengine import cli
sys.exit(cli.main(["serve", "--port", sys.argv[2]]))
"""
#: 상한을 넘은 뒤에 보는 출력. md 머리글 폭탄은 청크에서만 2GiB를 넘는다.
BOMB_COMMANDS = {"md_long_header_rows": "chunks"}
#: 서버에 보내는 (모양, outputs). package(기본 출력)는 청크만 커지는 모양 밖의 모두, 정본·청크 응답은 엔진 단계(docx)·정본 JSON(html)·청크(md)에서
#: 넘치는 세 모양으로 본다. 모양마다 둘 다 보내면 xlsx 폭탄 하나가 2분 넘게 걸려 시험 시간이 두 배가 된다.
SERVER_CASES = [
    *((shape, "package") for shape in sorted(BOMBS) if shape not in BOMB_COMMANDS),
    *((shape, "canonical,chunks") for shape in ("docx_grid_after", "html_filler_cells", "md_long_header_rows")),
]


def allocate(size: int) -> bytes:
    return bytes(size)


def allocated_size(size: int) -> int:
    return len(allocate(size))


class AllocatingEngine(Engine):
    name = "allocating"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        allocate(1 << 30)
        return canonical_of(self.name, FormatCode.PDF, ())


def test_memory_limit_comes_from_the_environment_in_mib(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "300")
    assert memory_limit_bytes(FormatCode.MD) == 300 * MIB
    assert memory_limit_bytes(FormatCode.HWP5) == 300 * MIB


@pytest.mark.parametrize("configured", ["0", "-5", "2GiB", "1.5"])
def test_memory_limit_rejects_values_that_are_not_positive_mib(
    monkeypatch: pytest.MonkeyPatch, configured: str
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, configured)
    with pytest.raises(ValueError, match=MEMORY_LIMIT_ENV):
        memory_limit_bytes(FormatCode.MD)


def test_engine_over_the_memory_limit_ends_with_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "512")
    registry = EngineRegistry()
    registry.register(AllocatingEngine())
    with pytest.raises(ParseError) as info:
        run(PDF_BYTES, "a.pdf", registry=registry).result()
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED
    assert "512MiB" in info.value.message


def test_output_over_the_memory_limit_ends_with_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "512")
    with pytest.raises(ParseError) as info:
        CappedCall(allocate, (1 << 30,), FormatCode.MD).result()
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED
    assert "512MiB" in info.value.message


#: 측정함(2026-11-27, 12코어): 상한 200~450MiB에서 numpy를 처음 import하면 OpenBLAS가 버퍼를 잡지 못해 엔진이 종료 코드 1로 끝났다.
def test_engine_that_first_imports_numpy_under_the_memory_limit_does_not_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "300")
    registry = EngineRegistry()
    registry.register(NumpyImportingEngine())
    try:
        outcome = run(PDF_BYTES, "a.pdf", registry=registry).result().metadata.title
    except ParseError as error:
        outcome = f"{error.code.value}: {error.message}"
    assert outcome == str(sum(range(1000)))


#: 측정함(2026-11-27): 이름이 64MiB인 요소는 상한 256MiB 아래에서 Python이 이름을 받기 전에 expat이 XML_ERROR_NO_MEMORY로 멈춘다.
LONG_NAME_MIB = 64


class IgnoringHandler:
    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        pass

    def end(self, local_name: str) -> None:
        pass

    def text(self, characters: str) -> None:
        pass


def parse_document_part(package: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        parse_part(archive, "word/document.xml", IgnoringHandler(), LimitGuard(limits_for(FormatCode.DOCX)))


def test_xml_parser_out_of_memory_in_a_shared_part_reader_ends_with_limit_exceeded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "256")
    with pytest.raises(ParseError) as info:
        CappedCall(parse_document_part, (docx_long_element_name(LONG_NAME_MIB),), FormatCode.DOCX).result()
    assert (info.value.code, info.value.message) == (ErrorCode.LIMIT_EXCEEDED, limit_message(256))


def test_docx_whose_xml_parser_runs_out_of_memory_ends_with_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "256")
    with pytest.raises(ParseError) as info:
        run(docx_long_element_name(LONG_NAME_MIB), "long.docx").result()
    assert (info.value.code, info.value.message) == (ErrorCode.LIMIT_EXCEEDED, limit_message(256))


def limit_message(limit_mib: int) -> str:
    return (
        f"변환 프로세스 메모리가 상한 {limit_mib}MiB를 넘었다. 믿을 수 있는 문서면 {MEMORY_LIMIT_ENV}로 상한을 올린다"
    )


#: 주 모듈이 import될 때 주소 공간 2GiB를 예약만 하고(pymupdf가 3.1GB를 잡는 것과 같은 꼴), 상한 512MiB 아래에서 300MiB를 쓴다.
RESERVING_MAIN = """
import mmap, sys
RESERVED = mmap.mmap(-1, 2 << 30)
if __name__ == "__main__":
    from docengine.engines import CappedCall
    from docengine.model import FormatCode
    from test_req_eng_004_memory_limit import allocated_size
    print(CappedCall(allocated_size, (300 << 20,), FormatCode.MD).result())
"""


def test_address_space_reserved_by_the_callers_main_module_is_not_counted(tmp_path: Path) -> None:
    script = tmp_path / "reserving_main.py"
    script.write_text(RESERVING_MAIN, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, str(script)], check=False, capture_output=True, text=True, timeout=120,
        env={**os.environ, MEMORY_LIMIT_ENV: "512", "PYTHONPATH": os.pathsep.join(sys.path)},
    )  # fmt: skip
    assert done.stdout.strip().splitlines()[-1:] == [str(300 << 20)], done.stderr[-2000:]


def bomb_file(tmp_path: Path, shape: str) -> Path:
    filename, build = BOMBS[shape]
    path = tmp_path / filename
    path.write_bytes(build())
    return path


def bomb_format(path: Path) -> FormatCode:
    return detect(path.read_bytes(), path.name).format


@pytest.mark.parametrize("shape", sorted(BOMBS))
def test_cli_bomb_ends_with_limit_exceeded_within_the_memory_limit(tmp_path: Path, shape: str) -> None:
    path = bomb_file(tmp_path, shape)
    command = BOMB_COMMANDS.get(shape, "parse")
    output = ["-o", str(tmp_path / "out.json")] if command == "parse" else []
    done = subprocess.run(
        [sys.executable, "-c", CLI_SCRIPT, command, str(path), *output],
        check=False, capture_output=True, text=True, timeout=900, preexec_fn=limit_outer_address_space,
    )  # fmt: skip
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["exit"] == 3, done.stderr[-2000:]
    error = json.loads(done.stderr.strip().splitlines()[-1])
    assert (result["exit"], error["code"]) == (3, "LIMIT_EXCEEDED")
    assert result["children"] <= memory_limit_bytes(bomb_format(path)) // MIB
    assert result["caller"] < TH61_MIB


class Server:
    """docengine serve를 바깥 주소 공간 한도를 건 별도 프로세스로 띄운다."""

    def __init__(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.process = subprocess.Popen(
            [sys.executable, "-c", SERVE_SCRIPT, str(OUTER_ADDRESS_SPACE_KIB * 1024), str(self.port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        deadline = time.monotonic() + 60
        while not self.healthy():
            assert self.process.poll() is None, "서버가 시작하지 못하고 끝났다"
            assert time.monotonic() < deadline, "서버가 60초 안에 응답하지 않았다"
            time.sleep(0.2)

    def healthy(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/health", timeout=5) as response:
                return response.status == 200
        except OSError:
            return False

    def convert(self, path: Path, outputs: str) -> tuple[int, bytes]:
        body, content_type = _multipart({"outputs": outputs}, {"file": (path.name, path.read_bytes())})
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/convert", data=body, headers={"Content-Type": content_type}
        )
        try:
            with urllib.request.urlopen(request, timeout=900) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def peak_rss_mib(self) -> int:
        for line in Path(f"/proc/{self.process.pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) // 1024
        raise AssertionError("서버 프로세스의 VmHWM을 읽지 못했다")


@pytest.fixture(scope="module")
def server() -> Iterator[Server]:
    running = Server()
    yield running
    running.process.terminate()
    running.process.wait(timeout=30)


def error_code(status: int, body: bytes) -> str:
    """422 JSON 응답이나, 첫 쪽을 보낸 뒤 실패한 패키지 tar의 끝 항목 error.json에서 오류 코드를 읽는다."""
    if status != 200:
        return str(json.loads(body)["error"])
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:") as archive:
        last = archive.getmembers()[-1]
        assert last.name == "error.json", f"패키지가 오류 없이 끝났다: {last.name}"
        return str(json.loads(archive.extractfile(last).read())["error"])  # type: ignore[union-attr]


@pytest.mark.parametrize(("shape", "outputs"), SERVER_CASES)
def test_server_bomb_ends_with_limit_exceeded_and_server_takes_the_next_request(
    server: Server, tmp_path: Path, shape: str, outputs: str
) -> None:
    status, body = server.convert(bomb_file(tmp_path, shape), outputs)
    assert error_code(status, body) == "LIMIT_EXCEEDED"
    assert server.process.poll() is None
    assert server.healthy()
    assert server.peak_rss_mib() < TH61_MIB


#: 측정함(2026-11-27): md 머리글 폭탄은 명령줄 chunks가 9초 뒤 LIMIT_EXCEEDED, md가 6초 뒤 성공한다.
SHARED_BOMB_SECONDS = 300


def test_waiter_with_other_outputs_does_not_take_the_output_failure_of_the_shared_conversion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bomb = BOMBS["md_long_header_rows"][1]()
    live = LiveServer(ServerConfig())
    started: list[EngineRun] = []

    def run_after_the_second_request_waits(*arguments: Any, **options: Any) -> EngineRun:
        engine = engines_run(*arguments, **options)
        started.append(engine)
        # 첫 변환이 끝나기 전에 둘째 요청이 같은 키의 진행 중 변환을 기다리게 한다(Gate에 둘 다 들어온 뒤 돌려준다).
        wait_until(lambda: len(started) > 1 or live.app.state.gate.admitted >= 2)
        return engine

    monkeypatch.setattr(docengine.server, "run", run_after_the_second_request_waits)
    statuses: dict[str, int] = {}

    def send(outputs: str) -> None:
        body, content_type = _multipart({"outputs": outputs}, {"file": ("bomb.md", bomb)})
        request = urllib.request.Request(f"{live.base}/v1/convert", data=body, headers={"Content-Type": content_type})
        try:
            with urllib.request.urlopen(request, timeout=SHARED_BOMB_SECONDS) as response:
                response.read()
                statuses[outputs] = response.status
        except urllib.error.HTTPError as error:
            statuses[outputs] = error.code

    with live:
        first = threading.Thread(target=send, args=("chunks",))
        first.start()
        wait_until(lambda: len(started) == 1)
        send("markdown")
        first.join(timeout=SHARED_BOMB_SECONDS)
    assert statuses == {"chunks": 422, "markdown": 200}
    assert len(started) == 2


def filled_soffice_command(template: str, tmp_path: Path, source_name: str) -> list[str]:
    try:
        return LibreOfficeBackend(template).command_line(tmp_path, 60.0, "pdf", source_name)
    except KeyError as error:
        return [f"채우지 못한 자리표시 {error}"]


def docker_memory_options(line: list[str]) -> tuple[str | None, str | None]:
    options = dict(itertools.pairwise(line))
    return options.get("--memory"), options.get("--memory-swap")


@pytest.mark.parametrize(("source_name", "limit_mib"), [("input.docx", 3584), ("input.pptx", 2048)])
def test_soffice_command_template_fills_the_format_memory_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source_name: str, limit_mib: int
) -> None:
    monkeypatch.delenv(MEMORY_LIMIT_ENV, raising=False)
    template = "docker run --memory {memory_mib}m --memory-swap {memory_mib}m image soffice"
    line = filled_soffice_command(template, tmp_path, source_name)
    assert docker_memory_options(line) == (f"{limit_mib}m", f"{limit_mib}m")


def test_soffice_command_template_memory_limit_follows_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "700")
    line = filled_soffice_command("docker run --memory {memory_mib}m image soffice", tmp_path, "input.docx")
    assert docker_memory_options(line) == ("700m", None)


def test_benchmark_docker_soffice_command_limits_container_memory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(MEMORY_LIMIT_ENV, raising=False)
    line = filled_soffice_command(DEFAULT_SOFFICE_COMMAND, tmp_path, "input.docx")
    assert docker_memory_options(line) == ("3584m", "3584m")


#: 가짜 soffice: 자기 주소 공간 상한(RLIMIT_AS 소프트 값)을 limit.txt에 적고 PDF 하나를 --outdir에 쓴다.
ADDRESS_SPACE_REPORTING_SOFFICE = """
import pathlib, resource, sys
pathlib.Path(sys.argv[1]).write_text(str(resource.getrlimit(resource.RLIMIT_AS)[0]))
out = pathlib.Path(sys.argv[sys.argv.index("--outdir") + 1])
out.mkdir(parents=True, exist_ok=True)
(out / "input.pdf").write_bytes(b"%PDF-1.4\\n%%EOF\\n")
"""


def soffice_and_own_address_space_limits(command: str) -> tuple[int, int]:
    import resource

    LibreOfficeBackend(command).render(b"x", ".docx", None, 60.0)
    reported = Path(shlex.split(command)[-1]).read_text(encoding="ascii")
    return int(reported), resource.getrlimit(resource.RLIMIT_AS)[0]


def test_directly_run_soffice_inherits_the_conversion_process_address_space_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "700")
    script = tmp_path / "soffice.py"
    script.write_text(ADDRESS_SPACE_REPORTING_SOFFICE, encoding="utf-8")
    command = f"{sys.executable} {script} {tmp_path / 'limit.txt'}"
    soffice_limit, own_limit = CappedCall(soffice_and_own_address_space_limits, (command,), FormatCode.DOCX).result()
    assert soffice_limit == own_limit
    assert 700 * MIB <= own_limit < 2048 * MIB


#: A2 용지를 600dpi로 스캔한 크기(화소). 그림 형식 화소 상한(1억 5천만) 아래다.
A2_600DPI = (9933, 14043)


def a2_scan_png() -> bytes:
    page = Image.new("RGB", A2_600DPI, "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=96)
    for line in range(60):
        draw.text((400, 400 + line * 220), f"Quarterly report line {line}", fill="black", font=font)
    buffer = io.BytesIO()
    page.save(buffer, format="PNG")
    return buffer.getvalue()


@needs_models
def test_a2_600dpi_scan_image_converts_within_the_default_memory_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MEMORY_LIMIT_ENV, raising=False)
    monkeypatch.delenv("OPENBLAS_NUM_THREADS", raising=False)
    monkeypatch.setenv(MODEL_DIR_ENV, str(MODEL_FOLDER))
    try:
        canonical = run(a2_scan_png(), "scan.png").result()
        outcome = "Quarterly report line 59" in " ".join(element.text or "" for element in canonical.document.body)
    except ParseError as error:
        outcome = f"{error.code.value}: {error.message}"
    assert outcome is True
