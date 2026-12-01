"""REQ-ENG-023의 그림 경로: 여러 단 쪽을 단으로 나눠 줄을 묶고, 문장 중간의 굵기·크기 바뀜과 차트 라벨을 제목·표로 읽지 않는다."""

import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw, ImageFont

from docengine.engines.image.page_model import OcrLine
from docengine.engines.image.page_structure import page_text_tables_and_headings
from docengine.model import Element, Kind

SCALE = 0.5
Piece = tuple[str, bool]

LEFT = [
    "Most small firms kept their staff during",
    "the first months of the survey although",
    "sales fell sharply in every sector and",
    "many owners cut their own pay to keep",
    "the business going until the end of it",
    "and they expected a slow recovery soon",
]
RIGHT = [
    "Online marketing remained a popular way",
    "to reach customers as nearly a quarter",
    "of firms said they had started selling",
    "through social media in the last round",
    "compared with a fifth in the round that",
    "came before it in the previous quarter",
]


#: 왼쪽 단 줄은 잉크가 x 485 안팎에서 끝난다. 단 사이 잉크 틈은 30화소(줄 높이 31의 약 1배)다.
RIGHT_COLUMN = 520


def text_line(draw: ImageDraw.ImageDraw, left: float, top: float, pieces: list[Piece], size: int = 24) -> OcrLine:
    """조각마다 굵기를 달리 그리고, 조각 전체를 OCR이 한 줄로 읽은 것처럼 글 둘레를 조금 넓힌 상자 하나를 돌려준다."""
    font = ImageFont.load_default(size=size)
    x = left
    text = ""
    places: list[float] = []
    boxes = []
    for piece, bold in pieces:
        stroke = 1 if bold else 0
        draw.text((x, top), piece, font=font, fill="black", stroke_width=stroke, stroke_fill="black")
        box = draw.textbbox((x, top), piece, font=font, stroke_width=stroke)
        step = (box[2] - x) / len(piece)
        places.extend(x + step * i for i in range(len(piece)))
        text += piece
        boxes.append(box)
        x = box[2]
    x0, y0 = min(box[0] for box in boxes), min(box[1] for box in boxes)
    x1, y1 = max(box[2] for box in boxes), max(box[3] for box in boxes)
    return OcrLine((x0 - 4, y0 - 4, x1 + 4, y1 + 4), text, tuple(places), 0.95)


def page_of(spec: list[tuple[float, float, list[Piece]]]) -> tuple[Image.Image, list[OcrLine]]:
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    return picture, [text_line(draw, left, top, pieces) for left, top, pieces in spec]


def plain(text: str) -> list[Piece]:
    return [(text, False)]


def bold(text: str) -> list[Piece]:
    return [(text, True)]


def read(picture: Image.Image, lines: list[OcrLine]) -> list[Element]:
    return page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]


def headings(elements: list[Element]) -> list[str]:
    return [element.text or "" for element in elements if element.kind is Kind.HEADING]


def texts(elements: list[Element]) -> list[str]:
    return [element.text or "" for element in elements if element.kind is Kind.PARAGRAPH]


def two_columns(top: float = 100) -> list[tuple[float, float, list[Piece]]]:
    return [(60, top + 34 * row, plain(text)) for row, text in enumerate(LEFT)] + [
        (RIGHT_COLUMN, top + 34 * row, plain(text)) for row, text in enumerate(RIGHT)
    ]


def test_req_eng_023_two_column_body_is_read_column_by_column() -> None:
    elements = read(*page_of(two_columns()))

    assert texts(elements) == [" ".join(LEFT), " ".join(RIGHT)]


def test_req_eng_023_ocr_line_running_across_the_gutter_is_cut_at_the_gutter() -> None:
    picture, lines = page_of(two_columns())
    # 셋째 행의 두 단 줄을 OCR 검출기가 한 상자로 합쳐 읽은 경우.
    left, right = lines[2], lines[len(LEFT) + 2]
    merged = OcrLine(
        (left.box[0], left.box[1], right.box[2], right.box[3]),
        f"{left.text} {right.text}",
        (*left.x, left.box[2] - 4, *right.x),
        0.95,
    )
    lines = [line for line in lines if line not in (left, right)] + [merged]

    assert texts(read(picture, lines)) == [" ".join(LEFT), " ".join(RIGHT)]


