"""REQ-SRV-042: 흐름 보기 스타일 분리(flow.css), 시트 CSS 라디오 탭, xlsx·ods 쪽·시트 표 동봉, FLOW_VIEW_VERSION 2(C3-1~C3-3, A8-1·A8-2)."""

from __future__ import annotations

import dataclasses
import hashlib
import http.server
import io
import json
import os
import re
import socketserver
import stat
import sys
import tarfile
import threading
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import pytest
from external_inputs import corpus_root
from starlette.testclient import TestClient

from docengine import api
from docengine import model as docengine_model
from docengine.model import (
    CellFormat,
    ColumnWidth,
    FormatCode,
    GridCell,
    Page,
    RowHeight,
    Sheet,
)
from docengine.model import types as model_types
from docengine.package import build_package, read_package, stream_files, stream_head
from docengine.server import ServerConfig, create_app

CORPUS = corpus_root()
HWP_SAMPLE = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
MINIMAL_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
    b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000054 00000 n \n0000000103 00000 n \n"
    b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n170\n%%EOF\n"
)

EXTERNAL_URL_RE = re.compile(r"https?://|url\(|@import|javascript:", re.IGNORECASE)
XLSX_ESCAPED_SHEET = '</label><img src=x onerror=alert(1)> & "1"'
ODS_ESCAPED_SHEET = '</label><b>x</b> & "2"'


class _HtmlInspector(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str | None]] = []
        self.links: list[dict[str, str | None]] = []
        self.radios: list[dict[str, str | None]] = []
        self.labels: list[tuple[str | None, str]] = []
        self._label_for: str | None = None
        self._label_buf: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attrs.extend(attrs)
        mapping = dict(attrs)
        if tag == "link":
            self.links.append(mapping)
        elif tag == "input" and mapping.get("type") == "radio":
            self.radios.append(mapping)
        elif tag == "label":
            self._label_for = mapping.get("for")
            self._label_buf = []

    def handle_data(self, data: str) -> None:
        if self._label_for is not None:
            self._label_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "label" and self._label_for is not None:
            self.labels.append((self._label_for, "".join(self._label_buf)))
            self._label_for = None
            self._label_buf = []


