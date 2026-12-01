"""선 없는 표(줄무늬·칠한 칸·세로선만 있는 표): 여러 행이 함께 비워 둔 세로 띠를 열 경계로 삼아 OCR 줄 묶음을 격자로 만든다.

문턱은 parse-gold 영어 이미지의 표 12개 문서에서, 칸 안 줄 간격만 한국어 쪽 하나를 더해 측정했다. 행 병합은 만들지 않는다.
"""

from __future__ import annotations

import itertools
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from docengine.engines.image.page_model import OcrLine, PageScale, rows_of_lines
from docengine.engines.pdf.tables import Grid, GridCell
from docengine.model import Border, Borders

if TYPE_CHECKING:
    import numpy
    from numpy.typing import NDArray

#: 열 사이로 보는 가로 틈의 하한(줄 높이 배수). 측정함: 영어 표의 가장 좁은 열 틈(번호 열과 이름 열)은 0.44배였다.
_MIN_COLUMN_GAP = 0.3
#: 표 행 사이 빈 높이 상한(줄 높이 배수). 이보다 멀면 표가 끝난다. 검증 안 됨: 줄무늬 표 행 간격에 여유를 둔 값.
_MAX_ROW_GAP = 1.5
#: 한 칸 안 줄로 보는 위아래 줄 가운데 거리의 상한(줄 높이 배수). OCR 상자는 이웃 행과도 맞닿아 틈으로는 가를 수 없다.
#: 측정함: 영어 045·046에서 칸 안 줄은 0.8배(30·32화소), 표 행 사이는 1.07배 이상이었다. 한국어 hwpctl_ParameterSetID_Item의
#: 한 줄 행 사이는 0.96배(44/46화소)였다.
_WRAPPED_LINE_PITCH = 0.9
#: 같은 열에서 세로 가운데가 이만큼(줄 높이 배수) 안이면 한 줄의 조각이다. 한국어 OCR은 칸 글을 단어마다 다른 상자로 읽기도 한다.
_SAME_LINE_PITCH = 0.3
#: 세로 띠를 가로지르는 상자(여러 열 머리글)를 이 비율의 행까지 허용한다. 검증 안 됨: 머리글 한두 행을 어림한 값.
_SPANNING_ROW_SHARE = 0.25
_MIN_TABLE_ROWS = 3
#: 글자(문자) 든 줄이 이 비율보다 적은 구간은 차트 눈금이다. 측정함: 영어 078의 차트 눈금 구간은 0%, 같은 쪽 수치 표는 23%였다.
_MIN_WORD_LINE_SHARE = 0.15
#: 한 열의 줄 가운데 이 비율 이상이 열 폭의 _FULL_LINE_SHARE 넘게 차면 양쪽 맞춤 본문 단이다. 측정함: 영어 008 각주 두 단.
_MIN_FULL_LINES = 0.6
_FULL_LINE_SHARE = 0.85
_MIN_PROSE_COLUMN_LINES = 3
#: 본문 단으로 보는 열의 평균 글자 수 하한. 측정함: 영어 083의 숫자 열(「4.2%」)은 폭이 고르지만 5자 안팎이었다.
_MIN_PROSE_CHARS = 20
#: 두 열 구간에서 오른쪽 칸이 이 비율 이상 쪽 번호면 목차다. 측정함: 영어 016·018의 목차 쪽이 표로 잡혔다.
_MIN_PAGE_NUMBER_SHARE = 0.6
_PAGE_NUMBER = re.compile(r"[.·…\s]*(?:\d{1,4}|[ivxlcdm]{1,6})", re.IGNORECASE)
#: 두 열 짜리는 칸 글이 이보다 길면 표가 아니라 두 단 본문이다. 측정함: 영어 두 단 쪽의 줄은 40자 안팎, 두 열 표 칸은 25자 아래였다.
_MAX_TWO_COLUMN_CELL_CHARS = 30
#: 칸 글 평균이 이보다 길면 표가 아니라 들여쓴 본문 묶음이다. 검증 안 됨: 어림한 값.
_MAX_CELL_CHARS = 45
#: 칸이 이 비율보다 적게 차고 줄의 _MIN_NUMBER_LINE_SHARE 이상이 숫자면 차트 눈금·값 라벨이다.
#: 측정함: 표본 밖 차트 둘(ODL 071 0.31·0.71, 128 0.44·0.83), 진짜 선 없는 표는 영어 0.77 이상·한국어 0.45 이상 차 있었다.
_MIN_FILLED_CELL_SHARE = 0.5
_MIN_NUMBER_LINE_SHARE = 0.6
_NUMBER = re.compile(r"[\d\s.,%()+\-−–]+")
#: 표 위 _FIGURE_BAND_LINES 줄 높이 띠의 글 밖 그림 잉크가 이 비율 이상이면 차트 축 아래 범주 라벨이다.
#: 측정함: 표본 밖 ODL 038 차트 0.319, 위에 차트가 있는 진짜 표 parse-gold 078 0.187, 정답에 없는 머리 상자 kr_156369178 0.250, 다른 격자 35개 0.05 이하. 사례가 적어 검증은 약하다.
_MAX_FIGURE_INK_ABOVE = 0.25
_FIGURE_BAND_LINES = 2.0
#: 그림 잉크로 보는 밝기 상한. 측정에 쓴 값이며 다른 값으로 비교하지 않았다.
_FIGURE_DARK_LEVEL = 160
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)