def test_req_eng_023_wide_word_gaps_lined_up_in_one_box_per_row_are_not_a_gutter() -> None:
    # 양쪽 맞춤 본문에서 넓은 단어 사이가 네 줄 내리 같은 x에 놓였다. 줄마다 OCR 상자는 하나다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    halves = list(zip(LEFT[:4], RIGHT[:4], strict=True))
    lines = []
    for row, (first, second) in enumerate(halves):
        left = text_line(draw, 60, 100 + 34 * row, plain(first))
        right = text_line(draw, RIGHT_COLUMN, 100 + 34 * row, plain(second))
        lines.append(
            OcrLine(
                (left.box[0], left.box[1], right.box[2], right.box[3]),
                f"{first} {second}",
                (*left.x, left.box[2], *right.x),
                0.95,
            )
        )

    assert texts(read(picture, lines)) == [" ".join(f"{first} {second}" for first, second in halves)]


def test_req_eng_023_short_labels_beside_long_values_stay_in_rows() -> None:
    labels = ["Item A", "Item B", "Item C", "Item D"]
    spec = [(60, 100 + 34 * row, plain(label)) for row, label in enumerate(labels)]
    spec += [(300, 100 + 34 * row, plain(value)) for row, value in enumerate(RIGHT[:4])]

    paragraphs = texts(read(*page_of(spec)))

    assert len(paragraphs) == 1
    assert paragraphs[0].startswith(f"Item A {RIGHT[0]} Item B")


def test_req_eng_023_bold_words_in_the_middle_of_a_sentence_are_not_cut_off_as_a_heading() -> None:
    rows = [
        plain("In July the survey team established a general"),
        bold("Business Size Was Measured By The Number Of"),
        plain("staff at the time of the interview following"),
        plain("the decree on small firms of that year."),
    ]
    elements = read(*page_of([(60, 100 + 34 * row, pieces) for row, pieces in enumerate(rows)]))

    assert headings(elements) == []
    assert len(texts(elements)) == 1


def test_req_eng_023_bold_heading_right_after_a_short_last_line_stays_a_heading() -> None:
    body = [plain(text) for text in LEFT[:3]] + [plain("which ended it.")]
    spec = [(60, 100 + 34 * row, pieces) for row, pieces in enumerate(body)]
    spec += [(60, 236, bold("Preview Image"))]
    spec += [(60, 270 + 34 * row, plain(text)) for row, text in enumerate(RIGHT[:3])]

    assert headings(read(*page_of(spec))) == ["Preview Image"]


def test_req_eng_023_running_header_row_with_a_page_number_does_not_swallow_the_heading() -> None:
    # 머리말 행: 왼쪽 「Prologue」, 단 오른쪽 끝의 쪽 번호. 상자 사이가 넓어 줄을 채운 문장이 아니다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = [text_line(draw, 60, 100 + 34 * (row + 2), plain(text)) for row, text in enumerate(LEFT)]
    right_edge = max(line.box[2] for line in lines)
    width = draw.textlength("xvii", font=ImageFont.load_default(size=24))
    lines.append(text_line(draw, 60, 60, plain("Prologue")))
    lines.append(text_line(draw, right_edge - width - 4, 60, plain("xvii")))
    lines.append(text_line(draw, 60, 100, bold("Functional Abstraction")))

    assert headings(read(picture, lines)) == ["Functional Abstraction"]


def test_req_eng_023_running_header_row_does_not_swallow_a_numbered_heading() -> None:
    # 「3」으로 시작해 대문자 시작 제목 모양으로는 걸리지 않는다. 머리말 행은 상자 사이가 넓어 줄을 채운 행이 아니다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = [text_line(draw, 60, 100 + 34 * (row + 2), plain(text)) for row, text in enumerate(LEFT)]
    right_edge = max(line.box[2] for line in lines)
    width = draw.textlength("xvii", font=ImageFont.load_default(size=24))
    lines.append(text_line(draw, 60, 60, plain("Prologue")))
    lines.append(text_line(draw, right_edge - width - 4, 60, plain("xvii")))
    lines.append(text_line(draw, 60, 100, bold("3 Functional Abstraction")))

    assert headings(read(picture, lines)) == ["3 Functional Abstraction"]


