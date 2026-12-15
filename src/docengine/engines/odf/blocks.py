"""ODF의 문단·제목·목록·표·틀을 문서 모델 요소로 옮긴다. odt 본문, odp 글상자, 머리말이 함께 쓴다."""

import hashlib
import posixpath
import re
import zipfile
from dataclasses import dataclass, field, replace

from docengine.engines.base import EngineContext
from docengine.engines.flow_document import flow_element
from docengine.engines.math_latex import mathml_to_latex
from docengine.engines.odf.styles import DEFAULT_SIZE, RunProperties, Styles
from docengine.engines.ooxml import ZIP_READ_ERRORS, corrupt, require_entry_room
from docengine.engines.xml_tree import Node, as_int, read_tree
from docengine.errors import WarningCode
from docengine.model import (
    Border,
    Borders,
    CellInfo,
    Element,
    HeadingInfo,
    HeadingSource,
    Kind,
    ListItemInfo,
    MarkerType,
    NoteRef,
    NumberingInfo,
    TableInfo,
    TextRun,
    WarningRecord,
    address,
)

FORMAT_NAME = "ODF"
#: 요소 하나를 기록 몇 개로 칠지. docx·pptx 엔진의 값과 같다.
ELEMENT_RECORD_WEIGHT = 4
#: 문단 안의 글을 담는 요소. 이 안의 공백뿐인 글은 단어 사이 공백이다.
INLINE_NODES = frozenset({"p", "h", "span", "a", "ruby-base", "note-citation", "meta", "meta-field"})
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
_WHITESPACE = re.compile(r"[ \t\r\n]+")
#: 글을 담지 않거나 화면 글이 아닌 문단 안 요소.
_SKIPPED_INLINE = frozenset(
    {"number", "ruby-text", "annotation-end", "script", "tracked-changes", "bookmark-ref-start"}
)
_INDEX_NODES = frozenset(
    {
        "table-of-content",
        "illustration-index",
        "table-index",
        "object-index",
        "user-index",
        "alphabetical-index",
        "bibliography",
    }
)
SHAPE_NODES = frozenset(
    {
        "frame",
        "custom-shape",
        "rect",
        "ellipse",
        "circle",
        "polygon",
        "polyline",
        "path",
        "regular-polygon",
        "caption",
        "measure",
        "line",
        "connector",
        "g",
    }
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
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))  # fmt: skip


def _alpha(number: int) -> str:
    letters = ""
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("a") + remainder) + letters
    return letters or "a"


def _roman(number: int) -> str:
    letters = ""
    for value, symbol in _ROMAN:
        count, number = divmod(number, value)
        letters += symbol * count
    return letters


def format_number(style: str | None, number: int) -> str:
    """style:num-format 값대로 쓴다. 표에 없는 체계(가, 一 등)는 아라비아 숫자로 쓴다. 표지는 글이 아니라 표시 값이다."""
    if style == "a":
        return _alpha(number)
    if style == "A":
        return _alpha(number).upper()
    if style == "i":
        return _roman(number)
    if style == "I":
        return _roman(number).upper()
    return str(number)


@dataclass
class _Inline:
    pieces: list[str] = field(default_factory=list)
    length: int = 0
    runs: list[TextRun] = field(default_factory=list)
    note_refs: list[NoteRef] = field(default_factory=list)
    children: list[Element] = field(default_factory=list)
    ends_with_space: bool = True

    def add(self, text: str, style: RunProperties) -> None:
        """ODF 규칙대로 공백 문자 여러 개를 하나로 줄이고, 문단 앞 공백을 뺀다. text:s·text:tab은 add_exact로 넣는다."""
        collapsed = _WHITESPACE.sub(" ", text)
        if self.ends_with_space and collapsed.startswith(" "):
            collapsed = collapsed[1:]
        if collapsed:
            self.add_exact(collapsed, style)
            self.ends_with_space = collapsed.endswith(" ")

    def add_exact(self, text: str, style: RunProperties) -> None:
        start = self.length
        self.pieces.append(text)
        self.length += len(text)
        self.ends_with_space = False
        self.runs.append(
            TextRun(
                start, self.length, bool(style.bold), bool(style.italic), bool(style.underline), bool(style.strike),
                style.color or "#000000", style.font or "", style.size or DEFAULT_SIZE, style.script,
            )
        )  # fmt: skip


@dataclass
class _ListCounters:
    numbers: dict[int, int] = field(default_factory=dict)