def _tar_entries(tar_bytes: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as archive:
        entries: list[tuple[str, bytes]] = []
        for member in archive.getmembers():
            extracted = archive.extractfile(member)
            assert extracted is not None
            entries.append((member.name, extracted.read()))
        return entries


def _fake_soffice_command(folder: Path) -> str:
    payload = folder / "fake_page.pdf"
    payload.write_bytes(MINIMAL_PDF)
    script = folder / "fake_soffice.py"
    script.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, shutil, sys\n"
        "if '--version' in sys.argv:\n"
        "    print('LibreOffice 26.2.6.3')\n"
        "    raise SystemExit(0)\n"
        "out = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1])\n"
        "out.mkdir(parents=True, exist_ok=True)\n"
        f"shutil.copy({str(payload)!r}, out / 'input.pdf')\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def _enable_test_soffice(monkeypatch: pytest.MonkeyPatch, fallback_dir: Path) -> bool:
    lo_cmd = os.environ.get("DOCENGINE_TEST_LO_COMMAND")
    if lo_cmd:
        monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", lo_cmd)
        return True
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", _fake_soffice_command(fallback_dir))
    return False


def _col_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _build_multi_sheet_xlsx(*, with_print_area: bool = False, single_visible: bool = False) -> bytes:
    """시트 셋(+숨김 시트 하나), 병합 칸, 숫자 서식, 열 너비·행 높이·틀 고정을 갖춘 xlsx 바이트를 만든다."""
    sheets_spec: list[tuple[str, str, bool]] = []

    # 시트 1: 넓은 표(24열 × 45행), 병합 A1:C1, 틀 고정(1행·1열), 숫자 칸, 스타일(굵기·이탤릭)
    s1_rows: list[str] = []
    header_cells = [
        '<c r="A1" t="inlineStr" s="1"><is><t>매출 요약 (병합 제목)</t></is></c>',
        *[f'<c r="{_col_letter(c)}1" t="inlineStr" s="1"><is><t>항목{c + 1}</t></is></c>' for c in range(3, 24)],
    ]
    s1_rows.append(f'<row r="1" ht="22" customHeight="1">{"".join(header_cells)}</row>')
    for r in range(2, 46):
        row_cells = [f'<c r="A{r}" t="inlineStr"><is><t>행라벨-{r}</t></is></c>']
        row_cells.append(f'<c r="B{r}" s="2"><v>{r * 1000.25}</v></c>')
        row_cells.append(f'<c r="C{r}" t="b"><v>{1 if r % 2 == 0 else 0}</v></c>')
        for c in range(3, 24):
            row_cells.append(f'<c r="{_col_letter(c)}{r}"><v>{r * 10 + c}</v></c>')
        s1_rows.append(f'<row r="{r}">{"".join(row_cells)}</row>')
    s1_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/>'
        "</sheetView></sheetViews>"
        '<cols><col min="1" max="1" width="16" customWidth="1"/>'
        '<col min="2" max="24" width="12" customWidth="1"/></cols>'
        f"<sheetData>{''.join(s1_rows)}</sheetData>"
        '<mergeCells count="1"><mergeCell ref="A1:C1"/></mergeCells>'
        "</worksheet>"
    )
    sheets_spec.append(("매출 현황", s1_xml, False))

    if not single_visible:
        # 시트 2: 이스케이프 대상 이름, 세로·가로 병합 A1:B2, 숫자 서식
        s2_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1"><c r="A1" t="inlineStr" s="1"><is><t>상세 병합</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t>금액</t></is></c></row>'
            '<row r="2"><c r="C2" s="2"><v>42500</v></c></row>'
            '<row r="3"><c r="A3" t="inlineStr"><is><t>합계</t></is></c>'
            '<c r="C3" s="2"><v>99900.5</v></c></row>'
            "</sheetData>"
            '<mergeCells count="1"><mergeCell ref="A1:B2"/></mergeCells>'
            "</worksheet>"
        )
        sheets_spec.append((XLSX_ESCAPED_SHEET, s2_xml, False))

        # 시트 3: 세 번째 보이는 시트
        s3_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1"><c r="A1" t="inlineStr"><is><t>셋째 시트 고유 글</t></is></c></row>'
            '<row r="2"><c r="A2"><v>777</v></c></row>'
            "</sheetData>"
            "</worksheet>"
        )
        sheets_spec.append(("요약", s3_xml, False))

    # 숨김 시트: 탭과 패널에서 반드시 제외되어야 한다.
    s_hidden_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="inlineStr"><is><t>숨겨진 비밀 내용</t></is></c></row>'
        "</sheetData>"
        "</worksheet>"
    )
    sheets_spec.append(("숨김시트", s_hidden_xml, True))

    sheet_entries = []
    rel_entries = []
    for idx, (name, _, hidden) in enumerate(sheets_spec, start=1):
        state_attr = ' state="hidden"' if hidden else ""
        sheet_entries.append(
            f'<sheet name="{escape(name, {chr(34): "&quot;"})}" sheetId="{idx}"{state_attr} r:id="rId{idx}"/>'
        )
        rel_entries.append(
            f'<Relationship Id="rId{idx}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{idx}.xml"/>'
        )
    styles_rid = f"rId{len(sheets_spec) + 1}"
    rel_entries.append(
        f'<Relationship Id="{styles_rid}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
    )
    defined_names = (
        "<definedNames>"
        '<definedName name="_xlnm.Print_Area" localSheetId="0">\'매출 현황\'!$A$1:$F$10</definedName>'
        "</definedNames>"
        if with_print_area
        else ""
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{''.join(sheet_entries)}</sheets>"
        f"{defined_names}"
        "</workbook>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{''.join(rel_entries)}"
        "</Relationships>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="3">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="12"/><name val="Calibri"/></font>'
        '<font><i/><sz val="11"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" applyFont="1"/>'
        '<xf numFmtId="4" fontId="2" fillId="0" borderId="0" applyNumberFormat="1" applyFont="1"/>'
        "</cellXfs>"
        "</styleSheet>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(sheets_spec) + 1)
        )
        + "</Types>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/styles.xml", styles_xml)
        for idx, (_, xml_body, _) in enumerate(sheets_spec, start=1):
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", xml_body)
    return buf.getvalue()


