"""hwp5 정본의 그림 목록(Canonical.figures): 공개 말뭉치 문서와 모의 PageOcr로 그림 메타데이터와 OCR 사유를 확인한다."""

from functools import cache
from pathlib import Path

import pytest
from external_inputs import corpus_root
from PIL import Image as PillowImage

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import convert
from docengine.engines.image.page_model import OcrLine
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, Figure, Image, Kind, Method, OcrOutcome, iter_all_elements, iter_draw_items

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
#: 머리말 표 안 그림 둘이 22쪽마다 그려진다.
HEADER_LOGO = CORPUS / "oss/rhwp/pic-in-head-01.hwp"
#: 표 안 그림 넷이 한 쪽에 있다. READABLE만 72×24pt 이상이고 나머지 셋은 너비가 72pt보다 좁다.
BODY_PICTURES = CORPUS / "oss/rhwp/hwp-img-001.hwp"
READABLE = "s0.p0.c2/r2c0/p0.c0"
NARROW = ("s0.p0.c2/r1c0/p0.c0", "s0.p5.c0/r0c2/p0.c0", "s0.p5.c0/r0c0/p0.c0")
#: 배경을 그림으로 채운 글상자 하나, 그 위 조판 글자 2개.
TEXT_BOX_BACKGROUND = CORPUS / "oss/pyhwp/tests__hwp5_tests__fixtures__shapecontainer-2.hwp"
#: 배경을 그림으로 채운 글상자 셋, 그 위 조판 글자가 수백 개.
TEXT_BOXES_UNDER_TEXT = CORPUS / "oss/rhwp/basic__BookReview.hwp"
#: 그림 요소 둘이 같은 그림 바이트를 쓴다.
SHARED_BYTES = CORPUS / "oss/rhwp/pic-crop-01.hwp"
#: 쪽 모델의 그림이 SVG뿐이다.
SVG_ONLY = CORPUS / "oss/rhwp/basic__calendar_year.hwp"
LOGO = "s0.p0.c3/p0.c0/r0c0/p0.c0"
SMALL_LOGO = "s0.p0.c3/p0.c0/r0c1/p2.c0"


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines

    def read_lines(self, picture: PillowImage.Image) -> list[OcrLine]:
        return list(self.lines)


WORD = OcrLine((2.0, 2.0, 42.0, 12.0), "그림속글", (2.0, 12.0, 22.0, 32.0), 0.9)


def missing_model() -> FixedOcr:
    raise ParseError(ErrorCode.MISSING_COMPONENT, "모델이 없다")


@cache
def converted(path: Path, ocr: str = "off") -> Canonical:
    data = path.read_bytes()
    if ocr == "off":
        return convert(data, ocr_images=False).canonical
    if ocr == "missing":
        return convert(data, load_ocr=missing_model).canonical
    lines = [WORD] if ocr == "word" else []
    return convert(data, load_ocr=lambda: FixedOcr(lines)).canonical


def figure(canonical: Canonical, element: str) -> Figure:
    [found] = [f for f in canonical.figures if f.element == element]
    return found


def test_header_logo_drawn_on_every_page_is_one_furniture_figure() -> None:
    canonical = converted(HEADER_LOGO)
    logo = figure(canonical, LOGO)
    assert len(canonical.pages or ()) == 22
    assert (logo.owner_kind, logo.furniture) == (Kind.PICTURE, True)
    assert (logo.pages, logo.draw_count) == (tuple(range(1, 23)), 22)
    assert [f.element for f in canonical.figures] == [LOGO, SMALL_LOGO]


def test_figure_ref_and_size_match_the_drawn_picture() -> None:
    canonical = converted(HEADER_LOGO)
    logo = figure(canonical, LOGO)
    drawn = {
        item.ref
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, Image) and item.element == LOGO
    }
    assert drawn == {logo.ref}
    assert (logo.media_type, logo.pixel_width, logo.pixel_height) == ("image/png", 260, 50)


