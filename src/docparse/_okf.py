"""docengine 정본 트리 → docparse OKF 요소 목록(heading·paragraph·table·image 네 종류의 평평한 목록).
규칙의 근거와 docparse와 다른 곳: docs/compat/mapping.md 「정본 → OKF 요소 변환」."""

import mimetypes
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

from docengine.model import Canonical, FormatCode, Kind
from docengine.model import Element as CanonicalElement
from docengine.model.traverse import iter_draw_items
from docengine.model.types import NOTE_KINDS, Image
from docparse.document import Cell, Element, ElementKind, Table

#: docparse source_kind 값(회사 리뷰 2.4절: hwp·pdf·pptx·xlsx·image). 나머지 형식은 docengine 값을 그대로 쓴다.
SOURCE_KINDS: dict[FormatCode, str] = {
    FormatCode.HWP5: "hwp",
    FormatCode.PDF: "pdf",
    FormatCode.PPTX: "pptx",
    FormatCode.XLSX: "xlsx",
    FormatCode.IMAGE: "image",
}
#: 메타데이터 키. 머리말은 회사 출력 비교의 d01 실측(docparse_metadata), 꼬리말은 추론이다.
FURNITURE_KEYS: dict[Kind, str] = {Kind.HEADER: "머리말", Kind.FOOTER: "꼬리말"}
#: 각주를 본문 문단으로 넣는 모양. 회사 출력 비교의 d01·d10 실측 "(주: 159) …)"에서 가져왔다.
NOTE_OPEN = "(주: "
NOTE_CLOSE = ")"
_PARAGRAPH_KINDS = frozenset({Kind.PARAGRAPH, Kind.LIST_ITEM, Kind.QUOTE, Kind.CODE_BLOCK, Kind.CAPTION})
_CELL_TEXT_KINDS = frozenset({*_PARAGRAPH_KINDS, Kind.HEADING})
_MISSING_IMAGE = "docengine 정본 쪽 모델에 이 그림의 바이트가 없습니다"


def source_kind(canonical: Canonical) -> str:
    fmt = canonical.metadata.format
    if fmt is None:
        return "unknown"
    return SOURCE_KINDS.get(fmt, fmt.value)


def first_page(element: CanonicalElement) -> int | None:
    """docparse는 HWP 요소의 시작 쪽만 쓴다(회사 출력 비교)."""
    return min((anchor.page for anchor in element.anchors), default=None)


def section_paths(elements: Sequence[Element]) -> list[tuple[str, ...]]:
    """docengine 청크와 같은 규칙: 제목은 자기 등급 이상의 열린 제목을 닫고, 제목 자신도 경로에 든다."""
    stack: list[tuple[int, str]] = []
    paths: list[tuple[str, ...]] = []
    for element in elements:
        if element.kind == ElementKind.HEADING:
            level = element.level if element.level is not None else 1
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, element.text))
        paths.append(tuple(text for _, text in stack))
    return paths


def _descendants(element: CanonicalElement) -> Iterator[CanonicalElement]:
    for child in element.children:
        yield child
        yield from _descendants(child)


def _formula_text(element: CanonicalElement) -> str:
    return f"${element.text}$" if element.text else ""


def _cell_parts(element: CanonicalElement, attached_captions: frozenset[str]) -> Iterator[str]:
    for part in element.children:
        if part.hidden or part.kind is Kind.TABLE or part.id in attached_captions:
            continue
        if part.kind is Kind.FORMULA:
            if part.text:
                yield _formula_text(part)
        elif part.kind in _CELL_TEXT_KINDS and part.text and part.text.strip():
            yield part.text
        yield from _cell_parts(part, attached_captions)


