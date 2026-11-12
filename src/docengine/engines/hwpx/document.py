"""hwpx(OWPML) 구역 XML에서 hwp5 TreeBuilder와 같은 문서 모델 요소 트리를 만든다.

컨트롤 번호는 hwp5 문단의 확장 컨트롤(CTRL_HEADER) 차례와 맞아야 하므로, hwp5에서 CTRL_HEADER가 되는 XML 요소만 센다.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from xml.etree import ElementTree

from docengine.engines.hwp import plain_paragraph_text
from docengine.errors import ErrorCode, ParseError
from docengine.model import Kind, address

_SECTION_FILE = re.compile(r"Contents/section(\d+)\.xml")
#: hp:t 안의 빈 요소 → hwp5 문단 글의 같은 글자(탭 9, 줄바꿈 10, 하이픈 24, 묶음 빈칸 30, 고정폭 빈칸 31).
_INLINE_CHARS = {"tab": "\t", "lineBreak": "\n", "hyphen": "\x18", "nbSpace": "\x1e", "fwSpace": "\x1f"}
#: hp:ctrl 안에 있어도 hwp5에서 CTRL_HEADER가 아닌 인라인 컨트롤(필드 끝 4).
_INLINE_CONTROLS = frozenset({"fieldEnd"})
#: hwp5 그리기 개체(GSO) 컨트롤이 되는 요소.
_SHAPES = frozenset(
    {"pic", "rect", "ellipse", "arc", "polygon", "curve", "line", "connectLine", "container", "ole", "textart"}
)
_FURNITURE = {"header": Kind.HEADER, "footer": Kind.FOOTER}
_NOTES = {"footNote": Kind.FOOTNOTE, "endNote": Kind.ENDNOTE}
#: hwp5 TreeBuilder와 같은 제목 등급 상한. 개요 수준 0이 등급 1이다.
_MAX_HEADING_LEVEL = 9


@dataclass
class HwpxNode:
    id: str
    kind: Kind
    text: str | None = None
    children: list[HwpxNode] = field(default_factory=list)
    heading_level: int | None = None


@dataclass
class HwpxTree:
    body: list[HwpxNode]
    furniture: list[HwpxNode]
    notes: list[HwpxNode]


def _local(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2]


def _children(element: ElementTree.Element, name: str) -> Iterator[ElementTree.Element]:
    return (child for child in element if _local(child) == name)


def _sub_list_paragraphs(element: ElementTree.Element) -> list[ElementTree.Element]:
    return [p for sub_list in _children(element, "subList") for p in _children(sub_list, "p")]


def _text_of(t_element: ElementTree.Element) -> str:
    pieces = [t_element.text or ""]
    for child in t_element:
        pieces.append(_INLINE_CHARS.get(_local(child), ""))
        pieces.append(child.tail or "")
    return "".join(pieces)


def _paragraph_parts(paragraph: ElementTree.Element) -> tuple[str, list[ElementTree.Element]]:
    raw: list[str] = []
    controls: list[ElementTree.Element] = []
    for run in _children(paragraph, "run"):
        for child in run:
            name = _local(child)
            if name == "t":
                raw.append(_text_of(child))
            elif name == "ctrl":
                controls.extend(c for c in child if _local(c) not in _INLINE_CONTROLS)
            else:
                controls.append(child)
    return plain_paragraph_text("".join(raw)), controls


def _section_roots(data: bytes) -> list[tuple[int, ElementTree.Element]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            numbered = sorted(
                (int(match.group(1)), name) for name in archive.namelist() if (match := _SECTION_FILE.fullmatch(name))
            )
            return [(number, ElementTree.fromstring(archive.read(name))) for number, name in numbered]
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as error:
        raise ParseError(ErrorCode.CORRUPT, f"hwpx 구역 XML을 읽지 못했다: {error}") from error


class _TreeBuilder:
    def __init__(self, outline_levels: dict[str, int]) -> None:
        self.furniture: list[HwpxNode] = []
        self.notes: list[HwpxNode] = []
        #: 머리 종류가 개요인 문단 모양 id → 개요 수준(0부터).
        self.outline_levels = outline_levels

    def paragraphs(
        self, paragraphs: Iterable[ElementTree.Element], section: int, container: str | None, kind: Kind, start: int = 0
    ) -> list[HwpxNode]:
        nodes: list[HwpxNode] = []
        for number, paragraph in enumerate(paragraphs, start):
            paragraph_address = (
                address.hwp_paragraph(section, number)
                if container is None
                else address.hwp_inner_paragraph(container, number)
            )
            text, controls = _paragraph_parts(paragraph)
            outline = self.outline_levels.get(paragraph.get("paraPrIDRef", "")) if kind == Kind.PARAGRAPH else None
            if outline is not None and text.strip():
                level = min(outline + 1, _MAX_HEADING_LEVEL)
                nodes.append(HwpxNode(paragraph_address, Kind.HEADING, text=text, heading_level=level))
            else:
                nodes.append(HwpxNode(paragraph_address, kind, text=text))
            for control_number, control in enumerate(controls):
                nodes.extend(self.control(control, section, address.hwp_control(paragraph_address, control_number)))
        return nodes

    def control(self, control: ElementTree.Element, section: int, control_address: str) -> list[HwpxNode]:
        name = _local(control)
        if name == "tbl":
            return self.table(control, section, control_address)
        if name in _SHAPES:
            return self.shape(control, section, control_address)
        if name == "equation":
            script = next(_children(control, "script"), None)
            return [HwpxNode(control_address, Kind.FORMULA, text=script.text or "" if script is not None else None)]
        if name in _FURNITURE or name in _NOTES:
            kind = _FURNITURE.get(name) or _NOTES[name]
            children = self.paragraphs(_sub_list_paragraphs(control), section, control_address, Kind.PARAGRAPH)
            (self.furniture if name in _FURNITURE else self.notes).append(
                HwpxNode(control_address, kind, children=children)
            )
        return []

    def captions(self, owner: ElementTree.Element, section: int, owner_address: str, start: int = 0) -> list[HwpxNode]:
        paragraphs = [p for caption in _children(owner, "caption") for p in _sub_list_paragraphs(caption)]
        return self.paragraphs(paragraphs, section, owner_address, Kind.CAPTION, start)

    def table(self, table: ElementTree.Element, section: int, control_address: str) -> list[HwpxNode]:
        cells: list[HwpxNode] = []
        for row in _children(table, "tr"):
            for cell in _children(row, "tc"):
                cell_address_element = next(_children(cell, "cellAddr"))
                cell_address = address.hwp_cell(
                    control_address,
                    int(cell_address_element.get("rowAddr", 0)),
                    int(cell_address_element.get("colAddr", 0)),
                )
                children = self.paragraphs(_sub_list_paragraphs(cell), section, cell_address, Kind.PARAGRAPH)
                cells.append(HwpxNode(cell_address, Kind.TABLE_CELL, children=children))
        return [HwpxNode(control_address, Kind.TABLE, children=cells), *self.captions(table, section, control_address)]

    def shape(self, shape: ElementTree.Element, section: int, control_address: str) -> list[HwpxNode]:
        captions = self.captions(shape, section, control_address)
        text_paragraphs: list[ElementTree.Element] = []
        has_picture = False
        for component in _shape_components(shape):
            has_picture |= _local(component) == "pic"
            for draw_text in _children(component, "drawText"):
                text_paragraphs += _sub_list_paragraphs(draw_text)
        caption_count = sum(len(_sub_list_paragraphs(caption)) for caption in _children(shape, "caption"))
        text = self.paragraphs(text_paragraphs, section, control_address, Kind.PARAGRAPH, start=caption_count)
        kind = Kind.PICTURE if has_picture and not text else Kind.TEXT_BOX if text else Kind.SHAPE
        return [HwpxNode(control_address, kind, children=text), *captions]


def _shape_components(shape: ElementTree.Element) -> Iterator[ElementTree.Element]:
    """묶음 개체(container) 안의 개체까지 차례대로. 글상자 문단 안의 개체는 그 문단의 컨트롤이라 들어가지 않는다."""
    yield shape
    for child in shape:
        if _local(child) in _SHAPES:
            yield from _shape_components(child)


def _outline_levels(data: bytes) -> dict[str, int]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            header = ElementTree.fromstring(archive.read("Contents/header.xml"))
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as error:
        raise ParseError(ErrorCode.CORRUPT, f"hwpx header.xml을 읽지 못했다: {error}") from error
    levels: dict[str, int] = {}
    for shape in header.iter():
        if _local(shape) != "paraPr":
            continue
        # 개요 8~10수준은 hp:switch 안에 hp:case(개요)와 hp:default(없음)로 함께 저장된다. 앞의 hp:case를 쓴다.
        heading = next((element for element in shape.iter() if _local(element) == "heading"), None)
        if heading is not None and heading.get("type") == "OUTLINE":
            levels[shape.get("id", "")] = int(heading.get("level", "0"))
    return levels


def read_tree(data: bytes) -> HwpxTree:
    builder = _TreeBuilder(_outline_levels(data))
    body = [
        HwpxNode(
            address.hwp_section(number),
            Kind.SECTION,
            children=builder.paragraphs(_children(root, "p"), number, None, Kind.PARAGRAPH),
        )
        for number, root in _section_roots(data)
    ]
    return HwpxTree(body, builder.furniture, builder.notes)
