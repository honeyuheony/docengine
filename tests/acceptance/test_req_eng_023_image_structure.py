"""REQ-ENG-023의 그림 경로: OCR 줄의 잉크로 제목을 고르고, 선 없는 표를 열 사이 빈 띠로 찾는다."""

import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw, ImageFont

from docengine.engines.image.page_model import OcrLine
from docengine.engines.image.page_structure import page_text_tables_and_headings
from docengine.model import Element, Kind

SCALE = 0.5
BODY = [
    "The quick brown fox jumps over the lazy dog and runs",
    "away into the forest where nobody can find it again",
    "while the farmer keeps looking for it all day long",
    "until the sun goes down behind the distant hills",
]


def drawn_page(spec: list[tuple[float, float, str, int, bool]]) -> tuple[Image.Image, list[OcrLine]]:
    """(왼쪽, 위, 글, 글자 크기, 굵게) 줄을 그리고, OCR처럼 글 둘레를 조금 넓힌 상자를 돌려준다."""
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = []
    for left, top, text, size, bold in spec:
        font = ImageFont.load_default(size=size)
        # 1화소 획: 몸통은 본문의 1.15배(큰 제목 문턱 1.25 아래), 획 두께는 1.95배가 된다.
        stroke = 1 if bold else 0
        draw.text((left, top), text, font=font, fill="black", stroke_width=stroke, stroke_fill="black")
        x0, y0, x1, y1 = draw.textbbox((left, top), text, font=font, stroke_width=stroke)
        step = (x1 - x0) / len(text)
        lines.append(
            OcrLine((x0 - 4, y0 - 4, x1 + 4, y1 + 4), text, tuple(x0 + step * i for i in range(len(text))), 0.95)
        )
    return picture, lines


def body_below(top: float) -> list[tuple[float, float, str, int, bool]]:
    return [(100, top + 34 * i, text, 24, False) for i, text in enumerate(BODY)]


def structure(spec: list[tuple[float, float, str, int, bool]]) -> list[Element]:
    picture, lines = drawn_page(spec)
    return page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]


def headings(elements: list[Element]) -> list[str]:
    return [element.text or "" for element in elements if element.kind is Kind.HEADING]


def test_req_eng_023_bold_line_right_above_body_becomes_its_own_heading() -> None:
    elements = structure([(100, 100, "Introduction", 24, True), *body_below(134)])

    assert headings(elements) == ["Introduction"]
    assert elements[1].text == " ".join(BODY)


def test_req_eng_023_enlarged_heading_ranks_above_a_bold_heading() -> None:
    elements = structure(
        [
            (100, 80, "Overview of Results", 44, False),
            *body_below(160),
            (100, 320, "Background", 24, True),
            *body_below(354),
        ]
    )

    levels = [(element.text, element.heading.level) for element in elements if element.heading is not None]
    assert levels == [("Overview of Results", 1), ("Background", 2)]


def test_req_eng_023_section_number_box_beside_the_title_keeps_the_heading() -> None:
    elements = structure([(100, 100, "7", 24, True), (180, 100, "Variants of Models", 24, True), *body_below(160)])

    assert headings(elements) == ["7 Variants of Models"]


def test_req_eng_023_deep_section_number_does_not_hide_a_short_title() -> None:
    elements = structure([(100, 100, "4.4.2.4. Date", 24, True), *body_below(160)])

    assert headings(elements) == ["4.4.2.4. Date"]


def test_req_eng_023_bold_row_of_separate_cells_is_not_a_heading() -> None:
    row = [(100, 100, "Name", 24, True), (400, 100, "Type", 24, True), (700, 100, "Value", 24, True)]

    assert headings(structure([*row, *body_below(160)])) == []


def test_req_eng_023_enlarged_formula_line_is_not_a_heading() -> None:
    assert headings(structure([*body_below(100), (100, 300, "S = k log W (2)", 40, False)])) == []


def test_req_eng_023_bold_sentence_ending_with_a_period_is_not_a_heading() -> None:
    assert headings(structure([(100, 100, "Read the manual first.", 24, True), *body_below(160)])) == []


def ocr_line(left: float, top: float, text: str, height: float = 40.0) -> OcrLine:
    step = 18.0
    return OcrLine(
        (left, top, left + step * len(text), top + height), text, tuple(left + step * i for i in range(len(text))), 0.9
    )


BLANK = Image.new("RGB", (1400, 1600), "white")
COLUMNS = (100, 500, 800)


def table_rows(top: float, rows: list[tuple[str, ...]], pitch: float = 60.0) -> list[OcrLine]:
    return [
        ocr_line(COLUMNS[col], top + pitch * row, text)
        for row, cells in enumerate(rows)
        for col, text in enumerate(cells)
    ]


FIGURES = [("Region", "Count", "Share"), ("North", "12", "30%"), ("South", "9", "22%"), ("East", "20", "48%")]


def tables(lines: list[OcrLine]) -> list[Element]:
    elements = page_text_tables_and_headings(1, BLANK, SCALE, SCALE, lines)[1]
    return [element for element in elements if element.kind is Kind.TABLE]


