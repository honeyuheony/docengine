"""PDF 주 엔진(REQ-ENG-020·025)을 MuPDF로 만든 합성 PDF로 확인한다. 말뭉치에 없는 쪽 회전·쪽 원점·폼·안 보이는 글자를 본다."""

import hashlib
import json
import struct
import zlib
from pathlib import Path

import jsonschema
import pymupdf
import pytest

from docengine import api
from docengine.engines.pdf import PdfEngine, convert
from docengine.engines.pdf.images import encode_png
from docengine.engines.pdf.space import Matrix, page_matrix
from docengine.errors import ErrorCode, ParseError
from docengine.model import Fill, GlyphRun, Image, Line, VectorPath, iter_all_elements, iter_draw_items, to_dict

SCHEMA = Path(__file__).resolve().parents[3] / "docs" / "spec" / "canonical.schema.json"


def pdf_with(draw, width: float = 300, height: float = 400, rotate: int = 0) -> bytes:
    document = pymupdf.open()
    page = document.new_page(width=width, height=height)
    draw(page)
    if rotate:
        page.set_rotation(rotate)
    return document.tobytes()


def text_runs(data: bytes) -> list[GlyphRun]:
    pages = convert(data).canonical.pages
    assert pages is not None
    return [item for item in iter_draw_items(pages[0].items) if isinstance(item, GlyphRun)]


def mupdf_origins(data: bytes) -> dict[str, tuple[float, float]]:
    origins: dict[str, tuple[float, float]] = {}
    with pymupdf.open(stream=data, filetype="pdf") as document:
        for block in document[0].get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    for char in span["chars"]:
                        origins.setdefault(char["c"], tuple(char["origin"]))
    return origins


def assert_origins_match(data: bytes) -> None:
    expected = mupdf_origins(data)
    seen = 0
    for run in text_runs(data):
        assert run.size == pytest.approx(12.0, abs=0.01)
        if run.rotation:
            continue
        for char, x in zip(run.text, run.x, strict=True):
            if char in expected:
                assert (x, run.baseline_y) == pytest.approx(expected[char], abs=0.5), char
                seen += 1
    assert seen


@pytest.mark.parametrize(("rotate", "rotation"), [(0, 0), (90, -90), (180, 180), (270, 90)])
def test_rotated_page_glyph_origins_follow_the_rotation_matrix(rotate: int, rotation: int) -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((50, 100), "A", fontsize=12)

    pdf = pdf_with(draw, rotate=rotate)
    canonical = convert(pdf).canonical
    # PyMuPDF get_text는 쪽 회전을 떼고 좌표를 내므로 정답은 회전 행렬로 구한다.
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        rect, expected = document[0].rect, pymupdf.Point(50, 100) * document[0].rotation_matrix
    assert (canonical.pages[0].width, canonical.pages[0].height) == pytest.approx((rect.width, rect.height))
    run = text_runs(pdf)[0]
    assert (run.text, run.x[0], run.baseline_y) == (
        "A",
        pytest.approx(expected.x, abs=0.01),
        pytest.approx(expected.y, abs=0.01),
    )
    assert run.rotation == pytest.approx(rotation)


def test_page_origin_from_cropbox_is_subtracted() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((100, 200), "ABC", fontsize=12)
        page.set_cropbox(pymupdf.Rect(40, 50, 260, 350))

    data = pdf_with(draw)
    canonical = convert(data).canonical
    assert (canonical.pages[0].width, canonical.pages[0].height) == pytest.approx((220, 300))
    assert_origins_match(data)


def test_size_comes_from_the_matrix_when_font_size_is_one() -> None:
    document = pymupdf.open()
    page = document.new_page(width=300, height=400)
    page.insert_text((0, 50), " ", fontname="helv")
    document.update_stream(page.get_contents()[0], b"BT /helv 1 Tf 12 0 0 12 50 100 Tm (ABC) Tj ET")
    runs = text_runs(document.tobytes())
    assert runs[0].size == pytest.approx(12.0, abs=0.01)


