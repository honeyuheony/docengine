"""스캔 그림에서 그린 표를 찾아 OCR 줄을 칸에 넣는다(REQ-ENG-024의 선 기반 규칙, 그림 경로).

선 없는 표는 표 구조 모델이 있어야 하므로 여기서 다루지 않는다. 기울어진 스캔은 보정하지 않아 선이 끊겨 표를 놓칠 수 있다.
"""

from __future__ import annotations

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
from docengine.engines.pdf.tables import Grid, grids_from_rules, grids_with_text, table_element
from docengine.model import Box, Element, GlyphRun
from docengine.model.address import page_block, page_cell, page_cell_paragraph

if TYPE_CHECKING:
    from PIL.Image import Image as PillowImage

#: 측정함: H1 첫 쪽 80건을 300dpi로 그린 흉내 스캔. 140·20은 재현 0.234, 정밀 0.458, 거짓 표 쪽 0이고, 190·20은 정밀 0.44, 190·10은 재현 0.213에 거짓 표 쪽 1이다. 실제 스캔으로는 측정하지 못했다.
_DARK_LEVEL = 140
_MIN_RULE_LENGTH_PT = 20.0
_MAX_RULE_THICKNESS_PT = 3.0
#: 쪽 글 블록 번호와 겹치지 않을 만큼 크다. 그림 속 글(picture_ocr)은 10,000 단위를 쓴다.
_FIRST_TABLE_BLOCK = 1_000_000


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


def find_rules(picture: PillowImage, scale: PageScale) -> tuple[list[Box], list[Box]]:
    """그림의 가로선·세로선을 쪽 좌표 상자로 찾는다."""
    import numpy as np

    dark = np.asarray(picture.convert("L")) < _DARK_LEVEL
    horizontal = _rules_of_runs(
        _runs_in_rows(dark, int(_MIN_RULE_LENGTH_PT / scale.x)), max(1, int(_MAX_RULE_THICKNESS_PT / scale.y))
    )
    turned = _rules_of_runs(
        _runs_in_rows(dark.T, int(_MIN_RULE_LENGTH_PT / scale.y)), max(1, int(_MAX_RULE_THICKNESS_PT / scale.x))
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


def read_tables(
    number: int,
    picture: PillowImage,
    scale: PageScale,
    lines: Sequence[OcrLine],
    more_grids: Callable[[Sequence[OcrLine], PageScale], list[Grid]] | None = None,
    min_ruled_width_lines: float = 0.0,
) -> PageTables:
    """more_grids는 그은 선 표 밖 줄에서 선 없는 표 격자를 더 찾는다. 폭이 글줄 높이의 min_ruled_width_lines배보다 좁은 그은 선 격자는 버린다(둘 다 이미지 엔진만 쓴다)."""
    points = [
        ((line.x[i] + char_right(line, i)) / 2 * scale.x, (line.box[1] + line.box[3]) / 2 * scale.y)
        for line in lines
        for i in range(len(line.text))
    ]
    horizontal, vertical = find_rules(picture, scale)
    grids = grids_with_text(grids_from_rules(horizontal, vertical), points)
    if min_ruled_width_lines and lines:
        line_height = statistics.median(line.box[3] - line.box[1] for line in lines) * scale.y
        grids = [grid for grid in grids if grid.xs[-1] - grid.xs[0] >= line_height * min_ruled_width_lines]
    if more_grids is not None:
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