def _build_multi_sheet_ods(*, with_print_ranges: bool = False, single_visible: bool = False) -> bytes:
    """보이는 시트 둘(+숨김 시트 하나), 틀 고정·색·너비·높이를 갖춘 ods 바이트를 만든다."""
    pr_attr = ' table:print-ranges="첫시트.A1:첫시트.B3"' if with_print_ranges else ""
    table1 = (
        f'<table:table table:name="첫시트"{pr_attr}>'
        '<table:table-column table:style-name="co1"/><table:table-column/>'
        '<table:table-row table:style-name="ro1">'
        '<table:table-cell office:value-type="string" table:style-name="ce1"><text:p>항목</text:p></table:table-cell>'
        '<table:table-cell office:value-type="string" table:style-name="ce1"><text:p>수치</text:p></table:table-cell>'
        "</table:table-row>"
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>매출</text:p></table:table-cell>'
        '<table:table-cell office:value-type="float" office:value="1234.5"><text:p>1,234.5</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
    )
    table2 = (
        f'<table:table table:name="{escape(ODS_ESCAPED_SHEET, {chr(34): "&quot;"})}">'
        "<table:table-column/>"
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>둘째 시트 값</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
    )
    table_hidden = (
        '<table:table table:name="숨김ODS" table:style-name="ta_hidden">'
        "<table:table-column/>"
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>안 보임</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
    )
    tables_xml = table1 + ("" if single_visible else table2) + table_hidden
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<office:document-content "
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
        'office:version="1.2">'
        "<office:automatic-styles>"
        '<style:style style:name="co1" style:family="table-column">'
        '<style:table-column-properties style:column-width="3cm"/></style:style>'
        '<style:style style:name="ro1" style:family="table-row">'
        '<style:table-row-properties style:row-height="0.5in"/></style:style>'
        '<style:style style:name="ce1" style:family="table-cell">'
        '<style:table-cell-properties fo:background-color="#dbeafe"/>'
        '<style:text-properties fo:font-weight="bold" fo:color="#1e3a8a" fo:font-size="11pt"/></style:style>'
        '<style:style style:name="ta_hidden" style:family="table">'
        '<style:table-properties table:display="false"/></style:style>'
        "</office:automatic-styles>"
        f"<office:body><office:spreadsheet>{tables_xml}</office:spreadsheet></office:body>"
        "</office:document-content>"
    )
    settings_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<office:document-settings "
        'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0" '
        'office:version="1.2">'
        "<office:settings>"
        '<config:config-item-set config:name="ooo:view-settings">'
        '<config:config-item-map-indexed config:name="Views">'
        "<config:config-item-map-entry>"
        '<config:config-item-map-named config:name="Tables">'
        '<config:config-item-map-entry config:name="첫시트">'
        '<config:config-item config:name="VerticalSplitMode" config:type="short">2</config:config-item>'
        '<config:config-item config:name="VerticalSplitPosition" config:type="int">1</config:config-item>'
        '<config:config-item config:name="HorizontalSplitMode" config:type="short">2</config:config-item>'
        '<config:config-item config:name="HorizontalSplitPosition" config:type="int">1</config:config-item>'
        "</config:config-item-map-entry>"
        "</config:config-item-map-named>"
        "</config:config-item-map-entry>"
        "</config:config-item-map-indexed>"
        "</config:config-item-set>"
        "</office:settings>"
        "</office:document-settings>"
    )
    manifest_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
        '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        '<manifest:file-entry manifest:full-path="settings.xml" manifest:media-type="text/xml"/>'
        "</manifest:manifest>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet", compress_type=zipfile.ZIP_STORED)
        zf.writestr("content.xml", content_xml)
        zf.writestr("settings.xml", settings_xml)
        zf.writestr("META-INF/manifest.xml", manifest_xml)
    return buf.getvalue()


def _assert_clean_flow_html_and_css(files_list: list[tuple[str, bytes]]) -> tuple[str, str]:
    names = [name for name, _ in files_list]
    assert "flow.html" in names, "패키지에 flow.html이 없다"
    flow_idx = names.index("flow.html")
    assert flow_idx + 1 < len(names) and names[flow_idx + 1] == "flow.css", (
        f"flow.css가 flow.html 바로 뒤에 오지 않았다: {names}"
    )
    files = dict(files_list)
    html = files["flow.html"].decode("utf-8")
    css = files["flow.css"].decode("utf-8")
    parsed = _HtmlInspector(html)
    assert "style" not in parsed.tags, "flow.html에 <style> 요소가 남아 있다"
    assert [attr for attr, _ in parsed.attrs if attr == "style"] == [], "flow.html에 인라인 style 속성이 남아 있다"
    assert [attr for attr, _ in parsed.attrs if attr.startswith("on")] == [], "flow.html에 이벤트 속성이 있다"
    assert not {"script", "iframe", "object", "embed"} & set(parsed.tags)
    assert parsed.links == [{"rel": "stylesheet", "href": "flow.css"}]
    assert EXTERNAL_URL_RE.search(html) is None, "flow.html에 외부 주소나 url()이 있다"
    assert EXTERNAL_URL_RE.search(css) is None, "flow.css에 외부 글꼴·외부 주소가 있다"
    complete = json.loads(files["complete.json"])
    assert complete["files"]["flow.css"] == hashlib.sha256(files["flow.css"]).hexdigest()
    assert "flow_images" in complete
    return html, css


