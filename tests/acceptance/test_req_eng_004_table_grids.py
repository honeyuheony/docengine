"""REQ-ENG-004·TH-61: 파일이나 정본에 적힌 표 크기를 실제 칸 수와 비교해, 격자를 만들기 전에 LIMIT_EXCEEDED로 막는다.

기준 값과 근거는 docengine.engines.limits와 docs/mission/table-guard.md에 있다.
"""

import json
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path
from typing import Any

import olefile
import pymupdf
import pytest
from external_inputs import corpus_root

from docengine import api
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    SCHEMA_VERSION,
    Border,
    Borders,
    Canonical,
    CellInfo,
    Document,
    Element,
    EngineLog,
    GridCell,
    IdStability,
    Kind,
    Metadata,
    Method,
    ResultVersion,
    Sheet,
    TableInfo,
)
from docengine.model.traverse import table_grid_problems
from docparse.document import Cell, ElementKind, Table
from docparse.document import Element as OkfElement
from docparse.errors import DocumentParseError
from docparse.render import render_text

#: 병합 칸이 있는 11×5 표(칸 40개)를 담은 실제 표본, 64,000바이트.
TABLE_BUG = corpus_root() / "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/table-bug.hwp"
#: table-bug.hwp 구역 0의 13번째 표 레코드(11×5, 칸 40개)와 첫 표 레코드(20×5, 칸 63개).
MERGED_TABLE, FIRST_TABLE = 12, 0
#: 칸 하나로 허용하는 자리보다 큰 크기. 고치기 전에도 격자를 만들지 않는 경로(parse·auto markdown)로만 확인한다.
WIDE = 100_000
#: TH-61: 문서 하나를 처리하는 프로세스의 최대 RSS 2GiB.
TH61_MIB = 2048
_TAG_TABLE, _TAG_LIST_HEADER = 0x10 + 61, 0x10 + 56
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)


def _records(data: bytes) -> list[list[Any]]:
    found, at = [], 0
    while at < len(data):
        header = struct.unpack_from("<I", data, at)[0]
        tag, level, size = header & 0x3FF, (header >> 10) & 0x3FF, header >> 20
        body_at = at + 4
        if size == 0xFFF:
            size = struct.unpack_from("<I", data, body_at)[0]
            body_at += 4
        found.append([tag, level, bytearray(data[body_at : body_at + size])])
        at = body_at + size
    return found


def _packed(tag: int, level: int, body: bytes) -> bytes:
    if len(body) < 0xFFF:
        return struct.pack("<I", tag | level << 10 | len(body) << 20) + bytes(body)
    return struct.pack("<II", tag | level << 10 | 0xFFF << 20, len(body)) + bytes(body)


def patched_hwp(
    out: Path, table: int, size: tuple[int, int] | None = None, first_cell_span: tuple[int, int] | None = None
) -> Path:
    """table-bug.hwp의 table번째 표 레코드 행·열 수나 첫 칸 머리의 (행 병합, 열 병합)만 고친 사본. 파일 길이는 그대로다."""
    shutil.copyfile(TABLE_BUG, out)
    with olefile.OleFileIO(str(out), write_mode=True) as ole:
        raw = ole.openstream("BodyText/Section0").read()
        records = _records(zlib.decompress(raw, -15))
        index = [i for i, record in enumerate(records) if record[0] == _TAG_TABLE][table]
        body = records[index][2]
        if size is not None:
            old_rows = struct.unpack_from("<H", body, 4)[0]
            row_sizes = body[18 : 18 + 2 * old_rows] + b"\0\0" * (size[0] - old_rows)
            records[index][2] = (
                body[:4] + struct.pack("<HH", *size) + body[8:18] + row_sizes + body[18 + 2 * old_rows :]
            )
        if first_cell_span is not None:
            cell = next(r for r in records[index + 1 :] if r[0] == _TAG_LIST_HEADER and r[1] == records[index][1])
            struct.pack_into("<HH", cell[2], 12, first_cell_span[1], first_cell_span[0])
        packer = zlib.compressobj(9, zlib.DEFLATED, -15)
        compressed = packer.compress(b"".join(_packed(*record) for record in records)) + packer.flush()
        assert len(compressed) <= len(raw)
        ole.write_stream("BodyText/Section0", compressed.ljust(len(raw), b"\0"))
    return out


