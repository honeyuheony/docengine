"""REQ-CMP-004: build_document(docparse 기본 출력, visible_tables=True)는 칸 선으로 표 행을 나눠 선 없는 행을 문단으로 푼다.

규칙은 3차 대조로 받은 docparse 0.4.0 규칙이다(docs/compat/mapping.md 「선 없는 표」). 작은 정본 시험은 말뭉치 없이 돌고,
공개 표본(d01·d11·d27) 시험은 corpus 표시를 단다. d11의 「흔적 없음」 수 189는 회사가 docparse 0.4.0에서 센 값이다.
"""

from collections import Counter
from pathlib import Path

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docengine.model import (
    SCHEMA_VERSION,
    Border,
    Borders,
    Canonical,
    CellInfo,
    Document,
    Element,
    EngineLog,
    FormatCode,
    IdStability,
    Kind,
    Metadata,
    Method,
    ResultVersion,
    TableInfo,
)
from docparse._okf import HwpSource, _Flattener, okf_elements
from docparse._unfold import RowBlock, normalize, row_blocks
from docparse.document import Cell, ElementKind, Table
from docparse.document import Element as OkfElement

LINE = Border("solid", 0.4, "#000000")
NONE = Border("none", 0.0, "#000000")
BOXED = Borders(LINE, LINE, LINE, LINE)
OPEN = Borders(NONE, NONE, NONE, NONE)
#: 위아래 선만 있는 칸. 세로 단위 변이 없으므로 둘 이상이 한 행을 덮고 위아래 가로선이 온 폭에 보일 때만 표 행이다.
RULED_ACROSS = Borders(LINE, NONE, LINE, NONE)
D27 = Path(str(SAMPLES)).parents[2] / "public" / "law_17649223.hwp"


def info(row: int, col: int, borders: Borders, row_span: int = 1, col_span: int = 1) -> CellInfo:
    return CellInfo(row, col, row_span, col_span, False, borders)


def node(element_id: str, kind: Kind, *children: Element, **fields: object) -> Element:
    return Element(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), children=children, **fields)  # type: ignore[arg-type]


def paragraph(element_id: str, text: str, *children: Element) -> Element:
    return node(element_id, Kind.PARAGRAPH, *children, text=text)


def cell(table_id: str, cell_info: CellInfo, *children: Element) -> Element:
    return node(f"{table_id}.r{cell_info.row}c{cell_info.col}", Kind.TABLE_CELL, *children, cell=cell_info)


def table(element_id: str, rows: int, cols: int, *cells: Element) -> Element:
    return node(element_id, Kind.TABLE, *cells, table=TableInfo(rows, cols))


def picture(element_id: str) -> Element:
    return node(element_id, Kind.PICTURE)


def document(*body: Element) -> Canonical:
    section = node("s0", Kind.SECTION, *body)
    # hwpx로 두어 호환 계층 제목 판정(hwp5 전용)이 끼지 않게 한다. 표 풀기는 okf_elements 인자로 켠다.
    return Canonical(
        SCHEMA_VERSION,
        ResultVersion(1, 1),
        Metadata(format=FormatCode.HWPX),
        Document((section,), (), (), (), 0.0),
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
        pages=(),
    )


def visible(canonical: Canonical, numbers: dict[str, str]) -> list[OkfElement]:
    return okf_elements(canonical, HwpSource(dict(numbers)), visible_tables=True)


def shape(elements: list[OkfElement]) -> list[tuple[str, str | None, object]]:
    """(종류, source_paragraph, 표면 (행 수, 열 수, ruled, 칸 글) / 그림이면 table_cell / 글이면 글)."""
    shown: list[tuple[str, str | None, object]] = []
    for element in elements:
        if element.table is not None:
            cells = tuple(c.text for c in element.table.cells)
            content: object = (element.table.num_rows, element.table.num_cols, element.table.ruled, cells)
        elif element.kind == ElementKind.IMAGE:
            content = element.table_cell
        else:
            content = element.text
        shown.append((str(element.kind), element.source_paragraph, content))
    return shown


