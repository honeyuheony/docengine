"""docengine 정본 트리 → docparse OKF 요소 목록(heading·paragraph·table·image 네 종류의 평평한 목록).
규칙의 근거와 docparse와 다른 곳: docs/compat/mapping.md 「정본 → OKF 요소 변환」."""

import mimetypes
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from docengine.model import Canonical, FormatCode, Kind
from docengine.model import Element as CanonicalElement
from docengine.model.traverse import iter_draw_items
from docengine.model.types import NOTE_KINDS, Image
from docparse._headings import compat_heading_levels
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
#: 각주를 주인 문단 글에 넣는 모양. 회사 출력 비교의 d01·d10 실측 "(주: 159) …)"에서 가져왔다.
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


@dataclass(frozen=True)
class Inline:
    """문단 글 offset 자리의 컨트롤. element는 그 컨트롤이 만든 정본 요소 id이고, 자동 번호는 element 없이 채울 글만 있다."""

    offset: int
    element: str | None
    text: str = ""


@dataclass
class HwpSource:
    """hwp5 원본 기록에서 읽은, 정본에 없는 docparse 값. hwp5가 아닌 문서는 빈 값이다."""

    #: 정본 요소 id → source_paragraph(rea-hwp record_id "구역:기록 순번").
    paragraphs: dict[str, str] = field(default_factory=dict)
    #: 문단 요소 id → (원본 기록에서 다시 이은 문단 글, 그 글 안의 컨트롤). 다시 이은 글이 정본 글과 같을 때만 자리를 쓴다.
    inlines: dict[str, tuple[str, tuple[Inline, ...]]] = field(default_factory=dict)
    #: 각주·미주 요소 id → 참조 표지(앞 장식 문자, 번호, 뒤 장식 문자. 예: 「4)」「문1）」).
    note_labels: dict[str, str] = field(default_factory=dict)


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


def element_section_paths(elements: Sequence[Element]) -> list[tuple[str, ...]]:
    """build_document 요소의 경로. 제목 요소 자신은 자기 경로에 넣지 않는다(2차 대조의 docparse 규칙)."""
    return [
        path[:-1] if element.kind == ElementKind.HEADING else path
        for element, path in zip(elements, section_paths(elements), strict=True)
    ]


def _descendants(element: CanonicalElement) -> Iterator[CanonicalElement]:
    for child in element.children:
        yield child
        yield from _descendants(child)


