import base64
from pathlib import Path

import pymupdf

from docengine.bench import ink


def png(alpha: int, gray: int) -> bytes:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), 1)
    pixmap.set_rect(pixmap.irect, (gray, gray, gray, alpha))
    return bytes(pixmap.tobytes("png"))


def page_svg(path: Path, image: bytes, mime: str) -> Path:
    href = f"data:{mime};base64,{base64.b64encode(image).decode()}"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="20pt" height="20pt" viewBox="0 0 20 20">'
        '<rect width="20" height="20" fill="#ffffff"/>'
        f'<image x="0" y="0" width="20" height="20" preserveAspectRatio="none" href="{href}"/></svg>',
        encoding="utf-8",
    )
    return path


def test_transparent_png_in_page_svg_leaves_no_ink(tmp_path: Path) -> None:
    mask = ink.svg_ink_mask(page_svg(tmp_path / "p.svg", png(alpha=0, gray=0), "image/png"))
    assert sum(mask.pixels) == 0


def test_opaque_black_png_in_page_svg_is_all_ink(tmp_path: Path) -> None:
    mask = ink.svg_ink_mask(page_svg(tmp_path / "p.svg", png(alpha=255, gray=0), "image/png"))
    assert sum(mask.pixels) == mask.width * mask.height


def test_nested_svg_with_huge_viewbox_and_no_size_is_drawn(tmp_path: Path) -> None:
    nested = (
        b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 44689 18484" preserveAspectRatio="none">'
        b'<rect width="44689" height="18484" fill="#000000"/></svg>'
    )
    mask = ink.svg_ink_mask(page_svg(tmp_path / "p.svg", nested, "image/svg+xml"))
    assert sum(mask.pixels) > 0.9 * mask.width * mask.height


def gradient_svg(first: str, second: str) -> bytes:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" preserveAspectRatio="none"><defs>'
        f'<linearGradient id="g" gradientTransform="rotate(90 0.5 0.5)"><stop offset="0" stop-color="{first}"/>'
        f'<stop offset="1" stop-color="{second}"/></linearGradient></defs>'
        '<path d="M0 0L1000 0L1000 1000L0 1000Z" fill="url(#g)"/></svg>'
    ).encode()


def test_light_gradient_fill_in_nested_svg_is_not_ink(tmp_path: Path) -> None:
    nested = gradient_svg("#fde2fd", "#f1f1f1")
    mask = ink.svg_ink_mask(page_svg(tmp_path / "p.svg", nested, "image/svg+xml"))
    assert sum(mask.pixels) == 0


def test_dark_gradient_fill_in_nested_svg_is_ink(tmp_path: Path) -> None:
    nested = gradient_svg("#000000", "#202020")
    mask = ink.svg_ink_mask(page_svg(tmp_path / "p.svg", nested, "image/svg+xml"))
    assert sum(mask.pixels) > 0.9 * mask.width * mask.height


def page_of(tmp_path: Path, body: str) -> Path:
    path = tmp_path / f"p{len(list(tmp_path.iterdir()))}.svg"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="40pt" height="40pt" viewBox="0 0 40 40">'
        f'<rect width="40" height="40" fill="#ffffff"/>{body}</svg>',
        encoding="utf-8",
    )
    return path


def black_image(x: int, y: int, width: int, height: int, kind: str = "png") -> str:
    # 1pt당 1화소인 검은 그림이다.
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), 0)
    pixmap.set_rect(pixmap.irect, (0, 0, 0))
    href = f"data:image/{kind};base64,{base64.b64encode(pixmap.tobytes(kind)).decode()}"
    return f'<image x="{x}" y="{y}" width="{width}" height="{height}" preserveAspectRatio="none" href="{href}"/>'


IMAGE = black_image(0, 0, 40, 40)


def clipped_image(tmp_path: Path, clip: str, image: str = IMAGE) -> Path:
    return page_of(tmp_path, f'<clipPath id="c1">{clip}</clipPath><g clip-path="url(#c1)">{image}</g>')


def test_image_in_rectangular_clip_path_inks_only_the_clipped_part(tmp_path: Path) -> None:
    clipped = ink.svg_ink_mask(clipped_image(tmp_path, '<path d="M10 10H30V30H10Z"/>'))
    assert clipped == ink.svg_ink_mask(page_of(tmp_path, black_image(10, 10, 20, 20)))


def test_image_in_rect_element_clip_path_inks_only_the_clipped_part(tmp_path: Path) -> None:
    clipped = ink.svg_ink_mask(clipped_image(tmp_path, '<rect x="5" y="20" width="10" height="15"/>'))
    assert clipped == ink.svg_ink_mask(page_of(tmp_path, black_image(5, 20, 10, 15)))


def test_image_in_non_rectangular_clip_path_is_left_whole(tmp_path: Path) -> None:
    clipped = ink.svg_ink_mask(clipped_image(tmp_path, '<path d="M10 10L30 10L20 30Z"/>'))
    assert clipped == ink.svg_ink_mask(page_of(tmp_path, IMAGE))


def test_jpeg_in_rectangular_clip_path_inks_only_the_clipped_part(tmp_path: Path) -> None:
    jpeg = black_image(0, 0, 40, 40, "jpeg")
    clipped = ink.svg_ink_mask(clipped_image(tmp_path, '<path d="M10 10H30V30H10Z"/>', jpeg))
    assert clipped == ink.svg_ink_mask(page_of(tmp_path, black_image(10, 10, 20, 20)))
