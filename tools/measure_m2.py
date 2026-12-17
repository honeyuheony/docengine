"""M2 PDF·이미지 지표를 공개 정답으로 잰다. 판정이 아니라 대리 측정이다.

K·R 묶음이 없어 TH-21~27의 정식 판정은 할 수 없다. 여기 값은 다음 대리 값이다.
- odl: opendataloader-bench(커밋 7af1d8f) 평가기와 정답 md 200건. TH-31의 앞부분은 이 값이 정식이다.
- text-loss: 문서 모델 글과 PDFium이 읽은 쪽 글을 글자 단위로 맞댄다(16.3절 글 손실률의 정의).
- omnidoc: OmniDocBench 쪽 그림을 image 엔진으로 읽어 md를 쓴다. 채점은 tools/m0/omnidocbench_eval.sh로 한다.
- scan-tables: H1 정답 PDF 첫 쪽을 그림으로 그려 읽고 hwp 표와 대조한다. 스캔 흉내이다.

사용: measure_m2.py odl|text-loss|omnidoc|scan-tables --out <폴더>
"""

from __future__ import annotations

import argparse
import collections
import csv
import html
import json
import os
import re
import statistics
import subprocess
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
ODL = REPO / "data/odl-bench"
ODB = REPO / "data/omnidocbench-data"
OCR_MODELS = REPO / "data/models/ocr"
MANIFEST = REPO / "corpus/manifest/h1.csv"
#: 전체 채점 시간을 줄이려는 표본 조건. night-b06 판정기와 같은 값이다.
H1_MAX_BYTES = 1_500_000
TEXT_LOSS_LIMIT = 0.005
SCAN_SAMPLE = 80
_DROPPED_GLYPHS = re.compile(r"글자 (\d+)개를 쪽 모델에서 뺐다")


