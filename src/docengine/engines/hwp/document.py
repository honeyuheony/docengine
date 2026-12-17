"""hwp5 레코드에서 문서 모델 요소 트리를 만든다. 요소 id는 원본 주소(docengine.model.address)다."""

from __future__ import annotations

import dataclasses
import difflib
import itertools
import re
from array import array
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from docengine.engines.hwp.binary import HwpDocument, RecordView, record_id, subtree_end, tags
from docengine.engines.hwp.binary.models.controls import (
    CaptionListHeader,
    CellListHeader,
    EqEdit,
    FieldCtrl,
    Table,
    TextBoxListHeader,
)
from docengine.engines.hwp.binary.models.docinfo import BorderLine
from docengine.engines.hwp.binary.structure import Paragraph
from docengine.engines.hwp.equation import to_latex
from docengine.engines.hwp.headings import ParagraphLook, look_headings
from docengine.engines.hwp.markers import drawn_marker, is_layout_table, scheme_of, typed_list_marker, typed_number
from docengine.engines.hwp.pages import LinePiece
from docengine.engines.hwp.text import plain_paragraph_text
from docengine.engines.hwp_layout.layout import FIELD_BEGIN, FIELD_END, FIELD_MODIFIED
from docengine.engines.hwp_layout.styles import colorref
from docengine.model import (
    Anchor,
    Border,
    Borders,
    Box,
    CellInfo,
    Element,
    GlyphMapEntry,
    HeadingInfo,
    HeadingSource,
    Kind,
    ListItemInfo,
    MarkerType,
    Method,
    NumberingInfo,
    Script,
    TableInfo,
    TextRun,
    address,
)

#: 명세 표26 테두리 굵기 번호 → mm(hwp_layout/borders.py WIDTH_MM과 같은 표).
WIDTH_MM = (0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0)
PT_PER_MM = 72 / 25.4
#: 명세 표25 선 종류 번호 → 정본 테두리 style.
LINE_STYLES = {
    0: "none", 1: "solid", 2: "dash", 3: "dot", 4: "dash_dot", 5: "dash_dot_dot", 6: "long_dash", 7: "circle",
    8: "double", 9: "thin_thick", 10: "thick_thin", 11: "thin_thick_thin", 12: "wave", 13: "double_wave",
    14: "thick_3d", 15: "thick_3d_reverse", 16: "3d", 17: "3d_reverse",
}  # fmt: skip
NO_BORDER = Border("none", 0.0, "#000000")
#: 문단 모양 머리 종류 「개요」(명세 표44 속성1 비트 23~24 값 1).
OUTLINE_HEAD = 1
NUMBER_HEAD = 2
BULLET_HEAD = 3
#: 정본 제목 등급 상한(REQ-MOD-009, 1~9). 한글 개요 10수준은 9로 묶는다.
MAX_HEADING_LEVEL = 9
_NOTE_KINDS = {tags.FOOTNOTE_CTRL: Kind.FOOTNOTE, tags.ctrl_id("en  "): Kind.ENDNOTE}
_FURNITURE_KINDS = {tags.HEADER_CTRL: Kind.HEADER, tags.FOOTER_CTRL: Kind.FOOTER}
#: 요소를 만드는 컨트롤.
_ELEMENT_CONTROLS = frozenset({tags.TABLE_CTRL, tags.GSO_CTRL, tags.EQUATION_CTRL, *_NOTE_KINDS, *_FURNITURE_KINDS})


@dataclass
class Node:
    id: str
    kind: Kind
    text: str | None = None
    table: TableInfo | None = None
    cell: CellInfo | None = None
    parent_cell: str | None = None
    children: list[Node] = field(default_factory=list)
    #: 문단 글에서 확장 컨트롤(각주·자동 번호·수식 등)이 놓인 글자 번호. 대응표가 그 자리에 그려진 글자를 허용한다.
    control_points: frozenset[int] = frozenset()
    runs: tuple[TextRun, ...] = ()
    #: 제목 등급(1~9). 개요 문단이거나, 개요 없는 문서에서 겉모양으로 고른 문단이다.
    heading_level: int | None = None
    heading_source: HeadingSource | None = None
    style_name: str = ""
    latex: str | None = None
    #: 문단 모양의 머리 종류가 번호·글머리표·개요이면 그 종류와 문단 수준(0부터). 표지는 조판이 그린 글줄에서 얻는다.
    head: tuple[int, int] | None = None


@dataclass
class DocumentTree:
    body: list[Node]
    furniture: list[Node]
    notes: list[Node]
    #: binary 원본 위치("구역:index", 문단·표·그림·개체 컨트롤 레코드) → 요소 id.
    located: dict[str, str]
    #: 표 칸 첫 문단의 binary 원본 위치 → 칸 요소 id.
    cell_firsts: dict[str, str]


class _Counter:
    def __init__(self) -> None:
        self.value = 0

    def next(self) -> int:
        self.value += 1
        return self.value - 1


