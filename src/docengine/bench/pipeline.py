"""평가 묶음을 문서마다 엔진으로 그려 채점하고, 선별 문서의 잉크 F1을 더해 보고서를 쓴다."""

from __future__ import annotations

import concurrent.futures
import hashlib
import multiprocessing
import signal
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import FrameType, ModuleType
from typing import Any

from docengine.bench import docengine_adapter, ink, metrics, rea_hwp_adapter, report
from docengine.bench.corpus import CorpusDocument, load_manifest
from docengine.bench.phrases import phrase_hits
from docengine.bench.reference import (
    ReferencePage,
    count_table_pages,
    merge_effect_strikes,
    read_reference,
    reference_page_count,
)
from docengine.bench.result import EngineResult, read_engine_result
from docengine.bench.selection import MAX_PAGES, SELECTION_RULE, DocumentFeatures, select_ink_documents

#: 채점 코드 자체의 상한. 넘으면 그 문서를 검사불가로 센다. 검증 안 됨: tools/m0/h1_integrity.py와 같게 정한 값.
CHECK_TIMEOUT_SECONDS = 900
INK_NOTE = (
    "요구사항 정의서 부록 A.2의 선별 10건 목록이 없어 이 평가 묶음에서 위 규칙으로 다시 골랐다. 문서도 래스터화 도구도 "
    "다르므로 부록 A.2의 rea-hwp 97.1과 바로 비교할 수 없다."
)


#: 비교 대상 이름(docengine bench --engine) → 엔진 어댑터 모듈(render, ENGINE, RENDER_TIMEOUT_SECONDS).
ADAPTERS: dict[str, ModuleType] = {"docengine": docengine_adapter, "rea-hwp": rea_hwp_adapter}


class _CheckTimeout(Exception):
    pass


def _on_alarm(signum: int, frame: FrameType | None) -> None:
    raise _CheckTimeout


def result_key(doc_id: str) -> str:
    return hashlib.sha256(doc_id.encode("utf-8")).hexdigest()[:20]


def _features(reference: Sequence[ReferencePage], path: Path) -> dict[str, Any]:
    pictures = any(
        not metrics.is_glyph_image(image, [char.box for char in page.chars])
        for page in reference
        for image in page.images
    )
    equation = any(char.font.upper().startswith("HYHWPEQ") for page in reference for char in page.chars)
    table = count_table_pages(path, MAX_PAGES) > 0 if len(reference) <= MAX_PAGES else None
    return {"pages": len(reference), "table": table, "image": pictures, "equation": equation}


def _chars(pages: Sequence[Sequence[Any]]) -> list[str]:
    return [char.char for page in pages for char in page]


def _score(result: EngineResult, reference: Sequence[ReferencePage]) -> dict[str, Any]:
    reference_chars = [page.chars for page in reference]
    rendered = [merge_effect_strikes(page.glyphs) for page in result.pages]
    verdict = metrics.integrity(result, reference)
    page_break = metrics.page_break_match(
        [[c.char for c in page] for page in reference_chars], [[g.char for g in page] for page in rendered]
    )
    order = metrics.ordered_char_recall(_chars(reference_chars), _chars(rendered))
    origin = metrics.glyph_origin_match(reference_chars, rendered)
    return {
        "status": "pass" if verdict.passed else "fail",
        "conditions": verdict.conditions,
        "details": verdict.details,
        "order_recall": [order.hit, order.total],
        "origin": [origin.hit, origin.total],
        "page_break": [page_break.ratio.hit, page_break.ratio.total, page_break.first_mismatch],
    }


def _unscored(record: dict[str, Any], problem: str) -> dict[str, Any]:
    """채점이 중간에 실패한 문서. 그리기 실패로 이미 정해진 판정은 그대로 두고, 나머지는 검사불가로 센다."""
    if record.get("status") == "fail":
        return {"reason": f"{record['reason']}; {problem}(재현율·원점 일치 분모에 정답 글자를 넣지 못함)"}
    return {"status": "unchecked", "reason": problem}


