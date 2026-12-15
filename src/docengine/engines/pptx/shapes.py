"""슬라이드의 도형 트리를 문서 모델 요소로 옮긴다. 주소는 도형 id로, 읽는 차례는 도형 위치로 정한다."""

import hashlib
import posixpath
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from docengine.engines.base import EngineContext
from docengine.engines.flow_document import flow_element
from docengine.engines.ooxml import ZIP_READ_ERRORS, Relationship, corrupt, require_entry_room, resolve_target
from docengine.engines.pptx.styles import LevelStyles, ThemeColors, level_styles
from docengine.engines.pptx.text import TextReader, choice_of
from docengine.engines.xml_tree import Node, as_int, read_tree
from docengine.model import Border, Borders, CellInfo, Element, Kind, TableInfo, address

#: 요소 하나를 기록 몇 개로 칠지. docx 엔진의 값과 같다.
ELEMENT_RECORD_WEIGHT = 4
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
_TITLE_LEVELS = {"title": 1, "ctrTitle": 1, "subTitle": 2}
FURNITURE_KINDS = {"dt": Kind.FOOTER, "ftr": Kind.FOOTER, "hdr": Kind.HEADER, "sldNum": Kind.PAGE_NUMBER}
_TITLE_TYPES = frozenset({"title", "ctrTitle"})
#: 윗변이 이 안에서 같으면 같은 줄로 보고 왼쪽부터 읽는다. 0.25인치(EMU). 검증: docs/night7/m3.md의 차례 측정.
ROW_BAND_EMU = 228600
#: 위치를 모르는 도형은 XML 차례대로 맨 뒤에 둔다.
MISSING_OFFSET = 1 << 62
_FLAG_ON = frozenset({"1", "true"})
#: SmartArt에서 글을 담지 않거나 표시용 사본만 담는 점 종류.
_DIAGRAM_SKIPPED_POINTS = frozenset({"parTrans", "sibTrans", "pres"})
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


@dataclass
class SlideContext:
    archive: zipfile.ZipFile
    ctx: EngineContext
    part: str
    relationships: dict[str, Relationship]
    names: frozenset[str]
    reader: TextReader
    colors: ThemeColors
    chain_for: Callable[[Node | None, LevelStyles], tuple[LevelStyles, ...]]
    inherited_offset: Callable[[Node], tuple[int, int] | None]
    used_ids: set[str] = field(default_factory=set)
    emitted_images: dict[str, str] = field(default_factory=dict)

    def related_part(self, relationship_id: str | None) -> str | None:
        """외부 관계(TargetMode="External")와 패키지에 없는 부품은 어떤 경우에도 열지 않는다."""
        relationship = self.relationships.get(relationship_id or "")
        if relationship is None or relationship.external:
            return None
        part = resolve_target(self.part, relationship.target)
        return part if part in self.names else None


def placeholder_of(shape: Node) -> Node | None:
    for properties in shape.children:
        if properties.name.startswith("nv"):
            details = properties.child("nvPr")
            if details is not None:
                return details.child("ph")
    return None


def _identity(shape: Node) -> Node | None:
    for properties in shape.children:
        if properties.name.startswith("nv"):
            return properties.child("cNvPr")
    return None


def _flatten(tree: Node) -> Iterator[Node]:
    """mc:AlternateContent를 벗겨 도형 차례대로 돌려준다."""
    for node in tree.children:
        if node.name == "AlternateContent":
            yield from choice_of(node)
        else:
            yield node


def _shape_address(shape: Node, owner: str, position: int, used_ids: set[str]) -> str:
    """도형 id로 주소를 정한다. id가 없거나 겹치는 파일은 XML 위치를 덧붙여 겹치지 않게 한다."""
    identity = _identity(shape)
    raw = identity.get("id") if identity is not None else None
    number = int(raw) if raw is not None and raw.isdecimal() else None
    shape_address = address.docx_child(owner, "sp", number) if number is not None else f"{owner}/spx{position}"
    while shape_address in used_ids:
        shape_address = f"{shape_address}x{position}"
    used_ids.add(shape_address)
    return shape_address


def offset_of(shape: Node) -> tuple[int, int] | None:
    """도형의 왼쪽 위 (y, x). 자기 xfrm이 없으면 None이다."""
    for properties in shape.children:
        if properties.name in ("spPr", "grpSpPr", "xfrm"):
            transform = properties if properties.name == "xfrm" else properties.child("xfrm")
            origin = transform.child("off") if transform is not None else None
            if origin is not None:
                return as_int(origin.get("y"), 0), as_int(origin.get("x"), 0)
    return None


