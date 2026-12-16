import base64
import struct
import zlib

import pytest

from docengine.engines.hwp import pages
from docengine.engines.hwp.pages import DocumentCache, convert_page
from docengine.engines.hwp_layout.scene import Glyph as SceneGlyph
from docengine.engines.hwp_layout.scene import Image as SceneImage
from docengine.engines.hwp_layout.scene import Page as ScenePage

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
HREF = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")


def scene(number: int) -> ScenePage:
    return ScenePage(
        width=59528,
        height=84188,
        number=number,
        items=[
            SceneImage(1000, 1000, 2000, 2000, HREF),
            SceneGlyph("가", 1000, 5000, 1000, "함초롬바탕"),
            SceneGlyph("가", 2000, 5000, 1000, "함초롬바탕"),
        ],
    )


def no_element(_: str) -> None:
    return None


def test_shared_cache_decodes_each_picture_and_glyph_text_once(monkeypatch: pytest.MonkeyPatch) -> None:
    decoded: list[str] = []
    shown: list[str] = []
    real_bytes, real_display = pages._image_bytes, pages.glyph_display

    def counting_bytes(href: str) -> tuple[bytes, str] | None:
        decoded.append(href)
        return real_bytes(href)

    def counting_display(glyph: SceneGlyph, equation_fallback: bool = False) -> tuple[str, str]:
        shown.append(glyph.char)
        return real_display(glyph, equation_fallback)

    monkeypatch.setattr(pages, "_image_bytes", counting_bytes)
    monkeypatch.setattr(pages, "glyph_display", counting_display)
    cache = DocumentCache()
    converted = [convert_page(scene(number), no_element, no_element, cache) for number in (1, 2, 3)]
    assert decoded == [HREF]
    assert shown == ["가"]
    assert all(page.images == converted[0].images for page in converted)


def test_shared_cache_gives_the_same_pages_as_fresh_conversion() -> None:
    cache = DocumentCache()
    for number in (1, 2):
        cached = convert_page(scene(number), no_element, no_element, cache)
        fresh = convert_page(scene(number), no_element, no_element)
        assert cached.page == fresh.page
        assert cached.images == fresh.images
        assert cached.dropped == fresh.dropped


def png(red: int, green: int, blue: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(bytes((0, red, green, blue)))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def href(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def single_item_scene(number: int, item: SceneImage | SceneGlyph) -> ScenePage:
    return ScenePage(width=59528, height=84188, number=number, items=[item])


def test_shared_cache_keeps_pictures_with_a_common_href_prefix_apart() -> None:
    red, blue = href(png(255, 0, 0)), href(png(0, 0, 255))
    assert red != blue and red[:40] == blue[:40]
    scenes = [
        single_item_scene(number, SceneImage(1000, 1000, 2000, 2000, link)) for number, link in ((1, red), (2, blue))
    ]
    cache = DocumentCache()
    cached = [convert_page(page, no_element, no_element, cache) for page in scenes]
    fresh = [convert_page(page, no_element, no_element) for page in scenes]
    assert [page.page for page in cached] == [page.page for page in fresh]
    assert [page.images for page in cached] == [page.images for page in fresh]
    assert cached[0].images != cached[1].images


def test_shared_cache_draws_the_same_char_per_font() -> None:
    fonts = ("함초롬바탕", "Symbol")
    scenes = [
        single_item_scene(number, SceneGlyph("a", 1000, 5000, 1000, font)) for number, font in enumerate(fonts, 1)
    ]
    cache = DocumentCache()
    cached = [convert_page(page, no_element, no_element, cache).page for page in scenes]
    fresh = [convert_page(page, no_element, no_element).page for page in scenes]
    assert cached == fresh
    assert cached[0].items != cached[1].items
