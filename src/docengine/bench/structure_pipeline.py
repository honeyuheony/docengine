"""파싱 품질 묶음(truth_kind structure_gold)을 채점한다: 문서마다 structure_runner로 예측 블록을 만들고 정답과 맞댄다.

결과: out/report.json(형식별 PQ 값과 틀린 원인 집계), out/documents.csv, out/documents/<key>.json, out/predictions/<key>.json.
"""

from __future__ import annotations

import concurrent.futures
import csv
import hashlib
import json
import multiprocessing
import os
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from docengine.bench.corpus import REPO_ROOT, CorpusDocument, load_manifest
from docengine.bench.docengine_adapter import DEFAULT_SOFFICE_COMMAND
from docengine.bench.structure import (
    Block,
    blocks_from_json,
    heading_score,
    ordered_letter_recall,
    reading_order,
    table_score,
    text_key,
)

TRUTH_KIND = "structure_gold"
#: 문서 하나의 파싱 상한. 검증 안 됨: o-office에서 가장 오래 걸린 docx(1,867쪽)가 조판 포함 213초였던 것에 여유를 둔 값.
PARSE_TIMEOUT_SECONDS = 900
#: 문서별 결과 파일에 남길 예시 수(틀린 제목·표 등).
EXAMPLES = 30
#: 정답 표 목표(docs/spec/requirements.yaml). 이 묶음은 대리 측정이라 판정하지 않고 나란히 적기만 한다.
REFERENCE_TARGETS = {
    "PQ-01": "TH-23 제목 F1: pdf ≥ 0.80 / hwp5·hwpx·docx 등 ≥ 0.90",
    "PQ-03": "TH-26 표 구조: pdf ≥ 0.85 / hwp5·hwpx·docx·xlsx ≥ 0.90(TEDS 기준이라 칸 일치와 수치가 다르다)",
    "PQ-05": "TH-22 읽는 차례: pdf·image ≥ 0.90 / 그 밖 ≥ 0.95",
}


def is_structure_manifest(manifest: Path) -> bool:
    with manifest.open(encoding="utf-8", newline="") as stream:
        first = next(csv.DictReader(stream), None)
    return first is not None and first.get("truth_kind") == TRUTH_KIND


def result_key(doc_id: str) -> str:
    return hashlib.sha256(doc_id.encode("utf-8")).hexdigest()[:20]


def _predict(document: CorpusDocument, output: Path) -> dict[str, Any]:
    command = [sys.executable, "-B", "-m", "docengine.bench.structure_runner", str(document.path), str(output)]
    soffice = os.environ.get("DOCENGINE_SOFFICE_COMMAND") or DEFAULT_SOFFICE_COMMAND
    environment = os.environ | {"PYTHONDONTWRITEBYTECODE": "1", "DOCENGINE_SOFFICE_COMMAND": soffice}
    started = time.monotonic()
    output.unlink(missing_ok=True)
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=PARSE_TIMEOUT_SECONDS, env=environment, check=False
        )
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": f"TIMEOUT: {PARSE_TIMEOUT_SECONDS}초 넘음", "seconds": _since(started)}
    if completed.returncode != 0 or not output.exists():
        tail = (completed.stderr or completed.stdout).strip().splitlines()[-1:] or [""]
        return {"status": "error", "error": f"ENGINE_CRASH: 종료 코드 {completed.returncode}: {tail[0]}"}
    record: dict[str, Any] = json.loads(output.read_text(encoding="utf-8"))
    return record


def _since(started: float) -> float:
    return round(time.monotonic() - started, 3)


def _causes(gold: Sequence[Block], found: Sequence[Block], scores: dict[str, Any]) -> Counter[str]:
    """틀린 원인을 종류별로 센다. 종류 이름은 docs/spec/parse-quality.md 「틀린 원인」."""
    causes: Counter[str] = Counter()
    found_paragraphs = Counter(text_key(b.text) for b in found if b.kind == "paragraph")
    gold_paragraphs = Counter(text_key(b.text) for b in gold if b.kind == "paragraph")
    for text in scores["heading"]["missed"]:
        causes["heading_as_paragraph" if found_paragraphs[text_key(text)] else "heading_missing"] += 1
    for text in scores["heading"]["extra"]:
        causes["paragraph_as_heading" if gold_paragraphs[text_key(text)] else "heading_extra"] += 1
    causes["heading_wrong_level"] += len(scores["heading"]["wrong_level"])
    table = scores["table"]
    causes["table_missing"] += table["gold"] - len(table["pairs"])
    causes["table_extra"] += table["found"] - len(table["pairs"])
    for pair in table["pairs"]:
        if pair["structure"] < 1:
            causes["table_structure"] += 1
        elif pair["content"] < 1:
            causes["table_cell_text"] += 1
    letters = scores["letters"]
    causes["letters_lost"] += letters["total"] - letters["hit"]
    order = scores["order"]
    causes["order_out_of_place"] += order["located"] - order["in_order"]
    return +causes


