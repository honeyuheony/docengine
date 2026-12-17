"""REQ-ENG-024의 그림 경로, PDF 쪽 안 그림: 글자층이 있는 쪽에 붙은 표 그림을 OCR 줄과 그림의 선으로 읽어 그림 요소의 자식 표로 둔다.

쪽 전체가 스캔인 경우는 test_req_eng_024_scan_tables.py가 본다.
"""

import io
import time

import pymupdf
import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image, ImageDraw

from docengine.engines.image.ocr import OcrLine
from docengine.engines.pdf import convert
from docengine.engines.pdf.picture_ocr import _MAX_TABLE_OCR_LINES, _BoxesByTop, _with_lines_dropped_for_touching
from docengine.model import Canonical, Element, GlyphRun, Kind, Method, invariant_problems

PICTURE_BOX = pymupdf.Rect(100, 300, 400, 420)
#: 그림 폭·높이에 대한 격자선 자리.
XS = (0.05, 0.35, 0.65, 0.95)
YS = (0.10, 0.38, 0.66, 0.94)
LINE_HEIGHT = 60.0
CHAR_STEP = 22.0


def ruled_png(xs: tuple[float, ...] = XS, ys: tuple[float, ...] = YS, size: tuple[int, int] = (1250, 500)) -> bytes:
    picture = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(picture)
    width, height = size
    for x in xs:
        draw.line([(x * width, ys[0] * height), (x * width, ys[-1] * height)], fill="black", width=3)
    for y in ys:
        draw.line([(xs[0] * width, y * height), (xs[-1] * width, y * height)], fill="black", width=3)
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


def blank_png(size: tuple[int, int] = (1250, 500)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (250, 250, 250)).save(buffer, format="PNG")
    return buffer.getvalue()


def pdf_with_pictures(png: bytes, boxes: tuple[pymupdf.Rect, ...] = (PICTURE_BOX,)) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((100, 200), "body text above the picture")
    for box in boxes:
        page.insert_image(box, stream=png, keep_proportion=False)
    page.insert_text((100, 780), "body text under the picture")
    return document.tobytes()


def line_at(
    page: Image.Image, x: float, y: float, text: str, confidence: float = 0.9, height: float = LINE_HEIGHT
) -> OcrLine:
    """그림 폭·높이의 비율 (x, y)에 왼쪽 위 끝을 둔 OCR 줄."""
    left, top = x * page.width, y * page.height
    places = tuple(left + CHAR_STEP * index for index in range(len(text)))
    return OcrLine((left, top, left + CHAR_STEP * len(text), top + height), text, places, confidence)


class CellOcr:
    """격자 칸마다 「r행c열」 한 줄을 읽는다. grow만큼 줄 상자를 아래로 늘려 이웃 행과 맞닿게 할 수 있다."""

    name = "cell-ocr"
    version = "1"

    def __init__(self, grow: float = 0.0, extra: tuple[tuple[float, float, str, float], ...] = ()) -> None:
        self.grow = grow
        self.extra = extra

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        lines = [
            line_at(
                page,
                XS[col] + 0.03,
                YS[row] + 0.04,
                f"r{row}c{col}",
                0.9 - 0.01 * (row * 3 + col),
                LINE_HEIGHT + self.grow,
            )
            for row in range(3)
            for col in range(3)
        ]
        return [*lines, *(line_at(page, x, y, text, confidence) for x, y, text, confidence in self.extra)]


class WordOcr:
    """선 없이 줄 맞춘 네 행 세 열의 글을 그림의 scale 비율 안에 읽는다."""

    name = "word-ocr"
    version = "1"
    WORDS = (
        ("region", "manager", "office"),
        ("north", "kim minsu", "seoul"),
        ("south", "lee jiwoo", "busan"),
        ("west", "park hana", "incheon"),
    )

    def __init__(self, scale: float = 1.0) -> None:
        self.scale = scale

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        return [
            line_at(page, (0.04 + 0.34 * col) * self.scale, (0.05 + 0.24 * row) * self.scale, word)
            for row, words in enumerate(self.WORDS)
            for col, word in enumerate(words)
        ]


def pictures_of(canonical: Canonical) -> list[Element]:
    return [element for element in canonical.document.body if element.kind is Kind.PICTURE]


def tables_of(canonical: Canonical) -> list[Element]:
    """그림 요소의 자식 표."""
    return [child for picture in pictures_of(canonical) for child in picture.children if child.kind is Kind.TABLE]


