"""docengine 정본 표를 docparse.layout.TableLook으로 바꾼다. 정본에 없는 값(세로 정렬·자간·문단 모양)은 빈 값이나 계약 기본값이다.
칸마다의 근거와 회사 d01 값과의 차이: docs/compat/mapping.md"""

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence

from docengine.model import Border as CanonicalBorder
from docengine.model import Canonical, GlyphRun, Kind, Script, TextRun, iter_all_elements, iter_draw_items
from docengine.model import Element as CanonicalElement
from docparse.document import Element, ElementKind
from docparse.layout import Border, CellLook, Run, TableLook

_TEXT_KINDS = frozenset({Kind.PARAGRAPH, Kind.HEADING, Kind.LIST_ITEM, Kind.CAPTION, Kind.QUOTE, Kind.CODE_BLOCK})
#: docengine 선 종류 → HWPX 선 종류 이름. SOLID만 회사 d01 값으로 확인했고, 나머지는 HWPX 이름 규칙에서 추론했다.
_LINE_KINDS = {
    "double": "DOUBLE_SLIM",
    "thin_thick": "SLIM_THICK",
    "thick_thin": "THICK_SLIM",
    "thin_thick_thin": "SLIM_THICK_SLIM",
}
#: 정본에 없는 값. 세로 정렬은 칸에, 자간은 hwp 쪽 모델 글자 조각에 없다(letter_spacing이 늘 0.0).
_UNKNOWN_VERTICAL_ALIGN = ""
_UNKNOWN_SPACING = 0
#: 범위와 겹치는 글자 조각이 없는 run(그리지 않은 공백 등)의 장평. 계약에 기본값이 없어 int의 빈 값을 둔다.
_UNKNOWN_RATIO = 0


def table_looks(
    canonical: Canonical, source_paragraphs: Mapping[str, str], elements: Sequence[Element]
) -> dict[str, TableLook]:
    """elements의 표 가운데 source_paragraph가 있는 것만 열쇠로 삼는다. 칸 글은 표 요소의 Cell 글을 그대로 쓴다."""
    by_source = {
        source_paragraphs[table.id]: table
        for table in iter_all_elements(canonical.document)
        if table.kind is Kind.TABLE and table.id in source_paragraphs
    }
    glyph_runs = {
        item.id: item
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    }
    looks: dict[str, TableLook] = {}
    for element in elements:
        source = by_source.get(element.source_paragraph or "")
        if element.kind != ElementKind.TABLE or element.table is None or source is None:
            continue
        cells = {
            (child.cell.row, child.cell.col): child
            for child in source.children
            if child.kind is Kind.TABLE_CELL and child.cell is not None
        }
        looks[element.source_paragraph or ""] = TableLook(
            {
                (cell.start_row, cell.start_col): _cell_look(
                    cells[(cell.start_row, cell.start_col)], cell.text, glyph_runs
                )
                for cell in element.table.cells
                if (cell.start_row, cell.start_col) in cells
            }
        )
    return looks


def count_unknown_ratios(looks: Mapping[str, TableLook]) -> int:
    return sum(
        run.ratio == _UNKNOWN_RATIO for look in looks.values() for cell in look.cells.values() for run in cell.runs
    )


def _cell_look(cell: CanonicalElement, text: str, glyph_runs: Mapping[str, GlyphRun]) -> CellLook:
    assert cell.cell is not None
    borders = cell.cell.borders
    x0, y0, x1, y1 = cell.anchors[0].boxes[0] if cell.anchors and cell.anchors[0].boxes else (0.0, 0.0, 0.0, 0.0)
    return CellLook(
        text,
        _border(borders.left),
        _border(borders.right),
        _border(borders.top),
        _border(borders.bottom),
        cell.cell.background.upper() if cell.cell.background else None,
        round(x1 - x0, 2),
        # 그려진 칸 상자 높이다. docparse는 원본에 저장된 칸 높이를 쓰는 것으로 보인다(d01 「구분」 2.82 대 12.82).
        round(y1 - y0, 2),
        _UNKNOWN_VERTICAL_ALIGN,
        tuple(_runs(cell, glyph_runs)),
    )


def _border(border: CanonicalBorder) -> Border | None:
    if border.style == "none":
        return None
    return Border(_LINE_KINDS.get(border.style, border.style.upper()), border.width, border.color.upper())


def _cell_paragraphs(element: CanonicalElement) -> Iterator[CanonicalElement]:
    """중첩 표 안의 글은 그 표의 서식이라 넣지 않는다."""
    for child in element.children:
        if child.hidden or child.kind is Kind.TABLE:
            continue
        if child.kind in _TEXT_KINDS and child.text:
            yield child
        yield from _cell_paragraphs(child)


def _runs(cell: CanonicalElement, glyph_runs: Mapping[str, GlyphRun]) -> Iterator[Run]:
    for paragraph in _cell_paragraphs(cell):
        text = paragraph.text or ""
        for run in paragraph.runs:
            yield Run(
                text=text[run.start : run.end],
                font=run.font_name,
                size_pt=run.size,
                bold=run.bold,
                italic=run.italic,
                underline=run.underline,
                strike=run.strike,
                superscript=run.script is Script.SUPERSCRIPT,
                subscript=run.script is Script.SUBSCRIPT,
                color=run.color.upper(),
                spacing=_UNKNOWN_SPACING,
                ratio=_drawn_ratio(run, paragraph, glyph_runs),
            )


def _drawn_ratio(run: TextRun, paragraph: CanonicalElement, glyph_runs: Mapping[str, GlyphRun]) -> int:
    """run 범위와 겹치는 글자 조각 가운데 가장 많은 글자를 그린 장평이고, 글자 수가 같으면 앞 조각의 장평이다."""
    # 조판이 줄에 맞추려고 글자 폭을 줄여 한 run 안에서도 장평이 갈린다(추론: 같은 글꼴 한글이 줄마다 97·100).
    drawn_chars: Counter[int] = Counter()
    for entry in paragraph.glyph_map:
        glyph = glyph_runs.get(entry.run)
        if glyph is not None and entry.start < run.end and entry.end > run.start:
            drawn_chars[round(glyph.width_ratio)] += min(entry.end, run.end) - max(entry.start, run.start)
    return drawn_chars.most_common(1)[0][0] if drawn_chars else _UNKNOWN_RATIO
