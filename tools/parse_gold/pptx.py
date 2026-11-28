"""pptx 슬라이드 XML을 직접 읽어 정답 블록을 만든다. 슬라이드 차례는 presentation.xml의 sldIdLst다.

제목은 제목 자리 표시자(ph type title·ctrTitle)의 글이고 1단계이며 슬라이드 맨 앞에 둔다. 나머지 최상위 도형은 왼쪽 위
모서리의 (y, x) 차례이고, 위치가 없는 자리 표시자는 레이아웃·마스터의 같은 자리 표시자 위치를 쓴다. 문단은 a:p 하나다.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterable
from pathlib import Path

from parse_gold.blocks import Cell, GoldDocument, attribute, child, children, local
from parse_gold.ooxml import main_part, related_part, relationships

_TITLE_TYPES = frozenset({"title", "ctrTitle"})
#: 슬라이드 번호·날짜·바닥글·머리글 자리 표시자. docx의 머리말·꼬리말처럼 본문 밖 내용이라 뺀다.
_FURNITURE_TYPES = frozenset({"sldNum", "dt", "ftr", "hdr"})


def _paragraph_text(paragraph: ET.Element) -> str:
    parts: list[str] = []
    for element in paragraph:
        name = local(element.tag)
        if name in ("r", "fld"):
            text = child(element, "t")
            parts.append(text.text or "" if text is not None else "")
        elif name == "br":
            parts.append("\n")
    return "".join(parts)


def _text_body(shape: ET.Element) -> ET.Element | None:
    return child(shape, "txBody")


def _placeholder(shape: ET.Element) -> ET.Element | None:
    for nv in shape:
        if local(nv.tag).startswith("nv"):
            nvpr = child(nv, "nvPr")
            return child(nvpr, "ph") if nvpr is not None else None
    return None


def _placeholder_type(shape: ET.Element) -> str | None:
    ph = _placeholder(shape)
    return (attribute(ph, "type") or "body") if ph is not None else None


def _offset(shape: ET.Element) -> tuple[int, int] | None:
    """도형 왼쪽 위 모서리(EMU). sp·pic은 spPr, grpSp는 grpSpPr, graphicFrame은 자기 xfrm에 있다."""
    for holder in (child(shape, "spPr"), child(shape, "grpSpPr"), shape):
        xfrm = child(holder, "xfrm") if holder is not None else None
        off = child(xfrm, "off") if xfrm is not None else None
        if off is not None:
            return int(attribute(off, "y") or 0), int(attribute(off, "x") or 0)
    return None


def _placeholder_offsets(root: ET.Element) -> dict[str, tuple[int, int]]:
    """레이아웃·마스터의 자리 표시자 위치: 「idx:<번호>」와 「type:<종류>」 두 키로 찾는다."""
    found: dict[str, tuple[int, int]] = {}
    for shape in root.iter():
        if local(shape.tag) != "sp" or (ph := _placeholder(shape)) is None or (position := _offset(shape)) is None:
            continue
        if (idx := attribute(ph, "idx")) is not None:
            found.setdefault(f"idx:{idx}", position)
        found.setdefault(f"type:{attribute(ph, 'type') or 'body'}", position)
    return found


class _Reader:
    def __init__(self) -> None:
        self.gold = GoldDocument("pptx")
        #: 지금 읽는 슬라이드의 레이아웃·마스터 자리 표시자 위치(레이아웃이 앞선다).
        self.inherited: list[dict[str, tuple[int, int]]] = []

    def slide(self, tree: ET.Element) -> None:
        """최상위 도형을 위치 차례로 놓고 제목을 맨 앞에 둔다. 위치를 모르는 도형은 spTree 차례로 끝에 둔다."""
        placed: list[tuple[tuple[int, int, int, int], list[dict[str, object]]]] = []
        for index, shape in enumerate(tree):
            start = len(self.gold.blocks)
            self.shapes([shape])
            produced = self.gold.blocks[start:]
            del self.gold.blocks[start:]
            if not produced:
                continue
            position = self.position(shape)
            if position is None:
                self.gold.note("위치를 모르는 도형을 슬라이드 끝에 둠")
            key = (0, *position, index) if position is not None else (1, 0, 0, index)
            placed.append((key, produced))
        ordered = [block for _, produced in sorted(placed, key=lambda item: item[0]) for block in produced]
        titles = [block for block in ordered if block["kind"] == "heading"]
        self.gold.blocks.extend(titles + [block for block in ordered if block["kind"] != "heading"])

    def position(self, shape: ET.Element) -> tuple[int, int] | None:
        if local(shape.tag) == "AlternateContent":
            choice = child(shape, "Choice")
            first = next(iter(choice), None) if choice is not None else None
            return self.position(first) if first is not None else None
        if (own := _offset(shape)) is not None:
            return own
        ph = _placeholder(shape)
        if ph is None:
            return None
        keys = [f"idx:{idx}"] if (idx := attribute(ph, "idx")) is not None else []
        keys.append(f"type:{attribute(ph, 'type') or 'body'}")
        for offsets in self.inherited:
            for key in keys:
                if key in offsets:
                    return offsets[key]
        return None

    def shapes(self, tree: Iterable[ET.Element]) -> None:
        for shape in tree:
            name = local(shape.tag)
            if name == "sp":
                self.text_shape(shape)
            elif name == "grpSp":
                self.shapes(shape)
            elif name == "graphicFrame":
                self.frame(shape)
            elif name == "AlternateContent":
                choice = child(shape, "Choice")
                if choice is not None:
                    self.shapes(choice)
            elif name == "pic":
                self.gold.note("그림 도형을 뺌")

    def text_shape(self, shape: ET.Element) -> None:
        body = _text_body(shape)
        if body is None:
            return
        placeholder = _placeholder_type(shape)
        if placeholder in _FURNITURE_TYPES:
            self.gold.note("슬라이드 번호·날짜·바닥글 자리 표시자를 뺌")
            return
        paragraphs = [_paragraph_text(p) for p in children(body, "p")]
        if placeholder in _TITLE_TYPES:
            self.gold.heading(1, "\n".join(text for text in paragraphs if text.strip()))
            return
        for text in paragraphs:
            self.gold.paragraph(text)

    def frame(self, frame: ET.Element) -> None:
        graphic = child(frame, "graphic")
        data = child(graphic, "graphicData") if graphic is not None else None
        table = child(data, "tbl") if data is not None else None
        if table is None:
            self.gold.note("표가 아닌 graphicFrame(차트·SmartArt 등)을 뺌")
            return
        grid = child(table, "tblGrid")
        cols = len(children(grid, "gridCol")) if grid is not None else 0
        cells: list[Cell] = []
        rows = children(table, "tr")
        for row_index, row in enumerate(rows):
            for col_index, cell in enumerate(children(row, "tc")):
                if attribute(cell, "hMerge") in ("1", "true") or attribute(cell, "vMerge") in ("1", "true"):
                    continue
                body = child(cell, "txBody")
                lines = [_paragraph_text(p) for p in children(body, "p")] if body is not None else []
                cells.append(
                    Cell(
                        row_index,
                        col_index,
                        int(attribute(cell, "rowSpan") or 1),
                        int(attribute(cell, "gridSpan") or 1),
                        "\n".join(line for line in lines if line.strip()),
                    )
                )
        cols = max([cols, *(cell.col + cell.col_span for cell in cells)])
        self.gold.table(len(rows), cols, cells)


def _inherited_offsets(archive: zipfile.ZipFile, slide: str) -> list[dict[str, tuple[int, int]]]:
    found = []
    layout = related_part(archive, slide, "slideLayout")
    master = related_part(archive, layout, "slideMaster") if layout is not None else None
    for part in (layout, master):
        if part is not None and part in archive.namelist():
            found.append(_placeholder_offsets(ET.fromstring(archive.read(part))))
    return found


def read_pptx(path: Path) -> GoldDocument:
    reader = _Reader()
    with zipfile.ZipFile(path) as archive:
        presentation = main_part(archive)
        targets = {rid: target for rid, kind, target in relationships(archive, presentation) if kind == "slide"}
        root = ET.fromstring(archive.read(presentation))
        listed = child(root, "sldIdLst")
        for slide_id in children(listed, "sldId") if listed is not None else []:
            # sldId에는 숫자 id와 관계 id(r:id)가 함께 있다. 이름공간이 붙은 쪽이 관계 id다.
            rid = next((v for k, v in slide_id.attrib.items() if k.startswith("{") and local(k) == "id"), "")
            target = targets.get(rid)
            if target is None or target not in archive.namelist():
                reader.gold.note("관계가 없는 슬라이드 id를 건너뜀")
                continue
            slide = ET.fromstring(archive.read(target))
            if attribute(slide, "show") in ("0", "false"):
                reader.gold.note("숨긴 슬라이드(정답에 넣음)")
            data = child(slide, "cSld")
            tree = child(data, "spTree") if data is not None else None
            if tree is not None:
                reader.inherited = _inherited_offsets(archive, target)
                reader.slide(tree)
    return reader.gold
