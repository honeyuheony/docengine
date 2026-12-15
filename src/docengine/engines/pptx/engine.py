"""pptx를 원본 XML에서 읽어 문서 모델로 옮긴다(REQ-ENG-040). 쪽 모델은 조판 백엔드(engines/render)가 만든다."""

import zipfile
from dataclasses import dataclass, replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import flow_canonical, flow_element
from docengine.engines.limits import LimitGuard, open_zip_archive
from docengine.engines.ooxml import (
    ROOT_RELATIONSHIPS,
    Relationship,
    corrupt,
    read_relationships,
    relationships_part,
    resolve_target,
    with_core_properties,
)
from docengine.engines.pptx.shapes import SlideContext, offset_of, placeholder_of, read_static_text, read_tree_shapes
from docengine.engines.pptx.styles import LevelStyles, ThemeColors, level_styles
from docengine.engines.pptx.text import TextReader
from docengine.engines.render import with_rendered_pages
from docengine.engines.xml_tree import Node, read_tree
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, Element, FormatCode, Kind, WarningRecord, address

ENGINE_NAME = "docengine-pptx"
ENGINE_VERSION = "1"
_DEFAULT_MAIN_PART = "ppt/presentation.xml"
_HIDDEN_SHOW = "0"
#: 검증 안 됨: docx·md 엔진과 같은 값. 이보다 깊으면 프로세스 사이 전달의 pickle이 재귀 한도에 닿을 수 있어 막는다.
MAX_ELEMENT_DEPTH = 64
_TITLE_TYPES = frozenset({"title", "ctrTitle"})
_FOOT_TYPES = frozenset({"dt", "ftr", "sldNum", "hdr"})


class PptxEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.PPTX})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        try:
            archive = open_zip_archive(data, ctx.guard.limits)
        except zipfile.BadZipFile as error:
            raise corrupt(f"ZIP을 열 수 없다: {error}") from error
        with archive:
            try:
                return _read_presentation(data, archive, ctx)
            except RecursionError as error:
                raise ParseError(ErrorCode.LIMIT_EXCEEDED, "pptx 중첩이 너무 깊어 읽지 못했다") from error


@dataclass(frozen=True)
class _Placeholder:
    kind: str
    index: str | None
    list_style: LevelStyles
    offset: tuple[int, int] | None = None


@dataclass
class _Master:
    part: str
    position: int
    tree: Node
    colors: ThemeColors
    title_style: LevelStyles
    body_style: LevelStyles
    other_style: LevelStyles
    placeholders: list[_Placeholder]
    static_used: bool = False


@dataclass
class _Layout:
    part: str
    position: int
    tree: Node
    master: _Master
    placeholders: list[_Placeholder]


class _Package:
    def __init__(self, archive: zipfile.ZipFile, guard: LimitGuard) -> None:
        self.archive = archive
        self.guard = guard
        self.names = frozenset(archive.namelist())
        self.main_part = self._main_part()
        if self.main_part not in self.names:
            raise corrupt(f"필수 부품 {self.main_part}이 없다")
        self._masters: dict[str, _Master] = {}
        self._layouts: dict[str, _Layout] = {}
        self._themes: dict[str, Node | None] = {}

    def _main_part(self) -> str:
        if ROOT_RELATIONSHIPS in self.names:
            for relationship in read_relationships(self.archive, ROOT_RELATIONSHIPS, self.guard).values():
                if relationship.kind.endswith("/officeDocument") and not relationship.external:
                    return resolve_target("", relationship.target)
        return _DEFAULT_MAIN_PART

    def relationships_of(self, part: str) -> dict[str, Relationship]:
        rels_part = relationships_part(part)
        return read_relationships(self.archive, rels_part, self.guard) if rels_part in self.names else {}

    def related(self, part: str, relationships: dict[str, Relationship], kind: str) -> list[str]:
        """관계 Type의 마지막 마디로 비교한다. 외부 관계와 패키지에 없는 부품은 열지 않는다."""
        targets = (
            resolve_target(part, relationship.target)
            for relationship in relationships.values()
            if relationship.kind.rpartition("/")[2] == kind and not relationship.external
        )
        return [target for target in targets if target in self.names]

    def tree(self, part: str) -> Node:
        return read_tree(self.archive, part, self.guard)

    def layout_of(self, slide_part: str, relationships: dict[str, Relationship]) -> _Layout | None:
        parts = self.related(slide_part, relationships, "slideLayout")
        if not parts:
            return None
        part = parts[0]
        if part not in self._layouts:
            layout_relationships = self.relationships_of(part)
            masters = self.related(part, layout_relationships, "slideMaster")
            if not masters:
                return None
            master = self._master(masters[0])
            tree = self.tree(part)
            self._layouts[part] = _Layout(part, len(self._layouts), tree, master, _placeholders(tree, master.colors))
        return self._layouts[part]

    def _master(self, part: str) -> _Master:
        if part not in self._masters:
            tree = self.tree(part)
            themes = self.related(part, self.relationships_of(part), "theme")
            colors = ThemeColors(self.tree(themes[0]) if themes else None, tree.child("clrMap"))
            styles = tree.child("txStyles")
            self._masters[part] = _Master(
                part, len(self._masters), tree, colors,
                level_styles(styles.child("titleStyle") if styles else None, colors),
                level_styles(styles.child("bodyStyle") if styles else None, colors),
                level_styles(styles.child("otherStyle") if styles else None, colors),
                _placeholders(tree, colors),
            )  # fmt: skip
        return self._masters[part]

    @property
    def layouts(self) -> list[_Layout]:
        return sorted(self._layouts.values(), key=lambda layout: layout.position)


