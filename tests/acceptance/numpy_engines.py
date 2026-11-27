"""엔진 프로세스가 상한을 건 뒤 numpy를 처음 import하는 시험 엔진. spawn 자식이 이 모듈을 import하므로 머리에서 numpy를 들이지 않는다.

numpy를 들이는 모듈(test_req_eng_030_ocr 등)을 여기서 import하면 시험이 고치기 전 코드에서도 통과한다.
"""

import sys
from dataclasses import replace

from test_req_eng_001_engine_interface import canonical_of

from docengine.engines import Engine, EngineContext, EngineOptions
from docengine.model import Canonical, FormatCode


class NumpyImportingEngine(Engine):
    """엔진 프로세스가 상한을 건 뒤에 numpy를 처음 import한다(OCR·그림 경로와 같은 꼴)."""

    name = "numpy-importing"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        if "numpy" in sys.modules:
            raise RuntimeError("상한을 걸기 전에 numpy가 이미 import됐다")
        import numpy

        canonical = canonical_of(self.name, FormatCode.PDF, ())
        return replace(canonical, metadata=replace(canonical.metadata, title=str(int(numpy.arange(1000).sum()))))
