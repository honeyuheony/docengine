"""글자층을 쓸 수 없는 쪽을 감지해 쪽 그림과 OCR 글로 바꾼다(REQ-ENG-021·026). Pillow·onnxruntime은 그런 쪽을 만났을 때만 읽는다."""

from __future__ import annotations

import hashlib
import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from docengine.engines.image.page_model import PageOcr
from docengine.engines.image.page_tables import page_text_and_tables
from docengine.engines.pdf.images import bounded_render_scale
from docengine.engines.pdf.objects import PageObjects
from docengine.engines.pdf.text import PageText
from docengine.errors import ErrorCode, ParseError
from docengine.model import DECORATION, Element, Image, Page

#: U+FFFD, 제어 문자, 사용자 영역. 글자 코드에 뜻이 없어 글로 쓸 수 없다.
_UNUSABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f�-\U000f0000-\U0010ffff]")
#: 측정함: PDFium 글자층에서 점선 목차 쪽 0.18~0.20, ToUnicode를 지운 Type0 쪽 0.57~0.78, 대응표 없는 HWP3 쪽 1.0.
UNUSABLE_SHARE_MAX = 0.4
#: 측정함: 깨진 쪽 그림과 원본의 밝기 차가 300dpi에서 1.09~1.79, 200dpi에서 4.26~6.80이다.
_OCR_RENDER_SCALE = 300 / 72
#: 측정함: H1 쪽을 MuPDF로 그린 SVG와 스캔 표본의 밝기 차가 PNG는 2.31~6.68, JPEG 품질 95는 0.84~3.17이다.
_JPEG_QUALITY = 95
_JPEG_NO_CHROMA_SUBSAMPLING = 0
MEDIA_TYPE = "image/jpeg"
#: 측정함: 판정 표본과 맞춘 값. 그림 폭이 쪽 폭과 정확히 같으면 MuPDF가 한 열 적게 그려 밝기 차가 1.95에서 4.24로 벌어진다.
_PICTURE_EXTRA_WIDTH_PT = 0.002


def text_layer_unusable(text: PageText, objects: PageObjects) -> bool:
    """글자가 없는 쪽은 그림이나 숨은 글자가 있을 때만 OCR로 보낸다. 빈 쪽과 도형만 있는 쪽은 읽을 글이 없다."""
    letters = "".join("".join(run.text for run in text.runs).split())
    if not letters:
        return text.invisible > 0 or bool(objects.images) or any(kind == "그림" for kind, _ in objects.dropped)
    return len(_UNUSABLE.findall(letters)) / len(letters) > UNUSABLE_SHARE_MAX


def load_onnx_ocr() -> PageOcr:
    from docengine.engines.image.ocr import OnnxPageOcr

    return OnnxPageOcr.from_environment()


class OcrSource:
    """OCR을 처음 필요할 때 한 번만 읽는다. 디지털 PDF는 묶음·모델 유무와 무관하게 결과가 같아야 한다."""

    def __init__(self, load: Callable[[], PageOcr]) -> None:
        self._load = load
        self._loaded = False
        self._ocr: PageOcr | None = None

    def get(self) -> PageOcr | None:
        if not self._loaded:
            self._loaded = True
            try:
                self._ocr = self._load()
            # [image] 묶음이나 모델이 없어도 PDF 주 엔진은 있으므로 parse는 성공하고 쪽마다 경고를 남긴다.
            except ImportError:
                self._ocr = None
            except ParseError as error:
                if error.code is not ErrorCode.MISSING_COMPONENT:
                    raise
        return self._ocr


@dataclass(frozen=True)
class OcrPage:
    page: Page
    elements: list[Element]
    sha256: str
    picture: bytes


def read_page_with_ocr(page: Any, number: int, width: float, height: float, ocr: PageOcr) -> OcrPage:
    bitmap = page.render(scale=bounded_render_scale(width, height, _OCR_RENDER_SCALE))
    # 투명도가 있는 쪽은 BGRA로 그려지는데 OCR 입력은 RGB다.
    upright = bitmap.to_pil().convert("RGB")
    buffer = io.BytesIO()
    upright.save(buffer, format="JPEG", quality=_JPEG_QUALITY, subsampling=_JPEG_NO_CHROMA_SUBSAMPLING)
    picture = buffer.getvalue()
    sha256 = hashlib.sha256(picture).hexdigest()
    width_pt, height_pt = round(width, 3), round(height, 3)

    runs, elements = page_text_and_tables(
        number, upright, width_pt / upright.width, height_pt / upright.height, ocr.read_lines(upright)
    )
    whole_page = Image(DECORATION, (0.0, 0.0, width_pt + _PICTURE_EXTRA_WIDTH_PT, height_pt), sha256, MEDIA_TYPE)
    return OcrPage(Page(number, width_pt, height_pt, (whole_page, *runs)), elements, sha256, picture)