def score_blocks(gold: Sequence[Block], found: Sequence[Block]) -> dict[str, Any]:
    heads = heading_score(gold, found)
    tables = table_score(gold, found)
    hit, total = ordered_letter_recall(gold, found)
    order = reading_order(gold, found)
    return {
        "heading": {
            "gold": heads.gold,
            "found": heads.found,
            "text_hit": heads.text_hit,
            "level_hit": heads.level_hit,
            "missed": heads.missed,
            "extra": heads.extra,
            "wrong_level": [list(item) for item in heads.wrong_level],
        },
        "table": {
            "gold": tables.gold,
            "found": tables.found,
            "slots": tables.slots,
            "content_sum": tables.content_sum,
            "structure_sum": tables.structure_sum,
            "pairs": [vars(pair) for pair in tables.pairs],
        },
        "letters": {"hit": hit, "total": total},
        "order": {"eligible": order.eligible, "located": order.located, "in_order": order.in_order},
    }


def score_document(document: CorpusDocument, out: Path) -> dict[str, Any]:
    """문서 하나를 채점해 out/documents/<key>.json을 쓰고 요약 행을 돌려준다."""
    key = result_key(document.doc_id)
    row: dict[str, Any] = {"doc_id": document.doc_id, "format": document.format, "key": key}
    if not document.path.is_file() or not document.reference.is_file():
        return row | {"status": "unchecked", "reason": "문서나 정답 파일이 없다"}
    truth = json.loads(document.reference.read_text(encoding="utf-8"))
    if truth["source"]["sha256"] != document.sha256:
        return row | {"status": "unchecked", "reason": "정답을 만든 문서와 목록의 SHA-256이 다르다"}
    gold = blocks_from_json(truth["blocks"])
    prediction = _predict(document, out / "predictions" / f"{key}.json")
    found = blocks_from_json(prediction.get("blocks", []))
    scores = score_blocks(gold, found)
    causes = _causes(gold, found, scores)
    status = "scored" if prediction["status"] == "ok" else "error"
    detail = row | {
        "status": status,
        "error": prediction.get("error"),
        "seconds": prediction.get("seconds"),
        "warnings": prediction.get("warnings", []),
        "gold_notes": truth.get("notes", {}),
        "scores": _trimmed(scores),
        "causes": dict(causes),
    }
    (out / "documents").mkdir(parents=True, exist_ok=True)
    (out / "documents" / f"{key}.json").write_text(json.dumps(detail, ensure_ascii=False, indent=1), encoding="utf-8")
    return row | {
        "status": status,
        "error": prediction.get("error"),
        "seconds": prediction.get("seconds"),
        "heading": {name: scores["heading"][name] for name in ("gold", "found", "text_hit", "level_hit")},
        "table": {name: scores["table"][name] for name in ("gold", "found", "slots", "content_sum", "structure_sum")},
        "letters": scores["letters"],
        "order": scores["order"],
        "causes": dict(causes),
    }


def _trimmed(scores: dict[str, Any]) -> dict[str, Any]:
    trimmed: dict[str, Any] = json.loads(json.dumps(scores))
    for name in ("missed", "extra", "wrong_level"):
        trimmed["heading"][name] = trimmed["heading"][name][:EXAMPLES]
    return trimmed


def _ratio(hit: float, total: float) -> float | None:
    return round(hit / total, 6) if total else None


def _f1(hit: float, gold: int, found: int) -> float | None:
    return round(2 * hit / (gold + found), 6) if gold + found else None


def summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """형식별 PQ 값. 엔진이 실패한 문서(error)는 맞은 수 0으로 분모에 넣고, 채점하지 못한 문서는 뺀다."""
    formats: dict[str, Any] = {}
    for fmt in sorted({row["format"] for row in rows}):
        chosen = [row for row in rows if row["format"] == fmt]
        scored = [row for row in chosen if row["status"] in ("scored", "error")]
        heading = Counter[str]()
        table = Counter[str]()
        letters = Counter[str]()
        order = Counter[str]()
        causes = Counter[str]()
        for row in scored:
            heading.update(row["heading"])
            table.update(row["table"])
            letters.update(row["letters"])
            order.update(row["order"])
            causes.update(row["causes"])
        formats[fmt] = {
            "documents": len(chosen),
            "scored": sum(row["status"] == "scored" for row in chosen),
            "error": sum(row["status"] == "error" for row in chosen),
            "unchecked": sum(row["status"] == "unchecked" for row in chosen),
            "PQ-01": {"value": _f1(heading["text_hit"], heading["gold"], heading["found"]), **heading},
            "PQ-02": {"value": _f1(heading["level_hit"], heading["gold"], heading["found"])},
            "PQ-03": {"value": _ratio(table["content_sum"], table["slots"]), **table},
            "PQ-03s": {"value": _ratio(table["structure_sum"], table["slots"])},
            "PQ-04": {"value": _ratio(letters["hit"], letters["total"]), **letters},
            "PQ-05": {"value": _ratio(order["in_order"], order["located"]), **order},
            "causes": dict(causes.most_common()),
        }
    return formats