def test_req_srv_042_c3_3_flow_view_version_is_2_and_view_output_unchanged() -> None:
    assert getattr(model_types, "FLOW_VIEW_VERSION", None) == 2
    assert getattr(docengine_model, "FLOW_VIEW_VERSION", None) == 2
    assert model_types.VIEW_OUTPUT_VERSION == 1


@pytest.mark.parametrize(
    ("filename", "payload"),
    [
        (
            "sample.md",
            "# 제목\n\n긴단어본문 **강조**\n\n- 항목1\n- 항목2\n\n```\ncode()\n```\n\n| A | B |\n|---|---|\n| 1 | 2 |\n".encode(),
        ),
        ("sample.txt", "첫째 줄\n\n둘째 줄\n".encode()),
        ("sample.csv", b"col1,col2\nalpha,123\nbeta,456\n"),
        (
            "sample.html",
            '<h1>문서</h1><p style="color:red">내용</p><table><tr><th>머리</th><td>칸</td></tr></table>'.encode(),
        ),
    ],
)
def test_req_srv_042_c3_1_a8_2_flow_html_no_inline_style_and_flow_css_entry(
    filename: str,
    payload: bytes,
) -> None:
    key = bytes.fromhex("33" * 32)
    client = TestClient(create_app(ServerConfig()))

    resp1 = client.post(
        "/v1/convert",
        files={"file": (filename, payload)},
        data={"outputs": "package"},
    )
    resp2 = client.post(
        "/v1/convert",
        files={"file": (filename, payload)},
        data={"outputs": "package"},
    )
    assert resp1.status_code == 200 and resp2.status_code == 200
    entries1 = _tar_entries(resp1.content)
    entries2 = _tar_entries(resp2.content)
    html1, css1 = _assert_clean_flow_html_and_css(entries1)
    assert dict(entries1)["flow.html"] == dict(entries2)["flow.html"]
    assert dict(entries1)["flow.css"] == dict(entries2)["flow.css"]

    # C3-1 기본 규칙 검증
    for required in (
        "820px",
        "Noto Sans KR",
        "Malgun Gothic",
        "overflow-wrap:anywhere",
        "max-width:100%",
        "figure",
        "pre",
    ):
        assert required in css1, f"flow.css에 기본 규칙 {required!r}이 없다"
    assert "flow.css" in html1

    # gzip + include_index + AES-256-GCM 암호화 조합 검증
    resp_enc = client.post(
        "/v1/convert",
        files={"file": (filename, payload)},
        data={
            "outputs": "package",
            "package_encoding": "gzip",
            "include_index": "true",
            "key": key.hex(),
        },
    )
    assert resp_enc.status_code == 200
    opened = api.open_package(resp_enc.content, key=key)
    opened_map = dict(opened)
    assert opened_map["flow.html"] == dict(entries1)["flow.html"]
    assert opened_map["flow.css"] == dict(entries1)["flow.css"]
    complete = json.loads(opened_map["complete.json"])
    assert complete["entries"]["flow.css"]["encoding"] == "gzip"
    assert complete["entries"]["flow.css"]["encrypted"] is True
    assert complete["entries"]["flow.css"]["raw_size"] == len(opened_map["flow.css"])
    assert complete["flow_images"] == []


def test_req_srv_042_c3_1_deterministic_dynamic_classes_and_css_injection_blocked() -> None:
    fmt_header = CellFormat(bold=True, color="#1E3A8A", background="#DBEAFE", size=12.0)
    fmt_evil = CellFormat(
        italic=True,
        color="red;background:url(http://evil.example/x)",
        background="expression(alert(1))",
        size=10.5,
    )
    sheet = Sheet(
        "S",
        (
            GridCell("A1", "제목1", "제목1", fmt_header),
            GridCell("B1", "제목2", "제목2", fmt_header),
            GridCell("A2", 100.0, "100", fmt_evil),
            GridCell("B2", 200.0, "200", fmt_header),
        ),
        col_widths=(ColumnWidth(1, 18.5), ColumnWidth(2, 18.5)),
        row_heights=(RowHeight(1, 24.0), RowHeight(2, 18.0)),
        frozen_rows=1,
        frozen_cols=1,
    )
    base = api.parse(b"a\n1\n", filename="a.csv")
    canonical = dataclasses.replace(base, grids=(sheet,))

    pkg1 = build_package(canonical, {})
    pkg2 = build_package(canonical, {})
    html, css = _assert_clean_flow_html_and_css(pkg1)
    assert dict(pkg1)["flow.html"] == dict(pkg2)["flow.html"]
    assert dict(pkg1)["flow.css"] == dict(pkg2)["flow.css"]

    # 같은 셀 서식·열 너비는 같은 class 이름을 결정적으로 재사용한다.
    assert css.count("background:#dbeafe") == 1
    assert css.count("width:18.5ch") == 1
    assert ".de-c0{" in css and ".de-c1{" in css
    assert "evil.example" not in css and "expression(" not in css and "url(" not in css
    assert "font-style:italic" in css and "font-size:10.5pt" in css
    assert "de-num" in html


