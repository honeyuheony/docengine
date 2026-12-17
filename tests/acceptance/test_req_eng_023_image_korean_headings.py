"""REQ-ENG-023의 그림 경로: 한국어 보도자료·서식에서 제목 모양이지만 제목이 아닌 줄과, 칠한 띠 위 밝은 글자의 잉크 측정."""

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


def draw_lines(
    picture: Image.Image, spec: list[tuple[float, float, str, int, bool]], fill: str = "black"
) -> list[OcrLine]:
    """(왼쪽, 위, 글, 글자 크기, 굵게) 줄을 그리고, OCR처럼 글 둘레를 조금 넓힌 상자를 돌려준다."""
    draw = ImageDraw.Draw(picture)
    lines = []
    for left, top, text, size, bold in spec:
        font = ImageFont.load_default(size=size)
        stroke = 1 if bold else 0
        draw.text((left, top), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=fill)
        x0, y0, x1, y1 = draw.textbbox((left, top), text, font=font, stroke_width=stroke)
        step = (x1 - x0) / len(text)
        lines.append(
            OcrLine((x0 - 4, y0 - 4, x1 + 4, y1 + 4), text, tuple(x0 + step * i for i in range(len(text))), 0.95)
        )
    return lines


def body_below(top: float) -> list[tuple[float, float, str, int, bool]]:
    return [(100, top + 34 * i, text, 24, False) for i, text in enumerate(BODY)]


def structure(spec: list[tuple[float, float, str, int, bool]]) -> list[Element]:
    picture = Image.new("RGB", (1400, 1600), "white")
    lines = draw_lines(picture, spec)
    return page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]


def headings(elements: list[Element]) -> list[str]:
    return [element.text or "" for element in elements if element.kind is Kind.HEADING]


def heading_levels(elements: list[Element]) -> list[tuple[str, int]]:
    return [(e.text or "", e.heading.level) for e in elements if e.kind is Kind.HEADING and e.heading is not None]


def test_req_eng_023_body_size_text_on_a_dark_band_is_not_an_enlarged_heading() -> None:
    # 쪽 머리 띠처럼 진한 회색 띠 위에 본문 크기의 흰 글자를 썼다. 띠를 글자로 재면 몸통이 상자 높이가 된다.
    picture = Image.new("RGB", (1400, 1600), "white")
    ImageDraw.Draw(picture).rectangle([(60, 30), (1340, 110)], fill=(90, 90, 90))
    band = draw_lines(picture, [(900, 56, "File Format 5.0", 24, False)], fill="white")
    lines = [*band, *draw_lines(picture, body_below(200))]

    assert headings(page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]) == []


def test_req_eng_023_bold_line_ending_like_a_korean_sentence_is_not_a_heading() -> None:
    assert (
        headings(structure([(100, 100, "Keep the past and add to the future 니다", 24, True), *body_below(160)])) == []
    )


def test_req_eng_023_bold_row_ending_in_a_summary_ending_is_not_a_heading() -> None:
    # 개조식 요약 두 행. 끝 행이 아니라 첫 행이 「있음」으로 끝난다.
    rows = [(100, 100, "Risk of spread still 있음", 24, True), (100, 134, "Time limits work better", 24, True)]

    assert headings(structure([*rows, *body_below(200)])) == []


def test_req_eng_023_bold_start_of_a_sentence_ending_in_a_topic_particle_is_not_a_heading() -> None:
    assert headings(structure([(100, 100, "The vice 차관은", 24, True), *body_below(160)])) == []


def test_req_eng_023_form_addressee_line_is_not_a_heading() -> None:
    assert headings(structure([*body_below(100), (100, 300, "Head of the agency 귀하", 30, True)])) == []


def test_req_eng_023_dashed_subtitle_is_not_a_heading() -> None:
    elements = structure(
        [(100, 60, "Release Title", 48, False), (100, 140, "- Subtitle of the release -", 24, True), *body_below(220)]
    )

    assert headings(elements) == ["Release Title"]


def test_req_eng_023_subtitle_under_a_title_ending_with_a_dash_is_not_a_heading() -> None:
    # OCR이 부제의 앞 줄표를 놓쳤다.
    elements = structure(
        [(100, 60, "Release Title", 48, False), (100, 140, "Subtitle of the release -", 24, True), *body_below(220)]
    )

    assert headings(elements) == ["Release Title"]


