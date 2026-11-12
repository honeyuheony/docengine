"""정답 없이 쪽마다 깨짐 신호를 계산하고(REQ-VIEW-030) TH-16 문턱으로 깨짐을 판정한다(REQ-VIEW-031).

정본만 읽으므로 형식 엔진과 상관없이 쓴다. 그림 누락 수만 엔진이 알려 준다.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from docengine.model import (
    DECORATION,
    TEXT_BLOCK_KINDS,
    Box,
    Canonical,
    Document,
    DrawItem,
    Element,
    GlyphRun,
    Kind,
    Page,
    PageSignals,
    iter_all_elements,
    iter_draw_items,
)

#: TH-16 깨짐 판정 문턱(요구사항 정의서 17절, 정책값).
TEXT_LOSS_MAX = 0.02
OVERLAP_MAX = 0.005
#: 쪽 경계를 이만큼 넘은 대상을 넘침으로 센다(REQ-VIEW-030).
OVERFLOW_PT = 1.0
#: 겹침 계산의 격자 칸 크기(pt). 글자 상자 쌍 비교를 같은 칸 안으로 줄인다.
_GRID_PT = 20.0
_TEXT_KINDS = TEXT_BLOCK_KINDS
#: 같은 글자를 이 거리 안에 다시 찍으면 글자 효과로 본다(점수판 merge_effect_strikes의 1pt).
_STRIKE_PT = 1.0


@dataclass(frozen=True)
class _GlyphBox:
    box: Box
    #: 그린 요소 id(요소 밖이면 decoration).
    element: str
    #: 같은 글줄이면 같은 값. 글줄끼리 겹친 글자만 겹침으로 센다.
    line: object


def is_broken(signals: PageSignals) -> bool:
    return (
        signals.text_loss_ratio > TEXT_LOSS_MAX
        or signals.overlap_ratio > OVERLAP_MAX
        or signals.overflow_count >= 1
        or signals.missing_image_count >= 1
        or signals.failed
        or signals.timed_out
    )


def document_broken(breakage: Sequence[PageSignals]) -> bool:
    return any(is_broken(signals) for signals in breakage)


def page_signals(canonical: Canonical, missing_images: Mapping[int, int]) -> tuple[PageSignals, ...]:
    """missing_images는 쪽 번호 → 엔진이 그리지 못하고 뺀 그림 수다."""
    pages = canonical.pages or ()
    line_boxes = _line_boxes(canonical)
    kinds = {element.id: element.kind for element in iter_all_elements(canonical.document)}
    drawn: dict[str, int] = {}
    boxes_by_page: dict[int, list[_GlyphBox]] = {}
    overflow: dict[int, int] = {}
    for page in pages:
        glyphs = list(_glyph_boxes(page.page, page.items, line_boxes))
        boxes_by_page[page.page] = glyphs
        for item in iter_draw_items(page.items):
            if isinstance(item, GlyphRun) and item.element != DECORATION:
                drawn[item.element] = drawn.get(item.element, 0) + _letters(item.source_text or item.text)
        # 점수판 무결 판정처럼 글자 상자만 센다. 그림이 쪽 밖에 걸치는 것은 흔하고, 수식 글자는 크기로 어림한 상자가 크다.
        outside = [g for g in glyphs if kinds.get(g.element) is not Kind.FORMULA and _beyond(g.box, page)]
        overflow[page.page] = len(outside)
    expected, missing = _text_loss(canonical, drawn)
    return tuple(
        PageSignals(
            page=page.page,
            text_loss_ratio=round(missing.get(page.page, 0) / expected[page.page], 6)
            if expected.get(page.page)
            else 0.0,
            overlap_ratio=round(_overlap_ratio(boxes_by_page[page.page]), 6),
            overflow_count=overflow[page.page],
            missing_image_count=missing_images.get(page.page, 0),
            failed=False,
            timed_out=False,
        )
        for page in pages
    )


def _letters(text: str) -> int:
    return sum(1 for char in text if not char.isspace())


def _line_boxes(canonical: Canonical) -> dict[tuple[str, int], list[Box]]:
    """(문단·캡션 id, 쪽) → 글줄 상자 목록. 문단 위치 근거는 글줄마다 상자 하나다."""
    lines: dict[tuple[str, int], list[Box]] = {}
    for element in iter_all_elements(canonical.document):
        if element.kind in _TEXT_KINDS:
            for anchor in element.anchors:
                lines.setdefault((element.id, anchor.page), []).extend(anchor.boxes)
    return lines


def _glyph_boxes(
    page: int, items: Sequence[DrawItem], lines: Mapping[tuple[str, int], list[Box]]
) -> Iterator[_GlyphBox]:
    # 외곽선·그림자 효과로 같은 글자를 1pt 안에 다시 찍은 것은 먼저 찍은 하나만 센다(점수판 merge_effect_strikes와 같음).
    struck: dict[str, list[tuple[float, float]]] = {}
    for item in iter_draw_items(items):
        # 쪽 보기에 그리지 않는 OCR 글자는 겹쳐도 화면이 깨지지 않는다.
        if not isinstance(item, GlyphRun) or item.rotation or item.invisible:
            continue
        advances = item.advances or (0.0,) * len(item.text)
        owned = lines.get((item.element, page), [])
        for char, x, advance in zip(item.text, item.x, advances, strict=True):
            if char.isspace():
                continue
            nearby = struck.setdefault(char, [])
            if any(abs(x - kx) <= _STRIKE_PT and abs(item.baseline_y - ky) <= _STRIKE_PT for kx, ky in nearby):
                continue
            nearby.append((x, item.baseline_y))
            width = advance or item.size * item.width_ratio / 100 * 0.5
            box = (
                x + width * 0.1,
                item.baseline_y - item.size * 0.7,
                x + width * 0.9,
                item.baseline_y - item.size * 0.05,
            )
            # 문단 글자는 원점을 담은 글줄 상자로, 그 밖의 요소(수식 등) 글자는 요소 하나를, 요소 밖 글자는 같은 기준선을 한 글줄로 본다.
            number = next(
                (
                    i
                    for i, (x0, y0, x1, y1) in enumerate(owned)
                    if x0 - 1 <= x <= x1 + 1 and y0 <= item.baseline_y <= y1
                ),
                None,
            )
            if number is not None:
                line: object = (item.element, number)
            elif item.element != DECORATION:
                line = item.element
            else:
                line = (DECORATION, item.baseline_y)
            yield _GlyphBox(box, item.element, line)


def _beyond(box: Box, page: Page) -> bool:
    x0, y0, x1, y1 = box
    return x0 < -OVERFLOW_PT or y0 < -OVERFLOW_PT or x1 > page.width + OVERFLOW_PT or y1 > page.height + OVERFLOW_PT


def _area(box: Box) -> float:
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _overlap_ratio(glyphs: Sequence[_GlyphBox]) -> float:
    """서로 다른 글줄에 속한 글자 상자 쌍의 교차 면적 합 ÷ 글자 상자 면적 합."""
    total = sum(_area(g.box) for g in glyphs)
    if total <= 0:
        return 0.0
    grid: dict[tuple[int, int], list[int]] = {}
    for index, glyph in enumerate(glyphs):
        x0, y0, x1, y1 = glyph.box
        for gx in range(int(x0 // _GRID_PT), int(x1 // _GRID_PT) + 1):
            for gy in range(int(y0 // _GRID_PT), int(y1 // _GRID_PT) + 1):
                grid.setdefault((gx, gy), []).append(index)
    seen: set[tuple[int, int]] = set()
    crossed = 0.0
    for members in grid.values():
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                pair = (a, b)
                if pair in seen or glyphs[a].line == glyphs[b].line:
                    continue
                seen.add(pair)
                first, second = glyphs[a].box, glyphs[b].box
                crossed += _area(
                    (
                        max(first[0], second[0]),
                        max(first[1], second[1]),
                        min(first[2], second[2]),
                        min(first[3], second[3]),
                    )
                )
    return min(1.0, crossed / total)


def _text_loss(canonical: Canonical, drawn: Mapping[str, int]) -> tuple[dict[int, int], dict[int, int]]:
    """쪽 → (문단 글자 수, 그리지 못한 글자 수). 문단은 첫 위치 근거 쪽에 센다.

    위치 근거가 없는 문단(엔진이 배치하지 않은 누름틀 안내문·숨은 칸 등)은 해당 쪽이 없어 세지 않는다. 문서 전체 손실은 Document.text_loss_ratio다.
    """
    expected: dict[int, int] = {}
    missing: dict[int, int] = {}
    for element in _reading_order(canonical):
        if element.kind not in _TEXT_KINDS or not element.text or not element.anchors:
            continue
        page = element.anchors[0].page
        letters = _letters(element.text)
        expected[page] = expected.get(page, 0) + letters
        missing[page] = missing.get(page, 0) + max(0, letters - drawn.get(element.id, 0))
    return expected, missing


def _reading_order(canonical: Canonical) -> Iterator[Element]:
    """본문·각주 요소. 머리말·꼬리말은 쪽마다 되풀이되므로 글 손실에 세지 않는다."""
    document = canonical.document
    yield from iter_all_elements(Document(document.body, (), document.notes, (), 0.0))
