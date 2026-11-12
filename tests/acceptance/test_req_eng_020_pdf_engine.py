"""REQ-ENG-020: 글자·선·그림은 PDFium으로 읽고, PyMuPDF를 포함한 GPL·AGPL 라이브러리를 쓰지 않는다."""

import subprocess
import sys

from docengine.engines import REGISTRY
from docengine.model import FormatCode

_LOADED_MODULES = """
import sys
import docengine.engines.pdf
print(",".join(name for name in ("pypdfium2", "pymupdf", "fitz") if name in sys.modules))
"""


def test_req_eng_020_default_registry_uses_pdfium_as_pdf_main_engine() -> None:
    assert "pdfium" in REGISTRY.main_engine(FormatCode.PDF).name


def test_req_eng_020_pdf_engine_loads_pdfium_and_not_pymupdf() -> None:
    finished = subprocess.run([sys.executable, "-c", _LOADED_MODULES], capture_output=True, text=True, check=True)
    assert finished.stdout.strip() == "pypdfium2"