def test_req_eng_023_bold_rows_that_each_start_with_a_list_marker_are_not_a_heading() -> None:
    rows = [(140, 100 + 34 * i, f"{i + 1} Item number {i + 1} here", 24, True) for i in range(3)]

    assert headings(structure([*rows, *body_below(220)])) == []


def test_req_eng_023_parenthesized_note_is_not_a_heading() -> None:
    assert headings(structure([(100, 100, "(if required)", 24, True), *body_below(160)])) == []


@pytest.mark.parametrize("text", ["(1) 추진 배경 (안)", "(가) 신청 자격 (필수)", "(주)가나산업 연혁 (개정)"])
def test_req_eng_023_numbered_or_suffixed_heading_in_two_parentheses_stays_a_heading(text: str) -> None:
    # 괄호 번호·괄호 접미사는 괄호 둘이라 줄 전체를 감싸는 한 쌍이 아니다.
    assert headings(structure([(100, 100, text, 24, True), *body_below(160)])) == [text]


def test_req_eng_023_note_wrapped_in_nested_parentheses_is_not_a_heading() -> None:
    assert headings(structure([(100, 100, "(see (a) below)", 24, True), *body_below(160)])) == []


def test_req_eng_023_bold_line_ending_with_a_dash_away_from_a_title_stays_a_heading() -> None:
    # 줄표로 끝나는 줄을 부제로 보는 것은 큰 제목 바로 아래뿐이다. 여기서는 본문 문단 아래에 있다.
    elements = structure([*body_below(60), (100, 220, "Annual budget plan -", 24, True), *body_below(280)])

    assert headings(elements) == ["Annual budget plan -"]


def ruled_table(picture: Image.Image, top: int, rows: int) -> list[OcrLine]:
    draw = ImageDraw.Draw(picture)
    bottom = top + 40 * rows
    for x in (80, 700, 1300):
        draw.line([(x, top), (x, bottom)], fill="black", width=2)
    for y in range(top, bottom + 1, 40):
        draw.line([(80, y), (1300, y)], fill="black", width=2)
    spec = [(left, top + 8 + 40 * row, f"cell {row} {left}", 20, False) for row in range(rows) for left in (100, 720)]
    return draw_lines(picture, spec)


def test_req_eng_023_body_style_comes_from_table_cells_when_little_text_is_outside() -> None:
    # 표 밖에는 큰 제목·굵은 「1.」 줄·본문 한 줄뿐이다. 그 셋만으로 본문 굵기를 잡으면 굵은 줄이 본문이 된다.
    picture = Image.new("RGB", (1400, 1600), "white")
    outside = [
        (100, 40, "Parameter Table", 48, False),
        (100, 140, "1. Parameter Set", 24, True),
        (100, 190, "Border fill attributes", 24, False),
    ]
    lines = [*draw_lines(picture, outside), *ruled_table(picture, 260, 12)]

    assert headings(page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1])[:2] == [
        "Parameter Table",
        "1. Parameter Set",
    ]


def test_req_eng_023_deeper_outline_number_under_a_numbered_heading_is_its_subheading() -> None:
    elements = structure(
        [
            (100, 60, "Parameter Table", 48, False),
            (100, 140, "1. Parameter Set", 24, True),
            (106, 190, "1) Border fill attributes", 24, False),
            *body_below(280),
        ]
    )

    assert heading_levels(elements)[1:] == [("1. Parameter Set", 2), ("1) Border fill attributes", 3)]


def test_req_eng_023_shallower_outline_number_under_a_numbered_heading_stays_a_paragraph() -> None:
    # 「가.」 제목 아래 「1.」은 개요 체계에서 더 얕은 단계라 하위 제목이 아니다.
    elements = structure(
        [
            (100, 60, "Parameter Table", 48, False),
            (100, 140, "가. Parameter Set", 24, True),
            (106, 190, "1. Border fill attributes", 24, False),
            *body_below(280),
        ]
    )

    assert headings(elements) == ["Parameter Table", "가. Parameter Set"]


def test_req_eng_023_deeper_outline_number_left_of_the_numbered_heading_stays_a_paragraph() -> None:
    # 「1)」 줄이 「1.」 제목보다 왼쪽에서 시작한다. 하위 항목이라면 왼쪽으로 나오지 않는다.
    elements = structure(
        [
            (100, 60, "Parameter Table", 48, False),
            (140, 140, "1. Parameter Set", 24, True),
            (100, 190, "1) Border fill attributes", 24, False),
            *body_below(280),
        ]
    )

    assert headings(elements) == ["Parameter Table", "1. Parameter Set"]