_ODS_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
)


def _ods(out: Path, rows_xml: str, sheet_name: str = "S") -> Path:
    content = (
        f'<office:document-content {_ODS_NS} office:version="1.2"><office:body><office:spreadsheet>'
        f'<table:table table:name="{sheet_name}">{rows_xml}</table:table></office:spreadsheet></office:body></office:document-content>'
    )
    manifest = (
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
        '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>'
    )
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet", zipfile.ZIP_STORED)
        archive.writestr("META-INF/manifest.xml", manifest, zipfile.ZIP_DEFLATED)
        archive.writestr("content.xml", content, zipfile.ZIP_DEFLATED)
    return out


def _value(text: str, repeat: int = 1) -> str:
    repeated = f' table:number-columns-repeated="{repeat}"' if repeat > 1 else ""
    return f'<table:table-cell office:value-type="string"{repeated}><text:p>{text}</text:p></table:table-cell>'


def corner_ods(out: Path, rows: int, cols: int, sheet_name: str = "S") -> Path:
    """값 칸이 A1과 오른쪽 아래 끝 둘뿐이고 사이는 빈 행·빈 칸 반복으로 채운 시트."""
    return _ods(
        out,
        f"<table:table-row>{_value('a')}</table:table-row>"
        f'<table:table-row table:number-rows-repeated="{rows - 2}"><table:table-cell/></table:table-row>'
        f'<table:table-row><table:table-cell table:number-columns-repeated="{cols - 1}"/>{_value("b")}</table:table-row>',
        sheet_name,
    )


_XLSX_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_XLSX_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_XLSX_PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"


def _xlsx(out: Path, rows_xml: str, sheet_name: str = "S", shared_strings: tuple[str, ...] = ()) -> Path:
    shared_override = (
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
    )
    shared_rel = f'<Relationship Id="rId2" Type="{_XLSX_RELS}/sharedStrings" Target="sharedStrings.xml"/>'
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        f"{shared_override if shared_strings else ''}</Types>",
        "_rels/.rels": f'<Relationships xmlns="{_XLSX_PACKAGE}"><Relationship Id="rId1" Type="{_XLSX_RELS}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{_XLSX_MAIN}" xmlns:r="{_XLSX_RELS}"><sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{_XLSX_PACKAGE}"><Relationship Id="rId1" Type="{_XLSX_RELS}/worksheet" Target="worksheets/sheet1.xml"/>'
        f"{shared_rel if shared_strings else ''}</Relationships>",
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{_XLSX_MAIN}"><sheetData>{rows_xml}</sheetData></worksheet>',
    }
    if shared_strings:
        items = "".join(f"<si><t>{text}</t></si>" for text in shared_strings)
        parts["xl/sharedStrings.xml"] = f'<sst xmlns="{_XLSX_MAIN}" count="{len(shared_strings)}">{items}</sst>'
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return out


def corner_xlsx(out: Path, rows: int, last_col: str, sheet_name: str = "S") -> Path:
    return _xlsx(
        out,
        '<row r="1"><c r="A1" t="inlineStr"><is><t>a</t></is></c></row>'
        f'<row r="{rows}"><c r="{last_col}{rows}" t="inlineStr"><is><t>b</t></is></c></row>',
        sheet_name,
    )


