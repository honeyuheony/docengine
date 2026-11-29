"""글줄의 위치와 글자 크기만으로 읽는 차례·문단·제목을 정한다(REQ-ENG-022·023의 규칙 부분).

문턱은 opendataloader-bench 200건에서 측정한 값이며 한국어 문서로는 측정하지 못했다.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from docengine.model import Box, Element, HeadingInfo, HeadingSource, Kind, Method

#: XY-cut 문턱(글자 크기 배수): 위아래를 먼저 나누는 틈, 단을 나누는 틈, 줄을 나누는 틈. 측정함.
_BLOCK_GAP_RATIO = 1.0
#: 측정함: ODL 200건에서 1.0이면 글자 크기보다 좁은 단 사이 틈을 못 나눠 두 단을 한 줄씩 번갈아 읽었다. 0.6·0.4는 NID가 떨어지는 문서가 늘었다.
_COLUMN_GAP_RATIO = 0.8
_LINE_GAP_RATIO = 0.1
#: 문단 묶기: 글자 크기 차이(pt)와 기준선 거리(글자 크기 배수)의 상한. 측정함.
_SAME_SIZE_PT = 0.6
_PARAGRAPH_LEADING_RATIO = 1.6
#: 제목: 본문보다 이 배수 넘게 크고 이 글자 수보다 짧으면 제목이다. 측정함.
_HEADING_SIZE_RATIO = 1.08
_HEADING_MAX_CHARS = 160
_BOLD_HEADING_MAX_CHARS = 100
_HEADING_MIN_CHARS = 2
#: 측정함: ODL 200건에서 굵은 글 3줄 이상 묶음과 그림·표 설명이 잘못 잡힌 제목의 큰 몫이었다.
_MIN_EMPHASIZED_BLOCK = 3
_CAPTION = re.compile(
    r"\s*(?:figure|fig\.?|table|chart|diagram|그림|표|사진|도표|차트)\s*[\dIVX〈<\[(:]", re.IGNORECASE
)
#: 측정함: ODL 200건에서 소문자로 시작하는 글은 문장 조각이었다. 문장 부호로 끝나는 글까지 빼면 MHS가 0.74에서 0.68로 떨어져 넣지 않았다.
_LOWERCASE_START = re.compile(r"\s*[a-z]")
#: 측정함: ODL 200건에서 점선 목차, 문장 부호로 시작하는 조각, 수치 위주 글이 잘못 잡혔다. 재현은 줄지 않았다.
_DOT_LEADER = re.compile(r"\.{4,}|…{2,}|(?:\. ){3,}")
_LEADING_PUNCTUATION = re.compile(r"\s*[,.;:)\]}]")
#: 점 하나나 둘로 이은 목차 줄 끝의 쪽 번호. 측정함: ODL 200건.
_SHORT_LEADER_PAGE_NUMBER = re.compile(r"(?:\s\.|\.\.)\s*\d{1,4}\s*$")
#: 같은 높이로 치는 차이(pt). 측정함: 나란한 글을 빼면 ODL 제목 오탐 30건이 줄고 맞은 제목 6건을 잃어 F1이 오른다. 3개 이상일 때만 빼면 F1이 낮았다.
_SAME_ROW_PT = 3.0
#: 쪽 머리말로 보는 맨 위 행의 윗변 상한(pt). 측정함: ODL에서 머리말 행은 42pt 안, ODL 밖 한국어 PDF에서 제목을 잘못 뺀 행은 71pt 아래였다.
_RUNNING_HEADER_MAX_TOP_PT = 54.0
_MAX_HEADING_LEVEL = 6
#: 이 글자로 끝나는 굵은 줄은 다음 줄과 상관없이 머리말이다.
_LABEL_ENDINGS = frozenset(":：")
#: 목차 쪽 번호로 보는 글: 아라비아 숫자 네 자리까지 또는 로마 숫자.
#: 한 쪽에 이만큼 이상의 줄이 오른쪽에 쪽 번호를 두어야 목차로 본다. 제목 옆 연도 하나로 제목을 지우지 않으려는 값이다.
_MIN_TABLE_OF_CONTENTS_LINES = 3
_PAGE_NUMBER = re.compile(r"\d{1,4}|m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})", re.IGNORECASE)


@dataclass(frozen=True)
class LineLayout:
    box: Box
    size: float
    rotated: bool
    #: 표처럼 읽는 차례에서 한 덩어리인 항목. 앞뒤 줄과 문단으로 묶지 않는다.
    standalone: bool = False
    #: 빈칸을 뺀 글자가 모두 굵은 줄.
    bold: bool = False
    #: 굵은 글자가 하나도 없는 줄.
    plain: bool = False
    #: 줄의 첫 글자와 끝 글자(빈칸 제외). 문장이 다음 줄로 이어지는지 볼 때 쓴다.
    first_char: str = ""
    last_char: str = ""


def _bands(spans: Iterable[tuple[float, float, int]], min_gap: float) -> list[list[int]]:
    """빈 띠가 min_gap 이상인 곳마다 나눈다. 정렬 한 번으로 끝나 줄 수에 거의 비례한다."""
    bands: list[list[int]] = []
    reach = 0.0
    for start, end, index in sorted(spans):
        if not bands or start - reach >= min_gap:
            bands.append([])
            reach = end
        bands[-1].append(index)
        reach = max(reach, end)
    return bands


def reading_order(lines: Sequence[LineLayout]) -> list[int]:
    """XY-cut(빈 띠로 쪽을 재귀적으로 자르는 방법)으로 줄 번호를 읽는 차례대로 돌려준다."""
    if not lines:
        return []
    size = statistics.median(line.size for line in lines)
    order: list[int] = []
    # 재귀 대신 스택을 쓴다. 줄이 많은 쪽에서도 호출 깊이 제한에 걸리지 않는다.
    stack = [list(range(len(lines)))]
    while stack:
        region = stack.pop()
        rows = [(lines[i].box[1], lines[i].box[3], i) for i in region]
        columns = [(lines[i].box[0], lines[i].box[2], i) for i in region]
        parts = _bands(rows, size * _BLOCK_GAP_RATIO)
        if len(parts) == 1:
            parts = _bands(columns, size * _COLUMN_GAP_RATIO)
        if len(parts) == 1:
            parts = _bands(rows, size * _LINE_GAP_RATIO)
        if len(parts) == 1:
            order.extend(sorted(region, key=lambda i: (lines[i].box[1], lines[i].box[0])))
        else:
            stack.extend(reversed(parts))
    return order


def _bold_heading_line_above_body(previous: LineLayout, line: LineLayout) -> bool:
    """온통 굵은 줄 아래 굵은 글자 없는 줄이 오고, 앞줄이 쌍점 머리말이거나 문장이 이어지지 않으면 앞줄은 제목이다."""
    if not previous.bold or not line.plain:
        return False
    if previous.last_char in _LABEL_ENDINGS:
        return True
    # 다음 줄이 소문자로 시작하거나, 앞줄이 다음 줄 끝에서 한 글자 폭 안까지 닿으면 줄을 채운 문장이 이어진다.
    return not line.first_char.islower() and previous.box[2] < line.box[2] - line.size


def _continues_paragraph(previous: LineLayout, line: LineLayout) -> bool:
    if previous.rotated or line.rotated or previous.standalone or line.standalone:
        return False
    if abs(previous.size - line.size) >= _SAME_SIZE_PT:
        return False
    if _bold_heading_line_above_body(previous, line):
        return False
    leading = line.box[3] - previous.box[3]
    overlaps = line.box[0] < previous.box[2] and previous.box[0] < line.box[2]
    return 0 < leading <= line.size * _PARAGRAPH_LEADING_RATIO and overlaps


def group_paragraphs(lines: Sequence[LineLayout]) -> list[list[int]]:
    """읽는 차례로 이어지는 줄을 문단으로 묶어 줄 번호 목록을 돌려준다."""
    paragraphs: list[list[int]] = []
    for index in reading_order(lines):
        if paragraphs and _continues_paragraph(lines[paragraphs[-1][-1]], lines[index]):
            paragraphs[-1].append(index)
        else:
            paragraphs.append([index])
    return paragraphs


def _style_chars(element: Element) -> Counter[tuple[float, bool]]:
    chars: Counter[tuple[float, bool]] = Counter()
    for run in element.runs:
        chars[(run.size, run.bold)] += run.end - run.start
    return chars


def _body_size(elements: Sequence[Element]) -> float | None:
    sizes: Counter[float] = Counter()
    for element in elements:
        for (size, _), count in _style_chars(element).items():
            sizes[size] += count
    # 글자 수가 같으면 작은 크기를 본문으로 본다. 정렬로 고정해야 결과가 실행마다 같다.
    return min(sizes, key=lambda size: (-sizes[size], size)) if sizes else None


def can_be_heading(text: str) -> bool:
    if (
        _CAPTION.match(text)
        or _LOWERCASE_START.match(text)
        or _DOT_LEADER.search(text)
        or _SHORT_LEADER_PAGE_NUMBER.search(text)
        or _LEADING_PUNCTUATION.match(text)
    ):
        return False
    if _mostly_not_letters(text):
        return False
    return len(text.strip()) >= _HEADING_MIN_CHARS and any(char.isalpha() for char in text)


def _mostly_not_letters(text: str) -> bool:
    letters = "".join(text.split())
    return sum(char.isalpha() for char in letters) * 2 < len(letters)


def _side_by_side_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """같은 높이에 나란한 제목 후보는 표 머리글이나 저자 목록이다. 제목은 한 줄을 혼자 차지한다."""
    rows: dict[tuple[int, int], list[str]] = {}
    for element in elements:
        if element.id in candidates and element.anchors and element.anchors[0].boxes:
            top = element.anchors[0].boxes[0][1]
            rows.setdefault((element.anchors[0].page, round(top / _SAME_ROW_PT)), []).append(element.id)
    return {element_id for ids in rows.values() if len(ids) > 1 for element_id in ids}


def _top_row_side_by_side_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """쪽 위 여백 안의 맨 위 행에 한 줄짜리 글끼리 나란히 놓이면 그 행의 제목 후보는 쪽 머리말이다(문서 이름 | 과목 번호 같은 줄).

    여백 아래에서 시작하는 맨 위 행은 본문 첫 줄(왼쪽 제목 단 옆 본문, 표지 제목)이다. 두 단 문서의 단 첫 제목 옆에는
    여러 줄 문단이나 앞 단에서 이어진 문장 조각이 오므로, 행의 글이 모두 한 줄이고 소문자로 시작하는 글이 없을 때만 뺀다.
    """
    tops: dict[int, list[tuple[float, Element]]] = {}
    for element in elements:
        if element.kind == Kind.PARAGRAPH and element.anchors and element.anchors[0].boxes:
            tops.setdefault(element.anchors[0].page, []).append((element.anchors[0].boxes[0][1], element))
    found: set[str] = set()
    for row in tops.values():
        first = min(top for top, _ in row)
        if first > _RUNNING_HEADER_MAX_TOP_PT:
            continue
        top_row = [element for top, element in row if top - first <= _SAME_ROW_PT]
        if len(top_row) > 1 and all(
            len(element.anchors[0].boxes) == 1 and not _LOWERCASE_START.match(element.text or "") for element in top_row
        ):
            found.update(element.id for element in top_row if element.id in candidates)
    return found


def _page_number_boxes(elements: Sequence[Element]) -> dict[int, list[Box]]:
    """글이 쪽 번호로만 이루어진 요소의 줄 상자를 쪽 번호별로 모은다."""
    boxes: dict[int, list[Box]] = {}
    for element in elements:
        words = (element.text or "").split()
        if words and all(_PAGE_NUMBER.fullmatch(word) for word in words):
            for anchor in element.anchors:
                boxes.setdefault(anchor.page, []).extend(anchor.boxes)
    return boxes


def _table_of_contents_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """같은 높이 오른쪽에 쪽 번호만 놓인 줄이 한 쪽에 여럿이면 목차로 보고, 그런 줄을 가진 제목 후보를 돌려준다."""
    numbers = _page_number_boxes(elements)
    # 쪽 번호 → (요소 id, 줄 위쪽 높이)
    entry_lines: dict[int, set[tuple[str, float]]] = {}
    for element in elements:
        for anchor in element.anchors:
            for line in anchor.boxes:
                middle = (line[1] + line[3]) / 2
                if any(
                    number[0] > line[2] and abs((number[1] + number[3]) / 2 - middle) <= _SAME_ROW_PT
                    for number in numbers.get(anchor.page, ())
                ):
                    entry_lines.setdefault(anchor.page, set()).add((element.id, line[1]))
    return {
        element_id
        for lines in entry_lines.values()
        if len(lines) >= _MIN_TABLE_OF_CONTENTS_LINES
        for element_id, _ in lines
        if element_id in candidates
    }


def _without_emphasized_blocks(elements: Sequence[Element], emphasized: set[str]) -> set[str]:
    """굵은 줄이 여럿 잇달아 나오면 제목이 아니라 강조한 글 묶음(인용문 등)이다."""
    kept: set[str] = set()
    block: list[str] = []
    for element in (*elements, None):
        if element is not None and element.id in emphasized:
            block.append(element.id)
            continue
        if len(block) < _MIN_EMPHASIZED_BLOCK:
            kept.update(block)
        block = []
    return kept


def mark_headings(elements: Sequence[Element]) -> list[Element]:
    """문서 전체의 글자 크기로 제목과 등급을 정한다. 요소 id와 글은 그대로 두고 종류와 등급만 바꾼다."""
    candidates = [e for e in elements if e.method == Method.RULE and e.kind == Kind.PARAGRAPH and e.runs]
    body = _body_size(candidates)
    if body is None:
        return list(elements)
    enlarged: dict[str, float] = {}
    emphasized: set[str] = set()
    for element in candidates:
        text = element.text or ""
        # 쪽을 넘어 이어 붙인 요소는 문단이다.
        if not can_be_heading(text) or len(element.anchors) > 1:
            continue
        (size, bold), _ = min(_style_chars(element).items(), key=lambda item: (-item[1], item[0]))
        if size > body * _HEADING_SIZE_RATIO and len(text) < _HEADING_MAX_CHARS:
            enlarged[element.id] = size
        elif bold and size == body and len(text) < _BOLD_HEADING_MAX_CHARS:
            emphasized.add(element.id)
    return headings_from_candidates(elements, enlarged, emphasized)


def headings_from_candidates(
    elements: Sequence[Element], enlarged: dict[str, float], emphasized: set[str]
) -> list[Element]:
    """본문보다 큰 후보(요소 id → 크기)와 굵은 후보에서 표 머리글·목차·머리말·강조 묶음을 빼고 크기 차례로 등급을 매긴다."""
    emphasized = _without_emphasized_blocks(elements, emphasized)
    found = {*enlarged, *emphasized}
    excluded = (
        _side_by_side_ids(elements, found)
        | _table_of_contents_ids(elements, found)
        | _top_row_side_by_side_ids(elements, found)
    )
    enlarged = {element_id: size for element_id, size in enlarged.items() if element_id not in excluded}
    emphasized -= excluded
    levels = {size: order + 1 for order, size in enumerate(sorted(set(enlarged.values()), reverse=True))}
    emphasized_level = len(levels) + 1

    def with_heading(element: Element) -> Element:
        if element.id in enlarged:
            level = levels[enlarged[element.id]]
        elif element.id in emphasized:
            level = emphasized_level
        else:
            return element
        heading = HeadingInfo(min(level, _MAX_HEADING_LEVEL), HeadingSource.FONT_EMPHASIS)
        return replace(element, kind=Kind.HEADING, heading=heading)

    return [with_heading(element) for element in elements]
