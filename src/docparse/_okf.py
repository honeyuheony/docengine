"""docengine 정본 트리 → docparse OKF 요소 목록(heading·paragraph·table·image 네 종류의 평평한 목록).
규칙의 근거와 docparse와 다른 곳: docs/compat/mapping.md 「정본 → OKF 요소 변환」."""

import dataclasses
import mimetypes
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from docengine.model import Canonical, Document, FormatCode, HeadingSource, Kind, Method
from docengine.model import Element as CanonicalElement
from docengine.model.traverse import iter_draw_items
from docengine.model.types import NOTE_KINDS, Image
from docparse._headings import (
    ListLine,
    box_list_line,
    compat_heading_levels,
    leading_width,
    list_line,
    nest_list_levels,
    raise_engine_headings,
    raise_list_headings,
)
from docparse._unfold import RowBlock, is_text_box_table, normalize, row_blocks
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
#: 칸 줄에서 빈칸 하나로 접는 공백 글자(3차 대조 1.6: 빈칸·U+00A0·U+3000, 탭은 접지 않는다).
_CELL_SPACE_RUN = re.compile("[ \u00a0\u3000]+")
#: 낱자 하나씩을 두 칸 이상 띄운 말(「모  집  공  고」「건  명:」). 회사 양식 대조에서 docparse가 붙였다(측정함, 4건).
#: 단어 사이 두 칸과 한 칸씩 띄운 낱자 곁의 틈은 붙이지 않는다(추론: 양식 대조에 한글 단어끼리의 예가 없다).
_SPACED_SYLLABLES = re.compile("(?<!\\w)(?<!\\w )[가-힣](?:[ \u00a0\u3000]{2,}[가-힣])+(?!\\w)(?! \\w)")
#: 장식 줄로 보아 내지 않는 문단: 가로줄 글자만 세 개 이상 되풀이한 글. 「*」 102개는 측정함, 다른 글자와 길이 문턱은 추론(mapping.md).
_DECORATION_LINE = re.compile("[*\\-=_–—─━┄┅┈┉╌╍═]{3,}")
#: 글머리표로 쓴 라틴 소문자 「o」 뒤에 공백이 오는 문단 머리.
_LATIN_O_BULLET = re.compile("o\\s")
#: 개요 수준·스타일 이름이 아니라 글자 크기·굵기·번호 표지로 엔진이 고른 제목 출처.
_LOOK_SOURCES = frozenset({HeadingSource.FONT_EMPHASIS, HeadingSource.NUMBER_MARKER})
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

    #: 정본 요소 id → source_paragraph(binary record_id "구역:기록 순번").
    paragraphs: dict[str, str] = field(default_factory=dict)
    #: 문단 요소 id → (원본 기록에서 다시 이은 문단 글, 그 글 안의 컨트롤). 다시 이은 글이 정본 글과 같을 때만 자리를 쓴다.
    inlines: dict[str, tuple[str, tuple[Inline, ...]]] = field(default_factory=dict)
    #: 각주·미주 요소 id → 참조 표지(앞 장식 문자, 번호, 뒤 장식 문자. 예: 「4)」「문1）」).
    note_labels: dict[str, str] = field(default_factory=dict)
    #: 문단 요소 id → 문단 스타일 이름(hwp_layout DocStyles 스타일의 local_name). docparse 0.4.0은 이 이름으로 제목을 정한다.
    styles: dict[str, str] = field(default_factory=dict)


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


def _is_note_line(line: str) -> bool:
    return line.startswith(NOTE_OPEN) and line.endswith(NOTE_CLOSE)


def _descendants(element: CanonicalElement) -> Iterator[CanonicalElement]:
    for child in element.children:
        yield child
        yield from _descendants(child)


def _look_heading(element: CanonicalElement) -> bool:
    return element.heading is not None and element.heading.source in _LOOK_SOURCES


def _clean_cell_line(line: str) -> str:
    """docparse의 칸 줄 다듬기 규칙: 공백 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷는다. 모든 칸 줄에 쓰는 것은 추론이다(mapping.md)."""
    return _CELL_SPACE_RUN.sub(" ", line).strip(" ")


def _tidy_paragraph_piece(piece: str) -> str:
    """문단 정본 글 조각: 낱자를 띄운 말을 붙이고 공백 묶음을 빈칸 하나로 접는다(회사 양식 대조, mapping.md 「문단 글 다듬기」)."""
    joined = _SPACED_SYLLABLES.sub(lambda spaced: _CELL_SPACE_RUN.sub("", spaced.group()), piece)
    return _CELL_SPACE_RUN.sub(" ", joined)


def _keep_piece(piece: str) -> str:
    return piece


