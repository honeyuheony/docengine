"""txt·html·md·csv를 LibreOffice 조판으로 쪽 보기까지 낸다(mission-16 계약 C2).

REQ-ENG-065는 requirements.yaml에 없어 가장 가까운 REQ-ENG-041(조판 백엔드)·044(csv 인쇄 보기)·046(LibreOffice 격리)·047(조판 실패)·062(html 외부 자원)를 따른다.
실제 LibreOffice 실행 시험은 test_req_eng_041과 같이 DOCENGINE_TEST_LO_COMMAND가 있을 때만 돈다.
"""

import http.server
import json
import os
import shlex
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from docengine import api
from docengine.engines.render import LibreOfficeBackend
from docengine.errors import WarningCode
from docengine.model import Canonical, GlyphRun, Kind, iter_draw_items
from docengine.model.traverse import invariant_problems, iter_all_elements
from docengine.server.outputs import canonical_view_signature

REAL_COMMAND = os.environ.get("DOCENGINE_TEST_LO_COMMAND")
needs_real_libreoffice = pytest.mark.skipif(
    not REAL_COMMAND, reason="DOCENGINE_TEST_LO_COMMAND가 있을 때만 실제 LibreOffice로 돈다"
)
LO_SHORT_VERSION = "26.2"

_KOREAN_TXT = "첫 문단 첫 줄입니다.\n둘째 줄도 같은 문단입니다.\n\n둘째 문단은 cp949로 저장했습니다.\n"
_CSV = b'name,code,day,formula\n"Kim",007,2024-01-02,=1+1\n'
_MD = "# 머리 제목\n\n본문 문단입니다.\n\n| 열 | 값 |\n|---|---|\n| 가 | 나 |\n"
_HTML = "<!doctype html><html><head><meta charset='utf-8'><title>t</title></head><body><h1>머리</h1><p>본문 문단입니다.</p><table><tr><th>열</th><td>값</td></tr></table></body></html>"
_SAMPLES: dict[str, tuple[str, bytes]] = {
    "txt": ("a.txt", _KOREAN_TXT.encode("utf-8")),
    "html": ("a.html", _HTML.encode("utf-8")),
    "md": ("a.md", _MD.encode("utf-8")),
    "csv": ("a.csv", _CSV),
}


def _pdf_with_lo_producer() -> bytes:
    """글줄 하나와 Producer(LibreOffice 26.2.6.3)를 가진 한 쪽 PDF."""
    stream = b"BT /F1 12 Tf 72 720 Td (fake) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Producer (LibreOffice 26.2.6.3) >>",
    ]
    body = b"%PDF-1.4\n"
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n".encode() + content + b"\nendobj\n"
    xref = len(body)
    body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    body += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    body += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return body


def _fake_soffice(folder: Path, *, fail_convert: bool = False) -> tuple[str, Path]:
    """--outdir 호출마다 인자를 기록하고 고정 PDF를 쓰거나(fail_convert면) 종료 코드 1로 끝나는 soffice."""
    pdf_path = folder / "out.pdf"
    pdf_path.write_bytes(_pdf_with_lo_producer())
    log_path = folder / "calls.jsonl"
    script = folder / "fake_soffice.py"
    script.write_text(
        "import json, pathlib, shutil, sys\n"
        "args = sys.argv[1:]\n"
        f"with open({str(log_path)!r}, 'a', encoding='utf-8') as log:\n"
        "    log.write(json.dumps(args) + '\\n')\n"
        f"if {fail_convert!r}:\n"
        "    raise SystemExit(1)\n"
        "out = pathlib.Path(args[args.index('--outdir') + 1]); out.mkdir(parents=True, exist_ok=True)\n"
        f"shutil.copy({str(pdf_path)!r}, out / 'input.pdf')\n",
        encoding="utf-8",
    )
    return shlex.join([sys.executable, str(script)]), log_path


