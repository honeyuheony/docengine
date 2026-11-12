"""REQ-ENG-044·REQ-MOD-044·TH-07: xlsx는 시트마다 격자 모델과 문서 모델을 갖고, 표시 문자열은 숫자 서식 규칙을 따른다."""

import dataclasses
import io
import zipfile

import pytest

from docengine import api
from docengine.engines import DEFAULT_LIMITS, REGISTRY, EngineOptions
from docengine.engines.xlsx.number_format import BUILTIN_FORMATS, display_number, display_text
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode, IdStability, Kind, invariant_problems, iter_all_elements
from docengine.model.serialize import from_json

MAIN_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL_NS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL_ROOT = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CONTENT_TYPES = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>'
)
STYLES = (
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
    '<fonts count="2"><font/><font><b/><i val="1"/></font></fonts>'
    '<cellXfs count="3"><xf numFmtId="0" fontId="0"/><xf numFmtId="164" fontId="0"/><xf numFmtId="0" fontId="1"/></cellXfs>'
)


def build_xlsx(
    sheets: dict[str, str],
    *,
    shared: str = "",
    workbook_pr: str = "",
    hidden: tuple[str, ...] = (),
    chartsheet: bool = False,
    skip: tuple[str, ...] = (),
) -> bytes:
    tags = "".join(
        f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"{' state="hidden"' if name in hidden else ""}/>'
        for i, name in enumerate(sheets, 1)
    )
    relationships = "".join(
        f'<Relationship Id="rId{i}" Type="{REL_TYPE}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(sheets) + 1)
    )
    if chartsheet:
        tags += '<sheet name="도표" sheetId="90" r:id="rIdChart"/>'
        relationships += f'<Relationship Id="rIdChart" Type="{REL_TYPE}/chartsheet" Target="charts/c1.xml"/>'
    parts = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": f'{REL_ROOT}<Relationship Id="rId1" Type="{REL_TYPE}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f"<workbook {MAIN_NS} {REL_NS}>{workbook_pr}<sheets>{tags}</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": f"{REL_ROOT}{relationships}</Relationships>",
        "xl/styles.xml": f"<styleSheet {MAIN_NS}>{STYLES}</styleSheet>",
        "xl/sharedStrings.xml": f"<sst {MAIN_NS}>{shared}</sst>",
    }
    for i, inner in enumerate(sheets.values(), 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = f"<worksheet {MAIN_NS}>{inner}</worksheet>"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            if name not in skip:
                archive.writestr(name, content)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("value", "code", "expected"),
    [
        (1234567890000.0, "General", "1.23457E+12"),
        (0.001234567, "General", "0.001234567"),
        (4294967296.5, "General", "4294967297"),
        (-1.0, "0;0", "1"),
        (0.0, '"a";"b";"c"', "c"),
        (1234.5, "#,##0.00", "1,234.50"),
        (1234.0, "#.0000,", "1.2340"),
        (0.5, "0%", "50%"),
        (12345.0, "##0.0E+0", "12.3E+3"),
        (12.3456789, "# ??/??", "12 28/81"),
        (0.3, "# ?/?", " 2/7"),
        (1.0, "# ?/2", "1    "),
        (43831.0, "yyyy-mm-dd", "2020-01-01"),
        (60.0, "yyyy-mm-dd", "1900-02-29"),
        (0.7, "hh:mm AM/PM", "04:48 PM"),
        (0.70707, "hh .00 .000", "16 .84 .848"),
        (2.9999999999999996, "[h]:mm:ss", "72:00:00"),
        (3000000.0, "yyyy", ""),
        (51.0, "[=50]General;[Blue]000", "051"),
        (3.14159, "[$₹-4009]\\ #,##0.00", "₹ 3.14"),
        (1.0, '_($* #,##0_);_($* (#,##0);_($* "-"_);_(@_)', " $1 "),
    ],
)
def test_th_07_number_display(value: float, code: str, expected: str) -> None:
    assert display_number(value, code) == expected


def test_th_07_1904_system_counts_from_1904() -> None:
    assert display_number(0.0, "yyyy-mm-dd", date1904=True) == "1904-01-01"
    assert display_number(0.0, "dddd", date1904=True) == "Friday"


@pytest.mark.parametrize(("code", "expected"), [("@@", "xx"), ("0", "x"), ('"a";"b";"c";"d"', "d"), ("_(@_)", " x ")])
def test_th_07_text_display(code: str, expected: str) -> None:
    assert display_text("x", code) == expected


def test_th_07_builtin_format_14_is_us_english() -> None:
    assert display_number(43831.0, BUILTIN_FORMATS[14]) == "1/1/20"


def test_req_eng_044_registered_without_extra_packages() -> None:
    assert FormatCode.XLSX in REGISTRY.registered_formats()