def _is_decoration(text: str) -> bool:
    return _DECORATION_LINE.fullmatch("".join(text.split())) is not None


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
    def __init__(
        self,
        canonical: Canonical,
        source: HwpSource,
        pictures: Mapping[str, Path | None] | None,
        visible_tables: bool = False,
        engine_headings: bool = False,
        drop_decoration_lines: bool = True,
        ocr_block_prefix: str | None = None,
        ocr_tables: bool = True,
        cell_ocr: bool = False,
    ) -> None:
        self.source = source
        #: 참이면 칸 안 1×1 상자 판정에서 그림 OCR 요소를 세지 않고 칸 안 그림 OCR 글을 칸 글 끝에 둔다(hwp_views만 켬).
        self.cell_ocr = cell_ocr
        #: 그림 하나의 OCR 글 가운데 처음 내는 글 앞에 붙이는 글(예 「[그림 속 글] 」). None이면 붙이지 않는다.
        self.ocr_block_prefix = ocr_block_prefix
        #: 거짓이면 그림 OCR 표(method=ocr)를 표 요소로 내지 않는다. 칸 글 끝에 붙는 OCR 표 줄은 그대로다.
        self.ocr_tables = ocr_tables
        #: 그림 OCR 요소 id → 그 OCR을 거느린 요소. 접두사를 그림마다 한 번만 붙이는 데 쓴다.
        self.ocr_owner = ocr_owners(canonical.document) if ocr_block_prefix else {}
        #: 접두사를 이미 붙인 OCR 주인 요소 id.
        self.prefixed_owners: set[str] = set()
        self.pictures = pictures
        #: 참이면 docparse 기본 출력처럼 칸 선으로 표를 나누고 선 없는 행을 푼다. 거짓이면 파일 격자 그대로다.
        self.visible_tables = visible_tables
        #: 참이면 docparse 규칙이 끝난 뒤 남은 문단 가운데 정본 제목이던 것을 엔진 단계의 제목으로 바꾼다(hwp5만 해당).
        self.engine_headings = engine_headings
        #: 문단 글 다듬기와 장식 줄 빼기는 근거인 회사 양식이 hwp5라서 hwp5에만 쓴다(hwpx는 회사 확인 목록, mapping.md).
        self.tidy_paragraphs = canonical.metadata.format is FormatCode.HWP5
        #: 거짓이면 다듬은 hwp5 장식 줄도 요소로 낸다. docparse read_table_grid는 표 앞뒤 문맥에 장식 줄을 남긴다(회사 표 포착 문맥, 측정함).
        self.drop_decoration_lines = drop_decoration_lines
        #: id(OKF 문단) → (그 문단, 엔진 제목 단계). 정리 단계 뒤에도 같은 객체로 남은 문단만 바꾼다.
        self.engine_heading_paragraphs: dict[int, tuple[Element, int]] = {}
        #: id(OKF 문단) → 원문 글이 개조식 표지로 시작하는 hwp5 문단의 표지 종류와 줄 앞 공백 폭. 정리 단계 뒤 list_level을 다시 센다.
        self.list_lines: dict[int, ListLine] = {}
        #: id(hwp5 1×1 표 요소) → (기준 문단 줄 앞 공백 폭, 칸 글 줄마다 그 줄을 낸 문단의 줄 앞 공백 폭). 표를 펼 때 나눌 조각을 정하는 데 쓴다.
        self.box_line_widths: dict[int, tuple[int, list[int]]] = {}
        #: id(1×1 표를 편 문단) → 개조식 표지 줄마다 나눌 (줄들, 표지와 개조식 줄). 제목 승격 뒤에 나눈다.
        self.box_pieces: dict[int, list[tuple[list[str], tuple[str, ListLine] | None]]] = {}
        #: id(상자를 나눈 문단) → 상자 번호. 상자 줄은 상자 뒤 본문 줄의 list_level을 바꾸지 않는다.
        self.box_of: dict[int, int] = {}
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
        self.heading_levels = compat_heading_levels(canonical, source.styles)
        #: 정본 문단 id → 원문 글(줄 앞 공백 포함). hwp5 1×1 표의 기준 문단 줄 앞 공백을 찾는다.
        self.paragraph_texts = (
            {element.id: element.text or "" for element in _all(document.body) if element.kind in _CELL_TEXT_KINDS}
            if self.tidy_paragraphs
            else {}
        )

    def run(self, body: Sequence[CanonicalElement], furniture: Sequence[CanonicalElement] = ()) -> list[Element]:
        """차례는 docparse 0.4.0과 같다(3차 대조 부록 A 1.5·2.12와 4절). 단계 순서를 바꾸면 칸 그림 자리와 제목이 달라진다."""
        # docparse.outline이 이 모듈을 import하므로 모듈 위에서 가져오면 순환 import가 된다.
        from docparse.outline import release_orphan_cell_pictures

        for element in body:
            self.walk(element, None)
        self.emit_notes_of(list(self.notes_of))
        if self.visible_tables:
            # 1) 요소 내기: 머리말·꼬리말 안 표도 머리말 제어 자리에서 본문 표 요소로 낸다(부록 A 1.5).
            self.elements = insert_blocks_in_record_order(self.elements, self.furniture_table_blocks(furniture))
            # 2) 공용 정리 단계: 1열 표·ruled=False 표 펴기. 3) 그 끝에서 표 뒤가 아닌 칸 그림의 칸 자리 비우기(부록 A 2.12).
            self.elements = release_orphan_cell_pictures(normalize(self.join_text_boxes(self.elements)))
            # 4) 빈 문단 빼기: 글이 빈 문단은 add_text_element와 normalize가 처음부터 내지 않아 따로 걸러 낼 것이 없다.
        if self.heading_levels is not None:
            # 5) 개조식 묶음 승격은 공용 층이라 풀린 문단과 펴진 문단도 대상이다(4절).
            self.elements = raise_list_headings(self.elements, _is_note_line)
        if self.engine_heading_paragraphs:
            # 묶음 승격 뒤라서 docparse 규칙이 정한 제목과 단계는 그대로 두고, 남은 문단만 바꾼다.
            self.elements = raise_engine_headings(self.elements, self.engine_levels(), _is_note_line)
        if self.box_pieces:
            # 6) 묶음 승격 규칙은 상자를 한 문단으로 보던 출력에 맞춘 추론이라(d10 제목 138), 승격을 마친 뒤에 나눈다.
            self.elements = self.split_text_boxes(self.elements)
        if self.list_lines:
            # 제목이 쌓인 줄을 닫으므로 모든 제목 승격 뒤에 센다.
            self.elements = nest_list_levels(self.elements, self.list_lines, self.box_of)
        # 7) 차례 번호와 절 경로는 요소가 모두 정해진 뒤에 센다.
        for order, (okf, path) in enumerate(zip(self.elements, element_section_paths(self.elements), strict=True), 1):
            okf.reading_order = order
            okf.section_path = path
        return self.elements

    def emit(self, source: CanonicalElement, kind: ElementKind, *, numbered: bool = True, **fields: object) -> Element:
        element = Element(
            kind,
            0,
            page=first_page(source),
            source_paragraph=self.source.paragraphs.get(source.id) if numbered else None,
            **fields,  # type: ignore[arg-type]
        )
        self.elements.append(element)
        self.by_source[source.id] = element
        return element

    def label(self, note: CanonicalElement) -> str:
        """원본 표지가 빈 글(아라비아 숫자가 아닌 번호 모양)이면 번호를 지어내지 않는다. 원본 기록이 없는 형식만 차례 번호다."""
        found = self.source.note_labels.get(note.id)
        return found if found is not None else f"{self.note_numbers[note.id]})"

    def composed(self, element: CanonicalElement, *, tidy: bool = False) -> str:
        """정본 글 제자리에 자동 번호·수식·각주 참조 표지를 넣는다. tidy면 넣은 것 밖의 정본 글만 다듬고 글 앞뒤 빈칸을 걷는다."""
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
        own = _tidy_paragraph_piece if tidy else _keep_piece
        parts: list[str] = []
        last = 0
        for offset, _, shown in sorted(pieces, key=lambda piece: piece[:2]):
            parts += [own(text[last:offset]), shown]
            last = offset
        parts.append(own(text[last:]))
        joined = " ".join(part for part in ("".join(parts), *trailing) if part) if trailing else "".join(parts)
        return joined.strip(" ") if tidy else joined

    def with_notes(self, element: CanonicalElement, *, in_cell: bool = False, tidy: bool = False) -> str:
        """각주는 주인 문단 글 뒤 줄에 둔다. 표 밖은 각주 줄 하나로 묶고, 칸 안은 각주 문단 글만 표지 없이 줄마다 둔다(3차 대조)."""
        notes = self.pending_notes(element.id)
        if in_cell:
            note_lines = [line for note in notes for line in self.cell_note_lines(note)]
        else:
            note_lines = [self.note_line(notes)] if notes else []
        return "\n".join([self.composed(element, tidy=tidy), *note_lines])

    def cell_note_lines(self, note: CanonicalElement) -> list[str]:
        self.emitted_notes.add(note.id)
        return list(self.note_parts(note))

    def pending_notes(self, owner_id: str) -> list[CanonicalElement]:
        return [note for note in self.notes_of.get(owner_id, ()) if note.id not in self.emitted_notes]

    def note_line(self, notes: Sequence[CanonicalElement]) -> str:
        """「(주: 1) 가; 2) 나)」. 표지가 빈 글인 각주는 글만 넣는다."""
        parts: list[str] = []
        for note in notes:
            self.emitted_notes.add(note.id)
            label = self.label(note)
            body = " ".join(self.note_parts(note))
            parts.append(f"{label} {body}" if label else body)
        return f"{NOTE_OPEN}{'; '.join(parts)}{NOTE_CLOSE}"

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

    def emit_note(self, owner: str, notes: Sequence[CanonicalElement]) -> None:
        """주인 문단 글에 넣지 못한 각주(주인이 제목이거나 글이 없을 때)는 주인마다 각주 줄 하나인 문단이다. 위치는 주인 문단 기록이다(d01 실측)."""
        first = next((child for child in notes[0].children if child.kind is Kind.PARAGRAPH), notes[0])
        element = Element(
            ElementKind.PARAGRAPH,
            0,
            text=self.note_line(notes),
            page=first_page(first) or first_page(notes[0]),
            source_paragraph=self.source.paragraphs.get(owner) or self.source.paragraphs.get(first.id),
        )
        self.elements.append(element)

    def emit_notes_of(self, element_ids: Sequence[str], *, in_cell: bool = False) -> None:
        for element_id in element_ids:
            if notes := self.pending_notes(element_id):
                if in_cell:
                    self.emit_cell_note(element_id, notes)
                else:
                    self.emit_note(element_id, notes)

    def emit_cell_note(self, owner: str, notes: Sequence[CanonicalElement]) -> None:
        """풀린 칸의 제목이 거느린 각주: 칸 글 규칙대로 표지 없는 각주 글 줄만 든 번호 없는 문단이다(추론)."""
        lines = [line for note in notes for line in self.cell_note_lines(note)]
        if lines:
            self.elements.append(Element(ElementKind.PARAGRAPH, 0, text="\n".join(lines), page=first_page(notes[0])))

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
            if self.emits_table(element):
                self.add_table(element)
            return
        elif kind is Kind.PICTURE:
            self.add_picture(element, cell)
        for child in element.children:
            self.walk(child, cell)
        self.emit_notes_of([element.id])

    def emits_table(self, table: CanonicalElement) -> bool:
        return self.ocr_tables or table.method is not Method.OCR

    def with_ocr_prefix(self, element: CanonicalElement, text: str) -> str:
        """그림 OCR 글이면 그 그림에서 처음 내는 글에만 접두사를 붙인다."""
        owner = self.ocr_owner.get(element.id)
        if owner is None or self.ocr_block_prefix is None or owner.id in self.prefixed_owners:
            return text
        self.prefixed_owners.add(owner.id)
        return self.ocr_block_prefix + text

    def engine_levels(self) -> dict[int, int]:
        """요소 차례 → 엔진 제목 단계. 묶음 승격이 제목으로 바꾼 문단은 새 객체라서 들지 않는다."""
        levels: dict[int, int] = {}
        for index, element in enumerate(self.elements):
            kept = self.engine_heading_paragraphs.get(id(element))
            if kept is not None and kept[0] is element:
                levels[index] = kept[1]
        return levels

    def heading_level(self, element: CanonicalElement) -> int | None:
        """OKF 제목 등급. 호환 계층 판정이 없는 문서는 정본 제목 등급이고, 있으면 판정이 문단을 제목으로, 제목을 문단으로 바꾼다."""
        if self.heading_levels is not None:
            return self.heading_levels.get(element.id)
        if element.kind is not Kind.HEADING:
            return None
        return element.heading.level if element.heading is not None else 1

    def is_dropped_decoration(self, text: str) -> bool:
        return self.drop_decoration_lines and _is_decoration(text)

    def add_text_element(self, element: CanonicalElement, *, numbered: bool = True, in_cell: bool = False) -> None:
        """종류를 먼저 정해야 각주 자리가 맞는다. 제목이면 각주를 walk 끝의 emit_notes_of가 뒤 문단으로 내고, 문단이면 글 안에 넣는다."""
        level = self.heading_level(element)
        # 칸 하나뿐인 선 없는 행에서 푼 문단은 칸 글 규칙을 따르고, 코드 블록은 줄 앞 들여쓰기가 내용이라 다듬지 않는다.
        tidy = self.tidy_paragraphs and not in_cell and element.kind is not Kind.CODE_BLOCK
        if level is not None:
            # 제목 글에는 참조 표지만 넣는다(d01 실측 「※ 연금 재정 전망1)」).
            text = self.composed(element, tidy=tidy)
            if text.strip() and not (tidy and self.is_dropped_decoration(text)):
                text = self.with_ocr_prefix(element, text)
                self.emit(element, ElementKind.HEADING, numbered=numbered, text=text, level=level)
            return
        text = self.with_notes(element, in_cell=in_cell, tidy=tidy)
        if not text.strip() or (tidy and self.is_dropped_decoration(text)):
            return
        # 개요·스타일로 정한 정본 제목이 호환 계층에서 문단이 되면 목록 표지를 붙이지 않는다.
        # 겉모양으로 고른 엔진 제목은 엔진 규칙이 바뀔 때마다 오가므로 끔 출력이 그 판정에 기대지 않게 표지를 남긴다.
        markable = element.kind is not Kind.HEADING or _look_heading(element)
        item = element.list_item if markable else None
        marker = item.marker if item is not None else None
        depth = item.depth + 1 if item is not None else None
        if markable and item is None and self.tidy_paragraphs and _LATIN_O_BULLET.match(text):
            # 엔진은 라틴 소문자 「o」를 글머리표로 보지 않지만 docparse는 hwp5 문단의 「o 」 머리를 1단계 표지로 낸다(회사 양식, 측정함).
            marker, depth = "o", 1
        paragraph = self.emit(
            element,
            ElementKind.PARAGRAPH,
            numbered=numbered,
            text=self.with_ocr_prefix(element, text),
            list_marker=marker,
            list_level=depth,
        )
        line = list_line(element.text or "", marker) if tidy else None
        if line is not None:
            self.list_lines[id(paragraph)] = line
        if self.engine_headings and self.heading_levels is not None and element.kind is Kind.HEADING:
            level = element.heading.level if element.heading is not None else 1
            self.engine_heading_paragraphs[id(paragraph)] = (paragraph, level)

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
        return (line for line, _ in self.indented_cell_lines(element))

    def indented_cell_lines(self, element: CanonicalElement) -> Iterator[tuple[str, int]]:
        """cell_lines의 줄마다 (줄, 그 줄을 낸 정본 문단 원문의 줄 앞 공백 폭). cell_ocr면 칸 안 그림·글상자의 OCR 글은 칸 글 끝에 둔다."""
        ocr_owners: dict[str, CanonicalElement] = {}
        yield from self.source_cell_lines(element, ocr_owners)
        for owner in ocr_owners.values():
            yield from ((line, 0) for line in self.ocr_cell_lines(owner))

    def source_cell_lines(
        self, element: CanonicalElement, ocr_owners: dict[str, CanonicalElement]
    ) -> Iterator[tuple[str, int]]:
        """cell_ocr면 그림 OCR 요소는 줄로 내지 않고, 그 OCR을 거느린 요소를 ocr_owners에 차례대로 모은다."""
        if (
            self.visible_tables
            and element.kind is Kind.TABLE_CELL
            and (box := _sole_text_box(element, skip_ocr=self.cell_ocr)) is not None
        ):
            # 1×1 상자만 담은 칸은 그 상자를 담은 빈 줄 자리를 상자 글로 바꾼다(docparse 0.4.0 규칙).
            if self.cell_ocr:
                ocr_owners.update((owner.id, owner) for owner in _ocr_owners_in(element))
            yield from self.text_box_lines(box, ocr_owners)
            return
        for part in element.children:
            # 그림 OCR 표의 칸은 OCR 요소라서 그 칸 문단은 칸 끝 규칙 없이 그대로 칸 글이다.
            if self.cell_ocr and part.method is Method.OCR and element.method is not Method.OCR:
                ocr_owners.setdefault(element.id, element)
                continue
            if part.hidden or part.id in self.attached_captions:
                continue
            if part.kind is Kind.TABLE:
                if self.visible_tables and is_text_box_table(part, skip_ocr=self.cell_ocr):
                    yield from self.text_box_lines(part, ocr_owners)
                continue
            if part.kind is Kind.FORMULA:
                if part.id not in self.placed_formulas and part.text:
                    yield _formula_text(part), 0
            elif part.kind in _CELL_TEXT_KINDS:
                # 공백뿐인 문단(탭만 있는 문단 포함)은 다듬기 전처럼 빈 줄이다. docparse가 탭을 남기는지는 확인하지 못했다.
                # hwp5 칸 문단도 정본 글 조각의 낱자 띄운 말을 붙인다(회사 양식 표 격자의 항목 이름 칸, 측정함).
                text = self.with_notes(
                    part, in_cell=True, tidy=self.tidy_paragraphs and part.kind is not Kind.CODE_BLOCK
                )
                shown = "\n".join(_clean_cell_line(line) for line in text.split("\n")) if text.strip() else ""
                yield shown, leading_width(part.text or "")
            yield from self.source_cell_lines(part, ocr_owners)

    def text_box_lines(
        self, box: CanonicalElement, ocr_owners: dict[str, CanonicalElement]
    ) -> Iterator[tuple[str, int]]:
        """칸 안 상자 같은 깊은 개체의 문단은 글이 있을 때만 줄이 된다(docparse 0.4.0 규칙)."""
        for cell in box.children:
            yield from ((line, width) for line, width in self.source_cell_lines(cell, ocr_owners) if line.strip())

    def ocr_cell_lines(self, owner: CanonicalElement) -> list[str]:
        """그림 하나의 OCR 글: 글 요소는 줄마다, OCR 표는 행마다 칸 글을 「 | 」로 이은 줄이다. 접두사는 첫 줄에만 붙인다."""
        lines: list[str] = []
        for child in owner.children:
            if child.method is not Method.OCR or child.hidden:
                continue
            if child.kind is Kind.TABLE:
                lines += self.ocr_table_rows(child)
            else:
                lines += self.ocr_text_lines(child)
        if lines and self.ocr_block_prefix:
            lines[0] = self.ocr_block_prefix + lines[0]
        return lines

    def ocr_text_lines(self, element: CanonicalElement) -> list[str]:
        """칸 문단 줄과 같이 다듬고, 빈 줄은 내지 않는다."""
        tidy = _tidy_paragraph_piece if self.tidy_paragraphs else _keep_piece
        texts = [element.text or "", *(part.text or "" for part in _descendants(element))]
        return [shown for text in texts for line in tidy(text).split("\n") if (shown := _clean_cell_line(line))]

    def ocr_table_rows(self, table: CanonicalElement) -> list[str]:
        """빈 칸도 자리를 지켜 열이 어긋나지 않게 하고, 칸이 모두 빈 행은 내지 않는다."""
        rows: dict[int, dict[int, str]] = {}
        for cell in table.children:
            if cell.kind is Kind.TABLE_CELL and cell.cell is not None:
                rows.setdefault(cell.cell.row, {})[cell.cell.col] = " ".join(self.ocr_text_lines(cell))
        lines = []
        for _, by_col in sorted(rows.items()):
            texts = [text for _, text in sorted(by_col.items())]
            if any(texts):
                lines.append(" | ".join(texts))
        return lines

    def add_table(self, table: CanonicalElement) -> None:
        """표 캡션은 표 caption 칸이 아니라 표 앞 문단이다(2차 대조: docparse는 캡션이 있는 표가 0개)."""
        for caption in self.captions.get(table.id, ()):
            text = self.with_notes(caption, tidy=self.tidy_paragraphs)
            if text.strip() and not (self.tidy_paragraphs and self.is_dropped_decoration(text)):
                self.emit(caption, ElementKind.PARAGRAPH, text=text)
        if self.visible_tables:
            self.add_visible_table(table)
            return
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
            for inner in _cell_objects(cell, skip_ocr=self.cell_ocr):
                if inner.kind is Kind.TABLE:
                    self.add_table(inner)
                else:
                    self.add_picture(inner, (cell.cell.row, cell.cell.col))
        self.emit_notes_of([table.id, *(inner.id for inner in _descendants(table))])

    def add_visible_table(self, table: CanonicalElement) -> None:
        """docparse 기본 출력: 이어진 표 행 묶음은 표 조각(번호에 「:첫 행」), 선 없는 행은 문단·배치용 틀로 원래 표 자리에 섞여 나온다."""
        info = table.table
        rows, cols = (info.rows, info.cols) if info else (0, 0)
        cells = [child for child in table.children if child.kind is Kind.TABLE_CELL and child.cell is not None]
        blocks = row_blocks([cell.cell for cell in cells if cell.cell is not None], rows, cols)
        number = self.source.paragraphs.get(table.id)
        if blocks is None or blocks == [RowBlock(0, rows, True)]:
            self.add_table_piece(table, cells, Table(rows, cols, ruled=None if blocks is None else True), 0, number)
        else:
            for block in blocks:
                in_block = [
                    cell for cell in cells if cell.cell is not None and block.start <= cell.cell.row < block.stop
                ]
                if block.ruled:
                    piece = Table(block.stop - block.start, cols, ruled=True)
                    self.add_table_piece(
                        table, in_block, piece, block.start, f"{number}:{block.start}" if number else None
                    )
                    continue
                for row in range(block.start, block.stop):
                    self.add_unruled_row(
                        table, [cell for cell in in_block if cell.cell is not None and cell.cell.row == row], cols
                    )
        self.emit_notes_of([table.id, *(inner.id for inner in _descendants(table))])

    def add_table_piece(
        self,
        table: CanonicalElement,
        cells: Sequence[CanonicalElement],
        piece: Table,
        first_row: int,
        number: str | None,
    ) -> None:
        """표나 표 조각 하나를 내고, 그 칸들의 그림을 모두 낸 뒤 겹 표를 낸다(docparse 0.4.0의 중첩 차례)."""
        # 칸 글은 각주를 낸 것으로 표시하므로 칸마다 한 번만 만든다.
        lines = {cell.id: list(self.indented_cell_lines(cell)) for cell in cells}
        piece.cells = [
            Cell(
                "\n".join(line for line, _ in lines[cell.id]),
                cell.cell.row - first_row,
                cell.cell.col,
                cell.cell.row_span,
                cell.cell.col_span,
            )
            for cell in cells
            if cell.cell is not None
        ]
        element = Element(
            ElementKind.TABLE, 0, page=_first_page_of(cells) or first_page(table), table=piece, source_paragraph=number
        )
        self.elements.append(element)
        self.by_source.setdefault(table.id, element)
        # 선 없는 행으로 쪼개진 여러 행 1열 표의 1×1 조각은 상자가 아니다. 나누기 관측은 원본 1×1 상자뿐이다.
        original = table.table
        if (
            self.tidy_paragraphs
            and len(cells) == 1
            and original is not None
            and (original.rows, original.cols) == (1, 1)
        ):
            anchor = self.paragraph_texts.get(_owner_of_control(table.id), "")
            widths = [width for line, width in lines[cells[0].id] for _ in line.split("\n")]
            self.box_line_widths[id(element)] = (leading_width(anchor), widths)
        self.add_cell_objects(cells, first_row)

    def join_text_boxes(self, elements: Sequence[Element]) -> list[Element]:
        """hwp5 1×1 표를 normalize처럼 한 문단으로 펴고, 개조식 표지로 시작하는 줄마다 나눌 조각을 적어 둔다(mapping.md 「본문 상자 펴기」)."""
        joined: list[Element] = []
        for element in elements:
            widths = self.box_line_widths.get(id(element))
            if widths is None or element.table is None or not element.table.cells:
                joined.append(element)
                continue
            pieces = _box_pieces(element.table.cells[0].text, *widths)
            if not pieces:
                continue
            paragraph = dataclasses.replace(
                element,
                kind=ElementKind.PARAGRAPH,
                text="\n".join(line for lines, _ in pieces for line in lines),
                table=None,
            )
            self.box_pieces[id(paragraph)] = pieces
            joined.append(paragraph)
        return joined

    def split_text_boxes(self, elements: Sequence[Element]) -> list[Element]:
        """펴 둔 상자 문단을 조각마다 문단으로 나눈다. 표지 없는 줄은 앞 조각에 잇는다. 제목이 된 상자 문단은 그대로 둔다."""
        split: list[Element] = []
        for element in elements:
            pieces = self.box_pieces.get(id(element))
            if pieces is None or element.kind != ElementKind.PARAGRAPH:
                split.append(element)
                continue
            for lines, item in pieces:
                paragraph = dataclasses.replace(
                    element,
                    text="\n".join(lines),
                    list_marker=item[0] if item else None,
                    list_level=1 if item else None,
                )
                if item is not None:
                    self.list_lines[id(paragraph)] = item[1]
                self.box_of[id(paragraph)] = id(element)
                split.append(paragraph)
        return split

    def add_unruled_row(self, table: CanonicalElement, cells: Sequence[CanonicalElement], cols: int) -> None:
        """칸이 하나면 칸 안 차례대로 풀고, 둘 이상이면 1행 배치용 틀(ruled=False)로 낸 뒤 칸의 그림과 겹 표를 낸다."""
        if len(cells) == 1:
            self.add_cell_flow(cells[0])
            return
        if not cells:
            return
        frame = Table(1, cols, ruled=False)
        frame.cells = [
            Cell("\n".join(self.cell_lines(cell)), 0, cell.cell.col, 1, cell.cell.col_span)
            for cell in cells
            if cell.cell is not None
        ]
        self.elements.append(
            Element(ElementKind.TABLE, 0, page=_first_page_of(cells) or first_page(table), table=frame)
        )
        self.add_cell_objects(cells, cells[0].cell.row if cells[0].cell is not None else 0)

    def add_cell_objects(self, cells: Sequence[CanonicalElement], first_row: int) -> None:
        """그림은 내는 표(조각·배치용 틀) 안 칸 자리를 지닌다. 틀이 문단으로 펴지면 release_orphan_cell_pictures가 비운다."""
        objects = [
            (cell, inner)
            for cell in cells
            for inner in _cell_objects(cell, skip_ocr=self.cell_ocr)
            if cell.cell is not None
        ]
        for cell, inner in objects:
            if inner.kind is Kind.PICTURE and cell.cell is not None:
                self.add_picture(inner, (cell.cell.row - first_row, cell.cell.col))
        for _, inner in objects:
            if inner.kind is Kind.TABLE and not is_text_box_table(inner, skip_ocr=self.cell_ocr):
                self.add_table(inner)

    def add_cell_flow(self, cell: CanonicalElement) -> None:
        """칸 하나뿐인 선 없는 행: 칸 안 문단·그림·겹 표를 칸 안 차례대로 내고, 문단에는 원본 번호를 붙이지 않는다.
        풀린 문단의 각주는 칸 글 규칙(표지 없는 각주 글 줄)이다. docparse d10의 「(주:」 210이 표 밖 문단 수와 같다(3차 대조 1.9)."""
        for part in cell.children:
            self.flow(part)

    def flow(self, element: CanonicalElement) -> None:
        if element.hidden or element.id in self.attached_captions:
            return
        kind = element.kind
        if kind is Kind.TABLE:
            if is_text_box_table(element, skip_ocr=self.cell_ocr):
                for box_cell in element.children:
                    self.add_cell_flow(box_cell)
            elif self.emits_table(element):
                self.add_table(element)
            return
        if kind is Kind.HEADING or kind in _PARAGRAPH_KINDS:
            self.add_text_element(element, numbered=False, in_cell=True)
        elif kind is Kind.FORMULA:
            if element.id not in self.placed_formulas:
                self.add_formula(element)
        elif kind is Kind.PICTURE:
            self.add_picture(element, None)
        for child in element.children:
            self.flow(child)
        self.emit_notes_of([element.id], in_cell=True)

    def furniture_table_blocks(self, furniture: Sequence[CanonicalElement]) -> list[tuple[str | None, list[Element]]]:
        """머리말·꼬리말 안 표마다 (표 기록 위치, 그 표가 낸 요소들). 각주 안 표는 넣지 않는다(31건에 없어 미확인)."""
        blocks: list[tuple[str | None, list[Element]]] = []
        margins = [part for part in furniture if part.kind in FURNITURE_KEYS and not part.hidden]
        for table in _top_tables(margins):
            if not self.emits_table(table):
                continue
            start = len(self.elements)
            self.add_table(table)
            blocks.append((self.source.paragraphs.get(table.id), self.elements[start:]))
            del self.elements[start:]
        return blocks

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


