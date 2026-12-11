"""docx를 원본 XML에서 읽어 문서 모델로 옮긴다(REQ-ENG-040). 줄 배치가 파일에 없어 쪽 모델은 조판 백엔드(engines/render)가 만든다."""

import zipfile
from dataclasses import replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.docx.blocks import BlockReader
from docengine.engines.docx.numbering import Numbering
from docengine.engines.docx.styles import Styles
from docengine.engines.docx.tree import XmlNode, read_tree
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
from docengine.engines.render import with_rendered_pages
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, Element, FormatCode, Kind, address

ENGINE_NAME = "docengine-docx"
ENGINE_VERSION = "1"
_DEFAULT_MAIN_PART = "word/document.xml"
_NON_CONTENT_NOTE_TYPES = frozenset({"separator", "continuationSeparator", "continuationNotice"})
#: 검증 안 됨: md 엔진과 같은 값. 이보다 깊으면 프로세스 사이 전달의 pickle이 재귀 한도에 닿을 수 있어 막는다.
MAX_ELEMENT_DEPTH = 64


class DocxEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.DOCX})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        try:
            archive = open_zip_archive(data, ctx.guard.limits)
        except zipfile.BadZipFile as error:
            raise corrupt(f"ZIP을 열 수 없다: {error}") from error
        with archive:
            try:
                return _read_document(data, archive, ctx)
            except RecursionError as error:
                raise ParseError(ErrorCode.LIMIT_EXCEEDED, "docx 중첩이 너무 깊어 읽지 못했다") from error


class _Package:
    """본문 부품과 그 관계로 찾은 부품들. 관계에 없는 부품과 외부 관계는 열지 않는다."""

    def __init__(self, archive: zipfile.ZipFile, guard: LimitGuard) -> None:
        self.archive = archive
        self.guard = guard
        self.names = frozenset(archive.namelist())
        self.main_part = self._main_part()
        if self.main_part not in self.names:
            raise corrupt(f"필수 부품 {self.main_part}이 없다")
        self.relationships = self.relationships_of(self.main_part)

    def _main_part(self) -> str:
        if ROOT_RELATIONSHIPS in self.names:
            for relationship in read_relationships(self.archive, ROOT_RELATIONSHIPS, self.guard).values():
                if relationship.kind.endswith("/officeDocument") and not relationship.external:
                    return resolve_target("", relationship.target)
        return _DEFAULT_MAIN_PART

    def relationships_of(self, part: str) -> dict[str, Relationship]:
        rels_part = relationships_part(part)
        return read_relationships(self.archive, rels_part, self.guard) if rels_part in self.names else {}

    def related_parts(self, kind: str) -> list[str]:
        """관계 Type의 마지막 마디로 비교한다. Transitional과 Strict는 앞부분만 다르다."""
        parts = (
            resolve_target(self.main_part, relationship.target)
            for relationship in self.relationships.values()
            if relationship.kind.rpartition("/")[2] == kind and not relationship.external
        )
        return [part for part in parts if part in self.names]

    def first_tree(self, kind: str) -> tuple[str, XmlNode] | None:
        parts = self.related_parts(kind)
        return (parts[0], read_tree(self.archive, parts[0], self.guard)) if parts else None


def _content_nodes(root: XmlNode | None, child_name: str) -> list[tuple[int, XmlNode]]:
    """각주·미주·메모의 (XML 위치, 요소). w:id에 음수나 중복이 있어도 주소가 겹치지 않게 위치를 쓴다."""
    if root is None:
        return []
    return [
        (position, node)
        for position, node in enumerate(root.children)
        if node.name == child_name and node.attribute("type") not in _NON_CONTENT_NOTE_TYPES
    ]


def _note_addresses(nodes: list[tuple[int, XmlNode]], prefix: str) -> dict[str, str]:
    addresses: dict[str, str] = {}
    for position, node in nodes:
        if (note_id := node.attribute("id")) is not None:
            addresses.setdefault(note_id, address.docx_part(prefix, position))
    return addresses