class TreeBuilder:
    def __init__(self, document: HwpDocument) -> None:
        self.document = document
        self.furniture: list[Node] = []
        self.notes: list[Node] = []
        self.located: dict[str, str] = {}
        self.cell_firsts: dict[str, str] = {}
        self.body: list[Node] = []
        self.run_styles: dict[int, TextRun] = {}
        self.progress = self.steps()
        #: (구역, 레코드 끝 index): 이보다 앞선 레코드는 요소를 만들었다.
        self.reached = (-1, 0)
        self._furniture_ids: set[str] = set()
        self._furniture_counted = 0

    def build(self) -> DocumentTree:
        """앞서 element_of·cell_of가 만든 데 이어 나머지 요소를 만든다."""
        for step in self.progress:
            self.reached = step
        self._promote_by_look()
        return DocumentTree(self.body, self.furniture, self.notes, self.located, self.cell_firsts)

    def _promote_by_look(self) -> None:
        """표 밖에 개요 제목이 하나도 없는 문서에서만 스타일 이름·글자 크기·굵기로 고른 문단을 제목으로 올린다."""
        # 서식 표 칸 안의 개요 문단은 md·채점에서 표 칸 글이라, 그것만으로 본문 제목 판정을 끄지 않는다.
        if any(node.heading_level for node in _outside_tables(self.body)):
            return
        promoted = look_headings(self.body, _look_of)
        for node, level, source in promoted.headings:
            node.kind, node.heading_level, node.heading_source = Kind.HEADING, level, source
        # 제목이 든 상자를 md가 표로 내면 청크 나누기가 그 제목을 보지 못한다. 배치용 표는 md가 본문과 제목 줄로 낸다.
        for box in promoted.boxes:
            if box.table is not None:
                box.table = dataclasses.replace(box.table, layout_table=True)

    def element_of(self, located: str) -> str | None:
        """원본 위치("구역:index")의 요소 id. 그 레코드를 담은 맨 위 문단까지만 요소를 만든다."""
        self._read_through(located)
        return self.located.get(located)

    def cell_of(self, located: str) -> str | None:
        """표 칸 첫 문단 원본 위치의 칸 요소 id. 그 레코드를 담은 맨 위 문단까지만 요소를 만든다."""
        self._read_through(located)
        return self.cell_firsts.get(located)

    def in_furniture(self, element_id: str) -> bool:
        """머리말·꼬리말 트리의 요소인지. element_of로 얻은 id면 그 요소를 담은 맨 위 문단을 이미 읽었으므로 맞다."""
        # 머리말 노드는 자식을 다 만든 뒤 furniture에 붙으므로 새로 붙은 노드만 더 센다.
        for node in self.furniture[self._furniture_counted :]:
            self._furniture_ids.update(_subtree_ids(node))
        self._furniture_counted = len(self.furniture)
        return element_id in self._furniture_ids

    def _read_through(self, located: str) -> None:
        section, index = (int(part) for part in located.split(":"))
        while self.reached <= (section, index):
            step = next(self.progress, None)
            if step is None:
                return
            self.reached = step

    def steps(self) -> Iterator[tuple[int, int]]:
        """구역의 맨 위 문단을 하나씩 요소로 만들고, 그때마다 (구역, 지금까지 읽은 레코드 끝 index)를 낸다."""
        for section in self.document.section_numbers:
            records = self.document.section_records(section)
            node = Node(address.hwp_section(section), Kind.SECTION)
            self.body.append(node)
            counter = _Counter()
            for index in range(len(records)):
                if records[index].level == 0 and records[index].tag == tags.PARA_HEADER:
                    node.children += self._paragraph(records, section, index, None, counter, None, Kind.PARAGRAPH)
                    yield section, subtree_end(records, index)

    def _paragraphs(
        self,
        records: list[RecordView],
        section: int,
        start: int,
        end: int,
        level: int,
        container: str | None,
        counter: _Counter,
        parent_cell: str | None,
        kind: Kind,
    ) -> list[Node]:
        """records[start:end]에서 level인 문단마다 [문단, 문단이 담은 개체…] 요소를 차례대로 만든다."""
        nodes: list[Node] = []
        for index in range(start, end):
            record = records[index]
            if record.level == level and record.tag == tags.PARA_HEADER:
                nodes += self._paragraph(records, section, index, container, counter, parent_cell, kind)
        return nodes

    def _paragraph(
        self,
        records: list[RecordView],
        section: int,
        index: int,
        container: str | None,
        counter: _Counter,
        parent_cell: str | None,
        kind: Kind,
    ) -> list[Node]:
        """records[index] 문단과 그 문단이 담은 개체 요소."""
        nodes: list[Node] = []
        number = counter.next()
        paragraph_address = (
            address.hwp_paragraph(section, number)
            if container is None
            else address.hwp_inner_paragraph(container, number)
        )
        paragraph = _without_guide_text(self.document.paragraph(section, index), records)
        styles = self.document.styles.styles
        self.located[record_id(section, index)] = paragraph_address
        # binary 문단 글에는 문단 끝 제어 문자(13)가 글자 그대로 남는다.
        text = paragraph.text.replace("\r", "")
        points = _control_points(paragraph.items, len(text))
        heading_level = (
            self._outline_level(paragraph.para_shape_id) if kind == Kind.PARAGRAPH and text.strip() else None
        )
        nodes.append(
            Node(
                paragraph_address,
                Kind.HEADING if heading_level is not None else kind,
                text=text,
                parent_cell=parent_cell,
                control_points=points,
                heading_level=heading_level,
                heading_source=HeadingSource.OUTLINE_LEVEL if heading_level is not None else None,
                style_name=styles[paragraph.style_id].local_name if 0 <= paragraph.style_id < len(styles) else "",
                head=self._head(paragraph.para_shape_id) if kind == Kind.PARAGRAPH and text.strip() else None,
                runs=self._text_runs(paragraph, len(text)),
            )
        )
        for control_number, control_index in enumerate(paragraph.control_indices):
            control_address = address.hwp_control(paragraph_address, control_number)
            nodes.extend(self._control(records, section, control_index, control_address, parent_cell))
        return nodes

    def _text_runs(self, paragraph: Paragraph, text_length: int) -> tuple[TextRun, ...]:
        """글자 모양 구간을 문단 글 번호로 옮긴 서식 구간. 글자별 길이 합이 문단 글과 다르면 비운다."""
        styles = self.document.styles
        #: (서식, 시작, 끝). 같은 서식이 이어지면 끝만 늘리고, TextRun은 마지막에 한 번 만든다.
        spans: list[tuple[TextRun, int, int]] = []
        position = 0
        for wchar, item in paragraph.items:
            if isinstance(item, str):
                width = len(plain_paragraph_text(item))
            else:
                width = 1 if getattr(item, "code", None) == 9 else 0
            if not width:
                continue
            shape_id = paragraph.char_shape_at(wchar)
            style = self._run_style(shape_id) if 0 <= shape_id < len(styles.char_shapes) else None
            if style is None:
                return ()
            if spans and spans[-1][0] == style:
                spans[-1] = (spans[-1][0], spans[-1][1], position + width)
            else:
                spans.append((style, position, position + width))
            position += width
        if position != text_length:
            return ()
        return tuple(dataclasses.replace(style, start=start, end=end) for style, start, end in spans)

    def _run_style(self, shape_id: int) -> TextRun:
        cached = self.run_styles.get(shape_id)
        if cached is None:
            cached = self.run_styles[shape_id] = self._new_run_style(shape_id)
        return cached

    def _new_run_style(self, shape_id: int) -> TextRun:
        styles = self.document.styles
        shape = styles.char_shapes[shape_id]
        script = Script.SUPERSCRIPT if shape.superscript else Script.SUBSCRIPT if shape.subscript else None
        return TextRun(
            start=0,
            end=0,
            bold=shape.bold,
            italic=shape.italic,
            underline=shape.underline_type != 0,
            strike=shape.strike,
            color=colorref(shape.text_color) or "#000000",
            font_name=styles.face_name(shape, 0),
            size=round(shape.base_size / 100 * shape.rel_sizes[0] / 100, 3),
            script=script,
        )

    def _head(self, para_shape_id: int) -> tuple[int, int] | None:
        shapes = self.document.styles.para_shapes
        if not 0 <= para_shape_id < len(shapes) or shapes[para_shape_id].head_type == 0:
            return None
        return shapes[para_shape_id].head_type, shapes[para_shape_id].level

    def _outline_level(self, para_shape_id: int) -> int | None:
        shapes = self.document.styles.para_shapes
        if not 0 <= para_shape_id < len(shapes) or shapes[para_shape_id].head_type != OUTLINE_HEAD:
            return None
        return min(shapes[para_shape_id].level + 1, MAX_HEADING_LEVEL)

    def _control(
        self, records: list[RecordView], section: int, index: int, control_address: str, parent_cell: str | None
    ) -> list[Node]:
        record = records[index]
        ctrl_id = getattr(record.model, "ctrl_id", 0)
        end = subtree_end(records, index)
        level = record.level + 1
        if ctrl_id in _ELEMENT_CONTROLS:
            # 이 개체가 그린 쪽 항목(hwp_layout Page.item_sources)을 개체 요소에 잇는다.
            self.located[record_id(section, index)] = control_address
        if ctrl_id == tags.TABLE_CTRL:
            return self._table(records, section, index, end, level, control_address, parent_cell)
        if ctrl_id == tags.GSO_CTRL:
            return self._shape(records, section, index, end, level, control_address, parent_cell)
        if ctrl_id == tags.EQUATION_CTRL:
            script = next((r.model.script for r in records[index + 1 : end] if isinstance(r.model, EqEdit)), None)
            latex = to_latex(script) if script else None
            return [Node(control_address, Kind.FORMULA, text=script, parent_cell=parent_cell, latex=latex)]
        if ctrl_id in _FURNITURE_KINDS or ctrl_id in _NOTE_KINDS:
            kind = _FURNITURE_KINDS.get(ctrl_id) or _NOTE_KINDS[ctrl_id]
            children = self._paragraphs(
                records, section, index + 1, end, level, control_address, _Counter(), None, Kind.PARAGRAPH
            )
            node = Node(control_address, kind, children=children)
            (self.furniture if kind in _FURNITURE_KINDS.values() else self.notes).append(node)
            return []
        return []

    def _captions(
        self,
        records: list[RecordView],
        section: int,
        start: int,
        end: int,
        level: int,
        owner: str,
        counter: _Counter,
        parent_cell: str | None,
    ) -> list[Node]:
        nodes: list[Node] = []
        for begin, stop in _lists(records, start, end, level, CaptionListHeader):
            nodes += self._paragraphs(records, section, begin, stop, level, owner, counter, parent_cell, Kind.CAPTION)
        return nodes

    def _table(
        self,
        records: list[RecordView],
        section: int,
        index: int,
        end: int,
        level: int,
        control_address: str,
        parent_cell: str | None,
    ) -> list[Node]:
        table_index = next(
            (i for i in range(index + 1, end) if records[i].level == level and records[i].tag == tags.TABLE), None
        )
        model = records[table_index].model if table_index is not None else None
        rows, cols = (model.rows, model.cols) if isinstance(model, Table) else (1, 1)
        if table_index is not None:
            self.located[record_id(section, table_index)] = control_address
        cells: list[Node] = []
        for begin, stop in _lists(records, index + 1, end, level, CellListHeader):
            header = records[begin - 1].model
            assert isinstance(header, CellListHeader)
            cell_address = address.hwp_cell(control_address, header.row, header.col)
            if begin < stop and records[begin].tag == tags.PARA_HEADER:
                self.cell_firsts[record_id(section, begin)] = cell_address
            info = CellInfo(
                row=header.row,
                col=header.col,
                row_span=max(header.row_span, 1),
                col_span=max(header.col_span, 1),
                header=header.is_header,
                borders=self._borders(header.border_fill_id),
                background=self._background(header.border_fill_id),
            )
            children = self._paragraphs(
                records, section, begin, stop, level, cell_address, _Counter(), cell_address, Kind.PARAGRAPH
            )
            cells.append(Node(cell_address, Kind.TABLE_CELL, cell=info, parent_cell=parent_cell, children=children))
        table = Node(
            control_address,
            Kind.TABLE,
            table=TableInfo(
                max(rows, 1),
                max(cols, 1),
                layout_table=is_layout_table(cols, ["".join(_all_text(cell)) for cell in cells]),
            ),
            parent_cell=parent_cell,
            children=cells,
        )
        return [
            table,
            *self._captions(records, section, index + 1, end, level, control_address, _Counter(), parent_cell),
        ]

    def _shape(
        self,
        records: list[RecordView],
        section: int,
        index: int,
        end: int,
        level: int,
        control_address: str,
        parent_cell: str | None,
    ) -> list[Node]:
        counter = _Counter()
        captions = self._captions(records, section, index + 1, end, level, control_address, counter, parent_cell)
        pictures: list[int] = []
        text: list[Node] = []
        position = index + 1
        # 글상자 문단 안의 개체(CTRL_HEADER)는 그 문단을 만들 때 따로 읽으므로 건너뛴다.
        while position < end:
            record = records[position]
            if record.tag == tags.CTRL_HEADER:
                position = subtree_end(records, position)
                continue
            if record.tag == tags.SHAPE_COMPONENT_PICTURE:
                pictures.append(position)
                self.located[record_id(section, position)] = control_address
            if isinstance(record.model, TextBoxListHeader):
                stop = _sibling_list_end(records, position, end)
                text += self._paragraphs(
                    records,
                    section,
                    position + 1,
                    stop,
                    record.level,
                    control_address,
                    counter,
                    parent_cell,
                    Kind.PARAGRAPH,
                )
                position = stop
                continue
            position += 1
        kind = Kind.PICTURE if pictures and not text else Kind.TEXT_BOX if text else Kind.SHAPE
        return [Node(control_address, kind, parent_cell=parent_cell, children=text), *captions]

    def _background(self, border_fill_id: int) -> str | None:
        """단색 채우기의 면 색. 그러데이션·그림 채우기는 한 색으로 나타낼 수 없어 뺀다."""
        fill = self.document.styles.border_fill(border_fill_id)
        solid = getattr(fill, "solid", None) if fill is not None else None
        return colorref(solid.background_color) if solid is not None else None

    def _borders(self, border_fill_id: int) -> Borders:
        fill = self.document.styles.border_fill(border_fill_id)
        if fill is None:
            return Borders(NO_BORDER, NO_BORDER, NO_BORDER, NO_BORDER)
        return Borders(_border(fill.top), _border(fill.right), _border(fill.bottom), _border(fill.left))