def test_req_eng_023_capitals_and_digits_line_ending_a_sentence_is_not_an_enlarged_heading() -> None:
    # 대문자·숫자·괄호뿐인 줄은 몸통을 대문자 높이로 측정해 본문보다 크게 나온다.
    rows = [*LEFT[:2], "sales fell sharply in nearly every sector", "(FIGURE 4.6 IN 2020)"]
    elements = read(*page_of([(60, 100 + 34 * row, plain(text)) for row, text in enumerate(rows)]))

    assert headings(elements) == []
    assert texts(elements) == [" ".join(rows)]


def test_req_eng_023_borderless_table_in_one_column_is_found_beside_a_body_column() -> None:
    spec = [(RIGHT_COLUMN, 100 + 34 * row, plain(text)) for row, text in enumerate(RIGHT + RIGHT)]
    spec += [(60, 100 + 34 * row, plain(text)) for row, text in enumerate(LEFT[:4])]
    cells = [("Region", "Count", "Share"), ("North", "12", "30%"), ("South", "9", "22%"), ("East", "20", "48%")]
    spec += [
        (left, 236 + 34 * row, plain(text))
        for row, cells_of_row in enumerate(cells)
        for left, text in zip((60, 260, 420), cells_of_row, strict=True)
    ]
    spec += [(60, 372 + 34 * row, plain(text)) for row, text in enumerate(LEFT[:4])]

    found = [element for element in read(*page_of(spec)) if element.kind is Kind.TABLE]

    assert [(table.table.rows, table.table.cols) for table in found if table.table] == [(4, 3)]


def ocr_line(left: float, top: float, text: str, height: float = 40.0, step: float = 18.0) -> OcrLine:
    return OcrLine(
        (left, top, left + step * len(text), top + height), text, tuple(left + step * i for i in range(len(text))), 0.9
    )


def tables_of(picture: Image.Image, lines: list[OcrLine]) -> list[Element]:
    return [element for element in read(picture, lines) if element.kind is Kind.TABLE]


def blank() -> Image.Image:
    return Image.new("RGB", (1400, 1600), "white")


FIGURES = [("Region", "Count", "Share"), ("North", "12", "30%"), ("South", "9", "22%"), ("East", "20", "48%")]


def figure_rows(top: float, columns: tuple[float, ...] = (100, 500, 800)) -> list[OcrLine]:
    return [
        ocr_line(columns[col], top + 60 * row, text)
        for row, cells in enumerate(FIGURES)
        for col, text in enumerate(cells)
    ]


def test_req_eng_023_sparse_numeric_chart_labels_are_not_a_table() -> None:
    # 축 눈금 열과 막대 값 라벨이 흩어진 차트: 칸 절반 미만이 차고 줄 대부분이 숫자다.
    columns = (100, 300, 500, 700, 900)
    lines = [ocr_line(columns[0], 200 + 60 * row, tick) for row, tick in enumerate(("90", "60", "30", "0"))]
    lines += [ocr_line(columns[row + 1], 200 + 60 * row, value) for row, value in enumerate(("81", "56", "21", "9"))]
    lines += [ocr_line(columns[col + 1], 440, word) for col, word in enumerate(("Events", "Info", "Talks", "Other"))]

    assert tables_of(blank(), lines) == []


def test_req_eng_023_labels_right_under_chart_bars_are_not_a_table() -> None:
    picture = blank()
    draw = ImageDraw.Draw(picture)
    for left in (120, 420, 720):
        draw.rectangle((left, 100, left + 140, 186), fill=(40, 80, 160))

    assert tables_of(picture, figure_rows(200)) == []


def test_req_eng_023_rule_line_right_above_a_borderless_table_does_not_hide_it() -> None:
    picture = blank()
    ImageDraw.Draw(picture).rectangle((90, 184, 1000, 186), fill="black")

    assert len(tables_of(picture, figure_rows(200))) == 1


def ruled_grid(draw: ImageDraw.ImageDraw, left: int, top: int, widths: list[int], heights: list[int]) -> None:
    xs = [left + sum(widths[:i]) for i in range(len(widths) + 1)]
    ys = [top + sum(heights[:i]) for i in range(len(heights) + 1)]
    for x in xs:
        draw.rectangle((x, ys[0], x + 1, ys[-1]), fill="black")
    for y in ys:
        draw.rectangle((xs[0], y, xs[-1], y + 1), fill="black")


