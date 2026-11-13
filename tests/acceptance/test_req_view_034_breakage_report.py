"""REQ-VIEW-034: 깨짐 집계 명령은 형식·엔진·신호·글꼴 이름·컨트롤 종류별 빈도를 내고 문서 글을 내보내지 않는다."""

import json
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine import cli
from docengine.engines.hwp import convert
from docengine.model import Canonical, GlyphRun, iter_all_elements, iter_draw_items, to_json
from docengine.view.breakage import is_broken

CORPUS = corpus_root()
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
FIELDS = "oss/hwplib/sample_hwp__setting-fields.hwp"


def report_of(folder: Path, capsys: pytest.CaptureFixture[str], names: list[str]) -> tuple[dict, str, list[Canonical]]:  # type: ignore[type-arg]
    canonicals = []
    for number, name in enumerate(names):
        canonical = convert((CORPUS / name).read_bytes()).canonical
        (folder / f"{number}.json").write_text(to_json(canonical), encoding="utf-8")
        canonicals.append(canonical)
    capsys.readouterr()
    assert cli.main(["breakage-report", str(folder)]) == 0
    out = capsys.readouterr().out
    return json.loads(out), out, canonicals


@pytest.mark.corpus
def test_req_view_034_report_counts_formats_engines_signals_fonts_and_controls(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report, _, canonicals = report_of(tmp_path, capsys, [TABLES, FIELDS])
    assert report["documents"] == 2
    assert report["formats"] == {"hwp5": 2}
    assert report["engines"] == {canonicals[0].engine_log.engines[0].name: 2}
    runs = [
        item.font_name
        for canonical in canonicals
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    ]
    assert sum(report["fonts"].values()) == len(runs)
    assert report["controls"]["table"] == sum(
        e.kind.value == "table" for canonical in canonicals for e in iter_all_elements(canonical.document)
    )
    assert report["controls"]["table"] >= 1
    assert "paragraph" not in report["controls"]
    pages = [s for canonical in canonicals for s in canonical.breakage]
    assert sum(report["signals"].values()) >= sum(is_broken(s) for s in pages)


@pytest.mark.corpus
def test_req_view_034_output_has_no_document_text(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, out, canonicals = report_of(tmp_path, capsys, [TABLES, FIELDS])
    # 숫자뿐인 칸은 빈도 값과 우연히 같을 수 있어 글자가 든 글만 본다.
    texts = {
        compact
        for canonical in canonicals
        for e in iter_all_elements(canonical.document)
        if len(compact := "".join((e.text or "").split())) >= 2 and any(c.isalpha() for c in compact)
    }
    assert texts
    plain = "".join(out.split())
    assert [text for text in texts if text in plain] == []


def test_req_view_034_empty_folder_reports_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["breakage-report", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["documents"] == 0 and report["controls"] == {} and report["fonts"] == {}