def _formula_text(element: CanonicalElement) -> str:
    return f"${element.text}$" if element.text else ""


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
    def __init__(self, canonical: Canonical, source: HwpSource, pictures: Mapping[str, Path | None] | None) -> None:
        self.source = source
        self.pictures = pictures
        self.elements: list[Element] = []
        #: 정본 문단 id → 그 문단에서 만든 OKF 요소. 자리를 모르는 수식을 같은 문단 글에 덧붙일 때 찾는다.
        self.by_source: dict[str, Element] = {}
        document = canonical.document
        owners = {e.id: e.kind for e in _all(document.body) if e.kind in {Kind.TABLE, Kind.PICTURE}}
        #: 표·그림 id → 그 캡션 요소. 표 캡션은 표 앞 문단으로, 그림 캡션은 그림의 caption 칸으로 간다(2차 대조).
        self.captions: dict[str, list[CanonicalElement]] = {}
        for element in _all(document.body):
            owner = element.id.rsplit("/", 1)[0]
            if element.kind is Kind.CAPTION and owner in owners and not element.hidden:
                self.captions.setdefault(owner, []).append(element)
        #: 캡션 요소 id. 칸 글에는 넣지 않는다.
        self.attached_captions = frozenset(caption.id for captions in self.captions.values() for caption in captions)
        self.formulas_of: dict[str, list[CanonicalElement]] = {}
        for element in _all((*document.body, *document.notes)):
            if element.kind is Kind.FORMULA and _owner_of_control(element.id) != element.id:
                self.formulas_of.setdefault(_owner_of_control(element.id), []).append(element)
        #: 주인 문단 글에 넣은 수식 id. 그 수식은 따로 내지 않는다.
        self.placed_formulas: set[str] = set()
        notes = [note for note in document.notes if note.kind in NOTE_KINDS and not note.hidden]
        self.note_numbers = {note.id: number for number, note in enumerate(notes, start=1)}
        referenced = {ref.note: e.id for e in _all(document.body) for ref in e.note_refs}
        self.ref_offsets = {ref.note: ref.offset for e in _all(document.body) for ref in e.note_refs}
        self.note_owner = {note.id: referenced.get(note.id, _owner_of_control(note.id)) for note in notes}
        self.notes_of: dict[str, list[CanonicalElement]] = {}
        for note in notes:
            self.notes_of.setdefault(self.note_owner[note.id], []).append(note)
        self.emitted_notes: set[str] = set()
        self.heading_levels = compat_heading_levels(canonical)

    def run(self, body: Sequence[CanonicalElement]) -> list[Element]:
        for element in body:
            self.walk(element, None)
        leftover = [note for notes in self.notes_of.values() for note in notes if note.id not in self.emitted_notes]
        for note in leftover:
            self.emit_note(note)
        for order, (okf, path) in enumerate(zip(self.elements, element_section_paths(self.elements), strict=True), 1):
            okf.reading_order = order
            okf.section_path = path
        return self.elements

    def emit(self, source: CanonicalElement, kind: ElementKind, **fields: object) -> Element:
        element = Element(
            kind,
            0,
            page=first_page(source),
            source_paragraph=self.source.paragraphs.get(source.id),
            **fields,  # type: ignore[arg-type]
        )
        self.elements.append(element)
        self.by_source[source.id] = element
        return element

    def label(self, note: CanonicalElement) -> str:
        return self.source.note_labels.get(note.id) or f"{self.note_numbers[note.id]})"

    def composed(self, element: CanonicalElement) -> str:
        """정본 글 제자리에 자동 번호·수식·각주 참조 표지를 넣는다. 자리를 모르는 수식은 끝에, 참조 표지는 글 끝에 붙인다."""
        text = element.text or ""
        recounted, inlines = self.source.inlines.get(element.id, ("", ()))
        if recounted != text:
            inlines = ()
        at = {inline.element: (inline.offset, order) for order, inline in enumerate(inlines) if inline.element}
        pieces = [(inline.offset, order, inline.text) for order, inline in enumerate(inlines) if inline.element is None]
        trailing: list[str] = []
        for formula in self.formulas_of.get(element.id, ()):
            self.placed_formulas.add(formula.id)
            shown = _formula_text(formula)
            if not shown or formula.hidden:
                continue
            if formula.id in at:
                pieces.append((*at[formula.id], shown))
            else:
                trailing.append(shown)
        for note in self.notes_of.get(element.id, ()):
            offset = self.ref_offsets.get(note.id)
            place = at.get(note.id) or ((offset, -1) if offset is not None and offset <= len(text) else (len(text), -1))
            pieces.append((*place, self.label(note)))
        parts: list[str] = []
        last = 0
        for offset, _, shown in sorted(pieces, key=lambda piece: piece[:2]):
            parts += [text[last:offset], shown]
            last = offset
        parts.append(text[last:])
        return " ".join(part for part in ("".join(parts), *trailing) if part) if trailing else "".join(parts)

    def with_notes(self, element: CanonicalElement) -> str:
        """각주는 주인 문단 글 안에 줄바꿈 뒤로 붙인다(2차 대조의 docparse 모양 「…국가4)⏎(주: 4) …)」)."""
        lines = [self.composed(element)]
        for note in self.notes_of.get(element.id, ()):
            if note.id not in self.emitted_notes:
                lines.append(self.note_line(note))
        return "\n".join(lines)

    def note_line(self, note: CanonicalElement) -> str:
        self.emitted_notes.add(note.id)
        return f"{NOTE_OPEN}{self.label(note)} {' '.join(self.note_parts(note))}{NOTE_CLOSE}"

    def note_parts(self, note: CanonicalElement) -> Iterator[str]:
        for part in _descendants(note):
            if part.hidden:
                continue
            if part.kind is Kind.FORMULA:
                if part.id not in self.placed_formulas and part.text:
                    yield _formula_text(part)
            elif part.kind in _CELL_TEXT_KINDS:
                shown = self.composed(part).strip()
                if shown:
                    yield shown
            elif part.text and part.text.strip():
                yield part.text.strip()

    def emit_note(self, note: CanonicalElement) -> None:
        """주인 문단 글에 넣지 못한 각주(주인이 제목이거나 글이 없을 때)는 따로 된 문단이다. 위치는 주인 문단 기록이다(d01 실측)."""
        first = next((child for child in note.children if child.kind is Kind.PARAGRAPH), note)
        owner = self.note_owner[note.id]
        element = Element(
            ElementKind.PARAGRAPH,
            0,
            text=self.note_line(note),
            page=first_page(first) or first_page(note),
            source_paragraph=self.source.paragraphs.get(owner) or self.source.paragraphs.get(first.id),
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
        if element.id in self.attached_captions:
            pass
        elif kind is Kind.HEADING or kind in _PARAGRAPH_KINDS:
            self.add_text_element(element)
        elif kind is Kind.FORMULA:
            if element.id not in self.placed_formulas:
                self.add_formula(element)
        elif kind is Kind.TABLE:
            self.add_table(element)
            return
        elif kind is Kind.PICTURE:
            self.add_picture(element, cell)
        for child in element.children:
            self.walk(child, cell)
        self.emit_notes_of([element.id])

    def heading_level(self, element: CanonicalElement) -> int | None:
        """OKF 제목 등급. 호환 계층 판정이 없는 문서는 정본 제목 등급이고, 있으면 판정이 문단을 제목으로, 제목을 문단으로 바꾼다."""
        if self.heading_levels is not None:
            return self.heading_levels.get(element.id)
        if element.kind is not Kind.HEADING:
            return None
        return element.heading.level if element.heading is not None else 1

    def add_text_element(self, element: CanonicalElement) -> None:
        """종류를 먼저 정해야 각주 자리가 맞는다. 제목이면 각주를 walk 끝의 emit_notes_of가 뒤 문단으로 내고, 문단이면 글 안에 넣는다."""
        level = self.heading_level(element)
        if level is not None:
            # 제목 글에는 참조 표지만 넣는다(d01 실측 「※ 연금 재정 전망1)」).
            text = self.composed(element)
            if text.strip():
                self.emit(element, ElementKind.HEADING, text=text, level=level)
            return
        text = self.with_notes(element)
        if not text.strip():
            return
        # 정본 제목이 호환 계층에서 문단이 되면 목록 표지를 붙이지 않는다(OKF 제목에는 표지가 없다).
        item = element.list_item if element.kind is not Kind.HEADING else None
        marker = item.marker if item is not None else None
        depth = item.depth + 1 if item is not None else None
        self.emit(element, ElementKind.PARAGRAPH, text=text, list_marker=marker, list_level=depth)

    def add_formula(self, formula: CanonicalElement) -> None:
        text = _formula_text(formula)
        if not text:
            return
        owner = self.by_source.get(_owner_of_control(formula.id))
        if owner is not None and owner.kind != ElementKind.TABLE:
            owner.text = f"{owner.text} {text}" if owner.text else text
            return
        self.emit(formula, ElementKind.PARAGRAPH, text=text)

    def cell_lines(self, element: CanonicalElement) -> Iterator[str]:
        """칸 문단마다 한 줄. 빈 문단과 공백뿐인 문단은 빈 줄로 남긴다(2차 대조: docparse는 빈 문단만 있는 칸을 「\\n」으로 남긴다)."""
        for part in element.children:
            if part.hidden or part.kind is Kind.TABLE or part.id in self.attached_captions:
                continue
            if part.kind is Kind.FORMULA:
                if part.id not in self.placed_formulas and part.text:
                    yield _formula_text(part)
            elif part.kind in _CELL_TEXT_KINDS:
                line = self.with_notes(part)
                yield line if line.strip() else ""
            yield from self.cell_lines(part)

    def add_table(self, table: CanonicalElement) -> None:
        """표 캡션은 표 caption 칸이 아니라 표 앞 문단이다(2차 대조: docparse는 캡션이 있는 표가 0개)."""
        for caption in self.captions.get(table.id, ()):
            text = self.with_notes(caption)
            if text.strip():
                self.emit(caption, ElementKind.PARAGRAPH, text=text)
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
                        "\n".join(self.cell_lines(cell)),
                        cell.cell.row,
                        cell.cell.col,
                        cell.cell.row_span,
                        cell.cell.col_span,
                    )
                    for cell in cells
                    if cell.cell is not None
                ],
            ),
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
        captions = [text for caption in self.captions.get(picture.id, ()) if (text := self.with_notes(caption)).strip()]
        self.emit(
            picture,
            ElementKind.IMAGE,
            caption="\n".join(captions) or None,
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
    source: HwpSource,
    pictures: Mapping[str, Path | None] | None = None,
) -> list[Element]:
    """pictures를 주면 그림 요소에 image_path나 image_error를 채운다."""
    return _Flattener(canonical, source, pictures).run(canonical.document.body)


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


