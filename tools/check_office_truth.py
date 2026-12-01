"""pptx·ODF 문서 모델 판정: docling 저장소의 공개 정답과 대조하고(truth), 실제 파일의 원문 XML 글자와 대조한다(raw).

쓰는 법: check_office_truth.py truth [--format pptx|odt|odp|ods] [--show]
         check_office_truth.py raw <폴더> [--format pptx|odt|odp|ods] [--show]
종료 코드: 0 측정 끝, 2 검사할 수 없음. 문턱 판정은 하지 않고 값만 낸다.
docling 정답은 사람이 검수한 값이 아니라 docling의 회귀 시험 기대값이다. TH-21~26의 판정이 아니다.
"""

import argparse
import collections
import difflib
import io
import json
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import jsonschema

from docengine import api
from docengine.model.serialize import to_dict
from docengine.model.traverse import invariant_problems, iter_all_elements

DATA = Path(__file__).resolve().parents[1] / "data"
TRUTH_DIRS = {
    "pptx": DATA / "pptx-judge" / "docling",
    "odt": DATA / "odf-judge" / "docling",
    "odp": DATA / "odf-judge" / "docling",
    "ods": DATA / "odf-judge" / "docling",
}
SCHEMA_PATH = Path(__file__).resolve().parents[1] / "docs" / "spec" / "canonical.schema.json"
WORD = re.compile(r"\w+")
SIDE_KINDS = frozenset({"comment", "notes"})
EXIT_UNCHECKABLE = 2


def norm(text: str | None) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def words(text: str | None) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFC", text or ""))


def subtree_text(element) -> str:
    parts = [element.text] if element.text else []
    parts += [subtree_text(child) for child in element.children]
    return " ".join(part for part in parts if part)


def flatten(elements) -> list[tuple]:
    """정본 본문을 읽는 차례의 (종류, 글, 값) 목록으로 편다. 메모와 슬라이드 노트는 본문 글이 아니어서 뺀다."""
    out: list[tuple] = []
    for element in elements:
        kind = element.kind.value
        if kind in SIDE_KINDS or kind == "chart":
            continue  # 차트 표는 docling 정답에서 그림 주석이다. chart_tables가 따로 비교한다.
        if kind == "table":
            cells = sorted(
                (c.cell.row, c.cell.col, c.cell.row_span, c.cell.col_span, norm(subtree_text(c)))
                for c in element.children
                if c.kind.value == "table_cell"
            )
            out.append(("table", "", (element.table.rows, element.table.cols, tuple(cells))))
            continue
        if kind == "heading":
            out.append(("heading", norm(element.text), element.heading.level))
        elif kind == "list_item":
            out.append(("list_item", norm(element.text), element.list_item.depth))
        elif element.text and kind != "picture":
            out.append(("text", norm(element.text), None))
        out += flatten(element.children)
    return out


def chart_tables(elements) -> list[tuple]:
    """(행, 열, 칸 글 튜플) 목록. 차트마다 하나다."""
    found: list[tuple] = []
    for element in elements:
        if element.kind.value == "chart":
            for child in element.children:
                if child.kind.value == "table":
                    cells = sorted((c.cell.row, c.cell.col, norm(subtree_text(c))) for c in child.children)
                    found.append((child.table.rows, child.table.cols, tuple(cells)))
        found += chart_tables(element.children)
    return found


def truth_chart_tables(doc: dict) -> list[tuple]:
    found: list[tuple] = []
    for picture in doc.get("pictures", []):
        meta = picture.get("meta") or {}
        tabular = meta.get("tabular_chart")
        data = (tabular or {}).get("chart_data")
        if data is None:
            continue
        cells = sorted(
            (c["start_row_offset_idx"], c["start_col_offset_idx"], norm(c["text"])) for c in data["table_cells"]
        )
        found.append((data["num_rows"], data["num_cols"], tuple(cells)))
    return found