def _cell_text(cell: CanonicalElement, attached_captions: frozenset[str]) -> str:
    """칸 안 중첩 표의 글과 표·그림에 붙은 캡션은 넣지 않는다. 그 글은 중첩 표 요소와 caption 칸에 한 번만 들어간다.

    근거: 회사 출력 비교에서 docparse 글자(공백 제외)는 중첩 표가 있는 문서도 정본과 같았다(같은 글을 두 번 내지 않는다).
    중첩 표 글을 바깥 칸이 아니라 중첩 표 요소 쪽에 두는 것은 추론이다.
    """
    return "\n".join(_cell_parts(cell, attached_captions))


def _note_parts(note: CanonicalElement) -> Iterator[str]:
    for part in _descendants(note):
        if part.hidden:
            continue
        if part.kind is Kind.FORMULA:
            if part.text:
                yield _formula_text(part)
        elif part.text and part.text.strip():
            yield part.text.strip()


def _owner_of_control(element_id: str) -> str:
    """hwp5 개체 컨트롤 id(…pN.cM)의 주인 문단 id. docengine md의 각주 번호도 같은 규칙으로 주인을 찾는다."""
    return element_id.rsplit(".c", 1)[0] if ".c" in element_id else element_id


def picture_files(
    canonical: Canonical, images: Mapping[str, tuple[bytes, str]], image_dir: Path
) -> dict[str, Path | None]:
    """그림 요소 id → image_dir에 쓴 파일. 쪽 모델의 장식·글상자 그림은 쓰지 않고, 바이트를 찾지 못하면 None이다."""
    pictures = {e.id for e in _all(canonical.document.body) if e.kind is Kind.PICTURE}
    refs: dict[str, str] = {}
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            if isinstance(item, Image) and item.element in pictures:
                refs.setdefault(item.element, item.ref)
    written: dict[str, Path | None] = {element_id: None for element_id in pictures}
    for element_id, ref in refs.items():
        found = images.get(ref)
        if found is None:
            written[element_id] = None
            continue
        data, media_type = found
        target = image_dir / f"{ref}{mimetypes.guess_extension(media_type) or '.bin'}"
        target.write_bytes(data)
        written[element_id] = target
    return written


