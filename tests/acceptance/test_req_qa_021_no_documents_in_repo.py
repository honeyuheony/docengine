"""REQ-QA-021: 재배포할 수 없는 문서는 저장소에 두지 않고 고정 판과 해시만 둔다."""

import csv
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
CORPUS = REPO / "corpus"
MANIFEST_DIR = CORPUS / "manifest"
FETCH = REPO / "tools" / "fetch_corpus.py"
LISTING_SUFFIXES = {".csv", ".yaml", ".md"}


def _rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for path in sorted(MANIFEST_DIR.glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as fh:
            rows.extend(csv.DictReader(fh))
    return rows


def test_req_qa_021_corpus_holds_listing_files_only() -> None:
    documents = [p for p in CORPUS.rglob("*") if p.is_file() and p.suffix not in LISTING_SUFFIXES]
    assert documents == []


def test_req_qa_021_non_redistributable_rows_absent_from_repo() -> None:
    rows = _rows()
    assert {r["redistributable"] for r in rows} <= {"yes", "no", "unknown"}
    present = []
    for r in rows:
        if r["redistributable"] == "yes":
            continue
        for rel in (r["location"], r["truth_location"]):
            if (
                rel
                and not rel.startswith(("http://", "https://"))
                and ((REPO / rel).exists() or (CORPUS / rel).exists())
            ):
                present.append(rel)
    assert present == []


def test_req_qa_021_locations_are_relative_or_pinned_urls() -> None:
    bad = []
    for r in _rows():
        for rel in (r["location"], r["truth_location"]):
            if not rel or rel.startswith("https://"):
                continue
            if Path(rel).is_absolute() or ".." in Path(rel).parts:
                bad.append(rel)
    assert bad == []


def test_req_qa_021_rows_carry_sha256() -> None:
    bad = [r["doc_id"] for r in _rows() if not re.fullmatch(r"[0-9a-f]{64}", r["sha256"])]
    assert bad == []
    bad_truth = [
        r["doc_id"] for r in _rows() if r["truth_location"] and not re.fullmatch(r"[0-9a-f]{64}", r["truth_sha256"])
    ]
    assert bad_truth == []


def test_req_qa_021_fetch_plan_uses_pinned_revisions(tmp_path: Path) -> None:
    data = yaml.safe_load((MANIFEST_DIR / "benchmarks.yaml").read_text(encoding="utf-8"))
    result = subprocess.run(
        [sys.executable, str(FETCH), "--bundle", "p", "--out", str(tmp_path), "--dry-run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    for b in data["benchmarks"]:
        if b["revision"] == "확인하지 못함":
            assert f"{b['id']}: 건너뜀" in result.stdout
        else:
            assert b["revision"] in result.stdout
    assert list(tmp_path.iterdir()) == []


def test_req_qa_021_fetch_rows_downloads_source_and_checks_hash(tmp_path: Path) -> None:
    origin = tmp_path / "origin.hwp"
    origin.write_bytes(b"original")
    manifest = tmp_path / "t.csv"
    columns = ["doc_id", "bundle", "location", "sha256", "source", "truth_location"]
    with manifest.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        writer.writerow(
            {
                "doc_id": "t:ok",
                "bundle": "t",
                "location": "x/ok.hwp",
                "sha256": hashlib.sha256(b"original").hexdigest(),
                "source": origin.as_uri(),
            }
        )
        writer.writerow(
            {
                "doc_id": "t:bad",
                "bundle": "t",
                "location": "bad.hwp",
                "sha256": hashlib.sha256(b"other").hexdigest(),
                "source": origin.as_uri(),
            }
        )
    out = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(FETCH), "--bundle", "t", "--manifest", str(manifest), "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert (out / "x" / "ok.hwp").read_bytes() == b"original"
    assert "일치=1 불일치=1 없음=0" in result.stdout
