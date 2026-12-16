"""rea-hwp venv의 python으로 실행해 HWP 문서 하나를 그리고 엔진 결과 파일(docengine.bench.result 형식)을 쓴다.

docengine 패키지를 import하지 않는다(rea-hwp venv에는 docengine이 없다). 사용: python -I -B rea_hwp_runner.py <hwp> <json> [--password P] [--svg-dir DIR]
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

RESULT_FORMAT = "docengine.bench.result/1"
GLYPH_FIELDS = ["char", "x", "y", "size", "x0", "y0", "x1", "y1", "line", "font"]
#: rea-hwp 좌표 단위 HWPUNIT(1/7200인치)에서 pt로.
HU_PER_PT = 100.0


def symbol_text(char: str) -> str:
    """기호 글꼴 PUA를 한글 PDF 텍스트가 내는 글자로 바꾼다(rea-hwp render/svg.py의 symbol_text를 옮김)."""
    if len(char) != 1:
        return char
    code = ord(char)
    if 0xF0000 <= code <= 0xFFFFD:
        return ""
    if 0xF020 <= code <= 0xF0FF:
        try:
            return bytes([code & 0xFF]).decode("cp1252")
        except UnicodeDecodeError:
            return char
    return char


def glyph_box(glyph: Any) -> list[float] | None:
    """원점 위 0.7em~0.05em, 전진폭 가운데 80%(rea-hwp bench/breakage.py의 glyph_box). 회전 글자는 정의하지 않는다."""
    if glyph.rotation:
        return None
    x, y = glyph.x / HU_PER_PT, glyph.y / HU_PER_PT
    size = glyph.size / HU_PER_PT
    advance = (glyph.advance / HU_PER_PT) if glyph.advance else size * glyph.scale_x * 0.5
    return [round(v, 3) for v in (x + advance * 0.1, y - size * 0.7, x + advance * 0.9, y - size * 0.05)]


def glyph_lines(page: Any, glyphs: list[Any]) -> list[int | None]:
    """글자마다 그것을 담은 page.text_lines 번호(rea-hwp bench/divergence.py의 glyph_lines를 옮김)."""
    lines = page.text_lines
    order = sorted(range(len(lines)), key=lambda i: lines[i].baseline)
    baselines = [lines[i].baseline for i in order]
    owners: list[int | None] = []
    for glyph in glyphs:
        low = bisect.bisect_left(baselines, glyph.y - 6 * HU_PER_PT)
        high = bisect.bisect_right(baselines, glyph.y + 6 * HU_PER_PT)
        best, best_gap = None, None
        for k in order[low:high]:
            line = lines[k]
            gap = abs(glyph.y - line.baseline)
            if (
                gap > max(line.size * 0.5, HU_PER_PT)
                or not line.x - HU_PER_PT <= glyph.x <= line.x + line.width + HU_PER_PT
            ):
                continue
            if best_gap is None or gap < best_gap:
                best, best_gap = k, gap
        owners.append(best)
    return owners


def uncropped_box(item: Any) -> list[float]:
    """잘라 쓴 그림은 원본 전체 상자로 되돌린다. 한글 PDF는 잘린 그림을 원본 크기 비트맵과 클립으로 찍는다."""
    x, y, w, h = (v / HU_PER_PT for v in (item.x, item.y, item.width, item.height))
    if item.crop:
        left, top, right, bottom = item.crop
        if right > left and bottom > top:
            full_w, full_h = w / (right - left), h / (bottom - top)
            x, y, w, h = x - left * full_w, y - top * full_h, full_w, full_h
    return [round(v, 3) for v in (x, y, w, h)]


def page_record(page: Any, svg_name: str | None) -> dict[str, Any]:
    glyphs = [glyph for glyph in page.glyphs if glyph.char.strip()]
    fonts: list[str] = []
    font_index: dict[str, int] = {}
    rows = []
    for glyph, line in zip(glyphs, glyph_lines(page, glyphs), strict=True):
        if glyph.font_family not in font_index:
            font_index[glyph.font_family] = len(fonts)
            fonts.append(glyph.font_family)
        measured = glyph_box(glyph)
        box: list[float | None] = list(measured) if measured is not None else [None, None, None, None]
        x, y = round(glyph.x / HU_PER_PT, 3), round(glyph.y / HU_PER_PT, 3)
        size = round(glyph.size / HU_PER_PT, 3)
        rows.append([symbol_text(glyph.char), x, y, size, *box, line, font_index[glyph.font_family]])
    return {
        "width": page.width / HU_PER_PT,
        "height": page.height / HU_PER_PT,
        "svg": svg_name,
        "fonts": fonts,
        "glyphs": rows,
        # 클래스 이름으로 고른다: docengine 시험은 같은 코드를 옮긴 hwp_layout 장면을 넘긴다.
        "images": [uncropped_box(item) for item in page.items if type(item).__name__ == "Image"],
    }


def main() -> int:
    # rea-hwp 가상환경에서 돌 때만 있는 패키지라 실행할 때 import한다. docengine 시험은 채점 함수만 쓴다.
    import rea_hwp  # type: ignore[import-not-found]
    from rea_hwp import HwpDocument, RenderOptions, page_to_svg, render_pages

    parser = argparse.ArgumentParser()
    parser.add_argument("document", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--password")
    parser.add_argument("--svg-dir", type=Path)
    parser.add_argument("--doc-id", default="")
    args = parser.parse_args()
    options = RenderOptions.from_environment()
    engine = {
        "name": "rea-hwp",
        "version": rea_hwp.__version__,
        "options": {
            "table_engine": options.table_engine,
            "engine_recompose": options.engine_recompose,
            "font_dirs": [str(path) for path in options.font_dirs],
            "svg_equation_fallback": True,
            "python": sys.executable,
        },
    }
    started = time.monotonic()
    record: dict[str, Any] = {"format": RESULT_FORMAT, "doc_id": args.doc_id, "engine": engine}
    record["glyph_fields"] = GLYPH_FIELDS
    try:
        pages = render_pages(HwpDocument.open(args.document, args.password), options=options)
    except Exception as error:  # noqa: BLE001 - 그리기 실패는 결과 파일에 적어 채점이 「그리기 성공」 조건으로 센다.
        record |= {"status": "render_failed", "error": f"{type(error).__name__}: {error}", "pages": []}
    else:
        page_records = []
        for index, page in enumerate(pages, start=1):
            svg_name = None
            if args.svg_dir is not None:
                args.svg_dir.mkdir(parents=True, exist_ok=True)
                svg_path = args.svg_dir / f"p{index:04d}.svg"
                svg_path.write_text(page_to_svg(page, equation_fallback=True), encoding="utf-8")
                svg_name = os.path.relpath(svg_path, args.output.parent)
            page_records.append(page_record(page, svg_name))
        record |= {"status": "ok", "error": None, "pages": page_records}
    record["render_seconds"] = round(time.monotonic() - started, 3)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
