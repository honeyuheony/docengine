"""docparse.chunk.merge. OKF 요소 목록을 docengine 요소로 되돌려 docengine 청크 규칙(docs/spec/chunk.md)으로 나눈다.
그래서 agent-w가 dataclasses.replace로 고친 요소와 손으로 만든 문서도 그대로 나뉜다. 차이: docs/compat/mapping.md"""

import re
from collections.abc import Iterator
from pathlib import PurePath
from typing import cast

from docengine.api import chunk
from docengine.errors import ParseError
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Border,
    Borders,
    Canonical,
    CellInfo,
    Document,
    EngineLog,
    HeadingInfo,
    HeadingSource,
    IdStability,
    Kind,
    Metadata,
    Method,
    TableInfo,
)
from docengine.model import (
    Element as CanonicalElement,
)
from docengine.model.grid import GridBudget, grid_slots
from docparse._gap import logged_gap
from docparse.chunk.model import Chunk
from docparse.document import Element, ElementKind, OkfDocument
from docparse.extractors.select import translate_parse_error

_NO_LINE = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_LINE, _NO_LINE, _NO_LINE, _NO_LINE)
_TEXT_STYLES = ("markdown", "plain")
_GFM_RULE = re.compile(r"^\|(?: --- \|)+$")
_GFM_RULE_LINE = re.compile(_GFM_RULE.pattern, re.MULTILINE)
#: 청크에 이 밖의 글자가 하나도 없으면 표 테두리와 구분 줄 조각뿐이라 내용이 없다.
_CONTENT = re.compile(r"[^\s|\-]")
#: 파이프 표 행의 칸 경계. 칸 글 안의 「|」는 md가 「\|」로 이스케이프한다.
_CELL_BORDER = re.compile(r"(?<!\\)\|")
#: 칸 안 줄바꿈 표지. docengine md는 글자 「<」를 「\<」로 이스케이프하므로 이스케이프되지 않은 <br>은 칸 줄바꿈뿐이다.
_CELL_BREAK = re.compile(r"(?<!\\)((?:\\\\)*)<br>")
_HEADING_MARK = re.compile(r"^#{1,6} ", re.MULTILINE)
_STRONG_LINE = re.compile(r"^\*\*(.*)\*\*$", re.MULTILINE)
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")


def _canonical_element(element_id: str, kind: Kind, text: str | None = None, **fields: object) -> CanonicalElement:
    return CanonicalElement(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), text=text, **fields)  # type: ignore[arg-type]


def _table_element(element_id: str, element: Element, budget: GridBudget) -> CanonicalElement:
    """칸마다 한 문단(칸 안 줄바꿈 그대로)이고 병합으로 덮인 자리는 빈 칸인 표. docengine md는 이런 표를 파이프 표로 낸다.

    근거: 2차 대조에서 docparse markdown 청크는 병합 칸이 있는 표도 파이프 표로, 칸 안 줄바꿈을 <br>로 냈다. 덮인 자리를 비우는 것은 추론이다.
    """
    table = element.table
    assert table is not None
    spans = [(cell.start_row, cell.start_col, cell.row_span, cell.col_span) for cell in table.cells]
    # 요소 목록은 호출자가 직접 만들 수 있어, 격자를 만들기 전에 docengine과 같은 기준으로 막는다.
    try:
        budget.add(grid_slots(table.num_rows, table.num_cols, spans), len(table.cells), "표")
    except ParseError as error:
        raise translate_parse_error(error) from error
    rows = max(table.num_rows, *(row + 1 for row, _, _, _ in spans), 1)
    cols = max(table.num_cols, *(col + 1 for _, col, _, _ in spans), 1)
    lines: dict[tuple[int, int], list[str]] = {}
    for cell in table.cells:
        # 칸 안의 이어진 공백은 render_text처럼 하나로 줄이고, 빈 줄은 md 칸에서 뜻이 없어 뺀다.
        shown = (" ".join(line.split()) for line in cell.text.split("\n"))
        lines.setdefault((cell.start_row, cell.start_col), []).extend(line for line in shown if line)
    cells = []
    for row in range(rows):
        for col in range(cols):
            cell_id = f"{element_id}/r{row}c{col}"
            text = "\n".join(lines.get((row, col), ()))
            paragraph = (_canonical_element(f"{cell_id}/p0", Kind.PARAGRAPH, text),) if text else ()
            info = CellInfo(row, col, 1, 1, False, _NO_BORDERS)
            cells.append(_canonical_element(cell_id, Kind.TABLE_CELL, cell=info, children=paragraph))
    return _canonical_element(element_id, Kind.TABLE, table=TableInfo(rows, cols), children=tuple(cells))


def _canonical_body(elements: list[Element]) -> list[CanonicalElement]:
    """요소 i는 id "e{i}"(표 칸은 "e{i}/…")가 된다. 그림은 캡션 글만 남긴다(docparse 청크의 그림 표기를 모른다)."""
    body: list[CanonicalElement] = []
    budget = GridBudget()
    for number, element in enumerate(elements):
        element_id = f"e{number}"
        if element.kind == ElementKind.HEADING and element.text.strip():
            heading = HeadingInfo(element.level or 1, HeadingSource.PARAGRAPH_STYLE)
            body.append(_canonical_element(element_id, Kind.HEADING, element.text, heading=heading))
        elif element.kind == ElementKind.TABLE and element.table is not None:
            body.append(_table_element(element_id, element, budget))
        elif element.kind != ElementKind.IMAGE and element.text.strip():
            body.append(_canonical_element(element_id, Kind.PARAGRAPH, element.text))
        if element.kind in (ElementKind.TABLE, ElementKind.IMAGE) and element.caption:
            body.append(_canonical_element(f"{element_id}/caption", Kind.PARAGRAPH, element.caption))
    return body


