"""hwpx(OWPML) 구역 XML에서 hwp5 TreeBuilder와 같은 문서 모델 요소 트리를 만든다.

컨트롤 번호는 hwp5 문단의 확장 컨트롤(CTRL_HEADER) 차례와 맞아야 하므로, hwp5에서 CTRL_HEADER가 되는 XML 요소만 센다.
"""

from __future__ import annotations

import dataclasses
import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from xml.etree import ElementTree

from docengine.engines.hwp import plain_paragraph_text
from docengine.engines.hwp.headings import ParagraphLook, look_headings
from docengine.engines.hwp.markers import is_layout_table
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, open_zip_archive
from docengine.engines.ooxml import parse_part
from docengine.errors import ErrorCode, ParseError
from docengine.model import Border, Borders, CellInfo, FormatCode, HeadingSource, Kind, TableInfo, address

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
#: 요소 하나를 기록 몇 개로 칠지. docx·pptx·ODF 엔진의 값과 같다. 기록은 XML 요소 수에 이 값×문서 모델 요소 수를 더한다.
ELEMENT_RECORD_WEIGHT = 4
#: 칸 테두리 모양(header.xml borderFill)은 아직 읽지 않는다. 표의 행·열·병합만 markdown에 쓰인다.
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)


@dataclass
class HwpxNode:
    id: str
    kind: Kind
    text: str | None = None
    children: list[HwpxNode] = field(default_factory=list)
    heading_level: int | None = None
    heading_source: HeadingSource | None = None
    table: TableInfo | None = None
    cell: CellInfo | None = None
    #: 제목 판정에 쓰는 문단 겉모양. 글자 모양을 읽지 못한 문단과 문단이 아닌 요소는 None.
    look: ParagraphLook | None = None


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


def _paragraph_parts(paragraph: ElementTree.Element) -> tuple[str, list[ElementTree.Element], list[str]]:
    """문단 글, hwp5 CTRL_HEADER가 되는 컨트롤, 공백 아닌 글자를 담은 run의 charPrIDRef."""
    raw: list[str] = []
    controls: list[ElementTree.Element] = []
    shapes: list[str] = []
    for run in _children(paragraph, "run"):
        for child in run:
            name = _local(child)
            if name == "t":
                piece = _text_of(child)
                raw.append(piece)
                if piece.strip():
                    shapes.append(run.get("charPrIDRef", ""))
            elif name == "ctrl":
                controls.extend(c for c in child if _local(c) not in _INLINE_CONTROLS)
            else:
                controls.append(child)
    return plain_paragraph_text("".join(raw)), controls, shapes


class _ElementTreeCollector:
    """parse_part가 넘기는 요소를 지역 이름 태그의 ElementTree로 모으고, 시작 태그마다 기록 하나를 센다."""

    def __init__(self, guard: LimitGuard) -> None:
        self._builder = ElementTree.TreeBuilder()
        self._guard = guard

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        self._guard.add_records()
        self._builder.start(local_name, attributes)

    def end(self, local_name: str) -> None:
        self._builder.end(local_name)

    def text(self, characters: str) -> None:
        self._builder.data(characters)

    def root(self) -> ElementTree.Element:
        return self._builder.close()


def _parsed_part(archive: zipfile.ZipFile, name: str, guard: LimitGuard) -> ElementTree.Element:
    """풀린 XML 바이트와 요소 수를 상한 감시기로 세며 읽는다(REQ-ENG-004). DTD가 있는 부품은 OOXML처럼 받지 않는다."""
    # 부품을 다 풀거나 트리를 다 만든 뒤에 세면 메모리를 이미 쓴 뒤라, 조각을 풀 때마다 파서에 넘기기 전에 센다.
    collector = _ElementTreeCollector(guard)
    parse_part(archive, name, collector, guard, "hwpx")
    return collector.root()


