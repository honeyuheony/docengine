"""REQ-ENG-008의 PDF 부분: ocr_images가 그림 속 글 OCR을 켜고 끈다."""

import os
from pathlib import Path
from typing import Any

import pytest

from docengine.engines.pdf.engine import convert

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/nonexistent"))
PDF_WITH_PICTURES = CORPUS / "ref2022/oss/rhwp/143E433F503322BD33.pdf"


def ocr_must_not_load() -> Any:
    raise AssertionError("ocr_images가 꺼졌는데 OCR을 불렀다")


def test_req_eng_008_pdf_ocr_images_off_never_loads_ocr() -> None:
    canonical = convert(PDF_WITH_PICTURES.read_bytes(), load_ocr=ocr_must_not_load, ocr_images=False).canonical
    assert canonical.pages


def test_req_eng_008_pdf_ocr_images_on_loads_ocr_for_pictures() -> None:
    with pytest.raises(AssertionError, match="OCR을 불렀다"):
        convert(PDF_WITH_PICTURES.read_bytes(), load_ocr=ocr_must_not_load)
