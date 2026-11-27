"""쪽 보기에 얹는 투명 글 층(REQ-VIEW-010·011)과, 복사 글과 비교할 문서 모델 쪽 글.

글자마다 쪽은 글자 번호 대응표(glyph_map)로 정한다. 대응표가 없는 글자는 요소 안에서 앞 글자의 쪽(없으면 첫 위치 근거 쪽)에 둔다.
"""

from __future__ import annotations

import json
import weakref
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from docengine.model import (
    DRAW_TYPE_NAMES,
    TEXT_BLOCK_KINDS,
    Box,
    Canonical,
    Clip,
    Document,
    Element,
    GlyphRun,
    Page,
    iter_all_elements,
    iter_draw_items,
)
from docengine.model.serialize import CanonicalDecodeError, _decode_dataclass
from docengine.view.svg import number

#: 글 층 글자 상자 위 끝: 기준선 위 0.8em. 검증 안 됨: 흔한 글꼴 비율로 정한 값(연결 조회의 글자 상자와 같음).
ASCENT = 0.8
_TEXT_BLOCK_VALUES = frozenset(kind.value for kind in TEXT_BLOCK_KINDS)
_GLYPH_RUN_TYPE = DRAW_TYPE_NAMES[GlyphRun]
_CLIP_TYPE = DRAW_TYPE_NAMES[Clip]


@dataclass(frozen=True)
class _Segment:
    element: str
    start: int
    end: int
    page: int
    #: 그려진 자리 (x, 위 끝, 글자 크기). 대응표가 없는 구간은 위치 근거 상자에서 정한다.
    place: tuple[float, float, float]
    #: 구간 글자를 감싼 상자. 대응표가 없는 구간은 위치 근거 상자다.
    box: Box


def _reading_order(canonical: Canonical) -> Iterator[Element]:
    """본문·각주의 문단·캡션. 머리말·꼬리말은 쪽마다 되풀이되어 문서 모델 쪽 글에 넣지 않는다."""
    document = canonical.document
    for element in iter_all_elements(Document(document.body, (), document.notes, (), 0.0)):
        if element.kind in TEXT_BLOCK_KINDS and element.text and element.anchors:
            yield element


def _anchor_place(element: Element, page: int) -> tuple[float, float, float]:
    boxes: list[Box] = [box for anchor in element.anchors if anchor.page == page for box in anchor.boxes]
    x0, y0, _, y1 = boxes[0] if boxes else element.anchors[0].boxes[0]
    return (x0, y0, max((y1 - y0) * 0.7, 1.0))


def _segments(element: Element, runs: dict[str, tuple[int, GlyphRun]]) -> Iterator[_Segment]:
    text = element.text or ""
    mapped: dict[int, tuple[str, int]] = {}
    for entry in element.glyph_map:
        for index in range(entry.start, entry.end):
            mapped[index] = (entry.run, entry.offset + index - entry.start)
    page = element.anchors[0].page
    current: list[int] = []
    key: tuple[int, str | None] | None = None
    for index in range(len(text)):
        where = mapped.get(index)
        if where is not None:
            page = runs[where[0]][0]
        this = (page, where[0] if where else None)
        continuous = key == this and (
            where is None or (current and mapped.get(current[-1], ("", -2))[1] + 1 == where[1])
        )
        if current and not continuous:
            yield _segment(element, current, key, mapped, runs)
            current = []
        current.append(index)
        key = this
    if current and key is not None:
        yield _segment(element, current, key, mapped, runs)


def _segment(
    element: Element,
    indexes: list[int],
    key: tuple[int, str | None] | None,
    mapped: dict[int, tuple[str, int]],
    runs: dict[str, tuple[int, GlyphRun]],
) -> _Segment:
    assert key is not None
    page, run_id = key
    if run_id is None:
        # 쪽 그림에 없는, 공백이 아닌 글도 글자 사이에 둔다. 요소 상자는 앞 글자를 덮는다(측정함: hwpctl_API_v2.4.hwp 23쪽 「 id」 7곳).
        between = _between_glyphs(mapped.get(indexes[0] - 1), mapped.get(indexes[-1] + 1), page, runs)
        if between is not None:
            place, box = between
        else:
            place = _anchor_place(element, page)
            boxes = [box for anchor in element.anchors if anchor.page == page for box in anchor.boxes]
            box = boxes[0] if boxes else element.anchors[0].boxes[0]
    else:
        run = runs[run_id][1]
        first = min(mapped[indexes[0]][1], len(run.x) - 1)
        last = min(mapped[indexes[-1]][1], len(run.x) - 1)
        place = (run.x[first], run.baseline_y - run.size * ASCENT, run.size)
        box = (run.x[first], place[1], _glyph_end(run, last), run.baseline_y + run.size * (1 - ASCENT))
    return _Segment(element.id, indexes[0], indexes[-1] + 1, page, place, box)


