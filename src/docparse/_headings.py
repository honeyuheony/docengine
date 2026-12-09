"""docparse 호환 계층의 hwp 제목 판정. docparse 0.4.0처럼 문단 스타일 이름과 개조식 번호·기호 줄 묶음으로 제목과 단계를 정한다.
docengine 자체 출력(정본·md·청크)은 바꾸지 않는다. 규칙의 근거(3차 대조)와 추론, 측정: docs/mission/compat-headings.md."""

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from docengine.engines.hwp.headings import _TOC_TAIL  # 엔진의 목차 줄 끝(탭·채움 점 뒤 쪽 번호)을 같이 쓴다.
from docengine.engines.hwp.markers import typed_list_marker, typed_number
from docengine.model import Canonical, FormatCode, Kind
from docengine.model import Element as CanonicalElement
from docparse.document import Element, ElementKind

#: OKF 제목 단계 상한.
MAX_LEVEL = 9
_FLOW_KINDS = frozenset({Kind.PARAGRAPH, Kind.LIST_ITEM, Kind.HEADING})
#: 이름에 단계가 든 제목 스타일(「개요 3」「heading 2」「outline 1」). 단계는 이름의 숫자다(3차 대조).
_NUMBERED_STYLE = re.compile(r"(?:heading|개요|outline)\s*([1-9])", re.IGNORECASE)
#: 1단계 제목 스타일(3차 대조).
_TITLE_STYLE = "Title"
#: 이름에 「제목」이 들어도 제목이 아닌 스타일(3차 대조).
_NOT_HEADING_STYLES = frozenset({"부제목", "표 제목", "그림 제목", "차례 제목"})
_HEADING_WORD = "제목"
#: 「제목」이 든 그 밖의 스타일 이름에서 단계를 정하는 말(3차 대조).
_ORDINAL_LEVELS = (("첫번째", 1), ("두번째", 2))
#: 스타일 이름에 단계가 없는 제목의 단계. 추론: docparse는 공용 규칙으로 정하고, 3차 대조의 예(d01·d03)가 모두 1단계다.
DEFAULT_STYLE_LEVEL = 1
#: 제목처럼 읽히는 줄의 글자 수 상한(3차 대조의 묶음 규칙). 스타일 제목에도 건다(추론: 빼면 공개 13건의 개요 스타일 제목만 309개로 31건 docparse 개요 제목 293개를 넘는다).
MAX_TITLE_CHARS = 40
#: 제목처럼 읽히지 않는 끝(3차 대조: 마침표, 「다」「음」「함」「임」).
_TITLE_UNLIKE_END = re.compile(r"[.다음함임]$")
_COLON = re.compile(r"[:：]")
#: 문장 끝(마침표·물음표·느낌표 뒤가 공백이거나 글 끝). 앞이 숫자인 「2026. 12. 1.」은 날짜·번호라서 넣지 않는다.
_SENTENCE_END = re.compile(r"(?<!\d)[.?!](?=\s|$)")
#: 개조식 기호 머리. 「※」와 * 계열은 넣지 않는다(3차 대조: 올리지 않는 참고 줄이고 앞 항목에 딸린 내용이다).
#: 뒤에 공백이 와야 하는 기호는 따로 둔다(「-1」「ㅇ나」「of」 같은 글과 구별한다). 라틴 소문자 「o」는 docparse가 「○」처럼 묶는다(2026-12-04 양식 대조).
_SYMBOL_HEADS = frozenset("□■◆◇▶▷▣▢￭○●◎◦▪▫∙•❍◈")
_SPACED_SYMBOL_HEADS = frozenset("-–—·ㅇo")
#: 기호 머리의 차례(작을수록 바깥, 공문서 개조식의 □ → ○ → - → ·). 추론: 2·3차 대조에서 docparse에만 있던 제목의 상당수가 기호 머리다.
_SYMBOL_RANKS = {
    **dict.fromkeys("□■◆◇▶▷▣▢￭", 0),
    **dict.fromkeys("○●◎◦❍◈ㅇo", 1),
    **dict.fromkeys("-–—▪▫", 2),
    **dict.fromkeys("·∙•", 3),
}
_ROMAN_NUMBER = re.compile(r"[Ⅰ-Ⅻ]\.?(?=\s|$)")
_ROMAN_HEAD = "roman_numeral"
#: 기호 항목을 닫는 번호 체계(「1.」 꼴, docengine.engines.hwp.markers의 체계 이름).
_DECIMAL = "decimal"
#: 제목이 하나도 없는 문서에서 항목 하나뿐인 맨 바깥 묶음도 올리는 머리. 추론: 5차 대조에서 호환 끔 제목이 0개인 7건의
#: docparse 제목이 모두 1단계이고 머리가 「1.」·□·■다. 머리를 넓히면 H1에서 시험지 답 줄(①)과 「- 다음 -」 줄이 제목이 된다.
_LONE_ROOT_MARKERS = frozenset({_DECIMAL, "□", "■"})
#: 단독 항목으로는 올리지 않는 끝(물음표, 쉼표, 시험지 배점 「[3점]」). 시험 문항과 이어지는 문장 줄이고, 7건 docparse 제목에도 없다.
_LONE_ROOT_UNLIKE_END = re.compile(r"(?:[?？,，]|\[\d+점\])$")
#: 올라간 항목 아래에서 하나뿐이어도 올리는 자식 머리. 추론: 6차 대조의 특수 보고 양식에서 「2.」 아래 하나뿐인 「o」 줄(「-」 줄을 거느림)과
#: d02의 □ 아래 하나뿐인 「ㅇ」 줄이 docparse 2단계 제목이다. 모든 단독 자식을 올리면 13건 오차가 49에서 59로 는다(d11 311 → 323).
_LONE_CHILD_MARKERS = frozenset("oㅇ")
#: 번호 체계마다의 첫 번호. 같은 표지가 이 번호로 다시 시작하면 앞 항목들의 형제가 아니라 새 묶음이다(추론).
_FIRST_NUMBERS = frozenset({"1", "가", "①", "㉮", "㉠", "㈎", "I", "a", "A"})
#: 원문 줄 앞 공백 글자의 폭. 빈칸·U+00A0은 1이다. 전각 빈칸 2와 탭 4는 검증 안 됨(회사 양식 세 개는 빈칸만 썼다).
_LEADING_WIDTHS = {" ": 1, " ": 1, "　": 2, "\t": 4}


