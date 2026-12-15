"""odt·odp·ods를 원본 XML에서 읽어 문서 모델·격자 모델로 옮긴다(REQ-ENG-040·044). odt·odp의 쪽 모델은 조판 백엔드가 만든다."""

import hashlib
import zipfile
from dataclasses import replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import flow_canonical, flow_element
from docengine.engines.grid_model import check_sheet_name, grid_sheet, sheet_element
from docengine.engines.limits import open_zip_archive
from docengine.engines.odf.blocks import FORMAT_NAME, INLINE_NODES, SHAPE_NODES, BlockReader, plain_text
from docengine.engines.odf.sheet import read_sheet, shapes_in_table
from docengine.engines.odf.styles import Styles, length_points
from docengine.engines.ooxml import corrupt
from docengine.engines.render import with_rendered_pages
from docengine.engines.xml_tree import Node, as_int, read_tree
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Canonical,
    Document,
    Element,
    EngineInfo,
    EngineLog,
    EngineRole,
    FormatCode,
    HeadingInfo,
    HeadingSource,
    IdStability,
    Kind,
    Metadata,
    Sheet,
    address,
)

ENGINE_NAME = "docengine-odf"
ENGINE_VERSION = "1"
_CONTENT, _STYLES, _META, _SETTINGS = "content.xml", "styles.xml", "meta.xml", "settings.xml"
#: 검증 안 됨: docx·md 엔진과 같은 값. 이보다 깊으면 프로세스 사이 전달의 pickle이 재귀 한도에 닿을 수 있어 막는다.
MAX_ELEMENT_DEPTH = 64
_HEADER_NODES = {"header": 0, "header-left": 1, "header-first": 2}
_FOOTER_NODES = {"footer": 0, "footer-left": 1, "footer-first": 2}
_TITLE_LEVELS = {"title": 1, "subtitle": 2}
_ROW_BAND_POINTS = 18.0
_MISSING_OFFSET = float("inf")
_FURNITURE_CLASSES = frozenset({"header", "footer", "date-time", "page-number"})
_HIDDEN_DISPLAY = "false"


class OdfEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.ODT, FormatCode.ODP, FormatCode.ODS})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        if ctx.detection.encrypted:
            # ODF 암호화는 표준 라이브러리에 없는 AES·Blowfish를 쓴다. 새 의존성 없이는 풀 수 없다.
            raise ParseError(ErrorCode.ENCRYPTED, f"{ctx.detection.format} 암호 해제는 아직 지원하지 않는다")
        try:
            archive = open_zip_archive(data, ctx.guard.limits)
        except zipfile.BadZipFile as error:
            raise corrupt(f"ZIP을 열 수 없다: {error}", FORMAT_NAME) from error
        with archive:
            try:
                return _read_package(data, archive, ctx)
            except RecursionError as error:
                raise ParseError(ErrorCode.LIMIT_EXCEEDED, "ODF 중첩이 너무 깊어 읽지 못했다") from error


def _read_package(data: bytes, archive: zipfile.ZipFile, ctx: EngineContext) -> Canonical:
    names = frozenset(archive.namelist())
    if _CONTENT not in names:
        raise corrupt(f"필수 부품 {_CONTENT}이 없다", FORMAT_NAME)
    fmt = ctx.detection.format
    content = read_tree(archive, _CONTENT, ctx.guard, INLINE_NODES, FORMAT_NAME)
    styles_root = read_tree(archive, _STYLES, ctx.guard, INLINE_NODES, FORMAT_NAME) if _STYLES in names else None
    styles = Styles([*([styles_root] if styles_root is not None else []), content])
    body = content.child("body")
    if body is None:
        raise corrupt(f"부품 {_CONTENT}에 본문(body)이 없다", FORMAT_NAME)
    metadata = _read_metadata(archive, names, ctx, fmt, data)
    if fmt is FormatCode.ODS:
        return _read_spreadsheet(
            data,
            archive,
            names,
            body,
            styles,
            metadata,
            ctx,
            BlockReader(archive, ctx, styles, names, attach_image_ref=False),
        )
    reader = BlockReader(archive, ctx, styles, names)
    if fmt is FormatCode.ODT:
        canonical = _read_text(body, styles_root, reader, data, metadata)
    else:
        canonical = _read_presentation(body, styles_root, reader, data, metadata)
    _refuse_deep_tree((*canonical.document.body, *canonical.document.furniture, *canonical.document.notes))
    return with_rendered_pages(canonical, data, fmt, ctx)


