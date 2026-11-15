"""docparse.eval.hwp_source. 시그니처는 계약 JSON 그대로이고 값은 docengine 정본에서 센다.
세는 범위와 뜻을 모르는 칸(TableShape.readable)은 docs/compat/mapping.md에 적었다."""

from collections.abc import Iterator, Sequence

from docengine.model import Element, Kind
from docparse._gap import log_empty_fields
from docparse.assemble import _read, read_table_grid
from docparse.document import Cell, ElementKind
from docparse.eval.grade import GradeSignals
from docparse.eval.tables import TableShape

#: readable의 판정 규칙을 몰라 bool의 빈 값을 둔다.
_UNKNOWN_READABLE = False


def read_grade_signals(path) -> GradeSignals:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    """본문·머리말·꼬리말·각주 전체에서 센다(docparse가 세는 범위는 확인하지 못함)."""
    _, canonical, _ = _read(path)
    document = canonical.document
    found = [
        (element, inside_table)
        for top in (*document.body, *document.furniture, *document.notes)
        for element, inside_table in _visible(top, False)
    ]
    return GradeSignals(
        equation_count=sum(element.kind is Kind.FORMULA for element, _ in found),
        nested_table_count=sum(element.kind is Kind.TABLE and inside for element, inside in found),
        textbox_count=sum(element.kind is Kind.TEXT_BOX for element, _ in found),
    )


def _visible(element: Element, inside_table: bool) -> Iterator[tuple[Element, bool]]:
    """숨은 요소와 그 아래는 세지 않는다. 두 번째 값은 표 안에 있는지다."""
    if element.hidden:
        return
    yield element, inside_table
    for child in element.children:
        yield from _visible(child, inside_table or element.kind is Kind.TABLE)


def read_table_shapes(path) -> list[TableShape]:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    """표 차례와 범위는 read_table_grid와 같다. merged_cells는 행이나 열을 둘 이상 덮는 칸 수다(추론)."""
    tables = [e.table for e in read_table_grid(path).elements if e.kind == ElementKind.TABLE and e.table is not None]
    if tables:
        log_empty_fields("docparse.eval.hwp_source.read_table_shapes", "TableShape.readable")
    return [
        TableShape(
            rows=table.num_rows,
            cols=table.num_cols,
            merged_cells=_merged_cells(table.cells),
            readable=_UNKNOWN_READABLE,
        )
        for table in tables
    ]


def _merged_cells(cells: Sequence[Cell]) -> int:
    return sum(cell.row_span > 1 or cell.col_span > 1 for cell in cells)
