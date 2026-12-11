"""공개 말뭉치 hwp5 문서로 picture_layout(그림 속 표·제목 나누기)과 ocr_furniture_pictures(머리말·꼬리말 그림 건너뛰기)를 확인한다."""

from pathlib import Path

import pytest
from external_inputs import corpus_root
from PIL import Image as PillowImage

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import convert
from docengine.engines.image.page_model import OcrLine
from docengine.model import Canonical, GlyphRun, Method, OcrOutcome, invariant_problems, iter_all_elements

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
#: 머리말 표 안 그림 둘(LOGO는 72×24pt 이상, SMALL_LOGO는 좁다)이 22쪽마다 그려진다.
HEADER_LOGO = CORPUS / "oss/rhwp/pic-in-head-01.hwp"
LOGO = "s0.p0.c3/p0.c0/r0c0/p0.c0"
SMALL_LOGO = "s0.p0.c3/p0.c0/r0c1/p2.c0"
#: 본문 표 안 그림. 72×24pt 이상이라 OCR 대상이다.
BODY_PICTURES = CORPUS / "oss/rhwp/hwp-img-001.hwp"
READABLE = "s0.p0.c2/r2c0/p0.c0"


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines

    def read_lines(self, picture: PillowImage.Image) -> list[OcrLine]:
        return list(self.lines)


WORD = OcrLine((2.0, 2.0, 42.0, 12.0), "그림속글", (2.0, 12.0, 22.0, 32.0), 0.9)


def outcomes(canonical: Canonical) -> list[tuple[str, OcrOutcome]]:
    return [(f.element, f.text.outcome) for f in canonical.figures]


def ocr_elements(canonical: Canonical) -> list[str]:
    return [e.id for e in iter_all_elements(canonical.document) if e.method is Method.OCR]


def converted(path: Path, **options: bool) -> Canonical:
    return convert(path.read_bytes(), load_ocr=lambda: FixedOcr([WORD]), **options).canonical  # type: ignore[arg-type]


def test_header_logo_is_furniture_skipped_when_furniture_pictures_are_not_read() -> None:
    canonical = converted(HEADER_LOGO, ocr_furniture_pictures=False)
    assert outcomes(canonical) == [(LOGO, OcrOutcome.FURNITURE_SKIPPED), (SMALL_LOGO, OcrOutcome.FURNITURE_SKIPPED)]
    assert ocr_elements(canonical) == []


def test_header_logo_is_read_by_default() -> None:
    canonical = converted(HEADER_LOGO)
    assert outcomes(canonical) == [(LOGO, OcrOutcome.READ), (SMALL_LOGO, OcrOutcome.SMALL)]
    assert ocr_elements(canonical) == [f"{LOGO}/ocr1.0"]


def test_body_picture_is_read_when_furniture_pictures_are_not_read() -> None:
    canonical = converted(BODY_PICTURES, ocr_furniture_pictures=False)
    assert dict(outcomes(canonical))[READABLE] is OcrOutcome.READ


def test_furniture_option_passes_through_the_engine_process() -> None:
    options = EngineOptions(ocr_furniture_pictures=False)
    canonical = run(HEADER_LOGO.read_bytes(), HEADER_LOGO.name, options).result()
    assert outcomes(canonical) == [(LOGO, OcrOutcome.FURNITURE_SKIPPED), (SMALL_LOGO, OcrOutcome.FURNITURE_SKIPPED)]


def test_laid_out_picture_text_of_a_real_picture_keeps_the_canonical_invariants() -> None:
    canonical = converted(BODY_PICTURES, picture_layout=True)
    [read] = [f for f in canonical.figures if f.element == READABLE]
    assert (read.text.outcome, read.text.elements) == (OcrOutcome.READ, (f"{READABLE}/ocr1.0",))
    assert invariant_problems(canonical) == []
    runs = [
        item
        for page in canonical.pages or ()
        for item in page.items
        if isinstance(item, GlyphRun) and item.element.startswith(f"{READABLE}/ocr")
    ]
    left, top, right, bottom = read.shown_box
    assert len(runs) == 1
    assert all(left <= run.x[0] <= right and top <= run.baseline_y <= bottom for run in runs)