def truth_flat(doc: dict) -> list[tuple]:
    out: list[tuple] = []

    def resolve(ref: str) -> dict:
        _, section, index = ref.split("/")
        return doc[section][int(index)]

    def walk(node: dict, list_depth: int) -> None:
        for child in node.get("children", []):
            ref = child["$ref"]
            item = resolve(ref)
            section = ref.split("/")[1]
            if item.get("content_layer", "body") != "body":
                continue
            next_depth = list_depth
            if section == "groups" and item.get("label") in ("list", "ordered_list"):
                next_depth = list_depth + 1
            if section == "texts" and item.get("text", "").strip():
                label, text = item["label"], norm(item["text"])
                if label == "title":
                    out.append(("heading", text, None))
                elif label == "section_header":
                    out.append(("heading", text, item.get("level")))
                elif label == "list_item":
                    out.append(("list_item", text, max(list_depth - 1, 0)))
                elif label != "caption":
                    out.append(("text", text, None))
            elif section == "tables":
                data = item["data"]
                cells = sorted(
                    (
                        c["start_row_offset_idx"],
                        c["start_col_offset_idx"],
                        c["row_span"],
                        c["col_span"],
                        norm(c["text"]),
                    )
                    for c in data["table_cells"]
                )
                out.append(("table", "", (data["num_rows"], data["num_cols"], tuple(cells))))
            if section != "tables":
                walk(item, next_depth)

    walk(doc.get("body", {"children": []}), 0)
    return out


def flat_words(flat: list[tuple]) -> list[str]:
    result: list[str] = []
    for kind, text, value in flat:
        if kind == "table":
            for cell in value[2]:
                result += words(cell[4])
        else:
            result += words(text)
    return result


def overlap(left: list, right: list) -> int:
    return sum((collections.Counter(left) & collections.Counter(right)).values())


def ratio(hit: int, total: int) -> float:
    return hit / total if total else 1.0


def f_score(hit: int, truth: int, actual: int) -> float:
    return 2 * hit / (truth + actual) if truth + actual else 1.0


