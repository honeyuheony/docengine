"""스캔 그림에서 그린 표를 찾아 OCR 줄을 칸에 넣는다(REQ-ENG-024의 선 기반 규칙, 그림 경로).

선 없는 표는 표 구조 모델이 있어야 하므로 여기서 다루지 않는다. 기울어진 스캔은 보정하지 않아 선이 끊겨 표를 놓칠 수 있다.
"""

from __future__ import annotations

import itertools
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from docengine.engines.image.page_model import (
    OcrLine,
    PageScale,
    char_right,
    glyph_run,
    insert_in_reading_place,
    line_piece,
    paragraph_element,
    paragraphs_of_lines,
    text_from_lines,
)
from docengine.engines.pdf.tables import Grid, GridCell, grids_from_rules, grids_with_text, table_element
from docengine.model import Box, Element, GlyphRun
from docengine.model.address import page_block, page_cell, page_cell_paragraph

if TYPE_CHECKING:
    from PIL.Image import Image as PillowImage

#: 측정함: H1 첫 쪽 80건을 300dpi로 그린 흉내 스캔. 140·20은 재현 0.234, 정밀 0.458, 거짓 표 쪽 0이고, 190·20은 정밀 0.44, 190·10은 재현 0.213에 거짓 표 쪽 1이다. 실제 스캔으로는 측정하지 못했다.
_DARK_LEVEL = 140
_MIN_RULE_LENGTH_PT = 20.0
_MAX_RULE_THICKNESS_PT = 3.0
#: 이미지 엔진만: 어둡기 문턱 밖 회색 화소도 선과 수직인 양쪽 _FAINT_SIDE_PT 떨어진 곳이 _FAINT_CONTRAST 이상 밝으면 얇은 선이다.
#: 측정함: parse-gold 한국어 서식·한글 문서 형식 설명서의 1화소 선은 밝기 144~192, 양옆 바탕과 57~91 차이였다.
#: 저장 OCR 줄 개발 측정(parse-gold 한국어/dev57 한국어/confirm53 ODL PQ-03): 대비 20은 0.434/0.593/0.589, 40은 0.439/0.598/0.589, 60은 0.360/0.595/0.509였다.
#: 상한 180은 0.394/0.553, 220은 0.460/0.613이나 confirm53 한국어가 0.252에서 0.229로 내려갔다.
#: 칠한 면(줄무늬 행·회색 머리 행)은 양옆 비교에 걸리지 않는다. 어둡기 문턱 자체를 200으로 올리면 이 면이 선을 삼켜 영어 046·051이 깨졌다.
_FAINT_LEVEL = 200
_FAINT_CONTRAST = 40
#: 검증 안 됨: 200dpi에서 3화소라 1~2화소 선의 양옆 바탕에 닿도록 고른 값이다.
_FAINT_SIDE_PT = 1.0
#: 회색 선 판정을 이 행 수씩 나눠 계산한다. 검증 안 됨: 띠 하나의 int16 배열이 수십 MiB를 넘지 않게 고른 값이다.
_FAINT_STRIP_ROWS = 512
#: 쪽 글 블록 번호와 겹치지 않을 만큼 크다. 그림 속 글(picture_ocr)은 10,000 단위를 쓴다.
_FIRST_TABLE_BLOCK = 1_000_000
#: 그은 선 격자의 한 행 띠에서 모든 칸(이 수 이상)에 같은 높이 줄이 _MIN_HIDDEN_ROWS개 이상 있고 그 간격이
#: 칸 안 줄 간격(aligned_tables._WRAPPED_LINE_PITCH 0.9와 같은 값)보다 넓으면 행 가로선 없이 줄무늬·빈칸으로 나눈 행이다.
#: 측정함: parse-gold 영어 046·047의 숨은 행은 간격이 줄 높이의 1.05~1.84배, 칸 안 줄바꿈은 0.76~0.80배였다.
#: 검증 안 됨: 칸 수 3·줄 수 3은 다른 값과 비교해 측정하지 않았다. 이 규칙만 켰을 때 dev57·confirm53에서 바뀐 문서는 없었다.
_MIN_HIDDEN_ROWS = 3
_MIN_HIDDEN_ROW_CELLS = 3
_HIDDEN_ROW_PITCH = 0.9
#: 이미지 엔진만: 점선은 _MAX_DOT_GAP 화소 이하 틈으로 이어지는 짧은 점이 _MIN_DOTS개 이상이고, 점·틈 길이의 _MIN_EVEN_DOT_SHARE 이상이 중앙값 ±_DOT_SPREAD다.
#: 측정함: parse-gold 한국어 보도자료 머리 표의 점선은 점 1~2화소·틈 1~2화소, hwpctl 표는 점 2화소·틈 1~2화소(실선과 만나는 곳만 길어짐), kr_156369125는 대시 5화소·틈 2화소였다.
#: 저장 OCR 줄 개발 측정: _MIN_DOTS 6·12, _MIN_EVEN_DOT_SHARE 0.7·0.9에서 parse-gold와 표본 밖 세 세트 값이 8·0.8과 같았다. 틈 2화소는 200dpi 기준이고 다른 해상도로는 측정하지 않았다.
#: 측정함: _DOT_SPREAD 2에서는 출력이 1과 같았고, 0에서는 parse-gold 한국어 표가 0.616에서 0.576으로 내려갔고 표본 밖 세 세트의 한국어 표도 모두 내려갔다.
_MAX_DOT_GAP = 2
_MAX_DOT_LENGTH = 6
_DOT_SPREAD = 1
_MIN_DOTS = 8
_MIN_EVEN_DOT_SHARE = 0.8
#: 선 끝·교차 맞춤 허용 거리. 검증 안 됨: 1화소 선의 상자 흔들림(0.4~0.8pt)에 여유를 둔 값이다.
_OPEN_SIDE_SNAP_PT = 2.0
#: 옆선 없는 띠로 보는 가로선 폭의 하한(쪽 폭 비율). 측정함: 한국어 서식·보도자료 머리 상자의 띠는 쪽 폭의 약 80%, 표본 밖 「CONTENTS」 button 그림은 12%였다. 0.25·0.5에서도 값이 같았다.
_MIN_OPEN_BAND_WIDTH = 1 / 3
#: 겹줄로 나뉜 서식 구역을 한 표로 잇는 틈 상한. 측정함: law_18453497 겹줄 틈은 2.9~3.1pt, 정답이 따로 본 law_17649223 머리 띠와 아래 칸 사이는 5.4pt였다(6pt로 올리면 한국어 표 0.616 → 0.582).
_MAX_STACKED_GAP_PT = 4.0
#: 글이 적어 버려진 격자를 빈 서식 표로 되살리는 조건. 검증 안 됨: 칸 수 6·행 수 2는 고른 값이고, 행 수 2는 한 행 막대그래프 격자를 빼려고 넣었다.
#: 측정함: 머리 행이 찬 비율 하한 0.4·0.8에서 parse-gold와 표본 밖 세 세트 값이 0.6과 같았다.
_MIN_FORM_CELLS = 6
_MIN_FORM_ROWS = 2
_MIN_FORM_HEADER_SHARE = 0.6


