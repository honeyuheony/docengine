"""REQ-ENG-041·042·043·046·047, REQ-LINK-009: 조판 백엔드 인터페이스, 대체 경로, 쪽 모델과 문서 모델 연결.

LibreOffice가 없는 환경에서도 도는 시험은 가짜 백엔드(스크립트, 모의 HTTP 서버)로 검증한다.
실제 LibreOffice 실행 시험은 DOCENGINE_TEST_LO_COMMAND가 있을 때만 돈다. 그 값은 DOCENGINE_SOFFICE_COMMAND와 같은 틀이다.
"""

import http.server
import io
import json
import os
import re
import stat
import sys
import threading
import time
import unicodedata
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import jsonschema
import pytest
from docx_table_fixture import FLOATING, document_part, table, table_docx, table_row
from pptx_text_fixture import paragraph, part, pptx, run, text_box

from docengine import api
from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.detect import Detection
from docengine.engines.docx import DocxEngine
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, Limits
from docengine.engines.render import (
    CommercialBackend,
    LibreOfficeBackend,
    OfficeNodeBackend,
    RenderBackend,
    RenderFailed,
    backends_for,
    render_first_working,
)
from docengine.engines.render.converted import ConvertedEngine
from docengine.engines.render.pages import _PAGE_TOKEN, _TextPool, visible_symbols
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import DECORATION, Canonical, Element, FontClass, FormatCode, GlyphRun, IdStability, Kind, Method
from docengine.model.serialize import from_json, merge, split
from docengine.model.traverse import invariant_problems, iter_all_elements
from docengine.view.text_layer import model_page_text

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "spec" / "canonical.schema.json"
REAL_COMMAND = os.environ.get("DOCENGINE_TEST_LO_COMMAND")
needs_real_libreoffice = pytest.mark.skipif(
    not REAL_COMMAND, reason="DOCENGINE_TEST_LO_COMMAND가 있을 때만 실제 LibreOffice로 돈다"
)


def _pdf(lines: list[str]) -> bytes:
    """글줄마다 글자를 그린 한 쪽짜리 PDF를 만든다."""
    return _pdf_from_content(
        "".join(f"BT /F1 12 Tf 72 {720 - 20 * index} Td ({line}) Tj ET\n" for index, line in enumerate(lines)).encode()
    )


