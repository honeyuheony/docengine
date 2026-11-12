"""REQ-MOD-011: 문단 안 글자 구간마다 굵기·기울임·밑줄·취소선·위아래 첨자·색·글꼴·크기를 가진다.

구간 서식을 쪽 모델에 실제로 그려진 글자 조각(대응표로 이은 글자)의 크기·굵기·기울임·색과 대조한다.
"""

import os
from pathlib import Path

import pytest

from docengine.engines.hwp import convert
from docengine.model import TEXT_BLOCK_KINDS, GlyphRun, iter_all_elements, iter_draw_items

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
SAMPLES = [
    "oss/rhwp/143E433F503322BD33.hwp",
    "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/charshape.hwp",
]


@pytest.mark.parametrize("relative", SAMPLES)
def test_req_mod_011_runs_cover_text_and_match_drawn_glyphs(relative: str) -> None:
    path = CORPUS / relative
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes()).canonical
    glyph_runs = {i.id: i for p in canonical.pages or () for i in iter_draw_items(p.items) if isinstance(i, GlyphRun)}
    checked = 0
    for element in iter_all_elements(canonical.document):
        if element.kind not in TEXT_BLOCK_KINDS or not element.text:
            continue
        assert [r.start for r in element.runs[:1]] == [0] and element.runs[-1].end == len(element.text), element.id
        assert all(a.end == b.start for a, b in zip(element.runs, element.runs[1:], strict=False)), element.id
        for entry in element.glyph_map:
            drawn = glyph_runs[entry.run]
            run = next(r for r in element.runs if r.start <= entry.start < r.end)
            char = element.text[entry.start]
            if char.isspace():
                continue
            assert (run.bold, run.italic, run.color) == (drawn.bold, drawn.italic, drawn.color), (
                element.id,
                entry.start,
            )
            if "가" <= char <= "힣" and run.script is None:
                # size는 한글 글자가 그려지는 크기다(기준 크기 × 한글 상대 크기).
                assert run.size == pytest.approx(drawn.size, abs=0.01), (element.id, entry.start, run, drawn.size)
                checked += 1
    assert checked > 10


def test_req_mod_011_sample_has_bold_italic_and_underlined_runs() -> None:
    canonical = convert((CORPUS / SAMPLES[1]).read_bytes()).canonical
    runs = [r for e in iter_all_elements(canonical.document) for r in e.runs]

    assert any(r.bold for r in runs) and any(r.italic for r in runs) and any(r.underline for r in runs)