@dataclass(frozen=True)
class PageTables:
    runs: list[GlyphRun]
    tables: list[Element]
    lines_outside: list[OcrLine]


def _runs_in_rows(dark: Any, min_length: int) -> list[tuple[int, int, int]]:
    """행마다 min_length 이상 이어진 어두운 구간을 (행, 시작, 끝)으로 돌려준다."""
    import numpy as np

    found: list[tuple[int, int, int]] = []
    # 긴 구간이 있는 행만 본다. 글자 행은 이 검사에서 대부분 걸러진다.
    for row in np.flatnonzero(dark.sum(axis=1) >= min_length):
        edges = np.flatnonzero(np.diff(np.concatenate(([0], dark[row].astype(np.int8), [0]))))
        for start, end in zip(edges[::2], edges[1::2], strict=True):
            if end - start >= min_length:
                found.append((int(row), int(start), int(end)))
    return found


def _rules_of_runs(runs: Sequence[tuple[int, int, int]], max_thickness: int) -> list[tuple[int, int, int, int]]:
    """겹치는 구간이 이어지는 행을 선 하나로 묶어 (시작, 첫 행, 끝, 끝 행 + 1)로 돌려준다. 너무 두꺼우면 면이다."""
    open_rules: list[list[int]] = []
    closed: list[list[int]] = []
    for row, start, end in runs:
        for rule in open_rules:
            if rule[3] < row:
                closed.append(rule)
        open_rules = [rule for rule in open_rules if rule[3] >= row]
        for rule in open_rules:
            if rule[0] < end and start < rule[2] and rule[3] == row:
                rule[0], rule[2], rule[3] = min(rule[0], start), max(rule[2], end), row + 1
                break
        else:
            open_rules.append([start, row, end, row + 1])
    closed.extend(open_rules)
    return [(rule[0], rule[1], rule[2], rule[3]) for rule in closed if rule[3] - rule[1] <= max_thickness]