def test_req_srv_042_c3_2_multi_sheet_xlsx_and_ods_css_radio_tabs_and_readability() -> None:
    for filename, payload, expected_labels in (
        ("multi.xlsx", _build_multi_sheet_xlsx(), ["매출 현황", XLSX_ESCAPED_SHEET, "요약"]),
        ("multi.ods", _build_multi_sheet_ods(), ["첫시트", ODS_ESCAPED_SHEET]),
    ):
        canonical = api.parse(payload, filename=filename)
        pkg = build_package(canonical, {})
        html, css = _assert_clean_flow_html_and_css(pkg)
        parsed = _HtmlInspector(html)

        assert len(parsed.radios) == len(expected_labels)
        assert "checked" in parsed.radios[0]
        assert all("checked" not in radio for radio in parsed.radios[1:])
        assert not {"img", "b", "script"} & set(parsed.tags)
        assert [text for _, text in parsed.labels] == expected_labels
        label_match = re.search(r'<label[^>]*for="de-tab-1"[^>]*>(.*?)</label>', html)
        assert label_match is not None and label_match.group(1) == escape(expected_labels[1])
        assert "숨김시트" not in html and "숨겨진 비밀 내용" not in html and "숨김ODS" not in html
        assert "de-sheet-scroll" in html and "de-hdr" in html and "de-num" in html
        assert "frozen" in html and "de-corner" in html
        assert "text-align:right" in css and "overflow:auto" in css
        assert "#de-tab-0:checked" in css and "#de-tab-1:checked" in css


def test_req_srv_042_c3_2_single_visible_sheet_has_no_tabs() -> None:
    samples = [
        ("one.xlsx", _build_multi_sheet_xlsx(single_visible=True)),
        ("one.ods", _build_multi_sheet_ods(single_visible=True)),
        ("one.csv", b"a,b\n1,2\n"),
    ]
    for filename, payload in samples:
        canonical = api.parse(payload, filename=filename)
        pkg = build_package(canonical, {})
        html, _ = _assert_clean_flow_html_and_css(pkg)
        parsed = _HtmlInspector(html)
        assert parsed.radios == [], f"{filename}: 시트가 하나인데 라디오 탭이 나왔다"
        assert parsed.labels == [], f"{filename}: 시트가 하나인데 탭 라벨이 나왔다"
        assert "de-tab-bar" not in html
        assert "de-sheet-scroll" in html


def test_req_srv_042_c3_2_xlsx_and_ods_with_pages_include_flow_html_css_and_empty_flow_images() -> None:
    for filename, payload, fmt in (
        ("multi.xlsx", _build_multi_sheet_xlsx(), FormatCode.XLSX),
        ("multi.ods", _build_multi_sheet_ods(), FormatCode.ODS),
    ):
        no_pages = api.parse(payload, filename=filename)
        with_pages = dataclasses.replace(no_pages, pages=(Page(1, 595.0, 842.0, ()),))

        built_no_pages = dict(build_package(no_pages, {}))
        built_with_pages_list = build_package(with_pages, {})
        built_with_pages = dict(built_with_pages_list)
        _assert_clean_flow_html_and_css(built_with_pages_list)
        assert "pages/0001.svg" in built_with_pages and "text/0001.json" in built_with_pages
        assert built_with_pages["flow.html"] == built_no_pages["flow.html"]
        assert built_with_pages["flow.css"] == built_no_pages["flow.css"]
        assert json.loads(built_with_pages["complete.json"])["flow_images"] == []

        head = stream_head(fmt, with_pages.metadata.sha256 or "0" * 64, with_pages.pages[0])
        streamed_list = list(stream_files(head, with_pages.pages, {}, lambda c=with_pages: c))
        _assert_clean_flow_html_and_css(streamed_list)
        streamed = dict(streamed_list)
        assert streamed["flow.html"] == built_no_pages["flow.html"]
        assert streamed["flow.css"] == built_no_pages["flow.css"]
        assert json.loads(streamed["complete.json"])["flow_images"] == []

    # 순수 쪽 문서(예: docx에 pages가 있고 grids가 없음)는 flow.html·flow.css·flow_images가 없다.
    txt_canon = api.parse(b"hello\n", filename="a.txt")
    paged_docx = dataclasses.replace(
        txt_canon,
        metadata=dataclasses.replace(txt_canon.metadata, format=FormatCode.DOCX),
        pages=(Page(1, 595.0, 842.0, ()),),
        grids=None,
    )
    docx_pkg = dict(build_package(paged_docx, {}))
    assert "flow.html" not in docx_pkg and "flow.css" not in docx_pkg
    assert "flow_images" not in json.loads(docx_pkg["complete.json"])