def _read_metadata(
    archive: zipfile.ZipFile, names: frozenset[str], ctx: EngineContext, fmt: FormatCode, data: bytes
) -> Metadata:
    metadata = Metadata(format=fmt, sha256=hashlib.sha256(data).hexdigest())
    if _META not in names:
        return metadata
    root = read_tree(archive, _META, ctx.guard, frozenset(), FORMAT_NAME)
    meta = root.child("meta")
    if meta is None:
        return metadata
    values = {node.name: node.text().strip() for node in meta.children}
    return replace(
        metadata,
        title=values.get("title") or None,
        author=values.get("initial-creator") or values.get("creator") or None,
        created=values.get("creation-date") or None,
        modified=values.get("date") or None,
    )


def _with_parts(
    data: bytes,
    fmt: FormatCode,
    body: tuple[Element, ...],
    furniture: tuple[Element, ...],
    reader: BlockReader,
    metadata: Metadata,
) -> Canonical:
    canonical = flow_canonical(data, fmt, ENGINE_NAME, ENGINE_VERSION, body)
    return replace(
        canonical,
        document=replace(canonical.document, furniture=furniture, notes=tuple(reader.notes)),
        metadata=metadata,
        warnings=tuple(reader.warnings),
    )


def _read_text(body: Node, styles_root: Node | None, reader: BlockReader, data: bytes, metadata: Metadata) -> Canonical:
    text = body.child("text")
    if text is None:
        raise corrupt("odt 본문에 office:text가 없다", FORMAT_NAME)
    elements = reader.blocks(text, None)
    return _with_parts(data, FormatCode.ODT, elements, _text_furniture(styles_root, reader), reader, metadata)


def _text_furniture(styles_root: Node | None, reader: BlockReader) -> tuple[Element, ...]:
    """주 스타일의 머리말·꼬리말. 같은 글이 여러 주 스타일에 있어도 주소가 달라 각각 둔다."""
    masters = styles_root.child("master-styles") if styles_root is not None else None
    if masters is None:
        return ()
    furniture: list[Element] = []
    for master_index, master in enumerate(masters.children_named("master-page")):
        for node in master.children:
            for table, prefix, kind in ((_HEADER_NODES, "hdr", Kind.HEADER), (_FOOTER_NODES, "ftr", Kind.FOOTER)):
                if node.name in table:
                    part_address = address.docx_part(prefix, master_index * len(table) + table[node.name])
                    children = reader.blocks(node, part_address)
                    if children:
                        furniture.append(flow_element(part_address, kind, children=children))
    return tuple(furniture)


def _position(shape: Node) -> tuple[float, float]:
    y = length_points(shape.get("y"))
    x = length_points(shape.get("x"))
    return (y if y is not None else _MISSING_OFFSET, x if x is not None else _MISSING_OFFSET)


def _shapes_in_reading_order(page: Node) -> list[tuple[int, Node]]:
    """(XML 위치, 도형)을 제목 먼저, 그다음 위에서 아래, 왼쪽에서 오른쪽 차례로 돌려준다. pptx와 같은 규칙이다."""

    def key(item: tuple[int, Node]) -> tuple[int, float, float, int]:
        position, shape = item
        y, x = _position(shape)
        band = y if y == _MISSING_OFFSET else y // _ROW_BAND_POINTS
        return 0 if shape.get("class") == "title" else 1, band, x, position

    shapes = [(index, node) for index, node in enumerate(page.children) if node.name in SHAPE_NODES]
    return sorted(shapes, key=key)


