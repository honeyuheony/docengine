"""REQ-ENG-024의 선 기반 규칙, 그림 경로: 그림·스캔 쪽에 그린 표를 찾아 OCR 글을 칸에 넣는다.

표 구조 모델 부분과 선 없는 표는 이 시험의 범위가 아니다.
"""

import io

import pymupdf
import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw

from docengine.engines.image.ocr import OcrLine
from docengine.engines.image.page_model import PageScale
from docengine.engines.image.page_tables import find_rules, page_text_and_tables
from docengine.engines.pdf import convert
from docengine.link import find_text, locate_cell
from docengine.model import Canonical, Element, GlyphRun, Kind, invariant_problems

WIDTH, HEIGHT = 1200, 1600
SCALE_X, SCALE_Y = 0.5, 0.5
XS = (100, 400, 700, 1000)
YS = (200, 300, 400, 500)


def ruled_picture(xs: tuple[int, ...] = XS, ys: tuple[int, ...] = YS) -> Image.Image:
    picture = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(picture)
    for x in xs:
        draw.line([(x, ys[0]), (x, ys[-1])], fill="black", width=3)
    for y in ys:
        draw.line([(xs[0], y), (xs[-1], y)], fill="black", width=3)
    return picture


def ocr_line(left: float, top: float, text: str, step: float = 20.0) -> OcrLine:
    x = tuple(left + step * i for i in range(len(text)))
    return OcrLine((left, top, left + step * len(text), top + 40.0), text, x, 0.9)


CELL_LINES = [ocr_line(XS[col] + 20, YS[row] + 30, f"r{row}c{col}") for row in range(3) for col in range(3)]


def read(picture: Image.Image, lines: list[OcrLine]) -> tuple[list[GlyphRun], list[Element]]:
    return page_text_and_tables(1, picture, SCALE_X, SCALE_Y, lines)


def only_table(elements: list[Element]) -> Element:
    tables = [element for element in elements if element.kind is Kind.TABLE]
    assert len(tables) == 1
    return tables[0]


def cell_text(table: Element, row: int, col: int) -> str:
    for cell in table.children:
        assert cell.cell is not None
        if (cell.cell.row, cell.cell.col) == (row, col):
            return " ".join(child.text or "" for child in cell.children)
    raise AssertionError((row, col))


def test_req_eng_024_rules_are_found_in_page_coordinates() -> None:
    horizontal, vertical = find_rules(ruled_picture(), PageScale(SCALE_X, SCALE_Y))
    assert len(horizontal) == 4
    assert len(vertical) == 4
    assert sorted(round(box[1]) for box in horizontal) == pytest.approx([y // 2 for y in YS], abs=3)
    assert all(abs(box[2] - box[0]) >= 290 for box in horizontal)
    assert all(abs(box[3] - box[1]) >= 140 for box in vertical)


def test_req_eng_024_ocr_text_lands_in_the_cells_of_a_drawn_table() -> None:
    _, elements = read(ruled_picture(), CELL_LINES)
    table = only_table(elements)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)
    for row in range(3):
        for col in range(3):
            assert cell_text(table, row, col) == f"r{row}c{col}"


def test_req_eng_024_line_read_across_a_cell_border_is_split() -> None:
    across = ocr_line(XS[0] + 20, YS[0] + 30, "A" * 20 + "B" * 5, step=20.0)
    _, elements = read(ruled_picture(), [across, *CELL_LINES[3:]])
    table = only_table(elements)
    assert cell_text(table, 0, 0).strip("A") == ""
    assert "B" in cell_text(table, 0, 1)


def test_req_eng_024_text_outside_the_table_stays_a_paragraph_in_reading_order() -> None:
    above = ocr_line(100, 100, "before")
    below = ocr_line(100, 700, "after")
    _, elements = read(ruled_picture(), [above, *CELL_LINES, below])
    assert [element.kind for element in elements] == [Kind.PARAGRAPH, Kind.TABLE, Kind.PARAGRAPH]


def test_req_eng_024_page_without_rules_has_no_table() -> None:
    _, elements = read(Image.new("RGB", (WIDTH, HEIGHT), "white"), CELL_LINES)
    assert all(element.kind is Kind.PARAGRAPH for element in elements)


def test_req_eng_024_dark_photo_block_is_not_a_table() -> None:
    picture = Image.new("RGB", (WIDTH, HEIGHT), "white")
    ImageDraw.Draw(picture).rectangle([(100, 200), (1000, 800)], fill="black")
    _, elements = read(picture, CELL_LINES)
    assert all(element.kind is not Kind.TABLE for element in elements)


def test_req_eng_024_underlined_title_is_not_a_table() -> None:
    picture = Image.new("RGB", (WIDTH, HEIGHT), "white")
    ImageDraw.Draw(picture).line([(100, 150), (1000, 150)], fill="black", width=3)
    _, elements = read(picture, [ocr_line(100, 100, "title")])
    assert all(element.kind is not Kind.TABLE for element in elements)


class PictureOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self, scale: float) -> None:
        self.scale = scale

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        step = page.width / WIDTH
        return [
            OcrLine(
                tuple(value * step for value in line.box),  # type: ignore[arg-type]
                line.text,
                tuple(value * step for value in line.x),
                line.confidence,
            )
            for line in CELL_LINES
        ]


def scan_pdf() -> bytes:
    buffer = io.BytesIO()
    ruled_picture().save(buffer, format="PNG")
    document = pymupdf.open()
    page = document.new_page(width=WIDTH * SCALE_X, height=HEIGHT * SCALE_Y)
    page.insert_image(page.rect, stream=buffer.getvalue())
    return document.tobytes()


def scan_canonical() -> Canonical:
    return convert(scan_pdf(), load_ocr=lambda: PictureOcr(1.0)).canonical


def test_req_eng_024_scanned_pdf_page_gets_a_real_table_with_cell_boxes() -> None:
    canonical = scan_canonical()
    table = only_table(list(canonical.document.body))
    assert invariant_problems(canonical) == []
    boxes = locate_cell(canonical, table.id, 1, 1)
    assert boxes
    page, box = boxes[0]
    assert page == 1
    assert box[0] == pytest.approx(XS[1] * SCALE_X, abs=4)
    assert box[2] == pytest.approx(XS[2] * SCALE_X, abs=4)


def test_req_eng_024_scanned_table_text_is_invisible_and_findable() -> None:
    canonical = scan_canonical()
    assert find_text(canonical, "r1c1")
    runs = [item for item in canonical.pages[0].items if isinstance(item, GlyphRun)]
    assert runs
    assert all(run.invisible for run in runs)