def test_req_eng_023_grid_lines_inside_a_small_logo_are_not_a_table() -> None:
    picture = blank()
    ruled_grid(ImageDraw.Draw(picture), 1100, 100, [40, 40], [30, 30, 30])
    logo = [ocr_line(1105, 105, "NOW", height=20, step=8), ocr_line(1145, 135, "119", height=20, step=8)]
    lines = [*logo, *figure_rows(400)]

    assert [(table.table.rows, table.table.cols) for table in tables_of(picture, lines) if table.table] == [(4, 3)]


def test_req_eng_023_ruled_table_text_is_not_found_again_as_a_borderless_table() -> None:
    picture = blank()
    ruled_grid(ImageDraw.Draw(picture), 90, 190, [400, 300, 300], [60, 60, 60, 60])

    found = tables_of(picture, figure_rows(200))

    assert [(table.table.rows, table.table.cols) for table in found if table.table] == [(4, 3)]


def test_req_eng_023_narrow_gap_between_a_number_column_and_a_name_column_splits_cells() -> None:
    # 번호 열(「12」, 36화소)과 이름 열 사이 틈 18화소는 줄 높이 40의 0.45배다(표본 표에서 가장 좁은 열 틈 0.44배).
    rows = [("No", "Name", "Share"), ("12", "North", "30%"), ("13", "South", "22%"), ("14", "East", "48%")]
    lines = [
        ocr_line(left, 200 + 60 * row, text)
        for row, cells in enumerate(rows)
        for left, text in zip((100, 154, 600), cells, strict=True)
    ]

    assert [(table.table.rows, table.table.cols) for table in tables_of(blank(), lines) if table.table] == [(4, 3)]


def test_req_eng_023_three_columns_of_long_uneven_text_are_not_a_table() -> None:
    # 칸 글 평균이 45자를 넘는 세 열 묶음(들여쓴 본문 묶음). 줄 길이가 고르지 않아 본문 단 판정에는 걸리지 않는다.
    lengths = (70, 50, 52, 54)
    lines = [
        ocr_line(left, 200 + 60 * row, ("word " * 20)[:length].strip() + "x", step=6.0)
        for row, length in enumerate(lengths)
        for left in (100, 550, 1000)
    ]

    assert tables_of(blank(), lines) == []


def test_req_eng_023_small_bold_line_is_not_a_heading() -> None:
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = [text_line(draw, 60, 100, [("Note on sources", True)], size=15)]
    lines += [text_line(draw, 60, 140 + 34 * row, plain(text)) for row, text in enumerate(LEFT)]

    assert headings(read(picture, lines)) == []


def test_req_eng_023_four_line_bold_block_is_not_a_heading() -> None:
    block = ["Key Points From", "The Second Round", "Of The Small Firm", "Survey Of Owners"]
    spec = [(60, 100 + 34 * row, bold(text)) for row, text in enumerate(block)]
    spec += [(60, 260 + 34 * row, plain(text)) for row, text in enumerate(LEFT)]

    assert headings(read(*page_of(spec))) == []


def page_with_heading_below(
    body: list[str], heading: list[Piece], gap: float, size: int = 24
) -> tuple[Image.Image, list[OcrLine]]:
    """body 줄 아래 빈 높이 gap 자리에 제목 한 줄, 그 아래 RIGHT 세 줄을 그린다."""
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = [text_line(draw, 60, 100 + 34 * row, plain(text)) for row, text in enumerate(body)]
    top = 100 + 34 * (len(body) - 1) + gap
    lines.append(text_line(draw, 60, top, heading, size=size))
    lines += [text_line(draw, 60, top + 50 + 34 * row, plain(text)) for row, text in enumerate(RIGHT[:3])]
    return picture, lines


@pytest.mark.parametrize(
    ("gap", "size", "is_bold"),
    [(40, 36, False), (34, 24, True), (52, 36, False)],
    ids=["large-narrow-gap", "bold-narrow-gap", "large-usual-gap"],
)
def test_req_eng_023_title_like_heading_right_under_a_line_that_fills_the_column_stays_a_heading(
    gap: float, size: int, is_bold: bool
) -> None:
    picture, lines = page_with_heading_below(LEFT[:4], [("Survey Results", is_bold)], gap, size)

    assert headings(read(picture, lines)) == ["Survey Results"]