def furniture_tables(canonical: Canonical, source: HwpSource) -> list[Element]:
    """머리말·꼬리말·각주 안의 표. read_table_grid가 파일 격자의 모든 표를 내도록 in_record_order로 본문 요소 사이에 넣는다."""
    flattener = _Flattener(canonical, source, None)
    for table in _top_tables((*canonical.document.furniture, *canonical.document.notes)):
        flattener.add_table(table)
    return [element for element in flattener.elements if element.kind == ElementKind.TABLE]


def _record_position(element: Element) -> tuple[int, int] | None:
    if element.source_paragraph is None:
        return None
    section, index = element.source_paragraph.split(":")[:2]
    return int(section), int(index)


def in_record_order(elements: list[Element], tables: list[Element]) -> list[Element]:
    """tables를 원본 기록 위치 차례로 elements 사이에 넣는다. 위치를 모르는 표는 끝에 둔다.

    근거: 2차 대조에서 docparse는 머리말 안의 표를 기록 위치대로 맨 앞에 두었다(d08, d09).
    """
    merged = list(elements)
    for table in tables:
        position = _record_position(table)
        later = (
            None
            if position is None
            else next(
                (i for i, e in enumerate(merged) if (at := _record_position(e)) is not None and at > position), None
            )
        )
        merged.insert(len(merged) if later is None else later, table)
    return merged


