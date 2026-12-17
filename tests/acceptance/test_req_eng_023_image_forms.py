"""REQ-ENG-023의 그림 경로: 한국어 서식·보도자료의 점선 칸 경계, 옆선 없는 띠, 빈 서식 표, 겹줄로 나눈 구역을 표로 읽는다."""

import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw

from docengine.engines.image import page_tables
from docengine.engines.image.page_model import OcrLine, PageScale
from docengine.engines.image.page_structure import page_text_tables_and_headings
from docengine.engines.image.page_tables import find_rules, page_text_and_tables
from docengine.model import Element, Kind

SCALE = 0.5


def ocr_line(left: float, top: float, text: str, height: float = 40.0) -> OcrLine:
    step = 18.0
    return OcrLine(
        (left, top, left + step * len(text), top + height), text, tuple(left + step * i for i in range(len(text))), 0.9
    )


def blank_page() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    picture = Image.new("RGB", (1400, 1600), "white")
    return picture, ImageDraw.Draw(picture)


def table_shapes(picture: Image.Image, lines: list[OcrLine]) -> list[tuple[int, int]]:
    elements = page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]
    return [(e.table.rows, e.table.cols) for e in elements if e.kind is Kind.TABLE and e.table is not None]


def cell_texts(picture: Image.Image, lines: list[OcrLine]) -> dict[tuple[int, int], str]:
    elements = page_text_tables_and_headings(1, picture, SCALE, SCALE, lines)[1]
    table: Element = next(e for e in elements if e.kind is Kind.TABLE)
    found = {}
    for cell in table.children:
        assert cell.cell is not None
        found[(cell.cell.row, cell.cell.col)] = " ".join(child.text or "" for child in cell.children)
    return found


def dotted_vertical(draw: ImageDraw.ImageDraw, x: int, top: int, bottom: int, dot: int = 2, gap: int = 2) -> None:
    for y in range(top, bottom, dot + gap):
        draw.line([(x, y), (x, min(bottom, y + dot - 1))], fill=(120, 120, 120), width=1)


def two_by_two_lines(top: int = 220, pitch: int = 80) -> list[OcrLine]:
    rows = (("Name", "Kim"), ("Phone", "0442"))
    return [
        ocr_line(left, top + pitch * row, text)
        for row, cells in enumerate(rows)
        for left, text in zip((100, 620), cells, strict=True)
    ]


def test_req_eng_023_dotted_cell_border_splits_the_columns() -> None:
    # 보도자료 머리 표처럼 바깥은 실선이고 칸 사이 세로 경계만 점선(점 2화소, 틈 2화소)이다.
    picture, draw = blank_page()
    draw.rectangle([(80, 200), (1100, 360)], outline="black", width=2)
    draw.line([(80, 280), (1100, 280)], fill="black", width=2)
    dotted_vertical(draw, 600, 200, 360)

    assert table_shapes(picture, two_by_two_lines()) == [(2, 2)]


def test_req_eng_023_uneven_gray_strokes_are_not_a_dotted_rule() -> None:
    # 길이가 들쭉날쭉한 회색 획이 2화소 틈으로 늘어선 줄(회색 글자 가로획). 틈을 메워도 고른 점선이 아니다.
    picture = Image.new("RGB", (400, 200), "white")
    draw = ImageDraw.Draw(picture)
    x = 20
    for length in (1, 7, 2, 9, 1, 6, 3, 8, 1, 7, 2, 9, 1, 6, 3, 8, 1, 7, 2, 9):
        draw.line([(x, 100), (x + length - 1, 100)], fill=(170, 170, 170), width=1)
        x += length + 2

    horizontal, _ = find_rules(picture, PageScale(SCALE, SCALE), faint=True)

    assert horizontal == []


def open_sided_page(left: int = 80, right: int = 1100) -> Image.Image:
    # 서식처럼 위아래·가운데 가로선과 안쪽 세로선만 긋고 바깥 옆선은 없다.
    picture, draw = blank_page()
    for y in (200, 280, 360):
        draw.line([(left, y), (right, y)], fill="black", width=2)
    middle = (left + right) // 2
    draw.line([(middle, 200), (middle, 360)], fill="black", width=2)
    return picture


def test_req_eng_023_form_rows_without_outer_side_rules_become_a_table() -> None:
    picture = open_sided_page()

    assert table_shapes(picture, two_by_two_lines()) == [(2, 2)]
    assert cell_texts(picture, two_by_two_lines())[(1, 1)] == "0442"


def test_req_eng_023_rule_pieces_a_pixel_apart_in_height_join_from_left_to_right() -> None:
    # 200dpi(1화소 0.36pt)에서 세로선 자리에 끊긴 가로선의 오른쪽 조각이 1화소 위에 놓였다.
    left, right = (36.0, 100.44, 180.0, 100.8), (180.72, 100.08, 360.0, 100.44)

    assert page_tables._collinear_joined([left, right]) == [(36.0, 100.08, 360.0, 100.8)]


def test_req_eng_023_open_sided_form_with_its_bottom_rule_broken_at_the_inner_rule_is_a_table() -> None:
    # 아래 가로선이 안쪽 세로선 자리에서 3화소 끊겼고 오른쪽 조각이 1화소 위에 놓였다.
    picture, draw = blank_page()
    for y in (200, 280):
        draw.line([(80, y), (1100, y)], fill="black", width=1)
    draw.line([(80, 361), (587, 361)], fill="black", width=1)
    draw.line([(591, 360), (1100, 360)], fill="black", width=1)
    draw.line([(590, 200), (590, 361)], fill="black", width=1)

    assert table_shapes(picture, two_by_two_lines()) == [(2, 2)]


