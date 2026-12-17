"""PDFium 글자 층을 글줄로 묶어 GlyphRun과 문단 요소로 옮긴다. 차례와 문단은 structure가 정한다."""

from __future__ import annotations

import ctypes
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import pypdfium2.raw as pdfium  # type: ignore[import-untyped]

from docengine.engines.pdf.objects import fill_color, stroke_color
from docengine.engines.pdf.space import Matrix
from docengine.engines.pdf.structure import MIN_CAPITAL_LETTERS, LineLayout, group_paragraphs
from docengine.engines.pdf.tables import (
    Grid,
    GridCandidates,
    PlacedGlyph,
    RuleBand,
    TextLine,
    find_text_grids,
    glyphs_of_spanning_cells,
    grids_with_text,
    table_element,
    with_blank_columns_split,
    with_spanning_cells_split,
)
from docengine.model import (
    Anchor,
    Box,
    Element,
    FontClass,
    GlyphMapEntry,
    GlyphRun,
    Kind,
    Method,
    TextRun,
)
from docengine.model.address import page_block, page_cell, page_cell_paragraph

#: 글꼴 부분집합 접두어(ABCDEF+).
_SUBSET = re.compile(r"^[A-Z]{6}\+")
_FLAG_FIXED_PITCH = 1 << 0
_FLAG_SERIF = 1 << 1
_FLAG_ITALIC = 1 << 6
_FLAG_FORCE_BOLD = 1 << 18
_BOLD_WEIGHT = 700
_SERIF_NAMES = (
    "times",
    "serif",
    "georgia",
    "garamond",
    "minion",
    "palatino",
    "cambria",
    "batang",
    "myeongjo",
    "mincho",
    "song",
)
_MONO_NAMES = ("courier", "mono", "consolas", "menlo")
#: 글자 그리기 방식 3(안 그림)과 7(클립만). 쪽에 보이지 않는 글자다.
_INVISIBLE_MODES = frozenset({pdfium.FPDF_TEXTRENDERMODE_INVISIBLE, pdfium.FPDF_TEXTRENDERMODE_CLIP})
_STROKE_MODES = frozenset({pdfium.FPDF_TEXTRENDERMODE_STROKE, pdfium.FPDF_TEXTRENDERMODE_STROKE_CLIP})
#: 글줄 상자: 기준선 위 0.8em, 아래 0.2em(연결 조회 link.ASCENT·DESCENT와 같다).
ASCENT, DESCENT = 0.8, 0.2
#: 기준선이 글자 크기의 이 비율 넘게 벗어나면 다른 글줄이다. 검증 안 됨: 위·아래 첨자가 묶이는 값으로 정했다.
_SAME_LINE_RATIO = 0.2
#: 글줄 방향으로 글자 크기의 이 배수 넘게 떨어지거나 되돌아가면 다른 글줄이다(단 나눔·표 칸). 검증 안 됨: 임의로 정한 값.
_LINE_GAP_RATIO = 2.0
_LINE_BACK_RATIO = 1.0
#: 장·절 번호 뒤의 넓은 틈은 같은 줄로 본다. 측정함: ODL 제목 F1 0.604 → 0.622, 문서별 NID·TEDS 하락 0.
_SECTION_NUMBER = re.compile(r"[0-9IVXivx]{1,4}(?:\.[0-9]{1,3}){0,2}\.?")
_MAX_SECTION_NUMBER_GLYPHS = 6
_SECTION_NUMBER_GAP_RATIO = 4.0
#: 숫자와 수치 기호만 있거나 로마 숫자만 있는 줄(목차의 쪽 번호, 표의 수치).
_NUMBER_ONLY = re.compile(r"[-+–−(]?\d[\d.,:/%)]*|[ivxlcdm]{1,7}|[IVXLCDM]{1,7}")
#: 글자 원점을 같은 조각으로 볼 기준선 차이(pt).
_SAME_BASELINE_PT = 0.01
#: 장평이 100%에서 이만큼 안이면 100%로 둔다.
_RATIO_SNAP = 0.5
#: 쪽 안팎을 가를 글자 상자의 세로 범위: 원점 위 0.7em~0.05em(canonical_result.glyph_box와 같다).
_BOX_TOP, _BOX_BOTTOM = 0.7, 0.05
#: 문단 안 글줄 사이에 넣는 글자. 글자 조각에 없는 유일한 글자다.
_LINE_SEPARATOR = " "
#: 글자가 어느 칸에 드는지 볼 때 쓰는 글자 중심의 높이: 기준선 위 이 비율(em). 측정함.
_GLYPH_CENTER_UP = 0.3


