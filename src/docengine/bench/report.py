"""점수판 보고서: 17절 TH 54개 전부를 키로 담은 report.json과, 외부 요청 없는 report.html."""

from __future__ import annotations

import collections
import datetime
import gzip
import html
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import yaml  # type: ignore[import-untyped]

from docengine.bench import metrics
from docengine.bench.corpus import REPO_ROOT

REQUIREMENTS = REPO_ROOT / "docs" / "spec" / "requirements.yaml"
#: npm --prefix viewer run build의 산출물 폴더(viewer/build.mjs).
VIEWER_DIST = REPO_ROOT / "viewer" / "dist"
#: 기본 뷰어 화면 파일. viewer/tests/viewer.test.mjs의 TH-18 시험과 같은 세 파일을 이어 붙여 gzip한다.
VIEWER_APP_FILES = ("app.js", "app.css", "index.html")
REPORT_FORMAT = "docengine.bench.report/1"
MEASURED = {
    "TH-01": "무결 문서 비율(16.3)",
    "TH-04": "무결 문서 비율(16.3). 입력 PDF 자체를 정답으로 둔 대리 측정이다",
    "TH-10": "글자 재현율(차례대로, 16.3)",
    "TH-11": "글자 원점 일치(16.3)",
    "TH-13": "잉크 F1(선별 10건, 16.3)",
    "TH-14": "선별 문서의 쪽 SVG와 쪽 HTML을 같은 브라우저(chromium)로 그린 잉크 F1(정답 PDF 대비)의 차",
    "TH-15": "선별 문서 쪽 HTML에서 쪽 전체를 고른 복사 글이 문서 모델 쪽 글과 같은(공백 정규화) 쪽 비율",
    "TH-16": "엔진 깨짐 신호에 TH-16 문턱을 적용해 깨짐으로 판정한 문서 수(docengine.view.breakage)",
    "TH-17": "TH-16 판정을 무결 판정(16.3) 실패와 비교한 재현율·정밀도",
    "TH-18": "viewer/dist/viewer.js와 기본 뷰어 화면(app.js·app.css·index.html을 이어 붙인 것)의 gzip 바이트 수",
    "TH-42": "배치된 문단·캡션의 공백 아닌 글자 가운데 글자 번호 대응표(glyph_map)가 있는 비율",
    "TH-44": "문서마다 무작위 구절 20개를 find_text → locate로 찾은 상자가 정답 PDF 글자 상자를 IoU 0.5 이상으로 덮는 비율",
    "TH-82": "기준 보고서(--baseline)에서 무결이던 문서 가운데 이번 결과에서도 무결인 비율",
}
#: 모든 문서가 pdf인 묶음에서 측정하지 않는 hwp5 전용 TH. 그 묶음의 무결 문서 비율은 TH-04로 보고한다.
_HWP5_ONLY = frozenset({"TH-01", "TH-10", "TH-11", "TH-13"})
#: TH-14 기준값 「≤ 1.0(0~100 척도)」.
TH14_MAX_GAP = 1.0
#: TH-42 기준값 「100% / ≥ 99.0%」의 hwp5·hwpx·pdf 몫.
TH42_TARGET = 1.0
#: TH-44 기준값 「≥ 0.99」.
TH44_TARGET = 0.99
#: TH-17 기준값 「≥ 90% / ≥ 90%」(재현율 / 정밀도).
TH17_RECALL_MIN = 0.9
TH17_PRECISION_MIN = 0.9
#: TH-18 기준값 「≤ 30KB / ≤ 300KB」. viewer/tests/viewer.test.mjs처럼 1KB를 1024바이트로 센다.
TH18_MAX_BYTES = (30 * 1024, 300 * 1024)
#: TH-82 note에 적는 깨진 문서 id 수.
TH82_LISTED_IDS = 20
_UNMEASURED_REASONS = {
    "TH-02": "H2(hwpx) 평가 묶음과 짝 정답 PDF가 아직 없다.",
    "TH-13": "잉크 F1을 측정할 선별 문서가 없었다.",
    "TH-14": "비교 대상 엔진이 쪽 HTML을 내지 않는다(rea-hwp 단독은 쪽 SVG만 낸다).",
    "TH-15": "비교 대상 엔진이 쪽 HTML·글 층을 내지 않는다(rea-hwp 단독).",
    "TH-16": "비교 대상 엔진이 깨짐 신호를 내지 않는다(rea-hwp 단독은 신호가 없다).",
    "TH-17": "비교 대상 엔진이 깨짐 신호를 내지 않는다(rea-hwp 단독은 신호가 없다).",
    "TH-18": "viewer/dist에 viewer-js와 기본 뷰어 화면 빌드 산출물이 없다(npm --prefix viewer run build로 만든다).",
    "TH-41": "정답 PDF에 칸 상자 정답이 없어 판정할 수 없다.",
    "TH-43": "적용 대상 형식(조판 백엔드)이 이 묶음에 없다.",
    "TH-82": "기준 보고서(--baseline)를 주지 않았다.",
}
_UNMEASURED_GROUPS = (
    (
        ("TH-03", "TH-04", "TH-05", "TH-06", "TH-07", "TH-08", "TH-09", "TH-12"),
        "이 형식의 평가 묶음과 엔진이 점수판에 아직 없다.",
    ),
    (
        tuple(f"TH-{n}" for n in range(21, 38)),
        "이해 지표는 사람이 검수한 md 정답과 docengine 문서 모델이 있어야 측정할 수 있다.",
    ),
    (("TH-42",), "비교 대상 엔진이 정본을 내지 않는다(rea-hwp 단독)."),
    (
        ("TH-51", "TH-52", "TH-53", "TH-54", "TH-55", "TH-56", "TH-57", "TH-58", "TH-61"),
        "성능·서버 지표는 변환 서버와 기준 장비에서 측정한다.",
    ),
    (("TH-62",), "퍼징 야간 작업이 측정하는 지표다."),
    (("TH-63",), "시험 커버리지는 시험 실행이 측정하는 지표다."),
    (("TH-64",), "배포 간격 정책이며 채점 지표가 아니다."),
    (("TH-81", "TH-83"), "docparse 0.4.0·agent-w 소스를 이 기계에서 볼 수 없다."),
)
_TARGET = re.compile(r"^≥\s*([\d.]+)\s*(%?)$")
_PERCENT_TARGETS = re.compile(r"≥\s*([\d.]+)\s*%")
#: 오피스 정답 대조 TH → (형식, 지표, 기준값 문자열 안 「≥ n%」의 순번). 순번은 requirements.yaml target에 적힌 차례다.
OFFICE_PARTS: dict[str, tuple[tuple[str, str, int], ...]] = {
    "TH-05": (("docx", "integrity", 0), ("docx", "page_count", 1), ("doc", "integrity", 2), ("doc", "page_count", 3)),
    "TH-06": (("pptx", "integrity", 0), ("ppt", "integrity", 1)),
    "TH-07": (("xlsx", "integrity", 1),),
    "TH-12": (("docx", "origin", 0), ("pptx", "origin", 0), ("docx", "page_break", 1), ("pptx", "page_break", 1)),
}
_OFFICE_METRICS = {
    "integrity": "무결 문서 비율(16.3). 검사불가 문서는 분모에 넣고 분자에서 뺐다",
    "page_count": "쪽 수가 정답 PDF와 같은 문서 비율. 검사불가 문서는 분모에 넣고 분자에서 뺐다",
    "origin": "글자 원점 일치(16.3, 가로·세로 1pt). 값을 내지 못한 문서는 분자·분모에 넣지 않았다",
    "page_break": "쪽 나눔 일치율(16.3, 쪽마다 첫·마지막 글자). 값을 내지 못한 문서는 분자·분모에 넣지 않았다",
}
_OFFICE_NOTES = {
    "TH-05": "doc는 B등급 기준값(뒤의 두 값)으로 판정했다.",
    "TH-06": "ppt는 B등급 기준값(뒤의 값)으로 판정했다.",
    "TH-07": "인쇄 보기 무결 비율 몫만 측정했다. 격자 보기 표시 문자열 일치율 몫은 이 점수판이 재지 않는다.",
    "TH-12": "docx와 pptx를 따로 판정하고 모두 통과해야 통과로 둔다.",
}


