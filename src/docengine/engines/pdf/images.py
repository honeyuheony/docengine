"""그림 객체와 쪽 비트맵을 정본 그림 바이트로 만든다. PNG는 표준 라이브러리 zlib으로 쓴다."""

from __future__ import annotations

import ctypes
import math
import struct
import zlib
from collections.abc import Callable
from typing import Any

import pypdfium2.raw as pdfium  # type: ignore[import-untyped]

#: PDFium 비트맵 형식 → (화소당 바이트, PNG 색 형식, 내보낼 채널 위치).
_FORMATS: dict[int, tuple[int, int, tuple[int, ...]]] = {
    pdfium.FPDFBitmap_Gray: (1, 0, (0,)),
    pdfium.FPDFBitmap_BGR: (3, 2, (2, 1, 0)),
    pdfium.FPDFBitmap_BGRx: (4, 2, (2, 1, 0)),
    pdfium.FPDFBitmap_BGRA: (4, 6, (2, 1, 0, 3)),
}
#: 브라우저가 그대로 그리는 JPEG 색공간. CMYK JPEG는 비트맵으로 풀어 PNG로 만든다.
_JPEG_COLORSPACES = frozenset({pdfium.FPDF_COLORSPACE_DEVICEGRAY, pdfium.FPDF_COLORSPACE_DEVICERGB,
                               pdfium.FPDF_COLORSPACE_CALGRAY, pdfium.FPDF_COLORSPACE_CALRGB,
                               pdfium.FPDF_COLORSPACE_ICCBASED})  # fmt: skip


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def encode_png(buffer: bytes, width: int, height: int, stride: int, bitmap_format: int) -> bytes | None:
    """PDFium 비트맵 바이트를 PNG로 만든다. 모르는 비트맵 형식이면 None이다."""
    layout = _FORMATS.get(bitmap_format)
    if layout is None or width <= 0 or height <= 0:
        return None
    step, color_type, channels = layout
    rows = bytearray()
    for row in range(height):
        start = row * stride
        pixels = buffer[start : start + width * step]
        out = bytearray(width * len(channels))
        for index, channel in enumerate(channels):
            out[index :: len(channels)] = pixels[channel::step]
        rows += b"\0" + out
    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            _chunk(b"IHDR", header),
            _chunk(b"IDAT", zlib.compress(bytes(rows))),
            _chunk(b"IEND", b""),
        )
    )


def _filters(image: Any) -> list[str]:
    names = []
    for index in range(pdfium.FPDFImageObj_GetImageFilterCount(image)):
        size = pdfium.FPDFImageObj_GetImageFilter(image, index, None, 0)
        buffer = ctypes.create_string_buffer(size)
        pdfium.FPDFImageObj_GetImageFilter(image, index, buffer, size)
        names.append(buffer.value.decode("ascii", "replace"))
    return names


def _colorspace(image: Any, page: Any) -> int:
    metadata = pdfium.FPDF_IMAGEOBJ_METADATA()
    if not pdfium.FPDFImageObj_GetImageMetadata(image, page, ctypes.byref(metadata)):
        return int(pdfium.FPDF_COLORSPACE_UNKNOWN)
    return int(metadata.colorspace)


#: 이 값보다 낮은 알파만 투명으로 본다. 측정함: ODL 01030000000198·199·200.pdf 그림의 마지막 열·행에 있는 알파 253·254는
#: PDF 소프트 마스크 자체의 값이다(그린 비트맵의 알파가 소프트 마스크와 화소마다 같다). 그런 거의 불투명한 가장자리만으로는
#: 그림을 RGBA PNG로 바꾸지 않으려고 고른 값이다. 버리는 투명도는 2% 아래다(검증 안 됨: ODL 밖의 문서는 보지 않음).
_TRANSPARENT_BELOW = 250
_Box = tuple[float, float, float, float]


def _rectangle_clip(clip: Any) -> _Box | None:
    """clip 경로가 모두 축과 나란한 사각형이면 그 교집합 상자. 곡선이나 기운 변이 있으면 None이다."""
    boxes: list[_Box] = []
    for path in range(pdfium.FPDFClipPath_CountPaths(clip)):
        xs: set[float] = set()
        ys: set[float] = set()
        for index in range(pdfium.FPDFClipPath_CountPathSegments(clip, path)):
            segment = pdfium.FPDFClipPath_GetPathSegment(clip, path, index)
            if pdfium.FPDFPathSegment_GetType(segment) == pdfium.FPDF_SEGMENT_BEZIERTO:
                return None
            x, y = ctypes.c_float(), ctypes.c_float()
            pdfium.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))
            xs.add(round(x.value, 3))
            ys.add(round(y.value, 3))
        if len(xs) != 2 or len(ys) != 2:
            return None
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    if not boxes:
        return None
    return max(b[0] for b in boxes), max(b[1] for b in boxes), min(b[2] for b in boxes), min(b[3] for b in boxes)


