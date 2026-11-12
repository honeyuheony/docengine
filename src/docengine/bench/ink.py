"""잉크 F1용 래스터화: 정답 PDF 쪽과 엔진 쪽 SVG를 96dpi 회색조로 그려 잉크 화소 표(InkMask)로 바꾼다."""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

import pymupdf as _pymupdf

from docengine.bench.metrics import InkMask

#: pymupdf 함수 다수에 형식 표시가 없어(mypy no-untyped-call) Any로 다룬다.
pymupdf: Any = _pymupdf
#: 16.3 잉크 F1의 해상도.
INK_DPI = 96
#: 쪽 SVG 안에 든 SVG 그림을 PNG로 바꿀 때 긴 변 상한(화소). 크기 없이 viewBox만 큰 SVG(4만 화소 넘음)를 막는다. 검증 안 됨: 96dpi A4 쪽 폭의 두 배쯤으로 정한 값.
EMBEDDED_SVG_MAX_PX = 2000
_DATA_IMAGE = re.compile(rb'href="data:image/([a-z0-9.+-]+);base64,([^"]+)"')


def gray_mask(pixmap: Any) -> InkMask:
    return InkMask.from_gray(bytes(pixmap.samples), pixmap.width, pixmap.height, pixmap.stride)


def pdf_ink_masks(path: Path) -> list[InkMask]:
    with pymupdf.open(path) as document:
        return [gray_mask(page.get_pixmap(dpi=INK_DPI, colorspace=pymupdf.csGRAY, alpha=False)) for page in document]


_GRADIENT = re.compile(rb'<(linear|radial)Gradient[^>]*\bid="([^"]+)"[^>]*>(.*?)</\1Gradient>', re.DOTALL)
_STOP_COLOR = re.compile(rb'stop-color="#([0-9a-fA-F]{6})"')


def flatten_gradients(content: bytes) -> bytes:
    """그러데이션 채우기를 멈춤 색 평균 한 색으로 바꾼다. MuPDF SVG는 url(#그러데이션) 채우기를 검은색으로 그린다."""
    for match in _GRADIENT.finditer(content):
        colors = [bytes.fromhex(color.decode()) for color in _STOP_COLOR.findall(match.group(3))]
        if not colors:
            continue
        mean = bytes(round(sum(color[channel] for color in colors) / len(colors)) for channel in range(3))
        content = content.replace(b"url(#" + match.group(2) + b")", b"#" + mean.hex().encode())
    return content


def svg_for_mupdf(content: bytes) -> bytes:
    """그러데이션을 한 색으로 펴고 data URI 그림을 PNG로 바꾼다. MuPDF는 SVG 안 BMP·SVG data URI 그림을 그리지 않는다(rea-hwp bench breakage)."""

    def as_png(match: re.Match[bytes]) -> bytes:
        if match.group(1) in (b"png", b"jpeg", b"jpg"):
            return match.group(0)
        data = base64.b64decode(match.group(2))
        if match.group(1) == b"svg+xml":
            with pymupdf.open(stream=svg_for_mupdf(data), filetype="svg") as svg:
                zoom = min(1.0, EMBEDDED_SVG_MAX_PX / max(svg[0].rect.width, svg[0].rect.height, 1.0))
                pixmap = svg[0].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=True)
        else:
            pixmap = pymupdf.Pixmap(data)
            if pixmap.colorspace is not None and pixmap.colorspace.n == 4:
                pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
        return b'href="data:image/png;base64,' + base64.b64encode(pixmap.tobytes("png")) + b'"'

    return crop_clipped_images(_DATA_IMAGE.sub(as_png, flatten_gradients(content)))


_RECT_CLIP = re.compile(
    rb'<clipPath id="([^"]+)">\s*(?:'
    rb'<path d="M(?P<x0>-?[0-9.]+) (?P<y0>-?[0-9.]+)H(?P<x1>-?[0-9.]+)V(?P<y1>-?[0-9.]+)H(?P=x0)Z"\s*/>'
    rb'|<rect x="(?P<x>-?[0-9.]+)" y="(?P<y>-?[0-9.]+)" width="(?P<w>[0-9.]+)" height="(?P<h>[0-9.]+)"\s*/>'
    rb")\s*</clipPath>"
)
#: 여는 <g>(스스로 닫는 <g/>는 빼고), 닫는 </g>, <image/>.
_GROUP_OR_IMAGE = re.compile(rb"<g\b(?:[^>]*[^/>])?>|</g>|<image\b[^>]*/>")
_CLIP_REF = re.compile(rb'clip-path="url\(#([^)"]+)\)"')
_ATTR = re.compile(rb'\b(x|y|width|height)="(-?[0-9.]+)"')
_RASTER_HREF = re.compile(rb'href="data:image/(?:png|jpeg|jpg);base64,([^"]+)"')
#: (x0, y0, x1, y1) pt.
_Rect = tuple[float, float, float, float]


