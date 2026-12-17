"""html.parser 이벤트로 DOM 트리를 만든다. 생략된 태그는 HTML 규칙대로 넣고, 외부 자원은 부르지 않는다(REQ-ENG-062).

주석과 글 노드는 요소 번호를 바꾸지 않는다. 건너뛰는 요소도 자기 번호는 차지한다(4.3절 주소가 DOM 위치만으로 정해진다).
"""

import re
from html import escape
from html.parser import HTMLParser

from docengine.engines.limits import LimitGuard
from docengine.errors import ErrorCode, ParseError

#: 깊이 상한이 조상 탐색 비용과 정본 재귀(직렬화·pickle) 깊이를 함께 막는다.
#: 측정함(2026-11-06, 합성 blockquote·ul 중첩): from_json이 요소 200단계까지 읽고 254단계에서 RecursionError를 낸다. 호출자 스택 여유를 남겨 128로 둔다.
MAX_DEPTH = 128
#: 주소 한 단계에서 태그 이름 말고 드는 글자 수의 어림값(`/`와 번호). 깊은 곳의 요소가 긴 주소로 메모리를 쓰는 것을 풀린 크기로 센다.
_ADDRESS_STEP_CHARS = 6
HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
LIST_ITEMS = frozenset({"li", "dt", "dd"})
TABLE_SECTIONS = frozenset({"thead", "tbody", "tfoot"})
TABLE_CELLS = frozenset({"td", "th"})
BLOCKS = HEADINGS | LIST_ITEMS | frozenset({
    "address", "article", "aside", "blockquote", "caption", "center", "details", "dialog", "dir", "div", "dl",
    "fieldset", "figcaption", "figure", "footer", "form", "header", "hgroup", "hr", "main", "menu", "nav", "ol",
    "p", "pre", "section", "summary", "table", "ul",
})  # fmt: skip
_CLOSES_PARAGRAPH = BLOCKS - {"caption"}
_VOID = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr",
})  # fmt: skip
#: 글이 본문이 아니거나(스크립트·양식 값·수식 표기) 외부 자원이 대신 그려질 자리다. 안쪽을 읽지 않는다.
_SKIPPED = frozenset({
    "script", "style", "template", "noscript", "iframe", "object", "svg", "math", "select", "textarea", "title",
})  # fmt: skip
_HEAD_ONLY = frozenset({"title", "meta", "link", "base", "script", "style", "template", "noscript"})
_DOCUMENT_TAGS = frozenset({"html", "head", "body"})
#: 표 부분의 단계. 새 부분은 자기 단계보다 낮은 조상까지 닫고 들어간다.
_TABLE_LEVEL = {
    "table": 0,
    "caption": 1,
    "colgroup": 1,
    "col": 1,
    "thead": 1,
    "tbody": 1,
    "tfoot": 1,
    "tr": 2,
    "td": 3,
    "th": 3,
}
_TABLE_PARTS = frozenset(_TABLE_LEVEL)
_CELL_SCOPE = frozenset({"td", "th", "caption", "table"})
_LIST_SCOPE = _CELL_SCOPE | {"ul", "ol", "menu", "dir"}
_DEFINITION_SCOPE = _CELL_SCOPE | {"dl"}
_PARAGRAPH_SCOPE = frozenset({"td", "th", "caption", "table", "button", "li"})
_KEPT_ATTRIBUTES = frozenset({"href", "alt", "colspan", "rowspan"})
#: 조판 백엔드에 넘기는 html에 남기는 태그. 외부 자원을 부르거나(img·link·embed 등은 트리에서도 빈 노드다) 양식을 만드는 태그는 빼고 안쪽 글만 둔다.
_LAYOUT_TAGS = (BLOCKS - {"form"}) | frozenset({
    "a", "abbr", "b", "bdi", "bdo", "big", "br", "cite", "code", "del", "dfn", "em", "i", "ins", "kbd", "label",
    "mark", "q", "s", "samp", "small", "span", "strike", "strong", "sub", "sup", "time", "tt", "u", "var", "wbr",
    "colgroup", "col", "thead", "tbody", "tfoot", "tr", "td", "th",
})  # fmt: skip
_LAYOUT_ATTRIBUTES = frozenset({"colspan", "rowspan"})
_LAYOUT_DROPPED = _SKIPPED | (_VOID - {"br", "hr", "col", "wbr"})
_SPACE_ONLY = re.compile(r"[ \t\n\r\f]*")


class Node:
    __slots__ = ("address_chars", "attrs", "children", "depth", "element_count", "has_block", "index", "parent", "tag")

    def __init__(self, tag: str, attrs: dict[str, str | None], parent: "Node | None", index: int) -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.index = index
        self.depth: int = parent.depth + 1 if parent is not None else 0
        self.address_chars: int = (parent.address_chars if parent is not None else 0) + len(tag) + _ADDRESS_STEP_CHARS
        self.children: list[Node | str] = []
        self.element_count = 0
        self.has_block = False