@dataclass(frozen=True)
class _Style:
    font_name: str
    font_class: FontClass
    bold: bool
    italic: bool
    color: str
    size: float
    width_ratio: float
    rotation: float


@dataclass
class _Glyph:
    char: str
    x: float
    y: float
    advance: float
    style: _Style
    #: 글자를 담은 글자 객체. 합자를 효과 겹쳐 찍기와 가른다.
    source: int = 0


@dataclass
class _Line:
    glyphs: list[_Glyph] = field(default_factory=list)


@dataclass
class PageText:
    runs: list[GlyphRun] = field(default_factory=list)
    elements: list[Element] = field(default_factory=list)
    #: 쪽 상자 밖으로 완전히 나가 뺀 글자 수.
    outside: int = 0
    #: 안 보이는 글자라 뺀 수.
    invisible: int = 0


def _font_text(getter: Any, font: Any) -> str:
    size = getter(font, None, 0)
    if size <= 0:
        return ""
    buffer = ctypes.create_string_buffer(size)
    getter(font, buffer, size)
    return buffer.value.decode("utf-8", "replace")


def _class_of(name: str, flags: int) -> FontClass:
    lowered = name.lower()
    if flags & _FLAG_FIXED_PITCH or any(marker in lowered for marker in _MONO_NAMES):
        return FontClass.MONOSPACE
    if "sans" in lowered:
        return FontClass.SANS_SERIF
    if flags & _FLAG_SERIF or any(marker in lowered for marker in _SERIF_NAMES):
        return FontClass.SERIF
    return FontClass.SANS_SERIF


@dataclass(frozen=True)
class _ObjectStyle:
    font_name: str
    font_class: FontClass
    bold: bool
    italic: bool
    color: str
    font_size: float
    mode: int


def _object_style(obj: Any) -> _ObjectStyle:
    font = pdfium.FPDFTextObj_GetFont(obj)
    name, flags, weight, angle = "", 0, 0, 0
    if font:
        name = _SUBSET.sub("", _font_text(pdfium.FPDFFont_GetBaseFontName, font))
        flags = pdfium.FPDFFont_GetFlags(font)
        weight = pdfium.FPDFFont_GetWeight(font)
        raw_angle = ctypes.c_int()
        if pdfium.FPDFFont_GetItalicAngle(font, ctypes.byref(raw_angle)):
            angle = raw_angle.value
    size = ctypes.c_float()
    pdfium.FPDFTextObj_GetFontSize(obj, ctypes.byref(size))
    mode = pdfium.FPDFTextObj_GetTextRenderMode(obj)
    color = stroke_color(obj) if mode in _STROKE_MODES else fill_color(obj)
    lowered = name.lower()
    return _ObjectStyle(
        font_name=name,
        font_class=_class_of(name, flags),
        bold=weight >= _BOLD_WEIGHT or bool(flags & _FLAG_FORCE_BOLD) or "bold" in lowered or "black" in lowered,
        italic=angle != 0 or bool(flags & _FLAG_ITALIC) or "italic" in lowered or "oblique" in lowered,
        color=color or "#ffffff",
        font_size=abs(size.value),
        mode=mode,
    )


def _char_text(code: int, is_hyphen: bool) -> str:
    if is_hyphen:
        return "-"
    # 글자 코드에 유니코드 대응이 없거나 제어 문자면 글자가 보이는데 무엇인지 모르는 것이다.
    if code < 0x20 or code in (0xFFFE, 0xFFFF) or code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
        return "�"
    return chr(code)