class BlockReader:
    def __init__(
        self,
        archive: zipfile.ZipFile,
        ctx: EngineContext,
        styles: Styles,
        names: frozenset[str],
        *,
        attach_image_ref: bool = True,
    ) -> None:
        self._archive = archive
        self._ctx = ctx
        self.styles = styles
        self._names = names
        self._attach_image_ref = attach_image_ref
        self._emitted_images: dict[str, str] = {}
        self._continued_lists: dict[str, _ListCounters] = {}
        self.notes: list[Element] = []
        self._note_counts = {"fn": 0, "en": 0}
        self.warnings: list[WarningRecord] = []

    # 블록

    def blocks(self, container: Node, prefix: str | None, parent_cell: str | None = None) -> tuple[Element, ...]:
        """prefix가 None이면 본문이다. 본문 블록은 XML 위치 b{n}으로, 그 밖은 종류별 번호로 주소를 정한다."""
        elements: list[Element] = []
        counts = {"p": 0, "tbl": 0, "lst": 0, "sec": 0, "sp": 0}
        for index, node in enumerate(container.children):
            tag = _block_tag(node.name)
            if tag is None:
                continue
            nth = counts[tag]
            counts[tag] += 1
            if prefix is not None:
                block_address = address.docx_child(prefix, tag, nth)
            elif tag == "tbl":
                block_address = address.docx_child(address.docx_block(index), "tbl", 0)
            else:
                block_address = address.docx_block(index)
            self._ctx.guard.check_time()
            elements.extend(self._block(node, tag, block_address, parent_cell))
        return tuple(elements)

    def _block(self, node: Node, tag: str, block_address: str, parent_cell: str | None) -> list[Element]:
        if tag == "p":
            element = self.paragraph(node, block_address)
            return [element] if element is not None else []
        if tag == "tbl":
            table = self.table(node, block_address, parent_cell)
            return [table] if table is not None else []
        if tag == "lst":
            return self._list(node, block_address, 1, node.get("style-name"), parent_cell)
        if tag == "sp":
            # 쪽에 고정된 도형은 문단 밖, 본문 바로 아래에 온다.
            shape = self.shape(node, block_address)
            return [shape] if shape is not None else []
        # 구역과 목차는 자기 요소 없이 안쪽 블록을 그 자리에 편다.
        inner = node.child("index-body") if node.name in _INDEX_NODES else node
        if inner is None:
            return []
        return list(self.blocks(inner, block_address, parent_cell))

    def paragraph(self, node: Node, paragraph_address: str, numbering: NumberingInfo | None = None) -> Element | None:
        style_name = node.get("style-name")
        base = self.styles.run("paragraph", style_name)
        content = _Inline()
        self._inline(node, base, content, paragraph_address)
        text = "".join(content.pieces).rstrip(" ") or None
        fields = {
            "runs": tuple(content.runs),
            "note_refs": tuple(content.note_refs),
            "children": tuple(content.children),
        }
        level = None
        source = HeadingSource.PARAGRAPH_STYLE
        if node.name == "h":
            level = max(as_int(node.get("outline-level"), 1), 1)
            source = HeadingSource.OUTLINE_LEVEL
        elif (from_style := self.styles.paragraph_heading_level(style_name)) is not None:
            level = from_style
        self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
        if text is None and not content.children:
            return None
        if level is not None and text is not None:
            return flow_element(
                paragraph_address, Kind.HEADING, text, heading=HeadingInfo(level, source), numbering=numbering, **fields
            )
        if text is None and len(content.children) == 1 and not content.note_refs:
            return content.children[0]
        return flow_element(paragraph_address, Kind.PARAGRAPH, text, **fields)

    # 문단 안

    def _inline(self, node: Node, style: RunProperties, content: _Inline, owner: str) -> None:
        for item in node.content:
            if isinstance(item, str):
                content.add(item, style)
                continue
            name = item.name
            if name == "s":
                content.add_exact(" " * min(max(as_int(item.get("c"), 1), 1), 1 << 16), style)
            elif name == "tab":
                content.add_exact("\t", style)
            elif name == "line-break":
                content.add_exact("\n", style)
                content.ends_with_space = True
            elif name == "note":
                self._note(item, content, owner)
            elif name == "annotation":
                self._annotation(item, content, owner)
            elif name in SHAPE_NODES and not _is_measure_field(item):
                self._shape_in_text(item, content, owner)
            elif name not in _SKIPPED_INLINE:
                span_style = item.get("style-name") if name == "span" else None
                inner = self.styles.run("text", span_style).over(style) if span_style else style
                self._inline(item, inner, content, owner)

    def _note(self, node: Node, content: _Inline, owner: str) -> None:
        prefix, kind = ("en", Kind.ENDNOTE) if node.get("note-class") == "endnote" else ("fn", Kind.FOOTNOTE)
        note_address = address.docx_part(prefix, self._note_counts[prefix])
        self._note_counts[prefix] += 1
        body = node.child("note-body")
        children = self.blocks(body, note_address) if body is not None else ()
        self.notes.append(flow_element(note_address, kind, children=children))
        content.note_refs.append(NoteRef(content.length, note_address))

    def _annotation(self, node: Node, content: _Inline, owner: str) -> None:
        comment_address = address.docx_child(owner, "cm", len(content.children))
        children = self.blocks(node, comment_address)
        if children:
            content.children.append(flow_element(comment_address, Kind.COMMENT, children=children))

    def _shape_in_text(self, node: Node, content: _Inline, owner: str) -> None:
        shape_address = address.docx_child(owner, "sp", len(content.children))
        element = self.shape(node, shape_address)
        if element is not None:
            content.children.append(element)

    # 틀과 도형

    def shape(self, node: Node, shape_address: str) -> Element | None:
        """draw:frame이면 안의 글상자·표·개체·그림 가운데 하나를, 그 밖의 도형이면 안의 글을 요소로 만든다."""
        if node.name == "frame":
            return self._frame(node, shape_address)
        if node.name == "g":
            children = [
                element
                for index, child in enumerate(node.children)
                if child.name in SHAPE_NODES
                and (element := self.shape(child, address.docx_child(shape_address, "sp", index))) is not None
            ]
            return flow_element(shape_address, Kind.SHAPE, children=tuple(children)) if children else None
        children_blocks = self.blocks(node, shape_address)
        return flow_element(shape_address, Kind.SHAPE, children=children_blocks) if children_blocks else None

    def _frame(self, frame: Node, frame_address: str) -> Element | None:
        box = frame.child("text-box")
        if box is not None:
            children = self.blocks(box, frame_address)
            return flow_element(frame_address, Kind.TEXT_BOX, children=children) if children else None
        table = frame.child("table")
        if table is not None:
            return self.table(table, frame_address, None)
        embedded = frame.child("object") or frame.child("object-ole")
        if embedded is not None:
            element = self._embedded_object(embedded, frame_address)
            # 개체의 그림 사본(draw:image)은 미리 보기이므로 읽지 않는다.
            return element
        image = frame.child("image")
        if image is not None:
            image_ref = self._emit_image(image.get("href"))
            return flow_element(
                frame_address,
                Kind.PICTURE,
                _alternative_text(frame),
                image_ref=image_ref if self._attach_image_ref else None,
            )
        return None

    def _emit_image(self, href: str | None) -> str | None:
        part = _package_part(href)
        # 패키지 밖 링크(http 등)는 어떤 경우에도 열지 않는다.
        if part is None or part not in self._names:
            return None
        if part in self._emitted_images:
            return self._emitted_images[part]
        try:
            image = self._ctx.guard.read_zip_member(self._archive, part)
        except ZIP_READ_ERRORS as error:
            raise corrupt(f"그림 부품 {part}을 풀 수 없다: {error}", FORMAT_NAME) from error
        digest = hashlib.sha256(image).hexdigest()
        self._emitted_images[part] = digest
        media_type = _MEDIA_TYPES.get(posixpath.splitext(part)[1].lower(), "application/octet-stream")
        self._ctx.emit_image(digest, image, media_type)
        return digest

    def _embedded_object(self, node: Node, object_address: str) -> Element:
        part = _package_part(node.get("href"))
        content_part = f"{part}/content.xml" if part else None
        if content_part is None or content_part not in self._names:
            return flow_element(object_address, Kind.EMBEDDED_OBJECT)
        root = read_tree(self._archive, content_part, self._ctx.guard, INLINE_NODES | {"annotation"}, FORMAT_NAME)
        if root.name == "math":
            return self._math(root, object_address)
        body = root.child("body")
        chart = body.child("chart") if body is not None else None
        if chart is not None:
            return self._chart(chart, object_address)
        return flow_element(object_address, Kind.EMBEDDED_OBJECT)

    def _math(self, root: Node, object_address: str) -> Element:
        """수식 개체의 StarMath 주석을 글로, MathML을 LaTeX로 둔다."""
        annotation = next((node for node in root.descendants() if node.name == "annotation"), None)
        latex = mathml_to_latex(root)
        if latex is None:
            self.warnings.append(
                WarningRecord(
                    WarningCode.UNSUPPORTED_CONTROL, "수식을 LaTeX로 옮기지 못해 latex를 비웠다", object_address
                )
            )
        return flow_element(
            object_address,
            Kind.FORMULA,
            annotation.text().strip() or None if annotation is not None else None,
            latex=latex,
        )

    def _chart(self, chart: Node, chart_address: str) -> Element:
        """차트 개체의 저장된 표(table:table)를 그대로 읽는다. 다시 계산하지 않는다."""
        title = chart.child("title")
        title_text = (
            " ".join(plain_text(node) for node in title.children_named("p")).strip() if title is not None else ""
        )
        table = next((node for node in chart.descendants() if node.name == "table"), None)
        table_element = (
            self.table(table, address.docx_child(chart_address, "tbl", 0), None) if table is not None else None
        )
        return flow_element(
            chart_address, Kind.CHART, title_text or None, children=(table_element,) if table_element else ()
        )

    # 목록

    def _counters_for(self, node: Node, list_style: str | None) -> _ListCounters:
        key = list_style or ""
        if node.get("continue-numbering") == "true" and key in self._continued_lists:
            return self._continued_lists[key]
        counters = _ListCounters()
        self._continued_lists[key] = counters
        return counters

    def _list(
        self,
        node: Node,
        list_address: str,
        level: int,
        list_style: str | None,
        parent_cell: str | None,
        counters: _ListCounters | None = None,
    ) -> list[Element]:
        """번호 매긴 제목(text:h)은 목록에서 빼어 제목 요소로 두고, 그 앞뒤 항목을 따로 묶는다."""
        counters = counters if counters is not None else self._counters_for(node, list_style)
        list_style = node.get("style-name") or list_style
        result: list[Element] = []
        items: list[Element] = []

        def close_items() -> None:
            if items:
                group_address = list_address if not result else address.docx_child(list_address, "seg", len(result))
                result.append(flow_element(group_address, Kind.LIST, children=tuple(items)))
                items.clear()

        for index, item in enumerate(node.children_named("list-item", "list-header")):
            item_address = address.docx_child(list_address, "li", index)
            marker, marker_type, scheme = self._marker(item, level, list_style, counters)
            element = self._list_item(
                item, item_address, level, list_style, parent_cell, marker, marker_type, scheme, counters
            )
            for piece in element:
                if piece.kind is Kind.HEADING:
                    close_items()
                    result.append(piece)
                else:
                    items.append(piece)
        close_items()
        return result

    def _marker(
        self, item: Node, level: int, list_style: str | None, counters: _ListCounters
    ) -> tuple[str, MarkerType, str]:
        level_style = self.styles.list_level(list_style, level)
        if level_style is None or level_style.name != "list-level-style-number":
            bullet = level_style.get("bullet-char") if level_style is not None else None
            return bullet or "•", MarkerType.BULLET, "bullet"
        if item.name == "list-header":
            return "", MarkerType.BULLET, "none"
        start = as_int(item.get("start-value"), as_int(level_style.get("start-value"), 1))
        previous = counters.numbers.get(level)
        number = start if previous is None or item.get("start-value") is not None else previous + 1
        counters.numbers[level] = number
        counters.numbers = {key: value for key, value in counters.numbers.items() if key <= level}
        scheme = level_style.get("num-format") or ""
        if not scheme:
            return "", MarkerType.BULLET, "none"
        shown = [format_number(scheme, number)]
        for upper in range(level - 1, level - as_int(level_style.get("display-levels"), 1), -1):
            upper_style = self.styles.list_level(list_style, upper)
            if upper in counters.numbers and upper_style is not None:
                shown.insert(0, format_number(upper_style.get("num-format"), counters.numbers[upper]))
        prefix, suffix = level_style.get("num-prefix") or "", level_style.get("num-suffix") or ""
        return f"{prefix}{'.'.join(shown)}{suffix}", MarkerType.NUMBER, scheme

    def _list_item(
        self, item: Node, item_address: str, level: int, list_style: str | None, parent_cell: str | None,
        marker: str, marker_type: MarkerType, scheme: str, counters: _ListCounters,
    ) -> list[Element]:  # fmt: skip
        """첫 문단이 항목 글이다. 뒤따르는 블록은 항목의 자식이다. 글 없이 하위 목록만 있는 항목은 하위 목록을 그 자리에 편다."""
        info = ListItemInfo(marker, level - 1, marker_type)
        first_text: Element | None = None
        extras: list[Element] = []
        for position, child in enumerate(item.children):
            child_address = address.docx_child(item_address, "x", position)
            tag = _block_tag(child.name)
            if tag == "lst":
                extras.extend(self._list(child, child_address, level + 1, list_style, parent_cell, counters))
            elif tag == "p":
                numbering = NumberingInfo(marker, scheme, level - 1) if child.name == "h" and marker else None
                element = self.paragraph(child, child_address, numbering)
                if element is None:
                    continue
                if element.kind is Kind.HEADING and first_text is None and not extras:
                    # 번호 매긴 제목
                    return [
                        replace(element),
                        *self._rest_of_item(item, position, item_address, level, list_style, parent_cell, counters),
                    ]
                if first_text is None and element.kind is Kind.PARAGRAPH and not extras:
                    first_text = element
                else:
                    extras.append(element)
            elif tag is not None:
                extras.extend(self._block(child, tag, child_address, parent_cell))
        self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
        if first_text is None:
            return extras
        return [
            replace(
                first_text, id=item_address, source_address=item_address, kind=Kind.LIST_ITEM, list_item=info,
                flow_anchor=first_text.flow_anchor and replace(first_text.flow_anchor, block_id=item_address),
                children=(*first_text.children, *extras),
            )
        ]  # fmt: skip

    def _rest_of_item(
        self,
        item: Node,
        after: int,
        item_address: str,
        level: int,
        list_style: str | None,
        parent_cell: str | None,
        counters: _ListCounters,
    ) -> list[Element]:
        rest: list[Element] = []
        for position, child in enumerate(item.children):
            if position <= after:
                continue
            child_address = address.docx_child(item_address, "x", position)
            tag = _block_tag(child.name)
            if tag == "lst":
                rest.extend(self._list(child, child_address, level + 1, list_style, parent_cell, counters))
            elif tag is not None:
                rest.extend(self._block(child, tag, child_address, parent_cell))
        return rest

    # 표

    def table(self, table: Node, table_address: str, parent_cell: str | None) -> Element | None:
        rows = list(table_rows(table))
        if not rows:
            return None
        layout = _layout(rows, self._ctx)
        if layout.rows == 0 or layout.cols == 0:
            return None
        require_entry_room(layout.rows * layout.cols, self._ctx.guard, "표 격자 칸")
        cells: list[Element] = []
        taken: set[tuple[int, int]] = set()
        for entry in layout.cells:
            taken.update(
                (r, c)
                for r in range(entry.row, entry.row + entry.row_span)
                for c in range(entry.col, entry.col + entry.col_span)
            )
            cell_address = address.docx_cell(table_address, entry.row, entry.col)
            info = CellInfo(entry.row, entry.col, entry.row_span, entry.col_span, entry.header, _NO_BORDERS)
            self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
            cells.append(
                flow_element(
                    cell_address,
                    Kind.TABLE_CELL,
                    cell=info,
                    children=self.blocks(entry.node, cell_address, cell_address),
                )
            )
        for row in range(layout.rows):
            for col in range(layout.cols):
                if (row, col) not in taken:
                    filler = address.docx_cell(table_address, row, col)
                    self._ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
                    cells.append(
                        flow_element(filler, Kind.TABLE_CELL, cell=CellInfo(row, col, 1, 1, False, _NO_BORDERS))
                    )
        cells.sort(key=lambda cell: (cell.cell.row, cell.cell.col) if cell.cell else (0, 0))
        return flow_element(
            table_address,
            Kind.TABLE,
            table=TableInfo(layout.rows, layout.cols),
            children=tuple(cells),
            parent_cell=parent_cell,
        )