class HtmlTree(HTMLParser):
    """body 아래의 트리만 만든다. head는 제목만 읽어 metadata로 넘긴다."""

    def __init__(self, guard: LimitGuard) -> None:
        super().__init__(convert_charrefs=True)
        self._guard = guard
        self.body = Node("body", {}, None, 0)
        self._current = self.body
        self._in_body = False
        self._skipped_tag: str | None = None
        self._skipped_depth = 0
        self._title_parts: list[str] | None = None
        self._title_open = False

    @property
    def title(self) -> str | None:
        return " ".join("".join(self._title_parts or ()).split()) or None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipped_tag is not None:
            self._skipped_depth += tag == self._skipped_tag
            return
        if tag in _DOCUMENT_TAGS:
            self._in_body = self._in_body or tag == "body"
            return
        if not self._in_body and tag not in _HEAD_ONLY:
            self._in_body = True
        if self._in_body:
            self._prepare_parents(tag)
            self._push(tag, attrs)
            if tag in _VOID:
                self._leave_current()
        if tag in _SKIPPED:
            self._begin_skip(tag)

    def handle_endtag(self, tag: str) -> None:
        if self._skipped_tag is not None:
            self._end_skip(tag)
            return
        if tag in _VOID or tag in _DOCUMENT_TAGS:
            return
        self._close_nearest(frozenset({tag}), _end_scope(tag))

    def handle_data(self, data: str) -> None:
        if self._title_open and self._title_parts is not None:
            self._title_parts.append(data)
        if self._skipped_tag is not None:
            return
        only_space = _SPACE_ONLY.fullmatch(data) is not None
        if only_space and (not self._in_body or self._current.tag in _TABLE_PARTS):
            return
        self._in_body = True
        self._current.children.append(data)

    def _begin_skip(self, tag: str) -> None:
        self._skipped_tag = tag
        self._skipped_depth = 1
        if tag == "title" and self._title_parts is None:
            self._title_parts = []
            self._title_open = True

    def _end_skip(self, tag: str) -> None:
        if tag != self._skipped_tag:
            return
        self._skipped_depth -= 1
        if self._skipped_depth == 0:
            self._skipped_tag = None
            self._title_open = False
            if self._in_body:
                self._leave_current()

    def _prepare_parents(self, tag: str) -> None:
        if tag in _TABLE_PARTS and tag != "table":
            self._enter_table_part(tag)
        if tag in _CLOSES_PARAGRAPH:
            self._close_nearest(frozenset({"p"}), _PARAGRAPH_SCOPE)
        if tag == "li":
            self._close_nearest(frozenset({"li"}), _LIST_SCOPE)
        elif tag in ("dt", "dd"):
            self._close_nearest(frozenset({"dt", "dd"}), _DEFINITION_SCOPE)
        elif tag == "a":
            self._close_nearest(frozenset({"a"}), _CELL_SCOPE)
        elif tag in HEADINGS and self._current.tag in HEADINGS:
            self._leave_current()

    def _enter_table_part(self, tag: str) -> None:
        part = self._innermost_table_part()
        if part is None:
            return
        parent_level = _TABLE_LEVEL[tag] - 1
        while part.parent is not None and (
            _TABLE_LEVEL[part.tag] > parent_level or part.tag in ("caption", "colgroup")
        ):
            part = part.parent
        self._current = part
        if parent_level >= 1 and part.tag == "table":
            self._push("tbody", [])
        if parent_level == 2 and self._current.tag != "tr":
            self._push("tr", [])

    def _innermost_table_part(self) -> Node | None:
        """표 밖에 홀로 있는 td·tr은 표 부분이 아니므로, 위에 table이 있을 때만 돌려준다."""
        innermost: Node | None = None
        node: Node | None = self._current
        while node is not None:
            if node.tag in _TABLE_PARTS and innermost is None:
                innermost = node
            if node.tag == "table":
                return innermost
            node = node.parent
        return None

    def _push(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._guard.add_records()
        parent = self._current
        if parent.depth >= MAX_DEPTH:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"html 태그 중첩이 상한 {MAX_DEPTH}단계를 넘었다")
        # 같은 속성이 여럿이면 HTML 규칙대로 첫 값을 쓴다.
        kept = {name: value for name, value in reversed(attrs) if name in _KEPT_ATTRIBUTES}
        node = Node(tag, kept, parent, parent.element_count)
        parent.element_count += 1
        parent.children.append(node)
        self._guard.add_expanded(node.address_chars)
        self._current = node
        if tag in BLOCKS:
            _mark_has_block(node)

    def _close_nearest(self, tags: frozenset[str], scope: frozenset[str]) -> None:
        node = self._current
        while node.parent is not None:
            if node.tag in tags:
                self._current = node.parent
                return
            if node.tag in scope:
                return
            node = node.parent

    def _leave_current(self) -> None:
        if self._current.parent is not None:
            self._current = self._current.parent


def _mark_has_block(node: Node) -> None:
    """이미 표시한 조상에서 멈추므로 노드마다 한 번만 표시해 문서 전체에서 선형이다."""
    ancestor: Node | None = node
    while ancestor is not None and not ancestor.has_block:
        ancestor.has_block = True
        ancestor = ancestor.parent


def _end_scope(tag: str) -> frozenset[str]:
    if tag == "table":
        return frozenset()
    if tag in _TABLE_PARTS:
        return frozenset({"table"})
    if tag == "li":
        return _LIST_SCOPE
    if tag in ("dt", "dd"):
        return _DEFINITION_SCOPE
    return _CELL_SCOPE


def layout_html(body: Node) -> str:
    """조판 백엔드에 넘길 UTF-8 html. 스크립트·스타일·외부 주소(src·href·style)를 남기지 않아 변환 중 실행·요청할 것이 없다."""
    parts = ['<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>']
    _write_layout_children(body, parts)
    parts.append("</body></html>")
    return "".join(parts)


def _write_layout_children(node: Node, parts: list[str]) -> None:
    for child in node.children:
        if isinstance(child, str):
            parts.append(escape(child, quote=False))
        elif child.tag in _LAYOUT_DROPPED:
            continue
        elif child.tag in _LAYOUT_TAGS:
            attributes = "".join(
                f' {name}="{escape(value)}"'
                for name, value in child.attrs.items()
                if name in _LAYOUT_ATTRIBUTES and value is not None
            )
            parts.append(f"<{child.tag}{attributes}>")
            if child.tag not in _VOID:
                _write_layout_children(child, parts)
                parts.append(f"</{child.tag}>")
        else:
            _write_layout_children(child, parts)
