"""REQ-ENG-023의 그림 경로: OCR 줄의 잉크로 제목을 고르고, 선 없는 표를 열 사이 빈 띠로 찾는다."""

import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw, ImageFont

from docengine.engines.image.page_model import OcrLine, PageScale
from docengine.engines.image.page_structure import page_text_tables_and_headings
from docengine.engines.image.page_tables import find_rules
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


def test_req_eng_023_ruled_table_without_row_rules_keeps_every_row() -> None:
    # 세로선과 위·머리 아래·아래 가로선만 그은 표. 본문 행 사이는 가로선 없이 빈칸으로만 나뉜다(줄 높이 40, 행 간격 60).
    rows = [("Region", "Count", "Share"), *[(f"Area {i}", f"{10 + i}", f"{20 + i}%") for i in range(5)]]
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    for x in (80, 450, 760, 1100):
        draw.line([(x, 180), (x, 560)], fill="black", width=2)
    for y in (180, 250, 560):
        draw.line([(80, y), (1100, y)], fill="black", width=2)
    lines = [
        ocr_line(COLUMNS[col], 195 + 60 * row, text) for row, cells in enumerate(rows) for col, text in enumerate(cells)
    ]

    elements = page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]
    (table,) = [element for element in elements if element.kind is Kind.TABLE]

    assert table.table is not None and (table.table.rows, table.table.cols) == (6, 3)
    assert cells(table)[(3, 0)] == "Area 2"
    assert cells(table)[(5, 2)] == "24%"


def test_req_eng_023_ruled_row_wrapped_in_every_cell_stays_one_row() -> None:
    # 행마다 가로선을 그은 표에서 둘째 행의 세 칸이 모두 세 줄로 줄바꿈됐다(칸 안 줄 간격 32는 줄 높이 40의 0.8배).
    # 마지막 행은 앞 두 열을 합친 칸이라 그은 선 격자로 읽어야 병합이 남는다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    for x, bottom in ((80, 480), (450, 400), (760, 480), (1100, 480)):
        draw.line([(x, 180), (x, bottom)], fill="black", width=2)
    for y in (180, 250, 400, 480):
        draw.line([(80, y), (1100, y)], fill="black", width=2)
    lines = [ocr_line(COLUMNS[col], 195, text) for col, text in enumerate(("Region", "Count", "Share"))]
    lines += [ocr_line(COLUMNS[col], 262 + 32 * i, f"wrap {col}{i}") for col in range(3) for i in range(3)]
    lines += [ocr_line(100, 420, "Total"), ocr_line(800, 420, "100%")]

    elements = page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]
    (table,) = [element for element in elements if element.kind is Kind.TABLE]

    assert table.table is not None and (table.table.rows, table.table.cols) == (3, 3)
    assert cells(table)[(1, 1)] == "wrap 10 wrap 11 wrap 12"
    total = next(cell.cell for cell in table.children if cell.cell is not None and cell.cell.row == 2)
    assert (total.col, total.col_span) == (0, 2)


def table_shapes(elements: list[Element]) -> list[tuple[int, int]]:
    return [(e.table.rows, e.table.cols) for e in elements if e.kind is Kind.TABLE and e.table is not None]


def gray_ruled_page(ys: tuple[int, ...], xs: tuple[int, ...] = (80, 600, 1100), shade: int = 160) -> Image.Image:
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    for x in xs:
        draw.line([(x, ys[0]), (x, ys[-1])], fill=(shade, shade, shade), width=1)
    for y in ys:
        draw.line([(xs[0], y), (xs[-1], y)], fill=(shade, shade, shade), width=1)
    return picture


def test_req_eng_023_table_drawn_with_one_pixel_gray_rules_is_found() -> None:
    # 서식처럼 밝기 160의 1화소 선으로 그은 2×2 표. 어둡기 문턱(140)에는 걸리지 않는다.
    picture = gray_ruled_page((200, 280, 360))
    lines = [
        ocr_line(left, top, text)
        for top, row in ((220, ("Name", "Kim")), (300, ("Phone", "0442")))
        for left, text in zip((100, 620), row, strict=True)
    ]

    elements = page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]

    assert table_shapes(elements) == [(2, 2)]
    assert cells(next(element for element in elements if element.kind is Kind.TABLE))[(1, 1)] == "0442"


