"""OCR 줄의 잉크(글자 몸통 높이·가로 획 두께)로 문단을 나누고 제목을 고른다(REQ-ENG-023의 그림 경로).

제외 규칙과 등급은 PDF 엔진의 headings_from_candidates를 쓴다. 문턱은 parse-gold 영어 이미지 30건에서, 문장 끝 제외만 한국어 쪽에서 측정했다.
"""

from __future__ import annotations

import itertools
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from docengine.engines.image.aligned_tables import figure_ink, find_aligned_grids
from docengine.engines.image.page_columns import column_blocks
from docengine.engines.image.page_model import (
    OcrLine,
    PageScale,
    dark_in_box,
    glyph_run,
    insert_in_reading_place,
    paragraph_element,
    rows_of_lines,
)
from docengine.engines.image.page_tables import read_tables
from docengine.engines.pdf.structure import can_be_heading, headings_from_candidates
from docengine.model import Element, GlyphRun, HeadingInfo, HeadingSource, Kind
from docengine.model.address import page_block

if TYPE_CHECKING:
    import numpy
    from numpy.typing import NDArray
    from PIL.Image import Image as PillowImage

#: 줄 안에서 잉크가 가장 많은 행의 이 비율 이상인 행을 글자 몸통으로 본다(라틴 글자는 x-height, 한글은 글자 높이).
#: 측정함: parse-gold 이미지 제목 F1(영어/한국어)이 0.25에서 0.667/0.364, 0.35에서 0.737/0.351, 0.5에서 0.842/0.385였다.
#: 0.5는 표본 밖 확인 세트에서 맞은 제목을 하나 잃어 바꾸지 않았다.
_BODY_ROW_SHARE = 0.35
#: 상자의 어두운 화소가 이 비율을 넘으면 칠한 띠 위 밝은 글자라 밝은 화소를 글자로 본다.
#: 측정함: parse-gold 이미지·표본 밖 세 세트의 3자 이상 줄 11,272개에서 보통 줄은 모두 0.45 이하, 칠한 띠 위 글은 0.50 이상이었다.
_INVERTED_DARK_SHARE = 0.5
#: 표 밖 글이 이 글자 수보다 적으면 본문 모양을 쪽의 모든 줄(표 칸 포함)로 잡는다. 표 밖 몇 줄의 가중 중앙값은 굵은 제목 줄이 되기도 한다.
#: 측정함: parse-gold hwpctl 쪽은 표 밖 네 줄(56자)뿐이라 굵은 「1. ParametetSet」을 본문으로 잡았다. 100에서는 parse-gold와 표본 밖 세 세트의 척도 값과 예측 제목 수가 200과 같았고, 400에서는 척도 값은 같고 confirm53 한국어 예측 제목만 8개에서 9개로 늘었다.
_MIN_BODY_SAMPLE_CHARS = 200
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
#: 폭이 글줄 높이의 이 배수보다 좁은 그은 선 격자는 로고·아이콘 속 선이다. 측정함: 표본 세 묶음의 그은 선 표는 가장 좁은 것이 6.7배, 로고 격자는 1.4~3.7배였다.
_MIN_RULED_TABLE_WIDTH = 5.0
#: 제목 행의 앞 상자로 허용하는 절 번호(「7」「4.1」「IV.」「A.」「가.」「제3장」). 측정함: 영어 30건의 장 번호가 글과 다른 상자로 읽혔다.
_SECTION_NUMBER = re.compile(r"(?:\d+(?:\.\d+)*\.?|[IVXLC]+\.?|[A-Z]\.|[가-하]\.|제\s*\d+\s*[편장절관조])")
#: 깊은 절 번호(「4.4.2.4.」)가 글보다 길면 can_be_heading이 숫자 위주 글로 본다. 번호를 떼고 판정한다.
_SECTION_NUMBER_PREFIX = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[IVXLC]+\.|[A-Z]\.|[가-하]\.|제\s*\d+\s*[편장절관조])\s*")
#: 글자 뒤 마침표로 끝나는 글은 문장이다(굵게 강조한 본문 문장). 측정함: 한국어 보도자료의 굵은 강조 문장이 제목으로 잡혔다.
_SENTENCE_END = re.compile(r"[^\W\d_]\.\s*$")
#: 행 끝의 문장 끝 부호. 이 부호로 끝난 행 다음에서는 문장이 이어지지 않는다.
_SENTENCE_STOP = re.compile(r"[.!?。]\W*$")
#: 행 끝이 한국어 문장 끝(「…합니다」, 개조식 「…있음」)이거나, 글 끝이 앞말에 이어지는 주제 조사(「…제2차관은」)·서식의 받는 사람(「… 귀하」)이면 제목이 아니다.
#: 측정함: parse-gold 한국어 보도자료·서식에서 이 모양의 굵거나 큰 줄이 제목으로 잡혔다(표어, 개조식 요약, 문단 첫 행, 서식 끝 줄).
_KOREAN_SENTENCE_END = re.compile(r"(?:니다|(?:있|없|었|았|였|했|됐|겠)음)\s*$")
_KOREAN_NOT_HEADING_END = re.compile(r"(?:[가-힣](?:은|는)|귀하|귀중)\s*$")
#: 모든 행이 목록 표지(「①」「1 」「○」「•」)로 시작하는 여러 행 문단은 목록이다. 측정함: parse-gold 한국어 굵은 ①②③ 목록이 제목 하나로 잡혔다.
_LIST_ITEM_START = re.compile(r"^\s*(?:[①-⑳]|\d{1,2}(?=[^\d.)])|[○●◦▪•·∙□■◆◇※])")
#: 괄호 한 쌍이 글 전체를 감싸면(「(필요시)」) 덧붙인 설명이다. 괄호 번호·접미사가 따로 있는 글(「(1) 추진 배경 (안)」)은 아니다.
_OPENING_PARENTHESES = "(（"
_CLOSING_PARENTHESES = ")）"
#: 줄표로 감싼 부제(「- … -」). 큰 제목 바로 아래 부제는 OCR이 앞 줄표를 놓쳐도 뒤 줄표로 본다.
_DASHED_SUBTITLE = re.compile(r"^\s*[-–—].*[-–—]\s*$")
_DASH_END = re.compile(r"[-–—]\s*$")
#: 측정함: 영어 30건에서 본문보다 큰 수식 줄(「S = kB ln Ω, (2)」)이 제목으로 잡혔다.
_FORMULA = re.compile(r"[=<>±×÷∑∫√≤≥]")
#: 공문서 항목 번호 체계(1. → 가. → 1) → 가) → (1) → (가) → ① → ㉮)의 단계 차례. 번호 뒤에 글이 있어야 한다.
_OUTLINE_NUMBERS = tuple(
    re.compile(pattern)
    for pattern in (
        r"\d{1,2}\.(?!\d)",
        r"[가-하]\.",
        r"\d{1,2}\)",
        r"[가-하]\)",
        r"[(（]\d{1,2}[)）]",
        r"[(（][가-하][)）]",
        r"[①-⑳]",
        r"[㉮-㉻]",
    )
)
#: 한 쪽에 번호 행이 이만큼 있고 단계가 둘 이상이며, 깊은 단계일수록 줄 높이의 _MIN_OUTLINE_INDENT배 넘게 더 들여썼으면 개요 번호다.
#: 측정함: parse-gold hwp-multi-002 3쪽의 단계 사이 들여쓰기는 17.6~37.6화소(줄 높이 중앙값 43.0의 0.41~0.87배)라 0.5배로는 걸리지 않았다.
#: 행 수 3은 검증 안 됨: 번호 두 줄짜리 목록을 개요로 보지 않으려고 고른 값이다.
_MIN_OUTLINE_ROWS = 3
_MIN_OUTLINE_INDENT = 0.25
#: PDF 제목 규칙(structure._MAX_HEADING_LEVEL)과 같은 값을 쓴다.
_MAX_HEADING_LEVEL = 6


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
    import numpy as np

    dark = dark_in_box(gray, line.box)
    if dark is None:
        return None
    if dark.mean() > _INVERTED_DARK_SHARE:
        dark = ~dark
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


