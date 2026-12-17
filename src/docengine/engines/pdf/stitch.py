"""쪽 끝에서 끊긴 문단과 표를 다음 쪽 첫 문단·표와 잇는다(REQ-ENG-027).

넘긴 쪽은 고칠 수 없으므로, 다음 쪽을 넘기기 전에 그 쪽 첫 문단과 글자 조각이 앞 요소의 id를 쓰게 바꾼다.
정본의 요소 합치기는 문서 끝의 merge_stitched가 한다.
문턱은 H1(hwp와 정답 PDF의 쌍) 표본에서 측정했고 K 묶음으로는 측정하지 못했다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import replace

from docengine.engines.pdf.furniture import EDGE_RATIO, PAGE_NUMBER, repeat_shape
from docengine.model import Element, GlyphRun, Kind, Method, Page, TableInfo

#: 같은 글자 크기로 보는 차이(pt). 측정함: H1 재현율 0.72, 정밀도 0.69의 표본.
_SAME_SIZE_PT = 0.6
#: 앞 쪽 끝 줄이 문단 오른쪽 끝에서 떨어져도 되는 거리(쪽 너비 비율). 측정함: 위 값과 같은 표본.
_LINE_END_SLACK_RATIO = 0.06
#: 앞 쪽 끝 줄 오른쪽이 넘어야 하는 위치(쪽 너비 비율). 측정함: 위 값과 같은 표본.
_MIN_LINE_END_RATIO = 0.45
#: 들여쓴 첫 줄로 보는 차이(pt). 측정함: 위 값과 같은 표본.
_INDENT_PT = 3.0
_MIN_TAIL_CHARS = 10
_SEPARATOR = "\n"
_LIST_MARKER = re.compile(
    r"^\s*(?:[□■○●◦◎◇◆▶▷►ㅇ※\-–—·•*∙<〈《\[【◼-]|[oOQ]\d*[.\s]|\d+\s|\(뒤쪽\)|\(?\d{1,3}[.)]"
    r"|[가-힣][.)]|\([가-힣]\)|[①-⑳]|제\s*\d+\s*[조장절항])"
)
_SENTENCE_END = re.compile(r"(?:[.!?。！？:;…]['\"”’)\]」』〉》]*|[음함임됨])$")
#: 같은 열 경계로 보는 차이(pt). 측정함: H1 표 잇기 표본.
_SAME_COLUMN_PT = 3.0
#: 쪽 끝 표로 보려면 표 아래 끝이 넘어야 하는 위치, 쪽 첫 표로 보려면 표 위 끝이 넘지 말아야 하는 위치(쪽 높이 비율). 측정함: 위 값과 같은 표본.
_MIN_TABLE_BOTTOM_RATIO = 0.75
_MIN_STITCHED_TABLE_COLUMNS = 2
_MAX_TABLE_TOP_RATIO = 0.25
_TOP = "top"
_BOTTOM = "bottom"


def _edge(element: Element, page_height: float) -> str | None:
    boxes = element.anchors[0].boxes if element.anchors else ()
    if not boxes:
        return None
    if max(box[3] for box in boxes) <= page_height * EDGE_RATIO:
        return _TOP
    if min(box[1] for box in boxes) >= page_height * (1 - EDGE_RATIO):
        return _BOTTOM
    return None


def _is_paragraph(element: Element) -> bool:
    return element.kind == Kind.PARAGRAPH and bool(element.runs)


def _can_stitch(element: Element) -> bool:
    if not _is_paragraph(element) or element.method != Method.RULE or element.children:
        return False
    return bool((element.text or "").strip()) and len(element.anchors) == 1 and bool(element.anchors[0].boxes)


def _size_chars(elements: Iterable[Element]) -> Counter[float]:
    chars: Counter[float] = Counter()
    for element in elements:
        for run in element.runs:
            chars[run.size] += run.end - run.start
    return chars


def _dominant_size(elements: Iterable[Element]) -> float | None:
    chars = _size_chars(elements)
    # 글자 수가 같으면 작은 크기를 고른다. 정렬로 고정해야 결과가 실행마다 같다.
    return min(chars, key=lambda size: (-chars[size], size)) if chars else None


def _tail_can_continue(text: str) -> bool:
    return len(text) >= _MIN_TAIL_CHARS and not _SENTENCE_END.search(text) and not "" <= text[-1] <= ""


def _line_reaches_end(tail: Element, page_width: float, text_right: float | None) -> bool:
    boxes = tail.anchors[0].boxes
    last_right = boxes[-1][2]
    # 한 줄 문단은 자기 오른쪽 끝을 모르므로 그 쪽 글의 오른쪽 끝과 견준다.
    right = max(box[2] for box in boxes) if len(boxes) > 1 else (text_right or last_right)
    return last_right >= right - page_width * _LINE_END_SLACK_RATIO and last_right >= page_width * _MIN_LINE_END_RATIO


def _first_line_indented(head: Element) -> bool:
    boxes = head.anchors[0].boxes
    return len(boxes) > 1 and boxes[0][0] > min(box[0] for box in boxes) + _INDENT_PT


def _continues(tail: Element, head: Element, page_width: float, text_right: float | None) -> bool:
    if not (_can_stitch(tail) and _can_stitch(head)) or _LIST_MARKER.match(head.text or ""):
        return False
    tail_size = _dominant_size([tail])
    head_size = _dominant_size([head])
    if tail_size is None or head_size is None or abs(tail_size - head_size) >= _SAME_SIZE_PT:
        return False
    if not _tail_can_continue((tail.text or "").rstrip()):
        return False
    return _line_reaches_end(tail, page_width, text_right) and not _first_line_indented(head)


class PageStitcher:
    """문서 하나를 쪽 차례로 지나며 쪽 경계에서 이을 문단을 찾는다.

    부수 판단은 문서 끝에 나오므로, 여기서는 쪽 번호 꼴이거나 앞 두 쪽의 같은 가장자리에 같은 글이 있으면 부수로 짐작한다.
    """

    def __init__(self) -> None:
        self._tail: Element | None = None
        self._text_right: float | None = None
        self._edge_shapes: dict[int, set[tuple[str, str]]] = {}

    def forget_tail(self) -> None:
        """OCR 쪽처럼 잇지 않는 쪽을 지날 때 부른다."""
        self._tail = None

    def stitch(self, page: Page, elements: Sequence[Element]) -> tuple[Page, list[Element]]:
        repeated = self._edge_shapes.get(page.page - 1, set()) | self._edge_shapes.get(page.page - 2, set())
        stitched_page, stitched = self._rename_head(page, list(elements), repeated)
        self._edge_shapes[page.page] = {
            (edge, repeat_shape(element))
            for element in stitched
            if element.kind == Kind.PARAGRAPH and (edge := _edge(element, page.height))
        }
        self._remember_tail(stitched, page.height, repeated)
        return stitched_page, stitched

    def _rename_head(
        self, page: Page, elements: list[Element], repeated: set[tuple[str, str]]
    ) -> tuple[Page, list[Element]]:
        head = self._first_body_element(elements, page, repeated)
        tail = self._tail
        if tail is None or head is None or not _continues(tail, head, page.width, self._text_right):
            return page, elements
        items = tuple(
            replace(item, element=tail.id) if isinstance(item, GlyphRun) and item.element == head.id else item
            for item in page.items
        )
        elements[elements.index(head)] = replace(head, id=tail.id, source_address=tail.source_address)
        return replace(page, items=items), elements

    def _first_body_element(
        self, elements: Sequence[Element], page: Page, repeated: set[tuple[str, str]]
    ) -> Element | None:
        for element in elements:
            if element.kind != Kind.PARAGRAPH or _edge(element, page.height) != _TOP:
                return element
            # 첫 머리말은 앞 쪽에 같은 글이 없다. 그래서 이어지지 않는 위 가장자리 글은 모두 건너뛴다.
            if self._looks_repeated(element, page.height, repeated) or self._tail is None:
                continue
            if _continues(self._tail, element, page.width, self._text_right):
                return element
        return None

    @staticmethod
    def _looks_repeated(element: Element, page_height: float, repeated: set[tuple[str, str]]) -> bool:
        edge = _edge(element, page_height)
        if edge is None:
            return False
        return bool(PAGE_NUMBER.match(element.text or "")) or (edge, repeat_shape(element)) in repeated

    def _remember_tail(self, elements: Sequence[Element], page_height: float, repeated: set[tuple[str, str]]) -> None:
        kept = [
            element
            for element in elements
            if not (
                element.kind == Kind.PARAGRAPH
                and _edge(element, page_height) == _BOTTOM
                and self._looks_repeated(element, page_height, repeated)
            )
        ]
        body_size = _dominant_size(kept)
        self._tail = None
        for element in reversed(kept):
            # 쪽 끝의 각주처럼 본문보다 작은 글은 건너뛴다.
            size = _dominant_size([element]) if _is_paragraph(element) else None
            if body_size is not None and size is not None and size < body_size - _SAME_SIZE_PT:
                continue
            self._tail = element
            break
        rights = [
            box[2]
            for element in kept
            if element.kind == Kind.PARAGRAPH and element.anchors
            for box in element.anchors[0].boxes
        ]
        self._text_right = max(rights, default=None)


def _joined(first: Element, later: Element) -> Element:
    gap = len(first.text or "") + len(_SEPARATOR)
    return replace(
        first,
        text=f"{first.text}{_SEPARATOR}{later.text}",
        anchors=(*first.anchors, *later.anchors),
        runs=(*first.runs, *(replace(run, start=run.start + gap, end=run.end + gap) for run in later.runs)),
        glyph_map=(
            *first.glyph_map,
            *(replace(entry, start=entry.start + gap, end=entry.end + gap) for entry in later.glyph_map),
        ),
    )


def merge_stitched(elements: Iterable[Element]) -> list[Element]:
    """PageStitcher가 같은 id를 준 요소를 처음 나온 자리에 하나로 합친다."""
    merged: dict[str, Element] = {}
    for element in elements:
        merged[element.id] = _joined(merged[element.id], element) if element.id in merged else element
    return list(merged.values())


def _column_edges(table: Element) -> list[float]:
    edges = sorted(
        {
            edge
            for cell in table.children
            for anchor in cell.anchors
            for box in anchor.boxes
            for edge in (box[0], box[2])
        }
    )
    merged: list[float] = []
    for edge in edges:
        if not merged or edge - merged[-1] > _SAME_COLUMN_PT:
            merged.append(edge)
    return merged


def _same_columns(first: Element, second: Element) -> bool:
    first_edges, second_edges = _column_edges(first), _column_edges(second)
    return len(first_edges) == len(second_edges) and all(
        abs(a - b) <= _SAME_COLUMN_PT for a, b in zip(first_edges, second_edges, strict=True)
    )


def _table_continues(first: Element, second: Element, page_heights: dict[int, float]) -> bool:
    if first.kind is not Kind.TABLE or second.kind is not Kind.TABLE or first.table is None or second.table is None:
        return False
    # 측정함: 한 열짜리 격자는 쪽마다 놓인 글상자였다(H1 hwp3-sample4). 표로 잇지 않는다.
    if first.table.cols != second.table.cols or first.table.cols < _MIN_STITCHED_TABLE_COLUMNS:
        return False
    if not first.anchors or not second.anchors:
        return False
    last, head = first.anchors[-1], second.anchors[0]
    if head.page != last.page + 1 or not last.boxes or not head.boxes:
        return False
    if last.boxes[-1][3] < page_heights[last.page] * _MIN_TABLE_BOTTOM_RATIO:
        return False
    if head.boxes[0][1] > page_heights[head.page] * _MAX_TABLE_TOP_RATIO or not _same_columns(first, second):
        return False
    return not _starts_the_same_form_again(first, second)


def _cell_text(cell: Element) -> str:
    return " ".join(" ".join((child.text or "").split()) for child in cell.children)


def _first_row_texts(table: Element) -> list[tuple[int, str]]:
    return [
        (cell.cell.col, _cell_text(cell)) for cell in table.children if cell.cell is not None and cell.cell.row == 0
    ]


def _starts_the_same_form_again(first: Element, second: Element) -> bool:
    """두 표의 첫 행이 모두 이름표와 값 두 칸이고 이름표는 같은데 값이 다르면, 이어진 표가 아니라 같은 양식을 새로 채운 표다.

    측정함: ODL 밖 940건에서 이 조건에 든 표는 요구사항 명세 양식(「요구사항 고유번호 | ECR-008」) 4곳과 과제 양식(「과제 | ② …」) 5곳이었다.
    첫 칸만 같은지로 보면 행 머리가 되풀이되는 표와 머리글 행이 조금 다르게 되풀이된 표(2곳)까지 끊겼다.
    """
    upper, lower = _first_row_texts(first), _first_row_texts(second)
    if len(upper) != 2 or len(lower) != 2:
        return False
    return bool(upper[0][1]) and upper[0] == lower[0] and upper[1] != lower[1]


def _repeats_header(first: Element, second: Element) -> bool:
    if second.table is None or second.table.rows < 2:
        return False
    # 아래 행까지 내려가는 병합 칸이 있으면 첫 행을 빼는 순간 격자에 빈자리가 생긴다.
    if any(cell.cell is not None and cell.cell.row == 0 and cell.cell.row_span > 1 for cell in second.children):
        return False
    texts = _first_row_texts(second)
    return texts == _first_row_texts(first) and any(text for _, text in texts)


def _joined_table(first: Element, second: Element, drop_first_row: bool) -> Element:
    assert first.table is not None and second.table is not None
    dropped = 1 if drop_first_row else 0
    rows = first.table.rows
    moved = tuple(
        replace(cell, cell=replace(cell.cell, row=cell.cell.row + rows - dropped))
        for cell in second.children
        if cell.cell is not None and cell.cell.row >= dropped
    )
    return replace(
        first,
        anchors=(*first.anchors, *second.anchors),
        children=(*first.children, *moved),
        table=TableInfo(rows + second.table.rows - dropped, first.table.cols, first.table.layout_table),
    )


def merge_split_tables(body: Iterable[Element], page_heights: dict[int, float]) -> list[Element]:
    """쪽 끝 표와 다음 쪽 첫 표를 하나로 잇는다.

    되풀이된 머리글 행의 글은 쪽이 이미 나가 지울 수 없어 표 뒤에 숨은 문단으로 둔다. 부수로 옮기면 본문이 부수로 간 비율이 0.14%에서 0.52%로 올랐다(측정함).
    """
    merged: list[Element] = []
    repeated_headers: list[Element] = []
    for element in body:
        if merged and _table_continues(merged[-1], element, page_heights):
            repeats = _repeats_header(merged[-1], element)
            if repeats:
                repeated_headers.extend(
                    replace(paragraph, hidden=True, parent_cell=None)
                    for cell in element.children
                    if cell.cell is not None and cell.cell.row == 0
                    for paragraph in cell.children
                )
            merged[-1] = _joined_table(merged[-1], element, repeats)
        else:
            # 숨긴 머리글은 사슬이 끝난 뒤에 붙인다. 먼저 붙이면 merged[-1]이 문단이 되어 세 쪽째부터 잇지 못한다.
            merged.extend(repeated_headers)
            repeated_headers = []
            merged.append(element)
    merged.extend(repeated_headers)
    return merged