#: 한 형식 안에서 출처가 달라 따로 보는 묶음: 문서 id 앞부분 → 묶음 이름. 이미지는 영어(ODL)와 한국어(한컴 PDF) 쪽이다.
SOURCE_GROUPS = {"parse-gold:image/odl-": "image:odl", "parse-gold:image/ko-": "image:ko"}


def summarize_groups(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """SOURCE_GROUPS 묶음별 PQ 값. 묶음에 들지 않는 문서는 형식별 값(summarize)에만 있다."""
    grouped = [
        row | {"format": group}
        for row in rows
        for prefix, group in SOURCE_GROUPS.items()
        if str(row.get("doc_id", "")).startswith(prefix)
    ]
    return summarize(grouped)


def _score_all(chosen: Sequence[CorpusDocument], out: Path, jobs: int) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    context = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=max(jobs, 1), mp_context=context) as pool:
        futures = {pool.submit(score_document, document, out): document for document in chosen}
        for future in concurrent.futures.as_completed(futures):
            document = futures[future]
            try:
                rows[document.doc_id] = future.result()
            except Exception as error:  # noqa: BLE001 - 채점이 실패한 문서도 빼지 않고 검사불가로 남긴다(REQ-QA-004).
                rows[document.doc_id] = {
                    "doc_id": document.doc_id,
                    "format": document.format,
                    "status": "unchecked",
                    "reason": f"채점 실패: {type(error).__name__}: {error}",
                }
    return [rows[document.doc_id] for document in chosen]


def _write_csv(rows: Sequence[dict[str, Any]], path: Path) -> None:
    fields = [
        "doc_id",
        "format",
        "status",
        "heading_gold",
        "heading_found",
        "heading_text_hit",
        "heading_level_hit",
        "table_slots",
        "table_content_sum",
        "table_structure_sum",
        "letters_hit",
        "letters_total",
        "order_located",
        "order_in_order",
        "causes",
        "key",
        "error",
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            flat = {name: row.get(name, "") for name in ("doc_id", "format", "status", "key", "error")}
            if "heading" in row:
                flat |= {f"heading_{name}": row["heading"][name] for name in ("gold", "found", "text_hit", "level_hit")}
                flat |= {
                    f"table_{name}": round(row["table"][name], 6) for name in ("slots", "content_sum", "structure_sum")
                }
                flat |= {f"letters_{name}": row["letters"][name] for name in ("hit", "total")}
                flat |= {f"order_{name}": row["order"][name] for name in ("located", "in_order")}
                flat["causes"] = " ".join(f"{name}={count}" for name, count in sorted(row["causes"].items()))
            else:
                flat["error"] = row.get("reason", "")
            writer.writerow(flat)


def _source_state() -> dict[str, Any]:
    """채점한 코드의 커밋과 src 아래 커밋하지 않은 변경 여부. git이 없으면 그 출력을 그대로 남긴다."""
    head = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False
    )
    status = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "status", "--porcelain", "--", "src"], capture_output=True, text=True, check=False
    )
    if head.returncode != 0 or status.returncode != 0:
        return {"error": (head.stderr or status.stderr).strip()}
    return {"commit": head.stdout.strip(), "src_changed": bool(status.stdout.strip())}


def run_structure_bench(*, manifest: Path, root: Path, out: Path, corpus: str, limit: int, jobs: int) -> dict[str, Any]:
    chosen = load_manifest(manifest, root)
    if limit:
        chosen = chosen[:limit]
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    rows = _score_all(chosen, out, jobs)
    report = {
        "corpus": corpus,
        "kind": TRUTH_KIND,
        "context": {
            "manifest": str(manifest),
            "root": str(root),
            "limit": limit,
            "jobs": jobs,
            "python": sys.executable,
            "source": _source_state(),
            "seconds": round(time.monotonic() - started, 1),
        },
        "reference_targets": REFERENCE_TARGETS,
        "formats": summarize(rows),
        "groups": summarize_groups(rows),
        "documents": rows,
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    _write_csv(rows, out / "documents.csv")
    return report