def ticked_pdf(pages: int) -> bytes:
    """쪽마다 칸 4개(글 있는 칸 3개)인 표가 쪽 끝까지 차고, 칸을 나누지 않는 짧은 눈금이 격자선 후보를 196×194개로 늘린다."""
    step, margin, row_ticks, col_ticks = 7.0, 20.0, 196, 194
    width, height = step * (col_ticks + 2), step * (row_ticks + 2)
    document = pymupdf.open()
    for _ in range(pages):
        page = document.new_page(width=width + 2 * margin, height=height + 2 * margin)
        x0, y0, x1, y1 = margin, margin, margin + width, margin + height
        xm, ym = x0 + step * (col_ticks // 2 + 1) - step / 2, y0 + step * (row_ticks // 2 + 1) - step / 2
        shape = page.new_shape()
        for start, end in (((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x0, ym), (x1, ym))):
            shape.draw_line(start, end)
        for start, end in (((x0, y0), (x0, y1)), ((x1, y0), (x1, y1)), ((xm, y0), (xm, y1))):
            shape.draw_line(start, end)
        for i in range(col_ticks):
            if abs(x0 + step * (i + 1) - xm) > 2.5:
                shape.draw_line((x0 + step * (i + 1), y0 + 1.5), (x0 + step * (i + 1), y0 + 5.5))
        for j in range(row_ticks):
            if abs(y0 + step * (j + 1) - ym) > 2.5:
                shape.draw_line((x0 + 1.5, y0 + step * (j + 1)), (x0 + 5.5, y0 + step * (j + 1)))
        shape.finish(color=(0, 0, 0), width=0.5)
        shape.commit()
        for x, y, text in ((x0 + 20, y0 + 30, "alpha"), (xm + 20, ym + 30, "beta"), (x0 + 20, ym + 30, "gamma")):
            page.insert_text((x, y), text, fontsize=9)
    return document.tobytes()


L_GRID_ROWS, L_GRID_COLS = 196, 194


def l_grid_pdf(pages: int) -> bytes:
    """첫 행만 열마다, 첫 열만 행마다 나누고 나머지는 큰 칸 하나인 L자 격자를 쪽마다 그린다.

    모든 격자선이 어떤 칸의 시작이라 빈 격자선 지우기에 걸리지 않는다. 쪽마다 칸 수는 행 + 열이고 자리는 행 × 열이다.
    첫 행 글을 쪽마다 달리해 이은 쪽의 첫 행이 되풀이 머리글로 빠지지 않게 한다.
    """
    step, margin = 7.0, 20.0
    width, height = step * L_GRID_COLS, step * L_GRID_ROWS
    document = pymupdf.open()
    for number in range(pages):
        page = document.new_page(width=width + 2 * margin, height=height + 2 * margin)
        x0, y0, x1, y1 = margin, margin, margin + width, margin + height
        shape = page.new_shape()
        for start, end in (((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))):
            shape.draw_line(start, end)
        shape.draw_line((x0, y0 + step), (x1, y0 + step))
        shape.draw_line((x0 + step, y0), (x0 + step, y1))
        for i in range(1, L_GRID_COLS):
            shape.draw_line((x0 + step * i, y0), (x0 + step * i, y0 + step))
        for j in range(1, L_GRID_ROWS):
            shape.draw_line((x0, y0 + step * j), (x0 + step, y0 + step * j))
        shape.finish(color=(0, 0, 0), width=0.5)
        shape.commit()
        for i in range(L_GRID_COLS):
            page.insert_text((x0 + step * i + 1, y0 + 6), "abc"[number], fontsize=5)
        for j in range(1, L_GRID_ROWS):
            page.insert_text((x0 + 1, y0 + step * j + 6), "1", fontsize=5)
    return document.tobytes()


def element(kind: Kind, element_id: str, text: str | None = None, **fields: Any) -> Element:
    return Element(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), text=text, **fields)


def table(table_id: str, rows: int, cols: int, cells: list[tuple[int, int, int, int]]) -> Element:
    children = tuple(
        element(Kind.TABLE_CELL, f"{table_id}/c{n}", "x", cell=CellInfo(r, c, rs, cs, False, _NO_BORDERS))
        for n, (r, c, rs, cs) in enumerate(cells)
    )
    return element(Kind.TABLE, table_id, table=TableInfo(rows, cols), children=children)


def canonical_of(*body: Element, grids: tuple[Sheet, ...] | None = None) -> Canonical:
    return Canonical(
        SCHEMA_VERSION,
        ResultVersion(1, 1),
        Metadata(),
        Document(body, (), (), (), 0.0),
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
        pages=(),
        grids=grids,
    )