def _rotation(matrix: Any, page_rotation: int) -> float:
    angle = math.degrees(math.atan2(matrix.b, matrix.a)) - page_rotation
    while angle <= -180.0:
        angle += 360.0
    while angle > 180.0:
        angle -= 360.0
    rounded = round(angle, 3)
    return 0.0 if abs(rounded) < 0.01 else rounded


def _advance(text_page: Any, index: int, matrix: Any) -> float:
    """FPDFText_GetLooseCharBox의 전진 방향 길이가 글꼴의 글자 폭이다. 글자 모양 상자인 GetCharBox와 다르다."""
    rect = pdfium.FS_RECTF()
    if not pdfium.FPDFText_GetLooseCharBox(text_page, index, ctypes.byref(rect)):
        return 0.0
    # 상자는 축과 나란하므로 글자가 PDF 좌표에서 세로로 더 많이 나아가면 높이가 전진폭에 가깝다.
    along = abs(rect.top - rect.bottom) if abs(matrix.b) > abs(matrix.a) else abs(rect.right - rect.left)
    return round(float(along), 3)


def _read_glyphs(text_page: Any, page: Matrix, page_rotation: int, result: PageText) -> list[_Glyph | None]:
    """글자마다 _Glyph, 글줄 끝(PDFium이 만든 줄바꿈)은 None. 만든 공백은 앞 글자 뒤에 붙인다."""
    glyphs: list[_Glyph | None] = []
    styles: dict[int, _ObjectStyle] = {}
    count = pdfium.FPDFText_CountChars(text_page)
    high_surrogate = 0
    x, y = ctypes.c_double(), ctypes.c_double()
    matrix = pdfium.FS_MATRIX()
    for index in range(count):
        code = pdfium.FPDFText_GetUnicode(text_page, index)
        if pdfium.FPDFText_IsGenerated(text_page, index):
            if code in (0x0D, 0x0A):
                glyphs.append(None)
            elif chr(code).isspace():
                previous = next((g for g in reversed(glyphs[-1:]) if g is not None), None)
                if previous is not None:
                    glyphs.append(_Glyph(" ", previous.x + previous.advance, previous.y, 0.0, previous.style))
            continue
        if 0xD800 <= code <= 0xDBFF:
            high_surrogate = code
            continue
        if 0xDC00 <= code <= 0xDFFF and high_surrogate:
            code = 0x10000 + ((high_surrogate - 0xD800) << 10) + (code - 0xDC00)
        high_surrogate = 0
        obj = pdfium.FPDFText_GetTextObject(text_page, index)
        if not obj:
            continue
        key = ctypes.cast(obj, ctypes.c_void_p).value or 0
        style = styles.get(key)
        if style is None:
            style = styles[key] = _object_style(obj)
        if style.mode in _INVISIBLE_MODES:
            result.invisible += 1
            continue
        if not pdfium.FPDFText_GetCharOrigin(text_page, index, ctypes.byref(x), ctypes.byref(y)):
            continue
        if not pdfium.FPDFText_GetMatrix(text_page, index, ctypes.byref(matrix)):
            continue
        # FPDFText_GetFontSize는 행렬에 크기를 넣은 PDF에서 1.0을 돌려주므로 글꼴 크기 × 행렬 세로 배율로 구한다.
        vertical = math.hypot(matrix.c, matrix.d) or 1.0
        horizontal = math.hypot(matrix.a, matrix.b)
        size = round((style.font_size * vertical) or 1.0, 3)
        ratio = horizontal / vertical * 100 if horizontal else 100.0
        run_style = _Style(
            style.font_name,
            style.font_class,
            style.bold,
            style.italic,
            style.color,
            size,
            100.0 if abs(ratio - 100.0) < _RATIO_SNAP else round(ratio, 3),
            _rotation(matrix, page_rotation),
        )
        px, py = page.apply(x.value, y.value)
        text = _char_text(code, bool(pdfium.FPDFText_IsHyphen(text_page, index)))
        glyphs.append(_Glyph(text, round(px, 3), round(py, 3), _advance(text_page, index, matrix), run_style, key))
    return _spread_ligatures(glyphs)


