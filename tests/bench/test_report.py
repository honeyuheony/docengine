import json
import os
from pathlib import Path

import pytest

from docengine.bench import report
from docengine.bench.selection import DocumentFeatures, select_ink_documents

REPO = Path(__file__).resolve().parents[2]
THRESHOLDS = report.load_thresholds(REPO / "docs" / "spec" / "requirements.yaml")


def doc(status: str, order: tuple[int, int] = (0, 0), origin: tuple[int, int] = (0, 0)) -> dict[str, object]:
    return {"status": status, "order_recall": list(order), "origin": list(origin), "conditions": {}}


def build(documents: dict[str, dict[str, object]], ink: dict[str, object] | None = None) -> dict[str, object]:
    return report.build_report(THRESHOLDS, documents, ink, {"corpus": "test"})


def test_parse_target_reads_percent_as_fraction() -> None:
    assert report.parse_target("≥ 98.75%") == pytest.approx(0.9875)


def test_parse_target_reads_plain_number_as_is() -> None:
    assert report.parse_target("≥ 97.0") == 97.0


def test_report_has_every_threshold_key_of_section_17() -> None:
    built = build({"a": doc("pass")})
    assert set(built["thresholds"]) == {item["id"] for item in THRESHOLDS}
    assert len(built["thresholds"]) == 54


def test_report_marks_thresholds_it_does_not_measure_as_unmeasured_with_reason() -> None:
    built = build({"a": doc("pass")})
    unmeasured = {key: value for key, value in built["thresholds"].items() if key not in report.MEASURED}
    assert {value["status"] for value in unmeasured.values()} == {"unmeasured"}
    assert all(value["reason"] for value in unmeasured.values())


def test_report_counts_unchecked_document_and_keeps_it_in_integrity_denominator() -> None:
    built = build({"a": doc("pass"), "b": doc("unchecked"), "c": doc("fail")})
    assert built["counts"] == {"documents": 3, "pass": 1, "fail": 1, "unchecked": 1}
    assert built["thresholds"]["TH-01"]["value"] == pytest.approx(1 / 3)
    assert built["thresholds"]["TH-01"]["status"] == "fail"


def test_report_th10_sums_matched_letters_over_documents() -> None:
    built = build({"a": doc("pass", order=(98, 100)), "b": doc("pass", order=(100, 100))})
    assert built["thresholds"]["TH-10"]["value"] == pytest.approx(0.99)
    assert built["thresholds"]["TH-10"]["status"] == "pass"


def test_report_th11_below_target_fails() -> None:
    built = build({"a": doc("pass", origin=(70, 100))})
    assert (built["thresholds"]["TH-11"]["value"], built["thresholds"]["TH-11"]["status"]) == (0.7, "fail")


def test_report_th13_without_ink_selection_is_unmeasured() -> None:
    assert build({"a": doc("pass")})["thresholds"]["TH-13"]["status"] == "unmeasured"


def test_report_th13_uses_pooled_ink_f1_of_selection() -> None:
    ink = {"f1": 97.5, "documents": [], "rule": "r", "note": "n", "unchecked": 0}
    assert build({"a": doc("pass")}, ink)["thresholds"]["TH-13"]["status"] == "pass"


def test_check_th_lists_failing_and_unmeasured_ids() -> None:
    built = build({"a": doc("fail", order=(100, 100))})
    assert report.failing_thresholds(built, ["TH-01", "TH-10", "TH-02"]) == ["TH-01", "TH-02"]


def test_html_report_lists_every_threshold_and_loads_nothing_external() -> None:
    page = report.render_html(build({"a": doc("pass")}))
    assert all(f">{item['id']}<" in page for item in THRESHOLDS)
    assert "<link" not in page and "<script" not in page and "src=" not in page and "url(" not in page


def features(pages: int, table: bool = False, image: bool = False, equation: bool = False) -> DocumentFeatures:
    return DocumentFeatures(pages=pages, table=table, image=image, equation=equation)


def test_selection_takes_lowest_sha256_document_for_each_profile() -> None:
    candidates = [
        ("t:text-b", "bb", features(1)),
        ("t:text-a", "aa", features(1)),
        ("t:table", "cc", features(1, table=True)),
    ]
    chosen = select_ink_documents(candidates)
    assert chosen[:2] == [("t:text-a", "1쪽 글만"), ("t:table", "1쪽 표")]