def _shape_tree(part_root: Node) -> Node | None:
    data = part_root.child("cSld")
    return data.child("spTree") if data is not None else None


def _placeholders(part_root: Node, colors: ThemeColors) -> list[_Placeholder]:
    tree = _shape_tree(part_root)
    found: list[_Placeholder] = []
    for shape in tree.children_named("sp") if tree is not None else ():
        placeholder = placeholder_of(shape)
        if placeholder is None:
            continue
        body = shape.child("txBody")
        styles = level_styles(body.child("lstStyle") if body is not None else None, colors)
        found.append(_Placeholder(placeholder.get("type") or "body", placeholder.get("idx"), styles, offset_of(shape)))
    return found


def _matching(placeholders: list[_Placeholder], kind: str, index: str | None) -> _Placeholder | None:
    if index is not None:
        for placeholder in placeholders:
            if placeholder.index == index:
                return placeholder
    return next((placeholder for placeholder in placeholders if placeholder.kind == kind), None)


def _master_family(kind: str) -> str:
    if kind in _TITLE_TYPES:
        return "title"
    return kind if kind in _FOOT_TYPES else "body"


def _style_chain(layout: _Layout | None, placeholder: Node, shape_style: LevelStyles) -> tuple[LevelStyles, ...]:
    """자리 표시자의 상속 층을 아래층부터 돌려준다."""
    if layout is None:
        return (shape_style,)
    kind = placeholder.get("type") or "body"
    family = _master_family(kind)
    master = layout.master
    base = {"title": master.title_style, "body": master.body_style}.get(family, master.other_style)
    from_master = next((item for item in master.placeholders if item.kind == family), None)
    from_layout = _matching(layout.placeholders, kind, placeholder.get("idx"))
    return (
        base,
        from_master.list_style if from_master else {},
        from_layout.list_style if from_layout else {},
        shape_style,
    )


def _inherited_offset(layout: _Layout | None, placeholder: Node) -> tuple[int, int] | None:
    """자리 표시자가 자기 위치를 적지 않았으면 레이아웃, 그다음 마스터의 위치를 쓴다."""
    if layout is None:
        return None
    kind = placeholder.get("type") or "body"
    from_layout = _matching(layout.placeholders, kind, placeholder.get("idx"))
    if from_layout is not None and from_layout.offset is not None:
        return from_layout.offset
    family = _master_family(kind)
    from_master = next((item for item in layout.master.placeholders if item.kind == family), None)
    return from_master.offset if from_master is not None else None


def _read_presentation(data: bytes, archive: zipfile.ZipFile, ctx: EngineContext) -> Canonical:
    package = _Package(archive, ctx.guard)
    main = package.tree(package.main_part)
    main_relationships = package.relationships_of(package.main_part)
    default_colors = ThemeColors(None, None)
    default_style = level_styles(main.child("defaultTextStyle"), default_colors)
    slide_list = main.child("sldIdLst")
    warnings: list[WarningRecord] = []
    slides: list[Element] = []
    furniture: list[Element] = []
    emitted_images: dict[str, str] = {}
    for position, entry in enumerate(slide_list.children_named("sldId") if slide_list is not None else ()):
        slide_address = address.slide(position)
        relationship = main_relationships.get(entry.get("id") or "")
        part = (
            resolve_target(package.main_part, relationship.target)
            if relationship and not relationship.external
            else None
        )
        if part is None or part not in package.names:
            warnings.append(
                WarningRecord(
                    WarningCode.TEXT_LOSS, f"슬라이드 부품을 찾지 못해 읽지 못했다: {entry.get('id')}", slide_address
                )
            )
            continue
        slide, slide_furniture = _read_slide(
            package, ctx, part, slide_address, default_style, warnings, emitted_images
        )
        slides.append(slide)
        furniture.extend(slide_furniture)
    furniture.extend(_read_masters(package, warnings))
    _refuse_deep_tree((*slides, *furniture))
    canonical = flow_canonical(data, FormatCode.PPTX, ENGINE_NAME, ENGINE_VERSION, tuple(slides))
    canonical = replace(
        canonical,
        document=replace(canonical.document, furniture=tuple(furniture)),
        metadata=with_core_properties(archive, canonical.metadata, ctx.guard),
        warnings=tuple(warnings),
    )
    return with_rendered_pages(canonical, data, FormatCode.PPTX, ctx)