def score_document(document: CorpusDocument, out: Path, engine: str = "rea-hwp") -> dict[str, Any]:
    started = time.monotonic()
    record: dict[str, Any] = {"result_file": f"results/{result_key(document.doc_id)}.json"}
    if not document.path.exists():
        return record | {"status": "unchecked", "reason": f"문서 파일 없음: {document.path}"}
    if not document.reference.exists():
        return record | {"status": "unchecked", "reason": f"정답 PDF 없음: {document.reference}"}
    record["format"] = document.format
    result_path = out / record["result_file"]
    ADAPTERS[engine].render(document.path, document.password, document.doc_id, result_path, None)
    signal.signal(signal.SIGALRM, _on_alarm)
    signal.alarm(CHECK_TIMEOUT_SECONDS)
    try:
        result = read_engine_result(result_path)
        record["render_seconds"] = result.render_seconds
        if result.broken is not None:
            record["predicted_broken"] = result.broken
        if result.glyph_map is not None:
            record["glyph_map"] = list(result.glyph_map)
        for name in ("layout_backend", "layout_format", "font_substitution"):
            if (value := getattr(result, name)) is not None:
                record[name] = value
        if result.substituted_fonts is not None:
            record["substituted_fonts"] = [list(font) for font in result.substituted_fonts]
        if not result.rendered:
            # 그리기 실패는 정답 PDF 없이도 무결 실패로 정해진다. 정답 읽기가 실패해도 이 판정은 남긴다.
            verdict = metrics.integrity(result, [])
            record |= {"status": "fail", "conditions": verdict.conditions, "reason": result.error}
        # 그리기 판정 뒤에 센다. 정답 PDF가 깨져도 그리기 실패 판정은 남는다.
        record["truth_pages"] = reference_page_count(document.reference)
        reference = read_reference(document.reference)
        record |= _score(result, reference)
        if result.phrases is not None:
            record["phrase_hits"] = list(phrase_hits(result.phrases, reference))
        record |= {
            "pages": len(result.pages) if result.rendered else None,
            "reference_pages": len(reference),
            "features": _features(reference, document.reference),
        }
    except _CheckTimeout:
        record |= _unscored(record, f"채점 {CHECK_TIMEOUT_SECONDS}초 넘음")
    except Exception as error:  # noqa: BLE001 - 채점 코드가 실패한 문서는 빼지 않고 검사불가로 센다(REQ-QA-004).
        record |= _unscored(record, f"채점 실패: {type(error).__name__}: {error}")
    finally:
        signal.alarm(0)
    record["seconds"] = round(time.monotonic() - started, 2)
    return record


@dataclass
class _ViewScore:
    """쪽 SVG·쪽 HTML을 같은 브라우저로 그린 잉크 점수(TH-14)와 복사 글이 맞은 쪽 수(TH-15)."""

    svg: metrics.InkScore
    html: metrics.InkScore
    copied: int
    pages: int


def _ink_document(document: CorpusDocument, out: Path, engine: str) -> tuple[metrics.InkScore, _ViewScore | None]:
    key = result_key(document.doc_id)
    result_path = out / "ink" / f"{key}.json"
    ADAPTERS[engine].render(document.path, document.password, document.doc_id, result_path, out / "ink" / key)
    result = read_engine_result(result_path)
    reference = ink.pdf_ink_masks(document.reference)
    rendered = [ink.svg_ink_mask(page.svg) for page in result.pages if page.svg is not None]
    return metrics.ink_f1(reference, rendered), _view_document(result.pages, reference)


def _view_document(pages: Sequence[Any], reference: list[metrics.InkMask]) -> _ViewScore | None:
    viewed = [page for page in pages if page.svg is not None and page.html is not None]
    if not viewed or len(viewed) != len(pages):
        return None
    from docengine.bench.browser import Browser

    with Browser() as browser:
        svg = [browser.ink_mask(page.svg, page.width, page.height) for page in viewed]
        html = [browser.ink_mask(page.html, page.width, page.height) for page in viewed]
        copies = [browser.select_all_text(page.html) for page in viewed]
    same = sum(
        "".join(copy.split()) == "".join((page.model_text or "").split())
        for copy, page in zip(copies, viewed, strict=True)
    )
    return _ViewScore(metrics.ink_f1(reference, svg), metrics.ink_f1(reference, html), same, len(viewed))


