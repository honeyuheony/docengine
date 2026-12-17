"""REQ-ENG-024의 규칙 부분과 REQ-MOD-008: 쪽에 그린 선과 글줄 배치에서 표를 복원한다. 표 구조 모델은 다루지 않는다."""

import itertools
import time

import pytest

pytest.importorskip("pypdfium2")
pymupdf = pytest.importorskip("pymupdf")

from docengine import api
from docengine.engines.pdf import convert
from docengine.engines.pdf.tables import (
    _MAX_PARTED_TABLE_GLYPHS,
    _MAX_RULED_COLUMNS,
    _NO_BORDERS,
    Grid,
    GridCell,
    PlacedGlyph,
    TextLine,
    _cut_between_values,
    _with_value_columns_parted,
    find_text_grids,
    grids_from_rules,
    grids_with_text,
)
from docengine.model import (
    Canonical,
    Element,
    GlyphRun,
    Kind,
    Method,
    Page,
    invariant_problems,
    iter_all_elements,
    iter_draw_items,
)

COLUMNS = (100.0, 200.0, 300.0, 400.0)
ROWS = (100.0, 130.0, 160.0, 190.0)


def text_of(element: Element) -> str:
    return " ".join(child.text or "" for child in element.children)


def tables_of(canonical: Canonical) -> list[Element]:
    return [element for element in canonical.document.body if element.kind is Kind.TABLE]


def cell_at(table: Element, row: int, col: int) -> Element:
    return next(cell for cell in table.children if cell.cell and (cell.cell.row, cell.cell.col) == (row, col))


def draw_grid(page: pymupdf.Page, merged_top_left: bool = False) -> None:
    for y in ROWS:
        page.draw_line((COLUMNS[0], y), (COLUMNS[-1], y))
    for x in COLUMNS:
        top = ROWS[1] if merged_top_left and x == COLUMNS[1] else ROWS[0]
        page.draw_line((x, top), (x, ROWS[-1]))


def table_pdf(with_lines: bool = True, merged_top_left: bool = False) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((100, 60), "Words before the table", fontsize=10)
    if with_lines:
        draw_grid(page, merged_top_left)
    for row in range(3):
        for col in range(3):
            if not (merged_top_left and row == 0 and col == 1):
                page.insert_text((COLUMNS[col] + 5, ROWS[row] + 20), f"cell{row}{col}", fontsize=10)
    page.insert_text((100, 250), "Words after the table", fontsize=10)
    return document.tobytes()


def test_req_eng_024_drawn_lines_become_a_table_with_cell_boxes() -> None:
    canonical = convert(table_pdf()).canonical
    assert invariant_problems(canonical) == []
    [table] = tables_of(canonical)
    assert table.method == Method.RULE
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)
    assert len(table.children) == 9
    cell = cell_at(table, 1, 2)
    assert cell.kind is Kind.TABLE_CELL
    assert cell.method == Method.RULE
    assert cell.cell is not None
    assert not cell.cell.header
    assert cell.anchors[0].boxes[0] == pytest.approx((300.0, 130.0, 400.0, 160.0), abs=1.0)
    assert text_of(cell) == "cell12"
    assert cell.children[0].parent_cell == cell.id
    assert cell.cell.borders.top.style == "solid"


def test_req_eng_024_missing_inner_line_merges_the_two_cells() -> None:
    canonical = convert(table_pdf(merged_top_left=True)).canonical
    assert invariant_problems(canonical) == []
    [table] = tables_of(canonical)
    merged = cell_at(table, 0, 0)
    assert merged.cell is not None
    assert (merged.cell.row_span, merged.cell.col_span) == (1, 2)
    assert len(table.children) == 8
    assert merged.anchors[0].boxes[0] == pytest.approx((100.0, 100.0, 300.0, 130.0), abs=1.0)
    assert merged.cell.borders.right.style == "solid"


def test_req_eng_024_table_sits_between_the_text_above_and_below() -> None:
    body = convert(table_pdf()).canonical.document.body
    assert [element.kind for element in body] == [Kind.PARAGRAPH, Kind.TABLE, Kind.PARAGRAPH]
    assert body[0].text == "Words before the table"
    assert body[2].text == "Words after the table"


def test_req_eng_024_cell_text_is_found_inside_its_cell_and_in_the_text_layer() -> None:
    canonical = convert(table_pdf()).canonical
    [table] = tables_of(canonical)
    cell = cell_at(table, 2, 1)
    [span] = api.find_text(canonical, "cell21")
    [(page, box)] = api.locate(canonical, *span)
    x0, y0, x1, y1 = cell.anchors[0].boxes[0]
    assert page == cell.anchors[0].page
    assert x0 <= (box[0] + box[2]) / 2 <= x1
    assert y0 <= (box[1] + box[3]) / 2 <= y1
    assert cell.id in api.render_page(canonical, page, "html")


def test_req_eng_024_line_running_across_a_cell_border_splits_at_the_border() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    draw_grid(page)
    page.insert_text((105, 120), "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", fontsize=10)
    page.insert_text((205, 150), "second", fontsize=10)
    canonical = convert(document.tobytes()).canonical
    assert invariant_problems(canonical) == []
    [table] = tables_of(canonical)
    parts = [text_of(cell_at(table, 0, col)) for col in range(3)]
    assert all(parts)
    assert "".join(parts) == "a" * 44


def test_req_eng_024_splitting_cells_keeps_every_glyph_where_it_was_drawn() -> None:
    def glyphs(data: bytes) -> list[tuple[str, float, float]]:
        pages = convert(data).canonical.pages or ()
        return [
            (char, x, item.baseline_y)
            for page in pages
            for item in iter_draw_items(page.items)
            if isinstance(item, GlyphRun)
            for char, x in zip(item.text, item.x, strict=True)
        ]

    assert sorted(glyphs(table_pdf())) == sorted(glyphs(table_pdf(with_lines=False)))


def test_req_eng_024_cell_text_stays_out_of_paragraphs_and_headings() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    draw_grid(page)
    page.insert_text((105, 120), "Big", fontsize=18)
    page.insert_text((205, 120), "Bold", fontsize=10, fontname="hebo")
    page.insert_text((105, 150), "plain", fontsize=10)
    page.insert_text((100, 300), "Body text that sets the common size of this page", fontsize=10)
    canonical = convert(document.tobytes()).canonical
    assert [element.kind for element in canonical.document.body] == [Kind.TABLE, Kind.PARAGRAPH]
    assert not [element for element in iter_all_elements(canonical.document) if element.kind is Kind.HEADING]


def test_req_eng_024_pages_emitted_early_match_the_final_pages() -> None:
    emitted: list[Page] = []
    canonical = convert(table_pdf(), emit_page=emitted.append).canonical
    assert tuple(emitted) == canonical.pages
    ids = {element.id for element in iter_all_elements(canonical.document)}
    owners = {item.element for page in emitted for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)}
    assert owners <= ids


def test_req_eng_024_text_without_lines_makes_no_table() -> None:
    assert tables_of(convert(table_pdf(with_lines=False)).canonical) == []


def test_req_eng_024_grid_without_text_makes_no_table() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    draw_grid(page)
    page.insert_text((100, 300), "Text beside an empty grid", fontsize=10)
    assert tables_of(convert(document.tobytes()).canonical) == []


def test_req_eng_024_horizontal_rules_only_make_no_table() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in ROWS:
        page.draw_line((COLUMNS[0], y), (COLUMNS[-1], y))
    for row in range(3):
        page.insert_text((COLUMNS[0] + 5, ROWS[row] + 20), f"row {row}", fontsize=10)
    assert tables_of(convert(document.tobytes()).canonical) == []


WIDE_COLUMNS = (100.0, 180.0, 260.0, 340.0, 420.0)


def page_with_cell_shading(shading: tuple[float, float, float, float]) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.draw_rect(shading, color=None, fill=(0.8, 0.8, 0.8))
    draw_grid(page)
    for row in range(3):
        for col in range(3):
            page.insert_text((COLUMNS[col] + 5, ROWS[row] + 20), f"cell{row}{col}", fontsize=10)
    return document.tobytes()


def test_req_eng_024_shading_across_cells_does_not_hide_the_drawn_grid() -> None:
    canonical = convert(page_with_cell_shading((150.0, 110.0, 350.0, 175.0))).canonical
    assert invariant_problems(canonical) == []
    [table] = tables_of(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)
    assert text_of(cell_at(table, 1, 1)) == "cell11"


def test_req_eng_024_cell_sized_shading_keeps_the_grid_with_fill_edges() -> None:
    canonical = convert(page_with_cell_shading((100.0, 100.0, 400.0, 130.0))).canonical
    [table] = tables_of(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)


