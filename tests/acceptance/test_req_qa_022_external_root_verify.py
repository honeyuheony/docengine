"""REQ-QA-022: 저장소 밖 폴더를 지정해 목록의 해시를 대조한다."""

import csv
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FETCH = REPO / "tools" / "fetch_corpus.py"
SUMMARY = re.compile(r"일치=(\d+) 불일치=(\d+) 없음=(\d+)")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(FETCH), *args], capture_output=True, text=True, check=False)


def _write_manifest(path: Path, rows: list[dict[str, str]]) -> None:
    columns = [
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
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in columns})


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_req_qa_022_verify_counts_match_mismatch_missing(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "a.hwp").write_bytes(b"a")
    (root / "b.hwp").write_bytes(b"changed")
    (root / "a.pdf").write_bytes(b"pdf")
    manifest = tmp_path / "t.csv"
    _write_manifest(
        manifest,
        [
            {
                "doc_id": "t:a",
                "location": "sub/a.hwp",
                "sha256": _sha(b"a"),
                "truth_location": "a.pdf",
                "truth_sha256": _sha(b"pdf"),
            },
            {"doc_id": "t:b", "location": "b.hwp", "sha256": _sha(b"b")},
            {"doc_id": "t:c", "location": "c.hwp", "sha256": _sha(b"c")},
        ],
    )
    result = _run("--verify", "--bundle", "t", "--manifest", str(manifest), "--root", str(root))
    assert result.returncode == 1
    match = SUMMARY.search(result.stdout)
    assert match and match.groups() == ("1", "1", "1"), result.stdout


def test_req_qa_022_verify_counts_truth_mismatch(tmp_path: Path) -> None:
    (tmp_path / "a.hwp").write_bytes(b"a")
    (tmp_path / "a.pdf").write_bytes(b"other")
    manifest = tmp_path / "t.csv"
    _write_manifest(
        manifest,
        [
            {
                "doc_id": "t:a",
                "location": "a.hwp",
                "sha256": _sha(b"a"),
                "truth_location": "a.pdf",
                "truth_sha256": _sha(b"pdf"),
            }
        ],
    )
    result = _run("--verify", "--bundle", "t", "--manifest", str(manifest), "--root", str(tmp_path))
    assert result.returncode == 1
    match = SUMMARY.search(result.stdout)
    assert match and match.groups() == ("0", "1", "0"), result.stdout


def test_req_qa_022_verify_all_match_exits_zero(tmp_path: Path) -> None:
    (tmp_path / "a.hwp").write_bytes(b"a")
    manifest = tmp_path / "t.csv"
    _write_manifest(manifest, [{"doc_id": "t:a", "location": "a.hwp", "sha256": _sha(b"a")}])
    result = _run("--verify", "--bundle", "t", "--manifest", str(manifest), "--root", str(tmp_path))
    assert result.returncode == 0, result.stdout
    match = SUMMARY.search(result.stdout)
    assert match and match.groups() == ("1", "0", "0")


def test_req_qa_022_h1_external_root_all_match() -> None:
    root = os.environ.get("REA_HWP_CORPUS")
    if not root:
        reason = "REA_HWP_CORPUS가 없어 저장소 밖 H1 폴더 대조를 건너뛴다"
        print(reason)
        pytest.skip(reason)
    result = _run("--verify", "--bundle", "h1", "--root", root)
    assert result.returncode == 0, result.stdout[-2000:]
    match = SUMMARY.search(result.stdout)
    assert match and match.groups() == ("548", "0", "0"), result.stdout[-2000:]
