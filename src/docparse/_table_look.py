"""docengine 정본 표를 docparse.layout.TableLook으로 바꾼다. 칸 폭·높이·세로 정렬·테두리와 run의 장평·자간·밑줄은 원본 hwp 기록
값이고(3차 회사 대조의 docparse 규칙), 칸 글·채움·나머지 run 서식은 정본 값이다. 칸마다의 근거: docs/compat/mapping.md"""

from collections.abc import Iterator, Mapping, Sequence

from docengine.engines.hwp.binary import HwpDocument, record_id, tags
from docengine.engines.hwp.binary.models.controls import CellListHeader
from docengine.engines.hwp.binary.models.docinfo import BorderLine, CharShape
from docengine.engines.hwp.binary.structure import Paragraph, RecordView
from docengine.engines.hwp.document import _without_guide_text
from docengine.engines.hwp.text import plain_paragraph_text
from docengine.engines.hwp_layout.borders import WIDTH_MM
from docengine.engines.hwp_layout.styles import colorref
from docengine.model import Canonical, Kind, Script, iter_all_elements
from docengine.model import Element as CanonicalElement
from docparse._gap import GAP_LOGGER
from docparse.document import Element, ElementKind
from docparse.layout import Border, CellLook, Run, TableLook

_TEXT_KINDS = frozenset({Kind.PARAGRAPH, Kind.HEADING, Kind.LIST_ITEM, Kind.CAPTION, Kind.QUOTE, Kind.CODE_BLOCK})
#: hwp 선 종류 코드 0~17의 HWPX 이름(3차 회사 대조의 docparse 표). 코드 0인 변은 Border 없이 None, 18 이상은 SOLID로 낸다.
_LINE_KINDS = (
    "NONE", "SOLID", "DOT", "DASH", "DASH_DOT", "DASH_DOT_DOT", "LONG_DASH", "CIRCLE", "DOUBLE_SLIM", "SLIM_THICK",
    "THICK_SLIM", "SLIM_THICK_SLIM", "WAVE", "DOUBLE_WAVE", "THICK_3D", "THICK_3D_LIFTED", "3D", "3D_LIFTED",
)  # fmt: skip
_OUT_OF_TABLE_LINE_KIND = "SOLID"
#: 칸 기록 속성 5~6번 비트 값 0~2의 이름. 3은 명세에 없어 빈 글로 둔다.
_VERTICAL_ALIGNS = ("TOP", "CENTER", "BOTTOM")
_PT_PER_MM = 72 / 25.4
#: 한글 글자 모양 배열의 언어 차례 0이 한글이다.
_HANGUL = 0
#: 글자 모양 밑줄 종류 1(글자 아래). 0 없음·3 글자 위·2(명세에 없음)는 밑줄이 아니라고 본다(추론, docs/compat/mapping.md).
_UNDERLINE_BELOW = 1
#: 칸 기록을 찾지 못한 칸·run에 넣는 값. 그런 칸이 있으면 수를 로거에 남긴다.
_MISSING_SIZE = 0.0
_MISSING_SHAPE = 0


class HwpRecords:
    """한 문서의 원본 기록. read_table_grid 한 번에 한 번 연다."""

    def __init__(self, data: bytes) -> None:
        self.document = HwpDocument.open(data)
        self.styles = self.document.styles
        #: 표 source_paragraph(TABLE 기록 위치) → (행, 열) → 칸 기록.
        self.cells: dict[str, dict[tuple[int, int], CellListHeader]] = {}
        for section in self.document.section_numbers:
            records = self.document.section_records(section)
            for index, record in enumerate(records):
                if record.tag == tags.TABLE:
                    self.cells[record_id(section, index)] = _table_cells(records, index)
        self.missing = 0

    def paragraph(self, located: str) -> Paragraph | None:
        """정본 문단의 원본 PARA_HEADER 위치("구역:순번")에서 엔진과 같은 문단(안내 글을 뺀 것)을 다시 읽는다."""
        section, index = (int(part) for part in located.split(":")[:2])
        records = self.document.section_records(section)
        if records[index].tag != tags.PARA_HEADER:
            return None
        return _without_guide_text(self.document.paragraph(section, index), records)

    def char_shape(self, paragraph: Paragraph, offset: int) -> CharShape | None:
        """문단 글 offset 글자의 글자 모양. 글자 폭 규칙은 엔진 run과 같다(글자는 바뀐 글 길이, 탭은 1, 컨트롤은 0)."""
        position = 0
        for wchar, item in paragraph.items:
            width = len(plain_paragraph_text(item)) if isinstance(item, str) else int(item.code == 9)
            if width and offset < position + width:
                shape_id = paragraph.char_shape_at(wchar)
                shapes = self.styles.char_shapes
                return shapes[shape_id] if 0 <= shape_id < len(shapes) else None
            position += width
        return None


def _table_cells(records: list[RecordView], table_index: int) -> dict[tuple[int, int], CellListHeader]:
    """TABLE 기록 뒤 같은 수준의 칸 기록. 중첩 표의 칸은 더 깊은 수준이라 넣지 않는다."""
    level = records[table_index].level
    cells: dict[tuple[int, int], CellListHeader] = {}
    for record in records[table_index + 1 :]:
        if record.level < level:
            break
        if record.level == level and isinstance(header := record.model, CellListHeader):
            cells[(header.row, header.col)] = header
    return cells