def _spread_ligatures(glyphs: list[_Glyph | None]) -> list[_Glyph | None]:
    """합자 글리프 하나를 PDFium은 같은 원점·같은 전진폭의 글자 여럿으로 낸다. 대체 글꼴로 글자마다 그리므로 폭을 고르게 나눈다."""
    spread: list[_Glyph | None] = []
    index = 0
    while index < len(glyphs):
        first = glyphs[index]
        end = index + 1
        while first is not None and end < len(glyphs):
            other = glyphs[end]
            if other is None or (other.source, other.x, other.y, other.advance) != (
                first.source, first.x, first.y, first.advance
            ):  # fmt: skip
                break
            end += 1
        if first is None or end - index == 1:
            spread.append(first)
            index += 1
            continue
        share = first.advance / (end - index)
        angle = math.radians(first.style.rotation)
        for order, glyph in enumerate(glyphs[index:end]):
            assert glyph is not None
            x = round(first.x + math.cos(angle) * share * order, 3)
            y = round(first.y - math.sin(angle) * share * order, 3)
            spread.append(_Glyph(glyph.char, x, y, round(share, 3), glyph.style, glyph.source))
        index = end
    return spread


def _inside_page(glyph: _Glyph, width: float, height: float) -> bool:
    """쪽 상자와 닿는 글자인가. 세로 범위는 채점의 글자 상자(canonical_result.glyph_box)와 같다."""
    size = glyph.style.size
    if glyph.style.rotation:
        reach = max(size, glyph.advance)
        return -reach < glyph.x < width + reach and -reach < glyph.y < height + reach
    advance = glyph.advance or size * 0.5
    return (
        glyph.x + advance > 0 and glyph.x < width
        and glyph.y - size * _BOX_BOTTOM > 0 and glyph.y - size * _BOX_TOP < height
    )  # fmt: skip


def _is_section_number(line: _Line) -> bool:
    if len(line.glyphs) > _MAX_SECTION_NUMBER_GLYPHS:
        return False
    return bool(_SECTION_NUMBER.fullmatch("".join(glyph.char for glyph in line.glyphs if not glyph.char.isspace())))


def _continues(line: _Line, glyph: _Glyph) -> bool:
    last = line.glyphs[-1]
    if last.style.rotation != glyph.style.rotation:
        return False
    angle = math.radians(glyph.style.rotation)
    along = (math.cos(angle), -math.sin(angle))
    dx, dy = glyph.x - (last.x + along[0] * last.advance), glyph.y - (last.y + along[1] * last.advance)
    forward = dx * along[0] + dy * along[1]
    sideways = abs(-dx * along[1] + dy * along[0])
    size = max(last.style.size, glyph.style.size)
    if sideways > size * _SAME_LINE_RATIO or forward < -size * _LINE_BACK_RATIO:
        return False
    return forward <= size * (_SECTION_NUMBER_GAP_RATIO if _is_section_number(line) else _LINE_GAP_RATIO)


def _lines(glyphs: list[_Glyph | None]) -> list[_Line]:
    lines: list[_Line] = []
    current: _Line | None = None
    for glyph in glyphs:
        if glyph is None:
            current = None
            continue
        if current is None or not _continues(current, glyph):
            current = _Line()
            lines.append(current)
        current.glyphs.append(glyph)
    return lines


def _line_box(glyphs: list[_Glyph]) -> Box:
    xs: list[float] = []
    ys: list[float] = []
    for glyph in glyphs:
        size = glyph.style.size
        angle = math.radians(glyph.style.rotation)
        ux, uy = math.cos(angle), -math.sin(angle)
        # 글자 위쪽 방향은 전진 방향을 반시계로 90도 돌린 쪽이다(쪽 좌표는 y가 아래로 커진다).
        nx, ny = uy, -ux
        for along, up in ((0.0, ASCENT), (0.0, -DESCENT), (glyph.advance, ASCENT), (glyph.advance, -DESCENT)):
            xs.append(glyph.x + ux * along + nx * up * size)
            ys.append(glyph.y + uy * along + ny * up * size)
    return (round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3))