def _box_pieces(
    text: str, anchor_width: int, widths: Sequence[int]
) -> list[tuple[list[str], tuple[str, ListLine] | None]]:
    """상자 줄의 들여쓰기는 상자를 놓은 문단보다 얕지 않다(추론: 회사 8차 대조 입찰 공고 상자 셋의 docparse list_level)."""
    pieces: list[tuple[list[str], tuple[str, ListLine] | None]] = []
    for raw, width in zip(text.split("\n"), widths, strict=True):
        line = raw.strip()
        if not line:
            continue
        item = box_list_line(line, max(anchor_width, width))
        if item is not None or not pieces:
            pieces.append(([line], item))
        else:
            pieces[-1][0].append(line)
    return pieces


def _first_page_of(elements: Sequence[CanonicalElement]) -> int | None:
    return min((page for element in elements if (page := first_page(element)) is not None), default=None)


def _sole_text_box(cell: CanonicalElement, *, skip_ocr: bool = False) -> CanonicalElement | None:
    """칸에 1×1 상자 표 하나 말고는 글도 그림도 없으면 그 표. skip_ocr면 그림 OCR 요소를 세지 않는다."""
    parts = [part for part in (_source_descendants(cell) if skip_ocr else _descendants(cell)) if not part.hidden]
    tables = [part for part in parts if part.kind is Kind.TABLE]
    if len(tables) != 1 or not is_text_box_table(tables[0], skip_ocr=skip_ocr):
        return None
    inside = {part.id for part in _descendants(tables[0])} | {tables[0].id}
    outside = [part for part in parts if part.id not in inside]
    if any(part.kind is Kind.PICTURE or (part.text and part.text.strip()) for part in outside):
        return None
    return tables[0]


