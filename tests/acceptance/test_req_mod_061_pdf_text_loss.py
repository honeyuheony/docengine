"""REQ-MOD-061의 PDF 부분: PDFium이 읽은 글과 문서 모델의 글을 맞대 글 손실률을 정본에 적는다."""

from collections import Counter

import pymupdf

from docengine.engines.pdf import convert
from docengine.engines.pdf.engine import _text_loss_ratio
from docengine.model import Element, Kind, Method


def paragraph(text: str) -> Element:
    return Element("p1", Kind.PARAGRAPH, "pg1.b0", Method.RULE, (), text=text)


def test_req_mod_061_nothing_lost_is_zero() -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((50, 100), "every letter reaches the model")
    assert convert(document.tobytes()).canonical.document.text_loss_ratio == 0.0


def test_req_mod_061_letters_missing_from_the_model_are_counted() -> None:
    read = Counter("abcdefghij")
    assert _text_loss_ratio(read, 10, [paragraph("abcdefgh")], 0) == 0.2


def test_req_mod_061_undrawn_letters_are_not_a_loss() -> None:
    document = pymupdf.open()
    page = document.new_page(width=300, height=400)
    page.insert_text((50, 100), "visible text on this page")
    page.insert_text((50, 150), "hidden letters", render_mode=3)
    page.insert_text((500, 900), "outside the page box")
    canonical = convert(document.tobytes()).canonical
    assert canonical.document.text_loss_ratio == 0.0


def test_req_mod_061_table_cell_text_counts_as_kept() -> None:
    document = pymupdf.open()
    page = document.new_page()
    for x in (50, 150, 250):
        page.draw_line((x, 100), (x, 160))
    for y in (100, 130, 160):
        page.draw_line((50, y), (250, y))
    for x, y, text in ((60, 120, "one"), (160, 120, "two"), (60, 150, "three"), (160, 150, "four")):
        page.insert_text((x, y), text)
    canonical = convert(document.tobytes()).canonical
    assert any(e.kind is Kind.TABLE for e in canonical.document.body)
    assert canonical.document.text_loss_ratio == 0.0


def test_req_mod_061_scan_page_without_ocr_has_no_read_text_to_compare() -> None:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
    pixmap.clear_with(200)
    document = pymupdf.open()
    page = document.new_page(width=300, height=400)
    page.insert_image(page.rect, pixmap=pixmap, keep_proportion=False)
    assert convert(document.tobytes()).canonical.document.text_loss_ratio == 0.0
