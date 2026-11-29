"""hwpx 구역 XML(Contents/section*.xml)과 머리 정보(header.xml)를 직접 읽어 정답 블록을 만든다(KS X 6101).

제목은 문단 모양(paraPrIDRef)의 문단 머리가 개요(heading type OUTLINE)인 문단이고, 단계는 level + 1(상한 9)이다.
개요가 없는 문서 일부는 사람이 화면에서 표시한 겉모양 제목(hwpx_headings.csv)을 build가 더한다(apply_look_headings).
글상자(drawText)와 그림·도형 캡션은 그것을 품은 문단 바로 뒤에, 표 캡션은 표 바로 뒤에 문단으로 둔다.
"""

from __future__ import annotations

import csv
import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Sequence
from pathlib import Path

from parse_gold.blocks import Cell, GoldDocument, attribute, child, children, local

_SECTION = re.compile(r"Contents/section(\d+)\.xml")
#: 글을 담지만 본문 흐름이 아닌 조판 부호. 정답에서 빼고 notes에 센다.
_CONTROL_TEXT = {
    "header": "머리말을 뺌",
    "footer": "꼬리말을 뺌",
    "footNote": "각주를 뺌",
    "endNote": "미주를 뺌",
    "hiddenComment": "숨은 설명을 뺌",
}
#: 글상자(drawText)를 가질 수 있는 그리기 개체.
_DRAWINGS = frozenset({"rect", "ellipse", "arc", "polygon", "curve", "connectLine", "container", "textart"})
_INLINE = {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " ", "hyphen": "-"}
#: 제목 단계 상한. 정본 명세의 제목 단계(1~9, REQ-MOD-009)와 같다. 개요 10수준은 9단계로 낸다.
MAX_LEVEL = 9
#: 사람이 표시한 겉모양 제목 목록. 열: doc_id, block(표를 뺀 글 블록 차례), level, text_sha256(블록 글 SHA-256 앞 16자), evidence.
LOOK_HEADINGS = Path(__file__).with_name("hwpx_headings.csv")


def _outline_levels(archive: zipfile.ZipFile) -> dict[str, int]:
    """문단 모양 id → 제목 단계(1부터). 개요가 아닌 문단 모양은 넣지 않는다."""
    root = ET.fromstring(archive.read("Contents/header.xml"))
    levels: dict[str, int] = {}
    for element in root.iter():
        if local(element.tag) != "paraPr":
            continue
        heading = next((item for item in element.iter() if local(item.tag) == "heading"), None)
        if heading is not None and attribute(heading, "type") == "OUTLINE":
            levels[attribute(element, "id") or ""] = min(int(attribute(heading, "level") or 0) + 1, MAX_LEVEL)
    return levels


def _sections(archive: zipfile.ZipFile) -> list[str]:
    names = [(int(m.group(1)), name) for name in archive.namelist() if (m := _SECTION.fullmatch(name))]
    return [name for _, name in sorted(names)]


def _switch_branch(element: ET.Element) -> ET.Element | None:
    """hp:switch는 첫 hp:case를 읽는다. case가 없으면 hp:default."""
    case = child(element, "case")
    return case if case is not None else child(element, "default")


def _draw_texts(element: ET.Element) -> list[ET.Element]:
    """그리기 개체(묶음 개체 포함) 안의 drawText. 글상자 글 목록(subList) 안쪽은 그 글을 읽을 때 찾는다."""
    found = []
    for item in element:
        name = local(item.tag)
        if name == "drawText":
            found.append(item)
        elif name != "subList":
            found.extend(_draw_texts(item))
    return found


def _caption(element: ET.Element) -> ET.Element | None:
    caption = child(element, "caption")
    return child(caption, "subList") if caption is not None else None