def _source_descendants(element: CanonicalElement) -> Iterator[CanonicalElement]:
    """그림 OCR 요소(method=ocr)는 그 아래까지 건너뛴다."""
    for child in element.children:
        if child.method is not Method.OCR:
            yield child
            yield from _source_descendants(child)


def _ocr_owners_in(element: CanonicalElement) -> Iterator[CanonicalElement]:
    """그림 OCR 자식을 거느린 요소를 문서 차례로. 숨긴 요소 아래는 보지 않는다."""
    if any(child.method is Method.OCR for child in element.children):
        yield element
    for child in element.children:
        if not child.hidden and child.method is not Method.OCR:
            yield from _ocr_owners_in(child)


def _cell_objects(cell: CanonicalElement, *, skip_ocr: bool = False) -> Iterator[CanonicalElement]:
    """칸 안의 그림과 중첩 표(중첩 표 안쪽은 그 표가 다시 낸다). 표는 바깥 표 뒤에 따로 낸다(차례는 추론). skip_ocr면 그림 OCR 표는 칸 글에 든다."""
    for child in cell.children:
        if child.hidden or (skip_ocr and child.method is Method.OCR):
            continue
        if child.kind in (Kind.TABLE, Kind.PICTURE):
            yield child
            if child.kind is Kind.TABLE:
                continue
        yield from _cell_objects(child, skip_ocr=skip_ocr)