def _fills_column(row: Sequence[OcrLine], right_edge: float, line_height: float) -> bool:
    """단 오른쪽 끝에서 한 줄 높이 안까지 닿고 상자 사이가 한 줄 높이보다 좁은 행은 줄을 채운 행이다."""
    spread = any(after.box[0] - before.box[2] >= line_height for before, after in itertools.pairwise(row))
    return not spread and max(line.box[2] for line in row) >= right_edge - line_height


def _not_much_smaller(above: _Style | None, below: _Style | None) -> bool:
    return above is None or below is None or below.size * _SPLIT_SIZE_RATIO >= above.size


def _row_text(row: Sequence[OcrLine]) -> str:
    return " ".join(line.text.strip() for line in row).strip()


def _sentence_runs_on(
    above: Sequence[OcrLine], below: Sequence[OcrLine], right_edge: float, line_height: float
) -> bool:
    """윗행이 줄을 채우고 문장 끝 부호 없이 끝나며, 아래 행이 짧은 대문자 시작 행(제목 모양)이 아니면 문장이 이어진다."""
    if not _fills_column(above, right_edge, line_height) or _SENTENCE_STOP.search(_row_text(above)):
        return False
    text = _row_text(below)
    starts_like_a_title = text[:1].isupper() and not _SENTENCE_STOP.search(text)
    return not starts_like_a_title or _fills_column(below, right_edge, line_height)


def paragraphs_by_style(lines: Sequence[OcrLine], inks: dict[int, LineInk], body: _Style | None) -> list[list[OcrLine]]:
    """page_model의 빈 줄 높이 규칙에 더해, 문장이 이어지지 않는 행에서 굵기나 몸통 크기가 바뀌면 문단을 나눈다."""
    paragraphs: list[list[OcrLine]] = []
    previous_bottom = previous_height = 0.0
    previous_style: _Style | None = None
    previous_row: list[OcrLine] = []
    # 단 오른쪽 끝은 줄 끝의 90 백분위로 잡는다. 한두 줄 튀어나온 쪽 번호·머리말이 끝을 정하지 않게 한다.
    rights = sorted(line.box[2] for line in lines)
    right_edge = rights[round(0.9 * (len(rights) - 1))] if rights else 0.0
    # 줄 높이는 덩어리의 상자 높이 중앙값이다. 회전 표·그림 상자가 섞인 행의 높이를 쓰면 줄을 채웠다고 잘못 본다.
    line_height = statistics.median(line.box[3] - line.box[1] for line in lines) if lines else 0.0
    for row in rows_of_lines(lines):
        top = min(line.box[1] for line in row)
        style = _style(row, inks)
        gap = top - previous_bottom > previous_height * _PARAGRAPH_GAP_RATIO
        # 문장이 이어지면 굵게 강조한 단어나 대문자·숫자가 많아 크게 측정된 행이 있어도 같은 문단이다.
        # 윗행이 1.2배 넘게 크게 측정됐으면 아래 행이 소문자로 시작할 때만 잇는다. 한국어 큰 제목 아래 부제는 문장이 이어지지 않는다.
        runs_on = (
            bool(previous_row)
            and _sentence_runs_on(previous_row, row, right_edge, line_height)
            and (_not_much_smaller(previous_style, style) or _row_text(row)[:1].islower())
        )
        if not paragraphs or gap or not (runs_on or _same_style(previous_style, style, body)):
            paragraphs.append([])
        paragraphs[-1].extend(row)
        previous_bottom = max(line.box[3] for line in row)
        previous_height = previous_bottom - top
        previous_style = style
        previous_row = row
    return paragraphs


def _laid_out_like_a_row_of_cells(members: Sequence[OcrLine]) -> bool:
    """한 행에 따로 떨어진 상자가 셋 이상이거나, 둘인데 앞 상자가 절 번호가 아니면 표 행·목차 줄이다."""
    for row in rows_of_lines(members):
        if len(row) >= 3 or (len(row) == 2 and not _SECTION_NUMBER.fullmatch(row[0].text.strip())):
            return True
    return False


def _reads_as_a_list(members: Sequence[OcrLine]) -> bool:
    rows = rows_of_lines(members)
    return len(rows) >= 2 and all(_LIST_ITEM_START.match(_row_text(row)) for row in rows)