def _border(line: BorderLine | None) -> Border:
    if line is None or line.line_type == 0:
        return NO_BORDER
    width = WIDTH_MM[line.width] if 0 <= line.width < len(WIDTH_MM) else WIDTH_MM[0]
    return Border(
        LINE_STYLES.get(line.line_type, f"type{line.line_type}"),
        round(width * PT_PER_MM, 3),
        colorref(line.color) or "#000000",
    )


def _sibling_list_end(records: list[RecordView], header_index: int, end: int) -> int:
    level = records[header_index].level
    stop = header_index + 1
    while (
        stop < end
        and records[stop].level >= level
        and not (records[stop].level == level and records[stop].tag != tags.PARA_HEADER)
    ):
        stop += 1
    return stop


def _lists(records: list[RecordView], start: int, end: int, level: int, header_type: type) -> list[tuple[int, int]]:
    """level인 header_type LIST_HEADER마다 (첫 문단 위치, 끝 위치). 문단은 LIST_HEADER 뒤 같은 level 형제다."""
    spans: list[tuple[int, int]] = []
    for index in range(start, end):
        record = records[index]
        if record.level == level and record.tag == tags.LIST_HEADER and isinstance(record.model, header_type):
            spans.append((index + 1, _sibling_list_end(records, index, end)))
    return spans


