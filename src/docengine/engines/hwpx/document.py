"""hwpx(OWPML) 구역 XML에서 hwp5 TreeBuilder와 같은 문서 모델 요소 트리를 만든다.

컨트롤 번호는 hwp5 문단의 확장 컨트롤(CTRL_HEADER) 차례와 맞아야 하므로, hwp5에서 CTRL_HEADER가 되는 XML 요소만 센다.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import posixpath
import re
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from xml.etree import ElementTree

from docengine.engines.hwp import plain_paragraph_text
from docengine.engines.hwp.headings import ParagraphLook, look_headings
from docengine.engines.hwp.markers import is_layout_table
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, open_zip_archive
from docengine.engines.ooxml import ZIP_READ_ERRORS, parse_part
from docengine.errors import ErrorCode, ParseError
from docengine.model import Border, Borders, CellInfo, FormatCode, HeadingSource, Kind, TableInfo, address

_SECTION_FILE = re.compile(r"Contents/section(\d+)\.xml")
_MANIFEST_FILE = "Contents/content.hpf"
_FALSE_VALUES = frozenset({"0", "false"})
_ZIP_CHUNK = 1 << 16
#: 측정함(2026-12-15, BMP 10장 247.94MiB hwpx·outputs=package,chunks·image_format=webp 실서버 측정):
#: 작업자 VmPeak 835.49MiB·VmHWM 603.48MiB, 서버 본체 VmPeak 570.92MiB·VmHWM 413.82MiB로
#: hwpx 작업자 RLIMIT_AS(측정 당시 2,048MiB, 쪽 조판을 넣으며 6,144MiB)의 절반 이하를 유지하면서 서버 요청 상한(100MiB)의 2.5배 이상을 수용한다.
_MAX_PICTURE_BYTES = 256 << 20
ImageEmitter = Callable[[str, bytes, str], None]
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
    image_ref: str | None = None
    #: 문단 글에서 컨트롤(각주·자동 번호·개체 등)이 놓인 글자 번호. 글자 대응표가 그 자리에 그려진 글자를 허용한다.
    control_points: frozenset[int] = frozenset()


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


def _paragraph_parts(
    paragraph: ElementTree.Element,
) -> tuple[str, list[ElementTree.Element], list[str], frozenset[int]]:
    """문단 글, hwp5 CTRL_HEADER가 되는 컨트롤, 공백 아닌 글자를 담은 run의 charPrIDRef, 컨트롤이 놓인 글자 번호."""
    pieces: list[str] = []
    controls: list[ElementTree.Element] = []
    shapes: list[str] = []
    points: set[int] = set()
    length = 0
    for run in _children(paragraph, "run"):
        for child in run:
            name = _local(child)
            if name == "t":
                piece = _text_of(child)
                # 글 규칙은 글자마다 따로 바꾸는 표라, 조각마다 바꿔 이은 글이 통째로 바꾼 글과 같다.
                plain = plain_paragraph_text(piece)
                pieces.append(plain)
                length += len(plain)
                if piece.strip():
                    shapes.append(run.get("charPrIDRef", ""))
            elif name == "ctrl":
                points.add(length)
                controls.extend(c for c in child if _local(c) not in _INLINE_CONTROLS)
            else:
                points.add(length)
                controls.append(child)
    return "".join(pieces), controls, shapes, frozenset(points)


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


@dataclass(frozen=True)
class _ManifestItem:
    href: str
    external: bool


def _bindata_part(href: str | None) -> str | None:
    """패키지 안 BinData/ 경로만 돌려준다. 외부 주소나 상위 경로는 열지 않는다."""
    if not href or "://" in href or "\\" in href or href.startswith(("/", "data:")):
        return None
    part = posixpath.normpath(href)
    return part if part.startswith("BinData/") else None


def _raster_media_type(data: bytes) -> str | None:
    """래스터 그림 앞머리로 media type을 정한다. 비래스터·손상 바이트는 None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        return "image/png"
    if data.startswith(b"\xff\xd8\xff") and len(data) >= 4:
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 14:
        return "image/gif"
    if data.startswith(b"BM") and len(data) >= 26:
        return "image/bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")) and len(data) >= 8:
        return "image/tiff"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _manifest_items(archive: zipfile.ZipFile, names: frozenset[str], guard: LimitGuard) -> dict[str, _ManifestItem]:
    if _MANIFEST_FILE not in names:
        return {}
    root = _parsed_part(archive, _MANIFEST_FILE, guard)
    items: dict[str, _ManifestItem] = {}
    for element in root.iter():
        if _local(element) != "item":
            continue
        item_id = element.get("id")
        href = element.get("href")
        if not item_id or not href:
            continue
        embedded = element.get("isEmbeded") or element.get("isEmbedded")
        external = embedded is not None and embedded.strip().lower() in _FALSE_VALUES
        items[item_id] = _ManifestItem(href, external)
    return items