class _Flattener:
    def __init__(
        self,
        canonical: Canonical,
        source_paragraphs: Mapping[str, str],
        pictures: Mapping[str, Path | None] | None,
    ) -> None:
        self.source_paragraphs = source_paragraphs
        self.pictures = pictures
        self.elements: list[Element] = []
        #: 정본 문단 id → 그 문단에서 만든 OKF 요소. 수식을 같은 문단 글에 덧붙일 때 찾는다.
        self.by_source: dict[str, Element] = {}
        document = canonical.document
        self.captions: dict[str, str] = {}
        attached: set[str] = set()
        owners = {e.id for e in _all(document.body) if e.kind in {Kind.TABLE, Kind.PICTURE}}
        for element in _all(document.body):
            owner = element.id.rsplit("/", 1)[0]
            if element.kind is Kind.CAPTION and owner in owners and element.text and element.text.strip():
                joined = self.captions.get(owner)
                self.captions[owner] = element.text if joined is None else f"{joined}\n{element.text}"
                attached.add(element.id)
        #: 표·그림의 caption 칸에 들어간 캡션 요소 id. 칸 글에는 넣지 않는다.
        self.attached_captions = frozenset(attached)
        notes = [note for note in document.notes if note.kind in NOTE_KINDS and not note.hidden]
        self.note_numbers = {note.id: number for number, note in enumerate(notes, start=1)}
        referenced = {ref.note: e.id for e in _all(document.body) for ref in e.note_refs}
        self.notes_of: dict[str, list[CanonicalElement]] = {}
        for note in notes:
            owner = referenced.get(note.id, _owner_of_control(note.id))
            self.notes_of.setdefault(owner, []).append(note)
        self.emitted_notes: set[str] = set()

    def run(self, body: Sequence[CanonicalElement]) -> list[Element]:
        for element in body:
            self.walk(element, None)
        leftover = [note for notes in self.notes_of.values() for note in notes if note.id not in self.emitted_notes]
        for note in leftover:
            self.emit_note(note)
        for order, (okf, path) in enumerate(zip(self.elements, section_paths(self.elements), strict=True), 1):
            okf.reading_order = order
            okf.section_path = path
        return self.elements

    def emit(self, source: CanonicalElement, kind: ElementKind, **fields: object) -> Element:
        element = Element(
            kind,
            0,
            page=first_page(source),
            source_paragraph=self.source_paragraphs.get(source.id),
            **fields,  # type: ignore[arg-type]
        )
        self.elements.append(element)
        self.by_source[source.id] = element
        return element

    def emit_note(self, note: CanonicalElement) -> None:
        self.emitted_notes.add(note.id)
        text = " ".join(_note_parts(note))
        first = next((child for child in note.children if child.kind is Kind.PARAGRAPH), note)
        element = Element(
            ElementKind.PARAGRAPH,
            0,
            text=f"{NOTE_OPEN}{self.note_numbers[note.id]}) {text}{NOTE_CLOSE}",
            page=first_page(first) or first_page(note),
            source_paragraph=self.source_paragraphs.get(first.id),
        )
        self.elements.append(element)

    def emit_notes_of(self, element_ids: Sequence[str]) -> None:
        for element_id in element_ids:
            for note in self.notes_of.get(element_id, ()):
                if note.id not in self.emitted_notes:
                    self.emit_note(note)

    def walk(self, element: CanonicalElement, cell: tuple[int, int] | None) -> None:
        if element.hidden:
            return
        kind = element.kind
        if kind is Kind.HEADING and element.text and element.text.strip():
            level = element.heading.level if element.heading is not None else 1
            self.emit(element, ElementKind.HEADING, text=element.text, level=level)
        elif kind is Kind.CAPTION and element.id.rsplit("/", 1)[0] in self.captions:
            pass
        elif kind in _PARAGRAPH_KINDS and element.text and element.text.strip():
            marker = element.list_item.marker if element.list_item is not None else None
            depth = element.list_item.depth + 1 if element.list_item is not None else None
            self.emit(element, ElementKind.PARAGRAPH, text=element.text, list_marker=marker, list_level=depth)
        elif kind is Kind.FORMULA:
            self.add_formula(element)
        elif kind is Kind.TABLE:
            self.add_table(element)
            return
        elif kind is Kind.PICTURE:
            self.add_picture(element, cell)
        for child in element.children:
            self.walk(child, cell)
        self.emit_notes_of([element.id])

    def add_formula(self, formula: CanonicalElement) -> None:
        text = _formula_text(formula)
        if not text:
            return
        owner = self.by_source.get(_owner_of_control(formula.id))
        if owner is not None and owner.kind != ElementKind.TABLE:
            owner.text = f"{owner.text} {text}" if owner.text else text
            return
        self.emit(formula, ElementKind.PARAGRAPH, text=text)

    def add_table(self, table: CanonicalElement) -> None:
        info = table.table
        cells = [child for child in table.children if child.kind is Kind.TABLE_CELL and child.cell is not None]
        self.emit(
            table,
            ElementKind.TABLE,
            table=Table(
                info.rows if info else 0,
                info.cols if info else 0,
                [
                    Cell(
                        _cell_text(cell, self.attached_captions),
                        cell.cell.row,
                        cell.cell.col,
                        cell.cell.row_span,
                        cell.cell.col_span,
                    )
                    for cell in cells
                    if cell.cell is not None
                ],
            ),
            caption=self.captions.get(table.id),
        )
        for cell in cells:
            assert cell.cell is not None
            for inner in _cell_objects(cell):
                if inner.kind is Kind.TABLE:
                    self.add_table(inner)
                else:
                    self.add_picture(inner, (cell.cell.row, cell.cell.col))
        self.emit_notes_of([table.id, *(inner.id for inner in _descendants(table))])

    def add_picture(self, picture: CanonicalElement, cell: tuple[int, int] | None) -> None:
        image_path: str | None = None
        image_error: str | None = None
        if self.pictures is not None:
            written = self.pictures.get(picture.id)
            if written is None:
                image_error = _MISSING_IMAGE
            else:
                image_path = str(written)
        self.emit(
            picture,
            ElementKind.IMAGE,
            caption=self.captions.get(picture.id),
            image_path=image_path,
            image_error=image_error,
            table_cell=cell,
        )