# --- 행 판정 ---------------------------------------------------------------------------------------


def test_row_with_one_visible_vertical_edge_is_a_table_row() -> None:
    left_only = Borders(NONE, NONE, NONE, LINE)

    assert row_blocks([info(0, 0, left_only), info(0, 1, OPEN)], 1, 2) == [RowBlock(0, 1, True)]


def test_row_without_any_visible_edge_is_unruled() -> None:
    assert row_blocks([info(0, 0, OPEN), info(0, 1, OPEN)], 1, 2) == [RowBlock(0, 1, False)]


def test_two_cell_row_with_full_width_lines_above_and_below_is_a_table_row() -> None:
    cells = [info(0, 0, RULED_ACROSS), info(0, 1, RULED_ACROSS)]

    assert row_blocks(cells, 1, 2) == [RowBlock(0, 1, True)]


def test_single_cell_row_with_lines_above_and_below_is_unruled() -> None:
    assert row_blocks([info(0, 0, RULED_ACROSS, col_span=2)], 1, 2) == [RowBlock(0, 1, False)]


def test_horizontal_line_missing_under_one_column_leaves_the_row_unruled() -> None:
    top_only = Borders(LINE, NONE, NONE, NONE)

    assert row_blocks([info(0, 0, RULED_ACROSS), info(0, 1, top_only)], 1, 2) == [RowBlock(0, 1, False)]


def test_cell_outside_the_grid_keeps_the_table_unsplit() -> None:
    assert row_blocks([info(0, 0, OPEN), info(0, 1, OPEN, col_span=2)], 1, 2) is None


def test_consecutive_table_rows_join_into_one_band_between_unruled_rows() -> None:
    cells = [info(0, 0, BOXED), info(1, 0, BOXED), info(2, 0, OPEN), info(3, 0, BOXED)]

    assert row_blocks(cells, 4, 1) == [RowBlock(0, 2, True), RowBlock(2, 3, False), RowBlock(3, 4, True)]


def test_row_spanning_cell_keeps_its_rows_in_one_block() -> None:
    # 0행은 오른쪽 칸 선으로 표 행이고, 선 없는 걸침 칸만 덮는 1행은 따로 보면 선 없는 행이다.
    cells = [info(0, 0, OPEN, row_span=2), info(0, 1, BOXED), info(1, 1, OPEN), info(2, 0, OPEN), info(2, 1, OPEN)]

    assert row_blocks(cells, 3, 2) == [RowBlock(0, 2, True), RowBlock(2, 3, False)]


# --- 풀기와 표 조각 ----------------------------------------------------------------------------------


def mixed_table() -> Element:
    """0·1행 표 행, 2행 칸 하나(문단 둘·그림), 3행 표 행, 4행 칸 둘(그림 하나)인 2열 표."""
    t = "t"
    return table(
        t,
        5,
        2,
        cell(t, info(0, 0, BOXED), paragraph("a", "머리 가")),
        cell(t, info(0, 1, BOXED), paragraph("b", "머리 나")),
        cell(t, info(1, 0, BOXED), paragraph("c", "값 1")),
        cell(t, info(1, 1, BOXED), paragraph("d", "값 2")),
        cell(
            t,
            info(2, 0, OPEN, col_span=2),
            paragraph("e", "풀린 첫 줄"),
            paragraph("f", "풀린 둘째 줄", picture("g")),
        ),
        cell(t, info(3, 0, BOXED), paragraph("h", "값 3")),
        cell(t, info(3, 1, BOXED), paragraph("i", "값 4")),
        cell(t, info(4, 0, OPEN), paragraph("j", "왼쪽", picture("k"))),
        cell(t, info(4, 1, OPEN), paragraph("l", "오른쪽")),
    )


