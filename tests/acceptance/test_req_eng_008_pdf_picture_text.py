"""REQ-ENG-008의 PDF 부분: 글자층 없는 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다.

hwp·docx·pptx의 그림 개체, ocr_images 옵션, 청크에 들어가는지는 아직 재지 못한다(청크 출력은 REQ-PAR).
"""

import os
from pathlib import Path

import pymupdf
import pytest
from external_inputs import REPO

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from PIL import Image

from docengine.engines.image.models import MODEL_DIR_ENV
from docengine.engines.image.ocr import OcrLine, OnnxPageOcr
from docengine.engines.pdf import convert
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.link import find_text, locate
from docengine.model import Canonical, Element, GlyphRun, Kind, Method, invariant_problems

PICTURE_BOX = pymupdf.Rect(100, 300, 400, 400)


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self) -> None:
        self.calls = 0

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        self.calls += 1
        return [OcrLine((10.0, 10.0, 200.0, 50.0), "chart label", tuple(10.0 + 15.0 * i for i in range(11)), 0.9)]


def picture_pixmap(seed: int = 180) -> pymupdf.Pixmap:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 90, 30), False)
    pixmap.clear_with(seed)
    return pixmap


def pdf_with_picture(
    *, pages: int = 1, seeds: tuple[int, ...] = (180,), caption: str | None = "body text under the picture"
) -> bytes:
    document = pymupdf.open()
    for number in range(pages):
        page = document.new_page(width=600, height=800)
        page.insert_text((100, 200), f"body text above the picture on page {number}")
        for index, seed in enumerate(seeds):
            page.insert_image(
                PICTURE_BOX + (0, 110 * index, 0, 110 * index), pixmap=picture_pixmap(seed), keep_proportion=False
            )
        if caption:
            page.insert_text((100, 700), caption)
    return document.tobytes()


def pictures_of(canonical: Canonical) -> list[Element]:
    return [element for element in canonical.document.body if element.kind is Kind.PICTURE]


def test_req_eng_008_picture_text_becomes_child_of_a_picture_element() -> None:
    canonical = convert(pdf_with_picture(), load_ocr=FixedOcr).canonical

    pictures = pictures_of(canonical)
    assert len(pictures) == 1
    assert [child.text for child in pictures[0].children] == ["chart label"]
    assert pictures[0].children[0].method is Method.OCR
    assert pictures[0].anchors[0].boxes == ((100.0, 300.0, 400.0, 400.0),)
    assert invariant_problems(canonical) == []


def test_req_eng_008_child_text_sits_inside_the_picture_and_is_findable() -> None:
    canonical = convert(pdf_with_picture(), load_ocr=FixedOcr).canonical
    child = pictures_of(canonical)[0].children[0]

    for _, box in locate(canonical, child.id):
        assert 100 <= box[0] and box[2] <= 400
        assert 300 <= box[1] and box[3] <= 400
    assert find_text(canonical, "chart label")


def test_req_eng_008_picture_glyphs_are_invisible_and_keep_the_visible_page() -> None:
    canonical = convert(pdf_with_picture(), load_ocr=FixedOcr).canonical
    child = pictures_of(canonical)[0].children[0]
    runs = [item for item in canonical.pages[0].items if isinstance(item, GlyphRun) and item.element == child.id]
    assert runs
    assert all(run.invisible for run in runs)


def test_req_eng_008_picture_keeps_reading_order_between_paragraphs() -> None:
    body = convert(pdf_with_picture(), load_ocr=FixedOcr).canonical.document.body
    assert [element.kind for element in body] == [Kind.PARAGRAPH, Kind.PICTURE, Kind.PARAGRAPH]


def test_req_eng_008_ocr_use_is_recorded() -> None:
    canonical = convert(pdf_with_picture(), load_ocr=FixedOcr).canonical
    assert WarningCode.OCR_USED in {warning.code for warning in canonical.warnings}
    assert "fixed-ocr" in {engine.name for engine in canonical.engine_log.engines}


def test_req_eng_008_same_picture_on_many_pages_is_read_once() -> None:
    ocr = FixedOcr()
    canonical = convert(pdf_with_picture(pages=3), load_ocr=lambda: ocr).canonical
    assert ocr.calls == 1
    assert len(pictures_of(canonical)) == 3
    assert invariant_problems(canonical) == []