def _in_reading_order(shapes: list[Node], context: SlideContext) -> list[tuple[int, Node]]:
    """(XML 위치, 도형)을 제목 먼저, 그다음 위에서 아래, 왼쪽에서 오른쪽 차례로 돌려준다."""

    def key(item: tuple[int, Node]) -> tuple[int, int, int, int]:
        position, shape = item
        placeholder = placeholder_of(shape)
        is_title = placeholder is not None and placeholder.get("type") in _TITLE_TYPES
        offset = offset_of(shape) or (context.inherited_offset(placeholder) if placeholder is not None else None)
        y, x = offset if offset is not None else (MISSING_OFFSET, MISSING_OFFSET)
        return 0 if is_title else 1, y // ROW_BAND_EMU, x, position

    return sorted(enumerate(shapes), key=key)


def read_tree_shapes(tree: Node, owner: str, context: SlideContext) -> tuple[list[Element], list[Element]]:
    """(본문 요소, 부수 요소)를 돌려준다. 그룹 안의 도형도 주소는 슬라이드 바로 아래로 잡아 도형 id와 같이 평평하다."""
    body: list[Element] = []
    furniture: list[Element] = []
    for position, shape in _in_reading_order(list(_flatten(tree)), context):
        context.ctx.guard.check_time()
        if shape.name == "sp":
            _read_text_shape(shape, owner, position, context, body, furniture)
        elif shape.name == "grpSp":
            group_address = _shape_address(shape, owner, position, context.used_ids)
            children, inner_furniture = read_tree_shapes(shape, owner, context)
            furniture.extend(inner_furniture)
            if children:
                body.append(_element(context, group_address, Kind.SHAPE, children=tuple(children)))
        elif shape.name == "pic":
            body.append(_picture(shape, owner, position, context))
        elif shape.name == "graphicFrame":
            element = _graphic_frame(shape, owner, position, context)
            if element is not None:
                body.append(element)
    return body, furniture


def _element(
    context: SlideContext, element_address: str, kind: Kind, text: str | None = None, **fields: object
) -> Element:
    context.ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
    return flow_element(element_address, kind, text, **fields)


def _read_text_shape(
    shape: Node, owner: str, position: int, context: SlideContext, body: list[Element], furniture: list[Element]
) -> None:
    text_body = shape.child("txBody")
    if text_body is None:
        return
    shape_address = _shape_address(shape, owner, position, context.used_ids)
    shape_style = level_styles(text_body.child("lstStyle"), context.colors)
    placeholder = placeholder_of(shape)
    kind = (placeholder.get("type") or "body") if placeholder is not None else None
    chain = context.chain_for(placeholder, shape_style)
    heading_level = _TITLE_LEVELS.get(kind or "")
    paragraphs = context.reader.paragraphs(text_body, shape_address, chain, heading_level)
    context.ctx.guard.add_records(ELEMENT_RECORD_WEIGHT * len(paragraphs))
    if not paragraphs:
        return
    if kind in FURNITURE_KINDS:
        furniture.append(flow_element(shape_address, FURNITURE_KINDS[kind], children=paragraphs))
    elif placeholder is not None:
        # 자리 표시자는 슬라이드 글의 자리이므로 문단을 슬라이드 바로 아래에 둔다.
        body.extend(paragraphs)
    else:
        details = shape.child("nvSpPr")
        text_box = details.child("cNvSpPr") if details is not None else None
        is_text_box = text_box is not None and text_box.get("txBox") in _FLAG_ON
        body.append(flow_element(shape_address, Kind.TEXT_BOX if is_text_box else Kind.SHAPE, children=paragraphs))


def read_static_text(tree: Node, owner: str, reader: TextReader) -> tuple[Element, ...]:
    """레이아웃·마스터의 자리 표시자가 아닌 글 도형만 읽는다. 그림과 표는 읽지 않는다."""
    used: set[str] = set()
    found: list[Element] = []
    for position, shape in enumerate(_flatten(tree)):
        if shape.name == "grpSp":
            found.extend(read_static_text(shape, owner, reader))
        elif shape.name == "sp" and placeholder_of(shape) is None and (text_body := shape.child("txBody")) is not None:
            shape_address = _shape_address(shape, owner, position, used)
            paragraphs = reader.paragraphs(text_body, shape_address)
            if paragraphs:
                found.append(flow_element(shape_address, Kind.SHAPE, children=paragraphs))
    return tuple(found)


def _picture(shape: Node, owner: str, position: int, context: SlideContext) -> Element:
    picture_address = _shape_address(shape, owner, position, context.used_ids)
    identity = _identity(shape)
    alt = identity.get("descr") if identity is not None else None
    fill = shape.child("blipFill")
    blip = fill.child("blip") if fill is not None else None
    image_ref = _emit_image(blip.get("embed") if blip is not None else None, context)
    return _element(
        context, picture_address, Kind.PICTURE, alt.strip() if alt and alt.strip() else None, image_ref=image_ref
    )