def _outside_tables(element: CanonicalElement) -> Iterator[CanonicalElement]:
    for child in element.children:
        if child.kind is not Kind.TABLE:
            yield child
            yield from _outside_tables(child)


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
    *,
    visible_tables: bool = False,
    engine_headings: bool = False,
    drop_decoration_lines: bool = True,
    ocr_block_prefix: str | None = None,
    ocr_tables: bool = True,
    cell_ocr: bool = False,
) -> list[Element]:
    """pictures를 주면 그림 요소에 image_path나 image_error를 채운다. visible_tables는 docparse HwpExtractor의 같은 이름 필드다."""
    return _Flattener(
        canonical,
        source,
        pictures,
        visible_tables,
        engine_headings,
        drop_decoration_lines,
        ocr_block_prefix,
        ocr_tables,
        cell_ocr,
    ).run(canonical.document.body, canonical.document.furniture)


def furniture_metadata(canonical: Canonical, *, tables_in_body: bool = False) -> dict[str, str]:
    """tables_in_body면 머리말·꼬리말 안 표의 글은 넣지 않는다. 그 표는 본문 표 요소로 나온다(3차 대조 부록 A 1.5)."""
    texts: dict[str, list[str]] = {}
    for furniture in canonical.document.furniture:
        key = FURNITURE_KEYS.get(furniture.kind)
        if key is None or furniture.hidden:
            continue
        parts = _outside_tables(furniture) if tables_in_body else _descendants(furniture)
        text = "\n".join(part.text for part in parts if part.text and part.text.strip())
        if text and text not in texts.setdefault(key, []):
            texts[key].append(text)
    return {key: "\n".join(values) for key, values in texts.items() if values}


