"""쪽에 그린 선과 글줄 배치에서 표 격자를 찾아 칸과 표 요소를 만든다(REQ-ENG-024의 규칙 부분). 선 없는 표는 굵은 머리 행이 있을 때만 찾는다.

문턱은 opendataloader-bench 200건과 H1 80건에서 측정한 값이다.
"""

from __future__ import annotations

import itertools
import math
import re
import statistics
from bisect import bisect_left, bisect_right
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from docengine.model import (
    Anchor,
    Border,
    Borders,
    Box,
    CellInfo,
    DrawItem,
    Element,
    Fill,
    Kind,
    Line,
    Method,
    TableInfo,
    VectorPath,
    iter_draw_items,
)
from docengine.model.address import page_cell

#: 같은 위치로 보는 선의 오차(pt)와 선으로 보는 두께·길이 범위(pt). 측정함.
_SNAP_PT = 2.0
_MAX_THICKNESS_PT = 3.0
_MIN_LENGTH_PT = 4.0
#: 칸 경계에 선이 이 비율 미만이면 양쪽 칸을 합친다. 측정함.
_MIN_BORDER_COVERAGE = 0.6
#: 표의 최소 칸 수, 글 있는 칸의 최소 수와 비율. 측정함.
_MIN_CELLS = 4
#: 칠한 머리 행처럼 칸이 _MIN_CELLS보다 적은(3칸) 한 행 격자는 아래로 _MIN_TEXT_TABLE_ROWS행 이상 늘어날 때만 표다. 측정함: ODL 130, ODL 밖 940건.
_MIN_HEADER_STRIP_CELLS = 3
_MIN_FILLED_CELLS = 2
_MIN_FILLED_RATIO = 0.3
#: 글이 하나도 없는 열이 이보다 좁으면 왼쪽 열에 합친다. ODL 150의 빈 열은 11.5pt, ODL 밖 940건에서 이 규칙으로 바뀐 표 246개는 모두 칸 글이 같고 빈 열만 줄었다. 검증 안 됨: 15는 다른 값과 비교하지 않았다.
_MAX_EMPTY_COLUMN_PT = 15.0
#: 선이나 격자 자리가 이보다 많은 쪽은 표가 아닌 도면으로 본다. 연산량 상한이다. 검증 안 됨: 임의로 정한 값.
_MAX_SEGMENTS = 2000
_MAX_GRID_POSITIONS = 40_000
#: 격자 잇기의 조건: 열 경계 오차, 틈 상한(pt), 틈을 글줄 수로 나눈 높이와 끝 행 높이의 비 상한. 측정함, 다른 값과는 비교하지 않음.
_SAME_COLUMN_PT = 3.0
_MAX_STITCH_GAP_PT = 60.0
_MAX_GAP_ROW_RATIO = 1.3
#: 격자 아래 글줄을 행으로 늘리는 조건: 행 사이 상한(pt)과 글이 있어야 하는 최소 열 수. 측정함, 다른 값과는 비교하지 않음.
_MAX_ROW_STEP_PT = 30.0
_MIN_GROWN_ROW_COLUMNS = 2
#: 글자 중심이 이보다 가까운 높이면 같은 글줄이다. 측정함, 다른 값과는 비교하지 않음.
_SAME_TEXT_ROW_PT = 3.0
#: 가로선 표. 측정함: ODL 200건과 H1 대조. 한국어 가로선 표는 표본이 적어 재현율을 측정하지 못했다.
_MIN_RULE_WIDTH_PT = 100.0
_RULE_EXTENT_PT = 3.0
_MAX_HEADER_ROW_PT = 40.0
_MIN_COLUMN_GAP_PT = 10.0
_MIN_RULED_COLUMNS = 2
_MAX_RULED_COLUMNS = 20
_MIN_RULED_ROWS = 2
_MIN_MULTI_COLUMN_ROW_RATIO = 0.7
_MIN_TWO_RULE_BAND_PT = 40.0
#: 가로선 표에서 글줄 간격이 중앙값의 이 배보다 좁으면 칸 안 줄바꿈이다. 측정함: ODL 170 머리 칸 4.5pt, 본문 행 16.2pt.
_WRAPPED_LINE_PITCH_RATIO = 0.5
#: 행마다 선을 그은 표: 간격이 이 안인 같은 폭 선이 이만큼 이어지면 표 하나다. 측정함: H1 hwpctl_Action_Table을 작은 표로 쪼개지 않고, ODL 189처럼 표 둘이 놓인 쪽은 합치지 않는다.
_MAX_RULED_ROW_STEP_PT = 50.0
_MIN_RULED_ROW_CHAIN = 5
_MIN_TWO_RULE_ROWS = 3
_MIN_TWO_RULE_COLUMN_RATIO = 0.8
#: 맨 위·아래 가로선 너머로 같은 높이까지 이어진 세로선이 이 수 이상이면 그 끝을 표 가장자리로 본다.
_MIN_OPEN_EDGE_RULES = 2
#: 맨 위 가로선 위의 머리 행: 글 가운데가 열 가운데에서 열 폭의 이 비율 넘게 벗어나면 머리 칸이 아니다.
#: 측정함: ODL 182의 머리 글 셋은 열 가운데에서 열 폭의 0.4~3.6% 벗어난다. 검증 안 됨: 0.1은 다른 값과 비교하지 않았다.
_MAX_HEADER_OFF_CENTRE = 0.1
#: 쪽에 그린 표: 가장자리 너머로 늘어난 길이의 이 비율 안에서 어긋난 선 끝은 같은 자리로 본다.
#: 측정함: ODL 182의 세로선 셋은 아래 가로선에서 121.6·138.0·140.7pt 늘어나, 먼 둘이 늘어난 길이의 1.9%(2.7pt) 어긋난다. 검증 안 됨: 0.05는 다른 값과 비교하지 않았다.
_RAGGED_EDGE_SHARE = 0.05
#: 선 없는 표: 최소 열 수와 머리 행 아래 행 수, 행 사이 기준선 거리 상한(글자 크기 배수). 측정함: ODL 200건.
_MIN_TEXT_TABLE_COLUMNS = 3
_MIN_TEXT_TABLE_ROWS = 2
_MAX_TEXT_ROW_STEP_RATIO = 2.0
#: 격자 열 나누기: 빈 세로 틈의 최소 폭(글자 크기 배수)과 틈 양쪽에 글이 있어야 하는 행 수. 측정함: ODL 200건.
_MIN_BLANK_COLUMN_EM = 1.0
_MIN_BLANK_COLUMN_ROWS = 2
#: 열 나누기 틈 한쪽의 글줄 조각에 이 폭(글자 크기 배수) 넘게 띄운 값이 이만큼 이상이면 값을 늘어놓은 줄이다.
#: 측정함: ODL 밖 한국어 PDF의 월별 숫자 줄은 한쪽 줄에 값 넷 이상을 0.5em 넘게 띄웠고, ODL 188·189와 보도자료 연락처 상자는 한쪽에 값이 하나나 둘이다.
_MIN_VALUE_GAP_EM = 0.5
_MAX_VALUES_PER_SIDE = 3
#: 가로선 표의 열을 값 사이 틈에서 나눌 때, 그 틈을 건너는 글(여러 열에 걸친 머리글)이 있어도 되는 행의 비율.
#: 측정함: ODL 187은 여섯 행 가운데 한 행(17%), ODL 170은 아홉 행 가운데 한 행(11%)이 건넌다. 검증 안 됨: 0.25는 이미지 엔진 선 없는 표의 같은 문턱(aligned_tables._SPANNING_ROW_SHARE)을 따랐다.
_MAX_SPANNING_ROW_SHARE = 0.25
#: 가로선 표 열 나누기의 비용 상한: 격자 안 글자 수(조각은 글자를 이어 만들어 조각 수도 이 아래다)와 나눈 뒤 열 수(_MAX_RULED_COLUMNS).
#: 측정함: 글자 수 최대 ODL 200건 884자·ODL 밖 PDF 940건 1,219자(그 약 3배로 정함), 나눈 뒤 열 수 최대 11열·15열.
_MAX_PARTED_TABLE_GLYPHS = 4000
#: 글줄 상자의 기준선 위·아래 높이(em). text.ASCENT·DESCENT와 같다.
_TEXT_ASCENT, _TEXT_DESCENT = 0.8, 0.2
#: 단어 사이 빈칸으로 보는 최소 틈(글자 크기 배수). 글자 사이 작은 틈(글자 폭 반올림)을 빈칸으로 보지 않으려는 값이다. 검증 안 됨: 보통 빈칸 폭(0.25em 안팎)보다 작게 정했다.
_MIN_WORD_GAP_EM = 0.15
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
_DEFAULT_COLOR = "#000000"
_NUMBER = re.compile(r"-?\d+\.?\d*")


@dataclass
class _Segment:
    #: 선에 수직인 축의 위치. 가로선이면 y, 세로선이면 x다.
    position: float
    start: float
    end: float
    border: Border


@dataclass(frozen=True)
class GridCell:
    row: int
    col: int
    row_span: int
    col_span: int
    box: Box
    borders: Borders


@dataclass(frozen=True)
class Grid:
    xs: tuple[float, ...]
    ys: tuple[float, ...]
    cells: tuple[GridCell, ...]
    #: (행, 열) → cells의 번호.
    cell_at_position: Mapping[tuple[int, int], int]

    @property
    def box(self) -> Box:
        return (round(self.xs[0], 3), round(self.ys[0], 3), round(self.xs[-1], 3), round(self.ys[-1], 3))

    def cell_index_at(self, x: float, y: float) -> int | None:
        if not (self.xs[0] <= x <= self.xs[-1] and self.ys[0] <= y <= self.ys[-1]):
            return None
        col = min(bisect_right(self.xs, x) - 1, len(self.xs) - 2)
        row = min(bisect_right(self.ys, y) - 1, len(self.ys) - 2)
        return self.cell_at_position[(row, col)]


@dataclass
class _TextRow:
    #: 글자 중심 높이의 범위와 글이 있는 열 번호.
    top: float
    bottom: float
    columns: set[int] = field(default_factory=set)


def _border_style(dash: tuple[float, ...]) -> str:
    return "dashed" if dash else "solid"


def _add_segment(
    horizontal: list[_Segment], vertical: list[_Segment], x0: float, y0: float, x1: float, y1: float, border: Border
) -> None:
    if abs(y1 - y0) <= _MAX_THICKNESS_PT and abs(x1 - x0) >= _MIN_LENGTH_PT:
        horizontal.append(_Segment((y0 + y1) / 2, min(x0, x1), max(x0, x1), border))
    elif abs(x1 - x0) <= _MAX_THICKNESS_PT and abs(y1 - y0) >= _MIN_LENGTH_PT:
        vertical.append(_Segment((x0 + x1) / 2, min(y0, y1), max(y0, y1), border))


