"""REQ-ENG-027의 표 부분: 쪽 끝 표와 다음 쪽 첫 표를 하나로 잇고 칸의 위치 근거는 쪽마다 둔다."""

import pymupdf

from docengine.engines.pdf import convert
from docengine.link import locate_cell
from docengine.model import Canonical, Element, Kind, invariant_problems

XS = (50.0, 200.0, 350.0, 500.0)


def draw_table(
    page: pymupdf.Page, top: float, rows: list[list[str]], xs: tuple[float, ...] = XS, row_height: float = 30.0
) -> None:
    bottom = top + row_height * len(rows)
    for x in xs:
        page.draw_line((x, top), (x, bottom))
    for index in range(len(rows) + 1):
        page.draw_line((xs[0], top + index * row_height), (xs[-1], top + index * row_height))
    for row_index, row in enumerate(rows):
        for col, text in enumerate(row):
            page.insert_text((xs[col] + 5, top + row_index * row_height + 20), text, fontsize=10)


def rows_of(label: str, count: int, cols: int = 3) -> list[list[str]]:
    return [[f"{label}{row}c{col}" for col in range(cols)] for row in range(count)]


def split_pdf(
    first: list[list[str]],
    second: list[list[str]],
    first_top: float = 560.0,
    second_top: float = 60.0,
    second_xs: tuple[float, ...] = XS,
) -> bytes:
    document = pymupdf.open()
    draw_table(document.new_page(width=600, height=800), first_top, first)
    draw_table(document.new_page(width=600, height=800), second_top, second, second_xs)
    return document.tobytes()


def tables_of(canonical: Canonical) -> list[Element]:
    return [element for element in canonical.document.body if element.kind is Kind.TABLE]


def cell_text(table: Element, row: int, col: int) -> str:
    for cell in table.children:
        assert cell.cell is not None
        if (cell.cell.row, cell.cell.col) == (row, col):
            return " ".join(child.text or "" for child in cell.children)
    raise AssertionError(f"칸 없음: {row},{col}")


def test_req_eng_027_table_cut_at_page_end_becomes_one_table() -> None:
    canonical = convert(split_pdf(rows_of("a", 6), rows_of("b", 4))).canonical

    tables = tables_of(canonical)
    assert len(tables) == 1
    table = tables[0]
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (10, 3)
    assert [anchor.page for anchor in table.anchors] == [1, 2]
    assert cell_text(table, 5, 2) == "a5c2"
    assert cell_text(table, 6, 0) == "b0c0"
    assert invariant_problems(canonical) == []


def test_req_eng_027_cell_anchor_stays_on_its_own_page() -> None:
    canonical = convert(split_pdf(rows_of("a", 6), rows_of("b", 4))).canonical
    table = tables_of(canonical)[0]
    assert {page for page, _ in locate_cell(canonical, table.id, 0, 0)} == {1}
    assert {page for page, _ in locate_cell(canonical, table.id, 9, 2)} == {2}


def test_req_eng_027_repeated_header_row_is_not_counted_twice_and_keeps_its_text() -> None:
    header = [["Name", "Score", "Rank"]]
    canonical = convert(split_pdf(header + rows_of("a", 5), header + rows_of("b", 3))).canonical

    table = tables_of(canonical)[0]
    assert table.table is not None
    assert table.table.rows == 9
    assert cell_text(table, 0, 0) == "Name"
    assert cell_text(table, 6, 0) == "b0c0"
    repeated = [element for element in canonical.document.body if element.hidden]
    assert [element.text for element in repeated] == ["Name", "Score", "Rank"]
    assert canonical.document.furniture == ()
    assert invariant_problems(canonical) == []


def test_req_eng_027_three_page_table_keeps_one_element() -> None:
    document = pymupdf.open()
    draw_table(document.new_page(width=600, height=800), 560, rows_of("a", 6))
    draw_table(document.new_page(width=600, height=800), 60, rows_of("b", 23))
    draw_table(document.new_page(width=600, height=800), 60, rows_of("c", 2))
    canonical = convert(document.tobytes()).canonical

    tables = tables_of(canonical)
    assert len(tables) == 1
    assert tables[0].table is not None
    assert tables[0].table.rows == 31
    assert [anchor.page for anchor in tables[0].anchors] == [1, 2, 3]


def test_req_eng_027_different_columns_stay_two_tables() -> None:
    other = (50.0, 120.0, 350.0, 500.0)
    assert len(tables_of(convert(split_pdf(rows_of("a", 6), rows_of("b", 4), second_xs=other)).canonical)) == 2


def test_req_eng_027_table_ending_mid_page_stays_separate() -> None:
    assert len(tables_of(convert(split_pdf(rows_of("a", 4), rows_of("b", 4), first_top=100.0)).canonical)) == 2


def test_req_eng_027_table_starting_low_on_the_next_page_stays_separate() -> None:
    assert len(tables_of(convert(split_pdf(rows_of("a", 6), rows_of("b", 4), second_top=400.0)).canonical)) == 2


def test_req_eng_027_paragraph_between_tables_keeps_them_separate() -> None:
    document = pymupdf.open()
    draw_table(document.new_page(width=600, height=800), 560, rows_of("a", 6))
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 50), "A paragraph comes before the next table here.")
    draw_table(page, 70, rows_of("b", 4))
    assert len(tables_of(convert(document.tobytes()).canonical)) == 2