def test_req_srv_042_c3_2_a8_1_live_server_xlsx_ods_with_and_without_libreoffice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    samples = [
        ("print.xlsx", _build_multi_sheet_xlsx(with_print_area=True)),
        ("print.ods", _build_multi_sheet_ods(with_print_ranges=True)),
    ]
    no_lo_results: dict[str, dict[str, bytes]] = {}
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "docengine-nonexistent-soffice")
    with TestClient(create_app(ServerConfig())) as client:
        for filename, payload in samples:
            resp = client.post(
                "/v1/convert",
                files={"file": (filename, payload)},
                data={"outputs": "package", "package_encoding": "gzip", "include_index": "true"},
            )
            assert resp.status_code == 200
            opened = api.open_package(resp.content)
            _assert_clean_flow_html_and_css(opened)
            opened_map = dict(opened)
            assert not [n for n in opened_map if n.startswith("pages/")]
            complete = json.loads(opened_map["complete.json"])
            assert complete["flow_images"] == []
            assert complete["entries"]["flow.css"]["encoding"] == "gzip"
            no_lo_results[filename] = opened_map

    # DOCENGINE_TEST_LO_COMMAND가 있으면 실제 LibreOffice로, 없으면 가짜 soffice로 쪽+시트 표 동봉을 늘 검증한다.
    _enable_test_soffice(monkeypatch, tmp_path)

    with TestClient(create_app(ServerConfig())) as client:
        for filename, payload in samples:
            resp = client.post(
                "/v1/convert",
                files={"file": (filename, payload)},
                data={"outputs": "package", "package_encoding": "gzip", "include_index": "true"},
            )
            assert resp.status_code == 200
            opened = api.open_package(resp.content)
            _assert_clean_flow_html_and_css(opened)
            opened_map = dict(opened)
            assert "pages/0001.svg" in opened_map, f"{filename}: 조판 백엔드가 있는데 쪽 SVG가 없다"
            assert "text/0001.json" in opened_map
            assert opened_map["flow.html"] == no_lo_results[filename]["flow.html"]
            assert opened_map["flow.css"] == no_lo_results[filename]["flow.css"]
            complete = json.loads(opened_map["complete.json"])
            assert complete["flow_images"] == []
            assert complete["entries"]["flow.css"]["encoding"] == "gzip"

            # /v1/jobs 경로도 같은 tar 바이트를 낸다.
            job = client.post(
                "/v1/jobs",
                files={"file": (filename, payload)},
                data={"outputs": "package", "package_encoding": "gzip", "include_index": "true"},
            ).json()
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                st = client.get(job["status_url"]).json()
                if st["status"] in ("succeeded", "failed"):
                    assert st["status"] == "succeeded", st
                    break
                time.sleep(0.1)
            job_res = client.get(job["result_url"])
            assert job_res.status_code == 200
            assert read_package(job_res.content) == opened