#: 누름틀 명령 문자열의 「Direction:wstring:<글자 수>:<안내문>」.
_FIELD_GUIDE = re.compile(r"Direction:wstring:(\d+):")
#: 글줄에서 문단 글 공백 자리에 놓이는 제어 문자: 묶음 빈칸(30), 고정폭 빈칸(31).
_LINE_SPACES = frozenset("\x1e\x1f")
#: 글줄에 그려지지만 문단 글에는 없는 제어 문자: 하이픈(24).
_LINE_HYPHEN = "\x18"
#: 글자 정렬 표의 칸 수 상한. 2026-11-06 H1 미대응 문단의 최대는 42만 칸이다. 넘는 문단은 대응표를 비운다.
_ALIGNMENT_CELL_LIMIT = 1_000_000
#: 정렬 표에서 닿을 수 없는 칸의 점수.
_UNREACHABLE = -(2**62)


def _outside_tables(nodes: Sequence[Node]) -> Iterator[Node]:
    for node in nodes:
        yield node
        if node.kind is not Kind.TABLE:
            yield from _outside_tables(node.children)


def _subtree_ids(node: Node) -> Iterator[str]:
    yield node.id
    for child in node.children:
        yield from _subtree_ids(child)


def _look_of(node: Node) -> ParagraphLook | None:
    """공백 아닌 글자의 서식. 서식 구간이 글과 어긋나 비었으면 None."""
    text = node.text or ""
    styled = [run for run in node.runs if any(not char.isspace() for char in text[run.start : run.end])]
    if not styled:
        return None
    return ParagraphLook(text, node.style_name, max(run.size for run in styled), all(run.bold for run in styled))