def _calls(log_path: Path) -> list[list[str]]:
    if not log_path.is_file():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in (
        "DOCENGINE_SOFFICE_COMMAND",
        "DOCENGINE_OFFICE_NODE_URL",
        "DOCENGINE_COMMERCIAL_RENDER_COMMAND",
        "DOCENGINE_RENDER_ORDER",
        "DOCENGINE_OFFICE_RENDERER",
        "DOCENGINE_FONT_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.fixture
def real_libreoffice(clean_environment: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    assert REAL_COMMAND is not None
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", REAL_COMMAND)
    return clean_environment


def _parse_with_package(name: str, data: bytes) -> tuple[Canonical, dict[str, bytes]]:
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(data, filename=name, images=images)
    return canonical, dict(api.build_package(canonical, images))


def _span_texts(files: dict[str, bytes]) -> list[str]:
    """글 층 span은 글자 묶음 단위로 나뉘므로 같은 요소(eid)의 span을 차례대로 이어 요소별 글로 돌려준다."""
    joined: dict[str, str] = {}
    for name, content in sorted(files.items()):
        if name.startswith("text/"):
            for span in json.loads(content)["spans"]:
                joined[span["eid"]] = joined.get(span["eid"], "") + span["text"]
    return list(joined.values())


def _drawn_text(canonical: Canonical) -> str:
    """쪽 모델에 실제로 그려진 글자를 공백 없이 잇는다. 글 층(text/*.json)은 정본 글로 만들어 조판 결과를 보지 못한다."""
    drawn = "".join(
        item.text
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    )
    return "".join(drawn.split())


def _warning_codes(canonical: Canonical) -> list[WarningCode]:
    return [warning.code for warning in canonical.warnings]


@pytest.mark.parametrize("fmt", ["txt", "html", "md", "csv"])
def test_req_eng_065_package_has_page_svg_and_text_layer_with_layout_backend(
    fmt: str, tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    command = REAL_COMMAND or _fake_soffice(tmp_path)[0]
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", command)
    name, data = _SAMPLES[fmt]
    canonical, files = _parse_with_package(name, data)
    assert "pages/0001.svg" in files
    assert "text/0001.json" in files
    assert [info.name for info in canonical.engine_log.engines if info.role.value == "layout_backend"] == [
        "libreoffice"
    ]
    assert invariant_problems(canonical) == []
    if fmt == "csv":
        assert "flow.html" in files and "flow.css" in files
        assert canonical_view_signature(canonical) == f"pm1:vo1:fl2:lo{LO_SHORT_VERSION}"
    else:
        assert "flow.html" not in files and "flow.css" not in files
        assert canonical_view_signature(canonical) == f"pm1:vo1:lo{LO_SHORT_VERSION}"


@needs_real_libreoffice
def test_req_eng_065_txt_in_cp949_reaches_libreoffice_as_the_engine_decoded_text(
    real_libreoffice: pytest.MonkeyPatch,
) -> None:
    canonical, files = _parse_with_package("a.txt", _KOREAN_TXT.encode("cp949"))
    paragraphs = [element for element in canonical.document.body if element.kind is Kind.PARAGRAPH]
    assert [element.text for element in paragraphs] == [
        "첫 문단 첫 줄입니다.\n둘째 줄도 같은 문단입니다.",
        "둘째 문단은 cp949로 저장했습니다.",
    ]
    assert all(element.anchors and element.anchors[0].page == 1 for element in paragraphs)
    assert "둘째 문단은 cp949로 저장했습니다." in _span_texts(files)
    drawn = _drawn_text(canonical)
    assert "첫문단첫줄입니다.둘째줄도같은문단입니다." in drawn
    assert "둘째문단은cp949로저장했습니다." in drawn
    assert invariant_problems(canonical) == []
    assert WarningCode.LINK_UNRESOLVED not in _warning_codes(canonical)


@needs_real_libreoffice
@pytest.mark.parametrize("fmt", ["html", "md"])
def test_req_eng_065_html_and_md_blocks_link_to_page_text(fmt: str, real_libreoffice: pytest.MonkeyPatch) -> None:
    name, data = _SAMPLES[fmt]
    canonical, files = _parse_with_package(name, data)
    linked = {
        element.text
        for element in iter_all_elements(canonical.document)
        if element.text and element.kind in (Kind.HEADING, Kind.PARAGRAPH, Kind.TABLE_CELL) and element.anchors
    }
    heading = "머리 제목" if fmt == "md" else "머리"
    assert {heading, "본문 문단입니다.", "열", "값"} <= linked
    assert "본문 문단입니다." in _span_texts(files)
    assert f"{heading.replace(' ', '')}본문문단입니다." in _drawn_text(canonical)
    assert invariant_problems(canonical) == []
    assert WarningCode.LINK_UNRESOLVED not in _warning_codes(canonical)


@needs_real_libreoffice
@pytest.mark.parametrize(
    ("name", "source"),
    [
        (
            "a.html",
            "<ul><li><a href='https://example.com/a'>첫 항목 링크</a></li><li>둘째 <a href='https://example.com/b'>항목</a></li></ul>",
        ),
        ("a.md", "- [첫 항목 링크](https://example.com/a)\n- 둘째 [항목](https://example.com/b)\n"),
    ],
)
def test_req_eng_065_link_inside_list_item_does_not_leave_link_unresolved(
    name: str, source: str, real_libreoffice: pytest.MonkeyPatch
) -> None:
    canonical, files = _parse_with_package(name, source.encode("utf-8"))
    items = [
        element
        for element in iter_all_elements(canonical.document)
        if element.kind in (Kind.LIST_ITEM, Kind.PARAGRAPH) and element.text
    ]
    assert [element.text for element in items] == ["첫 항목 링크", "둘째 항목"]
    assert all(element.anchors for element in items)
    assert set(_span_texts(files)) == {"첫 항목 링크", "둘째 항목"}
    assert "첫항목링크" in _drawn_text(canonical) and "둘째항목" in _drawn_text(canonical)
    assert invariant_problems(canonical) == []
    assert _warning_codes(canonical) == []


@needs_real_libreoffice
@pytest.mark.parametrize(
    ("name", "source"),
    [
        ("a.html", "<p>앞에 놓인 글 <a href='https://example.com/a'>헌법 조문</a> 뒤에 놓인 글</p>"),
        ("a.md", "앞에 놓인 글 [헌법 조문](https://example.com/a) 뒤에 놓인 글\n"),
    ],
)
def test_req_eng_065_link_element_is_located_inside_its_paragraph(
    name: str, source: str, real_libreoffice: pytest.MonkeyPatch
) -> None:
    canonical, _ = _parse_with_package(name, source.encode("utf-8"))
    elements = list(iter_all_elements(canonical.document))
    paragraph = next(element for element in elements if element.kind is Kind.PARAGRAPH)
    link = next(element for element in elements if element.kind is Kind.LINK)
    assert link.text == "헌법 조문"
    # 글자 조각의 소유 요소는 부모 문단 하나라 링크는 glyph_map 없이 상자(anchors)만 가진다.
    assert link.glyph_map == ()
    assert invariant_problems(canonical) == []
    paragraph_boxes, link_boxes = api.locate(canonical, paragraph.id), api.locate(canonical, link.id)
    assert (len(paragraph_boxes), len(link_boxes)) == (1, 1)
    (paragraph_page, paragraph_box), (link_page, link_box) = paragraph_boxes[0], link_boxes[0]
    assert paragraph_page == link_page == 1
    assert paragraph_box[0] < link_box[0] < link_box[2] < paragraph_box[2]
    assert paragraph_box[1] <= link_box[1] and link_box[3] <= paragraph_box[3]


@needs_real_libreoffice
def test_req_eng_065_csv_print_page_shows_original_strings_and_keeps_sheet_flow(
    real_libreoffice: pytest.MonkeyPatch,
) -> None:
    canonical, files = _parse_with_package("a.csv", _CSV)
    printed = {
        item.text.strip()
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    }
    linked = {
        element.text
        for element in iter_all_elements(canonical.document)
        if element.kind is Kind.TABLE_CELL and element.anchors and element.glyph_map
    }
    # Calc가 값으로 읽으면 007은 7, =1+1은 2, 2024-01-02는 날짜 서식이 되어 원문 칸과 잇지 못한다.
    assert {"Kim", "007", "2024-01-02", "=1+1"} <= printed
    assert linked == {"name", "code", "day", "formula", "Kim", "007", "2024-01-02", "=1+1"}
    assert canonical.grids is not None and canonical.grids[0].name == "Sheet1"
    assert invariant_problems(canonical) == []
    assert b"007" in files["flow.html"]


class _RecordingHandler(http.server.BaseHTTPRequestHandler):
    requests: list[tuple[str, str]] = []  # noqa: RUF012

    def _record(self) -> None:
        type(self).requests.append((self.command, self.path))
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = do_OPTIONS = do_POST = do_PROPFIND = _record

    def log_message(self, *_: object) -> None:
        pass


class _CountingServer(http.server.ThreadingHTTPServer):
    connections = 0

    def verify_request(self, request: object, client_address: object) -> bool:
        type(self).connections += 1
        return True


@pytest.fixture
def recording_server() -> Iterator[tuple[int, type[_RecordingHandler], type[_CountingServer]]]:
    _RecordingHandler.requests = []
    _CountingServer.connections = 0
    server = _CountingServer(("127.0.0.1", 0), _RecordingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1], _RecordingHandler, _CountingServer
    server.shutdown()
    thread.join()


def _active_html(port: int) -> bytes:
    base = f"http://127.0.0.1:{port}"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<link rel="stylesheet" href="{base}/link.css">
<script src="{base}/script.js"></script>
<script>document.write("SCRIPT-RAN");</script>
<style>@import url("{base}/import.css"); body {{ background: url("{base}/style.png"); }}</style>
</head><body><h1>머리</h1><p style="background:url('{base}/inline.png')">본문 문단입니다.</p>
<p><img src="{base}/img.png" alt="그림"></p><iframe src="{base}/frame.html"></iframe>
<object data="{base}/object.bin"></object><embed src="{base}/embed.bin"></body></html>""".encode()


def _active_md(port: int) -> bytes:
    base = f"http://127.0.0.1:{port}"
    return (
        f'# 머리\n\n본문 문단입니다.\n\n<link rel="stylesheet" href="{base}/md-link.css">\n\n'
        f'<script src="{base}/md-script.js"></script>\n\n![그림]({base}/md-img.png)\n'
    ).encode()


def _host_network_command() -> str:
    """실제 명령의 --network none을 host로 바꿔 컨테이너 안 LibreOffice가 이 시험의 127.0.0.1 서버에 닿게 한다."""
    assert REAL_COMMAND is not None
    command = REAL_COMMAND.replace("--network none", "--network host")
    assert "docker" not in command or "--network host" in command
    return command


@needs_real_libreoffice
def test_req_eng_065_libreoffice_fetches_stylesheet_of_raw_html_when_network_is_reachable(
    recording_server: tuple[int, type[_RecordingHandler], type[_CountingServer]],
) -> None:
    port, handler, _ = recording_server
    LibreOfficeBackend(_host_network_command(), disabled=False).render(_active_html(port), ".html", None, 120.0)
    assert ("GET", "/link.css") in handler.requests


@needs_real_libreoffice
@pytest.mark.parametrize(("name", "build"), [("a.html", _active_html), ("a.md", _active_md)])
def test_req_eng_065_conversion_runs_no_script_and_requests_no_external_address(
    name: str,
    build: Callable[[int], bytes],
    recording_server: tuple[int, type[_RecordingHandler], type[_CountingServer]],
    clean_environment: pytest.MonkeyPatch,
) -> None:
    port, handler, server = recording_server
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", _host_network_command())
    canonical, files = _parse_with_package(name, build(port))
    assert "pages/0001.svg" in files
    drawn = _drawn_text(canonical)
    assert "본문문단입니다." in drawn
    assert "SCRIPT-RAN" not in drawn
    assert invariant_problems(canonical) == []
    assert handler.requests == []
    assert server.connections == 0


@needs_real_libreoffice
def test_req_eng_065_html_converts_under_network_none_command(real_libreoffice: pytest.MonkeyPatch) -> None:
    assert REAL_COMMAND is not None and ("docker" not in REAL_COMMAND or "--network none" in REAL_COMMAND)
    canonical, files = _parse_with_package("a.html", _active_html(9))
    assert "pages/0001.svg" in files
    assert WarningCode.RENDER_DEGRADED not in _warning_codes(canonical)


@pytest.mark.parametrize("fmt", ["txt", "html", "md", "csv"])
@pytest.mark.parametrize("setting", ["renderer_none", "soffice_missing"])
def test_req_eng_065_without_any_backend_keeps_flow_view_and_adds_no_warning(
    fmt: str, setting: str, tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    command, log_path = _fake_soffice(tmp_path)
    if setting == "renderer_none":
        clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", command)
        clean_environment.setenv("DOCENGINE_OFFICE_RENDERER", "none")
    else:
        clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(tmp_path / "missing" / "soffice"))
    name, data = _SAMPLES[fmt]
    canonical, files = _parse_with_package(name, data)
    assert _warning_codes(canonical) == []
    assert "flow.html" in files and "pages/0001.svg" not in files
    assert canonical_view_signature(canonical) == "pm1:vo1:fl2"
    assert _calls(log_path) == []


@pytest.mark.parametrize("fmt", ["txt", "html", "md", "csv"])
def test_req_eng_065_failing_backend_keeps_flow_view_and_warns_render_degraded(
    fmt: str, tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    command, log_path = _fake_soffice(tmp_path, fail_convert=True)
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", command)
    name, data = _SAMPLES[fmt]
    canonical, files = _parse_with_package(name, data)
    assert _warning_codes(canonical) == [WarningCode.RENDER_DEGRADED]
    assert "flow.html" in files and "pages/0001.svg" not in files
    assert len(_calls(log_path)) == 1