def _picture_item_id(pic: ElementTree.Element) -> str | None:
    stack = list(reversed(list(pic)))
    while stack:
        node = stack.pop()
        tag = _local(node)
        if tag in ("caption", "drawText"):
            continue
        if tag == "img":
            ref = node.get("binaryItemIDRef")
            if ref:
                return ref
        stack.extend(reversed(list(node)))
    return None


def picture_budget_bytes(guard: LimitGuard) -> int:
    """BinData 그림 누적 해제 바이트 상한. XML 48MiB 상한과 분리해 ZIP 전체 상한과 그림 상한 중 작은 값을 쓴다."""
    zip_budget = (
        guard.limits.max_zip_expanded_bytes
        if guard.limits.max_zip_expanded_bytes is not None
        else guard.limits.max_expanded_bytes
    )
    return min(zip_budget, _MAX_PICTURE_BYTES)


def read_member_within(
    archive: zipfile.ZipFile, guard: LimitGuard, part: str, remaining: int
) -> tuple[bytes | None, int]:
    """부품을 remaining 바이트 안에서 읽는다. (바이트, 예산에서 뺄 바이트 수)이고 넘으면 바이트 자리가 None이다."""
    if remaining <= 0:
        return None, 0
    info = archive.getinfo(part)
    if info.file_size > remaining:
        return None, 0
    declared = info.file_size
    buf = bytearray(declared)
    read_bytes = 0
    with archive.open(info) as member:
        while chunk := member.read(_ZIP_CHUNK):
            guard.check_time()
            next_bytes = read_bytes + len(chunk)
            if next_bytes > remaining:
                # 선언 크기를 속인 멤버가 반복해서 CPU·메모리를 쓰지 않도록 실제 읽은 바이트를 예산에 반영한다.
                buf.clear()
                return None, next_bytes
            if next_bytes <= declared:
                buf[read_bytes:next_bytes] = chunk
            else:
                if read_bytes < declared:
                    del buf[read_bytes:]
                buf += chunk
            read_bytes = next_bytes
    if read_bytes < declared:
        del buf[read_bytes:]
    raw = bytes(buf)
    buf.clear()
    return raw, read_bytes


class _PictureStore:
    """hwpx BinData 래스터 그림을 XML 상한과 분리된 그림 예산 안에서 읽고 SHA-256으로 내보낸다."""

    def __init__(
        self,
        archive: zipfile.ZipFile,
        names: frozenset[str],
        guard: LimitGuard,
        manifest: dict[str, _ManifestItem],
        emit_image: ImageEmitter | None,
    ) -> None:
        self._archive = archive
        self._names = names
        self._guard = guard
        self._manifest = manifest
        self._emit_image = emit_image
        self._image_budget = picture_budget_bytes(guard)
        self._image_bytes = 0
        self._by_part: dict[str, str | None] = {}
        self._emitted_refs: set[str] = set()

    def _read_member(self, part: str) -> bytes | None:
        """선언 크기 선검사와 64KiB 스트리밍 누적으로 그림 예산 초과 시 해당 그림만 생략한다."""
        raw, spent = read_member_within(self._archive, self._guard, part, self._image_budget - self._image_bytes)
        self._image_bytes += spent
        return raw

    def resolve(self, item_id: str | None) -> str | None:
        if not item_id:
            return None
        entry = self._manifest.get(item_id)
        if entry is None or entry.external:
            return None
        part = _bindata_part(entry.href)
        if part is None or part not in self._names:
            return None
        if part in self._by_part:
            return self._by_part[part]
        try:
            raw = self._read_member(part)
        except ZIP_READ_ERRORS:
            # 손상된 BinData 그림 항목 때문에 문서 전체 변환을 실패시키지 않고 그림만 생략한다.
            self._by_part[part] = None
            return None
        if raw is None:
            self._by_part[part] = None
            return None
        media_type = _raster_media_type(raw)
        if media_type is None:
            self._by_part[part] = None
            return None
        digest = hashlib.sha256(raw).hexdigest()
        self._by_part[part] = digest
        if digest not in self._emitted_refs:
            self._emitted_refs.add(digest)
            if self._emit_image is not None:
                self._emit_image(digest, raw, media_type)
        return digest