def stripe_pdf(gap_rows: tuple[str, ...], gap: float = 30.0) -> bytes:
    """위아래 두 행씩 선을 그리고 사이 행은 글만 찍는다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    upper = (100.0, 130.0, 160.0)
    lower = tuple(160.0 + gap + step for step in (0.0, 30.0, 60.0))
    for rows in (upper, lower):
        for y in rows:
            page.draw_line((COLUMNS[0], y), (COLUMNS[-1], y))
        for x in COLUMNS:
            page.draw_line((x, rows[0]), (x, rows[-1]))
        for row in range(2):
            for col in range(3):
                page.insert_text((COLUMNS[col] + 5, rows[row] + 20), f"r{rows[row]:.0f}c{col}", fontsize=10)
    step = gap / (len(gap_rows) + 1)
    for order, line in enumerate(gap_rows, start=1):
        for col, word in enumerate(line.split()):
            page.insert_text((COLUMNS[col] + 5, 160.0 + step * order + 3), word, fontsize=10)
    return document.tobytes()


def test_req_eng_024_row_without_lines_joins_the_grids_above_and_below() -> None:
    canonical = convert(stripe_pdf(("gap0 gap1 gap2",))).canonical
    assert invariant_problems(canonical) == []
    [table] = tables_of(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (5, 3)
    assert len(table.children) == 15
    middle = cell_at(table, 2, 1)
    assert text_of(middle) == "gap1"
    assert middle.cell is not None
    assert middle.cell.borders.top.style == "none"
    assert middle.anchors[0].boxes[0] == pytest.approx((200.0, 160.0, 300.0, 190.0), abs=1.0)
    below = cell_at(table, 3, 2)
    assert below.anchors[0].boxes[0] == pytest.approx((300.0, 190.0, 400.0, 220.0), abs=1.0)
    assert text_of(below) == "r190c2"


@pytest.mark.parametrize(
    ("gap_rows", "gap"),
    [
        pytest.param((), 30.0, id="글줄 없음"),
        pytest.param(("note",), 30.0, id="한 열에만 글"),
        pytest.param(("gap0 gap1 gap2",), 58.0, id="행 높이보다 넓은 틈"),
        pytest.param(("gap0 gap1 gap2",), 70.0, id="60pt 넘는 틈"),
    ],
)
def test_req_eng_024_grids_stay_apart_unless_the_gap_looks_like_rows(gap_rows: tuple[str, ...], gap: float) -> None:
    canonical = convert(stripe_pdf(gap_rows, gap)).canonical
    assert invariant_problems(canonical) == []
    assert len(tables_of(canonical)) == 2


def band_pdf(filled: int, rows_below: tuple[tuple[float, tuple[str, ...]], ...] = ()) -> bytes:
    """네 칸짜리 한 행 격자의 앞 filled칸에 글을 넣고, 아래 y마다 글줄을 찍는다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in (100.0, 130.0):
        page.draw_line((WIDE_COLUMNS[0], y), (WIDE_COLUMNS[-1], y))
    for x in WIDE_COLUMNS:
        page.draw_line((x, 100.0), (x, 130.0))
    for col in range(filled):
        page.insert_text((WIDE_COLUMNS[col] + 5, 120.0), f"head{col}", fontsize=10)
    for y, words in rows_below:
        for col, word in enumerate(words):
            page.insert_text((WIDE_COLUMNS[col] + 5, y), word, fontsize=10)
    return document.tobytes()


def test_req_eng_024_full_one_row_grid_grows_over_the_text_rows_below() -> None:
    rows = ((150.0, ("a0", "a1", "a2", "a3")), (170.0, ("b0", "b1", "b2", "b3")))
    canonical = convert(band_pdf(4, rows)).canonical
    assert invariant_problems(canonical) == []
    [table] = tables_of(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 4)
    assert len(table.children) == 12
    grown = cell_at(table, 2, 3)
    assert text_of(grown) == "b3"
    assert grown.cell is not None
    assert grown.cell.borders.bottom.style == "none"
    [span] = api.find_text(canonical, "b3")
    [(_, box)] = api.locate(canonical, *span)
    x0, y0, x1, y1 = grown.anchors[0].boxes[0]
    assert x0 <= (box[0] + box[2]) / 2 <= x1
    assert y0 <= (box[1] + box[3]) / 2 <= y1


def test_req_eng_024_growing_stops_at_a_wide_gap_and_at_a_one_column_line() -> None:
    far = ((150.0, ("a0", "a1")), (200.0, ("far0", "far1")))
    [table] = tables_of(convert(band_pdf(4, far)).canonical)
    assert table.table is not None
    assert table.table.rows == 2
    narrow = ((150.0, ("a0", "a1")), (170.0, ("alone",)), (190.0, ("b0", "b1")))
    canonical = convert(band_pdf(4, narrow)).canonical
    [table] = tables_of(canonical)
    assert table.table is not None
    assert table.table.rows == 2
    assert "alone" in [element.text for element in canonical.document.body]


def test_req_eng_024_grown_table_stops_above_the_next_grid() -> None:
    document = pymupdf.open(stream=band_pdf(4, ((150.0, ("a0", "a1")),)))
    page = document[0]
    # 글줄 중심에서 아주 가까운 격자라 늘린 행의 끝을 다음 격자 위에서 잘라야 한다.
    for y in (148.5, 178.5, 208.5):
        page.draw_line((WIDE_COLUMNS[0], y), (WIDE_COLUMNS[-1], y))
    for x in WIDE_COLUMNS:
        page.draw_line((x, 148.5), (x, 208.5))
    for row in range(2):
        for col in range(4):
            page.insert_text((WIDE_COLUMNS[col] + 5, 168.0 + row * 30), f"n{row}{col}", fontsize=10)
    canonical = convert(document.tobytes()).canonical
    assert invariant_problems(canonical) == []
    first, second = tables_of(canonical)
    assert first.anchors[0].boxes[0][3] <= second.anchors[0].boxes[0][1]


