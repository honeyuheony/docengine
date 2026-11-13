"""ods 시트를 격자 모델 자료로 읽는다(REQ-ENG-044). 값은 파일에 저장된 값, 표시 문자열은 text:p를 그대로 쓴다."""

from dataclasses import dataclass, field

from docengine.engines.grid_model import check_sheet_grid, copied_cell_text, font_text
from docengine.engines.limits import LimitGuard
from docengine.engines.odf.blocks import SHAPE_NODES, plain_text, table_rows
from docengine.engines.odf.styles import Styles, length_points
from docengine.engines.xml_tree import Node, as_int
from docengine.model import CellFormat, ColumnWidth, GridCell, RowHeight, address

#: 문자 폭 하나를 7픽셀(96dpi)로 본다. xlsx의 열 너비가 문자 수이므로 단위를 맞춘다. 추측함: 글꼴마다 다르다.
_POINTS_PER_CHARACTER = 7 * 72 / 96
#: LibreOffice 시트의 끝을 넘는 칸은 읽지 않는다. 반복 표기로 칸 수를 부풀린 파일을 막는다.
_MAX_ROWS = 1 << 20
_MAX_COLS = 1 << 14
#: 칸 하나를 기록 몇 개로 칠지. 격자와 표 칸 요소가 함께 메모리를 차지한다. 측정: limits.py의 ods 상한.
CELL_RECORD_WEIGHT = 3
_NUMERIC_TYPES = frozenset({"float", "percentage", "currency"})


@dataclass
class OdsSheet:
    """grid_model.SheetData를 채운다."""

    cells: dict[tuple[int, int], GridCell] = field(default_factory=dict)
    merges: list[str] = field(default_factory=list)
    row_heights: list[RowHeight] = field(default_factory=list)
    frozen_rows: int = 0
    frozen_cols: int = 0
    first_row: int = 0
    first_col: int = 0
    last_row: int = -1
    last_col: int = -1
    col_widths: dict[int, float] = field(default_factory=dict)

    def sorted_col_widths(self) -> tuple[ColumnWidth, ...]:
        return tuple(ColumnWidth(col, width) for col, width in sorted(self.col_widths.items()))


def _cell_value(cell: Node, display: str) -> str | float | bool | None:
    kind = cell.get("value-type")
    if kind in _NUMERIC_TYPES:
        try:
            return float(cell.get("value") or "")
        except ValueError:
            return display
    if kind == "boolean":
        return cell.get("boolean-value") == "true"
    if kind == "date":
        return cell.get("date-value") or display
    if kind == "time":
        return cell.get("time-value") or display
    return cell.get("string-value") or display


class _Formats:
    def __init__(self, styles: Styles) -> None:
        self._styles = styles
        self._cache: dict[str, CellFormat | None] = {}

    def of(self, name: str | None) -> CellFormat | None:
        if not name:
            return None
        if name not in self._cache:
            run = self._styles.run("table-cell", name)
            background = self._styles.property_of("table-cell", name, "table-cell-properties", "background-color")
            color = background.lower() if background and background.startswith("#") and len(background) == 7 else None
            made = CellFormat(
                bold=bool(run.bold),
                italic=bool(run.italic),
                color=run.color,
                background=color,
                font_name=run.font,
                size=run.size,
            )
            self._cache[name] = None if made == CellFormat() else made
        return self._cache[name]


def _columns(table: Node, styles: Styles) -> tuple[list[tuple[int, int, str | None]], list[tuple[int, int, float]]]:
    """(첫 열, 반복 수, 기본 칸 스타일)과 (첫 열, 반복 수, 너비). 반복이 커도 범위로 둔다. 열 너비는 값 있는 열만 나중에 꺼낸다."""
    ranges: list[tuple[int, int, str | None]] = []
    widths: list[tuple[int, int, float]] = []
    position = 0

    def walk(container: Node) -> None:
        nonlocal position
        for node in container.children:
            if node.name == "table-column":
                repeat = max(as_int(node.get("number-columns-repeated"), 1), 1)
                ranges.append((position, repeat, node.get("default-cell-style-name")))
                width = length_points(
                    styles.property_of(
                        "table-column", node.get("style-name"), "table-column-properties", "column-width"
                    )
                )
                if width is not None:
                    widths.append((position, repeat, round(width / _POINTS_PER_CHARACTER, 3)))
                position += repeat
            elif node.name in ("table-columns", "table-column-group", "table-header-columns"):
                walk(node)

    walk(table)
    return ranges, widths