def _clip_widening(clip: Any, matrix: Any) -> tuple[float, float, float, float, float, float] | None:
    """clip 상자를 그림이 쪽에 놓인 상자보다 1pt 넓게 옮기는 행렬. 사각형 clip이 아니면 None이다."""
    box = _rectangle_clip(clip)
    if box is None or box[2] <= box[0] or box[3] <= box[1]:
        return None
    xs = (matrix.e, matrix.e + matrix.a, matrix.e + matrix.c, matrix.e + matrix.a + matrix.c)
    ys = (matrix.f, matrix.f + matrix.b, matrix.f + matrix.d, matrix.f + matrix.b + matrix.d)
    left, bottom, right, top = min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1
    scale_x, scale_y = (right - left) / (box[2] - box[0]), (top - bottom) / (box[3] - box[1])
    return scale_x, 0.0, 0.0, scale_y, left - box[0] * scale_x, bottom - box[1] * scale_y


def _soft_masked_png(image: Any, page: Any, document: Any) -> bytes | None:
    """마스크(/SMask, /Mask)를 입힌 그림을 원본 화소 크기로 그려, 마스크가 투명하게 만든 화소가 있을 때만 RGBA PNG로 준다."""
    width, height = ctypes.c_uint(), ctypes.c_uint()
    if not pdfium.FPDFImageObj_GetImagePixelSize(image, ctypes.byref(width), ctypes.byref(height)):
        return None
    # 쪽 비트맵과 같은 화소 상한을 넘는 그림은 마스크를 입혀 그리지 않고 지금처럼 원본 화소를 쓴다(투명 부분은 잃는다).
    if not 0 < width.value * height.value <= MAX_RENDER_PIXELS:
        return None
    original = pdfium.FS_MATRIX()
    if not pdfium.FPDFPageObj_GetMatrix(image, ctypes.byref(original)):
        return None
    # GetRenderedBitmap은 객체의 clip도 그림에 붙여 적용하므로, clip 밖이 투명해지지 않게 clip을 그림 상자보다 넓게 옮긴다.
    # 곡선 clip은 넓힐 수 없어 마스크를 보지 않는다(측정함: 합성 PDF에서 clip 밖 화소의 알파가 0이 됨).
    clip = pdfium.FPDFPageObj_GetClipPath(image)
    # clip 연산자 밖의 객체도 경로 0개짜리 clip을 받는다.
    clip = clip if clip and pdfium.FPDFClipPath_CountPaths(clip) > 0 else None
    widening = _clip_widening(clip, original) if clip else None
    if clip and widening is None:
        return None
    if widening is not None:
        pdfium.FPDFPageObj_TransformClipPath(image, *widening)
    # GetRenderedBitmap은 객체 행렬 크기로 그리므로 잠시 원본 화소 크기 행렬로 바꿔 해상도를 지킨다. 둘 다 곧바로 되돌린다.
    pdfium.FPDFPageObj_SetMatrix(image, ctypes.byref(pdfium.FS_MATRIX(width.value, 0, 0, height.value, 0, 0)))
    try:
        bitmap = pdfium.FPDFImageObj_GetRenderedBitmap(document, page, image)
    finally:
        pdfium.FPDFPageObj_SetMatrix(image, ctypes.byref(original))
        if widening is not None:
            scale_x, _, _, scale_y, move_x, move_y = widening
            pdfium.FPDFPageObj_TransformClipPath(
                image, 1 / scale_x, 0.0, 0.0, 1 / scale_y, -move_x / scale_x, -move_y / scale_y
            )
    if not bitmap:
        return None
    try:
        drawn_w, drawn_h = pdfium.FPDFBitmap_GetWidth(bitmap), pdfium.FPDFBitmap_GetHeight(bitmap)
        stride, bitmap_format = pdfium.FPDFBitmap_GetStride(bitmap), pdfium.FPDFBitmap_GetFormat(bitmap)
        if bitmap_format != pdfium.FPDFBitmap_BGRA:
            return None
        buffer = ctypes.string_at(pdfium.FPDFBitmap_GetBuffer(bitmap), stride * drawn_h)
        alphas = [buffer[row * stride + 3 : row * stride + drawn_w * 4 : 4] for row in range(drawn_h)]
        if min(min(row) for row in alphas) >= _TRANSPARENT_BELOW:
            return None
        # 그린 알파에는 그리는 쪽의 채움 투명도(/ca)도 곱해진다. PDFium API로는 /SMask 유무도 /ca 값도 읽을 수 없어(측정함),
        # 알파가 모든 화소에서 같을 때 0이면 투명 RGBA PNG로 내고(/ca=0이든 마스크=0이든 보이지 않아 결과가 같다),
        # 255이거나 1~254이면 원본 화소를 낸다. 한계: 1~254 균일 마스크는 /ca와 가를 수 없어 원본으로 나간다
        # (오피스 정답 PDF의 알파 130 균일 마스크 1건은 엔진이 그림으로 꺼내지 않아 영향이 없다).
        if alphas[0][0] != 0 and all(row == alphas[0][:1] * drawn_w for row in alphas):
            return None
        # 측정함: BGRA 비트맵은 알파를 곱하지 않은 색을 준다(pymupdf Pixmap은 읽을 때 곱하므로 그것으로 보면 어둡다).
        return encode_png(buffer, drawn_w, drawn_h, stride, bitmap_format)
    finally:
        pdfium.FPDFBitmap_Destroy(bitmap)


