"""쪽 모델이 없는 형식의 보기(REQ-VIEW-005·006). 정본에서 다시 만들므로 원문의 스크립트·이벤트·외부 자원이 들어갈 자리가 없다.

글에는 data-eid·data-off를 달아 쪽 글 층과 같은 방법으로 viewer-js가 강조한다. 링크는 글로만 두고,
그림은 정본 image_ref와 그림 바이트가 있으면 패키지 상대 경로 <img>로, 없으면 대체 글만 보인다.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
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
from docengine.view.svg import ImageHref

_FONT_SANS = (
    '"Pretendard","Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic","NanumGothic",system-ui,-apple-system,sans-serif'
)
_FONT_MONO = 'ui-monospace,"SFMono-Regular","D2Coding","Consolas","Liberation Mono",monospace'
_BASE_CSS = (
    "*,*::before,*::after{box-sizing:border-box}"
    f"body{{margin:0 auto;max-width:820px;padding:24px 20px;font:14px/1.65 {_FONT_SANS};"
    "color:#1f2328;background:#fff;overflow-wrap:anywhere}"
    "h1,h2,h3,h4,h5,h6{margin:1.4em 0 .6em;line-height:1.3;font-weight:700}"
    "h1{font-size:1.65em}h2{font-size:1.35em}h3{font-size:1.15em}h4,h5,h6{font-size:1em}"
    "h1:first-child,h2:first-child,h3:first-child{margin-top:0}"
    "p{margin:0 0 .85em}"
    "ul,ol{margin:0 0 .9em;padding-left:1.6em}li{margin:.25em 0}"
    f"pre{{font-family:{_FONT_MONO};white-space:pre-wrap;overflow-x:auto;"
    "margin:.85em 0;padding:12px 14px;background:#f6f8fa;border:1px solid #e1e4e8;border-radius:6px;line-height:1.5}"
    "body.de-txt pre{margin:0;padding:0;background:transparent;border:0;border-radius:0}"
    "blockquote{margin:.85em 0;padding:4px 14px;border-left:3px solid #c9d1d9;color:#4b5563}"
    "table{border-collapse:collapse;margin:1em 0;max-width:100%}"
    "th,td{border:1px solid #d0d7de;padding:6px 10px;vertical-align:top}"
    "th{background:#f3f5f8;font-weight:600;text-align:left}"
    "figure{margin:1.25em auto;text-align:center}"
    "figure img{display:block;margin:0 auto;max-width:100%;height:auto}"
    "figcaption{margin-top:.5em;font-size:.9em;color:#57606a}"
    "th.frozen,td.frozen{position:sticky;z-index:2}"
    "th.frozen.de-corner,td.frozen.de-corner{z-index:3}"
)
_GRID_CSS = (
    "html,body.de-grid{height:100%}"
    "body.de-grid{display:flex;flex-direction:column;max-width:none;margin:0;padding:10px 12px;overflow:hidden}"
    ".de-tabs{display:flex;flex-direction:column;flex:1 1 auto;min-height:0}"
    ".de-tab-input{position:absolute;opacity:0;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}"
    ".de-tab-bar{display:flex;flex-wrap:nowrap;overflow-x:auto;gap:4px;"
    "border-bottom:1px solid #d0d7de;margin-bottom:8px;flex:0 0 auto}"
    ".de-tab-label{padding:6px 12px;border:1px solid transparent;border-bottom:0;border-radius:6px 6px 0 0;"
    "background:#f6f8fa;color:#24292f;cursor:pointer;white-space:nowrap;user-select:none;font-size:13px}"
    ".de-tab-label:hover{background:#eaeef2}"
    ".de-tab-panels{display:flex;flex-direction:column;flex:1 1 auto;min-height:0}"
    ".de-sheet-panel{display:flex;flex-direction:column;flex:1 1 auto;min-height:0}"
    ".de-tabs .de-sheet-panel{display:none}"
    ".de-sheet-scroll{flex:1 1 auto;min-height:0;overflow:auto;width:100%;border:1px solid #d0d7de;background:#fff}"
    ".de-grid-table{border-collapse:separate;border-spacing:0;margin:0;max-width:none;width:max-content;"
    "font-size:13px;line-height:1.35}"
    ".de-grid-table td,.de-grid-table th{border:0;border-right:1px solid #d0d7de;border-bottom:1px solid #d0d7de;"
    "padding:3px 8px;vertical-align:top;min-width:4ch}"
    ":where(.de-grid-table td,.de-grid-table th){background:#fff}"
    ":where(.de-grid-table tr.de-hdr>td,.de-grid-table tr.de-hdr>th){background:#f3f5f8;font-weight:600}"
    ".de-grid-table td.de-num{text-align:right;font-variant-numeric:tabular-nums}"
    ".de-grid-table td[rowspan],.de-grid-table td[colspan]{vertical-align:middle}"
)
_SAFE_CSS_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_MAX_HTML_HEADING = 6
#: grid_model이 받는 병합 범위처럼 $ 붙은 절대 주소와 소문자 열 글자도 읽는다.
_REF = re.compile(r"\$?([A-Za-z]+)\$?(\d+)")
_LINE_RANGE = re.compile(r"L(\d+)-L(\d+)")
#: 높이를 저장하지 않은 행의 고정 위치 계산값(pt). 검증 안 됨: 스프레드시트 기본 행 높이 어림값이다.
_DEFAULT_ROW_POINTS = 15.0
#: 너비를 저장하지 않은 열의 고정 위치 계산값(글자 폭). 검증 안 됨: 스프레드시트 기본 열 너비 어림값이다.
_DEFAULT_COLUMN_CHARS = 8.43
#: 흐름 보기 img src에 허용하는 정본 그림 SHA-256과 패키지 상대 경로 형식(C0-4).
_SHA256_REF = re.compile(r"^[0-9a-f]{64}$")
_SAFE_IMAGE_SRC = re.compile(r"^images/[0-9a-f]{64}\.[a-z0-9]+$")
_IMAGE_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/bmp": "bmp",
    "image/svg+xml": "svg",
    "image/webp": "webp",
}
_ImageResolver = Callable[[str], str | None]


def _css_number(value: float) -> str | None:
    if not math.isfinite(value):
        return None
    formatted = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def _safe_color(value: str | None) -> str | None:
    if value is None or _SAFE_CSS_COLOR.fullmatch(value) is None:
        return None
    return value.lower()


class _StyleSheet:
    """문서 안에서 나온 차례로 동적 CSS class를 결정적으로 매긴다."""

    def __init__(self) -> None:
        self._buckets: dict[str, dict[str, str]] = {}
        self._extra_rules: list[str] = []

    def class_for(self, prefix: str, declaration: str) -> str:
        bucket = self._buckets.setdefault(prefix, {})
        name = bucket.get(declaration)
        if name is None:
            name = f"{prefix}{len(bucket)}"
            bucket[declaration] = name
        return name

    def add_rule(self, rule: str) -> None:
        self._extra_rules.append(rule)

    def render(self, base_css: str) -> str:
        rules = [base_css, *self._extra_rules]
        for prefix in ("de-w", "de-h", "de-ft", "de-fl", "de-c"):
            bucket = self._buckets.get(prefix)
            if bucket:
                rules.extend(f".{name}{{{decl}}}" for decl, name in bucket.items())
        return "".join(rules)


def _default_image_href(ref: str, media_type: str) -> str:
    return f"images/{ref}.{_IMAGE_EXTENSIONS.get(media_type, 'bin')}"


def _document(body: str, *, css: str | None = None, body_class: str = "") -> str:
    cls = f' class="{body_class}"' if body_class else ""
    if css is None:
        style_tag = '<link rel="stylesheet" href="flow.css">'
    else:
        safe_css = css.replace("</", "<\\/")
        style_tag = f"<style>{safe_css}</style>"
    return f'<!DOCTYPE html><html><head><meta charset="utf-8">{style_tag}</head><body{cls}>{body}</body></html>'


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


def _resolve_picture_href(element: Element, resolve: _ImageResolver | None) -> str | None:
    if resolve is None or not element.image_ref or _SHA256_REF.fullmatch(element.image_ref) is None:
        return None
    href = resolve(element.image_ref)
    if href is None or _SAFE_IMAGE_SRC.fullmatch(href) is None:
        return None
    return href


def _figure(
    element: Element,
    href: str,
    captions: Sequence[Element],
    extra_children: Sequence[Element],
    resolve: _ImageResolver | None,
) -> str:
    alt = escape(element.text or "", {'"': "&quot;"})
    caption_parts = [
        part for caption in captions if (part := f"{_text_spans(caption)}{_elements(caption.children, resolve)}")
    ]
    figcaption = f"<figcaption>{'<br>'.join(caption_parts)}</figcaption>" if caption_parts else ""
    extra = _elements(extra_children, resolve) if extra_children else ""
    return f'<figure data-eid={quoteattr(element.id)}><img src="{href}" alt="{alt}">{figcaption}</figure>{extra}'


def _elements(elements: Sequence[Element], resolve: _ImageResolver | None) -> str:
    parts: list[str] = []
    index = 0
    total = len(elements)
    while index < total:
        element = elements[index]
        if element.kind is Kind.PICTURE:
            href = _resolve_picture_href(element, resolve)
            if href is not None:
                captions = [child for child in element.children if child.kind is Kind.CAPTION]
                extra_children = [child for child in element.children if child.kind is not Kind.CAPTION]
                next_index = index + 1
                while next_index < total and elements[next_index].kind is Kind.CAPTION:
                    captions.append(elements[next_index])
                    next_index += 1
                parts.append(_figure(element, href, captions, extra_children, resolve))
                index = next_index
                continue
        parts.append(_element(element, resolve))
        index += 1
    return "".join(parts)


def _children(element: Element, resolve: _ImageResolver | None) -> str:
    return _elements(element.children, resolve)


def _table(table: Element, resolve: _ImageResolver | None) -> str:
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
        rows.setdefault(cell.cell.row, []).append(
            f"<{tag}{spans}>{_text_spans(cell)}{_children(cell, resolve)}</{tag}>"
        )
    return "<table>" + "".join(f"<tr>{''.join(rows[row])}</tr>" for row in sorted(rows)) + "</table>"


def _element(element: Element, resolve: _ImageResolver | None = None) -> str:
    kind = element.kind
    if kind is Kind.TABLE:
        return _table(element, resolve)
    if kind is Kind.LIST:
        ordered = any(c.list_item and c.list_item.marker_type.value != "bullet" for c in element.children)
        tag = "ol" if ordered else "ul"
        return f"<{tag}>{_children(element, resolve)}</{tag}>"
    if kind is Kind.LIST_ITEM:
        return f"<li>{_text_spans(element)}{_children(element, resolve)}</li>"
    if kind is Kind.QUOTE:
        return f"<blockquote>{_text_spans(element)}{_children(element, resolve)}</blockquote>"
    if kind is Kind.HEADING:
        level = min(element.heading.level if element.heading else 1, _MAX_HTML_HEADING)
        return f"<h{level}>{_text_spans(element)}</h{level}>{_children(element, resolve)}"
    if kind in {Kind.CODE_BLOCK, Kind.EMBEDDED_OBJECT, Kind.FORMULA}:
        # md 안의 HTML도 여기로 온다. 실행하지 않고 글로 보인다.
        return f"<pre>{_text_spans(element)}</pre>{_children(element, resolve)}"
    if kind is Kind.LINK:
        # 글이 부모 문단에 이미 있다.
        return ""
    if kind is Kind.PICTURE:
        return f"<p>[그림] {_text_spans(element)}</p>"
    if element.text:
        return f"<p>{_text_spans(element)}</p>{_children(element, resolve)}"
    return _children(element, resolve)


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


def _flow_view_with_refs(
    canonical: Canonical,
    media_types: Mapping[str, str] | None = None,
    image_href: ImageHref | None = None,
    *,
    embed_css: bool = False,
) -> tuple[str, str, list[str]]:
    """흐름 보기 HTML, 대응 CSS, 처음 참조한 차례의 그림 ref(SHA-256) 목록을 돌려준다."""
    inline_css = _BASE_CSS if embed_css else None
    if canonical.metadata.format is FormatCode.TXT:
        return _document(_plain_text(canonical), css=inline_css, body_class="de-txt"), _BASE_CSS, []
    refs: list[str] = []
    seen: set[str] = set()
    resolve: _ImageResolver | None = None
    if media_types:
        make_href = image_href or _default_image_href

        def _resolve(ref: str) -> str | None:
            media_type = media_types.get(ref)
            if media_type is None:
                return None
            href = make_href(ref, media_type)
            if _SAFE_IMAGE_SRC.fullmatch(href) is None:
                return None
            if ref not in seen:
                seen.add(ref)
                refs.append(ref)
            return href

        resolve = _resolve
    return _document(_elements(canonical.document.body, resolve), css=inline_css), _BASE_CSS, refs


def flow_html(
    canonical: Canonical,
    images: Mapping[str, tuple[bytes, str]] | None = None,
    image_href: ImageHref | None = None,
) -> str:
    """html·md는 구조를 살린 정적 HTML로, txt는 고정폭 글로 보인다. images를 주면 그림을 <img>로 낸다."""
    media_types = {ref: media_type for ref, (_, media_type) in images.items()} if images else None
    html, _, _ = _flow_view_with_refs(canonical, media_types, image_href, embed_css=True)
    return html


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


def _cell_style_decl(cell: GridCell) -> str:
    fmt = cell.format
    if fmt is None:
        return ""
    parts: list[str] = []
    if fmt.bold:
        parts.append("font-weight:bold")
    if fmt.italic:
        parts.append("font-style:italic")
    if (color := _safe_color(fmt.color)) is not None:
        parts.append(f"color:{color}")
    if (background := _safe_color(fmt.background)) is not None:
        parts.append(f"background:{background}")
    if fmt.size is not None and fmt.size > 0 and (size := _css_number(fmt.size)) is not None:
        parts.append(f"font-size:{size}pt")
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


def _sheet_element_map(canonical: Canonical, sheet: Sheet) -> dict[str, str]:
    # 병합 칸의 위치 근거는 「A1:B1」처럼 범위이므로 첫 칸으로 찾는다.
    return {
        e.grid_anchor.cells.split(":")[0]: e.id
        for e in iter_all_elements(canonical.document)
        if e.grid_anchor is not None and e.grid_anchor.sheet == sheet.name
    }


def _frozen_offsets(
    sheet: Sheet,
    rows: int,
    cols: int,
    heights: Mapping[int, float],
    width_of: Mapping[int, float],
) -> tuple[list[float], list[float]]:
    # position:sticky는 top·left가 있어야 붙는다. 앞 행·열 크기를 더해 정한다.
    # 고정 행·열에만 쓰므로 그만큼만 누적한다. 모든 행을 처음부터 다시 더하면 행 수의 제곱에 비례한다.
    frozen_heights = (heights.get(r + 1, _DEFAULT_ROW_POINTS) for r in range(min(sheet.frozen_rows, rows)))
    frozen_widths = (width_of.get(c, _DEFAULT_COLUMN_CHARS) for c in range(min(sheet.frozen_cols, cols)))
    return list(accumulate(frozen_heights, initial=0.0)), list(accumulate(frozen_widths, initial=0.0))


def _visible_sheets(canonical: Canonical) -> list[Sheet]:
    hidden = {e.id for e in canonical.document.body if e.kind is Kind.SHEET and e.hidden}
    return [sheet for sheet in canonical.grids or () if sheet.name not in hidden]


def _is_numeric_cell(cell: GridCell | None) -> bool:
    return cell is not None and isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)


def _sheet_table(
    canonical: Canonical,
    sheet: Sheet,
    budget: GridBudget,
    styles: _StyleSheet,
    panel_class: str = "",
) -> str:
    element_of = _sheet_element_map(canonical, sheet)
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
    col_tags: list[str] = []
    for col in range(cols):
        if col in width_of and width_of[col] >= 0 and (width := _css_number(width_of[col])) is not None:
            col_tags.append(f'<col class="{styles.class_for("de-w", f"width:{width}ch")}">')
        else:
            col_tags.append("<col>")
    widths = "".join(col_tags)
    tops, lefts = _frozen_offsets(sheet, rows, cols, heights, width_of)
    # 고정 행·열의 칸마다 sticky class가 붙는다. 악성 전체 고정 시트는 칸을 만들기 전에 막는다.
    frozen_rows, frozen_cols = len(tops) - 1, len(lefts) - 1
    frozen_cells = frozen_rows * cols + (rows - frozen_rows) * frozen_cols
    offset_chars = cols * sum(len(f"top:{top}pt;") for top in tops[:-1]) + rows * sum(
        len(f"left:{left}ch;") for left in lefts[:-1]
    )
    budget.add_text(frozen_cells * len(' class="frozen" style=""') + offset_chars, f"시트 {sheet.name[:40]}의 고정 칸")
    top_classes = [
        styles.class_for("de-ft", f"top:{top}pt") if (top := _css_number(tops[r])) is not None else ""
        for r in range(frozen_rows)
    ]
    left_classes = [
        styles.class_for("de-fl", f"left:{left}ch") if (left := _css_number(lefts[c])) is not None else ""
        for c in range(frozen_cols)
    ]
    header_rows = frozen_rows if frozen_rows > 0 else (1 if rows > 0 else 0)
    html: list[str] = []
    for row in range(rows):
        tds: list[str] = []
        is_frozen_row = row < frozen_rows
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
            classes: list[str] = []
            is_frozen_col = col < frozen_cols
            if is_frozen_row or is_frozen_col:
                classes.append("frozen")
                if is_frozen_row and is_frozen_col:
                    classes.append("de-corner")
                if is_frozen_row and top_classes[row]:
                    classes.append(top_classes[row])
                if is_frozen_col and left_classes[col]:
                    classes.append(left_classes[col])
            if _is_numeric_cell(cell):
                classes.append("de-num")
            if cell is not None and (decl := _cell_style_decl(cell)):
                classes.append(styles.class_for("de-c", decl))
            if classes:
                attrs += f' class="{" ".join(classes)}"'
            if cell is None:
                tds.append(f"<td{attrs}></td>")
                continue
            eid = element_of.get(cell.ref)
            text = escape(cell.display)
            body = f'<span data-eid={quoteattr(eid)} data-off="0">{text}</span>' if eid else text
            tds.append(f"<td{attrs}>{body}</td>")
        row_classes: list[str] = []
        if row < header_rows:
            row_classes.append("de-hdr")
        if row + 1 in heights and heights[row + 1] > 0 and (height := _css_number(heights[row + 1])) is not None:
            row_classes.append(styles.class_for("de-h", f"height:{height}pt"))
        row_attr = f' class="{" ".join(row_classes)}"' if row_classes else ""
        html.append(f"<tr{row_attr}>{''.join(tds)}</tr>")
    section_cls = f"de-sheet-panel {panel_class}" if panel_class else "de-sheet-panel"
    return (
        f'<section class="{section_cls}" data-sheet={quoteattr(sheet.name)}>'
        f'<div class="de-sheet-scroll"><table class="de-grid-table">{widths}{"".join(html)}</table></div></section>'
    )


def _sheet_view(canonical: Canonical, name: str, *, embed_css: bool = False) -> tuple[str, str]:
    sheet = next((s for s in canonical.grids or () if s.name == name), None)
    if sheet is None:
        raise ParseError(ErrorCode.CORRUPT, f"시트 {name}가 없다")
    styles = _StyleSheet()
    body = _sheet_table(canonical, sheet, GridBudget(), styles)
    css = styles.render(_BASE_CSS + _GRID_CSS)
    return _document(body, css=css if embed_css else None, body_class="de-grid"), css


def _grid_view(canonical: Canonical, *, embed_css: bool = False) -> tuple[str, str]:
    budget = GridBudget()
    styles = _StyleSheet()
    visible = _visible_sheets(canonical)
    if len(visible) <= 1:
        body = "".join(_sheet_table(canonical, sheet, budget, styles) for sheet in visible)
        css = styles.render(_BASE_CSS + _GRID_CSS)
        return _document(body, css=css if embed_css else None, body_class="de-grid"), css
    # 시트마다 라디오·라벨 마크업과 탭 CSS 선택자(약 240자 + 이름 길이)가 늘어나므로 만들기 전에 상한을 센다.
    budget.add_text(sum(len(sheet.name) + 240 for sheet in visible), "시트 탭")
    inputs: list[str] = []
    labels: list[str] = []
    panels: list[str] = []
    active_labels: list[str] = []
    active_panels: list[str] = []
    for idx, sheet in enumerate(visible):
        checked = " checked" if idx == 0 else ""
        inputs.append(f'<input class="de-tab-input" type="radio" name="de-sheet-tab" id="de-tab-{idx}"{checked}>')
        labels.append(f'<label class="de-tab-label de-tl-{idx}" for="de-tab-{idx}">{escape(sheet.name)}</label>')
        panels.append(_sheet_table(canonical, sheet, budget, styles, panel_class=f"de-tp-{idx}"))
        active_labels.append(f"#de-tab-{idx}:checked~.de-tab-bar>.de-tl-{idx}")
        active_panels.append(f"#de-tab-{idx}:checked~.de-tab-panels>.de-tp-{idx}")
    styles.add_rule(
        f"{','.join(active_labels)}{{background:#fff;color:#0969da;border-color:#d0d7de;"
        "font-weight:600;margin-bottom:-1px;border-bottom:1px solid #fff}"
    )
    styles.add_rule(f"{','.join(active_panels)}{{display:flex}}")
    body = (
        '<div class="de-tabs">'
        f"{''.join(inputs)}"
        f'<div class="de-tab-bar" role="tablist">{"".join(labels)}</div>'
        f'<div class="de-tab-panels">{"".join(panels)}</div>'
        "</div>"
    )
    css = styles.render(_BASE_CSS + _GRID_CSS)
    return _document(body, css=css if embed_css else None, body_class="de-grid"), css


def sheet_html(canonical: Canonical, name: str) -> str:
    html, _ = _sheet_view(canonical, name, embed_css=True)
    return html


def grid_html(canonical: Canonical) -> str:
    """시트마다 구획을 나눈 격자 보기."""
    html, _ = _grid_view(canonical, embed_css=True)
    return html
