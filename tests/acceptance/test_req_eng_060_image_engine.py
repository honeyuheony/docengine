"""REQ-ENG-060·061·026·004: image 엔진. 미리 정해 둔 줄을 돌려주는 가짜 OCR로 정본 변환과 그림 해독만 본다."""

import io
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PIL")
pytest.importorskip("onnxruntime")

from jsonschema import Draft202012Validator
from PIL import Image

from docengine import api
from docengine.engines import DEFAULT_LIMITS, Detection, EngineContext, LimitGuard
from docengine.engines.image.convert import convert
from docengine.engines.image.decode import DEFAULT_DPI, open_image
from docengine.engines.image.ocr import OcrLine
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.link import locate
from docengine.model import (
    Canonical,
    EngineRole,
    FormatCode,
    GlyphRun,
    Method,
    Page,
    from_json,
    invariant_problems,
    to_json,
)
from docengine.model import Image as PageImage
from docengine.view.breakage import document_broken
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import text_layer

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines

    def read_lines(self, page: Image.Image) -> list[OcrLine]:
        return self.lines


def line(top: float, text: str, left: float = 10.0, confidence: float = 0.9) -> OcrLine:
    return OcrLine(
        (left, top, left + 10.0 * len(text), top + 20.0),
        text,
        tuple(left + 10.0 * i for i in range(len(text))),
        confidence,
    )


def encoded(image: Image.Image, kind: str, **options: Any) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=kind, **options)
    return buffer.getvalue()


def converted(data: bytes, lines: list[OcrLine]) -> tuple[Canonical, list[Page], dict[str, tuple[bytes, str]]]:
    pages: list[Page] = []
    images: dict[str, tuple[bytes, str]] = {}
    ctx = EngineContext(
        Detection(FormatCode.IMAGE),
        LimitGuard(DEFAULT_LIMITS[FormatCode.IMAGE]),
        pages.append,
        lambda ref, image, media_type: images.__setitem__(ref, (image, media_type)),
    )
    return convert(data, FixedOcr(lines), ctx, "docengine-image", "1"), pages, images


def png_declaring(width: int, height: int) -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0")) + chunk(b"IEND", b"")


PAGE = Image.new("RGB", (400, 300), "white")
TWO_PARAGRAPHS = [line(100.0, "둘째 문단"), line(10.0, "첫째 줄"), line(32.0, "둘째 줄")]


def test_req_eng_060_lines_become_ocr_paragraphs_top_to_bottom() -> None:
    canonical, pages, _ = converted(encoded(PAGE, "PNG"), TWO_PARAGRAPHS)
    body = canonical.document.body
    assert [element.text for element in body] == ["첫째 줄 둘째 줄", "둘째 문단"]
    assert {element.method for element in body} == {Method.OCR}
    assert body[0].confidence == pytest.approx(0.9)
    assert [len(element.anchors[0].boxes) for element in body] == [2, 1]
    assert len(pages) == canonical.metadata.page_count == 1


def test_req_eng_060_canonical_passes_schema_invariants_and_roundtrip() -> None:
    canonical, pages, _ = converted(encoded(PAGE, "PNG"), TWO_PARAGRAPHS)
    assert invariant_problems(canonical) == []
    text = to_json(canonical)
    Draft202012Validator(SCHEMA).validate(json.loads(text))
    assert from_json(text) == canonical
    assert canonical.pages == tuple(pages)


def test_req_eng_060_warning_and_engine_log_record_ocr() -> None:
    canonical, _, _ = converted(encoded(PAGE, "PNG"), TWO_PARAGRAPHS)
    assert [(w.code, w.page) for w in canonical.warnings] == [(WarningCode.OCR_USED, 1)]
    assert [(e.role, e.name) for e in canonical.engine_log.engines] == [
        (EngineRole.MAIN, "docengine-image"),
        (EngineRole.OCR, "fixed-ocr"),
    ]


def test_req_eng_060_blank_page_has_picture_and_no_elements() -> None:
    canonical, pages, images = converted(encoded(PAGE, "PNG"), [])
    assert canonical.document.body == ()
    assert [type(item) for item in pages[0].items] == [PageImage]
    assert len(images) == 1


def test_req_eng_026_ocr_glyphs_stay_out_of_page_views_but_in_text_layer() -> None:
    canonical, pages, images = converted(encoded(PAGE, "PNG"), TWO_PARAGRAPHS)
    assert all(item.invisible for item in pages[0].items if isinstance(item, GlyphRun))
    svg = page_svg(pages[0], images)
    assert "첫째" not in svg and "<text" not in svg and "<image" in svg
    layer = text_layer(canonical, 1)
    assert "첫째 줄" in layer
    html = page_html(pages[0], images, layer)
    assert 'class="g"' not in html and "@font-face" not in html