def test_req_eng_044_cell_values_and_grid_fields() -> None:
    sheet = (
        '<sheetViews><sheetView workbookViewId="0"><pane xSplit="1" ySplit="2" state="frozen"/></sheetView></sheetViews>'
        '<cols><col min="2" max="3" width="9.5"/></cols>'
        '<sheetData><row r="1" ht="30" customHeight="1">'
        '<c r="A1" t="s"><v>0</v></c><c r="B1" s="1"><v>43831</v></c><c r="C1" t="b" s="2"><v>1</v></c>'
        '</row><row r="2" ht="10">'
        '<c r="A2" t="e"><v>#N/A</v></c><c r="B2"><f>1+1</f><v>7</v></c><c r="C2" t="inlineStr"><is><t>안</t></is></c>'
        "</row></sheetData>"
    )
    shared = '<si><t>가</t><rPh sb="0" eb="1"><t>읽기</t></rPh><r><t xml:space="preserve"> 나</t></r></si>'
    data = build_xlsx({"첫": sheet}, shared=shared)
    canonical = api.parse(data, filename="a.xlsx")
    assert canonical.pages is None
    assert canonical.id_stability is IdStability.SOURCE
    assert canonical.metadata.format is FormatCode.XLSX
    assert canonical.grids is not None
    grid = canonical.grids[0]
    cells = {cell.ref: cell for cell in grid.cells}
    assert cells["A1"].value == "가 나"
    assert (cells["B1"].value, cells["B1"].display) == (43831.0, "2020-01-01")
    assert cells["B1"].format is not None and cells["B1"].format.number_format == "yyyy-mm-dd"
    assert (cells["C1"].value, cells["C1"].display) == (True, "TRUE")
    assert cells["C1"].format is not None and cells["C1"].format.bold and cells["C1"].format.italic
    assert (cells["A2"].value, cells["A2"].display) == ("#N/A", "#N/A")
    assert (cells["B2"].value, cells["B2"].display) == (7.0, "7")
    assert cells["C2"].value == "안"
    assert (grid.frozen_rows, grid.frozen_cols) == (2, 1)
    assert [(w.col, w.width) for w in grid.col_widths] == [(2, 9.5), (3, 9.5)]
    assert [(h.row, h.height) for h in grid.row_heights] == [(1, 30.0)]
    assert invariant_problems(canonical) == []
    assert from_json(api.to_json(canonical)) == canonical
    assert api.to_json(canonical) == api.to_json(api.parse(data, filename="b.xlsx"))


def test_req_eng_044_sheet_order_hidden_sheet_and_no_chartsheet() -> None:
    data = build_xlsx(
        {"둘": "<sheetData/>", "하나": '<sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData>'},
        hidden=("둘",),
        chartsheet=True,
    )
    canonical = api.parse(data, filename="a.xlsx")
    assert canonical.grids is not None
    assert [sheet.name for sheet in canonical.grids] == ["둘", "하나"]
    first, second = canonical.document.body
    assert (first.kind, first.hidden, first.children) == (Kind.SHEET, True, ())
    assert second.children[0].kind is Kind.TABLE


def test_req_mod_044_merges_keep_table_invariant() -> None:
    sheet = (
        '<sheetData><row r="2"><c r="B2"><v>1</v></c><c r="D2"><v>2</v></c></row>'
        '<row r="3"><c r="D3"><v>3</v></c></row></sheetData>'
        '<mergeCells count="3"><mergeCell ref="B2:C3"/><mergeCell ref="C3:D3"/><mergeCell ref="D3:Z9"/></mergeCells>'
    )
    canonical = api.parse(build_xlsx({"S": sheet}), filename="a.xlsx")
    assert canonical.grids is not None
    assert canonical.grids[0].merges == ("B2:C3", "C3:D3", "D3:Z9")
    assert invariant_problems(canonical) == []
    elements = {e.id: e for e in iter_all_elements(canonical.document)}
    table = elements["S!B2:D3"]
    assert table.table is not None and (table.table.rows, table.table.cols) == (2, 3)
    merged = elements["S!B2"]
    assert merged.cell is not None and (merged.cell.row_span, merged.cell.col_span) == (2, 2)
    assert merged.grid_anchor is not None and merged.grid_anchor.cells == "B2:C3"
    assert merged.text == "1"
    assert "S!C2" not in elements


def test_req_eng_044_doctype_is_refused() -> None:
    shared = "<si><t>x</t></si>"
    data = build_xlsx({"S": "<sheetData/>"}, shared=shared)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            if name == "xl/sharedStrings.xml":
                content = b'<!DOCTYPE s [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + content
            target.writestr(name, content)
    with pytest.raises(ParseError) as info:
        api.parse(out.getvalue(), filename="a.xlsx")
    assert info.value.code is ErrorCode.CORRUPT


def test_req_eng_044_missing_workbook_part_is_corrupt() -> None:
    with pytest.raises(ParseError) as info:
        api.parse(build_xlsx({"S": "<sheetData/>"}, skip=("xl/workbook.xml",)), filename="a.xlsx")
    assert info.value.code is ErrorCode.CORRUPT


def test_req_eng_044_broken_sheet_xml_is_corrupt() -> None:
    with pytest.raises(ParseError) as info:
        api.parse(build_xlsx({"S": "<sheetData><row>"}), filename="a.xlsx")
    assert info.value.code is ErrorCode.CORRUPT


def test_req_eng_044_cell_area_limit_applies_before_allocation() -> None:
    sheet = '<sheetData><row r="1"><c r="A1"><v>1</v></c></row><row r="99"><c r="Z99"><v>2</v></c></row></sheetData>'
    limits = dataclasses.replace(DEFAULT_LIMITS[FormatCode.XLSX], max_records=100)
    with pytest.raises(ParseError) as info:
        api.parse(build_xlsx({"S": sheet}), filename="a.xlsx", options=EngineOptions(limits=limits))
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_044_repeated_shared_string_counts_as_expanded_size() -> None:
    cells = "".join(f'<c r="{chr(65 + i)}1" t="s"><v>0</v></c>' for i in range(20))
    data = build_xlsx(
        {"S": f'<sheetData><row r="1">{cells}</row></sheetData>'}, shared=f"<si><t>{'가' * 5000}</t></si>"
    )
    limits = dataclasses.replace(DEFAULT_LIMITS[FormatCode.XLSX], max_expanded_bytes=60_000)
    with pytest.raises(ParseError) as info:
        api.parse(data, filename="a.xlsx", options=EngineOptions(limits=limits))
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED
