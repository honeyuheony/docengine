"""docparse 호환 계층의 hwp 제목 판정. docparse 0.4.0처럼 약한 제목과 기호·번호 머리 줄도 제목으로 내고 등급을 다시 매긴다.
docengine 자체 출력(정본·md·청크)은 바꾸지 않는다. 규칙의 근거와 측정: docs/mission/compat-headings.md."""

import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from docengine.engines.hwp.headings import (  # 엔진의 제목 제외 정규식을 같이 쓴다(문장 끝·물음표 끝·「항목: 값」).
    _LABEL_VALUE,
    _QA_START,
    _QUESTION_END,
    _SENTENCE_END,
    LARGER_BY,
    MAX_LEVEL,
    ParagraphLook,
    look_headings,
)
from docengine.engines.hwp.markers import typed_number
from docengine.model import Canonical, FormatCode, HeadingSource, Kind, TextRun
from docengine.model import Element as CanonicalElement

#: 엔진이 겉모양으로 고른 제목의 출처. 이 제목은 다시 판정하고, 개요 수준 제목이 있는 문서는 그대로 둔다.
_LOOK_SOURCES = frozenset({HeadingSource.PARAGRAPH_STYLE, HeadingSource.FONT_EMPHASIS, HeadingSource.NUMBER_MARKER})
_FLOW_KINDS = frozenset({Kind.PARAGRAPH, Kind.LIST_ITEM, Kind.HEADING})
#: 제목으로 올리는 기호 머리. 엔진의 기호 체계에 ※를 더했다(2차 대조의 docparse 제목 예 「※ 연금 재정 전망」).
SYMBOL_HEADS = frozenset("□■◆◇▶▣▢￭※")
_NOTE_HEAD = "※"
#: 기호·번호 머리 줄의 글자 수 상한. 추정값: 공백 포함 80글자를 넘는 줄은 문단 하나가 통째로 본문인 줄로 본다.
MAX_MARKED_CHARS = 80
_LETTER = re.compile(r"[가-힣A-Za-z]")
#: 시험 문항의 배점 표시(「[3점]」). 이런 줄이 둘 이상인 문서는 시험지이고, 번호 줄은 절이 아니라 문항이다.
_SCORE = re.compile(r"\[\s*\d+(?:\.\d+)?\s*점\s*\]")
#: 추정값: 배점 표시 한 줄은 본문의 인용일 수 있어 두 줄부터 시험지로 본다.
_MIN_SCORED_LINES = 2
_STYLE_TITLE = "제목"
_OBJECT_KINDS = frozenset({Kind.TABLE, Kind.PICTURE})
#: 「※」 줄이 제목이려면 바로 뒤에 와야 하는 개체. d01의 「※ 연금 재정 전망」 뒤에는 표가 온다.
_NOTE_OBJECTS = _OBJECT_KINDS | {Kind.TEXT_BOX}
#: 제목인 「※」 줄의 글자 수 상한. H1에서 표·그림·글상자 앞 「※」 줄(글이 다른 것 61개)은 25글자 이하 13개가 모두 이름표였고, 넘는 48개는 2개 빼고 문장이었다(측정함).
MAX_NOTE_CHARS = 25
#: 앞 항목에 근거·안내를 덧붙이는 「※」 줄의 끝말(「~에 명시」「~통보 예정」「~인 경우 작성」「~에 한함」)과 조사 끝(「~에 따라」).
_NOTE_ADDENDUM_END = re.compile(
    r"(?:명시|추가|조정|예정|참조|첨부|작성|기재|한함|함|임|것)\s*$|(?:에|에서|으로|에게|따라|위해|대해)\s*$"
)
#: 괄호 안 조건으로 시작하는 「※」 줄(「※ (응시코드 A에 한함) …」).
_NOTE_CONDITION_START = re.compile(r"※\s*[(\[〔（]")
#: 띄어 쓴 서술 끝(「~하여야 함」「~할 것」)과 쉼표 끝(「~를 살펴보면,」). 엔진의 문장 끝 규칙은 붙여 쓴 「~필요함」만 본다.
_SPACED_END = re.compile(r"[가-힣]\s+(?:함|됨|임|음|것)\s*$|[,，]\s*$")