def _fill_segments(fill: Fill, horizontal: list[_Segment], vertical: list[_Segment]) -> None:
    x0, y0, x1, y1 = fill.box
    color = (fill.paint.color if fill.paint else None) or _DEFAULT_COLOR
    thickness = min(abs(x1 - x0), abs(y1 - y0))
    if thickness <= _MAX_THICKNESS_PT:
        _add_segment(horizontal, vertical, x0, y0, x1, y1, Border("solid", round(thickness, 3), color))
        return
    # 칸을 면으로 칠한 표: 네 변이 칸 경계다. 그린 선은 아니므로 테두리는 없다고 적는다.
    for start_x, start_y, end_x, end_y in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):
        _add_segment(horizontal, vertical, start_x, start_y, end_x, end_y, _NO_BORDER)


def _path_segments(path: VectorPath, horizontal: list[_Segment], vertical: list[_Segment]) -> None:
    stroke = path.stroke
    border = Border(_border_style(stroke.dash), stroke.width, stroke.color) if stroke else _NO_BORDER
    for subpath in re.split(r"(?=M)", path.d):
        numbers = [float(number) for number in _NUMBER.findall(subpath)]
        if "C" in subpath or len(numbers) < 4:
            continue
        points = list(zip(numbers[::2], numbers[1::2], strict=False))
        outline = [*points, points[0]] if "Z" in subpath.upper() else points
        for start, end in itertools.pairwise(outline):
            _add_segment(horizontal, vertical, start[0], start[1], end[0], end[1], border)
        xs, ys = [point[0] for point in points], [point[1] for point in points]
        is_thin = max(xs) - min(xs) <= _MAX_THICKNESS_PT or max(ys) - min(ys) <= _MAX_THICKNESS_PT
        if path.fill is not None and len(points) >= 4 and is_thin:
            thickness = round(min(max(xs) - min(xs), max(ys) - min(ys)), 3)
            _add_segment(
                horizontal, vertical, min(xs), min(ys), max(xs), max(ys), Border("solid", thickness, path.fill)
            )


def _segments_of(items: Iterable[DrawItem]) -> tuple[list[_Segment], list[_Segment]]:
    horizontal: list[_Segment] = []
    vertical: list[_Segment] = []
    for item in iter_draw_items(items):
        if isinstance(item, Line):
            border = Border(_border_style(item.dash), item.width, item.color)
            _add_segment(horizontal, vertical, item.start[0], item.start[1], item.end[0], item.end[1], border)
        elif isinstance(item, Fill):
            _fill_segments(item, horizontal, vertical)
        elif isinstance(item, VectorPath):
            _path_segments(item, horizontal, vertical)
    return horizontal, vertical


def _joined(segments: Iterable[_Segment]) -> list[_Segment]:
    """같은 위치에서 맞닿은 선을 하나로 잇는다."""
    joined: list[_Segment] = []
    for segment in sorted(segments, key=lambda s: (s.position, s.start, s.end)):
        for earlier in reversed(joined):
            if abs(earlier.position - segment.position) > _SNAP_PT:
                joined.append(segment)
                break
            if segment.start <= earlier.end + _SNAP_PT and segment.end >= earlier.start - _SNAP_PT:
                earlier.start, earlier.end = min(earlier.start, segment.start), max(earlier.end, segment.end)
                break
        else:
            joined.append(segment)
    return joined


def _crossing_groups(
    horizontal: list[_Segment], vertical: list[_Segment]
) -> list[tuple[list[_Segment], list[_Segment]]]:
    """서로 만나는 가로선과 세로선의 무리를 찾는다. 선 수의 곱에 비례하므로 _MAX_SEGMENTS로 막는다."""
    parent = list(range(len(horizontal) + len(vertical)))

    def root(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for h_index, h_line in enumerate(horizontal):
        for v_index, v_line in enumerate(vertical):
            if (
                h_line.start - _SNAP_PT <= v_line.position <= h_line.end + _SNAP_PT
                and v_line.start - _SNAP_PT <= h_line.position <= v_line.end + _SNAP_PT
            ):
                parent[root(h_index)] = root(len(horizontal) + v_index)
    members: dict[int, tuple[list[_Segment], list[_Segment]]] = {}
    for index, h_line in enumerate(horizontal):
        members.setdefault(root(index), ([], []))[0].append(h_line)
    for index, v_line in enumerate(vertical):
        members.setdefault(root(len(horizontal) + index), ([], []))[1].append(v_line)
    return [group for group in members.values() if group[0] and group[1]]


def _rails(segments: list[_Segment]) -> tuple[list[float], list[list[_Segment]]]:
    """위치가 오차 안에서 이어지는 선을 격자선 하나로 모아 (격자선 위치, 격자선마다 선 목록)을 돌려준다."""
    rails: list[list[_Segment]] = []
    for segment in sorted(segments, key=lambda s: s.position):
        if rails and segment.position - rails[-1][-1].position <= _SNAP_PT:
            rails[-1].append(segment)
        else:
            rails.append([segment])
    return [sum(s.position for s in rail) / len(rail) for rail in rails], rails


def _covered(rail: list[_Segment], start: float, end: float) -> bool:
    drawn = sum(max(0.0, min(s.end, end) - max(s.start, start)) for s in rail)
    return drawn >= (end - start) * _MIN_BORDER_COVERAGE


def _side_border(rail: list[_Segment], start: float, end: float) -> Border:
    if not _covered(rail, start, end):
        return _NO_BORDER
    return max(rail, key=lambda s: min(s.end, end) - max(s.start, start)).border


def _grid_of(horizontal: list[_Segment], vertical: list[_Segment]) -> Grid | None:
    ys, h_rails = _rails(horizontal)
    xs, v_rails = _rails(vertical)
    rows, cols = len(ys) - 1, len(xs) - 1
    if rows < 1 or cols < 1 or rows * cols > _MAX_GRID_POSITIONS:
        return None
    parent = {(row, col): (row, col) for row in range(rows) for col in range(cols)}

    def root(position: tuple[int, int]) -> tuple[int, int]:
        while parent[position] != position:
            parent[position] = parent[parent[position]]
            position = parent[position]
        return position

    for row in range(rows):
        for col in range(cols):
            if col + 1 < cols and not _covered(v_rails[col + 1], ys[row], ys[row + 1]):
                parent[root((row, col))] = root((row, col + 1))
            if row + 1 < rows and not _covered(h_rails[row + 1], xs[col], xs[col + 1]):
                parent[root((row, col))] = root((row + 1, col))
    regions: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for position in parent:
        regions.setdefault(root(position), []).append(position)
    bounds = []
    for positions in regions.values():
        first_row, last_row = min(p[0] for p in positions), max(p[0] for p in positions)
        first_col, last_col = min(p[1] for p in positions), max(p[1] for p in positions)
        if len(positions) != (last_row - first_row + 1) * (last_col - first_col + 1):
            return None
        bounds.append((first_row, first_col, last_row - first_row + 1, last_col - first_col + 1))
    if len(bounds) < (_MIN_HEADER_STRIP_CELLS if rows == 1 else _MIN_CELLS):
        return None
    # 모든 칸이 걸쳐 지나는 격자선(칸 안의 짧은 선, 겹쳐 칠한 면의 변)은 빈 행·열만 만들므로 지운다.
    kept_rows = sorted({0, rows, *(bound[0] for bound in bounds)})
    kept_cols = sorted({0, cols, *(bound[1] for bound in bounds)})
    ys, h_rails = [ys[index] for index in kept_rows], [h_rails[index] for index in kept_rows]
    xs, v_rails = [xs[index] for index in kept_cols], [v_rails[index] for index in kept_cols]
    bounds = [
        (
            kept_rows.index(row),
            kept_cols.index(col),
            kept_rows.index(row + row_span) - kept_rows.index(row),
            kept_cols.index(col + col_span) - kept_cols.index(col),
        )
        for row, col, row_span, col_span in bounds
    ]
    cells = []
    cell_at_position = {}
    for index, (row, col, row_span, col_span) in enumerate(sorted(bounds)):
        x0, x1 = xs[col], xs[col + col_span]
        y0, y1 = ys[row], ys[row + row_span]
        borders = Borders(
            top=_side_border(h_rails[row], x0, x1),
            right=_side_border(v_rails[col + col_span], y0, y1),
            bottom=_side_border(h_rails[row + row_span], x0, x1),
            left=_side_border(v_rails[col], y0, y1),
        )
        box = (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3))
        cells.append(GridCell(row, col, row_span, col_span, box, borders))
        for covered_row in range(row, row + row_span):
            for covered_col in range(col, col + col_span):
                cell_at_position[(covered_row, covered_col)] = index
    return Grid(tuple(xs), tuple(ys), tuple(cells), cell_at_position)


def _open_edge(ends: Sequence[float], outermost: float, ragged: bool = False) -> float | None:
    """선 끝(ends) 가운데 outermost에서 가장 먼 끝에 _MIN_OPEN_EDGE_RULES개 이상 모이면 그 자리를 돌려준다.

    ragged면 가장 먼 끝까지 늘어난 길이의 _RAGGED_EDGE_SHARE 안에 든 끝도 모인 것으로 센다.
    """
    if not ends:
        return None
    edge = max(ends, key=lambda end: abs(end - outermost))
    reach = max(_SNAP_PT, abs(edge - outermost) * _RAGGED_EDGE_SHARE) if ragged else _SNAP_PT
    return edge if sum(abs(end - edge) <= reach for end in ends) >= _MIN_OPEN_EDGE_RULES else None


