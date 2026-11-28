"""REQ-QA-020·REQ-QA-005: 평가 묶음 목록의 출처·라이선스·정답 종류 기록."""

import csv
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
MANIFEST_DIR = REPO / "corpus" / "manifest"
COLUMNS = [
    "doc_id",
    "bundle",
    "format",
    "location",
    "sha256",
    "bytes",
    "source",
    "license_or_terms",
    "truth_kind",
    "truth_location",
    "truth_sha256",
    "truth_method",
    "truth_reviewer",
    "redistributable",
    "notes",
]
TRUTH_KINDS = {"reference_pdf", "reviewed_md", "benchmark_gt", "structure_gold", "pending"}
EXPECTED_FILES = {"h1.csv", "p.csv", "o-docx-seed.csv"}
BUNDLES_WITHOUT_TRUTH = ["H2", "H3", "K", "R"]


def _rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted(MANIFEST_DIR.glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as fh:
            rows.extend(csv.DictReader(fh))
    return rows


def test_req_qa_020_manifest_files_have_common_columns() -> None:
    names = {p.name for p in MANIFEST_DIR.glob("*.csv")}
    assert EXPECTED_FILES <= names
    for path in MANIFEST_DIR.glob("*.csv"):
        with path.open(encoding="utf-8", newline="") as fh:
            header = next(csv.reader(fh))
        assert header == COLUMNS, path.name


def test_req_qa_020_every_row_has_source_license_truth_kind() -> None:
    rows = _rows()
    assert rows
    empty = [
        (r["doc_id"], col) for r in rows for col in ("source", "license_or_terms", "truth_kind") if not r[col].strip()
    ]
    assert empty == []
    assert {r["truth_kind"] for r in rows} <= TRUTH_KINDS


def test_req_qa_020_doc_ids_are_unique() -> None:
    ids = [r["doc_id"] for r in _rows()]
    assert len(ids) == len(set(ids))


def test_req_qa_020_truth_records_method_and_reviewer() -> None:
    lacking = [
        r["doc_id"]
        for r in _rows()
        if r["truth_kind"] != "pending"
        and not (r["truth_location"].strip() and r["truth_method"].strip() and r["truth_reviewer"].strip())
    ]
    assert lacking == []


def test_req_qa_020_h1_meets_minimum_size() -> None:
    h1 = [r for r in _rows() if r["bundle"] == "h1"]
    assert len(h1) == 548
    assert len(h1) >= 513
    assert all(r["truth_kind"] == "reference_pdf" for r in h1)


def test_req_qa_020_readme_explains_bundles_without_truth() -> None:
    text = (MANIFEST_DIR / "README.md").read_text(encoding="utf-8")
    for bundle in BUNDLES_WITHOUT_TRUTH:
        assert re.search(rf"^\|\s*{bundle}\b", text, re.MULTILINE), bundle


def test_req_qa_020_benchmarks_yaml_pins_three_benchmarks() -> None:
    data = yaml.safe_load((MANIFEST_DIR / "benchmarks.yaml").read_text(encoding="utf-8"))
    benches = data["benchmarks"]
    assert {b["id"] for b in benches} == {"omnidocbench", "olmocr-bench", "odl-bench"}
    for b in benches:
        for key in ("name", "source_url", "kind", "repo", "revision", "size", "license", "checked_by"):
            assert str(b.get(key, "")).strip(), (b["id"], key)
        assert re.fullmatch(r"[0-9a-f]{40}", b["revision"]) or b["revision"] == "확인하지 못함", b["id"]
