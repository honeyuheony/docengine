"""docparse.chunk.merge. OKF 요소 목록을 docengine 요소로 되돌려 docengine 청크 규칙(docs/spec/chunk.md)으로 나눈다.
그래서 agent-w가 dataclasses.replace로 고친 요소와 손으로 만든 문서도 그대로 나뉜다. 차이: docs/compat/mapping.md"""

import html
import re
from pathlib import PurePath
from typing import cast

from docengine.api import chunk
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
from docparse._gap import logged_gap
from docparse.chunk.model import Chunk
from docparse.document import Element, ElementKind, OkfDocument

_NO_LINE = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_LINE, _NO_LINE, _NO_LINE, _NO_LINE)
_TEXT_STYLES = ("markdown", "plain")
_GFM_RULE = re.compile(r"^\|(?: --- \|)+$")
_HTML_TABLE = re.compile(r"<table>.*?</table>", re.DOTALL)
_HTML_ROW = re.compile(r"<tr>(.*?)</tr>", re.DOTALL)
_HTML_CELL = re.compile(r"<t[hd][^>]*>(.*?)</t[hd]>", re.DOTALL)
_HEADING_MARK = re.compile(r"^#{1,6} ", re.MULTILINE)
_STRONG_LINE = re.compile(r"^\*\*(.*)\*\*$", re.MULTILINE)
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")


def _canonical_element(element_id: str, kind: Kind, text: str | None = None, **fields: object) -> CanonicalElement:
    return CanonicalElement(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), text=text, **fields)  # type: ignore[arg-type]


def _table_element(element_id: str, element: Element) -> CanonicalElement:
    assert element.table is not None
    cells = []
    for number, cell in enumerate(element.table.cells):
        cell_id = f"{element_id}/c{number}"
        lines = [line for line in cell.text.split("\n") if line.strip()]
        cells.append(
            _canonical_element(
                cell_id,
                Kind.TABLE_CELL,
                cell=CellInfo(cell.start_row, cell.start_col, cell.row_span, cell.col_span, False, _NO_BORDERS),
                children=tuple(
                    _canonical_element(f"{cell_id}/p{line_number}", Kind.PARAGRAPH, line)
                    for line_number, line in enumerate(lines)
                ),
            )
        )
    return _canonical_element(
        element_id,
        Kind.TABLE,
        table=TableInfo(max(element.table.num_rows, 1), max(element.table.num_cols, 1)),
        children=tuple(cells),
    )


def _canonical_body(elements: list[Element]) -> list[CanonicalElement]:
    """요소 i는 id "e{i}"(표 칸은 "e{i}/…")가 된다. 그림은 캡션 글만 남긴다(docparse 청크의 그림 표기를 모른다)."""
    body: list[CanonicalElement] = []
    for number, element in enumerate(elements):
        element_id = f"e{number}"
        if element.kind == ElementKind.HEADING and element.text.strip():
            heading = HeadingInfo(element.level or 1, HeadingSource.PARAGRAPH_STYLE)
            body.append(_canonical_element(element_id, Kind.HEADING, element.text, heading=heading))
        elif element.kind == ElementKind.TABLE and element.table is not None:
            body.append(_table_element(element_id, element))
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


def _plain_html_table(match: re.Match[str]) -> str:
    rows = []
    for row in _HTML_ROW.findall(match.group()):
        cells = [html.unescape(cell.replace("<br>", " ")) for cell in _HTML_CELL.findall(row)]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def plain_text(markdown: str) -> str:
    """추론한 규칙: 제목·강조 표지와 이스케이프를 걷고, 표는 행마다 「| 칸 | 칸 |」 한 줄로 낸다(docparse plain 모양 미확인)."""
    lines = []
    for line in _HTML_TABLE.sub(_plain_html_table, markdown).split("\n"):
        if _GFM_RULE.match(line):
            continue
        lines.append(line.replace("<br>", " ") if line.startswith("| ") else line)
    text = _STRONG_LINE.sub(r"\1", _HEADING_MARK.sub("", "\n".join(lines)))
    return _ESCAPED.sub(r"\1", text.replace("  \n", "\n"))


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
        text = markdown if text_style == "markdown" else plain_text(markdown)
        path = tuple(cast(list[str], record["section_path"]))
        known_pages = [page for page in pages if page is not None]
        chunks.append(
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
        )
    return chunks