def _split_row(row: Sequence[OcrLine], height: float) -> bool:
    ordered = sorted(row, key=lambda line: line.box[0])
    return any(
        after.box[0] - before.box[2] >= height * _MIN_COLUMN_GAP for before, after in itertools.pairwise(ordered)
    )


def _regions(lines: Sequence[OcrLine], height: float) -> list[list[OcrLine]]:
    """틈으로 나뉜 상자가 둘 이상인 행이 셋 이상 가깝게 이어지는 구간. 앞 줄과 줄 간격이 칸 안 줄인 한 상자 행은 끼워 넣는다."""
    regions: list[list[OcrLine]] = []
    current: list[list[OcrLine]] = []
    split_rows = 0

    def close() -> None:
        while current and not _split_row(current[-1], height):
            current.pop()
        if split_rows >= _MIN_TABLE_ROWS:
            regions.append([line for row in current for line in row])

    for row in rows_of_lines(lines):
        top = min(line.box[1] for line in row)
        near = bool(current) and top - max(line.box[3] for line in current[-1]) <= height * _MAX_ROW_GAP
        if _split_row(row, height):
            if not near:
                close()
                current, split_rows = [], 0
            current.append(row)
            split_rows += 1
            continue
        wrapped = bool(current) and any(
            0 < _middle(row[0]) - _middle(line) <= height * _WRAPPED_LINE_PITCH
            and line.box[0] < row[0].box[2]
            and row[0].box[0] < line.box[2]
            for line in current[-1]
        )
        if wrapped and split_rows:
            current.append(row)
            continue
        close()
        current, split_rows = [], 0
    close()
    return regions


def _column_edges(lines: Sequence[OcrLine], height: float, rows: int) -> list[float] | None:
    """열 경계(왼쪽 끝, 띠 가운데들, 오른쪽 끝). 띠는 상자가 행 수의 일부만 지나는 가로 구간이다."""
    left, right = min(line.box[0] for line in lines), max(line.box[2] for line in lines)
    edges = sorted({left, right, *(x for line in lines for x in (line.box[0], line.box[2]))})
    allowed = int(rows * _SPANNING_ROW_SHARE)
    channels: list[tuple[float, float]] = []
    reach = height * _MIN_COLUMN_GAP
    for start, end in itertools.pairwise(edges):
        middle = (start + end) / 2
        covering = [line for line in lines if line.box[0] <= middle <= line.box[2]]
        # 덮는 상자는 띠 양쪽으로 넘어 뻗는 여러 열 머리글일 때만 허용한다. 값보다 넓은 머리글이 끝나는 곳은 띠가 아니다.
        crossing = all(line.box[0] <= start - reach and line.box[2] >= end + reach for line in covering)
        if len(covering) <= allowed and crossing:
            if channels and channels[-1][1] == start:
                channels[-1] = (channels[-1][0], end)
            else:
                channels.append((start, end))
    wide = [(start, end) for start, end in channels if end - start >= height * _MIN_COLUMN_GAP]
    if not wide:
        return None
    return [left, *((start + end) / 2 for start, end in wide), right]


@dataclass
class _Block:
    """한 칸의 줄 묶음."""

    first: int
    last: int
    top: float
    bottom: float
    lines: list[OcrLine] = field(default_factory=list)
    #: 마지막 줄의 세로 가운데. 한 줄의 조각은 평균을 쓴다.
    middle: float = 0.0
    pieces: int = 1

    def add(self, line: OcrLine, same_line: bool) -> None:
        self.lines.append(line)
        self.top = min(self.top, line.box[1])
        self.bottom = max(self.bottom, line.box[3])
        if same_line:
            self.middle = (self.middle * self.pieces + _middle(line)) / (self.pieces + 1)
            self.pieces += 1
        else:
            self.middle, self.pieces = _middle(line), 1


