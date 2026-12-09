"""xlsx 인쇄 보기를 조판 백엔드에 넘길 때 한국어판 Excel의 글꼴·행 높이·용지를 사본에 적는지 본다(TH-07, docs/mission/xlsxview13.md)."""

import dataclasses
import io
import re
import stat
import sys
import zipfile
from pathlib import Path

import pytest

from docengine import api
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard
from docengine.engines.xlsx.korean_print import korean_print_copy
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/main"
CALIBRI_MINOR = '<font><sz val="11"/><name val="Calibri"/><family val="2"/><scheme val="minor"/></font>'
CAMBRIA_MAJOR = '<font><b/><sz val="18"/><name val="Cambria"/><scheme val="major"/></font>'
ARIAL = '<font><sz val="10"/><name val="Arial"/></font>'
HANG_THEME = (
    '<a:minorFont><a:latin typeface="Calibri"/><a:font script="Hang" typeface="맑은 고딕"/></a:minorFont>'
    '<a:majorFont><a:latin typeface="Cambria"/><a:font script="Hang" typeface="맑은 고딕"/></a:majorFont>'
)
LATIN_THEME = (
    '<a:minorFont><a:latin typeface="Calibri"/></a:minorFont><a:majorFont><a:latin typeface="Cambria"/></a:majorFont>'
)
ROWS = (
    '<row r="1" ht="14.45"><c r="A1" t="inlineStr"><is><t>a</t></is></c></row>'
    '<row r="2"><c r="A2" t="inlineStr"><is><t>b</t></is></c></row>'
    '<row r="3" ht="18.75"><c r="A3" t="inlineStr"><is><t>c</t></is></c></row>'
    '<row r="4" ht="30" customHeight="1"><c r="A4" t="inlineStr"><is><t>d</t></is></c></row>'
)
MARGINS = '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
A4_SHEET = f'<sheetFormatPr defaultRowHeight="15"/><sheetData>{ROWS}</sheetData>{MARGINS}<pageSetup paperSize="9"/>'


def workbook(
    fonts: str = CALIBRI_MINOR,
    theme: str | None = HANG_THEME,
    sheet: str = A4_SHEET,
    application: str = "Microsoft Excel",
    prefix: str = "",
    print_area: bool = False,
) -> bytes:
    p = f"{prefix}:" if prefix else ""
    ns = f'xmlns{":" + prefix if prefix else ""}="{MAIN}"'
    relationships = (
        f'<Relationship Id="r1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="r2" Type="{REL}/styles" Target="styles.xml"/>'
    )
    if theme is not None:
        relationships += f'<Relationship Id="r3" Type="{REL}/theme" Target="theme/theme1.xml"/>'
    defined = (
        f'<{p}definedNames><{p}definedName name="_xlnm.Print_Area" localSheetId="0">S!$A$1:$A$4</{p}definedName></{p}definedNames>'
        if print_area
        else ""
    )
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="r1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<{p}workbook {ns} xmlns:r="{REL}"><{p}sheets><{p}sheet name="S" sheetId="1" r:id="r1"/></{p}sheets>{defined}</{p}workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PACKAGE_RELS}">{relationships}</Relationships>',
        "xl/styles.xml": f'<{p}styleSheet {ns}><{p}fonts count="2">{_prefixed(fonts, p)}</{p}fonts>'
        f'<{p}cellXfs count="1"><{p}xf numFmtId="0" fontId="0"/></{p}cellXfs></{p}styleSheet>',
        "xl/worksheets/sheet1.xml": f"<{p}worksheet {ns}>{_prefixed(sheet, p)}</{p}worksheet>",
        "docProps/app.xml": f'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>{application}</Application></Properties>',
    }
    if theme is not None:
        parts["xl/theme/theme1.xml"] = (
            f'<a:theme xmlns:a="{DRAWING}"><a:themeElements><a:fontScheme name="Office">{theme}</a:fontScheme></a:themeElements></a:theme>'
        )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _prefixed(xml: str, prefix: str) -> str:
    return re.sub(r"<(/?)(?=[a-zA-Z])", rf"<\1{prefix}", xml) if prefix else xml


def copied(data: bytes) -> bytes:
    return korean_print_copy(data, LimitGuard(DEFAULT_LIMITS[FormatCode.XLSX]))


def part(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name).decode("utf-8")


def row_tags(data: bytes) -> list[str]:
    return re.findall(r"<(?:\w+:)?row [^>]*>", part(data, "xl/worksheets/sheet1.xml"))


def test_theme_fonts_are_laid_out_with_the_hang_font_stand_in() -> None:
    styles = part(copied(workbook(fonts=CALIBRI_MINOR + CAMBRIA_MAJOR + ARIAL)), "xl/styles.xml")
    names = re.findall(r'<name val="([^"]*)"/>', styles)
    assert names == ["Liberation Sans", "Liberation Sans", "Arial"]
    assert "scheme" not in styles


def test_theme_without_hang_font_leaves_package_untouched() -> None:
    data = workbook(theme=LATIN_THEME)
    assert copied(data) == data


def test_rows_without_custom_height_get_the_korean_default_row_height() -> None:
    assert row_tags(copied(workbook())) == [
        '<row ht="16.68" customHeight="1" r="1">',
        '<row ht="16.68" customHeight="1" r="2">',
        '<row ht="18.75" customHeight="1" r="3">',
        '<row r="4" ht="30" customHeight="1">',
    ]