def _all_text(node: Node) -> Iterator[str]:
    if node.text:
        yield node.text
    for child in node.children:
        yield from _all_text(child)


def _list_and_numbering(
    node: Node, pieces: Sequence[LinePiece] | None
) -> tuple[ListItemInfo | None, NumberingInfo | None]:
    """머리 종류 번호·글머리표·개요는 그려진 표지를, 그 밖의 문단은 글 앞머리 표지를 쓴다."""
    if node.kind not in {Kind.PARAGRAPH, Kind.HEADING} or not node.text:
        return None, None
    if node.head is not None:
        head_type, depth = node.head
        drawings = _drawings(pieces or ())
        marker = drawn_marker(node.text, _joined_line(drawings[0])[0]) if drawings else None
        if marker is not None:
            found = scheme_of(marker)
            numbering = (
                NumberingInfo(marker, found.scheme if found else "other", depth) if head_type != BULLET_HEAD else None
            )
            if head_type == BULLET_HEAD:
                return ListItemInfo(marker, depth, MarkerType.BULLET), None
            if head_type == NUMBER_HEAD:
                return ListItemInfo(marker, depth, MarkerType.NUMBER), numbering
            return None, numbering
    number = typed_number(node.text)
    if number is not None:
        return None, NumberingInfo(number.marker, number.scheme, number.depth)
    typed = typed_list_marker(node.text)
    return (ListItemInfo(typed[0], 0, typed[1]), None) if typed else (None, None)


