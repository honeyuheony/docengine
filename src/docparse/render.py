"""docparse.render. render_text는 요소 목록을 원문 모양의 평문으로 잇는다.
규칙은 회사 출력 비교의 docparse 본문 글 예(요소마다 한 줄, 표는 「| 칸 | 칸 |」 행과 머리 행 뒤 구분 줄)에서 가져왔다."""

from collections.abc import Sequence

from docengine.errors import ParseError
from docengine.model.grid import GridBudget, grid_slots
from docparse.document import Element, ElementKind, Table
from docparse.extractors.select import translate_parse_error

__all__ = ["render_text"]


def _table_rows(table: Table, budget: GridBudget) -> list[str]:
    """병합 칸 글은 시작 칸에만 둔다(병합 칸 표기 규칙 미확인)."""
    spans = ((cell.start_row, cell.start_col, cell.row_span, cell.col_span) for cell in table.cells)
    # 요소 목록은 호출자가 직접 만들 수 있어, num_rows·num_cols 크기의 격자를 만들기 전에 docengine과 같은 기준으로 막는다.
    try:
        budget.add(grid_slots(table.num_rows, table.num_cols, spans), len(table.cells), "표")
    except ParseError as error:
        raise translate_parse_error(error) from error
    grid = [[""] * table.num_cols for _ in range(table.num_rows)]
    for cell in table.cells:
        if cell.start_row < table.num_rows and cell.start_col < table.num_cols:
            grid[cell.start_row][cell.start_col] = " ".join(cell.text.split())
    rows = ["| " + " | ".join(row) + " |" for row in grid]
    # 근거: 2차 대조의 docparse 줄 모양(머리 행 다음 구분 줄, 칸 안 이어진 공백은 하나).
    return rows[:1] + ["|" + " --- |" * table.num_cols] + rows[1:] if rows else rows


def render_text(blocks: list[Element]) -> str:
    if not isinstance(blocks, Sequence):
        raise TypeError(f"render_text는 요소 목록을 받습니다({type(blocks).__name__}를 받았습니다)")
    lines: list[str] = []
    budget = GridBudget()
    for element in blocks:
        if element.kind == ElementKind.TABLE and element.table is not None:
            lines.extend(_table_rows(element.table, budget))
        elif element.text:
            lines.append(element.text)
        if element.caption and element.kind in (ElementKind.TABLE, ElementKind.IMAGE):
            lines.append(element.caption)
    return "\n".join(lines)