#: 경로 하나를 주소 공간 3.5GB로 묶은 하위 프로세스에서 돌려 결과 코드와 최대 RSS(MiB)를 낸다. 엔진 프로세스도 그 상한을 물려받는다.
MEASURE_SCRIPT = """
import resource; resource.setrlimit(resource.RLIMIT_AS, (3_500_000 * 1024,) * 2)
import json, sys
from pathlib import Path


def main():
    from docengine import api
    from docengine.errors import ParseError
    import docparse
    from docparse.errors import DocumentParseError
    from docparse.render import render_text
    path, operation = Path(sys.argv[1]), sys.argv[2]
    try:
        if operation == "read_table_grid":
            render_text(list(docparse.read_table_grid(path).elements))
        else:
            api.to_markdown(api.parse(path), table_style=operation)
        code = "OK"
    except ParseError as error:
        code = error.code.value
    except DocumentParseError as error:
        code = str(error).split(":")[0]
    print(json.dumps({"code": code, "caller": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
                      "engine": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024}))


if __name__ == "__main__":
    main()
"""


def measured(path: Path, operation: str) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, "-c", MEASURE_SCRIPT, str(path), operation],
        capture_output=True, text=True, timeout=600, check=True,
    )  # fmt: skip
    return json.loads(done.stdout.strip().splitlines()[-1])


def limit_exceeded(call: Any) -> str:
    with pytest.raises(ParseError) as raised:
        call()
    assert raised.value.code is ErrorCode.LIMIT_EXCEEDED
    return raised.value.message


@pytest.mark.corpus
@pytest.mark.parametrize("operation", ["auto", "flatten", "read_table_grid"])
def test_hwp5_table_record_size_10000x10000_is_limit_exceeded_within_th61(tmp_path: Path, operation: str) -> None:
    path = patched_hwp(tmp_path / "wide.hwp", MERGED_TABLE, size=(10_000, 10_000))

    result = measured(path, operation)

    assert path.stat().st_size == 64_000
    assert result["code"] == "LIMIT_EXCEEDED"
    assert result["caller"] < TH61_MIB and result["engine"] < TH61_MIB


@pytest.mark.parametrize("operation", ["auto", "flatten", "read_table_grid"])
def test_ods_sheet_range_10000x100_with_two_values_is_limit_exceeded_within_th61(
    tmp_path: Path, operation: str
) -> None:
    path = corner_ods(tmp_path / "range.ods", 10_000, 100)

    result = measured(path, operation)

    assert path.stat().st_size < 1024
    assert result["code"] == "LIMIT_EXCEEDED"
    assert result["caller"] < TH61_MIB and result["engine"] < TH61_MIB


@pytest.mark.corpus
def test_hwp5_wide_table_with_few_cells_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    path = patched_hwp(tmp_path / "wide.hwp", FIRST_TABLE, size=(5, 60_000))

    message = limit_exceeded(lambda: api.parse(path))

    assert "칸 63개" in message


@pytest.mark.corpus
def test_hwp5_cell_span_past_the_table_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    path = patched_hwp(tmp_path / "span.hwp", MERGED_TABLE, first_cell_span=(60_000, 2))

    message = limit_exceeded(lambda: api.parse(path))

    # 조판 전 행 병합 비용 검사(engines/hwp/layout_cost.py)가 조판 뒤 표 격자 검사보다 먼저 걸린다.
    assert "행 병합 비용(3,599,940,723)" in message


@pytest.mark.corpus
def test_hwp5_unpatched_sample_still_parses_with_its_table_sizes() -> None:
    canonical = api.parse(TABLE_BUG)

    sizes = [(e.table.rows, e.table.cols) for e in _tables(canonical) if e.table is not None]

    assert sizes[:2] == [(20, 5), (9, 4)]
    assert (11, 5) in sizes


def _tables(canonical: Canonical) -> list[Element]:
    from docengine.model import iter_all_elements

    return [e for e in iter_all_elements(canonical.document) if e.kind is Kind.TABLE]


