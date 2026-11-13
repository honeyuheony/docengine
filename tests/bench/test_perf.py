"""docengine.bench.perf: 성능·서버 지표(TH-51~58) 측정 도구."""

import gzip
import io
import json
import os
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine import cli
from docengine.bench import perf
from docengine.bench.corpus import CorpusDocument
from docengine.package import build_package, write_tar

#: REA_HWP_CORPUS로 준 H1 말뭉치. 주지 않으면 corpus 표시가 있는 시험을 건너뛴다.
CORPUS = corpus_root()
#: 한 쪽짜리이고 그 쪽에 글자만 그려진 hwp5 문서(TH-56 표본).
GLYPH_ONLY = "oss/rhwp/atop-equation-01.hwp"
#: 글이 많은 hwp5 문서(TH-58 표본).
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
ITEM = {"metric": "m", "applies_to": None, "target": "t"}


def corpus_document(relative: str) -> CorpusDocument:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return CorpusDocument(doc_id=f"h1:{relative}", path=path, reference=path, sha256="", password=None)


def item(th: str) -> dict[str, object]:
    return ITEM | {"id": th}


def test_p95_uses_nearest_rank() -> None:
    assert perf.p95([float(n) for n in range(1, 21)]) == 19.0
    assert perf.p95([float(n) for n in range(1, 101)]) == 95.0
    assert perf.p95([0.7]) == 0.7
    assert perf.p95([]) is None


def test_auto_concurrency_follows_th55_formula() -> None:
    gib = 1024**3
    assert perf.auto_concurrency(4, 16 * gib) == 6
    assert perf.auto_concurrency(2, 64 * gib) == 4
    assert perf.auto_concurrency(1, 4 * gib) == 1


def test_tar_progress_reports_entries_only_after_their_bytes_arrive() -> None:
    files = [("head.json", b"{}"), ("pages/0001.svg", b"<svg/>" * 300), ("complete.json", b"{}")]
    buffer = io.BytesIO()
    write_tar(files, buffer)
    raw = buffer.getvalue()
    progress = perf.TarProgress()
    assert progress.feed(raw[:1024]) == ["head.json"]
    assert progress.feed(raw[1024:1600]) == []
    seen = ["head.json"]
    for start in range(1600, len(raw), 100):
        seen.extend(progress.feed(raw[start : start + 100]))
    assert seen == [name for name, _ in files]
    assert progress.finished


@pytest.mark.corpus
def test_th52_passes_only_when_every_measured_part_is_within_limits() -> None:
    small = perf.Prepared(corpus_document(GLYPH_ONLY), 0, pages=3)
    fast = perf.th52_entry(item("TH-52"), [(small, perf.Exchange(seconds=2.0, first_page_seconds=1.0))])
    slow = perf.th52_entry(item("TH-52"), [(small, perf.Exchange(seconds=31.0, first_page_seconds=1.0))])
    assert (fast["status"], fast["value"], fast["total_p95"]) == ("pass", 1.0, 2.0)
    assert "500쪽 이상 문서의 첫 쪽" in fast["note"]
    assert slow["status"] == "fail"


def test_th55_error_rate_excludes_document_errors() -> None:
    load = perf.LoadResult(requests=105, successes=99)
    load.errors["BUSY"] = 1
    load.document_errors["CORRUPT"] = 5
    entry = perf.th55_entry(item("TH-55"), load, 6, perf.PerfOptions(load_seconds=1800), distinct=30)
    assert entry["value"] == pytest.approx(1 / 100)
    assert entry["hit_total"] == [1, 100]
    assert entry["status"] == "fail"


def test_th57_divides_three_server_throughput_per_server() -> None:
    single = perf.LoadResult(requests=10, successes=10, elapsed=10.0)
    triple = perf.LoadResult(requests=27, successes=27, elapsed=10.0)
    entry = perf.th57_entry(item("TH-57"), single, triple, jobs=1)
    assert entry["value"] == pytest.approx(0.9)
    assert entry["status"] == "pass"


@pytest.mark.corpus
def test_th56_is_unmeasured_without_glyph_only_pages() -> None:
    entry = perf.th56_entry(item("TH-56"), [perf.Prepared(corpus_document(GLYPH_ONLY), 0)])
    assert entry["status"] == "unmeasured"
    assert entry["reason"]


@pytest.mark.corpus
def test_prepare_measures_glyph_only_page_size(tmp_path: Path) -> None:
    prepared = perf.prepare(corpus_document(GLYPH_ONLY), 0, tmp_path, seed=0)
    assert prepared.error is None
    assert prepared.glyph_only_pages == [1]
    package = prepared.package_dir
    assert package is not None
    expected = sum(len(gzip.compress((package / name).read_bytes())) for name in ("pages/0001.svg", "text/0001.json"))
    entry = perf.th56_entry(item("TH-56"), [prepared])
    assert entry["value"] == pytest.approx(expected / 1024)
    assert entry["pages"] == 1