def score_ink(
    documents: dict[str, CorpusDocument], records: dict[str, dict[str, Any]], out: Path, engine: str = "rea-hwp"
) -> dict[str, Any]:
    candidates = [
        (doc_id, documents[doc_id].sha256, DocumentFeatures(**record["features"]))
        for doc_id, record in records.items()
        if "features" in record and record["features"]["table"] is not None
    ]
    chosen = select_ink_documents(candidates)
    total = metrics.InkScore()
    view_svg, view_html = metrics.InkScore(), metrics.InkScore()
    copied = viewed_pages = viewed = view_unchecked = 0
    rows: list[dict[str, Any]] = []
    for doc_id, profile in chosen:
        try:
            score, view = _ink_document(documents[doc_id], out, engine)
        except Exception as error:  # noqa: BLE001 - 래스터화가 실패한 선별 문서는 검사불가로 남기고 합산에서 뺀다.
            rows.append({"doc_id": doc_id, "profile": profile, "status": "unchecked", "reason": f"{error}"})
            view_unchecked += 1
            continue
        total += score
        row: dict[str, Any] = {"doc_id": doc_id, "profile": profile, "status": "measured", "f1": score.f1}
        if view is not None:
            view_svg, view_html = view_svg + view.svg, view_html + view.html
            copied, viewed_pages, viewed = copied + view.copied, viewed_pages + view.pages, viewed + 1
            row |= {"browser_svg_f1": view.svg.f1, "html_f1": view.html.f1, "copy_pages": [view.copied, view.pages]}
        rows.append(row)
    measured = sum(row["status"] == "measured" for row in rows)
    return {
        "rule": SELECTION_RULE,
        "note": INK_NOTE,
        "documents": rows,
        "f1": total.f1 if measured else None,
        "recall": total.recall if measured else None,
        "precision": total.precision if measured else None,
        "unchecked": len(rows) - measured,
        "view": {
            "svg_f1": view_svg.f1,
            "html_f1": view_html.f1,
            "copy_pages": [copied, viewed_pages],
            "measured": viewed,
            "unchecked": view_unchecked,
        }
        if viewed
        else None,
    }


def _score_all(chosen: list[CorpusDocument], out: Path, jobs: int, engine: str) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    context = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(max_workers=max(jobs, 1), mp_context=context) as pool:
        futures = {pool.submit(score_document, document, out, engine): document for document in chosen}
        for future in concurrent.futures.as_completed(futures):
            document = futures[future]
            try:
                records[document.doc_id] = future.result()
            except Exception as error:  # noqa: BLE001 - 채점 프로세스가 죽은 문서도 검사불가로 남긴다(REQ-QA-004).
                reason = f"채점 프로세스 실패: {type(error).__name__}: {error}"
                records[document.doc_id] = {"status": "unchecked", "reason": reason}
    return {document.doc_id: records[document.doc_id] for document in chosen}


def run_bench(
    *,
    manifest: Path,
    root: Path,
    out: Path,
    corpus: str,
    limit: int,
    jobs: int,
    engine: str = "rea-hwp",
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    chosen = load_manifest(manifest, root)
    if limit:
        chosen = chosen[:limit]
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    records = _score_all(chosen, out, jobs, engine)
    ink_result = score_ink({document.doc_id: document for document in chosen}, records, out, engine)
    description = _engine_description(out, records, engine)
    context = {
        "corpus": corpus,
        "formats": sorted({document.format for document in chosen}),
        "manifest": str(manifest),
        "root": str(root),
        "limit": limit,
        "jobs": jobs,
        "engine": description,
        "seconds": round(time.monotonic() - started, 1),
    }
    thresholds = report.load_thresholds(report.REQUIREMENTS)
    viewer = report.measure_viewer_bundle(report.VIEWER_DIST)
    built = report.build_report(thresholds, records, ink_result, context, viewer=viewer, baseline=baseline)
    report.write(built, out)
    return built


def _engine_description(out: Path, records: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    adapter = ADAPTERS[name]
    engine: dict[str, Any] = dict(adapter.ENGINE) | {"render_timeout_seconds": adapter.RENDER_TIMEOUT_SECONDS}
    for record in records.values():
        path = out / record.get("result_file", "")
        if record.get("status") != "unchecked" and path.is_file():
            engine |= read_engine_result(path).engine
            if "version" in engine:
                break
    return engine
