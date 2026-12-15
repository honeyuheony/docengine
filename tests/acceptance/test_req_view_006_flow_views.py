"""REQ-VIEW-006: html은 정적 HTML로, md는 HTML로, txt는 고정폭 글로, csv는 격자 보기로 보인다. TH-09의 깨짐 판정은 0건이다."""

import dataclasses
import re
import time
from html.parser import HTMLParser

import pytest
from starlette.testclient import TestClient

from docengine import api
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    Canonical,
    ColumnWidth,
    Element,
    GridAnchor,
    GridCell,
    Kind,
    Method,
    Page,
    Sheet,
    iter_all_elements,
    to_json,
)
from docengine.server import ServerConfig, create_app
from docengine.view.breakage import document_broken
from docengine.view.flow import flow_css

HOSTILE_HTML = """<!doctype html><html><head><title>t</title>
<script src="http://evil.example/a.js">alert(1)</script>
<link rel="stylesheet" href="http://evil.example/a.css"><style>body{background:url(http://evil.example/b.png)}</style>
</head><body onload="alert(2)">
<h2 onclick="alert(3)">제목</h2>
<p style="background:url(http://evil.example/c.png)">본문 <b>굵게</b>
<a href="javascript:alert(4)">링크</a></p>
<img src="http://evil.example/d.png" alt="대체" onerror="alert(5)">
<iframe src="http://evil.example/e"></iframe>
<table><tr><th>가</th><td rowspan="2">나</td></tr><tr><td>다</td></tr></table>
</body></html>""".encode()
MARKDOWN = "# 제목\n\n본문 **굵게** `코드`\n\n- 하나\n- 둘\n\n1. 첫째\n\n> 인용\n\n<script>alert(1)</script>\n\n```\nprint(1)\n```\n"
CSV = b"a,b\n1,2\n<script>x</script>,y\n"


class Parsed(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str | None]] = []
        self.spans: list[tuple[str, int, str]] = []
        self._span: tuple[str, int] | None = None
        self.text: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attrs.extend(attrs)
        values = dict(attrs)
        if tag == "span" and "data-eid" in values:
            self._span = (str(values["data-eid"]), int(str(values["data-off"])))

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        if self._span:
            self.spans.append((*self._span, data))

    def handle_endtag(self, tag: str) -> None:
        if tag == "span":
            self._span = None


def view(content: bytes, name: str) -> Parsed:
    return Parsed(api.render_page(api.parse(content, filename=name), 0, "html"))


def test_req_view_006_html_view_has_no_script_event_or_external_resource() -> None:
    html = api.render_page(api.parse(HOSTILE_HTML, filename="a.html"), 0, "html")
    parsed = Parsed(html)
    assert not {"script", "iframe", "img", "object", "embed", "a", "style"} & set(parsed.tags)
    assert parsed.tags.count("link") == 1
    assert '<link rel="stylesheet" href="flow.css">' in html
    assert [name for name, _ in parsed.attrs if name.startswith("on") or name == "style"] == []
    assert not re.search(r"evil\.example|javascript:|url\(", html)
    assert "alert(" not in html


def test_req_view_006_html_view_keeps_structure_and_text() -> None:
    parsed = view(HOSTILE_HTML, "a.html")
    assert {"h2", "p", "strong", "table", "th", "td"} <= set(parsed.tags)
    assert ("rowspan", "2") in parsed.attrs
    assert {"제목", "가", "나", "다"} <= {text for _, _, text in parsed.spans}
    assert "대체" in "".join(parsed.text)


def test_req_view_006_md_is_drawn_as_html_and_raw_html_stays_text() -> None:
    html = api.render_page(api.parse(MARKDOWN.encode(), filename="a.md"), 0, "html")
    parsed = Parsed(html)
    assert {"h1", "strong", "ul", "ol", "li", "blockquote", "pre"} <= set(parsed.tags)
    assert "script" not in parsed.tags
    assert "&lt;script&gt;" in html


def test_req_view_006_txt_is_fixed_width_text_with_line_breaks_kept() -> None:
    canonical = api.parse("첫째 줄\n\n<b>둘째</b>\n".encode(), filename="a.txt")
    html = api.render_page(canonical, 0, "html")
    parsed = Parsed(html)
    assert "pre" in parsed.tags and "b" not in parsed.tags
    assert "monospace" in flow_css(canonical)
    assert "<b>둘째</b>" in "".join(parsed.text)
    assert "\n\n" in html.split("<pre>")[1]


def test_req_view_006_csv_is_a_grid_with_one_cell_per_value() -> None:
    html = api.render_page(api.parse(CSV, filename="a.csv"), 0, "html")
    parsed = Parsed(html)
    assert parsed.tags.count("tr") == 3 and parsed.tags.count("td") == 6
    assert "script" not in parsed.tags and "&lt;script&gt;" in html
    assert ("data-sheet", "Sheet1") in parsed.attrs


def test_req_view_006_document_with_pages_keeps_page_view_even_with_grids() -> None:
    canonical = api.parse(CSV, filename="a.csv")
    page = Page(1, 100.0, 100.0, ())
    with_pages = dataclasses.replace(canonical, pages=(page,))
    assert "data-sheet" not in api.render_page(with_pages, 1, "html")


def sheet_canonical(sheet: Sheet, *elements: Element) -> Canonical:
    canonical = api.parse(CSV, filename="a.csv")
    document = dataclasses.replace(canonical.document, body=elements)
    return dataclasses.replace(canonical, grids=(sheet,), document=document)