def _rect_clips(content: bytes) -> dict[bytes, _Rect]:
    clips: dict[bytes, _Rect] = {}
    for match in _RECT_CLIP.finditer(content):
        if match.group("x") is not None:
            x, y = float(match.group("x")), float(match.group("y"))
            clips[match.group(1)] = (x, y, x + float(match.group("w")), y + float(match.group("h")))
        else:
            x0, y0, x1, y1 = (float(match.group(name)) for name in ("x0", "y0", "x1", "y1"))
            clips[match.group(1)] = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    return clips


def _cropped_image(tag: bytes, clip: _Rect) -> bytes:
    """PNG·JPEG data URI 그림을 clip 사각형과 겹친 화소만 남긴 PNG로 바꾼다. 겹치지 않으면 지운다."""
    attrs = {name: float(value) for name, value in _ATTR.findall(tag)}
    href = _RASTER_HREF.search(tag)
    if (
        href is None
        or not {b"x", b"y", b"width", b"height"} <= attrs.keys()
        or min(attrs[b"width"], attrs[b"height"]) <= 0
    ):
        return tag
    x, y, width, height = attrs[b"x"], attrs[b"y"], attrs[b"width"], attrs[b"height"]
    pixmap = pymupdf.Pixmap(base64.b64decode(href.group(1)))
    if pixmap.colorspace is not None and pixmap.colorspace.n == 4:
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
    scale_x, scale_y = pixmap.width / width, pixmap.height / height
    # 화소 경계로 반올림해 남길 범위를 정하고, 그림 상자도 그 화소 경계에 맞춰 늘림 배율을 그대로 둔다.
    left = max(0, round((clip[0] - x) * scale_x))
    top = max(0, round((clip[1] - y) * scale_y))
    right = min(pixmap.width, round((clip[2] - x) * scale_x))
    bottom = min(pixmap.height, round((clip[3] - y) * scale_y))
    if right <= left or bottom <= top:
        return b""
    if (left, top, right, bottom) == (0, 0, pixmap.width, pixmap.height):
        return tag
    area = pymupdf.IRect(left, top, right, bottom)
    cropped = pymupdf.Pixmap(pixmap.colorspace, area, pixmap.alpha)
    cropped.copy(pixmap, area)
    cropped.set_origin(0, 0)
    png = base64.b64encode(cropped.tobytes("png"))
    box = (x + left / scale_x, y + top / scale_y, (right - left) / scale_x, (bottom - top) / scale_y)
    return b'<image x="%.3f" y="%.3f" width="%.3f" height="%.3f" preserveAspectRatio="none" ' % box + (
        b'href="data:image/png;base64,' + png + b'"/>'
    )


def crop_clipped_images(content: bytes) -> bytes:
    """사각형 clipPath(겹치면 교집합) 안의 PNG·JPEG 그림을 잘린 범위로 바꾼다. MuPDF 1.28.5 SVG는 clip-path를 무시한다."""
    clips = _rect_clips(content)
    if not clips:
        return content
    active: list[_Rect | None] = []

    def replace(match: re.Match[bytes]) -> bytes:
        tag = match.group(0)
        if tag == b"</g>":
            active.pop()
            return tag
        ref = _CLIP_REF.search(tag)
        clip = clips.get(ref.group(1)) if ref is not None else None
        if tag.startswith(b"<g"):
            active.append(clip)
            return tag
        rects = [rect for rect in (*active, clip) if rect is not None]
        if not rects:
            return tag
        bounds = (
            max(r[0] for r in rects), max(r[1] for r in rects), min(r[2] for r in rects), min(r[3] for r in rects)
        )  # fmt: skip
        return _cropped_image(tag, bounds)

    return _GROUP_OR_IMAGE.sub(replace, content)


def svg_ink_mask(path: Path) -> InkMask:
    with pymupdf.open(stream=svg_for_mupdf(path.read_bytes()), filetype="svg") as document:
        return gray_mask(document[0].get_pixmap(dpi=INK_DPI, colorspace=pymupdf.csGRAY, alpha=False))