def test_table_bands_become_pieces_numbered_by_first_row_and_unruled_rows_unfold_in_row_order() -> None:
    numbers = {"t": "0:5", "e": "0:9", "f": "0:10", "g": "0:11", "j": "0:20", "k": "0:21"}

    elements = visible(document(mixed_table()), numbers)

    assert shape(elements) == [
        ("table", "0:5:0", (2, 2, True, ("머리 가", "머리 나", "값 1", "값 2"))),
        ("paragraph", None, "풀린 첫 줄"),
        ("paragraph", None, "풀린 둘째 줄"),
        ("image", "0:11", None),
        ("table", "0:5:3", (1, 2, True, ("값 3", "값 4"))),
        ("paragraph", None, "왼쪽 오른쪽"),
        ("image", "0:21", None),
    ]


def before_normalize(canonical: Canonical, numbers: dict[str, str]) -> list[OkfElement]:
    """공용 정리 단계(normalize)를 거치기 전의 기본 출력 목록."""
    flattener = _Flattener(canonical, HwpSource(dict(numbers)), None, visible_tables=True)
    for element in canonical.document.body:
        flattener.walk(element, None)
    return flattener.elements


def test_multi_cell_unruled_row_passes_through_a_one_row_layout_frame() -> None:
    elements = before_normalize(document(mixed_table()), {"t": "0:5"})
    frames = [e for e in elements if e.table is not None and e.table.ruled is False]

    assert [(f.source_paragraph, f.table.num_rows if f.table else 0) for f in frames] == [(None, 1)]
    assert [(str(e.kind), e.source_paragraph, e.text) for e in normalize(frames)] == [
        ("paragraph", None, "왼쪽 오른쪽")
    ]


def test_table_with_all_rows_ruled_stays_whole_with_its_own_number() -> None:
    t = "t"
    whole = table(
        t, 1, 2, cell(t, info(0, 0, BOXED), paragraph("a", "가")), cell(t, info(0, 1, BOXED), paragraph("b", "나"))
    )

    assert shape(visible(document(whole), {"t": "0:5"})) == [("table", "0:5", (1, 2, True, ("가", "나")))]


def test_table_that_cannot_be_judged_stays_whole_with_ruled_none() -> None:
    t = "t"
    outside = table(
        t,
        1,
        2,
        cell(t, info(0, 0, OPEN), paragraph("a", "가")),
        cell(t, info(0, 1, OPEN, col_span=2), paragraph("b", "나")),
    )

    assert shape(visible(document(outside), {"t": "0:5"})) == [("table", "0:5", (1, 2, None, ("가", "나")))]


def test_caption_before_the_first_cell_comes_before_the_first_piece() -> None:
    caption = node("t/cap", Kind.CAPTION, text="표 1 사업비")
    body = (mixed_table(), caption)

    elements = visible(document(*body), {"t": "0:5", "t/cap": "0:3"})

    assert shape(elements)[:2] == [
        ("paragraph", "0:3", "표 1 사업비"),
        ("table", "0:5:0", (2, 2, True, ("머리 가", "머리 나", "값 1", "값 2"))),
    ]


def test_file_grid_output_keeps_the_table_whole() -> None:
    elements = okf_elements(document(mixed_table()), HwpSource({"t": "0:5"}))

    assert [(str(e.kind), e.source_paragraph, e.table.num_rows if e.table else None) for e in elements] == [
        ("table", "0:5", 5),
        ("image", None, None),
        ("image", None, None),
    ]


# --- 중첩 표와 칸 안 1×1 상자 ---------------------------------------------------------------------------


def text_box_table(element_id: str, *lines: str) -> Element:
    paragraphs = [paragraph(f"{element_id}.p{n}", line) for n, line in enumerate(lines)]
    return table(element_id, 1, 1, cell(element_id, info(0, 0, BOXED), *paragraphs))


