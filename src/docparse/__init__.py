"""docparse 0.4.0 호환 계층(REQ-CMP-001). 이름은 정의서 부록 B를 따르고 동작은 docengine 공개 API에 잇는다(REQ-CMP-008).
이름마다 대응·추측·확인하지 못한 것: docs/compat/mapping.md
"""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from docengine.api import chunk, parse
from docengine.errors import ParseError
from docengine.model import Element, Kind
from docengine.model.traverse import iter_all_elements
from docparse._gap import CONTRACT_SOURCE, unconfirmed_function
from docparse.document import OkfDocument
from docparse.extractors.select import UnknownFormatError, translate_parse_error
from docparse.meta import OUTPUT_VERSION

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


def build_document(source: str | os.PathLike[str]) -> OkfDocument:
    """시그니처는 추측이다(경로 하나). 실패는 DocumentParseError 계열로 옮겨 낸다."""
    try:
        return OkfDocument._from_canonical(parse(Path(source)))
    except ParseError as error:
        raise translate_parse_error(error) from error


def chunk_document(document: OkfDocument) -> list[dict[str, object]]:
    """docengine 청크(14개 필드)를 그대로 돌려준다. docparse 청크 12칸과의 대응은 확인하지 못했다."""
    return chunk(document.canonical)


@dataclass(frozen=True)
class TableGrid:
    """필드는 docengine 표 모델에서 가져온 추측이다. 병합 칸의 글은 차지한 모든 위치에 반복한다."""

    table_id: str
    rows: int
    cols: int
    cells: tuple[tuple[str, ...], ...]


def _descendants(element: Element) -> Iterator[Element]:
    for child in element.children:
        yield child
        yield from _descendants(child)


def _cell_text(cell: Element) -> str:
    return " ".join(part.text for part in (cell, *_descendants(cell)) if part.text)


def _table_grid(table: Element) -> TableGrid:
    rows = table.table.rows if table.table else 0
    cols = table.table.cols if table.table else 0
    grid = [[""] * cols for _ in range(rows)]
    for cell in table.children:
        if cell.cell is None:
            continue
        text = _cell_text(cell)
        for row in range(cell.cell.row, min(rows, cell.cell.row + cell.cell.row_span)):
            for col in range(cell.cell.col, min(cols, cell.cell.col + cell.cell.col_span)):
                grid[row][col] = text
    return TableGrid(table.id, rows, cols, tuple(tuple(row) for row in grid))


def read_table_grid(document: OkfDocument) -> list[TableGrid]:
    """문서의 표를 읽는 차례대로 모두 돌려준다. 입력과 반환 형은 추측이다."""
    tables = (e for e in iter_all_elements(document.canonical.document) if e.kind is Kind.TABLE)
    return [_table_grid(table) for table in tables]


_NEEDED = f"{CONTRACT_SOURCE}, docparse __init__.py가 가져오는 원래 모듈"

extractor_for = unconfirmed_function(
    "docparse.extractor_for", "시그니처, 돌려주는 추출기 객체의 형과 메서드", f"{_NEEDED}, docparse extractors/"
)
read_hwp_view = unconfirmed_function(
    "docparse.read_hwp_view",
    "시그니처, 반환 형(rea 서식 JSON인지 쪽 HTML인지)",
    f"{_NEEDED}, agent-w에서 이 이름을 부르는 곳",
)
write_okf = unconfirmed_function(
    "docparse.write_okf", "시그니처와 OKF 문서 JSON 구조", f"{_NEEDED}, docs/data-format.md"
)