def _with_open_edges_closed(
    horizontal: list[_Segment], vertical: list[_Segment], close_sides: bool = False
) -> tuple[list[_Segment], list[_Segment]]:
    """머리글·합계 행에 바깥 가로선 없이 세로선만 이어지면 세로선 끝에 그리지 않은 가로 경계를 더한다.

    close_sides면 바깥 세로선 없이 가로선만 양옆으로 이어진 표에도 가로선 끝에 그리지 않은 세로 경계를 더하고, 세로선 끝이 조금 어긋나도 받는다.
    """
    top = min(segment.position for segment in horizontal)
    bottom = max(segment.position for segment in horizontal)
    left = min(segment.start for segment in horizontal)
    right = max(segment.end for segment in horizontal)
    edges = (
        _open_edge([segment.start for segment in vertical if segment.start < top - _SNAP_PT], top, close_sides),
        _open_edge([segment.end for segment in vertical if segment.end > bottom + _SNAP_PT], bottom, close_sides),
    )
    closed = [_Segment(edge, left, right, _NO_BORDER) for edge in edges if edge is not None]
    if not close_sides:
        return [*horizontal, *closed], vertical
    first = min(segment.position for segment in vertical)
    last = max(segment.position for segment in vertical)
    sides = (
        _open_edge([segment.start for segment in horizontal if segment.start < first - _SNAP_PT], first),
        _open_edge([segment.end for segment in horizontal if segment.end > last + _SNAP_PT], last),
    )
    upper = min(top, *(segment.start for segment in vertical)) if edges[0] is not None else top
    lower = max(bottom, *(segment.end for segment in vertical)) if edges[1] is not None else bottom
    closed_sides = [_Segment(side, upper, lower, _NO_BORDER) for side in sides if side is not None]
    return [*horizontal, *closed], [*vertical, *closed_sides]


def _grids_from_segments(horizontal: list[_Segment], vertical: list[_Segment], close_sides: bool = False) -> list[Grid]:
    # _joined가 선을 고치므로 복사본을 넘긴다. 같은 선으로 격자를 두 번 찾는다.
    joined_h, joined_v = _joined(map(replace, horizontal)), _joined(map(replace, vertical))
    if len(joined_h) > _MAX_SEGMENTS or len(joined_v) > _MAX_SEGMENTS:
        return []
    grids = []
    for group in _crossing_groups(joined_h, joined_v):
        # 닫기는 이미 격자인 무리만 늘린다. 칸 하나짜리 그림표 틀 아래 눈금이 표가 되지 않게 한다.
        if (grid := _grid_of(*group)) is not None:
            is_grid = len(grid.cells) >= _MIN_CELLS
            closed = _grid_of(*_with_open_edges_closed(*group, close_sides=close_sides)) if is_grid else None
            grids.append(closed or grid)
    return sorted(grids, key=lambda grid: (grid.ys[0], grid.xs[0]))


def grids_from_rules(horizontal: Iterable[Box], vertical: Iterable[Box]) -> list[Grid]:
    """그린 항목 없이 선 상자만 아는 경우(스캔 그림에서 찾은 선)의 격자 후보."""
    solid = Border("solid", 0.5, _DEFAULT_COLOR)
    found_h: list[_Segment] = []
    found_v: list[_Segment] = []
    for x0, y0, x1, y1 in (*horizontal, *vertical):
        _add_segment(found_h, found_v, x0, y0, x1, y1, solid)
    return _grids_from_segments(found_h, found_v)


class GridCandidates(list[Grid]):
    """find_grids의 격자 후보 목록. 격자를 이루지 못한 것까지 쪽에 그린 세로선을 vertical_rules에 함께 담는다.

    engine.py는 find_grids 결과를 그대로 page_text에 넘기므로, 호출부를 바꾸지 않고 선 없는 표 찾기가 세로선을 보게 한다.
    """

    def __init__(self, grids: Iterable[Grid], vertical_rules: Iterable[Box] = ()) -> None:
        super().__init__(grids)
        self.vertical_rules = tuple(vertical_rules)


def find_grids(items: Iterable[DrawItem]) -> GridCandidates:
    """격자 후보를 앞 순위부터 돌려준다. 면의 변까지 쓴 격자, 그린 선만 쓴 격자 차례이며 고르기는 grids_with_text가 글을 보고 한다."""
    horizontal, vertical = _segments_of(items)
    drawn_h = [segment for segment in horizontal if segment.border is not _NO_BORDER]
    drawn_v = [segment for segment in vertical if segment.border is not _NO_BORDER]
    # 양옆이 열린 표의 가장자리 닫기는 쪽에 그린 선에만 건다. 스캔 그림의 선 격자(grids_from_rules)는 예전 규칙 그대로다.
    return GridCandidates(
        _grids_from_segments(horizontal, vertical, close_sides=True)
        + _grids_from_segments(drawn_h, drawn_v, close_sides=True),
        ((rule.position, rule.start, rule.position, rule.end) for rule in drawn_v),
    )


@dataclass(frozen=True)
class RuleBand:
    """세로선 없이 위아래 가로선으로만 둘러싼 표 후보."""

    left: float
    right: float
    top: float
    bottom: float
    #: 머리글 선 없이 위아래 선만 있다. 글 묶음과 헷갈리기 쉬워 조건을 더 세게 본다.
    strict: bool = False
    #: 행마다 선을 그은 표의 선 높이. 있으면 글줄 대신 이 선으로 행을 나눈다.
    row_rules: tuple[float, ...] = ()


def _rule_chains(rules: Sequence[_Segment]) -> list[list[_Segment]]:
    """위에서 아래 차례의 선을 간격이 좁은 것끼리 묶는다."""
    chains: list[list[_Segment]] = []
    for rule in rules:
        if chains and rule.position - chains[-1][-1].position <= _MAX_RULED_ROW_STEP_PT:
            chains[-1].append(rule)
        else:
            chains.append([rule])
    return chains


def find_rule_bands(items: Iterable[DrawItem]) -> list[RuleBand]:
    """폭이 같은 그린 가로선에서 위·머리글 아래·아래 선 세 줄, 또는 안에 짧은 선이 있는 위·아래 선 두 줄을 찾는다."""
    drawn, vertical = _segments_of(items)
    if any(segment.border is not _NO_BORDER for segment in vertical):
        return []
    joined = _joined(replace(segment) for segment in drawn if segment.border is not _NO_BORDER)
    if len(joined) > _MAX_SEGMENTS:
        return []
    by_extent: dict[tuple[int, int], list[_Segment]] = {}
    for rule in joined:
        if rule.end - rule.start >= _MIN_RULE_WIDTH_PT:
            by_extent.setdefault((round(rule.start / _RULE_EXTENT_PT), round(rule.end / _RULE_EXTENT_PT)), []).append(
                rule
            )
    bands: list[RuleBand] = []
    for rules in by_extent.values():
        rules.sort(key=lambda rule: rule.position)
        index = 0
        for chain in _rule_chains(rules):
            if len(chain) >= _MIN_RULED_ROW_CHAIN:
                positions = tuple(rule.position for rule in chain)
                bands.append(RuleBand(chain[0].start, chain[0].end, positions[0], positions[-1], row_rules=positions))
        rules = [rule for chain in _rule_chains(rules) if len(chain) < _MIN_RULED_ROW_CHAIN for rule in chain]
        while index + 1 < len(rules):
            top, next_rule = rules[index], rules[index + 1]
            inner_short = any(
                top.position < rule.position < next_rule.position and top.start <= rule.start and rule.end <= top.end
                for rule in joined
            )
            if inner_short:
                bands.append(RuleBand(top.start, top.end, top.position, next_rule.position))
                index += 2
            elif index + 2 < len(rules) and next_rule.position - top.position <= _MAX_HEADER_ROW_PT:
                bands.append(RuleBand(top.start, top.end, top.position, rules[index + 2].position))
                index += 3
            elif next_rule.position - top.position >= _MIN_TWO_RULE_BAND_PT:
                bands.append(RuleBand(top.start, top.end, top.position, next_rule.position, strict=True))
                index += 2
            else:
                index += 1
    return bands


def _column_edges(left: float, right: float, xs: Sequence[float]) -> tuple[float, ...]:
    """글자 중심이 하나도 없는 넓은 세로 틈의 가운데를 열 경계로 삼는다."""
    edges = [left]
    ordered = sorted(xs)
    edges.extend(
        (before + after) / 2 for before, after in itertools.pairwise(ordered) if after - before >= _MIN_COLUMN_GAP_PT
    )
    edges.append(right)
    return tuple(edges)


def _with_header_row_above(band: RuleBand, points: Sequence[tuple[float, float]]) -> RuleBand:
    """첫 선 위에 한 행 높이 안의 여러 열 글줄이 있으면 머리글 행이다. 표 밖에 두면 쪽마다 되풀이되어 머리말로 잘못 간다."""
    step = band.row_rules[1] - band.row_rules[0]
    above = band.top - step
    xs_above = [x for x, y in points if band.left <= x <= band.right and above < y < band.top]
    if len(_column_edges(band.left, band.right, xs_above)) - 1 < _MIN_RULED_COLUMNS:
        return band
    return replace(band, top=above, row_rules=(above, *band.row_rules))


def _ruled_grid(band: RuleBand, points: Sequence[tuple[float, float]]) -> Grid | None:
    if band.row_rules:
        band = _with_header_row_above(band, points)
    inside = [point for point in points if band.left <= point[0] <= band.right and band.top < point[1] < band.bottom]
    if not inside:
        return None
    xs = _column_edges(band.left, band.right, [x for x, _ in inside])
    title_xs: list[float] = []
    if len(xs) - 1 < _MIN_RULED_COLUMNS and not band.row_rules:
        xs, title_xs = _columns_under_title_row(band, inside, points)
    if not _MIN_RULED_COLUMNS <= len(xs) - 1 <= _MAX_RULED_COLUMNS:
        return None
    if band.row_rules:
        grid = _grid_of_cells(xs, band.row_rules, _borderless_rows(xs, band.row_rules, 0, len(band.row_rules) - 1))
        columns_in_row: dict[int, set[int]] = {}
        for x, y in inside:
            cell = grid.cell_index_at(x, y)
            if cell is not None:
                columns_in_row.setdefault(grid.cells[cell].row, set()).add(grid.cells[cell].col)
        multi_column_rows = sum(len(columns) >= 2 for columns in columns_in_row.values())
        if multi_column_rows / (len(band.row_rules) - 1) < _MIN_TWO_RULE_COLUMN_RATIO:
            return None
        return grid if _has_enough_text(grid, points) else None
    rows = _text_rows(xs, inside, band.top, band.bottom)
    if len(rows) < _MIN_RULED_ROWS:
        return None
    # 여러 열을 차지하는 글줄이 드물면 표가 아니라 선 사이 글이다.
    multi_column_ratio = sum(len(row.columns) >= 2 for row in rows) / len(rows)
    if not _is_blank_form(band, rows, points):
        if multi_column_ratio < _MIN_MULTI_COLUMN_ROW_RATIO:
            return None
        if band.strict and (len(rows) < _MIN_TWO_RULE_ROWS or multi_column_ratio < _MIN_TWO_RULE_COLUMN_RATIO):
            return None
    rows = _wrapped_lines_joined(rows)
    boundaries = [(above.bottom + below.top) / 2 for above, below in itertools.pairwise(rows)]
    ys = (band.top, *boundaries, band.bottom)
    if title_xs:
        cells = [*_title_row_cells(xs, ys, title_xs), *_borderless_rows(xs, ys, 1, len(ys) - 2)]
    else:
        cells = _borderless_rows(xs, ys, 0, len(ys) - 1)
    grid = _grid_of_cells(xs, ys, cells)
    return grid if _has_enough_text(grid, points) else None


