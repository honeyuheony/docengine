"""시트 형식(xlsx·ods)의 값 있는 칸을 격자 모델과 표 하나인 문서 모델로 옮긴다(REQ-MOD-044)."""

import re
from dataclasses import dataclass
from typing import Protocol

from docengine.engines.limits import LimitGuard
from docengine.model import (
    Border,
    Borders,
    CellInfo,
    ColumnWidth,
    Element,
    GridAnchor,
    GridCell,
    Kind,
    Method,
    RowHeight,
    Sheet,
    TableInfo,
    address,
)

_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
_MERGE_RANGE = re.compile(r"\$?([A-Za-z]{1,3})\$?([1-9][0-9]*)(?::\$?([A-Za-z]{1,3})\$?([1-9][0-9]*))?")


class SheetData(Protocol):
    """first_row~last_col은 값이 있는 칸을 감싸는 범위이고, 0부터 센다."""

    cells: dict[tuple[int, int], GridCell]
    merges: list[str]
    row_heights: list[RowHeight]
    frozen_rows: int
    frozen_cols: int
    first_row: int
    first_col: int
    last_row: int
    last_col: int

    def sorted_col_widths(self) -> tuple[ColumnWidth, ...]: ...


def grid_sheet(name: str, sheet: SheetData) -> Sheet:
    return Sheet(
        name=name,
        cells=tuple(sheet.cells[position] for position in sorted(sheet.cells)),
        merges=tuple(sheet.merges),
        col_widths=sheet.sorted_col_widths(),
        row_heights=tuple(sheet.row_heights),
        frozen_rows=sheet.frozen_rows,
        frozen_cols=sheet.frozen_cols,
    )


def sheet_element(name: str, hidden: bool, sheet: SheetData, guard: LimitGuard) -> Element:
    children = (_table_element(name, sheet, guard),) if sheet.cells else ()
    return Element(
        id=name,
        kind=Kind.SHEET,
        source_address=name,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        hidden=hidden,
        children=children,
    )


@dataclass(frozen=True)
class _MergedSpan:
    rows: int
    cols: int


def _clipped_merge(merge: str, sheet: SheetData) -> tuple[int, int, int, int] | None:
    """병합 범위를 값이 있는 범위 안으로 자른다. 칸 하나 이하로 줄면 병합이 아니다."""
    match = _MERGE_RANGE.fullmatch(merge)
    if match is None or match.group(3) is None:
        return None
    top = max(int(match.group(2)) - 1, sheet.first_row)
    bottom = min(int(match.group(4)) - 1, sheet.last_row)
    left = max(address.column_index(match.group(1)), sheet.first_col)
    right = min(address.column_index(match.group(3)), sheet.last_col)
    if top > bottom or left > right or (top == bottom and left == right):
        return None
    return top, left, bottom, right


def _merged_spans(
    sheet: SheetData, guard: LimitGuard
) -> tuple[dict[tuple[int, int], _MergedSpan], set[tuple[int, int]]]:
    """(왼쪽 위 칸 → 병합 크기, 덮인 칸)을 돌려준다. 겹치는 병합은 앞의 것만 문서 모델에 남겨 표 불변식을 지킨다."""
    spans: dict[tuple[int, int], _MergedSpan] = {}
    covered: set[tuple[int, int]] = set()
    for merge in sheet.merges:
        guard.check_time()
        clipped = _clipped_merge(merge, sheet)
        if clipped is None:
            continue
        top, left, bottom, right = clipped
        slots = {(row, col) for row in range(top, bottom + 1) for col in range(left, right + 1)}
        if slots & covered or any(slot in spans for slot in slots):
            continue
        spans[(top, left)] = _MergedSpan(bottom - top + 1, right - left + 1)
        slots.discard((top, left))
        covered |= slots
    return spans, covered


def _table_element(sheet_name: str, sheet: SheetData, guard: LimitGuard) -> Element:
    first_ref = address.cell_ref(sheet.first_row, sheet.first_col)
    last_ref = address.cell_ref(sheet.last_row, sheet.last_col)
    table_address = address.sheet_range(sheet_name, first_ref, last_ref)
    spans, covered = _merged_spans(sheet, guard)
    children: list[Element] = []
    for row in range(sheet.first_row, sheet.last_row + 1):
        guard.check_time()
        for col in range(sheet.first_col, sheet.last_col + 1):
            if (row, col) not in covered:
                children.append(_cell_element(sheet_name, sheet, row, col, spans.get((row, col))))
    return Element(
        id=table_address,
        kind=Kind.TABLE,
        source_address=table_address,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        table=TableInfo(rows=sheet.last_row - sheet.first_row + 1, cols=sheet.last_col - sheet.first_col + 1),
        children=tuple(children),
    )


def _cell_element(sheet_name: str, sheet: SheetData, row: int, col: int, span: _MergedSpan | None) -> Element:
    ref = address.cell_ref(row, col)
    cell_address = address.sheet_cell(sheet_name, ref)
    grid_cell = sheet.cells.get((row, col))
    row_span = span.rows if span else 1
    col_span = span.cols if span else 1
    anchor_cells = ref if span is None else f"{ref}:{address.cell_ref(row + row_span - 1, col + col_span - 1)}"
    return Element(
        id=cell_address,
        kind=Kind.TABLE_CELL,
        source_address=cell_address,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        text=grid_cell.display if grid_cell else "",
        cell=CellInfo(
            row=row - sheet.first_row,
            col=col - sheet.first_col,
            row_span=row_span,
            col_span=col_span,
            header=False,
            borders=_NO_BORDERS,
        ),
        grid_anchor=GridAnchor(sheet=sheet_name, cells=anchor_cells),
    )
