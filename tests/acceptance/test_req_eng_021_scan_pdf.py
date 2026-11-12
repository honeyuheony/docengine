"""REQ-ENG-021·026: 글자층을 못 쓰는 쪽만 OCR 경로로 보내고, OCR을 못 쓰면 경고를 남긴 채 parse가 성공한다."""

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PIL")
pymupdf = pytest.importorskip("pymupdf")

from PIL import Image

from docengine.engines.image.page_model import OcrLine
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard
from docengine.engines.pdf.engine import convert
from docengine.engines.pdf.images import MAX_RENDER_PIXELS, bounded_render_scale
from docengine.engines.pdf.objects import PageObjects
from docengine.engines.pdf.ocr_route import UNUSABLE_SHARE_MAX, OcrSource, text_layer_unusable
from docengine.engines.pdf.text import PageText
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import EngineRole, FontClass, FormatCode, GlyphRun, Method
from docengine.model import Image as ImageItem


class FixedOcr:
    name = "fixed"
    version = "1"

    def __init__(self) -> None:
        self.read_sizes: list[tuple[int, int]] = []

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        self.read_sizes.append(page.size)
        return [OcrLine((100.0, 100.0, 200.0, 140.0), "읽은 글", (100.0, 130.0, 160.0, 180.0), 0.9)]


def digital_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page(width=300, height=400).insert_text((50, 50), "digital text")
    return document.tobytes()


def scan_pdf(*, hidden: bool = False, rotate: bool = False) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
    pixmap.clear_with(200)
    document = pymupdf.open()
    page = document.new_page(width=400 if rotate else 300, height=300 if rotate else 400)
    page.insert_image(page.rect, pixmap=pixmap, keep_proportion=False)
    if hidden:
        page.insert_text((50, 50), "HIDDEN", render_mode=3)
    if rotate:
        page.set_rotation(90)
    return document.tobytes()


def shapes_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page(width=300, height=400).draw_rect((10, 10, 100, 100))
    return document.tobytes()


def runs_of(page_items: tuple[object, ...]) -> list[GlyphRun]:
    return [item for item in page_items if isinstance(item, GlyphRun)]


def page_text_of(text: str) -> PageText:
    run = GlyphRun(
        id="r",
        element="e",
        text=text,
        x=tuple(float(i) for i in range(len(text))),
        baseline_y=0.0,
        font_name="",
        font_class=FontClass.SANS_SERIF,
        size=10.0,
        bold=False,
        italic=False,
        color="#000000",
        width_ratio=100.0,
        letter_spacing=0.0,
    )
    return PageText(runs=[run])


def test_req_eng_021_digital_page_stays_on_text_layer_without_loading_ocr() -> None:
    def must_not_load() -> FixedOcr:
        raise AssertionError("디지털 쪽에서 OCR을 읽었다")

    conversion = convert(digital_pdf(), load_ocr=must_not_load)
    assert [element.method for element in conversion.canonical.document.body] == [Method.RULE]
    assert [info.role for info in conversion.canonical.engine_log.engines] == [EngineRole.MAIN]


def test_req_eng_026_scan_page_gets_invisible_runs_over_a_picture_and_ocr_records() -> None:
    conversion = convert(scan_pdf(), load_ocr=FixedOcr)
    canonical = conversion.canonical
    page = canonical.pages[0]
    assert any(isinstance(item, ImageItem) and item.ref in conversion.images for item in page.items)
    assert all(run.invisible for run in runs_of(page.items)) and runs_of(page.items)
    element = canonical.document.body[0]
    assert (element.method, element.text, element.confidence) == (Method.OCR, "읽은 글", 0.9)
    assert [w.code for w in canonical.warnings if w.page == 1] == [WarningCode.OCR_USED]
    assert EngineRole.OCR in {info.role for info in canonical.engine_log.engines}


def test_req_eng_021_hidden_text_goes_to_ocr_and_stays_out_of_the_document() -> None:
    canonical = convert(scan_pdf(hidden=True), load_ocr=FixedOcr).canonical
    assert "HIDDEN" not in "".join(element.text or "" for element in canonical.document.body)
    assert canonical.warnings[0].code is WarningCode.OCR_USED


def test_req_eng_021_shapes_only_page_keeps_shapes_and_skips_ocr() -> None:
    conversion = convert(shapes_pdf(), load_ocr=FixedOcr)
    assert conversion.canonical.document.body == ()
    assert conversion.canonical.pages[0].items
    assert not conversion.images