def _pdf_from_content(text: bytes) -> bytes:
    """내용 스트림 하나로 된 한 쪽짜리 PDF. 글꼴은 /F1(Helvetica)과 /F2(Helvetica-Oblique)다."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 7 0 R >> >> >>",
        b"<< /Length " + str(len(text)).encode() + b" >>\nstream\n" + text + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Producer (LibreOffice 26.2.6.3) >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        b"trailer\n<< /Size "
        + str(len(objects) + 1).encode()
        + b" /Root 1 0 R /Info 6 0 R >>\nstartxref\n"
        + str(xref).encode()
        + b"\n%%EOF\n"
    )
    return bytes(out)


def _docx(paragraphs: list[str]) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="r1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        archive.writestr("word/document.xml", f"<w:document {W_NS}><w:body>{body}</w:body></w:document>")
    return buffer.getvalue()


def _fake_soffice(folder: Path, pdf: bytes | None = None, exit_code: int = 0, sleep: float = 0.0) -> Path:
    """LibreOffice처럼 --outdir에 input.<형식>을 쓰는 가짜 명령. 받은 인자는 args.txt에 남긴다."""
    payload = folder / "payload.pdf"
    if pdf is not None:
        payload.write_bytes(pdf)
    script = folder / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, shutil, sys, time\n"
        f"pathlib.Path({str(folder / 'args.txt')!r}).write_text(chr(10).join(sys.argv[1:]))\n"
        f"time.sleep({sleep})\n"
        f"sys.exit({exit_code}) if {exit_code} else None\n"
        "out = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1]); out.mkdir(parents=True, exist_ok=True)\n"
        f"pathlib.Path({str(payload)!r}).exists() and shutil.copy({str(payload)!r}, out / 'input.pdf')\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


@pytest.fixture
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in (
        "DOCENGINE_SOFFICE_COMMAND",
        "DOCENGINE_OFFICE_NODE_URL",
        "DOCENGINE_COMMERCIAL_RENDER_COMMAND",
        "DOCENGINE_RENDER_ORDER",
        "DOCENGINE_RENDER_ORDER_DOCX",
        "DOCENGINE_FONT_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


class _OfficeNode(http.server.BaseHTTPRequestHandler):
    pdf = b""
    received: list[tuple[bytes, str | None]] = []  # noqa: RUF012

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).received.append((body, self.headers.get("X-Docengine-Extension")))
        self.send_response(200)
        self.send_header("X-Render-Version", "16.0")
        self.end_headers()
        self.wfile.write(type(self).pdf)

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def office_node() -> Iterator[str]:
    _OfficeNode.pdf = _pdf(["node"])
    _OfficeNode.received = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _OfficeNode)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/render"
    server.shutdown()
    thread.join()


def test_req_eng_041_three_backends_pass_the_same_interface(
    tmp_path: Path, office_node: str, clean_environment: pytest.MonkeyPatch
) -> None:
    (tmp_path / "lo").mkdir()
    commercial = tmp_path / "commercial.py"
    commercial.write_text(
        f"#!{sys.executable}\nimport shutil, sys\nopen(sys.argv[2], 'wb').write(open({str(tmp_path / 'expected.pdf')!r}, 'rb').read())\n"
    )
    commercial.chmod(0o755)
    (tmp_path / "expected.pdf").write_bytes(_pdf(["commercial"]))
    backends: list[RenderBackend] = [
        LibreOfficeBackend(str(_fake_soffice(tmp_path / "lo", _pdf(["lo"])))),
        OfficeNodeBackend(office_node),
        CommercialBackend(f"{commercial} {{input}} {{output}}"),
    ]
    assert [backend.name for backend in backends] == ["libreoffice", "office_node", "commercial"]
    for backend in backends:
        assert backend.available() is True
        output = backend.render(b"source", ".docx", None, 30.0)
        assert output.pdf.startswith(b"%PDF-")
        assert output.backend == backend.name
        assert output.version
    assert _OfficeNode.received == [(b"source", ".docx")]


@pytest.mark.parametrize(
    "backend",
    [
        LibreOfficeBackend("/nonexistent/soffice"),
        OfficeNodeBackend("http://127.0.0.1:9/none"),
        CommercialBackend("/nonexistent/render {input} {output}"),
        OfficeNodeBackend(""),
        CommercialBackend(""),
    ],
    ids=["lo", "node", "commercial", "node-unset", "commercial-unset"],
)
def test_req_eng_041_backend_failure_raises_render_failed(
    backend: RenderBackend, clean_environment: pytest.MonkeyPatch
) -> None:
    with pytest.raises(RenderFailed):
        backend.render(b"source", ".docx", None, 5.0)


def test_req_eng_042_order_comes_from_environment_and_libreoffice_stays_last(
    clean_environment: pytest.MonkeyPatch,
) -> None:
    assert [b.name for b in backends_for(FormatCode.DOCX)] == ["libreoffice"]
    clean_environment.setenv("DOCENGINE_RENDER_ORDER", "libreoffice,office_node")
    assert [b.name for b in backends_for(FormatCode.DOCX)] == ["office_node", "libreoffice"]
    clean_environment.setenv("DOCENGINE_RENDER_ORDER_DOCX", "commercial,office_node")
    assert [b.name for b in backends_for(FormatCode.DOCX)] == ["commercial", "office_node", "libreoffice"]
    assert [b.name for b in backends_for(FormatCode.PPTX)] == ["office_node", "libreoffice"]


def test_req_eng_042_failed_backend_falls_through_to_next(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    failing = CommercialBackend("/nonexistent/render {input} {output}")
    working = LibreOfficeBackend(str(_fake_soffice(tmp_path, _pdf(["lo"]))))
    output, failures = render_first_working([failing, working], b"x", ".docx", 30.0)
    assert output is not None and output.backend == "libreoffice"
    assert len(failures) == 1 and failures[0].startswith("commercial:")


def test_req_eng_042_non_pdf_output_counts_as_failure(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    backend = LibreOfficeBackend(str(_fake_soffice(tmp_path, b"not a pdf")))
    output, failures = render_first_working([backend], b"x", ".docx", 30.0)
    assert output is None and "PDF가 아니다" in failures[0]


def test_req_eng_046_libreoffice_runs_with_new_profile_macros_off_and_time_limit(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    profile_copy = tmp_path / "profile.xcu"
    script = tmp_path / "fake"
    script.write_text(
        f"#!{sys.executable}\nimport pathlib, shutil, sys\n"
        "arg = next(a for a in sys.argv if a.startswith('-env:UserInstallation='))\n"
        "profile = pathlib.Path(arg.split('file://', 1)[1])\n"
        f"shutil.copy(profile / 'user' / 'registrymodifications.xcu', {str(profile_copy)!r})\n"
        f"pathlib.Path({str(tmp_path / 'profiles.txt')!r}).open('a').write(str(profile) + chr(10))\n"
        "sys.exit(3)\n"
    )
    script.chmod(0o755)
    backend = LibreOfficeBackend(str(script))
    for _ in range(2):
        with pytest.raises(RenderFailed):
            backend.render(b"x", ".docx", None, 30.0)
    settings = profile_copy.read_text("utf-8")
    assert 'MacroSecurityLevel" oor:op="fuse"><value>3' in settings
    assert 'DisableMacrosExecution" oor:op="fuse"><value>true' in settings
    profiles = (tmp_path / "profiles.txt").read_text().split()
    assert len(set(profiles)) == 2 and not any(Path(profile).exists() for profile in profiles)


def test_req_eng_046_time_limit_ends_stuck_process(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    backend = CommercialBackend(f"{_fake_soffice(tmp_path, _pdf(['x']), sleep=30)} --outdir {tmp_path}/out")
    with pytest.raises(RenderFailed, match="시간 상한"):
        backend.render(b"x", ".docx", None, 1.0)


def test_req_eng_046_command_template_fills_container_placeholders(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    backend = LibreOfficeBackend(
        "docker run --rm --network none --user {uid}:{gid} -v {workdir}:{workdir} image timeout {timeout} soffice"
    )
    line = backend.command_line(tmp_path, 60.0, "pdf", "input.docx")
    assert line[:6] == ["docker", "run", "--rm", "--network", "none", "--user"]
    assert line[6] == f"{os.getuid()}:{os.getgid()}"
    assert f"{tmp_path}:{tmp_path}" in line
    assert "60" in line
    assert line[-1] == str(tmp_path / "input.docx")
    assert "--headless" in line and f"-env:UserInstallation={(tmp_path / 'profile').as_uri()}" in line


def test_req_eng_047_all_backends_failing_keeps_document_model_with_warning(
    clean_environment: pytest.MonkeyPatch,
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    canonical = api.parse(_docx(["본문 글"]), filename="a.docx")
    assert canonical.pages == ()
    assert [element.text for element in iter_all_elements(canonical.document)] == ["본문 글"]
    assert [warning.code for warning in canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert all(info.role.value != "layout_backend" for info in canonical.engine_log.engines)


def test_req_eng_042_fallback_warning_when_first_backend_fails(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_RENDER_ORDER", "commercial")
    clean_environment.setenv("DOCENGINE_COMMERCIAL_RENDER_COMMAND", "/nonexistent/render {input} {output}")
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello world"]))))
    canonical = api.parse(_docx(["Hello world"]), filename="a.docx")
    assert len(canonical.pages or ()) == 1
    assert WarningCode.RENDER_FALLBACK in [warning.code for warning in canonical.warnings]


def test_req_eng_043_page_runs_link_to_document_elements(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    clean_environment.setenv(
        "DOCENGINE_SOFFICE_COMMAND",
        str(_fake_soffice(tmp_path, _pdf(["First paragraph", "Second paragraph here", "* "]))),
    )
    canonical = api.parse(_docx(["First paragraph", "Second paragraph here"]), filename="a.docx")
    assert invariant_problems(canonical) == []
    assert canonical.metadata.page_count == 1
    pages = canonical.pages or ()
    runs = [item for page in pages for item in page.items if isinstance(item, GlyphRun)]
    owners = {run.text.strip(): run.element for run in runs}
    body = {element.text: element for element in iter_all_elements(canonical.document)}
    assert owners["First paragraph"] == body["First paragraph"].id
    assert owners["Second paragraph here"] == body["Second paragraph here"].id
    # 문서 모델에 없는 글(글머리표 등)은 장식이다.
    assert owners["*"] == DECORATION
    element = body["Second paragraph here"]
    assert element.anchors and element.anchors[0].page == 1
    assert {entry.run for entry in element.glyph_map} == {
        owners_run.id for owners_run in runs if owners_run.element == element.id
    }
    backends = [info for info in canonical.engine_log.engines if info.role.value == "layout_backend"]
    assert [(info.name, info.version) for info in backends] == [("libreoffice", "26.2.6.3")]


def test_req_eng_043_runs_on_one_line_make_one_line_box(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    # 「First paragraph」 한 줄을 보통·기울임 두 글꼴로 나눠 그리고, 「second line」은 다음 줄에 둔다.
    pdf = _pdf_from_content(
        b"BT /F1 12 Tf 72 720 Td (First ) Tj ET\nBT /F2 12 Tf 104 720 Td (paragraph) Tj ET\n"
        b"BT /F1 12 Tf 72 700 Td (second line) Tj ET\n"
    )
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, pdf)))
    canonical = api.parse(_docx(["First paragraph second line"]), filename="a.docx")
    runs = [item for page in canonical.pages or () for item in page.items if isinstance(item, GlyphRun)]
    assert len({run.id for run in runs if run.baseline_y == runs[0].baseline_y}) == 2
    element = next(e for e in iter_all_elements(canonical.document) if e.text == "First paragraph second line")
    boxes = element.anchors[0].boxes
    assert len(boxes) == 2
    first, second = sorted(boxes, key=lambda box: box[1])
    assert first[0] == pytest.approx(72, abs=1) and first[2] > 104 + 40
    assert second[1] > first[1]


def _docx_with_list_item(item: str, paragraph: str) -> bytes:
    numbering = (
        f'<w:numbering {W_NS}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    )
    body = (
        f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>{item}</w:t></w:r></w:p>'
        f"<w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>"
    )
    source = zipfile.ZipFile(io.BytesIO(_docx(["x"])))
    out = io.BytesIO()
    with source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            if name == "word/document.xml":
                content = f"<w:document {W_NS}><w:body>{body}</w:body></w:document>".encode()
            target.writestr(name, content)
        target.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="n1" Type="{REL}/numbering" Target="numbering.xml"/></Relationships>',
        )
        target.writestr("word/numbering.xml", numbering)
    return out.getvalue()


def test_req_view_010_text_layer_holds_list_item_text(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    clean_environment.setenv(
        "DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["1. Listed words", "Plain words"])))
    )
    canonical = api.parse(_docx_with_list_item("Listed words", "Plain words"), filename="a.docx")
    kinds = {element.text: element.kind for element in iter_all_elements(canonical.document) if element.text}
    assert kinds == {"Listed words": Kind.LIST_ITEM, "Plain words": Kind.PARAGRAPH}
    assert model_page_text(canonical, 1).split("\n") == ["Listed words", "Plain words"]


def _docx_with_font(font: str, text: str) -> bytes:
    run = f'<w:r><w:rPr><w:rFonts w:ascii="{font}"/></w:rPr><w:t>{text}</w:t></w:r>'
    source = zipfile.ZipFile(io.BytesIO(_docx(["x"])))
    out = io.BytesIO()
    with source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            target.writestr(
                name,
                source.read(name)
                if name != "word/document.xml"
                else f"<w:document {W_NS}><w:body><w:p>{run}</w:p></w:body></w:document>",
            )
    return out.getvalue()


def test_req_font_001_unknown_font_warns_unmapped_and_general_substitute_warns_substituted(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello"]))))
    canonical = api.parse(_docx_with_font("Totally Unknown Font", "Hello"), filename="a.docx")
    codes = [warning.code for warning in canonical.warnings]
    assert WarningCode.FONT_UNMAPPED in codes
    assert WarningCode.FONT_SUBSTITUTED in codes


def test_req_font_004_original_font_used_in_layout_does_not_warn(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 합성 PDF는 Helvetica로 그린다. 표에서 Helvetica는 원본이다.
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello"]))))
    canonical = api.parse(_docx_with_font("Helvetica", "Hello"), filename="a.docx")
    assert [warning.code for warning in canonical.warnings] == []
    assert [(usage.original, usage.used, usage.substitution.value) for usage in canonical.fonts] == [
        ("Helvetica", "Helvetica", "original")
    ]


def test_req_font_004_font_usage_record_round_trips_and_old_canonical_still_loads(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello"]))))
    canonical = api.parse(_docx_with_font("맑은 고딕", "Hello"), filename="a.docx")
    assert [(usage.original, usage.substitution.value) for usage in canonical.fonts] == [("맑은 고딕", "general")]
    text = api.to_json(canonical)
    jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text("utf-8"))).validate(json.loads(text))
    assert from_json(text).fonts == canonical.fonts
    document_part, page_part = split(canonical)
    assert merge(document_part, page_part).fonts == canonical.fonts
    old = json.loads(text)
    del old["fonts"]
    assert from_json(json.dumps(old)).fonts == ()


def test_req_font_004_without_layout_no_record_is_written(clean_environment: pytest.MonkeyPatch) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    canonical = api.parse(_docx_with_font("맑은 고딕", "Hello"), filename="a.docx")
    assert canonical.fonts == ()
    assert "fonts" not in json.loads(api.to_json(canonical))


def _xlsx(print_area: bool) -> bytes:
    defined = (
        '<definedNames><definedName name="_xlnm.Print_Area" localSheetId="0">S!$A$1:$A$1</definedName></definedNames>'
        if print_area
        else ""
    )
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="r1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/workbook.xml",
            f'<workbook {ns}><sheets><sheet name="S" sheetId="1" r:id="r1"/></sheets>{defined}</workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="r1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet {ns}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Hello</t></is></c></row></sheetData></worksheet>',
        )
    return buffer.getvalue()


def test_req_eng_044_print_area_makes_print_view_and_keeps_grid(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello"]))))
    canonical = api.parse(_xlsx(True), filename="a.xlsx")
    assert canonical.grids is not None and canonical.grids[0].cells[0].display == "Hello"
    assert len(canonical.pages or ()) == 1
    runs = [item for page in canonical.pages or () for item in page.items if isinstance(item, GlyphRun)]
    assert [run.element for run in runs] == ["S!A1"]


def test_req_eng_044_cells_outside_print_area_do_not_warn_unresolved(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Not this cell"]))))
    canonical = api.parse(_xlsx(True), filename="a.xlsx")
    assert WarningCode.LINK_UNRESOLVED not in [warning.code for warning in canonical.warnings]


def test_req_eng_044_without_print_area_backend_is_not_called(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello"]))))
    canonical = api.parse(_xlsx(False), filename="a.xlsx")
    assert canonical.pages is None or canonical.pages == ()
    assert not (tmp_path / "args.txt").exists()


def test_req_eng_044_ods_print_range_makes_print_view(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello"]))))
    ns = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    content = f'<office:document-content {ns}><office:body><office:spreadsheet><table:table table:name="S" table:print-ranges="S.A1:S.A1"><table:table-row><table:table-cell office:value-type="string"><text:p>Hello</text:p></table:table-cell></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet", zipfile.ZIP_STORED)
        archive.writestr("content.xml", content)
    canonical = api.parse(buffer.getvalue(), filename="a.ods")
    assert len(canonical.pages or ()) == 1 and canonical.grids


def test_req_eng_043_private_use_bullet_becomes_visible_character_with_same_length() -> None:
    run = GlyphRun(
        "r",
        DECORATION,
        "\uf0b7 ",
        (1.0, 2.0),
        3.0,
        "Symbol",
        FontClass.SERIF,
        10.0,
        False,
        False,
        "#000000",
        100.0,
        0.0,
    )
    shown = visible_symbols(run)
    assert shown.text == "• " and len(shown.text) == len(shown.x)
    assert visible_symbols(replace(run, text="ab")).text == "ab"


def test_req_link_009_unmatched_element_gets_link_unresolved(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Only this line"]))))
    canonical = api.parse(_docx(["Only this line", "Missing from layout"]), filename="a.docx")
    unresolved = [warning for warning in canonical.warnings if warning.code is WarningCode.LINK_UNRESOLVED]
    missing = next(
        element for element in iter_all_elements(canonical.document) if element.text == "Missing from layout"
    )
    assert [warning.source_address for warning in unresolved] == [missing.id]


def test_req_link_009_repeated_words_link_in_order(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["True", "False", "True"]))))
    canonical = api.parse(_docx(["True", "False", "True"]), filename="a.docx")
    runs = [item for page in canonical.pages or () for item in page.items if isinstance(item, GlyphRun)]
    ids = [element.id for element in iter_all_elements(canonical.document)]
    assert [run.element for run in runs] == ids
    assert not canonical.warnings


def test_req_eng_043_layout_pdf_skips_picture_text_check(tmp_path: Path, clean_environment: pytest.MonkeyPatch) -> None:
    # 조판 PDF의 그림 속 글은 OCR하지 않으므로(_no_ocr) 쪽마다 그림과 글자 겹침을 셀 까닭이 없다.
    from docengine.engines.pdf import engine as pdf_engine

    calls: list[int] = []
    clean_environment.setattr(pdf_engine, "pictures_to_read", lambda *_args: calls.append(1) or [])
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(["Hello world"]))))
    pages: list[object] = []
    ctx = EngineContext(Detection(FormatCode.DOCX), LimitGuard(DEFAULT_LIMITS[FormatCode.DOCX]), pages.append)
    DocxEngine().parse(_docx(["Hello world"]), EngineOptions(), ctx)
    assert len(pages) == 1
    assert calls == []


def test_req_link_009_decomposed_text_keeps_later_words_on_their_element(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 「café」를 e와 결합 악센트(U+0301)로 저장했다. 정규화하면 한 글자가 줄어도 뒤 요소의 글자 대응이 밀리면 안 된다.
    # 쪽에서 「menu」가 차례 밖에 있어 문서 글 전체 검색으로 찾게 한다.
    pdf = _pdf_from_content(
        b"BT /F1 12 Tf 72 720 Td (Second paragraph here) Tj ET\nBT /F1 12 Tf 72 700 Td (menu) Tj ET\n"
    )
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, pdf)))
    canonical = api.parse(_docx(["café", "menu", "Second paragraph here"]), filename="a.docx")
    runs = {item.text: item for page in canonical.pages or () for item in page.items if isinstance(item, GlyphRun)}
    menu = next(element for element in iter_all_elements(canonical.document) if element.text == "menu")
    assert runs["menu"].element == menu.id
    assert [(entry.start, entry.end, entry.offset) for entry in menu.glyph_map] == [(0, 4, 0)]


def test_req_link_009_decomposed_hangul_maps_composed_glyph_to_its_first_jamo() -> None:
    decomposed = unicodedata.normalize("NFD", "가나")
    pool = _TextPool(consuming=True)
    for number, text in enumerate([f"{decomposed} café", "다음 문단"]):
        pool.add(Element(f"e{number}", Kind.PARAGRAPH, f"e{number}", Method.SOURCE_STRUCTURE, (), text=text))
    pool.finish()
    assert pool.text == "가나café다음문단"
    assert len(pool.owners) == len(pool.offsets) == len(pool.text)
    assert [pool.text[start : start + len(word)] for start, word in zip(pool.word_starts, pool.words)] == pool.words
    # 합친 글자는 첫 자모(또는 첫 글자)에 잇는다.
    assert [(pool.owners[i], pool.offsets[i]) for i in range(len(pool.text))] == [
        (0, 0), (0, 2), (0, 5), (0, 6), (0, 7), (0, 8),
        (1, 0), (1, 1), (1, 3), (1, 4),
    ]  # fmt: skip


def _two_page_pdf(first: list[str], second: list[str]) -> bytes:
    """두 쪽짜리 PDF. 쪽마다 글줄 하나씩 Helvetica로 그린다."""
    streams = [
        "".join(f"BT /F1 12 Tf 72 {720 - 20 * index} Td ({line}) Tj ET\n" for index, line in enumerate(lines)).encode()
        for lines in (first, second)
    ]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 7 0 R >> >> >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R /Resources << /Font << /F1 7 0 R >> >> >>",
        *(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream" for stream in streams),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Producer (LibreOffice 26.2.6.3) >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += b"trailer\n<< /Size " + str(len(objects) + 1).encode() + b" /Root 1 0 R /Info 8 0 R >>\nstartxref\n"
    out += str(xref).encode() + b"\n%%EOF\n"
    return bytes(out)


def test_req_link_009_repeated_passage_links_to_unused_copy_not_earlier_used_copy(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 같은 문단이 두 절에 있고 1쪽이 앞 사본을 이미 썼다. 2쪽 단어를 그 사본과 맞추면 잇지 못한 긴 단어가
    # 문서 전체 검색으로 가서, 쪽에 그리지 않은 목차 줄 「Endpoints 12」가 2쪽을 얻는다.
    repeated = "this Endpoint supports filtering as defined in section"
    unrelated = " ".join(f"f{number:04d}" for number in range(200))
    first_page = ["Alpha beta gamma delta epsilon zeta eta theta", repeated, "Closing words of the first part here"]
    paragraphs = ["Endpoints 12", first_page[0], repeated, first_page[2], unrelated, repeated]
    clean_environment.setenv(
        "DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _two_page_pdf(first_page, [repeated])))
    )
    canonical = api.parse(_docx(paragraphs), filename="a.docx")
    elements = list(iter_all_elements(canonical.document))
    toc, later_copy = elements[0], elements[5]
    assert toc.anchors == ()
    assert [anchor.page for anchor in later_copy.anchors] == [2]
    words = [(match.start(), match.end()) for match in re.finditer(r"\S+", repeated)]
    assert [(entry.start, entry.end) for entry in later_copy.glyph_map] == words


def test_req_link_009_word_with_one_used_letter_still_holds_its_passage_together(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 1쪽의 쪽 번호 「1」이 이웃 찾기로 「1st」의 첫 글자를 가져간다. 그 단어를 차례 맞추기에서 빼면 문단이 짧은 앞
    # 조각(4단어)과 뒤로 갈라지고, 지난 쪽 끝(last 뒤)에서 먼 짧은 조각은 버려진다. 2쪽 끝 문단(after)이 커서를 다시
    # 멀리 보내 이웃 찾기도 「For ships … before」에 닿지 못한다.
    letters = "abcdeghijkmnpqruvwxyz"
    unrelated = " ".join(a + b + c for a in letters[:7] for b in letters[7:14] for c in letters[14:20])
    first = "Alpha beta gamma delta epsilon zeta eta theta iota kappa"
    passage = "For ships constructed before 1st July 2004 the record must provide the history of the ship"
    last = "Omega psi chi phi upsilon tau sigma rho pi omicron"
    after = "Closing remarks follow on the second page of this short form"
    clean_environment.setenv(
        "DOCENGINE_SOFFICE_COMMAND",
        str(_fake_soffice(tmp_path, _two_page_pdf([first, "Page 1 of 3", last], [passage, after]))),
    )
    canonical = api.parse(_docx([first, passage, unrelated, last, after]), filename="a.docx")
    element = list(iter_all_elements(canonical.document))[1]
    words = [(match.start(), match.end()) for match in re.finditer(r"\S+", passage)]
    words[4] = (29, 30)  # 「1st」 가운데 1쪽 쪽 번호가 가져간 「1」만 이 문단에 이어진다
    assert [(entry.start, entry.end) for entry in element.glyph_map] == words


def test_req_link_009_contents_line_with_dot_leader_links_title_and_page_number(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 조판한 목차 줄은 제목과 쪽 번호 사이를 점선으로 채워 「899N0034......24」를 한 단어로 그린다. 문서 글은 「899N0034 24」다.
    line = "How to resolve Validation 899N0034 24"
    clean_environment.setenv(
        "DOCENGINE_SOFFICE_COMMAND",
        str(_fake_soffice(tmp_path, _pdf(["Contents", "How to resolve Validation 899N0034......24"]))),
    )
    canonical = api.parse(_docx(["Contents", line]), filename="a.docx")
    contents_line = list(iter_all_elements(canonical.document))[1]
    words = [(match.start(), match.end()) for match in re.finditer(r"\S+", line)]
    assert [(entry.start, entry.end) for entry in contents_line.glyph_map] == words


def test_req_link_009_contents_line_with_ellipsis_leader_links_title_and_page_number(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 말줄임표(…) 둘 이상도 리더다. 0xBC는 Helvetica 표준 부호화의 말줄임표다.
    line = "How to resolve Validation 899N0034 24"
    content = b"BT /F1 12 Tf 72 720 Td (Contents) Tj ET\nBT /F1 12 Tf 72 700 Td (How to resolve Validation 899N0034\xbc\xbc\xbc24) Tj ET\n"
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf_from_content(content))))
    canonical = api.parse(_docx(["Contents", line]), filename="a.docx")
    contents_line = list(iter_all_elements(canonical.document))[1]
    words = [(match.start(), match.end()) for match in re.finditer(r"\S+", line)]
    assert [(entry.start, entry.end) for entry in contents_line.glyph_map] == words


@pytest.mark.parametrize(
    "dotted",
    [
        "Name of applicant ........................",
        "Date ........ Signature ........",
        "Introduction ........ 3",
        "values a, b, c, ... and so on .... more",
    ],
    ids=["form-blank", "two-form-blanks", "typed-contents-line", "four-dot-ellipsis"],
)
def test_req_link_009_dots_written_in_document_text_keep_their_glyph_map(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch, dotted: str
) -> None:
    # 기입란·손으로 친 목차처럼 문서 글 자체에 든 점선은 쪽에도 같은 단어로 그려진다. 리더로 보고 버리면 그 점의 글자 대응이 사라진다.
    paragraphs = ["Application form for the grant", dotted, "Closing words here"]
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_soffice(tmp_path, _pdf(paragraphs))))
    canonical = api.parse(_docx(paragraphs), filename="a.docx")
    element = list(iter_all_elements(canonical.document))[1]
    words = [(match.start(), match.end()) for match in re.finditer(r"\S+", dotted)]
    assert [(entry.start, entry.end) for entry in element.glyph_map] == words


def test_req_link_009_contents_leader_does_not_take_dots_of_distant_form_blank(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    # 1쪽 목차 줄의 리더는 문서 글에 없다. 점 여덟 개는 긴 단어라 문서 전체에서 찾으면 2쪽 기입란의 점을 가져가 그 칸이 1쪽을 얻는다.
    letters = "abcdeghijkmnpqruvwxyz"
    filler = [a + b + c for a in letters[:7] for b in letters[7:14] for c in letters[14:21]]
    unrelated = " ".join(filler)
    second_page = [" ".join(filler[start : start + 12]) for start in range(0, len(filler), 12)]
    blank = "Name ........"
    clean_environment.setenv(
        "DOCENGINE_SOFFICE_COMMAND",
        str(_fake_soffice(tmp_path, _two_page_pdf(["Contents", "Introduction........3"], [*second_page, blank]))),
    )
    canonical = api.parse(_docx(["Contents", "Introduction 3", unrelated, blank]), filename="a.docx")
    element = list(iter_all_elements(canonical.document))[3]
    assert [anchor.page for anchor in element.anchors] == [2]
    assert [(entry.start, entry.end) for entry in element.glyph_map] == [(0, 4), (5, 13)]


def test_req_link_009_three_dots_stay_inside_the_word_and_four_dots_split_it() -> None:
    # 점 셋은 말줄임이라 문서 글처럼 한 단어로 둔다. 점 넷부터 리더로 끊는다.
    assert [match.group() for match in _PAGE_TOKEN.finditer("wait...what 899N0034....24")] == [
        "wait...what", "899N0034", "....", "24",
    ]  # fmt: skip
    assert [match.group() for match in _PAGE_TOKEN.finditer("so… on 3……4")] == ["so…", "on", "3", "……", "4"]


def test_req_link_009_take_from_middle_of_word_frees_that_word_once_all_letters_are_used() -> None:
    # 「1st」의 「1」을 먼저 쓰고 「st」를 단어 가운데부터 쓴다. 그 단어를 보지 않으면 다 쓴 단어가 차례 맞추기에 남는다.
    pool = _TextPool(consuming=True)
    pool.add(Element("p", Kind.PARAGRAPH, "p", Method.SOURCE_STRUCTURE, (), text="before 1st July"))
    pool.finish()
    pool.take(6, 1)
    assert pool.free_words == ["before", "1st", "July"]
    pool.take(7, 2)
    assert pool.free_words == ["before", "", "July"]


def _fake_converter(folder: Path, converted: bytes, sleep: float = 0.0) -> Path:
    """--convert-to docx를 받으면 sleep초 뒤 converted를 input.docx로 쓰는 가짜 LibreOffice."""
    (folder / "converted.docx").write_bytes(converted)
    script = folder / "fake_converter"
    script.write_text(
        f"#!{sys.executable}\nimport pathlib, shutil, sys, time\n"
        "out = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1]); out.mkdir(parents=True, exist_ok=True)\n"
        "target = sys.argv[sys.argv.index('--convert-to') + 1]\n"
        f"time.sleep({sleep})\n"
        f"target == 'docx' and shutil.copy({str(folder / 'converted.docx')!r}, out / 'input.docx')\n"
    )
    script.chmod(0o755)
    return script


class _LimitSpy(Engine):
    """변환 뒤 OOXML 엔진이 받은 상한을 남기고 DocxEngine에 넘긴다."""

    name, version, formats = "spy", "1", frozenset({FormatCode.DOCX})

    def __init__(self) -> None:
        self.seen: list[Limits] = []

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        self.seen.append(ctx.guard.limits)
        return DocxEngine().parse(data, options, ctx)


def test_req_eng_045_converted_document_uses_limits_of_its_ooxml_format(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    from docengine.engines.render import converted as converted_module

    spy = _LimitSpy()
    clean_environment.setitem(converted_module._TARGETS, FormatCode.DOC, (".doc", "docx", FormatCode.DOCX, spy))
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_converter(tmp_path, _docx(["변환된 글"]))))
    ctx = EngineContext(Detection(FormatCode.DOC), LimitGuard(DEFAULT_LIMITS[FormatCode.DOC]), lambda _page: None)
    ConvertedEngine().parse(b"binary", EngineOptions(), ctx)
    # 호출자가 상한을 정하면 그 상한을 그대로 쓴다.
    chosen = replace(DEFAULT_LIMITS[FormatCode.DOC], max_records=123)
    ctx = EngineContext(Detection(FormatCode.DOC), LimitGuard(chosen), lambda _page: None)
    ConvertedEngine().parse(b"binary", EngineOptions(limits=chosen), ctx)
    assert [limits.max_records for limits in spy.seen] == [DEFAULT_LIMITS[FormatCode.DOCX].max_records, 123]
    assert spy.seen[0].max_seconds <= DEFAULT_LIMITS[FormatCode.DOC].max_seconds


def test_req_eng_045_conversion_time_stays_within_remaining_limit(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(_fake_converter(tmp_path, _docx(["글"]), sleep=30)))
    limits = replace(DEFAULT_LIMITS[FormatCode.DOC], max_seconds=11.0)
    ctx = EngineContext(Detection(FormatCode.DOC), LimitGuard(limits), lambda _page: None)
    started = time.monotonic()
    with pytest.raises(ParseError) as caught:
        ConvertedEngine().parse(b"binary", EngineOptions(), ctx)
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED
    assert time.monotonic() - started < 20


def test_req_eng_045_binary_is_converted_with_record_and_warning(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    converted = _docx(["변환된 글"])
    (tmp_path / "converted.docx").write_bytes(converted)
    script = tmp_path / "fake"
    script.write_text(
        f"#!{sys.executable}\nimport pathlib, shutil, sys\n"
        "out = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1]); out.mkdir(parents=True, exist_ok=True)\n"
        "target = sys.argv[sys.argv.index('--convert-to') + 1]\n"
        f"target == 'docx' and shutil.copy({str(tmp_path / 'converted.docx')!r}, out / 'input.docx')\n"
    )
    script.chmod(0o755)
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(script))

    ctx = EngineContext(Detection(FormatCode.DOC), LimitGuard(DEFAULT_LIMITS[FormatCode.DOC]), lambda _page: None)
    canonical = ConvertedEngine().parse(b"binary", EngineOptions(), ctx)
    assert canonical.metadata.format is FormatCode.DOC
    assert canonical.id_stability is IdStability.CONVERTED
    assert canonical.warnings[0].code is WarningCode.CONVERTED
    assert [e.text for e in iter_all_elements(canonical.document)] == ["변환된 글"]
    assert [info.role.value for info in canonical.engine_log.engines if info.role.value == "converter"] == ["converter"]


def test_req_eng_045_without_libreoffice_binary_formats_stay_missing_component(
    clean_environment: pytest.MonkeyPatch,
) -> None:

    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    ctx = EngineContext(Detection(FormatCode.XLS), LimitGuard(DEFAULT_LIMITS[FormatCode.XLS]), lambda _page: None)
    with pytest.raises(ParseError) as caught:
        ConvertedEngine().parse(b"x", EngineOptions(), ctx)
    assert caught.value.code is ErrorCode.MISSING_COMPONENT


@needs_real_libreoffice
def test_req_eng_041_real_libreoffice_makes_pages_from_docx(clean_environment: pytest.MonkeyPatch) -> None:
    assert REAL_COMMAND is not None
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", REAL_COMMAND)
    canonical = api.parse(_docx(["Hello real layout", "Second line"]), filename="a.docx")
    assert len(canonical.pages or ()) == 1
    assert invariant_problems(canonical) == []
    assert not [warning for warning in canonical.warnings if warning.code is WarningCode.LINK_UNRESOLVED]
    assert (
        next(info.name for info in canonical.engine_log.engines if info.role.value == "layout_backend") == "libreoffice"
    )
    assert any(
        element.kind is Kind.PARAGRAPH and element.glyph_map for element in iter_all_elements(canonical.document)
    )


def test_req_eng_041_libreoffice_receives_docx_with_word_table_layout(tmp_path: Path) -> None:
    proof = tmp_path / "input.docx"
    script = tmp_path / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\nimport shutil, sys\nshutil.copy(sys.argv[-1], {str(proof)!r})\nsys.exit(3)\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    source = table_docx(table([table_row("head", header=True), table_row("body", "outset")], FLOATING))
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(source, ".docx", None, 30.0)
    received = document_part(proof.read_bytes())
    assert "tblHeader" not in received
    assert 'w:val="outset"' not in received


@needs_real_libreoffice
def test_req_eng_041_libreoffice_draws_floating_table_header_row_once() -> None:
    import pymupdf  # type: ignore[import-untyped]

    assert REAL_COMMAND is not None
    rows = [table_row("HEADROW", header=True)] + [table_row(f"line {index}") for index in range(120)]
    body = "<w:p><w:r><w:t>before</w:t></w:r></w:p>" + table(rows, FLOATING) + "<w:p/>"
    pdf = LibreOfficeBackend(REAL_COMMAND).render(table_docx(body), ".docx", None, 120.0).pdf
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        pages = [page.get_text() for page in document]
    # 고치기 전에는 LibreOffice 26.2.6이 이 표의 머리글 행을 1·2·3쪽에 모두 그렸다. Word는 떠 있는 표의 머리글 행을 반복하지 않는다.
    assert len(pages) == 3
    assert [index for index, text in enumerate(pages) if "HEADROW" in text] == [0]


@needs_real_libreoffice
def test_req_eng_041_libreoffice_places_outset_rows_like_single_rows() -> None:
    import pymupdf

    assert REAL_COMMAND is not None
    bottoms = []
    for border in ("outset", "single"):
        source = table_docx(table([table_row(f"row {index}", border) for index in range(30)]) + "<w:p/>")
        pdf = LibreOfficeBackend(REAL_COMMAND).render(source, ".docx", None, 120.0).pdf
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            lines = [line for block in document[0].get_text("dict")["blocks"] for line in block.get("lines", [])]
            bottoms.append(next(line["bbox"][3] for line in lines if line["spans"][0]["text"].strip() == "row 29"))
    # 고치기 전에는 outset 표의 마지막 행이 24.0pt 아래에 있었다(행마다 테두리 하나만큼). Word는 테두리를 한 번만 센다.
    assert bottoms[0] == pytest.approx(bottoms[1], abs=0.1)


def test_req_eng_041_libreoffice_receives_pptx_with_powerpoint_first_line(tmp_path: Path) -> None:
    proof = tmp_path / "input.pptx"
    script = tmp_path / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\nimport shutil, sys\nshutil.copy(sys.argv[-1], {str(proof)!r})\nsys.exit(3)\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(RenderFailed):
        LibreOfficeBackend(str(script)).render(pptx(text_box(paragraph(run("Hello")))), ".pptx", None, 30.0)
    # Calibri 18pt: 기본 위 여백 45720 EMU에서 1.152pt(14630 EMU)를 뺀다.
    assert re.search(r'<a:bodyPr tIns="31090" bIns="60350"/>', part(proof.read_bytes()))


@needs_real_libreoffice
def test_req_eng_041_libreoffice_places_first_line_like_powerpoint() -> None:
    import pymupdf

    assert REAL_COMMAND is not None
    source = pptx(text_box(paragraph(run("Baseline", font="Calibri")), '<a:bodyPr anchor="t"/>'))
    pdf = LibreOfficeBackend(REAL_COMMAND).render(source, ".pptx", None, 120.0).pdf
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        spans = [
            span
            for block in document[0].get_text("rawdict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        ]
    baseline = spans[0]["chars"][0]["origin"][1]
    # PowerPoint 첫 기준선 = 상자 위 100pt + 위 여백 3.6pt + 1.2×18×1950/2500(Calibri usWin 비율) = 120.448pt(tdf104786·tdf113198 정답과 같은 규칙).
    # 고치기 전 LibreOffice 26.2.6은 121.52pt(상자 위 + 여백 + 글자 크기 근처)에 그렸다.
    assert baseline == pytest.approx(120.448, abs=0.1)


def _macro_odt(proof: str) -> bytes:
    """문서를 열면 proof 파일을 만드는 Basic 매크로가 든 odt."""
    module = (
        '<?xml version="1.0" encoding="UTF-8"?><script:module xmlns:script="http://openoffice.org/2000/script" script:name="Module1" script:language="StarBasic">'
        f'Sub Main\nOpen "{proof}" For Output As #1\nPrint #1, "ran"\nClose #1\nEnd Sub\n</script:module>'
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:script="urn:oasis:names:tc:opendocument:xmlns:script:1.0" '
        'xmlns:xlink="http://www.w3.org/1999/xlink" office:version="1.3"><office:scripts><office:event-listeners>'
        '<script:event-listener script:event-name="dom:load" script:language="ooo:script" xlink:type="simple" '
        'xlink:href="vnd.sun.star.script:Standard.Module1.Main?language=Basic&amp;location=document"/></office:event-listeners></office:scripts>'
        "<office:body><office:text><text:p>macro</text:p></office:text></office:body></office:document-content>"
    )
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
        '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="Basic/script-lc.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="Basic/Standard/script-lb.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="Basic/Standard/Module1.xml" manifest:media-type="text/xml"/></manifest:manifest>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text", zipfile.ZIP_STORED)
        archive.writestr("content.xml", content)
        archive.writestr("META-INF/manifest.xml", manifest)
        archive.writestr(
            "Basic/script-lc.xml",
            '<?xml version="1.0" encoding="UTF-8"?><library:libraries xmlns:library="http://openoffice.org/2000/library" xmlns:xlink="http://www.w3.org/1999/xlink"><library:library library:name="Standard" library:link="false"/></library:libraries>',
        )
        archive.writestr(
            "Basic/Standard/script-lb.xml",
            '<?xml version="1.0" encoding="UTF-8"?><library:library xmlns:library="http://openoffice.org/2000/library" library:name="Standard" library:readonly="false" library:passwordprotected="false"><library:element library:name="Module1"/></library:library>',
        )
        archive.writestr("Basic/Standard/Module1.xml", module)
    return buffer.getvalue()


@needs_real_libreoffice
def test_req_eng_046_real_macro_sample_leaves_no_proof_file(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    """한계: 매크로를 허용한 프로필로 같은 표본을 열어도 증거 파일이 생기지 않아, 표본이 실제로 매크로를 부르는지 확인하지 못했다.
    그래서 이 시험만으로는 차단을 증명하지 못한다. 차단 설정은 test_req_eng_046_libreoffice_runs_with_new_profile_macros_off_and_time_limit이 본다.
    """
    assert REAL_COMMAND is not None
    tmp_path.chmod(0o777)
    proof = tmp_path / "ran.txt"
    command = REAL_COMMAND.replace(" -v ", f" -v {tmp_path}:{tmp_path} -v ", 1)
    output = LibreOfficeBackend(command).render(_macro_odt(str(proof)), ".odt", None, 120.0)
    assert output.pdf.startswith(b"%PDF-")
    assert not proof.exists()


@needs_real_libreoffice
def test_req_eng_046_real_external_link_makes_no_network_request(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    assert REAL_COMMAND is not None
    requests: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://172.17.0.1:{server.server_address[1]}/external.png"
        document = (
            f'<w:document {W_NS} xmlns:r="{REL}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body><w:p><w:r><w:drawing>'
            '<wp:inline><wp:extent cx="100000" cy="100000"/><wp:docPr id="1" name="p"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="p"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:link="rX"/></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100000" cy="100000"/></a:xfrm><a:prstGeom prst="rect"/></pic:spPr></pic:pic>'
            "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p></w:body></w:document>"
        )
        buffer = io.BytesIO(_docx(["x"]))
        out = io.BytesIO()
        with zipfile.ZipFile(buffer) as source, zipfile.ZipFile(out, "w") as target:
            for name in source.namelist():
                if name != "word/document.xml":
                    target.writestr(name, source.read(name))
            target.writestr("word/document.xml", document)
            target.writestr(
                "word/_rels/document.xml.rels",
                f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="rX" Type="{REL}/image" Target="{url}" TargetMode="External"/></Relationships>',
            )
        output = LibreOfficeBackend(REAL_COMMAND).render(out.getvalue(), ".docx", None, 120.0)
        assert output.pdf.startswith(b"%PDF-")
        assert requests == []
    finally:
        server.shutdown()
        thread.join()


#: 실행마다 (프로필 경로, 시작할 때 첫 시작 산출물이 있었는지, 설정 파일)을 기록하고 첫 시작 산출물을 남기는 가짜 LibreOffice.
_FIRST_START_RECORDING_SOFFICE = """\
import json, pathlib, sys
arg = next(a for a in sys.argv if a.startswith('-env:UserInstallation='))
profile = pathlib.Path(arg.split('file://', 1)[1])
artifact = profile / 'user' / 'first-start-artifact'
record = {{'profile': str(profile), 'had_artifact': artifact.exists(),
          'settings': (profile / 'user' / 'registrymodifications.xcu').read_text('utf-8')}}
