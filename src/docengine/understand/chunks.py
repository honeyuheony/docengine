"""정본 → 검색용 청크(docs/spec/chunk.md). md 블록을 절 경계에서 묶는다. 표 머리글 반복과 맥락 머리 말고는 글이 겹치지 않는다."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from docengine.model import Canonical, Element, iter_all_elements
from docengine.understand.markdown import Block, Options, blocks_of, table_cells

CHUNK_SCHEMA_VERSION = "1.0"
DEFAULT_CEILING = 1200
TableFormat = Literal["md", "key_value"]
#: 맥락 머리가 상한을 다 쓰지 않도록 둔 몫. 검증 안 됨: 절 경로가 아주 긴 문서를 막으려는 어림값이다.
_MAX_HEADER_SHARE = 4
_SENTENCE_END = re.compile(r"(?<=[.!?。…])\s+|(?<=[다요음함임됨])\.(?=\s|$)")
_TABLE_TAG = re.compile(r"</?table>|<tr>|</tr>")
#: 표 조각의 내용 글자. 공백·칸 경계·구분 줄 글자뿐인 조각은 내용이 없다.
_HEAD_CONTENT = re.compile(r"[^\s|\-:]")
_SEPARATOR = "\n\n"


@dataclass
class _Section:
    path: tuple[str, ...]
    blocks: list[Block] = field(default_factory=list)
    #: 본문 뒤에 모아 낸 각주·미주 정의 묶음. 어느 절에도 속하지 않아 절 경로가 없고 본문 절과 합치지 않는다.
    notes: bool = False


@dataclass
class _Piece:
    text: str
    ids: tuple[str, ...]
    kind: str


def _sections(blocks: Sequence[Block]) -> list[_Section]:
    sections = [_Section(())]
    stack: list[tuple[int, str]] = []
    for block in blocks:
        if block.heading_level is not None:
            while stack and stack[-1][0] >= block.heading_level:
                stack.pop()
            stack.append((block.heading_level, block.heading_text))
            sections.append(_Section(tuple(text for _, text in stack)))
        elif block.kind == "note" and not sections[-1].notes:
            sections.append(_Section((), notes=True))
        sections[-1].blocks.append(block)
    return [section for section in sections if section.blocks]


def _hard_cut(text: str, limit: int) -> Iterator[str]:
    """limit 글자 안의 마지막 공백 뒤에서 자른다. 공백이 없으면 그대로 자른다. 글자는 잃지 않는다."""
    while len(text) > limit:
        # 공백이 limit 위치(limit+1번째 글자)에 있으면 그 앞에서 자른다. 공백까지 붙이면 limit+1자가 된다.
        cut = limit if text[limit] == " " else text.rfind(" ", 1, limit) + 1
        cut = cut if cut > 0 else limit
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def _hard_cut_html(text: str, limit: int) -> Iterator[str]:
    """limit 글자 안의 마지막 태그 앞에서 자른다. 태그가 없으면 _hard_cut처럼 자르되 맨 앞 태그는 쪼개지 않는다."""
    while len(text) > limit:
        cut = text.rfind("<", 1, limit + 1)
        if cut <= 0:
            cut = len(next(_hard_cut(text, limit)))
            if text.startswith("<"):
                cut = max(cut, text.find(">") + 1)
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def _sentences(text: str, limit: int) -> Iterator[str]:
    current = ""
    position = 0
    pieces: list[str] = []
    for match in _SENTENCE_END.finditer(text):
        pieces.append(text[position : match.end()])
        position = match.end()
    pieces.append(text[position:])
    for piece in pieces:
        if current and len(current) + len(piece) > limit:
            yield current
            current = ""
        if len(piece) > limit:
            yield from _hard_cut(piece, limit)
        else:
            current += piece
    if current:
        yield current


def _line_groups(text: str) -> Iterator[str]:
    """줄을 나눌 단위로 묶는다. $$ 수식과 코드 울타리는 나누지 않는다. 각주 정의의 들여쓰기는 조각이 코드 블록이 되지 않게 뗀다."""
    group: list[str] = []
    fence: str | None = None
    for raw in text.split("\n"):
        line = raw.removeprefix("    ")
        stripped = line.strip()
        if fence is None and (stripped == "$$" or stripped.startswith("```")):
            fence = "$$" if stripped == "$$" else "```"
            group = [line]
        elif fence is not None:
            group.append(line)
            if stripped.startswith(fence):
                yield "\n".join(group)
                group, fence = [], None
        else:
            yield line
    if group:
        yield "\n".join(group)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _dedented(piece: str) -> str:
    """md에서 코드 블록이 되는 조각(4칸 이상 들여쓴 줄로 시작)만, 줄마다 그 줄까지 가장 얕은 들여쓰기만큼 뗀다."""
    lines = piece.split("\n")
    if _indent(lines[0]) < 4:
        return piece
    shallowest = _indent(lines[0])
    dedented = []
    for line in lines:
        if line.strip():
            shallowest = min(shallowest, _indent(line))
        dedented.append(line[min(shallowest, _indent(line)) :])
    return "\n".join(dedented)


def _split_lines(text: str, limit: int) -> Iterator[str]:
    yield from map(_dedented, _line_pieces(text, limit))


def _line_pieces(text: str, limit: int) -> Iterator[str]:
    current = ""
    for line in _line_groups(text):
        addition = f"{current}\n{line}" if current else line
        if len(addition) <= limit:
            current = addition
            continue
        if current:
            yield current
        if len(line) > limit:
            yield from _sentences(line, limit)
            current = ""
        else:
            current = line
    if current:
        yield current


def _split_gfm_table(text: str, limit: int) -> Iterator[tuple[str, int]]:
    """(조각 글, 조각에 든 데이터 행 수). 긴 행을 글 조각으로 나누면 뒤 조각의 행 수는 0이다."""
    lines = text.split("\n")
    head = "\n".join(lines[:2])
    no_row_fits_beside_head = len(lines) > 2 and all(len(head) + 1 + len(row) > limit for row in lines[2:])
    if no_row_fits_beside_head and _HEAD_CONTENT.search(lines[0]):
        # 머리글이 어느 조각에도 들지 않으므로 먼저 따로 낸다. 빈 칸뿐인 머리글은 내용 없는 조각만 되어 내지 않는다.
        yield from ((part, 0) for part in _gfm_head_parts(lines[0], lines[1], limit))
    current = head
    rows = 0
    for row in lines[2:]:
        if len(current) + 1 + len(row) > limit and rows:
            yield current, rows
            current, rows = head, 0
        if len(head) + 1 + len(row) > limit:
            # 머리글을 다시 넣을 자리가 없는 긴 행은 글 조각으로 나눈다.
            if rows:
                yield current, rows
            for number, part in enumerate(_hard_cut(row, limit)):
                yield part, 0 if number else 1
            current, rows = head, 0
            continue
        current = f"{current}\n{row}"
        rows += 1
    if rows or len(lines) <= 2:
        yield current, rows


def _gfm_head_parts(head_row: str, rule: str, limit: int) -> Iterator[str]:
    """머리 행과 구분 줄. 상한을 넘으면 머리 행만 나누고 구분 줄은 내용 글자가 든 끝 조각에 붙여 내용 없는 조각을 만들지 않는다."""
    if len(head_row) + 1 + len(rule) <= limit:
        yield f"{head_row}\n{rule}"
        return
    room = limit - 1 - len(rule)
    if room <= 0:
        # 구분 줄 하나가 상한을 채우는 표(상한 1,200자면 200칸 안팎)는 구분 줄도 잘라야 해서 그대로 자른다.
        yield from _hard_cut(f"{head_row}\n{rule}", limit)
        return
    *parts, last = _hard_cut(head_row, room)
    if not _HEAD_CONTENT.search(last):
        parts, last = _head_parts_with_content_tail(head_row, parts, last, room, limit)
    yield from parts
    yield f"{last}\n{rule}"


def _head_parts_with_content_tail(
    head_row: str, parts: list[str], last: str, room: int, limit: int
) -> tuple[list[str], str]:
    """구분 줄과 함께 낼 끝 조각(room 이하)이 내용 글자를 갖도록 바로 앞 조각을 더 앞에서 자른다."""
    last_content = max((match.start() for match in _HEAD_CONTENT.finditer(head_row)), default=-1)
    earliest = len(head_row) - room
    if last_content < earliest:
        # 끝의 빈 칸만으로 room을 넘는 머리 행은 내용 없는 끝 조각을 피할 수 없어 그대로 낸다.
        return parts, last
    cut = max(earliest, head_row.rfind(" ", 0, last_content) + 1)
    # _hard_cut이 앞 조각과 끝 조각을 나눈 것은 둘을 합치면 room을 넘어서이므로 start < earliest <= cut이다.
    start = len(head_row) - len(parts[-1]) - len(last)
    front = [*parts[:-1], head_row[start:cut]]
    if not _HEAD_CONTENT.search(front[-1]) and len(front) > 1 and len(front[-2]) + len(front[-1]) <= limit:
        front[-2:] = [front[-2] + front[-1]]
    return front, head_row[cut:]


def _top_level_rows(table: str) -> list[str]:
    """맨 바깥 표의 행. 칸 안 표의 행을 따로 세면 그 뒤 칸 글을 잃는다."""
    rows: list[str] = []
    depth = 0
    start = 0
    for tag in _TABLE_TAG.finditer(table):
        name = tag.group()
        if name == "<table>":
            depth += 1
        elif name == "</table>":
            depth -= 1
        elif depth == 1 and name == "<tr>":
            start = tag.start()
        elif depth == 1 and name == "</tr>":
            rows.append(table[start : tag.end()])
    return rows


def _split_html_table(text: str, limit: int) -> Iterator[tuple[str, int]]:
    found = _top_level_rows(text)
    if not found:
        yield from ((part, 0) for part in _hard_cut_html(text, limit))
        return
    wrap = len("<table></table>")
    head = found[0]
    current = head
    rows = 0
    head_written = False
    for row in found[1:]:
        if len(current) + len(row) + wrap > limit and rows:
            yield f"<table>{current}</table>", rows
            current, rows, head_written = head, 0, True
        if len(head) + len(row) + wrap > limit:
            if rows or not head_written:
                yield from _closed_rows(current, rows, limit)
                head_written = True
            for number, part in enumerate(_hard_cut_html(row, limit)):
                yield part, 0 if number else 1
            current, rows = head, 0
            continue
        current += row
        rows += 1
    if rows or not head_written:
        yield from _closed_rows(current, rows, limit)


def _closed_rows(rows_html: str, rows: int, limit: int) -> Iterator[tuple[str, int]]:
    """행들을 표로 닫는다. 머리글 행 하나만으로도 상한을 넘으면 글 조각으로 나눈다."""
    if len(rows_html) + len("<table></table>") > limit:
        yield from ((part, 0) for part in _hard_cut_html(rows_html, limit))
    else:
        yield f"<table>{rows_html}</table>", rows


def _row_ids(table: Element) -> list[tuple[str, ...]]:
    """표 행마다 그 행 칸과 칸 안 요소의 id. 나눈 청크가 자기 행의 요소만 가리키게 한다."""
    rows: dict[int, list[str]] = {}
    for cell in table_cells(table):
        assert cell.cell is not None
        rows.setdefault(cell.cell.row, []).extend(e.id for e in _cell_text_elements(cell))
    return [tuple(rows[row]) for row in sorted(rows)]


def _table_parts(block: Block, table: Element, limit: int) -> Iterator[_Piece]:
    rows = _row_ids(table)
    split = _split_html_table if block.text.startswith("<table>") else _split_gfm_table
    cursor = 1
    for text, count in split(block.text, limit):
        # 중첩 표 행도 세어질 수 있어 끝 행을 넘지 않게 한다. 행 수 0인 조각은 앞 조각과 같은 행이고, 데이터 행 앞이면 머리글 행이다.
        first = min(cursor if count else cursor - 1, max(len(rows) - 1, 0))
        covered = rows[first : first + max(count, 1)] if rows else []
        cursor += count
        yield _Piece(text, (table.id, *(i for row in covered for i in row)), "table")


def _key_value_lines(table: Element) -> str:
    """데이터 칸마다 「머리글 경로: 값」. 머리글 칸은 REQ-MOD-014의 id 목록과 칸 머리글 표시로 찾는다."""
    cells = table_cells(table)
    by_id = {cell.id: cell for cell in cells}
    columns = {c.cell.col: c for c in cells if c.cell and c.cell.header}
    lines = []
    for cell in cells:
        info = cell.cell
        if info is None or info.header:
            continue
        value = " ".join(e.text for e in _cell_text_elements(cell) if e.text)
        if not value:
            continue
        headers = [*info.row_headers, *info.col_headers]
        names = [" ".join(e.text for e in _cell_text_elements(by_id[h]) if e.text) for h in headers if h in by_id]
        if not names and info.col in columns:
            names = [" ".join(e.text for e in _cell_text_elements(columns[info.col]) if e.text)]
        lines.append(f"{' > '.join(name for name in names if name)}: {value}" if any(names) else value)
    return "\n".join(lines)


def _cell_text_elements(cell: Element) -> Iterator[Element]:
    yield cell
    for child in cell.children:
        yield from _cell_text_elements(child)


def _pieces(block: Block, limit: int, table_format: TableFormat) -> Iterator[_Piece]:
    text = block.text
    if block.table is not None and table_format == "key_value":
        text = _key_value_lines(block.table) or text
        for part in _split_lines(text, limit):
            yield _Piece(part, (block.table.id,), "table")
        return
    if len(text) <= limit:
        yield _Piece(text, block.element_ids, block.kind)
    elif block.table is not None:
        yield from _table_parts(block, block.table, limit)
    else:
        for part in _split_lines(text, limit):
            yield _Piece(part, block.element_ids, block.kind)


def _header(title: str | None, path: Sequence[str], ceiling: int) -> str:
    lines = [line for line in (title, " > ".join(path)) if line]
    header = "\n".join(lines)
    allowed = max(ceiling // _MAX_HEADER_SHARE, 1)
    return f"{header[:allowed]}\n\n" if header else ""


def _role(kinds: set[str]) -> str:
    if kinds == {"table"}:
        return "table"
    if kinds == {"note"}:
        return "note"
    return "body"


def chunk(
    canonical: Canonical,
    *,
    ceiling: int = DEFAULT_CEILING,
    context_header: bool = True,
    table_format: TableFormat = "md",
    source_name: str = "",
) -> list[dict[str, Any]]:
    metadata = canonical.metadata
    doc_id = metadata.sha256 or ""
    order: dict[str, int] = {}
    anchors: dict[str, list[int]] = {}
    for number, element in enumerate(iter_all_elements(canonical.document)):
        order[element.id] = number
        anchors[element.id] = [anchor.page for anchor in element.anchors if anchor.boxes]

    chunks: list[dict[str, Any]] = []
    seen: dict[str, int] = {}

    def flush(path: tuple[str, ...], pieces: list[_Piece]) -> None:
        if not pieces:
            return
        header = _header(metadata.title, path, ceiling) if context_header else ""
        text = header + _SEPARATOR.join(piece.text for piece in pieces)
        ids = tuple(dict.fromkeys(i for piece in pieces for i in piece.ids))
        pages = [page for i in ids for page in anchors.get(i, ())]
        numbers = [order[i] for i in ids if i in order]
        first = ids[0] if ids else "none"
        seen[first] = seen.get(first, 0) + 1
        chunk_id = f"{doc_id}:{first}" if seen[first] == 1 else f"{doc_id}:{first}#{seen[first]}"
        chunks.append(
            {
                "chunk_id": chunk_id,
                "text": text,
                "source_name": source_name,
                "source_kind": metadata.format.value if metadata.format else "unknown",
                "doc_id": doc_id,
                "role": _role({piece.kind for piece in pieces}),
                "heading_text": path[-1] if path else "",
                "section_path": list(path),
                "page_start": min(pages) if pages else None,
                "page_end": max(pages) if pages else None,
                "reading_order_start": min(numbers) if numbers else None,
                "reading_order_end": max(numbers) if numbers else None,
                "char_count": len(text),
                "element_ids": list(ids),
            }
        )

    def room(path: tuple[str, ...]) -> int:
        used = len(_header(metadata.title, path, ceiling)) if context_header else 0
        return max(ceiling - used, 1)

    current: list[_Piece] = []
    current_path: tuple[str, ...] = ()
    current_notes = False
    # current를 구분자로 이은 글자 수. 조각마다 처음부터 다시 더하면 상한이 클 때 조각 수의 제곱에 비례한다.
    used = 0
    for section in _sections(blocks_of(canonical, Options())):
        pieces = [p for block in section.blocks for p in _pieces(block, room(section.path), table_format)]
        whole = sum(len(p.text) for p in pieces) + len(_SEPARATOR) * max(len(pieces) - 1, 0)
        if current and section.notes == current_notes and used + len(_SEPARATOR) + whole <= room(current_path):
            current.extend(pieces)
            used += len(_SEPARATOR) + whole if pieces else 0
            continue
        flush(current_path, current)
        current, current_path, current_notes, used = [], section.path, section.notes, 0
        for piece in pieces:
            if current and used + len(_SEPARATOR) + len(piece.text) > room(current_path):
                flush(current_path, current)
                current, used = [], 0
            used += len(_SEPARATOR) + len(piece.text) if current else len(piece.text)
            current.append(piece)
    flush(current_path, current)
    return chunks


CHUNK_FIELDS = (
    "chunk_id",
    "text",
    "source_name",
    "source_kind",
    "doc_id",
    "role",
    "heading_text",
    "section_path",
    "page_start",
    "page_end",
    "reading_order_start",
    "reading_order_end",
    "char_count",
    "element_ids",
)
