"""정본 → 공통 규격 md(docs/spec/markdown.md). 정본만 입력으로 받는다(REQ-MOD-002)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from html import escape as html_escape
from typing import Literal

from docengine.model import (
    Canonical,
    Element,
    FormatCode,
    HeadingSource,
    Image,
    Kind,
    MarkerType,
    Method,
    iter_all_elements,
    iter_draw_items,
)
from docengine.model.grid import GridBudget, check_table_grids

TableStyle = Literal["auto", "flatten"]
DescribePicture = Callable[[Element], str]
_FURNITURE_KINDS = frozenset({Kind.HEADER, Kind.FOOTER, Kind.PAGE_NUMBER, Kind.MASTER_PAGE})
_MAX_HEADING_MARKS = 6
#: 제목 줄 하나로 내는 제목 상자의 글 있는 줄 수 상한. hwp 엔진의 제목 상자 기준(engines.hwp.headings.MAX_BOX_PARAGRAPHS)과 같다.
_MAX_TITLE_BOX_LINES = 3
_IMAGE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/bmp": "bmp"}
_IMAGE_EXTENSIONS |= {"image/svg+xml": "svg", "image/webp": "webp", "image/tiff": "tiff"}
_INLINE_SPECIAL = re.compile(
    r"[\\`*\[\]]|(?<![0-9A-Za-z가-힣])_|_(?![0-9A-Za-z가-힣])|<(?=[A-Za-z/!?])|&(?=#?[0-9A-Za-z]+;)"
)
_BLOCK_START = re.compile(r"^( {0,3})(#{1,6}(?=\s|$)|>|[-+*](?=\s|$)|\d{1,9}[.)](?=\s|$)|~~~|---+\s*$|===+\s*$)")
#: 균등 배분으로 벌어진 낱글자 한글(「신 청 서」). 셋 이상 이어질 때만 붙인다. 검증 안 됨: 두 글자는 진짜 낱말일 수 있어 뺐다.
_SPREAD_HANGUL = re.compile(r"(?<![가-힣])[가-힣](?: [가-힣]){2,}(?![가-힣])")


@dataclass(frozen=True)
class Options:
    furniture: bool = False
    anchors: bool = False
    comments: bool = False
    table_style: TableStyle = "auto"
    forms: Literal["table", "kv"] = "table"
    describe_picture: DescribePicture | None = None


@dataclass
class Block:
    """md 한 덩이. 청크가 그대로 다시 쓴다."""

    kind: str
    text: str
    element_ids: tuple[str, ...]
    heading_level: int | None = None
    heading_text: str = ""
    #: 목록 줄이면 원래 깊이와 부연 여부. 이어진 목록 묶음에서 들여쓰기를 정한다.
    list_depth: int | None = None
    annotation: bool = False
    table: Element | None = None


@dataclass
class _Walk:
    canonical: Canonical
    options: Options
    heading_marks: dict[int, int]
    picture_refs: dict[str, tuple[str, str]]
    note_numbers: dict[str, int]
    notes_of: dict[str, list[int]]
    grids: GridBudget
    blocks: list[Block] = field(default_factory=list)


def _escaped_block_start(match: re.Match[str]) -> str:
    start = match.group(2)
    # 「1.」은 숫자가 아니라 구분 기호를 이스케이프해야 글로 읽힌다.
    if start[0].isdigit():
        return f"{match.group(1)}{start[:-1]}\\{start[-1]}"
    return f"{match.group(1)}\\{start}"


def _without_indents(text: str) -> str:
    """빈 줄 뒤의 들여쓴 줄은 md에서 코드 블록이 되므로 빈 줄과 줄 앞 공백을 뺀다."""
    lines = [line.lstrip(" \t") for line in text.split("\n")]
    return "\n".join(line for number, line in enumerate(lines) if line or number == 0)


def _escaped_characters(text: str) -> str:
    return _INLINE_SPECIAL.sub(lambda m: "\\" + m.group(), text)


def _as_block_text(escaped: str) -> str:
    return "  \n".join(_BLOCK_START.sub(_escaped_block_start, line) for line in escaped.split("\n"))


def escape_inline(text: str) -> str:
    return _as_block_text(_escaped_characters(_without_indents(text)))


def _normalized(canonical: Canonical, text: str) -> str:
    if canonical.metadata.format is not FormatCode.PDF:
        return text
    return _SPREAD_HANGUL.sub(lambda m: m.group().replace(" ", ""), text)


def _note_marks(walk: _Walk, element: Element) -> str:
    numbers = [walk.note_numbers[ref.note] for ref in element.note_refs if ref.note in walk.note_numbers]
    numbers += walk.notes_of.get(element.id, [])
    return "".join(f"[^{number}]" for number in dict.fromkeys(numbers))


def _with_links(walk: _Walk, element: Element, plain: str) -> str:
    """부모 글 안의 링크 글을 [글](주소)로 바꾼다. 차례대로 찾고 못 찾으면 그대로 둔다."""
    plain = _without_indents(plain)
    parts: list[str] = []
    cursor = 0
    for child in element.children:
        if child.kind is Kind.LINK and child.text and child.href:
            found = plain.find(child.text, cursor)
            if found >= 0:
                parts.append(_escaped_characters(plain[cursor:found]))
                parts.append(f"[{_escaped_characters(child.text)}]({_safe_url(child.href)})")
                cursor = found + len(child.text)
    parts.append(_escaped_characters(plain[cursor:]))
    return _as_block_text("".join(parts))


def _safe_url(url: str) -> str:
    return url.replace(" ", "%20").replace(")", "%29").replace("(", "%28")


def _inline(walk: _Walk, element: Element) -> str:
    # 앞 공백을 먼저 떼야 블록 표지처럼 보이는 글(「2.」, 「-」)을 이스케이프한다.
    plain = _normalized(walk.canonical, element.text or "").lstrip()
    return _with_links(walk, element, plain) + _note_marks(walk, element)


def _add(walk: _Walk, kind: str, text: str, ids: Sequence[str], **fields: object) -> None:
    walk.blocks.append(Block(kind, text, tuple(ids), **fields))  # type: ignore[arg-type]


def _marked_text(walk: _Walk, element: Element) -> str:
    """번호·표지가 글에 없으면(자동 번호) 앞에 붙인다."""
    body = _inline(walk, element)
    marker = element.numbering.marker if element.numbering else element.list_item.marker if element.list_item else None
    plain = (element.text or "").lstrip()
    if marker == "-" and plain.startswith("-"):
        # 친 「-」는 목록 표지 자체이므로 `- \\- 글`로 겹쳐 쓰지 않는다.
        # 표지를 뗀 뒤 첫 줄 앞에 드러난 「2019.」 같은 글도 블록 표지로 읽히지 않게 한다.
        return _BLOCK_START.sub(_escaped_block_start, re.sub(r"^\\?-\s*", "", body.lstrip()))
    if marker is None or marker == "-" or plain.startswith(marker):
        return body.lstrip()
    return f"{escape_inline(marker)} {body.lstrip()}"


def _heading(walk: _Walk, element: Element, text: str | None = None, ids: Sequence[str] | None = None) -> None:
    """text·ids를 주면 그 글과 요소들로 제목 줄 하나를 낸다(제목 상자)."""
    text = _marked_text(walk, element) if text is None else text
    if not text.strip():
        return
    ids = [element.id] if ids is None else ids
    level = element.heading.level if element.heading else 1
    marks = walk.heading_marks[level]
    plain = (element.text or "").strip()
    if marks > _MAX_HEADING_MARKS:
        # 굵게 표시 안쪽 끝에 공백이 있으면 CommonMark가 굵게로 읽지 않고 `*`를 글자로 남긴다.
        _add(walk, "paragraph", f"**{text.strip()}**", ids, heading_level=marks, heading_text=plain)
    else:
        rendered = f"{'#' * marks} {text.replace('  \n', ' ')}"
        _add(walk, "heading", rendered, ids, heading_level=marks, heading_text=plain)


def _paragraph(walk: _Walk, element: Element) -> None:
    if not (element.text or "").strip():
        _walk_children(walk, element)
        return
    item = element.list_item
    number = element.numbering
    if item is not None or number is not None:
        depth = item.depth if item else number.depth if number else 0
        annotation = item is not None and item.marker_type is MarkerType.ANNOTATION
        text = "- " + _marked_text(walk, element).replace("  \n", "  \n  ")
        _add(walk, "list", text, [element.id], list_depth=depth, annotation=annotation)
    else:
        _add(walk, "paragraph", _inline(walk, element).lstrip(), [element.id])
    _walk_children(walk, element)


def _list_item(walk: _Walk, element: Element, depth_base: int) -> None:
    info = element.list_item
    depth = info.depth if info else depth_base
    annotation = info is not None and info.marker_type is MarkerType.ANNOTATION
    first = element if element.text else next((c for c in element.children if c.kind is Kind.PARAGRAPH), None)
    ids = [element.id] + ([first.id] if first is not None and first is not element else [])
    body = _inline(walk, first).lstrip() if first is not None else ""
    marker = info.marker if info and info.marker != "-" else ""
    head = f"{escape_inline(marker)} " if marker else ""
    text = f"- {head}{body}".rstrip().replace("  \n", "  \n  ")
    _add(walk, "list", text, ids, list_depth=depth, annotation=annotation)
    for child in element.children:
        if child is not first and not (first is not None and child.kind is Kind.LINK):
            _element(walk, child)
    if first is not None and first is not element:
        _walk_children(walk, first)


def _fenced(text: str, info: str = "") -> str:
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}{info}\n{text.rstrip(chr(10))}\n{fence}"


def _with_drawn_marker(element: Element) -> str:
    """표 칸 안 문단의 글. 자동 번호·글머리표처럼 글에 없이 그려진 표지를 앞에 붙인다."""
    text = element.text or ""
    marker = element.numbering.marker if element.numbering else element.list_item.marker if element.list_item else None
    if marker is None or marker == "-" or text.lstrip().startswith(marker):
        return text
    return f"{marker} {text}"


def _cell_blocks(cell: Element) -> tuple[list[str], bool]:
    """칸 글 조각과 블록 구조 여부. 문단이 둘 이상이거나 문단 아닌 자식이 있으면 블록 구조다."""
    texts = [cell.text] if cell.text else []
    structured = False
    for child in cell.children:
        if child.kind is Kind.PARAGRAPH and not child.children:
            if child.text:
                texts.append(_with_drawn_marker(child))
        else:
            structured = True
            texts.extend(_with_drawn_marker(e) for e in _descendants([child]) if e.text and e.kind is not Kind.FORMULA)
    return texts, structured or len(texts) > 1


def _descendants(elements: Iterable[Element]) -> Iterator[Element]:
    for element in elements:
        yield element
        yield from _descendants(element.children)


def _gfm_cell(text: str) -> str:
    # 칸 안에서는 블록 표지가 뜻이 없어 글자만 이스케이프한다.
    return _escaped_characters(_without_indents(text)).replace("|", "\\|").replace("\n", "<br>")


def _gfm_table(rows: Sequence[Sequence[str]]) -> str:
    width = max(map(len, rows))
    lines = []
    for number, row in enumerate(rows):
        cells = [*row, *[""] * (width - len(row))]
        lines.append("| " + " | ".join(cells) + " |")
        if number == 0:
            lines.append("|" + " --- |" * width)
    return "\n".join(lines)


def table_cells(table: Element) -> list[Element]:
    return [c for c in table.children if c.cell is not None]


def _plain_grid(table: Element) -> list[list[str]] | None:
    """병합·칸 안 블록이 없으면 행렬. 있으면 None."""
    rows: dict[int, dict[int, str]] = {}
    for cell in table_cells(table):
        assert cell.cell is not None
        texts, structured = _cell_blocks(cell)
        if structured or cell.cell.row_span > 1 or cell.cell.col_span > 1:
            return None
        rows.setdefault(cell.cell.row, {})[cell.cell.col] = _gfm_cell(" ".join(texts))
    if not rows:
        return None
    cols = table.table.cols if table.table else 1 + max(c for row in rows.values() for c in row)
    return [[rows[row].get(col, "") for col in range(cols)] for row in sorted(rows)]


def _flattened_grid(table: Element, budget: GridBudget) -> list[list[str]]:
    rows = table.table.rows if table.table else 0
    cols = table.table.cols if table.table else 0
    texts = []
    for cell in table_cells(table):
        assert cell.cell is not None
        info = cell.cell
        drawn_rows = range(info.row, min(rows, info.row + info.row_span))
        drawn_cols = range(info.col, min(cols, info.col + info.col_span))
        texts.append((_gfm_cell(" ".join(_cell_blocks(cell)[0])), drawn_rows, drawn_cols))
    # 병합 칸 글은 덮인 자리마다 들어가므로, 격자를 채우기 전에 「글 길이 × 덮인 자리 수」를 센다.
    budget.add_text(sum(len(text) * len(r) * len(c) for text, r, c in texts), f"표 {table.id}")
    grid = [[""] * cols for _ in range(rows)]
    for text, drawn_rows, drawn_cols in texts:
        for row in drawn_rows:
            for col in drawn_cols:
                grid[row][col] = text
    return grid


def _html_table(table: Element) -> str:
    rows: dict[int, list[str]] = {}
    for cell in table_cells(table):
        assert cell.cell is not None
        spans = ""
        if cell.cell.row_span > 1:
            spans += f' rowspan="{cell.cell.row_span}"'
        if cell.cell.col_span > 1:
            spans += f' colspan="{cell.cell.col_span}"'
        tag = "th" if cell.cell.header else "td"
        inner: list[str] = []
        if cell.text:
            inner.append(html_escape(cell.text, quote=False))
        for child in cell.children:
            if child.kind is Kind.TABLE and child.table is not None:
                inner.append(_html_table(child))
            else:
                inner.extend(
                    html_escape(_with_drawn_marker(e), quote=False)
                    for e in _descendants([child])
                    if e.text and e.kind is not Kind.FORMULA
                )
        rows.setdefault(cell.cell.row, []).append(f"<{tag}{spans}>{'<br>'.join(inner)}</{tag}>")
    return "<table>" + "".join(f"<tr>{''.join(rows[r])}</tr>" for r in sorted(rows)) + "</table>"


def _table_markdown(table: Element, style: TableStyle, budget: GridBudget) -> str:
    if style == "flatten":
        return _gfm_table(_flattened_grid(table, budget))
    plain = _plain_grid(table)
    return _gfm_table(plain) if plain is not None else _html_table(table)


def _title_box(table: Element) -> tuple[Element, list[Element]] | None:
    """겉모양으로 고른 제목 하나와 짧은 표지·부제 줄만 든 배치용 상자(「붙임 1」|「제목」)면 그 제목과 글 있는 줄."""
    children = [child for cell in table_cells(table) for child in cell.children]
    if any(child.kind not in {Kind.PARAGRAPH, Kind.HEADING} or child.children for child in children):
        return None
    lines = [child for child in children if (child.text or "").strip()]
    headings = [line for line in lines if line.kind is Kind.HEADING]
    if len(headings) != 1 or len(lines) > _MAX_TITLE_BOX_LINES:
        return None
    heading = headings[0]
    if heading.heading is None or heading.heading.source is HeadingSource.OUTLINE_LEVEL:
        return None
    return heading, lines


def _table(walk: _Walk, element: Element) -> None:
    if element.table is not None and element.table.layout_table and (boxed := _title_box(element)) is not None:
        # 표지 칸을 따로 문단으로 내면 앞 절의 청크에 붙는다. 표지·제목을 제목 줄 하나로 낸다.
        heading, lines = boxed
        # 친 「-」 표지는 목록 표지라서 본문 글자가 아니다. _marked_text가 떼어 낸다.
        shown = " ".join(_marked_text(walk, line).strip() for line in lines)
        _heading(walk, heading, shown, [e.id for e in _descendants([element])])
        return
    if element.table is not None and element.table.layout_table:
        # 배치용 표는 본문으로 쓴다(REQ-PAR-005).
        for cell in table_cells(element):
            if cell.text:
                _add(walk, "paragraph", _inline(walk, cell).lstrip(), [cell.id])
            _walk_children(walk, cell)
        return
    ids = [e.id for e in _descendants([element])]
    rendered = _table_markdown(element, walk.options.table_style, walk.grids)
    _add(walk, "table", rendered, ids, table=element)


def _picture(walk: _Walk, element: Element, caption: Element | None) -> None:
    alt = caption.text if caption is not None and caption.text else element.text or ""
    method = ""
    if walk.options.describe_picture is not None and not alt:
        alt = walk.options.describe_picture(element)
        method = f" <!-- method:{Method.VLM.value} -->"
    path = ""
    if element.id in walk.picture_refs:
        ref, media_type = walk.picture_refs[element.id]
        path = f"images/{ref}.{_IMAGE_EXTENSIONS.get(media_type, 'bin')}"
    text = f"![{escape_inline(alt)}]({path}){method}"
    ids = [element.id] + ([caption.id] if caption is not None else [])
    _add(walk, "picture", text, ids)
    _walk_children(walk, element)


def _prefixed_quote(walk: _Walk, element: Element) -> None:
    start = len(walk.blocks)
    if element.text:
        _add(walk, "paragraph", _inline(walk, element).lstrip(), [element.id])
    _walk_children(walk, element)
    inner = walk.blocks[start:]
    del walk.blocks[start:]
    if not inner:
        return
    joined = "\n\n".join(block.text for block in _with_list_indents(inner))
    quoted = "\n".join(f"> {line}" if line else ">" for line in joined.split("\n"))
    _add(walk, "quote", quoted, [element.id, *(i for block in inner for i in block.element_ids)])


def _walk_children(walk: _Walk, element: Element) -> None:
    # 글이 있는 요소의 링크는 그 글 안에 이미 썼다.
    children = [c for c in element.children if not (element.text and c.kind is Kind.LINK)]
    _elements(walk, children)


def _elements(walk: _Walk, elements: Sequence[Element]) -> None:
    skip: set[str] = set()
    for index, element in enumerate(elements):
        if element.id in skip:
            continue
        if element.kind in {Kind.PICTURE, Kind.CHART}:
            following = elements[index + 1] if index + 1 < len(elements) else None
            caption = following if following is not None and following.kind is Kind.CAPTION else None
            if caption is not None:
                skip.add(caption.id)
            if element.hidden:
                continue
            _picture(walk, element, caption)
            continue
        _element(walk, element)


def _element(walk: _Walk, element: Element) -> None:
    if element.hidden or element.kind in _FURNITURE_KINDS or element.kind in {Kind.COMMENT, Kind.LINK}:
        if element.kind is Kind.LINK and element.text and element.href:
            _add(walk, "paragraph", f"[{escape_inline(element.text)}]({_safe_url(element.href)})", [element.id])
        return
    kind = element.kind
    if kind is Kind.HEADING:
        _heading(walk, element)
        _walk_children(walk, element)
    elif kind in {Kind.PARAGRAPH, Kind.CAPTION, Kind.FIELD}:
        _paragraph(walk, element)
    elif kind is Kind.LIST_ITEM:
        _list_item(walk, element, 0)
    elif kind is Kind.TABLE:
        _table(walk, element)
    elif kind is Kind.FORMULA:
        if element.latex or element.text:
            _add(walk, "formula", f"$$\n{element.latex or element.text}\n$$", [element.id])
    elif kind in {Kind.CODE_BLOCK, Kind.EMBEDDED_OBJECT}:
        if element.text:
            _add(walk, "code", _fenced(element.text), [element.id])
        _walk_children(walk, element)
    elif kind is Kind.QUOTE:
        _prefixed_quote(walk, element)
    elif kind is Kind.PAGE_BREAK:
        _add(walk, "break", "---", [element.id])
    elif kind is Kind.SLIDE:
        if walk.blocks:
            _add(walk, "break", "---", [element.id])
        _walk_children(walk, element)
    elif kind is Kind.SHEET:
        _add(walk, "heading", f"## {escape_inline(element.id)}", [element.id], heading_level=2, heading_text=element.id)
        _walk_children(walk, element)
    elif kind is Kind.NOTES:
        _prefixed_quote(walk, element)
    else:
        # 구역, 목록, 글상자, 도형, 표 칸은 안쪽 글만 차례대로 쓴다.
        if element.text:
            _add(walk, "paragraph", _inline(walk, element).lstrip(), [element.id])
        _walk_children(walk, element)


def _with_list_indents(blocks: Sequence[Block]) -> list[Block]:
    """이어진 목록 줄을 한 블록으로 묶고, 묶음 안 깊이 차례로 두 칸씩 들여 쓴다. 한 번에 한 단계만 깊어진다."""
    result: list[Block] = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        if block.list_depth is None:
            result.append(block)
            index += 1
            continue
        run = []
        while index < len(blocks) and blocks[index].list_depth is not None:
            run.append(blocks[index])
            index += 1
        ranks = {depth: rank for rank, depth in enumerate(sorted({b.list_depth for b in run if not b.annotation}))}  # type: ignore[type-var]
        lines: list[str] = []
        previous = -1
        for item in run:
            wanted = previous + 1 if item.annotation else ranks.get(item.list_depth or 0, 0)
            level = min(wanted, previous + 1)
            lines.append(_indented(item.text, level))
            previous = level
        ids = tuple(i for item in run for i in item.element_ids)
        result.append(Block("list", "\n".join(lines), ids))
    return result


def _indented(text: str, level: int) -> str:
    prefix = "  " * level
    return "\n".join(prefix + line for line in text.split("\n"))


def _heading_marks(canonical: Canonical) -> dict[int, int]:
    levels = sorted({e.heading.level for e in iter_all_elements(canonical.document) if e.heading})
    return {level: rank for rank, level in enumerate(levels, start=1)}


def _picture_refs(canonical: Canonical) -> dict[str, tuple[str, str]]:
    refs: dict[str, tuple[str, str]] = {}
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            if isinstance(item, Image):
                refs.setdefault(item.element, (item.ref, item.media_type))
    return refs


def _note_numbers(canonical: Canonical) -> tuple[dict[str, int], dict[str, list[int]], list[Element]]:
    """각주·미주 번호. note_refs가 없는 엔진(hwp5)은 요소 id의 앞부분(문단 주소)으로 참조 문단을 찾는다."""
    notes = [n for n in canonical.document.notes if n.kind in {Kind.FOOTNOTE, Kind.ENDNOTE} and not n.hidden]
    numbers = {note.id: number for number, note in enumerate(notes, start=1)}
    referenced = {ref.note for e in iter_all_elements(canonical.document) for ref in e.note_refs}
    of_paragraph: dict[str, list[int]] = {}
    for note in notes:
        if note.id not in referenced and ".c" in note.id:
            of_paragraph.setdefault(note.id.rsplit(".c", 1)[0], []).append(numbers[note.id])
    return numbers, of_paragraph, notes


def blocks_of(canonical: Canonical, options: Options | None = None) -> list[Block]:
    """본문 블록. 머리말·꼬리말·메모·숨은 글은 옵션대로 넣고 빼며, 각주 정의는 본문 뒤에 둔다."""
    options = options or Options()
    # 정본 JSON을 직접 받는 길(/v1/render, from_json)은 엔진의 격자 검사를 거치지 않는다.
    grids = GridBudget()
    check_table_grids(canonical.document, grids)
    numbers, of_paragraph, notes = _note_numbers(canonical)
    walk = _Walk(canonical, options, _heading_marks(canonical), _picture_refs(canonical), numbers, of_paragraph, grids)
    document = canonical.document
    if options.forms == "kv" and document.key_values:
        for pair in document.key_values:
            _add(walk, "list", f"- {escape_inline(pair.key)}: {escape_inline(pair.value)}", [], list_depth=0)
    _elements(walk, document.body)
    if options.furniture:
        for element in document.furniture:
            start = len(walk.blocks)
            _walk_children(walk, element)
            if len(walk.blocks) == start and element.text:
                _add(walk, "paragraph", _inline(walk, element).lstrip(), [element.id])
    for note in notes:
        start = len(walk.blocks)
        _elements(walk, note.children)
        inner = walk.blocks[start:]
        del walk.blocks[start:]
        body = "\n\n".join(block.text for block in _with_list_indents(inner))
        if body:
            definition = f"[^{numbers[note.id]}]: " + body.replace("\n", "\n    ")
            _add(walk, "note", definition, [note.id, *(i for block in inner for i in block.element_ids)])
    if options.comments:
        # 메모 글은 요소 자신이나 자식 문단에 있다(pptx).
        comments = [
            (comment, [e for e in _descendants([comment]) if e.text])
            for comment in iter_all_elements(document)
            if comment.kind is Kind.COMMENT
        ]
        if any(texts for _, texts in comments):
            _add(walk, "heading", "## Comments", [], heading_level=2, heading_text="Comments")
            for comment, texts in comments:
                for text_element in texts:
                    _add(walk, "paragraph", escape_inline(text_element.text or ""), [comment.id, text_element.id])
    return _with_list_indents(walk.blocks)


def _front_matter(canonical: Canonical) -> str:
    metadata = canonical.metadata
    fields = {
        "title": metadata.title,
        "author": metadata.author,
        "created": metadata.created,
        "modified": metadata.modified,
        "format": metadata.format.value if metadata.format else None,
        "format_version": metadata.format_version,
        "page_count": metadata.page_count,
        "sha256": metadata.sha256,
    }
    lines = [f"{key}: {_yaml_value(value)}" for key, value in fields.items() if value is not None]
    return "---\n" + "".join(f"{line}\n" for line in lines) + "---"


def _yaml_value(value: object) -> str:
    if isinstance(value, int):
        return str(value)
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def to_markdown(
    canonical: Canonical,
    *,
    furniture: bool = False,
    anchors: bool = False,
    comments: bool = False,
    table_style: TableStyle = "auto",
    forms: Literal["table", "kv"] = "table",
    describe_picture: DescribePicture | None = None,
) -> str:
    options = Options(furniture, anchors, comments, table_style, forms, describe_picture)
    parts = [_front_matter(canonical)]
    for block in blocks_of(canonical, options):
        if anchors and block.element_ids:
            parts.append(f"<!-- id:{block.element_ids[0]} -->\n{block.text}")
        else:
            parts.append(block.text)
    return "\n\n".join(parts) + "\n"