def run_truth(fmt: str, show: bool) -> int:
    base = TRUTH_DIRS[fmt]
    sources = sorted((base / "sources").glob(f"*.{fmt}"))
    if not sources:
        print(f"검사불가: {base / 'sources'}에 {fmt} 표본이 없다")
        return EXIT_UNCHECKABLE
    totals: collections.Counter = collections.Counter()
    failed: list[str] = []
    for path in sources:
        truth = json.loads((base / "groundtruth" / f"{path.name}.json").read_text("utf-8"))
        try:
            canonical = api.parse(path.read_bytes(), path.name)
        except Exception as error:  # noqa: BLE001
            failed.append(f"{path.name}: {type(error).__name__}: {str(error)[:160]}")
            continue
        totals["invariant_problems"] += len(invariant_problems(canonical))
        want, got = truth_flat(truth), flatten(canonical.document.body)
        want_words, got_words = flat_words(want), flat_words(got)
        hit = overlap(want_words, got_words)
        same = sum(
            block.size
            for block in difflib.SequenceMatcher(None, want_words, got_words, autojunk=False).get_matching_blocks()
        )
        order_total = max(len(want_words), len(got_words))
        totals.update(
            word_hit=hit,
            word_total=len(want_words),
            word_extra=len(got_words) - hit,
            order_hit=same,
            order_total=order_total,
        )
        for kind, key in (("heading", "h"), ("list_item", "l")):
            want_items, got_items = [t for k, t, _ in want if k == kind], [t for k, t, _ in got if k == kind]
            totals.update(
                {
                    f"{key}_hit": overlap(want_items, got_items),
                    f"{key}_truth": len(want_items),
                    f"{key}_actual": len(got_items),
                }
            )
        depth_by_text = collections.defaultdict(list)
        for kind, text, value in got:
            if kind == "list_item":
                depth_by_text[text].append(value)
        for kind, text, value in want:
            if kind == "list_item" and depth_by_text.get(text):
                totals["d_total"] += 1
                totals["d_hit"] += depth_by_text[text].pop(0) == value
        want_tables = [v for k, _, v in want if k == "table"]
        got_tables = [v for k, _, v in got if k == "table"]
        totals["t_truth"] += len(want_tables)
        totals["t_actual"] += len(got_tables)
        for index, table in enumerate(want_tables):
            actual = got_tables[index] if index < len(got_tables) else None
            spots = {c[:2] for c in table[2]}
            cells = [c for c in actual[2] if c[:2] in spots or c[4]] if actual else []
            shape_same = bool(actual) and (actual[0], actual[1], [c[:4] for c in cells]) == (
                table[0],
                table[1],
                [c[:4] for c in table[2]],
            )
            totals["t_shape"] += shape_same
            totals["c_truth"] += len(table[2])
            totals["c_hit"] += overlap(list(table[2]), cells)
        want_charts, got_charts = truth_chart_tables(truth), chart_tables(canonical.document.body)
        totals.update(
            chart_truth=len(want_charts), chart_actual=len(got_charts), chart_same=overlap(want_charts, got_charts)
        )
        side = " ".join(
            norm(subtree_text(e)) for e in iter_all_elements(canonical.document) if e.kind.value in SIDE_KINDS
        )
        for text in truth["texts"]:
            if text.get("content_layer") == "notes" and text["text"].strip():
                body = norm(text["text"].split("]: ", 1)[-1])
                totals["n_total"] += 1
                totals["n_hit"] += body in side
        furniture = " ".join(norm(subtree_text(e)) for e in canonical.document.furniture)
        for text in truth["texts"]:
            if text.get("content_layer") == "furniture" and text["text"].strip():
                totals["f_total"] += 1
                totals["f_hit"] += norm(text["text"]) in furniture
        if show:
            missing = collections.Counter(want_words) - collections.Counter(got_words)
            extra = collections.Counter(got_words) - collections.Counter(want_words)
            print(
                f"{path.name}: 단어 {ratio(hit, len(want_words)):.3f} 없는 단어 {list(missing.elements())[:12]} 더 있는 단어 {list(extra.elements())[:12]}"
            )
            print(
                f"  제목 정답 {[t[:30] for k, t, _ in want if k == 'heading'][:6]} 측정 {[t[:30] for k, t, _ in got if k == 'heading'][:6]}"
            )
            print(
                f"  목록 {sum(k == 'list_item' for k, _, _ in got)}/{sum(k == 'list_item' for k, _, _ in want)} 표 {len(got_tables)}/{len(want_tables)}"
            )
    print(f"문서 {len(sources)}건, 파싱 실패 {len(failed)}건, 불변식 문제 {totals['invariant_problems']}건")
    print(
        f"단어 회수율 {ratio(totals['word_hit'], totals['word_total']):.4f} (정답 {totals['word_total']}, 정답에 없는 단어 {totals['word_extra']})"
    )
    print(f"단어 차례 {ratio(totals['order_hit'], totals['order_total']):.4f}")
    print(
        f"제목 F1 {f_score(totals['h_hit'], totals['h_truth'], totals['h_actual']):.4f} (정답 {totals['h_truth']}, 측정 {totals['h_actual']})"
    )
    print(
        f"목록 항목 F1 {f_score(totals['l_hit'], totals['l_truth'], totals['l_actual']):.4f} (정답 {totals['l_truth']}, 측정 {totals['l_actual']}), 깊이 일치 {ratio(totals['d_hit'], totals['d_total']):.4f}"
    )
    print(
        f"표 구조 일치 {ratio(totals['t_shape'], totals['t_truth']):.4f} (정답 {totals['t_truth']}, 측정 {totals['t_actual']}), 칸 일치 {ratio(totals['c_hit'], totals['c_truth']):.4f}"
    )
    print(f"차트 표 일치 {totals['chart_same']}/{totals['chart_truth']} (측정 {totals['chart_actual']})")
    print(
        f"노트·메모 회수율 {ratio(totals['n_hit'], totals['n_total']):.4f} (정답 {totals['n_total']}), 부수 글 회수율 {ratio(totals['f_hit'], totals['f_total']):.4f} (정답 {totals['f_total']})"
    )
    for line in failed:
        print("파싱 실패:", line)
    return 0


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _raw_words(node, stop: frozenset[str], text_tags: frozenset[str] | None) -> list[str]:
    """text_tags가 None이면 요소의 글과 꼬리 글을 모두 잇는다(ODF의 섞인 내용). 문단·제목 경계에서만 단어를 끊어 span으로 나뉜 단어를 하나로 센다."""
    pieces: list[str] = []
    found: list[str] = []

    def flush() -> None:
        found.extend(words("".join(pieces)))
        pieces.clear()

    def walk(current) -> None:
        name = _local(current.tag)
        if name in stop:
            return
        is_block = name in ("p", "h", "t")
        if is_block:
            flush()
        if (text_tags is None or name in text_tags) and current.text:
            pieces.append(current.text)
        for child in current:
            walk(child)
            if text_tags is None and child.tail:
                pieces.append(child.tail)
        if is_block:
            flush()

    walk(node)
    flush()
    return found