#: docparse가 번호를 채우는 자동 번호 종류(2차 대조: 「표 1 자료형」「그림 43 레코드 구조」). 각주·미주 번호는 표지로 따로 낸다.
_FILLED_NUMBER_KINDS = frozenset({3, 4, 5})


def _number_label(prefix: int, number: int, suffix: int) -> str:
    """번호 모양은 아라비아 숫자만 쓴다. 공개 말뭉치 416건의 각주·미주·표·그림 번호가 모두 그 모양(0)이었다."""
    return f"{chr(prefix) if prefix else ''}{number}{chr(suffix) if suffix else ''}"


def hwp_source(data: bytes) -> HwpSource:
    """docengine hwp 엔진의 요소 트리를 한 번 더 만들어 원본 위치 대응을 뒤집고, 문단 글 안의 컨트롤 자리를 센다.

    문단은 PARA_HEADER 기록(회사 d01 실측과 같음), 표는 캡션 기록 뒤의 TABLE 기록(d01 0:75 실측과 같음), 그 밖의 개체는
    컨트롤의 가장 앞 기록이다(추론). 컨트롤 자리는 엔진과 같은 규칙(rea-hwp 확장 컨트롤 문자와 CTRL_HEADER의 차례 짝)으로 센다.
    """
    from rea_hwp import HwpDocument, record_id, tags
    from rea_hwp.models.controls import AutoNumberCtrl, NoteCtrl

    from docengine.engines.hwp.document import TreeBuilder, _without_guide_text
    from docengine.engines.hwp.text import plain_paragraph_text

    document = HwpDocument.open(data)
    located = TreeBuilder(document).build().located
    first: dict[str, tuple[int, int]] = {}
    for record_key, located_id in located.items():
        section, index = (int(part) for part in record_key.split(":"))
        if located_id not in first or (section, index) < first[located_id]:
            first[located_id] = (section, index)
    source = HwpSource({element_id: f"{section}:{index}" for element_id, (section, index) in first.items()})
    for section in document.section_numbers:
        records = document.section_records(section)
        for index, record in enumerate(records):
            element_id = located.get(record_id(section, index))
            if element_id is None:
                continue
            if record.tag == tags.TABLE:
                source.paragraphs[element_id] = record_id(section, index)
            elif isinstance(note := record.model, NoteCtrl):
                source.note_labels[element_id] = _number_label(note.prefix_char, note.number, note.suffix_char)
            elif record.tag == tags.PARA_HEADER:
                paragraph = _without_guide_text(document.paragraph(section, index), records)
                pieces: list[str] = []
                inlines: list[Inline] = []
                position = 0
                controls = iter(paragraph.control_indices)
                for _, item in paragraph.items:
                    if isinstance(item, str):
                        pieces.append(plain_paragraph_text(item))
                        position += len(pieces[-1])
                    elif item.code == 9:
                        pieces.append("\t")
                        position += 1
                    elif item.is_extended and (control := next(controls, None)) is not None:
                        number = records[control].model
                        if isinstance(number, AutoNumberCtrl):
                            if int(number.kind) in _FILLED_NUMBER_KINDS:
                                label = _number_label(number.prefix_char, number.number, number.suffix_char)
                                inlines.append(Inline(position, None, label))
                        elif (control_id := located.get(record_id(section, control))) is not None:
                            inlines.append(Inline(position, control_id))
                source.inlines[element_id] = ("".join(pieces), tuple(inlines))
    return source