def test_req_eng_027_one_column_boxes_are_not_joined() -> None:
    xs = (50.0, 500.0)
    document = pymupdf.open()
    draw_table(document.new_page(width=600, height=800), 560, rows_of("a", 6, cols=1), xs)
    draw_table(document.new_page(width=600, height=800), 60, rows_of("b", 4, cols=1), xs)
    assert all(len(table.anchors) == 1 for table in tables_of(convert(document.tobytes()).canonical))


def test_req_eng_027_header_with_a_row_spanning_cell_is_kept_and_the_grid_stays_whole() -> None:
    first = pymupdf.open()
    for page_number, top in enumerate((560.0, 60.0)):
        page = first.new_page(width=600, height=800)
        bottom = top + 150
        for x in XS:
            page.draw_line((x, top), (x, bottom))
        for row in range(6):
            y = top + row * 30
            # 첫 열은 첫 두 행을 하나로 묶는다.
            page.draw_line((XS[1] if row == 1 else XS[0], y), (XS[-1], y))
        for col, text in enumerate(("Name", "Score", "Rank")):
            page.insert_text((XS[col] + 5, top + 20), text, fontsize=10)
        for row in range(2, 5):
            for col in range(3):
                page.insert_text((XS[col] + 5, top + row * 30 + 20), f"p{page_number}r{row}c{col}", fontsize=10)
    canonical = convert(first.tobytes()).canonical

    tables = tables_of(canonical)
    assert len(tables) == 1
    assert tables[0].table is not None
    assert tables[0].table.rows == 10
    assert invariant_problems(canonical) == []


def test_req_eng_027_three_page_table_with_repeated_header_keeps_one_element() -> None:
    header = [["Name", "Score", "Rank"]]
    document = pymupdf.open()
    draw_table(document.new_page(width=600, height=800), 560, header + rows_of("a", 5))
    draw_table(document.new_page(width=600, height=800), 60, header + rows_of("b", 22))
    draw_table(document.new_page(width=600, height=800), 60, header + rows_of("c", 2))
    canonical = convert(document.tobytes()).canonical

    tables = tables_of(canonical)
    assert len(tables) == 1
    table = tables[0]
    assert table.table is not None
    assert table.table.rows == 30
    assert [anchor.page for anchor in table.anchors] == [1, 2, 3]
    assert cell_text(table, 28, 0) == "c0c0"
    repeated = [element.text for element in canonical.document.body if element.hidden]
    assert repeated == ["Name", "Score", "Rank"] * 2
    assert invariant_problems(canonical) == []


def draw_form(page: pymupdf.Page, top: float, request_id: str, rows: int = 6) -> None:
    """첫 행이 이름표 「Request id」와 두 열에 걸친 값 한 칸이고, 아래 행은 세 칸인 양식 표."""
    bottom = top + 30.0 * rows
    for index in range(rows + 1):
        page.draw_line((XS[0], top + index * 30.0), (XS[-1], top + index * 30.0))
    for x in XS:
        page.draw_line((x, top + 30.0 if x == XS[2] else top), (x, bottom))
    page.insert_text((XS[0] + 5, top + 20), "Request id", fontsize=10)
    page.insert_text((XS[1] + 5, top + 20), request_id, fontsize=10)
    for row in range(1, rows):
        for col in range(3):
            page.insert_text((XS[col] + 5, top + row * 30.0 + 20), f"{request_id}r{row}c{col}", fontsize=10)


def test_req_eng_027_same_form_filled_in_again_on_the_next_page_stays_a_separate_table() -> None:
    # 두 표의 첫 행이 모두 「Request id | 값」이고 값이 다르다. 머리글을 되풀이한 이어진 표가 아니라 같은 양식의 다른 표다.
    document = pymupdf.open()
    draw_form(document.new_page(width=600, height=800), 560.0, "R-001")
    draw_form(document.new_page(width=600, height=800), 60.0, "R-002")
    canonical = convert(document.tobytes()).canonical

    tables = tables_of(canonical)
    assert [table.table.rows for table in tables if table.table] == [6, 6]
    assert cell_text(tables[1], 0, 1) == "R-002"


def test_req_eng_027_table_whose_row_label_repeats_on_the_next_page_is_still_joined() -> None:
    # 다음 쪽 첫 행의 첫 칸이 표 첫 행의 첫 칸과 같아도, 여러 칸짜리 행이면 행 머리가 되풀이된 이어진 표다.
    first = [["North", "a", "b"], *rows_of("a", 5)]
    second = [["North", "c", "d"], *rows_of("b", 3)]
    tables = tables_of(convert(split_pdf(first, second)).canonical)
    assert [table.table.rows for table in tables if table.table] == [10]


def test_req_eng_027_two_column_table_with_its_header_row_repeated_is_still_joined() -> None:
    xs = (50.0, 200.0, 500.0)
    document = pymupdf.open()
    draw_table(document.new_page(width=600, height=800), 560.0, [["Key", "Value"], *rows_of("a", 5, cols=2)], xs)
    draw_table(document.new_page(width=600, height=800), 60.0, [["Key", "Value"], *rows_of("b", 3, cols=2)], xs)
    tables = tables_of(convert(document.tobytes()).canonical)
    assert [table.table.rows for table in tables if table.table] == [9]
