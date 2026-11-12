"""REQ-ENG-032·033: VLM을 못 쓰면 CPU 경로로 읽고 경고한다. 설정한 모델은 허용 목록에 있어야 한다.

연결 끊김과 지연은 실제 소켓으로 주입한다. 실제 VLM 서버 응답을 문서 모델로 바꾸는 일(REQ-ENG-031)은 이 시험의 범위가 아니다.
"""

import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pymupdf
import pytest

pytest.importorskip("PIL")

from PIL import Image

from docengine.engines.image.ocr import OcrLine
from docengine.engines.image.vlm import ALLOWED_MODELS, MODEL_ENV, TIMEOUT_ENV, URL_ENV
from docengine.engines.pdf import convert
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, WarningRecord

ALLOWED = "PaddleOCR-VL-1.6"
SLOW_SERVER_SECONDS = 3.0
SHORT_TIMEOUT_SECONDS = 0.3


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        return [OcrLine((100.0, 100.0, 200.0, 140.0), "읽은 글", (100.0, 130.0, 160.0, 180.0), 0.9)]


def scan_pdf(pages: int = 1) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
    pixmap.clear_with(200)
    document = pymupdf.open()
    for _ in range(pages):
        page = document.new_page(width=300, height=400)
        page.insert_image(page.rect, pixmap=pixmap, keep_proportion=False)
    return document.tobytes()


def read_scan(data: bytes) -> Canonical:
    return convert(data, load_ocr=FixedOcr).canonical


def vlm_warnings(canonical: Canonical) -> list[WarningRecord]:
    return [warning for warning in canonical.warnings if warning.code is WarningCode.VLM_UNAVAILABLE]


def configure(monkeypatch: pytest.MonkeyPatch, url: str, model: str = ALLOWED, timeout: float = 5.0) -> None:
    monkeypatch.setenv(URL_ENV, url)
    monkeypatch.setenv(MODEL_ENV, model)
    monkeypatch.setenv(TIMEOUT_ENV, str(timeout))


def closed_port_url() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}/"


def serving(status: int, delay: float = 0.0) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            time.sleep(delay)
            self.send_response(status)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


@pytest.fixture
def slow_server() -> Iterator[str]:
    yield from serving(200, SLOW_SERVER_SECONDS)


@pytest.fixture
def broken_server() -> Iterator[str]:
    yield from serving(503)


@pytest.fixture
def healthy_server() -> Iterator[str]:
    yield from serving(200)


@pytest.fixture(autouse=True)
def no_vlm_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(URL_ENV, raising=False)
    monkeypatch.delenv(MODEL_ENV, raising=False)
    monkeypatch.delenv(TIMEOUT_ENV, raising=False)


def test_req_eng_032_cut_connection_reads_with_cpu_and_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = read_scan(scan_pdf())
    configure(monkeypatch, closed_port_url())

    canonical = read_scan(scan_pdf())

    warnings = vlm_warnings(canonical)
    assert len(warnings) == 1
    assert warnings[0].page == 1
    assert "연결 실패" in warnings[0].message
    assert canonical.document == expected.document


def test_req_eng_032_slow_server_is_cut_at_the_timeout(monkeypatch: pytest.MonkeyPatch, slow_server: str) -> None:
    configure(monkeypatch, slow_server, timeout=SHORT_TIMEOUT_SECONDS)

    started = time.monotonic()
    canonical = read_scan(scan_pdf())

    assert time.monotonic() - started < SLOW_SERVER_SECONDS
    warnings = vlm_warnings(canonical)
    assert len(warnings) == 1
    assert "응답하지 않음" in warnings[0].message
    assert canonical.document.body


def test_req_eng_032_server_error_warns(monkeypatch: pytest.MonkeyPatch, broken_server: str) -> None:
    configure(monkeypatch, broken_server)
    assert "서버 오류 503" in vlm_warnings(read_scan(scan_pdf()))[0].message


def test_req_eng_032_reachable_server_still_warns_until_responses_are_converted(
    monkeypatch: pytest.MonkeyPatch, healthy_server: str
) -> None:
    configure(monkeypatch, healthy_server)
    assert "아직 없음" in vlm_warnings(read_scan(scan_pdf()))[0].message


def test_req_eng_032_connection_is_checked_once_per_document(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, closed_port_url())
    assert [warning.page for warning in vlm_warnings(read_scan(scan_pdf(3)))] == [1]


def test_req_eng_032_default_profile_without_vlm_has_no_warning() -> None:
    assert vlm_warnings(read_scan(scan_pdf())) == []


def test_req_eng_032_digital_page_does_not_touch_the_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, closed_port_url())
    document = pymupdf.open()
    document.new_page().insert_text((50, 50), "digital text")
    assert vlm_warnings(convert(document.tobytes()).canonical) == []


def test_req_eng_033_candidates_have_permissive_weight_licenses() -> None:
    assert set(ALLOWED_MODELS) == {"PaddleOCR-VL-1.6", "MinerU2.5-Pro-2605", "GLM-OCR"}
    assert set(ALLOWED_MODELS.values()) <= {"Apache-2.0", "MIT"}


@pytest.mark.parametrize("model", ["", "Some-Unlisted-Model", "paddleocr-vl-1.6"])
def test_req_eng_033_model_outside_the_list_is_refused(monkeypatch: pytest.MonkeyPatch, model: str) -> None:
    configure(monkeypatch, closed_port_url(), model=model)
    with pytest.raises(ParseError) as caught:
        read_scan(scan_pdf())
    assert caught.value.code is ErrorCode.MISSING_COMPONENT
    assert "허용 목록" in str(caught.value)


def test_req_eng_033_every_listed_model_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    for model in ALLOWED_MODELS:
        configure(monkeypatch, closed_port_url(), model=model)
        assert model in vlm_warnings(read_scan(scan_pdf()))[0].message


def test_req_eng_032_url_must_be_http(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    configure(monkeypatch, "file:///etc/passwd")
    with pytest.raises(ParseError):
        read_scan(scan_pdf())