def only_table(canonical: Canonical) -> Element:
    tables = tables_of(canonical)
    assert len(tables) == 1
    return tables[0]


def cell_texts(table: Element) -> dict[tuple[int, int], str]:
    texts = {}
    for cell in table.children:
        assert cell.cell is not None
        texts[(cell.cell.row, cell.cell.col)] = " ".join(child.text or "" for child in cell.children)
    return texts


EVERY_CELL = {(row, col): f"r{row}c{col}" for row in range(3) for col in range(3)}


def test_req_eng_024_ruled_table_drawn_in_a_picture_becomes_a_table_under_the_picture() -> None:
    canonical = convert(pdf_with_pictures(ruled_png()), load_ocr=CellOcr).canonical

    table = only_table(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)
    assert cell_texts(table) == EVERY_CELL
    assert invariant_problems(canonical) == []


def test_req_eng_024_picture_with_only_a_table_stays_between_the_paragraphs_around_it() -> None:
    body = convert(pdf_with_pictures(ruled_png()), load_ocr=CellOcr).canonical.document.body
    assert [element.kind for element in body] == [Kind.PARAGRAPH, Kind.PICTURE, Kind.PARAGRAPH]
    assert [child.kind for child in body[1].children] == [Kind.TABLE]


def test_req_eng_024_picture_table_cells_lie_inside_the_picture_and_hold_ocr_text() -> None:
    canonical = convert(pdf_with_pictures(ruled_png()), load_ocr=CellOcr).canonical
    table = only_table(canonical)

    for cell in table.children:
        left, top, right, bottom = cell.anchors[0].boxes[0]
        assert PICTURE_BOX.x0 <= left and right <= PICTURE_BOX.x1
        assert PICTURE_BOX.y0 <= top and bottom <= PICTURE_BOX.y1
        assert [child.method for child in cell.children] == [Method.OCR]
    cell_paragraphs = {child.id for cell in table.children for child in cell.children}
    runs = [item for item in canonical.pages[0].items if isinstance(item, GlyphRun) and item.element in cell_paragraphs]
    assert len(runs) == 9
    assert all(run.invisible for run in runs)


def test_req_eng_024_picture_table_keeps_cell_lines_that_touch_the_row_below() -> None:
    # 줄 상자가 아래 행 줄과 10화소(높이의 6%) 겹친다. 촘촘한 표 그림의 OCR 상자가 이렇다.
    canonical = convert(pdf_with_pictures(ruled_png()), load_ocr=lambda: CellOcr(grow=90.0)).canonical
    assert cell_texts(only_table(canonical)) == EVERY_CELL


def test_req_eng_024_picture_table_drops_a_line_read_twice_over_the_same_place() -> None:
    twice = (XS[0] + 0.035, YS[0] + 0.05, "again", 0.3)
    canonical = convert(pdf_with_pictures(ruled_png()), load_ocr=lambda: CellOcr(extra=(twice,))).canonical
    assert cell_texts(only_table(canonical)) == EVERY_CELL


def test_req_eng_024_text_above_the_picture_table_comes_before_it_among_the_children() -> None:
    caption = (0.30, 0.0, "units sold", 0.95)
    canonical = convert(pdf_with_pictures(ruled_png()), load_ocr=lambda: CellOcr(extra=(caption,))).canonical

    [picture] = pictures_of(canonical)
    assert [(child.kind, child.text) for child in picture.children] == [
        (Kind.PARAGRAPH, "units sold"),
        (Kind.TABLE, None),
    ]
    assert cell_texts(only_table(canonical)) == EVERY_CELL
    assert invariant_problems(canonical) == []


def test_req_eng_024_unruled_rows_filling_a_picture_become_a_table() -> None:
    canonical = convert(pdf_with_pictures(blank_png()), load_ocr=WordOcr).canonical

    table = only_table(canonical)
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (4, 3)
    assert cell_texts(table)[(2, 1)] == "lee jiwoo"
    assert [child.kind for picture in pictures_of(canonical) for child in picture.children] == [Kind.TABLE]


def test_req_eng_024_unruled_rows_in_a_corner_of_a_picture_stay_picture_text() -> None:
    canonical = convert(pdf_with_pictures(blank_png()), load_ocr=lambda: WordOcr(scale=0.45)).canonical

    assert tables_of(canonical) == []
    read = [child.text for picture in pictures_of(canonical) for child in picture.children]
    assert "lee jiwoo" in " ".join(text or "" for text in read)