def _canonical(elements: list[Element]) -> Canonical:
    return Canonical(
        SCHEMA_VERSION,
        RESULT_VERSION,
        Metadata(),
        Document(tuple(_canonical_body(elements)), (), (), (), 0.0),
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
    )


def _without_cell_breaks(text: str) -> str:
    return _CELL_BREAK.sub(r"\1 ", text)


def _plain_row(line: str) -> str:
    cells = _CELL_BORDER.split(line)[1:]
    # docengine이 긴 행을 글 조각으로 나누면 첫 조각은 끝 「|」 없이 끝난다. 그 마지막 칸 글도 남긴다.
    closed = not cells[-1].strip()
    shown = " | ".join(" ".join(_without_cell_breaks(cell).split()) for cell in (cells[:-1] if closed else cells))
    return f"| {shown} |" if closed else f"| {shown}"


def plain_text(markdown: str) -> str:
    """제목·강조 표지와 이스케이프를 걷고 빈 줄을 뺀다. 표는 render_text처럼 행마다 「| 칸 | 칸 |」와 머리 행 뒤 구분 줄이다.

    근거: 2차 대조 계약 JSON에서 docparse plain 청크의 줄 모양(빈 줄 0, 표 행과 구분 줄)이 render_text와 같았다.
    """
    lines = []
    for line in markdown.replace("  \n", "\n").split("\n"):
        if not line.strip():
            continue
        if line.startswith("| ") and not _GFM_RULE.match(line):
            lines.append(_plain_row(line))
        else:
            # docengine이 긴 표 행을 나눈 둘째 조각부터는 「| 」로 시작하지 않는다. 그 안의 칸 줄바꿈도 공백 하나로 바꾼다.
            lines.append(_without_cell_breaks(line))
    text = _STRONG_LINE.sub(r"\1", _HEADING_MARK.sub("", "\n".join(lines)))
    return _ESCAPED.sub(r"\1", text)


def _has_content(text: str, start: int, end: int) -> bool:
    return _CONTENT.search(text, start, end) is not None


def _cut_candidates(text: str, limit: int) -> Iterator[int]:
    """앞 조각이 limit 글자 이하가 되는 자를 위치를 선호 순서로 낸다: 줄 경계, 구분 줄 밖의 공백 앞뒤."""
    if text[limit] == "\n":
        yield limit
    newline = text.rfind("\n", 0, limit)
    while newline >= 0:
        yield newline + 1
        newline = text.rfind("\n", 0, newline)
    rules = [match.span() for match in _GFM_RULE_LINE.finditer(text) if match.start() < limit]
    for cut in range(limit, 0, -1):
        at_space = text[cut - 1] == " " or (cut == limit and text[cut] == " ")
        if at_space and not any(start < cut < end for start, end in rules):
            yield cut


def _line_cut(text: str, limit: int) -> Iterator[str]:
    """줄 경계에서 자르고, 한 줄이 limit보다 길 때만 그 줄의 공백에서 자른다. 글자는 잃지 않는다.

    앞뒤 어느 쪽도 내용 없는 조각(공백·「|」·「-」뿐)이 되지 않는 위치만 쓰고, 그런 위치가 없으면 limit에서 자른다.
    """
    while len(text) > limit:
        usable = (
            cut
            for cut in _cut_candidates(text, limit)
            if _has_content(text, 0, cut) and _has_content(text, cut, len(text))
        )
        cut = next(usable, limit)
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


def chunk_document(document: OkfDocument, *, ceiling: int = 1200, text_style: str = "markdown") -> list[Chunk]:
    if text_style not in _TEXT_STYLES:
        raise logged_gap(
            f"docparse.chunk_document(text_style={text_style!r})",
            "markdown·plain 밖의 text_style 값이 무엇을 내는지",
            "docparse chunk.merge의 text_style 처리",
        )
    elements = list(document.elements)
    chunks = []
    for record in chunk(_canonical(elements), ceiling=ceiling, context_header=False):
        element_ids = cast(list[str], record["element_ids"])
        numbers = sorted({int(element_id.split("/")[0][1:]) for element_id in element_ids})
        members = [elements[number] for number in numbers]
        pages = [member.page for member in members]
        markdown = cast(str, record["text"])
        whole = markdown if text_style == "markdown" else plain_text(markdown)
        path = tuple(cast(list[str], record["section_path"]))
        known_pages = [page for page in pages if page is not None]
        # docengine은 상한보다 긴 파이프 표 머리 행을 자르지 않고 낸다. 표 행이 조각나지 않게 줄 경계부터 본다.
        chunks += [
            Chunk(
                text=text,
                source_name=PurePath(document.source).name,
                source_kind=document.source_kind,
                doc_id=document.doc_id,
                role=document.role.value if document.role is not None else None,
                heading_text=path[-1] if path else None,
                section_path=path,
                # docparse 규칙: 쪽을 모르는 요소가 하나라도 섞이면 null(회사 출력 비교의 청크 대응표).
                page_start=min(known_pages) if len(known_pages) == len(pages) else None,
                page_end=max(known_pages) if len(known_pages) == len(pages) else None,
                reading_order_start=min(member.reading_order for member in members),
                reading_order_end=max(member.reading_order for member in members),
                char_count=len(text),
            )
            for text in _line_cut(whole, ceiling)
        ]
    return chunks