def _cell_objects(cell: CanonicalElement) -> Iterator[CanonicalElement]:
    """칸 안의 그림과 중첩 표(중첩 표 안쪽은 그 표가 다시 낸다). 표는 바깥 표 뒤에 따로 낸다(차례는 추론)."""
    for child in cell.children:
        if child.hidden:
            continue
        if child.kind in (Kind.TABLE, Kind.PICTURE):
            yield child
            if child.kind is Kind.TABLE:
                continue
        yield from _cell_objects(child)


def _top_tables(elements: Sequence[CanonicalElement]) -> Iterator[CanonicalElement]:
    """다른 표 안에 있지 않은 표. 중첩 표는 add_table이 낸다."""
    for element in elements:
        if element.hidden:
            continue
        if element.kind is Kind.TABLE:
            yield element
        else:
            yield from _top_tables(element.children)


def _all(elements: Sequence[CanonicalElement]) -> Iterator[CanonicalElement]:
    for element in elements:
        yield element
        yield from _descendants(element)


def okf_elements(
    canonical: Canonical,
    source_paragraphs: Mapping[str, str],
    pictures: Mapping[str, Path | None] | None = None,
) -> list[Element]:
    """pictures를 주면 그림 요소에 image_path나 image_error를 채운다."""
    return _Flattener(canonical, source_paragraphs, pictures).run(canonical.document.body)


def furniture_metadata(canonical: Canonical) -> dict[str, str]:
    texts: dict[str, list[str]] = {}
    for furniture in canonical.document.furniture:
        key = FURNITURE_KEYS.get(furniture.kind)
        if key is None or furniture.hidden:
            continue
        text = "\n".join(part.text for part in _descendants(furniture) if part.text and part.text.strip())
        if text and text not in texts.setdefault(key, []):
            texts[key].append(text)
    return {key: "\n".join(values) for key, values in texts.items() if values}


def furniture_tables(canonical: Canonical, source_paragraphs: Mapping[str, str]) -> list[Element]:
    """머리말·꼬리말·각주 안의 표. read_table_grid가 파일 격자의 모든 표를 내도록 본문 요소 뒤에 붙인다."""
    flattener = _Flattener(canonical, source_paragraphs, None)
    for table in _top_tables((*canonical.document.furniture, *canonical.document.notes)):
        flattener.add_table(table)
    return [element for element in flattener.elements if element.kind == ElementKind.TABLE]


def hwp_source_paragraphs(data: bytes) -> dict[str, str]:
    """정본 요소 id → docparse source_paragraph(rea-hwp record_id "구역:기록 순번").

    docengine hwp 엔진의 요소 트리를 한 번 더 만들어 그 원본 위치 대응을 뒤집는다. 요소 하나에 기록이 여럿이면
    (표 컨트롤과 TABLE 기록 등) 가장 앞 기록을 쓴다. 문단은 PARA_HEADER 기록이며 회사 d01 실측 값과 맞는다.
    표·그림이 컨트롤의 가장 앞 기록(CTRL_HEADER)을 쓰는지는 추론이다(docparse 표 열쇠가 어느 기록인지 확인하지 못함).
    """
    from rea_hwp import HwpDocument

    from docengine.engines.hwp.document import TreeBuilder

    located = TreeBuilder(HwpDocument.open(data)).build().located
    first: dict[str, tuple[int, int]] = {}
    for record, element_id in located.items():
        section, index = (int(part) for part in record.split(":"))
        if element_id not in first or (section, index) < first[element_id]:
            first[element_id] = (section, index)
    return {element_id: f"{section}:{index}" for element_id, (section, index) in first.items()}
