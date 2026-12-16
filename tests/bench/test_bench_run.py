import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from external_inputs import corpus_root, rea_hwp_python

from docengine import cli
from docengine.bench.pipeline import run_bench

MANIFEST_FIELDS = ["doc_id", "bundle", "format", "location", "sha256", "truth_location"]


def write_manifest(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_document_missing_from_corpus_is_counted_unchecked_not_dropped(tmp_path: Path) -> None:
    manifest = tmp_path / "t.csv"
    row = {"doc_id": "t:gone", "bundle": "t", "format": "hwp", "location": "gone.hwp", "sha256": "00"}
    write_manifest(manifest, [row | {"truth_location": "gone.pdf"}])
    built = run_bench(manifest=manifest, root=tmp_path, out=tmp_path / "out", corpus="t", limit=0, jobs=1)
    assert built["counts"] == {"documents": 1, "pass": 0, "fail": 0, "unchecked": 1}
    saved = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert saved["documents"]["t:gone"]["status"] == "unchecked"
    assert "gone.hwp" in saved["documents"]["t:gone"]["reason"]


def test_bench_command_rejects_unknown_corpus_name(tmp_path: Path) -> None:
    code = cli.main(["bench", "--corpus", "no-such", "--engine", "rea-hwp", "--out", str(tmp_path)])
    assert code == 2


def test_bench_command_with_rea_hwp_engine_needs_rea_hwp_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("REA_HWP_CORPUS", str(tmp_path))
    monkeypatch.delenv("REA_HWP_PYTHON", raising=False)
    code = cli.main(["bench", "--corpus", "h1", "--engine", "rea-hwp", "--out", str(tmp_path / "out"), "--limit", "1"])
    assert code == 2
    assert "REA_HWP_PYTHON" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


#: 새 인터프리터에서 rea_hwp_adapter를 읽고 render()가 낸 RuntimeError 문구를 찍는다(REA_HWP_PYTHON은 모듈을 읽을 때 정해진다).
EMPTY_PYTHON_PROBE = """
from pathlib import Path
from docengine.bench import rea_hwp_adapter
try:
    rea_hwp_adapter.render(Path("x.hwp"), None, "t:x", Path("out.json"), None)
except RuntimeError as error:
    print(error)
"""


def test_rea_hwp_render_with_empty_rea_hwp_python_raises_guidance(tmp_path: Path) -> None:
    from docengine.bench.rea_hwp_adapter import MISSING_PYTHON

    completed = subprocess.run(
        [sys.executable, "-c", EMPTY_PYTHON_PROBE],
        cwd=tmp_path,
        env=os.environ | {"REA_HWP_PYTHON": ""},
        capture_output=True,
        text=True,
        check=False,
    )
    assert (completed.stdout.strip(), completed.returncode) == (MISSING_PYTHON, 0), completed.stderr[-2000:]
    assert not (tmp_path / "out.json").exists()


@pytest.mark.corpus
def test_h1_first_document_scored_end_to_end_with_rea_hwp(tmp_path: Path) -> None:
    rea_hwp_python()
    out = tmp_path / "h1"
    code = cli.main(
        ["bench", "--corpus", "h1", "--engine", "rea-hwp", "--out", str(out), "--limit", "1", "--check-th", "TH-10"]
    )
    saved = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert len(saved["thresholds"]) == 54
    assert saved["counts"]["documents"] == 1
    record = saved["documents"]["h1:oss/rhwp/143E433F503322BD33"]
    assert record["status"] == "pass", record
    assert record["reference_pages"] == record["pages"] == 1
    assert saved["engine"]["name"] == "rea-hwp" and saved["engine"]["version"]
    assert code == (0 if saved["thresholds"]["TH-10"]["status"] == "pass" else 1)
    assert saved["ink"]["documents"][0]["doc_id"] == "h1:oss/rhwp/143E433F503322BD33"
    assert 0.0 < saved["ink"]["f1"] <= 100.0
    assert (out / "report.html").read_text(encoding="utf-8").count("<tr><td>TH-") == 54


@pytest.mark.corpus
def test_h1_text_document_scores_high_ink_f1_and_origin_match(tmp_path: Path) -> None:
    rea_hwp_python()
    root = corpus_root()
    manifest = Path(__file__).resolve().parents[2] / "corpus" / "manifest" / "h1.csv"
    with manifest.open(encoding="utf-8") as stream:
        rows = [row for row in csv.DictReader(stream) if "2024년 5월 월간 수출입 현황" in row["doc_id"]]
    small = tmp_path / "one.csv"
    write_manifest(small, [{key: row[key] for key in MANIFEST_FIELDS} for row in rows])
    built = run_bench(manifest=small, root=root, out=tmp_path / "out", corpus="h1-one", limit=0, jobs=1)
    record = built["documents"][rows[0]["doc_id"]]
    assert record["reference_pages"] == record["pages"] == 19
    assert record["origin"][0] / record["origin"][1] > 0.95
    assert record["order_recall"][0] / record["order_recall"][1] > 0.95
    assert built["ink"]["f1"] > 80.0


def test_render_failure_stays_failed_when_reference_reading_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docengine.bench import pipeline
    from docengine.bench.corpus import CorpusDocument
    from docengine.bench.rea_hwp_adapter import ENGINE
    from docengine.bench.result import failed_result

    def render_fails(document: Path, password: str | None, doc_id: str, output: Path, svg_dir: Path | None) -> None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(failed_result(doc_id, ENGINE, "TIMEOUT: 300초 넘음", 300.0)), encoding="utf-8")

    def reading_times_out(path: Path) -> None:
        raise pipeline._CheckTimeout

    monkeypatch.setattr(pipeline.rea_hwp_adapter, "render", render_fails)
    monkeypatch.setattr(pipeline, "read_reference", reading_times_out)
    (tmp_path / "big.hwp").write_bytes(b"x")
    (tmp_path / "big.pdf").write_bytes(b"x")
    document = CorpusDocument("t:big", tmp_path / "big.hwp", tmp_path / "big.pdf", "00", None)
    record = pipeline.score_document(document, tmp_path / "out")
    assert record["status"] == "fail"
    assert record["conditions"]["render"] is False
    assert "TIMEOUT" in record["reason"]