def _section_roots(archive: zipfile.ZipFile, guard: LimitGuard) -> list[tuple[int, ElementTree.Element]]:
    numbered = sorted(
        (int(match.group(1)), name) for name in archive.namelist() if (match := _SECTION_FILE.fullmatch(name))
    )
    return [(number, _parsed_part(archive, name, guard)) for number, name in numbered]


@dataclass(frozen=True)
class _HeaderStyles:
    #: 머리 종류가 개요인 문단 모양 id → 개요 수준(0부터).
    outline_levels: dict[str, int]
    #: 글자 모양 id → (크기 pt, 굵게). 크기는 hwp5 TextRun.size와 같이 기준 크기에 한글 상대 크기를 곱한다.
    char_shapes: dict[str, tuple[float, bool]]
    #: 스타일 id → 이름(hwp5 Style.local_name).
    style_names: dict[str, str]


class _TreeBuilder:
    def __init__(self, styles: _HeaderStyles) -> None:
        self.furniture: list[HwpxNode] = []
        self.notes: list[HwpxNode] = []
        self.outline_levels = styles.outline_levels
        self.styles = styles

    def look_of(self, paragraph: ElementTree.Element, text: str, shapes: list[str]) -> ParagraphLook | None:
        if not shapes or any(shape not in self.styles.char_shapes for shape in shapes):
            return None
        found = [self.styles.char_shapes[shape] for shape in shapes]
        style_name = self.styles.style_names.get(paragraph.get("styleIDRef", ""), "")
        return ParagraphLook(text, style_name, max(size for size, _ in found), all(bold for _, bold in found))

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
            text, controls, shapes = _paragraph_parts(paragraph)
            outline = self.outline_levels.get(paragraph.get("paraPrIDRef", "")) if kind == Kind.PARAGRAPH else None
            if outline is not None and text.strip():
                level = min(outline + 1, _MAX_HEADING_LEVEL)
                nodes.append(
                    HwpxNode(
                        paragraph_address,
                        Kind.HEADING,
                        text=text,
                        heading_level=level,
                        heading_source=HeadingSource.OUTLINE_LEVEL,
                    )
                )
            else:
                look = self.look_of(paragraph, text, shapes) if kind == Kind.PARAGRAPH else None
                nodes.append(HwpxNode(paragraph_address, kind, text=text, look=look))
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
                row_number = int(cell_address_element.get("rowAddr", 0))
                col_number = int(cell_address_element.get("colAddr", 0))
                cell_address = address.hwp_cell(control_address, row_number, col_number)
                span = next(_children(cell, "cellSpan"), None)
                info = CellInfo(
                    row=row_number,
                    col=col_number,
                    row_span=max(int(span.get("rowSpan", 1)) if span is not None else 1, 1),
                    col_span=max(int(span.get("colSpan", 1)) if span is not None else 1, 1),
                    header=cell.get("header") == "1",
                    borders=_NO_BORDERS,
                )
                children = self.paragraphs(_sub_list_paragraphs(cell), section, cell_address, Kind.PARAGRAPH)
                cells.append(HwpxNode(cell_address, Kind.TABLE_CELL, children=children, cell=info))
        cols = max(int(table.get("colCnt", 1)), 1)
        info_table = TableInfo(
            max(int(table.get("rowCnt", 1)), 1),
            cols,
            layout_table=is_layout_table(cols, ["".join(_all_text(cell)) for cell in cells]),
        )
        return [
            HwpxNode(control_address, Kind.TABLE, children=cells, table=info_table),
            *self.captions(table, section, control_address),
        ]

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


def _all_text(node: HwpxNode) -> Iterator[str]:
    if node.text:
        yield node.text
    for child in node.children:
        yield from _all_text(child)


