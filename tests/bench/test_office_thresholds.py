"""오피스 정답 대조 TH(TH-05·06·07·12)를 형식별 몫으로 판정하는지 본다."""

from pathlib import Path
from typing import Any

from docengine.bench import report

REPO = Path(__file__).resolve().parents[2]
THRESHOLDS = report.load_thresholds(REPO / "docs" / "spec" / "requirements.yaml")


def _record(fmt: str, status: str, page_count: bool = True, origin: tuple[int, int] = (8, 10)) -> dict[str, Any]:
    conditions = {"render": True, "page_count": page_count}
    return {"format": fmt, "status": status, "conditions": conditions, "origin": list(origin),
            "order_recall": [1, 1], "page_break": [1, 1, None]}  # fmt: skip


def _parts(built: dict[str, Any], th: str) -> dict[tuple[str, str], dict[str, Any]]:
    return {(part["format"], part["metric"]): part for part in built["thresholds"][th]["parts"]}


def test_doc_is_judged_with_grade_b_threshold_while_docx_uses_grade_a() -> None:
    # 19건 중 18건 무결(94.7%): A등급 95%에는 못 미치고 B등급 90%는 넘는다.
    records = {f"x{i}": _record("docx", "pass") for i in range(18)} | {"x18": _record("docx", "fail")}
    records |= {f"d{i}": _record("doc", "pass") for i in range(18)} | {"d18": _record("doc", "fail")}
    built = report.build_report(THRESHOLDS, records, None, {"corpus": "t"})
    parts = _parts(built, "TH-05")
    assert (parts["docx", "integrity"]["status"], parts["docx", "integrity"]["threshold"]) == ("fail", 0.95)
    assert (parts["doc", "integrity"]["status"], parts["doc", "integrity"]["threshold"]) == ("pass", 0.9)
    assert built["thresholds"]["TH-05"]["status"] == "fail"


def test_page_count_rate_counts_unchecked_documents_in_denominator() -> None:
    records = {
        "a": _record("docx", "pass"),
        "b": _record("docx", "fail", page_count=False),
        "c": {"format": "docx", "status": "unchecked", "reason": "채점 실패"},
    }
    built = report.build_report(THRESHOLDS, records, None, {"corpus": "t"})
    part = _parts(built, "TH-05")["docx", "page_count"]
    assert part["hit_total"] == [1, 3]


def test_glyph_origin_is_judged_per_format_and_all_must_pass() -> None:
    records = {"x": _record("docx", "pass", origin=(9, 10)), "p": _record("pptx", "pass", origin=(5, 10))}
    built = report.build_report(THRESHOLDS, records, None, {"corpus": "t"})
    parts = _parts(built, "TH-12")
    assert (parts["docx", "origin"]["status"], parts["pptx", "origin"]["status"]) == ("pass", "fail")
    assert built["thresholds"]["TH-12"]["status"] == "fail"


def test_xlsx_print_view_uses_second_target_of_th07() -> None:
    built = report.build_report(THRESHOLDS, {"s": _record("xlsx", "pass")}, None, {"corpus": "t"})
    entry = built["thresholds"]["TH-07"]
    assert (entry["status"], entry["parts"][0]["threshold"]) == ("pass", 0.95)


def test_office_thresholds_stay_unmeasured_for_hwp_corpus() -> None:
    built = report.build_report(THRESHOLDS, {"h": _record("hwp", "pass")}, None, {"corpus": "h1"})
    assert {built["thresholds"][th]["status"] for th in ("TH-05", "TH-06", "TH-07", "TH-12")} == {"unmeasured"}
