"""조판 백엔드가 만든 PDF에서 쪽 모델을 만들고 문서 모델 요소와 잇는다(REQ-ENG-043, REQ-LINK-009)."""

import bisect
import collections
import contextlib
import contextvars
import dataclasses
import difflib
import os
import re
import unicodedata
from array import array
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from docengine.engines.base import EngineContext
from docengine.engines.limits import LimitGuard
from docengine.engines.render.backends import (
    DEFAULT_TIMEOUT_SECONDS,
    backends_for,
    office_renderer_disabled,
    render_first_working,
    require_supported_libreoffice,
)
from docengine.errors import ParseError, WarningCode
from docengine.fonts import classify, substitution_kind
from docengine.model import (
    DECORATION,
    Anchor,
    Canonical,
    Clip,
    DrawItem,
    Element,
    EngineInfo,
    EngineRole,
    FontSubstitution,
    FontUsage,
    FormatCode,
    GlyphMapEntry,
    GlyphRun,
    Image,
    Kind,
    Page,
    WarningRecord,
    iter_all_elements,
    iter_draw_items,
)

#: 쪽을 맞출 문서 단어 범위. 표 칸처럼 앞뒤가 바뀌는 차례를 받으려고 뒤로도 조금 본다. 검증: docs/night7/m3.md의 TH-43 측정.
_WORDS_BEHIND, _WORDS_AHEAD = 1000, 20_000
#: 단어 이만큼 이어서 맞으면 멀리 있어도 믿는다. 그보다 짧은 일치는 앞 일치에서 쪽 안 거리 + _NEAR_WORDS 단어 안일 때만 믿는다.
_RELIABLE_WORDS, _NEAR_WORDS = 8, 300
#: 쪽 변환이 시간을 다 쓰지 않게 남겨 둘 시간(초). 문서 모델을 호출자에게 넘기는 시간이다. 측정: docs/night7/m3.md의 UKGT_1.27.
_RESERVED_SECONDS = 40.0
#: 남은 시간 가운데 조판 백엔드에 줄 비율. 나머지는 PDF를 쪽 모델로 옮기는 데 쓴다.
_BACKEND_SHARE = 0.5
_NEAR_CHARS = 800
#: 가까운 범위에서 쪽 단어가 이 비율 이상 맞으면 넓은 범위를 보지 않는다.
_ENOUGH_MATCHED = 0.3
#: 이 글자 수 이상인 단어는 문서 어디에서 찾아도 같은 글로 본다. 추측함: 말뭉치별로 조정하지 않았다.
_RELIABLE_LENGTH = 8
#: Word·PowerPoint가 Symbol·Wingdings 글꼴 자리로 저장한 흔한 글머리표. 측정함: 표본 docx에서 U+F0B7이 335번 나왔다.
_SYMBOL_CHARACTERS = str.maketrans(
    {
        "\uf0b7": "•",
        "\uf0a7": "▪",
        "\uf0d8": "➢",
        "\uf0fc": "✓",
        "\uf076": "❖",
        "\uf0a8": "◦",
        "\uf06f": "□",
        "\uf02d": "-",
    }
)
_TOKEN = re.compile(r"\S+")
#: 쪽 단어. 점선 리더(점 넷 이상·말줄임표 둘 이상)는 따로 한 단어다(문서 글의 탭 자리이거나 문서 글의 점선과 맞음). 점 셋은 말줄임이라 붙인다.
_PAGE_TOKEN = re.compile(r"(?P<leader>\.{4,}|…{2,})|(?:(?!\.{4}|…{2})\S)+")
_PRODUCER_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)+")
#: 쪽에 그리지 않는 요소. 메모·노트는 슬라이드나 본문 쪽에 없고, 차트 표는 그림으로 그려져 글자 층이 일정하지 않다.
_NOT_DRAWN = frozenset({Kind.COMMENT, Kind.NOTES, Kind.CHART})
LayoutBackendHook = Callable[[str, str, bool], None]
_layout_backend_hook: contextvars.ContextVar[LayoutBackendHook | None] = contextvars.ContextVar(
    "_layout_backend_hook", default=None
)


