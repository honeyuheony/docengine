"""worksheet 부품 하나를 스트리밍으로 읽어 셀과 격자 속성을 모은다."""

import re
import zipfile

from docengine.engines.grid_model import copied_cell_text, font_text
from docengine.engines.limits import LimitGuard
from docengine.engines.ooxml import corrupt, is_true, parse_part, require_entry_room
from docengine.engines.xlsx.number_format import display_number, display_text
from docengine.engines.xlsx.package import CellStyle
from docengine.errors import ErrorCode, ParseError
from docengine.model import ColumnWidth, GridCell, RowHeight, address

_CELL_REF = re.compile(r"([A-Za-z]{1,3})([1-9][0-9]*)")
#: float()이 받는 inf·nan·밑줄 표기는 xsd:double이 아니거나 JSON으로 왕복하지 못한다.
_NUMBER = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_FROZEN_PANE_STATES = frozenset({"frozen", "frozenSplit"})
_LAST_COLUMN = 16384
_NO_STYLE = CellStyle("General", None)
_DEFAULT_CELL_TYPE = "n"
_CHECK_TIME_EVERY_CELLS = 4096


def parse_cell_ref(ref: str) -> tuple[int, int] | None:
    """0부터 세는 (행, 열)을 돌려준다. A1 꼴이 아니면 None이다."""
    match = _CELL_REF.fullmatch(ref)
    if match is None:
        return None
    return int(match.group(2)) - 1, address.column_index(match.group(1))


