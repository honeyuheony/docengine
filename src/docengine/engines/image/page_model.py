"""쪽 그림과 OCR 줄을 쪽 모델·문서 모델로 옮긴다. 쪽 모델은 그림 하나와 보이지 않는 글자 조각이다(REQ-ENG-026).

PDF 엔진도 쓰므로 Pillow·onnxruntime을 실행 중에 import하지 않는다.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol

from docengine.model import (
    DECORATION,
    Anchor,
    Box,
    Element,
    FontClass,
    GlyphMapEntry,
    GlyphRun,
    Image,
    Kind,
    Method,
    Page,
)
from docengine.model.address import page_block

if TYPE_CHECKING:
    import numpy
    from numpy.typing import NDArray
    from PIL.Image import Image as PillowImage

PixelBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class OcrLine:
    #: 그림 화소 좌표.
    box: PixelBox
    text: str
    #: 글자마다 왼쪽 끝 x(화소). text와 길이가 같다.
    x: tuple[float, ...]
    confidence: float


class PageOcr(Protocol):
    name: str
    version: str

    def read_lines(self, page: PillowImage) -> list[OcrLine]: ...


@dataclass(frozen=True)
class PagePicture:
    pixel_width: int
    pixel_height: int
    width_pt: float
    height_pt: float
    sha256: str
    media_type: str


#: 추측한 값: 줄 사이 빈 공간이 줄 높이의 이 배수를 넘으면 문단을 나눈다. 말뭉치에서 측정하지 않았다.
_PARAGRAPH_GAP_RATIO = 0.8
#: 상자 안 밝기 폭(5·95 백분위 차)이 이보다 좁으면 잉크를 측정하지 않는다. 측정함: 이미지 표본 세 묶음 OCR 줄 9,210개 중 37개(작은 쪽 번호·잡음 조각)가
#: 32 미만이었고, 16·48로 바꿔도 parse-gold 이미지 56건·표본 밖 57장의 제목·표 값이 같았다.
_MIN_INK_CONTRAST = 32
_LINE_SEPARATOR = " "
_BLACK = "#000000"


def char_right(line: OcrLine, index: int) -> float:
    return line.x[index + 1] if index + 1 < len(line.x) else line.box[2]


def line_piece(line: OcrLine, start: int, end: int) -> OcrLine:
    box = (line.x[start], line.box[1], char_right(line, end - 1), line.box[3])
    return replace(line, box=box, text=line.text[start:end], x=line.x[start:end])


def dark_in_box(gray: NDArray[numpy.int16], box: PixelBox) -> NDArray[numpy.bool_] | None:
    """상자 안을 밝기 중간값(5·95 백분위의 가운데)으로 나눈 어두운 화소. 색 글자·옅은 글자도 같은 기준이 된다."""
    import numpy as np

    x0, y0, x1, y1 = (round(value) for value in box)
    crop = gray[max(0, y0) : y1, max(0, x0) : x1]
    if crop.size == 0:
        return None
    low, high = np.percentile(crop, (5, 95))
    if high - low < _MIN_INK_CONTRAST:
        return None
    dark: NDArray[numpy.bool_] = crop < (low + high) / 2
    return dark


def rows_of_lines(lines: Sequence[OcrLine]) -> list[list[OcrLine]]:
    """세로 중심이 앞 줄 상자 안에 들면 같은 행으로 묶는다. 다단은 구별하지 못하며 쪽 배치 판별 모델이 들어오면 바꾼다."""
    rows: list[list[OcrLine]] = []
    for line in sorted(lines, key=lambda item: ((item.box[1] + item.box[3]) / 2, item.box[0])):
        center = (line.box[1] + line.box[3]) / 2
        if rows and rows[-1][0].box[1] <= center <= rows[-1][0].box[3]:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [sorted(row, key=lambda item: item.box[0]) for row in rows]


def _paragraphs(rows: Sequence[list[OcrLine]]) -> list[list[OcrLine]]:
    paragraphs: list[list[OcrLine]] = []
    previous_bottom = previous_height = 0.0
    for row in rows:
        top = min(line.box[1] for line in row)
        if not paragraphs or top - previous_bottom > previous_height * _PARAGRAPH_GAP_RATIO:
            paragraphs.append([])
        paragraphs[-1].extend(row)
        previous_bottom = max(line.box[3] for line in row)
        previous_height = previous_bottom - top
    return paragraphs


@dataclass(frozen=True)
class PageScale:
    x: float
    y: float

    def box(self, box: Box) -> Box:
        return (
            round(box[0] * self.x, 3),
            round(box[1] * self.y, 3),
            round(box[2] * self.x, 3),
            round(box[3] * self.y, 3),
        )


def glyph_run(run_id: str, element_id: str, line: OcrLine, scale: PageScale) -> GlyphRun:
    box = scale.box(line.box)
    x = tuple(round(place * scale.x, 3) for place in line.x)
    advances = tuple(max(0.0, round(after - place, 3)) for place, after in zip(x, (*x[1:], box[2]), strict=True))
    size = round(box[3] - box[1], 3)
    return GlyphRun(
        id=run_id,
        element=element_id,
        text=line.text,
        x=x,
        # 연결 조회·글 층의 글자 상자(기준선 위 0.8em, 아래 0.2em)가 OCR 상자와 맞는 기준선이다.
        baseline_y=round(box[3] - size * 0.2, 3),
        font_name="",
        font_class=FontClass.SANS_SERIF,
        size=size,
        bold=False,
        italic=False,
        color=_BLACK,
        width_ratio=100.0,
        letter_spacing=0.0,
        advances=advances,
        invisible=True,
    )


def paragraph_element(
    element_id: str, lines: Sequence[OcrLine], runs: Sequence[GlyphRun], page: int, scale: PageScale
) -> Element:
    pieces: list[str] = []
    entries: list[GlyphMapEntry] = []
    cursor = 0
    for line, run in zip(lines, runs, strict=True):
        if pieces:
            cursor += len(_LINE_SEPARATOR)
        entries.append(GlyphMapEntry(cursor, cursor + len(line.text), run.id, 0))
        pieces.append(line.text)
        cursor += len(line.text)
    return Element(
        id=element_id,
        kind=Kind.PARAGRAPH,
        source_address=element_id,
        method=Method.OCR,
        anchors=(Anchor(page, tuple(scale.box(line.box) for line in lines)),),
        confidence=round(statistics.fmean(line.confidence for line in lines), 4),
        text=_LINE_SEPARATOR.join(pieces),
        glyph_map=tuple(entries),
    )


def paragraphs_of_lines(lines: Sequence[OcrLine]) -> list[list[OcrLine]]:
    return _paragraphs(rows_of_lines(lines))


def text_from_lines(
    number: int, scale_x: float, scale_y: float, lines: Sequence[OcrLine], first_block: int = 0
) -> tuple[list[GlyphRun], list[Element]]:
    """scale은 그림 화소를 쪽 좌표(pt)로 바꾸는 배율이다. 쪽에 다른 요소가 있으면 first_block으로 번호를 비킨다."""
    scale = PageScale(scale_x, scale_y)
    glyph_runs: list[GlyphRun] = []
    elements: list[Element] = []
    for block, paragraph in enumerate(paragraphs_of_lines(lines), start=first_block):
        element_id = page_block(number, block)
        runs = [glyph_run(f"{element_id}.g{i}", element_id, line, scale) for i, line in enumerate(paragraph)]
        glyph_runs.extend(runs)
        elements.append(paragraph_element(element_id, paragraph, runs, number, scale))
    return glyph_runs, elements


def insert_in_reading_place(elements: Sequence[Element], extra: Sequence[Element]) -> list[Element]:
    """그림·표를 위에서 아래 차례로, 자기보다 아래에서 시작하는 첫 요소 앞에 끼운다."""

    def top(element: Element) -> float | None:
        boxes = element.anchors[0].boxes if element.anchors else ()
        return boxes[0][1] if boxes else None

    ordered = list(elements)
    for element in extra:
        extra_top = top(element)
        place = next(
            (
                i
                for i, kept in enumerate(ordered)
                if (found := top(kept)) is not None and extra_top is not None and found > extra_top
            ),
            len(ordered),
        )
        ordered.insert(place, element)
    return ordered


def page_from_lines(number: int, picture: PagePicture, lines: Sequence[OcrLine]) -> tuple[Page, list[Element]]:
    runs, elements = text_from_lines(
        number, picture.width_pt / picture.pixel_width, picture.height_pt / picture.pixel_height, lines
    )
    return page_from_text(number, picture, runs, elements)


def page_from_text(
    number: int, picture: PagePicture, runs: Sequence[GlyphRun], elements: list[Element]
) -> tuple[Page, list[Element]]:
    whole_page = Image(DECORATION, (0.0, 0.0, picture.width_pt, picture.height_pt), picture.sha256, picture.media_type)
    return Page(number, picture.width_pt, picture.height_pt, (whole_page, *runs)), elements