@dataclass(eq=False)
class _Node:
    """엔진 제목 판정(look_headings)에 넣는 정본 요소. 엔진이 겉모양으로 올린 제목은 판정 전의 문단으로 되돌린다."""

    element: CanonicalElement
    kind: Kind
    children: tuple["_Node", ...]


def compat_heading_levels(canonical: Canonical) -> dict[str, int] | None:
    """정본 요소 id → 호환 계층 제목 등급. None이면 정본 제목을 그대로 쓴다(hwp가 아니거나 개요 수준을 쓴 문서)."""
    if canonical.metadata.format is not FormatCode.HWP5:
        return None
    body = [element for element in canonical.document.body if not element.hidden]
    if any(element.heading is not None and element.heading.source not in _LOOK_SOURCES for element in _all(body)):
        return None
    reading = list(_reading_flow(body))
    flow = [element for element in reading if element.kind in _FLOW_KINDS]
    judged = look_headings([_adapt(element) for element in body], _look_of, weak=True)
    engine_levels = {node.element.id: level for node, level, _source in judged.headings}
    body_size = _body_size(flow)
    boxed = {element.id for element in _text_box_paragraphs(body)}
    box_headings = _box_headings(body, boxed)
    toc = {node.element.id for node in judged.toc}
    exam = sum(1 for element in flow if _SCORE.search(element.text or "")) >= _MIN_SCORED_LINES
    before_object = {
        element.id
        for element, following in pairwise(_reading_flow(body, _NOTE_OBJECTS))
        if following.kind in _NOTE_OBJECTS
    }
    marked = {
        element.id
        for element in flow
        if element.id not in engine_levels and element.id not in toc and _marked_heading(element, body_size)
    }
    marked -= _list_runs(reading, marked)
    headings = [
        element
        for element in flow
        if (element.id in engine_levels or element.id in marked)
        and (element.id not in boxed or element.id in box_headings)
        and not (exam and typed_number((element.text or "").strip()) is not None)
        and not ((element.text or "").lstrip().startswith(_NOTE_HEAD) and not _note_heading(element, before_object))
    ]
    return _depth_levels(headings, engine_levels)


def _adapt(element: CanonicalElement) -> _Node:
    kind = element.kind
    if kind is Kind.LIST_ITEM or (
        kind is Kind.HEADING and element.heading is not None and element.heading.source in _LOOK_SOURCES
    ):
        kind = Kind.PARAGRAPH
    return _Node(element, kind, tuple(_adapt(child) for child in element.children if not child.hidden))


def _look_of(node: _Node) -> ParagraphLook | None:
    """엔진 트리의 문단 겉모양과 같은 값. 정본에는 문단 스타일 이름이 없어, 엔진이 스타일 이름으로 고른 제목에만 제목 스타일 이름을 준다."""
    element = node.element
    runs = _styled_runs(element)
    if not runs:
        return None
    by_style = element.heading is not None and element.heading.source is HeadingSource.PARAGRAPH_STYLE
    return ParagraphLook(
        element.text or "", _STYLE_TITLE if by_style else "", max(r.size for r in runs), all(r.bold for r in runs)
    )


def _styled_runs(element: CanonicalElement) -> list[TextRun]:
    text = element.text or ""
    return [run for run in element.runs if any(not char.isspace() for char in text[run.start : run.end])]


def _reading_flow(
    elements: Sequence[CanonicalElement], objects: frozenset[Kind] = _OBJECT_KINDS
) -> Iterator[CanonicalElement]:
    """OKF 요소 목록에 나오는 차례의 표 밖 글 있는 문단·목록 항목·제목과 objects 종류 요소. 표 칸의 글은 칸 글이 된다."""
    for element in elements:
        if element.hidden:
            continue
        if element.kind in objects:
            yield element
            if element.kind is Kind.TABLE:
                continue
        elif element.kind in _FLOW_KINDS and element.text and element.text.strip():
            yield element
        yield from _reading_flow(element.children, objects)