def _faint_rule_pixels(gray: Any, side: int) -> Any:
    """행 방향 회색 선 화소. 세로로 side 화소 떨어진 위아래(행 번호 ±side)가 모두 밝다. 선끼리 만나는 1화소 틈은 좌우가 선이면 메운다."""
    import numpy as np

    height = gray.shape[0]
    found = np.zeros(gray.shape, dtype=bool)
    # 600dpi A2 쪽(1억 4천만 화소)에서 쪽 크기 int16 배열을 여럿 만들면 이미지 메모리 상한(3,072MiB)을 넘어 행 띠마다 계산한다.
    for top in range(0, height, _FAINT_STRIP_ROWS):
        rows = np.arange(top, min(height, top + _FAINT_STRIP_ROWS))
        middle = gray[rows].astype(np.int16)
        lighter = np.minimum(gray[np.maximum(rows - side, 0)], gray[np.minimum(rows + side, height - 1)]).astype(
            np.int16
        )
        line = (middle >= _DARK_LEVEL) & (middle < _FAINT_LEVEL) & (lighter - middle >= _FAINT_CONTRAST)
        # 2화소 넘게 메우면 회색으로 그린 글자의 가로획이 이어져 선이 된다(dev57 보도자료 「보도일시」).
        bridged = line.copy()
        bridged[:, 1:-1] |= line[:, :-2] & line[:, 2:]
        found[rows[0] : rows[-1] + 1] = bridged
    return found


def _dotted_rule_pixels(gray: Any, side: int, min_length: int) -> Any:
    """행 방향 점선 화소. 양옆(행 번호 ±side)보다 밝기가 낮은 짧은 점이 고른 간격으로 되풀이되는 구간을 이어 칠한다."""
    import numpy as np

    height = gray.shape[0]
    found = np.zeros(gray.shape, dtype=bool)
    for top in range(0, height, _FAINT_STRIP_ROWS):
        rows = np.arange(top, min(height, top + _FAINT_STRIP_ROWS))
        middle = gray[rows].astype(np.int16)
        lighter = np.minimum(gray[np.maximum(rows - side, 0)], gray[np.minimum(rows + side, height - 1)]).astype(
            np.int16
        )
        dots = (middle < _FAINT_LEVEL) & (lighter - middle >= _FAINT_CONTRAST)
        for row, start, end in _runs_in_rows(_close_gaps(dots, _MAX_DOT_GAP), min_length):
            if _evenly_dotted(dots[row, start:end]):
                found[top + row, start:end] = True
    return found


def _close_gaps(mask: Any, gap: int) -> Any:
    """행마다 gap 화소 이하의 빈틈을 메운다."""
    import numpy as np

    closed = mask.copy()
    for width in range(1, gap + 1):
        for offset in range(1, width + 1):
            closed[:, offset : mask.shape[1] - width - 1 + offset] |= mask[:, : -width - 1] & mask[:, width + 1 :]
    return np.asarray(closed)