def compat_heading_levels(canonical: Canonical, styles: Mapping[str, str]) -> dict[str, int] | None:
    """정본 요소 id → 문단 스타일로 정한 제목 단계. hwp5가 아니면 None이고 정본 제목을 그대로 쓴다.

    표 칸 안 문단은 보지 않는다. 글상자 안 문단은 본문 문단과 같은 규칙이다(문단이 놓인 자리를 보지 않는다).
    개조식 묶음은 요소 목록이 다 만들어진 뒤 raise_list_headings가 올린다.
    """
    if canonical.metadata.format is not FormatCode.HWP5:
        return None
    levels: dict[str, int] = {}
    for element in _reading_flow(canonical.document.body):
        level = style_heading_level(styles.get(element.id, ""), element.text or "")
        if level is not None:
            levels[element.id] = level
    return levels


def raise_list_headings(elements: Sequence[Element], is_note_line: Callable[[str], bool]) -> list[Element]:
    """OKF 요소 목록에서 올린 개조식 묶음의 문단을 제목으로 바꾼 새 목록. 받은 요소는 고치지 않는다.

    원본 기록 위치가 없는 문단(선 없는 표 행을 푼 문단 등)도 대상이다. 문단 끝의 각주 줄은 판정에서 빼고, 올린 제목에서는
    떼어 같은 기록 위치·쪽의 바로 뒤 문단으로 남긴다(3차 대조 부록 1.8). 그래도 제목이 하나도 없으면 맨 바깥의 단독 항목 묶음도 본다.
    """
    bodies = [_split_note_lines(element.text, is_note_line) for element in elements]
    texts = [body for body, _ in bodies]
    levels = _list_levels(elements, texts)
    if not levels and not any(element.kind == ElementKind.HEADING for element in elements):
        levels = _list_levels(elements, texts, lone_roots=True)
    return _with_headings(elements, bodies, levels)


@dataclass(frozen=True)
class ListLine:
    """원문 글이 개조식 표지로 시작하는 hwp5 문단. adjustable이면 list_marker가 그 표지라서 list_level을 다시 센다."""

    kind: str
    width: int
    adjustable: bool


