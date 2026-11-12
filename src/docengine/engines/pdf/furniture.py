"""쪽 위아래 가장자리에서 되풀이되는 글과 쪽 번호를 부수 요소로 나눈다(REQ-ENG-022의 규칙 부분).

문턱은 H1(hwp와 정답 PDF의 쌍) 표본에서 측정했고 K 묶음으로는 측정하지 못했다.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum

from docengine.model import Element, Kind, Method

#: 가장자리로 보는 쪽 높이 비율. 측정함: H1 재현율 0.83, 부수로 간 본문 0.15%.
EDGE_RATIO = 0.12
#: 같은 자리로 보는 위쪽 좌표 차이(pt). 측정함: 위 값과 같은 표본.
_SAME_POSITION_PT = 4.0
#: 머리말·꼬리말로 보려면 글이 나와야 하는 쪽 비율과 최소 쪽 수. 측정함: 위 값과 같은 표본.
_MIN_PAGE_RATIO = 0.3
_MIN_PAGES = 2
#: 값에서 쪽 번호를 뺀 차가 같아야 하는 요소 수. 측정함: 위 값과 같은 표본.
_MIN_SAME_OFFSET = 2
PAGE_NUMBER = re.compile(
    r"^[\s\-–—·(\[<〈]*(?:p\.?|page|쪽)?\s*(\d{1,5})\s*(?:/\s*\d{1,5}|쪽|페이지|of\s+\d+)?[\s\-–—·)\]>〉]*$",
    re.IGNORECASE,
)


class _Edge(Enum):
    TOP = "top"
    BOTTOM = "bottom"


@dataclass(frozen=True)
class _EdgeLine:
    element: Element
    page: int
    edge: _Edge
    top: float


def repeat_shape(element: Element) -> str:
    """쪽마다 숫자만 달라지는 글을 같게 보도록 숫자를 지운 글."""
    return re.sub(r"\d+", "#", " ".join((element.text or "").split()))


def _edge_line(element: Element, page_heights: Mapping[int, float]) -> _EdgeLine | None:
    if element.kind != Kind.PARAGRAPH or element.method != Method.RULE or not (element.text or "").strip():
        return None
    if len(element.anchors) != 1 or not element.anchors[0].boxes:
        return None
    anchor = element.anchors[0]
    height = page_heights[anchor.page]
    top = min(box[1] for box in anchor.boxes)
    bottom = max(box[3] for box in anchor.boxes)
    if bottom <= height * EDGE_RATIO:
        return _EdgeLine(element, anchor.page, _Edge.TOP, top)
    if top >= height * (1 - EDGE_RATIO):
        return _EdgeLine(element, anchor.page, _Edge.BOTTOM, top)
    return None


def _position_clusters(group: Sequence[_EdgeLine]) -> list[list[_EdgeLine]]:
    clusters: list[list[_EdgeLine]] = []
    for line in sorted(group, key=lambda line: line.top):
        if clusters and line.top - clusters[-1][-1].top <= _SAME_POSITION_PT:
            clusters[-1].append(line)
        else:
            clusters.append([line])
    return clusters


def _repeated_kinds(lines: Sequence[_EdgeLine], page_count: int) -> dict[str, Kind]:
    groups: defaultdict[tuple[_Edge, str], list[_EdgeLine]] = defaultdict(list)
    for line in lines:
        groups[(line.edge, repeat_shape(line.element))].append(line)
    required = max(_MIN_PAGES, math.ceil(page_count * _MIN_PAGE_RATIO))
    kinds: dict[str, Kind] = {}
    for (edge, _), group in groups.items():
        for cluster in _position_clusters(group):
            if len({line.page for line in cluster}) >= required:
                kinds.update((line.element.id, _line_kind(line.element, edge)) for line in cluster)
    return kinds


def _line_kind(element: Element, edge: _Edge) -> Kind:
    if PAGE_NUMBER.match(element.text or ""):
        return Kind.PAGE_NUMBER
    return Kind.HEADER if edge is _Edge.TOP else Kind.FOOTER


def _moving_number_ids(lines: Sequence[_EdgeLine]) -> set[str]:
    offsets: dict[str, tuple[_Edge, int]] = {}
    for line in lines:
        match = PAGE_NUMBER.match(line.element.text or "")
        if match:
            offsets[line.element.id] = (line.edge, int(match.group(1)) - line.page)
    counts = Counter(offsets.values())
    return {element_id for element_id, offset in offsets.items() if counts[offset] >= _MIN_SAME_OFFSET}


def _lone_last_number_ids(lines: Sequence[_EdgeLine]) -> set[str]:
    # 측정함: 그림 축과 표의 숫자가 아래 가장자리에 나란히 놓여, 맨 아래 줄이 혼자일 때만 쪽 번호로 본다.
    bottom = sorted((line for line in lines if line.edge is _Edge.BOTTOM), key=lambda line: line.top)
    if not bottom or not PAGE_NUMBER.match(bottom[-1].element.text or ""):
        return set()
    if len(bottom) > 1 and bottom[-1].top - bottom[-2].top <= _SAME_POSITION_PT:
        return set()
    return {bottom[-1].element.id}


def split_furniture(
    elements: Sequence[Element], page_heights: Mapping[int, float]
) -> tuple[list[Element], list[Element]]:
    """요소를 본문과 부수로 나눈다. 글자 조각이 쓰는 요소 id와 글은 그대로 두고 차례는 입력 차례를 지킨다."""
    lines = [line for element in elements if (line := _edge_line(element, page_heights))]
    page_count = len(page_heights)
    kinds = _repeated_kinds(lines, page_count)
    numbers = _lone_last_number_ids(lines) if page_count == 1 else _moving_number_ids(lines)
    kinds.update((element_id, Kind.PAGE_NUMBER) for element_id in numbers)
    body = [element for element in elements if element.id not in kinds]
    furniture = [replace(element, kind=kinds[element.id]) for element in elements if element.id in kinds]
    return body, furniture