@contextlib.contextmanager
def observe_layout_backend(callback: LayoutBackendHook) -> Iterator[None]:
    """조판 백엔드가 첫 쪽을 내보내기 직전에 (backend, version, has_grids)를 알린다."""
    token = _layout_backend_hook.set(callback)
    try:
        yield
    finally:
        _layout_backend_hook.reset(token)


def _flat(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def visible_symbols(run: GlyphRun) -> GlyphRun:
    """Symbol·Wingdings 사설 영역 글머리표를 보통 글자로 바꾼다. 쪽 SVG에 글꼴을 넣지 않아 사설 영역 글자는 네모로 보인다. 글자 수는 그대로다."""
    translated = run.text.translate(_SYMBOL_CHARACTERS)
    return run if translated == run.text else replace(run, text=translated)


def _flat_length(text: str) -> int:
    return len(_flat(text))


def _normal_segments(raw: str, flat: str) -> list[tuple[int, int, int]]:
    """raw를 정규화가 서로 넘나들지 않는 조각으로 나눠 (raw 안 시작, raw 글자 수, 정규화한 글자 수)를 돌려준다.

    정규화 글자 수의 합은 언제나 len(flat)이다. 글자마다 따로 정규화하면 NFD 한글 자모나 e+U+0301처럼 합쳐지는 글자에서
    합이 len(flat)보다 커져 _TextPool의 owners·offsets가 text와 어긋난다. 조각을 이은 결과가 flat과 다르면 단어 전체를 한 조각으로 본다.
    """
    if raw == flat:
        return [(0, len(raw), len(raw))]
    pieces: list[tuple[int, int, str]] = []
    start, current = 0, _flat(raw[0])
    for index in range(1, len(raw)):
        alone = _flat(raw[index])
        joined = _flat(raw[start : index + 1])
        if joined == current + alone:
            pieces.append((start, index - start, current))
            start, current = index, alone
        else:
            current = joined
    pieces.append((start, len(raw) - start, current))
    if "".join(piece for _, _, piece in pieces) != flat:
        return [(0, len(raw), len(flat))]
    return [(begin, length, len(piece)) for begin, length, piece in pieces]


@dataclass
class _TextPool:
    """요소 글을 공백 없이 이은 문자열, 글자마다의 (요소 번호, 요소 글 안 위치), 단어 목록."""

    consuming: bool
    elements: list[Element] = field(default_factory=list)
    pieces: list[str] = field(default_factory=list)
    owners: "array[int]" = field(default_factory=lambda: array("I"))
    offsets: "array[int]" = field(default_factory=lambda: array("I"))
    words: list[str] = field(default_factory=list)
    word_starts: "array[int]" = field(default_factory=lambda: array("I"))
    #: words에서 모든 글자를 이미 쓴 단어를 빈 문자열로 바꾼 목록. 쪽 단어(공백 없음)와 맞지 않는다.
    free_words: list[str] = field(default_factory=list)
    text: str = ""
    used: bytearray = field(default_factory=bytearray)
    word_cursor: int = 0

    def add(self, element: Element) -> None:
        index = len(self.elements)
        self.elements.append(element)
        for match in _TOKEN.finditer(element.text or ""):
            word = _flat(match.group())
            self.words.append(word)
            self.word_starts.append(len(self.owners))
            self.pieces.append(word)
            for start, length, flat_length in _normal_segments(match.group(), word):
                for step in range(flat_length):
                    self.owners.append(index)
                    self.offsets.append(match.start() + start + min(step, length - 1))

    def finish(self) -> None:
        self.text = "".join(self.pieces)
        self.pieces = []
        self.used = bytearray(len(self.text))
        self.free_words = list(self.words)

    def is_free(self, position: int, length: int) -> bool:
        return not self.consuming or not any(self.used[position : position + length])

    def find_in(self, token: str, start: int, end: int) -> int | None:
        position = self.text.find(token, max(start, 0), end)
        while position >= 0:
            if self.is_free(position, len(token)):
                return position
            position = self.text.find(token, position + 1, end)
        return None

    def take(self, position: int, length: int) -> None:
        if self.consuming:
            self.used[position : position + length] = b"\x01" * length
            # 한 글자만 쓴 단어(쪽 번호가 가져간 「1st」의 1 등)까지 빼면 그 단어를 낀 문단이 짧은 조각으로 갈라진다.
            word = max(bisect.bisect_right(self.word_starts, position) - 1, 0)
            while word < len(self.word_starts) and self.word_starts[word] < position + length:
                start = self.word_starts[word]
                if 0 not in self.used[start : start + len(self.words[word])]:
                    self.free_words[word] = ""
                word += 1


@dataclass(frozen=True)
class _Token:
    run: str
    start: int
    end: int
    word: str
    #: 점선 리더. 점만 있는 단어는 문서 곳곳에 있어 반복 글이나 문서 전체에서 찾으면 다른 요소(먼 기입란 등)에 붙는다.
    leader: bool = False


@dataclass
class _Links:
    glyph_maps: dict[str, list[GlyphMapEntry]] = field(default_factory=dict)
    boxes: dict[str, dict[int, list[tuple[float, float, float, float]]]] = field(default_factory=dict)


def _drawn_elements(elements: Iterable[Element]) -> Iterable[Element]:
    for element in elements:
        if element.hidden or element.kind in _NOT_DRAWN:
            continue
        yield element
        yield from _drawn_elements(element.children)


def _same_line(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> bool:
    """세로로 낮은 쪽 높이의 절반 넘게 겹치면 같은 글줄이다. 위첨자·아래첨자 조각도 본문 줄에 든다."""
    shared = min(first[3], second[3]) - max(first[1], second[1])
    return shared > 0.5 * min(first[3] - first[1], second[3] - second[1])


class _Linker:
    def __init__(self, canonical: Canonical) -> None:
        document = canonical.document
        self.body = _TextPool(consuming=True)
        self.repeating = _TextPool(consuming=False)
        self.pictures: list[str] = []
        self._next_picture = 0
        self.drawn: list[Element] = []
        #: 부모 id → (링크 id, 부모 글 안 시작, 끝). 링크 위치는 부모가 이은 글자에서 옮겨 온다.
        self._link_spans: dict[str, list[tuple[str, int, int]]] = {}
        #: 링크를 가진 부모가 그려진 글자 조각(쪽, 조각). 링크 글자 상자를 만들 때 쓴다.
        self._parent_runs: dict[str, tuple[int, GlyphRun]] = {}
        for element in _drawn_elements((*document.body, *document.notes)):
            # 링크 글은 부모 요소 글의 일부라 부모가 그 글자를 잇는다. 따로 넣으면 같은 단어가 두 번 들어가 한쪽이 남는다.
            if element.kind is Kind.LINK:
                continue
            self.drawn.append(element)
            if element.text and element.kind is not Kind.PICTURE:
                self.body.add(element)
                self._note_link_spans(element)
            elif element.kind is Kind.PICTURE:
                self.pictures.append(element.id)
        for element in _drawn_elements(document.furniture):
            self.drawn.append(element)
            if element.text:
                self.repeating.add(element)
        self.body.finish()
        self.repeating.finish()
        self.links = _Links()
        self.linked_pictures: set[str] = set()

    def _align_page(self, runs: list[GlyphRun]) -> dict[str, list[tuple[int, int, str, _TextPool, int]]]:
        """쪽의 단어를 문서 단어와 차례대로 맞추고, 남은 단어는 이웃 자리, 반복 글, 문서 전체 순서로 찾는다."""
        tokens = [
            _Token(run.id, match.start(), match.end(), _flat(match.group()), match.group("leader") is not None)
            for run in runs
            for match in _PAGE_TOKEN.finditer(run.text)
        ]
        found: list[tuple[_TextPool, int] | None] = [None] * len(tokens)
        body = self.body
        accepted: list[tuple[int, int, int]] = []
        # 먼저 가까운 범위만 본다. 넓게 보면 예제 코드처럼 되풀이되는 글이 멀리서 맞아 위치를 잃는다.
        for ahead in (len(tokens) * 3 + _NEAR_WORDS, _WORDS_AHEAD):
            accepted = self._matched_blocks([token.word for token in tokens], ahead)
            if sum(size for _, _, size in accepted) >= len(tokens) * _ENOUGH_MATCHED:
                break
        for token_index, word_index, size in accepted:
            for step in range(size):
                position = body.word_starts[word_index + step]
                length = len(body.words[word_index + step])
                if body.is_free(position, length):
                    body.take(position, length)
                    found[token_index + step] = (body, position)
        if accepted:
            body.word_cursor = accepted[-1][1] + accepted[-1][2]
        self._fill_leftovers(tokens, found)
        by_run: dict[str, list[tuple[int, int, str, _TextPool, int]]] = {}
        for token, place in zip(tokens, found, strict=True):
            if place is not None:
                pool, position = place
                owner = pool.elements[pool.owners[position]].id
                by_run.setdefault(token.run, []).append((token.start, token.end, owner, pool, position))
        return by_run

    def _matched_blocks(self, words: list[str], ahead: int) -> list[tuple[int, int, int]]:
        """(쪽 단어 번호, 문서 단어 번호, 길이)를 돌려준다. 짧은 일치가 멀리 있으면 같은 단어가 우연히 맞은 것이라 뺀다."""
        body = self.body
        base = max(body.word_cursor - _WORDS_BEHIND, 0)
        # 이미 쓴 단어를 빼고 맞춘다. 앞 절에 같은 글이 있으면 그 사본을 골라 이 쪽 단어를 잇지 못하고 먼 자리로 보낸다.
        matcher = difflib.SequenceMatcher(None, words, body.free_words[base : body.word_cursor + ahead], autojunk=False)
        accepted: list[tuple[int, int, int]] = []
        previous, previous_token = body.word_cursor, 0
        for block in matcher.get_matching_blocks():
            first = base + block.b
            if not block.size or (
                block.size < _RELIABLE_WORDS and abs(first - previous) > (block.a - previous_token) + _NEAR_WORDS
            ):
                continue
            accepted.append((block.a, first, block.size))
            previous, previous_token = first + block.size, block.a + block.size
        return accepted

    def _fill_leftovers(self, tokens: list[_Token], found: list[tuple["_TextPool", int] | None]) -> None:
        body = self.body
        previous_position = (
            body.word_starts[body.word_cursor] if body.word_cursor < len(body.word_starts) else len(body.text)
        )
        following: list[int | None] = [None] * len(tokens)
        next_position: int | None = None
        for index in range(len(tokens) - 1, -1, -1):
            place = found[index]
            if place is not None and place[0] is body:
                next_position = place[1]
            following[index] = next_position
        for index, token in enumerate(tokens):
            place = found[index]
            if place is not None:
                if place[0] is body:
                    previous_position = place[1]
                continue
            upper = following[index]
            near_end = (upper if upper is not None else previous_position) + _NEAR_CHARS
            position = body.find_in(token.word, previous_position - _NEAR_CHARS, near_end)
            if position is not None:
                body.take(position, len(token.word))
                found[index] = (body, position)
                continue
            if token.leader:
                continue
            position = self.repeating.find_in(token.word, 0, len(self.repeating.text))
            if position is not None:
                found[index] = (self.repeating, position)
                continue
            if len(token.word) >= _RELIABLE_LENGTH:
                position = body.find_in(token.word, 0, len(body.text))
                if position is not None:
                    body.take(position, len(token.word))
                    found[index] = (body, position)

    def link_run(
        self, run: GlyphRun, page: int, places: list[tuple[int, int, str, "_TextPool", int]]
    ) -> list[GlyphRun]:
        """맞춘 단어로 조각을 요소에 잇는다. 한 조각이 두 요소에 걸치면 조각을 나눈다. 못 찾은 조각은 장식(글머리표 등)이다."""
        if not places:
            return [replace(visible_symbols(run), element=DECORATION)]
        pieces: list[tuple[int, int, str]] = []
        for start, end, owner, pool, position in places:
            pieces.append((start, end, owner))
            # 합자처럼 정규화로 글자 수가 달라진 단어는 요소만 잇고 글자 대응은 두지 않는다.
            if len(pool.words) and end - start == _flat_length(run.text[start:end]):
                self._record(pool, position, end - start, owner, start, page, run)
        return self._split(run, pieces, page)

    def _record(
        self, pool: _TextPool, position: int, length: int, owner: str, run_start: int, page: int, run: GlyphRun
    ) -> None:
        entries = self.links.glyph_maps.setdefault(owner, [])
        begin = 0
        while begin < length:
            stop = begin + 1
            while (
                stop < length
                and pool.offsets[position + stop] == pool.offsets[position + stop - 1] + 1
                and pool.owners[position + stop] == pool.owners[position]
            ):
                stop += 1
            if pool.elements[pool.owners[position + begin]].id == owner:
                offset = pool.offsets[position + begin]
                entries.append(GlyphMapEntry(offset, offset + stop - begin, run.id, run_start + begin))
            begin = stop

    def _note_link_spans(self, parent: Element) -> None:
        text = parent.text or ""
        cursor = 0
        for child in parent.children:
            if child.kind is not Kind.LINK or not child.text:
                continue
            start = text.find(child.text, cursor)
            if start < 0:
                continue
            cursor = start + len(child.text)
            self._link_spans.setdefault(parent.id, []).append((child.id, start, cursor))

    def _remember_parent_run(self, owner: str, page: int, run: GlyphRun) -> None:
        if owner in self._link_spans:
            self._parent_runs[run.id] = (page, run)

    def _place_links(self, parent: Element) -> None:
        """부모 glyph_map에서 링크 글 구간을 잘라 링크의 glyph_map과 글줄별 상자를 만든다."""
        for link_id, link_start, link_end in self._link_spans.get(parent.id, ()):
            for entry in self.links.glyph_maps.get(parent.id, ()):
                start, end = max(entry.start, link_start), min(entry.end, link_end)
                if start >= end:
                    continue
                offset = entry.offset + start - entry.start
                link_entry = GlyphMapEntry(start - link_start, end - link_start, entry.run, offset)
                self.links.glyph_maps.setdefault(link_id, []).append(link_entry)
                if (placed := self._parent_runs.get(entry.run)) is not None:
                    page, run = placed
                    self._add_box(link_id, page, run, offset, min(offset + end - start, len(run.text)))

    def _split(self, run: GlyphRun, pieces: list[tuple[int, int, str]], page: int) -> list[GlyphRun]:
        owners = {owner for _, _, owner in pieces}
        if len(owners) == 1:
            owner = pieces[0][2]
            self._add_box(owner, page, run, 0, len(run.text))
            self._remember_parent_run(owner, page, run)
            return [replace(run, element=owner)]
        # 요소가 바뀌는 곳에서 조각을 나눈다.
        groups: list[tuple[int, int, str]] = []
        for start, end, owner in pieces:
            if groups and groups[-1][2] == owner:
                groups[-1] = (groups[-1][0], end, owner)
            else:
                groups.append((start, end, owner))
        result: list[GlyphRun] = []
        for number, (start, end, owner) in enumerate(groups):
            next_start = groups[number + 1][0] if number + 1 < len(groups) else len(run.text)
            stop = next_start if number + 1 < len(groups) else len(run.text)
            first = 0 if number == 0 else start
            new_id = run.id if number == 0 else f"{run.id}.{number}"
            part = replace(
                run, id=new_id, element=owner, text=run.text[first:stop], x=run.x[first:stop],
                advances=run.advances[first:stop] if run.advances else (),
            )  # fmt: skip
            result.append(part)
            self._add_box(owner, page, run, first, stop)
            self._rekey(owner, run.id, new_id, first, stop)
            self._remember_parent_run(owner, page, part)
        return result

    def _rekey(self, owner: str, old_run: str, new_run: str, first: int, stop: int) -> None:
        entries = self.links.glyph_maps.get(owner, [])
        for index, entry in enumerate(entries):
            if entry.run == old_run and first <= entry.offset < stop:
                entries[index] = GlyphMapEntry(entry.start, entry.end, new_run, entry.offset - first)

    def _add_box(self, owner: str, page: int, run: GlyphRun, first: int, stop: int) -> None:
        xs = run.x[first:stop]
        if not xs:
            return
        last_advance = run.advances[stop - 1] if run.advances and stop - 1 < len(run.advances) else run.size * 0.5
        box = (min(xs), run.baseline_y - run.size * 0.8, max(xs) + last_advance, run.baseline_y + run.size * 0.2)
        boxes = self.links.boxes.setdefault(owner, {}).setdefault(page, [])
        # 위치 근거 상자는 글줄마다 하나다. 글꼴이 바뀌어 나뉜 조각이 직전 상자와 같은 줄이면 합친다.
        if boxes and _same_line(boxes[-1], box):
            last = boxes[-1]
            boxes[-1] = (min(last[0], box[0]), min(last[1], box[1]), max(last[2], box[2]), max(last[3], box[3]))
        else:
            boxes.append(box)

    def link_image(self, image: Image, page: int) -> Image:
        """그림은 그리는 차례대로 문서 모델 그림에 잇는다. 마스터 그림이 섞이면 어긋날 수 있다(추측함, 원본과 바이트가 달라 대조할 수 없다)."""
        if self._next_picture >= len(self.pictures):
            return replace(image, element=DECORATION)
        owner = self.pictures[self._next_picture]
        self._next_picture += 1
        self.linked_pictures.add(owner)
        x0, y0, x1, y1 = image.box
        self.links.boxes.setdefault(owner, {}).setdefault(page, []).append((x0, y0, x1, y1))
        return replace(image, element=owner)

    def _link_items(
        self, source: tuple[DrawItem, ...], page: int, places: dict[str, list[tuple[int, int, str, _TextPool, int]]]
    ) -> tuple[DrawItem, ...]:
        items: list[DrawItem] = []
        for item in source:
            if isinstance(item, GlyphRun):
                items.extend(self.link_run(item, page, places.get(item.id, [])))
            elif isinstance(item, Image):
                items.append(self.link_image(item, page))
            elif isinstance(item, Clip):
                items.append(replace(item, element=DECORATION, items=self._link_items(item.items, page, places)))
            else:
                items.append(replace(item, element=DECORATION))
        return tuple(items)

    def link_page(self, page: Page) -> Page:
        runs = [item for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)]
        return replace(page, items=self._link_items(page.items, page.page, self._align_page(runs)))

    def unresolved(self) -> list[Element]:
        missing: list[Element] = []
        for element in self.drawn:
            if element.kind is Kind.PICTURE:
                if element.id not in self.linked_pictures:
                    missing.append(element)
            elif (
                element.text
                and element.text.strip()
                and element.id not in self.links.glyph_maps
                and element.id not in self.links.boxes
            ):
                missing.append(element)
        return missing

    def apply(self, elements: tuple[Element, ...]) -> tuple[Element, ...]:
        updated: list[Element] = []
        for element in elements:
            changes: dict[str, object] = {}
            # 자식 링크의 위치를 먼저 만들어야 아래 apply(children)가 그 위치를 넣는다.
            self._place_links(element)
            if element.children:
                changes["children"] = self.apply(element.children)
            if element.id in self.links.glyph_maps:
                changes["glyph_map"] = tuple(sorted(self.links.glyph_maps[element.id], key=lambda entry: entry.start))
            if element.id in self.links.boxes:
                changes["anchors"] = tuple(
                    Anchor(page, tuple(boxes)) for page, boxes in sorted(self.links.boxes[element.id].items())
                )
            updated.append(replace(element, **changes) if changes else element)  # type: ignore[arg-type]
        return tuple(updated)


def _font_records(
    canonical: Canonical, used: collections.Counter[str]
) -> tuple[list[WarningRecord], tuple[FontUsage, ...]]:
    """표에 없는 글꼴은 FONT_UNMAPPED, 조판에 일반 대체를 쓴 글꼴은 FONT_SUBSTITUTED로 남기고 사용 기록을 만든다(REQ-FONT-001·004). 글꼴마다 한 번이다.

    일반 대체의 실제 글꼴은 글자별로 대응하지 않아 조판 PDF에서 가장 많이 쓴 글꼴로 적는다. 추측함.
    """
    names: dict[str, None] = {}
    for element in iter_all_elements(canonical.document):
        for run in element.runs:
            if run.font_name:
                names.setdefault(run.font_name)
    records: list[WarningRecord] = []
    usage: list[FontUsage] = []
    fonts_used = frozenset(used)
    for name in names:
        entry = classify(name)
        if not entry.in_table:
            records.append(
                WarningRecord(
                    WarningCode.FONT_UNMAPPED,
                    f"글꼴 {name}이 대체표에 없어 이름 규칙으로 {entry.font_class}로 분류했다",
                )
            )
        if not used:
            continue
        kind = substitution_kind(name, fonts_used)
        if kind is FontSubstitution.GENERAL:
            records.append(WarningRecord(WarningCode.FONT_SUBSTITUTED, f"글꼴 {name} 대신 일반 대체 글꼴로 조판했다"))
            actual = used.most_common(1)[0][0]
        elif kind is FontSubstitution.METRIC_COMPATIBLE:
            actual = entry.metric_compatible or name
        else:
            actual = name
        usage.append(FontUsage(name, actual, kind))
    return records, tuple(usage)


def with_rendered_pages(
    canonical: Canonical,
    data: bytes,
    fmt: FormatCode,
    ctx: EngineContext,
    extension: str | None = None,
    *,
    print_view: bool = False,
    font_aliases: Mapping[str, str] | None = None,
) -> Canonical:
    """쪽을 ctx.emit_page로 내보내고 요소를 이은 정본을 돌려준다. 백엔드가 모두 실패해도 문서 모델은 그대로 내고 RENDER_DEGRADED를 남긴다(REQ-ENG-047)."""
    warnings = list(canonical.warnings)
    budget = max(ctx.guard.remaining_seconds() - _RESERVED_SECONDS, 1.0)
    configured = float(os.environ.get("DOCENGINE_RENDER_TIMEOUT") or DEFAULT_TIMEOUT_SECONDS)
    output, failures = render_first_working(
        backends_for(fmt),
        data,
        extension or f".{fmt.value}",
        min(configured, budget * _BACKEND_SHARE),
        font_aliases,
        guard=ctx.guard,
    )
    if output is None:
        if office_renderer_disabled():
            message = "DOCENGINE_OFFICE_RENDERER=none으로 조판기가 꺼져 있어 쪽 모델 없이 흐름 보기만 낸다"
        else:
            reason = "; ".join(failures)[:500]
            message = f"조판 백엔드가 모두 실패해 쪽 모델 없이 흐름 보기만 낸다: {reason}"
        warnings.append(WarningRecord(WarningCode.RENDER_DEGRADED, message))
        warnings.extend(_font_records(canonical, collections.Counter())[0])
        return replace(canonical, warnings=tuple(warnings))
    if failures:
        warnings.append(
            WarningRecord(WarningCode.RENDER_FALLBACK, f"{output.backend}로 대체했다: {'; '.join(failures)[:500]}")
        )
    try:
        # pdf 묶음(pypdfium2)이 없는 설치에서도 문서 모델은 나와야 하므로 여기서 불러온다.
        from docengine.engines.pdf.engine import convert
    except ModuleNotFoundError as error:
        warnings.append(WarningRecord(WarningCode.RENDER_DEGRADED, f"PDF 묶음이 없어 쪽 모델을 만들지 못했다: {error}"))
        return replace(canonical, warnings=tuple(warnings))
    version = output.version if output.version != "unknown" else (_producer_version(output.pdf) or "unknown")
    if output.backend == "libreoffice":
        require_supported_libreoffice(version)
    if (hook := _layout_backend_hook.get()) is not None:
        hook(output.backend, version, bool(canonical.grids))
    linker = _Linker(canonical)

    used_fonts: collections.Counter[str] = collections.Counter()

    def emit(page: Page) -> None:
        used_fonts.update(item.font_name for item in iter_draw_items(page.items) if isinstance(item, GlyphRun))
        ctx.emit_page(linker.link_page(page))

    # 쪽 변환이 상한을 넘겨도 문서 모델은 내야 하므로(REQ-ENG-047) 전체 상한보다 먼저 끝나는 감시기를 따로 쓴다.
    limits = ctx.guard.limits
    page_guard = LimitGuard(
        dataclasses.replace(limits, max_seconds=max(ctx.guard.remaining_seconds() - _RESERVED_SECONDS, 1.0))
    )
    try:
        # 그림 속 글은 OCR하지 않으므로(_no_ocr) 쪽마다 그림과 글자의 겹침을 세지 않는다. 세어도 버리는 TEXT_LOSS 경고만 남는다.
        conversion = convert(
            output.pdf, None, page_guard, emit, load_ocr=_no_ocr, emit_image=ctx.emit_image, ocr_images=False
        )
    except ParseError as error:
        warnings.append(
            WarningRecord(
                WarningCode.RENDER_DEGRADED,
                f"{output.backend}가 만든 PDF를 쪽 모델로 끝까지 옮기지 못해 일부 쪽만 낸다: {error.message}",
            )
        )
        document = canonical.document
        engine_log = canonical.engine_log
        if ctx.guard.pages > 0:
            engine_log = replace(
                engine_log,
                engines=(*engine_log.engines, EngineInfo(EngineRole.LAYOUT_BACKEND, output.backend, version)),
            )
        return replace(
            canonical,
            document=replace(
                document,
                body=linker.apply(document.body),
                furniture=linker.apply(document.furniture),
                notes=linker.apply(document.notes),
            ),
            warnings=tuple(warnings),
            engine_log=engine_log,
        )
    warnings.extend(warning for warning in conversion.canonical.warnings if warning.code is WarningCode.RENDER_DEGRADED)
    font_warnings, font_usage = _font_records(canonical, used_fonts)
    warnings.extend(font_warnings)
    warnings.extend(
        WarningRecord(WarningCode.LINK_UNRESOLVED, "쪽 모델의 글과 잇지 못했다", element.id)
        # 인쇄 보기에는 인쇄 영역 밖의 칸이 없는 것이 정상이다.
        for element in (() if print_view else linker.unresolved())
    )
    document = canonical.document
    return replace(
        canonical,
        document=replace(
            document,
            body=linker.apply(document.body),
            furniture=linker.apply(document.furniture),
            notes=linker.apply(document.notes),
        ),
        metadata=replace(canonical.metadata, page_count=len(conversion.canonical.pages or ())),
        warnings=tuple(warnings),
        fonts=font_usage,
        breakage=conversion.canonical.breakage,
        engine_log=replace(
            canonical.engine_log,
            engines=(*canonical.engine_log.engines, EngineInfo(EngineRole.LAYOUT_BACKEND, output.backend, version)),
        ),
    )


def _no_ocr() -> Any:
    """글자층이 빈 쪽을 OCR하지 않는다. 글은 문서 모델이 이미 가지고 있다. OcrSource는 None을 OCR 없음으로 읽는다."""
    return None


def _producer_version(pdf: bytes) -> str | None:
    """PDF 정보 사전의 Producer에서 백엔드 판을 읽는다."""
    import pypdfium2  # type: ignore[import-untyped]

    document = pypdfium2.PdfDocument(pdf)
    try:
        match = _PRODUCER_VERSION.search(str(document.get_metadata_dict().get("Producer", "")))
    finally:
        document.close()
    return match.group(0) if match else None
