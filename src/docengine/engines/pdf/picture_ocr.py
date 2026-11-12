"""글자층이 없는 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다(REQ-ENG-008의 PDF 부분).

EngineOptions.ocr_images로 끌 수 있다. 글이 나온 그림만 요소가 되고 나머지 그림은 쪽 모델에만 남는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from docengine.engines.image.page_model import OcrLine, PageOcr, text_from_lines
from docengine.engines.pdf.images import bounded_render_scale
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


@dataclass(frozen=True)
class PictureText:
    runs: list[GlyphRun]
    elements: list[Element]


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


def _pixel_box(box: Box, scale_x: float, scale_y: float, width: int, height: int) -> tuple[int, int, int, int]:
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
    runs: list[GlyphRun] = []
    elements: list[Element] = []
    taken: list[Box] = []
    for index, picture in enumerate(pictures, start=1):
        crop = _pixel_box(picture.box, scale_x, scale_y, whole.width, whole.height)
        if picture.ref not in seen:
            seen[picture.ref] = ocr.read_lines(whole.crop(crop))
        shifted = [_shifted(line, crop[0], crop[1]) for line in seen[picture.ref]]
        lines = _lines_clear_of_the_page(shifted, glyph_points, taken, scale_x, scale_y)
        if not lines:
            continue
        child_runs, children = text_from_lines(number, scale_x, scale_y, lines, first_block=index * _BLOCK_STRIDE)
        runs.extend(child_runs)
        picture_id = page_block(number, index * _BLOCK_STRIDE - 1)
        elements.append(
            Element(
                picture_id,
                Kind.PICTURE,
                picture_id,
                Method.RULE,
                (Anchor(number, (picture.box,)),),
                children=tuple(children),
            )
        )
    return PictureText(runs, elements)