class _TreeBuilder:
    def __init__(self, styles: _HeaderStyles, pictures: _PictureStore) -> None:
        self.furniture: list[HwpxNode] = []
        self.notes: list[HwpxNode] = []
        self.outline_levels = styles.outline_levels
        self.styles = styles
        self._pictures = pictures
        #: id(XML 요소) → 요소 id. 문단(p), 요소를 만드는 컨트롤, 표 칸(tc). 쪽 조판 결과를 요소에 잇는 데 쓴다.
        self.node_ids: dict[int, str] = {}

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
            text, controls, shapes, points = _paragraph_parts(paragraph)
            self.node_ids[id(paragraph)] = paragraph_address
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
                        control_points=points,
                    )
                )
            else:
                look = self.look_of(paragraph, text, shapes) if kind == Kind.PARAGRAPH else None
                nodes.append(HwpxNode(paragraph_address, kind, text=text, look=look, control_points=points))
            for control_number, control in enumerate(controls):
                nodes.extend(self.control(control, section, address.hwp_control(paragraph_address, control_number)))
        return nodes

    def control(self, control: ElementTree.Element, section: int, control_address: str) -> list[HwpxNode]:
        name = _local(control)
        if name == "tbl" or name in _SHAPES or name == "equation" or name in _FURNITURE or name in _NOTES:
            self.node_ids[id(control)] = control_address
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
                self.node_ids[id(cell)] = cell_address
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
        picture_item_id: str | None = None
        for component in _shape_components(shape):
            if _local(component) == "pic":
                has_picture = True
                if picture_item_id is None:
                    picture_item_id = _picture_item_id(component)
            for draw_text in _children(component, "drawText"):
                text_paragraphs += _sub_list_paragraphs(draw_text)
        caption_count = sum(len(_sub_list_paragraphs(caption)) for caption in _children(shape, "caption"))
        text = self.paragraphs(text_paragraphs, section, control_address, Kind.PARAGRAPH, start=caption_count)
        kind = Kind.PICTURE if has_picture and not text else Kind.TEXT_BOX if text else Kind.SHAPE
        image_ref = self._pictures.resolve(picture_item_id) if kind is Kind.PICTURE else None
        return [HwpxNode(control_address, kind, children=text, image_ref=image_ref), *captions]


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


def _header_styles(header: ElementTree.Element) -> _HeaderStyles:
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
    """엔진이 읽는 XML 부품(content.hpf·header.xml·section*.xml)의 선언 크기 합을 풀기 전에 검사한다."""
    declared = sum(
        info.file_size
        for info in archive.infolist()
        if info.filename in ("Contents/header.xml", _MANIFEST_FILE) or _SECTION_FILE.fullmatch(info.filename)
    )
    if declared > guard.limits.max_expanded_bytes:
        raise ParseError(
            ErrorCode.LIMIT_EXCEEDED,
            f"hwpx XML 부품 선언 크기 합({declared}바이트)이 상한 {guard.limits.max_expanded_bytes}바이트를 넘었다",
        )


@dataclass
class HwpxSource:
    """hwpx 한 건에서 읽은 요소 트리와, 쪽 조판이 다시 쓰는 XML 뿌리·부품 정보."""

    tree: HwpxTree
    header: ElementTree.Element
    #: (구역 번호, section*.xml 뿌리).
    sections: list[tuple[int, ElementTree.Element]]
    #: id(XML 요소) → 요소 id. XML 요소는 header·sections가 붙들고 있어 id가 다시 쓰이지 않는다.
    node_ids: dict[int, str]
    #: manifest 차례의 (항목 id, 패키지 안 BinData 부품 경로).
    bin_parts: list[tuple[str, str]]


@contextlib.contextmanager
def open_hwpx(data: bytes, guard: LimitGuard) -> Iterator[zipfile.ZipFile]:
    try:
        archive = open_zip_archive(data, guard.limits)
    except zipfile.BadZipFile as error:
        raise ParseError(ErrorCode.CORRUPT, f"hwpx ZIP을 읽지 못했다: {error}") from error
    with archive:
        _check_xml_declared_size(archive, guard)
        yield archive


def read_source(archive: zipfile.ZipFile, guard: LimitGuard, emit_image: ImageEmitter | None = None) -> HwpxSource:
    names = frozenset(archive.namelist())
    manifest = _manifest_items(archive, names, guard)
    pictures = _PictureStore(archive, names, guard, manifest, emit_image)
    header = _parsed_part(archive, "Contents/header.xml", guard)
    builder = _TreeBuilder(_header_styles(header), pictures)
    sections = _section_roots(archive, guard)
    body = [
        HwpxNode(
            address.hwp_section(number),
            Kind.SECTION,
            children=builder.paragraphs(_children(root, "p"), number, None, Kind.PARAGRAPH),
        )
        for number, root in sections
    ]
    _promote_by_look(body)
    tree = HwpxTree(body, builder.furniture, builder.notes)
    guard.add_records(ELEMENT_RECORD_WEIGHT * sum(1 for _ in _all_nodes([*tree.body, *tree.furniture, *tree.notes])))
    bin_parts = [
        (item_id, part)
        for item_id, item in manifest.items()
        if not item.external and (part := _bindata_part(item.href)) is not None and part in names
    ]
    return HwpxSource(tree, header, sections, builder.node_ids, bin_parts)


def read_tree(data: bytes, guard: LimitGuard | None = None, emit_image: ImageEmitter | None = None) -> HwpxTree:
    """guard가 없으면 hwpx 기본 상한으로 센다. 부품을 상한 없이 통째로 풀지 않기 위해서다."""
    guard = guard or LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    with open_hwpx(data, guard) as archive:
        return read_source(archive, guard, emit_image).tree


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