def test_selection_skips_documents_longer_than_page_limit() -> None:
    chosen = select_ink_documents([("t:long", "aa", features(31)), ("t:short", "bb", features(1))])
    assert [doc_id for doc_id, _ in chosen] == ["t:short"]


def test_selection_fills_empty_profile_with_next_unused_document_by_sha256() -> None:
    candidates = [(f"t:{n}", f"{n:02d}", features(1)) for n in range(12)]
    chosen = select_ink_documents(candidates)
    assert len(chosen) == 10
    assert chosen[1] == ("t:1", "대체(해당 문서 없음: 1쪽 표)")


def judged(status: str, broken: bool) -> dict[str, object]:
    return doc(status) | {"predicted_broken": broken}


def test_report_th17_is_recall_and_precision_of_signal_judgment_against_integrity() -> None:
    built = build(
        {"a": judged("fail", True), "b": judged("fail", False), "c": judged("pass", True), "d": judged("pass", False)}
    )
    entry = built["thresholds"]["TH-17"]
    assert (entry["recall"], entry["precision"], entry["status"]) == (0.5, 0.5, "fail")
    assert entry["counts"] == {"true_positive": 1, "false_negative": 1, "false_positive": 1, "true_negative": 1}


def test_report_th17_passes_when_both_reach_ninety_percent() -> None:
    documents = {f"f{i}": judged("fail", True) for i in range(9)} | {"m": judged("fail", False)}
    documents |= {f"p{i}": judged("pass", False) for i in range(10)}
    entry = build(documents)["thresholds"]["TH-17"]
    assert (entry["recall"], entry["precision"], entry["status"]) == (0.9, 1.0, "pass")


def test_report_th17_leaves_out_unchecked_documents() -> None:
    entry = build({"a": judged("fail", True), "b": judged("unchecked", True)})["thresholds"]["TH-17"]
    assert entry["counts"]["true_positive"] == 1 and entry["counts"]["false_positive"] == 0


def test_report_th16_reports_documents_judged_broken_by_signal_threshold() -> None:
    entry = build({"a": judged("fail", True), "b": judged("pass", False)})["thresholds"]["TH-16"]
    assert (entry["status"], entry["hit_total"]) == ("pass", [1, 2])


def test_report_th16_th17_unmeasured_without_engine_signals() -> None:
    thresholds = build({"a": doc("pass")})["thresholds"]
    assert (thresholds["TH-16"]["status"], thresholds["TH-17"]["status"]) == ("unmeasured", "unmeasured")


def test_report_th42_sums_mapped_letters_and_needs_full_coverage_for_hwp5() -> None:
    documents = {"a": doc("pass") | {"glyph_map": [99, 100]}, "b": doc("pass") | {"glyph_map": [100, 100]}}
    entry = build(documents)["thresholds"]["TH-42"]
    assert (entry["hit_total"], entry["threshold"], entry["status"]) == ([199, 200], 1.0, "fail")
    full = build({"a": doc("pass") | {"glyph_map": [5, 5]}})["thresholds"]["TH-42"]
    assert (full["value"], full["status"]) == (1.0, "pass")


def test_report_th42_unmeasured_without_canonical() -> None:
    assert build({"a": doc("pass")})["thresholds"]["TH-42"]["status"] == "unmeasured"


def test_report_th44_pools_phrase_hits_and_reports_unchecked_phrases() -> None:
    documents = {"a": doc("pass") | {"phrase_hits": [19, 20, 0]}, "b": doc("fail") | {"phrase_hits": [15, 15, 5]}}
    entry = build(documents)["thresholds"]["TH-44"]
    assert (entry["hit_total"], entry["threshold"], entry["status"]) == ([34, 35], 0.99, "fail")
    assert "5" in entry["note"]
    full = build({"a": doc("pass") | {"phrase_hits": [20, 20, 0]}})["thresholds"]["TH-44"]
    assert (full["value"], full["status"]) == (1.0, "pass")


def test_report_th44_unmeasured_without_phrases() -> None:
    assert build({"a": doc("pass")})["thresholds"]["TH-44"]["status"] == "unmeasured"