class WorksheetHandler:
    """값이 있는 칸만 모은다. 스타일만 있는 빈 칸은 격자에 넣지 않는다."""

    def __init__(
        self,
        guard: LimitGuard,
        shared_strings: list[str],
        styles: tuple[CellStyle, ...],
        date1904: bool,
    ) -> None:
        self.cells: dict[tuple[int, int], GridCell] = {}
        self.merges: list[str] = []
        self.col_widths: dict[int, float] = {}
        self.row_heights: list[RowHeight] = []
        self.frozen_rows = 0
        self.frozen_cols = 0
        self.first_row = self.first_col = 0
        self.last_row = self.last_col = -1
        self._guard = guard
        self._shared_strings = shared_strings
        self._styles = styles
        self._date1904 = date1904
        self._row = -1
        self._col = -1
        self._cell_type = _DEFAULT_CELL_TYPE
        self._cell_style = _NO_STYLE
        self._in_cell = False
        self._value_pieces: list[str] | None = None
        self._in_value = False
        self._inline_pieces: list[str] | None = None
        self._in_inline_text = False
        self._phonetic_depth = 0
        self._custom_view_depth = 0

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        if local_name == "c":
            self._start_cell(attributes)
        elif local_name == "v":
            if self._in_cell:
                self._value_pieces = []
                self._in_value = True
        elif local_name == "is":
            if self._in_cell:
                self._inline_pieces = []
        elif local_name == "t":
            self._in_inline_text = self._inline_pieces is not None and not self._phonetic_depth
        elif local_name == "rPh":
            self._phonetic_depth += 1
        elif local_name == "row":
            self._start_row(attributes)
        elif local_name == "mergeCell":
            require_entry_room(len(self.merges) + 1, self._guard, "병합 범위")
            self.merges.append(attributes.get("ref", ""))
        elif local_name == "customSheetView":
            self._custom_view_depth += 1
        elif local_name == "pane":
            self._read_pane(attributes)
        elif local_name == "col":
            self._read_col(attributes)

    def end(self, local_name: str) -> None:
        if local_name == "c":
            self._finish_cell()
        elif local_name == "v":
            self._in_value = False
        elif local_name == "t":
            self._in_inline_text = False
        elif local_name == "rPh":
            self._phonetic_depth -= 1
        elif local_name == "customSheetView":
            self._custom_view_depth -= 1

    def text(self, characters: str) -> None:
        if self._in_inline_text and self._inline_pieces is not None:
            self._inline_pieces.append(characters)
        elif self._in_value and self._value_pieces is not None:
            self._value_pieces.append(characters)

    def _start_row(self, attributes: dict[str, str]) -> None:
        number = attributes.get("r")
        self._row = _integer(number) - 1 if number is not None else self._row + 1
        self._col = -1
        height = attributes.get("ht")
        if height is not None and is_true(attributes.get("customHeight")):
            require_entry_room(len(self.row_heights) + 1, self._guard, "행 높이")
            self.row_heights.append(RowHeight(self._row + 1, _double(height)))

    def _read_col(self, attributes: dict[str, str]) -> None:
        width = attributes.get("width")
        if width is None:
            return
        first = _integer(attributes.get("min", "1"))
        last = min(_integer(attributes.get("max", str(first))), _LAST_COLUMN)
        for col in range(first, last + 1):
            self.col_widths[col] = _double(width)

    def _read_pane(self, attributes: dict[str, str]) -> None:
        # 사용자 지정 보기의 pane은 시트 자체의 고정 상태가 아니다.
        if self._custom_view_depth or attributes.get("state") not in _FROZEN_PANE_STATES:
            return
        self.frozen_rows = int(_double(attributes.get("ySplit", "0")))
        self.frozen_cols = int(_double(attributes.get("xSplit", "0")))

    def _start_cell(self, attributes: dict[str, str]) -> None:
        self._in_cell = True
        self._value_pieces = None
        self._inline_pieces = None
        self._cell_type = attributes.get("t", _DEFAULT_CELL_TYPE)
        ref = attributes.get("r")
        if ref is None:
            self._col += 1
        else:
            position = parse_cell_ref(ref)
            if position is None:
                raise corrupt(f"셀 주소 {ref!r}가 A1 꼴이 아니다")
            self._row, self._col = position
        style_index = _integer(attributes.get("s", "0"))
        # styles.xml이 없거나 범위를 벗어난 스타일 번호는 Excel처럼 일반 서식으로 읽는다.
        self._cell_style = self._styles[style_index] if 0 <= style_index < len(self._styles) else _NO_STYLE

    def _finish_cell(self) -> None:
        self._in_cell = False
        value = self._cell_value()
        if value is None or value == "":
            return
        display = self._display(value)
        self._guard.add_expanded(len(display))
        # 공유 문자열 하나와 스타일의 글꼴 이름은 그것을 가리키는 칸마다 복제된다.
        shared = copied_cell_text(value, display, None) if self._cell_type == "s" else 0
        self._guard.grids.add_text(shared + font_text(self._cell_style.cell_format), "공유 문자열을 쓰는 시트 칸")
        self._extend_used_range()
        self.cells[(self._row, self._col)] = GridCell(
            address.cell_ref(self._row, self._col), value, display, self._cell_style.cell_format
        )
        if len(self.cells) % _CHECK_TIME_EVERY_CELLS == 0:
            self._guard.check_time()

    def _cell_value(self) -> str | float | bool | None:
        if self._cell_type == "inlineStr":
            return None if self._inline_pieces is None else "".join(self._inline_pieces)
        if self._value_pieces is None or not self._value_pieces:
            return None
        raw = "".join(self._value_pieces)
        if self._cell_type == "s":
            return self._shared_string(raw)
        if self._cell_type in ("str", "e"):
            return raw
        stripped = raw.strip()
        if self._cell_type == "b":
            return stripped in ("1", "true")
        return _number_or_text(stripped, raw)

    def _shared_string(self, raw: str) -> str:
        index = _integer(raw)
        if not 0 <= index < len(self._shared_strings):
            raise corrupt(f"공유 문자열 번호 {index}가 범위를 벗어났다")
        return self._shared_strings[index]

    def _display(self, value: str | float | bool) -> str:
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if isinstance(value, float):
            return display_number(value, self._cell_style.number_format, self._date1904)
        if self._cell_type == "e":
            return value
        return display_text(value, self._cell_style.number_format)

    def _extend_used_range(self) -> None:
        """표 불변식 때문에 문서 모델의 칸은 행×열만큼 생기므로, 쓰기 전에 그 곱으로 상한을 본다."""
        if self.last_row < 0:
            self.first_row, self.last_row = self._row, self._row
            self.first_col, self.last_col = self._col, self._col
        else:
            self.first_row = min(self.first_row, self._row)
            self.last_row = max(self.last_row, self._row)
            self.first_col = min(self.first_col, self._col)
            self.last_col = max(self.last_col, self._col)
        if self._guard.records + self.used_cell_count > self._guard.limits.max_records:
            raise ParseError(
                ErrorCode.LIMIT_EXCEEDED, f"칸 수(행×열)가 상한 {self._guard.limits.max_records}개를 넘었다"
            )

    @property
    def used_cell_count(self) -> int:
        if self.last_row < 0:
            return 0
        return (self.last_row - self.first_row + 1) * (self.last_col - self.first_col + 1)

    def sorted_col_widths(self) -> tuple[ColumnWidth, ...]:
        return tuple(ColumnWidth(col, width) for col, width in sorted(self.col_widths.items()))


def _number_or_text(stripped: str, raw: str) -> str | float | bool:
    """숫자 칸의 값이 숫자가 아니면 버리지 않고 남긴다. TRUE·FALSE 표기는 참거짓으로 읽는다."""
    if _NUMBER.fullmatch(stripped):
        number = float(stripped)
        if number not in (float("inf"), float("-inf")):
            return number
        return raw
    lowered = stripped.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    return raw


def _integer(text: str) -> int:
    try:
        return int(text)
    except ValueError as error:
        raise corrupt(f"정수여야 할 값이 {text!r}이다") from error


def _double(text: str) -> float:
    if not _NUMBER.fullmatch(text.strip()):
        raise corrupt(f"수여야 할 값이 {text!r}이다")
    return float(text)


def read_worksheet(
    archive: zipfile.ZipFile,
    part: str,
    guard: LimitGuard,
    shared_strings: list[str],
    styles: tuple[CellStyle, ...],
    date1904: bool,
) -> WorksheetHandler:
    handler = WorksheetHandler(guard, shared_strings, styles, date1904)
    parse_part(archive, part, handler, guard)
    guard.add_records(handler.used_cell_count)
    return handler