@pytest.mark.browser
@pytest.mark.parametrize("embed_mode", ["src", "srcdoc"])
def test_req_srv_042_a8_1_browser_sandbox_iframe_tabs_scroll_and_frozen_panes(tmp_path: Path, embed_mode: str) -> None:
    from playwright.sync_api import sync_playwright

    from docengine.bench.chromium import chromium_executable

    canonical = api.parse(_build_multi_sheet_xlsx(), filename="multi.xlsx")
    pkg = dict(build_package(canonical, {}))
    assert "flow.css" in pkg, "패키지에 flow.css가 없다"
    flow_html_text = pkg["flow.html"].decode("utf-8")
    (tmp_path / "flow.html").write_bytes(pkg["flow.html"])
    (tmp_path / "flow.css").write_bytes(pkg["flow.css"])
    iframe_attr = 'src="/flow.html"' if embed_mode == "src" else f"srcdoc={quoteattr(flow_html_text)}"
    (tmp_path / "host.html").write_text(
        '<!DOCTYPE html><html><head><meta charset="utf-8"></head>'
        f'<body><iframe id="viewer" sandbox="" {iframe_attr} width="760" height="420"></iframe></body></html>',
        encoding="utf-8",
    )

    class _Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(tmp_path), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return None

    server = socketserver.TCPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=str(chromium_executable()))
            try:
                page = browser.new_page(viewport={"width": 900, "height": 600})
                console_errors: list[str] = []
                external_requests: list[str] = []
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on(
                    "request",
                    lambda req: (
                        external_requests.append(req.url)
                        if not req.url.startswith(f"http://127.0.0.1:{port}/")
                        else None
                    ),
                )
                page.goto(f"http://127.0.0.1:{port}/host.html", wait_until="networkidle")
                assert console_errors == [], f"초기 적재 콘솔 오류: {console_errors}"
                assert external_requests == [], f"외부 요청 발생: {external_requests}"

                frame = next(f for f in page.frames if f != page.main_frame)
                labels = frame.locator(".de-tab-label")
                assert labels.count() == 3
                assert frame.locator("img, b, script").count() == 0
                assert labels.nth(0).inner_text() == "매출 현황"
                assert labels.nth(1).inner_text() == XLSX_ESCAPED_SHEET
                assert labels.nth(2).inner_text() == "요약"

                p0 = frame.locator("section.de-tp-0")
                p1 = frame.locator("section.de-tp-1")
                p2 = frame.locator("section.de-tp-2")
                assert p0.is_visible() and not p1.is_visible() and not p2.is_visible()

                # 숫자 칸 오른쪽 정렬·머리 행 음영·병합 칸 확인
                num_align = p0.locator("td.de-num").first.evaluate("el => getComputedStyle(el).textAlign")
                assert num_align == "right"
                hdr_bg = p0.locator("tr.de-hdr td").first.evaluate("el => getComputedStyle(el).backgroundColor")
                assert hdr_bg == "rgb(243, 245, 248)"
                merge_colspan = p0.locator("tr.de-hdr td").first.evaluate("el => el.colSpan")
                assert merge_colspan == 3

                # 가로·세로 스크롤 및 틀 고정(행·열 sticky) 확인
                scroll = p0.locator(".de-sheet-scroll")
                metrics = scroll.evaluate(
                    "el => ({sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight})"
                )
                assert metrics["sw"] > metrics["cw"], f"가로 스크롤 불가: {metrics}"
                assert metrics["sh"] > metrics["ch"], f"세로 스크롤 불가: {metrics}"

                scroll.evaluate("el => { el.scrollTop = 260; el.scrollLeft = 0; }")
                v_check = p0.evaluate(
                    """sec => {
                        const sc = sec.querySelector('.de-sheet-scroll').getBoundingClientRect();
                        const frozenRow = sec.querySelector('tr:nth-child(1) td.frozen').getBoundingClientRect();
                        const bodyRow = sec.querySelector('tr:nth-child(20) td:nth-child(2)').getBoundingClientRect();
                        return {scTop: sc.top, frozenTop: frozenRow.top, bodyTop: bodyRow.top};
                    }"""
                )
                assert abs(v_check["frozenTop"] - v_check["scTop"]) <= 3, f"세로 스크롤 시 행 고정 실패: {v_check}"
                assert v_check["bodyTop"] > v_check["frozenTop"]

                scroll.evaluate("el => { el.scrollTop = 0; el.scrollLeft = 360; }")
                h_check = p0.evaluate(
                    """sec => {
                        const sc = sec.querySelector('.de-sheet-scroll').getBoundingClientRect();
                        const frozenCol = sec.querySelector('tr:nth-child(2) td.frozen').getBoundingClientRect();
                        const bodyCol = sec.querySelector('tr:nth-child(2) td:nth-child(12)').getBoundingClientRect();
                        return {scLeft: sc.left, frozenLeft: frozenCol.left, bodyLeft: bodyCol.left};
                    }"""
                )
                assert abs(h_check["frozenLeft"] - h_check["scLeft"]) <= 3, f"가로 스크롤 시 열 고정 실패: {h_check}"
                assert h_check["bodyLeft"] > h_check["frozenLeft"]

                # JavaScript 없이 라벨 클릭으로 시트 탭 전환 확인
                labels.nth(1).click()
                assert not p0.is_visible() and p1.is_visible() and not p2.is_visible()
                assert "상세 병합" in p1.inner_text()

                labels.nth(2).click()
                assert not p0.is_visible() and not p1.is_visible() and p2.is_visible()
                assert "셋째 시트 고유 글" in p2.inner_text()

                labels.nth(0).click()
                assert p0.is_visible() and not p1.is_visible() and not p2.is_visible()
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()