def _read_slide(
    package: _Package,
    ctx: EngineContext,
    part: str,
    slide_address: str,
    default_style: LevelStyles,
    warnings: list[WarningRecord],
    emitted_images: dict[str, str],
) -> tuple[Element, list[Element]]:
    root = package.tree(part)
    relationships = package.relationships_of(part)
    layout = package.layout_of(part, relationships)
    colors = layout.master.colors if layout is not None else ThemeColors(None, None)

    def chain_for(placeholder: Node | None, shape_style: LevelStyles) -> tuple[LevelStyles, ...]:
        if placeholder is None:
            return (default_style, shape_style)
        return _style_chain(layout, placeholder, shape_style)

    context = SlideContext(
        package.archive, ctx, part, relationships, package.names, TextReader(colors, warnings), colors, chain_for,
        lambda placeholder: _inherited_offset(layout, placeholder), emitted_images=emitted_images,
    )  # fmt: skip
    tree = _shape_tree(root)
    body, furniture = read_tree_shapes(tree, slide_address, context) if tree is not None else ([], [])
    body.extend(_read_notes(package, part, relationships, slide_address, colors, warnings))
    body.extend(_read_comments(package, part, relationships, slide_address, colors, warnings))
    ctx.guard.add_records()
    slide = flow_element(slide_address, Kind.SLIDE, children=tuple(body), hidden=root.get("show") == _HIDDEN_SHOW)
    return slide, furniture


def _read_notes(
    package: _Package,
    part: str,
    relationships: dict[str, Relationship],
    slide_address: str,
    colors: ThemeColors,
    warnings: list[WarningRecord],
) -> list[Element]:
    """슬라이드 노트는 노트 쪽의 본문 자리 표시자만 읽는다. 쪽 번호와 슬라이드 그림 자리는 노트 글이 아니다."""
    parts = package.related(part, relationships, "notesSlide")
    if not parts:
        return []
    tree = _shape_tree(package.tree(parts[0]))
    if tree is None:
        return []
    reader = TextReader(colors, warnings)
    notes_address = address.docx_child(slide_address, "notes", 0)
    children: list[Element] = []
    for shape in tree.children_named("sp"):
        placeholder = placeholder_of(shape)
        body = shape.child("txBody")
        if body is None or placeholder is None or placeholder.get("type") not in (None, "body"):
            continue
        shape_address = address.docx_child(notes_address, "sp", _shape_number(shape))
        children.extend(reader.paragraphs(body, shape_address))
    return [flow_element(notes_address, Kind.NOTES, children=tuple(children))] if children else []


def _shape_number(shape: Node) -> int:
    properties = shape.child("nvSpPr")
    identity = properties.child("cNvPr") if properties is not None else None
    raw = identity.get("id") if identity is not None else None
    return int(raw) if raw is not None and raw.isdecimal() else 0


def _read_comments(
    package: _Package,
    part: str,
    relationships: dict[str, Relationship],
    slide_address: str,
    colors: ThemeColors,
    warnings: list[WarningRecord],
) -> list[Element]:
    """옛 형식(p:cm/p:text)과 새 형식(p188:cm·p188:reply의 txBody)을 파일에 적힌 차례대로 읽는다."""
    reader = TextReader(colors, warnings)
    comments: list[Element] = []
    for comment_part in package.related(part, relationships, "comments"):
        for node in package.tree(comment_part).descendants():
            if node.name not in ("cm", "reply"):
                continue
            comment_address = address.docx_child(slide_address, "cm", len(comments))
            body = node.child("txBody")
            if body is not None:
                children = reader.paragraphs(body, comment_address)
                if children:
                    comments.append(flow_element(comment_address, Kind.COMMENT, children=children))
            elif (old_text := node.child("text")) is not None and old_text.text().strip():
                paragraph_address = address.docx_child(comment_address, "p", 0)
                paragraph = flow_element(paragraph_address, Kind.PARAGRAPH, old_text.text())
                comments.append(flow_element(comment_address, Kind.COMMENT, children=(paragraph,)))
    return comments


def _read_masters(package: _Package, warnings: list[WarningRecord]) -> list[Element]:
    """슬라이드가 실제로 쓰는 레이아웃과 마스터의 고정 글을 부수 트리에 둔다. 자리 표시자 글은 안내 문구라 읽지 않는다."""
    furniture: list[Element] = []
    layouts = package.layouts
    masters = sorted(
        {layout.master.part: layout.master for layout in layouts}.values(), key=lambda master: master.position
    )
    for prefix, sources in (("lay", layouts), ("mst", masters)):
        for source in sources:
            colors = source.colors if isinstance(source, _Master) else source.master.colors
            part_address = address.docx_part(prefix, source.position)
            tree = _shape_tree(source.tree)
            children = read_static_text(tree, part_address, TextReader(colors, warnings)) if tree is not None else ()
            if children:
                furniture.append(flow_element(part_address, Kind.MASTER_PAGE, children=children))
    return furniture


def _refuse_deep_tree(elements: tuple[Element, ...], depth: int = 1) -> None:
    if depth > MAX_ELEMENT_DEPTH and elements:
        raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"pptx 요소 중첩이 상한 {MAX_ELEMENT_DEPTH}단계를 넘었다")
    for element in elements:
        _refuse_deep_tree(element.children, depth + 1)
