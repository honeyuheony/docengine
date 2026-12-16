"""REQ-QA-001·002·004·040: 요구사항 목록·추적 검사·검사불가 집계·점수판 명령을 실제 저장소 파일과 도구로 확인한다."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]
from external_inputs import corpus_root, rea_hwp_python

from docengine import cli
from docengine.bench import report

REPO = Path(__file__).resolve().parents[2]
REQUIREMENTS = REPO / "docs" / "spec" / "requirements.yaml"
CORPUS = corpus_root()


def test_req_qa_001_requirements_list_has_every_id_with_acceptance_and_milestone() -> None:
    entries = yaml.safe_load(REQUIREMENTS.read_text(encoding="utf-8"))["requirements"]

    ids = [e["id"] for e in entries]
    assert len(ids) == len(set(ids)) == 253
    assert all(e["acceptance"] and e["milestone"] in {"m0", "m1", "m2", "m3", "m4"} for e in entries)


def test_req_qa_002_trace_check_names_at_requirement_without_test(tmp_path: Path) -> None:
    acceptance = tmp_path / "acceptance"
    acceptance.mkdir()
    (acceptance / "test_req_mod_001_x.py").write_text("def test_req_mod_001_x() -> None:\n    pass\n", encoding="utf-8")

    completed = subprocess.run(
        [sys.executable, str(REPO / "tools" / "trace_requirements.py"), "--check", "--scope", "m0",
         "--acceptance-dir", str(acceptance)],
        capture_output=True, text=True, check=False, timeout=60,
    )  # fmt: skip

    assert completed.returncode == 1
    assert "REQ-MOD-004" in completed.stdout and "REQ-MOD-001\n" not in completed.stdout.split("시험 없는 ID")[1]


def test_req_qa_004_report_counts_unchecked_apart_from_pass_and_fail() -> None:
    thresholds = report.load_thresholds(REQUIREMENTS)
    documents = {
        "a": {"status": "pass", "order_recall": [1, 1], "origin": [1, 1], "conditions": {}},
        "b": {"status": "unchecked", "reason": "채점 실패"},
        "c": {"status": "fail", "order_recall": [0, 1], "origin": [0, 1], "conditions": {}},
    }

    built = report.build_report(thresholds, documents, None, {"corpus": "test"})

    assert built["counts"] == {"documents": 3, "pass": 1, "fail": 1, "unchecked": 1}
    assert built["thresholds"]["TH-01"]["value"] == pytest.approx(1 / 3)


def test_req_qa_040_bench_command_writes_json_and_html_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rea_hwp_python()
    monkeypatch.setenv("REA_HWP_CORPUS", str(CORPUS))
    out = tmp_path / "bench"

    cli.main(["bench", "--corpus", "h1", "--engine", "rea-hwp", "--out", str(out), "--limit", "1"])

    saved = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert saved["counts"]["documents"] == 1
    assert "TH-01" in saved["thresholds"]
    assert "<html" in (out / "report.html").read_text(encoding="utf-8").lower()


def test_req_qa_003_every_threshold_gets_a_judgment_in_the_report() -> None:
    thresholds = report.load_thresholds(REQUIREMENTS)
    documents = {"a": {"status": "pass", "order_recall": [1, 1], "origin": [1, 1], "conditions": {}}}

    built = report.build_report(thresholds, documents, None, {"corpus": "test"})

    assert set(built["thresholds"]) == {t["id"] for t in thresholds}
    assert all(entry["status"] in {"pass", "fail", "unmeasured"} for entry in built["thresholds"].values())


def test_req_qa_005_answers_record_how_they_were_made_and_by_whom() -> None:
    engines = ("docengine", "rea-hwp", "rea_hwp")
    for manifest in sorted((REPO / "corpus" / "manifest").glob("*.csv")):
        for row in csv.DictReader(manifest.read_text(encoding="utf-8").splitlines()):
            if row["truth_kind"] == "pending":
                continue
            assert row["truth_method"] and row["truth_reviewer"], (manifest.name, row["doc_id"])
            assert not any(name in row["truth_method"].lower() for name in engines), (manifest.name, row["doc_id"])