def test_req_eng_023_gray_rules_crossing_short_cells_stay_whole() -> None:
    # 행 높이 30화소(15pt)가 선 최소 길이(20pt)보다 짧다. 교차점에서 세로선이 끊기면 세로선을 하나도 찾지 못한다.
    picture = gray_ruled_page((200, 230, 260))
    lines = [
        ocr_line(left, top, text, height=24.0)
        for top, row in ((203, ("Kind", "Type")), (233, ("Date", "WORD")))
        for left, text in zip((100, 620), row, strict=True)
    ]

    assert table_shapes(page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]) == [(2, 2)]


def test_req_eng_023_gray_strokes_two_pixels_apart_are_not_a_rule() -> None:
    # 회색으로 그린 글자 가로획이 2화소 틈으로 늘어선 줄(보도자료 「보도일시」의 획). 이어 붙이면 선 최소 길이를 넘는다.
    picture = Image.new("RGB", (400, 200), "white")
    draw = ImageDraw.Draw(picture)
    for x in range(40, 260, 20):
        draw.line([(x, 100), (x + 17, 100)], fill=(170, 170, 170), width=1)

    horizontal, _ = find_rules(picture, PageScale(SCALE, SCALE), faint=True)

    assert horizontal == []


def test_req_eng_023_gray_filled_row_does_not_swallow_its_rules() -> None:
    # 검은 선 2×2 표의 머리 행을 밝기 150으로 칠했다. 칠한 면을 선 화소로 보면 위아래 선과 한 덩어리가 되어 두꺼운 면으로 빠진다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    draw.rectangle([(80, 200), (1100, 280)], fill=(150, 150, 150))
    for x in (80, 600, 1100):
        draw.line([(x, 200), (x, 360)], fill="black", width=2)
    for y in (200, 280, 360):
        draw.line([(80, y), (1100, y)], fill="black", width=2)
    rows = (("Name", "Kim"), ("Phone", "0442"))
    lines = [
        ocr_line(left, 220 + 80 * row, text)
        for row, cells in enumerate(rows)
        for left, text in zip((100, 620), cells, strict=True)
    ]

    assert table_shapes(page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]) == [(2, 2)]


def outline_page(rows: list[tuple[float, str]]) -> list[Element]:
    lines = [ocr_line(left, 100 + 45 * order, text) for order, (left, text) in enumerate(rows)]
    return page_text_tables_and_headings(1, BLANK, SCALE, SCALE, lines)[1]


def heading_levels(elements: list[Element]) -> list[tuple[str, int]]:
    return [(e.text or "", e.heading.level) for e in elements if e.kind is Kind.HEADING and e.heading is not None]


def test_req_eng_023_nested_outline_numbers_indented_by_depth_become_headings() -> None:
    # 한글 개요 문단처럼 본문과 같은 모양이고, 번호 체계(1. → 가. → 1) → 가))가 깊을수록 더 들여썼다.
    elements = outline_page(
        [
            (100, "1. Overview"),
            (130, "가. 설치 환경"),
            (160, "1) 운영체제"),
            (190, "가) 필요한 환경은 다음과 같다."),
            (160, "2) 하드웨어"),
        ]
    )

    assert heading_levels(elements) == [
        ("1. Overview", 1),
        ("가. 설치 환경", 2),
        ("1) 운영체제", 3),
        ("가) 필요한 환경은 다음과 같다.", 4),
        ("2) 하드웨어", 3),
    ]


def test_req_eng_023_numbered_rows_without_deeper_indent_are_not_headings() -> None:
    elements = outline_page([(100, "1. Overview"), (100, "가. 설치 환경"), (100, "1) 운영체제"), (100, "2) 하드웨어")])

    assert heading_levels(elements) == []


def test_req_eng_023_one_level_numbered_list_is_not_headings() -> None:
    elements = outline_page(
        [(100, "Requirements are below."), (130, "1) 운영체제"), (130, "2) 하드웨어"), (130, "3) 소프트웨어")]
    )

    assert heading_levels(elements) == []


def test_req_eng_023_outline_levels_continue_from_a_numbered_bold_heading() -> None:
    # 큰 제목(1등급) 아래 굵은 「1.」 제목(2등급)이 있으면 그 아래 번호 단계는 3등급부터 이어진다.
    elements = structure(
        [
            (100, 40, "Annual Report", 40, True),
            (100, 120, "1. Overview", 24, True),
            (130, 154, "1) Scope of the work", 24, False),
            (160, 188, "(1) Rows that follow", 24, False),
            (130, 222, "2) Next part of it", 24, False),
            *body_below(290),
        ]
    )

    assert heading_levels(elements) == [
        ("Annual Report", 1),
        ("1. Overview", 2),
        ("1) Scope of the work", 3),
        ("(1) Rows that follow", 4),
        ("2) Next part of it", 3),
    ]