def _is_measure_field(node: Node) -> bool:
    """이름을 로컬 이름으로 읽어 치수 글(text:measure)과 치수선 도형(draw:measure)이 같아진다. 글만 담았으면 치수 글이다."""
    return node.name == "measure" and node.child("p") is None


def _block_tag(name: str) -> str | None:
    if name in ("p", "h"):
        return "p"
    if name == "table":
        return "tbl"
    if name == "list":
        return "lst"
    if name == "section" or name in _INDEX_NODES:
        return "sec"
    if name in SHAPE_NODES:
        return "sp"
    return None


def _package_part(href: str | None) -> str | None:
    """패키지 안 경로만 돌려준다. 스킴이 있거나 위로 올라가는 경로는 None이다."""
    if not href or "://" in href or href.startswith(("/", "data:")):
        return None
    part = posixpath.normpath(href)
    return None if part.startswith("..") else part


def _alternative_text(frame: Node) -> str | None:
    pieces = [node.text().strip() for node in frame.children_named("title", "desc")]
    return next((piece for piece in pieces if piece), None)


def plain_text(node: Node) -> str:
    """서식 없이 문단 글만 얻는다. 공백 규칙은 본문 문단과 같다."""
    content = _Inline()

    def walk(current: Node) -> None:
        for item in current.content:
            if isinstance(item, str):
                content.add(item, _NO_STYLE)
            elif item.name == "s":
                content.add_exact(" " * min(max(as_int(item.get("c"), 1), 1), 1 << 16), _NO_STYLE)
            elif item.name == "tab":
                content.add_exact("\t", _NO_STYLE)
            elif item.name == "line-break":
                content.add_exact("\n", _NO_STYLE)
            elif (
                item.name not in _SKIPPED_INLINE
                and item.name not in ("note", "annotation")
                and (item.name not in SHAPE_NODES or _is_measure_field(item))
            ):
                walk(item)

    walk(node)
    return "".join(content.pieces).rstrip(" ")


