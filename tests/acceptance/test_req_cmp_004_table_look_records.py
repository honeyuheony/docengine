"""REQ-CMP-004: read_table_grid의 칸 폭·높이·세로 정렬·테두리와 run의 장평·자간·밑줄은 원본 hwp 기록 값이다.

근거: 3차 회사 대조. docparse는 칸 기록(LIST_HEADER)의 폭·높이를 100으로 나누고, 속성 5~6번 비트를 TOP·CENTER·BOTTOM으로,
테두리 선 종류 코드 0~17을 HWPX 이름으로(0은 None) 옮기며 굵기를 줄이지 않는다. run의 장평·자간은 글자 모양 기록의 한글 값이다.
d01 「구분」 칸 높이는 docparse 2.82다. 기대값은 시험이 rea_hwp로 원본 기록을 직접 읽어 구한다.
"""

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp.binary.models.controls import CellListHeader
from docengine.engines.hwp.binary.models.docinfo import CharShape
from docparse.assemble import TableGrid
from docparse.layout import CellLook

pytestmark = pytest.mark.corpus

#: HWPX 선 종류 이름(코드 0~17). 3차 대조가 밝힌 docparse 표다.
HWPX_LINE_KINDS = (
    "NONE", "SOLID", "DOT", "DASH", "DASH_DOT", "DASH_DOT_DOT", "LONG_DASH", "CIRCLE", "DOUBLE_SLIM", "SLIM_THICK",
    "THICK_SLIM", "SLIM_THICK_SLIM", "WAVE", "DOUBLE_WAVE", "THICK_3D", "THICK_3D_LIFTED", "3D", "3D_LIFTED",
)  # fmt: skip


@pytest.fixture(scope="module", params=["d01", "d02", "d04"])
def sample(request: pytest.FixtureRequest) -> tuple[str, TableGrid, HwpDocument]:
    path = SAMPLES / COMPANY_SAMPLES[request.param]
    return request.param, docparse.read_table_grid(path), HwpDocument.open(path.read_bytes())


def grid_of(name: str) -> tuple[TableGrid, HwpDocument]:
    path = SAMPLES / COMPANY_SAMPLES[name]
    return docparse.read_table_grid(path), HwpDocument.open(path.read_bytes())


def cell_record(document: HwpDocument, table: str, row: int, col: int) -> tuple[CellListHeader, list[CharShape]]:
    """표 TABLE 기록 위치와 (행, 열)로 칸 기록과 그 칸 문단들이 쓰는 글자 모양을 찾는다."""
    section, index = (int(part) for part in table.split(":"))
    records = document.section_records(section)
    level = records[index].level
    for at in range(index + 1, len(records)):
        header = records[at].model
        if records[at].level == level and isinstance(header, CellListHeader) and (header.row, header.col) == (row, col):
            shapes: list[CharShape] = []
            for inside in range(at + 1, len(records)):
                if records[inside].level < level or isinstance(records[inside].model, CellListHeader):
                    break
                if records[inside].level == level and records[inside].tag == tags.PARA_HEADER:
                    paragraph = document.paragraph(section, inside)
                    shapes += [document.styles.char_shapes[shape] for _, shape in paragraph.char_shape_runs]
            return header, shapes
    raise AssertionError(f"{table} ({row}, {col}) 칸 기록이 없다")


def test_d01_first_cell_size_and_vertical_align_are_the_stored_cell_values() -> None:
    grid, document = grid_of("d01")
    look: CellLook = grid.tables["0:75"].cells[(0, 0)]
    header, _ = cell_record(document, "0:75", 0, 0)

    assert (look.text, look.height_pt, look.width_pt, look.vertical_align) == ("구분", 2.82, 50.45, "CENTER")
    assert (header.height, header.width, header.vert_align) == (282, 5045, 1)


def test_border_width_is_not_rounded() -> None:
    grid, _ = grid_of("d01")
    right = grid.tables["0:75"].cells[(0, 0)].right

    assert right is not None and right.width_pt == pytest.approx(0.12 * 72 / 25.4, rel=1e-12) and right.width_pt != 0.34


def test_border_kinds_follow_the_line_kind_code_names(sample: tuple[str, TableGrid, HwpDocument]) -> None:
    _, grid, document = sample
    pairs: set[tuple[int, str | None]] = set()
    for table, look in grid.tables.items():
        for (row, col), cell in look.cells.items():
            header, _ = cell_record(document, table, row, col)
            fill = document.styles.border_fill(header.border_fill_id)
            assert fill is not None
            for line, side in zip(
                (fill.left, fill.right, fill.top, fill.bottom),
                (cell.left, cell.right, cell.top, cell.bottom),
                strict=True,
            ):
                pairs.add((line.line_type, side.kind if side is not None else None))

    assert all(kind == (HWPX_LINE_KINDS[code] if code else None) for code, kind in pairs)


def test_d04_dash_lines_come_out_as_dash_not_dot() -> None:
    grid, _ = grid_of("d04")
    kinds = [
        side.kind
        for look in grid.tables.values()
        for cell in look.cells.values()
        for side in (cell.left, cell.right, cell.top, cell.bottom)
        if side
    ]

    assert kinds.count("DASH") == 1237 and "DOT" not in kinds


def test_a_run_over_two_char_shapes_takes_the_ratio_of_its_first_character() -> None:
    """「1.4」는 원본에서 「1」이 장평 60, 「.4」가 70이다. run이 첫 글자의 글자 모양을 쓴다는 규칙은 추론이다."""
    grid, document = grid_of("d04")
    (run,) = grid.tables["0:689"].cells[(2, 1)].runs
    _, shapes = cell_record(document, "0:689", 2, 1)

    assert (run.text, run.ratio) == ("1.4", 60)
    assert shapes[0].ratios[0] == 60


def test_run_spacing_is_the_stored_hangul_spacing() -> None:
    grid, document = grid_of("d02")
    run = next(
        run for run in grid.tables["0:2312"].cells[(1, 0)].runs if run.text.startswith("◆ 쓰기능력 진단척도 개발")
    )
    _, shapes = cell_record(document, "0:2312", 1, 0)

    assert (run.ratio, run.spacing) == (90, -3)
    assert (90, -3) in {(shape.ratios[0], shape.spacings[0]) for shape in shapes}


def test_run_ratio_and_spacing_come_from_the_hangul_slot_not_the_latin_one() -> None:
    grid, document = grid_of("d11")
    (run,) = grid.tables["2:5858"].cells[(0, 4)].runs
    _, shapes = cell_record(document, "2:5858", 0, 4)

    assert (run.text, run.ratio, run.spacing) == ("주무관", 98, 2)
    assert {(shape.ratios[0], shape.spacings[0], shape.ratios[1], shape.spacings[1]) for shape in shapes} == {
        (98, 2, 100, 8)
    }


def test_underline_is_true_only_for_the_below_text_underline_kind() -> None:
    grid, document = grid_of("d04")
    underlined = {
        (table, position)
        for table, look in grid.tables.items()
        for position, cell in look.cells.items()
        if any(run.underline for run in cell.runs)
    }
    _, below = cell_record(document, "0:121", 2, 4)
    _, other = cell_record(document, "0:689", 2, 1)

    assert underlined == {("0:121", (2, 4)), ("0:121", (3, 4)), ("0:121", (4, 4))}
    assert below[0].underline_type == 1 and grid.tables["0:121"].cells[(2, 4)].runs[0].text == "58,042"
    assert {shape.underline_type for shape in other} == {2} and not grid.tables["0:689"].cells[(2, 1)].runs[0].underline
