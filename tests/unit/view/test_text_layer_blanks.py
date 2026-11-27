"""대응표 없는 공백 구간의 글 층 상자는 앞뒤 글자 사이에 놓여 같은 줄 글자 상자를 덮지 않는다(REQ-VIEW-010).

줄 전체 상자를 받은 공백 span이 줄 첫머리 글자를 덮으면 뷰어에서 그 줄을 첫 글자부터 끌어 고를 수 없다.
"""

import pytest
from external_inputs import corpus_root

from docengine.engines.hwp import convert
from docengine.view.text_layer import page_spans

pytestmark = pytest.mark.corpus

#: 형식별 뷰어 확인(docs/mission/together.md)에서 줄 첫머리 선택이 빠진 기획재정부 보도자료.
SAMPLE = "public/kr_156489671_196610436.hwp"
#: 두 상자가 이보다 넓게 겹치면 덮는다고 본다(pt). 이웃 상자가 반올림으로 맞닿는 몫을 빼려는 값이다.
OVERLAP_PT = 0.5


def _overlap(a: list[float], b: list[float]) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    return min(width, height)


def test_blank_span_does_not_cover_glyphs_on_its_line() -> None:
    path = corpus_root() / SAMPLE
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes()).canonical
    spans = page_spans(canonical, 1)
    words = [span for span in spans if str(span["text"]).strip()]
    blanks = [span for span in spans if not str(span["text"]).strip()]
    covering = [
        (blank["eid"], blank["off"], word["text"])
        for blank in blanks
        for word in words
        if _overlap(blank["box"], word["box"]) > OVERLAP_PT
    ]
    assert len(blanks) > 50
    assert covering == [], (
        f"공백 {len(blanks)}개 가운데 글자를 덮는 것 {len({c[:2] for c in covering})}개: {covering[:5]}"
    )


def test_blank_span_starts_where_the_previous_glyph_ends() -> None:
    path = corpus_root() / SAMPLE
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes()).canonical
    spans = page_spans(canonical, 1)
    gaps = []
    for before, blank, after in zip(spans, spans[1:], spans[2:], strict=False):
        same_element = before["eid"] == blank["eid"] == after["eid"]
        if not same_element or str(blank["text"]).strip() or not str(before["text"]).strip():
            continue
        gaps.append((blank["box"][0] - before["box"][2], before["text"], blank["off"]))
    assert len(gaps) > 50
    misplaced = [gap for gap in gaps if abs(gap[0]) > 0.01]
    assert misplaced == [], f"앞 글자 끝에서 떨어진 공백 {len(misplaced)}/{len(gaps)}: {misplaced[:5]}"


def test_blank_span_reaches_the_next_glyph_on_its_line() -> None:
    path = corpus_root() / SAMPLE
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes()).canonical
    spans = page_spans(canonical, 1)
    gaps = []
    for before, blank, after in zip(spans, spans[1:], spans[2:], strict=False):
        same_element = before["eid"] == blank["eid"] == after["eid"]
        words_around = str(before["text"]).strip() and str(after["text"]).strip()
        same_line = abs(before["box"][1] - after["box"][1]) < 0.01 and after["box"][0] > before["box"][2]
        if not same_element or str(blank["text"]).strip() or not words_around or not same_line:
            continue
        gaps.append((after["box"][0] - blank["box"][2], blank["box"][2] - blank["box"][0], blank["off"]))
    assert len(gaps) > 50
    short = [gap for gap in gaps if abs(gap[0]) > 0.01]
    assert short == [], f"뒤 글자 앞까지 닿지 않는 공백 {len(short)}/{len(gaps)}(남은 폭, 상자 폭, 위치): {short[:5]}"