def _wrapped_in_parentheses(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 2 or stripped[0] not in _OPENING_PARENTHESES or stripped[-1] not in _CLOSING_PARENTHESES:
        return False
    depth = 0
    for index, char in enumerate(stripped):
        if char in _OPENING_PARENTHESES:
            depth += 1
        elif char in _CLOSING_PARENTHESES:
            depth -= 1
            if depth == 0 and index < len(stripped) - 1:
                return False
    return depth == 0


def _heading_candidates(
    paragraphs: Sequence[tuple[Element, list[OcrLine]]], inks: dict[int, LineInk], body: _Style
) -> tuple[dict[str, float], set[str]]:
    enlarged: dict[str, float] = {}
    emphasized: set[str] = set()
    previous_id = ""
    for element, members in paragraphs:
        text = element.text or ""
        style = _style(members, inks)
        under_a_title, previous_id = previous_id in enlarged, element.id
        if (
            style is None
            or len(rows_of_lines(members)) > _MAX_HEADING_LINES
            or not can_be_heading(_SECTION_NUMBER_PREFIX.sub("", text, count=1))
            or _FORMULA.search(text)
            or _SENTENCE_END.search(text)
            or _KOREAN_NOT_HEADING_END.search(text)
            or any(_KOREAN_SENTENCE_END.search(_row_text(row)) for row in rows_of_lines(members))
            or _reads_as_a_list(members)
            or _wrapped_in_parentheses(text)
            or _DASHED_SUBTITLE.match(text)
            or (under_a_title and _DASH_END.search(text))
            or _laid_out_like_a_row_of_cells(members)
        ):
            continue
        ratio = style.size / body.size
        if ratio >= _ENLARGED_RATIO and len(text) < _MAX_HEADING_CHARS:
            enlarged[element.id] = round(ratio / _LEVEL_STEP) * _LEVEL_STEP
        elif _bold(style, body) and ratio >= _MIN_BOLD_BODY_RATIO and len(text) < _MAX_BOLD_HEADING_CHARS:
            emphasized.add(element.id)
    return enlarged, emphasized


def _outline_depth(text: str) -> int | None:
    stripped = text.lstrip()
    for depth, pattern in enumerate(_OUTLINE_NUMBERS):
        match = pattern.match(stripped)
        if match and stripped[match.end() :].strip():
            return depth
    return None


def _outline_rows(groups: Sequence[list[OcrLine]]) -> dict[int, int]:
    """개요 번호로 시작하는 행의 첫 상자 id → 쪽에 나온 단계 가운데 몇째인지. 쪽이 개요 번호 체계가 아니면 비어 있다."""
    found: dict[int, tuple[int, float]] = {}
    heights: list[float] = []
    for group in groups:
        for row in rows_of_lines(group):
            heights.extend(line.box[3] - line.box[1] for line in row)
            depth = _outline_depth(_row_text(row))
            if depth is not None:
                found[id(row[0])] = (depth, min(line.box[0] for line in row))
    depths = sorted({depth for depth, _ in found.values()})
    if len(found) < _MIN_OUTLINE_ROWS or len(depths) < 2:
        return {}
    lefts = {depth: statistics.median(left for each, left in found.values() if each == depth) for depth in depths}
    indent = statistics.median(heights) * _MIN_OUTLINE_INDENT
    if any(lefts[deeper] - lefts[shallower] < indent for shallower, deeper in itertools.pairwise(depths)):
        return {}
    rank = {depth: order for order, depth in enumerate(depths)}
    return {key: rank[depth] for key, (depth, _) in found.items()}


def _split_at_outline_rows(group: list[OcrLine], outline_rows: dict[int, int]) -> list[list[OcrLine]]:
    parts: list[list[OcrLine]] = []
    for row in rows_of_lines(group):
        if not parts or id(row[0]) in outline_rows:
            parts.append([])
        parts[-1].extend(row)
    return parts


def _with_outline_headings(
    elements: list[Element], paragraphs: Sequence[tuple[Element, list[OcrLine]]], outline_rows: dict[int, int]
) -> list[Element]:
    """개요 번호 문단(3행 이하)을 제목으로 바꾼다. 이미 제목인 번호 문단이 있으면 그 등급에서 단계 차례로 이어 매긴다."""
    numbered: dict[str, int] = {}
    for element, members in paragraphs:
        rows = rows_of_lines(members)
        if id(rows[0][0]) in outline_rows and len(rows) <= _MAX_HEADING_LINES:
            numbered[element.id] = outline_rows[id(rows[0][0])]
    if not numbered:
        return elements
    starts = [e.heading.level - numbered[e.id] for e in elements if e.id in numbered and e.heading is not None]
    first = min(starts) if starts else max((e.heading.level for e in elements if e.heading is not None), default=0) + 1

    def with_heading(element: Element) -> Element:
        if element.id not in numbered or element.heading is not None:
            return element
        level = min(max(first + numbered[element.id], 1), _MAX_HEADING_LEVEL)
        return replace(element, kind=Kind.HEADING, heading=HeadingInfo(level, HeadingSource.NUMBER_MARKER))

    return [with_heading(element) for element in elements]


def _with_outline_subheadings(
    elements: list[Element], paragraphs: Sequence[tuple[Element, list[OcrLine]]]
) -> list[Element]:
    """개요 번호 제목 바로 아래 한 행이 더 깊은 개요 번호로 시작하고 왼쪽으로 나오지 않았으면 한 등급 아래 제목으로 바꾼다."""
    by_id = {element.id: element for element in elements}
    for (above, above_lines), (below, below_lines) in itertools.pairwise(paragraphs):
        heading = by_id[above.id].heading
        text = below.text or ""
        upper, lower = _outline_depth(above.text or ""), _outline_depth(text)
        if (
            heading is None
            or by_id[below.id].heading is not None
            or upper is None
            or lower is None
            or lower <= upper
            or len(rows_of_lines(below_lines)) != 1
            or min(line.box[0] for line in below_lines) < min(line.box[0] for line in above_lines)
            or len(text) >= _MAX_BOLD_HEADING_CHARS
            or not can_be_heading(text)
            or _KOREAN_SENTENCE_END.search(text)
            or _KOREAN_NOT_HEADING_END.search(text)
        ):
            continue
        level = min(heading.level + 1, _MAX_HEADING_LEVEL)
        by_id[below.id] = replace(below, kind=Kind.HEADING, heading=HeadingInfo(level, HeadingSource.NUMBER_MARKER))
    return [by_id[element.id] for element in elements]


def page_text_tables_and_headings(
    number: int, picture: PillowImage, scale_x: float, scale_y: float, lines: Sequence[OcrLine]
) -> tuple[list[GlyphRun], list[Element]]:
    """쪽 글·표·제목을 읽는 차례로 합쳐 돌려준다. 그은 선 표는 page_tables가 찾는다."""
    scale = PageScale(scale_x, scale_y)
    gray = gray_pixels(picture)
    figure = figure_ink(gray, lines)
    found = read_tables(
        number,
        picture,
        scale,
        lines,
        more_grids=lambda outside, scale: [
            grid for column in column_blocks(outside, gray) for grid in find_aligned_grids(column, scale, figure)
        ],
        min_ruled_width_lines=_MIN_RULED_TABLE_WIDTH,
        faint_rules=True,
        form_tables=True,
    )
    columns = column_blocks(found.lines_outside, gray)
    text_lines = [line for column in columns for line in column]
    inks = {id(line): ink for line in text_lines if (ink := line_ink(gray, line)) is not None}
    body = _style(text_lines, inks)
    if sum(len(line.text) for line in text_lines) < _MIN_BODY_SAMPLE_CHARS:
        page_inks = {id(line): ink for line in lines if (ink := line_ink(gray, line)) is not None}
        body = _style(lines, page_inks) or body
    groups = [paragraph for column in columns for paragraph in paragraphs_by_style(column, inks, body)]
    outline_rows = _outline_rows(groups)
    if outline_rows:
        groups = [part for group in groups for part in _split_at_outline_rows(group, outline_rows)]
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
    elements = _with_outline_headings(elements, paragraphs, outline_rows)
    if not outline_rows:
        elements = _with_outline_subheadings(elements, paragraphs)
    return [*runs, *found.runs], insert_in_reading_place(elements, found.tables)