def _middle(line: OcrLine) -> float:
    return (line.box[1] + line.box[3]) / 2


def _blocks(lines: Sequence[OcrLine], edges: Sequence[float], height: float) -> list[_Block]:
    columns = len(edges) - 1

    def column_of(x: float) -> int:
        return next((i for i in range(columns) if x < edges[i + 1]), columns - 1)

    blocks: list[_Block] = []
    for line in sorted(lines, key=_middle):
        first = column_of(line.box[0] + height * _MIN_COLUMN_GAP)
        last = max(first, column_of(line.box[2] - height * _MIN_COLUMN_GAP))
        above = next((block for block in reversed(blocks) if (block.first, block.last) == (first, last)), None)
        if above is not None:
            pitch = _middle(line) - above.middle
            if pitch <= height * _SAME_LINE_PITCH:
                above.add(line, same_line=True)
                continue
            if pitch <= height * _WRAPPED_LINE_PITCH:
                above.add(line, same_line=False)
                continue
        blocks.append(_Block(first, last, line.box[1], line.box[3], [line], _middle(line)))
    return blocks


def _rows(blocks: Sequence[_Block]) -> list[list[_Block]]:
    """세로 가운데가 앞 행 범위 안에 드는 칸 묶음을 한 행으로 모은다. OCR 상자는 위아래로 넓혀져 이웃 행과 몇 화소 겹친다."""
    rows: list[list[_Block]] = []
    bottom = 0.0
    for block in sorted(blocks, key=lambda item: (item.top + item.bottom) / 2):
        if rows and (block.top + block.bottom) / 2 < bottom:
            rows[-1].append(block)
            bottom = max(bottom, block.bottom)
        else:
            rows.append([block])
            bottom = block.bottom
    return rows


def _right_column_is_page_numbers(rows: Sequence[Sequence[_Block]]) -> bool:
    right = [block for row in rows for block in row if block.first == 1]
    numbers = sum(all(_PAGE_NUMBER.fullmatch(line.text.strip()) for line in block.lines) for block in right)
    return bool(right) and numbers >= len(right) * _MIN_PAGE_NUMBER_SHARE


def _has_prose_column(lines: Sequence[OcrLine], edges: Sequence[float]) -> bool:
    for left, right in itertools.pairwise(edges):
        inside = [line for line in lines if left <= (line.box[0] + line.box[2]) / 2 < right]
        if (
            len(inside) < _MIN_PROSE_COLUMN_LINES
            or statistics.fmean(len(line.text) for line in inside) < _MIN_PROSE_CHARS
        ):
            continue
        widest = max(line.box[2] for line in inside) - min(line.box[0] for line in inside)
        full = sum(line.box[2] - line.box[0] >= widest * _FULL_LINE_SHARE for line in inside)
        if full >= len(inside) * _MIN_FULL_LINES:
            return True
    return False


def figure_ink(gray: NDArray[numpy.int16], lines: Sequence[OcrLine]) -> NDArray[numpy.bool_]:
    """OCR 상자 밖의 어두운 화소(차트 막대·그림선·표 선)."""
    import numpy as np

    outside_text = np.ones(gray.shape, dtype=bool)
    for line in lines:
        x0, y0, x1, y1 = (round(value) for value in line.box)
        outside_text[max(0, y0) : y1, max(0, x0) : x1] = False
    ink: NDArray[numpy.bool_] = (gray < _FIGURE_DARK_LEVEL) & outside_text
    return ink


def _chart_labels(lines: Sequence[OcrLine], rows: Sequence[Sequence[_Block]], columns: int) -> bool:
    filled = {
        (number, col) for number, row in enumerate(rows) for block in row for col in range(block.first, block.last + 1)
    }
    numbers = sum(bool(_NUMBER.fullmatch(line.text.strip())) for line in lines)
    return len(filled) < len(rows) * columns * _MIN_FILLED_CELL_SHARE and numbers >= len(lines) * _MIN_NUMBER_LINE_SHARE