def furniture_tables(
    canonical: Canonical, source: HwpSource, *, ocr_tables: bool = True, cell_ocr: bool = False
) -> list[Element]:
    """머리말·꼬리말·각주 안의 표. read_table_grid가 파일 격자의 모든 표를 내도록 in_record_order로 본문 요소 사이에 넣는다."""
    flattener = _Flattener(canonical, source, None, ocr_tables=ocr_tables, cell_ocr=cell_ocr)
    for table in _top_tables((*canonical.document.furniture, *canonical.document.notes)):
        if flattener.emits_table(table):
            flattener.add_table(table)
    return [element for element in flattener.elements if element.kind == ElementKind.TABLE]


def ocr_owners(document: Document) -> dict[str, CanonicalElement]:
    """그림 OCR 요소(method=ocr)와 그 자손 id → 그 OCR을 자식으로 붙인 OCR 아닌 요소. 주인 없이 본문 끝에 놓인 OCR 요소는 없다."""
    owners: dict[str, CanonicalElement] = {}
    stack: list[tuple[CanonicalElement, CanonicalElement | None]] = [
        (element, None) for element in (*document.body, *document.furniture, *document.notes)
    ]
    while stack:
        element, owner = stack.pop()
        for child in element.children:
            if child.method is Method.OCR:
                child_owner = owner if element.method is Method.OCR else element
                if child_owner is not None:
                    owners[child.id] = child_owner
                stack.append((child, child_owner))
            else:
                stack.append((child, None))
    return owners