class _Reader:
    def __init__(self, levels: dict[str, int]) -> None:
        self.levels = levels
        self.gold = GoldDocument("hwpx")

    def text_of(self, t: ET.Element) -> str:
        parts = [t.text or ""]
        for item in t:
            parts.append(_INLINE.get(local(item.tag), ""))
            parts.append(item.tail or "")
        return "".join(parts)

    def runs(self, paragraph: ET.Element, tables: list[ET.Element], boxes: list[ET.Element]) -> str:
        """문단 자신의 글. 문단 안 표는 tables에, 글상자 글 목록(subList)은 boxes에 모으고 글에서 뺀다."""
        parts: list[str] = []

        def visit(element: ET.Element) -> None:
            for item in element:
                name = local(item.tag)
                if name == "t":
                    parts.append(self.text_of(item))
                elif name == "tbl":
                    tables.append(item)
                elif name == "switch":
                    branch = _switch_branch(item)
                    if branch is not None:
                        visit(branch)
                elif name == "ctrl":
                    for control in item:
                        if (label := _CONTROL_TEXT.get(local(control.tag))) is not None:
                            self.gold.note(label)
                elif name in _DRAWINGS or name in ("pic", "equation", "ole"):
                    if name == "equation":
                        self.gold.note("수식 스크립트를 뺌")
                    if (caption := _caption(item)) is not None:
                        self.gold.note("캡션을 품은 문단 뒤에 둠")
                        boxes.append(caption)
                    for draw in _draw_texts(item):
                        if (sublist := child(draw, "subList")) is not None:
                            self.gold.note("글상자 글을 품은 문단 뒤에 둠")
                            boxes.append(sublist)
                elif name == "run":
                    visit(item)

        visit(paragraph)
        return "".join(parts)

    def paragraphs(self, container: ET.Element) -> None:
        for paragraph in children(container, "p"):
            tables: list[ET.Element] = []
            boxes: list[ET.Element] = []
            text = self.runs(paragraph, tables, boxes)
            level = self.levels.get(attribute(paragraph, "paraPrIDRef") or "")
            if level is not None:
                self.gold.heading(level, text)
            else:
                self.gold.paragraph(text)
            for box in boxes:
                self.paragraphs(box)
            for table in tables:
                self.table(table)

    def cell_lines(self, sublist: ET.Element | None, nested: list[ET.Element]) -> list[str]:
        lines: list[str] = []
        for paragraph in children(sublist, "p") if sublist is not None else []:
            boxes: list[ET.Element] = []
            lines.append(self.runs(paragraph, nested, boxes))
            for box in boxes:
                lines.extend(self.cell_lines(box, nested))
        return lines

    def table(self, table: ET.Element) -> None:
        cells: list[Cell] = []
        nested: list[ET.Element] = []
        for row in children(table, "tr"):
            for cell in children(row, "tc"):
                address = child(cell, "cellAddr")
                span = child(cell, "cellSpan")
                lines = self.cell_lines(child(cell, "subList"), nested)
                cells.append(
                    Cell(
                        int(attribute(address, "rowAddr") or 0) if address is not None else 0,
                        int(attribute(address, "colAddr") or 0) if address is not None else 0,
                        int(attribute(span, "rowSpan") or 1) if span is not None else 1,
                        int(attribute(span, "colSpan") or 1) if span is not None else 1,
                        "\n".join(line for line in lines if line.strip()),
                    )
                )
        rows = int(attribute(table, "rowCnt") or 0)
        cols = int(attribute(table, "colCnt") or 0)
        self.gold.table(rows, cols, sorted(cells, key=lambda cell: (cell.row, cell.col)))
        if (caption := _caption(table)) is not None:
            self.gold.note("표 캡션을 표 뒤에 둠")
            self.paragraphs(caption)
        for inner in nested:
            self.table(inner)


def read_hwpx(path: Path) -> GoldDocument:
    with zipfile.ZipFile(path) as archive:
        reader = _Reader(_outline_levels(archive))
        for section in _sections(archive):
            reader.paragraphs(ET.fromstring(archive.read(section)))
    return reader.gold


def look_heading_marks(path: Path = LOOK_HEADINGS) -> dict[str, list[tuple[int, int, str]]]:
    """doc_id → (글 블록 차례, 단계, 글 해시) 목록. block이 빈 행은 검토했지만 제목이 없는 문서를 뜻한다."""
    marks: dict[str, list[tuple[int, int, str]]] = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            found = marks.setdefault(row["doc_id"], [])
            if row["block"]:
                found.append((int(row["block"]), int(row["level"]), row["text_sha256"]))
    return marks


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def apply_look_headings(gold: GoldDocument, marks: Sequence[tuple[int, int, str]]) -> None:
    """표시한 글 블록(표를 뺀 차례)을 그 단계의 제목으로 바꾼다. 문단이 아니거나 글 해시가 다르면 목록이 문서와 어긋난 것이라 멈춘다."""
    text_blocks = [block for block in gold.blocks if block["kind"] != "table"]
    for index, level, digest in marks:
        if not 0 <= index < len(text_blocks) or not 1 <= level <= MAX_LEVEL:
            raise ValueError(f"겉모양 제목 표시가 문서 밖을 가리킨다: 블록 {index}, 단계 {level}")
        block = text_blocks[index]
        if block["kind"] != "paragraph" or text_digest(block["text"]) != digest:
            raise ValueError(
                f"겉모양 제목 표시가 블록 {index}의 글과 맞지 않는다: {block['kind']} {text_digest(block['text'])}"
            )
        text = block["text"]
        block.clear()
        block.update({"kind": "heading", "level": level, "text": text})