def test_req_srv_042_c0_3_paged_pdf_has_no_flow_css_or_flow_html() -> None:
    with TestClient(create_app(ServerConfig())) as client:
        resp = client.post("/v1/convert", files={"file": ("one.pdf", MINIMAL_PDF)}, data={"outputs": "package"})
        assert resp.status_code == 200
        opened = dict(api.open_package(resp.content))
    assert "flow.html" not in opened
    assert "flow.css" not in opened
    assert json.loads(opened["head.json"])["view_signature"] == "pm1:vo1"
    assert "flow_images" not in json.loads(opened["complete.json"])


@pytest.mark.corpus
def test_req_srv_042_c0_3_paged_hwp_has_no_flow_css_or_flow_html() -> None:
    sample = CORPUS / HWP_SAMPLE
    assert sample.is_file(), f"말뭉치 표본 {sample}이 없다"
    with TestClient(create_app(ServerConfig())) as client:
        resp = client.post(
            "/v1/convert", files={"file": (sample.name, sample.read_bytes())}, data={"outputs": "package"}
        )
        assert resp.status_code == 200
        opened = dict(api.open_package(resp.content))
    assert "flow.html" not in opened
    assert "flow.css" not in opened
    assert json.loads(opened["head.json"])["view_signature"] == "pm1:vo1"
    assert "flow_images" not in json.loads(opened["complete.json"])


def test_req_srv_042_standalone_render_api_embeds_matching_sheet_css_and_blocks_style_breakout() -> None:
    s1 = Sheet(
        "one",
        (GridCell("A1", "a", "a"),),
        col_widths=(ColumnWidth(1, 10.0),),
    )
    s2 = Sheet(
        "two",
        (
            GridCell("A1", "머리", "머리", CellFormat(bold=True, color="#1e3a8a", background="#dbeafe")),
            GridCell("A2", 123, "123", CellFormat(color="</style><script>alert(1)</script>")),
        ),
        col_widths=(ColumnWidth(1, 55.0),),
        row_heights=(RowHeight(1, 20.0),),
        frozen_rows=1,
    )
    base = api.parse(b"a\n1\n", filename="a.csv")
    canonical = dataclasses.replace(base, grids=(s1, s2))

    sheet_out = api.render_sheet(canonical, "two")
    parsed_sheet = _HtmlInspector(sheet_out)
    assert "link" not in parsed_sheet.tags
    assert parsed_sheet.tags.count("style") == 1
    assert [attr for attr, _ in parsed_sheet.attrs if attr == "style"] == []
    assert "script" not in parsed_sheet.tags and "alert(1)" not in sheet_out
    style_match = re.search(r"<style>(.*?)</style>", sheet_out, re.DOTALL)
    assert style_match is not None
    embedded_css = style_match.group(1)
    assert '<col class="de-w0">' in sheet_out
    assert ".de-w0{width:55ch}" in embedded_css and "width:10ch" not in embedded_css
    assert "position:sticky" in embedded_css and ".de-ft0{top:0pt}" in embedded_css
    assert "background:#dbeafe" in embedded_css

    with TestClient(create_app(ServerConfig())) as client:
        resp = client.post(
            "/v1/render",
            files={"canonical": ("input.json", api.to_json(canonical).encode("utf-8"))},
            data={"page": "0", "format": "html"},
        )
    assert resp.status_code == 200
    render_html = resp.text
    parsed_render = _HtmlInspector(render_html)
    assert "link" not in parsed_render.tags
    assert parsed_render.tags.count("style") == 1
    assert "script" not in parsed_render.tags and "alert(1)" not in render_html
    assert [attr for attr, _ in parsed_render.attrs if attr == "style"] == []
    assert "#de-tab-0:checked" in render_html and ".de-w1{width:55ch}" in render_html


def test_req_srv_042_excessive_sheet_tab_markup_is_counted_in_grid_budget() -> None:
    from docengine.errors import ErrorCode, ParseError

    # 35,000장 × (1,000자 이름 + 탭 마크업)은 GridBudget MAX_GRID_TEXT(32,000,000)를 넘겨 LIMIT_EXCEEDED로 막힌다.
    long_prefix = "가" * 1000
    sheets = tuple(Sheet(f"{long_prefix}{i}", ()) for i in range(35_000))
    base = api.parse(b"a\n1\n", filename="a.csv")
    canonical = dataclasses.replace(base, grids=sheets)
    with pytest.raises(ParseError) as exc_info:
        build_package(canonical, {})
    assert exc_info.value.code is ErrorCode.LIMIT_EXCEEDED
    assert "시트 탭" in exc_info.value.message
