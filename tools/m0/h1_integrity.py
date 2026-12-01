"""rea-hwp로 H1(hwp5) 코퍼스를 그려 요구사항 16.3의 무결 문서 여섯 조건과 글자 원점 일치를 문서마다 판정한다.

사용: REA_HWP_BENCH=<rea-hwp>/bench REA_HWP_CORPUS=<코퍼스> uv run --no-sync --project <rea-hwp> python h1_integrity.py
      [--limit N] [--jobs N] [--json 파일]
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import signal
import statistics
import sys
import time
from pathlib import Path

import pymupdf

if not os.environ.get("REA_HWP_BENCH"):
    raise SystemExit("REA_HWP_BENCH에 rea-hwp 저장소의 bench 폴더를 준다")
REA_HWP_BENCH = Path(os.environ["REA_HWP_BENCH"])
sys.path.insert(0, str(REA_HWP_BENCH))
os.environ.pop("REA_HWP_USER_CORPUS", None)  # breakage.targets()가 사용자 표본을 섞지 않게 한다.

from accuracy import EQUATION_FONTS, PlacedChar, letters, order_match, pdf_image_boxes, pdf_pages, score_page
from breakage import (
    BIG_GLYPH_SLACK,
    EQUATION_GLYPH_FONTS,
    VERTICAL_SHIFT_PT,
    _Nearby,
    glyph_box,
    measure_all,
    targets,
)
from divergence import glyph_lines, pair_chars, rendered_chars
from rea_hwp.document import HwpDocument
from rea_hwp.render.layout import layout_document
from rea_hwp.render.options import RenderOptions
from rea_hwp.render.scene import Image
from rea_hwp.render.svg import HU_PER_PT

#: 16.3 무결 문서: 글자 재현율(차례 무관) 하한.
RECALL_MIN = 0.95
#: 16.3 무결 문서: 겹침으로 볼 세로 겹침 비율(글자 높이 기준).
OVERLAP_HEIGHT_RATIO = 0.3
#: TH-52 상한 300초(넘으면 TIMEOUT). 넘으면 그리기 실패로 센다.
RENDER_TIMEOUT_SECONDS = 300
#: 채점 코드 자체의 상한. 검증 안 됨: 임의로 정한 값이며 넘으면 검사불가로 센다.
CHECK_TIMEOUT_SECONDS = 900
#: 정답 비트맵의 쪽 안 영역이 같은 쪽 렌더 그림으로 이 비율 넘게 덮이면 그 그림이 있다고 본다. 검증 안 됨: 임의로 정한 값.
IMAGE_COVER_RATIO = 0.5
#: 덮인 비율을 셀 격자 한 변의 표본점 수.
IMAGE_GRID = 10
#: 정답 비트맵이 정답 글자 상자들과 이 비율 넘게 겹치고 높이가 가장 큰 글자의 GLYPH_IMAGE_HEIGHT배 이하면 글자 대신 찍은 비트맵으로 본다.
#: 검증 안 됨: 「2022년 국립국어원 업무계획」 3쪽의 「」 비트맵 한 표본으로 정한 값.
GLYPH_IMAGE_COVER = 0.5
GLYPH_IMAGE_HEIGHT = 2.0
#: 다른 쪽에서 같은 그림을 찾을 때 폭·높이 허용 차(pt와 비율 가운데 큰 값). 검증 안 됨: 임의로 정한 값.
IMAGE_SIZE_SLACK_PT = 5.0
IMAGE_SIZE_SLACK_RATIO = 0.1

CONDITIONS = ("render", "page_count", "recall", "overflow", "image_missing", "overlap")


class _Timeout(Exception):
    pass


def _on_alarm(signum, frame):
    raise _Timeout


def _boxes_overlap_beyond_ratio(first, second) -> bool:
    """16.3 겹침: 두 글자 상자가 겹치고, 세로로 겹친 길이가 낮은 쪽 글자 높이의 30%를 넘는다."""
    width = min(first.x1, second.x1) - max(first.x0, second.x0)
    height = min(first.y1, second.y1) - max(first.y0, second.y0)
    lower = min(first.y1 - first.y0, second.y1 - second.y0)
    return width > 0 and height > OVERLAP_HEIGHT_RATIO * lower


def _page_overlaps(page, rendered, glyphs, reference_all) -> dict:
    """같은 렌더 줄이 아닌 글자 쌍의 겹침. 정답의 짝 글자 쌍도 겹치면 세지 않는다."""
    # breakage.judge_page와 다름: 그쪽은 넓이 30%와 「둘 중 하나가 제자리(5pt) 밖」, 여기는 16.3대로 높이 30%와 정답 쌍 비교.
    owners = glyph_lines(page, glyphs)
    to_reference = {b: a for a, b in pair_chars(reference_all, rendered).items()}
    # 짝이 없는 렌더 글자(효과로 1pt 넘게 비켜 찍은 사본 등)는 breakage의 제자리 기준으로 같은 정답 글자를 찾는다.
    near_reference = _Nearby(reference_all)
    for b, (glyph, char) in enumerate(zip(glyphs, rendered, strict=True)):
        if b not in to_reference:
            found = near_reference.nearest(char, max(VERTICAL_SHIFT_PT, glyph.size / HU_PER_PT * BIG_GLYPH_SLACK))
            if found is not None:
                to_reference[b] = found
    boxes = [None if glyph.rotation else glyph_box(glyph, char) for glyph, char in zip(glyphs, rendered, strict=True)]
    equation = [glyph.font_family.upper().startswith(EQUATION_GLYPH_FONTS) for glyph in glyphs]
    grid: dict[tuple[int, int], list[int]] = collections.defaultdict(list)
    for b, box in enumerate(boxes):
        if box is None or box.area() <= 0:
            continue
        for gx in range(int(box.x0 // 20), int(box.x1 // 20) + 1):
            for gy in range(int(box.y0 // 20), int(box.y1 // 20) + 1):
                grid[gx, gy].append(b)
    counts = {"overlap": 0, "overlap_unpaired": 0, "overlap_equation": 0, "overlap_area": 0}
    examples: list[str] = []
    seen: set[tuple[int, int]] = set()
    for cell in grid.values():
        for i, b in enumerate(cell):
            for c in cell[i + 1 :]:
                key = (min(b, c), max(b, c))
                if key in seen or (owners[b] == owners[c] and owners[b] is not None):
                    continue
                seen.add(key)
                if not _boxes_overlap_beyond_ratio(boxes[b], boxes[c]):
                    continue
                a_b, a_c = to_reference.get(b), to_reference.get(c)
                if a_b is not None and a_c is not None:
                    ref_b, ref_c = reference_all[a_b], reference_all[a_c]
                    moved_b = boxes[b].moved(ref_b.x - rendered[b].x, ref_b.y - rendered[b].y)
                    moved_c = boxes[c].moved(ref_c.x - rendered[c].x, ref_c.y - rendered[c].y)
                    if _boxes_overlap_beyond_ratio(moved_b, moved_c):
                        continue
                else:
                    counts["overlap_unpaired"] += 1
                counts["overlap"] += 1
                counts["overlap_equation"] += equation[b] or equation[c]
                # 보조 지표: breakage처럼 겹친 넓이가 작은 상자의 30%를 넘는 쌍만 센 수.
                counts["overlap_area"] += boxes[b].overlap(boxes[c]) > OVERLAP_HEIGHT_RATIO * min(
                    boxes[b].area(), boxes[c].area()
                )
                if len(examples) < 2:
                    examples.append(f"{page.number}쪽 {rendered[b].char!r}·{rendered[c].char!r}")
    counts["examples"] = examples
    return counts


def _page_overflow(page, rendered, glyphs) -> tuple[int, int]:
    """쪽 상자 밖으로 나간 글자 상자 수: (수식 글자 제외, 수식 글자)."""
    width, height = page.width / HU_PER_PT, page.height / HU_PER_PT
    plain = equation = 0
    for glyph, char in zip(glyphs, rendered, strict=True):
        if glyph.rotation:  # 회전 글자는 breakage.glyph_box가 상자를 정의하지 않아 뺀다.
            continue
        box = glyph_box(glyph, char)
        if box.x0 < 0 or box.y0 < 0 or box.x1 > width or box.y1 > height:
            if glyph.font_family.upper().startswith(EQUATION_GLYPH_FONTS):
                equation += 1
            else:
                plain += 1
    return plain, equation


def reference_glyph_boxes(path: str) -> list[list[tuple[float, float, float, float]]]:
    """쪽마다 공백 아닌 정답 글자 상자(x, y, 폭, 높이 pt)."""
    with pymupdf.open(path) as document:
        return [
            [
                (x0, y0, x1 - x0, y1 - y0)
                for block in page.get_text("rawdict")["blocks"]
                for line in block.get("lines", [])
                for span in line["spans"]
                for char in span["chars"]
                if char["c"].strip()
                for x0, y0, x1, y1 in [char["bbox"]]
            ]
            for page in document
        ]


def _is_glyph_image(box, glyph_boxes) -> bool:
    x, y, w, h = box
    covered, tallest = 0.0, 0.0
    for gx, gy, gw, gh in glyph_boxes:
        ix = min(x + w, gx + gw) - max(x, gx)
        iy = min(y + h, gy + gh) - max(y, gy)
        if ix > 0 and iy > 0:
            covered += ix * iy
            tallest = max(tallest, gh)
    return covered > GLYPH_IMAGE_COVER * w * h and h <= GLYPH_IMAGE_HEIGHT * tallest


def _uncropped_box(item) -> tuple[float, float, float, float]:
    """잘라 쓴 그림은 원본 전체 상자로 되돌린다. 한글 PDF는 잘린 그림을 원본 크기 비트맵과 클립으로 찍는다."""
    x, y, w, h = (v / HU_PER_PT for v in (item.x, item.y, item.width, item.height))
    if not item.crop:
        return x, y, w, h
    left, top, right, bottom = item.crop
    if right <= left or bottom <= top:
        return x, y, w, h
    full_w, full_h = w / (right - left), h / (bottom - top)
    return x - left * full_w, y - top * full_h, full_w, full_h


def _covered_share(box, covers, page_width, page_height) -> float:
    """쪽 안에 보이는 정답 그림 영역 가운데 렌더 그림 상자로 덮인 비율(격자 표본점으로 센다)."""
    x0, y0 = max(box[0], 0.0), max(box[1], 0.0)
    x1, y1 = min(box[0] + box[2], page_width), min(box[1] + box[3], page_height)
    if x1 <= x0 or y1 <= y0:
        return 1.0
    points = [
        (x0 + (x1 - x0) * (i + 0.5) / IMAGE_GRID, y0 + (y1 - y0) * (j + 0.5) / IMAGE_GRID)
        for i in range(IMAGE_GRID)
        for j in range(IMAGE_GRID)
    ]
    inside = sum(any(cx <= px <= cx + cw and cy <= py <= cy + ch for cx, cy, cw, ch in covers) for px, py in points)
    return inside / len(points)


def _missing_images(reference_images, rendered_images, rendered_origins, page_sizes) -> tuple[list[str], int]:
    """(누락 목록, 글을 찍은 비트맵 수). 같은 쪽 렌더 그림으로 덮이지 않고 크기가 같은 렌더 그림도 없으면 누락이다."""
    by_page: dict[int, list] = collections.defaultdict(list)
    for page_index, box in rendered_images:
        by_page[page_index].append(box)
    missing = []
    text_bitmaps = 0
    for page_index, (x, y, w, h), has_reference_text in reference_images:
        width, height = page_sizes[page_index] if page_index < len(page_sizes) else (0.0, 0.0)
        if width and _covered_share((x, y, w, h), by_page[page_index], width, height) > IMAGE_COVER_RATIO:
            continue
        # 정답 글자가 없는 비트맵 안에 렌더 글자가 있으면 한글이 글을 비트맵으로 찍은 자리다(kr_156369107_189358975 1쪽).
        origins = rendered_origins.get(page_index, [])
        if not has_reference_text and any(x <= ox <= x + w and y <= oy <= y + h for ox, oy in origins):
            text_bitmaps += 1
            continue
        slack_w = max(IMAGE_SIZE_SLACK_PT, w * IMAGE_SIZE_SLACK_RATIO)
        slack_h = max(IMAGE_SIZE_SLACK_PT, h * IMAGE_SIZE_SLACK_RATIO)
        if any(abs(rw - w) <= slack_w and abs(rh - h) <= slack_h for _, (_, _, rw, rh) in rendered_images):
            continue
        missing.append(f"{page_index + 1}쪽 ({x:.0f},{y:.0f}) {w:.0f}x{h:.0f}pt")
    return missing, text_bitmaps


def _render(target):
    signal.signal(signal.SIGALRM, _on_alarm)
    signal.alarm(RENDER_TIMEOUT_SECONDS)
    try:
        document = HwpDocument.open(target.path, target.password)
        return layout_document(document, RenderOptions.from_environment())
    finally:
        signal.alarm(0)


def judge_document(target) -> dict:
    if not target.reference.exists():
        return {"status": "unchecked", "reason": "정답 PDF 없음"}
    started = time.monotonic()
    try:
        pages = _render(target)
        render_error = None
    except _Timeout:
        pages, render_error = None, f"TIMEOUT: {RENDER_TIMEOUT_SECONDS}초 넘음"
    except Exception as error:  # noqa: BLE001 - 그리기 실패는 조건 「그리기 성공」의 실패로 센다(검사불가 아님).
        pages, render_error = None, f"{type(error).__name__}: {error}"
    render_seconds = round(time.monotonic() - started, 2)
    signal.alarm(CHECK_TIMEOUT_SECONDS)
    try:
        reference_pages = pdf_pages(str(target.reference))
        reference_chars = sum(map(len, reference_pages))
        if pages is None:
            return {
                "status": "fail",
                "conditions": dict.fromkeys(CONDITIONS, None) | {"render": False},
                "reason": render_error,
                "reference_pages": len(reference_pages),
                "origin_within": 0,
                "origin_reference": reference_chars,
                "render_seconds": render_seconds,
                "seconds": round(time.monotonic() - started, 2),
            }
        return _judge_rendered(target, pages, reference_pages, render_seconds, started)
    except _Timeout:
        return {
            "status": "unchecked",
            "reason": f"채점 {CHECK_TIMEOUT_SECONDS}초 넘음",
            "render_seconds": render_seconds,
        }
    except Exception as error:  # noqa: BLE001 - 채점 코드의 실패는 그 문서만 검사불가로 센다.
        return {"status": "unchecked", "reason": f"{type(error).__name__}: {error}", "render_seconds": render_seconds}
    finally:
        signal.alarm(0)


def _judge_rendered(target, pages, reference_pages, render_seconds, started) -> dict:
    image_boxes = pdf_image_boxes(str(target.reference))
    glyph_boxes = reference_glyph_boxes(str(target.reference))
    totals = collections.Counter()
    overlap_examples: list[str] = []
    reference_images, rendered_images = [], []
    rendered_pages: list[list[PlacedChar]] = []
    page_sizes = [(page.width / HU_PER_PT, page.height / HU_PER_PT) for page in pages]
    rendered_origins: dict[int, list] = {}
    scoped_reference: list[str] = []
    for index in range(max(len(pages), len(reference_pages))):
        page = pages[index] if index < len(pages) else None
        reference_all = reference_pages[index] if index < len(reference_pages) else []
        rendered, glyphs = rendered_chars(page) if page is not None else ([], [])
        if page is not None:
            rendered_pages.append(rendered)
        # 16.3 원점 일치: 수식 글꼴·범위 밖 개체 영역의 정답 글자도 분모에 넣는다(글꼴 이름을 지워 제외를 끈다).
        # 16.3은 「가로·세로 1pt」, score_page는 원점 거리 ≤ 1pt로 판정한다. 16.3이 bench 방식을 지정해 그대로 쓴다.
        literal = score_page([PlacedChar(c.char, c.x, c.y) for c in reference_all], rendered)
        totals["origin_within"] += literal.within
        totals["origin_reference"] += literal.reference_chars
        excluded = [tuple(v / HU_PER_PT for v in box) for box in page.excluded] if page is not None else []
        bench = score_page(reference_all, rendered, excluded)
        totals["bench_within"] += bench.within
        totals["bench_reference"] += bench.reference_chars
        scoped_reference += [
            c.char for c in reference_all if not c.font.startswith(EQUATION_FONTS) and not _in(c, excluded)
        ]
        if index < len(reference_pages):
            for box in image_boxes[index]:
                if box[2] <= 0 or box[3] <= 0:
                    continue
                if _is_glyph_image(box, glyph_boxes[index]):
                    totals["glyph_images"] += 1
                else:
                    reference_images.append((index, box, any(_in(c, [box]) for c in reference_all)))
        if page is None:
            continue
        rendered_images += [(index, _uncropped_box(item)) for item in page.items if isinstance(item, Image)]
        rendered_origins[index] = [(char.x, char.y) for char in rendered]
        plain, equation = _page_overflow(page, rendered, glyphs)
        totals["overflow"] += plain
        totals["overflow_equation"] += equation
        overlaps = _page_overlaps(page, rendered, glyphs, reference_all)
        overlap_examples += overlaps.pop("examples")
        totals.update(overlaps)
        totals["textart_missing"] += len(page.missing)
    # bench order_match는 차례대로(LCS) 재현율이다. 16.3 「차례 무관」은 문서 전체 글자·숫자 다중집합의 교집합으로 구한다.
    reference_letters = collections.Counter(letters(c.char for page in reference_pages for c in page))
    rendered_letters = collections.Counter(letters(c.char for page in rendered_pages for c in page))
    reference_count = sum(reference_letters.values())
    recall = sum((reference_letters & rendered_letters).values()) / reference_count if reference_count else 1.0
    scoped = collections.Counter(letters(scoped_reference))
    scoped_count = sum(scoped.values())
    recall_scoped = sum((scoped & rendered_letters).values()) / scoped_count if scoped_count else 1.0
    order = order_match(
        [[c.char for c in page] for page in reference_pages], [[c.char for c in page] for page in rendered_pages]
    )
    missing, totals["text_bitmaps"] = _missing_images(reference_images, rendered_images, rendered_origins, page_sizes)
    conditions = {
        "render": True,
        "page_count": len(pages) == len(reference_pages),
        "recall": recall >= RECALL_MIN,
        "overflow": totals["overflow"] == 0,
        "image_missing": not missing,
        "overlap": totals["overlap"] == 0,
    }
    return {
        "status": "pass" if all(conditions.values()) else "fail",
        "conditions": conditions,
        "pages": len(pages),
        "reference_pages": len(reference_pages),
        "recall": round(recall, 5),
        "recall_letters": reference_count,
        "recall_scoped": round(recall_scoped, 5),
        "order_recall": round(order["matched"] / order["reference"], 5)
        if order["matched"] is not None and order["reference"]
        else None,
        "reference_images": len(reference_images),
        "rendered_images": len(rendered_images),
        "missing_images": missing[:5],
        "missing_image_count": len(missing),
        "overlap_examples": overlap_examples[:5],
        **{key: totals[key] for key in sorted(totals)},
        "render_seconds": render_seconds,
        "seconds": round(time.monotonic() - started, 2),
    }


def _in(char: PlacedChar, boxes) -> bool:
    return any(x <= char.x <= x + w and y <= char.y <= y + h for x, y, w, h in boxes)


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def summarize(results: dict[str, dict]) -> dict:
    statuses = collections.Counter(result["status"] for result in results.values())
    total = len(results)
    failed_by = {name: 0 for name in CONDITIONS}
    only_by = {name: 0 for name in CONDITIONS}
    for result in results.values():
        if "conditions" not in result:
            continue
        bad = [name for name, ok in result["conditions"].items() if ok is False]
        for name in bad:
            failed_by[name] += 1
        if len(bad) == 1:
            only_by[bad[0]] += 1
    judged = [r for r in results.values() if r["status"] != "unchecked"]
    within = sum(r.get("origin_within", 0) for r in judged)
    reference = sum(r.get("origin_reference", 0) for r in judged)
    bench_within = sum(r.get("bench_within", 0) for r in judged)
    bench_reference = sum(r.get("bench_reference", 0) for r in judged)
    unpaired_only = sum(
        1
        for r in results.values()
        if r["status"] == "fail"
        and r.get("overlap", 0) > 0
        and r.get("overlap", 0) == r.get("overlap_unpaired", 0)
        and all(ok for name, ok in r["conditions"].items() if name != "overlap")
    )
    area_only = sum(
        1
        for r in results.values()
        if r["status"] == "pass"
        or (
            r["status"] == "fail"
            and r.get("overlap_area", 0) == 0
            and all(ok for name, ok in r["conditions"].items() if name != "overlap")
        )
    )
    seconds = [r["render_seconds"] for r in results.values() if "render_seconds" in r]
    return {
        "documents": total,
        "pass": statuses["pass"],
        "fail": statuses["fail"],
        "unchecked": statuses["unchecked"],
        "integrity_ratio": statuses["pass"] / total if total else None,
        "failed_by_condition": failed_by,
        "failed_only_by_condition": only_by,
        "fail_only_by_unpaired_overlap": unpaired_only,
        "pass_if_overlap_by_area": area_only,
        "origin_literal": [within, reference],
        "origin_bench_scope": [bench_within, bench_reference],
        "render_seconds": {
            "median": statistics.median(seconds),
            "p95": _percentile(seconds, 0.95),
            "max": max(seconds),
            "sum": round(sum(seconds), 1),
        }
        if seconds
        else None,
    }


def write_json(path: Path, summary: dict, results: dict[str, dict]) -> None:
    lines = ["{", f' "summary": {json.dumps(summary, ensure_ascii=False)},', ' "documents": {']
    items = list(results.items())
    for k, (name, result) in enumerate(items):
        comma = "," if k < len(items) - 1 else ""
        lines.append(f"  {json.dumps(name, ensure_ascii=False)}: {json.dumps(result, ensure_ascii=False)}{comma}")
    lines += [" }", "}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--match", default="")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    chosen = targets(args.match)
    if args.limit:
        chosen = chosen[: args.limit]
    results = measure_all(chosen, args.jobs, worker=judge_document)
    # measure_all은 프로세스가 죽은 문서를 status "check-error"로 돌려준다. 16.3 셈법에서는 검사불가다.
    for result in results.values():
        if result["status"] == "check-error":
            result["status"] = "unchecked"
    summary = summarize(results)
    total = summary["documents"]
    print(f"documents: {total}  pass: {summary['pass']}  fail: {summary['fail']}  unchecked: {summary['unchecked']}")
    if total:
        print(
            f"integrity ratio (16.3, unchecked in denominator): {summary['pass']}/{total} = {summary['pass'] / total:.3%}"
        )
    print("failed documents by condition: " + json.dumps(summary["failed_by_condition"]))
    print("failed only by that condition: " + json.dumps(summary["failed_only_by_condition"]))
    print(f"failed only by overlaps with an unpaired glyph: {summary['fail_only_by_unpaired_overlap']}")
    print(f"pass count if overlap used the area-30% rule: {summary['pass_if_overlap_by_area']}/{total}")
    within, reference = summary["origin_literal"]
    if reference:
        print(
            f"glyph origin within 1pt (16.3, all non-space reference chars): {within}/{reference} = {within / reference:.3%}"
        )
    within, reference = summary["origin_bench_scope"]
    if reference:
        print(f"glyph origin within 1pt (rea-hwp bench scope): {within}/{reference} = {within / reference:.3%}")
    if summary["render_seconds"]:
        print("render seconds: " + json.dumps(summary["render_seconds"]))
    for name, result in results.items():
        if result["status"] == "unchecked" or (result.get("conditions") or {}).get("render") is False:
            print(f"{result['status']}: {name}: {result.get('reason')}")
    if args.json:
        write_json(args.json, summary, results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
