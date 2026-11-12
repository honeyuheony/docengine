"""REQ-FONT-005, REQ-ENG-042: 점수판의 글꼴 대체 종류별 집계와 형식별 백엔드 비교표. 판정 값은 바꾸지 않고 출력만 더한다."""

from pathlib import Path

from docengine.bench import report
from docengine.bench.canonical_result import result_record
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Canonical,
    Document,
    EngineInfo,
    EngineLog,
    EngineRole,
    FontSubstitution,
    FontUsage,
    FormatCode,
    IdStability,
    Metadata,
)

REPO = Path(__file__).resolve().parents[2]
THRESHOLDS = report.load_thresholds(REPO / "docs" / "spec" / "requirements.yaml")


def _record(
    status: str, backend: str, kind: str, fmt: str = "docx", page_break: tuple[int, int] = (9, 10)
) -> dict[str, object]:
    return {
        "status": status, "order_recall": [0, 0], "origin": [0, 0], "conditions": {}, "page_break": [*page_break, None],
        "layout_backend": backend, "layout_format": fmt, "font_substitution": kind,
    }  # fmt: skip


RECORDS = {
    "a": _record("pass", "libreoffice", "original"),
    "b": _record("fail", "libreoffice", "general"),
    "c": _record("pass", "office_node", "general"),
    "d": _record("unchecked", "libreoffice", "metric_compatible", "pptx"),
}


def test_req_font_005_report_breaks_down_by_substitution_kind() -> None:
    built = report.build_report(THRESHOLDS, RECORDS, None, {"corpus": "t"})
    fonts = built["font_breakdown"]
    assert set(fonts) == {"original", "metric_compatible", "general"}
    assert (
        fonts["general"]["documents"],
        fonts["general"]["pass"],
        fonts["general"]["fail"],
        fonts["general"]["integrity"],
    ) == (2, 1, 1, 0.5)
    assert fonts["metric_compatible"]["integrity"] is None
    assert "글꼴 대체 종류별 집계" in report.render_html(built)


def test_req_eng_042_report_compares_backends_per_format() -> None:
    built = report.build_report(THRESHOLDS, RECORDS, None, {"corpus": "t"})
    table = built["backend_comparison"]
    assert set(table) == {"docx", "pptx"}
    assert set(table["docx"]) == {"libreoffice", "office_node"}
    assert table["docx"]["office_node"]["integrity"] == 1.0
    assert table["docx"]["libreoffice"]["page_break"] == 18 / 20
    assert "형식별 조판 백엔드 비교" in report.render_html(built)


def test_req_font_005_other_formats_keep_report_values_and_no_sections() -> None:
    plain = {"a": {"status": "pass", "order_recall": [1, 1], "origin": [1, 1], "conditions": {}}}
    built = report.build_report(THRESHOLDS, plain, None, {"corpus": "t"})
    assert built["backend_comparison"] == {} and built["font_breakdown"] == {}
    html = report.render_html(built)
    assert "조판 백엔드 비교" not in html and "글꼴 대체 종류별" not in html


def _canonical(engines: tuple[EngineInfo, ...], fonts: tuple[FontUsage, ...]) -> Canonical:
    return Canonical(
        schema_version=SCHEMA_VERSION, result_version=RESULT_VERSION, metadata=Metadata(format=FormatCode.DOCX),
        document=Document((), (), (), (), 0.0), warnings=(), engine_log=EngineLog(engines, False, ()),
        id_stability=IdStability.SOURCE, breakage=(), pages=(), fonts=fonts,
    )  # fmt: skip


def test_req_font_005_result_record_keeps_worst_substitution_kind() -> None:
    main = EngineInfo(EngineRole.MAIN, "docengine-docx", "1")
    backend = EngineInfo(EngineRole.LAYOUT_BACKEND, "libreoffice", "26")
    fonts = (FontUsage("A", "A", FontSubstitution.ORIGINAL), FontUsage("B", "C", FontSubstitution.GENERAL))
    record = result_record(_canonical((main, backend), fonts), "d", {}, [], 0.0)
    assert (record["layout_backend"], record["layout_format"], record["font_substitution"]) == (
        "libreoffice",
        "docx",
        "general",
    )
    assert "layout_backend" not in result_record(_canonical((main,), ()), "d", {}, [], 0.0)
