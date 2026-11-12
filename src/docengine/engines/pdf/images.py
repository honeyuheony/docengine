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


def image_bytes(image: Any, page: Any) -> tuple[bytes, str] | None:
    """그림 객체 원본 화소. 필터가 JPEG 하나면 원본 그대로, 아니면 PNG. 스텐실(색공간 없음)은 None이라 쪽에서 잘라 쓴다."""
    colorspace = _colorspace(image, page)
    if colorspace == pdfium.FPDF_COLORSPACE_UNKNOWN:
        return None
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