def _under_a_figure(ink: NDArray[numpy.bool_], left: float, top: float, right: float, height: float) -> bool:
    first_row, last_row = round(top - height * _FIGURE_BAND_LINES), round(top)
    band = ink[max(0, first_row) : max(0, last_row), max(0, round(left)) : max(0, round(right))]
    return bool(band.size) and float(band.mean()) >= _MAX_FIGURE_INK_ABOVE


def _grid(lines: Sequence[OcrLine], height: float, scale: PageScale, ink: NDArray[numpy.bool_] | None) -> Grid | None:
    split_rows = len(rows_of_lines(lines))
    edges = _column_edges(lines, height, split_rows)
    if edges is None:
        return None
    columns = len(edges) - 1
    chars = [len(line.text) for line in lines]
    if statistics.fmean(chars) > _MAX_CELL_CHARS or (
        columns == 2 and statistics.median(chars) > _MAX_TWO_COLUMN_CELL_CHARS
    ):
        return None
    if sum(any(char.isalpha() for char in line.text) for line in lines) < len(lines) * _MIN_WORD_LINE_SHARE:
        return None
    rows = _rows(_blocks(lines, edges, height))
    if (columns == 2 and _right_column_is_page_numbers(rows)) or _has_prose_column(lines, edges):
        return None
    if (
        sum(len({col for block in row for col in range(block.first, block.last + 1)}) >= 2 for row in rows)
        < _MIN_TABLE_ROWS
    ):
        return None
    if _chart_labels(lines, rows, columns):
        return None
    pad = height * 0.25
    tops = [min(block.top for block in row) for row in rows]
    if ink is not None and _under_a_figure(ink, edges[0] - pad, tops[0] - pad, edges[-1] + pad, height):
        return None
    bottoms = [max(block.bottom for block in row) for row in rows]
    ys_px = [
        tops[0] - pad,
        *((above + below) / 2 for above, below in zip(bottoms, tops[1:], strict=False)),
        bottoms[-1] + pad,
    ]
    xs_px = [edges[0] - pad, *edges[1:-1], edges[-1] + pad]
    xs = tuple(round(x * scale.x, 3) for x in xs_px)
    ys = tuple(round(y * scale.y, 3) for y in ys_px)
    cells: list[GridCell] = []
    for row, members in enumerate(rows):
        taken: set[int] = set()
        for block in sorted(members, key=lambda item: item.first):
            span = set(range(block.first, block.last + 1))
            if block.last > block.first and not taken & span:
                taken |= span
                box = (xs[block.first], ys[row], xs[block.last + 1], ys[row + 1])
                cells.append(GridCell(row, block.first, 1, block.last - block.first + 1, box, _NO_BORDERS))
        cells.extend(
            GridCell(row, col, 1, 1, (xs[col], ys[row], xs[col + 1], ys[row + 1]), _NO_BORDERS)
            for col in range(columns)
            if col not in taken
        )
    cells.sort(key=lambda cell: (cell.row, cell.col))
    cell_at_position = {
        (cell.row, col): index for index, cell in enumerate(cells) for col in range(cell.col, cell.col + cell.col_span)
    }
    return Grid(xs, ys, tuple(cells), cell_at_position)


def find_aligned_grids(
    lines: Sequence[OcrLine], scale: PageScale, ink: NDArray[numpy.bool_] | None = None
) -> list[Grid]:
    """lines는 그은 선 표 밖의 OCR 줄이다. ink(figure_ink)를 주면 차트 축 아래 라벨을 뺀다. 격자 좌표는 쪽 좌표(pt)다."""
    if not lines:
        return []
    height = statistics.median(line.box[3] - line.box[1] for line in lines)
    grids = []
    for region in _regions(lines, height):
        # 칸 안 줄·행 간격은 구간 안 글 높이로 잰다. 쪽 중앙값에는 큰 제목 줄이 섞인다.
        grid = _grid(region, statistics.median(line.box[3] - line.box[1] for line in region), scale, ink)
        if grid is not None:
            grids.append(grid)
    return grids


def reads_as_one_table(lines: Sequence[OcrLine]) -> bool:
    """줄 전체가 선 없는 표 하나의 행으로 읽히는지(그림 잉크 판정 없이). 단 나누기가 2열 표를 두 단으로 가르지 않게 한다."""
    if not lines:
        return False
    height = statistics.median(line.box[3] - line.box[1] for line in lines)
    regions = _regions(lines, height)
    return (
        len(regions) == 1
        and len(regions[0]) == len(lines)
        and _grid(regions[0], height, PageScale(1.0, 1.0), None) is not None
    )
