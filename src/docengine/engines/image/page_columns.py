"""여러 단 쪽을 단으로 나눈다. 위아래로 이어진 줄들이 함께 비워 둔 세로 띠(상자 안 잉크 기준)를 단 사이로 본다.

OCR 상자는 단 사이에서 맞닿거나 두 단의 줄을 한 상자로 합치므로, 상자 틈이 아니라 상자 안 잉크 열로 띠를 찾는다.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from docengine.engines.image.aligned_tables import reads_as_one_table
from docengine.engines.image.page_model import OcrLine, char_right, dark_in_box, line_piece

if TYPE_CHECKING:
    import numpy
    from numpy.typing import NDArray

#: 단 사이로 보는 빈 띠 폭의 하한(줄 높이 배수). 측정함: 표본 밖 ODL 039의 단 사이 잉크 틈은 26화소(0.68배)였다.
_MIN_GUTTER = 0.4
#: 띠 후보를 옮겨 가며 보는 간격(줄 높이 배수). 띠 하한보다 좁아야 가장 좁은 띠도 한 번은 지난다.
_SCAN_STEP = 0.25
#: 띠 양쪽에 단 폭을 채운 줄이 이만큼 있어야 본문 단이다. 측정함: 한국어 양쪽 맞춤 본문의 넓은 단어 사이가 세 줄 넘게 맞는 쪽이 있었다.
_MIN_FULL_LINES = 3
#: 단 폭(줄 왼쪽 끝 20 백분위부터 오른쪽 끝 80 백분위까지)의 이 비율을 채운 줄이 단을 채운 줄이다. aligned_tables의 본문 단 판정과 같은 값.
_FULL_LINE_SHARE = 0.85
#: 단을 채운 줄의 잉크 폭 하한(줄 높이 배수). 차트 눈금·표 칸처럼 짧은 글로 된 열을 단으로 보지 않는다. 검증 안 됨: 영어 20자 안팎을 어림한 값.
_MIN_FULL_LINE_WIDTH = 8.0
#: 띠를 가로지르는 OCR 상자가 이 비율 이상인 구간은 단이 아니라 한 줄 글 안의 단어 사이다. 측정함: 진짜 단(ODL 039)은 31줄 중 1줄이었다.
_MAX_CROSSING_SHARE = 0.5
_Span = tuple[float, float]


@dataclass(frozen=True)
class _InkedLine:
    line: OcrLine
    #: 잉크가 있는 x 구간(화소). 띠 하한보다 좁은 틈은 메운다.
    spans: tuple[_Span, ...]

    @property
    def middle(self) -> float:
        return (self.line.box[1] + self.line.box[3]) / 2


def _ink_spans(gray: NDArray[numpy.int16], line: OcrLine, min_gap: float) -> tuple[_Span, ...]:
    import numpy as np

    dark = dark_in_box(gray, line.box)
    columns = np.flatnonzero(dark.any(axis=0)) if dark is not None else np.array([], dtype=int)
    if not len(columns):
        # 잉크를 측정하지 못한 줄은 상자 전체를 잉크로 본다. 그 줄이 띠를 막을 뿐 단을 잘못 나누지는 않는다.
        return ((line.box[0], line.box[2]),)
    offset = max(0, round(line.box[0]))
    breaks = np.flatnonzero(np.diff(columns) > min_gap)
    starts = [columns[0], *columns[breaks + 1]]
    ends = [*columns[breaks], columns[-1]]
    return tuple((float(offset + start), float(offset + end + 1)) for start, end in zip(starts, ends, strict=True))


def _quantile(values: Sequence[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[round(share * (len(ordered) - 1))]


def _full_lines(side: Sequence[tuple[_Span, ...]], height: float) -> int:
    if not side:
        return 0
    width = _quantile([spans[-1][1] for spans in side], 0.8) - _quantile([spans[0][0] for spans in side], 0.2)
    return sum(
        spans[-1][1] - spans[0][0] >= max(width * _FULL_LINE_SHARE, height * _MIN_FULL_LINE_WIDTH) for spans in side
    )


def _is_column_run(run: Sequence[_InkedLine], left_end: float, right_start: float, height: float) -> bool:
    left = [spans for item in run if (spans := tuple(s for s in item.spans if s[1] <= left_end))]
    right = [spans for item in run if (spans := tuple(s for s in item.spans if s[0] >= right_start))]
    crossing = sum(item.line.box[0] < left_end and item.line.box[2] > right_start for item in run)
    return (
        _full_lines(left, height) >= _MIN_FULL_LINES
        and _full_lines(right, height) >= _MIN_FULL_LINES
        and crossing < len(run) * _MAX_CROSSING_SHARE
        # 긴 칸이 많은 2열 선 없는 표도 양쪽에 단을 채운 줄이 있다. 표로 읽히는 구간은 단으로 가르지 않는다.
        and not reads_as_one_table([item.line for item in run])
    )


def _widest_column_run(items: Sequence[_InkedLine], height: float) -> tuple[int, int, float] | None:
    """줄이 가장 많은 단 구간의 (첫 줄 번호, 끝 줄 번호 + 1, 단 사이 가운데 x). 구간은 위아래로 이어진 줄이다."""
    spans = [span for item in items for span in item.spans]
    width = height * _MIN_GUTTER
    best: tuple[int, int, float] | None = None
    x = min(span[0] for span in spans) + width
    right_edge = max(span[1] for span in spans) - width
    while x < right_edge:
        left_end, right_start = x - width / 2, x + width / 2
        first = 0
        for index in range(len(items) + 1):
            blocked = index == len(items) or any(
                start < right_start and left_end < end for start, end in items[index].spans
            )
            if not blocked:
                continue
            run = items[first:index]
            if (best is None or len(run) > best[1] - best[0]) and _is_column_run(run, left_end, right_start, height):
                best = (first, index, _gutter_middle(run, x))
            first = index + 1
        x += height * _SCAN_STEP
    return best


def _gutter_middle(run: Sequence[_InkedLine], x: float) -> float:
    left = max((end for item in run for _, end in item.spans if end <= x), default=x)
    right = min((start for item in run for start, _ in item.spans if start >= x), default=x)
    return (left + right) / 2


def _side_pieces(item: _InkedLine, middle: float) -> tuple[_InkedLine | None, _InkedLine | None]:
    """단 사이를 넘어 한 상자로 읽힌 줄은 글자 가운데가 띠 가운데의 어느 쪽인지로 나눈다."""
    line = item.line
    if line.box[2] <= middle or all(end <= middle for _, end in item.spans):
        return item, None
    if line.box[0] >= middle or all(start >= middle for start, _ in item.spans):
        return None, item
    cut = next(
        (i for i in range(len(line.text)) if (line.x[i] + char_right(line, i)) / 2 >= middle),
        len(line.text),
    )
    end, start = cut, cut
    while end > 0 and line.text[end - 1].isspace():
        end -= 1
    while start < len(line.text) and line.text[start].isspace():
        start += 1
    left = line_piece(line, 0, end) if end > 0 else None
    right = line_piece(line, start, len(line.text)) if start < len(line.text) else None
    return (
        _InkedLine(left, tuple(s for s in item.spans if s[1] <= middle)) if left else None,
        _InkedLine(right, tuple(s for s in item.spans if s[0] >= middle)) if right else None,
    )


def _split(items: Sequence[_InkedLine], height: float) -> list[list[OcrLine]]:
    found = _widest_column_run(items, height) if items else None
    if found is None:
        return [[item.line for item in items]] if items else []
    first, last, middle = found
    left: list[_InkedLine] = []
    right: list[_InkedLine] = []
    for item in items[first:last]:
        left_piece, right_piece = _side_pieces(item, middle)
        left.extend([left_piece] if left_piece else [])
        right.extend([right_piece] if right_piece else [])
    return [
        *_split(items[:first], height),
        *_split(left, height),
        *_split(right, height),
        *_split(items[last:], height),
    ]


def column_blocks(lines: Sequence[OcrLine], gray: NDArray[numpy.int16]) -> list[list[OcrLine]]:
    """줄을 읽는 차례의 덩어리로 나눈다: 단 구간 위, 왼쪽 단, 오른쪽 단, 단 구간 아래. 단이 없으면 덩어리 하나다."""
    if not lines:
        return []
    height = statistics.median(line.box[3] - line.box[1] for line in lines)
    items = sorted(
        (_InkedLine(line, _ink_spans(gray, line, height * _MIN_GUTTER)) for line in lines),
        key=lambda item: item.middle,
    )
    return _split(items, height)