def _flow(elements: Sequence[CanonicalElement]) -> Iterator[CanonicalElement]:
    return (element for element in _reading_flow(elements) if element.kind in _FLOW_KINDS)


def _list_runs(reading: Sequence[CanonicalElement], marked: set[str]) -> set[str]:
    """사이에 글·표·그림 없이 같은 표지로 이어진 끼우는 줄 묶음(2줄 이상). 절을 여는 제목이 아니라 목록 항목이다."""
    listed: set[str] = set()
    run: list[str] = []
    run_marker: str | None = None
    for element in reading:
        marker = _marker_kind((element.text or "").strip()) if element.id in marked else None
        if marker is None or marker != run_marker:
            if len(run) >= 2:
                listed.update(run)
            run = []
        if marker is not None:
            run.append(element.id)
        run_marker = marker
    if len(run) >= 2:
        listed.update(run)
    return listed


def _all(elements: Sequence[CanonicalElement]) -> Iterator[CanonicalElement]:
    for element in elements:
        yield element
        yield from _all(element.children)


def _text_box_paragraphs(elements: Sequence[CanonicalElement]) -> Iterator[CanonicalElement]:
    for element in elements:
        if element.kind is Kind.TEXT_BOX:
            yield from _flow(element.children)
        elif element.kind is not Kind.TABLE:
            yield from _text_box_paragraphs(element.children)


def _box_headings(body: Sequence[CanonicalElement], boxed: set[str]) -> set[str]:
    """글상자 안에서 제목으로 둘 줄. 정본 제목이 아닌 상자 줄(시험지 과목 상자, 수량 줄, 「㈎」 조건 줄)과 문서 제목 줄은 뺀다."""
    chosen = [element for element in _all(body) if element.heading is not None and not element.hidden]
    title = _document_title(chosen)
    return {element.id for element in chosen if element.id in boxed and element is not title}


def _document_title(chosen: Sequence[CanonicalElement]) -> CanonicalElement | None:
    """정본의 첫 제목이 표지 없이 다른 모든 제목보다 얕으면 문서 제목 줄이다(d01의 「국민연금법 당정 합의안 시행되면」)."""
    if not chosen or chosen[0].heading is None or _marker_kind((chosen[0].text or "").strip()) is not None:
        return None
    first = chosen[0].heading.level
    return chosen[0] if all(e.heading is not None and e.heading.level > first for e in chosen[1:]) else None


def _note_heading(element: CanonicalElement, before_object: set[str]) -> bool:
    """「※」 줄은 바로 뒤에 표·그림·글상자가 오는 짧은 명사구일 때만 제목이다. 그 밖은 앞 항목에 덧붙인 근거·안내 문장이다."""
    text = (element.text or "").strip()
    return (
        element.id in before_object
        and len(text) <= MAX_NOTE_CHARS
        and not _NOTE_ADDENDUM_END.search(text)
        and not _NOTE_CONDITION_START.match(text)
    )


def _body_size(flow: Sequence[CanonicalElement]) -> float | None:
    """글자 수로 센 최빈 글자 크기."""
    weights: Counter[float] = Counter()
    for element in flow:
        text = element.text or ""
        for run in element.runs:
            weights[run.size] += sum(1 for char in text[run.start : run.end] if not char.isspace())
    return weights.most_common(1)[0][0] if weights else None