def _header_styles(archive: zipfile.ZipFile, guard: LimitGuard) -> _HeaderStyles:
    header = _parsed_part(archive, "Contents/header.xml", guard)
    levels: dict[str, int] = {}
    char_shapes: dict[str, tuple[float, bool]] = {}
    style_names: dict[str, str] = {}
    for shape in header.iter():
        name = _local(shape)
        if name == "paraPr":
            # 개요 8~10수준은 hp:switch 안에 hp:case(개요)와 hp:default(없음)로 함께 저장된다. 앞의 hp:case를 쓴다.
            heading = next((element for element in shape.iter() if _local(element) == "heading"), None)
            if heading is not None and heading.get("type") == "OUTLINE":
                levels[shape.get("id", "")] = int(heading.get("level", "0"))
        elif name == "charPr":
            relative = next((element for element in shape if _local(element) == "relSz"), None)
            ratio = int(relative.get("hangul", "100")) if relative is not None else 100
            size = round(int(shape.get("height", "1000")) / 100 * ratio / 100, 3)
            char_shapes[shape.get("id", "")] = (size, any(_local(element) == "bold" for element in shape))
        elif name == "style":
            style_names[shape.get("id", "")] = shape.get("name", "")
    return _HeaderStyles(levels, char_shapes, style_names)


def _check_xml_declared_size(archive: zipfile.ZipFile, guard: LimitGuard) -> None:
    """엔진이 읽는 XML 부품(Contents/header.xml·Contents/section*.xml)의 선언 크기 합을 풀기 전에 검사한다."""
    declared = sum(
        info.file_size
        for info in archive.infolist()
        if info.filename == "Contents/header.xml" or _SECTION_FILE.fullmatch(info.filename)
    )
    if declared > guard.limits.max_expanded_bytes:
        raise ParseError(
            ErrorCode.LIMIT_EXCEEDED,
            f"hwpx XML 부품 선언 크기 합({declared}바이트)이 상한 {guard.limits.max_expanded_bytes}바이트를 넘었다",
        )


def read_tree(data: bytes, guard: LimitGuard | None = None) -> HwpxTree:
    """guard가 없으면 hwpx 기본 상한으로 센다. 부품을 상한 없이 통째로 풀지 않기 위해서다."""
    guard = guard or LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    try:
        archive = open_zip_archive(data, guard.limits)
    except zipfile.BadZipFile as error:
        raise ParseError(ErrorCode.CORRUPT, f"hwpx ZIP을 읽지 못했다: {error}") from error
    with archive:
        _check_xml_declared_size(archive, guard)
        builder = _TreeBuilder(_header_styles(archive, guard))
        body = [
            HwpxNode(
                address.hwp_section(number),
                Kind.SECTION,
                children=builder.paragraphs(_children(root, "p"), number, None, Kind.PARAGRAPH),
            )
            for number, root in _section_roots(archive, guard)
        ]
    _promote_by_look(body)
    tree = HwpxTree(body, builder.furniture, builder.notes)
    guard.add_records(ELEMENT_RECORD_WEIGHT * sum(1 for _ in _all_nodes([*tree.body, *tree.furniture, *tree.notes])))
    return tree


def _promote_by_look(body: list[HwpxNode]) -> None:
    """hwp5 TreeBuilder._promote_by_look과 같은 규칙: 표 밖에 개요 제목이 없는 문서에서만 겉모양으로 제목을 고른다."""
    if any(node.heading_level for node in _outside_tables(body)):
        return
    promoted = look_headings(body, lambda node: node.look)
    for node, level, source in promoted.headings:
        node.kind, node.heading_level, node.heading_source = Kind.HEADING, level, source
    # 제목이 든 상자를 md가 표로 내면 청크 나누기가 그 제목을 보지 못한다. 배치용 표는 md가 본문과 제목 줄로 낸다.
    for box in promoted.boxes:
        if box.table is not None:
            box.table = dataclasses.replace(box.table, layout_table=True)


def _outside_tables(nodes: Iterable[HwpxNode]) -> Iterator[HwpxNode]:
    for node in nodes:
        yield node
        if node.kind is not Kind.TABLE:
            yield from _outside_tables(node.children)


def _all_nodes(nodes: Iterable[HwpxNode]) -> Iterator[HwpxNode]:
    for node in nodes:
        yield node
        yield from _all_nodes(node.children)