def ink_with_view(svg_f1: float, html_f1: float, copied: tuple[int, int]) -> dict[str, object]:
    view = {"svg_f1": svg_f1, "html_f1": html_f1, "copy_pages": list(copied), "measured": 2, "unchecked": 0}
    return {"f1": 96.0, "unchecked": 0, "documents": [], "view": view}


def test_report_th14_is_ink_f1_gap_between_page_svg_and_page_html() -> None:
    thresholds = build({"a": doc("pass")}, ink_with_view(95.0, 94.5, (100, 100)))["thresholds"]
    assert (thresholds["TH-14"]["value"], thresholds["TH-14"]["status"]) == (0.5, "pass")
    wide = build({"a": doc("pass")}, ink_with_view(95.0, 93.0, (100, 100)))["thresholds"]["TH-14"]
    assert (wide["value"], wide["status"]) == (2.0, "fail")


def test_report_th15_is_share_of_pages_whose_copy_equals_model_text() -> None:
    entry = build({"a": doc("pass")}, ink_with_view(95.0, 95.0, (98, 100)))["thresholds"]["TH-15"]
    assert (entry["value"], entry["hit_total"], entry["status"]) == (0.98, [98, 100], "fail")


def test_report_th14_th15_unmeasured_without_page_html() -> None:
    thresholds = build({"a": doc("pass")}, {"f1": 96.0, "unchecked": 0, "documents": []})["thresholds"]
    assert (thresholds["TH-14"]["status"], thresholds["TH-15"]["status"]) == ("unmeasured", "unmeasured")


def write_viewer_dist(dist: Path, viewer: bytes, app_js: bytes) -> None:
    (dist / "app").mkdir(parents=True)
    (dist / "viewer.js").write_bytes(viewer)
    (dist / "app" / "app.js").write_bytes(app_js)
    (dist / "app" / "app.css").write_bytes(b"body{margin:0}")
    (dist / "app" / "index.html").write_bytes(b"<!doctype html><script src=app.js></script>")


def test_report_th18_passes_when_viewer_js_and_default_viewer_fit_gzip_limits(tmp_path: Path) -> None:
    write_viewer_dist(tmp_path, b"var a=1;" * 1000, b"var b=2;" * 1000)
    sizes = report.measure_viewer_bundle(tmp_path)
    entry = report.build_report(THRESHOLDS, {"a": doc("pass")}, None, {"corpus": "t"}, viewer=sizes)["thresholds"][
        "TH-18"
    ]
    assert sizes is not None and sizes["viewer_js"] < 8000 and sizes["app"] < 8000
    assert (entry["status"], entry["value"], entry["threshold"]) == (
        "pass",
        [sizes["viewer_js"], sizes["app"]],
        [30720, 307200],
    )


def test_report_th18_fails_when_viewer_js_gzip_exceeds_30kb(tmp_path: Path) -> None:
    write_viewer_dist(tmp_path, os.urandom(40 * 1024), b"var b=2;")
    sizes = report.measure_viewer_bundle(tmp_path)
    entry = report.build_report(THRESHOLDS, {"a": doc("pass")}, None, {"corpus": "t"}, viewer=sizes)["thresholds"][
        "TH-18"
    ]
    assert sizes is not None and sizes["viewer_js"] > 30 * 1024
    assert entry["status"] == "fail"


def test_report_th18_unmeasured_with_reason_when_build_output_is_missing(tmp_path: Path) -> None:
    assert report.measure_viewer_bundle(tmp_path) is None
    entry = build({"a": doc("pass")})["thresholds"]["TH-18"]
    assert entry["status"] == "unmeasured" and "npm --prefix viewer run build" in entry["reason"]


def baseline_report(corpus: str, statuses: dict[str, str]) -> dict[str, object]:
    return {
        "format": report.REPORT_FORMAT,
        "context": {"corpus": corpus},
        "engine": {"name": "rea-hwp", "version": "0.2.13"},
        "documents": {doc_id: {"status": status} for doc_id, status in statuses.items()},
    }


def build_against(documents: dict[str, dict[str, object]], baseline: dict[str, object]) -> dict[str, object]:
    built = report.build_report(THRESHOLDS, documents, None, {"corpus": "h1"}, baseline=baseline)
    return built["thresholds"]["TH-82"]  # type: ignore[no-any-return]