def test_ods_sheet_range_with_two_values_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    message = limit_exceeded(lambda: api.parse(corner_ods(tmp_path / "range.ods", 1_000, 100)))

    assert "실제 칸 2개" in message


def test_ods_empty_slots_count_as_records_like_value_cells(tmp_path: Path) -> None:
    # 값 칸 3만 개가 50만 자리 범위를 덮어 칸 수 기준은 통과한다. 빈 자리 47만 개가 칸 요소가 되어 ods 기록 상한을 넘는다.
    path = _ods(
        tmp_path / "dense.ods",
        f'<table:table-row>{_value("v", 3)}<table:table-cell table:number-columns-repeated="46"/>{_value("e")}</table:table-row>'
        f'<table:table-row table:number-rows-repeated="9999">{_value("v", 3)}</table:table-row>',
    )

    result = measured(path, "auto")

    assert result["code"] == "LIMIT_EXCEEDED"
    assert result["caller"] < TH61_MIB and result["engine"] < TH61_MIB


def test_xlsx_sheet_range_with_two_values_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    message = limit_exceeded(lambda: api.parse(corner_xlsx(tmp_path / "range.xlsx", 10_000, "J")))

    assert "실제 칸 2개" in message


def test_pdf_table_stitched_over_pages_is_limit_exceeded_at_parse() -> None:
    [one_page] = _tables(api.parse(l_grid_pdf(1), "l-grid.pdf"))
    assert one_page.table is not None
    assert (one_page.table.rows, one_page.table.cols) == (L_GRID_ROWS, L_GRID_COLS)
    pages = 3
    cells = pages * (L_GRID_ROWS + L_GRID_COLS)

    message = limit_exceeded(lambda: api.parse(l_grid_pdf(pages), "l-grid.pdf"))

    assert f"실제 칸 {cells}개" in message


def test_pdf_ticked_table_on_one_page_is_read_as_four_cells() -> None:
    canonical = api.parse(ticked_pdf(1), "ticked.pdf")

    [found] = _tables(canonical)

    assert found.table is not None and (found.table.rows, found.table.cols) == (2, 2)
    assert len(found.children) == 4


def test_markdown_of_uploaded_canonical_with_wide_table_is_limit_exceeded() -> None:
    canonical = canonical_of(table("t", 1, WIDE, [(0, 0, 1, 1)]))

    message = limit_exceeded(lambda: api.to_markdown(canonical))

    assert "표 t" in message


def test_markdown_table_at_the_allowed_size_is_written_and_one_more_slot_is_not() -> None:
    from docengine.model.grid import GRID_SLOTS_PER_CELL, GRID_SLOTS_SLACK

    allowed = GRID_SLOTS_PER_CELL * 1 + GRID_SLOTS_SLACK

    written = api.to_markdown(canonical_of(table("t", 1, allowed, [(0, 0, 1, 1)])))
    limit_exceeded(lambda: api.to_markdown(canonical_of(table("t", 1, allowed + 1, [(0, 0, 1, 1)]))))

    assert written.count("|") == 2 * (allowed + 1)