def test_req_eng_023_numbered_heading_under_a_full_line_that_ends_a_sentence_stays_a_heading() -> None:
    # 「2」로 시작해 대문자 시작 제목 모양으로는 걸리지 않는다. 윗행이 마침표로 끝나 문장이 이어지지 않는다.
    body = [*LEFT[:3], "the business going until the end of it."]
    picture, lines = page_with_heading_below(body, bold("2 Survey Results"), 34)

    assert headings(read(picture, lines)) == ["2 Survey Results"]


def test_req_eng_023_tall_box_in_the_row_above_does_not_make_it_fill_the_column() -> None:
    # 윗행에 회전 표 글처럼 키가 큰 상자가 섞였다. 행 높이(300)를 줄 높이로 쓰면 짧은 윗행이 줄을 채운 행으로 보인다.
    picture, lines = page_with_heading_below([*LEFT[:3], "the business going"], bold("2 Survey Results"), 34)
    short = lines[3]
    middle = (short.box[1] + short.box[3]) / 2
    lines.append(OcrLine((400, middle - 150, 440, middle + 150), "Table 1", (400, 405, 410, 415, 420, 425, 430), 0.9))

    assert headings(read(picture, lines)) == ["2 Survey Results"]


def test_req_eng_023_capitals_and_digits_first_line_above_a_lowercase_line_is_not_an_enlarged_heading() -> None:
    # 참고문헌 첫 줄처럼 대문자·숫자가 많은 윗행은 몸통이 크게 측정된다. 아래 행이 소문자로 이어진다.
    rows = ["SMITH J, LEE K, PARK M. 2023. MSME (TABLE 4)", *LEFT[1:4]]
    elements = read(*page_of([(60, 100 + 34 * row, plain(text)) for row, text in enumerate(rows)]))

    assert headings(elements) == []
    assert texts(elements) == [" ".join(rows)]


def test_req_eng_023_large_title_filling_the_column_is_not_joined_to_the_subtitle_below() -> None:
    # 줄을 채운 큰 제목 아래 작은 부제가 「-」로 시작한다(한국어 보도자료 제목·부제 모양). 문장이 이어지지 않는다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = [text_line(draw, 60, 100, plain("Small Firms Kept Their Staff"), size=36)]
    lines.append(text_line(draw, 60, 150, plain("- results of the July round -")))
    lines += [text_line(draw, 60, 200 + 34 * row, plain(text)) for row, text in enumerate(LEFT)]

    assert headings(read(picture, lines)) == ["Small Firms Kept Their Staff"]


def test_req_eng_023_two_column_borderless_table_with_long_cells_is_not_split_into_columns() -> None:
    left = [
        "Retail store revenue total",
        "Online",
        "Operating costs per store",
        "Inventory",
        "Staff employed full time",
        "Capex",
    ]
    right = ["Lower margin than the year before", "Higher", "Offset by energy savings now", "Fewer"]
    right += ["More part time contracts used", "Two"]
    spec = [(60, 100 + 34 * row, plain(text)) for row, text in enumerate(left)]
    spec += [(520, 100 + 34 * row, plain(text)) for row, text in enumerate(right)]

    found = [element for element in read(*page_of(spec)) if element.kind is Kind.TABLE]

    assert [(table.table.rows, table.table.cols) for table in found if table.table] == [(6, 2)]


def test_req_eng_023_two_rows_with_a_lined_up_word_gap_are_not_two_columns() -> None:
    # 넓은 단어 사이가 두 행에서 같은 x에 놓였고 OCR이 행마다 두 상자로 읽었다. 단으로 보려면 양쪽에 단을 채운 줄이 셋 있어야 한다.
    picture = Image.new("RGB", (1400, 1600), "white")
    draw = ImageDraw.Draw(picture)
    lines = [text_line(draw, 60, 100, plain(LEFT[0] + " " + RIGHT[0]))]
    halves = list(zip(LEFT[1:3], RIGHT[1:3], strict=True))
    for row, (first, second) in enumerate(halves):
        lines.append(text_line(draw, 60, 134 + 34 * row, plain(first)))
        lines.append(text_line(draw, RIGHT_COLUMN, 134 + 34 * row, plain(second)))
    lines.append(text_line(draw, 60, 202, plain(LEFT[3] + " " + RIGHT[3])))

    rows = [LEFT[0] + " " + RIGHT[0], *(f"{first} {second}" for first, second in halves), LEFT[3] + " " + RIGHT[3]]
    assert texts(read(picture, lines)) == [" ".join(rows)]
