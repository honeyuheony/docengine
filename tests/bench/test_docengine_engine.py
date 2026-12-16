"""비교 대상 「docengine」: 정본에서 만든 엔진 결과가 rea-hwp 단독 러너와 같은 채점 입력을 내는지 본다."""

import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root

from docengine import cli
from docengine.bench import canonical_result, rea_hwp_runner
from docengine.engines.hwp import Conversion, convert
from docengine.engines.hwp.binary import HWP_CORE_VERSION, HwpDocument
from docengine.engines.hwp_layout import RenderOptions, render_pages

#: REA_HWP_CORPUS로 준 H1 말뭉치. 주지 않으면 corpus 표시가 있는 시험을 건너뛴다.
CORPUS = corpus_root()
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
EQUATION_PICTURE = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
#: 한컴 전용 기호(평면 15 PUA)가 든 문서.
HANCOM_SYMBOLS = "oss/rhwp/복학원서.hwp"
SAMPLES = [TEXT, TABLES, EQUATION_PICTURE, HANCOM_SYMBOLS]


def corpus_bytes(relative: str) -> bytes:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path.read_bytes()


@cache
def runner_pages(relative: str) -> list[dict[str, Any]]:
    pages = render_pages(HwpDocument.open(corpus_bytes(relative)), options=RenderOptions.from_environment())
    return [rea_hwp_runner.page_record(page, None) for page in pages]


@cache
def converted(relative: str) -> Conversion:
    return convert(corpus_bytes(relative))


def docengine_pages(relative: str) -> list[dict[str, Any]]:
    canonical = converted(relative).canonical
    lines = canonical_result.line_boxes(canonical.document)
    return [canonical_result.page_record(page, None, lines.get(page.page, ())) for page in canonical.pages or ()]


#: 정본은 pt를 소수 셋째 자리로 반올림해 저장하므로, rea-hwp 원값에서 바로 반올림한 러너와 이만큼 다를 수 있다.
ROUNDING = 0.0021


def glyph_rows(page: dict[str, Any]) -> list[list[Any]]:
    """글줄 번호를 뺀 글자 행(글자, 원점, 크기, 상자, 글꼴 이름)."""
    return [[*row[:8], page["fonts"][row[9]]] for row in page["glyphs"]]


def close(left: Any, right: Any) -> bool:
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(close(a, b) for a, b in zip(left, right, strict=True))
    if isinstance(left, float) and isinstance(right, float):
        return abs(left - right) <= ROUNDING
    return bool(left == right)


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_docengine_glyph_rows_match_rea_hwp_runner(relative: str) -> None:
    expected = [glyph_rows(page) for page in runner_pages(relative)]
    actual = [glyph_rows(page) for page in docengine_pages(relative)]
    assert [len(page) for page in actual] == [len(page) for page in expected]
    differing = [(p, i, a, e) for p, (pa, pe) in enumerate(zip(actual, expected, strict=True))
                 for i, (a, e) in enumerate(zip(pa, pe, strict=True)) if not close(a, e)]  # fmt: skip
    assert differing[:3] == []


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_docengine_page_sizes_and_image_boxes_match_rea_hwp_runner(relative: str) -> None:
    def shape(page: dict[str, Any]) -> list[Any]:
        return [round(page["width"], 3), round(page["height"], 3), page["images"]]

    assert close([shape(p) for p in docengine_pages(relative)], [shape(p) for p in runner_pages(relative)])


#: 위첨자 각주 표시(「*」)가 본문 글줄과 기준선이 달라도 같은 글줄에 든 문서.
SUPERSCRIPT = "oss/rhwp/issue6132__156482639_startup_ir_contest.hwp"


@cache
def scene_lines(relative: str) -> list[list[str | None]]:
    """쪽마다 rea-hwp 글줄의 문단 원본 위치(쪽 번호·바탕쪽 글줄은 None)."""
    pages = render_pages(HwpDocument.open(corpus_bytes(relative)), options=RenderOptions.from_environment())
    return [[line.paragraph for line in page.text_lines] for page in pages]