def test_markdown_tables_each_allowed_but_over_the_document_total_are_limit_exceeded() -> None:
    from docengine.model.grid import GRID_SLOTS_PER_CELL, GRID_SLOTS_SLACK, MAX_GRID_SLOTS

    cols = GRID_SLOTS_PER_CELL + GRID_SLOTS_SLACK
    tables = [table(f"t{n}", 1, cols, [(0, 0, 1, 1)]) for n in range(MAX_GRID_SLOTS // cols + 1)]

    message = limit_exceeded(lambda: api.chunk(canonical_of(*tables)))

    assert "문서 상한" in message


def test_markdown_cell_span_past_the_table_is_limit_exceeded() -> None:
    canonical = canonical_of(table("t", 2, 2, [(0, 0, 1, 1), (0, 1, 1, 1), (1, 0, 1, 1), (1, 1, WIDE, 1)]))

    limit_exceeded(lambda: api.to_markdown(canonical, table_style="flatten"))


def test_markdown_overlapping_cell_spans_are_limit_exceeded() -> None:
    # 200×200 격자는 칸 100개로 허용하는 자리 안이지만, 칸마다 격자 전체를 덮어 병합 넓이 합이 400만이다.
    canonical = canonical_of(table("t", 200, 200, [(0, 0, 200, 200)] * 100))

    message = limit_exceeded(lambda: api.to_markdown(canonical, table_style="flatten"))

    assert "자리 4000000개" in message


def test_sheet_view_of_uploaded_cells_far_apart_is_limit_exceeded() -> None:
    sheet = Sheet("S", (GridCell("A1", "a", "a"), GridCell(f"B{WIDE}", "b", "b")))

    message = limit_exceeded(lambda: api.render_sheet(canonical_of(grids=(sheet,)), "S"))

    assert "시트 S" in message


def test_sheet_view_of_dense_cells_is_written() -> None:
    sheet = Sheet("S", tuple(GridCell(f"{col}{row}", row, str(row)) for row in range(1, 4) for col in "AB"))

    html = api.render_sheet(canonical_of(grids=(sheet,)), "S")

    assert html.count("<td") == 6


def test_docling_export_of_wide_table_is_limit_exceeded() -> None:
    canonical = canonical_of(table("t", WIDE, 1, [(0, 0, 1, 1)]))

    limit_exceeded(lambda: api.export_docling(canonical))


def test_docling_export_of_cell_placed_past_the_table_is_limit_exceeded() -> None:
    canonical = canonical_of(table("t", 2, 2, [(0, 0, 1, 1), (0, 1, 1, 1), (1, 0, 1, 1), (WIDE, 1, 1, 1)]))

    message = limit_exceeded(lambda: api.export_docling(canonical))

    assert f"자리 {(WIDE + 1) * 2}개" in message


def test_docparse_render_text_of_wide_table_is_parse_error() -> None:
    wide = OkfElement(ElementKind.TABLE, 1, table=Table(1, WIDE, [Cell("x", 0, 0)]))

    with pytest.raises(DocumentParseError) as raised:
        render_text([wide])

    assert "LIMIT_EXCEEDED" in str(raised.value)


def test_docparse_render_text_of_small_table_keeps_rows() -> None:
    small = OkfElement(ElementKind.TABLE, 1, table=Table(2, 2, [Cell("a", 0, 0), Cell("b", 1, 1)]))

    assert render_text([small]) == "| a |  |\n| --- | --- |\n|  | b |"


#: 격자에 되풀이해 넣는 글자 수의 문서 상한(3,200만)을 넉넉히 넘기는 곱.
LONG = 600
SIDE = 256


def test_flatten_merged_text_copied_over_its_slots_is_limit_exceeded() -> None:
    # 칸 하나가 256×256을 덮고 글이 600자라, flatten이 그 글을 65,536자리에 넣으면 3,932만 자다.
    cell = element(Kind.TABLE_CELL, "t/c0", "가" * LONG, cell=CellInfo(0, 0, SIDE, SIDE, False, _NO_BORDERS))
    canonical = canonical_of(element(Kind.TABLE, "t", table=TableInfo(SIDE, SIDE), children=(cell,)))

    message = limit_exceeded(lambda: api.to_markdown(canonical, table_style="flatten"))

    assert "되풀이해 넣는 글자" in message


def test_auto_markdown_writes_merged_text_once() -> None:
    cell = element(Kind.TABLE_CELL, "t/c0", "가" * LONG, cell=CellInfo(0, 0, SIDE, SIDE, False, _NO_BORDERS))
    canonical = canonical_of(element(Kind.TABLE, "t", table=TableInfo(SIDE, SIDE), children=(cell,)))

    assert api.to_markdown(canonical).count("가" * LONG) == 1


def test_ods_long_sheet_name_over_a_wide_range_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    path = corner_ods(tmp_path / "name.ods", SIDE, SIDE, "가" * LONG)

    message = limit_exceeded(lambda: api.parse(path))

    assert "되풀이해 넣는 글자" in message


def test_xlsx_long_sheet_name_over_a_wide_range_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    path = corner_xlsx(tmp_path / "name.xlsx", SIDE, "IV", "가" * LONG)

    message = limit_exceeded(lambda: api.parse(path))

    assert "되풀이해 넣는 글자" in message


def test_ods_sheet_name_longer_than_the_limit_is_limit_exceeded(tmp_path: Path) -> None:
    message = limit_exceeded(lambda: api.parse(corner_ods(tmp_path / "name.ods", 3, 3, "가" * 1025)))

    assert "시트 이름이 1025자" in message


def test_xlsx_sheet_name_at_the_limit_is_read_and_one_more_letter_is_not(tmp_path: Path) -> None:
    canonical = api.parse(corner_xlsx(tmp_path / "at.xlsx", 3, "C", "가" * 1024))
    limit_exceeded(lambda: api.parse(corner_xlsx(tmp_path / "over.xlsx", 3, "C", "가" * 1025)))

    assert [sheet.name for sheet in canonical.grids or ()] == ["가" * 1024]


def test_ods_long_text_repeated_over_many_cells_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    # 글 1,000자 칸 하나를 200열 × 200행으로 반복한다. 칸은 4만 개라 기록 상한 안이지만 글은 8천만 자가 된다.
    repeated = f'<table:table-row table:number-rows-repeated="200">{_value("가" * 1000, 200)}</table:table-row>'
    path = _ods(tmp_path / "repeat.ods", repeated)

    message = limit_exceeded(lambda: api.parse(path))

    assert path.stat().st_size < 2048
    assert "반복한 시트 칸" in message


def test_xlsx_shared_string_used_by_many_cells_is_limit_exceeded_at_parse(tmp_path: Path) -> None:
    rows = "".join(f'<row r="{r}"><c r="A{r}" t="s"><v>0</v></c></row>' for r in range(1, 40_001))
    path = _xlsx(tmp_path / "shared.xlsx", rows, shared_strings=("가" * 1000,))

    message = limit_exceeded(lambda: api.parse(path))

    assert "공유 문자열" in message


def test_sheet_view_with_every_row_and_column_frozen_is_limit_exceeded() -> None:
    # 1000×1000 보기에 값 칸 62,500개라 자리 기준은 통과하지만, 고정 칸 100만 개마다 style이 붙는다.
    values = tuple(GridCell(f"{_column(c)}{r}", "x", "x") for r in range(751, 1001) for c in range(750, 1000))
    sheet = Sheet("S", values, frozen_rows=1000, frozen_cols=1000)

    message = limit_exceeded(lambda: api.render_sheet(canonical_of(grids=(sheet,)), "S"))

    assert "고정 칸" in message


def test_sheet_view_with_a_frozen_header_row_is_written() -> None:
    sheet = Sheet(
        "S", tuple(GridCell(f"{col}{row}", row, str(row)) for row in range(1, 4) for col in "AB"), frozen_rows=1
    )

    html = api.render_sheet(canonical_of(grids=(sheet,)), "S")

    assert len(re.findall(r'class="[^"]*\bfrozen\b[^"]*"', html)) == 2


def _column(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def test_html_filler_cells_under_deep_long_tags_are_limit_exceeded() -> None:
    # 1,000자 이름 태그 30겹 안의 40×40 표에서 채움 칸 1,560개가 3만 자 표 주소를 하나씩 갖는다.
    tag = "x" + "a" * 999
    table_html = '<table><tr><td colspan="40">h</td></tr>' + "<tr></tr>" * 39 + "</table>"
    html = "<html><body>" + f"<{tag}>" * 30 + table_html + f"</{tag}>" * 30 + "</body></html>"

    message = limit_exceeded(lambda: api.parse(html.encode(), "deep.html"))

    assert "채움 칸" in message


def test_invariant_check_reports_the_limit_instead_of_every_empty_slot() -> None:
    problems = table_grid_problems(table("t", 1, WIDE, [(0, 0, 1, 1)]))

    assert len(problems) == 1
    assert "실제 칸 1개" in problems[0]