def test_text_only_one_by_one_table_in_a_cell_becomes_outer_cell_text_without_a_table_element() -> None:
    t = "t"
    outer = table(
        t,
        1,
        2,
        cell(t, info(0, 0, BOXED), paragraph("a", "", text_box_table("box", "상자 첫 줄", "", "상자 둘째 줄"))),
        cell(t, info(0, 1, BOXED), paragraph("b", "앞 줄"), paragraph("c", "", text_box_table("box2", "덧붙은 상자"))),
    )

    elements = visible(document(outer), {"t": "0:5", "box": "0:8", "box2": "0:12"})

    assert shape(elements) == [("table", "0:5", (1, 2, True, ("상자 첫 줄\n상자 둘째 줄", "앞 줄\n\n덧붙은 상자")))]


def test_one_by_one_table_with_a_picture_stays_a_table_element() -> None:
    t = "t"
    boxed_picture = table("pic", 1, 1, cell("pic", info(0, 0, BOXED), paragraph("pp", "그림 설명", picture("g"))))
    outer = table(t, 1, 2, cell(t, info(0, 0, BOXED), paragraph("a", "", boxed_picture)), cell(t, info(0, 1, BOXED)))

    elements = visible(document(outer), {"t": "0:5", "pic": "0:8", "g": "0:10"})

    assert [(str(e.kind), e.source_paragraph) for e in elements] == [
        ("table", "0:5"),
        ("paragraph", "0:8"),
        ("image", "0:10"),
    ]


def test_outer_table_is_followed_by_all_its_cell_pictures_then_its_nested_tables() -> None:
    t = "t"
    nested = table(
        "n", 2, 2, *(cell("n", info(r, c, BOXED), paragraph(f"n{r}{c}", f"안{r}{c}")) for r in (0, 1) for c in (0, 1))
    )
    outer = table(
        t,
        1,
        2,
        cell(t, info(0, 0, BOXED), paragraph("a", "왼쪽", nested)),
        cell(t, info(0, 1, BOXED), paragraph("b", "오른쪽", picture("g"))),
    )

    elements = visible(document(outer), {"t": "0:5", "n": "0:7", "g": "0:20"})

    assert [(str(e.kind), e.source_paragraph) for e in elements] == [
        ("table", "0:5"),
        ("image", "0:20"),
        ("table", "0:7"),
    ]
    assert elements[0].table is not None and elements[0].table.cells[0].text == "왼쪽"


def test_single_cell_unruled_row_emits_nested_table_in_cell_order_between_its_paragraphs() -> None:
    t = "t"
    nested = table(
        "n",
        1,
        2,
        cell("n", info(0, 0, BOXED), paragraph("x", "안 1")),
        cell("n", info(0, 1, BOXED), paragraph("y", "안 2")),
    )
    outer = table(
        t,
        1,
        1,
        cell(t, info(0, 0, OPEN), paragraph("a", "앞 문단"), paragraph("b", "", nested), paragraph("c", "뒤 문단")),
    )

    elements = visible(document(outer), {"t": "0:5", "n": "0:7", "a": "0:6"})

    assert shape(elements) == [
        ("paragraph", None, "앞 문단"),
        ("table", "0:7", (1, 2, True, ("안 1", "안 2"))),
        ("paragraph", None, "뒤 문단"),
    ]


# --- 공용 정리 단계 ------------------------------------------------------------------------------------