def _wrapped_lines_joined(rows: Sequence[_TextRow]) -> list[_TextRow]:
    """앞 글줄과의 간격이 띠 안 글줄 간격 중앙값의 _WRAPPED_LINE_PITCH_RATIO배보다 좁으면 같은 행의 줄바꿈이라 앞 행에 붙인다."""
    pitches = [below.top - above.bottom for above, below in itertools.pairwise(rows)]
    if not pitches:
        return list(rows)
    limit = statistics.median(pitches) * _WRAPPED_LINE_PITCH_RATIO
    joined = [replace(rows[0], columns=set(rows[0].columns))]
    for row, pitch in zip(rows[1:], pitches, strict=True):
        if pitch < limit:
            joined[-1].bottom = row.bottom
            joined[-1].columns |= row.columns
        else:
            joined.append(replace(row, columns=set(row.columns)))
    return joined


def _is_blank_form(band: RuleBand, rows: Sequence[_TextRow], points: Sequence[tuple[float, float]]) -> bool:
    """머리 행만 여러 열이고 아래 행은 모두 첫 열에만 글이 있으며 왼쪽 끝이 머리 행과 맞으면, 나머지 칸을 비워 둔 양식 표다.

    왼쪽 끝 조건은 들여쓴 줄이 섞인 코드 묶음을, 선 끝 조건은 가로선 밖까지 이어지는 본문 줄을 양식 표로 보지 않으려는 것이다.
    """
    if len(rows) < _MIN_TWO_RULE_ROWS or len(rows[0].columns) < _MIN_RULED_COLUMNS:
        return False
    if any(row.columns != {0} for row in rows[1:]):
        return False
    row_xs = [[x for x, y in points if row.top <= y <= row.bottom] for row in rows]
    if any(not band.left - _SNAP_PT <= x <= band.right + _SNAP_PT for xs in row_xs for x in xs):
        return False
    lefts = [min(xs) for xs in row_xs]
    return all(abs(left - lefts[0]) <= _SAME_COLUMN_PT for left in lefts[1:])


def _columns_under_title_row(
    band: RuleBand, inside: Sequence[tuple[float, float]], points: Sequence[tuple[float, float]]
) -> tuple[tuple[float, ...], list[float]]:
    """여러 열에 걸친 첫 글줄(표 제목 행)을 빼고 열 경계를 찾아 (열 경계, 첫 글줄 글자 x들)을 돌려준다."""
    first = _text_rows((band.left, band.right), inside, band.top, band.bottom)[0]
    # 첫 글줄이 선 왼쪽·오른쪽 끝 밖까지 이어지면 표 제목이 아니라 선 사이에 놓인 본문 줄이다.
    if any(
        first.top <= y <= first.bottom and not band.left - _SNAP_PT <= x <= band.right + _SNAP_PT for x, y in points
    ):
        return (band.left, band.right), []
    title = [x for x, y in inside if y <= first.bottom]
    rest = [point for point in inside if point[1] > first.bottom]
    # 제목 아래 행이 적으면 설명 문장과 명령줄 한 줄 같은 글이다.
    if len(_text_rows((band.left, band.right), rest, first.bottom, band.bottom)) < _MIN_TWO_RULE_ROWS:
        return (band.left, band.right), []
    return _column_edges(band.left, band.right, [x for x, _ in rest]), title


def _title_row_cells(xs: tuple[float, ...], ys: Sequence[float], title_xs: Sequence[float]) -> list[GridCell]:
    """첫 행에서 제목 글이 건너는 열 경계는 지우고 양쪽 칸을 합친다."""
    ordered = sorted(title_xs)
    crossed = {
        edge
        for edge in range(1, len(xs) - 1)
        if any(a < xs[edge] < b and b - a < _MIN_COLUMN_GAP_PT for a, b in itertools.pairwise(ordered))
    }
    cells = []
    start = 0
    for edge in range(1, len(xs)):
        if edge in crossed:
            continue
        box = (round(xs[start], 3), round(ys[0], 3), round(xs[edge], 3), round(ys[1], 3))
        cells.append(GridCell(0, start, 1, edge - start, box, _NO_BORDERS))
        start = edge
    return cells


def _filled_cells(grid: Grid, points: Sequence[tuple[float, float]]) -> set[int]:
    return {index for x, y in points if (index := grid.cell_index_at(x, y)) is not None}


def _has_enough_text(grid: Grid, points: Sequence[tuple[float, float]]) -> bool:
    filled = len(_filled_cells(grid, points))
    return filled >= _MIN_FILLED_CELLS and filled / len(grid.cells) >= _MIN_FILLED_RATIO


def _box_within(inner: Box, outer: Box) -> bool:
    return (
        inner[0] >= outer[0] - _SNAP_PT
        and inner[1] >= outer[1] - _SNAP_PT
        and inner[2] <= outer[2] + _SNAP_PT
        and inner[3] <= outer[3] + _SNAP_PT
    )


def _boxes_overlap(first: Box, second: Box) -> bool:
    return first[0] < second[2] and second[0] < first[2] and first[1] < second[3] and second[1] < first[3]


def _text_rows(
    xs: tuple[float, ...], points: Sequence[tuple[float, float]], above: float, below: float
) -> list[_TextRow]:
    """격자의 열 범위에서 높이 above와 below 사이의 글자를 글줄로 묶어 위에서 아래 차례로 돌려준다."""
    rows: list[_TextRow] = []
    inside = (point for point in points if xs[0] <= point[0] <= xs[-1] and above < point[1] < below)
    for x, y in sorted(inside, key=lambda point: point[1]):
        if not rows or y - rows[-1].bottom >= _SAME_TEXT_ROW_PT:
            rows.append(_TextRow(y, y))
        rows[-1].bottom = y
        rows[-1].columns.add(min(bisect_right(xs, x) - 1, len(xs) - 2))
    return rows


def _borderless_rows(xs: tuple[float, ...], ys: Sequence[float], first_row: int, count: int) -> list[GridCell]:
    return [
        GridCell(
            row,
            col,
            1,
            1,
            (round(xs[col], 3), round(ys[row], 3), round(xs[col + 1], 3), round(ys[row + 1], 3)),
            _NO_BORDERS,
        )
        for row in range(first_row, first_row + count)
        for col in range(len(xs) - 1)
    ]


def _grid_of_cells(xs: tuple[float, ...], ys: Sequence[float], cells: Sequence[GridCell]) -> Grid:
    cell_at_position = {
        (row, col): index
        for index, cell in enumerate(cells)
        for row in range(cell.row, cell.row + cell.row_span)
        for col in range(cell.col, cell.col + cell.col_span)
    }
    return Grid(xs, tuple(ys), tuple(cells), cell_at_position)


def _row_boundaries(rows: Sequence[_TextRow]) -> list[float]:
    return [(upper.bottom + lower.top) / 2 for upper, lower in itertools.pairwise(rows)]


def _stitched(upper: Grid, lower: Grid, points: Sequence[tuple[float, float]]) -> Grid | None:
    """줄무늬 표처럼 선 없는 행으로 끊긴 두 격자를 사이 글줄을 행으로 삼아 잇는다. 이을 수 없으면 None이다."""
    if len(upper.xs) != len(lower.xs):
        return None
    if any(abs(a - b) > _SAME_COLUMN_PT for a, b in zip(upper.xs, lower.xs, strict=True)):
        return None
    top, bottom = upper.ys[-1], lower.ys[0]
    if not 0 <= bottom - top <= _MAX_STITCH_GAP_PT:
        return None
    gap_rows = _text_rows(upper.xs, points, top, bottom)
    if not gap_rows:
        return None
    required_columns = max(2, len(upper.xs) - 2)
    if any(len(row.columns) < required_columns for row in gap_rows):
        return None
    end_row_height = min(upper.ys[-1] - upper.ys[-2], lower.ys[1] - lower.ys[0])
    if (bottom - top) / len(gap_rows) > end_row_height * _MAX_GAP_ROW_RATIO:
        return None
    ys = [*upper.ys, *_row_boundaries(gap_rows), *lower.ys]
    upper_rows = len(upper.ys) - 1
    row_shift = upper_rows + len(gap_rows)
    # 아래 격자의 칸 상자도 위 격자의 열 경계에 맞춘다. 글자는 이 경계로 칸에 들어간다.
    lower_cells = [
        replace(
            cell,
            row=cell.row + row_shift,
            box=(round(upper.xs[cell.col], 3), cell.box[1], round(upper.xs[cell.col + cell.col_span], 3), cell.box[3]),
        )
        for cell in lower.cells
    ]
    cells = [*upper.cells, *_borderless_rows(upper.xs, ys, upper_rows, len(gap_rows)), *lower_cells]
    return _grid_of_cells(upper.xs, ys, cells)


def _stitched_runs(grids: Sequence[Grid], points: Sequence[tuple[float, float]]) -> list[Grid]:
    merged: list[Grid] = []
    for grid in grids:
        joined = _stitched(merged[-1], grid, points) if merged else None
        if joined is None:
            merged.append(grid)
        else:
            merged[-1] = joined
    return merged


def _crosses_column_edge(xs: Sequence[float], row_xs: Sequence[float]) -> bool:
    """글줄의 이웃한 두 글자가 _MIN_COLUMN_GAP_PT보다 가까이 열 경계 양쪽에 있으면 경계를 건너는 문단 줄이다."""
    ordered = sorted(row_xs)
    return any(a < edge < b and b - a < _MIN_COLUMN_GAP_PT for edge in xs[1:-1] for a, b in itertools.pairwise(ordered))


