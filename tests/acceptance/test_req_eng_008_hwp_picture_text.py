"""REQ-ENG-008의 hwp5 부분: ocr_images에서 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다."""

import json
from functools import cache
from pathlib import Path

import pytest
from external_inputs import corpus_root
from jsonschema import Draft202012Validator
from PIL import Image as PillowImage

pytest.importorskip("onnxruntime")

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import Conversion, convert
from docengine.engines.hwp.figures import images_with_shown_box
from docengine.engines.hwp.picture_ocr import _lines_clear_of_the_page
from docengine.engines.image.ocr import OcrLine
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.link import locate
from docengine.model import (
    Box,
    Clip,
    EngineRole,
    GlyphRun,
    Image,
    Kind,
    Method,
    Page,
    iter_all_elements,
    iter_draw_items,
    to_dict,
)
from docengine.view.text_layer import page_spans

CORPUS = corpus_root()
SAMPLE = CORPUS / "oss/rhwp/pic-in-head-01.hwp"
BODY_PICTURE = CORPUS / "oss/rhwp/hwp-img-001.hwp"
SCHEMA = Path(__file__).parents[2] / "docs" / "spec" / "canonical.schema.json"
WORD = "그림속글"


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self) -> None:
        self.calls = 0

    def read_lines(self, page: PillowImage.Image) -> list[OcrLine]:
        self.calls += 1
        return [OcrLine((2.0, 2.0, 42.0, 12.0), WORD, (2.0, 12.0, 22.0, 32.0), 0.9)]


@cache
def read_with_fixed_ocr() -> tuple[Conversion, FixedOcr]:
    ocr = FixedOcr()
    return convert(SAMPLE.read_bytes(), load_ocr=lambda: ocr), ocr


def ocr_elements(conversion: Conversion) -> list:  # type: ignore[type-arg]
    return [e for e in iter_all_elements(conversion.canonical.document) if e.method is Method.OCR]


@pytest.mark.corpus
def test_req_eng_008_picture_text_is_a_child_of_the_picture_element() -> None:
    conversion, ocr = read_with_fixed_ocr()
    assert ocr.calls >= 1
    found = ocr_elements(conversion)
    assert found and all(e.text == WORD and e.confidence == 0.9 for e in found)
    parents = {
        child.id: parent.kind
        for parent in iter_all_elements(conversion.canonical.document)
        for child in parent.children
    }
    assert {parents[e.id] for e in found} == {Kind.PICTURE}


@pytest.mark.corpus
def test_req_eng_008_picture_text_lies_inside_the_picture_box_and_links_back() -> None:
    conversion, _ = read_with_fixed_ocr()
    canonical = conversion.canonical
    pictures: dict[str, tuple[int, Box]] = {}
    for page_model in canonical.pages or ():
        for item in iter_draw_items(page_model.items):
            if isinstance(item, Image):
                pictures.setdefault(item.element, (page_model.page, item.box))
    for element in ocr_elements(conversion):
        page, box = pictures[element.id.split("/ocr")[0]]
        assert element.anchors[0].page == page
        for x0, y0, x1, y1 in element.anchors[0].boxes:
            assert box[0] <= x0 <= x1 <= box[2] and box[1] <= y0 <= y1 <= box[3]
        assert locate(canonical, element.id, 0, 2)


@pytest.mark.corpus
def test_req_eng_008_picture_text_is_invisible_but_in_the_text_layer() -> None:
    conversion = convert(BODY_PICTURE.read_bytes(), load_ocr=FixedOcr)
    canonical = conversion.canonical
    element = ocr_elements(conversion)[0]
    runs = {i.id: i for p in canonical.pages or () for i in iter_draw_items(p.items) if isinstance(i, GlyphRun)}
    assert all(runs[entry.run].invisible and runs[entry.run].element == element.id for entry in element.glyph_map)
    spans = page_spans(canonical, element.anchors[0].page)
    assert element.id in {span["eid"] for span in spans}


@pytest.mark.corpus
def test_req_eng_008_body_paragraphs_keep_their_glyph_map_coverage() -> None:
    read = convert(BODY_PICTURE.read_bytes(), load_ocr=FixedOcr).canonical
    off = convert(BODY_PICTURE.read_bytes(), ocr_images=False).canonical
    without_ocr = [e for e in iter_all_elements(read.document) if e.method is not Method.OCR]
    assert [(e.id, e.glyph_map) for e in without_ocr] == [(e.id, e.glyph_map) for e in iter_all_elements(off.document)]


@pytest.mark.corpus
def test_req_eng_008_canonical_stays_valid_and_records_the_ocr_engine() -> None:
    conversion, ocr = read_with_fixed_ocr()
    canonical = conversion.canonical
    errors = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8"))).iter_errors(to_dict(canonical))
    assert [e.message for e in errors] == []
    assert (EngineRole.OCR, ocr.name) in [(e.role, e.name) for e in canonical.engine_log.engines]
    assert WarningCode.OCR_USED in {w.code for w in canonical.warnings}
    ids = [e.id for e in iter_all_elements(canonical.document)]
    assert len(ids) == len(set(ids))