def _read_presentation(
    body: Node, styles_root: Node | None, reader: BlockReader, data: bytes, metadata: Metadata
) -> Canonical:
    presentation = body.child("presentation")
    if presentation is None:
        raise corrupt("odp 본문에 office:presentation이 없다", FORMAT_NAME)
    slides: list[Element] = []
    furniture: list[Element] = []
    declarations = {
        (node.name, node.get("name")): plain_text(node)
        for node in presentation.children
        if node.name in ("footer-decl", "header-decl", "date-time-decl")
    }
    used_masters: dict[str, int] = {}
    for position, page in enumerate(presentation.children_named("page")):
        slide_address = address.slide(position)
        children: list[Element] = []
        for index, shape in _shapes_in_reading_order(page):
            shape_address = address.docx_child(slide_address, "sp", index)
            children.extend(_slide_shape(shape, shape_address, reader, furniture))
        notes = page.child("notes")
        if notes is not None:
            note_element = _slide_notes(notes, slide_address, reader)
            if note_element is not None:
                children.append(note_element)
        for annotation_index, annotation in enumerate(page.children_named("annotation")):
            comment_address = address.docx_child(slide_address, "cm", annotation_index)
            inner = reader.blocks(annotation, comment_address)
            if inner:
                children.append(flow_element(comment_address, Kind.COMMENT, children=inner))
        furniture.extend(_declared_furniture(page, slide_address, declarations))
        master_name = page.get("master-page-name")
        if master_name and master_name not in used_masters:
            used_masters[master_name] = len(used_masters)
        slides.append(
            flow_element(slide_address, Kind.SLIDE, children=tuple(children), hidden=_is_hidden_page(page, reader))
        )
    furniture.extend(_master_furniture(styles_root, used_masters, reader))
    return _with_parts(data, FormatCode.ODP, tuple(slides), tuple(furniture), reader, metadata)


def _is_hidden_page(page: Node, reader: BlockReader) -> bool:
    return (
        reader.styles.property_of("drawing-page", page.get("style-name"), "drawing-page-properties", "visibility")
        == "hidden"
    )


def _slide_shape(shape: Node, shape_address: str, reader: BlockReader, furniture: list[Element]) -> list[Element]:
    role = shape.get("class")
    element = reader.shape(shape, shape_address)
    if element is None:
        return []
    if role in _FURNITURE_CLASSES:
        kind = {"header": Kind.HEADER, "page-number": Kind.PAGE_NUMBER}.get(role, Kind.FOOTER)
        furniture.append(replace(element, kind=kind))
        return []
    if role in _TITLE_LEVELS and element.kind is Kind.TEXT_BOX:
        return [_as_heading(child, _TITLE_LEVELS[role]) for child in element.children]
    if role is not None and element.kind is Kind.TEXT_BOX:
        # 자리 표시자는 슬라이드 글의 자리이므로 안쪽 블록을 슬라이드 바로 아래에 둔다.
        return list(element.children)
    return [element]


def _as_heading(element: Element, level: int) -> Element:
    if element.kind is not Kind.PARAGRAPH or not element.text:
        return element
    return replace(element, kind=Kind.HEADING, heading=HeadingInfo(level, HeadingSource.PARAGRAPH_STYLE))


def _slide_notes(notes: Node, slide_address: str, reader: BlockReader) -> Element | None:
    notes_address = address.docx_child(slide_address, "notes", 0)
    children: list[Element] = []
    for index, shape in enumerate(notes.children):
        if shape.name not in SHAPE_NODES or shape.get("class") != "notes":
            continue
        element = reader.shape(shape, address.docx_child(notes_address, "sp", index))
        if element is not None:
            children.extend(element.children if element.kind is Kind.TEXT_BOX else (element,))
    return flow_element(notes_address, Kind.NOTES, children=tuple(children)) if children else None


def _declared_furniture(
    page: Node, slide_address: str, declarations: dict[tuple[str, str | None], str]
) -> list[Element]:
    found: list[Element] = []
    for attribute, declaration, kind, tag in (
        ("use-header-name", "header-decl", Kind.HEADER, "hdr"),
        ("use-footer-name", "footer-decl", Kind.FOOTER, "ftr"),
        ("use-date-time-name", "date-time-decl", Kind.FOOTER, "dt"),
    ):
        text = declarations.get((declaration, page.get(attribute)))
        if text and text.strip():
            element_address = address.docx_child(slide_address, tag, 0)
            paragraph = flow_element(address.docx_child(element_address, "p", 0), Kind.PARAGRAPH, text)
            found.append(flow_element(element_address, kind, children=(paragraph,)))
    return found