def test_text_box_background_picture_has_text_box_owner_and_few_glyphs_over_it() -> None:
    canonical = converted(TEXT_BOX_BACKGROUND)
    assert [(f.owner_kind, f.glyphs_over, f.furniture) for f in canonical.figures] == [(Kind.TEXT_BOX, 2, False)]


def test_text_box_background_pictures_under_body_text_count_many_glyphs() -> None:
    canonical = converted(TEXT_BOXES_UNDER_TEXT)
    boxes = [f for f in canonical.figures if f.owner_kind is Kind.TEXT_BOX]
    assert len(boxes) == 3
    assert all(f.glyphs_over >= 4 for f in boxes)


def test_document_whose_pictures_are_all_svg_has_no_figures() -> None:
    canonical = converted(SVG_ONLY)
    media = {
        item.media_type for p in canonical.pages or () for item in iter_draw_items(p.items) if isinstance(item, Image)
    }
    assert media == {"image/svg+xml"}
    assert canonical.figures == ()


def test_two_picture_elements_with_the_same_bytes_have_ref_count_two() -> None:
    canonical = converted(SHARED_BYTES)
    assert len({f.element for f in canonical.figures}) == 2
    assert len({f.ref for f in canonical.figures}) == 1
    assert [f.ref_count for f in canonical.figures] == [2, 2]


def test_figures_pass_through_the_engine_process() -> None:
    canonical = run(HEADER_LOGO.read_bytes(), HEADER_LOGO.name, EngineOptions()).result()
    assert [f.element for f in canonical.figures] == [LOGO, SMALL_LOGO]


def test_ocr_off_marks_every_figure_disabled() -> None:
    canonical = converted(HEADER_LOGO)
    assert {f.text.outcome for f in canonical.figures} == {OcrOutcome.DISABLED}


def test_missing_model_marks_readable_figures_no_model_and_small_ones_small() -> None:
    canonical = converted(HEADER_LOGO, "missing")
    assert [(f.element, f.text.outcome) for f in canonical.figures] == [
        (LOGO, OcrOutcome.NO_MODEL),
        (SMALL_LOGO, OcrOutcome.SMALL),
    ]


def test_figures_under_laid_out_text_are_covered() -> None:
    canonical = converted(TEXT_BOXES_UNDER_TEXT, "word")
    boxes = [f for f in canonical.figures if f.owner_kind is Kind.TEXT_BOX]
    assert {f.text.outcome for f in boxes} == {OcrOutcome.COVERED}


def outcomes(canonical: Canonical) -> dict[str, OcrOutcome]:
    return {f.element: f.text.outcome for f in canonical.figures}


def test_narrow_body_pictures_are_small() -> None:
    canonical = converted(BODY_PICTURES, "word")
    assert {element: outcomes(canonical)[element] for element in NARROW} == dict.fromkeys(NARROW, OcrOutcome.SMALL)


def test_figure_read_by_ocr_names_its_ocr_children() -> None:
    canonical = converted(BODY_PICTURES, "word")
    read = figure(canonical, READABLE).text
    children = [e.id for e in iter_all_elements(canonical.document) if e.method is Method.OCR]
    assert read.outcome is OcrOutcome.READ
    assert list(read.elements) == children == [f"{READABLE}/ocr1.0"]
    assert (read.chars, read.lines, read.mean_confidence) == (4, 1, 0.9)


def test_figure_whose_ocr_finds_nothing_is_empty() -> None:
    assert outcomes(converted(BODY_PICTURES, "nothing"))[READABLE] is OcrOutcome.EMPTY


def test_figure_whose_bytes_do_not_decode_is_undecodable(monkeypatch: pytest.MonkeyPatch) -> None:
    import PIL.Image

    def broken(*_: object, **__: object) -> None:
        raise PIL.UnidentifiedImageError("그림이 아니다")

    monkeypatch.setattr(PIL.Image, "open", broken)
    canonical = convert(BODY_PICTURES.read_bytes(), load_ocr=lambda: FixedOcr([WORD])).canonical
    assert outcomes(canonical)[READABLE] is OcrOutcome.UNDECODABLE
    assert {(f.pixel_width, f.pixel_height) for f in canonical.figures} == {(None, None)}
