"""표 격자 기준: 파일이나 정본에 적힌 표 크기를 실제 칸 수와 비교해, 격자를 만들기 전에 LIMIT_EXCEEDED를 올린다(REQ-ENG-004)."""

from collections.abc import Iterable, Iterator

from docengine.errors import ErrorCode, ParseError
from docengine.model.types import Document, Element, Kind

#: 값의 근거(측정함)는 docengine/engines/limits.py의 「표 격자 기준」 주석과 docs/mission/table-guard.md에 있다.
GRID_SLOTS_PER_CELL = 16
GRID_SLOTS_SLACK = 1 << 16
MAX_GRID_SLOTS = 4_000_000
MAX_GRID_TEXT = 32_000_000


def grid_slots(rows: int, cols: int, spans: Iterable[tuple[int, int, int, int]]) -> int:
    """(행, 열, 행 병합, 열 병합) 칸이 격자 밖으로 나가면 그 끝까지 넓힌 자리 수와 병합 넓이 합 가운데 큰 값."""
    bottom, right, covered = rows, cols, 0
    for row, col, row_span, col_span in spans:
        bottom = max(bottom, row + row_span)
        right = max(right, col + col_span)
        covered += max(row_span, 0) * max(col_span, 0)
    return max(bottom * right, covered)


class GridBudget:
    """문서 하나에서 만들 표 격자 자리를 세고, 기준을 넘으면 LIMIT_EXCEEDED를 올린다."""

    def __init__(self) -> None:
        self.slots = 0
        self.text = 0

    def add(self, slots: int, cells: int, what: str) -> None:
        allowed = GRID_SLOTS_PER_CELL * cells + GRID_SLOTS_SLACK
        if slots > allowed:
            raise ParseError(
                ErrorCode.LIMIT_EXCEEDED,
                f"{what}의 격자 자리 {slots}개가 실제 칸 {cells}개로 허용하는 {allowed}개를 넘었다",
            )
        self.slots += slots
        if self.slots > MAX_GRID_SLOTS:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"표 격자 자리 수가 문서 상한 {MAX_GRID_SLOTS}개를 넘었다")

    def add_text(self, chars: int, what: str) -> None:
        """자리나 칸마다 되풀이해 넣는 글자(병합 칸 글, 칸 id의 시트·표 주소, 반복·공유된 칸 글)를 센다."""
        self.text += chars
        if self.text > MAX_GRID_TEXT:
            raise ParseError(
                ErrorCode.LIMIT_EXCEEDED,
                f"{what}에서 표 격자에 되풀이해 넣는 글자 수가 문서 상한 {MAX_GRID_TEXT}자를 넘었다",
            )


def _tables(elements: Iterable[Element]) -> Iterator[Element]:
    for element in elements:
        if element.kind is Kind.TABLE:
            yield element
        yield from _tables(element.children)


def check_table_grids(document: Document, budget: GridBudget | None = None) -> None:
    """정본의 모든 표(중첩·머리말·주석 포함)를 격자 기준으로 검사한다. 엔진을 거치지 않은 정본도 받는 곳에서 부른다."""
    budget = budget or GridBudget()
    for table in _tables((*document.body, *document.furniture, *document.notes)):
        if table.table is None:
            continue
        cells = [child.cell for child in table.children if child.cell is not None]
        spans = ((cell.row, cell.col, cell.row_span, cell.col_span) for cell in cells)
        budget.add(grid_slots(table.table.rows, table.table.cols, spans), len(cells), f"표 {table.id}")
