"""docx의 블록(문단·표·수식)과 그 안의 글, 글상자, 그림을 문서 모델 요소로 옮긴다."""

import hashlib
import posixpath
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from docengine.engines.base import EngineContext
from docengine.engines.docx.numbering import MAX_LEVEL, Marker, NumberCounters, Numbering
from docengine.engines.docx.styles import RunStyle, Styles, apply_run_properties, outline_heading
from docengine.engines.docx.tree import XmlNode, int_value
from docengine.engines.flow_document import flow_element, group_lists
from docengine.engines.math_latex import omml_to_latex
from docengine.engines.ooxml import ZIP_READ_ERRORS, Relationship, corrupt, require_entry_room, resolve_target
from docengine.errors import WarningCode
from docengine.model import (
    Border,
    Borders,
    CellInfo,
    Element,
    Kind,
    ListItemInfo,
    NoteRef,
    NumberingInfo,
    TableInfo,
    TextRun,
    WarningRecord,
    address,
)

#: 요소 하나를 XML 노드 몇 개로 칠지. 측정함: 이 값에서 최소 문단만 있는 합성 docx도 limits.py의 docx 상한 안에서 RSS 2GiB를 넘지 않았다.
ELEMENT_RECORD_WEIGHT = 4
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
_MATH_NODES = frozenset({"oMath", "oMathPara"})
_WRAPPERS = frozenset({"customXml", "smartTag", "ins", "moveTo"})
_PROPERTY_NODES = frozenset({"pPr", "rPr", "sdtPr", "sdtEndPr", "fldData"})
#: Word가 자동 생성 설명 뒤에 붙이는 안내 문구. 그림을 설명하지 않으므로 대체 글에서 뺀다. 영어 판 문구만 표본에서 확인했다.
_GENERATED_ALT_NOTICE = re.compile(
    r"\s*(?:Description automatically generated(?: with [a-z ]*confidence)?|AI-generated content may be incorrect\.?)\s*$",
    re.IGNORECASE,
)
_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".emf": "image/emf",
    ".wmf": "image/wmf",
    ".svg": "image/svg+xml",
}


@dataclass(frozen=True)
class _Picture:
    alt: str
    relationship_id: str | None


@dataclass
class _InlineContent:
    pieces: list[str] = field(default_factory=list)
    length: int = 0
    runs: list[TextRun] = field(default_factory=list)
    note_refs: list[NoteRef] = field(default_factory=list)
    comment_ids: list[str] = field(default_factory=list)
    boxes: list[XmlNode] = field(default_factory=list)
    pictures: list[_Picture] = field(default_factory=list)
    formulas: list[XmlNode] = field(default_factory=list)
    has_visible_text: bool = False
    pending_alt: str = ""

    def append(self, added: str) -> None:
        self.pieces.append(added)
        self.length += len(added)

    def add_run(self, start: int, style: RunStyle) -> None:
        if self.length == start:
            return
        self.has_visible_text = self.has_visible_text or not style.hidden
        last = self.runs[-1] if self.runs else None
        run = TextRun(
            start, self.length, style.bold, style.italic, style.underline, style.strike,
            style.color, style.font_name, style.size, style.script,
        )  # fmt: skip
        if last is not None and last.end == start and replace(last, start=start, end=self.length) == run:
            self.runs[-1] = replace(last, end=self.length)
        else:
            self.runs.append(run)


def unwrapped(node: XmlNode) -> Iterator[XmlNode]:
    """블록·행·칸을 감싼 내용 제어, 변경 추적, 대체 표현을 벗긴다. mc:Fallback은 트리에 들어오지 않는다."""
    for child in node.children:
        if child.name == "sdt":
            content = child.child("sdtContent")
            if content is not None:
                yield from unwrapped(content)
        elif child.name == "AlternateContent":
            choice = child.child("Choice")
            if choice is not None:
                yield from unwrapped(choice)
        elif child.name in _WRAPPERS:
            yield from unwrapped(child)
        else:
            yield child


def _math_text(node: XmlNode) -> str:
    return "".join(descendant.text for descendant in node.iter_descendants() if descendant.name == "t")