def _runs_of(glyphs: list[_Glyph]) -> list[list[_Glyph]]:
    runs: list[list[_Glyph]] = []
    for glyph in glyphs:
        if runs and runs[-1][-1].style == glyph.style and abs(runs[-1][-1].y - glyph.y) <= _SAME_BASELINE_PT:
            runs[-1].append(glyph)
        else:
            runs.append([glyph])
    return runs


def _strip_spaces(glyphs: list[_Glyph]) -> list[_Glyph]:
    start, end = 0, len(glyphs)
    while start < end and glyphs[start].char.isspace():
        start += 1
    while end > start and glyphs[end - 1].char.isspace():
        end -= 1
    return glyphs[start:end]


def _dominant_size(glyphs: list[_Glyph]) -> float:
    sizes = Counter(glyph.style.size for glyph in glyphs)
    return min(sizes, key=lambda size: (-sizes[size], size))


def _glyph_run(run_id: str, element_id: str, pieces: list[_Glyph]) -> GlyphRun:
    style = pieces[0].style
    return GlyphRun(
        id=run_id,
        element=element_id,
        text="".join(piece.char for piece in pieces),
        x=tuple(piece.x for piece in pieces),
        baseline_y=pieces[0].y,
        font_name=style.font_name,
        font_class=style.font_class,
        size=style.size,
        bold=style.bold,
        italic=style.italic,
        color=style.color,
        width_ratio=style.width_ratio,
        letter_spacing=0.0,
        rotation=style.rotation,
        advances=tuple(piece.advance for piece in pieces),
    )


def _paragraph_element(
    element_id: str, page_number: int, boxes: tuple[Box, ...], line_runs: list[list[GlyphRun]]
) -> Element:
    pieces: list[str] = []
    text_runs: list[TextRun] = []
    glyph_map: list[GlyphMapEntry] = []
    cursor = 0
    for runs in line_runs:
        if pieces:
            pieces.append(_LINE_SEPARATOR)
            cursor += len(_LINE_SEPARATOR)
        for run in runs:
            end = cursor + len(run.text)
            glyph_map.append(GlyphMapEntry(cursor, end, run.id, 0))
            text_runs.append(
                TextRun(cursor, end, run.bold, run.italic, False, False, run.color, run.font_name, run.size)
            )
            pieces.append(run.text)
            cursor = end
    return Element(
        id=element_id,
        kind=Kind.PARAGRAPH,
        source_address=element_id,
        method=Method.RULE,
        anchors=(Anchor(page_number, boxes),),
        text="".join(pieces),
        runs=tuple(text_runs),
        glyph_map=tuple(glyph_map),
    )


def _glyph_center(glyph: _Glyph) -> tuple[float, float]:
    angle = math.radians(glyph.style.rotation)
    ux, uy = math.cos(angle), -math.sin(angle)
    up = glyph.style.size * _GLYPH_CENTER_UP
    return (glyph.x + ux * glyph.advance / 2 + uy * up, glyph.y + uy * glyph.advance / 2 - ux * up)


#: (grids_with_text가 받아들인 격자 번호, 칸 번호). None이면 표 밖이다.
_CellKey = tuple[int, int] | None


def _cell_of(glyph: _Glyph, grids: Sequence[Grid]) -> _CellKey:
    x, y = _glyph_center(glyph)
    for number, grid in enumerate(grids):
        index = grid.cell_index_at(x, y)
        if index is not None:
            return (number, index)
    return None


def _split_at_cells(lines: list[list[_Glyph]], grids: Sequence[Grid]) -> list[tuple[list[_Glyph], _CellKey]]:
    """글줄은 칸 경계와 무관하게 이어질 수 있으므로 칸이 바뀌는 곳에서 나눈다. 글자 차례는 그대로다."""
    if not grids:
        return [(line, None) for line in lines]
    pieces: list[tuple[list[_Glyph], _CellKey]] = []
    for line in lines:
        current: list[_Glyph] = []
        current_key: _CellKey = None
        for glyph in line:
            key = _cell_of(glyph, grids)
            if current and key != current_key:
                pieces.append((current, current_key))
                current = []
            current.append(glyph)
            current_key = key
        pieces.append((current, current_key))
    return [(kept, key) for piece, key in pieces if (kept := _strip_spaces(piece))]


