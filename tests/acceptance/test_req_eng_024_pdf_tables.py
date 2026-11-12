"""REQ-ENG-024의 규칙 부분과 REQ-MOD-008: 쪽에 그린 선에서 표를 복원한다. 표 구조 모델과 선 없는 표는 다루지 않는다."""

import itertools

import pytest

pytest.importorskip("pypdfium2")
pymupdf = pytest.importorskip("pymupdf")

from docengine import api
from docengine.engines.pdf import convert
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