def _grown_down(grid: Grid, points: Sequence[tuple[float, float]], limit: float) -> Grid:
    """머리글 칸에만 선을 그린 표: limit 위의 글줄을 선 없는 행으로 늘린다."""
    previous = grid.ys[-1]
    rows: list[_TextRow] = []
    for row in _text_rows(grid.xs, points, grid.ys[-1], limit):
        if row.top - previous > _MAX_ROW_STEP_PT or len(row.columns) < _MIN_GROWN_ROW_COLUMNS:
            break
        # 칸이 적은 띠만 본다. 측정함: 모든 격자에 걸면 칸 글이 경계에 붙은 한국어 표가 늘지 못했다(ODL 밖 940건 중 15건).
        strip = len(grid.cells) < _MIN_CELLS
        if strip and _crosses_column_edge(grid.xs, [x for x, y in points if row.top <= y <= row.bottom]):
            break
        rows.append(row)
        previous = row.bottom
    if not rows:
        return grid
    last_row_bottom = min(previous + _SAME_TEXT_ROW_PT, limit)
    ys = [*grid.ys, *_row_boundaries(rows), last_row_bottom]
    first_new_row = len(grid.ys) - 1
    return _grid_of_cells(grid.xs, ys, [*grid.cells, *_borderless_rows(grid.xs, ys, first_new_row, len(rows))])


def _one_row_grids_settled(
    grids: Sequence[Grid], points: Sequence[tuple[float, float]]
) -> tuple[list[Grid], list[Grid]]:
    """한 행 격자는 칸이 다 찼으면 아래로 늘리고, 일부만 찼거나 칸이 적은데 늘지 않으면 캡션 상자 같은 띠로 보아 버린다.

    (남긴 격자, 칸이 적어 버린 띠)를 돌려준다.
    """
    settled: list[Grid] = []
    dropped_strips: list[Grid] = []
    for index, grid in enumerate(grids):
        if len(grid.ys) > 2:
            settled.append(grid)
        elif len(_filled_cells(grid, points)) == len(grid.cells):
            limit = grids[index + 1].ys[0] if index + 1 < len(grids) else float("inf")
            grown = _grown_down(grid, points, limit)
            if len(grid.cells) >= _MIN_CELLS or len(grown.ys) - len(grid.ys) >= _MIN_TEXT_TABLE_ROWS:
                settled.append(grown)
            else:
                dropped_strips.append(grid)
        elif len(grid.cells) < _MIN_CELLS:
            dropped_strips.append(grid)
    return settled, dropped_strips


@dataclass(frozen=True)
class PlacedGlyph:
    """빈칸 아닌 글자 하나의 가로 범위, 중심, 글자 크기."""

    left: float
    right: float
    x: float
    y: float
    size: float
    char: str
    #: 글자가 든 글줄의 번호. 한 글줄의 글자는 같은 칸에 있어야 글자 조각이 갈리지 않는다.
    line: int


def _words(piece: Sequence[PlacedGlyph], min_gap: float) -> list[list[PlacedGlyph]]:
    """왼쪽부터 정렬한 글줄 조각을 min_gap 이상 벌어진 곳에서 나눈다."""
    words: list[list[PlacedGlyph]] = []
    for glyph in piece:
        if words and glyph.left - words[-1][-1].right < min_gap:
            words[-1].append(glyph)
        else:
            words.append([glyph])
    return words


def _two_values_across(glyphs: Sequence[PlacedGlyph], gap_start: float, gap_end: float, size: float) -> bool:
    """틈 양쪽 글이 글줄마다 값 하나씩 맞서는 두 열인지 본다.

    한쪽에만 글이 있는 줄이 더 많거나 한쪽 조각의 절반 넘게 글자·숫자가 없으면 양식 칸(「주소: … (인)」, 「( )」),
    한쪽이 줄마다 한 글자면 자간을 벌린 단어(「구 분」)나 글머리 기호·단위(「명」), 한쪽 줄에 띄운 값이 셋 이상이면
    값을 늘어놓은 줄(월별 숫자)이다.
    """
    lines: dict[float, list[PlacedGlyph]] = {}
    for glyph in sorted(glyphs, key=lambda found: found.left):
        lines.setdefault(round(glyph.y, 1), []).append(glyph)
    pairs = [
        ([glyph for glyph in line if glyph.right <= gap_start], [glyph for glyph in line if glyph.left >= gap_end])
        for line in lines.values()
    ]
    both = [(left, right) for left, right in pairs if left and right]
    if len(both) < len(pairs) - len(both):
        return False
    for side in (0, 1):
        pieces = [pair[side] for pair in pairs if pair[side]]
        if sum(any(glyph.char.isalnum() for glyph in piece) for piece in pieces) * 2 < len(pieces):
            return False
        if all(len(piece) == 1 for piece in pieces):
            return False
        if any(len(_words(piece, size * _MIN_VALUE_GAP_EM)) >= _MAX_VALUES_PER_SIDE for piece in pieces):
            return False
    return True