def _master_furniture(styles_root: Node | None, used: dict[str, int], reader: BlockReader) -> list[Element]:
    """슬라이드가 쓰는 주 슬라이드의 고정 글만 둔다. 자리 표시자(presentation:class)의 글은 안내 문구라 읽지 않는다."""
    masters = styles_root.child("master-styles") if styles_root is not None else None
    if masters is None:
        return []
    found: list[Element] = []
    for master in masters.children_named("master-page"):
        number = used.get(master.get("name") or "")
        if number is None:
            continue
        master_address = address.docx_part("mst", number)
        children: list[Element] = []
        for index, shape in enumerate(master.children):
            if shape.name in SHAPE_NODES and shape.get("class") is None:
                element = reader.shape(shape, address.docx_child(master_address, "sp", index))
                if element is not None and element.kind is not Kind.PICTURE:
                    children.append(element)
        if children:
            found.append(flow_element(master_address, Kind.MASTER_PAGE, children=tuple(children)))
    return found


def _read_spreadsheet(
    data: bytes,
    archive: zipfile.ZipFile,
    names: frozenset[str],
    body: Node,
    styles: Styles,
    metadata: Metadata,
    ctx: EngineContext,
    reader: BlockReader,
) -> Canonical:
    spreadsheet = body.child("spreadsheet")
    if spreadsheet is None:
        raise corrupt("ods 본문에 office:spreadsheet가 없다", FORMAT_NAME)
    frozen = _frozen_panes(archive, names, ctx)
    grids: list[Sheet] = []
    elements: list[Element] = []
    seen: set[str] = set()
    for position, table in enumerate(spreadsheet.children_named("table")):
        name = table.get("name") or f"Sheet{position + 1}"
        check_sheet_name(name)
        while name in seen:
            name = f"{name}_{position}"
        seen.add(name)
        sheet = read_sheet(name, table, styles, ctx.guard)
        sheet.frozen_rows, sheet.frozen_cols = frozen.get(name, (0, 0))
        hidden = styles.property_of("table", table.get("style-name"), "table-properties", "display") == _HIDDEN_DISPLAY
        grids.append(grid_sheet(name, sheet))
        element = sheet_element(name, hidden, sheet, ctx.guard)
        shapes = [
            shape
            for index, node in enumerate(shapes_in_table(table))
            if (shape := reader.shape(node, address.docx_child(name, "sp", index))) is not None
        ]
        elements.append(replace(element, children=(*element.children, *shapes)) if shapes else element)
    canonical = Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=RESULT_VERSION,
        metadata=metadata,
        document=Document(
            body=tuple(elements), furniture=(), notes=tuple(reader.notes), key_values=(), text_loss_ratio=0.0
        ),
        warnings=tuple(reader.warnings),
        engine_log=EngineLog(
            engines=(EngineInfo(EngineRole.MAIN, ENGINE_NAME, ENGINE_VERSION),), fallback_used=False, timings=()
        ),
        id_stability=IdStability.SOURCE,
        breakage=(),
        grids=tuple(grids),
    )
    # 인쇄 영역이 있는 시트가 있을 때만 조판 백엔드로 인쇄 보기를 만든다(REQ-ENG-044).
    if any(table.get("print-ranges") for table in spreadsheet.children_named("table")):
        return with_rendered_pages(canonical, data, FormatCode.ODS, ctx, print_view=True)
    return canonical


def _frozen_panes(archive: zipfile.ZipFile, names: frozenset[str], ctx: EngineContext) -> dict[str, tuple[int, int]]:
    """settings.xml의 시트별 틀 고정. 분할 방식 2가 고정이다."""
    if _SETTINGS not in names:
        return {}
    root = read_tree(archive, _SETTINGS, ctx.guard, frozenset(), FORMAT_NAME)
    frozen: dict[str, tuple[int, int]] = {}
    for entry in root.descendants():
        if entry.name != "config-item-map-entry" or not entry.get("name"):
            continue
        values = {item.get("name"): item.text().strip() for item in entry.children_named("config-item")}
        if "HorizontalSplitMode" not in values:
            continue
        rows = as_int(values.get("VerticalSplitPosition"), 0) if values.get("VerticalSplitMode") == "2" else 0
        cols = as_int(values.get("HorizontalSplitPosition"), 0) if values.get("HorizontalSplitMode") == "2" else 0
        if rows or cols:
            frozen[entry.get("name") or ""] = (max(rows, 0), max(cols, 0))
    return frozen


def _refuse_deep_tree(elements: tuple[Element, ...], depth: int = 1) -> None:
    if depth > MAX_ELEMENT_DEPTH and elements:
        raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"ODF 요소 중첩이 상한 {MAX_ELEMENT_DEPTH}단계를 넘었다")
    for element in elements:
        _refuse_deep_tree(element.children, depth + 1)