def read_sheet(name: str, table: Node, styles: Styles, guard: LimitGuard) -> OdsSheet:
    sheet = OdsSheet()
    columns, widths = _columns(table, styles)
    formats = _Formats(styles)
    row_index = 0
    heights: list[tuple[int, int, float]] = []
    for row, _header in table_rows(table):
        row_repeat = max(as_int(row.get("number-rows-repeated"), 1), 1)
        height = _custom_height(row, styles)
        if height is not None:
            heights.append((row_index, row_repeat, height))
        if row_index < _MAX_ROWS:
            _read_row(row, row_index, row_repeat, row.get("default-cell-style-name"), columns, formats, sheet, guard)
        row_index += row_repeat
    if sheet.cells:
        sheet.first_row = min(position[0] for position in sheet.cells)
        sheet.first_col = min(position[1] for position in sheet.cells)
        sheet.last_row = max(position[0] for position in sheet.cells)
        sheet.last_col = max(position[1] for position in sheet.cells)
    # 범위가 정해지면 행 높이를 펼치거나 칸 요소를 만들기 전에 막는다. 범위의 빈 자리도 칸 요소가 되므로 값 칸처럼 센다.
    check_sheet_grid(name, sheet, guard)
    area = (sheet.last_row - sheet.first_row + 1) * (sheet.last_col - sheet.first_col + 1)
    guard.add_records(CELL_RECORD_WEIGHT * (area - len(sheet.cells)))
    # 정본의 ColumnWidth.col·RowHeight.row는 xlsx 원본처럼 1부터 센다(docs/spec/canonical.md). 셀 위치는 0부터다.
    for first, repeat, width in widths:
        for col in range(max(first, sheet.first_col), min(first + repeat, sheet.last_col + 1)):
            sheet.col_widths[col + 1] = width
    for first, repeat, height in heights:
        for row_number in range(max(first, sheet.first_row), min(first + repeat, sheet.last_row + 1)):
            sheet.row_heights.append(RowHeight(row_number + 1, round(height, 3)))
    return sheet


def _custom_height(row: Node, styles: Styles) -> float | None:
    name = row.get("style-name")
    if styles.property_of("table-row", name, "table-row-properties", "use-optimal-row-height") == "true":
        return None
    return length_points(styles.property_of("table-row", name, "table-row-properties", "row-height"))


def _column_style(columns: list[tuple[int, int, str | None]], col: int) -> str | None:
    for first, repeat, style in columns:
        if first <= col < first + repeat:
            return style
    return None


def _read_row(
    row: Node, row_index: int, row_repeat: int, row_style: str | None, columns: list[tuple[int, int, str | None]],
    formats: _Formats, sheet: OdsSheet, guard: LimitGuard,
) -> None:  # fmt: skip
    col = 0
    for cell in row.children_named("table-cell", "covered-table-cell"):
        col_repeat = max(as_int(cell.get("number-columns-repeated"), 1), 1)
        if col >= _MAX_COLS:
            return
        paragraphs = list(cell.children_named("p"))
        has_value = cell.name == "table-cell" and (cell.get("value-type") is not None or bool(paragraphs))
        if has_value:
            display = "\n".join(plain_text(paragraph) for paragraph in paragraphs)
            value = _cell_value(cell, display)
            style = cell.get("style-name") or row_style or _column_style(columns, col)
            cell_format = formats.of(style)
            copies = (min(row_index + row_repeat, _MAX_ROWS) - row_index) * (min(col + col_repeat, _MAX_COLS) - col)
            # 반복 표기는 글 하나를 칸마다 복제하고, 스타일의 글꼴 이름은 칸마다 따라간다. 칸을 만들기 전에 센다.
            shared = copied_cell_text(value, display, cell_format) if copies > 1 else font_text(cell_format)
            guard.grids.add_text(copies * shared, "반복한 시트 칸")
            # 반복 칸은 값이 있을 때만 늘린다. 빈 칸 반복은 시트 끝까지 이어지는 것이 보통이다.
            for repeated_row in range(row_index, min(row_index + row_repeat, _MAX_ROWS)):
                for repeated_col in range(col, min(col + col_repeat, _MAX_COLS)):
                    guard.add_records(CELL_RECORD_WEIGHT)
                    ref = address.cell_ref(repeated_row, repeated_col)
                    sheet.cells[(repeated_row, repeated_col)] = GridCell(ref, value, display, cell_format)
        row_span = as_int(cell.get("number-rows-spanned"), 1)
        col_span = as_int(cell.get("number-columns-spanned"), 1)
        if cell.name == "table-cell" and (row_span > 1 or col_span > 1) and row_repeat == 1 and col_repeat == 1:
            first_ref = address.cell_ref(row_index, col)
            last_ref = address.cell_ref(min(row_index + row_span, _MAX_ROWS) - 1, min(col + col_span, _MAX_COLS) - 1)
            sheet.merges.append(f"{first_ref}:{last_ref}")
        col += col_repeat


def shapes_in_table(table: Node) -> list[Node]:
    """시트에 놓인 도형. table:shapes와 칸 안에 고정된 도형을 문서 차례대로 찾는다. 도형 안쪽은 내려가지 않는다."""
    found: list[Node] = []

    def walk(node: Node) -> None:
        for child in node.children:
            if child.name in SHAPE_NODES:
                found.append(child)
            elif child.name in (
                "shapes",
                "table-row",
                "table-rows",
                "table-row-group",
                "table-header-rows",
                "table-cell",
                "covered-table-cell",
            ):
                walk(child)

    walk(table)
    return found