def load_thresholds(path: Path) -> list[dict[str, Any]]:
    thresholds: list[dict[str, Any]] = yaml.safe_load(path.read_text(encoding="utf-8"))["thresholds"]
    return thresholds


def parse_target(target: str) -> float:
    match = _TARGET.match(target.strip())
    if match is None:
        raise ValueError(f"기준값 「{target}」은 「≥ 숫자」 또는 「≥ 숫자%」 꼴이 아니다")
    value = float(match.group(1))
    return value / 100 if match.group(2) else value


def _gzip_size(data: bytes) -> int:
    # Node gzipSync와 같은 압축 수준 6이다. zlib 구현이 달라 Node 값과 수십 바이트까지 다를 수 있다.
    return len(gzip.compress(data, compresslevel=6, mtime=0))


def measure_viewer_bundle(dist: Path) -> dict[str, int] | None:
    """viewer-js와 기본 뷰어 화면의 gzip 바이트 수. 빌드 산출물이 하나라도 없으면 None."""
    viewer = dist / "viewer.js"
    app = [dist / "app" / name for name in VIEWER_APP_FILES]
    if not all(path.is_file() for path in (viewer, *app)):
        return None
    return {
        "viewer_js": _gzip_size(viewer.read_bytes()),
        "app": _gzip_size(b"".join(path.read_bytes() for path in app)),
    }