def _evenly_dotted(segment: Any) -> bool:
    """짧은 점이 _MIN_DOTS개 이상이고 점 길이와 틈 길이가 대부분 중앙값 근처다. 실선과 만나는 점은 길어져 일부를 허용한다."""
    import numpy as np

    edges = np.flatnonzero(np.diff(np.concatenate(([0], segment.astype(np.int8), [0]))))
    starts, ends = edges[::2], edges[1::2]
    if len(starts) < _MIN_DOTS:
        return False
    dots = ends - starts
    gaps = starts[1:] - ends[:-1]
    if np.median(dots) > _MAX_DOT_LENGTH:
        return False
    even_dots = np.abs(dots - np.median(dots)) <= _DOT_SPREAD
    even_gaps = np.abs(gaps - np.median(gaps)) <= _DOT_SPREAD
    return bool(even_dots.mean() >= _MIN_EVEN_DOT_SHARE and even_gaps.mean() >= _MIN_EVEN_DOT_SHARE)


def find_rules(picture: PillowImage, scale: PageScale, faint: bool = False) -> tuple[list[Box], list[Box]]:
    """그림의 가로선·세로선을 쪽 좌표 상자로 찾는다. faint면 어둡기 문턱 밖 회색 얇은 선과 점선도 찾는다."""
    import numpy as np

    gray = np.asarray(picture.convert("L"))
    dark = gray < _DARK_LEVEL
    along_rows = dark
    if faint:
        along_rows = _faint_rule_pixels(gray, max(1, round(_FAINT_SIDE_PT / scale.y)))
        along_rows |= dark
        along_rows |= _dotted_rule_pixels(
            gray, max(1, round(_FAINT_SIDE_PT / scale.y)), int(_MIN_RULE_LENGTH_PT / scale.x)
        )
    horizontal = _rules_of_runs(
        _runs_in_rows(along_rows, int(_MIN_RULE_LENGTH_PT / scale.x)), max(1, int(_MAX_RULE_THICKNESS_PT / scale.y))
    )
    del along_rows
    along_columns = dark.T
    if faint:
        along_columns = _faint_rule_pixels(gray.T, max(1, round(_FAINT_SIDE_PT / scale.x)))
        along_columns |= dark.T
        along_columns |= _dotted_rule_pixels(
            gray.T, max(1, round(_FAINT_SIDE_PT / scale.x)), int(_MIN_RULE_LENGTH_PT / scale.y)
        )
    turned = _rules_of_runs(
        _runs_in_rows(along_columns, int(_MIN_RULE_LENGTH_PT / scale.y)),
        max(1, int(_MAX_RULE_THICKNESS_PT / scale.x)),
    )
    return [scale.box(rule) for rule in horizontal], [
        scale.box((top, left, bottom, right)) for left, top, right, bottom in turned
    ]


def _split_at_cells(
    line: OcrLine, grids: Sequence[Grid], scale: PageScale
) -> list[tuple[tuple[int, int] | None, OcrLine]]:
    """글자 중심이 든 칸마다 줄을 나눈다. 인식기가 칸 경계를 넘어 한 줄로 읽은 글을 칸에 맞게 나눈다."""
    middle = (line.box[1] + line.box[3]) / 2 * scale.y
    keys: list[tuple[int, int] | None] = []
    for index in range(len(line.text)):
        center = (line.x[index] + char_right(line, index)) / 2 * scale.x
        key = None
        for number, grid in enumerate(grids):
            cell = grid.cell_index_at(center, middle)
            if cell is not None:
                key = (number, cell)
                break
        keys.append(key)
    pieces: list[tuple[tuple[int, int] | None, OcrLine]] = []
    start = 0
    for index in range(1, len(keys) + 1):
        if index == len(keys) or keys[index] != keys[start]:
            piece = line_piece(line, start, index)
            if piece.text.strip():
                pieces.append((keys[start], piece))
            start = index
    return pieces


def page_text_and_tables(
    number: int, picture: PillowImage, scale_x: float, scale_y: float, lines: Sequence[OcrLine]
) -> tuple[list[GlyphRun], list[Element]]:
    """쪽 글과 표를 읽는 차례로 합쳐 돌려준다."""
    found = read_tables(number, picture, PageScale(scale_x, scale_y), lines)
    runs, elements = text_from_lines(number, scale_x, scale_y, found.lines_outside)
    return [*runs, *found.runs], insert_in_reading_place(elements, found.tables)


