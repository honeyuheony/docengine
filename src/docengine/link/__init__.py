"""연결 조회: 정본에서 요소·글자 범위와 쪽 위치를 오간다(REQ-LINK-001~007).

글자 범위의 위치는 요소의 글자 번호 대응표(glyph_map)로만 찾는다. 화면 글을 비교해 위치를 어림하지 않는다.
"""

from __future__ import annotations

import unicodedata
import weakref
from collections.abc import Callable, Iterator

from docengine.model import (
    TEXT_BLOCK_KINDS,
    Box,
    Canonical,
    Element,
    GlyphRun,
    iter_all_elements,
    iter_draw_items,
)

#: (쪽 번호, 상자 pt).
PageBox = tuple[int, Box]
#: (요소 id, 글자 범위 [시작, 끝)).
Span = tuple[str, int, int]
#: 글자 상자: 기준선 위 0.8em, 아래 0.2em. 검증 안 됨: 흔한 글꼴 비율로 정한 값(엔진 글줄 상자 어림과 같음).
ASCENT, DESCENT = 0.8, 0.2


class _LatestIndex[T]:
    """정본 객체 하나의 색인을 재사용한다. 정본·요소가 frozen이라 같은 객체면 색인도 같다."""

    # 값 비교·해시는 문서 전체를 돌아 느려 객체 동일성으로 찾는다. 약한 참조라 정본 수명을 늘리지 않고, 정본이 죽으면 색인도 버린다.
    # 한계: 정본을 번갈아 조회하면 매번 다시 만든다. 그런 호출이 생기면 키를 여럿 두는 표로 바꾼다.

    def __init__(self, build: Callable[[Canonical], T]) -> None:
        self._build = build
        self._latest: tuple[weakref.ref[Canonical], T] | None = None

    def __call__(self, canonical: Canonical) -> T:
        latest = self._latest
        if latest is not None and latest[0]() is canonical:
            return latest[1]
        index = self._build(canonical)
        # 튜플을 한 번에 바꾸므로 동시 호출이 색인을 섞지 않는다.
        self._latest = (weakref.ref(canonical, self._forget), index)
        return index

    def _forget(self, dead: weakref.ref[Canonical]) -> None:
        latest = self._latest
        # 확인과 비우기 사이에 다른 스레드가 새 색인을 넣으면 그 색인이 지워질 수 있다. 다음 호출이 다시 만들 뿐이다.
        if latest is not None and latest[0] is dead:
            self._latest = None


def _build_elements(canonical: Canonical) -> dict[str, Element]:
    return {element.id: element for element in iter_all_elements(canonical.document)}


_elements = _LatestIndex(_build_elements)


def _build_runs(canonical: Canonical) -> dict[str, tuple[int, GlyphRun]]:
    return {
        item.id: (page.page, item)
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    }


_runs = _LatestIndex(_build_runs)


def _char_box(run: GlyphRun, index: int) -> Box:
    x = run.x[index]
    advance = run.advances[index] if run.advances else 0.0
    if not advance and index + 1 < len(run.x) and run.x[index + 1] > x:
        advance = run.x[index + 1] - x
    width = advance or run.size * run.width_ratio / 100 * 0.5
    return (x, run.baseline_y - run.size * ASCENT, x + width, run.baseline_y + run.size * DESCENT)


