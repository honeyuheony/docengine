"""md를 CommonMark와 GFM 표로 읽어 문서 모델로 옮긴다(REQ-ENG-063). 외부 자원은 읽지 않는다.

주소는 최상위 블록이 줄 범위, 중첩 블록이 줄 범위 뒤에 자식 번호 경로이다(`L3-L3/0/1`, 칸 `/r0c1`, 링크 `/l0`).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from html import escape
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.token import Token

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import decoded_text, flow_canonical, flow_element
from docengine.engines.html_tree import HtmlTree, layout_html
from docengine.engines.limits import LimitGuard
from docengine.engines.render import layout_backend_available, with_rendered_pages
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    Border,
    Borders,
    Canonical,
    CellInfo,
    Element,
    FormatCode,
    HeadingInfo,
    HeadingSource,
    Kind,
    ListItemInfo,
    MarkerType,
    TableInfo,
    TextRun,
    address,
)

ENGINE_NAME = "docengine-md"
ENGINE_VERSION = "1"
#: markdown-it은 이 깊이를 넘는 블록을 알리지 않고 버린다. 기본값 20은 목록 9겹이라 넓혔다.
#: 검증 안 됨: 말뭉치에서 측정하지 않은 값. 이 깊이에서 재귀 한도에 닿지 않는지만 시험으로 확인한다.
MAX_NESTING = 64
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
#: md에는 글자색·크기가 없는데 스키마가 요구한다. 강조·코드 구간에만 run을 두고 이 값을 채운다.
_RUN_COLOR = "#000000"
_RUN_SIZE = 12.0  # 검증 안 됨: 원본에 없는 값이라 관례적인 본문 크기를 넣었다
_CODE_FONT = "monospace"


class MdEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.MD})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.guard.add_expanded(len(data))
        parser = MarkdownIt("commonmark", {"maxNesting": MAX_NESTING}).enable("table")
        try:
            tokens = parser.parse(decoded_text(data, ctx))
            _refuse_dropped_nesting(tokens)
            body, _ = _read_blocks(tokens, 0, None, None, 0, ctx.guard)
        except RecursionError as error:
            # 그림 대체 글처럼 깊이 상한이 닿지 않는 인라인 중첩이 여기로 온다.
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, "md 중첩이 너무 깊어 읽지 못했다") from error
        canonical = flow_canonical(data, FormatCode.MD, ENGINE_NAME, ENGINE_VERSION, tuple(body))
        # 흐름 보기가 이 형식의 본래 보기라, 시도할 조판 백엔드가 없으면 RENDER_DEGRADED 없이 흐름 보기만 낸다.
        if not layout_backend_available(FormatCode.MD):
            return canonical
        source = _layout_source(parser, tokens, ctx.guard)
        return with_rendered_pages(canonical, source, FormatCode.MD, ctx, extension=".html")


def _layout_source(parser: MarkdownIt, tokens: Sequence[Token], guard: LimitGuard) -> bytes:
    """원본 html은 글로, 그림은 대체 글로 렌더링해 문서 모델 글과 맞추고, html 엔진과 같은 허용 태그로 다시 쓴다."""
    parser.add_render_rule("html_block", _escaped_block)
    parser.add_render_rule("html_inline", _nothing)
    parser.add_render_rule("image", _alt_text)
    # 문서 모델을 읽으며 센 기록 수에 다시 더하지 않도록 같은 상한의 새 감시기로 센다.
    tree = HtmlTree(LimitGuard(guard.limits))
    tree.feed(parser.renderer.render(tokens, parser.options, {}))
    tree.close()
    return layout_html(tree.body).encode("utf-8")


def _escaped_block(renderer: Any, tokens: Sequence[Token], index: int, options: Any, env: Any) -> str:
    return f"<pre>{escape(tokens[index].content, quote=False)}</pre>"


def _nothing(renderer: Any, tokens: Sequence[Token], index: int, options: Any, env: Any) -> str:
    return ""


def _alt_text(renderer: Any, tokens: Sequence[Token], index: int, options: Any, env: Any) -> str:
    return escape(_plain_text(tokens[index].children or ()), quote=False)


def _refuse_dropped_nesting(tokens: Sequence[Token]) -> None:
    for token in tokens:
        if token.type in ("blockquote_open", "list_item_open") and token.level + 1 >= MAX_NESTING:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"md 블록 중첩이 상한 {MAX_NESTING}단계에 닿았다")


def _read_blocks(
    tokens: Sequence[Token],
    start: int,
    close_type: str | None,
    parent_path: tuple[str, ...] | None,
    list_depth: int,
    guard: LimitGuard,
) -> tuple[list[Element], int]:
    """start부터 close_type 토큰까지 읽어 요소들과 그 다음 위치를 돌려준다. 최상위는 parent_path가 None이다."""
    blocks: list[Element] = []
    index = start
    while index < len(tokens):
        token = tokens[index]
        if token.type == close_type:
            return blocks, index + 1
        path = () if parent_path is None else (*parent_path, str(len(blocks)))
        element, index = _read_block(tokens, index, path, list_depth, guard)
        if element is not None:
            guard.add_records()
            blocks.append(element)
    return blocks, index


def _read_block(
    tokens: Sequence[Token], index: int, path: tuple[str, ...], list_depth: int, guard: LimitGuard
) -> tuple[Element | None, int]:
    token = tokens[index]
    match token.type:
        case "heading_open":
            info = HeadingInfo(int(token.tag[1]), HeadingSource.PARAGRAPH_STYLE)
            return _text_block(token, tokens[index + 1], path, Kind.HEADING, heading=info), index + 3
        case "paragraph_open":
            return _text_block(token, tokens[index + 1], path, Kind.PARAGRAPH), index + 3
        case "fence" | "code_block":
            return flow_element(_address(token, path), Kind.CODE_BLOCK, token.content), index + 1
        case "html_block":
            # 원문을 글로만 둔다. 실행하거나 렌더링하지 않고, Kind에 대응이 없어 포함 개체로 둔다.
            return flow_element(_address(token, path), Kind.EMBEDDED_OBJECT, token.content), index + 1
        case "blockquote_open":
            children, after = _read_blocks(tokens, index + 1, "blockquote_close", path, list_depth, guard)
            return flow_element(_address(token, path), Kind.QUOTE, children=tuple(children)), after
        case "bullet_list_open" | "ordered_list_open":
            close_type = token.type.replace("open", "close")
            children, after = _read_blocks(tokens, index + 1, close_type, path, list_depth + 1, guard)
            return flow_element(_address(token, path), Kind.LIST, children=tuple(children)), after
        case "list_item_open":
            children, after = _read_blocks(tokens, index + 1, "list_item_close", path, list_depth, guard)
            info_item = _list_item_info(token, list_depth - 1)
            return flow_element(
                _address(token, path), Kind.LIST_ITEM, children=tuple(children), list_item=info_item
            ), after
        case "table_open":
            return _read_table(tokens, index, path, guard)
        case _:
            # 주제 구분선은 Kind에 대응이 없고 글도 없어 요소로 두지 않는다.
            return None, index + 1


def _lines(token: Token) -> tuple[int, int]:
    if token.map is None:
        raise ValueError(f"블록 토큰 {token.type}에 줄 범위가 없다")
    first_line = token.map[0] + 1
    return first_line, max(first_line, token.map[1])


def _address(token: Token, path: tuple[str, ...]) -> str:
    return address.line_block(*_lines(token), path)


def _list_item_info(token: Token, depth: int) -> ListItemInfo:
    if token.info:
        return ListItemInfo(f"{token.info}{token.markup}", depth, MarkerType.NUMBER)
    return ListItemInfo(token.markup, depth, MarkerType.BULLET)


def _read_table(tokens: Sequence[Token], index: int, path: tuple[str, ...], guard: LimitGuard) -> tuple[Element, int]:
    table = tokens[index]
    rows: list[list[tuple[Token, bool]]] = []
    position = index + 1
    while tokens[position].type != "table_close":
        current = tokens[position]
        if current.type == "tr_open":
            rows.append([])
        elif current.type in ("th_open", "td_open"):
            rows[-1].append((tokens[position + 1], current.type == "th_open"))
        position += 1
    guard.add_records(sum(map(len, rows)))
    first_line, last_line = _lines(table)
    cells = tuple(
        _cell_element(inline, address.line_block(first_line, last_line, (*path, f"r{row}c{col}")), row, col, header)
        for row, row_cells in enumerate(rows)
        for col, (inline, header) in enumerate(row_cells)
    )
    info = TableInfo(rows=len(rows), cols=len(rows[0]))
    return flow_element(_address(table, path), Kind.TABLE, children=cells, table=info), position + 1


def _cell_element(inline: Token, cell_address: str, row: int, col: int, header: bool) -> Element:
    content = _read_inline(inline)
    return flow_element(
        cell_address,
        Kind.TABLE_CELL,
        content.text,
        runs=tuple(content.runs),
        children=_link_elements(content, cell_address),
        cell=CellInfo(row=row, col=col, row_span=1, col_span=1, header=header, borders=_NO_BORDERS),
    )


def _text_block(block: Token, inline: Token, path: tuple[str, ...], kind: Kind, **fields: object) -> Element:
    block_address = _address(block, path)
    content = _read_inline(inline)
    children = _link_elements(content, block_address)
    return flow_element(block_address, kind, content.text, runs=tuple(content.runs), children=children, **fields)


@dataclass
class _LinkSpan:
    start: int
    end: int
    href: str


@dataclass
class _InlineContent:
    pieces: list[str] = field(default_factory=list)
    length: int = 0
    runs: list[TextRun] = field(default_factory=list)
    links: list[_LinkSpan] = field(default_factory=list)
    italic_depth: int = 0
    bold_depth: int = 0

    def append(self, added: str, code: bool = False) -> None:
        start, end = self.length, self.length + len(added)
        self.pieces.append(added)
        self.length = end
        if not added or not (code or self.italic_depth or self.bold_depth):
            return
        run = TextRun(
            start=start,
            end=end,
            bold=self.bold_depth > 0,
            italic=self.italic_depth > 0,
            underline=False,
            strike=False,
            color=_RUN_COLOR,
            font_name=_CODE_FONT if code else "",
            size=_RUN_SIZE,
        )
        self.runs.append(run)

    @property
    def text(self) -> str:
        return "".join(self.pieces)


def _read_inline(inline: Token) -> _InlineContent:
    content = _InlineContent()
    open_links: list[tuple[int, str]] = []
    for token in inline.children or ():
        match token.type:
            case "softbreak" | "hardbreak":
                content.append("\n")
            case "code_inline":
                content.append(token.content, code=True)
            case "image":
                content.append(_plain_text(token.children or ()))
            case "html_inline":
                # 태그만 빠지고 태그 사이 글은 text 토큰으로 따로 온다.
                pass
            case "em_open":
                content.italic_depth += 1
            case "em_close":
                content.italic_depth -= 1
            case "strong_open":
                content.bold_depth += 1
            case "strong_close":
                content.bold_depth -= 1
            case "link_open":
                open_links.append((content.length, str(token.attrGet("href") or "")))
            case "link_close":
                link_start, href = open_links.pop()
                content.links.append(_LinkSpan(link_start, content.length, href))
            case _:
                content.append(token.content)
    return content


def _plain_text(tokens: Sequence[Token]) -> str:
    pieces: list[str] = []
    for token in tokens:
        if token.type in ("softbreak", "hardbreak"):
            pieces.append("\n")
        elif token.type == "image":
            pieces.append(_plain_text(token.children or ()))
        elif token.type != "html_inline":
            pieces.append(token.content)
    return "".join(pieces)


def _link_elements(content: _InlineContent, owner_address: str) -> tuple[Element, ...]:
    text = content.text
    return tuple(
        flow_element(f"{owner_address}/l{number}", Kind.LINK, text[link.start : link.end], href=link.href)
        for number, link in enumerate(content.links)
    )