def test_req_eng_008_two_pictures_on_a_page_have_their_own_elements() -> None:
    canonical = convert(pdf_with_picture(seeds=(180, 120)), load_ocr=FixedOcr).canonical
    pictures = pictures_of(canonical)
    assert len(pictures) == 2
    assert len({picture.id for picture in pictures} | {picture.children[0].id for picture in pictures}) == 4


def test_req_eng_008_picture_without_text_adds_no_element() -> None:
    class Blank(FixedOcr):
        def read_lines(self, page: Image.Image) -> list[OcrLine]:
            return []

    assert pictures_of(convert(pdf_with_picture(), load_ocr=Blank).canonical) == []


def test_req_eng_008_small_icon_is_not_read() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((100, 200), "body")
    page.insert_image(pymupdf.Rect(100, 300, 130, 320), pixmap=picture_pixmap(), keep_proportion=False)
    ocr = FixedOcr()
    convert(document.tobytes(), load_ocr=lambda: ocr)
    assert ocr.calls == 0


def test_req_eng_008_picture_under_a_text_layer_is_not_read_again() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_image(PICTURE_BOX, pixmap=picture_pixmap(), keep_proportion=False)
    page.insert_text((110, 340), "text drawn over the picture")
    ocr = FixedOcr()
    canonical = convert(document.tobytes(), load_ocr=lambda: ocr).canonical
    assert ocr.calls == 0
    assert pictures_of(canonical) == []


def test_req_eng_008_missing_model_warns_and_keeps_the_page_text() -> None:
    def no_model() -> FixedOcr:
        raise ImportError("no image extra")

    canonical = convert(pdf_with_picture(), load_ocr=no_model).canonical
    assert [warning.code for warning in canonical.warnings] == [WarningCode.TEXT_LOSS]
    assert pictures_of(canonical) == []
    assert canonical.document.body


def test_req_eng_008_real_model_reads_text_drawn_into_a_picture(monkeypatch: pytest.MonkeyPatch) -> None:
    model_dir = os.environ.get(MODEL_DIR_ENV) or str(REPO / "data" / "models" / "ocr")
    if not Path(model_dir).is_dir():
        pytest.skip("OCR 모델 폴더가 없다")
    monkeypatch.setenv(MODEL_DIR_ENV, model_dir)
    source = pymupdf.open()
    drawn = source.new_page(width=300, height=100)
    drawn.insert_text((20, 60), "Quarterly Sales", fontsize=28)
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((100, 200), "body text")
    page.insert_image(pymupdf.Rect(100, 300, 400, 400), pixmap=drawn.get_pixmap(dpi=300), keep_proportion=False)

    canonical = convert(document.tobytes(), load_ocr=OnnxPageOcr.from_environment).canonical

    read = " ".join(child.text or "" for picture in pictures_of(canonical) for child in picture.children)
    assert "Quarterly" in read
    assert invariant_problems(canonical) == []


def test_req_eng_008_picture_ocr_failure_is_not_swallowed() -> None:
    class Failing(FixedOcr):
        def read_lines(self, page: Image.Image) -> list[OcrLine]:
            raise ParseError(ErrorCode.CORRUPT, "broken")

    with pytest.raises(ParseError):
        convert(pdf_with_picture(), load_ocr=Failing)


def test_req_eng_008_overlapping_ocr_lines_keep_only_the_most_confident() -> None:
    class Overlapping(FixedOcr):
        def read_lines(self, page: Image.Image) -> list[OcrLine]:
            weak = OcrLine((10.0, 10.0, 200.0, 50.0), "weak", tuple(10.0 + 40.0 * i for i in range(4)), 0.5)
            strong = OcrLine((20.0, 20.0, 210.0, 60.0), "strong", tuple(20.0 + 30.0 * i for i in range(6)), 0.9)
            return [weak, strong]

    picture = pictures_of(convert(pdf_with_picture(), load_ocr=Overlapping).canonical)[0]
    assert [child.text for child in picture.children] == ["strong"]


def test_req_eng_008_ocr_line_over_a_few_layer_glyphs_is_left_out() -> None:
    class AtTheLayerGlyph(FixedOcr):
        def read_lines(self, page: Image.Image) -> list[OcrLine]:
            return [OcrLine((0.0, 0.0, 300.0, 200.0), "duplicate", tuple(float(i * 30) for i in range(9)), 0.9)]

    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_image(PICTURE_BOX, pixmap=picture_pixmap(), keep_proportion=False)
    page.insert_text((105, 315), "ab")
    assert pictures_of(convert(document.tobytes(), load_ocr=AtTheLayerGlyph).canonical) == []