def _glyph_end(run: GlyphRun, offset: int) -> float:
    advance = (run.advances[offset] if run.advances else 0.0) or run.size * run.width_ratio / 100 * 0.5
    return round(run.x[offset] + advance, 3)


def _between_glyphs(
    before: tuple[str, int] | None,
    after: tuple[str, int] | None,
    page: int,
    runs: dict[str, tuple[int, GlyphRun]],
) -> tuple[tuple[float, float, float], Box] | None:
    """대응표 없는 구간(공백 등)을 앞 글자 끝부터 같은 줄 뒤 글자 앞까지 둔다. 줄 끝이면 폭이 0이다."""
    following: GlyphRun | None = None
    next_x = 0.0
    if after is not None and runs[after[0]][0] == page:
        following = runs[after[0]][1]
        next_x = following.x[min(after[1], len(following.x) - 1)]
    if before is not None and runs[before[0]][0] == page:
        run = runs[before[0]][1]
        x0 = x1 = _glyph_end(run, min(before[1], len(run.x) - 1))
        if following is not None and abs(following.baseline_y - run.baseline_y) < 0.01:
            x1 = max(x0, next_x)
    elif following is not None:
        run = following
        x0 = x1 = next_x
    else:
        return None
    top = run.baseline_y - run.size * ASCENT
    return (x0, top, run.size), (x0, top, x1, run.baseline_y + run.size * (1 - ASCENT))


def _selected_segments(
    elements: Iterable[Element], pages: Iterable[Page], page: int
) -> Iterator[tuple[Element, _Segment]]:
    runs = {item.id: (p.page, item) for p in pages for item in iter_draw_items(p.items) if isinstance(item, GlyphRun)}
    for element in elements:
        for segment in _segments(element, runs):
            if segment.page == page:
                yield element, segment


#: 마지막으로 나눈 정본(약한 참조)과 그 쪽 → (요소, 구간) 표. view는 link를 import하지 않아 link._LatestIndex와 같은 방식을 따로 둔다.
#: 한계: 두 정본을 번갈아 부르면 매번 다시 나눈다(쪽마다 다시 나누던 비용과 같음).
_latest_split: tuple[weakref.ref[Canonical], dict[int, list[tuple[Element, _Segment]]]] | None = None


def _forget_split(dead: weakref.ref[Canonical]) -> None:
    """정본이 죽으면 칸을 비워, 표에 든 요소·구간을 다음 정본을 그릴 때까지 들고 있지 않는다."""
    global _latest_split
    latest = _latest_split
    # 확인과 비우기 사이에 다른 스레드가 새 표를 넣으면 그 표가 지워질 수 있다. 다음 호출이 다시 나눌 뿐이다.
    if latest is not None and latest[0] is dead:
        _latest_split = None


def _segments_by_page(canonical: Canonical) -> dict[int, list[tuple[Element, _Segment]]]:
    global _latest_split
    latest = _latest_split
    if latest is not None and latest[0]() is canonical:
        return latest[1]
    pages = canonical.pages or ()
    runs = {item.id: (p.page, item) for p in pages for item in iter_draw_items(p.items) if isinstance(item, GlyphRun)}
    split: dict[int, list[tuple[Element, _Segment]]] = {}
    for element in _reading_order(canonical):
        for segment in _segments(element, runs):
            split.setdefault(segment.page, []).append((element, segment))
    # 튜플을 한 번에 바꾸므로 동시 호출이 표를 섞지 않는다.
    _latest_split = (weakref.ref(canonical, _forget_split), split)
    return split


def _page_segments(canonical: Canonical, page: int) -> Iterator[tuple[Element, _Segment]]:
    return iter(_segments_by_page(canonical).get(page, ()))


def page_spans(canonical: Canonical, page: int) -> list[dict[str, object]]:
    """이 쪽 글 층 구간마다 {eid, off, text, box}. 뷰 패키지의 쪽별 글 층·검색 색인이 쓴다."""
    return [
        {
            "eid": element.id,
            "off": segment.start,
            "text": (element.text or "")[segment.start : segment.end],
            "box": [round(value, 3) for value in segment.box],
        }
        for element, segment in _page_segments(canonical, page)
    ]


def model_page_text(canonical: Canonical, page: int) -> str:
    """문서 모델에서 이 쪽에 그려진 글. 요소 사이는 줄바꿈으로 나눈다."""
    parts: dict[str, list[str]] = {}
    for element, segment in _page_segments(canonical, page):
        parts.setdefault(element.id, []).append((element.text or "")[segment.start : segment.end])
    return "\n".join("".join(chunks) for chunks in parts.values())