class BlockReader:
    def __init__(
        self,
        archive: zipfile.ZipFile,
        ctx: EngineContext,
        styles: Styles,
        numbering: Numbering,
        footnote_addresses: dict[str, str],
        endnote_addresses: dict[str, str],
    ) -> None:
        self._archive = archive
        self._ctx = ctx
        self._styles = styles
        self._numbering = numbering
        self._footnotes = footnote_addresses
        self._endnotes = endnote_addresses
        self._names = frozenset(archive.namelist())
        self._counters = NumberCounters(numbering)
        self._part = ""
        self._relationships: dict[str, Relationship] = {}
        self._emitted_images: dict[str, str] = {}
        #: 아직 어느 문단도 참조하지 않은 메모. 참조를 만나면 그 문단의 자식이 된다.
        self.pending_comments: dict[str, Element] = {}
        self.warnings: list[WarningRecord] = []

    def start_part(self, part: str, relationships: dict[str, Relationship]) -> None:
        self._part = part
        self._relationships = relationships
        self._counters = NumberCounters(self._numbering)

    def blocks(self, container: XmlNode, prefix: str | None, parent_cell: str | None = None) -> tuple[Element, ...]:
        """prefix가 None이면 본문이다. 본문 블록은 XML 위치 b{n}으로, 그 밖은 종류별 번호로 주소를 정한다."""
        elements: list[Element] = []
        counts = {"p": 0, "tbl": 0, "m": 0}
        for index, node in enumerate(unwrapped(container)):
            tag = "m" if node.name in _MATH_NODES else node.name
            if tag not in counts:
                continue
            nth = counts[tag]
            counts[tag] += 1
            if prefix is not None:
                block_address = address.docx_child(prefix, tag, nth)
            elif tag == "tbl":
                block_address = address.docx_child(address.docx_block(index), "tbl", 0)
            else:
                block_address = address.docx_block(index)
            element = self._block(node, tag, block_address, parent_cell)
            if element is not None:
                self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
                elements.append(element)
        return tuple(group_lists(elements))

    def _block(self, node: XmlNode, tag: str, block_address: str, parent_cell: str | None) -> Element | None:
        if tag == "p":
            return self._paragraph(node, block_address)
        if tag == "tbl":
            return self._table(node, block_address, parent_cell)
        return self._formula(node, block_address)

    def _formula(self, node: XmlNode, formula_address: str) -> Element:
        latex = omml_to_latex(node)
        if latex is None:
            self.warnings.append(
                WarningRecord(
                    WarningCode.UNSUPPORTED_CONTROL, "수식을 LaTeX로 옮기지 못해 latex를 비웠다", formula_address
                )
            )
        return flow_element(formula_address, Kind.FORMULA, _math_text(node) or None, latex=latex)

    def _collect_inline(self, node: XmlNode, content: _InlineContent, paragraph_style: str | None) -> None:
        for child in node.children:
            if child.name == "r":
                self._collect_run(child, content, paragraph_style)
            elif child.name in _MATH_NODES:
                content.formulas.append(child)
            elif child.name not in _PROPERTY_NODES:
                self._collect_inline(child, content, paragraph_style)

    def _collect_run(self, run: XmlNode, content: _InlineContent, paragraph_style: str | None) -> None:
        properties = run.child("rPr")
        character_style = properties.child_value("rStyle") if properties is not None else None
        style = apply_run_properties(self._styles.run_style(paragraph_style, character_style), properties)
        start = content.length
        self._collect_run_content(run, content, in_run=True)
        content.add_run(start, style)

    def _collect_run_content(self, node: XmlNode, content: _InlineContent, in_run: bool = False) -> None:
        for child in node.children:
            match child.name:
                case "t":
                    content.append(child.text)
                case "br" | "cr":
                    content.append("\n")
                case "tab" if in_run:
                    content.append("\t")
                case "noBreakHyphen":
                    content.append("-")
                case "footnoteReference" | "endnoteReference":
                    self._note_reference(child, content)
                case "commentReference":
                    if (comment_id := child.attribute("id")) is not None:
                        content.comment_ids.append(comment_id)
                case "txbxContent":
                    content.boxes.append(child)
                case "docPr" | "cNvPr" | "shape":
                    content.pending_alt = child.attribute("descr") or child.attribute("alt") or content.pending_alt
                    # VML v:shape는 그림(v:imagedata)과 글상자(v:textbox)를 자식으로 담는다.
                    self._collect_run_content(child, content)
                case "blip" | "imagedata":
                    reference = child.attribute("embed") or child.attribute("link") or child.attribute("id")
                    content.pictures.append(_Picture(content.pending_alt, reference))
                case "oMath" | "oMathPara":
                    content.formulas.append(child)
                case "rPr" | "pPr":
                    pass
                case "p":
                    # DrawingML 도형 글의 a:p. 문단 경계에서 단어가 붙지 않게 줄을 바꾼다.
                    self._collect_run_content(child, content)
                    content.append("\n")
                case _:
                    self._collect_run_content(child, content)

    def _note_reference(self, node: XmlNode, content: _InlineContent) -> None:
        targets = self._footnotes if node.name == "footnoteReference" else self._endnotes
        note_address = targets.get(node.attribute("id") or "")
        if note_address is not None:
            content.note_refs.append(NoteRef(content.length, note_address))

    def _inline_children(self, content: _InlineContent, owner: str) -> tuple[Element, ...]:
        children: list[Element] = []
        for index, box in enumerate(content.boxes):
            box_address = address.docx_child(owner, "txbx", index)
            children.append(flow_element(box_address, Kind.TEXT_BOX, children=self.blocks(box, box_address)))
        for index, picture in enumerate(content.pictures):
            image_ref = self._emit_picture(picture)
            alt = _GENERATED_ALT_NOTICE.sub("", picture.alt) or None
            children.append(
                flow_element(address.docx_child(owner, "pic", index), Kind.PICTURE, alt, image_ref=image_ref)
            )
        for index, formula in enumerate(content.formulas):
            children.append(self._formula(formula, address.docx_child(owner, "m", index)))
        for comment_id in content.comment_ids:
            if (comment := self.pending_comments.pop(comment_id, None)) is not None:
                children.append(comment)
        return tuple(children)

    def _emit_picture(self, picture: _Picture) -> str | None:
        # 외부 관계(TargetMode="External")는 어떤 경우에도 열지 않는다.
        relationship = self._relationships.get(picture.relationship_id or "")
        if relationship is None or relationship.external:
            return None
        part = resolve_target(self._part, relationship.target)
        if part not in self._names:
            return None
        if part in self._emitted_images:
            return self._emitted_images[part]
        try:
            image = self._ctx.guard.read_zip_member(self._archive, part)
        except ZIP_READ_ERRORS as error:
            raise corrupt(f"그림 부품 {part}을 풀 수 없다: {error}") from error
        digest = hashlib.sha256(image).hexdigest()
        self._emitted_images[part] = digest
        media_type = _MEDIA_TYPES.get(posixpath.splitext(part)[1].lower(), "application/octet-stream")
        self._ctx.emit_image(digest, image, media_type)
        return digest

    def _next_marker(self, properties: XmlNode | None, style_id: str | None) -> Marker | None:
        reference = properties.child("numPr") if properties is not None else None
        num_id = reference.child_value("numId") if reference is not None else None
        level = int_value(reference.child("ilvl")) if reference is not None else None
        if num_id is None:
            inherited = self._styles.numbering_reference(style_id)
            if inherited is None:
                return None
            num_id = inherited[0]
            level = inherited[1] if level is None else level
        return self._counters.next_marker(num_id, min(max(level or 0, 0), MAX_LEVEL))

    def _paragraph(self, node: XmlNode, paragraph_address: str) -> Element | None:
        properties = node.child("pPr")
        style_id = properties.child_value("pStyle") if properties is not None else None
        content = _InlineContent()
        self._collect_inline(node, content, style_id)
        text = "".join(content.pieces)
        marker = self._next_marker(properties, style_id)
        children = self._inline_children(content, paragraph_address)
        fields = {
            "runs": tuple(content.runs),
            "note_refs": tuple(content.note_refs),
            "hidden": bool(text) and not content.has_visible_text,
        }
        if text.strip():
            heading = outline_heading(properties) if properties is not None else None
            heading = heading or self._styles.heading(style_id)
            if heading is not None:
                numbering = None
                if marker is not None and marker.text:
                    numbering = NumberingInfo(marker.text, marker.scheme, marker.level)
                return flow_element(
                    paragraph_address, Kind.HEADING, text, heading=heading, numbering=numbering, children=children,
                    **fields,
                )  # fmt: skip
        if marker is not None and (text.strip() or children):
            item = ListItemInfo(marker.text, marker.level, marker.marker_type)
            return flow_element(
                paragraph_address, Kind.LIST_ITEM, text or None, list_item=item, children=children, **fields
            )
        if text.strip():
            return flow_element(paragraph_address, Kind.PARAGRAPH, text, children=children, **fields)
        return self._blank_paragraph(content, paragraph_address, children)

    def _blank_paragraph(
        self, content: _InlineContent, paragraph_address: str, children: tuple[Element, ...]
    ) -> Element | None:
        """글이 없는 문단은 수식 하나면 그 수식 요소로, 자식이 있으면 빈 문단으로 두고, 아무것도 없으면 요소를 만들지 않는다."""
        if not children:
            return None
        if len(children) == 1 and len(content.formulas) == 1:
            only = children[0]
            if only.latex is None:
                self.warnings[-1] = replace(self.warnings[-1], source_address=paragraph_address)
            return flow_element(paragraph_address, Kind.FORMULA, only.text, latex=only.latex)
        return flow_element(paragraph_address, Kind.PARAGRAPH, children=children)

    def _table(self, node: XmlNode, table_address: str, parent_cell: str | None) -> Element | None:
        layout = _TableLayout.read(node)
        if layout.rows == 0 or layout.cols == 0:
            return None
        # 큰 gridSpan 값이 칸 채우기에서 메모리를 채우지 못하게 만들기 전에 막는다.
        require_entry_room(layout.rows * layout.cols, self._ctx.guard, "표 격자 칸")
        cells: list[Element] = []
        taken: set[tuple[int, int]] = set()
        for entry in layout.cells:
            taken.update(entry.slots())
            cell_address = address.docx_cell(table_address, entry.row, entry.col)
            self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
            cells.append(
                flow_element(
                    cell_address,
                    Kind.TABLE_CELL,
                    cell=CellInfo(entry.row, entry.col, entry.row_span, entry.col_span, entry.header, _NO_BORDERS),
                    children=self.blocks(entry.node, cell_address, cell_address),
                )
            )
        for row in range(layout.rows):
            for col in range(layout.cols):
                if (row, col) not in taken:
                    filler = address.docx_cell(table_address, row, col)
                    self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
                    info = CellInfo(row, col, 1, 1, False, _NO_BORDERS)
                    cells.append(flow_element(filler, Kind.TABLE_CELL, cell=info))
        cells.sort(key=lambda cell: (cell.cell.row, cell.cell.col) if cell.cell else (0, 0))
        return flow_element(
            table_address, Kind.TABLE, table=TableInfo(layout.rows, layout.cols), children=tuple(cells),
            parent_cell=parent_cell,
        )  # fmt: skip