_NO_STYLE = RunProperties()


def table_rows(table: Node) -> list[tuple[Node, bool]]:
    """(행, 머리글 행 여부)를 문서 차례대로 편다. 행 묶음과 머리글 행 묶음을 벗긴다."""
    rows: list[tuple[Node, bool]] = []

    def walk(container: Node, header: bool) -> None:
        for node in container.children:
            if node.name == "table-row":
                rows.append((node, header))
            elif node.name in ("table-rows", "table-row-group"):
                walk(node, header)
            elif node.name == "table-header-rows":
                walk(node, True)

    walk(table, False)
    return rows


@dataclass
class _Entry:
    node: Node
    row: int
    col: int
    row_span: int
    col_span: int
    header: bool


@dataclass
class _Layout:
    rows: int
    cols: int
    cells: list[_Entry]


def _layout(rows: list[tuple[Node, bool]], ctx: EngineContext) -> _Layout:
    """글 문서·발표 문서의 표를 격자로 푼다. 시트와 달리 반복 표기를 그대로 늘린다. 격자 크기는 상한이 막는다."""
    entries: list[_Entry] = []
    taken: set[tuple[int, int]] = set()
    row_index = 0
    cols = 0
    for row, header in rows:
        for _ in range(max(as_int(row.get("number-rows-repeated"), 1), 1)):
            col = 0
            for cell in row.children_named("table-cell", "covered-table-cell"):
                repeat = max(as_int(cell.get("number-columns-repeated"), 1), 1)
                require_entry_room(col + repeat, ctx.guard, "표 열")
                if cell.name == "covered-table-cell":
                    col += repeat
                    continue
                for _ in range(repeat):
                    row_span = max(as_int(cell.get("number-rows-spanned"), 1), 1)
                    col_span = max(as_int(cell.get("number-columns-spanned"), 1), 1)
                    require_entry_room((row_index + row_span) * (col + col_span), ctx.guard, "표 격자 칸")
                    while col_span > 1 and any((row_index, c) in taken for c in range(col, col + col_span)):
                        col_span -= 1
                    if (row_index, col) not in taken:
                        while row_span > 1 and any(
                            (r, c) in taken
                            for r in range(row_index, row_index + row_span)
                            for c in range(col, col + col_span)
                        ):
                            row_span -= 1
                        taken.update(
                            (r, c) for r in range(row_index, row_index + row_span) for c in range(col, col + col_span)
                        )
                        entries.append(_Entry(cell, row_index, col, row_span, col_span, header))
                    col += 1
            cols = max(cols, col)
            row_index += 1
    # 병합이 표 끝을 넘으면 격자 안으로 줄인다.
    for entry in entries:
        entry.row_span = min(entry.row_span, row_index - entry.row)
        entry.col_span = min(entry.col_span, max(cols - entry.col, 1))
    return _Layout(row_index, cols, entries)