def _union(boxes: list[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _letter_boxes(element: Element, runs: dict[str, tuple[int, GlyphRun]]) -> Iterator[tuple[int, int, str, Box]]:
    """요소 글자마다 (글자 번호, 쪽, 글자 조각 id, 글자 상자)."""
    for entry in element.glyph_map:
        page, run = runs[entry.run]
        for index in range(entry.start, entry.end):
            yield index, page, entry.run, _char_box(run, min(entry.offset + index - entry.start, len(run.x) - 1))


def locate(canonical: Canonical, element_id: str, start: int | None = None, end: int | None = None) -> list[PageBox]:
    """범위가 없거나 대응표가 없는 요소는 위치 근거(REQ-MOD-023)를, 범위가 있으면 글자 조각마다 그 글자들을 감싼 상자를 준다."""
    element = _elements(canonical)[element_id]
    anchors = [(anchor.page, box) for anchor in element.anchors for box in anchor.boxes]
    if start is None or not element.glyph_map:
        return anchors
    stop = len(element.text or "") if end is None else end
    grouped: dict[tuple[int, str], list[Box]] = {}
    for index, page, run_id, box in _letter_boxes(element, _runs(canonical)):
        if start <= index < stop:
            grouped.setdefault((page, run_id), []).append(box)
    return [(page, _union(boxes)) for (page, _), boxes in grouped.items()]


def hit_test(canonical: Canonical, page: int, where: tuple[float, float] | Box) -> list[Span]:
    """점이나 사각 영역에 그려진 (요소 id, 글자 범위). 대응표가 있는 요소 글자만 본다."""
    area = (where[0], where[1], where[0], where[1]) if len(where) == 2 else where
    runs = _runs(canonical)
    spans: list[Span] = []
    for element in _elements(canonical).values():
        hits = sorted(
            index
            for index, letter_page, _, box in _letter_boxes(element, runs)
            if letter_page == page
            and box[0] <= area[2]
            and area[0] <= box[2]
            and box[1] <= area[3]
            and area[1] <= box[3]
        )
        for index in hits:
            if spans and spans[-1][0] == element.id and spans[-1][2] == index:
                spans[-1] = (element.id, spans[-1][1], index + 1)
            else:
                spans.append((element.id, index, index + 1))
    return spans


def _normalized(text: str) -> list[tuple[str, int]]:
    """공백을 빼고 전각·반각을 맞춘 (글자, 원래 글자 번호) 목록."""
    letters: list[tuple[str, int]] = []
    for index, char in enumerate(text):
        for folded in unicodedata.normalize("NFKC", char):
            if not folded.isspace():
                letters.append((folded, index))
    return letters


def find_text(canonical: Canonical, phrase: str) -> list[Span]:
    """문서 모델의 읽는 차례(본문·각주)에서 구절을 찾는다. 공백·줄바꿈·전각 반각 차이를 무시하고 요소 경계를 넘는다."""
    wanted = "".join(char for char, _ in _normalized(phrase))
    if not wanted:
        return []
    letters: list[tuple[str, str, int]] = []
    document = canonical.document
    for element in iter_all_elements(type(document)(document.body, (), document.notes, (), 0.0)):
        if element.kind in TEXT_BLOCK_KINDS and element.text:
            letters.extend((char, element.id, index) for char, index in _normalized(element.text))
    joined = "".join(char for char, _, _ in letters)
    spans: list[Span] = []
    position = joined.find(wanted)
    while position >= 0:
        for char_index in range(position, position + len(wanted)):
            _, element_id, index = letters[char_index]
            # 한 구절 안에서 글자 번호가 뛰는 곳은 공백을 건너뛴 곳이므로 범위를 나누지 않는다.
            inside_match = char_index > position
            if spans and spans[-1][0] == element_id and (inside_match or spans[-1][2] >= index):
                spans[-1] = (element_id, spans[-1][1], index + 1)
            else:
                spans.append((element_id, index, index + 1))
        position = joined.find(wanted, position + 1)
    return spans


def locate_cell(canonical: Canonical, table_id: str, row: int, col: int) -> list[PageBox]:
    """병합으로 가려진 자리는 그 자리를 덮는 칸의 상자를 준다."""
    table = _elements(canonical)[table_id]
    for cell in table.children:
        info = cell.cell
        if (
            info is not None
            and info.row <= row < info.row + info.row_span
            and info.col <= col < info.col + info.col_span
        ):
            return [(anchor.page, box) for anchor in cell.anchors for box in anchor.boxes]
    return []
