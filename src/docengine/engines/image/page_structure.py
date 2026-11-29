"""OCR 줄의 잉크(글자 몸통 높이·가로 획 두께)로 문단을 나누고 제목을 고른다(REQ-ENG-023의 그림 경로).

제외 규칙과 등급은 PDF 엔진의 headings_from_candidates를 쓴다. 문턱은 parse-gold 영어 이미지 30건에서, 문장 끝 제외만 한국어 쪽에서 측정했다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from docengine.engines.image.aligned_tables import find_aligned_grids
from docengine.engines.image.page_model import (
    OcrLine,
    PageScale,
    glyph_run,
    insert_in_reading_place,
    paragraph_element,
    rows_of_lines,
)
from docengine.engines.image.page_tables import read_tables
from docengine.engines.pdf.structure import can_be_heading, headings_from_candidates
from docengine.model import Element, GlyphRun
from docengine.model.address import page_block

if TYPE_CHECKING:
    import numpy
    from numpy.typing import NDArray
    from PIL.Image import Image as PillowImage

#: 줄 안에서 잉크가 가장 많은 행의 이 비율 이상인 행을 글자 몸통으로 본다(라틴 글자는 x-height, 한글은 글자 높이).
_BODY_ROW_SHARE = 0.35
#: 측정함: 영어 30건에서 본문보다 큰 제목은 몸통이 1.17~4.3배, 쪽 번호·수식 줄이 1.15~1.5배였다. 1.25 아래는 수식 줄이 섞인다.
_ENLARGED_RATIO = 1.25
#: 측정함: 영어 30건에서 굵은 제목은 획 두께가 본문의 1.20~3.8배, 굵지 않은 본문 줄은 대개 1.15배 아래였다.
_BOLD_RATIO = 1.18
#: 굵은 제목으로 보는 몸통 하한(본문 배수). 굵은 각주 번호처럼 작은 글을 뺀다. 검증 안 됨: 어림한 값.
_MIN_BOLD_BODY_RATIO = 0.85
_MAX_HEADING_LINES = 3
#: PDF 규칙(_HEADING_MAX_CHARS 160, 굵은 제목 100)과 같은 값을 쓴다.
_MAX_HEADING_CHARS = 160
_MAX_BOLD_HEADING_CHARS = 100
#: 등급을 나누는 크기 눈금(본문 배수). OCR 잉크 높이가 화소 단위로 흔들려 이보다 촘촘하면 같은 제목이 여러 등급으로 갈린다.
_LEVEL_STEP = 0.25
#: 위아래 줄의 몸통이 이 배수 넘게 다르면 다른 문단이다. 검증 안 됨: 큰 제목 바로 아래 본문을 떼려고 고른 값.
_SPLIT_SIZE_RATIO = 1.2
#: 추측한 값을 그대로 둔다(page_model._PARAGRAPH_GAP_RATIO와 같다).
_PARAGRAPH_GAP_RATIO = 0.8
#: 제목 행의 앞 상자로 허용하는 절 번호(「7」「4.1」「IV.」「A.」「가.」「제3장」). 측정함: 영어 30건의 장 번호가 글과 다른 상자로 읽혔다.
_SECTION_NUMBER = re.compile(r"(?:\d+(?:\.\d+)*\.?|[IVXLC]+\.?|[A-Z]\.|[가-하]\.|제\s*\d+\s*[편장절관조])")
#: 깊은 절 번호(「4.4.2.4.」)가 글보다 길면 can_be_heading이 숫자 위주 글로 본다. 번호를 떼고 판정한다.
_SECTION_NUMBER_PREFIX = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[IVXLC]+\.|[A-Z]\.|[가-하]\.|제\s*\d+\s*[편장절관조])\s*")
#: 글자 뒤 마침표로 끝나는 글은 문장이다(굵게 강조한 본문 문장). 측정함: 한국어 보도자료의 굵은 강조 문장이 제목으로 잡혔다.
_SENTENCE_END = re.compile(r"[^\W\d_]\.\s*$")
#: 측정함: 영어 30건에서 본문보다 큰 수식 줄(「S = kB ln Ω, (2)」)이 제목으로 잡혔다.
_FORMULA = re.compile(r"[=<>±×÷∑∫√≤≥]")


@dataclass(frozen=True)
class LineInk:
    #: 글자 몸통 높이(화소).
    body: float
    #: 가로로 이어진 어두운 화소 수의 평균(화소). 굵은 글자일수록 크다.
    stroke: float


def gray_pixels(picture: PillowImage) -> NDArray[numpy.int16]:
    import numpy as np

    return np.asarray(picture.convert("L"), dtype=np.int16)


def line_ink(gray: NDArray[numpy.int16], line: OcrLine) -> LineInk | None:
    """줄 상자 안을 밝기 중간값으로 두 값으로 나눠 잰다. 색 글자·옅은 회색 글자도 같은 기준으로 잰다."""
    import numpy as np

    x0, y0, x1, y1 = (round(value) for value in line.box)
    crop = gray[max(0, y0) : y1, max(0, x0) : x1]
    if crop.size == 0:
        return None
    low, high = np.percentile(crop, (5, 95))
    if high - low < 32:
        return None
    dark = crop < (low + high) / 2
    rows = dark.sum(axis=1)
    body_rows = np.flatnonzero(rows >= rows.max() * _BODY_ROW_SHARE)
    padded = np.pad(dark.astype(np.int8), ((0, 0), (1, 1)))
    starts = int((np.diff(padded, axis=1) == 1).sum())
    return LineInk(float(body_rows[-1] - body_rows[0] + 1), float(dark.sum()) / max(1, starts))


def _weighted_median(values: Sequence[tuple[float, int]]) -> float:
    """(값, 글자 수)의 글자 수 가중 중앙값. 쪽 글 대부분을 차지하는 본문 줄의 값이 된다."""
    ordered = sorted(values)
    half = sum(weight for _, weight in ordered) / 2
    seen = 0
    for value, weight in ordered:
        seen += weight
        if seen >= half:
            return value
    return ordered[-1][0]


@dataclass(frozen=True)
class _Style:
    size: float
    stroke: float


def _style(lines: Sequence[OcrLine], inks: dict[int, LineInk]) -> _Style | None:
    measured = [(inks[id(line)], len(line.text)) for line in lines if id(line) in inks]
    if not measured:
        return None
    return _Style(
        _weighted_median([(ink.body, chars) for ink, chars in measured]),
        _weighted_median([(ink.stroke, chars) for ink, chars in measured]),
    )


def _bold(style: _Style | None, body: _Style) -> bool:
    return style is not None and style.stroke >= body.stroke * _BOLD_RATIO


def _same_style(above: _Style | None, below: _Style | None, body: _Style | None) -> bool:
    if above is None or below is None or body is None:
        return True
    if _bold(above, body) != _bold(below, body):
        return False
    return max(above.size, below.size) <= min(above.size, below.size) * _SPLIT_SIZE_RATIO


def paragraphs_by_style(lines: Sequence[OcrLine], inks: dict[int, LineInk], body: _Style | None) -> list[list[OcrLine]]:
    """page_model의 빈 줄 높이 규칙에 더해, 굵기나 몸통 크기가 바뀌는 행에서도 문단을 나눈다. 잉크를 못 재면 빈 줄 높이만 본다."""
    paragraphs: list[list[OcrLine]] = []
    previous_bottom = previous_height = 0.0
    previous_style: _Style | None = None
    for row in rows_of_lines(lines):
        top = min(line.box[1] for line in row)
        style = _style(row, inks)
        gap = top - previous_bottom > previous_height * _PARAGRAPH_GAP_RATIO
        if not paragraphs or gap or not _same_style(previous_style, style, body):
            paragraphs.append([])
        paragraphs[-1].extend(row)
        previous_bottom = max(line.box[3] for line in row)
        previous_height = previous_bottom - top
        previous_style = style
    return paragraphs


def _laid_out_like_a_row_of_cells(members: Sequence[OcrLine]) -> bool:
    """한 행에 따로 떨어진 상자가 셋 이상이거나, 둘인데 앞 상자가 절 번호가 아니면 표 행·목차 줄이다."""
    for row in rows_of_lines(members):
        if len(row) >= 3 or (len(row) == 2 and not _SECTION_NUMBER.fullmatch(row[0].text.strip())):
            return True
    return False


def _heading_candidates(
    paragraphs: Sequence[tuple[Element, list[OcrLine]]], inks: dict[int, LineInk], body: _Style
) -> tuple[dict[str, float], set[str]]:
    enlarged: dict[str, float] = {}
    emphasized: set[str] = set()
    for element, members in paragraphs:
        text = element.text or ""
        style = _style(members, inks)
        if (
            style is None
            or len(rows_of_lines(members)) > _MAX_HEADING_LINES
            or not can_be_heading(_SECTION_NUMBER_PREFIX.sub("", text, count=1))
            or _FORMULA.search(text)
            or _SENTENCE_END.search(text)
            or _laid_out_like_a_row_of_cells(members)
        ):
            continue
        ratio = style.size / body.size
        if ratio >= _ENLARGED_RATIO and len(text) < _MAX_HEADING_CHARS:
            enlarged[element.id] = round(ratio / _LEVEL_STEP) * _LEVEL_STEP
        elif _bold(style, body) and ratio >= _MIN_BOLD_BODY_RATIO and len(text) < _MAX_BOLD_HEADING_CHARS:
            emphasized.add(element.id)
    return enlarged, emphasized


def page_text_tables_and_headings(
    number: int, picture: PillowImage, scale_x: float, scale_y: float, lines: Sequence[OcrLine]
) -> tuple[list[GlyphRun], list[Element]]:
    """쪽 글·표·제목을 읽는 차례로 합쳐 돌려준다. 그은 선 표는 page_tables가 찾는다."""
    scale = PageScale(scale_x, scale_y)
    found = read_tables(number, picture, scale, lines, more_grids=find_aligned_grids)
    gray = gray_pixels(picture)
    inks = {id(line): ink for line in found.lines_outside if (ink := line_ink(gray, line)) is not None}
    body = _style(found.lines_outside, inks)
    groups = paragraphs_by_style(found.lines_outside, inks, body)
    runs: list[GlyphRun] = []
    paragraphs: list[tuple[Element, list[OcrLine]]] = []
    for block, members in enumerate(groups):
        element_id = page_block(number, block)
        member_runs = [glyph_run(f"{element_id}.g{i}", element_id, line, scale) for i, line in enumerate(members)]
        runs.extend(member_runs)
        paragraphs.append((paragraph_element(element_id, members, member_runs, number, scale), members))
    elements = [element for element, _ in paragraphs]
    if body is not None:
        enlarged, emphasized = _heading_candidates(paragraphs, inks, body)
        elements = headings_from_candidates(elements, enlarged, emphasized)
    return [*runs, *found.runs], insert_in_reading_place(elements, found.tables)