def line_groups(page: dict[str, Any], kept: set[int]) -> set[frozenset[int]]:
    groups: dict[int, set[int]] = {}
    for index, row in enumerate(page["glyphs"]):
        if row[8] is not None and index in kept:
            groups.setdefault(row[8], set()).add(index)
    return {frozenset(group) for group in groups.values()}


@pytest.mark.parametrize("relative", [TEXT, SUPERSCRIPT, HANCOM_SYMBOLS])
@pytest.mark.corpus
def test_docengine_line_groups_match_rea_hwp_runner_on_paragraph_lines(relative: str) -> None:
    # 쪽 번호·바탕쪽 글줄은 rea-hwp가 문단 없이 내고 정본에 아직 소유 요소가 없어 비교에서 뺀다.
    # 글자처럼 놓인 수식 글자는 정본 글줄 상자에 기준선이 없어 러너의 기준선 규칙을 옮길 수 없다(수식 문서는 표본에서 뺌).
    differing = []
    pages = zip(docengine_pages(relative), runner_pages(relative), scene_lines(relative), strict=True)
    for number, (actual, expected, paragraphs) in enumerate(pages, start=1):
        kept = {i for i, row in enumerate(expected["glyphs"]) if row[8] is not None and paragraphs[row[8]] is not None}
        if line_groups(actual, kept) != line_groups(expected, kept):
            differing.append(number)
    assert differing == []


@pytest.mark.corpus
def test_bench_command_scores_first_h1_document_with_docengine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REA_HWP_CORPUS", str(CORPUS))
    out = tmp_path / "h1"
    code = cli.main(["bench", "--corpus", "h1", "--engine", "docengine", "--out", str(out), "--limit", "1"])
    saved = json.loads((out / "report.json").read_text(encoding="utf-8"))
    record = saved["documents"]["h1:oss/rhwp/143E433F503322BD33"]
    assert code == 0
    assert record["status"] == "pass", record
    assert record["reference_pages"] == record["pages"] == 1
    assert saved["engine"]["name"] == "docengine"
    assert saved["engine"]["engines"] == [{"name": "rea-hwp", "role": "main", "version": HWP_CORE_VERSION}]
    assert saved["ink"]["documents"][0]["status"] == "measured"
    assert record["predicted_broken"] is False
    assert saved["thresholds"]["TH-15"]["hit_total"] == [1, 1]
    assert saved["thresholds"]["TH-14"]["value"] <= 5.0
    assert saved["thresholds"]["TH-17"]["counts"] == {
        "true_positive": 0, "false_negative": 0, "false_positive": 0, "true_negative": 1
    }  # fmt: skip
    assert 50.0 < saved["ink"]["f1"] <= 100.0
    assert record["phrase_hits"][1] + record["phrase_hits"][2] == 20
    assert saved["thresholds"]["TH-44"]["hit_total"] == record["phrase_hits"][:2]


@pytest.mark.parametrize("char", ["\U000f012b", "\U000ffffd", "\uf09f", "\uf020", "\uf000", "가", "A"])
def test_symbol_text_matches_rea_hwp_runner(char: str) -> None:
    assert canonical_result.symbol_text(char) == rea_hwp_runner.symbol_text(char)


def test_failed_docengine_render_is_predicted_broken(tmp_path: Path) -> None:
    from docengine.bench import docengine_adapter
    from docengine.bench.result import read_engine_result

    broken = tmp_path / "broken.hwp"
    broken.write_bytes(b"not a hwp file")
    output = tmp_path / "out.json"
    docengine_adapter.render(broken, None, "t:broken", output, None)
    result = read_engine_result(output)
    assert (result.rendered, result.broken) == (False, True)


@pytest.mark.corpus
def test_glyph_map_coverage_counts_letters_of_laid_out_paragraphs() -> None:
    mapped, letters = canonical_result.glyph_map_coverage(converted(TABLES).canonical.document)
    assert letters > 1000
    assert mapped / letters >= 0.95
