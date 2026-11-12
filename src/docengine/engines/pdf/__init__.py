"""PDF 주 엔진(REQ-ENG-020·025). pypdfium2를 import하는 곳은 이 패키지뿐이다.

image 엔진이 PDFium 없이 tables 모듈의 격자 규칙을 쓰므로 engine 모듈은 처음 부를 때 읽는다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from docengine.engines.pdf.engine import Conversion, PdfEngine, convert

__all__ = ["Conversion", "PdfEngine", "convert"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from docengine.engines.pdf import engine

        return getattr(engine, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