def _inside_any(line: OcrLine, grids: Sequence[Grid], scale: PageScale) -> bool:
    x = (line.box[0] + line.box[2]) / 2 * scale.x
    y = (line.box[1] + line.box[3]) / 2 * scale.y
    return any(grid.box[0] <= x <= grid.box[2] and grid.box[1] <= y <= grid.box[3] for grid in grids)


def _open_side_rules(horizontal: Sequence[Box], vertical: Sequence[Box], page_width: float) -> list[Box]:
    """안쪽 세로선이 위아래 가로선을 잇는데 두 가로선의 같은 끝에 세로선이 없으면(옆선 없는 서식) 그 끝에 세로선을 더한다."""
    added: list[Box] = []
    spans = [h for h in _collinear_joined(horizontal) if h[2] - h[0] >= page_width * _MIN_OPEN_BAND_WIDTH]

    def touching(y: float, x: float) -> list[Box]:
        return [h for h in spans if abs((h[1] + h[3]) / 2 - y) <= _OPEN_SIDE_SNAP_PT and h[0] < x < h[2]]

    def has_side(x: float, top: float, bottom: float) -> bool:
        return any(
            abs((v[0] + v[2]) / 2 - x) <= _OPEN_SIDE_SNAP_PT
            and v[1] <= top + _OPEN_SIDE_SNAP_PT
            and v[3] >= bottom - _OPEN_SIDE_SNAP_PT
            for v in [*vertical, *added]
        )

    for rule in vertical:
        x = (rule[0] + rule[2]) / 2
        for upper in touching(rule[1], x):
            for lower in touching(rule[3], x):
                top, bottom = (upper[1] + upper[3]) / 2, (lower[1] + lower[3]) / 2
                for end in (0, 2):
                    if abs(upper[end] - lower[end]) > _OPEN_SIDE_SNAP_PT:
                        continue
                    side = (upper[end] + lower[end]) / 2
                    if not has_side(side, top, bottom):
                        added.append((side, top, side, bottom))
    return added


def _collinear_joined(horizontal: Sequence[Box]) -> list[Box]:
    """한 줄 위(높이 차 _OPEN_SIDE_SNAP_PT/2 이하)에서 세로선 자리에 끊긴 가로선 조각을 왼쪽부터 잇는다(틈 _OPEN_SIDE_SNAP_PT 이하)."""
    joined: list[Box] = []
    # 가로선은 쪽마다 수십 개라 이은 선 전체와 비교한다. 수천 개가 되면 높이로 묶은 뒤 비교한다.
    for rule in sorted(horizontal, key=lambda box: box[0]):
        middle = (rule[1] + rule[3]) / 2
        for index, last in enumerate(joined):
            if (
                abs((last[1] + last[3]) / 2 - middle) <= _OPEN_SIDE_SNAP_PT / 2
                and rule[0] - last[2] <= _OPEN_SIDE_SNAP_PT
            ):
                joined[index] = (last[0], min(last[1], rule[1]), max(last[2], rule[2]), max(last[3], rule[3]))
                break
        else:
            joined.append(rule)
    return joined


def _stacked_grids_joined(grids: Sequence[Grid]) -> list[Grid]:
    """좌우 끝이 같고 겹줄 간격 안에서 위아래로 맞닿은 격자(겹줄로 구역을 나눈 서식)를 한 표로 잇는다."""
    joined: list[Grid] = []
    for grid in sorted(grids, key=lambda each: (each.ys[0], each.xs[0])):
        above = joined[-1] if joined else None
        if (
            above is not None
            and abs(above.xs[0] - grid.xs[0]) <= _OPEN_SIDE_SNAP_PT
            and abs(above.xs[-1] - grid.xs[-1]) <= _OPEN_SIDE_SNAP_PT
            and 0 <= grid.ys[0] - above.ys[-1] <= _MAX_STACKED_GAP_PT
        ):
            joined[-1] = _joined(above, grid)
        else:
            joined.append(grid)
    return joined