def test_req_eng_023_narrow_open_band_gets_no_side_rules() -> None:
    # 폭이 쪽의 1/3보다 좁은 띠(그림 속 button 모양)는 옆선 없는 서식으로 보지 않는다.
    picture = open_sided_page(80, 500)
    lines = [ocr_line(100, 220, "A"), ocr_line(320, 220, "B"), ocr_line(100, 300, "C"), ocr_line(320, 300, "D")]

    assert table_shapes(picture, lines) == []


def test_req_eng_023_form_table_with_only_its_header_filled_is_kept() -> None:
    # 머리 행만 글이 있고 본문 칸은 빈 4×4 서식 표. 칸의 25%만 차서 글 많은 격자만 고르는 규칙에서는 빠진다.
    picture, draw = blank_page()
    xs, ys = (80, 340, 600, 860, 1100), (200, 280, 360, 440, 520)
    for x in xs:
        draw.line([(x, ys[0]), (x, ys[-1])], fill="black", width=2)
    for y in ys:
        draw.line([(xs[0], y), (xs[-1], y)], fill="black", width=2)
    lines = [ocr_line(x + 20, 220, text) for x, text in zip(xs, ("Year", "Item", "Count", "Note"), strict=False)]

    assert table_shapes(picture, lines) == [(4, 4)]


def test_req_eng_023_ruled_grid_with_most_of_its_header_row_empty_is_not_revived() -> None:
    # 머리 행 네 칸 가운데 한 칸에만 글이 있는 4×4 격자(차트 눈금 틀 등)는 빈 서식 표로 되살리지 않는다.
    picture, draw = blank_page()
    xs, ys = (80, 340, 600, 860, 1100), (200, 280, 360, 440, 520)
    for x in xs:
        draw.line([(x, ys[0]), (x, ys[-1])], fill="black", width=2)
    for y in ys:
        draw.line([(xs[0], y), (xs[-1], y)], fill="black", width=2)

    assert table_shapes(picture, [ocr_line(100, 220, "Year")]) == []


def test_req_eng_023_one_row_band_split_by_inner_rules_is_a_table() -> None:
    # 보도자료 머리 상자처럼 위아래 가로선 사이를 안쪽 세로선 둘로 나눈 한 행 띠이고 바깥 옆선은 없다.
    picture, draw = blank_page()
    for y in (200, 270):
        draw.line([(80, y), (1100, y)], fill="black", width=2)
    for x in (400, 800):
        draw.line([(x, 200), (x, 270)], fill="black", width=2)
    lines = [ocr_line(100, 215, "Logo"), ocr_line(450, 215, "Release"), ocr_line(850, 215, "Date")]

    assert table_shapes(picture, lines) == [(1, 3)]


def test_req_eng_023_one_row_box_with_outer_side_rules_is_not_revived() -> None:
    # 막대그래프 틀처럼 바깥 옆선이 있는 한 행 격자는 칸이 차 있어도 한 행 표로 되살리지 않는다.
    picture, draw = blank_page()
    xs = (80, 230, 380, 530, 680, 830, 980, 1100)
    for x in xs:
        draw.line([(x, 200), (x, 500)], fill="black", width=2)
    for y in (200, 500):
        draw.line([(80, y), (1100, y)], fill="black", width=2)
    lines = [ocr_line(x + 20, 440, f"{20 + i}.5") for i, x in enumerate(xs[:5])]

    assert table_shapes(picture, lines) == []


def stacked_page(gap: int) -> Image.Image:
    # 좌우 끝이 같은 2×2 격자 둘을 gap 화소(SCALE 0.5에서 gap/2 pt) 틈의 겹줄로 나눴다. 구역마다 칸 경계 위치가 다르다.
    picture, draw = blank_page()
    for top, middle in ((200, 600), (360 + gap, 400)):
        bottom = top + 160
        for x in (80, middle, 1100):
            draw.line([(x, top), (x, bottom)], fill="black", width=2)
        for y in (top, top + 80, bottom):
            draw.line([(80, y), (1100, y)], fill="black", width=2)
    return picture


def stacked_lines(gap: int) -> list[OcrLine]:
    lower = [
        ocr_line(left, 380 + gap + 80 * row, text) for row in range(2) for left, text in ((100, "Key"), (420, "Val"))
    ]
    return [*two_by_two_lines(220), *lower]


def test_req_eng_023_form_sections_split_by_a_double_rule_are_one_table() -> None:
    assert table_shapes(stacked_page(7), stacked_lines(7)) == [(4, 3)]
    assert cell_texts(stacked_page(7), stacked_lines(7))[(3, 1)] == "Val"


def test_req_eng_023_ruled_tables_further_apart_than_a_double_rule_stay_apart() -> None:
    assert table_shapes(stacked_page(12), stacked_lines(12)) == [(2, 2), (2, 2)]


def test_req_eng_023_scanned_pdf_path_keeps_open_sided_forms_untouched() -> None:
    # 스캔 PDF 경로(page_text_and_tables)는 서식 표 규칙을 켜지 않는다(이미지 엔진만 쓴다).
    _, elements = page_text_and_tables(1, open_sided_page(), SCALE, SCALE, two_by_two_lines())

    assert [e.kind for e in elements if e.kind is Kind.TABLE] == []
