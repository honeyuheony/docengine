"""docparse 기본 출력(visible_tables=True)의 표 행 판정, 칸 안 1×1 상자 판정, 공용 정리 단계(배치용 표를 문단으로 폄).
규칙의 출처는 3차 대조로 받은 docparse 0.4.0 규칙이고, 추론한 곳은 docs/compat/mapping.md 「선 없는 표」에 적었다."""

import dataclasses
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from docengine.model import Border, CellInfo, Kind, Method
from docengine.model import Element as CanonicalElement
from docparse.document import Element, ElementKind, Table

#: 칸 선을 판정하지 못한 표(ruled=None)를 펴는 빈 칸 비율 하한(docparse 0.4.0 규칙: 50%를 넘으면).
_SPARSE_EMPTY_RATIO = 0.5


@dataclass(frozen=True)
class RowBlock:
    """행 [start, stop). ruled면 표 조각이 되고, 아니면 행마다 문단이나 배치용 틀로 풀린다."""

    start: int
    stop: int
    ruled: bool


def _visible(border: Border) -> bool:
    return border.style != "none"


def _cover_grid(cells: Sequence[CellInfo], rows: int, cols: int) -> list[list[int | None]] | None:
    """칸 자리마다 덮는 칸의 차례. 칸이 격자 밖에 놓이거나 두 칸이 겹치면 None이다."""
    grid: list[list[int | None]] = [[None] * cols for _ in range(rows)]
    for index, cell in enumerate(cells):
        if cell.row < 0 or cell.col < 0 or cell.row + cell.row_span > rows or cell.col + cell.col_span > cols:
            return None
        for row in range(cell.row, cell.row + cell.row_span):
            for col in range(cell.col, cell.col + cell.col_span):
                if grid[row][col] is not None:
                    return None
                grid[row][col] = index
    return grid


def _ruled_rows(cells: Sequence[CellInfo], grid: list[list[int | None]], cols: int) -> list[bool]:
    rows = len(grid)

    def vertical(row: int, x: int) -> bool:
        left = grid[row][x - 1] if x > 0 else None
        right = grid[row][x] if x < cols else None
        if left is not None and left == right:
            return False
        return (left is not None and _visible(cells[left].borders.right)) or (
            right is not None and _visible(cells[right].borders.left)
        )

    def horizontal(y: int, col: int) -> bool:
        above = grid[y - 1][col] if y > 0 else None
        below = grid[y][col] if y < rows else None
        if above is not None and above == below:
            return False
        return (above is not None and _visible(cells[above].borders.bottom)) or (
            below is not None and _visible(cells[below].borders.top)
        )

    def full_width(y: int) -> bool:
        return all(horizontal(y, col) for col in range(cols))

    ruled = []
    for row in range(rows):
        covering = {index for index in grid[row] if index is not None}
        ruled.append(
            any(vertical(row, x) for x in range(cols + 1))
            or (len(covering) >= 2 and full_width(row) and full_width(row + 1))
        )
    return ruled


def row_blocks(cells: Sequence[CellInfo], rows: int, cols: int) -> list[RowBlock] | None:
    """표 행과 선 없는 행의 묶음. 칸이 없거나 격자 밖·겹친 칸이 있으면 None(나누지 않음)이다."""
    grid = _cover_grid(cells, rows, cols) if cells and rows > 0 and cols > 0 else None
    if grid is None:
        return None
    ruled = _ruled_rows(cells, grid, cols)
    # 같은 칸이 덮는 행들은 한 묶음이고, 그 가운데 표 행이 하나라도 있으면 표 행 묶음이다(추론: 조각이 칸을 자르지 않게).
    reach = list(range(1, rows + 1))
    for cell in cells:
        reach[cell.row] = max(reach[cell.row], cell.row + cell.row_span)
    blocks: list[RowBlock] = []
    start = 0
    while start < rows:
        stop = reach[start]
        row = start
        while row < stop:
            stop = max(stop, reach[row])
            row += 1
        block_ruled = any(ruled[start:stop])
        if blocks and blocks[-1].ruled and block_ruled:
            blocks[-1] = RowBlock(blocks[-1].start, stop, True)
        else:
            blocks.append(RowBlock(start, stop, block_ruled))
        start = stop
    return blocks


def _shown_parts(element: CanonicalElement, skip_ocr: bool) -> Iterator[CanonicalElement]:
    """숨긴 요소는 그 아래까지 건너뛰고, skip_ocr면 그림 OCR 요소(method=ocr)도 그 아래까지 건너뛴다."""
    for child in element.children:
        if not child.hidden and not (skip_ocr and child.method is Method.OCR):
            yield child
            yield from _shown_parts(child, skip_ocr)


def is_text_box_table(table: CanonicalElement, *, skip_ocr: bool = False) -> bool:
    """그림·표 없이 글만 담은 1×1 표(docparse 0.4.0 규칙). skip_ocr면 그림 OCR 요소를 세지 않는다(mapping.md 「칸 안 그림 OCR」)."""
    info = table.table
    if info is None or (info.rows, info.cols) != (1, 1):
        return False
    return not any(part.kind in (Kind.TABLE, Kind.PICTURE) for part in _shown_parts(table, skip_ocr))


def _has_filled_header_row(table: Table) -> bool:
    """첫 행을 덮는 칸이 모두 글을 지녔는지. 「글이 찬 머리 행」을 첫 행으로 읽은 것은 추론이다."""
    first = [cell for cell in table.cells if cell.start_row == 0]
    return bool(first) and all(cell.text.strip() for cell in first)


def is_layout_table(table: Table) -> bool:
    """공용 정리 단계가 문단으로 펴는 표: 열이 하나인 표, ruled=False 표, 빈 칸이 많고 글이 찬 머리 행이 없는 ruled=None 표."""
    if table.num_cols == 1 or table.ruled is False:
        return True
    if table.ruled is None and table.cells:
        empty = sum(1 for cell in table.cells if not cell.text.strip())
        return empty / len(table.cells) > _SPARSE_EMPTY_RATIO and not _has_filled_header_row(table)
    return False


def _cell_paragraph_text(text: str) -> str:
    return "\n".join(line.strip() for line in text.split("\n") if line.strip())


def layout_paragraph_texts(table: Table) -> list[str]:
    """행마다 칸 글을 띄어쓰기로 이은 한 문단. 칸 안 줄바꿈은 남겨 각주 줄이 주인 줄 바로 뒤에 붙는다(행 단위·줄 유지는 추론)."""
    ordered = sorted(table.cells, key=lambda cell: (cell.start_row, cell.start_col))
    texts = []
    for row in sorted({cell.start_row for cell in ordered}):
        cell_texts = [_cell_paragraph_text(cell.text) for cell in ordered if cell.start_row == row]
        if text := " ".join(cell_text for cell_text in cell_texts if cell_text):
            texts.append(text)
    return texts


def normalize(elements: Sequence[Element]) -> list[Element]:
    """배치용 표를 문단으로 편다. 펴진 문단은 원래 표의 source_paragraph·쪽을 그대로 지닌다."""
    normalized: list[Element] = []
    for element in elements:
        if element.kind != ElementKind.TABLE or element.table is None or not is_layout_table(element.table):
            normalized.append(element)
            continue
        normalized += [
            dataclasses.replace(element, kind=ElementKind.PARAGRAPH, text=text, table=None)
            for text in layout_paragraph_texts(element.table)
        ]
    return normalized
