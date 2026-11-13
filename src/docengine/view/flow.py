"""쪽 모델이 없는 형식의 보기(REQ-VIEW-005·006). 정본에서 다시 만들므로 원문의 스크립트·이벤트·외부 자원이 들어갈 자리가 없다.

글에는 data-eid·data-off를 달아 쪽 글 층과 같은 방법으로 viewer-js가 강조한다. 링크는 글로만 두고 그림은 대체 글만 보인다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from itertools import accumulate
from xml.sax.saxutils import escape, quoteattr

from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    Canonical,
    Element,
    FormatCode,
    GridCell,
    Kind,
    Sheet,
    TextRun,
    address,
    iter_all_elements,
)
from docengine.model.grid import GridBudget, grid_slots

_STYLE = (
    "body{margin:16px;font:14px/1.6 sans-serif;color:#000;background:#fff}"
    "pre{font-family:monospace;white-space:pre-wrap;margin:0}"
    "table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:2px 6px;vertical-align:top}"
    "blockquote{margin:0 0 0 16px;padding-left:8px;border-left:3px solid #bbb}"
    "th.frozen,td.frozen{position:sticky;background:#fff;z-index:1}"
)
_MAX_HTML_HEADING = 6
#: grid_model이 받는 병합 범위처럼 $ 붙은 절대 주소와 소문자 열 글자도 읽는다.
_REF = re.compile(r"\$?([A-Za-z]+)\$?(\d+)")
_LINE_RANGE = re.compile(r"L(\d+)-L(\d+)")
#: 높이를 저장하지 않은 행의 고정 위치 계산값(pt). 검증 안 됨: 스프레드시트 기본 행 높이 어림값이다.
_DEFAULT_ROW_POINTS = 15.0
#: 너비를 저장하지 않은 열의 고정 위치 계산값(글자 폭). 검증 안 됨: 스프레드시트 기본 열 너비 어림값이다.
_DEFAULT_COLUMN_CHARS = 8.43


def _document(body: str) -> str:
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{_STYLE}</style></head><body>{body}</body></html>'


def _styled(text: str, run: TextRun | None) -> str:
    html = escape(text)
    if run is None:
        return html
    for on, tag in ((run.bold, "strong"), (run.italic, "em"), (run.underline, "u"), (run.strike, "s")):
        if on:
            html = f"<{tag}>{html}</{tag}>"
    return html


def _pieces(text: str, runs: Iterable[TextRun]) -> Iterator[tuple[int, int, TextRun | None]]:
    position = 0
    for run in sorted(runs, key=lambda r: r.start):
        if run.start > position:
            yield position, run.start, None
        yield run.start, run.end, run
        position = run.end
    if position < len(text):
        yield position, len(text), None


def _text_spans(element: Element) -> str:
    text = element.text or ""
    eid = quoteattr(element.id)
    return "".join(
        f'<span data-eid={eid} data-off="{start}">{_styled(text[start:end], run)}</span>'
        for start, end, run in _pieces(text, element.runs)
    )


def _children(element: Element) -> str:
    return "".join(_element(child) for child in element.children)


def _table(table: Element) -> str:
    rows: dict[int, list[str]] = {}
    for cell in table.children:
        if cell.cell is None:
            continue
        spans = ""
        if cell.cell.row_span > 1:
            spans += f' rowspan="{cell.cell.row_span}"'
        if cell.cell.col_span > 1:
            spans += f' colspan="{cell.cell.col_span}"'
        tag = "th" if cell.cell.header else "td"
        rows.setdefault(cell.cell.row, []).append(f"<{tag}{spans}>{_text_spans(cell)}{_children(cell)}</{tag}>")
    return "<table>" + "".join(f"<tr>{''.join(rows[row])}</tr>" for row in sorted(rows)) + "</table>"


def _element(element: Element) -> str:
    kind = element.kind
    if kind is Kind.TABLE:
        return _table(element)
    if kind is Kind.LIST:
        ordered = any(c.list_item and c.list_item.marker_type.value != "bullet" for c in element.children)
        tag = "ol" if ordered else "ul"
        return f"<{tag}>{_children(element)}</{tag}>"
    if kind is Kind.LIST_ITEM:
        return f"<li>{_text_spans(element)}{_children(element)}</li>"
    if kind is Kind.QUOTE:
        return f"<blockquote>{_text_spans(element)}{_children(element)}</blockquote>"
    if kind is Kind.HEADING:
        level = min(element.heading.level if element.heading else 1, _MAX_HTML_HEADING)
        return f"<h{level}>{_text_spans(element)}</h{level}>{_children(element)}"
    if kind in {Kind.CODE_BLOCK, Kind.EMBEDDED_OBJECT, Kind.FORMULA}:
        # md 안의 HTML도 여기로 온다. 실행하지 않고 글로 보인다.
        return f"<pre>{_text_spans(element)}</pre>{_children(element)}"
    if kind is Kind.LINK:
        # 글이 부모 문단에 이미 있다.
        return ""
    if kind is Kind.PICTURE:
        return f"<p>[그림] {_text_spans(element)}</p>"
    if element.text:
        return f"<p>{_text_spans(element)}</p>{_children(element)}"
    return _children(element)


def _plain_text(canonical: Canonical) -> str:
    """txt 블록 id(L시작-L끝)로 원문의 빈 줄 수를 되살린다. 형식이 다른 id면 빈 줄 없이 잇는다."""
    parts: list[str] = []
    last_line: int | None = None
    for block in (e for e in iter_all_elements(canonical.document) if e.text):
        lines = _LINE_RANGE.fullmatch(block.id)
        first, last = (int(lines.group(1)), int(lines.group(2))) if lines else (None, None)
        gap = first - last_line if first is not None and last_line is not None else 1
        parts.append("\n" * max(gap, 1) if parts else "")
        parts.append(_text_spans(block))
        last_line = last
    return "<pre>" + "".join(parts) + "</pre>"


def flow_html(canonical: Canonical) -> str:
    """html·md는 구조를 살린 정적 HTML로, txt는 고정폭 글로 보인다."""
    if canonical.metadata.format is FormatCode.TXT:
        return _document(_plain_text(canonical))
    return _document("".join(_element(element) for element in canonical.document.body))


def _parsed_position(ref: str) -> tuple[int, int] | None:
    match = _REF.fullmatch(ref)
    if match is None:
        return None
    return int(match.group(2)) - 1, address.column_index(match.group(1))


def _position(ref: str) -> tuple[int, int]:
    position = _parsed_position(ref)
    if position is None:
        raise ParseError(ErrorCode.CORRUPT, f"셀 주소 {ref}를 읽지 못했다")
    return position


def _cell_style(cell: GridCell) -> str:
    fmt = cell.format
    if fmt is None:
        return ""
    parts = []
    if fmt.bold:
        parts.append("font-weight:bold")
    if fmt.italic:
        parts.append("font-style:italic")
    if fmt.color:
        parts.append(f"color:{fmt.color}")
    if fmt.background:
        parts.append(f"background:{fmt.background}")
    if fmt.size:
        parts.append(f"font-size:{fmt.size}pt")
    return ";".join(parts)


def _merge_bounds(sheet: Sheet, rows: int, cols: int) -> list[tuple[int, int, int, int]]:
    """격자(rows×cols) 안에서 시작하는 병합의 (위, 왼쪽, 아래, 오른쪽). 아래·오른쪽은 원래 범위 그대로다.

    Sheet.merges는 원본 범위 그대로라서 A1:XFD1048576 같은 시트 전체 병합이 온다. 격자 밖에서 시작하는 병합과
    읽지 못하는 범위는 grid_model처럼 버린다.
    """
    bounds = []
    for merge in sheet.merges:
        first, _, last = merge.partition(":")
        start, end = _parsed_position(first), _parsed_position(last or first)
        if start is None or end is None or start[0] >= rows or start[1] >= cols:
            continue
        bounds.append((*start, *end))
    return bounds


def _merged(
    bounds: list[tuple[int, int, int, int]], rows: int, cols: int
) -> tuple[dict[tuple[int, int], tuple[int, int]], set[tuple[int, int]]]:
    """덮인 칸은 격자 안의 것만 모으고, rowspan·colspan은 원래 크기로 둔다."""
    origins: dict[tuple[int, int], tuple[int, int]] = {}
    covered: set[tuple[int, int]] = set()
    for top, left, bottom, right in bounds:
        origins[(top, left)] = (bottom - top + 1, right - left + 1)
        drawn_rows = range(top, min(bottom, rows - 1) + 1)
        drawn_cols = range(left, min(right, cols - 1) + 1)
        covered |= {(r, c) for r in drawn_rows for c in drawn_cols} - {(top, left)}
    return origins, covered


def _sheet_table(canonical: Canonical, sheet: Sheet, budget: GridBudget) -> str:
    # 병합 칸의 위치 근거는 「A1:B1」처럼 범위이므로 첫 칸으로 찾는다.
    element_of = {
        e.grid_anchor.cells.split(":")[0]: e.id
        for e in iter_all_elements(canonical.document)
        if e.grid_anchor is not None and e.grid_anchor.sheet == sheet.name
    }
    cells = {_position(cell.ref): cell for cell in sheet.cells}
    heights = {height.row: height.height for height in sheet.row_heights}
    rows = max((r for r, _ in cells), default=-1) + 1
    cols = max((c for _, c in cells), default=-1) + 1
    bounds = _merge_bounds(sheet, rows, cols)
    # 칸 위치와 병합 범위는 정본 JSON에서 올 수 있어, 그 크기대로 빈 칸과 덮인 칸 집합을 만들기 전에 막는다.
    drawn = ((t, l, min(b, rows - 1) - t + 1, min(r, cols - 1) - l + 1) for t, l, b, r in bounds)
    budget.add(grid_slots(rows, cols, drawn), len(cells), f"시트 {sheet.name[:40]}")
    origins, covered = _merged(bounds, rows, cols)
    # ColumnWidth는 1부터 센 열 번호와 글자 폭 단위다. 쓰는 열까지만 내보낸다(「전체 열 너비」 저장이 16384개를 만든다).
    width_of = {width.col - 1: width.width for width in sheet.col_widths}
    widths = "".join(f'<col style="width:{width_of[col]}ch">' if col in width_of else "<col>" for col in range(cols))
    # position:sticky는 top·left가 있어야 붙는다. 앞 행·열 크기를 더해 정한다.
    # 고정 행·열에만 쓰므로 그만큼만 누적한다. 모든 행을 처음부터 다시 더하면 행 수의 제곱에 비례한다.
    frozen_heights = (heights.get(r + 1, _DEFAULT_ROW_POINTS) for r in range(min(sheet.frozen_rows, rows)))
    frozen_widths = (width_of.get(c, _DEFAULT_COLUMN_CHARS) for c in range(min(sheet.frozen_cols, cols)))
    tops = list(accumulate(frozen_heights, initial=0))
    lefts = list(accumulate(frozen_widths, initial=0))
    # 고정 행·열의 칸마다 class와 top·left style이 붙는다. 그 글자를 칸을 쓰기 전에 센다.
    frozen_rows, frozen_cols = len(tops) - 1, len(lefts) - 1
    frozen_cells = frozen_rows * cols + (rows - frozen_rows) * frozen_cols
    offset_chars = cols * sum(len(f"top:{top}pt;") for top in tops[:-1]) + rows * sum(
        len(f"left:{left}ch;") for left in lefts[:-1]
    )
    budget.add_text(frozen_cells * len(' class="frozen" style=""') + offset_chars, f"시트 {sheet.name[:40]}의 고정 칸")
    html = []
    for row in range(rows):
        tds = []
        for col in range(cols):
            if (row, col) in covered:
                continue
            cell = cells.get((row, col))
            attrs = ""
            if (row, col) in origins:
                row_span, col_span = origins[(row, col)]
                attrs += (f' rowspan="{row_span}"' if row_span > 1 else "") + (
                    f' colspan="{col_span}"' if col_span > 1 else ""
                )
            offsets = []
            if row < sheet.frozen_rows:
                offsets.append(f"top:{tops[row]}pt")
            if col < sheet.frozen_cols:
                offsets.append(f"left:{lefts[col]}ch")
            if offsets:
                attrs += ' class="frozen"'
            own_style = _cell_style(cell) if cell is not None else ""
            if style := ";".join(part for part in (*offsets, own_style) if part):
                attrs += f" style={quoteattr(style)}"
            if cell is None:
                tds.append(f"<td{attrs}></td>")
                continue
            eid = element_of.get(cell.ref)
            text = escape(cell.display)
            body = f'<span data-eid={quoteattr(eid)} data-off="0">{text}</span>' if eid else text
            tds.append(f"<td{attrs}>{body}</td>")
        height = f' style="height:{heights[row + 1]}pt"' if row + 1 in heights else ""
        html.append(f"<tr{height}>{''.join(tds)}</tr>")
    return f"<section data-sheet={quoteattr(sheet.name)}><table>{widths}{''.join(html)}</table></section>"


def sheet_html(canonical: Canonical, name: str) -> str:
    sheet = next((s for s in canonical.grids or () if s.name == name), None)
    if sheet is None:
        raise ParseError(ErrorCode.CORRUPT, f"시트 {name}가 없다")
    return _document(_sheet_table(canonical, sheet, GridBudget()))


def grid_html(canonical: Canonical) -> str:
    """시트마다 구획을 나눈 격자 보기."""
    hidden = {e.id for e in canonical.document.body if e.kind is Kind.SHEET and e.hidden}
    budget = GridBudget()
    return _document("".join(_sheet_table(canonical, s, budget) for s in canonical.grids or () if s.name not in hidden))