def test_bench_command_rejects_baseline_that_is_not_bench_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("REA_HWP_CORPUS", str(tmp_path))
    baseline = tmp_path / "other.json"
    baseline.write_text("[]", encoding="utf-8")
    args = [
        "bench",
        "--corpus",
        "h1",
        "--engine",
        "rea-hwp",
        "--out",
        str(tmp_path / "out"),
        "--baseline",
        str(baseline),
    ]
    assert cli.main(args) == 2
    assert "--baseline" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_pdf_corpus_reports_integrity_as_th04_through_the_pdf_engine(tmp_path: Path) -> None:
    import pymupdf

    document = pymupdf.open()
    document.new_page(width=300, height=400).insert_text((50, 100), "Measured through the engine", fontsize=12)
    (tmp_path / "a.pdf").write_bytes(document.tobytes())
    manifest = tmp_path / "t.csv"
    row = {"doc_id": "t:a", "bundle": "t", "format": "pdf", "location": "a.pdf", "sha256": "00"}
    write_manifest(manifest, [row | {"truth_location": "a.pdf"}])
    built = run_bench(
        manifest=manifest, root=tmp_path, out=tmp_path / "out", corpus="t", limit=0, jobs=1, engine="docengine"
    )
    assert built["counts"] == {"documents": 1, "pass": 1, "fail": 0, "unchecked": 0}
    assert built["thresholds"]["TH-04"]["hit_total"] == [1, 1]
    assert built["thresholds"]["TH-01"]["status"] == "unmeasured"
    assert built["engine"]["engines"][0]["name"] == "pdfium"