def _joined(above: Grid, below: Grid) -> Grid:
    xs: list[float] = []
    for x in sorted([*above.xs, *below.xs]):
        if not xs or x - xs[-1] > _OPEN_SIDE_SNAP_PT:
            xs.append(x)

    def column(x: float) -> int:
        return min(range(len(xs)), key=lambda index: abs(xs[index] - x))

    middle = (above.ys[-1] + below.ys[0]) / 2
    ys = (*above.ys[:-1], middle, *below.ys[1:])
    offset = len(above.ys) - 1
    cells: list[GridCell] = []
    for grid, first_row in ((above, 0), (below, offset)):
        for cell in grid.cells:
            first = column(grid.xs[cell.col])
            last = column(grid.xs[cell.col + cell.col_span])
            cells.append(replace(cell, row=cell.row + first_row, col=first, col_span=max(1, last - first)))
    cells.sort(key=lambda cell: (cell.row, cell.col))
    positions = {
        (cell.row + r, cell.col + c): index
        for index, cell in enumerate(cells)
        for r in range(cell.row_span)
        for c in range(cell.col_span)
    }
    return Grid((xs[0], *xs[1:-1], xs[-1]), ys, tuple(cells), positions)


def _filled_cells(grid: Grid, points: Sequence[tuple[float, float]]) -> set[int]:
    return {index for x, y in points if (index := grid.cell_index_at(x, y)) is not None}


def _dropped_form_grids(
    candidates: Sequence[Grid], kept: Sequence[Grid], points: Sequence[tuple[float, float]], open_sides: Sequence[Box]
) -> list[Grid]:
    """grids_with_text가 버린 격자 가운데 머리 행 칸이 거의 다 찬 빈 서식 표와, 옆선 없는 띠를 안쪽 세로선으로 나눈 한 행 칸."""
    found: list[Grid] = []
    for grid in candidates:
        if any(_overlaps(grid.box, other.box) for other in [*kept, *found]):
            continue
        filled = _filled_cells(grid, points)
        top = [index for index, cell in enumerate(grid.cells) if cell.row == 0]
        empty_form = (
            len(grid.cells) >= _MIN_FORM_CELLS
            and len(grid.ys) - 1 >= _MIN_FORM_ROWS
            and sum(index in filled for index in top) >= len(top) * _MIN_FORM_HEADER_SHARE
        )
        open_band = len(grid.ys) == 2 and len(top) >= 2 and bool(filled) and _has_open_sides(grid, open_sides)
        if empty_form or open_band:
            found.append(grid)
    return found


def _has_open_sides(grid: Grid, open_sides: Sequence[Box]) -> bool:
    def added_at(x: float) -> bool:
        return any(
            abs(side[0] - x) <= _OPEN_SIDE_SNAP_PT
            and side[1] <= grid.ys[0] + _OPEN_SIDE_SNAP_PT
            and side[3] >= grid.ys[-1] - _OPEN_SIDE_SNAP_PT
            for side in open_sides
        )

    return added_at(grid.xs[0]) and added_at(grid.xs[-1])


def _overlaps(first: Box, second: Box) -> bool:
    return first[0] < second[2] and second[0] < first[2] and first[1] < second[3] and second[1] < first[3]


def _hides_unruled_rows(grid: Grid, lines: Sequence[OcrLine], scale: PageScale) -> bool:
    """한 행 띠의 모든 칸에 같은 높이로 늘어선 줄이 칸 안 줄 간격보다 넓게 셋 이상 있으면 가로선 없는 행을 품은 격자다."""
    middles: dict[int, list[float]] = {}
    heights: list[float] = []
    for line in lines:
        y = (line.box[1] + line.box[3]) / 2 * scale.y
        index = grid.cell_index_at((line.box[0] + line.box[2]) / 2 * scale.x, y)
        if index is not None:
            middles.setdefault(index, []).append(y)
            heights.append((line.box[3] - line.box[1]) * scale.y)
    if not heights:
        return False
    height = statistics.median(heights)
    bands: dict[tuple[int, int], list[int]] = {}
    for index, cell in enumerate(grid.cells):
        bands.setdefault((cell.row, cell.row_span), []).append(index)
    for members in bands.values():
        if len(members) < _MIN_HIDDEN_ROW_CELLS or any(index not in middles for index in members):
            continue
        shared = [
            y
            for y in sorted(middles[members[0]])
            if all(any(abs(y - other) <= height / 2 for other in middles[index]) for index in members[1:])
        ]
        if len(shared) >= _MIN_HIDDEN_ROWS and all(
            below - above > height * _HIDDEN_ROW_PITCH for above, below in itertools.pairwise(shared)
        ):
            return True
    return False