def test_subset_prefix_is_removed_from_font_name() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((50, 100), "ABC", fontsize=12, fontname="helv")

    data = pdf_with(draw)
    document = pymupdf.open(stream=data, filetype="pdf")
    font_xref = document[0].get_fonts()[0][0]
    base = document.xref_get_key(font_xref, "BaseFont")[1].lstrip("/")
    document.xref_set_key(font_xref, "BaseFont", f"/ABCDEF+{base}")
    runs = text_runs(document.tobytes())
    assert runs[0].font_name == base


def test_line_rect_and_curve_become_line_fill_and_path() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.draw_line((10, 20), (110, 20), color=(1, 0, 0), width=2)
        page.draw_rect(pymupdf.Rect(20, 40, 120, 90), fill=(0, 0, 1), color=None, width=0)
        page.draw_bezier((30, 120), (60, 100), (90, 140), (120, 120), color=(0, 0, 0))

    pages = convert(pdf_with(draw)).canonical.pages
    items = list(iter_draw_items(pages[0].items))
    line = next(item for item in items if isinstance(item, Line))
    assert (line.start, line.end, line.color, line.width) == ((10, 20), (110, 20), "#ff0000", 2)
    fill = next(item for item in items if isinstance(item, Fill))
    assert (fill.box, fill.paint.color) == ((20, 40, 120, 90), "#0000ff")
    path = next(item for item in items if isinstance(item, VectorPath))
    assert "C" in path.d
    assert set(path.d) <= set("MLCZ0123456789. -")


def test_shape_inside_a_form_is_moved_by_the_form_matrix() -> None:
    inner = pymupdf.open()
    inner_page = inner.new_page(width=100, height=100)
    inner_page.draw_rect(pymupdf.Rect(10, 10, 30, 30), fill=(0, 1, 0), color=None, width=0)
    outer = pymupdf.open()
    page = outer.new_page(width=400, height=400)
    page.show_pdf_page(pymupdf.Rect(100, 100, 300, 300), inner, 0)
    data = outer.tobytes()
    items = list(iter_draw_items(convert(data).canonical.pages[0].items))
    fill = next(item for item in items if isinstance(item, Fill))
    assert fill.box == pytest.approx((120, 120, 160, 160), abs=0.01)