def _read_document(data: bytes, archive: zipfile.ZipFile, ctx: EngineContext) -> Canonical:
    package = _Package(archive, ctx.guard)
    styles_tree = package.first_tree("styles")
    styles = Styles(styles_tree[1] if styles_tree else None)
    numbering_tree = package.first_tree("numbering")
    numbering = Numbering(numbering_tree[1] if numbering_tree else None, styles)
    footnotes = package.first_tree("footnotes")
    endnotes = package.first_tree("endnotes")
    footnote_nodes = _content_nodes(footnotes[1] if footnotes else None, "footnote")
    endnote_nodes = _content_nodes(endnotes[1] if endnotes else None, "endnote")
    reader = BlockReader(
        archive, ctx, styles, numbering, _note_addresses(footnote_nodes, "fn"), _note_addresses(endnote_nodes, "en")
    )
    # 메모를 먼저 만든다. 본문 문단이 참조하는 대로 자기 자식으로 가져간다.
    reader.pending_comments = _read_comments(package, reader)
    root = read_tree(archive, package.main_part, ctx.guard)
    main_body = root.child("body")
    if main_body is None:
        raise corrupt(f"부품 {package.main_part}에 본문(body)이 없다")
    reader.start_part(package.main_part, package.relationships)
    body = reader.blocks(main_body, None)
    furniture = _read_furniture(package, reader)
    notes = (
        *_read_notes(footnotes[0] if footnotes else "", footnote_nodes, "fn", Kind.FOOTNOTE, package, reader),
        *_read_notes(endnotes[0] if endnotes else "", endnote_nodes, "en", Kind.ENDNOTE, package, reader),
    )
    # 스키마의 notes·furniture가 메모를 받지 않으므로 어느 문단도 참조하지 않은 메모는 본문 끝에 두어 글을 잃지 않는다.
    body = (*body, *reader.pending_comments.values())
    _refuse_deep_tree((*body, *furniture, *notes))
    canonical = flow_canonical(data, FormatCode.DOCX, ENGINE_NAME, ENGINE_VERSION, body)
    canonical = replace(
        canonical,
        document=replace(canonical.document, furniture=furniture, notes=notes),
        metadata=with_core_properties(archive, canonical.metadata, ctx.guard),
        warnings=tuple(reader.warnings),
    )
    return with_rendered_pages(canonical, data, FormatCode.DOCX, ctx, font_aliases=_font_aliases(package))


def _font_aliases(package: _Package) -> dict[str, str]:
    """글꼴 표(fontTable)의 altName. Word는 글꼴이 없을 때 이 이름으로 바꿔 그린다."""
    font_table = package.first_tree("fontTable")
    if font_table is None:
        return {}
    aliases: dict[str, str] = {}
    for font in font_table[1].children:
        name, alias = font.attribute("name"), font.child_value("altName")
        if font.name == "font" and name and alias:
            aliases.setdefault(name, alias)
    return aliases


def _read_comments(package: _Package, reader: BlockReader) -> dict[str, Element]:
    comments = package.first_tree("comments")
    if comments is None:
        return {}
    reader.start_part(comments[0], package.relationships_of(comments[0]))
    collected: dict[str, Element] = {}
    for position, node in _content_nodes(comments[1], "comment"):
        comment_address = address.docx_part("cm", position)
        element = flow_element(comment_address, Kind.COMMENT, children=reader.blocks(node, comment_address))
        collected.setdefault(node.attribute("id") or comment_address, element)
    return collected


def _read_furniture(package: _Package, reader: BlockReader) -> tuple[Element, ...]:
    furniture: list[Element] = []
    for kind, prefix, element_kind in (("header", "hdr", Kind.HEADER), ("footer", "ftr", Kind.FOOTER)):
        for index, part in enumerate(package.related_parts(kind)):
            reader.start_part(part, package.relationships_of(part))
            part_address = address.docx_part(prefix, index)
            children = reader.blocks(read_tree(package.archive, part, package.guard), part_address)
            if children:
                furniture.append(flow_element(part_address, element_kind, children=children))
    return tuple(furniture)


def _read_notes(
    part: str, nodes: list[tuple[int, XmlNode]], prefix: str, kind: Kind, package: _Package, reader: BlockReader
) -> list[Element]:
    if not nodes:
        return []
    reader.start_part(part, package.relationships_of(part))
    notes: list[Element] = []
    for position, node in nodes:
        note_address = address.docx_part(prefix, position)
        notes.append(flow_element(note_address, kind, children=reader.blocks(node, note_address)))
    return notes


def _refuse_deep_tree(elements: tuple[Element, ...], depth: int = 1) -> None:
    if depth > MAX_ELEMENT_DEPTH and elements:
        raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"docx 요소 중첩이 상한 {MAX_ELEMENT_DEPTH}단계를 넘었다")
    for element in elements:
        _refuse_deep_tree(element.children, depth + 1)