def leading_width(raw: str) -> int:
    """원문 글의 줄 앞 공백 폭."""
    stripped = raw.lstrip("".join(_LEADING_WIDTHS))
    return sum(_LEADING_WIDTHS[char] for char in raw[: len(raw) - len(stripped)])


def list_line(raw: str, marker: str | None) -> ListLine | None:
    """원문 글(줄 앞 공백 포함)과 요소의 list_marker로 본 개조식 줄. 번호 줄(「가.」)은 표지가 없어도 다른 줄의 부모가 된다."""
    stripped = raw.lstrip("".join(_LEADING_WIDTHS))
    width = leading_width(raw)
    if marker is not None and stripped.startswith(marker):
        return ListLine(marker, width, True)
    kind = _list_marker(stripped) if typed_number(stripped) is not None else None
    return ListLine(kind, width, False) if kind is not None else None


def box_list_line(text: str, width: int) -> tuple[str, ListLine] | None:
    """펴진 상자 줄(줄 앞 공백을 걷은 글)의 (list_marker, ListLine). 번호 줄에도 표지를 달고, ListLine.kind는 번호 체계다(mapping.md 「본문 상자 펴기」)."""
    if (number := typed_number(text)) is not None:
        return number.marker, ListLine(_list_marker(text) or number.marker, width, True)
    if (typed := typed_list_marker(text)) is not None:
        return typed[0], ListLine(typed[0], width, True)
    return None


def nest_list_levels(
    elements: Sequence[Element], lines: Mapping[int, ListLine], boxes: Mapping[int, int] | None = None
) -> list[Element]:
    """lines(id(요소) → 개조식 줄)의 문단 list_level을 원문 줄 앞 공백으로 다시 센 새 목록. 받은 요소는 고치지 않는다.

    제목은 쌓인 줄을 모두 닫는다. 쌓인 줄에 같은 표지 종류가 있으면 그 형제이고, 없으면 줄 앞 공백이 더 넓은 줄만 자식이 된다.
    boxes(id(요소) → 상자 번호)의 상자 줄은 상자 앞까지 쌓인 줄 아래에서 세고, 상자가 끝나면 상자 앞의 쌓임으로 돌아간다.
    상자 안의 「1.」 꼴 번호 줄은 쌓인 줄을 모두 닫는다(추론: 회사 8차 대조 입찰 공고 상자의 「1.」이 더 얕은 「타.」 아래에서도 1단계).
    근거: 회사 입찰 공고 양식의 기호 줄 21개(docparse list_level 2~3)가 이 규칙과 모두 맞았다(2026-12-07 양식 구조 자료, docs/mission/indent12.md).
    """
    boxes = boxes or {}
    stack: list[ListLine] = []
    before_box: list[ListLine] | None = None
    box: int | None = None
    nested: list[Element] = []
    for element in elements:
        here = boxes.get(id(element))
        if here != box:
            if before_box is not None:
                stack = before_box
            before_box = list(stack) if here is not None else None
            box = here
        line = lines.get(id(element))
        if element.kind == ElementKind.HEADING:
            stack = []
        elif line is not None:
            if box is not None and line.kind == _DECIMAL:
                stack = []
            same = next((at for at in range(len(stack) - 1, -1, -1) if stack[at].kind == line.kind), None)
            if same is not None:
                del stack[same:]
            while stack and stack[-1].width >= line.width:
                stack.pop()
            stack.append(line)
            if line.adjustable and element.list_level != len(stack):
                element = replace(element, list_level=len(stack))
        nested.append(element)
    return nested


def raise_engine_headings(
    elements: Sequence[Element], engine_levels: Mapping[int, int], is_note_line: Callable[[str], bool]
) -> list[Element]:
    """engine_levels(요소 차례 → 엔진 제목 단계)의 문단을 제목으로 바꾼 새 목록. 이미 제목인 요소는 docparse 규칙의 단계를 지킨다."""
    candidates = {
        index: level for index, level in engine_levels.items() if elements[index].kind == ElementKind.PARAGRAPH
    }
    bodies = [
        _split_note_lines(element.text, is_note_line) if index in candidates else (element.text, [])
        for index, element in enumerate(elements)
    ]
    return _with_headings(elements, bodies, _fitted_engine_levels(elements, bodies, candidates))