def test_default_row_height_is_raised_and_fixed() -> None:
    sheet = part(copied(workbook()), "xl/worksheets/sheet1.xml")
    assert '<sheetFormatPr defaultRowHeight="16.68" customHeight="1"/>' in sheet


def test_sheet_format_with_closing_tag_is_replaced_not_duplicated() -> None:
    sheet = A4_SHEET.replace(
        '<sheetFormatPr defaultRowHeight="15"/>', '<sheetFormatPr defaultRowHeight="15"></sheetFormatPr>'
    )
    out = part(copied(workbook(sheet=sheet)), "xl/worksheets/sheet1.xml")
    assert re.findall(r"<sheetFormatPr[^>]*>", out) == ['<sheetFormatPr defaultRowHeight="16.68" customHeight="1"/>']


def test_application_is_renamed_so_libreoffice_does_not_round_row_heights() -> None:
    assert "<Application>docengine</Application>" in part(copied(workbook()), "docProps/app.xml")


def test_application_part_counts_toward_the_expanded_size_limit() -> None:
    data = workbook(application="Microsoft Excel" + " " * 200_000)
    limits = dataclasses.replace(DEFAULT_LIMITS[FormatCode.XLSX], max_expanded_bytes=100_000)
    with pytest.raises(ParseError) as raised:
        korean_print_copy(data, LimitGuard(limits))
    assert raised.value.code is ErrorCode.LIMIT_EXCEEDED


def test_rows_and_application_stay_when_normal_font_is_not_a_theme_font() -> None:
    data = copied(workbook(fonts=ARIAL + CALIBRI_MINOR))
    assert row_tags(data) == row_tags(workbook())
    assert "<Application>Microsoft Excel</Application>" in part(data, "docProps/app.xml")


def test_rows_stay_when_normal_theme_font_is_not_11_points() -> None:
    data = copied(workbook(fonts=CALIBRI_MINOR.replace('"11"', '"10"')))
    assert row_tags(data) == row_tags(workbook())
    assert re.findall(r'<name val="([^"]*)"/>', part(data, "xl/styles.xml")) == ["Liberation Sans"]


def test_page_setup_without_paper_size_prints_on_a4() -> None:
    sheet = A4_SHEET.replace('<pageSetup paperSize="9"/>', '<pageSetup orientation="landscape"/>')
    out = part(copied(workbook(theme=None, sheet=sheet)), "xl/worksheets/sheet1.xml")
    assert '<pageSetup paperSize="9" orientation="landscape"/>' in out


def test_sheet_without_page_setup_gets_a4_page_setup_after_margins() -> None:
    sheet = A4_SHEET.replace('<pageSetup paperSize="9"/>', "<headerFooter><oddHeader>&amp;P</oddHeader></headerFooter>")
    out = part(copied(workbook(theme=None, sheet=sheet)), "xl/worksheets/sheet1.xml")
    assert f'{MARGINS}<pageSetup paperSize="9"/><headerFooter>' in out


def test_sheet_without_margins_gets_page_setup_before_following_parts() -> None:
    sheet = f"<sheetData>{ROWS}</sheetData><headerFooter/>"
    out = part(copied(workbook(theme=None, sheet=sheet)), "xl/worksheets/sheet1.xml")
    assert '</sheetData><pageSetup paperSize="9"/><headerFooter/>' in out


def test_sheet_ending_with_margins_gets_page_setup_before_its_end() -> None:
    sheet = f"<sheetData>{ROWS}</sheetData>{MARGINS}"
    out = part(copied(workbook(theme=None, sheet=sheet)), "xl/worksheets/sheet1.xml")
    assert out.endswith(f'{MARGINS}<pageSetup paperSize="9"/></worksheet>')


def test_given_paper_size_or_custom_paper_is_kept() -> None:
    letter = workbook(theme=None, sheet=A4_SHEET.replace('paperSize="9"', 'paperSize="1"'))
    custom = workbook(theme=None, sheet=A4_SHEET.replace('paperSize="9"', 'paperHeight="297mm" paperWidth="210mm"'))
    assert copied(letter) == letter
    assert copied(custom) == custom


def test_prefixed_spreadsheetml_parts_are_rewritten_too() -> None:
    data = copied(workbook(prefix="x"))
    assert re.findall(r'<x:name val="([^"]*)"/>', part(data, "xl/styles.xml")) == ["Liberation Sans"]
    assert '<x:row ht="16.68" customHeight="1" r="2">' in row_tags(data)


def _capturing_soffice(folder: Path) -> Path:
    """받은 원본을 received.xlsx로 남기고 결과 PDF를 내지 않는 가짜 LibreOffice."""
    script = folder / "fake_soffice"
    script.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, shutil, sys\n"
        f"shutil.copy(sys.argv[-1], {str(folder / 'received.xlsx')!r})\n"
        "sys.exit(1)\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def test_engine_hands_the_korean_print_copy_to_the_layout_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", str(_capturing_soffice(tmp_path)))
    for name in ("DOCENGINE_OFFICE_NODE_URL", "DOCENGINE_COMMERCIAL_RENDER_COMMAND", "DOCENGINE_RENDER_ORDER"):
        monkeypatch.delenv(name, raising=False)
    canonical = api.parse(workbook(print_area=True), filename="a.xlsx")
    received = (tmp_path / "received.xlsx").read_bytes()
    assert re.findall(r'<name val="([^"]*)"/>', part(received, "xl/styles.xml")) == ["Liberation Sans"]
    assert canonical.grids is not None and [cell.display for cell in canonical.grids[0].cells] == ["a", "b", "c", "d"]