def _without_guide_text(paragraph: Paragraph, records: list[RecordView]) -> Paragraph:
    """수정하지 않은 누름틀에 안내문이 그대로 든 글자를 뺀다. 인쇄하지 않는 글이다(hwp_layout layout._guide_text_chars와 같은 규칙)."""
    hidden: set[int] = set()
    open_fields: list[tuple[FieldCtrl | None, list[int]]] = []
    controls = iter(paragraph.control_indices)
    for order, (_, item) in enumerate(paragraph.items):
        if isinstance(item, str):
            if open_fields:
                open_fields[-1][1].append(order)
            continue
        control_index = next(controls, None) if item.is_extended else None
        model = records[control_index].model if control_index is not None else None
        if item.code == FIELD_BEGIN:
            open_fields.append((model if isinstance(model, FieldCtrl) else None, []))
        elif item.code == FIELD_END and open_fields:
            field_model, inside = open_fields.pop()
            if open_fields:
                open_fields[-1][1].extend(inside)
            if _holds_guide_text(field_model, "".join(str(paragraph.items[i][1]) for i in inside)):
                hidden.update(inside)
    if not hidden:
        return paragraph
    return dataclasses.replace(paragraph, items=[entry for i, entry in enumerate(paragraph.items) if i not in hidden])


def _holds_guide_text(field_model: FieldCtrl | None, text: str) -> bool:
    if field_model is None or field_model.ctrl_id != tags.CLICK_HERE_CTRL or field_model.attr & FIELD_MODIFIED:
        return False
    direction = _FIELD_GUIDE.search(field_model.command or "")
    if direction is None or not int(direction.group(1)):
        return False
    guide: str = field_model.command[direction.end() : direction.end() + int(direction.group(1))]
    return text == guide


def _control_points(items: Sequence[tuple[int, object]], text_length: int) -> frozenset[int]:
    position = 0
    points: set[int] = set()
    for _, item in items:
        if isinstance(item, str):
            position += len(plain_paragraph_text(item))
        elif getattr(item, "code", None) == 9:
            position += 1
        else:
            points.add(position)
    # 글자별로 센 길이가 문단 글과 다르면 자리를 믿을 수 없어 허용하지 않는다.
    return frozenset(points) if position == text_length else frozenset()