def test_req_eng_024_hundred_pictures_on_a_page_get_no_table_and_keep_ids_apart() -> None:
    # 그림 번호 100의 자식 글 블록 번호(1,000,000)는 그림 속 표의 첫 블록 번호와 같다.
    boxes = tuple(
        pymupdf.Rect(40 + 105 * col, 220 + 26 * row, 140 + 105 * col, 245 + 26 * row)
        for row in range(20)
        for col in range(5)
    )
    caption = (0.30, 0.0, "units sold", 0.95)
    canonical = convert(pdf_with_pictures(ruled_png(), boxes), load_ocr=lambda: CellOcr(extra=(caption,))).canonical

    assert tables_of(canonical) == []
    assert len(pictures_of(canonical)) == 100
    assert invariant_problems(canonical) == []


class CellOcrWithCaption:
    """CellOcr의 아홉 칸 줄에, 격자 위 띠(그림 높이의 0~9%)에 높이 3화소짜리 짧은 줄을 더해 모두 total줄을 읽는다."""

    name = "cell-ocr-caption"
    version = "1"

    def __init__(self, total: int) -> None:
        self.total = total

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        cells = CellOcr().read_lines(page)
        caption = []
        for index in range(self.total - len(cells)):
            left, top = 5.0 + 30.0 * (index % 41), 2.0 + 3.5 * (index // 41)
            caption.append(OcrLine((left, top, left + 20.0, top + 3.0), "ab", (left, left + 10.0), 0.5))
        return [*cells, *caption]


def test_req_eng_024_picture_table_is_read_on_a_page_with_ocr_lines_up_to_the_limit() -> None:
    canonical = convert(
        pdf_with_pictures(ruled_png()), load_ocr=lambda: CellOcrWithCaption(_MAX_TABLE_OCR_LINES)
    ).canonical
    assert cell_texts(only_table(canonical)) == EVERY_CELL


def test_req_eng_024_page_with_more_ocr_lines_than_the_limit_keeps_picture_lines_as_text() -> None:
    canonical = convert(
        pdf_with_pictures(ruled_png()), load_ocr=lambda: CellOcrWithCaption(_MAX_TABLE_OCR_LINES + 1)
    ).canonical

    assert tables_of(canonical) == []
    [picture] = pictures_of(canonical)
    assert {child.kind for child in picture.children} == {Kind.PARAGRAPH}
    words = " ".join(child.text or "" for child in picture.children).split()
    assert set(EVERY_CELL.values()) <= set(words)


def touching_rows(rows: int, step: float, height: float) -> list[OcrLine]:
    """스무 열 상자가 행마다 세로로 높이의 일부만큼 겹치는 OCR 줄(검토에서 쓴 입력의 모양)."""
    lines = []
    for row in range(rows):
        for col in range(20):
            left, top = 10.0 + 55.0 * col, 10.0 + step * row
            lines.append(OcrLine((left, top, left + 40.0, top + height), "ab", (left, left + 20.0), 0.9))
    return lines


class TouchingRowsOcr:
    name = "touching-rows"
    version = "1"

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        return touching_rows(500, 2.2, 2.5)


def test_req_eng_024_picking_table_lines_among_thousands_of_touching_lines_takes_well_under_a_second() -> None:
    lines = touching_rows(250, 4.5, 5.0)
    started = time.monotonic()
    chosen = _with_lines_dropped_for_touching(lines[::2], lines, [], _BoxesByTop(), 1.0, 1.0)
    assert time.monotonic() - started < 1.0
    assert len(chosen) == len(lines)


def test_req_eng_024_picture_with_ten_thousand_touching_ocr_lines_converts_in_seconds() -> None:
    # 검토에서 쓴 입력(세로 12% 겹치는 상자 1만 개)이다. 0.0.7은 개발 기계에서 1.6초에 끝났다.
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((100, 100), "body text above the picture")
    page.insert_image(pymupdf.Rect(50, 150, 550, 750), stream=blank_png((1200, 1200)), keep_proportion=False)
    data = document.tobytes()
    started = time.monotonic()
    canonical = convert(data, load_ocr=TouchingRowsOcr).canonical
    elapsed = time.monotonic() - started
    assert tables_of(canonical) == []
    assert len(pictures_of(canonical)) == 1
    assert elapsed < 8.0