def test_req_eng_026_overlapping_invisible_glyphs_are_not_breakage() -> None:
    overlapping = [line(10.0, "가나다라"), line(14.0, "마바사아", left=12.0), line(18.0, "자차카타", left=12.0)]
    canonical, _, _ = converted(encoded(PAGE, "PNG"), overlapping)
    assert not document_broken(canonical.breakage)


def test_req_eng_026_character_range_locates_inside_its_line() -> None:
    canonical, _, _ = converted(encoded(PAGE, "PNG", dpi=(72, 72)), [line(10.0, "가나다라")])
    element = canonical.document.body[0]
    [(page, box)] = locate(canonical, element.id, 1, 3)
    assert page == 1
    assert box == pytest.approx((20.0, 10.0, 40.0, 30.0), abs=0.01)


def test_req_eng_061_each_tiff_frame_becomes_a_page() -> None:
    frames = [Image.new("L", (300, 200 + 100 * index), 255) for index in range(3)]
    data = encoded(frames[0], "TIFF", save_all=True, append_images=frames[1:], dpi=(300, 300))
    canonical, pages, images = converted(data, [line(10.0, "글")])
    assert [page.page for page in pages] == [1, 2, 3]
    assert [page.height for page in pages] == pytest.approx([48.0, 72.0, 96.0])
    assert canonical.metadata.page_count == 3
    assert len(images) == 3
    assert [e.id for e in canonical.document.body] == ["pg1.b0", "pg2.b0", "pg3.b0"]


def test_req_eng_061_exif_rotation_is_applied_to_page_and_stored_picture() -> None:
    picture = Image.new("RGB", (40, 20), "white")
    picture.paste((0, 0, 0), (0, 0, 10, 20))
    exif = Image.Exif()
    exif[0x0112] = 6
    _, pages, images = converted(encoded(picture, "JPEG", quality=95, exif=exif), [])
    assert (pages[0].width, pages[0].height) == pytest.approx((20.0, 40.0))  # Pillow가 JPEG에 72dpi를 적는다
    stored, media_type = next(iter(images.values()))
    assert media_type == "image/png"
    upright = Image.open(io.BytesIO(stored))
    assert upright.size == (20, 40)
    assert upright.convert("L").getpixel((10, 2)) < 50
    assert upright.convert("L").getpixel((10, 35)) > 200


def test_req_eng_061_plain_jpeg_is_stored_unchanged() -> None:
    data = encoded(PAGE, "JPEG")
    _, _, images = converted(data, [])
    assert next(iter(images.values())) == (data, "image/jpeg")


def test_req_eng_061_animation_keeps_first_frame_and_warns() -> None:
    frames = [Image.new("L", (20, 20), shade) for shade in (0, 255)]
    canonical, pages, _ = converted(encoded(frames[0], "GIF", save_all=True, append_images=frames[1:]), [])
    assert len(pages) == 1
    assert WarningCode.RENDER_DEGRADED in {w.code for w in canonical.warnings}


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "TIFF", "BMP", "GIF", "WEBP"])
def test_req_eng_060_every_detected_image_kind_decodes(kind: str) -> None:
    source = PAGE.convert("P") if kind == "GIF" else PAGE
    _, pages, _ = converted(encoded(source.copy(), kind), [])
    assert (pages[0].width, pages[0].height) == pytest.approx((400 * 72 / DEFAULT_DPI, 300 * 72 / DEFAULT_DPI), abs=0.1)


@pytest.mark.parametrize("mode", ["RGBA", "LA", "CMYK", "1", "I;16"])
def test_req_eng_060_other_pixel_modes_become_rgb(mode: str) -> None:
    kind = "JPEG" if mode == "CMYK" else "PNG"
    decoded = next(
        open_image(encoded(PAGE.convert("L").convert(mode), kind), LimitGuard(DEFAULT_LIMITS[FormatCode.IMAGE])).pages
    )
    assert decoded.upright.mode == "RGB"


def test_req_eng_004_declared_pixels_over_limit_stop_before_decoding() -> None:
    with pytest.raises(ParseError) as info:
        converted(png_declaring(40000, 40000), [])
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_004_declared_pixels_between_limit_and_pillow_guard_stop_too() -> None:
    with pytest.raises(ParseError) as info:
        converted(png_declaring(13000, 13000), [])
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_060_truncated_picture_is_corrupt() -> None:
    with pytest.raises(ParseError) as info:
        converted(encoded(Image.effect_noise((200, 200), 50).convert("RGB"), "PNG")[:200], [])
    assert info.value.code is ErrorCode.CORRUPT


def test_req_eng_060_parse_without_model_folder_is_missing_component(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOCENGINE_OCR_MODEL_DIR", raising=False)
    with pytest.raises(ParseError) as info:
        api.parse(encoded(PAGE, "PNG"), "a.png")
    assert info.value.code is ErrorCode.MISSING_COMPONENT