def _record_position(element: Element) -> tuple[int, int] | None:
    return _position_of(element.source_paragraph)


def _position_of(number: str | None) -> tuple[int, int] | None:
    if number is None:
        return None
    section, index = number.split(":")[:2]
    return int(section), int(index)


def in_record_order(elements: list[Element], tables: list[Element]) -> list[Element]:
    """tables를 원본 기록 위치 차례로 elements 사이에 넣는다. 위치를 모르는 표는 끝에 둔다.

    근거: 2차 대조에서 docparse는 머리말 안의 표를 기록 위치대로 맨 앞에 두었다(d08, d09).
    """
    return insert_blocks_in_record_order(elements, [(table.source_paragraph, [table]) for table in tables])


def insert_blocks_in_record_order(
    elements: list[Element], blocks: Sequence[tuple[str | None, list[Element]]]
) -> list[Element]:
    """(기록 위치, 요소들) 묶음을 그 위치보다 뒤 기록인 첫 요소 앞에 통째로 넣는다. 위치를 모르는 묶음은 끝에 둔다."""
    merged = list(elements)
    for number, block in blocks:
        position = _position_of(number)
        later = (
            None
            if position is None
            else next(
                (i for i, e in enumerate(merged) if (at := _record_position(e)) is not None and at > position), None
            )
        )
        at_index = len(merged) if later is None else later
        merged[at_index:at_index] = block
    return merged