@pytest.mark.corpus
def test_req_eng_008_streamed_pages_already_hold_the_picture_text() -> None:
    emitted = []
    final = convert(SAMPLE.read_bytes(), emit_page=emitted.append, load_ocr=FixedOcr).canonical
    assert list(final.pages or ()) == emitted


@pytest.mark.corpus
def test_req_eng_008_same_picture_element_is_read_only_once_per_image_bytes() -> None:
    conversion, ocr = read_with_fixed_ocr()
    assert ocr.calls <= len(
        {i.ref for p in conversion.canonical.pages or () for i in iter_draw_items(p.items) if isinstance(i, Image)}
    )


def test_req_eng_008_lines_off_the_page_cropped_or_over_laid_out_glyphs_are_dropped() -> None:
    page = Page(1, 100.0, 100.0, ())
    inside = OcrLine((10.0, 10.0, 30.0, 20.0), "안", (10.0,), 0.9)
    off_page = OcrLine((90.0, 10.0, 120.0, 20.0), "밖", (90.0,), 0.9)
    over_glyph = OcrLine((40.0, 40.0, 60.0, 50.0), "겹", (40.0,), 0.9)
    overlapping = OcrLine((12.0, 12.0, 28.0, 18.0), "또", (12.0,), 0.5)
    cropped = OcrLine((10.0, 70.0, 30.0, 80.0), "잘림", (10.0,), 0.9)
    lines = [inside, off_page, over_glyph, overlapping, cropped]
    shown = (0.0, 0.0, 110.0, 60.0)
    kept = _lines_clear_of_the_page(lines, page, shown, [(50.0, 42.0, 60.0, 52.0)], 1.0, 1.0)
    assert kept == [inside]


def test_req_eng_008_cropped_picture_gives_its_shown_box() -> None:
    image = Image("p", (0.0, 0.0, 100.0, 100.0), "r", "image/png")
    clip = Clip("p", "M10 20H60V70H10Z", (image,))
    assert list(images_with_shown_box((clip,))) == [(image, (10.0, 20.0, 60.0, 70.0))]


@pytest.mark.corpus
def test_req_eng_008_undecodable_picture_leaves_a_warning_and_converts(monkeypatch: pytest.MonkeyPatch) -> None:
    import PIL.Image

    def broken(*_: object, **__: object) -> None:
        raise PIL.UnidentifiedImageError("그림이 아니다")

    monkeypatch.setattr(PIL.Image, "open", broken)
    canonical = convert(SAMPLE.read_bytes(), load_ocr=FixedOcr).canonical
    assert canonical.pages
    assert [w for w in canonical.warnings if w.code is WarningCode.TEXT_LOSS and "풀지 못해" in w.message]


@pytest.mark.corpus
def test_req_eng_008_option_off_reads_nothing() -> None:
    ocr = FixedOcr()
    conversion = convert(SAMPLE.read_bytes(), ocr_images=False, load_ocr=lambda: ocr)
    assert ocr.calls == 0
    assert ocr_elements(conversion) == []


@pytest.mark.corpus
def test_req_eng_008_option_reaches_the_engine_process_and_is_on_by_default() -> None:
    assert EngineOptions().ocr_images is True
    canonical = run(SAMPLE.read_bytes(), SAMPLE.name, EngineOptions(ocr_images=False)).result()
    assert WarningCode.TEXT_LOSS not in {w.code for w in canonical.warnings if "OCR" in w.message}


@pytest.mark.corpus
def test_req_eng_008_missing_model_leaves_one_warning_and_the_same_elements() -> None:
    def missing() -> FixedOcr:
        raise ParseError(ErrorCode.MISSING_COMPONENT, "모델이 없다")

    canonical = convert(SAMPLE.read_bytes(), load_ocr=missing).canonical
    off = convert(SAMPLE.read_bytes(), ocr_images=False).canonical
    assert [e.id for e in iter_all_elements(canonical.document)] == [e.id for e in iter_all_elements(off.document)]
    assert canonical.pages == off.pages
    warned = [w for w in canonical.warnings if w.code is WarningCode.TEXT_LOSS and "OCR" in w.message]
    assert len(warned) == 1


@pytest.mark.corpus
def test_req_eng_008_other_model_failures_are_not_swallowed() -> None:
    def broken() -> FixedOcr:
        raise ParseError(ErrorCode.CORRUPT, "모델 파일이 깨졌다")

    with pytest.raises(ParseError):
        convert(SAMPLE.read_bytes(), load_ocr=broken)