def norm_cell(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def text_of(element: Any) -> str:
    parts = [element.text or "", *(text_of(child) for child in element.children)]
    return " ".join(part for part in parts if part)


def table_html(table: Any) -> str:
    rows: dict[int, list[Any]] = {}
    for cell in table.children:
        rows.setdefault(cell.cell.row, []).append(cell)
    out = ["<table>"]
    for row in sorted(rows):
        out.append("<tr>")
        for cell in sorted(rows[row], key=lambda found: found.cell.col):
            info = cell.cell
            spans = (f' rowspan="{info.row_span}"' if info.row_span > 1 else "") + (
                f' colspan="{info.col_span}"' if info.col_span > 1 else ""
            )
            out.append(f"<td{spans}>{html.escape(norm_cell(text_of(cell)))}</td>")
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def markdown(canonical: Any) -> str:
    """제품의 to_markdown(REQ-PAR)이 아직 없어 night-c06 판정기와 같은 md를 쓴다."""
    from docengine.model import Kind

    blocks = []
    for element in canonical.document.body:
        if element.kind is Kind.TABLE:
            blocks.append(table_html(element))
        elif element.kind is Kind.PICTURE:
            # 제품 to_markdown처럼 그림의 자식을 차례대로 낸다. 자식 표를 버리면 그림 속 표가 채점에서 빠진다.
            blocks.extend(
                table_html(child) if child.kind is Kind.TABLE else child.text
                for child in element.children
                if child.kind is Kind.TABLE or child.text
            )
        elif text := (element.text or "").strip():
            blocks.append(f"{'#' * element.heading.level} {text}" if element.heading else text)
    return "\n\n".join(blocks)


def _score_in_odl_venv(prediction: Path) -> int:
    sys.path.insert(0, str(ODL / "src"))
    from evaluator import _evaluate_single_document as evaluate

    truths = sorted((ODL / "ground-truth/markdown").glob("*.md"))
    rows = [evaluate(truth.stem, truth, prediction / truth.name) for truth in truths]
    means = {
        key: statistics.mean(values)
        for key in ("overall", "nid", "nid_s", "teds", "teds_s", "mhs")
        if (values := [getattr(row, key) for row in rows if getattr(row, key) is not None])
    }
    print(
        json.dumps(
            {
                **means,
                "documents": len(rows),
                "missing": sum(not row.prediction_available for row in rows),
                "teds_documents": sum(row.teds is not None for row in rows),
                "doc_teds": {row.document_id: row.teds for row in rows if row.teds is not None},
                "doc_nid": {row.document_id: row.nid for row in rows},
                "doc_mhs": {row.document_id: row.mhs for row in rows if row.mhs is not None},
            }
        )
    )
    return 0


def _heading_key(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def heading_f1(canonicals: dict[str, Any]) -> dict[str, float | int]:
    """정답 md의 # 줄과 제목 요소의 글이 같은 개수로 F1을 낸다. 등급은 보지 않는다."""
    truth_total = found_total = same_total = 0
    for name, canonical in canonicals.items():
        lines = (ODL / "ground-truth/markdown" / f"{name}.md").read_text(encoding="utf-8").splitlines()
        truth = collections.Counter(_heading_key(line.lstrip("#")) for line in lines if re.match(r"#{1,6}\s", line))
        found = collections.Counter(_heading_key(e.text or "") for e in canonical.document.body if e.heading)
        truth_total += sum(truth.values())
        found_total += sum(found.values())
        same_total += sum((truth & found).values())
    precision = same_total / found_total if found_total else 0.0
    recall = same_total / truth_total if truth_total else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "truth": truth_total,
        "found": found_total,
        "same": same_total,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def measure_odl(out: Path) -> dict[str, Any]:
    """DOCENGINE_OCR_MODEL_DIR을 주면 그림 속 글까지 읽은 값을 잰다."""
    from docengine.engines.pdf.engine import convert

    started = time.monotonic()
    canonicals = {path.stem: convert(path.read_bytes()).canonical for path in sorted((ODL / "pdfs").glob("*.pdf"))}
    seconds = time.monotonic() - started
    prediction = out / "odl-pred"
    prediction.mkdir(parents=True, exist_ok=True)
    for name, canonical in canonicals.items():
        (prediction / f"{name}.md").write_text(markdown(canonical), encoding="utf-8")
    done = subprocess.run(
        [str(ODL / ".venv/bin/python"), str(Path(__file__).resolve()), "_score", "--out", str(prediction)],
        capture_output=True,
        text=True,
        timeout=1200,
        check=True,
    )
    scores = json.loads(done.stdout.splitlines()[-1])
    return {**scores, "convert_seconds": round(seconds, 1), "heading": heading_f1(canonicals)}


def _chars(text: str) -> collections.Counter[str]:
    return collections.Counter(
        char for char in unicodedata.normalize("NFKC", text) if not char.isspace() and char != "￾"
    )


def _model_text(canonical: Any) -> str:
    document = canonical.document
    return " ".join(text_of(element) for element in (*document.body, *document.furniture))


def document_text_loss(data: bytes) -> dict[str, Any]:
    import pypdfium2  # type: ignore[import-untyped]

    from docengine.engines.pdf.engine import convert

    canonical = convert(data).canonical
    document = pypdfium2.PdfDocument(data)
    try:
        raw_parts = []
        for index in range(len(document)):
            page = document[index]
            text_page = page.get_textpage()
            raw_parts.append(text_page.get_text_range())
            text_page.close()
            page.close()
    finally:
        document.close()
    raw = _chars("".join(raw_parts))
    model = _chars(_model_text(canonical))
    # 쪽 밖·보이지 않는 글자는 그려지지 않고 경고로 남는다. ODL 정답 md에도 없다(01030000000027에서 확인함).
    declared = sum(
        int(found.group(1)) for warning in canonical.warnings if (found := _DROPPED_GLYPHS.search(warning.message))
    )
    lost = raw - model
    total = max(sum(raw.values()) - declared, 0)
    lost_chars = max(sum(lost.values()) - declared, 0)
    return {
        "raw_chars": total,
        "declared_dropped": declared,
        "lost_chars": lost_chars,
        "loss": lost_chars / total if total else None,
        "top_lost": lost.most_common(8),
    }


def h1_corpus() -> Path:
    corpus = os.environ.get("REA_HWP_CORPUS")
    if not corpus:
        raise SystemExit("REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다")
    return Path(corpus)


def _h1_pdfs() -> list[tuple[str, Path]]:
    h1 = h1_corpus()
    with MANIFEST.open(encoding="utf-8", newline="") as stream:
        paths = [(row["doc_id"], h1 / row["truth_location"]) for row in csv.DictReader(stream) if row["truth_location"]]
    return [(doc, path) for doc, path in paths if path.exists() and path.stat().st_size < H1_MAX_BYTES]


def measure_text_loss(out: Path) -> dict[str, Any]:
    groups = {
        "odl": [(path.stem, path) for path in sorted((ODL / "pdfs").glob("*.pdf"))],
        "h1": _h1_pdfs(),
    }
    report: dict[str, Any] = {}
    for label, documents in groups.items():
        rows: dict[str, Any] = {}
        unreadable = 0
        for name, path in documents:
            try:
                rows[name] = document_text_loss(path.read_bytes())
            except Exception as error:  # noqa: BLE001  # 측정 도구: 읽지 못한 문서는 검사불가로 세고 값으로 남긴다.
                unreadable += 1
                rows[name] = {"error": repr(error)[:200]}
        measured = {name: row for name, row in rows.items() if row.get("loss") is not None}
        over = {name: row for name, row in measured.items() if row["loss"] > TEXT_LOSS_LIMIT}
        worst = sorted(over.items(), key=lambda item: -item[1]["loss"])[:15]
        report[label] = {
            "documents": len(documents),
            "unreadable": unreadable,
            "no_text_layer": len(rows) - len(measured) - unreadable,
            "measured": len(measured),
            "over_limit": len(over),
            "pass_ratio": 1 - len(over) / len(measured) if measured else None,
            "mean_loss": statistics.mean(row["loss"] for row in measured.values()) if measured else None,
            "worst": [(name, round(row["loss"], 4), row["top_lost"]) for name, row in worst],
        }
        (out / f"text-loss-{label}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return report


def measure_omnidoc(out: Path, sample: Path) -> dict[str, Any]:
    """OCR 쪽 그림 md를 쓴다. 시간이 오래 걸리므로 있는 md는 건너뛴다. 수식 인식이 없어 수식은 쓰지 않는다."""
    from docengine import api

    os.environ.setdefault("DOCENGINE_OCR_MODEL_DIR", str(OCR_MODELS))
    prediction = out / "odb-pred"
    prediction.mkdir(parents=True, exist_ok=True)
    seconds: list[float] = []
    failed: dict[str, str] = {}
    for image_name in sample.read_text(encoding="utf-8").splitlines():
        target = prediction / f"{Path(image_name).stem}.md"
        if target.exists():
            continue
        started = time.monotonic()
        try:
            canonical = api.parse(ODB / "images" / image_name)
        except Exception as error:  # noqa: BLE001  # 측정 도구: 실패한 쪽은 검사불가로 세고 값으로 남긴다.
            failed[image_name] = repr(error)[:200]
            continue
        target.write_text(markdown(canonical), encoding="utf-8")
        seconds.append(time.monotonic() - started)
    return {
        "written": len(list(prediction.glob("*.md"))),
        "failed": failed,
        "median_seconds": statistics.median(seconds) if seconds else None,
    }


def _tables_of(body: Any) -> list[Any]:
    from docengine.model import Kind

    found = []
    for element in body:
        if element.kind is Kind.TABLE:
            found.append(element)
        else:
            found.extend(_tables_of(element.children))
    return found


def _pages_of(element: Any) -> set[int]:
    pages = {anchor.page for anchor in element.anchors}
    for child in element.children:
        pages |= _pages_of(child)
    return pages


def measure_scan_tables(out: Path) -> dict[str, Any]:
    """H1 정답 PDF 첫 쪽을 300dpi로 그려 그림 경로로 읽고, 그 쪽의 hwp 표와 행·열 수를 대조한다. 스캔 흉내이지 실제 스캔이 아니다."""
    import pymupdf

    from docengine import api

    os.environ.setdefault("DOCENGINE_OCR_MODEL_DIR", str(OCR_MODELS))
    h1 = h1_corpus()
    with MANIFEST.open(encoding="utf-8", newline="") as stream:
        rows = sorted(csv.DictReader(stream), key=lambda row: row["sha256"])
    rows = [row for row in rows if row["truth_location"] and int(row["bytes"]) < H1_MAX_BYTES][:SCAN_SAMPLE]
    docs = unreadable = wanted_total = found_total = same_shape = false_table_pages = 0
    for index, row in enumerate(rows):
        try:
            truth = api.parse(h1 / row["location"])
            reference = pymupdf.open(h1 / row["truth_location"])
            image = out / f"scan-{index}.png"
            reference[0].get_pixmap(dpi=300).save(image)
            read = api.parse(image)
        except Exception as error:  # noqa: BLE001  # 측정 도구: 읽지 못한 문서는 검사불가로 센다.
            unreadable += 1
            print(f"읽지 못함 {row['location'][-40:]}: {str(error)[:80]}", file=sys.stderr)
            continue
        finally:
            (out / f"scan-{index}.png").unlink(missing_ok=True)
        docs += 1
        wanted = collections.Counter(
            (table.table.rows, table.table.cols)
            for table in _tables_of(truth.document.body)
            if 1 in _pages_of(table) and table.table.cols >= 2
        )
        found = collections.Counter((table.table.rows, table.table.cols) for table in _tables_of(read.document.body))
        wanted_total += sum(wanted.values())
        found_total += sum(found.values())
        same_shape += sum((wanted & found).values())
        false_table_pages += bool(found) and not wanted
    return {
        "documents": docs,
        "unreadable": unreadable,
        "hwp_tables_on_first_page": wanted_total,
        "read_tables": found_total,
        "same_shape": same_shape,
        "recall": same_shape / wanted_total if wanted_total else None,
        "precision": same_shape / found_total if found_total else None,
        "false_table_pages": false_table_pages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["odl", "text-loss", "omnidoc", "scan-tables", "_score"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sample", type=Path, help="omnidoc: omnidocbench_sample.py가 만든 images.txt")
    args = parser.parse_args()
    if args.what == "_score":
        return _score_in_odl_venv(args.out)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.what == "odl":
        report = measure_odl(args.out)
    elif args.what == "text-loss":
        report = measure_text_loss(args.out)
    elif args.what == "scan-tables":
        report = measure_scan_tables(args.out)
    else:
        report = measure_omnidoc(args.out, args.sample)
    (args.out / f"{args.what}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    summary = {key: value for key, value in report.items() if not key.startswith("doc_")}
    print(json.dumps(summary, ensure_ascii=False)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