def _blank_column_split(grid: Grid, glyphs: Sequence[PlacedGlyph], spanning: Collection[PlacedGlyph]) -> float | None:
    """글자 띠 사이에 글자 크기보다 넓고, 양쪽에 두 행 이상 글이 있으며, 양쪽 글이 두 열의 값으로 맞서는 틈의 가운데를 돌려준다.

    여러 열에 걸친 칸의 글(spanning)이 틈 양쪽에 다 있으면 그 틈은 칸 하나 안의 빈칸이라 나누지 않고, 한쪽에만 있으면
    이 열의 값이 아니므로 두 열의 값인지 볼 때 뺀다.
    """
    covered: list[list[float]] = []
    for glyph in sorted(glyphs, key=lambda found: found.left):
        if covered and glyph.left <= covered[-1][1]:
            covered[-1][1] = max(covered[-1][1], glyph.right)
        else:
            covered.append([glyph.left, glyph.right])
    if len(covered) < 2:
        return None
    size = sorted(glyph.size for glyph in glyphs)[len(glyphs) // 2]
    for (_, gap_start), (gap_end, _) in itertools.pairwise(covered):
        if gap_end - gap_start < size * _MIN_BLANK_COLUMN_EM:
            continue
        left_rows = {bisect_right(grid.ys, glyph.y) for glyph in glyphs if glyph.right <= gap_start}
        right_rows = {bisect_right(grid.ys, glyph.y) for glyph in glyphs if glyph.left >= gap_end}
        spanning_sides = {glyph.right <= gap_start for glyph in glyphs if glyph in spanning}
        if (
            len(spanning_sides) < 2
            and len(left_rows) >= _MIN_BLANK_COLUMN_ROWS
            and len(right_rows) >= _MIN_BLANK_COLUMN_ROWS
            and _two_values_across([glyph for glyph in glyphs if glyph not in spanning], gap_start, gap_end, size)
        ):
            return (gap_start + gap_end) / 2
    return None


def _cells_split_at(cells: Sequence[GridCell], col: int, x: float) -> list[GridCell]:
    """col 열을 x에서 둘로 나눈다. 그 열만 차지한 칸은 둘로 쪼개고, 그 열을 걸친 칸은 한 열 더 걸친다."""
    split: list[GridCell] = []
    for cell in cells:
        if cell.col > col:
            split.append(replace(cell, col=cell.col + 1))
        elif cell.col + cell.col_span <= col:
            split.append(cell)
        elif cell.col_span > 1:
            split.append(replace(cell, col_span=cell.col_span + 1))
        else:
            x0, y0, x1, y1 = cell.box
            split.append(replace(cell, box=(x0, y0, round(x, 3), y1), borders=replace(cell.borders, right=_NO_BORDER)))
            right_part = replace(cell, col=col + 1, box=(round(x, 3), y0, x1, y1))
            split.append(replace(right_part, borders=replace(cell.borders, left=_NO_BORDER)))
    return split


def glyphs_of_spanning_cells(grid: Grid, glyphs: Sequence[PlacedGlyph]) -> set[PlacedGlyph]:
    return {
        glyph
        for glyph in glyphs
        if (index := grid.cell_index_at(glyph.x, glyph.y)) is not None and grid.cells[index].col_span > 1
    }


def with_blank_columns_split(grid: Grid, glyphs: Sequence[PlacedGlyph], spanning: Collection[PlacedGlyph]) -> Grid:
    """세로선이 빠져 두 열의 글이 한 칸에 든 열을 넓은 빈 세로 틈에서 나눈다. 한 열 격자(줄마다 칠한 코드 상자)는 그대로 둔다.

    spanning은 선으로 찾은 격자에서 여러 열에 걸친 칸의 글이다(glyphs_of_spanning_cells).
    """
    if len(grid.xs) - 1 < _MIN_RULED_COLUMNS:
        return grid
    xs = list(grid.xs)
    cells = list(grid.cells)
    inside_rows = [glyph for glyph in glyphs if grid.ys[0] <= glyph.y <= grid.ys[-1]]
    col = 0
    while col < len(xs) - 1:
        in_column = [glyph for glyph in inside_rows if xs[col] <= glyph.x < xs[col + 1]]
        x = _blank_column_split(grid, in_column, spanning) if in_column else None
        if x is not None:
            xs.insert(col + 1, x)
            cells = _cells_split_at(cells, col, x)
        col += 1
    if len(xs) == len(grid.xs):
        return grid
    return _grid_of_cells(tuple(round(x, 3) for x in xs), grid.ys, cells)


def _glyph_lines(glyphs: Sequence[PlacedGlyph]) -> list[list[PlacedGlyph]]:
    """글자를 높이가 _SAME_TEXT_ROW_PT 안인 글줄로 묶고 글줄마다 왼쪽부터 늘어놓는다."""
    lines: list[list[PlacedGlyph]] = []
    for glyph in sorted(glyphs, key=lambda found: found.y):
        if lines and glyph.y - lines[-1][-1].y < _SAME_TEXT_ROW_PT:
            lines[-1].append(glyph)
        else:
            lines.append([glyph])
    return [sorted(line, key=lambda found: found.left) for line in lines]


def _text_parts_at(glyphs: Sequence[PlacedGlyph], x: float) -> bool:
    """x 양쪽에 다 글이 있고 어느 글줄도 x를 건너지 않는가. 건너는 글줄이 없어야 x에서 칸을 나눠도 글자 조각이 그대로다."""
    left = {glyph.line for glyph in glyphs if glyph.x < x}
    right = {glyph.line for glyph in glyphs if glyph.x >= x}
    return bool(left) and bool(right) and not left & right


def _row_pieces(glyphs: Sequence[PlacedGlyph]) -> list[tuple[float, float]]:
    """한 행의 글자를 글줄마다 _MIN_VALUE_GAP_EM보다 좁게 이어진 조각으로 묶어 (왼쪽 끝, 오른쪽 끝)으로 돌려준다."""
    pieces: list[tuple[float, float]] = []
    for line in _glyph_lines(glyphs):
        start, end = line[0].left, line[0].right
        for glyph in line[1:]:
            if glyph.left - end >= glyph.size * _MIN_VALUE_GAP_EM:
                pieces.append((start, end))
                start = glyph.left
            end = max(end, glyph.right)
        pieces.append((start, end))
    return pieces


def _gap_between(ends: Sequence[float], left: int, starts: Sequence[float], right: int) -> float | None:
    """ends[left - 1](왼쪽 값의 오른쪽 끝)과 starts[right](오른쪽 값의 왼쪽 끝) 사이 틈. 한쪽에 값이 없으면 None이다."""
    if left == 0 or right == len(starts):
        return None
    return starts[right] - ends[left - 1]


def _row_states(
    pieces: Sequence[tuple[float, float]], middles: Sequence[float]
) -> Iterator[tuple[int, int, bool, float | None]]:
    """오름차순 middles에서 한 행이 같은 상태인 구간을 (first, last, 건너는가, 양쪽 값 사이 틈)으로 낸다. 상태는 행의 조각 끝점에서만 바뀐다."""
    starts = sorted(a for a, _ in pieces)
    ends = sorted(b for _, b in pieces)
    # 건널 수 있는 조각은 a < b인 것뿐이다. 그런 조각만 세면 b <= 자리인 조각은 모두 a < 자리라 두 수의 차가 건너는 수다.
    wide_starts = sorted(a for a, b in pieces if a < b)
    wide_ends = sorted(b for a, b in pieces if a < b)
    values = sorted({*starts, *ends})
    # 끝점마다 자리 == 끝점과, 다음 끝점까지의 열린 구간을 낸다. 첫 끝점 앞은 왼쪽 값이 없어 세지 않는다.
    # 1ulp 떨어진 두 끝점의 가운데는 끝점으로 반올림되므로 자리 == 끝점도 a < 자리 < b, b <= 자리, a >= 자리로 따진다.
    # 자리가 하나도 없는 구간은 내지 않는다. 자리 == 끝점인 구간은 대개 비어 있다.
    for at, value in enumerate(values):
        left = bisect_right(ends, value)
        first, after = bisect_left(middles, value), bisect_right(middles, value)
        if first < after:
            crosses = bisect_left(wide_starts, value) > bisect_right(wide_ends, value)
            yield first, after, crosses, _gap_between(ends, left, starts, bisect_left(starts, value))
        # value < 자리 < 다음 끝점: a <= value < b인 조각이 건너고, 오른쪽 값은 value보다 큰 첫 a다.
        last = bisect_left(middles, values[at + 1]) if at + 1 < len(values) else len(middles)
        if after < last:
            crosses = bisect_right(wide_starts, value) > bisect_right(wide_ends, value)
            yield after, last, crosses, _gap_between(ends, left, starts, bisect_right(starts, value))


def _cut_between_values(pieces_of_row: Mapping[int, Sequence[tuple[float, float]]]) -> tuple[float, set[int]] | None:
    """열 안에서 행 대부분이 값을 띄워 둔 자리와 그 자리를 건너는 글이 있는 행들을 돌려준다.

    _MIN_BLANK_COLUMN_ROWS개 이상의 행이 그 자리 양쪽 값을 _MIN_COLUMN_GAP_PT 넘게 띄웠고, 건너는 행(여러 열에 걸친 머리글)이
    행의 _MAX_SPANNING_ROW_SHARE 이하일 때만 고른다. 후보가 여럿이면 건너는 행이 적고 양쪽에 값이 갈린 행이 많은 자리다.
    후보 자리는 이웃한 조각 끝점의 가운데다. 행마다 상태가 같은 자리 구간에 더하고 빼서, 조각 P개에 O(P log P)로 센다.
    """
    allowed = int(len(pieces_of_row) * _MAX_SPANNING_ROW_SHARE)
    edges = sorted({edge for pieces in pieces_of_row.values() for piece in pieces for edge in piece})
    middles = [(start + end) / 2 for start, end in itertools.pairwise(edges)]
    # 자리마다 건너는 행, 양쪽에 값이 있는 행, 그 가운데 틈이 _MIN_COLUMN_GAP_PT 이상인 행의 수를 차분으로 쌓는다.
    crossing, two_sided, wide = [0] * (len(middles) + 1), [0] * (len(middles) + 1), [0] * (len(middles) + 1)
    for pieces in pieces_of_row.values():
        for first, last, crosses, gap in _row_states(pieces, middles):
            counted: list[list[int]] = []
            if crosses:
                counted = [crossing]
            elif gap is not None:
                counted = [two_sided, wide] if gap >= _MIN_COLUMN_GAP_PT else [two_sided]
            for counts in counted:
                counts[first] += 1
                counts[last] -= 1
    best: tuple[tuple[int, int, float], int] | None = None
    places = zip(
        itertools.pairwise(edges),
        itertools.accumulate(crossing),
        itertools.accumulate(two_sided),
        itertools.accumulate(wide),
        strict=False,
    )
    for index, ((start, end), crossing_rows, two_sided_rows, wide_rows) in enumerate(places):
        if crossing_rows > allowed or wide_rows < _MIN_BLANK_COLUMN_ROWS:
            continue
        score = (-crossing_rows, two_sided_rows, end - start)
        if best is None or score > best[0]:
            best = (score, index)
    if best is None:
        return None
    middle = middles[best[1]]
    return middle, {row for row, pieces in pieces_of_row.items() if any(a < middle < b for a, b in pieces)}


def _with_value_columns_parted(grid: Grid, glyphs: Sequence[PlacedGlyph]) -> Grid:
    """가로선 표: 여러 열에 걸친 머리글이 열 사이 틈을 메워 한 열로 합쳐진 값들을, 행 대부분이 띄워 둔 자리에서 다시 나눈다.

    그 자리를 건너는 글이 있는 행의 칸은 두 열에 걸친 칸으로 둔다. 격자 안 글자가 _MAX_PARTED_TABLE_GLYPHS를 넘거나 나눈 열이
    _MAX_RULED_COLUMNS를 넘으면 나누지 않은 격자를 돌려준다.
    """
    xs, cells = list(grid.xs), list(grid.cells)
    in_rows = [glyph for glyph in glyphs if grid.ys[0] <= glyph.y <= grid.ys[-1]]
    row_of = [min(bisect_right(grid.ys, glyph.y) - 1, len(grid.ys) - 2) for glyph in in_rows]
    # 열마다 글자 전체를 다시 보지 않게 중심 x 차례로 두고 열 범위만 이분 탐색한다. NaN 중심은 어느 열에도 들지 않는다.
    by_x = sorted((glyph.x, order) for order, glyph in enumerate(in_rows) if not math.isnan(glyph.x))
    centres = [x for x, _ in by_x]
    if bisect_left(centres, xs[-1]) - bisect_left(centres, xs[0]) > _MAX_PARTED_TABLE_GLYPHS:
        return grid
    col = 0
    while col < len(xs) - 1:
        glyphs_of_row: dict[int, list[PlacedGlyph]] = {}
        # 행에는 글자를 받은 차례대로 넣는다. 같은 자리의 글자는 그 차례로 조각이 된다.
        in_column = by_x[bisect_left(centres, xs[col]) : bisect_left(centres, xs[col + 1])]
        for order in sorted(order for _, order in in_column):
            glyphs_of_row.setdefault(row_of[order], []).append(in_rows[order])
        cut = _cut_between_values({row: _row_pieces(found) for row, found in glyphs_of_row.items()})
        if cut is None:
            col += 1
            continue
        x, crossing_rows = cut
        edge = round(x, 3)
        # 고른 자리가 열 경계와 1/1000pt 안이면 반올림한 경계가 열 양끝 사이에 없다. 나누면 같은 열을 끝없이 다시 나눈다.
        if not xs[col] < edge < xs[col + 1]:
            col += 1
            continue
        if len(xs) - 1 == _MAX_RULED_COLUMNS:
            return grid
        parted: list[GridCell] = []
        for cell in cells:
            if cell.col > col:
                parted.append(replace(cell, col=cell.col + 1))
            elif cell.col + cell.col_span <= col:
                parted.append(cell)
            elif cell.col_span > 1 or cell.row in crossing_rows:
                parted.append(replace(cell, col_span=cell.col_span + 1))
            else:
                x0, y0, x1, y1 = cell.box
                parted.append(replace(cell, box=(x0, y0, edge, y1)))
                parted.append(replace(cell, col=col + 1, box=(edge, y0, x1, y1)))
        cells = parted
        xs.insert(col + 1, edge)
    if len(xs) == len(grid.xs):
        return grid
    return _grid_of_cells(tuple(xs), grid.ys, cells)


def _reads_as_one_cell_value(part: Sequence[PlacedGlyph]) -> bool:
    """한 칸의 값처럼 이어진 글인가. 글줄마다 글자 하나뿐인 글(자간을 벌린 단어의 한 글자)과 안에 넓은 빈칸이 있는 글줄(양쪽 맞춤 문장)은 아니다."""
    lines = _glyph_lines(part)
    if all(len(line) == 1 and line[0].char.isalpha() for line in lines):
        return False
    size = sorted(glyph.size for glyph in part)[len(part) // 2]
    return not any(
        after.left - before.right >= size * _MIN_BLANK_COLUMN_EM
        for line in lines
        for before, after in itertools.pairwise(line)
    )


def _text_extent(glyphs: Sequence[PlacedGlyph]) -> tuple[float, float]:
    return min(glyph.left for glyph in glyphs), max(glyph.right for glyph in glyphs)


def _set_like_its_column(
    part: Sequence[PlacedGlyph], column: tuple[float, float], others: Sequence[tuple[float, float]]
) -> bool:
    """칸 글이 그 열의 다른 칸 글과 왼쪽 끝이나 오른쪽 끝이 맞거나, 열 가운데에 놓였는가."""
    left, right = _text_extent(part)
    if abs((left + right) / 2 - (column[0] + column[1]) / 2) <= _SAME_COLUMN_PT:
        return True
    return any(abs(left - other[0]) <= _SAME_COLUMN_PT or abs(right - other[1]) <= _SAME_COLUMN_PT for other in others)


def _parted_in_a_row_beside(grid: Grid, cell: GridCell, col: int) -> bool:
    """칸 바로 위나 아래 행이 열 경계 col에서 서로 다른 칸으로 갈려 있는가."""
    rows = [row for row in (cell.row - 1, cell.row + cell.row_span) if 0 <= row < len(grid.ys) - 1]
    return any(grid.cell_at_position[(row, col - 1)] != grid.cell_at_position[(row, col)] for row in rows)


def with_spanning_cells_split(grid: Grid, glyphs: Sequence[PlacedGlyph]) -> Grid:
    """세로선이 빠져 여러 열이 합쳐진 칸을 열마다 나눈다.

    위나 아래 행이 안쪽 열 경계마다 갈려 있고, 칸 글도 그 경계마다 다른 글줄로 갈려 있으며, 나뉜 글이 열마다 한 칸의 값으로 있고 저마다 그 열의 다른 칸 글처럼 놓였을 때만 나눈다.
    경계를 건너는 글줄(가운데 맞춘 머리글, 가까이 붙은 글), 일부 열에만 있는 글, 열과 맞지 않게 늘어놓은 글(양식 칸의 선택지), 자간을 벌린 단어, 양쪽 맞춤 문장은 그대로 둔다.
    글줄을 가르지 않으므로 쪽 모델의 글자 조각은 이 규칙으로 바뀌지 않는다.
    측정함: ODL 밖 940건에서 이 규칙으로 바뀐 표는 기록 문서 docs/mission/pdftable21.md의 판정 표에 있다.
    """
    glyphs_of_cell: dict[int, list[PlacedGlyph]] = {}
    for glyph in glyphs:
        index = grid.cell_index_at(glyph.x, glyph.y)
        if index is not None:
            glyphs_of_cell.setdefault(index, []).append(glyph)
    extents_in_column: dict[int, list[tuple[float, float]]] = {}
    for index, inside in glyphs_of_cell.items():
        if grid.cells[index].col_span == 1:
            extents_in_column.setdefault(grid.cells[index].col, []).append(_text_extent(inside))
    cells: list[GridCell] = []
    for index, cell in enumerate(grid.cells):
        inside = glyphs_of_cell.get(index, [])
        columns = range(cell.col, cell.col + cell.col_span)
        parts = [[glyph for glyph in inside if grid.xs[col] <= glyph.x < grid.xs[col + 1]] for col in columns]
        if (
            cell.col_span == 1
            or not all(parts)
            or not all(_parted_in_a_row_beside(grid, cell, col) for col in columns[1:])
            or not all(_reads_as_one_cell_value(part) for part in parts)
            or not all(_text_parts_at(inside, grid.xs[col]) for col in columns[1:])
            or not all(
                _set_like_its_column(part, (grid.xs[col], grid.xs[col + 1]), extents_in_column.get(col, ()))
                for col, part in zip(columns, parts, strict=True)
            )
        ):
            cells.append(cell)
            continue
        for col in columns:
            borders = replace(
                cell.borders,
                left=cell.borders.left if col == columns[0] else _NO_BORDER,
                right=cell.borders.right if col == columns[-1] else _NO_BORDER,
            )
            box = (round(grid.xs[col], 3), cell.box[1], round(grid.xs[col + 1], 3), cell.box[3])
            cells.append(replace(cell, col=col, col_span=1, box=box, borders=borders))
    if len(cells) == len(grid.cells):
        return grid
    return _grid_of_cells(grid.xs, grid.ys, cells)


def _column_merged_into_left_cells(
    xs: Sequence[float], cells: Sequence[GridCell], col: int, points: Sequence[tuple[float, float]]
) -> tuple[list[float], list[GridCell]] | None:
    """col 열만 차지한 칸이 모두 비었고 왼쪽 칸과 행 나눔이 같으면 왼쪽 칸에 합친 (열 경계, 칸)을 돌려준다."""
    cell_at = {(row, c): index for index, cell in enumerate(cells) for row, c in _positions(cell)}
    own = [index for index, cell in enumerate(cells) if cell.col == col]
    lefts = {index: cell_at[(cells[index].row, col - 1)] for index in own}
    if any(
        cells[index].col_span > 1
        or _has_point(cells[index].box, points)
        or (cells[lefts[index]].row, cells[lefts[index]].row_span) != (cells[index].row, cells[index].row_span)
        for index in own
    ):
        return None
    merged = {
        lefts[index]: replace(
            cells[lefts[index]],
            col_span=cells[lefts[index]].col_span + 1,
            box=(*cells[lefts[index]].box[:2], *cells[index].box[2:]),
            borders=replace(cells[lefts[index]].borders, right=cells[index].borders.right),
        )
        for index in own
    }
    kept = [merged.get(index, cell) for index, cell in enumerate(cells) if index not in own]
    shifted = [
        replace(
            cell,
            col=cell.col - (cell.col > col),
            col_span=cell.col_span - (cell.col < col < cell.col + cell.col_span),
        )
        for cell in kept
    ]
    return [*xs[:col], *xs[col + 1 :]], shifted


def _drawn_height(cells: Sequence[GridCell], col: int) -> float:
    """열 경계 col에서 시작하는 칸 가운데 왼쪽 변이 그린 선인 칸의 높이 합."""
    return sum(cell.box[3] - cell.box[1] for cell in cells if cell.col == col and cell.borders.left.style != "none")


def _strip_given_to_a_neighbour(
    xs: Sequence[float], cells: Sequence[GridCell], col: int, points: Sequence[tuple[float, float]]
) -> tuple[list[float], list[GridCell]] | None:
    """글이 없는 좁은 col 열(띠)을 이웃 열에 넘긴 (열 경계, 칸)을 돌려준다. 띠의 두 경계 가운데 그린 선이 적은 쪽을 지운다.

    띠만 차지한 칸은 없어지고, 띠에서 끝나거나 시작해 이웃 열로 이어진 칸은 띠를 내준다. 없어지거나 띠를 내주는 칸의 띠 안에 글이 있으면 넘기지 않는다.
    """
    if col == 0:
        to_left = False
    elif col == len(xs) - 2:
        to_left = True
    else:
        to_left = _drawn_height(cells, col) <= _drawn_height(cells, col + 1)
    gone = col if to_left else col + 1
    strip = (xs[col], xs[col + 1])
    moved: list[GridCell] = []
    for cell in cells:
        first, end = cell.col, cell.col + cell.col_span
        box = cell.box
        only_strip = (first, end) == (col, col + 1)
        loses_strip = (first == col and end > col + 1) if to_left else (end == col + 1 and first < col)
        if (only_strip or loses_strip) and _has_point((strip[0], box[1], strip[1], box[3]), points):
            return None
        if only_strip:
            continue
        if to_left and first == col:
            first, box = col + 1, (round(strip[1], 3), box[1], box[2], box[3])
        elif to_left and end == col:
            end, box = col + 1, (box[0], box[1], round(strip[1], 3), box[3])
        elif not to_left and end == col + 1:
            end, box = col, (box[0], box[1], round(strip[0], 3), box[3])
        elif not to_left and first == col + 1:
            first, box = col, (round(strip[0], 3), box[1], box[2], box[3])
        first, end = first - (first > gone), end - (end > gone)
        moved.append(replace(cell, col=first, col_span=end - first, box=box))
    return [*xs[:gone], *xs[gone + 1 :]], moved


def _empty_narrow_columns_merged(grid: Grid, points: Sequence[tuple[float, float]], give_strips: bool) -> Grid:
    """글이 없는 좁은 열을 이웃 열에 합친다.

    그 열만 차지한 칸이 모두 비었고 왼쪽 칸과 행 나눔이 같으면 왼쪽 칸에 합친다. give_strips면 그렇지 않은 열도 열이 셋 이상일 때
    띠를 이웃 열에 넘긴다(칸 면 안에 겹쳐 칠한 문단 면의 여백).
    """
    xs, cells = list(grid.xs), list(grid.cells)
    for col in range(len(xs) - 2, -1, -1):
        if xs[col + 1] - xs[col] >= _MAX_EMPTY_COLUMN_PT:
            continue
        merged = _column_merged_into_left_cells(xs, cells, col, points) if col else None
        if merged is None and give_strips and len(xs) > 3:
            merged = _strip_given_to_a_neighbour(xs, cells, col, points)
        if merged is not None:
            xs, cells = merged
    if len(xs) == len(grid.xs):
        return grid
    return _grid_of_cells(tuple(xs), grid.ys, cells)


def _has_point(box: Box, points: Sequence[tuple[float, float]]) -> bool:
    return any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in points)


def _positions(cell: GridCell) -> list[tuple[int, int]]:
    return [
        (row, col)
        for row in range(cell.row, cell.row + cell.row_span)
        for col in range(cell.col, cell.col + cell.col_span)
    ]


def _open_sided_with_a_ruled_top(grid: Grid) -> bool:
    """양옆에 그린 세로선이 없고 맨 위는 그린 가로선인 격자인가."""
    last_col = len(grid.xs) - 1
    return all(
        (cell.col > 0 or cell.borders.left.style == "none")
        and (cell.col + cell.col_span < last_col or cell.borders.right.style == "none")
        and (cell.row > 0 or cell.borders.top.style != "none")
        for cell in grid.cells
    )


def _with_header_row_above_the_top_rule(grid: Grid, points: Sequence[tuple[float, float]]) -> Grid:
    """양옆이 열린 표의 맨 위 가로선 바로 위에, 열마다 가운데 놓인 글이 두 열 이상 있으면 선 없는 머리 행으로 붙인다.

    표 폭 밖까지 이어진 글줄(본문), 열 경계를 건너는 글(표 제목), 열 가운데에서 벗어난 글(왼쪽 제목·오른쪽 단위 표기)이 있으면 붙이지 않는다.
    """
    top = grid.ys[0]
    if len(grid.xs) - 1 < _MIN_RULED_COLUMNS or len(grid.ys) < 3 or not _open_sided_with_a_ruled_top(grid):
        return grid
    above = [(x, y) for x, y in points if top - _MAX_HEADER_ROW_PT < y < top]
    inside = sorted(x for x, _ in above if grid.xs[0] <= x <= grid.xs[-1])
    if not inside or len(inside) != len(above):
        return grid
    pieces = [[inside[0]]]
    for x in inside[1:]:
        if x - pieces[-1][-1] >= _MIN_COLUMN_GAP_PT:
            pieces.append([x])
        else:
            pieces[-1].append(x)
    columns = set()
    for piece in pieces:
        col = min(bisect_right(grid.xs, piece[0]) - 1, len(grid.xs) - 2)
        width = grid.xs[col + 1] - grid.xs[col]
        off_centre = abs((piece[0] + piece[-1]) / 2 - (grid.xs[col] + grid.xs[col + 1]) / 2)
        if piece[-1] >= grid.xs[col + 1] or off_centre > width * _MAX_HEADER_OFF_CENTRE:
            return grid
        columns.add(col)
    if len(columns) < _MIN_RULED_COLUMNS:
        return grid
    ys = (min(y for _, y in above) - _SAME_TEXT_ROW_PT, *grid.ys)
    cells = [*_borderless_rows(grid.xs, ys, 0, 1), *(replace(cell, row=cell.row + 1) for cell in grid.cells)]
    return _grid_of_cells(grid.xs, ys, cells)


def grids_with_text(
    grids: Sequence[Grid],
    points: Sequence[tuple[float, float]],
    rule_bands: Sequence[RuleBand] = (),
    *,
    on_drawn_page: bool = False,
    glyphs: Sequence[PlacedGlyph] = (),
) -> list[Grid]:
    """글자 위치(points)를 보고 표가 될 격자를 위에서 아래 차례로 고른다. 후보가 겹치면 find_grids의 앞 순위가 이긴다.

    on_drawn_page는 격자가 쪽에 그린 선과 면에서 나왔다는 뜻이다(find_grids). 그린 선과 면의 변을 가려 쓰는 규칙은 그때만 건다.
    스캔 그림에서 찾은 선의 격자(grids_from_rules)는 선이 모두 같은 종류라 예전 규칙만 쓴다.
    glyphs(글자의 가로 범위와 크기)를 주면 가로선 표의 열을 값 사이 틈으로 더 나눈다.
    """
    ruled_grids = [ruled for band in rule_bands if (ruled := _ruled_grid(band, points)) is not None]
    if glyphs:
        ruled_grids = [_with_value_columns_parted(ruled, glyphs) for ruled in ruled_grids]
    # 버린 세 칸 띠가 같은 자리의 다른 후보(머리 행까지 그은 선 격자)를 가리지 않게, 띠를 버리면 그 띠를 빼고 다시 고른다.
    dropped: list[Grid] = []
    while True:
        accepted: list[Grid] = []
        for grid in grids:
            if any(grid is strip for strip in dropped):
                continue
            # 가로선 표 안에 통째로 든 여러 열 격자는 줄무늬 행의 칸 면이다. 가로선 표가 행과 열을 정한다.
            # 1열 격자(줄마다 칠한 코드 상자)는 그대로 둔다. 가로선 표가 글 사이 빈칸으로 열을 잘못 나누기 때문이다.
            inside_ruled = any(_box_within(grid.box, ruled.box) for ruled in ruled_grids)
            if inside_ruled and len(grid.xs) - 1 >= _MIN_RULED_COLUMNS:
                continue
            if _has_enough_text(grid, points) and not any(_boxes_overlap(grid.box, kept.box) for kept in accepted):
                accepted.append(grid)
        accepted.sort(key=lambda grid: (grid.ys[0], grid.xs[0]))
        kept_grids, strips = _one_row_grids_settled(_stitched_runs(accepted, points), points)
        if not strips:
            break
        dropped.extend(strips)
    # 빈 열 합치기는 한 행 띠 고르기 뒤에 한다. 먼저 하면 칸 사이 빈 틈이 있는 제목 상자가 다 찬 띠가 되어 표로 늘어난다.
    settled = [_empty_narrow_columns_merged(grid, points, give_strips=on_drawn_page) for grid in kept_grids]
    if on_drawn_page:
        settled = [_with_header_row_above_the_top_rule(grid, points) for grid in settled]
    for ruled in ruled_grids:
        if not any(_boxes_overlap(ruled.box, kept.box) for kept in settled):
            settled.append(ruled)
    settled.sort(key=lambda grid: (grid.ys[0], grid.xs[0]))
    return settled


@dataclass(frozen=True)
class TextLine:
    """표 밖 글줄 하나. spans는 빈칸 아닌 글자의 가로 범위를 왼쪽부터 담는다."""

    baseline: float
    size: float
    bold: bool
    spans: tuple[tuple[float, float], ...]
    #: 빈칸을 뺀 글. 같은 쪽에서 되풀이된 머리 행을 알아볼 때만 쓴다.
    text: str = ""


def _text_line_rows(lines: Sequence[TextLine]) -> list[list[TextLine]]:
    rows: list[list[TextLine]] = []
    for line in sorted(lines, key=lambda found: (found.baseline, found.spans[0][0])):
        if rows and line.baseline - rows[-1][0].baseline < _SAME_TEXT_ROW_PT:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [sorted(row, key=lambda line: line.spans[0][0]) for row in rows]


def _text_columns(rows: Sequence[Sequence[TextLine]]) -> list[tuple[float, float]]:
    """글줄 가로 범위를 겹치거나 _MIN_COLUMN_GAP_PT보다 가까운 것끼리 합쳐 열 범위를 왼쪽부터 돌려준다."""
    columns: list[tuple[float, float]] = []
    for left, right in sorted((line.spans[0][0], line.spans[-1][1]) for row in rows for line in row):
        if columns and left - columns[-1][1] < _MIN_COLUMN_GAP_PT:
            columns[-1] = (columns[-1][0], max(columns[-1][1], right))
        else:
            columns.append((left, right))
    return columns


def _header_column_edges(header: Sequence[TextLine], columns: Sequence[tuple[float, float]]) -> list[float] | None:
    """열 사이 틈마다 머리 행을 나눌 빈칸의 가운데를 돌려준다. 나눌 곳이 없는 틈이 있으면 None이다.

    글줄 사이 빈칸은 틈에 걸치면 쓰고, 글줄 안 단어 사이 빈칸은 다음 열 글의 왼쪽 끝과 맞을 때만 쓴다.
    """
    pieces = sorted((line.spans[0][0], line.spans[-1][1]) for line in header)
    line_blanks = [
        (-math.inf, pieces[0][0]),
        *((before[1], after[0]) for before, after in itertools.pairwise(pieces)),
        (pieces[-1][1], math.inf),
    ]
    word_blanks = [
        (before[1], after[0])
        for line in header
        for before, after in itertools.pairwise(line.spans)
        if after[0] - before[1] >= line.size * _MIN_WORD_GAP_EM
    ]
    edges: list[float] = []
    for (_, gap_start), (gap_end, _) in itertools.pairwise(columns):
        shared = [(max(left, gap_start), min(right, gap_end)) for left, right in line_blanks]
        shared = [(left, right) for left, right in shared if left < right]
        if shared:
            widest = max(shared, key=lambda blank: blank[1] - blank[0])
            edges.append((widest[0] + widest[1]) / 2)
            continue
        aligned = [
            (left, right)
            for left, right in word_blanks
            if left >= gap_start and abs(right - gap_end) <= _SAME_COLUMN_PT
        ]
        if not aligned:
            return None
        edges.append((aligned[0][0] + aligned[0][1]) / 2)
    return edges


def _text_grid(header: Sequence[TextLine], body: Sequence[Sequence[TextLine]]) -> Grid | None:
    columns = _text_columns(body)
    if len(columns) < _MIN_TEXT_TABLE_COLUMNS:
        return None
    edges = _header_column_edges(header, columns)
    if edges is None:
        return None
    rows = [header, *body]
    left = min(line.spans[0][0] for row in rows for line in row)
    right = max(line.spans[-1][1] for row in rows for line in row)
    xs = (left, *edges, right)
    # 머리글이 빈 열이 있으면 머리 행이 아니라 열 위에 걸친 제목 줄이다.
    header_columns = {bisect_right(xs, (left + right) / 2) - 1 for line in header for left, right in line.spans}
    if len(header_columns) < len(xs) - 1:
        return None
    tops = [min(line.baseline - line.size * _TEXT_ASCENT for line in row) for row in rows]
    bottoms = [max(line.baseline + line.size * _TEXT_DESCENT for line in row) for row in rows]
    ys = (tops[0], *((above + below) / 2 for above, below in zip(bottoms, tops[1:], strict=False)), bottoms[-1])
    rounded_xs = tuple(round(x, 3) for x in xs)
    return _grid_of_cells(rounded_xs, ys, _borderless_rows(rounded_xs, ys, 0, len(rows)))


def _crossed_by_rule(box: Box, vertical_rules: Sequence[Box]) -> bool:
    return any(box[0] < rule[0] < box[2] and rule[1] < box[3] and rule[3] > box[1] for rule in vertical_rules)


def find_text_grids(lines: Sequence[TextLine], taken: Sequence[Grid], vertical_rules: Sequence[Box] = ()) -> list[Grid]:
    """선 없는 표: 온통 굵은 머리 행 바로 아래에 넓은 틈으로 나뉜 행이 이어지고 열이 셋 이상이면 표로 본다.

    본문은 _MIN_TEXT_TABLE_ROWS행 이상이어야 하지만, 머리 행 글이 이 쪽에서 먼저 찾은 선 없는 표의 머리 행과 같으면 한 행이어도 받는다.
    taken과 겹치거나 그린 세로선이 지나가면 버린다. 세로선이 있는 곳은 선 격자를 찾지 못한 선 있는 표라 열을 글로 짐작하면 틀린다.
    """
    rows = _text_line_rows(lines)
    grids: list[Grid] = []
    header_texts: set[str] = set()
    index = 0
    while index < len(rows):
        header = rows[index]
        size = max(line.size for line in header)
        body: list[list[TextLine]] = []
        previous = header[0].baseline
        for row in rows[index + 1 :]:
            if len(row) < _MIN_RULED_COLUMNS or row[0].baseline - previous > size * _MAX_TEXT_ROW_STEP_RATIO:
                break
            body.append(row)
            previous = row[0].baseline
        grid = None
        header_text = "".join(line.text for line in header)
        min_rows = 1 if header_text and header_text in header_texts else _MIN_TEXT_TABLE_ROWS
        if all(line.bold for line in header) and len(body) >= min_rows:
            grid = _text_grid(header, body)
        if (
            grid is None
            or any(_boxes_overlap(grid.box, kept.box) for kept in taken)
            or _crossed_by_rule(grid.box, vertical_rules)
        ):
            index += 1
            continue
        grids.append(grid)
        header_texts.add(header_text)
        index += 1 + len(body)
    return grids


def table_element(
    table_id: str, page_number: int, grid: Grid, paragraphs_of_cell: Mapping[int, Sequence[Element]]
) -> Element:
    cells = []
    for index, cell in enumerate(grid.cells):
        cell_id = page_cell(table_id, cell.row, cell.col)
        info = CellInfo(cell.row, cell.col, cell.row_span, cell.col_span, False, cell.borders)
        cells.append(
            Element(
                id=cell_id,
                kind=Kind.TABLE_CELL,
                source_address=cell_id,
                method=Method.RULE,
                anchors=(Anchor(page_number, (cell.box,)),),
                children=tuple(paragraphs_of_cell.get(index, ())),
                cell=info,
            )
        )
    return Element(
        id=table_id,
        kind=Kind.TABLE,
        source_address=table_id,
        method=Method.RULE,
        anchors=(Anchor(page_number, (grid.box,)),),
        children=tuple(cells),
        table=TableInfo(len(grid.ys) - 1, len(grid.xs) - 1),
    )