def png_bytes(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = b"".join(b"\0" + bytes(rgb) * width for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def test_image_ref_is_the_sha256_of_the_bytes_and_box_matches() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_image(pymupdf.Rect(50, 60, 150, 110), stream=png_bytes(8, 4, (200, 10, 10)))

    conversion = convert(pdf_with(draw))
    image = next(item for item in iter_draw_items(conversion.canonical.pages[0].items) if isinstance(item, Image))
    assert image.box == pytest.approx((50, 60, 150, 110), abs=0.01)
    data, media_type = conversion.images[image.ref]
    assert hashlib.sha256(data).hexdigest() == image.ref
    assert media_type == "image/png"
    pixmap = pymupdf.Pixmap(data)
    assert (pixmap.width, pixmap.height) == (8, 4)
    assert pixmap.pixel(0, 0)[:3] == (200, 10, 10)


def test_rotated_image_is_cut_from_the_drawn_page() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_image(pymupdf.Rect(50, 60, 150, 110), stream=png_bytes(8, 4, (10, 200, 10)), rotate=90)

    conversion = convert(pdf_with(draw))
    image = next(item for item in iter_draw_items(conversion.canonical.pages[0].items) if isinstance(item, Image))
    assert image.media_type == "image/png"
    assert hashlib.sha256(conversion.images[image.ref][0]).hexdigest() == image.ref


def test_each_line_is_one_paragraph_with_a_full_glyph_map() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((50, 100), "first line", fontsize=12)
        page.insert_text((50, 130), "second line", fontsize=12)

    canonical = convert(pdf_with(draw)).canonical
    elements = list(iter_all_elements(canonical.document))
    assert [element.text for element in elements] == ["first line", "second line"]
    for element in elements:
        assert element.kind.value == "paragraph" and element.method.value == "rule"
        covered = {i for entry in element.glyph_map for i in range(entry.start, entry.end)}
        assert covered == set(range(len(element.text)))
        assert element.anchors[0].page == 1


def test_glyph_entirely_outside_the_page_is_dropped_with_a_warning() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((50, 100), "in", fontsize=12)
        page.insert_text((50, 900), "out", fontsize=12)

    canonical = convert(pdf_with(draw)).canonical
    assert [element.text for element in iter_all_elements(canonical.document)] == ["in"]
    assert any("밖으로" in warning.message for warning in canonical.warnings)


def test_invisible_text_is_not_drawn() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((50, 100), "seen", fontsize=12)
        page.insert_text((50, 130), "hidden", fontsize=12, render_mode=3)

    canonical = convert(pdf_with(draw)).canonical
    assert [element.text for element in iter_all_elements(canonical.document)] == ["seen"]
    assert any("보이지 않는" in warning.message for warning in canonical.warnings)


def test_public_api_result_passes_the_canonical_schema() -> None:
    def draw(page: pymupdf.Page) -> None:
        page.insert_text((50, 100), "schema check", fontsize=12)
        page.draw_line((10, 20), (110, 20))
        page.insert_image(pymupdf.Rect(50, 160, 150, 210), stream=png_bytes(8, 4, (0, 0, 0)))

    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(pdf_with(draw), filename="a.pdf", images=images)
    jsonschema.validate(to_dict(canonical), json.loads(SCHEMA.read_text(encoding="utf-8")))
    assert canonical.metadata.format == "pdf" and canonical.id_stability == "layout"
    assert canonical.metadata.format_version
    assert canonical.engine_log.engines[0].name == PdfEngine.name
    assert images


def test_broken_pdf_is_corrupt_and_encrypted_pdf_needs_the_password() -> None:
    with pytest.raises(ParseError) as info:
        convert(b"%PDF-1.7\n" + bytes(64))
    assert info.value.code is ErrorCode.CORRUPT

    document = pymupdf.open()
    document.new_page().insert_text((50, 100), "secret")
    locked = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="owner")
    with pytest.raises(ParseError) as info:
        convert(locked)
    assert info.value.code is ErrorCode.ENCRYPTED
    with pytest.raises(ParseError) as info:
        convert(locked, "wrong")
    assert info.value.code is ErrorCode.ENCRYPTED
    opened = convert(locked, "pw").canonical
    assert opened.metadata.protection is not None and opened.metadata.protection.encrypted


def test_png_encoder_writes_channels_in_rgb_order() -> None:
    # 2×1 BGR 비트맵: 빨강, 파랑. 줄 끝에 맞춤 바이트가 있어도 무시한다.
    buffer = bytes((0, 0, 255, 255, 0, 0, 9, 9))
    encoded = encode_png(buffer, 2, 1, 8, 2)
    assert encoded is not None
    pixmap = pymupdf.Pixmap(encoded)
    assert pixmap.pixel(0, 0)[:3] == (255, 0, 0)
    assert pixmap.pixel(1, 0)[:3] == (0, 0, 255)
    assert encode_png(b"", 0, 0, 0, 2) is None


def test_page_matrix_maps_page_box_corners() -> None:
    assert page_matrix(10, 20, 110, 220, 0).apply(10, 220) == (0, 0)
    assert page_matrix(10, 20, 110, 220, 90).apply(10, 20) == (0, 0)
    assert page_matrix(10, 20, 110, 220, 180).apply(110, 20) == (0, 0)
    assert page_matrix(10, 20, 110, 220, 270).apply(110, 220) == (0, 0)
    assert Matrix(2, 0, 0, 2, 0, 0).then(Matrix(1, 0, 0, 1, 5, 7)).apply(1, 1) == (7, 9)