def _cell_paragraphs(
    table_id: str,
    grid: Grid,
    lines_of_cell: dict[int, list[int]],
    layouts: list[LineLayout],
    element_of_line: dict[int, str],
) -> dict[int, list[tuple[str, list[int]]]]:
    """칸 번호 → (문단 id, 글줄 번호들)을 돌려주고 글줄마다 소유 문단을 element_of_line에 적는다."""
    paragraphs: dict[int, list[tuple[str, list[int]]]] = {}
    for cell_index, found in lines_of_cell.items():
        cell = grid.cells[cell_index]
        cell_id = page_cell(table_id, cell.row, cell.col)
        for order, members in enumerate(group_paragraphs([layouts[i] for i in found])):
            paragraph_id = page_cell_paragraph(cell_id, order)
            indexes = [found[member] for member in members]
            paragraphs.setdefault(cell_index, []).append((paragraph_id, indexes))
            element_of_line.update(dict.fromkeys(indexes, paragraph_id))
    return paragraphs


def _text_line(line: list[_Glyph]) -> TextLine:
    glyphs = [glyph for glyph in line if not glyph.char.isspace()]
    return TextLine(
        line[0].y,
        _dominant_size(line),
        all(glyph.style.bold for glyph in glyphs),
        tuple((glyph.x, glyph.x + glyph.advance) for glyph in glyphs),
        "".join(glyph.char for glyph in glyphs),
    )


def _placed_glyphs(lines: list[list[_Glyph]]) -> list[PlacedGlyph]:
    placed = []
    for number, line in enumerate(lines):
        for glyph in line:
            if not glyph.char.isspace() and not glyph.style.rotation:
                x, y = _glyph_center(glyph)
                placed.append(PlacedGlyph(glyph.x, glyph.x + glyph.advance, x, y, glyph.style.size, glyph.char, number))
    return placed


def _with_text_grids(tables: Sequence[Grid], lines: list[list[_Glyph]], vertical_rules: Sequence[Box]) -> list[Grid]:
    """선으로 찾은 표 밖의 가로 글줄에서 선 없는 표를 더 찾는다."""
    outside = [
        _text_line(line)
        for line in lines
        if not any(glyph.style.rotation for glyph in line) and all(_cell_of(glyph, tables) is None for glyph in line)
    ]
    found = find_text_grids(outside, tables, vertical_rules)
    return sorted([*tables, *found], key=lambda grid: (grid.ys[0], grid.xs[0]))


def _line_layout(line: list[_Glyph]) -> LineLayout:
    letters = [g.char for g in line if g.char.isalpha()]
    colors = {g.style.color for g in line if not g.char.isspace()}
    return LineLayout(
        _line_box(line),
        _dominant_size(line),
        any(g.style.rotation for g in line),
        bold=all(g.style.bold for g in line if not g.char.isspace()),
        starts_bold=line[0].style.bold,
        first_char=line[0].char,
        last_char=line[-1].char,
        color=next(iter(colors)) if len(colors) == 1 else "",
        first_color=line[0].style.color,
        capitals=len(letters) >= MIN_CAPITAL_LETTERS and "".join(letters).isupper(),
        number=bool(_NUMBER_ONLY.fullmatch("".join(g.char for g in line if not g.char.isspace()))),
    )