def text_layer(canonical: Canonical, page: int) -> str:
    """투명 글 층 HTML 조각. 읽는 차례대로 놓아 쪽 전체를 고르면 읽는 차례대로 복사된다."""
    return _layer_html(_page_segments(canonical, page))


def _layer_html(segments: Iterable[tuple[Element, _Segment]]) -> str:
    spans = []
    for element, segment in segments:
        x, top, size = segment.place
        text = escape((element.text or "")[segment.start : segment.end])
        x0, y0, x1, y1 = segment.box
        # 상자 폭·높이를 쪽 모델 글자 상자에 맞춘다(REQ-VIEW-012). 브라우저 글꼴 폭은 조판 전진폭과 다르다.
        style = (
            f"left:{number(x)}pt;top:{number(top)}pt;font-size:{number(size)}pt;"
            f"width:{number(x1 - x0)}pt;height:{number(y1 - y0)}pt"
        )
        spans.append(f'<span data-eid={quoteattr(element.id)} data-off="{segment.start}" style="{style}">{text}</span>')
    return '<div class="tl">' + "".join(spans) + "</div>"


def _raw_run_ids(items: Iterable[Any]) -> Iterator[str]:
    for item in items:
        kind = item.get("type") if isinstance(item, dict) else None
        if kind == _GLYPH_RUN_TYPE:
            yield item["id"]
        elif kind == _CLIP_TYPE:
            yield from _raw_run_ids(item["items"])


def _raw_text_elements(elements: Any, where: str) -> Iterator[tuple[dict[str, Any], str]]:
    """_reading_order가 고르는 요소를 복원 전 JSON에서 같은 차례로 고른다."""
    if not isinstance(elements, list):
        raise CanonicalDecodeError(f"{where}: 배열이어야 한다")
    for index, raw in enumerate(elements):
        path = f"{where}[{index}]"
        if not isinstance(raw, dict):
            raise CanonicalDecodeError(f"{path}: 객체여야 한다")
        if raw.get("kind") in _TEXT_BLOCK_VALUES and raw.get("text") and raw.get("anchors"):
            yield raw, path
        yield from _raw_text_elements(raw.get("children", []), f"{path}.children")


def _touches_page(raw: dict[str, Any], page: int, runs_here: set[str]) -> bool:
    return any(anchor["page"] == page for anchor in raw["anchors"]) or any(
        entry["run"] in runs_here for entry in raw.get("glyph_map", ())
    )


def page_view_from_json(text: str, number: int) -> tuple[Page, str] | None:
    """number쪽과 그 글 층만 복원한다. 쪽이 없으면 None. 이 쪽에 닿지 않는 요소와 쪽은 검사하지 않는다."""
    root = json.loads(text)
    if not isinstance(root, dict):
        raise CanonicalDecodeError("$: 객체여야 한다")
    raw_pages = root.get("pages")
    if raw_pages is None:
        return None
    if not isinstance(raw_pages, list):
        raise CanonicalDecodeError("$.pages: 배열이어야 한다")
    index = next((i for i, p in enumerate(raw_pages) if isinstance(p, dict) and p.get("page") == number), None)
    if index is None:
        return None
    page: Page = _decode_dataclass(Page, raw_pages[index], f"$.pages[{index}]")
    document = root.get("document")
    if not isinstance(document, dict):
        raise CanonicalDecodeError("$.document: 객체여야 한다")
    runs_here = {item.id for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)}
    try:
        picked = [
            (raw, path)
            for tree in ("body", "notes")
            for raw, path in _raw_text_elements(document.get(tree), f"$.document.{tree}")
            if _touches_page(raw, number, runs_here)
        ]
        # 고른 요소의 다른 쪽 구간도 run을 찾으므로 그 run이 있는 쪽을 함께 복원한다. 쪽 차례는 전체 복원과 같게 둔다.
        needed = {entry["run"] for raw, _ in picked for entry in raw.get("glyph_map", ())}
        pages = [
            page if i == index else _decode_dataclass(Page, raw_page, f"$.pages[{i}]")
            for i, raw_page in enumerate(raw_pages)
            if i == index or not needed.isdisjoint(_raw_run_ids(raw_page["items"]))
        ]
    except (KeyError, TypeError) as error:
        raise CanonicalDecodeError(f"$: 이 쪽에 닿는 내용의 모양이 자료형과 맞지 않는다: {error!r}") from error
    elements = [_decode_dataclass(Element, {**raw, "children": []}, path) for raw, path in picked]
    return page, _layer_html(_selected_segments(elements, pages, number))
