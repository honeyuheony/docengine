"""REQ-MOD-003: 문서 모델과 쪽 모델은 형식 엔진의 한 번 호출에서 함께 만들고 원본을 한 번만 연다."""

import io
import os
from pathlib import Path
from typing import Any

import pypdfium2
import pytest
from PIL import Image as PilImage

from docengine.engines import DEFAULT_LIMITS, Detection, EngineContext, LimitGuard
from docengine.engines.hwp import convert as convert_hwp
from docengine.engines.hwp import engine as hwp_engine
from docengine.engines.image import convert as image_convert
from docengine.engines.image.ocr import OcrLine
from docengine.engines.pdf import engine as pdf_engine
from docengine.engines.pdf.engine import convert as convert_pdf
from docengine.model import FormatCode, Page, iter_all_elements

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
HWP = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
PDF = CORPUS / "ref2022/oss/rhwp/143E433F503322BD33.pdf"


def counting(original: Any, opened: list[int]) -> Any:
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        opened.append(1)
        return original(*args, **kwargs)

    return wrapper


def test_req_mod_003_hwp5_opens_the_source_once(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[int] = []
    monkeypatch.setattr(hwp_engine.HwpDocument, "open", counting(hwp_engine.HwpDocument.open, opened))
    canonical = convert_hwp(HWP.read_bytes()).canonical
    assert opened == [1]
    assert canonical.pages
    assert any(e.text for e in iter_all_elements(canonical.document))


def test_req_mod_003_pdf_opens_the_source_once(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[int] = []
    monkeypatch.setattr(pdf_engine.pypdfium2, "PdfDocument", counting(pypdfium2.PdfDocument, opened))
    canonical = convert_pdf(PDF.read_bytes(), load_ocr=OneLineOcr).canonical
    assert opened == [1]
    assert canonical.pages
    assert any(e.text for e in iter_all_elements(canonical.document))


class OneLineOcr:
    name = "one-line-ocr"
    version = "1"

    def read_lines(self, page: PilImage.Image) -> list[OcrLine]:
        return [OcrLine((10.0, 10.0, 40.0, 30.0), "글자", (10.0, 25.0), 0.9)]


def test_req_mod_003_image_opens_the_source_once(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[int] = []
    monkeypatch.setattr(image_convert, "open_image", counting(image_convert.open_image, opened))
    buffer = io.BytesIO()
    PilImage.new("RGB", (100, 60), "white").save(buffer, "PNG")
    pages: list[Page] = []
    ctx = EngineContext(
        Detection(FormatCode.IMAGE), LimitGuard(DEFAULT_LIMITS[FormatCode.IMAGE]), pages.append, lambda *_: None
    )
    canonical = image_convert.convert(buffer.getvalue(), OneLineOcr(), ctx, "docengine-image", "1")
    assert opened == [1]
    assert pages
    assert any(e.text for e in iter_all_elements(canonical.document))
