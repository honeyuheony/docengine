"""정본을 엔진 결과 파일(docengine.bench.result 형식)로 옮긴다. 비교 대상 「docengine」의 채점 입력이다.

글자 상자·기호 글자 바꾸기는 rea_hwp_runner.py와 같은 규칙이다. 여러 글자를 한 글리프로 그린 글자는 글자마다 나눈다.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from docengine.bench.result import GLYPH_FIELDS, RESULT_FORMAT
from docengine.model import (
    DECORATION,
    TEXT_BLOCK_KINDS,
    Box,
    Canonical,
    Document,
    GlyphRun,
    Image,
    Page,
    iter_all_elements,
    iter_draw_items,
)


def symbol_text(char: str) -> str:
    """기호 글꼴 PUA를 한글 PDF 텍스트가 내는 글자로 바꾼다(rea_hwp_runner.py의 symbol_text와 같다)."""
    if len(char) != 1:
        return char
    code = ord(char)
    if 0xF0000 <= code <= 0xFFFFD:
        # 한컴 전용 기호(평면 15 PUA)는 PDF 텍스트에서 모두 U+F000이다(rea-hwp render/svg.py).
        return "\uf000"
    if 0xF020 <= code <= 0xF0FF:
        try:
            return bytes([code & 0xFF]).decode("cp1252")
        except UnicodeDecodeError:
            return char
    return char


@dataclass(frozen=True)
class _Char:
    char: str
    x: float
    y: float
    size: float
    width_ratio: float
    rotation: float
    #: 조판이 정한 전진폭(pt). 0이면 모름.
    advance: float
    font: str
    #: (소유 요소, 기준선). 요소에 속하지 않은 글자는 None이다.
    line_key: tuple[str, float] | None


def glyph_box(char: _Char) -> list[float] | None:
    """원점 위 0.7em~0.05em, 전진폭(모르면 크기 × 장평 × 0.5) 가운데 80%. rea_hwp_runner.py의 glyph_box와 같다."""
    if char.rotation:
        return None
    advance = char.advance or char.size * char.width_ratio / 100 * 0.5
    box = (char.x + advance * 0.1, char.y - char.size * 0.7, char.x + advance * 0.9, char.y - char.size * 0.05)
    return [round(value, 3) for value in box]


def _chars(page: Page) -> list[_Char]:
    chars: list[_Char] = []
    for item in iter_draw_items(page.items):
        if not isinstance(item, GlyphRun):
            continue
        key = None if item.element == DECORATION else (item.element, item.baseline_y)
        advances = item.advances or (0.0,) * len(item.text)
        placed: Iterable[tuple[str, float, float]] = zip(item.text, item.x, advances, strict=True)
        if item.source_text is not None:
            # 표시 글자로 바꾼 글리프는 정답 PDF와 비교할 원본 글자로 센다(모두 그 글리프의 원점).
            placed = ((c, item.x[0], advances[0] if i == 0 else 0.0) for i, c in enumerate(item.source_text))
        for char, x, advance in placed:
            if char.strip():
                chars.append(
                    _Char(
                        char,
                        x,
                        item.baseline_y,
                        item.size,
                        item.width_ratio,
                        item.rotation,
                        advance,
                        item.font_name,
                        key,
                    )
                )
    return chars


#: 글줄 상자: (소유 요소 id, (x0, y0, x1, y1)). 문단·캡션의 위치 근거 상자 하나가 글줄 하나다.
LineBox = tuple[str, Box]
#: 글자 원점이 글줄 상자 가로 끝에서 이만큼 벗어나도 그 글줄로 본다(rea_hwp_runner.py glyph_lines의 1pt와 같음).
_LINE_SLACK = 1.0


def line_boxes(document: Document) -> dict[int, list[LineBox]]:
    """쪽 번호 → 그 쪽의 글줄 상자. 문단·캡션의 위치 근거는 글줄마다 상자 하나다(한글 접합부 규칙)."""
    lines: dict[int, list[LineBox]] = {}
    for element in iter_all_elements(document):
        if element.kind in TEXT_BLOCK_KINDS:
            for anchor in element.anchors:
                lines.setdefault(anchor.page, []).extend((element.id, box) for box in anchor.boxes)
    return lines


def _line_numbers(chars: Sequence[_Char], lines: Sequence[LineBox]) -> list[int | None]:
    """글자 원점을 담은 글줄 상자의 번호. 그 쪽에 글줄이 있는 요소의 글자는 그 요소의 글줄 가운데서만 고른다."""
    by_owner: dict[str, list[int]] = {}
    for number, (line_owner, _) in enumerate(lines):
        by_owner.setdefault(line_owner, []).append(number)
    everything = list(range(len(lines)))
    numbers: list[int | None] = []
    for char in chars:
        owner = char.line_key[0] if char.line_key is not None else None
        # 그 쪽에 글줄이 없는 요소(수식·도형 등)의 글자는 요소 밖 글자처럼 글자를 담은 글줄 상자를 고른다.
        if owner not in by_owner:
            owner = None
        candidates = by_owner[owner] if owner is not None else everything
        best, best_gap = None, None
        for number in candidates:
            x0, top, x1, bottom = lines[number][1]
            if not x0 - _LINE_SLACK <= char.x <= x1 + _LINE_SLACK:
                continue
            # 상자 밖이면 세로 거리, 안이면 0. 같은 거리면 앞 글줄.
            gap = max(top - char.y, char.y - bottom, 0.0)
            if (owner is not None or gap == 0.0) and (best_gap is None or gap < best_gap):
                best, best_gap = number, gap
        numbers.append(best)
    return numbers


def _images(page: Page) -> list[list[float]]:
    """그림 상자 [x, y, 폭, 높이]. 잘라 쓴 그림은 잘리기 전 원본 전체 상자다(정본에서 Clip 안의 Image 상자)."""
    boxes = []
    for item in iter_draw_items(page.items):
        if isinstance(item, Image):
            x0, y0, x1, y1 = item.box
            boxes.append([x0, y0, round(x1 - x0, 3), round(y1 - y0, 3)])
    return boxes


def page_record(page: Page, svg_name: str | None, lines: Sequence[LineBox] = ()) -> dict[str, Any]:
    chars = _chars(page)
    fonts: list[str] = []
    font_index: dict[str, int] = {}
    rows = []
    for char, line in zip(chars, _line_numbers(chars, lines), strict=True):
        font_index.setdefault(char.font, len(fonts))
        if len(fonts) < len(font_index):
            fonts.append(char.font)
        measured = glyph_box(char)
        box: list[float | None] = list(measured) if measured is not None else [None, None, None, None]
        rows.append([symbol_text(char.char), char.x, char.y, char.size, *box, line, font_index[char.font]])
    return {
        "width": page.width,
        "height": page.height,
        "svg": svg_name,
        "fonts": fonts,
        "glyphs": rows,
        "images": _images(page),
    }


def glyph_map_coverage(document: Document) -> tuple[int, int]:
    """(대응표가 있는 글자 수, 배치된 문단·캡션의 공백 아닌 글자 수). TH-42의 분자·분모다."""
    mapped = letters = 0
    for element in iter_all_elements(document):
        if element.kind not in TEXT_BLOCK_KINDS or not element.anchors or not element.text:
            continue
        covered: set[int] = set()
        for entry in element.glyph_map:
            covered.update(range(entry.start, entry.end))
        positions = [i for i, char in enumerate(element.text) if not char.isspace()]
        letters += len(positions)
        mapped += sum(i in covered for i in positions)
    return mapped, letters


def _layout_fields(canonical: Canonical) -> dict[str, Any]:
    """조판 백엔드를 쓴 문서에만 백엔드와 글꼴 대체 종류를 남긴다. 다른 형식의 결과 파일은 그대로다(REQ-ENG-042, REQ-FONT-005)."""
    backend = next((info.name for info in canonical.engine_log.engines if info.role.value == "layout_backend"), None)
    if backend is None:
        return {}
    kinds = {usage.substitution.value for usage in canonical.fonts}
    worst = next((kind for kind in ("general", "metric_compatible", "original") if kind in kinds), "original")
    substituted = [
        [u.original, u.used, u.substitution.value] for u in canonical.fonts if u.substitution.value != "original"
    ]
    return {
        "layout_backend": backend,
        "layout_format": str(canonical.metadata.format),
        "font_substitution": worst,
        "substituted_fonts": substituted,
    }


def result_record(
    canonical: Canonical, doc_id: str, engine: dict[str, Any], svg_names: Sequence[str | None], seconds: float
) -> dict[str, Any]:
    pages = canonical.pages or ()
    lines = line_boxes(canonical.document)
    return _layout_fields(canonical) | {
        "format": RESULT_FORMAT,
        "doc_id": doc_id,
        "engine": engine,
        "glyph_fields": list(GLYPH_FIELDS),
        "status": "ok",
        "error": None,
        "pages": [
            page_record(page, name, lines.get(page.page, ())) for page, name in zip(pages, svg_names, strict=True)
        ],
        "render_seconds": seconds,
        "glyph_map": list(glyph_map_coverage(canonical.document)),
    }