def _fitted_engine_levels(
    elements: Sequence[Element], bodies: Sequence[tuple[str, list[str]]], candidates: Mapping[int, int]
) -> dict[int, int]:
    """올릴 엔진 제목의 차례 → 주변 제목에 맞춘 단계. docparse 제목의 단계는 바꾸지 않는다(측정: docs/mission/headopt8.md).

    추론 규칙: 각주 줄을 뺀 글이 MAX_TITLE_CHARS보다 길면 대개 본문 문장이라 올리지 않되, 빼면 내용이 앞 제목 아래로 잘못 들어가는 줄은 올린다.
    같은 표지로 가장 최근에 나온 제목이 아직 열려 있으면 그 형제라서 같은 단계다(이미 닫힌 형제 너머의 같은 표지로 올라가지 않는다).
    첫 번호로 다시 시작하는 줄은 그 제목도 엔진 제목이고 엔진 단계가 같을 때만 형제로 본다. 바로 뒤 요소가 더 얕은 제목이면 그 단계로 맞춘다.
    """
    fitted: dict[int, int] = {}
    open_headings: list[tuple[int, int]] = []
    latest_by_marker: dict[str, tuple[int, int]] = {}
    for index, element in enumerate(elements):
        marker: str | None
        if element.kind == ElementKind.HEADING:
            level: int | None = element.level or 1
            marker = _sibling_marker(element.text.strip())
        elif index in candidates:
            text = bodies[index][0].strip()
            marker = _sibling_marker(text)
            latest = latest_by_marker.get(marker) if marker is not None else None
            sibling_level = _sibling_level(latest, open_headings, candidates, index, text)
            level = _fitted_level(elements, bodies, index, candidates[index], sibling_level)
            if len(text) > MAX_TITLE_CHARS and not _long_line_raised(text, level, open_headings):
                level = None
            else:
                fitted[index] = level
        else:
            level = None
        if level is not None:
            while open_headings and open_headings[-1][0] >= level:
                open_headings.pop()
            open_headings.append((level, index))
            if marker is not None:
                latest_by_marker[marker] = (level, index)
    return fitted


def _fitted_level(
    elements: Sequence[Element],
    bodies: Sequence[tuple[str, list[str]]],
    index: int,
    engine_level: int,
    sibling_level: int | None,
) -> int:
    level = sibling_level if sibling_level is not None else max(1, min(engine_level, MAX_LEVEL))
    following = elements[index + 1] if index + 1 < len(elements) else None
    if not bodies[index][1] and following is not None and following.kind == ElementKind.HEADING:
        level = min(level, following.level or 1)
    return level


def _sibling_level(
    latest: tuple[int, int] | None,
    open_headings: Sequence[tuple[int, int]],
    candidates: Mapping[int, int],
    index: int,
    text: str,
) -> int | None:
    """같은 표지로 가장 최근에 나온 제목 latest(단계, 차례)가 형제일 때 그 단계. 닫혔거나, 첫 번호로 다시 시작하는데 엔진 단계가 다르면 None."""
    if latest is None or latest not in open_headings:
        return None
    if _first_number(text) and candidates.get(latest[1]) != candidates[index]:
        return None
    return latest[0]


def _long_line_raised(text: str, level: int, open_headings: Sequence[tuple[int, int]]) -> bool:
    """MAX_TITLE_CHARS를 넘는 줄은 문장 끝이 없고, 빼면 그 뒤 내용이 형제나 더 깊은 제목 아래로 넘어갈 때만 올린다(측정: docs/mission/headopt8.md)."""
    if not open_headings or open_headings[-1][0] < level:
        return False
    head = _ROMAN_NUMBER.match(text) or typed_number(text)
    if isinstance(head, re.Match):
        text = text[head.end() :]
    elif head is not None:
        text = text.lstrip()[len(head.marker) :]
    return _SENTENCE_END.search(text) is None


def _split_note_lines(text: str, is_note_line: Callable[[str], bool]) -> tuple[str, list[str]]:
    """(끝의 각주 줄을 뺀 글, 그 각주 줄들). 첫 줄은 각주 줄이어도 글로 남긴다."""
    lines = text.split("\n")
    cut = len(lines)
    while cut > 1 and is_note_line(lines[cut - 1]):
        cut -= 1
    return "\n".join(lines[:cut]), lines[cut:]