def table_looks(
    canonical: Canonical, source_paragraphs: Mapping[str, str], elements: Sequence[Element], data: bytes
) -> dict[str, TableLook]:
    """elements의 표 가운데 source_paragraph가 있는 것만 열쇠로 삼는다. 칸 글은 표 요소의 Cell 글을 그대로 쓴다."""
    by_source = {
        source_paragraphs[table.id]: table
        for table in iter_all_elements(canonical.document)
        if table.kind is Kind.TABLE and table.id in source_paragraphs
    }
    tables = [
        element
        for element in elements
        if element.kind == ElementKind.TABLE and element.table is not None and element.source_paragraph in by_source
    ]
    if not tables:
        return {}
    records = HwpRecords(data)
    looks: dict[str, TableLook] = {}
    for element in tables:
        assert element.table is not None and element.source_paragraph is not None
        source = by_source[element.source_paragraph]
        cells = {
            (child.cell.row, child.cell.col): child
            for child in source.children
            if child.kind is Kind.TABLE_CELL and child.cell is not None
        }
        headers = records.cells.get(element.source_paragraph, {})
        looks[element.source_paragraph] = TableLook(
            {
                (cell.start_row, cell.start_col): _cell_look(
                    cells[(cell.start_row, cell.start_col)],
                    cell.text,
                    headers.get((cell.start_row, cell.start_col)),
                    source_paragraphs,
                    records,
                )
                for cell in element.table.cells
                if (cell.start_row, cell.start_col) in cells
            }
        )
    if records.missing:
        GAP_LOGGER.warning(
            "docparse 호환 계층의 빈 값 칸: docparse.read_table_grid(원본 칸·글자 모양 기록을 찾지 못한 칸·run %d개의 "
            "폭·높이·세로 정렬·테두리·장평·자간·밑줄)",
            records.missing,
        )
    return looks


def _cell_look(
    cell: CanonicalElement,
    text: str,
    header: CellListHeader | None,
    source_paragraphs: Mapping[str, str],
    records: HwpRecords,
) -> CellLook:
    assert cell.cell is not None
    fill = records.styles.border_fill(header.border_fill_id) if header is not None else None
    if header is None:
        records.missing += 1
        width = height = _MISSING_SIZE
        vertical_align = ""
    else:
        width, height = header.width / 100, header.height / 100
        vertical_align = _VERTICAL_ALIGNS[header.vert_align] if header.vert_align < len(_VERTICAL_ALIGNS) else ""
    return CellLook(
        text,
        _border(fill.left if fill is not None else None),
        _border(fill.right if fill is not None else None),
        _border(fill.top if fill is not None else None),
        _border(fill.bottom if fill is not None else None),
        cell.cell.background.upper() if cell.cell.background else None,
        width,
        height,
        vertical_align,
        tuple(_runs(cell, source_paragraphs, records)),
    )


def _border(line: BorderLine | None) -> Border | None:
    if line is None or line.line_type == 0:
        return None
    kind = _LINE_KINDS[line.line_type] if line.line_type < len(_LINE_KINDS) else _OUT_OF_TABLE_LINE_KIND
    # 검증 안 됨: 표 밖 굵기 번호는 docengine hwp 엔진과 같이 0.1mm로 둔다(3차 대조에 규칙이 없고 말뭉치에서 보지 못함).
    width_mm = WIDTH_MM[line.width] if 0 <= line.width < len(WIDTH_MM) else WIDTH_MM[0]
    return Border(kind, width_mm * _PT_PER_MM, (colorref(line.color) or "#000000").upper())


def _cell_paragraphs(element: CanonicalElement) -> Iterator[CanonicalElement]:
    """중첩 표 안의 글은 그 표의 서식이라 넣지 않는다."""
    for child in element.children:
        if child.hidden or child.kind is Kind.TABLE:
            continue
        if child.kind in _TEXT_KINDS and child.text:
            yield child
        yield from _cell_paragraphs(child)


def _runs(cell: CanonicalElement, source_paragraphs: Mapping[str, str], records: HwpRecords) -> Iterator[Run]:
    """run 경계와 글꼴·크기·굵게 등은 정본 run이고, 장평·자간·밑줄은 run 첫 글자의 원본 글자 모양이다."""
    for paragraph in _cell_paragraphs(cell):
        text = paragraph.text or ""
        located = source_paragraphs.get(paragraph.id)
        original = records.paragraph(located) if located is not None else None
        for run in paragraph.runs:
            shape = records.char_shape(original, run.start) if original is not None else None
            if shape is None:
                records.missing += 1
            yield Run(
                text=text[run.start : run.end],
                font=run.font_name,
                size_pt=run.size,
                bold=run.bold,
                italic=run.italic,
                underline=shape is not None and shape.underline_type == _UNDERLINE_BELOW,
                strike=run.strike,
                superscript=run.script is Script.SUPERSCRIPT,
                subscript=run.script is Script.SUBSCRIPT,
                color=run.color.upper(),
                spacing=shape.spacings[_HANGUL] if shape is not None else _MISSING_SHAPE,
                ratio=shape.ratios[_HANGUL] if shape is not None else _MISSING_SHAPE,
            )