def _emit_image(relationship_id: str | None, context: SlideContext) -> str | None:
    part = context.related_part(relationship_id)
    if part is None:
        return None
    if part in context.emitted_images:
        return context.emitted_images[part]
    try:
        image = context.ctx.guard.read_zip_member(context.archive, part)
    except ZIP_READ_ERRORS as error:
        raise corrupt(f"그림 부품 {part}을 풀 수 없다: {error}") from error
    digest = hashlib.sha256(image).hexdigest()
    context.emitted_images[part] = digest
    media_type = _MEDIA_TYPES.get(posixpath.splitext(part)[1].lower(), "application/octet-stream")
    context.ctx.emit_image(digest, image, media_type)
    return digest


def _graphic_frame(shape: Node, owner: str, position: int, context: SlideContext) -> Element | None:
    frame_address = _shape_address(shape, owner, position, context.used_ids)
    graphic = shape.child("graphic")
    data = graphic.child("graphicData") if graphic is not None else None
    if data is None:
        return None
    items = list(_flatten(data))
    for item in items:
        if item.name == "tbl":
            return _table(item, frame_address, context)
        if item.name == "chart":
            return _chart(item, frame_address, context)
        if item.name == "relIds":
            return _diagram(item, frame_address, context)
        if item.name == "oleObj":
            return _element(context, frame_address, Kind.EMBEDDED_OBJECT, item.get("name") or None)
        if item.name == "chartSpace" or (data.get("uri") or "").endswith("/chartex"):
            return _element(context, frame_address, Kind.CHART)
    return None


@dataclass
class _Cell:
    node: Node
    row: int
    col: int
    row_span: int
    col_span: int


def _table_cells(rows: list[Node], cols: int) -> list[_Cell]:
    """병합으로 덮인 칸(hMerge·vMerge)은 건너뛰고, 겹치거나 격자를 넘는 병합은 격자 안으로 줄인다."""
    cells: list[_Cell] = []
    taken: set[tuple[int, int]] = set()
    for row_index, row in enumerate(rows):
        col_index = 0
        for node in row.children_named("tc"):
            col = col_index
            col_index += 1
            if node.get("hMerge") in _FLAG_ON or node.get("vMerge") in _FLAG_ON:
                continue
            row_span = max(as_int(node.get("rowSpan"), 1), 1)
            col_span = max(as_int(node.get("gridSpan"), 1), 1)
            row_span = min(row_span, len(rows) - row_index)
            col_span = min(col_span, max(cols - col, 1))
            if col >= cols or (row_index, col) in taken:
                continue
            while col_span > 1 and any((row_index, c) in taken for c in range(col, col + col_span)):
                col_span -= 1
            while row_span > 1 and any(
                (r, c) in taken for r in range(row_index, row_index + row_span) for c in range(col, col + col_span)
            ):
                row_span -= 1
            taken.update((r, c) for r in range(row_index, row_index + row_span) for c in range(col, col + col_span))
            cells.append(_Cell(node, row_index, col, row_span, col_span))
    return cells


def _table(table: Node, table_address: str, context: SlideContext) -> Element | None:
    grid = table.child("tblGrid")
    rows = list(table.children_named("tr"))
    cols = sum(1 for _ in grid.children_named("gridCol")) if grid is not None else 0
    cols = max(cols, *(sum(1 for _ in row.children_named("tc")) for row in rows), 0) if rows else cols
    if not rows or not cols:
        return None
    require_entry_room(len(rows) * cols, context.ctx.guard, "표 격자 칸")
    properties = table.child("tblPr")
    has_header = properties is not None and properties.get("firstRow") in _FLAG_ON
    chain = context.chain_for(None, {})
    elements: list[Element] = []
    taken: set[tuple[int, int]] = set()
    for cell in _table_cells(rows, cols):
        taken.update(
            (r, c) for r in range(cell.row, cell.row + cell.row_span) for c in range(cell.col, cell.col + cell.col_span)
        )
        cell_address = address.docx_cell(table_address, cell.row, cell.col)
        text_body = cell.node.child("txBody")
        children = context.reader.paragraphs(text_body, cell_address, chain) if text_body is not None else ()
        info = CellInfo(cell.row, cell.col, cell.row_span, cell.col_span, has_header and cell.row == 0, _NO_BORDERS)
        context.ctx.guard.add_records(ELEMENT_RECORD_WEIGHT * (len(children) + 1))
        elements.append(flow_element(cell_address, Kind.TABLE_CELL, cell=info, children=children))
    for row in range(len(rows)):
        for col in range(cols):
            if (row, col) not in taken:
                filler = address.docx_cell(table_address, row, col)
                context.ctx.guard.add_records(ELEMENT_RECORD_WEIGHT)
                info = CellInfo(row, col, 1, 1, has_header and row == 0, _NO_BORDERS)
                elements.append(flow_element(filler, Kind.TABLE_CELL, cell=info))
    elements.sort(key=lambda element: (element.cell.row, element.cell.col) if element.cell else (0, 0))
    return flow_element(table_address, Kind.TABLE, table=TableInfo(len(rows), cols), children=tuple(elements))