def test_req_view_005_merged_cell_keeps_its_element_link() -> None:
    cell = GridCell("A1", "값", "값")
    element = Element(
        "m", Kind.TABLE_CELL, "m", Method.SOURCE_STRUCTURE, (), text="값", grid_anchor=GridAnchor("S", "A1:B1")
    )
    html = api.render_sheet(sheet_canonical(Sheet("S", (cell,), merges=("A1:B1",)), element), "S")
    assert 'data-eid="m"' in html and 'colspan="2"' in html


def test_req_view_005_column_width_lands_on_its_column_and_stays_within_used_columns() -> None:
    cells = (GridCell("A1", "a", "a"), GridCell("C1", "c", "c"))
    widths = (ColumnWidth(3, 40.0), ColumnWidth(16384, 9.0))
    canonical = sheet_canonical(Sheet("S", cells, col_widths=widths))
    html = api.render_sheet(canonical, "S")
    assert html.count("<col") == 3
    assert re.search(r'<col><col><col class="de-w0">', html)
    assert ".de-w0{width:40ch}" in flow_css(canonical)


def test_req_view_005_frozen_cells_have_sticky_offsets() -> None:
    cells = tuple(GridCell(ref, ref, ref) for ref in ("A1", "A2", "A3"))
    canonical = sheet_canonical(Sheet("S", cells, frozen_rows=2))
    html = api.render_sheet(canonical, "S")
    css = flow_css(canonical)
    assert re.search(r'class="frozen de-ft0"', html)
    assert re.search(r'class="frozen de-ft1"', html)
    assert ".de-ft0{top:0pt}" in css and ".de-ft1{top:15pt}" in css


def test_req_view_006_csv_sheet_can_be_rendered_by_name() -> None:
    canonical = api.parse(CSV, filename="a.csv")
    assert Parsed(api.render_sheet(canonical, "Sheet1")).tags.count("td") == 6
    with pytest.raises(ParseError) as info:
        api.render_sheet(canonical, "없는 시트")
    assert info.value.code is ErrorCode.CORRUPT


@pytest.mark.parametrize(("content", "name"), [(HOSTILE_HTML, "a.html"), (MARKDOWN.encode(), "a.md")])
def test_req_view_006_span_offsets_point_at_the_element_text(content: bytes, name: str) -> None:
    canonical = api.parse(content, filename=name)
    elements = {e.id: e for e in iter_all_elements(canonical.document)}
    spans = Parsed(api.render_page(canonical, 0, "html")).spans
    assert spans
    for eid, offset, text in spans:
        assert (elements[eid].text or "")[offset : offset + len(text)] == text


@pytest.mark.parametrize(
    ("content", "name"), [(HOSTILE_HTML, "a.html"), (MARKDOWN.encode(), "a.md"), (b"text\n", "a.txt"), (CSV, "a.csv")]
)
def test_req_view_006_server_returns_the_same_view(content: bytes, name: str) -> None:
    canonical = api.parse(content, filename=name)
    client = TestClient(create_app(ServerConfig()))
    response = client.post(
        "/v1/render",
        files={"canonical": ("input", to_json(canonical).encode("utf-8"))},
        data={"page": "0", "format": "html"},
    )
    assert response.status_code == 200
    assert response.text == api.render_page(canonical, 0, "html")


@pytest.mark.parametrize(
    ("content", "name"), [(HOSTILE_HTML, "a.html"), (MARKDOWN.encode(), "a.md"), (b"text\n", "a.txt"), (CSV, "a.csv")]
)
def test_req_view_006_flow_formats_are_not_judged_broken(content: bytes, name: str) -> None:
    canonical = api.parse(content, filename=name)
    assert document_broken(canonical.breakage) is False
    assert any(e.kind is not Kind.SECTION for e in iter_all_elements(canonical.document))


def test_req_view_005_long_sheet_without_frozen_rows_renders_in_linear_time() -> None:
    """고정 행·열이 없으면 sticky 위치를 계산하지 않는다. 행마다 앞 행을 다시 더하면 3만 행에 수십 초가 걸린다."""
    rows = 30000
    cells = tuple(GridCell(f"A{row}", row, str(row)) for row in range(1, rows + 1))
    canonical = sheet_canonical(Sheet("S", cells))
    started = time.perf_counter()
    html = api.render_sheet(canonical, "S")
    assert time.perf_counter() - started < 5
    assert html.count("<tr") == rows and 'class="frozen"' not in html


@pytest.mark.parametrize("merge", ["$A$1:$B$1", "a1:b1"])
def test_req_view_005_merge_with_absolute_or_lowercase_refs_is_drawn(merge: str) -> None:
    """grid_model은 $ 붙은 주소와 소문자 주소를 병합으로 받는다. 보기도 같은 범위를 그려야 한다."""
    cells = (GridCell("A1", "a", "a"), GridCell("A2", "b", "b"))
    html = api.render_sheet(sheet_canonical(Sheet("S", cells, merges=(merge,))), "S")
    assert 'colspan="2"' in html


def test_req_view_005_whole_sheet_merge_is_limited_to_the_drawn_grid() -> None:
    """A1:XFD1048576 병합을 덮인 칸 170억 개로 펼치지 않는다. 값 칸 범위 밖에서 시작하는 병합은 그리지 않는다."""
    cells = (GridCell("A1", "a", "a"), GridCell("B2", "b", "b"))
    merges = ("A1:XFD1048576", "C1048575:D1048576")
    started = time.perf_counter()
    html = api.render_sheet(sheet_canonical(Sheet("S", cells, merges=merges)), "S")
    assert time.perf_counter() - started < 5
    assert Parsed(html).tags.count("td") == 1
    assert 'rowspan="1048576" colspan="16384"' in html