def test_req_eng_024_full_one_row_grid_without_rows_below_stays_a_table() -> None:
    [table] = tables_of(convert(band_pdf(4)).canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (1, 4)


def test_req_eng_024_partly_filled_one_row_band_is_not_a_table() -> None:
    canonical = convert(band_pdf(2)).canonical
    assert tables_of(canonical) == []
    assert invariant_problems(canonical) == []


def shaded_header_pdf(rows_below: tuple[tuple[float, tuple[str, ...]], ...], paragraph_y: float | None = None) -> bytes:
    """세 칸만 칠한 머리 행(선 없음) 아래 y마다 칸 글을 찍고, paragraph_y에 열을 건너는 문단 줄을 둔다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for left, right in itertools.pairwise(WIDE_COLUMNS[:4]):
        page.draw_rect((left, 100.0, right, 130.0), color=None, fill=(0.9, 0.9, 0.9))
    for col in range(3):
        page.insert_text((WIDE_COLUMNS[col] + 5, 120.0), f"head{col}", fontsize=10)
    for y, words in rows_below:
        for col, word in enumerate(words):
            page.insert_text((WIDE_COLUMNS[col] + 5, y), word, fontsize=10)
    if paragraph_y is not None:
        page.insert_text((WIDE_COLUMNS[0] + 5, paragraph_y), "a paragraph line running over every column", fontsize=10)
    return document.tobytes()


def test_req_eng_024_three_shaded_header_cells_grow_over_the_rows_below() -> None:
    rows = ((150.0, ("a0", "a1", "a2")), (170.0, ("b0", "b1", "b2")))
    canonical = convert(shaded_header_pdf(rows)).canonical
    assert invariant_problems(canonical) == []
    tables = tables_of(canonical)
    assert [(table.table.rows, table.table.cols) for table in tables if table.table] == [(3, 3)]
    assert text_of(cell_at(tables[0], 2, 2)) == "b2"


def test_req_eng_024_three_shaded_cells_over_one_row_are_not_a_table() -> None:
    canonical = convert(shaded_header_pdf(((150.0, ("a0", "a1", "a2")),))).canonical
    assert tables_of(canonical) == []


def test_req_eng_024_three_cell_header_stops_growing_at_a_line_running_over_the_columns() -> None:
    rows = ((150.0, ("a0", "a1", "a2")), (170.0, ("b0", "b1", "b2")))
    canonical = convert(shaded_header_pdf(rows, paragraph_y=190.0)).canonical
    assert [(table.table.rows, table.table.cols) for table in tables_of(canonical) if table.table] == [(3, 3)]
    assert "a paragraph line running over every column" in [element.text for element in canonical.document.body]


def test_req_eng_024_dropped_three_cell_strip_does_not_hide_the_table_drawn_at_the_same_place() -> None:
    xs = WIDE_COLUMNS[:4]
    # 앞 순위 후보는 본문 행 하나만 덮는 세 칸 띠, 다음 후보는 머리 행까지 덮는 2행 3열 격자다.
    [strip] = grids_from_rules([(xs[0], y, xs[-1], y) for y in (130.0, 190.0)], [(x, 130.0, x, 190.0) for x in xs])
    [table] = grids_from_rules(
        [(xs[0], y, xs[-1], y) for y in (100.0, 130.0, 190.0)], [(x, 100.0, x, 190.0) for x in xs]
    )
    points = [(left + 10.0, y) for left in xs[:3] for y in (115.0, 160.0)]
    chosen = grids_with_text([strip, table], points)
    assert [(len(grid.ys) - 1, len(grid.xs) - 1) for grid in chosen] == [(2, 3)]


def test_req_eng_024_short_line_inside_a_cell_adds_no_empty_column() -> None:
    document = pymupdf.open(stream=table_pdf())
    page = document[0]
    # 첫 행 오른쪽 칸 안에 위 선에서 5pt만 내려온 선: 칸 경계는 아니고 격자선 하나만 더한다.
    page.draw_line((390.0, ROWS[0]), (390.0, ROWS[0] + 5.0))
    canonical = convert(document.tobytes()).canonical
    [table] = tables_of(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)
    assert all(cell.cell is not None and cell.cell.col_span == 1 for cell in table.children)


def table_with_an_empty_column_pdf(width: float) -> bytes:
    """세 열 표의 오른쪽 끝에 글 없는 width 폭 열을 하나 더 긋는다."""
    document = pymupdf.open(stream=table_pdf())
    page = document[0]
    page.draw_line((COLUMNS[-1] + width, ROWS[0]), (COLUMNS[-1] + width, ROWS[-1]))
    for y in ROWS:
        page.draw_line((COLUMNS[-1], y), (COLUMNS[-1] + width, y))
    return document.tobytes()


def test_req_eng_024_narrow_empty_column_joins_the_column_on_its_left() -> None:
    tables = tables_of(convert(table_with_an_empty_column_pdf(10.0)).canonical)
    assert [(table.table.rows, table.table.cols) for table in tables if table.table] == [(3, 3)]
    assert text_of(cell_at(tables[0], 1, 2)) == "cell12"


def test_req_eng_024_wide_empty_column_stays_a_column() -> None:
    tables = tables_of(convert(table_with_an_empty_column_pdf(40.0)).canonical)
    assert [(table.table.rows, table.table.cols) for table in tables if table.table] == [(3, 4)]


def test_req_eng_024_title_box_with_a_narrow_empty_gap_cell_does_not_grow_into_a_table() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    # 번호 칸, 폭 10pt 빈 칸, 제목 칸으로 그린 장 제목 상자와 그 아래 두 줄
    edges = (100.0, 140.0, 150.0, 500.0)
    for y in (100.0, 130.0):
        page.draw_line((edges[0], y), (edges[-1], y))
    for x in edges:
        page.draw_line((x, 100.0), (x, 130.0))
    page.insert_text((110, 120), "IV", fontsize=10)
    page.insert_text((160, 120), "Proposal", fontsize=10)
    for y in (150.0, 170.0):
        page.insert_text((110, y), "1.", fontsize=10)
        page.insert_text((160, y), "a numbered line under the title box", fontsize=10)
    assert tables_of(convert(document.tobytes()).canonical) == []


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(stripe_pdf(("gap0 gap1 gap2",)), id="이은 격자"),
        pytest.param(band_pdf(4, ((150.0, ("a0", "a1", "a2", "a3")),)), id="늘린 격자"),
    ],
)
def test_req_eng_024_pages_emitted_early_keep_their_ids_after_new_rules(data: bytes) -> None:
    emitted: list[Page] = []
    canonical = convert(data, emit_page=emitted.append).canonical
    assert tuple(emitted) == canonical.pages
    ids = {element.id for element in iter_all_elements(canonical.document)}
    assert {
        item.element for page in emitted for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)
    } <= ids


def _ruled_page(
    *rules: tuple[float, float, float], rows: list[list[str]], first_y: float, row_step: float = 16.0
) -> list[Element]:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y, left, right in rules:
        page.draw_line((left, y), (right, y), width=0.5)
    for index, row in enumerate(rows):
        for col, text in enumerate(row):
            page.insert_text((80 + col * 120, first_y + index * row_step), text, fontsize=10, fontname="helv")
    return [e for e in convert(document.tobytes()).canonical.document.body if e.kind is Kind.TABLE]


_RULED_ROWS = [["Model", "Score", "Rank"], ["alpha", "0.91", "1"], ["beta", "0.85", "2"], ["gamma", "0.70", "3"]]


def test_req_eng_024_table_with_only_horizontal_rules_is_found() -> None:
    tables = _ruled_page((100, 70, 520), (122, 70, 520), (180, 70, 520), rows=_RULED_ROWS, first_y=115)

    assert len(tables) == 1
    cells = {
        (cell.cell.row, cell.cell.col): " ".join((p.text or "") for p in cell.children) for cell in tables[0].children
    }
    assert max(row for row, _ in cells) == 3
    assert max(col for _, col in cells) == 2
    assert cells[(0, 0)] == "Model"
    assert cells[(3, 2)] == "3"


def test_req_eng_024_table_with_top_and_bottom_rules_and_a_short_inner_rule_is_found() -> None:
    assert len(_ruled_page((100, 70, 520), (122, 190, 400), (180, 70, 520), rows=_RULED_ROWS, first_y=115)) == 1


def test_req_eng_024_prose_between_rules_is_not_a_table() -> None:
    prose = [["A sentence of plain prose fills this line across the page width"]] * 3
    assert _ruled_page((100, 70, 520), (122, 70, 520), (180, 70, 520), rows=prose, first_y=115) == []


def test_req_eng_024_table_with_only_top_and_bottom_rules_is_found() -> None:
    assert len(_ruled_page((100, 70, 520), (180, 70, 520), rows=_RULED_ROWS, first_y=115)) == 1


def test_req_eng_024_two_rows_between_two_rules_are_not_a_table() -> None:
    assert _ruled_page((100, 70, 520), (150, 70, 520), rows=_RULED_ROWS[:2], first_y=115) == []


def test_req_eng_024_mostly_one_column_text_between_two_rules_is_not_a_table() -> None:
    rows = [["Note"], ["A line of prose"], ["Another line of prose"], ["Name", "Value"]]
    assert _ruled_page((100, 70, 520), (180, 70, 520), rows=rows, first_y=115) == []


def test_req_eng_024_header_cell_wrapped_onto_two_lines_stays_one_row_of_a_ruled_table() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in (100.0, 128.0, 230.0):
        page.draw_line((70, y), (520, y), width=0.5)
    # 첫 열 머리글만 두 줄이고 나머지 머리글은 그 가운데 높이에 한 줄로 놓인다.
    page.insert_text((80, 112), "Slope", fontsize=10, fontname="helv")
    page.insert_text((80, 121), "Gradient", fontsize=10, fontname="helv")
    for col, word in ((1, "Score"), (2, "Rank")):
        page.insert_text((80 + col * 120, 116.5), word, fontsize=10, fontname="helv")
    body = (("alpha", "0.91", "1"), ("beta", "0.85", "2"), ("gamma", "0.70", "3"), ("delta", "0.64", "4"))
    for row, words in enumerate(body):
        for col, word in enumerate(words):
            page.insert_text((80 + col * 120, 145 + row * 20), word, fontsize=10, fontname="helv")
    tables = [e for e in convert(document.tobytes()).canonical.document.body if e.kind is Kind.TABLE]
    assert [(table.table.rows, table.table.cols) for table in tables if table.table] == [(5, 3)]
    assert text_of(cell_at(tables[0], 0, 0)) == "Slope Gradient"


def test_req_eng_024_close_rules_are_not_a_two_rule_table() -> None:
    assert _ruled_page((100, 70, 520), (130, 70, 520), rows=_RULED_ROWS[:1], first_y=115) == []


def test_req_eng_024_short_rules_are_not_a_table() -> None:
    assert _ruled_page((100, 70, 150), (122, 70, 150), (180, 70, 150), rows=_RULED_ROWS, first_y=115) == []


def test_req_eng_024_table_with_a_rule_under_every_row_stays_one_table() -> None:
    rules = tuple((100.0 + 30 * row, 70.0, 520.0) for row in range(7))
    rows = [[f"r{row}a", f"r{row}b", f"r{row}c"] for row in range(6)]
    tables = _ruled_page(*rules, rows=rows, first_y=120, row_step=30.0)
    assert len(tables) == 1
    assert tables[0].table is not None
    assert (tables[0].table.rows, tables[0].table.cols) == (6, 3)


def test_req_eng_024_two_tables_on_a_page_are_not_chained_across_a_wide_gap() -> None:
    rules = (
        (100.0, 70.0, 520.0),
        (122.0, 70.0, 520.0),
        (180.0, 70.0, 520.0),
        (300.0, 70.0, 520.0),
        (322.0, 70.0, 520.0),
        (380.0, 70.0, 520.0),
    )
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y, left, right in rules:
        page.draw_line((left, y), (right, y), width=0.5)
    for top in (115, 315):
        for index, row in enumerate(_RULED_ROWS):
            for col, text in enumerate(row):
                page.insert_text((80 + col * 120, top + index * 16), text, fontsize=10, fontname="helv")
    tables = [e for e in convert(document.tobytes()).canonical.document.body if e.kind is Kind.TABLE]
    assert len(tables) == 2


def test_req_eng_024_header_row_above_the_first_rule_belongs_to_the_table() -> None:
    rules = tuple((100.0 + 30 * row, 70.0, 520.0) for row in range(6))
    rows = [["Name", "Score", "Rank"], *[[f"r{row}a", f"r{row}b", f"r{row}c"] for row in range(5)]]
    tables = _ruled_page(*rules, rows=rows, first_y=90, row_step=30.0)
    assert len(tables) == 1
    assert tables[0].table is not None
    assert tables[0].table.rows == 6


def open_edged_table_pdf() -> bytes:
    """머리글 행과 합계 행에 바깥 가로선이 없고 안쪽 세로선만 위아래로 이어지는 표."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in ROWS:
        page.draw_line((COLUMNS[0], y), (COLUMNS[-1], y))
    for x in COLUMNS[1:-1]:
        page.draw_line((x, 70.0), (x, 215.0))
    for x in (COLUMNS[0], COLUMNS[-1]):
        page.draw_line((x, ROWS[0]), (x, ROWS[-1]))
    for col, label in enumerate(("No.", "Name", "Count")):
        page.insert_text((COLUMNS[col] + 5, 90), label, fontsize=10)
    for row in range(3):
        for col in range(3):
            page.insert_text((COLUMNS[col] + 5, ROWS[row] + 20), f"cell{row}{col}", fontsize=10)
    page.insert_text((COLUMNS[1] + 5, 207), "Total", fontsize=10)
    page.insert_text((COLUMNS[2] + 5, 207), "99", fontsize=10)
    return document.tobytes()


def test_req_eng_024_rows_outside_an_open_top_and_bottom_edge_belong_to_the_table() -> None:
    [table] = tables_of(convert(open_edged_table_pdf()).canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (5, 3)
    assert [cell_at(table, 0, col).children[0].text for col in range(3)] == ["No.", "Name", "Count"]
    assert [text_of(cell_at(table, 4, col)) for col in (1, 2)] == ["Total", "99"]


def test_req_eng_024_ticks_below_a_one_box_chart_frame_do_not_make_a_table() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.draw_rect((COLUMNS[0], ROWS[0], COLUMNS[-1], ROWS[-1]))
    for x in COLUMNS[1:-1]:
        page.draw_line((x, ROWS[0]), (x, ROWS[-1] + 25))
    for col, label in enumerate(("Jul 2020", "Oct 2020", "Jan 2021")):
        page.insert_text((COLUMNS[col] + 5, ROWS[-1] + 18), label, fontsize=10)
    assert tables_of(convert(document.tobytes()).canonical) == []


def test_req_eng_024_title_row_spanning_the_columns_of_a_two_rule_table_becomes_one_merged_cell() -> None:
    rows = [["Species held in public aquariums of the region"], *[[f"name {row}", f"genus {row}"] for row in range(4)]]
    tables = _ruled_page((100, 70, 400), (190, 70, 400), rows=rows, first_y=115)
    assert len(tables) == 1
    table = tables[0]
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (5, 2)
    title = cell_at(table, 0, 0)
    assert title.cell is not None
    assert title.cell.col_span == 2
    assert text_of(title) == "Species held in public aquariums of the region"
    assert [text_of(cell_at(table, 4, col)) for col in range(2)] == ["name 3", "genus 3"]


def test_req_eng_024_shaded_row_inside_a_ruled_table_does_not_split_the_table() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    edges = (70.0, 170.0, 290.0, 410.0, 530.0)
    for y in (100.0, 122.0, 220.0):
        page.draw_line((edges[0], y), (edges[-1], y), width=0.5)
    for left, right in itertools.pairwise(edges):
        page.draw_rect((left, 145.0, right, 161.0), color=None, fill=(0.85, 0.85, 0.85))
    rows = [["Model", "Size", "Type", "Score"], *[[f"m{row}", f"{row}B", "base", f"0.{row}"] for row in range(6)]]
    for index, row in enumerate(rows):
        y = 115 if index == 0 else 137 + 16 * (index - 1)
        for col, text in enumerate(row):
            page.insert_text((edges[col] + 10, y), text, fontsize=10, fontname="helv")
    tables = tables_of(convert(document.tobytes()).canonical)
    assert [(table.table.rows, table.table.cols) for table in tables if table.table] == [(7, 4)]


def test_req_eng_024_line_starting_left_of_the_rules_is_not_taken_as_a_table_title() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in (100.0, 190.0):
        page.draw_line((90.0, y), (400.0, y), width=0.5)
    page.insert_text((60, 115), "Example 104: check whether a pair of properties has values", fontsize=10)
    for row in range(4):
        page.insert_text((100, 135 + 16 * row), f"name {row}", fontsize=10)
        page.insert_text((220, 135 + 16 * row), f"genus {row}", fontsize=10)
    assert tables_of(convert(document.tobytes()).canonical) == []


def test_req_eng_024_one_column_shaded_code_box_inside_rules_is_not_split_into_columns() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    code = [
        "1.  {",
        '2.      "ids":        [ "A-101",',
        '3.      "more":       "",',
        '4.      "count":      2',
        "5.  }",
    ]
    for y in (100.0, 100.0 + 14 * len(code)):
        page.draw_line((90.0, y), (520.0, y), width=0.5)
    for row, text in enumerate(code):
        top = 100.0 + 14 * row
        page.draw_rect((90.0, top, 520.0, top + 14), color=None, fill=(0.9, 0.9, 0.9))
        page.insert_text((95, top + 11), text, fontsize=10, fontname="cour")
    tables = tables_of(convert(document.tobytes()).canonical)
    assert [table.table.cols for table in tables if table.table] == [1]


def test_req_eng_024_sentence_above_a_single_command_line_between_rules_is_not_a_table() -> None:
    sentence = "The rule provides a default value, but the tool allows the user to override it on the line"
    rows = [[sentence], ["Scanner", "*.c", "--rule", "80"]]
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in (100.0, 124.0, 141.0):
        page.draw_line((70.0, y), (520.0, y), width=0.5)
    page.insert_text((80, 115), rows[0][0], fontsize=10, fontname="helv")
    for col, text in enumerate(rows[1]):
        page.insert_text((80 + col * 100, 136), text, fontsize=10, fontname="helv")
    assert tables_of(convert(document.tobytes()).canonical) == []


_BORDERLESS_BODY = [["1", "8 ml", "6 ml", "0 ml"], ["2", "12 ml", "0 ml", "2 ml"], ["3", "6 ml", "6 ml", "2 ml"]]
_BORDERLESS_LABELS = ["Sample number", "Water amount", "Glucose solution", "Yeast"]


def _label_columns(labels: list[str]) -> list[float]:
    """머리글을 빈칸 하나씩 띄워 한 글줄로 이었을 때 머리글마다의 왼쪽 끝."""
    space = pymupdf.get_text_length(" ", fontname="hebo", fontsize=10)
    lefts = [80.0]
    for label in labels[:-1]:
        lefts.append(lefts[-1] + pymupdf.get_text_length(label, fontname="hebo", fontsize=10) + space)
    return lefts


def _borderless_page(
    header: str | None, body: list[list[str]], header_font: str = "hebo", body_columns: list[float] | None = None
) -> list[Element]:
    """머리 행은 한 글줄로 쓰고, 아래 행의 칸 글은 머리글 왼쪽 끝에 맞춘다."""
    columns = body_columns or _label_columns(_BORDERLESS_LABELS)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((80, 60), "Words before the table", fontsize=10, fontname="helv")
    if header is not None:
        page.insert_text((80, 100), header, fontsize=10, fontname=header_font)
    for index, row in enumerate(body):
        for col, text in enumerate(row):
            page.insert_text((columns[col], 116 + index * 16), text, fontsize=10, fontname="helv")
    page.insert_text((80, 200), "Words after the table", fontsize=10, fontname="helv")
    return tables_of(convert(document.tobytes()).canonical)


def _cell_texts(table: Element) -> dict[tuple[int, int], str]:
    return {(cell.cell.row, cell.cell.col): text_of(cell) for cell in table.children if cell.cell}


_BORDERLESS_HEADER = " ".join(_BORDERLESS_LABELS)


def test_req_eng_024_bold_header_over_aligned_rows_without_lines_becomes_a_table() -> None:
    [table] = _borderless_page(_BORDERLESS_HEADER, _BORDERLESS_BODY)

    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (4, 4)
    cells = _cell_texts(table)
    assert [cells[(0, col)] for col in range(4)] == _BORDERLESS_LABELS
    assert [cells[(2, col)] for col in range(4)] == ["2", "12 ml", "0 ml", "2 ml"]
    assert all(cell.cell.borders.top.style == "none" for cell in table.children if cell.cell)


def test_req_eng_024_aligned_rows_without_a_bold_header_make_no_table() -> None:
    assert _borderless_page(_BORDERLESS_HEADER, _BORDERLESS_BODY, header_font="helv") == []


def test_req_eng_024_bold_line_over_two_column_rows_makes_no_table() -> None:
    assert _borderless_page(_BORDERLESS_HEADER, [row[:2] for row in _BORDERLESS_BODY]) == []


def test_req_eng_024_bold_header_over_a_single_aligned_row_makes_no_table() -> None:
    assert _borderless_page(_BORDERLESS_HEADER, _BORDERLESS_BODY[:1]) == []


def test_req_eng_024_bold_title_crossing_the_column_gaps_makes_no_table() -> None:
    title = "A bold title line that runs straight across all of the columns"
    assert _borderless_page(title, _BORDERLESS_BODY, body_columns=[80.0, 200.0, 280.0, 400.0]) == []


def _grid_with_two_values_in_last_column(right_values: list[str | None], left_text: str = "12.5") -> list[Element]:
    """3×3 격자의 마지막 열에 값 둘을 넓은 틈을 두고 나란히 쓴다. None인 행은 오른쪽 값을 비운다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    draw_grid(page)
    for row, right in enumerate(right_values):
        for col in range(2):
            page.insert_text((COLUMNS[col] + 5, ROWS[row] + 20), f"cell{row}{col}", fontsize=10, fontname="helv")
        page.insert_text((COLUMNS[2] + 5, ROWS[row] + 20), left_text, fontsize=10, fontname="helv")
        if right is not None:
            page.insert_text((COLUMNS[2] + 60, ROWS[row] + 20), right, fontsize=10, fontname="helv")
    return tables_of(convert(document.tobytes()).canonical)


def test_req_eng_024_two_value_columns_in_one_drawn_column_split_at_the_blank_between_them() -> None:
    [table] = _grid_with_two_values_in_last_column(["7.25", "8.5", "9.75"])

    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 4)
    cells = {(cell.cell.row, cell.cell.col): cell for cell in table.children if cell.cell}
    assert text_of(cells[(1, 2)]) == "12.5"
    assert text_of(cells[(1, 3)]) == "8.5"
    assert cells[(1, 2)].cell.borders.right.style == "none"
    assert cells[(1, 3)].cell.borders.right.style == "solid"


def test_req_eng_024_blank_with_text_on_one_side_in_a_single_row_does_not_split_the_column() -> None:
    [table] = _grid_with_two_values_in_last_column(["7.25", None, None])
    assert table.table is not None
    assert table.table.cols == 3


def test_req_eng_024_words_with_ordinary_spaces_do_not_split_the_column() -> None:
    [table] = _grid_with_two_values_in_last_column([None, None, None], left_text="Total of all units")
    assert table.table is not None
    assert table.table.cols == 3


_BLANK_FORM_ROWS = [["Added cation", "Settling rate"], ["K+"], ["Na+"], ["Ca2+"], ["Check"]]


def test_req_eng_024_blank_form_with_only_the_first_column_filled_between_two_rules_is_found() -> None:
    [table] = _ruled_page((100, 70, 520), (190, 70, 520), rows=_BLANK_FORM_ROWS, first_y=115)

    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (5, 2)
    cells = {(cell.cell.row, cell.cell.col): text_of(cell) for cell in table.children if cell.cell}
    assert cells[(0, 1)] == "Settling rate"
    assert cells[(4, 0)] == "Check"
    assert cells[(4, 1)] == ""


def test_req_eng_024_two_column_line_over_a_single_first_column_line_is_not_a_blank_form() -> None:
    assert _ruled_page((100, 70, 520), (150, 70, 520), rows=_BLANK_FORM_ROWS[:2], first_y=115) == []


def test_req_eng_024_label_over_prose_lines_between_two_rules_is_not_a_blank_form() -> None:
    rows = [["Note", "Details"], ["A sentence of plain prose fills this line across the page width"]] * 2
    assert _ruled_page((100, 70, 520), (190, 70, 520), rows=rows, first_y=115) == []


def _aligned_body_lines() -> list[TextLine]:
    columns = (80.0, 150.0, 240.0)
    return [TextLine(120.0 + 16 * row, 10.0, False, ((left, left + 20.0),)) for row in range(3) for left in columns]


def test_req_eng_024_tiny_gap_inside_a_bold_word_does_not_split_the_header() -> None:
    # 둘째 머리글 「Op|erators」 사이 0.1pt 틈이 둘째 열 왼쪽 끝(150)과 맞는다. 셋째 머리글은 셋째 열 위에 있다.
    header = TextLine(100.0, 10.0, True, ((80.0, 120.0), (125.0, 149.9), (150.0, 200.0), (240.0, 280.0)))
    assert find_text_grids([header, *_aligned_body_lines()], []) == []


def test_req_eng_024_header_without_a_label_over_every_column_makes_no_table() -> None:
    labels = ["Arithmetic", "Operators"]
    columns = _label_columns(labels)
    body = [
        ["add", "Addition", "Price add 5"],
        ["sub", "Subtraction", "Price sub 5"],
        ["mul", "Product", "Price mul 2"],
    ]
    columns.append(columns[-1] + 140.0)
    assert _borderless_page(" ".join(labels), body, body_columns=columns) == []


def test_req_eng_024_code_block_with_an_indented_line_between_two_rules_is_not_a_blank_form() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in (100.0, 190.0):
        page.draw_line((70.0, y), (520.0, y), width=0.5)
    page.insert_text((80, 115), "PATCH /service/Products", fontsize=10, fontname="cour")
    page.insert_text((330, 115), "eq 'brown'", fontsize=10, fontname="cour")
    for row, (indent, text) in enumerate([(0, "Content-Type: json"), (0, "{"), (24, '"Color": "taupe"'), (0, "}")]):
        page.insert_text((80 + indent, 131 + 16 * row), text, fontsize=10, fontname="cour")
    assert tables_of(convert(document.tobytes()).canonical) == []


def test_req_eng_024_lines_starting_left_of_the_rules_are_not_a_blank_form() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in (100.0, 190.0):
        page.draw_line((90.0, y), (520.0, y), width=0.5)
    page.insert_text((70, 115), "Example request", fontsize=10, fontname="helv")
    page.insert_text((330, 115), "gt 5.00", fontsize=10, fontname="helv")
    for row, text in enumerate(["Example 34: entity count", "Example 35: entity list", "Example 36: total"]):
        page.insert_text((70, 131 + 16 * row), text, fontsize=10, fontname="helv")
    assert tables_of(convert(document.tobytes()).canonical) == []


def _with_korean_font(page: pymupdf.Page) -> str:
    """PDFium이 글자를 읽을 수 있게 pymupdf에 든 CJK 글꼴을 쪽에 넣고 그 이름을 돌려준다."""
    page.insert_font(fontname="kr", fontbuffer=pymupdf.Font("cjk").buffer)
    return "kr"


def _grid_with_last_column_pieces(rows: list[list[tuple[float, str]]]) -> list[Element]:
    """3×3 격자의 마지막 열에 행마다 (열 왼쪽에서 띄운 거리, 글) 조각을 쓴다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    korean = _with_korean_font(page)
    draw_grid(page)
    for row, pieces in enumerate(rows):
        for col in range(2):
            page.insert_text((COLUMNS[col] + 5, ROWS[row] + 20), f"cell{row}{col}", fontsize=10, fontname="helv")
        for offset, text in pieces:
            page.insert_text((COLUMNS[2] + offset, ROWS[row] + 20), text, fontsize=10, fontname=korean)
    return tables_of(convert(document.tobytes()).canonical)


def test_req_eng_024_letter_spaced_words_in_a_drawn_column_do_not_split_it() -> None:
    [table] = _grid_with_last_column_pieces([[(5, "구"), (40, "분")], [(5, "전"), (40, "체")], [(5, "합"), (40, "계")]])
    assert table.table is not None
    assert table.table.cols == 3


def test_req_eng_024_bullets_before_items_in_a_drawn_column_do_not_split_it() -> None:
    [table] = _grid_with_last_column_pieces([[(5, "●"), (25, "HWP")], [(5, "●"), (25, "ODT")], [(5, "●"), (25, "PDF")]])
    assert table.table is not None
    assert table.table.cols == 3


def test_req_eng_024_row_of_spaced_values_in_a_drawn_column_does_not_split_it() -> None:
    values = [[(5, "10"), (22, "11"), (39, "12"), (65, "13")], [(5, "20"), (22, "21"), (39, "22"), (65, "23")]]
    [table] = _grid_with_last_column_pieces([*values, []])
    assert table.table is not None
    assert table.table.cols == 3


def test_req_eng_024_form_labels_with_a_mark_on_one_line_do_not_split_the_column() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    korean = _with_korean_font(page)
    draw_grid(page)
    for row in range(3):
        for col in range(2):
            page.insert_text((COLUMNS[col] + 5, ROWS[row] + 9), f"cell{row}{col}", fontsize=8, fontname="helv")
        for line, label in enumerate(["성명:", "주소:", "등록번호:"]):
            page.insert_text((COLUMNS[2] + 5, ROWS[row] + 9 + 9 * line), label, fontsize=8, fontname=korean)
        page.insert_text((COLUMNS[2] + 60, ROWS[row] + 9), "(인)", fontsize=8, fontname=korean)
    [table] = tables_of(convert(document.tobytes()).canonical)
    assert table.table is not None
    assert table.table.cols == 3


def test_req_eng_024_bold_header_over_aligned_rows_crossed_by_drawn_column_lines_makes_no_table() -> None:
    columns = _label_columns(_BORDERLESS_LABELS)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((80, 100), _BORDERLESS_HEADER, fontsize=10, fontname="hebo")
    for index, row in enumerate(_BORDERLESS_BODY):
        for col, text in enumerate(row):
            page.insert_text((columns[col], 116 + index * 16), text, fontsize=10, fontname="helv")
    for left in columns[1:]:
        page.draw_line((left - 3, 88), (left - 3, 156), width=0.5)
    assert tables_of(convert(document.tobytes()).canonical) == []


def test_req_eng_024_closing_parentheses_across_the_blank_do_not_split_the_column() -> None:
    rows = [[(5, "성명"), (60, "(인)")], [(5, "참석 ("), (60, ")")], [(5, "지정 ("), (60, ")")]]
    [table] = _grid_with_last_column_pieces(rows)
    assert table.table is not None
    assert table.table.cols == 3


def test_req_eng_024_text_of_a_cell_spanning_two_columns_does_not_count_as_a_column_value() -> None:
    xs, ys = (100.0, 200.0, 300.0, 400.0), (100.0, 130.0, 160.0, 190.0, 220.0)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    korean = _with_korean_font(page)
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[1] if x == xs[2] else ys[0]), (x, ys[-1]))
    page.insert_text((xs[1] + 5, ys[0] + 20), "Header", fontsize=10, fontname="helv")
    page.insert_text((xs[2] + 60, ys[0] + 20), "참석자", fontsize=10, fontname=korean)
    for row, (left, right) in enumerate([("성명", "(인)"), ("참석 (", ")"), ("지정 (", ")")], start=1):
        for col in range(2):
            page.insert_text((xs[col] + 5, ys[row] + 20), f"cell{row}{col}", fontsize=10, fontname="helv")
        page.insert_text((xs[2] + 5, ys[row] + 20), left, fontsize=10, fontname=korean)
        page.insert_text((xs[2] + 60, ys[row] + 20), right, fontsize=10, fontname=korean)
    [table] = tables_of(convert(document.tobytes()).canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (4, 3)


def test_req_eng_024_blank_crossed_by_text_of_cells_spanning_two_columns_does_not_split_the_column() -> None:
    xs, ys = (100.0, 200.0, 300.0, 400.0), (100.0, 130.0, 160.0, 190.0, 220.0)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    korean = _with_korean_font(page)
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[2] if x == xs[2] else ys[0]), (x, ys[-1]))
    rows = [("신문", "방송"), ("주부", "기타"), ("2024년", "3월 5일"), ("2025년", "4월 1일")]
    for row, (left, right) in enumerate(rows):
        page.insert_text((xs[0] + 5, ys[row] + 20), f"label{row}", fontsize=10, fontname="helv")
        page.insert_text((xs[1] + 5, ys[row] + 20), f"cell{row}", fontsize=10, fontname="helv")
        page.insert_text((xs[2] + 5, ys[row] + 20), left, fontsize=10, fontname=korean)
        page.insert_text((xs[2] + 55, ys[row] + 20), right, fontsize=10, fontname=korean)
    [table] = tables_of(convert(document.tobytes()).canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (4, 3)


def _merged_top_left_pdf(*top_left_texts: tuple[float, str]) -> bytes:
    """첫 행의 첫 두 열 사이 세로선만 없는 3×3 표. top_left_texts는 그 합쳐진 칸에 넣을 (x, 글)이다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    draw_grid(page, merged_top_left=True)
    for x, text in top_left_texts:
        page.insert_text((x, ROWS[0] + 20), text, fontsize=10)
    page.insert_text((COLUMNS[2] + 5, ROWS[0] + 20), "cell02", fontsize=10)
    for row in (1, 2):
        for col in range(3):
            page.insert_text((COLUMNS[col] + 5, ROWS[row] + 20), f"cell{row}{col}", fontsize=10)
    return document.tobytes()


def _top_left_cells(data: bytes) -> list[tuple[int, int, str]]:
    """첫 행에서 첫 두 열을 차지한 칸마다 (열, 걸친 열 수, 글)."""
    [table] = tables_of(convert(data).canonical)
    cells = [cell for cell in table.children if cell.cell and cell.cell.row == 0 and cell.cell.col < 2]
    return [(cell.cell.col, cell.cell.col_span, text_of(cell)) for cell in cells if cell.cell]


def test_req_eng_024_cell_merged_for_a_missing_line_splits_where_each_column_has_its_own_text() -> None:
    data = _merged_top_left_pdf((COLUMNS[0] + 5, "Area"), (COLUMNS[1] + 5, "Competence"))
    assert _top_left_cells(data) == [(0, 1, "Area"), (1, 1, "Competence")]
    assert invariant_problems(convert(data).canonical) == []


def test_req_eng_024_split_cells_keep_the_outer_borders_and_have_none_between_them() -> None:
    data = _merged_top_left_pdf((COLUMNS[0] + 5, "Area"), (COLUMNS[1] + 5, "Competence"))
    [table] = tables_of(convert(data).canonical)
    assert len(table.children) == 9
    left, right = cell_at(table, 0, 0), cell_at(table, 0, 1)
    assert left.cell is not None and right.cell is not None
    assert (left.cell.borders.left.style, left.cell.borders.right.style) == ("solid", "none")
    assert (right.cell.borders.left.style, right.cell.borders.right.style) == ("none", "solid")
    assert right.anchors[0].boxes[0] == pytest.approx((200.0, 100.0, 300.0, 130.0), abs=1.0)


def test_req_eng_024_text_running_across_the_missing_line_keeps_the_merged_cell() -> None:
    data = _merged_top_left_pdf((COLUMNS[1] - 30, "centred heading"))
    assert _top_left_cells(data) == [(0, 2, "centred heading")]


def test_req_eng_024_two_texts_read_as_one_line_over_the_missing_line_keep_the_merged_cell() -> None:
    # 「Area of competences」는 첫 열 글처럼 왼쪽 끝이 맞고 199.5pt에서 끝나, 둘째 열 글과 5.5pt만 떨어져 한 글줄로 읽힌다.
    data = _merged_top_left_pdf((COLUMNS[0] + 5, "Area of competences"), (COLUMNS[1] + 5, "Competence"))
    assert _top_left_cells(data) == [(0, 2, "Area of competences Competence")]


def test_req_eng_024_letter_spaced_word_over_the_missing_line_keeps_the_merged_cell() -> None:
    data = _merged_top_left_pdf((COLUMNS[0] + 5, "A"), (COLUMNS[1] + 5, "B"))
    assert _top_left_cells(data) == [(0, 2, "A B")]


def test_req_eng_024_justified_line_with_wide_blanks_keeps_the_merged_cell() -> None:
    data = _merged_top_left_pdf((COLUMNS[0] + 5, "aa"), (COLUMNS[0] + 50, "bb"), (COLUMNS[1] + 5, "cc"))
    assert _top_left_cells(data) == [(0, 2, "aa bb cc")]


def test_req_eng_024_text_not_set_like_its_column_keeps_the_merged_cell() -> None:
    data = _merged_top_left_pdf((COLUMNS[0] + 5, "Area"), (COLUMNS[1] + 37, "zz"))
    assert _top_left_cells(data) == [(0, 2, "Area zz")]


def test_req_eng_024_merged_cell_between_rows_merged_the_same_way_is_not_split() -> None:
    # 둘째 열 왼쪽 세로선이 셋째 행부터 있어 첫 두 행이 똑같이 합쳐져 있다. 첫 행의 위아래에는 그 경계에서 갈린 행이 없다.
    xs, ys = (100.0, 200.0, 300.0, 400.0), (100.0, 130.0, 160.0, 190.0, 220.0)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[2] if x == xs[1] else ys[0]), (x, ys[-1]))
    page.insert_text((xs[0] + 5, ys[0] + 20), "Area", fontsize=10)
    page.insert_text((xs[1] + 5, ys[0] + 20), "Competence", fontsize=10)
    page.insert_text((xs[0] + 5, ys[1] + 20), "merged", fontsize=10)
    for row in (0, 1):
        page.insert_text((xs[2] + 5, ys[row] + 20), f"cell{row}2", fontsize=10)
    for row in (2, 3):
        for col in range(3):
            page.insert_text((xs[col] + 5, ys[row] + 20), f"cell{row}{col}", fontsize=10)
    assert _top_left_cells(document.tobytes()) == [(0, 2, "Area Competence")]


def test_req_eng_024_split_cell_text_is_not_counted_as_a_value_of_its_new_column() -> None:
    # 합쳐졌던 머리 칸의 글 「total」이 셋째 열의 오른쪽 값 자리에 놓여도, 그 열을 양식 칸(「name … (sign)」)의 빈칸에서 둘로 나누지 않는다.
    xs, ys = (100.0, 200.0, 300.0, 400.0), (100.0, 130.0, 160.0, 190.0, 220.0)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[1] if x == xs[2] else ys[0]), (x, ys[-1]))
    page.insert_text((xs[1] + 5, ys[0] + 20), "Header", fontsize=10)
    # 「total」의 오른쪽 끝을 아래 칸 글 「(sign)」의 오른쪽 끝에 맞춘다. 그래야 머리 칸이 열마다 나뉜다.
    right_end = xs[2] + 60 + pymupdf.get_text_length("(sign)", fontname="helv", fontsize=10)
    total_left = right_end - pymupdf.get_text_length("total", fontname="helv", fontsize=10)
    page.insert_text((total_left, ys[0] + 20), "total", fontsize=10)
    for row, (left, right) in enumerate([("name", "(sign)"), ("here (", ")"), ("there (", ")")], start=1):
        for col in range(2):
            page.insert_text((xs[col] + 5, ys[row] + 20), f"cell{row}{col}", fontsize=10)
        page.insert_text((xs[2] + 5, ys[row] + 20), left, fontsize=10)
        page.insert_text((xs[2] + 60, ys[row] + 20), right, fontsize=10)
    [table] = tables_of(convert(document.tobytes()).canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (4, 3)
    first_row = [(cell.cell.col, text_of(cell)) for cell in table.children if cell.cell and cell.cell.row == 0]
    assert first_row == [(0, ""), (1, "Header"), (2, "total")]


def _grid_with_a_strip_pdf(
    strip_x: float, columns: tuple[float, ...] = COLUMNS, strip_text: str | None = None
) -> bytes:
    """가운데 행에만 strip_x에 세로선을 하나 더 그어, 그 행에 글 없는 좁은 칸(띠)이 생기게 한 표."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y in ROWS:
        page.draw_line((columns[0], y), (columns[-1], y))
    for x in columns:
        page.draw_line((x, ROWS[0]), (x, ROWS[-1]))
    page.draw_line((strip_x, ROWS[1]), (strip_x, ROWS[2]))
    for row in range(3):
        for col in range(len(columns) - 1):
            page.insert_text((columns[col] + 12, ROWS[row] + 20), f"cell{row}{col}", fontsize=10)
    if strip_text:
        left = min(strip_x, min(columns, key=lambda x: abs(x - strip_x)))
        page.insert_text((left + 1, ROWS[1] + 20), strip_text, fontsize=10)
    return document.tobytes()


def _shape_and_box(data: bytes, row: int, col: int) -> tuple[tuple[int, int], tuple[float, ...]]:
    tables = tables_of(convert(data).canonical)
    assert len(tables) == 1
    assert tables[0].table is not None
    return (tables[0].table.rows, tables[0].table.cols), cell_at(tables[0], row, col).anchors[0].boxes[0]


def test_req_eng_024_narrow_empty_strip_right_of_a_full_line_joins_the_column_on_its_right() -> None:
    # 200에는 표 높이만큼, 205에는 가운데 행에만 선이 있다. 선이 적은 205 경계를 지운다.
    shape, box = _shape_and_box(_grid_with_a_strip_pdf(COLUMNS[1] + 5), 1, 1)
    assert shape == (3, 3)
    assert box == pytest.approx((200.0, 130.0, 300.0, 160.0), abs=1.0)


def test_req_eng_024_narrow_empty_strip_left_of_a_full_line_joins_the_column_on_its_left() -> None:
    shape, box = _shape_and_box(_grid_with_a_strip_pdf(COLUMNS[2] - 5), 1, 1)
    assert shape == (3, 3)
    assert box == pytest.approx((200.0, 130.0, 300.0, 160.0), abs=1.0)


def test_req_eng_024_narrow_empty_strip_at_the_left_edge_joins_the_first_column() -> None:
    shape, box = _shape_and_box(_grid_with_a_strip_pdf(COLUMNS[0] + 5), 1, 0)
    assert shape == (3, 3)
    assert box == pytest.approx((100.0, 130.0, 200.0, 160.0), abs=1.0)


def test_req_eng_024_narrow_strip_with_text_stays_a_column() -> None:
    shape, _ = _shape_and_box(_grid_with_a_strip_pdf(COLUMNS[1] + 5, strip_text="i"), 1, 1)
    assert shape == (3, 4)


def test_req_eng_024_narrow_empty_strip_of_a_two_column_table_is_not_joined() -> None:
    shape, _ = _shape_and_box(_grid_with_a_strip_pdf(COLUMNS[0] + 5, columns=(100.0, 300.0)), 1, 1)
    assert shape == (3, 2)


def test_req_eng_024_narrow_empty_strip_between_rules_read_from_a_scan_stays_a_column() -> None:
    # 스캔 그림의 선 격자는 그린 선과 면의 변을 가릴 수 없어 띠를 넘기는 규칙을 걸지 않는다(이미지 엔진의 출력을 그대로 둔다).
    horizontal = [(COLUMNS[0], y, COLUMNS[-1], y) for y in ROWS]
    vertical = [(x, ROWS[0], x, ROWS[-1]) for x in COLUMNS] + [(COLUMNS[1] + 5, ROWS[1], COLUMNS[1] + 5, ROWS[2])]
    points = [(COLUMNS[col] + 30, ROWS[row] + 15) for row in range(3) for col in range(3)]
    [scanned] = grids_with_text(grids_from_rules(horizontal, vertical), points)
    assert len(scanned.xs) - 1 == 4
    [drawn] = grids_with_text(grids_from_rules(horizontal, vertical), points, on_drawn_page=True)
    assert len(drawn.xs) - 1 == 3


_OPEN_COLUMNS = (100.0, 200.0, 300.0, 400.0, 500.0)
_OPEN_RULES = (100.0, 130.0, 160.0)
_OPEN_BOTTOM = 280.0


def _centred(text: str, col: int) -> tuple[float, str]:
    middle = (_OPEN_COLUMNS[col] + _OPEN_COLUMNS[col + 1]) / 2
    return (middle - pymupdf.get_text_length(text, fontname="helv", fontsize=10) / 2, text)


def _open_sided_table_pdf(
    *above: tuple[float, str],
    bottom_ends: tuple[float, float, float] = (_OPEN_BOTTOM, _OPEN_BOTTOM, _OPEN_BOTTOM),
    rule_ends: tuple[tuple[float, float], ...] = ((100.0, 500.0),) * 3,
    outer_lines: bool = False,
) -> bytes:
    """바깥 세로선 없이 가로선 셋이 양옆으로 이어지고, 안쪽 세로선 셋이 맨 아래 가로선보다 더 내려간 표. above는 맨 위 선 위의 (x, 글)이다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for y, (left, right) in zip(_OPEN_RULES, rule_ends, strict=True):
        page.draw_line((left, y), (right, y))
    for x, end in zip(_OPEN_COLUMNS[1:-1], bottom_ends, strict=True):
        page.draw_line((x, _OPEN_RULES[0]), (x, end))
    if outer_lines:
        for x in (_OPEN_COLUMNS[0], _OPEN_COLUMNS[-1]):
            page.draw_line((x, _OPEN_RULES[0]), (x, _OPEN_BOTTOM))
        page.draw_line((_OPEN_COLUMNS[0], _OPEN_BOTTOM), (_OPEN_COLUMNS[-1], _OPEN_BOTTOM))
    for row in range(3):
        for col in range(4):
            page.insert_text((_OPEN_COLUMNS[col] + 5, _OPEN_RULES[row] + 20), f"cell{row}{col}", fontsize=10)
    for x, text in above:
        page.insert_text((x, 90.0), text, fontsize=10)
    return document.tobytes()


def _rows_of(data: bytes) -> list[list[str]]:
    tables = tables_of(convert(data).canonical)
    assert len(tables) == 1
    assert tables[0].table is not None
    rows: list[list[str]] = [[] for _ in range(tables[0].table.rows)]
    for cell in tables[0].children:
        assert cell.cell is not None
        rows[cell.cell.row].append(text_of(cell))
    return rows


_OPEN_BODY = [[f"cell{row}{col}" for col in range(4)] for row in range(3)]


def test_req_eng_024_columns_outside_the_outer_drawn_lines_of_an_open_sided_table_belong_to_it() -> None:
    assert _rows_of(_open_sided_table_pdf()) == _OPEN_BODY


def test_req_eng_024_inner_lines_ending_a_little_apart_below_the_last_rule_still_close_the_last_row() -> None:
    # 세로선 끝이 276·280으로 4pt 어긋난다(아래 가로선에서 늘어난 길이 120pt의 3.3%).
    assert _rows_of(_open_sided_table_pdf(bottom_ends=(262.0, 276.0, 280.0))) == _OPEN_BODY


def test_req_eng_024_single_rule_running_past_the_drawn_lines_does_not_widen_the_table() -> None:
    data = _open_sided_table_pdf(rule_ends=((100.0, 500.0), (200.0, 400.0), (200.0, 400.0)))
    assert _rows_of(data) == [row[1:3] for row in _OPEN_BODY]


def test_req_eng_024_open_sided_table_read_from_a_scan_is_not_widened_past_its_outer_rules() -> None:
    # 스캔 선 격자에는 양옆 닫기를 걸지 않는다. 끝이 모인 세로선으로 아래를 닫는 예전 규칙만 걸려 세 행 두 열이다.
    horizontal = [(100.0, y, 500.0, y) for y in _OPEN_RULES]
    vertical = [(x, _OPEN_RULES[0], x, _OPEN_BOTTOM) for x in _OPEN_COLUMNS[1:-1]]
    [scanned] = grids_from_rules(horizontal, vertical)
    assert (len(scanned.ys) - 1, len(scanned.xs) - 1) == (3, 2)


def test_req_eng_024_labels_centred_over_the_columns_above_the_top_rule_become_the_header_row() -> None:
    data = _open_sided_table_pdf(_centred("One", 1), _centred("Two", 2), _centred("Three", 3))
    assert _rows_of(data) == [["", "One", "Two", "Three"], *_OPEN_BODY]
    assert invariant_problems(convert(data).canonical) == []


def test_req_eng_024_title_and_unit_note_at_the_table_edges_above_the_top_rule_stay_outside() -> None:
    data = _open_sided_table_pdf((_OPEN_COLUMNS[0] + 5, "Table 1"), (_OPEN_COLUMNS[-1] - 35, "(unit)"))
    assert _rows_of(data) == _OPEN_BODY


def test_req_eng_024_text_running_over_a_column_edge_above_the_top_rule_stays_outside() -> None:
    # 「m」 열세 자는 202pt에서 310pt까지라 둘째 열 가운데에 놓이면서 오른쪽 열 경계(300pt)를 넘는다.
    data = _open_sided_table_pdf((_OPEN_COLUMNS[1] + 2, "m" * 13), _centred("Three", 3))
    assert _rows_of(data) == _OPEN_BODY


def test_req_eng_024_labels_above_a_table_with_drawn_sides_stay_outside() -> None:
    data = _open_sided_table_pdf(_centred("One", 1), _centred("Two", 2), _centred("Three", 3), outer_lines=True)
    assert _rows_of(data) == _OPEN_BODY


def test_req_eng_024_labels_beside_text_left_of_the_table_stay_outside() -> None:
    data = _open_sided_table_pdf((40.0, "Note"), _centred("One", 1), _centred("Two", 2), _centred("Three", 3))
    assert _rows_of(data) == _OPEN_BODY


def test_req_eng_024_single_label_centred_over_one_column_above_the_top_rule_stays_outside() -> None:
    assert _rows_of(_open_sided_table_pdf(_centred("Total", 2))) == _OPEN_BODY


_VALUE_ROWS = [("alpha", "0.91", "1.5"), ("beta", "0.85", "2.5"), ("gamma", "0.70", "3.5"), ("delta", "0.66", "4.5")]


def _ruled_rows(
    *head_rows: tuple[tuple[float, str], ...],
    second_value_x: float = 290.0,
    value_rows: tuple[tuple[str, str, str], ...] = (),
) -> list[list[str]]:
    """위·머리글 아래·아래 가로선만 있는 표를 변환해 행마다 칸 글을 돌려준다. head_rows는 머리글 줄마다 (x, 글)이고,
    본문 네 행(value_rows, 없으면 _VALUE_ROWS)은 80·200·second_value_x에 값을 둔다. 빈 값은 쓰지 않는다."""
    value_rows = value_rows or tuple(_VALUE_ROWS)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    rule_under_head = 106.0 + 16.0 * len(head_rows)
    for y in (100.0, rule_under_head, rule_under_head + 16.0 * len(value_rows) + 12.0):
        page.draw_line((70, y), (520, y), width=0.5)
    for index, row in enumerate(head_rows):
        for x, text in row:
            page.insert_text((x, 115.0 + 16.0 * index), text, fontsize=10, fontname="helv")
    for index, values in enumerate(value_rows):
        for x, text in zip((80.0, 200.0, second_value_x), values, strict=True):
            if text:
                page.insert_text((x, rule_under_head + 17.0 + 16.0 * index), text, fontsize=10, fontname="helv")
    tables = tables_of(convert(document.tobytes()).canonical)
    assert len(tables) == 1
    assert tables[0].table is not None
    rows: list[list[str]] = [[] for _ in range(tables[0].table.rows)]
    for cell in tables[0].children:
        assert cell.cell is not None
        rows[cell.cell.row].append(text_of(cell) + ("[2]" if cell.cell.col_span == 2 else ""))
    return rows


_VALUE_CELLS = [list(values) for values in _VALUE_ROWS]


def test_req_eng_024_heading_over_two_value_columns_of_a_ruled_table_spans_them() -> None:
    # 「Group heading wide」가 둘째·셋째 열 사이 틈 위에 놓여, 글자 없는 세로 틈으로는 두 열이 한 열로 보인다.
    rows = _ruled_rows(
        ((80.0, "Model"), (215.0, "Group heading wide")), ((80.0, "name"), (200.0, "first"), (290.0, "second"))
    )
    assert rows == [["Model", "Group heading wide[2]"], ["name", "first", "second"], *_VALUE_CELLS]


def test_req_eng_024_text_over_the_blank_in_too_many_rows_keeps_one_column() -> None:
    # 여섯 행 가운데 두 행(33%)의 글이 값 사이 틈을 건넌다.
    wide = ((80.0, "Model"), (215.0, "Group heading wide"))
    rows = _ruled_rows(wide, wide)
    assert rows == [["Model", "Group heading wide"]] * 2 + [
        [name, f"{first} {second}"] for name, first, second in _VALUE_ROWS
    ]


def test_req_eng_024_values_set_less_than_a_column_gap_apart_stay_one_column() -> None:
    # 본문 값 사이가 8.5pt다. 값 사이 빈칸(0.5em)보다는 넓지만 열 사이 틈(10pt)보다 좁다.
    rows = _ruled_rows(((80.0, "Model"), (200.0, "Group heading")), second_value_x=228.0)
    assert rows == [["Model", "Group heading"]] + [[name, f"{first} {second}"] for name, first, second in _VALUE_ROWS]


def test_req_eng_024_heading_ending_just_before_the_next_value_column_stays_in_its_own_column() -> None:
    # 머리글이 셋째 열 값이 시작하는 자리 3pt 앞에서 끝난다. 열은 그 좁은 틈에서 나뉘고 머리글 칸은 걸치지 않는다.
    heading = "Waterways with grade"
    second = 200.0 + pymupdf.get_text_length(heading, fontname="helv", fontsize=10) + 3.0
    rows = _ruled_rows(((80.0, "Model"), (200.0, heading)), second_value_x=second)
    assert rows == [["Model", heading, ""], *_VALUE_CELLS]


def test_req_eng_024_single_row_with_two_values_under_a_wide_heading_keeps_one_column() -> None:
    # 값이 둘로 갈린 행이 하나뿐이다. 두 행 이상이 같은 자리에서 값을 띄워야 열로 본다.
    values = (("alpha", "0.91", "1.5"), ("beta", "0.85", ""), ("gamma", "0.70", ""), ("delta", "0.66", ""))
    rows = _ruled_rows(((80.0, "Model"), (215.0, "Group heading wide")), value_rows=values)
    assert rows == [
        ["Model", "Group heading wide"],
        ["alpha", "0.91 1.5"],
        ["beta", "0.85"],
        ["gamma", "0.70"],
        ["delta", "0.66"],
    ]


def _two_borderless_tables(second_header: str) -> list[tuple[int, int]]:
    """선 없는 표 아래에 굵은 머리 행과 본문 한 행을 더 둔 쪽에서 찾은 표마다 (행 수, 열 수)."""
    columns = _label_columns(_BORDERLESS_LABELS)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((80, 100), _BORDERLESS_HEADER, fontsize=10, fontname="hebo")
    for index, row in enumerate(_BORDERLESS_BODY):
        for col, text in enumerate(row):
            page.insert_text((columns[col], 116 + index * 16), text, fontsize=10, fontname="helv")
    page.insert_text((80, 220), "A sentence between the two tables.", fontsize=10, fontname="helv")
    page.insert_text((80, 260), second_header, fontsize=10, fontname="hebo")
    for col, text in enumerate(["1", "16 ml", "12 ml", "0 ml"]):
        page.insert_text((columns[col], 276), text, fontsize=10, fontname="helv")
    tables = tables_of(convert(document.tobytes()).canonical)
    return [(table.table.rows, table.table.cols) for table in tables if table.table]


def test_req_eng_024_header_of_an_earlier_borderless_table_over_a_single_row_makes_a_second_table() -> None:
    assert _two_borderless_tables(_BORDERLESS_HEADER) == [(4, 4), (2, 4)]


def test_req_eng_024_new_bold_line_over_a_single_row_after_a_borderless_table_makes_no_table() -> None:
    # 두 글자만 자리를 바꿔 단어 폭과 뒤 단어의 자리가 앞 표 머리 행과 같다. 글이 달라 되풀이된 머리 행이 아니다.
    assert _two_borderless_tables(_BORDERLESS_HEADER.replace("number", "numbre")) == [(4, 4)]


def _value_grid(rows: int, value_columns: int) -> tuple[Grid, list[PlacedGlyph]]:
    """한 열짜리 가로선 표 격자와, 행마다 22pt 간격으로 늘어놓은 한 글자 값 value_columns개(값 사이 틈 16pt)."""
    right = 120.0 + 22.0 * value_columns
    ys = tuple(100.0 + 20.0 * row for row in range(rows + 1))
    cells = tuple(GridCell(row, 0, 1, 1, (100.0, ys[row], right, ys[row + 1]), _NO_BORDERS) for row in range(rows))
    glyphs = [
        PlacedGlyph(110.0 + 22.0 * col, 116.0 + 22.0 * col, 113.0 + 22.0 * col, ys[row] + 10.0, 6.0, "1", row)
        for row in range(rows)
        for col in range(value_columns)
    ]
    return Grid((100.0, right), ys, cells, {(row, 0): row for row in range(rows)}), glyphs


def test_req_eng_024_value_columns_are_parted_up_to_the_ruled_column_limit() -> None:
    grid, glyphs = _value_grid(3, _MAX_RULED_COLUMNS)
    assert len(_with_value_columns_parted(grid, glyphs).xs) - 1 == _MAX_RULED_COLUMNS


def test_req_eng_024_value_columns_are_not_parted_past_the_ruled_column_limit() -> None:
    grid, glyphs = _value_grid(3, _MAX_RULED_COLUMNS + 1)
    assert _with_value_columns_parted(grid, glyphs) is grid


def test_req_eng_024_value_columns_are_parted_in_a_table_at_the_glyph_limit() -> None:
    grid, glyphs = _value_grid(_MAX_PARTED_TABLE_GLYPHS // 2, 2)
    assert len(glyphs) <= _MAX_PARTED_TABLE_GLYPHS
    assert len(_with_value_columns_parted(grid, glyphs).xs) == 3


def test_req_eng_024_value_columns_are_not_parted_in_a_table_over_the_glyph_limit() -> None:
    grid, glyphs = _value_grid(_MAX_PARTED_TABLE_GLYPHS // 2 + 1, 2)
    assert _with_value_columns_parted(grid, glyphs) is grid


def test_req_eng_024_cut_rounding_onto_a_column_edge_leaves_that_column_and_parts_the_next() -> None:
    # 첫 열에서 고른 자리(199.9997)가 소수 셋째 자리로 반올림되면 열 경계 200과 같아진다. 둘째 열은 260에서 나뉜다.
    ys = (100.0, 120.0, 140.0, 160.0)
    cells = tuple(
        GridCell(row, col, 1, 1, (left, ys[row], right, ys[row + 1]), _NO_BORDERS)
        for row in range(3)
        for col, (left, right) in enumerate(((100.0, 200.0), (200.0, 400.0)))
    )
    grid = Grid((100.0, 200.0, 400.0), ys, cells, {(cell.row, cell.col): index for index, cell in enumerate(cells)})
    glyphs = [
        PlacedGlyph(105.0, 110.0, 107.5, 110.0, 10.0, "a", 0),
        PlacedGlyph(199.9998, 200.0, 199.9999, 110.0, 10.0, "b", 1),
        PlacedGlyph(105.0, 110.0, 107.5, 130.0, 10.0, "c", 2),
        PlacedGlyph(199.9998, 200.0, 199.9999, 130.0, 10.0, "d", 3),
        PlacedGlyph(104.0, 199.9996, 151.8, 150.0, 10.0, "e", 4),
        *(PlacedGlyph(x, x + 10.0, x + 5.0, y, 10.0, "v", 5) for x in (210.0, 300.0) for y in (110.0, 130.0, 150.0)),
    ]
    assert _with_value_columns_parted(grid, glyphs).xs == (100.0, 200.0, 260.0, 400.0)


def test_req_eng_024_finding_the_cut_between_thousands_of_staggered_values_takes_well_under_a_second() -> None:
    # 행마다 값 자리를 조금씩 밀어 끝점이 모두 다르다. 끝점 쌍마다 행 전체를 다시 보면 조각 수의 제곱으로 늘어 수 초가 걸린다.
    pieces = {
        row: [(150.0 + 22.0 * col + (row * 1.73) % 21.0, 153.0 + 22.0 * col + (row * 1.73) % 21.0) for col in range(33)]
        for row in range(_MAX_PARTED_TABLE_GLYPHS // 33)
    }
    started = time.monotonic()
    _cut_between_values(pieces)
    assert time.monotonic() - started < 1.0


def _staggered_ruled_table_pdf(rows: int, values: int) -> bytes:
    """가로선 셋 사이에 첫 열 이름표와, 넓은 머리글 한 줄 아래 행마다 자리를 조금씩 민 한 글자 값을 둔 쪽."""
    document = pymupdf.open()
    page = document.new_page(width=2000, height=180.0 + rows * 16.0)
    for y in (100.0, 122.0, 140.0 + rows * 16.0):
        page.draw_line((50.0, y), (1950.0, y), width=0.5)
    writer = pymupdf.TextWriter(page.rect)
    font = pymupdf.Font("helv")
    writer.append((60.0, 115.0), "ID", font=font, fontsize=6)
    writer.append((150.0, 115.0), "H" * 400, font=font, fontsize=6)
    for row in range(rows):
        y = 138.0 + row * 16.0
        writer.append((60.0, y), f"r{row}", font=font, fontsize=5)
        for col in range(values):
            writer.append((150.0 + col * 22.0 + (row * 1.73) % 21.0, y), "a", font=font, fontsize=5)
    writer.write_text(page)
    return document.tobytes()


def test_req_eng_024_ruled_table_with_thousands_of_staggered_values_converts_in_seconds() -> None:
    # 검토에서 쓴 입력(한 쪽 9,600개 값)이다. 0.0.7은 개발 기계에서 2.4초에 끝났다.
    data = _staggered_ruled_table_pdf(120, 80)
    started = time.monotonic()
    tables = tables_of(convert(data).canonical)
    elapsed = time.monotonic() - started
    assert [(table.table.rows, table.table.cols) for table in tables if table.table] == [(121, 2)]
    assert elapsed < 15.0