def page_text(
    text_page: Any,
    page: Matrix,
    page_number: int,
    rotation: int,
    width: float,
    height: float,
    grids: Sequence[Grid],
    rule_bands: Sequence[RuleBand] = (),
) -> PageText:
    result = PageText()
    glyphs: list[_Glyph | None] = []
    for glyph in _read_glyphs(text_page, page, rotation, result):
        if glyph is not None and not _inside_page(glyph, width, height):
            result.outside += 1
            continue
        glyphs.append(glyph)
    stripped = [kept for line in _lines(glyphs) if (kept := _strip_spaces(line.glyphs))]
    placed = _placed_glyphs(stripped)
    tables = grids_with_text(
        grids,
        [_glyph_center(g) for line in stripped for g in line if not g.char.isspace()],
        rule_bands,
        on_drawn_page=True,
        glyphs=placed,
    )
    vertical_rules = grids.vertical_rules if isinstance(grids, GridCandidates) else ()
    # 걸친 칸의 글은 칸을 나누기 전 격자로 고른다. 나눈 뒤에도 열 나누기는 그 글을 한 열의 값으로 세지 않는다.
    tables = [
        with_blank_columns_split(
            with_spanning_cells_split(grid, placed), placed, glyphs_of_spanning_cells(grid, placed)
        )
        for grid in tables
    ]
    tables = _with_text_grids(tables, stripped, vertical_rules)
    pieces = _split_at_cells(stripped, tables)
    lines = [line for line, _ in pieces]
    layouts = [_line_layout(line) for line in lines]

    outside_lines: list[int] = []
    # 겹친 격자에서는 글이 앞 격자로만 가므로 글을 하나도 받지 못한 격자는 여기 들어오지 않아 표가 되지 않는다.
    lines_of_table: dict[int, dict[int, list[int]]] = {}
    for index, (_, key) in enumerate(pieces):
        if key is None:
            outside_lines.append(index)
        else:
            lines_of_table.setdefault(key[0], {}).setdefault(key[1], []).append(index)
    table_numbers = list(lines_of_table)
    table_layouts = [
        LineLayout(
            tables[number].box,
            _dominant_size([g for found in lines_of_table[number].values() for i in found for g in lines[i]]),
            False,
            standalone=True,
        )
        for number in table_numbers
    ]
    blocks = group_paragraphs([*(layouts[i] for i in outside_lines), *table_layouts])

    element_of_line: dict[int, str] = {}
    paragraphs_of_table: dict[int, dict[int, list[tuple[str, list[int]]]]] = {}
    for block, members in enumerate(blocks):
        element_id = page_block(page_number, block)
        if members[0] < len(outside_lines):
            element_of_line.update(dict.fromkeys((outside_lines[member] for member in members), element_id))
        else:
            number = table_numbers[members[0] - len(outside_lines)]
            paragraphs_of_table[block] = _cell_paragraphs(
                element_id, tables[number], lines_of_table[number], layouts, element_of_line
            )

    # 글자 조각은 PDFium 차례 그대로 쌓는다. 겹쳐 찍은 글자의 그리는 순서가 바뀌면 쪽 모양이 달라진다.
    line_runs: list[list[GlyphRun]] = []
    for index, line in enumerate(lines):
        runs = []
        for run_glyphs in _runs_of(line):
            run = _glyph_run(f"pg{page_number}.d{len(result.runs)}", element_of_line[index], run_glyphs)
            result.runs.append(run)
            runs.append(run)
        line_runs.append(runs)

    def paragraph_of(element_id: str, indexes: list[int]) -> Element:
        boxes = tuple(layouts[index].box for index in indexes)
        return _paragraph_element(element_id, page_number, boxes, [line_runs[index] for index in indexes])

    for block, members in enumerate(blocks):
        element_id = page_block(page_number, block)
        if block not in paragraphs_of_table:
            result.elements.append(paragraph_of(element_id, [outside_lines[member] for member in members]))
            continue
        grid = tables[table_numbers[members[0] - len(outside_lines)]]
        children: dict[int, list[Element]] = {}
        for cell_index, cell_paragraphs in paragraphs_of_table[block].items():
            cell = grid.cells[cell_index]
            cell_id = page_cell(element_id, cell.row, cell.col)
            children[cell_index] = [
                replace(paragraph_of(paragraph_id, indexes), parent_cell=cell_id)
                for paragraph_id, indexes in cell_paragraphs
            ]
        result.elements.append(table_element(element_id, page_number, grid, children))
    return result
