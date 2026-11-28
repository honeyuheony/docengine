"""docx 본문(word/document.xml)과 스타일(word/styles.xml)을 직접 읽어 정답 블록을 만든다.

제목은 개요 수준(outlineLvl, 문단 직접 값 → 스타일 basedOn 사슬)과 스타일 이름 「heading N」·「Title」로만 정한다.
글상자 글은 그 글상자를 품은 문단 바로 뒤에 둔다(표 칸 안이면 그 칸의 글에 붙인다).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

from parse_gold.blocks import Cell, GoldDocument, attribute, child, children, local
from parse_gold.ooxml import main_part, related_part

_HEADING_NAME = re.compile(r"heading\s*([1-9])", re.IGNORECASE)
#: 개요 수준 9는 「본문」이다(ECMA-376 17.3.1.20).
_BODY_LEVEL = 9
#: 글을 담지 않거나 정답에서 빼는 하위 요소.
_SKIP = frozenset({"del", "moveFrom", "instrText", "delText", "rPr", "pPr", "rt", "commentReference"})


@dataclass(frozen=True)
class _Style:
    name: str
    based_on: str | None
    outline: int | None


def _styles(archive: zipfile.ZipFile, document: str) -> tuple[dict[str, _Style], str | None]:
    part = related_part(archive, document, "styles")
    if part is None or part not in archive.namelist():
        return {}, None
    root = ET.fromstring(archive.read(part))
    styles: dict[str, _Style] = {}
    default = None
    for style in children(root, "style"):
        if attribute(style, "type") != "paragraph":
            continue
        style_id = attribute(style, "styleId") or ""
        name = child(style, "name")
        based = child(style, "basedOn")
        ppr = child(style, "pPr")
        outline = child(ppr, "outlineLvl") if ppr is not None else None
        styles[style_id] = _Style(
            name=(attribute(name, "val") or "") if name is not None else "",
            based_on=attribute(based, "val") if based is not None else None,
            outline=int(attribute(outline, "val") or _BODY_LEVEL) if outline is not None else None,
        )
        if attribute(style, "default") in ("1", "true", "on"):
            default = style_id
    return styles, default


def _style_level(styles: dict[str, _Style], style_id: str | None) -> int | None:
    """스타일 사슬에서 처음 만나는 개요 수준(1부터). 이름 「heading N」은 수준이 없을 때만 쓴다."""
    seen: set[str] = set()
    current = style_id
    while current is not None and current in styles and current not in seen:
        seen.add(current)
        style = styles[current]
        if style.outline is not None:
            return style.outline + 1 if style.outline < _BODY_LEVEL else None
        current = style.based_on
    if style_id is None or style_id not in styles:
        return None
    name = styles[style_id].name.strip()
    if match := _HEADING_NAME.fullmatch(name):
        return int(match.group(1))
    if name.casefold() == "title":
        return 1
    return None


class _Reader:
    def __init__(self, styles: dict[str, _Style], default_style: str | None) -> None:
        self.styles = styles
        self.default_style = default_style
        self.gold = GoldDocument("docx")

    def heading_level(self, paragraph: ET.Element) -> int | None:
        ppr = child(paragraph, "pPr")
        if ppr is not None and (outline := child(ppr, "outlineLvl")) is not None:
            value = int(attribute(outline, "val") or _BODY_LEVEL)
            return value + 1 if value < _BODY_LEVEL else None
        style = child(ppr, "pStyle") if ppr is not None else None
        style_id = attribute(style, "val") if style is not None else self.default_style
        return _style_level(self.styles, style_id)

    def paragraph_text(self, paragraph: ET.Element) -> tuple[str, list[ET.Element]]:
        """(문단 자신의 글, 문단 안 글상자 내용 txbxContent 목록)."""
        parts: list[str] = []
        boxes: list[ET.Element] = []
        # 복합 필드: begin~separate는 필드 코드, separate~end는 결과 글이다. 중첩 필드마다 상태를 쌓는다.
        fields: list[bool] = []

        def visit(element: ET.Element) -> None:
            name = local(element.tag)
            if name in _SKIP:
                return
            if name == "txbxContent":
                self.gold.note("글상자 글을 품은 문단 뒤에 둠")
                boxes.append(element)
                return
            if name == "AlternateContent":
                # Choice(DrawingML)와 Fallback(VML)이 같은 글상자를 두 번 담는다. Choice만 읽는다.
                choice = child(element, "Choice")
                if choice is not None:
                    visit(choice)
                return
            if name == "r" and _hidden(element):
                self.gold.note("숨긴 글(w:vanish) 조각을 뺌")
                return
            if name == "fldChar":
                kind = attribute(element, "fldCharType")
                if kind == "begin":
                    fields.append(False)
                elif kind == "separate" and fields:
                    fields[-1] = True
                elif kind == "end" and fields:
                    fields.pop()
                return
            in_code = bool(fields) and not fields[-1]
            if not in_code:
                if name == "t":
                    parts.append(element.text or "")
                elif name in ("tab", "ptab"):
                    parts.append("\t")
                elif name in ("br", "cr"):
                    parts.append("\n")
                elif name == "noBreakHyphen":
                    parts.append("-")
            for item in element:
                visit(item)

        for item in paragraph:
            visit(item)
        return "".join(parts), boxes

    def body(self, container: ET.Element) -> None:
        for element in container:
            name = local(element.tag)
            if name == "p":
                text, boxes = self.paragraph_text(element)
                level = self.heading_level(element)
                if level is not None:
                    self.gold.heading(level, text)
                else:
                    self.gold.paragraph(text)
                for box in boxes:
                    self.body(box)
            elif name == "tbl":
                self.table(element)
            elif name in ("sdt", "customXml"):
                content = child(element, "sdtContent") if name == "sdt" else element
                if content is not None:
                    self.body(content)
            elif name == "altChunk":
                self.gold.note("altChunk(다른 문서 끼워 넣기)를 뺌")

    def table(self, table: ET.Element) -> None:
        grid = child(table, "tblGrid")
        grid_cols = len(children(grid, "gridCol")) if grid is not None else 0
        origins: dict[int, Cell] = {}
        cells: list[Cell] = []
        nested: list[ET.Element] = []
        rows = _rows(table)
        for row_index, row in enumerate(rows):
            column = _grid_before(row)
            for cell in _cells(row):
                tcpr = child(cell, "tcPr")
                span = child(tcpr, "gridSpan") if tcpr is not None else None
                col_span = int(attribute(span, "val") or 1) if span is not None else 1
                merge = child(tcpr, "vMerge") if tcpr is not None else None
                text = self.cell_text(cell, nested)
                if merge is not None and attribute(merge, "val") in (None, "continue"):
                    origin = origins.get(column)
                    if origin is not None:
                        origin.row_span = row_index - origin.row + 1
                        if text.strip():
                            origin.text = f"{origin.text}\n{text}" if origin.text else text
                        column += col_span
                        continue
                    self.gold.note("이어 붙일 앞 칸이 없는 vMerge 칸을 새 칸으로 둠")
                placed = Cell(row_index, column, 1, col_span, text)
                cells.append(placed)
                for covered in range(column, column + col_span):
                    origins[covered] = placed
                column += col_span
            for covered in [key for key in origins if key >= column]:
                # 행 끝에서 빈 열은 아래로 이어 붙지 않는다.
                origins.pop(covered)
        cols = max([grid_cols, *(cell.col + cell.col_span for cell in cells)])
        self.gold.table(len(rows), cols, cells)
        for inner in nested:
            self.table(inner)

    def cell_text(self, cell: ET.Element, nested: list[ET.Element]) -> str:
        lines: list[str] = []

        def visit(container: ET.Element) -> None:
            for element in container:
                name = local(element.tag)
                if name == "p":
                    text, boxes = self.paragraph_text(element)
                    lines.append(text)
                    for box in boxes:
                        visit(box)
                elif name == "tbl":
                    nested.append(element)
                elif name in ("sdt", "customXml"):
                    content = child(element, "sdtContent") if name == "sdt" else element
                    if content is not None:
                        visit(content)

        visit(cell)
        return "\n".join(line for line in lines if line.strip())


def _hidden(run: ET.Element) -> bool:
    rpr = child(run, "rPr")
    vanish = child(rpr, "vanish") if rpr is not None else None
    return vanish is not None and attribute(vanish, "val") not in ("0", "false", "off")


def _rows(table: ET.Element) -> list[ET.Element]:
    rows: list[ET.Element] = []
    for element in table:
        name = local(element.tag)
        if name == "tr":
            rows.append(element)
        elif name in ("sdt", "customXml"):
            content = child(element, "sdtContent") if name == "sdt" else element
            if content is not None:
                rows.extend(_rows(content))
    return rows


def _cells(row: ET.Element) -> list[ET.Element]:
    cells: list[ET.Element] = []
    for element in row:
        name = local(element.tag)
        if name == "tc":
            cells.append(element)
        elif name in ("sdt", "customXml"):
            content = child(element, "sdtContent") if name == "sdt" else element
            if content is not None:
                cells.extend(_cells(content))
    return cells


def _grid_before(row: ET.Element) -> int:
    trpr = child(row, "trPr")
    before = child(trpr, "gridBefore") if trpr is not None else None
    return int(attribute(before, "val") or 0) if before is not None else 0


def read_docx(path: Path) -> GoldDocument:
    with zipfile.ZipFile(path) as archive:
        document = main_part(archive)
        styles, default = _styles(archive, document)
        root = ET.fromstring(archive.read(document))
    body = child(root, "body")
    reader = _Reader(styles, default)
    if body is not None:
        reader.body(body)
    return reader.gold