@dataclass
class _CellEntry:
    node: XmlNode
    row: int
    col: int
    col_span: int
    header: bool
    row_span: int = 1

    def slots(self) -> Iterator[tuple[int, int]]:
        for row in range(self.row, self.row + self.row_span):
            for col in range(self.col, self.col + self.col_span):
                yield row, col


@dataclass
class _TableLayout:
    rows: int
    cols: int
    cells: list[_CellEntry]

    @classmethod
    def read(cls, table: XmlNode) -> "_TableLayout":
        grid = table.child("tblGrid")
        cols = sum(1 for node in grid.children if node.name == "gridCol") if grid is not None else 0
        rows = [node for node in unwrapped(table) if node.name == "tr"]
        cells: list[_CellEntry] = []
        open_merges: dict[int, _CellEntry] = {}
        for row_index, row in enumerate(rows):
            properties = row.child("trPr")
            col = _positive_int(properties.child("gridBefore"), 0) if properties is not None else 0
            header = properties is not None and properties.child("tblHeader") is not None
            continued: dict[int, _CellEntry] = {}
            for cell in unwrapped(row):
                if cell.name != "tc":
                    continue
                cell_properties = cell.child("tcPr")
                span = max(_positive_int(cell_properties.child("gridSpan"), 1), 1) if cell_properties is not None else 1
                merge = cell_properties.child("vMerge") if cell_properties is not None else None
                opened = open_merges.get(col)
                # 폭이 같을 때만 잇는다. 폭이 다른 칸을 이으면 옆 칸과 겹쳐 표 불변식이 깨진다.
                if (
                    merge is not None
                    and merge.attribute("val") != "restart"
                    and opened is not None
                    and opened.col_span == span
                ):
                    opened.row_span += 1
                    continued[col] = opened
                else:
                    entry = _CellEntry(cell, row_index, col, span, header)
                    cells.append(entry)
                    if merge is not None:
                        continued[col] = entry
                col += span
            open_merges = continued
            after = _positive_int(properties.child("gridAfter"), 0) if properties is not None else 0
            cols = max(cols, col + after)
        return cls(len(rows), cols, cells)


def _positive_int(node: XmlNode | None, default: int) -> int:
    value = int_value(node)
    return default if value is None or value < 0 else value
