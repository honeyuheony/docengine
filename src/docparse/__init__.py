"""docparse 0.4.0 호환 계층(REQ-CMP-001). 이름·시그니처는 docparse 0.4.0 계약 JSON을 따르고 동작은 docengine에 잇는다
(REQ-CMP-008). 이름마다 대응·추론·확인하지 못한 것: docs/compat/mapping.md"""

# engine_version은 docparse 0.4.0에 없는 이름이라 __all__에 넣지 않는다.
from docparse._distribution import engine_version as engine_version
from docparse._distribution import register
from docparse.assemble import TableGrid, build_document, read_hwp_view, read_table_grid
from docparse.chunk.merge import chunk_document
from docparse.chunk.okf import write_okf
from docparse.extractors.select import UnknownFormatError, extractor_for
from docparse.meta import OUTPUT_VERSION

register()

__all__ = [
    "OUTPUT_VERSION",
    "TableGrid",
    "UnknownFormatError",
    "build_document",
    "chunk_document",
    "extractor_for",
    "read_hwp_view",
    "read_table_grid",
    "write_okf",
]
