"""REQ-VIEW-001·010·011·012, REQ-NFR-012: 정본에서 쪽 HTML과 투명 글 층을 만든다.

글 층의 글자 묶음은 data-eid(요소 id)와 data-off(요소 글 안 시작 글자 번호)를 가지고, 쪽 출력에는 script·이벤트 속성·외부 URL이 없다.
"""

import re
import xml.etree.ElementTree as ET
from functools import cache
from html.parser import HTMLParser

import pytest
from external_inputs import corpus_root

from docengine.engines.hwp import Conversion, convert
from docengine.model import Kind, iter_all_elements
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import model_page_text, text_layer

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


@cache
def converted() -> Conversion:
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


class Spans(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.spans: list[tuple[str, int, str]] = []
        self._open: list[tuple[str, int] | None] = []
        self.tags: list[tuple[str, list[tuple[str, str | None]]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, attrs))
        found = dict(attrs)
        if tag == "span" and "data-eid" in found:
            self._open.append((found["data-eid"] or "", int(found["data-off"] or "0")))
            self.spans.append((found["data-eid"] or "", int(found["data-off"] or "0"), ""))
        else:
            self._open.append(None)

    def handle_endtag(self, tag: str) -> None:
        if self._open:
            self._open.pop()

    def handle_data(self, data: str) -> None:
        if self._open and self._open[-1] is not None and self.spans:
            eid, off, text = self.spans[-1]
            self.spans[-1] = (eid, off, text + data)


def parsed(html: str) -> Spans:
    parser = Spans()
    parser.feed(html)
    return parser


def test_req_view_010_text_layer_spans_carry_element_id_and_offset_of_their_text() -> None:
    canonical = converted().canonical
    texts = {e.id: e.text or "" for e in iter_all_elements(canonical.document)}
    spans = parsed(text_layer(canonical, 1)).spans
    assert len(spans) > 20
    for eid, off, text in spans:
        assert texts[eid][off : off + len(text)] == text, (eid, off, text)


def test_req_view_011_text_layer_in_document_order_reads_the_model_page_text() -> None:
    canonical = converted().canonical
    for page in canonical.pages or ():
        layer = "".join(text for _, _, text in parsed(text_layer(canonical, page.page)).spans)
        assert "".join(layer.split()) == "".join(model_page_text(canonical, page.page).split()), page.page


def test_req_view_011_model_page_text_holds_every_drawn_paragraph_once() -> None:
    canonical = converted().canonical
    pages = canonical.pages or ()
    whole = "".join("".join(model_page_text(canonical, p.page).split()) for p in pages)
    expected = "".join(
        "".join((e.text or "").split())
        for e in iter_all_elements(
            type(canonical.document)(canonical.document.body, (), canonical.document.notes, (), 0.0)
        )
        if e.kind in (Kind.PARAGRAPH, Kind.HEADING, Kind.CAPTION) and e.anchors
    )
    assert whole == expected


def test_req_view_001_page_html_is_absolute_positioned_page_of_page_size() -> None:
    canonical = converted().canonical
    page = (canonical.pages or ())[0]
    html = page_html(page, converted().images, text_layer(canonical, page.page))
    assert f"width:{page.width:g}pt" in html.replace(" ", "") and f"height:{page.height:g}pt" in html.replace(" ", "")
    drawn = re.findall(r'<span class="g"[^>]*>(?:<i[^>]*></i>)?([^<]*)</span>', html)
    svg_letters = [
        t.text for t in ET.fromstring(page_svg(page, converted().images)).iter("{http://www.w3.org/2000/svg}text")
    ]
    assert "".join(drawn) == "".join(t or "" for t in svg_letters)


def test_req_nfr_012_page_outputs_have_no_script_event_or_external_url() -> None:
    canonical = converted().canonical
    for page in canonical.pages or ():
        for output in (
            page_html(page, converted().images, text_layer(canonical, page.page)),
            page_svg(page, converted().images),
        ):
            lowered = output.lower()
            assert "<script" not in lowered
            assert not re.search(r"\son[a-z]+\s*=", lowered)
            assert not re.search(r"(href|src)\s*=\s*\"(?!data:|#)", lowered)
            assert "http://" not in lowered.replace('xmlns="http://www.w3.org/2000/svg"', "")
            assert "https://" not in lowered