def _with_headings(
    elements: Sequence[Element], bodies: Sequence[tuple[str, list[str]]], levels: Mapping[int, int]
) -> list[Element]:
    """levels의 차례에 있는 요소를 각주 줄을 뺀 글의 제목으로 바꾸고, 떼어 낸 각주 줄은 같은 기록 위치·쪽의 바로 뒤 문단으로 둔다."""
    raised: list[Element] = []
    for index, element in enumerate(elements):
        level = levels.get(index)
        if level is None:
            raised.append(element)
            continue
        body, notes = bodies[index]
        raised.append(
            replace(
                element,
                kind=ElementKind.HEADING,
                text=body,
                level=level,
                list_marker=_marker_text(body),
                list_level=None,
            )
        )
        raised.extend(
            Element(ElementKind.PARAGRAPH, 0, text=note, page=element.page, source_paragraph=element.source_paragraph)
            for note in notes
        )
    return raised


def style_heading_level(style: str, text: str) -> int | None:
    """문단 스타일 이름으로 정한 제목 단계. 제목 스타일이 아니거나 글이 MAX_TITLE_CHARS보다 길면 None이다."""
    if len(text.strip()) > MAX_TITLE_CHARS:
        return None
    name = style.strip()
    if numbered := _NUMBERED_STYLE.fullmatch(name):
        return int(numbered.group(1))
    if name == _TITLE_STYLE:
        return 1
    if _HEADING_WORD not in name or name in _NOT_HEADING_STYLES:
        return None
    return next((level for word, level in _ORDINAL_LEVELS if word in name), DEFAULT_STYLE_LEVEL)


def _reading_flow(elements: Sequence[CanonicalElement]) -> Iterator[CanonicalElement]:
    """표 밖의 글 있는 문단·목록 항목·제목. 표 칸의 글은 칸 글이 되어 제목이 될 수 없다."""
    for element in elements:
        if element.hidden or element.kind is Kind.TABLE:
            continue
        if element.kind in _FLOW_KINDS and element.text and element.text.strip():
            yield element
        yield from _reading_flow(element.children)


@dataclass(eq=False)
class _Item:
    """개조식 번호·기호 줄 하나."""

    #: OKF 요소 목록에서의 차례.
    index: int
    text: str
    marker: str
    #: 묶음의 단계 기준(바로 앞 스타일 제목의 단계, 없으면 0).
    base: int
    depth: int
    #: 이 항목이 든 형제 묶음.
    group: list["_Item"]
    #: 다음 형제 전까지 딸린 글·표·그림이나 하위 항목이 있다.
    has_content: bool = False
    #: 이 항목 아래의 형제 묶음들.
    children: list[list["_Item"]] = field(default_factory=list)


def _list_levels(elements: Sequence[Element], bodies: Sequence[str], lone_roots: bool = False) -> dict[int, int]:
    """올린 형제 묶음의 항목 차례 → 단계(기준 + 묶음 깊이). 부모 묶음이 올라가 있지 않은 묶음은 올리지 않는다.

    묶음을 정하는 방법은 추론이다: 같거나 더 바깥 차례의 다른 기호 줄은 쌓인 기호 항목을 닫는다. 쌓인 항목에 같은 표지가 있으면 그 형제이고
    (번호가 첫 번호로 다시 시작하면 새 묶음) 없으면 맨 위 항목의 자식이다. 표지 없는 줄과 표·그림은 맨 위 항목에 딸린 내용이다.
    제목(스타일 제목)은 쌓인 항목을 모두 닫는다. 목차 줄은 docparse가 공용 정제에서 지우므로(1차 대조) 묶음에도 내용에도 넣지 않고,
    딸린 내용 없이 목차 줄만 거느린 맨 위 항목(목차의 장 줄)을 닫는다. 첫 번호부터 모든 줄이 번호로 시작하는 문단은 항목이 아니라 내용이다.
    """
    roots: list[list[_Item]] = []
    stack: list[_Item] = []
    base = 0
    for index, (element, body) in enumerate(zip(elements, bodies, strict=True)):
        if element.kind == ElementKind.HEADING:
            stack = []
            base = element.level or 1
            continue
        if element.kind == ElementKind.PARAGRAPH and _TOC_TAIL.search(body):
            while stack and not stack[-1].has_content:
                stack.pop()
            continue
        text = body.strip()
        marker = _list_marker(text) if element.kind == ElementKind.PARAGRAPH and not _embedded_list(text) else None
        if marker is None:
            if stack:
                stack[-1].has_content = True
            continue
        del stack[_closed_from(stack, marker, text, sentence_symbols_close=lone_roots) :]
        same = next((at for at in range(len(stack) - 1, -1, -1) if stack[at].marker == marker), None)
        sibling = stack[same] if same is not None else None
        if same is not None:
            del stack[same:]
        if sibling is not None and not _first_number(text):
            group = sibling.group
        else:
            group = []
            (stack[-1].children if stack else roots).append(group)
        item = _Item(index, text, marker, base, len(stack) + 1, group)
        group.append(item)
        if stack:
            stack[-1].has_content = True
        stack.append(item)
    levels: dict[int, int] = {}
    pending = list(roots)
    while pending:
        group = pending.pop()
        if not _promoted(group, lone_root=lone_roots and group[0].depth == 1):
            continue
        for item in group:
            levels[item.index] = min(item.base + item.depth, MAX_LEVEL)
            pending.extend(item.children)
    return levels