def _repeats(text: str, extra: str) -> bool:
    letters = "".join(text.split())
    added = "".join(extra.split())
    return bool(letters) and bool(added) and added in letters * (len(added) // len(letters) + 2)


def _same_letter(paragraph_char: str, line_char: str) -> bool:
    """binary 문단 글과 hwp_layout 글줄 글이 같은 글자를 다르게 적는 경우: 빈칸 제어 문자, 글줄에서 유니코드로 바꾼 기호 글꼴 PUA."""
    if paragraph_char.isspace():
        return line_char.isspace() or line_char in _LINE_SPACES
    return 0xE000 <= ord(paragraph_char) <= 0xF8FF or ord(paragraph_char) >= 0xF0000


def _joined_line(pieces: Sequence[LinePiece]) -> tuple[str, list[tuple[str, int] | None]]:
    joined: list[str] = []
    slots: list[tuple[str, int] | None] = []
    for piece in pieces:
        if piece.end is None:
            continue
        joined.append(piece.text)
        slots.extend(piece.slots)
        if piece.end == "break":
            joined.append("\n" * piece.breaks)
            slots.extend([None] * piece.breaks)
    return "".join(joined), slots


def _mapped_by_difference(
    text: str, line_text: str, slots: Sequence[tuple[str, int] | None], control_points: frozenset[int]
) -> dict[int, tuple[str, int]] | None:
    mapped: dict[int, tuple[str, int]] = {}
    matcher = difflib.SequenceMatcher(None, text, line_text, autojunk=False)
    for op, t0, t1, l0, l1 in matcher.get_opcodes():
        if op == "delete" and text[t0:t1].isspace():
            continue
        if op == "insert" and all(c.isspace() or c in _LINE_SPACES for c in line_text[l0:l1]):
            continue
        if op == "insert" and (t0 == 0 or t0 in control_points):
            # 문단 번호·글머리표(「1. 」 등)와 컨트롤 자리의 각주 번호·자동 번호·수식은 그려지지만 문단 글에는 없다.
            continue
        if op == "insert" and t0 == len(text) and _repeats(text, line_text[l0:l1]):
            # 머리말처럼 쪽마다 다시 그린 문단은 글줄이 문단 글을 되풀이한다. 대응표는 첫 그림을 가리킨다.
            continue
        at_control = any(point in control_points for point in range(t0, t1 + 1))
        if op == "replace" and text[t0:t1].isspace() and at_control:
            # 각주 번호가 문단 글의 공백 자리에 그려진다.
            continue
        if op == "replace" and plain_paragraph_text(line_text[l0:l1]) == text[t0:t1] and t1 - t0 != l1 - l0:
            # 옛한글 PUA 한 글자를 문단 글은 자모 여러 개로 푼다. 자모마다 그 PUA 글리프를 가리킨다.
            position = t0
            for k, char in enumerate(line_text[l0:l1]):
                for _ in plain_paragraph_text(char):
                    if slots[l0 + k] is not None:
                        mapped[position] = slots[l0 + k]  # type: ignore[assignment]
                    position += 1
            continue
        same = op == "equal" or (
            op == "replace" and t1 - t0 == l1 - l0 and all(map(_same_letter, text[t0:t1], line_text[l0:l1]))
        )
        if not same:
            return None
        for k in range(t1 - t0):
            slot = slots[l0 + k]
            if slot is not None:
                mapped[t0 + k] = slot
    return mapped


def _drawings(pieces: Sequence[LinePiece]) -> list[list[LinePiece]]:
    """머리말처럼 쪽마다 다시 그린 문단의 글줄을 그림별로 나눈다."""
    drawings: list[list[LinePiece]] = [[]]
    for piece in pieces:
        drawings[-1].append(piece)
        if piece.end == "paragraph":
            drawings.append([])
    return [drawing for drawing in drawings if drawing]


def _mapped_by_letters(
    text: str, line_text: str, slots: Sequence[tuple[str, int] | None], control_points: frozenset[int]
) -> dict[int, tuple[str, int]] | None:
    """글자가 끼어들거나 빠져도 되는 자리를 정해 두고 글자 수가 가장 많고 덜 끊기는 정렬을 찾는다.

    끼어들어도 되는 글줄 글자: 문단 앞과 컨트롤 자리의 글자, 빈칸·하이픈 제어 문자. 그려지지 않아도 되는 문단 글: 공백,
    컨트롤 자리 사이(누름틀 안내문), 글줄이 끝난 뒤(상자 밖으로 잘린 줄). 끼어든 글자 바로 뒤에서는 잘릴 수 없다.
    """
    text_length, line_length = len(text), len(line_text)
    if (text_length + 1) * (line_length + 1) > _ALIGNMENT_CELL_LIMIT:
        return None
    letter_score = text_length + line_length + 2
    next_point = dict(itertools.pairwise(sorted(control_points)))
    expansions = {j: plain_paragraph_text(char) for j, char in enumerate(line_text) if 0xE000 <= ord(char) <= 0xF8FF}

    def matched_length(i: int, j: int) -> int:
        if text[i] == line_text[j] or _same_letter(text[i], line_text[j]):
            return 1
        expansion = expansions.get(j, "")
        return len(expansion) if len(expansion) > 1 and text.startswith(expansion, i) else 0

    def moves(joined: int, i: int, j: int) -> Iterator[tuple[int, int, int, int]]:
        """(점수, 다음 joined, 다음 i, 다음 j). 점수가 같으면 앞의 수를 고르므로 글자는 끼어든 글자 뒤쪽에 맞는다."""
        inserts_extra = j < line_length and (i == 0 or i in control_points)
        if inserts_extra:
            yield 0, 0, i, j + 1
        if i < text_length and j < line_length and (length := matched_length(i, j)):
            # 수식 스크립트 글자는 글줄에 있어도 글리프가 없어 slot이 없다. 점수를 주지 않아 글리프가 있는 쪽을 고른다.
            letters = sum(not char.isspace() for char in text[i : i + length]) if slots[j] is not None else 0
            yield letters * letter_score + (joined if letters else 0), 1, i + length, j + 1
        if i < text_length and text[i].isspace():
            yield 0, joined, i + 1, j
        if j < line_length and (line_text[j].isspace() or line_text[j] in _LINE_SPACES or line_text[j] == _LINE_HYPHEN):
            yield 0, 0, i, j + 1
        if i in next_point:
            yield 0, 0, next_point[i], j
        if i < text_length and j == line_length and joined:
            yield 0, joined, text_length, line_length

    width = line_length + 1
    best = [array("q", [_UNREACHABLE]) * ((text_length + 1) * width) for _ in range(2)]
    best[0][-1] = best[1][-1] = 0
    # 모든 수가 i나 j를 늘리므로 뒤에서부터 채우면 다음 칸이 먼저 정해진다.
    for i in range(text_length, -1, -1):
        for j in range(line_length, -1, -1):
            for joined in (0, 1):
                index = i * width + j
                for score, next_joined, next_i, next_j in moves(joined, i, j):
                    following = best[next_joined][next_i * width + next_j]
                    if following != _UNREACHABLE and following + score > best[joined][index]:
                        best[joined][index] = following + score
    if best[0][0] < letter_score:
        return None
    mapped: dict[int, tuple[str, int]] = {}
    joined, i, j = 0, 0, 0
    while (i, j) != (text_length, line_length):
        current = best[joined][i * width + j]
        for score, next_joined, next_i, next_j in moves(joined, i, j):
            if best[next_joined][next_i * width + next_j] + score == current:
                break
        if next_j == j + 1 and next_i > i:
            slot = slots[j]
            if slot is not None:
                mapped.update(dict.fromkeys(range(i, next_i), slot))
        joined, i, j = next_joined, next_i, next_j
    return mapped


def _glyph_entries(mapped: Mapping[int, tuple[str, int]]) -> tuple[GlyphMapEntry, ...]:
    entries: list[GlyphMapEntry] = []
    for index in sorted(mapped):
        run, offset = mapped[index]
        last = entries[-1] if entries else None
        if last is not None and last.run == run and last.end == index and last.offset + (index - last.start) == offset:
            entries[-1] = GlyphMapEntry(last.start, index + 1, run, last.offset)
        else:
            entries.append(GlyphMapEntry(index, index + 1, run, offset))
    return tuple(entries)


def _drawn_letters(text: str, mapped: Mapping[int, tuple[str, int]]) -> int:
    return sum(not text[index].isspace() for index in mapped)


def glyph_map_of(
    text: str, pieces: Sequence[LinePiece], control_points: frozenset[int] = frozenset()
) -> tuple[GlyphMapEntry, ...]:
    """글줄을 hwp_layout 규칙(TextLine 독스트링)대로 이어 요소 글과 맞춘다. 정해진 차이 밖의 차이가 있으면 비운다.

    정해진 차이: 빈칸 제어 문자, 글줄에서 바꾼 기호 글꼴 PUA, 글줄 끝에서 자른 공백, 문단 앞 번호, 확장 컨트롤 자리(control_points,
    문단 글 번호)에 그려진 글자, 옛한글 PUA. 차이 비교로 글자를 다 맞추지 못한 문단은 그림별 글자 정렬(_mapped_by_letters)을 쓴다.
    """
    line_text, slots = _joined_line(pieces)
    best = _mapped_by_difference(text, line_text, slots, control_points) or {}
    letters = sum(not char.isspace() for char in text)
    if _drawn_letters(text, best) == letters:
        return _glyph_entries(best)
    for drawing in _drawings(pieces):
        drawing_mapped = _mapped_by_letters(text, *_joined_line(drawing), control_points) or {}
        if _drawn_letters(text, drawing_mapped) > _drawn_letters(text, best):
            best = drawing_mapped
        if _drawn_letters(text, best) == letters:
            break
    return _glyph_entries(best)


def freeze(
    node: Node, anchors: Mapping[str, list[Anchor]], lines: Mapping[str, Sequence[LinePiece]] | None = None
) -> Element:
    lines = lines or {}
    pieces = lines.get(node.id)
    list_item, numbering = _list_and_numbering(node, pieces)
    return Element(
        id=node.id,
        kind=node.kind,
        source_address=node.id,
        method=Method.SOURCE_STRUCTURE,
        anchors=tuple(anchors.get(node.id, ())),
        children=tuple(freeze(child, anchors, lines) for child in node.children),
        text=node.text,
        glyph_map=glyph_map_of(node.text, pieces, node.control_points) if node.text and pieces else (),
        table=node.table,
        cell=node.cell,
        runs=node.runs,
        heading=HeadingInfo(node.heading_level, node.heading_source)
        if node.heading_level and node.heading_source
        else None,
        latex=node.latex,
        list_item=list_item,
        numbering=numbering,
        parent_cell=node.parent_cell,
    )


#: 쪽 번호 → 상자 목록.
PageBoxes = Mapping[int, list[Box]]


class PlacedNode(Protocol):
    """anchors_of가 읽는 요소 트리 노드. hwp5 Node와 hwpx 요소 노드가 이 모양이다."""

    @property
    def id(self) -> str: ...

    @property
    def children(self) -> Sequence[PlacedNode]: ...


def anchors_of(
    roots: Sequence[PlacedNode],
    line_boxes: Mapping[str, PageBoxes],
    cell_boxes: Mapping[str, PageBoxes],
    drawn_boxes: Mapping[str, PageBoxes],
) -> dict[str, list[Anchor]]:
    """문단은 글줄 상자, 표 칸은 칸 조각 상자, 그 밖의 요소는 자기가 그린 항목과 자손 상자를 쪽마다 합친 상자를 쓴다."""
    anchors: dict[str, list[Anchor]] = {}

    def visit(node: PlacedNode) -> dict[int, list[Box]]:
        merged: dict[int, list[Box]] = {}
        for child in node.children:
            for page, boxes in visit(child).items():
                merged.setdefault(page, []).extend(boxes)
        for page, boxes in drawn_boxes.get(node.id, {}).items():
            merged.setdefault(page, []).extend(boxes)
        own = line_boxes.get(node.id) or cell_boxes.get(node.id)
        pages = (
            {page: list(boxes) for page, boxes in own.items()}
            if own
            else {page: [_union(boxes)] for page, boxes in merged.items()}
        )
        anchors[node.id] = [Anchor(page, tuple(pages[page])) for page in sorted(pages)]
        for page, boxes in merged.items():
            pages.setdefault(page, []).extend(boxes)
        return pages

    for root in roots:
        visit(root)
    return anchors


def _union(boxes: Sequence[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