def cells(table: Element) -> dict[tuple[int, int], str]:
    found = {}
    for cell in table.children:
        assert cell.cell is not None
        found[(cell.cell.row, cell.cell.col)] = " ".join(child.text or "" for child in cell.children)
    return found


def test_req_eng_023_borderless_columns_become_a_table() -> None:
    (table,) = tables(table_rows(200, FIGURES))

    assert table.table is not None and (table.table.rows, table.table.cols) == (4, 3)
    assert cells(table)[(0, 0)] == "Region"
    assert cells(table)[(3, 2)] == "48%"


def test_req_eng_023_wrapped_line_inside_a_cell_stays_in_its_row() -> None:
    # 둘째 행 첫 칸이 두 줄이다. 칸 안 줄 간격(32)은 줄 높이(40)의 0.8배이고, 옆 칸 값은 두 줄 가운데에 있다.
    lines = [ocr_line(left, 200, text) for left, text in zip(COLUMNS, FIGURES[0], strict=True)]
    lines += [
        ocr_line(100, 260, "North"),
        ocr_line(100, 292, "Coast"),
        ocr_line(500, 276, "12"),
        ocr_line(800, 276, "30%"),
    ]
    lines += [ocr_line(left, 352, text) for left, text in zip(COLUMNS, FIGURES[2], strict=True)]
    lines += [ocr_line(left, 412, text) for left, text in zip(COLUMNS, FIGURES[3], strict=True)]

    (table,) = tables(lines)

    assert table.table is not None and table.table.rows == 4
    assert cells(table)[(1, 0)] == "North Coast"


def test_req_eng_023_pieces_of_one_line_do_not_pull_the_next_row_into_the_cell() -> None:
    lines = table_rows(200, [("Region", "Count", "Share"), ("North", "12", "30%")], pitch=60.0)
    # 셋째 행 셋째 칸은 두 조각으로 읽혔고 한 조각의 상자가 8화소 아래로 처졌다. 넷째 행은 두 조각 평균 가운데에서 38(0.95배) 아래다.
    lines += [ocr_line(100, 320, "South"), ocr_line(500, 320, "9"), ocr_line(800, 320, "of"), ocr_line(860, 328, "all")]
    lines += [ocr_line(100, 362, "East"), ocr_line(500, 362, "20"), ocr_line(800, 362, "48%")]

    (table,) = tables(lines)

    assert table.table is not None and table.table.rows == 4
    assert cells(table)[(2, 2)] == "of all"
    assert cells(table)[(3, 2)] == "48%"


def test_req_eng_023_table_rows_are_split_by_the_text_height_inside_the_table() -> None:
    title = [ocr_line(100, 40 + 70 * i, f"Large title line {i}", height=64.0) for i in range(12)]
    # 표 글 높이는 40, 행 간격은 41이다. 쪽 전체 줄 높이 중앙값(64)으로 보면 칸 안 줄로 잘못 묶인다.
    figures = table_rows(1000, FIGURES, pitch=41.0)

    (table,) = tables([*title, *figures])

    assert table.table is not None and table.table.rows == 4


def test_req_eng_023_numbers_only_chart_labels_are_not_a_table() -> None:
    axis = [("800", "90", "2014"), ("600", "60", "2015"), ("400", "30", "2016"), ("200", "0", "2017")]

    assert tables(table_rows(200, axis)) == []


def test_req_eng_023_two_columns_of_numbered_notes_are_not_a_table() -> None:
    # 각주 번호 열과 꽉 찬 본문 열이 두 단으로 놓인 쪽(4열). 칸 글 평균은 짧지만 본문 열이 양쪽 맞춤이다.
    text = "justified note text that fills the line"
    lines = [ocr_line(left, 200 + 45 * row, f"{row + 20}") for row in range(6) for left in (100, 900)]
    lines += [ocr_line(left, 200 + 45 * row, text) for row in range(6) for left in (150, 950)]

    assert tables(lines) == []


def test_req_eng_023_contents_list_with_page_numbers_is_not_a_table() -> None:
    entries = [("Introduction", "1"), ("Methods", "7"), ("Results", "15"), ("Discussion", "29")]
    lines = [
        ocr_line(100 if col == 0 else 900, 200 + 60 * row, text)
        for row, cells in enumerate(entries)
        for col, text in enumerate(cells)
    ]

    assert tables(lines) == []


def test_req_eng_023_caption_between_two_tables_keeps_them_apart() -> None:
    # 표 사이 설명 줄은 앞 행과 칸 안 줄 간격이 아니라 표 구간을 잇지 않는다.
    caption = ocr_line(100, 450, "Table 2. Shares")
    lines = [*table_rows(200, FIGURES), caption, *table_rows(510, FIGURES)]

    elements = page_text_tables_and_headings(1, BLANK, SCALE, SCALE, lines)[1]

    assert [element.kind for element in elements] == [Kind.TABLE, Kind.PARAGRAPH, Kind.TABLE]
    assert elements[1].text == "Table 2. Shares"