def test_req_eng_021_rotated_page_uses_upright_size_and_scales_boxes_to_it() -> None:
    ocr = FixedOcr()
    page = convert(scan_pdf(rotate=True), load_ocr=lambda: ocr).canonical.pages[0]
    assert (page.width, page.height) == (300.0, 400.0)
    assert ocr.read_sizes == [(1250, 1667)]
    assert runs_of(page.items)[0].x[0] == pytest.approx(100.0 * 300 / 1250, abs=0.01)


@pytest.mark.parametrize(
    ("text", "unusable"),
    [
        ("글자층이 맞는 쪽\ue000", False),
        ("가나다\U000f080f\U000f080f", False),
        ("\ufffd\ufffd\ufffd가", True),
        ("\ue000\ue001", True),
    ],
)
def test_req_eng_021_unusable_share_splits_at_the_threshold(text: str, unusable: bool) -> None:
    assert text_layer_unusable(page_text_of(text), PageObjects()) is unusable


def test_req_eng_021_threshold_lies_between_leader_pages_and_broken_pages() -> None:
    assert 0.2 < UNUSABLE_SHARE_MAX < 0.57


def test_req_eng_021_missing_extra_or_model_leaves_scan_with_warning() -> None:
    def extra_absent() -> FixedOcr:
        raise ModuleNotFoundError("No module named 'onnxruntime'", name="onnxruntime")

    def model_absent() -> FixedOcr:
        raise ParseError(ErrorCode.MISSING_COMPONENT, "모델이 없다")

    for load in (extra_absent, model_absent):
        conversion = convert(scan_pdf(), load_ocr=load)
        codes = {w.code for w in conversion.canonical.warnings}
        assert WarningCode.TEXT_LOSS in codes and WarningCode.OCR_USED not in codes
        assert any(isinstance(item, ImageItem) for item in conversion.canonical.pages[0].items)


def test_req_eng_021_ocr_source_loads_once_and_keeps_other_errors() -> None:
    calls: list[int] = []

    def load() -> FixedOcr:
        calls.append(1)
        raise ImportError("없다")

    source = OcrSource(load)
    assert source.get() is None and source.get() is None and calls == [1]

    def broken() -> FixedOcr:
        raise ParseError(ErrorCode.CORRUPT, "다른 오류")

    with pytest.raises(ParseError):
        OcrSource(broken).get()


def test_req_eng_021_time_limit_stops_between_ocr_pages() -> None:
    document = pymupdf.open(stream=scan_pdf(), filetype="pdf")
    document.insert_pdf(pymupdf.open(stream=scan_pdf(), filetype="pdf"))
    ticks = iter([0.0, *[1000.0] * 50])
    guard = LimitGuard(DEFAULT_LIMITS[FormatCode.PDF], clock=lambda: next(ticks))
    ocr = FixedOcr()
    with pytest.raises(ParseError) as caught:
        convert(document.tobytes(), guard=guard, load_ocr=lambda: ocr)
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_021_render_scale_stays_for_normal_pages_and_shrinks_for_huge_ones() -> None:
    assert bounded_render_scale(595, 841, 300 / 72) == 300 / 72
    huge = bounded_render_scale(14400, 14400, 300 / 72)
    assert (14400 * huge) ** 2 == pytest.approx(MAX_RENDER_PIXELS)


def test_req_eng_021_pdf_engine_imports_without_image_extra(tmp_path: Path) -> None:
    (tmp_path / "sitecustomize.py").write_text(
        "import sys\n"
        "class B:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in {'PIL', 'onnxruntime'}:\n"
        "            raise ModuleNotFoundError(name, name=name)\n"
        "sys.meta_path.insert(0, B())\n",
        encoding="utf-8",
    )
    src = Path(__file__).resolve().parents[2] / "src"
    probe = "import docengine.engines.pdf.engine as e; print(e.ENGINE_NAME)"
    done = subprocess.run(
        [sys.executable, "-c", probe],
        env={"PYTHONPATH": f"{tmp_path}:{src}"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.stdout.strip() == "pdfium", done.stderr


def test_req_eng_021_emitted_page_pictures_are_not_kept_in_memory() -> None:
    emitted: list[str] = []
    done = convert(scan_pdf(), load_ocr=FixedOcr, emit_image=lambda ref, data, media_type: emitted.append(ref))
    assert len(emitted) == 1
    assert done.images == {}
