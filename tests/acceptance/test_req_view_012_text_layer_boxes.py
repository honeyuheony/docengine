"""REQ-VIEW-012: 브라우저에 그린 글 층의 글자 상자는 쪽 모델의 글자 상자와 가로·세로 모두 1pt 안에 있다."""

import tempfile
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine.bench.browser import Browser
from docengine.engines.hwp import convert
from docengine.view.html import page_html
from docengine.view.text_layer import page_spans, text_layer

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
#: 정의서 REQ-VIEW-012의 허용 오차(pt).
TOLERANCE_PT = 1.0
#: CSS 1px = 0.75pt.
PT_PER_PX = 0.75
SPAN_RECTS = """() => [...document.querySelectorAll('.tl span')].map(s => {
  const r = s.getBoundingClientRect();
  return [s.dataset.eid, Number(s.dataset.off), r.left, r.top, r.right, r.bottom];
})"""


def test_req_view_012_text_layer_boxes_match_page_model_boxes() -> None:
    path = CORPUS / TEXT
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    conversion = convert(path.read_bytes())
    canonical = conversion.canonical
    page = (canonical.pages or ())[0]
    expected = {(s["eid"], s["off"]): s["box"] for s in page_spans(canonical, page.page)}
    html = page_html(page, conversion.images, text_layer(canonical, page.page))

    with tempfile.TemporaryDirectory() as folder, Browser() as browser:
        target = Path(folder) / "page.html"
        target.write_text(html, encoding="utf-8")
        opened = browser._open(target, page.width, page.height)  # 점수판 브라우저의 쪽 열기를 그대로 쓴다
        try:
            rects = opened.evaluate(SPAN_RECTS)
        finally:
            opened.close()

    assert len(rects) == len(expected) > 20
    worst = max(
        (
            max(abs(got * PT_PER_PX - want) for got, want in zip(rect[2:], expected[(rect[0], rect[1])], strict=True)),
            rect[:2],
        )
        for rect in rects
    )
    edges = [[round(g * PT_PER_PX - w, 1) for g, w in zip(r[2:], expected[(r[0], r[1])], strict=True)] for r in rects]
    assert worst[0] <= TOLERANCE_PT, (worst, edges[:8])