def load_baseline(path: Path) -> dict[str, Any]:
    baseline = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(baseline, dict)
        or baseline.get("format") != REPORT_FORMAT
        or not isinstance(baseline.get("documents"), dict)
    ):
        raise ValueError(f"기준 보고서 {path}는 {REPORT_FORMAT} 형식의 docengine bench report.json이 아니다.")
    return baseline


def _unmeasured_reason(th: str) -> str:
    if th in _UNMEASURED_REASONS:
        return _UNMEASURED_REASONS[th]
    for ids, reason in _UNMEASURED_GROUPS:
        if th in ids:
            return reason
    return "이번 점수판이 측정하는 지표가 아니다."


def _sum_pairs(records: Sequence[dict[str, Any]], key: str) -> metrics.Ratio:
    total = metrics.Ratio(0, 0)
    for record in records:
        if key in record:
            total += metrics.Ratio(record[key][0], record[key][1])
    return total


def _phrase_entry(entry: dict[str, Any], records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    scored = [r for r in records if "phrase_hits" in r]
    hits = _sum_pairs(scored, "phrase_hits")
    if hits.value is None:
        return entry | {"status": "unmeasured", "reason": "구절 위치를 내는 엔진(docengine)으로 채점한 문서가 없다."}
    unchecked = sum(r["phrase_hits"][2] for r in scored)
    note = f"정답 PDF 글에서 한 번만 나오지 않아 정답 상자를 정할 수 없는 구절 {unchecked}개는 검사불가로 뺐다."
    return entry | {"status": "pass" if hits.value >= TH44_TARGET else "fail", "value": hits.value,
                    "hit_total": [hits.hit, hits.total], "threshold": TH44_TARGET,
                    "measured_as": MEASURED["TH-44"], "note": note}  # fmt: skip


def _measured_values(records: dict[str, dict[str, Any]], ink: dict[str, Any] | None) -> dict[str, tuple[Any, str]]:
    judged = [record for record in records.values() if record["status"] != "unchecked"]
    integrity = metrics.integrity_ratio([record["status"] for record in records.values()])
    order = _sum_pairs(judged, "order_recall")
    origin = _sum_pairs(judged, "origin")
    without = sum("origin" not in record for record in records.values())
    note = f"값을 내지 못한 문서 {without}건(검사불가 포함)은 분자·분모에 넣지 않았다." if without else ""
    return {
        "TH-01": (integrity, "검사불가 문서는 분모에 넣고 분자에서 뺐다."),
        "TH-04": (integrity, "검사불가 문서는 분모에 넣고 분자에서 뺐다."),
        "TH-10": (order, note),
        "TH-11": (origin, note),
        "TH-13": (ink["f1"] if ink else None, f"선별 문서 가운데 검사불가는 {ink['unchecked']}건이다." if ink else ""),
    }


def _signal_judgment(records: dict[str, dict[str, Any]]) -> dict[str, int] | None:
    """깨짐 신호 판정(predicted_broken)과 무결 판정 실패의 대조표. 검사불가 문서는 뺀다. 신호가 없으면 None."""
    judged = [r for r in records.values() if r["status"] != "unchecked" and "predicted_broken" in r]
    if not judged:
        return None
    counts = collections.Counter((r["status"] == "fail", bool(r["predicted_broken"])) for r in judged)
    return {
        "true_positive": counts[True, True],
        "false_negative": counts[True, False],
        "false_positive": counts[False, True],
        "true_negative": counts[False, False],
    }


def _signal_entries(entry: dict[str, Any], th: str, counts: dict[str, int] | None) -> dict[str, Any]:
    if counts is None:
        return entry | {"status": "unmeasured", "reason": _unmeasured_reason(th)}
    tp, fn, fp = counts["true_positive"], counts["false_negative"], counts["false_positive"]
    predicted, judged = tp + fp, sum(counts.values())
    if th == "TH-16":
        note = "TH-16은 문턱 정의라 판정 결과를 보인다. 문턱을 적용한 것 자체로 통과로 둔다."
        return entry | {"status": "pass", "value": predicted / judged, "hit_total": [predicted, judged],
                        "measured_as": MEASURED[th], "note": note}  # fmt: skip
    recall = tp / (tp + fn) if tp + fn else None
    precision = tp / predicted if predicted else None
    passed = recall is not None and precision is not None
    passed = passed and recall >= TH17_RECALL_MIN and precision >= TH17_PRECISION_MIN  # type: ignore[operator]
    return entry | {"status": "pass" if passed else "fail", "recall": recall, "precision": precision,
                    "value": min(v for v in (recall, precision) if v is not None) if tp else 0.0,
                    "counts": counts, "threshold": [TH17_RECALL_MIN, TH17_PRECISION_MIN],
                    "measured_as": MEASURED[th], "note": "value는 재현율과 정밀도 가운데 작은 값이다."}  # fmt: skip


def _view_entry(entry: dict[str, Any], th: str, view: dict[str, Any] | None) -> dict[str, Any]:
    if not view or not view.get("measured"):
        return entry | {"status": "unmeasured", "reason": _unmeasured_reason(th)}
    note = f"선별 문서 {view['measured']}건, 검사불가 {view['unchecked']}건."
    if th == "TH-14":
        gap = round(abs(view["svg_f1"] - view["html_f1"]), 6)
        return entry | {"status": "pass" if gap <= TH14_MAX_GAP else "fail", "value": gap, "threshold": TH14_MAX_GAP,
                        "svg_f1": view["svg_f1"], "html_f1": view["html_f1"], "measured_as": MEASURED[th],
                        "note": note}  # fmt: skip
    copied = metrics.Ratio(view["copy_pages"][0], view["copy_pages"][1])
    target = parse_target(entry["target"])
    value = copied.value
    passed = value is not None and value >= target
    return entry | {"status": "pass" if passed else "fail", "value": value, "hit_total": [copied.hit, copied.total],
                    "threshold": target, "measured_as": MEASURED[th], "note": note}  # fmt: skip


def _viewer_entry(entry: dict[str, Any], sizes: dict[str, int] | None) -> dict[str, Any]:
    if sizes is None:
        return entry | {"status": "unmeasured", "reason": _unmeasured_reason("TH-18")}
    value = [sizes["viewer_js"], sizes["app"]]
    passed = all(size <= limit for size, limit in zip(value, TH18_MAX_BYTES, strict=True))
    return entry | {"status": "pass" if passed else "fail", "value": value, "threshold": list(TH18_MAX_BYTES),
                    "measured_as": MEASURED["TH-18"], "note": "값과 기준은 [viewer-js, 기본 뷰어 화면] 바이트 수다."}  # fmt: skip


def _baseline_entry(
    entry: dict[str, Any], records: dict[str, dict[str, Any]], corpus: Any, baseline: dict[str, Any] | None
) -> dict[str, Any]:
    if baseline is None:
        return entry | {"status": "unmeasured", "reason": _unmeasured_reason("TH-82")}
    intact = sorted(doc_id for doc_id, record in baseline["documents"].items() if record.get("status") == "pass")
    same_corpus = baseline.get("context", {}).get("corpus") == corpus
    unchecked = [doc_id for doc_id in intact if not same_corpus or doc_id not in records]
    compared = [doc_id for doc_id in intact if same_corpus and doc_id in records]
    broken = [doc_id for doc_id in compared if records[doc_id]["status"] != "pass"]
    kept = metrics.Ratio(len(compared) - len(broken), len(compared))
    baseline_engine = baseline.get("engine", {})
    note = (
        f"기준 보고서({baseline_engine.get('name')} {baseline_engine.get('version')}, 평가 묶음 "
        f"{baseline.get('context', {}).get('corpus')})의 무결 문서 {len(intact)}건 가운데 깨진 문서 {len(broken)}건, "
        f"검사불가 {len(unchecked)}건(평가 묶음이 다르거나 이번 결과에 없는 문서)이다. "
        "docparse 0.4.0이 쓴 rea-hwp 0.2.13 단독 채점으로 대신했다(docparse 0.4.0 소스는 이 기계에 없다)."
    )
    if broken:
        shown = ", ".join(broken[:TH82_LISTED_IDS])
        note += f" 깨진 문서(앞 {min(len(broken), TH82_LISTED_IDS)}건): {shown}."
    if kept.value is None:
        return entry | {"status": "unmeasured", "reason": "기준 무결 문서 가운데 이번 결과와 비교할 수 있는 문서가 없다.",
                        "unchecked": len(unchecked), "note": note}  # fmt: skip
    return entry | {"status": "fail" if broken else "pass", "value": kept.value, "hit_total": [kept.hit, kept.total],
                    "broken": broken, "unchecked": len(unchecked), "measured_as": MEASURED["TH-82"],
                    "note": note}  # fmt: skip


def _threshold_entry(
    item: dict[str, Any],
    measured: dict[str, tuple[Any, str]],
    signals: dict[str, int] | None = None,
    measured_records: Sequence[dict[str, Any]] = (),
    view: dict[str, Any] | None = None,
    pdf_only: bool = False,
) -> dict[str, Any]:
    th = item["id"]
    entry = {key: item.get(key) for key in ("metric", "applies_to", "target")}
    if pdf_only and th in _HWP5_ONLY:
        return entry | {
            "status": "unmeasured",
            "reason": "hwp5 전용 지표라 모든 문서가 pdf인 이 묶음에서는 측정하지 않는다.",
        }
    if th not in MEASURED or (th == "TH-04" and not pdf_only):
        return entry | {"status": "unmeasured", "reason": _unmeasured_reason(th)}
    if th in ("TH-16", "TH-17"):
        return _signal_entries(entry, th, signals)
    if th in ("TH-14", "TH-15"):
        return _view_entry(entry, th, view)
    if th == "TH-42":
        mapped = _sum_pairs([r for r in measured_records if "glyph_map" in r], "glyph_map")
        coverage = mapped.value
        if coverage is None:
            return entry | {"status": "unmeasured", "reason": _unmeasured_reason(th)}
        return entry | {"status": "pass" if coverage >= TH42_TARGET else "fail", "value": coverage,
                        "hit_total": [mapped.hit, mapped.total], "threshold": TH42_TARGET,
                        "measured_as": MEASURED[th], "note": "hwp5·pdf 목표 100%를 적용했다."}  # fmt: skip
    if th == "TH-44":
        return _phrase_entry(entry, measured_records)
    value, note = measured[th]
    hit_total = None
    if isinstance(value, metrics.Ratio):
        hit_total = [value.hit, value.total]
        value = value.value
    if value is None:
        return entry | {
            "status": "unmeasured",
            "reason": _unmeasured_reason(th) if th == "TH-13" else "채점한 문서가 없다.",
        }
    target = parse_target(item["target"])
    return entry | {
        "status": "pass" if value >= target else "fail",
        "value": value,
        "hit_total": hit_total,
        "threshold": target,
        "measured_as": MEASURED[th],
        "note": note,
    }


def _office_ratio(records: Sequence[dict[str, Any]], metric: str) -> metrics.Ratio:
    if metric == "integrity":
        return metrics.integrity_ratio([record["status"] for record in records])
    if metric == "page_count":
        same = sum((record.get("conditions") or {}).get("page_count") is True for record in records)
        return metrics.Ratio(same, len(records))
    judged = [record for record in records if record["status"] != "unchecked"]
    if metric == "origin":
        return _sum_pairs(judged, "origin")
    total = metrics.Ratio(0, 0)
    for record in judged:
        if "page_break" in record:
            total += metrics.Ratio(record["page_break"][0], record["page_break"][1])
    return total


def _office_entry(entry: dict[str, Any], th: str, records: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """형식별 몫마다 값과 기준값을 비교한다. 이 묶음에 해당 형식 문서가 하나도 없으면 None이다."""
    targets = [float(value) / 100 for value in _PERCENT_TARGETS.findall(entry["target"] or "")]
    by_format: dict[str, list[dict[str, Any]]] = {}
    for record in records.values():
        by_format.setdefault(record.get("format", ""), []).append(record)
    parts: list[dict[str, Any]] = []
    for fmt, metric, index in OFFICE_PARTS[th]:
        if fmt not in by_format:
            continue
        ratio = _office_ratio(by_format[fmt], metric)
        threshold = targets[index]
        status = "unmeasured" if ratio.value is None else "pass" if ratio.value >= threshold else "fail"
        parts.append({"format": fmt, "metric": metric, "status": status, "value": ratio.value,
                      "hit_total": [ratio.hit, ratio.total], "threshold": threshold,
                      "documents": len(by_format[fmt])})  # fmt: skip
    if not parts:
        return None
    statuses = {part["status"] for part in parts}
    status = "fail" if "fail" in statuses else "unmeasured" if "unmeasured" in statuses else "pass"
    measured_as = "; ".join(
        f"{metric}: {_OFFICE_METRICS[metric]}" for metric in dict.fromkeys(p["metric"] for p in parts)
    )
    values = [part["value"] for part in parts if part["value"] is not None]
    return entry | {"status": status, "value": min(values) if values else None, "parts": parts,
                    "measured_as": measured_as,
                    "note": f"{_OFFICE_NOTES[th]} value는 몫 가운데 가장 작은 값이다. 몫별 값은 parts에 있다."}  # fmt: skip


def _condition_counts(records: dict[str, dict[str, Any]]) -> dict[str, dict[str, int]]:
    failed_by: collections.Counter[str] = collections.Counter()
    only_by: collections.Counter[str] = collections.Counter()
    for record in records.values():
        bad = [name for name, ok in (record.get("conditions") or {}).items() if ok is False]
        failed_by.update(bad)
        if len(bad) == 1:
            only_by[bad[0]] += 1
    return {
        "failed_by": {name: failed_by[name] for name in metrics.CONDITIONS},
        "failed_only_by": {name: only_by[name] for name in metrics.CONDITIONS},
    }


def _integrity_summary(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    statuses = collections.Counter(record["status"] for record in records)
    judged = statuses["pass"] + statuses["fail"]
    page_break = metrics.Ratio(0, 0)
    for record in records:
        if "page_break" in record:
            page_break += metrics.Ratio(record["page_break"][0], record["page_break"][1])
    return {
        "documents": len(records),
        "pass": statuses["pass"],
        "fail": statuses["fail"],
        "unchecked": statuses["unchecked"],
        "integrity": statuses["pass"] / judged if judged else None,
        "page_break": page_break.value if page_break.total else None,
    }


def backend_comparison(records: dict[str, dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """형식별 백엔드 비교표(REQ-ENG-042). 무결 문서 비율과 쪽 나눔 일치율로 시도 순서를 정하는 근거다."""
    groups: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for record in records.values():
        if "layout_backend" in record:
            groups.setdefault(record.get("layout_format", "?"), {}).setdefault(record["layout_backend"], []).append(
                record
            )
    return {
        fmt: {backend: _integrity_summary(rows) for backend, rows in sorted(backends.items())}
        for fmt, backends in sorted(groups.items())
    }


def font_breakdown(records: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """대체 종류별 집계(REQ-FONT-005). 일반 대체가 없는 줄의 실패는 조판 백엔드 탓, 일반 대체 줄과의 차이는 글꼴 탓으로 나눠 읽는다."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for record in records.values():
        if "font_substitution" in record:
            groups.setdefault(record["font_substitution"], []).append(record)
    return {kind: _integrity_summary(rows) for kind, rows in sorted(groups.items())}


def build_report(
    thresholds: list[dict[str, Any]],
    records: dict[str, dict[str, Any]],
    ink: dict[str, Any] | None,
    context: dict[str, Any],
    *,
    viewer: dict[str, int] | None = None,
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    statuses = collections.Counter(record["status"] for record in records.values())
    measured = _measured_values(records, ink)
    signals = _signal_judgment(records)
    page_break = metrics.Ratio(0, 0)
    for record in records.values():
        if "page_break" in record:
            page_break += metrics.Ratio(record["page_break"][0], record["page_break"][1])
    pdf_only = context.get("formats") == ["pdf"]
    entries = {}
    for item in thresholds:
        entry = {key: item.get(key) for key in ("metric", "applies_to", "target")}
        if item["id"] == "TH-18":
            entries["TH-18"] = _viewer_entry(entry, viewer)
        elif item["id"] == "TH-82":
            entries["TH-82"] = _baseline_entry(entry, records, context.get("corpus"), baseline)
        elif item["id"] in OFFICE_PARTS and (office := _office_entry(entry, item["id"], records)) is not None:
            entries[item["id"]] = office
        else:
            view = (ink or {}).get("view")
            entries[item["id"]] = _threshold_entry(item, measured, signals, list(records.values()), view, pdf_only)
    return {
        "format": REPORT_FORMAT,
        "created": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "context": {key: value for key, value in context.items() if key != "engine"},
        "engine": context.get("engine", {}),
        "scorer": {
            "pymupdf": pymupdf.VersionBind,
            "mupdf": pymupdf.VersionFitz,
            "judgment_changes": list(metrics.JUDGMENT_CHANGES),
        },
        "counts": {
            "documents": len(records),
            "pass": statuses["pass"],
            "fail": statuses["fail"],
            "unchecked": statuses["unchecked"],
        },
        "conditions": _condition_counts(records),
        "page_break": {"hit_total": [page_break.hit, page_break.total], "value": page_break.value},
        "backend_comparison": backend_comparison(records),
        "font_breakdown": font_breakdown(records),
        "thresholds": entries,
        "ink": ink,
        "documents": records,
    }


def failing_thresholds(built: dict[str, Any], ids: Sequence[str]) -> list[str]:
    return [th for th in ids if built["thresholds"].get(th, {"status": "unknown"})["status"] != "pass"]


def write(built: dict[str, Any], out: Path) -> None:
    (out / "report.json").write_text(json.dumps(built, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "report.html").write_text(render_html(built), encoding="utf-8")


_CSS = """
body { font-family: sans-serif; margin: 2rem; color: #1f2328; line-height: 1.5; }
table { border-collapse: collapse; margin: 0.5rem 0 1.5rem; font-size: 0.9rem; }
th, td { border: 1px solid #d0d7de; padding: 0.25rem 0.5rem; text-align: left; vertical-align: top; }
th { background: #f6f8fa; }
.pass { color: #1a7f37; font-weight: bold; }
.fail { color: #cf222e; font-weight: bold; }
.unmeasured, .unchecked { color: #9a6700; }
"""


def _cell(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.5f}"
    return html.escape("" if value is None else str(value))


def _rows(headers: Sequence[str], rows: Sequence[Sequence[Any]], status_column: int | None = None) -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = []
    for row in rows:
        cells = []
        for index, value in enumerate(row):
            css = f' class="{html.escape(str(value))}"' if index == status_column else ""
            cells.append(f"<td{css}>{_cell(value)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(body)}</table>"


def _layout_sections(built: dict[str, Any]) -> list[str]:
    """조판 백엔드 형식이 없는 묶음에서는 아무것도 내지 않는다."""
    columns = ("documents", "pass", "fail", "unchecked", "integrity", "page_break")
    headers = ["문서", "통과", "실패", "검사불가", "무결 비율", "쪽 나눔 일치율"]
    sections: list[str] = []
    backends = built.get("backend_comparison") or {}
    if backends:
        rows = [
            (fmt, backend, *(summary[name] for name in columns))
            for fmt, group in backends.items()
            for backend, summary in group.items()
        ]
        sections += ["<h2>형식별 조판 백엔드 비교</h2>", _rows(["형식", "백엔드", *headers], rows)]
    fonts = built.get("font_breakdown") or {}
    if fonts:
        rows = [(kind, *(summary[name] for name in columns)) for kind, summary in fonts.items()]
        sections += ["<h2>글꼴 대체 종류별 집계</h2>", _rows(["대체 종류", *headers], rows)]
    return sections


def render_html(built: dict[str, Any]) -> str:
    counts = built["counts"]
    context = built["context"]
    engine = built["engine"]
    parts = [
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>docengine bench 보고서</title>",
        f"<style>{_CSS}</style></head><body><h1>docengine bench 보고서</h1>",
        (
            f"<p>평가 묶음 {_cell(context.get('corpus'))}의 문서 {counts['documents']}건을 엔진 "
            f"{_cell(engine.get('name'))} {_cell(engine.get('version'))}로 채점했다. 무결 판정 결과는 통과 "
            f"{counts['pass']}건, 실패 {counts['fail']}건, 검사불가 {counts['unchecked']}건이다. 검사불가 문서도 "
            "결과에서 빼지 않았다.</p>"
        ),
        "<h2>엔진과 옵션</h2>",
        _rows(["항목", "값"], [(key, json.dumps(value, ensure_ascii=False)) for key, value in engine.items()]),
        *_layout_sections(built),
        "<h2>17절 기준값</h2>",
        _rows(
            ["TH", "지표", "대상", "기준", "상태", "값", "분자/분모", "비고"],
            [
                (
                    th,
                    entry.get("metric"),
                    entry.get("applies_to"),
                    entry.get("target"),
                    entry["status"],
                    entry.get("value"),
                    "/".join(map(str, entry["hit_total"])) if entry.get("hit_total") else "",
                    entry.get("reason") or entry.get("note"),
                )
                for th, entry in built["thresholds"].items()
            ],
            status_column=4,
        ),
        "<h2>무결 조건별 실패 문서 수</h2>",
        _rows(
            ["조건", "실패 문서", "그 조건 하나로만 실패"],
            [
                (name, built["conditions"]["failed_by"][name], built["conditions"]["failed_only_by"][name])
                for name in metrics.CONDITIONS
            ],
        ),
    ]
    if built["scorer"]["judgment_changes"]:
        parts.append("<h2>16.3 무결 판정을 정밀화한 곳</h2><ul>")
        parts += [f"<li>{html.escape(change)}</li>" for change in built["scorer"]["judgment_changes"]]
        parts.append("</ul>")
    ink = built["ink"]
    if ink:
        parts += [
            "<h2>TH-13 잉크 F1 선별 문서</h2>",
            f"<p>{html.escape(ink['rule'])}</p><p>{html.escape(ink['note'])}</p>",
            _rows(
                ["문서", "유형", "상태", "잉크 F1"],
                [(row["doc_id"], row["profile"], row["status"], row.get("f1")) for row in ink["documents"]],
                status_column=2,
            ),
        ]
    parts += [
        "<h2>문서별 결과</h2>",
        _rows(
            ["문서", "상태", "실패 조건", "쪽/정답 쪽", "재현율(차례대로)", "원점 일치", "사유"],
            [
                (
                    doc_id,
                    record["status"],
                    ", ".join(name for name, ok in (record.get("conditions") or {}).items() if ok is False),
                    f"{record.get('pages')}/{record.get('reference_pages')}",
                    _ratio_text(record.get("order_recall")),
                    _ratio_text(record.get("origin")),
                    record.get("reason"),
                )
                for doc_id, record in built["documents"].items()
            ],
            status_column=1,
        ),
        "</body></html>",
    ]
    return "\n".join(parts)


def _ratio_text(pair: Sequence[int] | None) -> str:
    if not pair:
        return ""
    return f"{pair[0]}/{pair[1]}" + (f" ({pair[0] / pair[1]:.4f})" if pair[1] else "")