def read_tables(
    number: int,
    picture: PillowImage,
    scale: PageScale,
    lines: Sequence[OcrLine],
    more_grids: Callable[[Sequence[OcrLine], PageScale], list[Grid]] | None = None,
    min_ruled_width_lines: float = 0.0,
    faint_rules: bool = False,
    form_tables: bool = False,
) -> PageTables:
    """more_grids는 그은 선 표 밖 줄(가로선 없는 행을 품은 격자의 줄 포함)에서 선 없는 표 격자를 더 찾고, 폭이 글줄 높이의 min_ruled_width_lines배보다 좁은 그은 선 격자는 버리며, faint_rules면 회색 얇은 선과 점선도 쓰고, form_tables면 옆선 없는 서식·빈 서식·겹줄 구역을 표로 읽는다(넷 다 이미지 엔진만 쓴다)."""
    points = [
        ((line.x[i] + char_right(line, i)) / 2 * scale.x, (line.box[1] + line.box[3]) / 2 * scale.y)
        for line in lines
        for i in range(len(line.text))
    ]
    horizontal, vertical = find_rules(picture, scale, faint=faint_rules)
    open_sides = _open_side_rules(horizontal, vertical, picture.width * scale.x) if form_tables else []
    candidates = grids_from_rules(horizontal, [*vertical, *open_sides])
    grids = grids_with_text(candidates, points)
    if form_tables:
        grids = _stacked_grids_joined([*grids, *_dropped_form_grids(candidates, grids, points, open_sides)])
    if min_ruled_width_lines and lines:
        line_height = statistics.median(line.box[3] - line.box[1] for line in lines) * scale.y
        grids = [grid for grid in grids if grid.xs[-1] - grid.xs[0] >= line_height * min_ruled_width_lines]
    if more_grids is not None:
        grids = [grid for grid in grids if not _hides_unruled_rows(grid, lines, scale)]
        grids = sorted(
            [*grids, *more_grids([line for line in lines if not _inside_any(line, grids, scale)], scale)],
            key=lambda grid: (grid.ys[0], grid.xs[0]),
        )
    if not grids:
        return PageTables([], [], list(lines))
    outside: list[OcrLine] = []
    lines_of_cell: dict[tuple[int, int], list[OcrLine]] = {}
    for line in lines:
        for key, piece in _split_at_cells(line, grids, scale):
            if key is None:
                outside.append(piece)
            else:
                lines_of_cell.setdefault(key, []).append(piece)
    runs: list[GlyphRun] = []
    tables: list[Element] = []
    for grid_number, grid in enumerate(grids):
        table_id = page_block(number, _FIRST_TABLE_BLOCK + grid_number)
        paragraphs: dict[int, list[Element]] = {}
        for cell_index, cell in enumerate(grid.cells):
            cell_id = page_cell(table_id, cell.row, cell.col)
            for order, members in enumerate(paragraphs_of_lines(lines_of_cell.get((grid_number, cell_index), []))):
                paragraph_id = page_cell_paragraph(cell_id, order)
                member_runs = [
                    glyph_run(f"{paragraph_id}.g{i}", paragraph_id, line, scale) for i, line in enumerate(members)
                ]
                runs.extend(member_runs)
                element = paragraph_element(paragraph_id, members, member_runs, number, scale)
                paragraphs.setdefault(cell_index, []).append(replace(element, parent_cell=cell_id))
        tables.append(table_element(table_id, number, grid, paragraphs))
    return PageTables(runs, tables, outside)