#: docparse가 번호를 채우는 자동 번호 종류(2차 대조: 「표 1 자료형」「그림 43 레코드 구조」). 각주·미주 번호는 표지로 따로 낸다.
_FILLED_NUMBER_KINDS = frozenset({3, 4, 5})


#: hwp 번호 모양 코드 0(아라비아 숫자). docparse는 다른 모양의 번호를 지어내지 않고 빈 글로 둔다(3차 대조). 공개 말뭉치 416건은 모두 0이다.
_DIGIT_SHAPE = 0
#: 각주 컨트롤 번호 모양(u32)에서 모양 코드로 보는 아래 8비트. 말뭉치 각주 1,171개 가운데 27개는 위 비트가 차 있다(추론, 미확인).
_NOTE_SHAPE_BITS = 0xFF


def _number_label(prefix: int, number: int, suffix: int, shape: int) -> str:
    if shape != _DIGIT_SHAPE:
        return ""
    return f"{chr(prefix) if prefix else ''}{number}{chr(suffix) if suffix else ''}"


def hwp_source(data: bytes) -> HwpSource:
    """docengine hwp 엔진의 요소 트리를 한 번 더 만들어 원본 위치 대응을 뒤집고, 문단 글 안의 컨트롤 자리를 센다.

    문단은 PARA_HEADER 기록(회사 d01 실측과 같음), 표는 캡션 기록 뒤의 TABLE 기록(d01 0:75 실측과 같음), 그 밖의 개체는
    컨트롤의 가장 앞 기록이다(추론). 컨트롤 자리는 엔진과 같은 규칙(binary 확장 컨트롤 문자와 CTRL_HEADER의 차례 짝)으로 센다.
    """
    from docengine.engines.hwp.binary import HwpDocument, record_id, tags
    from docengine.engines.hwp.binary.models.controls import AutoNumberCtrl, NoteCtrl
    from docengine.engines.hwp.document import TreeBuilder, _without_guide_text
    from docengine.engines.hwp.text import plain_paragraph_text

    document = HwpDocument.open(data)
    tree = TreeBuilder(document).build()
    located = tree.located
    first: dict[str, tuple[int, int]] = {}
    for record_key, located_id in located.items():
        section, index = (int(part) for part in record_key.split(":"))
        if located_id not in first or (section, index) < first[located_id]:
            first[located_id] = (section, index)
    source = HwpSource({element_id: f"{section}:{index}" for element_id, (section, index) in first.items()})
    stack = list(tree.body)
    while stack:
        node = stack.pop()
        if node.style_name:
            source.styles[node.id] = node.style_name
        stack.extend(node.children)
    for section in document.section_numbers:
        records = document.section_records(section)
        for index, record in enumerate(records):
            element_id = located.get(record_id(section, index))
            if element_id is None:
                continue
            if record.tag == tags.TABLE:
                source.paragraphs[element_id] = record_id(section, index)
            elif isinstance(note := record.model, NoteCtrl):
                source.note_labels[element_id] = _number_label(
                    note.prefix_char, note.number, note.suffix_char, note.number_shape & _NOTE_SHAPE_BITS
                )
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
                                label = _number_label(
                                    number.prefix_char, number.number, number.suffix_char, number.number_shape
                                )
                                inlines.append(Inline(position, None, label))
                        elif (control_id := located.get(record_id(section, control))) is not None:
                            inlines.append(Inline(position, control_id))
                source.inlines[element_id] = ("".join(pieces), tuple(inlines))
    return source
