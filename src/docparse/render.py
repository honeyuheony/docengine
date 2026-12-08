"""docparse.render. render_text는 요소 목록을 원문 모양의 평문으로 잇는다.
규칙은 회사 출력 비교의 docparse 본문 글 예(요소마다 한 줄, 표는 「| 칸 | 칸 |」 행과 머리 행 뒤 구분 줄)와 3차 대조 부록 A 2.10에서 가져왔다."""

from collections.abc import Sequence

from docengine.errors import ParseError
from docengine.model.grid import GridBudget, grid_slots
from docparse.document import Element, ElementKind, Table
from docparse.extractors.select import translate_parse_error

__all__ = ["render_text"]

#: 개조식 항목 들여쓰기 한 단계. 깊이마다 빈칸 둘, 이어지는 줄은 둘 더(3차 대조 부록 A 2.10, 회사가 docparse 소스를 읽음).
INDENT = "  "
#: 감싼 개조식 제목의 깊이를 더하지 않는 참고 줄 표지(docparse가 따로 다루는 「※」·* 계열). 추론: 회사 일반 보고 양식의 「*」 줄 하나.
_NOTE_MARKERS = frozenset("※*＊")


def list_depths(blocks: Sequence[Element], *, heading_depth: bool = True) -> list[int | None]:
    """요소마다 개조식 항목의 들여쓰기 깊이. 항목(list_marker와 list_level이 있는 문단)이 아니면 None이다.

    깊이는 list_level - 1에, 참고 줄이 아니면 맨 안쪽부터 이어진 개조식 제목(list_marker가 있는 제목) 수 - 1을 더한다.
    heading_depth가 거짓이면 제목 수를 더하지 않는다(plain 청크: 회사 양식 docparse 청크 글자 수로 측정함, docs/mission/together12.md).
    추론: 회사 양식 세 개의 docparse 표시용 본문에서 들여쓴 네 가지 자리(짝이 있는 6줄)와 들여쓰지 않은 줄을 모두 맞추는 가장 좁은 규칙이다(docs/mission/indent12.md).
    """
    depths: list[int | None] = []
    headings: list[tuple[int, bool]] = []
    for element in blocks:
        if element.kind == ElementKind.HEADING:
            level = element.level if element.level is not None else 1
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, element.list_marker is not None))
            depths.append(None)
            continue
        if element.kind != ElementKind.PARAGRAPH or element.list_marker is None or element.list_level is None:
            depths.append(None)
            continue
        raised = 0
        while raised < len(headings) and headings[-1 - raised][1]:
            raised += 1
        nested = max(raised - 1, 0) if heading_depth and element.list_marker not in _NOTE_MARKERS else 0
        depths.append(max(element.list_level - 1, 0) + nested)
    return depths


def indented_lines(text: str, depth: int, unit: str = INDENT) -> list[str]:
    """첫 줄은 깊이만큼, 이어지는 줄은 한 단계 더 들여쓴다. 빈 줄은 그대로 둔다."""
    first, *rest = text.split("\n")
    return [unit * depth + first, *(unit * (depth + 1) + line if line else line for line in rest)]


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
    for element, depth in zip(blocks, list_depths(blocks), strict=True):
        if element.kind == ElementKind.TABLE and element.table is not None:
            lines.extend(_table_rows(element.table, budget))
        elif element.text:
            lines.extend(indented_lines(element.text, depth) if depth is not None else [element.text])
        if element.caption and element.kind in (ElementKind.TABLE, ElementKind.IMAGE):
            lines.append(element.caption)
    return "\n".join(lines)