def _marked_heading(element: CanonicalElement, body_size: float | None) -> bool:
    """기호·번호로 시작하는 짧은 줄이고 굵거나 본문보다 크다. 겉모양 조건이 없으면 본문 번호 목록이 모두 제목이 된다."""
    text = (element.text or "").strip()
    runs = _styled_runs(element)
    if not runs or body_size is None:
        return False
    marked = text[:1] in SYMBOL_HEADS or typed_number(text) is not None
    emphasized = all(r.bold for r in runs) or max(r.size for r in runs) >= body_size + LARGER_BY
    return (
        marked
        and emphasized
        and len(text) <= MAX_MARKED_CHARS
        and len(_LETTER.findall(text)) >= 2
        and not _SENTENCE_END.search(text)
        and not (_QUESTION_END.search(text) and not _QA_START.match(text))
        and not _LABEL_VALUE.search(text)
        and not _SPACED_END.search(text)
    )


def _depth_levels(headings: Sequence[CanonicalElement], engine_levels: Mapping[str, int]) -> dict[str, int]:
    """엔진 등급을 쓰고 기호·번호 줄은 열린 제목 사이에 끼운 뒤, 문서 안에서 쓰인 깊이 차례로 1부터 다시 매긴다(_renumbered)."""
    depths: dict[str, int] = {}
    # 엔진 등급은 OKF에 나오지 않는 표 상자 안 문서 제목을 1단계로 셀 수 있다. 열린 제목 없이 끼우는 줄은 본문 제목의 가장 얕은 깊이에 둔다.
    top = min((engine_levels[e.id] for e in headings if e.id in engine_levels), default=1)
    opened: list[_Opened] = []
    for element in headings:
        size = max((run.size for run in _styled_runs(element)), default=0.0)
        marker = _marker_kind((element.text or "").strip())
        depth = engine_levels.get(element.id)
        if depth is None:
            depth = _inserted_depth(opened, size, marker, top)
        while opened and opened[-1].depth >= depth:
            opened.pop()
        # 「※」 줄은 참고 줄이라 뒤 제목의 부모가 되지 않는다.
        if marker != _NOTE_HEAD:
            opened.append(_Opened(depth, size, marker))
        depths[element.id] = depth
    return _renumbered(list(depths.items()))


def _renumbered(depths: Sequence[tuple[str, int]]) -> dict[str, int]:
    """쓰인 깊이 차례로 1부터 다시 매긴다. 가장 얕은 제목이 뒤에서 처음 나오면(뒤쪽 붙임·서식) 그 앞 본문과 따로 매긴다."""
    if not depths:
        return {}
    shallowest = min(depth for _, depth in depths)
    split = next(at for at, (_, depth) in enumerate(depths) if depth == shallowest)
    levels: dict[str, int] = {}
    for part in (depths[:split], depths[split:]):
        ranks = {depth: rank for rank, depth in enumerate(sorted({depth for _, depth in part}), start=1)}
        levels |= {element_id: min(ranks[depth], MAX_LEVEL) for element_id, depth in part}
    return levels


@dataclass(frozen=True)
class _Opened:
    """등급 차례에 열린 제목."""

    depth: int
    size: float
    marker: str | None


def _inserted_depth(opened: list[_Opened], size: float, marker: str | None, top: int) -> int:
    """같은 표지의 열린 제목이 있으면 그 형제, 없으면 더 큰 열린 제목의 자식이다. 같은 크기는 표지 없는 제목(d01의 문단 스타일 소제목) 아래에서만 형제다."""
    same_marker = [entry for entry in opened if marker is not None and entry.marker == marker]
    if same_marker:
        return same_marker[-1].depth
    while opened and opened[-1].size < size:
        opened.pop()
    if not opened:
        return top
    parent = opened[-1]
    return parent.depth if parent.size == size and parent.marker is None else parent.depth + 1


def _marker_kind(text: str) -> str | None:
    """앞머리 표지의 종류(「1.」「가.」「1.1.」의 점 수, 기호 글자). 같은 종류의 줄은 같은 단계다."""
    if text[:1] in SYMBOL_HEADS:
        return text[0]
    number = typed_number(text)
    if number is None:
        return None
    return (
        f"{number.scheme}:{number.marker.rstrip('.').count('.')}"
        if number.scheme == "decimal_dotted"
        else number.scheme
    )
