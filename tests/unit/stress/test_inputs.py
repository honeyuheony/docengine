import csv
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from stress.inputs import InputSample, interleave_samples, select_by_format, write_inputs_csv


def _fake_candidates(fmt: str, sizes: list[int]) -> list[InputSample]:
    return [
        InputSample(
            format=fmt,
            doc_id=f"{fmt}:{idx:03d}",
            root_label="test",
            rel_path=f"{fmt}/{idx:03d}.{fmt}",
            path=Path(f"{fmt}/{idx:03d}.{fmt}"),
            size_bytes=size,
        )
        for idx, size in enumerate(sizes)
    ]


def test_select_by_format_is_deterministic_and_includes_top5_percent() -> None:
    candidates = _fake_candidates("pdf", [1000 * (i + 1) for i in range(40)])
    # 상위 5%는 40 * 0.05 = 2건(39000, 40000바이트)
    first = select_by_format(candidates, count=8, seed=16)
    second = select_by_format(list(reversed(candidates)), count=8, seed=16)
    assert [s.doc_id for s in first] == [s.doc_id for s in second]
    assert len(first) == 8
    top5 = [s for s in first if s.is_top5]
    assert len(top5) >= 1
    assert all(s.size_bytes >= 39000 for s in top5)


def test_select_by_format_handles_small_pool() -> None:
    candidates = _fake_candidates("xlsx", [100, 200, 5000])
    chosen = select_by_format(candidates, count=3, seed=7)
    assert len(chosen) == 3
    assert any(s.is_top5 and s.size_bytes == 5000 for s in chosen)


def test_select_by_format_marks_all_top5_and_cutoff_ties() -> None:
    candidates = _fake_candidates("docx", [100, 200, 300, 5000, 5000])
    chosen = select_by_format(candidates, count=5, seed=16, top_fraction=0.2)
    top_marked = [s for s in chosen if s.is_top5]
    assert len(top_marked) == 2
    assert all(s.size_bytes == 5000 for s in top_marked)


def test_interleave_samples_mixes_formats_deterministically() -> None:
    samples = _fake_candidates("hwp", [10, 20, 30]) + _fake_candidates("pdf", [15, 25, 35])
    a = interleave_samples(samples, seed=16)
    b = interleave_samples(samples, seed=16)
    assert [s.doc_id for s in a] == [s.doc_id for s in b]
    assert [s.format for s in a] == ["hwp", "pdf", "hwp", "pdf", "hwp", "pdf"]


def test_write_inputs_csv_writes_expected_columns(tmp_path: Path) -> None:
    samples = [
        InputSample("hwp", "h1:a", "REA_HWP_CORPUS", "a.hwp", tmp_path / "a.hwp", 1234, is_top5=True),
        InputSample("pdf", "p:b", "data", "b.pdf", tmp_path / "b.pdf", 567, is_top5=False),
    ]
    out = tmp_path / "inputs.csv"
    write_inputs_csv(samples, out)
    with out.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2
    assert rows[0] == {
        "format": "hwp",
        "doc_id": "h1:a",
        "root": "REA_HWP_CORPUS",
        "path": "a.hwp",
        "bytes": "1234",
        "is_top5": "True",
    }
    assert rows[1]["format"] == "pdf"
    assert rows[1]["bytes"] == "567"


def test_select_by_format_on_real_h1_manifest_rows() -> None:
    manifest = REPO_ROOT / "corpus" / "manifest" / "h1.csv"
    with manifest.open(encoding="utf-8", newline="") as stream:
        candidates = [
            InputSample(
                format=row["format"],
                doc_id=row["doc_id"],
                root_label="REA_HWP_CORPUS",
                rel_path=row["location"],
                path=Path(row["location"]),
                size_bytes=int(row["bytes"]),
            )
            for row in csv.DictReader(stream)
            if row["format"] == "hwp"
        ]
    chosen = select_by_format(candidates, count=10, seed=16)
    assert len(chosen) == 10
    top5_cutoff = sorted(c.size_bytes for c in candidates)[-max(1, (len(candidates) * 5 + 99) // 100)]
    assert any(c.is_top5 and c.size_bytes >= top5_cutoff for c in chosen)
    assert [c.doc_id for c in chosen] == [c.doc_id for c in select_by_format(candidates, count=10, seed=16)]