def test_report_th82_fails_and_lists_baseline_intact_documents_that_are_no_longer_intact() -> None:
    baseline = baseline_report("h1", {"a": "pass", "b": "pass", "c": "pass", "d": "fail"})
    entry = build_against({"a": doc("pass"), "b": doc("fail"), "d": doc("fail")}, baseline)
    assert (entry["status"], entry["hit_total"], entry["broken"], entry["unchecked"]) == ("fail", [1, 2], ["b"], 1)
    assert "b" in entry["note"] and "docparse 0.4.0 소스는 이 기계에 없다" in entry["note"]


def test_report_th82_counts_unchecked_result_of_baseline_intact_document_as_broken() -> None:
    entry = build_against({"a": doc("unchecked")}, baseline_report("h1", {"a": "pass"}))
    assert (entry["status"], entry["broken"]) == ("fail", ["a"])


def test_report_th82_passes_when_every_baseline_intact_document_stays_intact() -> None:
    entry = build_against({"a": doc("pass"), "b": doc("fail")}, baseline_report("h1", {"a": "pass", "b": "fail"}))
    assert (entry["status"], entry["value"], entry["hit_total"]) == ("pass", 1.0, [1, 1])


def test_report_th82_treats_baseline_from_other_corpus_as_unchecked() -> None:
    entry = build_against({"a": doc("fail")}, baseline_report("h2", {"a": "pass"}))
    assert (entry["status"], entry["unchecked"]) == ("unmeasured", 1)


def test_report_th82_unmeasured_without_baseline() -> None:
    entry = build({"a": doc("pass")})["thresholds"]["TH-82"]
    assert entry["status"] == "unmeasured" and "--baseline" in entry["reason"]


def test_load_baseline_rejects_json_that_is_not_bench_report(tmp_path: Path) -> None:
    path = tmp_path / "other.json"
    path.write_text('{"format": "something-else", "documents": {}}', encoding="utf-8")
    with pytest.raises(ValueError, match="report.json"):
        report.load_baseline(path)


def test_load_baseline_reads_bench_report(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text(json.dumps(baseline_report("h1", {"a": "pass"})), encoding="utf-8")
    assert report.load_baseline(path)["documents"] == {"a": {"status": "pass"}}


def test_report_gives_current_reasons_for_th41_th43_th81_th83() -> None:
    thresholds = build({"a": doc("pass")})["thresholds"]
    assert thresholds["TH-41"]["reason"] == "정답 PDF에 칸 상자 정답이 없어 판정할 수 없다."
    assert thresholds["TH-43"]["reason"] == "적용 대상 형식(조판 백엔드)이 이 묶음에 없다."
    assert (
        thresholds["TH-81"]["reason"]
        == thresholds["TH-83"]["reason"]
        == "docparse 0.4.0·agent-w 소스를 이 기계에서 볼 수 없다."
    )


def _integrity_corpus(passed: int, total: int) -> dict[str, dict[str, object]]:
    return {str(n): doc("pass" if n < passed else "fail") for n in range(total)}


def test_report_th04_applies_the_target_to_a_pdf_only_corpus() -> None:
    context = {"corpus": "test", "formats": ["pdf"]}
    built = report.build_report(THRESHOLDS, _integrity_corpus(199, 200), None, context)
    assert (built["thresholds"]["TH-04"]["status"], built["thresholds"]["TH-04"]["hit_total"]) == ("pass", [199, 200])
    built = report.build_report(THRESHOLDS, _integrity_corpus(198, 200), None, context)
    assert (built["thresholds"]["TH-04"]["status"], built["thresholds"]["TH-04"]["hit_total"]) == ("fail", [198, 200])


def test_report_pdf_only_corpus_leaves_hwp5_thresholds_unmeasured() -> None:
    built = report.build_report(THRESHOLDS, _integrity_corpus(1, 1), None, {"corpus": "test", "formats": ["pdf"]})
    assert {built["thresholds"][th]["status"] for th in ("TH-01", "TH-10", "TH-11", "TH-13")} == {"unmeasured"}


def test_report_th04_stays_unmeasured_on_a_hwp_corpus() -> None:
    built = report.build_report(THRESHOLDS, _integrity_corpus(1, 1), None, {"corpus": "test", "formats": ["hwp"]})
    assert built["thresholds"]["TH-04"]["status"] == "unmeasured"
    assert built["thresholds"]["TH-01"]["status"] == "pass"