@pytest.mark.corpus
def test_prepare_finds_every_known_word_in_package_search(tmp_path: Path) -> None:
    prepared = perf.prepare(corpus_document(TEXT), 0, tmp_path, seed=0)
    found, known = prepared.words
    assert known == perf.TH58_WORDS
    assert found == known


def test_document_errors_are_recorded_not_raised(tmp_path: Path) -> None:
    broken = tmp_path / "broken.hwp"
    broken.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    document = CorpusDocument(doc_id="broken", path=broken, reference=broken, sha256="", password=None)
    prepared = perf.prepare(document, 0, tmp_path, seed=0)
    assert prepared.error in perf.DOCUMENT_ERRORS
    assert prepared.package_dir is None


@pytest.mark.corpus
def test_package_page_bytes_match_built_package(tmp_path: Path) -> None:
    from docengine import api

    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(CORPUS / GLYPH_ONLY, images=images)
    files = dict(build_package(canonical, images))
    for name in ("pages/0001.svg", "text/0001.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(files[name])
    expected = len(gzip.compress(files["pages/0001.svg"], mtime=0)) + len(
        gzip.compress(files["text/0001.json"], mtime=0)
    )
    assert perf.page_package_bytes(tmp_path, 1) == expected


@pytest.mark.corpus
def test_perf_command_writes_all_eight_thresholds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REA_HWP_CORPUS", str(CORPUS))
    out = tmp_path / "perf"
    argv = ["perf", "--out", str(out), "--samples", "2", "--repeats", "2", "--load-seconds", "3", "--concurrency", "2"]
    assert cli.main([*argv, "--scale-seconds", "3", "--seed", "0"]) == 0
    built = json.loads((out / "perf.json").read_text(encoding="utf-8"))
    assert built["note"] == perf.MACHINE_NOTE
    assert built["machine"]["logical_cores"] == os.cpu_count()
    assert built["machine"]["memory_bytes"] > 0 and built["machine"]["cpu"]
    assert sorted(built["thresholds"]) == list(perf.PERF_THRESHOLDS)
    for th in ("TH-51", "TH-52", "TH-53", "TH-54", "TH-55", "TH-57", "TH-58"):
        entry = built["thresholds"][th]
        assert entry["status"] in ("pass", "fail"), (th, entry)
        assert entry["value"] is not None and entry["threshold"] is not None, th
        assert entry["measured_as"] and entry["note"], th
        assert entry["target"], th
    assert built["thresholds"]["TH-55"]["requests"] > 0
    assert built["thresholds"]["TH-55"]["concurrency"] == 2
    assert built["thresholds"]["TH-56"]["status"] in ("pass", "fail", "unmeasured")
    assert len(built["documents"]) == 2


def test_parse_only_rejects_unknown_thresholds() -> None:
    assert perf.parse_only("th-57, TH-55") == frozenset({"TH-55", "TH-57"})
    with pytest.raises(ValueError, match="TH-99"):
        perf.parse_only("TH-57,TH-99")


@pytest.mark.corpus
def test_perf_only_measures_selected_thresholds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REA_HWP_CORPUS", str(CORPUS))
    out = tmp_path / "perf"
    argv = ["perf", "--out", str(out), "--samples", "2", "--load-seconds", "3", "--concurrency", "2"]
    assert cli.main([*argv, "--only", "TH-55,TH-54"]) == 0
    built = json.loads((out / "perf.json").read_text(encoding="utf-8"))
    measured = {th for th, entry in built["thresholds"].items() if entry["status"] != "unmeasured"}
    assert measured == {"TH-54", "TH-55"}
    for th in set(perf.PERF_THRESHOLDS) - measured:
        assert built["thresholds"][th]["reason"] == perf.NOT_SELECTED, th
    assert built["thresholds"]["TH-55"]["requests"] > 0
    assert built["failures"] == []
    assert all(document["server_seconds"] is None for document in built["documents"])


@pytest.mark.corpus
def test_perf_stage_failure_is_unmeasured_and_exit_code_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REA_HWP_CORPUS", str(CORPUS))
    monkeypatch.setattr(perf, "_SERVE", "import sys\nprint('server could not start')\nsys.exit(3)\n")
    out = tmp_path / "perf"
    argv = ["perf", "--out", str(out), "--samples", "2", "--scale-seconds", "3"]
    assert cli.main([*argv, "--only", "TH-54,TH-57"]) == 1
    built = json.loads((out / "perf.json").read_text(encoding="utf-8"))
    assert built["thresholds"]["TH-54"]["status"] in ("pass", "fail")
    th57 = built["thresholds"]["TH-57"]
    assert th57["status"] == "unmeasured"
    assert "RuntimeError" in th57["reason"] and "시작하지 못하고 끝났다" in th57["reason"]
    [failure] = built["failures"]
    assert (failure["stage"], failure["thresholds"]) == ("scaling", ["TH-57"])
    [kept] = sorted((out / "server-logs" / "scaling").glob("server-*.log"))
    assert str(kept) in th57["reason"]
    assert kept.read_text(encoding="utf-8").strip() == "server could not start"
