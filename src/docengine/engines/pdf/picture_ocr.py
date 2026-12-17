"""글자층이 없는 그림 속 글과 표를 OCR로 읽어 그림 요소의 자식으로 둔다(REQ-ENG-008·024의 PDF 부분).

EngineOptions.ocr_images로 끌 수 있다. 글이 나온 그림만 요소가 되고 나머지 그림은 쪽 모델에만 남는다.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from docengine.engines.image.aligned_tables import figure_ink, find_aligned_grids
from docengine.engines.image.page_model import (
    OcrLine,
    PageOcr,
    PageScale,
    insert_in_reading_place,
    text_from_lines,
)
from docengine.engines.image.page_tables import PageTables, read_tables
from docengine.engines.pdf.images import bounded_render_scale
from docengine.engines.pdf.tables import Grid
from docengine.model import Anchor, Box, DrawItem, Element, GlyphRun, Image, Kind, Method
from docengine.model.address import page_block

#: 측정함: 쪽 전체 OCR과 같은 해상도. ocr_route.py의 측정을 그대로 쓴다.
_OCR_RENDER_SCALE = 300 / 72
#: 검증 안 됨: 작은 아이콘을 건너뛰려는 어림값이고 재현율을 측정하지 못했다.
_MIN_PICTURE_WIDTH_PT = 72.0
_MIN_PICTURE_HEIGHT_PT = 24.0
#: 그림 위에 글자층이 이만큼 있으면 이미 읽은 글로 보고 OCR하지 않는다. 검증 안 됨: 어림값이다.
_MAX_LAYER_GLYPHS_OVER_PICTURE = 3
#: 그림마다 자식 글의 번호 공간을 나눈다. 쪽 글 블록 번호와 겹치지 않을 만큼 크다.
_BLOCK_STRIDE = 10_000
#: 이미지 엔진의 read_tables가 표에 매기는 첫 블록 번호(page_tables._FIRST_TABLE_BLOCK과 같은 값).
_FIRST_TABLE_BLOCK = 1_000_000
#: 표 칸에 넣을 OCR 줄은 먼저 고른 줄과 세로로 낮은 쪽 높이의 이 비율 넘게 겹칠 때만 뺀다. 점수판 무결 판정의 겹침 문턱(bench.metrics.OVERLAP_HEIGHT_RATIO)과 같은 값이다.
#: 측정함: ODL 110·122의 표 그림은 이웃 행 상자가 넓이의 2~23% 겹쳐, 조금이라도 겹치면 빼는 규칙으로는 103줄 중 40줄, 32줄 중 12줄이 빠졌다.
_MAX_TABLE_LINE_OVERLAP = 0.3
#: 선 없는 표는 그림 넓이의 이 비율 이상을 차지할 때만 표로 본다. 차트 범례·축 눈금·지도 글자·화면 갈무리의 글 묶음을 거른다.
#: 측정함: ODL 200건에서 표 그림(110)은 0.80, 표가 아닌 그림에서 찾은 격자 다섯(059·098·134·152)은 0.09~0.39였다. 검증 안 됨: 0.5는 두 값 사이로 정했다.
_MIN_UNRULED_TABLE_SHARE = 0.5
#: 쪽의 그림 OCR 줄이 이보다 많으면 그림 속 표를 찾지 않고 줄을 그림의 자식 글로만 둔다(0.0.7과 같은 출력).
#: 측정함: ODL 200건의 그림 OCR 쪽 77개에서 쪽당 최대 103줄(110). 신뢰할 수 없는 입력의 비용을 묶으려고 그 약 5배로 정했다.
_MAX_TABLE_OCR_LINES = 500


#: 쪽 그림에서 그림을 잘라 낸 화소 상자.
_PixelCrop = tuple[int, int, int, int]


@dataclass(frozen=True)
class PictureText:
    runs: list[GlyphRun]
    elements: list[Element]


@dataclass(frozen=True)
class _ReadPicture:
    index: int
    picture: Image
    crop: _PixelCrop
    #: 그림의 자식 글이 되는 OCR 줄(쪽 그림 화소 좌표).
    lines: list[OcrLine]
    #: 표를 찾을 때 쓰는 OCR 줄. lines에 이웃 줄과 조금 겹쳐 빠진 줄을 더한 것이다.
    table_lines: list[OcrLine]


def pictures_to_read(items: Sequence[DrawItem], glyph_points: Sequence[tuple[float, float]]) -> list[Image]:
    candidates: list[Image] = []
    for item in items:
        if not isinstance(item, Image):
            continue
        left, top, right, bottom = item.box
        if right - left < _MIN_PICTURE_WIDTH_PT or bottom - top < _MIN_PICTURE_HEIGHT_PT:
            continue
        over = sum(left <= x <= right and top <= y <= bottom for x, y in glyph_points)
        if over <= _MAX_LAYER_GLYPHS_OVER_PICTURE:
            candidates.append(item)
    return candidates


def _shifted(line: OcrLine, x: float, y: float) -> OcrLine:
    box = (line.box[0] + x, line.box[1] + y, line.box[2] + x, line.box[3] + y)
    return replace(line, box=box, x=tuple(place + x for place in line.x))


def _pixel_box(box: Box, scale_x: float, scale_y: float, width: int, height: int) -> _PixelCrop:
    return (
        max(0, int(box[0] / scale_x)),
        max(0, int(box[1] / scale_y)),
        min(width, int(box[2] / scale_x) + 1),
        min(height, int(box[3] / scale_y) + 1),
    )


def _intersects(first: Box, second: Box) -> bool:
    return first[0] < second[2] and second[0] < first[2] and first[1] < second[3] and second[1] < first[3]


def _lines_clear_of_the_page(
    lines: Sequence[OcrLine],
    glyph_points: Sequence[tuple[float, float]],
    taken: list[Box],
    scale_x: float,
    scale_y: float,
) -> list[OcrLine]:
    """글자층 글자나 먼저 읽은 줄과 겹치는 OCR 줄을 뺀다. 측정함: 빼지 않으면 p-pdf 무결 문서가 199건에서 194건으로 줄었다."""
    kept: list[OcrLine] = []
    for line in sorted(lines, key=lambda found: -found.confidence):
        box = (line.box[0] * scale_x, line.box[1] * scale_y, line.box[2] * scale_x, line.box[3] * scale_y)
        if any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in glyph_points):
            continue
        if any(_intersects(box, other) for other in taken):
            continue
        taken.append(box)
        kept.append(line)
    return kept


class _BoxesByTop:
    """위 끝 차례로 둔 상자들. 세로 범위에 닿을 수 있는 상자만 꺼내, 줄마다 모든 상자를 다시 보지 않게 한다."""

    def __init__(self, boxes: Iterable[Box] = ()) -> None:
        self._tops: list[float] = []
        self._boxes: list[Box] = []
        self._tallest = 0.0
        for box in boxes:
            self.add(box)

    def add(self, box: Box) -> None:
        at = bisect_right(self._tops, box[1])
        self._tops.insert(at, box[1])
        self._boxes.insert(at, box)
        self._tallest = max(self._tallest, box[3] - box[1])

    def reaching(self, top: float, bottom: float) -> list[Box]:
        """위 끝이 bottom 이하이고 아래 끝이 top에 닿을 수 있는 상자. 닿는지는 부르는 쪽이 따진다."""
        # 아래 끝이 top 이상인 상자의 위 끝은 top − 가장 큰 높이 이상이다. 높이 계산의 반올림 오차를 덮으려고 두 배에 1을 더 뺀다.
        first = bisect_left(self._tops, top - 2 * self._tallest - 1.0)
        return self._boxes[first : bisect_right(self._tops, bottom)]


def _scaled(box: Box, scale_x: float, scale_y: float) -> Box:
    return (box[0] * scale_x, box[1] * scale_y, box[2] * scale_x, box[3] * scale_y)


def _overlaps_like_one_line(first: Box, second: Box) -> bool:
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    lower = min(first[3] - first[1], second[3] - second[1])
    return width > 0 and height > _MAX_TABLE_LINE_OVERLAP * lower


def _with_lines_dropped_for_touching(
    kept: Sequence[OcrLine],
    lines: Sequence[OcrLine],
    glyph_points: Sequence[tuple[float, float]],
    taken: _BoxesByTop,
    scale_x: float,
    scale_y: float,
) -> list[OcrLine]:
    """kept에, 글자층 글자와 겹치지 않고 먼저 고른 줄(taken)과 한 줄처럼 겹치지도 않는 나머지 줄을 더한다."""
    chosen = list(kept)
    for line in kept:
        taken.add(_scaled(line.box, scale_x, scale_y))
    kept_ids = {id(line) for line in kept}
    candidates = [
        (line, _scaled(line.box, scale_x, scale_y))
        for line in sorted(lines, key=lambda found: -found.confidence)
        if id(line) not in kept_ids
    ]
    if not candidates:
        return chosen
    # 글자층 글자는 후보 상자를 모두 덮는 상자 안의 것만 본다. pictures_to_read가 고른 그림 위에는 글자층 글자가 몇 개뿐이다.
    left, top = min(box[0] for _, box in candidates), min(box[1] for _, box in candidates)
    right, bottom = max(box[2] for _, box in candidates), max(box[3] for _, box in candidates)
    near = [(x, y) for x, y in glyph_points if left <= x <= right and top <= y <= bottom]
    for line, box in candidates:
        if any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in near):
            continue
        if any(_overlaps_like_one_line(box, other) for other in taken.reaching(box[1], box[3])):
            continue
        taken.add(box)
        chosen.append(line)
    return chosen


def _shared_area(first: Box, second: Box) -> float:
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return max(width, 0.0) * max(height, 0.0)


def _box_area(box: Box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _line_inside(line: OcrLine, pixel_box: Box) -> bool:
    x, y = (line.box[0] + line.box[2]) / 2, (line.box[1] + line.box[3]) / 2
    return pixel_box[0] <= x <= pixel_box[2] and pixel_box[1] <= y <= pixel_box[3]


def _inside_any(line: OcrLine, boxes: _BoxesByTop) -> bool:
    middle = (line.box[1] + line.box[3]) / 2
    return any(_line_inside(line, box) for box in boxes.reaching(middle, middle))


def _tables_in_pictures(number: int, whole: Any, scale: PageScale, read: Sequence[_ReadPicture]) -> PageTables:
    """그림만 남긴 쪽 그림에서 그은 선 표와 선 없는 표를 이미지 엔진의 규칙으로 찾는다. 선 없는 표는 그림마다 따로 찾는다."""
    import numpy as np
    from PIL import Image as Pillow

    lines = [line for item in read for line in item.table_lines]
    # read_tables는 쪽 그림 화소 좌표를 받으므로 흰 바탕에 그림 자리만 옮긴다. 쪽의 벡터 선 표는 글자층 경로가 이미 찾았다.
    # 표 찾기는 회색조만 보고(find_rules), 그림 자리·줄 상자와 그 오른쪽 줄 높이 안(선 없는 표의 그림 띠 검사)의 화소만 읽는다.
    # 그래서 바탕을 그 오른쪽·아래 끝까지만 만든다. 왼쪽 위 원점이 같아 좌표와 결과는 쪽 크기 바탕과 같다.
    tallest = max((line.box[3] - line.box[1] for line in lines), default=0.0)
    right = max(
        max(item.crop[2] for item in read),
        max((math.ceil(line.box[2] + max(tallest, 0.0)) + 2 for line in lines), default=0),
    )
    bottom = max(max(item.crop[3] for item in read), max((math.ceil(line.box[3]) + 2 for line in lines), default=0))
    alone = Pillow.new("L", (min(whole.width, right), min(whole.height, bottom)), 255)
    for item in read:
        alone.paste(whole.crop(item.crop).convert("L"), item.crop[:2])
    ink = figure_ink(np.asarray(alone, dtype=np.int16), lines)

    def aligned_grids(outside: Sequence[OcrLine], scale: PageScale) -> list[Grid]:
        return [
            grid
            for item in read
            for grid in find_aligned_grids([line for line in outside if _line_inside(line, item.crop)], scale, ink)
            if _box_area(grid.box) >= _box_area(item.picture.box) * _MIN_UNRULED_TABLE_SHARE
        ]

    # 측정함: 옅은 선 찾기(faint_rules)는 300dpi 쪽 크기 그림에서 0.18초가 들어 켜지 않았다(어두운 선만은 0.025초, ODL 110 쪽).
    return read_tables(number, alone, scale, lines, more_grids=aligned_grids)


def read_pictures(
    page: Any,
    number: int,
    width: float,
    height: float,
    pictures: Sequence[Image],
    glyph_points: Sequence[tuple[float, float]],
    ocr: PageOcr,
    seen: dict[str, list[OcrLine]],
) -> PictureText:
    """seen은 그림 바이트 해시 → 잘라 낸 그림 기준 OCR 줄이다. 쪽마다 되풀이되는 그림을 다시 읽지 않는다."""
    whole = page.render(scale=bounded_render_scale(width, height, _OCR_RENDER_SCALE)).to_pil().convert("RGB")
    scale_x, scale_y = width / whole.width, height / whole.height
    read: list[_ReadPicture] = []
    taken: list[Box] = []
    taken_for_tables = _BoxesByTop()
    crops = [_pixel_box(picture.box, scale_x, scale_y, whole.width, whole.height) for picture in pictures]
    for picture, crop in zip(pictures, crops, strict=True):
        if picture.ref not in seen:
            seen[picture.ref] = ocr.read_lines(whole.crop(crop))
    # 그림 번호 100부터는 자식 글 블록 번호(_BLOCK_STRIDE 단위)가 read_tables의 표 블록 번호(1,000,000부터)와 겹쳐 표를 찾지 않는다.
    # OCR 줄이 _MAX_TABLE_OCR_LINES를 넘는 쪽도 표를 찾지 않는다. 표 칸 줄 고르기와 표 찾기는 줄 수보다 빠르게 늘어난다.
    find_tables = (
        len(pictures) * _BLOCK_STRIDE < _FIRST_TABLE_BLOCK
        and sum(len(seen[picture.ref]) for picture in pictures) <= _MAX_TABLE_OCR_LINES
    )
    for index, (picture, crop) in enumerate(zip(pictures, crops, strict=True), start=1):
        shifted = [_shifted(line, crop[0], crop[1]) for line in seen[picture.ref]]
        lines = _lines_clear_of_the_page(shifted, glyph_points, taken, scale_x, scale_y)
        table_lines = (
            _with_lines_dropped_for_touching(lines, shifted, glyph_points, taken_for_tables, scale_x, scale_y)
            if find_tables
            else lines
        )
        if table_lines:
            read.append(_ReadPicture(index, picture, crop, lines, table_lines))
    tables = _tables_in_pictures(number, whole, PageScale(scale_x, scale_y), read) if find_tables and read else None
    runs: list[GlyphRun] = [] if tables is None else list(tables.runs)
    # 표는 표 상자와 가장 넓게 겹치는 그림의 자식이다. 선과 줄이 모두 그림 자리에서 나왔으므로 겹치는 그림이 반드시 있다.
    tables_of_picture: dict[int, list[Element]] = {}
    for table in [] if tables is None else tables.tables:
        box = table.anchors[0].boxes[0]
        owner = max(read, key=lambda item: _shared_area(box, item.picture.box))
        tables_of_picture.setdefault(owner.index, []).append(table)
    elements: list[Element] = []
    for item in read:
        inside = tables_of_picture.get(item.index, [])
        lines = item.lines
        if tables is not None and inside:
            # 표에 든 줄은 표 칸으로 갔다. 자식 글은 표 밖에 남은 줄 조각 가운데 예전 규칙으로도 남던 줄의 것만이다.
            kept_boxes = _BoxesByTop(kept.box for kept in item.lines)
            lines = [
                piece
                for piece in tables.lines_outside
                if _line_inside(piece, item.crop) and _inside_any(piece, kept_boxes)
            ]
        if not lines and not inside:
            continue
        child_runs, children = text_from_lines(number, scale_x, scale_y, lines, first_block=item.index * _BLOCK_STRIDE)
        runs.extend(child_runs)
        picture_id = page_block(number, item.index * _BLOCK_STRIDE - 1)
        elements.append(
            Element(
                picture_id,
                Kind.PICTURE,
                picture_id,
                Method.RULE,
                (Anchor(number, (item.picture.box,)),),
                children=tuple(insert_in_reading_place(children, inside)),
            )
        )
    return PictureText(runs, elements)