def okf_table(rows: int, cols: int, texts: list[str], ruled: bool | None, number: str = "0:5") -> OkfElement:
    cells = [Cell(text, n // cols, n % cols) for n, text in enumerate(texts)]
    return OkfElement(ElementKind.TABLE, 0, table=Table(rows, cols, cells, ruled), source_paragraph=number, page=2)


def test_one_column_table_becomes_one_paragraph_per_row_keeping_the_table_number() -> None:
    flattened = normalize([okf_table(2, 1, ["가\n\n나", "다"], True, "0:5:3")])

    assert [(str(e.kind), e.source_paragraph, e.text, e.page, e.table) for e in flattened] == [
        ("paragraph", "0:5:3", "가\n나", 2, None),
        ("paragraph", "0:5:3", "다", 2, None),
    ]


def test_sparse_table_without_a_filled_header_row_is_flattened_only_when_ruled_is_unknown() -> None:
    texts = ["", "머리", "", "", "값", ""]

    assert [e.text for e in normalize([okf_table(2, 3, texts, None)])] == ["머리", "값"]
    assert [str(e.kind) for e in normalize([okf_table(2, 3, texts, True)])] == ["table"]


def test_sparse_table_with_a_filled_header_row_stays_a_table() -> None:
    texts = ["가", "나", "다", "", "", "", "", "", ""]

    assert [str(e.kind) for e in normalize([okf_table(3, 3, texts, None)])] == ["table"]


# --- 공개 표본 ---------------------------------------------------------------------------------------


def sample(name: str) -> Path:
    path = Path(str(SAMPLES)) / COMPANY_SAMPLES[name] if name != "d27" else D27
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path


def grid_outcomes(name: str) -> Counter[str]:
    """3차 대조 1.2절의 분류: 격자 표 번호 K마다 기본 출력에서 번호가 K이거나 「K:」로 시작하는 요소를 본다."""
    path = sample(name)
    grid = docparse.read_table_grid(path).elements
    built = docparse.build_document(path).elements
    outcomes: Counter[str] = Counter()
    for grid_table in (e for e in grid if e.kind == ElementKind.TABLE and e.source_paragraph):
        key = grid_table.source_paragraph or ""
        same = [e for e in built if e.source_paragraph == key or (e.source_paragraph or "").startswith(f"{key}:")]
        whole = any(e.kind == ElementKind.TABLE and e.source_paragraph == key for e in same)
        pieces = any(e.kind == ElementKind.TABLE and e.source_paragraph != key for e in same)
        texts = any(e.kind != ElementKind.TABLE for e in same)
        if (whole or pieces) and texts:
            outcomes["mixed"] += 1
        elif whole:
            outcomes["whole"] += 1
        elif pieces:
            outcomes["bands"] += 1
        else:
            outcomes["layout_para" if texts else "no_trace"] += 1
    return outcomes


@pytest.mark.corpus
def test_d01_table_stays_whole_as_docparse_did() -> None:
    tables = [e for e in docparse.build_document(sample("d01")).elements if e.kind == ElementKind.TABLE]

    assert [(e.source_paragraph, e.table.ruled if e.table else None) for e in tables] == [("0:75", True)]


@pytest.mark.corpus
def test_d11_tables_without_trace_match_the_docparse_count() -> None:
    assert grid_outcomes("d11")["no_trace"] == 189


@pytest.mark.corpus
@pytest.mark.parametrize("name", ["d11", "d27"])
def test_table_pieces_hold_the_grid_rows_they_name(name: str) -> None:
    path = sample(name)
    grid = {e.source_paragraph: e.table for e in docparse.read_table_grid(path).elements if e.table is not None}
    pieces = [
        e
        for e in docparse.build_document(path).elements
        if e.table is not None and (e.source_paragraph or "").count(":") == 2
    ]

    assert pieces
    for piece in pieces:
        assert piece.table is not None and piece.source_paragraph is not None
        key, first_row = piece.source_paragraph.rsplit(":", 1)
        source = grid[key]
        assert source is not None
        rows = range(int(first_row), int(first_row) + piece.table.num_rows)
        expected = [(c.start_row - int(first_row), c.start_col, c.text) for c in source.cells if c.start_row in rows]
        assert [(c.start_row, c.start_col, c.text) for c in piece.table.cells] == expected
        assert (piece.table.num_cols, piece.table.ruled) == (source.num_cols, True)


@pytest.mark.corpus
def test_d27_unruled_rows_become_unnumbered_paragraphs_between_table_pieces() -> None:
    elements = docparse.build_document(sample("d27")).elements

    assert [str(e.kind) for e in elements].count("table") == 5
    assert {e.source_paragraph for e in elements if e.kind == ElementKind.PARAGRAPH} == {None}
    assert elements[0].text.startswith("■ 산업표준화법 시행규칙")