def image_bytes(image: Any, page: Any, document: Any) -> tuple[bytes, str] | None:
    """그림 객체 원본 화소. 마스크가 투명하게 만든 화소가 있으면 RGBA PNG, 필터가 JPEG 하나면 원본 그대로, 아니면 PNG.

    스텐실(색공간 없음)은 None이라 쪽에서 잘라 쓴다.
    """
    colorspace = _colorspace(image, page)
    if colorspace == pdfium.FPDF_COLORSPACE_UNKNOWN:
        return None
    # 소프트 마스크는 JPEG 원본에도 GetBitmap 비트맵에도 없다(LibreOffice가 투명한 PNG를 JPEG + 마스크로 내보낸다).
    masked = _soft_masked_png(image, page, document)
    if masked is not None:
        return masked, "image/png"
    if _filters(image) == ["DCTDecode"] and colorspace in _JPEG_COLORSPACES:
        size = pdfium.FPDFImageObj_GetImageDataRaw(image, None, 0)
        buffer = ctypes.create_string_buffer(size)
        pdfium.FPDFImageObj_GetImageDataRaw(image, buffer, size)
        return buffer.raw, "image/jpeg"
    bitmap = pdfium.FPDFImageObj_GetBitmap(image)
    if not bitmap:
        return None
    try:
        width, height = pdfium.FPDFBitmap_GetWidth(bitmap), pdfium.FPDFBitmap_GetHeight(bitmap)
        stride = pdfium.FPDFBitmap_GetStride(bitmap)
        pointer = pdfium.FPDFBitmap_GetBuffer(bitmap)
        encoded = encode_png(
            ctypes.string_at(pointer, stride * height), width, height, stride, pdfium.FPDFBitmap_GetFormat(bitmap)
        )
    finally:
        pdfium.FPDFBitmap_Destroy(bitmap)
    return (encoded, "image/png") if encoded is not None else None


#: 쪽을 그릴 때의 배율(1pt당 화소). 셰이딩·스텐실 그림을 잘라 낼 때의 해상도다. 검증 안 됨: 144dpi로 정한 값.
RENDER_SCALE = 2.0
#: 쪽 비트맵 화소 상한. A2 300dpi(3,500만 화소)까지는 그대로 그린다. 측정함: 14,400pt 쪽 OCR의 최대 RSS 885MiB.
MAX_RENDER_PIXELS = 40_000_000


def bounded_render_scale(width: float, height: float, wanted: float) -> float:
    return min(wanted, math.sqrt(MAX_RENDER_PIXELS / max(1.0, width * height)))


class PageRaster:
    """PDFium이 그린 쪽 비트맵을 처음 쓸 때 한 번만 만들어, 쪽 좌표 상자를 잘라 PNG로 준다."""

    def __init__(self, render: Callable[..., Any], width: float, height: float) -> None:
        self._render = render
        self._scale = bounded_render_scale(width, height, RENDER_SCALE)
        self._bitmap: Any = None

    def crop(self, box: tuple[float, float, float, float]) -> bytes | None:
        if self._bitmap is None:
            self._bitmap = self._render(scale=self._scale)
        bitmap = self._bitmap
        x0 = max(int(box[0] * self._scale), 0)
        y0 = max(int(box[1] * self._scale), 0)
        x1 = min(int(box[2] * self._scale + 0.999), bitmap.width)
        y1 = min(int(box[3] * self._scale + 0.999), bitmap.height)
        if x1 <= x0 or y1 <= y0:
            return None
        step = _FORMATS[bitmap.format][0]
        whole = bytes(bitmap.buffer)
        rows = b"".join(
            whole[row * bitmap.stride + x0 * step : row * bitmap.stride + x1 * step] for row in range(y0, y1)
        )
        return encode_png(rows, x1 - x0, y1 - y0, (x1 - x0) * step, bitmap.format)