with open({log!r}, 'a', encoding='utf-8') as log:
    log.write(json.dumps(record) + chr(10))
artifact.write_text('created by first start', encoding='utf-8')
outdir = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1])
outdir.mkdir(parents=True, exist_ok=True)
(outdir / 'input.pdf').write_bytes(b'%PDF-1.4 fake')
"""


def render_with_configured_libreoffice(source: bytes, extension: str) -> bytes:
    return LibreOfficeBackend().render(source, extension, None, 30.0).pdf


def test_req_eng_046_pool_worker_restores_first_start_profile_from_its_template_into_new_profiles(
    tmp_path: Path, clean_environment: pytest.MonkeyPatch
) -> None:
    from docengine.server.pool import WorkerPool

    log = tmp_path / "runs.jsonl"
    script = tmp_path / "fake"
    script.write_text(f"#!{sys.executable}\n" + _FIRST_START_RECORDING_SOFFICE.format(log=str(log)), "utf-8")
    script.chmod(0o755)
    clean_environment.setenv("DOCENGINE_SOFFICE_COMMAND", str(script))
    direct = render_with_configured_libreoffice(b"x", ".docx")
    direct_settings = json.loads(log.read_text("utf-8").splitlines()[0])["settings"]
    log.unlink()
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        outputs = [pool.call(render_with_configured_libreoffice, (b"x", ".docx"), None).result() for _ in range(3)]
    finally:
        pool.close()
    runs = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    first, template, documents = runs[0], runs[1], runs[2:]
    assert outputs == [direct, direct, direct] and len(documents) == 2
    assert not first["had_artifact"] and not template["had_artifact"]
    assert all(run["had_artifact"] for run in documents)
    assert [run["settings"] for run in (first, *documents)] == [direct_settings] * 3
    profiles = [run["profile"] for run in runs]
    assert len(set(profiles)) == 4 and not any(Path(profile).exists() for profile in profiles)