def _embedded_list(text: str) -> bool:
    """첫 번호로 시작해 모든 줄이 번호인 여러 줄 문단(1열 표·선 없는 칸에서 펴진 목록). 추론: 시험지 답지 「③ …」「④ …」처럼 앞 항목에 이어지는 줄은 항목이다."""
    lines = text.split("\n")
    return len(lines) > 1 and _first_number(text) and all(typed_number(line) for line in lines)


def _first_number(text: str) -> bool:
    """번호 표지가 그 체계의 첫 번호(1, 가, ①, Ⅰ 등)다. 「1.1.」처럼 점이 든 번호는 끝 자리를 본다."""
    if _ROMAN_NUMBER.match(text):
        return text.startswith("Ⅰ")
    number = typed_number(text)
    if number is None:
        return False
    core = number.marker.strip("()（）.").rsplit(".", 1)[-1]
    return core in _FIRST_NUMBERS


def _closed_from(stack: Sequence[_Item], marker: str, text: str, sentence_symbols_close: bool = False) -> int:
    """marker 줄(글 text)이 닫는 쌓인 항목의 시작 위치(닫지 않으면 len(stack)).

    기호 줄은 위에서부터 같거나 더 안쪽 차례의 다른 기호 항목을 닫는다. 「1.」 꼴 번호 줄은 위에 이어 쌓인 기호 항목을 모두 닫되, 그 가운데
    맨 바깥 항목이 제목처럼 읽힐 때만 닫는다. 추론: d02의 「1.」 절 줄 아래 □는 docparse 2단계이고 그 앞 절의 □는 1단계다. 문장인 안내
    기호 줄(시험지 첫머리의 「◦ … 쓰십시오.」)은 닫지 않아, 그 뒤 문항 줄이 맨 바깥 묶음으로 올라가지 않는다(H1 표본 판정).
    sentence_symbols_close(제목이 하나도 없는 문서의 두 번째 판)면 번호 줄 자신이 제목처럼 읽히고 ?·,·[N점]으로 끝나지 않을 때 문장 기호
    항목도 닫는다. 추론: 6차 대조 d14의 docparse 1단계 「1.」~「3.」 줄이 호환 끔에서 문단이었고, H1 보도자료 9건에서 첫머리 요약 문장
    줄(◇·◈ 등) 아래에 절 번호 묶음이 갇혀 있었다.
    """
    start = len(stack)
    if marker == _DECIMAL:
        while start and stack[start - 1].marker in _SYMBOL_RANKS:
            start -= 1
        if start < len(stack) and (
            _title_like(stack[start].text) or (sentence_symbols_close and _lone_title_like(text))
        ):
            return start
        return len(stack)
    while start and _closes(marker, stack[start - 1].marker):
        start -= 1
    return start


def _closes(marker: str, open_marker: str) -> bool:
    """같거나 더 바깥 차례의 다른 기호가 쌓인 기호 항목을 닫는다(□ 뒤의 ■는 □의 자식이 아니다). 번호와 기호 사이에는 차례가 없다."""
    rank, open_rank = _SYMBOL_RANKS.get(marker), _SYMBOL_RANKS.get(open_marker)
    if rank is None or open_rank is None:
        return False
    return rank < open_rank or (rank == open_rank and marker != open_marker)