def raw_counts(data: bytes, fmt: str) -> list[str]:
    """원문 XML에서 본문 글 단어를 센다. 엔진과 다른 길(ElementTree)로 세어 엔진 결함을 잡는다."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if fmt == "pptx":
            parts = [n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            result: list[str] = []
            for part in parts:
                result += _raw_words(ET.fromstring(archive.read(part)), frozenset({"Fallback"}), frozenset({"t"}))
            return result
        root = ET.fromstring(archive.read("content.xml"))
    body = next(child for child in root if _local(child.tag) == "body")
    # 도형 이름·설명과 숨은 추적 삭제, 조합 글은 화면 글이 아니다.
    skipped = frozenset(
        {
            "binary-data",
            "note-citation",
            "tracked-changes",
            "annotation",
            "forms",
            "scripts",
            "database-ranges",
            "named-expressions",
            "sequence-decls",
            "user-field-decls",
            "calculation-settings",
            "content-validations",
        }
    )
    return _raw_words(body, skipped, None)


def run_raw(folder: Path, fmt: str, show: bool) -> int:
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text("utf-8")))
    schema_bad = 0
    paths = sorted(p for p in folder.rglob(f"*.{fmt}") if p.is_file())
    if not paths:
        print(f"검사불가: {folder}에 {fmt} 표본이 없다")
        return EXIT_UNCHECKABLE
    passed = failed = uncheckable = 0
    lows: list[str] = []
    errors: collections.Counter = collections.Counter()
    slowest = 0.0
    invariant = 0
    for path in paths:
        data = path.read_bytes()
        try:
            want = raw_counts(data, fmt)
        except Exception as error:  # noqa: BLE001
            uncheckable += 1
            errors[f"원문 읽기 {type(error).__name__}"] += 1
            continue
        started = time.monotonic()
        try:
            canonical = api.parse(data, path.name)
        except Exception as error:  # noqa: BLE001
            code = getattr(error, "code", type(error).__name__)
            errors[str(code)] += 1
            if show:
                print("오류", path.name, str(error)[:160])
            failed += 1
            continue
        slowest = max(slowest, time.monotonic() - started)
        invariant += len(invariant_problems(canonical))
        schema_bad += next(validator.iter_errors(to_dict(canonical)), None) is not None
        got: list[str] = []
        for element in iter_all_elements(canonical.document):
            got += words(element.text)
        if canonical.grids:
            for sheet in canonical.grids:
                for cell in sheet.cells:
                    got += words(cell.display)
        recall = ratio(overlap(want, got), len(want))
        if recall >= 0.995:
            passed += 1
        else:
            failed += 1
            missing = collections.Counter(want) - collections.Counter(got)
            lows.append(
                f"{path.name}: 회수율 {recall:.4f} (원문 {len(want)}) 없는 단어 {list(missing.elements())[:10]}"
            )
    print(
        f"문서 {len(paths)}건: 통과 {passed}, 실패 {failed}, 검사불가 {uncheckable}. 오류 {dict(errors)}, 불변식 문제 {invariant}건, 스키마 위반 {schema_bad}건, 가장 느린 문서 {slowest:.2f}초"
    )
    for line in lows[:40]:
        print(line)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("truth", "raw"))
    parser.add_argument("folder", nargs="?")
    parser.add_argument("--format", default="pptx", choices=("pptx", "odt", "odp", "ods"))
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    if args.mode == "truth":
        return run_truth(args.format, args.show)
    if args.folder is None:
        print("검사불가: raw에는 폴더가 필요하다")
        return EXIT_UNCHECKABLE
    return run_raw(Path(args.folder), args.format, args.show)


if __name__ == "__main__":
    sys.exit(main())