def _cached_points(node: Node | None) -> dict[int, str]:
    """c:strCache·c:numCache의 저장된 값을 점 번호별로 읽는다. 차트를 다시 계산하지 않는다."""
    points: dict[int, str] = {}
    if node is None:
        return points
    for point in node.descendants():
        if point.name == "pt" and (value := point.child("v")) is not None:
            points[as_int(point.get("idx"), len(points))] = value.text()
    return points


def _chart_title(chart: Node) -> str | None:
    title = chart.child("title")
    if title is None:
        return None
    paragraphs = ["".join(run.text() for run in node.descendants() if run.name == "t")
                  for node in title.descendants() if node.name == "p"]  # fmt: skip
    joined = "\n".join(part for part in paragraphs if part)
    return joined or None


def _chart(reference: Node, chart_address: str, context: SlideContext) -> Element:
    part = context.related_part(reference.get("id"))
    if part is None:
        return _element(context, chart_address, Kind.CHART)
    root = read_tree(context.archive, part, context.ctx.guard, frozenset({"t", "v"}))
    chart = root.child("chart")
    if chart is None:
        return _element(context, chart_address, Kind.CHART)
    series = [node for node in chart.descendants() if node.name == "ser"]
    table = _chart_table(series, address.docx_child(chart_address, "tbl", 0), context)
    return _element(context, chart_address, Kind.CHART, _chart_title(chart), children=(table,) if table else ())


def _chart_table(series: list[Node], table_address: str, context: SlideContext) -> Element | None:
    """첫 행은 계열 이름, 첫 열은 항목 이름인 표로 둔다. 파일에 저장된 값만 쓴다."""
    columns = [
        (_cached_points(node.child("tx")), _cached_points(node.child("val") or node.child("yVal"))) for node in series
    ]
    categories: dict[int, str] = {}
    for node in series:
        categories.update(_cached_points(node.child("cat") or node.child("xVal")))
    indexes = sorted({*categories, *(index for _, values in columns for index in values)})
    if not columns or not indexes:
        return None
    rows, cols = len(indexes) + 1, len(columns) + 1
    require_entry_room(rows * cols, context.ctx.guard, "차트 표 칸")
    cells: list[Element] = []

    def add_cell(row: int, col: int, text: str | None) -> None:
        cell_address = address.docx_cell(table_address, row, col)
        children = (flow_element(address.docx_child(cell_address, "p", 0), Kind.PARAGRAPH, text),) if text else ()
        context.ctx.guard.add_records(ELEMENT_RECORD_WEIGHT * 2)
        info = CellInfo(row, col, 1, 1, row == 0, _NO_BORDERS)
        cells.append(flow_element(cell_address, Kind.TABLE_CELL, cell=info, children=children))

    add_cell(0, 0, None)
    for col, (names, _) in enumerate(columns, start=1):
        add_cell(0, col, next(iter(names.values()), None))
    for row, index in enumerate(indexes, start=1):
        add_cell(row, 0, categories.get(index))
        for col, (_, values) in enumerate(columns, start=1):
            add_cell(row, col, values.get(index))
    return flow_element(table_address, Kind.TABLE, table=TableInfo(rows, cols), children=tuple(cells))


def _diagram(reference: Node, diagram_address: str, context: SlideContext) -> Element | None:
    """SmartArt 글은 데이터 모델 부품의 점 차례대로 읽는다. 그림 부품(drawing)은 같은 글의 사본이라 읽지 않는다."""
    part = context.related_part(reference.get("dm"))
    if part is None:
        return None
    root = read_tree(context.archive, part, context.ctx.guard)
    points = root.child("ptLst")
    bodies: list[Node] = []
    for point in points.children_named("pt") if points is not None else ():
        if point.get("type") in _DIAGRAM_SKIPPED_POINTS:
            continue
        body = point.child("t")
        if body is not None:
            bodies.extend(body.children_named("p"))
    paragraphs = context.reader.paragraph_list(bodies, diagram_address, ())
    return _element(context, diagram_address, Kind.SHAPE, children=tuple(paragraphs)) if paragraphs else None
