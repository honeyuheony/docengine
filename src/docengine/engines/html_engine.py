"""html DOM 트리를 문서 모델로 옮긴다(REQ-ENG-062). 스크립트를 실행하지 않고 src·href를 부르지 않는다.

주소는 `html/body/div2/p0` 꼴의 DOM 번호 경로이고, 블록 사이 글은 `/t번호`, 링크는 `/l번호`를 붙인다.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import decoded_text, flow_canonical, flow_element
from docengine.engines.html_tree import (
    HEADINGS,
    LIST_ITEMS,
    TABLE_CELLS,
    TABLE_SECTIONS,
    HtmlTree,
    Node,
    layout_html,
)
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

ENGINE_NAME = "docengine-html"
ENGINE_VERSION = "1"
_MAX_COLSPAN = 1000  # HTML 표 규칙의 상한
_MAX_ROWSPAN = 65534  # HTML 표 규칙의 상한
#: 작은 태그 몇 개로 병합 칸을 만들어 빈 칸이 메모리를 다 쓰지 않게 문서 전체의 칸 자리 수를 막는다.
#: 측정함(2026-11-06, 글이 든 5열 합성 표): 호출자 최대 RSS가 to_json까지 60만 자리 2,306MiB, 50만 자리 1,944MiB라 TH-61(2GiB) 안에 드는 50만을 둔다.
_MAX_GRID_SLOTS = 500_000
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
#: html의 글자색·크기는 CSS에 있어 읽지 않는데 스키마가 요구한다. 강조·코드 구간에만 run을 두고 이 값을 채운다.
_RUN_COLOR = "#000000"
_RUN_SIZE = 12.0  # 검증 안 됨: 원본을 해석하지 않아 md 엔진과 같은 관례적 본문 크기를 넣었다
_CODE_FONT = "monospace"
_RUN_STYLE = {
    "strong": "bold",
    "b": "bold",
    "em": "italic",
    "i": "italic",
    "u": "underline",
    "s": "strike",
    "code": "code",
}
_LIST_TAGS = frozenset({"ul", "ol", "menu", "dir", "dl"})
_TABLE_NON_CONTENT = frozenset({"caption", "col", "colgroup"})
_SPACE = re.compile(r"[ \t\n\r\f]+")
_PlacedCell = tuple[Node, str, int, int, int, int]
_StrayReader = Callable[[list[Node | str], str], None]


class HtmlEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.HTML})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.guard.add_expanded(len(data))
        tree = HtmlTree(ctx.guard)
        tree.feed(decoded_text(data, ctx))
        tree.close()
        body = _DocumentBuilder(ctx.guard).read_blocks(tree.body.children, address.HTML_BODY, 0)
        canonical = flow_canonical(data, FormatCode.HTML, ENGINE_NAME, ENGINE_VERSION, tuple(body))
        canonical = replace(canonical, metadata=replace(canonical.metadata, title=tree.title))
        # 흐름 보기가 이 형식의 본래 보기라, 시도할 조판 백엔드가 없으면 RENDER_DEGRADED 없이 흐름 보기만 낸다.
        if not layout_backend_available(FormatCode.HTML):
            return canonical
        return with_rendered_pages(canonical, layout_html(tree.body).encode("utf-8"), FormatCode.HTML, ctx)


@dataclass
class _LinkSpan:
    start: int
    end: int
    href: str


@dataclass
class _InlineContent:
    """공백 합치기를 늦춰 둔다. 다음 글이 올 때만 공백을 내므로 맨 앞뒤의 공백이 글에 들어가지 않는다."""

    keep_space: bool = False
    pieces: list[str] = field(default_factory=list)
    length: int = 0
    runs: list[TextRun] = field(default_factory=list)
    links: list[_LinkSpan] = field(default_factory=list)
    pictures: list[Element] = field(default_factory=list)
    active_styles: Counter[str] = field(default_factory=Counter)
    _pending_gap: str = ""

    def add_text(self, raw: str) -> None:
        if self.keep_space:
            self._append(raw.removeprefix("\n") if self.length == 0 else raw)
            return
        collapsed = _SPACE.sub(" ", raw)
        core = collapsed.strip(" ")
        if collapsed.startswith(" "):
            self._note_space()
        if core:
            self._flush_gap()
            self._append(core)
            if collapsed.endswith(" "):
                self._note_space()

    def add_break(self) -> None:
        if self.keep_space:
            self._append("\n")
            return
        self._pending_gap = self._pending_gap.strip(" ") + "\n"

    def _note_space(self) -> None:
        self._pending_gap = self._pending_gap or " "

    def _flush_gap(self) -> None:
        gap, self._pending_gap = self._pending_gap, ""
        if gap and self.length:
            self.pieces.append(gap)
            self.length += len(gap)

    def _append(self, added: str) -> None:
        if not added:
            return
        start, end = self.length, self.length + len(added)
        self.pieces.append(added)
        self.length = end
        styles = self.active_styles
        if not any(styles.values()):
            return
        self.runs.append(
            TextRun(
                start=start,
                end=end,
                bold=styles["bold"] > 0,
                italic=styles["italic"] > 0,
                underline=styles["underline"] > 0,
                strike=styles["strike"] > 0,
                color=_RUN_COLOR,
                font_name=_CODE_FONT if styles["code"] else "",
                size=_RUN_SIZE,
            )
        )


class _DocumentBuilder:
    def __init__(self, guard: LimitGuard) -> None:
        self._guard = guard
        self._grid_slots = 0
        self._enclosing_cell: str | None = None

    def read_blocks(self, children: Iterable[Node | str], parent_address: str, list_depth: int) -> list[Element]:
        """인라인이 이어진 구간은 문단 하나가 되고, 그 번호는 구간 앞의 요소 수라 글 노드와 주석에 흔들리지 않는다."""
        blocks: list[Element] = []
        pending: list[Node | str] = []
        pending_number = 0
        next_number = 0
        item_number = 0
        for child in children:
            if isinstance(child, str) or not child.has_block:
                if not pending:
                    pending_number = next_number
                pending.append(child)
                if isinstance(child, Node):
                    next_number = child.index + 1
                continue
            blocks += self._inline_fragment(pending, address.html_text(parent_address, pending_number))
            pending = []
            next_number = child.index + 1
            child_address = address.html_element(parent_address, child.tag, child.index)
            if child.tag in LIST_ITEMS:
                blocks.append(self._list_item(child, child_address, list_depth, item_number))
                item_number += 1
            else:
                blocks += self._block(child, child_address, list_depth)
        blocks += self._inline_fragment(pending, address.html_text(parent_address, pending_number))
        return blocks

    def _block(self, node: Node, node_address: str, list_depth: int) -> list[Element]:
        tag = node.tag
        if tag in HEADINGS:
            info = HeadingInfo(int(tag[1]), HeadingSource.PARAGRAPH_STYLE)
            return [_text_element(Kind.HEADING, node.children, node_address, heading=info)]
        if tag in ("p", "summary", "caption", "figcaption"):
            kind = Kind.PARAGRAPH if tag in ("p", "summary") else Kind.CAPTION
            element = _text_element(kind, node.children, node_address)
            return [element] if element.text or element.children else []
        if tag == "pre":
            return [_text_element(Kind.CODE_BLOCK, node.children, node_address, keep_space=True)]
        if tag in _LIST_TAGS:
            items = self.read_blocks(node.children, node_address, list_depth)
            return [flow_element(node_address, Kind.LIST, children=tuple(items))] if items else []
        if tag == "table":
            return self._table(node, node_address, list_depth)
        if tag == "blockquote":
            quoted = self.read_blocks(node.children, node_address, list_depth)
            return [flow_element(node_address, Kind.QUOTE, children=tuple(quoted))] if quoted else []
        if tag == "hr":
            # 주제 구분선은 Kind에 대응이 없고 글도 없어 요소로 두지 않는다.
            return []
        inner = self.read_blocks(node.children, node_address, list_depth)
        href = node.attrs.get("href") if tag == "a" else None
        if href:
            link_text = _SPACE.sub(" ", " ".join(_own_text(inner))).strip(" ")
            return [*inner, flow_element(address.html_link(node_address, 0), Kind.LINK, link_text or None, href=href)]
        return inner

    def _list_item(self, node: Node, item_address: str, list_depth: int, item_number: int) -> Element:
        if node.tag == "li" and node.parent is not None and node.parent.tag == "ol":
            info = ListItemInfo(f"{item_number + 1}.", list_depth, MarkerType.NUMBER)
        else:
            info = ListItemInfo("-", list_depth, MarkerType.BULLET)
        leading, rest = _split_leading_inline(node.children)
        content = _read_inline(leading, item_address)
        nested = self.read_blocks(rest, item_address, list_depth + 1)
        return _content_element(Kind.LIST_ITEM, content, item_address, tuple(nested), list_item=info)

    def _table(self, node: Node, table_address: str, list_depth: int) -> list[Element]:
        rows: list[tuple[Node, str]] = []
        outside_grid: list[Element] = []
        captions: list[Element] = []

        def read_strays(strays: list[Node | str], owner_address: str) -> None:
            nonlocal outside_grid
            outside_grid += self.read_blocks(strays, owner_address, list_depth)

        strays: list[Node | str] = []
        for child in node.children:
            if isinstance(child, str):
                strays.append(child)
                continue
            child_address = address.html_element(table_address, child.tag, child.index)
            if child.tag == "tr":
                rows.append((child, child_address))
            elif child.tag in TABLE_SECTIONS:
                section_strays = [c for c in child.children if isinstance(c, str) or c.tag != "tr"]
                read_strays(section_strays, child_address)
                rows += [
                    (row, address.html_element(child_address, row.tag, row.index))
                    for row in child.children
                    if isinstance(row, Node) and row.tag == "tr"
                ]
            elif child.tag == "caption":
                captions += self._block(child, child_address, list_depth)
            elif child.tag not in _TABLE_NON_CONTENT:
                strays.append(child)
        read_strays(strays, table_address)

        placed, taken, col_count = self._place_cells(rows, read_strays)
        row_count = len(rows)
        if not placed:
            return [*outside_grid, *captions]
        cells = [
            self._cell(cell, cell_address, row, col, row_span, col_span, list_depth)
            for cell, cell_address, row, col, row_span, col_span in placed
        ]
        cells += self._filler_cells(table_address, taken, row_count, col_count)
        cells.sort(key=_grid_position)
        info = TableInfo(rows=row_count, cols=col_count)
        table = flow_element(
            table_address, Kind.TABLE, children=tuple(cells), table=info, parent_cell=self._enclosing_cell
        )
        return [*outside_grid, *captions, table]

    def _place_cells(
        self, rows: Sequence[tuple[Node, str]], read_strays: _StrayReader
    ) -> tuple[list[_PlacedCell], set[tuple[int, int]], int]:
        taken: set[tuple[int, int]] = set()
        placed: list[_PlacedCell] = []
        row_count = len(rows)
        col_count = 0
        for row, (row_node, row_address) in enumerate(rows):
            read_strays([c for c in row_node.children if isinstance(c, str) or c.tag not in TABLE_CELLS], row_address)
            col = 0
            for cell in row_node.children:
                if isinstance(cell, str) or cell.tag not in TABLE_CELLS:
                    continue
                while (row, col) in taken:
                    col += 1
                row_span = _row_span(cell.attrs.get("rowspan"), row_count - row)
                col_span = _free_col_span(_col_span(cell.attrs.get("colspan")), row, col, taken)
                self._count_grid_slots(row_span * col_span)
                taken.update((r, c) for r in range(row, row + row_span) for c in range(col, col + col_span))
                placed.append(
                    (cell, address.html_element(row_address, cell.tag, cell.index), row, col, row_span, col_span)
                )
                col_count = max(col_count, col + col_span)
                col += col_span
        return placed, taken, col_count

    def _filler_cells(
        self, table_address: str, taken: set[tuple[int, int]], row_count: int, col_count: int
    ) -> list[Element]:
        """병합이 차지하지 않은 빈 자리를 채워 격자 불변식을 지킨다. 주소는 격자 위치로 정한다."""
        empty = row_count * col_count - len(taken)
        self._count_grid_slots(empty)
        # 채움 칸 id는 표 주소(조상 태그 이름의 사슬)로 시작하므로, 빈 자리마다 그 주소가 복제된다.
        self._guard.grids.add_text(empty * len(table_address), "html 표의 채움 칸")
        fillers: list[Element] = []
        for row in range(row_count):
            for col in range(col_count):
                if (row, col) not in taken:
                    self._guard.add_records()
                    info = CellInfo(row, col, 1, 1, False, _NO_BORDERS)
                    filler_address = address.html_text(table_address, row * col_count + col)
                    fillers.append(flow_element(filler_address, Kind.TABLE_CELL, cell=info))
        return fillers

    def _count_grid_slots(self, added: int) -> None:
        self._grid_slots += added
        if self._grid_slots > _MAX_GRID_SLOTS:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"html 표의 칸 자리 수가 문서 상한 {_MAX_GRID_SLOTS}개를 넘었다")

    def _cell(
        self, node: Node, cell_address: str, row: int, col: int, row_span: int, col_span: int, list_depth: int
    ) -> Element:
        info = CellInfo(row, col, row_span, col_span, node.tag == "th", _NO_BORDERS)
        leading, rest = _split_leading_inline(node.children)
        content = _read_inline(leading, cell_address)
        outer_cell = self._enclosing_cell
        self._enclosing_cell = cell_address
        nested = self.read_blocks(rest, cell_address, list_depth)
        self._enclosing_cell = outer_cell
        return _content_element(Kind.TABLE_CELL, content, cell_address, tuple(nested), cell=info)

    def _inline_fragment(self, nodes: Sequence[Node | str], fragment_address: str) -> list[Element]:
        content = _read_inline(nodes, fragment_address)
        if content.length:
            return [_content_element(Kind.PARAGRAPH, content, fragment_address, ())]
        return [*content.pictures, *_link_elements(content, fragment_address)]


def _grid_position(cell: Element) -> tuple[int, int]:
    if cell.cell is None:
        raise ValueError(f"표 칸 {cell.id}에 칸 정보가 없다")
    return cell.cell.row, cell.cell.col


def _own_text(elements: Iterable[Element]) -> list[str]:
    parts: list[str] = []
    for element in elements:
        if element.text and element.kind not in (Kind.LINK, Kind.PICTURE):
            parts.append(element.text)
        parts += _own_text(element.children)
    return parts


def _split_leading_inline(children: Sequence[Node | str]) -> tuple[Sequence[Node | str], Sequence[Node | str]]:
    """목록 항목과 칸에서 첫 블록 앞의 인라인만 자기 글이다. 뒤의 글은 차례를 지키려고 따로 읽는다."""
    for position, child in enumerate(children):
        if isinstance(child, Node) and child.has_block:
            return children[:position], children[position:]
    return children, ()


def _span_value(raw: str | None) -> int | None:
    try:
        return int((raw or "").strip())
    except ValueError:
        return None


def _col_span(raw: str | None) -> int:
    value = _span_value(raw)
    return min(value, _MAX_COLSPAN) if value is not None and value >= 1 else 1


def _row_span(raw: str | None, rows_left: int) -> int:
    """rowspan=0은 표 끝까지이고, 숫자가 아니거나 음수이면 1이다."""
    value = _span_value(raw)
    if value == 0:
        return rows_left
    return min(value, _MAX_ROWSPAN, rows_left) if value is not None and value >= 1 else 1


def _free_col_span(wanted: int, row: int, col: int, taken: set[tuple[int, int]]) -> int:
    """위 행의 rowspan과 겹치면 겹치기 전까지만 차지한다. 격자에는 겹친 자리가 있으면 안 된다."""
    for span in range(1, wanted):
        if (row, col + span) in taken:
            return span
    return wanted


def _read_inline(nodes: Iterable[Node | str], owner_address: str, keep_space: bool = False) -> _InlineContent:
    content = _InlineContent(keep_space=keep_space)
    _walk_inline(nodes, owner_address, content)
    return content


def _walk_inline(nodes: Iterable[Node | str], base_address: str, content: _InlineContent) -> None:
    for node in nodes:
        if isinstance(node, str):
            content.add_text(node)
            continue
        node_address = address.html_element(base_address, node.tag, node.index)
        if node.tag == "br":
            content.add_break()
        elif node.tag == "img":
            alt = _SPACE.sub(" ", node.attrs.get("alt") or "").strip(" ")
            content.pictures.append(flow_element(node_address, Kind.PICTURE, alt or None))
        elif node.tag == "a" and node.attrs.get("href"):
            start = content.length
            _walk_inline(node.children, node_address, content)
            content.links.append(_LinkSpan(start, content.length, str(node.attrs["href"])))
        else:
            style = _RUN_STYLE.get(node.tag)
            if style:
                content.active_styles[style] += 1
            _walk_inline(node.children, node_address, content)
            if style:
                content.active_styles[style] -= 1


def _link_elements(content: _InlineContent, owner_address: str) -> tuple[Element, ...]:
    text = "".join(content.pieces)
    return tuple(
        flow_element(
            address.html_link(owner_address, number),
            Kind.LINK,
            text[link.start : link.end].strip() or None,
            href=link.href,
        )
        for number, link in enumerate(content.links)
    )


def _content_element(
    kind: Kind, content: _InlineContent, element_address: str, nested: tuple[Element, ...], **fields: object
) -> Element:
    children = (*_link_elements(content, element_address), *content.pictures, *nested)
    text = "".join(content.pieces) or None
    return flow_element(element_address, kind, text, runs=tuple(content.runs), children=children, **fields)


def _text_element(
    kind: Kind, nodes: Iterable[Node | str], element_address: str, keep_space: bool = False, **fields: object
) -> Element:
    content = _read_inline(nodes, element_address, keep_space)
    return _content_element(kind, content, element_address, (), **fields)