def _promoted(group: Sequence[_Item], lone_root: bool = False) -> bool:
    """형제가 둘 이상이고(추론: 항목 하나는 형제 묶음이 아니다), 과반이 제목처럼 읽히며 과반이 딸린 내용을 가진다.

    lone_root면 「1.」·□·■ 머리의 항목 하나뿐인 묶음도 본다(제목이 하나도 없는 문서의 맨 바깥 묶음, raise_list_headings).
    올라간 항목 아래(깊이 2 이상)의 「o」·「ㅇ」 머리 단독 항목도 본다. 이 함수는 부모가 올라간 묶음에만 불린다.
    """
    titled = sum(1 for item in group if _title_like(item.text))
    owning = sum(1 for item in group if item.has_content)
    siblings = len(group) >= 2 or (lone_root and _lone_root_like(group[0])) or _lone_child_like(group[0])
    return siblings and titled * 2 > len(group) and owning * 2 > len(group)


def _lone_root_like(item: _Item) -> bool:
    return item.marker in _LONE_ROOT_MARKERS and not _LONE_ROOT_UNLIKE_END.search(item.text.strip())


def _lone_child_like(item: _Item) -> bool:
    return item.depth >= 2 and item.marker in _LONE_CHILD_MARKERS


def _lone_title_like(text: str) -> bool:
    return _title_like(text) and not _LONE_ROOT_UNLIKE_END.search(text.strip())


def _title_like(text: str) -> bool:
    stripped = text.strip()
    return len(stripped) <= MAX_TITLE_CHARS and not _COLON.search(stripped) and not _TITLE_UNLIKE_END.search(stripped)


def _sibling_marker(text: str) -> str | None:
    """켬 출력에서 엔진 제목의 형제를 찾는 표지. 로마 숫자 장 번호(Ⅰ.)는 묶음 승격의 표지가 아니지만 엔진 제목끼리는 형제로 본다."""
    return _ROMAN_HEAD if _ROMAN_NUMBER.match(text) else _list_marker(text)


def _marker_text(text: str) -> str | None:
    """줄 머리의 번호·기호 표지 글자(「1.」「가.」「o」). docparse는 올린 개조식 제목에도 표지를 남긴다(회사 양식 제목 18개, 측정함)."""
    stripped = text.strip()
    if (number := typed_number(stripped)) is not None:
        return number.marker
    if stripped[:1] in _SYMBOL_HEADS and len(stripped) > 1:
        return stripped[0]
    if stripped[:1] in _SPACED_SYMBOL_HEADS and stripped[1:2].isspace():
        return stripped[0]
    return None


def _list_marker(text: str) -> str | None:
    """개조식 줄의 표지 종류(번호 체계, 「1.1.」의 점 수, 기호 글자). 「※」·* 계열과 유니코드 로마 숫자(Ⅰ~Ⅻ)는 None이다.

    추론: d02의 「Ⅰ. 2021년 평가」 같은 장 줄은 docparse에서 제목이 아니고, 그 아래 □가 1단계다.
    """
    if not text:
        return None
    if text[0] in _SYMBOL_HEADS:
        # 기호만 있는 줄(서식의 빈 체크 칸 「□」)은 항목이 아니다. 「1.」 줄이 기호 항목을 닫은 뒤 H1에서 이런 줄 5개가 제목이 되었다.
        return text[0] if len(text) > 1 else None
    if text[0] in _SPACED_SYMBOL_HEADS and len(text) > 1 and text[1].isspace():
        return text[0]
    number = typed_number(text)
    if number is None:
        return None
    if number.scheme == "decimal_dotted":
        return f"{number.scheme}:{number.marker.rstrip('.').count('.')}"
    return number.scheme


#: 청크 하위 절 머리로 보는 번호 체계. 6차 대조 입찰 공고의 머리가 모두 「1.」·「가.」였고, 기호·원 숫자·괄호 번호는 근거가 없어 넣지 않는다.
_SUBSECTION_SCHEMES = frozenset({_DECIMAL, "hangul"})


def title_like_list_line(text: str) -> bool:
    """제목처럼 읽히는 「1.」·「가.」 번호 한 줄(「1. 문의처」, 「라. 유의사항」)이다. 목차 줄과 탭으로 칸을 벌린 줄은 아니다."""
    stripped = text.strip()
    if "\n" in stripped or "\t" in stripped or _TOC_TAIL.search(stripped):
        return False
    return _list_marker(stripped) in _SUBSECTION_SCHEMES and _title_like(stripped)
