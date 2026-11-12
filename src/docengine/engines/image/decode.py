"""그림 파일을 바로 선 쪽 그림으로 푼다(REQ-ENG-004·061). 큰 값을 선언한 그림은 화소를 풀기 전에 멈춘다."""

from __future__ import annotations

import hashlib
import io
import warnings
from collections.abc import Iterator
from dataclasses import dataclass

import numpy
from PIL import Image, ImageOps, UnidentifiedImageError

from docengine.engines.limits import LimitGuard
from docengine.errors import ErrorCode, ParseError

#: 검증 안 됨: A0 300dpi(약 1.4억 화소)가 들어가도록 정한 값. 풀린 RGB 450MB로 TH-61(RSS 2GiB) 안이다.
MAX_PIXELS = 150_000_000
_RGB_BYTES = 3
#: 해상도 정보가 없거나 믿을 수 없으면 CSS 기준 화소로 본다. 추측한 값이며 쪽 크기 표시만 바꾼다.
DEFAULT_DPI = 96.0
#: 검증 안 됨: 이보다 작은 값은 잘못 적힌 해상도로 본다.
_MIN_DPI = 10.0
_POINTS_PER_INCH = 72.0
_EXIF_ORIENTATION = 0x0112
_WHITE = (255, 255, 255)
_REUSABLE_MEDIA_TYPES = {"PNG": "image/png", "JPEG": "image/jpeg"}
_DECODE_ERRORS = (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError, IndexError)


@dataclass(frozen=True)
class DecodedPage:
    #: EXIF 회전을 적용한 8비트 RGB. OCR 입력이다.
    upright: Image.Image
    #: 쪽 그림으로 저장할 바이트. 화면에 upright와 같게 보인다.
    stored: bytes
    media_type: str
    sha256: str
    width_pt: float
    height_pt: float


@dataclass(frozen=True)
class DecodedImage:
    pages: Iterator[DecodedPage]
    #: 첫 장만 쪽으로 만들고 버린 장 수. 움직이는 GIF·WebP·APNG에서 생긴다.
    dropped_frames: int


def open_image(data: bytes, guard: LimitGuard) -> DecodedImage:
    with warnings.catch_warnings():
        # 상한은 MAX_PIXELS가 정하므로 Pillow의 폭탄 경고는 끈다. 2배를 넘는 값은 Pillow가 오류로 올린다.
        warnings.simplefilter("ignore", Image.DecompressionBombWarning)
        try:
            source = Image.open(io.BytesIO(data))
            frames = getattr(source, "n_frames", 1)
        except Image.DecompressionBombError as error:
            raise _too_many_pixels() from error
        except _DECODE_ERRORS as error:
            raise ParseError(ErrorCode.CORRUPT, f"그림을 읽지 못했다: {type(error).__name__}: {error}") from error
    if source.format == "TIFF":
        return DecodedImage(_pages(source, frames, guard, None), 0)
    reusable = data if frames == 1 and source.format in _REUSABLE_MEDIA_TYPES else None
    return DecodedImage(_pages(source, 1, guard, reusable), frames - 1)


def _too_many_pixels() -> ParseError:
    return ParseError(ErrorCode.LIMIT_EXCEEDED, f"그림의 화소 수가 상한 {MAX_PIXELS}을 넘었다")


def _pages(source: Image.Image, frames: int, guard: LimitGuard, reusable: bytes | None) -> Iterator[DecodedPage]:
    for number in range(frames):
        try:
            source.seek(number)
            width, height = source.size
            if width * height > MAX_PIXELS:
                raise _too_many_pixels()
            guard.add_expanded(width * height * _RGB_BYTES)
            yield _decoded_page(source, reusable)
        except Image.DecompressionBombError as error:
            raise _too_many_pixels() from error
        except _DECODE_ERRORS as error:
            raise ParseError(
                ErrorCode.CORRUPT, f"{number + 1}장을 풀지 못했다: {type(error).__name__}: {error}"
            ) from error
        guard.check_time()


def _decoded_page(frame: Image.Image, reusable: bytes | None) -> DecodedPage:
    frame.load()
    orientation = frame.getexif().get(_EXIF_ORIENTATION, 1)
    upright = _to_rgb(ImageOps.exif_transpose(frame))
    # JPEG은 다시 인코딩하면 화질이 떨어지므로 그대로 둔다. CMYK JPEG은 브라우저마다 색이 달라 PNG로 바꾼다.
    keep_source = reusable is not None and orientation == 1 and (frame.format == "PNG" or frame.mode in ("L", "RGB"))
    stored = reusable if keep_source and reusable is not None else _png(upright)
    media_type = _REUSABLE_MEDIA_TYPES[frame.format or ""] if keep_source else "image/png"
    x_dpi, y_dpi = _resolution(frame)
    if upright.size != frame.size:
        x_dpi, y_dpi = y_dpi, x_dpi
    return DecodedPage(
        upright,
        stored,
        media_type,
        hashlib.sha256(stored).hexdigest(),
        round(upright.width / x_dpi * _POINTS_PER_INCH, 3),
        round(upright.height / y_dpi * _POINTS_PER_INCH, 3),
    )


def _to_rgb(frame: Image.Image) -> Image.Image:
    if frame.mode in ("I", "F") or frame.mode.startswith("I;"):
        return _high_depth_to_rgb(frame)
    if frame.mode == "RGB":
        return frame.copy()
    if frame.mode in ("RGBA", "LA", "PA") or "transparency" in frame.info:
        rgba = frame.convert("RGBA")
        flattened = Image.new("RGB", rgba.size, _WHITE)
        flattened.paste(rgba, mask=rgba.getchannel("A"))
        return flattened
    return frame.convert("RGB")


def _high_depth_to_rgb(frame: Image.Image) -> Image.Image:
    """16비트·실수 화소를 그 그림의 최솟값~최댓값으로 8비트에 펼친다."""
    values = numpy.asarray(frame, dtype=numpy.float64)
    low, high = float(values.min()), float(values.max())
    scale = 255.0 / (high - low) if high > low else 0.0
    return Image.fromarray(((values - low) * scale).astype(numpy.uint8)).convert("RGB")


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _resolution(frame: Image.Image) -> tuple[float, float]:
    declared = frame.info.get("dpi")
    if declared is None:
        return DEFAULT_DPI, DEFAULT_DPI
    x_dpi, y_dpi = float(declared[0]), float(declared[1])
    if x_dpi < _MIN_DPI or y_dpi < _MIN_DPI:
        return DEFAULT_DPI, DEFAULT_DPI
    return x_dpi, y_dpi
