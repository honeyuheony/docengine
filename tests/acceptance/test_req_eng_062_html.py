"""REQ-ENG-062: html을 표준 라이브러리로 읽어 문서 모델을 만든다. 표본은 시험 안의 작은 합성 html이다."""

import json
import socket
from pathlib import Path

import jsonschema
import pytest

from docengine import api, engines
from docengine.engines import DEFAULT_LIMITS, EngineContext, EngineOptions, LimitGuard, Limits, detect
from docengine.engines.html_engine import HtmlEngine
from docengine.engines.html_tree import MAX_DEPTH
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, Element, FormatCode, IdStability, Kind, MarkerType
from docengine.model.serialize import from_json, to_dict
from docengine.model.traverse import invariant_problems, iter_all_elements, table_grid_problems

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
DOCTYPE = b"<!doctype html>"


def read(source: bytes, name: str = "a.html", limits: Limits | None = None) -> Canonical:
    """별도 프로세스를 띄우지 않고 엔진을 부른다. 등록과 프로세스 경계는 api.parse 시험이 따로 본다."""
    detection = detect(source, name)
    guard = LimitGuard(limits or DEFAULT_LIMITS[FormatCode.HTML])
    context = EngineContext(detection, guard, lambda page: None)
    return HtmlEngine().parse(source, EngineOptions(), context)


def elements(canonical: Canonical, kind: Kind | None = None) -> list[Element]:
    found = iter_all_elements(canonical.document)
    return [element for element in found if kind is None or element.kind is kind]


def addresses(canonical: Canonical, kind: Kind | None = None) -> list[str]:
    return [element.source_address for element in elements(canonical, kind)]


def texts(canonical: Canonical, kind: Kind) -> list[str | None]:
    return [element.text for element in elements(canonical, kind)]


def test_req_eng_062_api_parse_registers_without_md_extra_and_has_no_pages() -> None:
    assert FormatCode.HTML in engines.REGISTRY.registered_formats()
    source = (
        DOCTYPE + "<html><head><title> 제목  글 </title></head><body><h1>머리</h1><p>본문</p></body></html>".encode()
    )
    canonical = api.parse(source, "a.html")
    assert canonical.metadata.format is FormatCode.HTML
    assert canonical.metadata.title == "제목 글"
    assert canonical.pages == ()
    assert canonical.id_stability is IdStability.SOURCE
    assert invariant_problems(canonical) == []
    assert from_json(api.to_json(canonical)) == canonical
    jsonschema.Draft202012Validator(SCHEMA).validate(to_dict(canonical))


def test_req_eng_062_address_counts_every_element_child_but_not_comments_or_text() -> None:
    plain = read(DOCTYPE + b"<body><h1>a</h1><p>b</p><div><p>x</p></div>")
    noisy = read(DOCTYPE + b"<body>text<!-- c --><h1>a</h1> more <!-- d --><p>b</p><div><!-- e --><p>x</p></div>")
    assert addresses(plain, Kind.HEADING) == addresses(noisy, Kind.HEADING) == ["html/body/h10"]
    assert addresses(plain, Kind.PARAGRAPH)[-1] == addresses(noisy, Kind.PARAGRAPH)[-1] == "html/body/div2/p0"


def test_req_eng_062_skipped_elements_in_body_keep_their_number() -> None:
    canonical = read(DOCTYPE + b"<body><script>s()</script><meta name=a><p>x</p>")
    assert addresses(canonical, Kind.PARAGRAPH) == ["html/body/p2"]


def test_req_eng_062_head_only_tags_before_body_do_not_number_body_children() -> None:
    canonical = read(b"<title>t</title><meta name=a><script>s()</script><p>x</p>")
    assert addresses(canonical, Kind.PARAGRAPH) == ["html/body/p0"]
    assert canonical.metadata.title == "t"


def test_req_eng_062_text_between_blocks_is_paragraph_numbered_by_dom_position() -> None:
    canonical = read(DOCTYPE + b"<body>one <b>two</b><p>x</p>three<div>y</div>")
    assert [(e.source_address, e.text) for e in elements(canonical, Kind.PARAGRAPH)] == [
        ("html/body/t0", "one two"),
        ("html/body/p1", "x"),
        ("html/body/t2", "three"),
        ("html/body/div2/t0", "y"),
    ]


def test_req_eng_062_unknown_tag_names_cannot_collide_with_address_forms() -> None:
    source = DOCTYPE + b"<body><h1>a</h1>" + b"<p>x</p>" * 9 + b"<h>b<p>c</p></h>"
    source += b"<td1><p>d</p></td1><l><p>e</p></l><t><p>f</p></t>"
    found = addresses(read(source))
    assert len(found) == len(set(found))
    assert "html/body/h-10/t0" in found


def test_req_eng_062_implied_closes_follow_html_rules() -> None:
    canonical = read(
        DOCTYPE + b"<body><p>one<p>two<ul><li>a<li>b<ul><li>c</ul><li>d</ul>"
        b"<dl><dt>t<dd>u</dl><h2>h<h3>i</h3><table><tr><td>1<td>2<tr><td>3<td>4</table>"
    )
    assert texts(canonical, Kind.PARAGRAPH) == ["one", "two"]
    items = [(e.text, e.list_item.depth) for e in elements(canonical, Kind.LIST_ITEM) if e.list_item]
    assert items == [("a", 0), ("b", 0), ("c", 1), ("d", 0), ("t", 0), ("u", 0)]
    assert texts(canonical, Kind.HEADING) == ["h", "i"]
    table = elements(canonical, Kind.TABLE)[0]
    assert table.table is not None and (table.table.rows, table.table.cols) == (2, 2)
    assert addresses(canonical, Kind.TABLE_CELL)[0].endswith("table6/tbody0/tr0/td0")


def test_req_eng_062_ordered_list_markers_count_items_only() -> None:
    canonical = read(DOCTYPE + b"<body><ol><li>a</li> <!-- c --> <li>b</li></ol><ul><li>c</ul>")
    infos = [e.list_item for e in elements(canonical, Kind.LIST_ITEM)]
    assert [(i.marker, i.marker_type) for i in infos if i] == [
        ("1.", MarkerType.NUMBER),
        ("2.", MarkerType.NUMBER),
        ("-", MarkerType.BULLET),
    ]


def test_req_eng_062_text_after_nested_list_stays_in_reading_order() -> None:
    canonical = read(DOCTYPE + b"<body><ul><li>a<ul><li>b</ul>c</li></ul>")
    assert [e.text for e in elements(canonical) if e.text] == ["a", "b", "c"]


def test_req_eng_062_text_directly_in_list_or_table_is_not_lost() -> None:
    canonical = read(DOCTYPE + b"<body><ul>x<li>a</li>y<li>b</li></ul><table>z<tr>w<td>c</td></tr></table>")
    assert set(texts(canonical, Kind.PARAGRAPH)) == {"x", "y", "z", "w"}
    found = addresses(canonical)
    assert len(found) == len(set(found))
    table = elements(canonical, Kind.TABLE)[0]
    assert table.table is not None and (table.table.rows, table.table.cols) == (1, 1)


def test_req_eng_062_block_after_stray_in_table_does_not_break_rows() -> None:
    canonical = read(DOCTYPE + b"<body><table><p>x</p><tr><td>a</td></tr></table>")
    table = elements(canonical, Kind.TABLE)[0]
    assert table.table is not None and table.table.rows == 1
    assert texts(canonical, Kind.PARAGRAPH) == ["x"]


def test_req_eng_062_table_spans_place_on_grid_and_fill_missing_slots() -> None:
    canonical = read(DOCTYPE + b"<body><table><tr><th rowspan=2>A<th colspan=2>B<tr><td>c<td>d<tr><td>e</table>")
    table = elements(canonical, Kind.TABLE)[0]
    cells = [
        (e.cell.row, e.cell.col, e.cell.row_span, e.cell.col_span, e.text, e.cell.header)
        for e in table.children
        if e.cell
    ]
    assert cells == [
        (0, 0, 2, 1, "A", True),
        (0, 1, 1, 2, "B", True),
        (1, 1, 1, 1, "c", False),
        (1, 2, 1, 1, "d", False),
        (2, 0, 1, 1, "e", False),
        (2, 1, 1, 1, None, False),
        (2, 2, 1, 1, None, False),
    ]
    assert table_grid_problems(table) == []


@pytest.mark.parametrize(
    "markup",
    [
        b"<tr><td rowspan=0>a<td colspan=0>b<td colspan=99999999>c<tr><td rowspan=abc>d",
        b"<tr><td rowspan=99999999>z",
        b"<tr><td rowspan=-3 colspan=-1>z<tr><td>y",
        b"<tr><td>a<td rowspan=2>b<tr><td colspan=3>overlaps<td>c",
        b"<tr><td>a<tr><tr><td>b<td>c",
    ],
)
def test_req_eng_062_bad_spans_keep_grid_invariant(markup: bytes) -> None:
    canonical = read(DOCTYPE + b"<body><table>" + markup + b"</table>")
    for table in elements(canonical, Kind.TABLE):
        assert table_grid_problems(table) == []
    assert invariant_problems(canonical) == []


def test_req_eng_062_nested_table_has_enclosing_cell_even_under_other_blocks() -> None:
    canonical = read(
        DOCTYPE + b"<body><table><tr><td><blockquote><table><tr><td>in</table></blockquote></td></tr></table>"
    )
    outer, inner = elements(canonical, Kind.TABLE)
    assert outer.parent_cell is None
    assert inner.parent_cell == outer.children[0].id


def test_req_eng_062_scripts_and_event_values_are_not_read() -> None:
    canonical = read(
        DOCTYPE + b"<head><style>.secret1{}</style><script>var secret2=1</script></head><body>"
        b'<p onclick="secret3()">ok</p><script>secret4()</script><template><p>secret5</p></template><noscript>secret6</noscript>'
    )
    assert "secret" not in api.to_json(canonical)
    assert texts(canonical, Kind.PARAGRAPH) == ["ok"]


def test_req_eng_062_never_opens_network_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("html 엔진이 소켓을 열었다")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    canonical = read(
        DOCTYPE
        + b'<head><link rel=stylesheet href="http://127.0.0.1:1/a.css"><script src="http://127.0.0.1:1/b.js"></script></head>'
        b'<body><img src="http://127.0.0.1:1/c.png" alt=pic><iframe src="http://127.0.0.1:1/d"></iframe><a href="http://127.0.0.1:1/f">l</a>'
    )
    assert texts(canonical, Kind.PICTURE) == ["pic"]
    assert [e.href for e in elements(canonical, Kind.LINK)] == ["http://127.0.0.1:1/f"]


def test_req_eng_062_inline_link_is_span_of_paragraph_and_block_link_is_kept() -> None:
    canonical = read(
        DOCTYPE
        + b'<body><p>go <a href="x"> here </a> now</p><a href="/s"><p>some text</p></a><a href=e><img alt=i></a>'
    )
    assert texts(canonical, Kind.PARAGRAPH) == ["go here now", "some text"]
    assert [(e.text, e.href) for e in elements(canonical, Kind.LINK)] == [
        ("here", "x"),
        ("some text", "/s"),
        (None, "e"),
    ]
    assert addresses(canonical, Kind.LINK)[:2] == ["html/body/p0/l0", "html/body/a1/l0"]


def test_req_eng_062_unclosed_links_do_not_nest() -> None:
    canonical = read(DOCTYPE + b'<body><p><a href="1">a<a href="2">b</p>')
    assert [(e.text, e.href) for e in elements(canonical, Kind.LINK)] == [("a", "1"), ("b", "2")]


def test_req_eng_062_whitespace_collapses_outside_pre_and_character_references_resolve() -> None:
    canonical = read(
        DOCTYPE
        + b"<body><p> a &amp;\n   b&#44;&nbsp;c <b> d </b> </p><p>x<br>  y<br><br>z<br></p><pre>\nq\n  r\n</pre>"
    )
    assert texts(canonical, Kind.PARAGRAPH) == ["a & b, c d", "x\ny\n\nz"]
    assert texts(canonical, Kind.CODE_BLOCK) == ["q\n  r\n"]


def test_req_eng_062_text_runs_cover_styled_text() -> None:
    canonical = read(DOCTYPE + b"<body><p>a <strong>b</strong> <em><u>c</u></em> <s>d</s> <code>e</code> f</p>")
    paragraph = elements(canonical, Kind.PARAGRAPH)[0]
    assert paragraph.text == "a b c d e f"
    text = paragraph.text or ""
    styled = {text[r.start : r.end]: (r.bold, r.italic, r.underline, r.strike, r.font_name) for r in paragraph.runs}
    assert styled == {
        "b": (True, False, False, False, ""),
        "c": (False, True, True, False, ""),
        "d": (False, False, False, True, ""),
        "e": (False, False, False, False, "monospace"),
    }


@pytest.mark.parametrize("codec", ["cp949", "utf-16", "utf-8"])
def test_req_eng_062_korean_encodings(codec: str) -> None:
    source = "<!doctype html><html><head><title>제목</title></head><body><p>본문 한글</p></body></html>".encode(codec)
    canonical = read(source)
    assert canonical.metadata.title == "제목"
    assert texts(canonical, Kind.PARAGRAPH) == ["본문 한글"]


@pytest.mark.parametrize(
    ("name", "source"),
    [
        ("a.html", b"<h1>t</h1>"),
        ("a.htm", b"<!-- first --><p>b</p>"),
        ("A.HTML", b'<?xml version="1.0"?><html><body><p>b</p></body></html>'),
        ("a.html", b"just text"),
    ],
)
def test_req_eng_062_extension_decides_html_without_signature(name: str, source: bytes) -> None:
    detection = detect(source, name)
    assert detection.format is FormatCode.HTML
    assert detection.extension_mismatch is False
    assert elements(read(source, name))


def test_req_eng_062_signature_still_wins_over_other_extensions() -> None:
    canonical = api.parse(DOCTYPE + b"<body><p>x</p>", "a.txt")
    assert canonical.metadata.format is FormatCode.HTML
    assert [warning.code for warning in canonical.warnings] == [WarningCode.EXTENSION_MISMATCH]
    assert detect(b"<p>not html signature</p>", "a.txt").format is FormatCode.TXT


@pytest.mark.parametrize(
    "source", [b"", b"<!doctype html>", b"<html><body> \n </body></html>", b"<table></table><ul></ul>"]
)
def test_req_eng_062_documents_without_text_have_empty_body(source: bytes) -> None:
    assert read(source).document.body == ()


@pytest.mark.parametrize(
    ("opening", "levels"),
    [(b"<blockquote>", MAX_DEPTH), (b"<ul><li>", MAX_DEPTH // 2), (b"<table><tr><td>", MAX_DEPTH // 4)],
)
def test_req_eng_062_deepest_allowed_nesting_survives_process_and_json(opening: bytes, levels: int) -> None:
    canonical = api.parse(DOCTYPE + b"<body>" + opening * levels + b"x", "a.html")
    assert from_json(api.to_json(canonical)) == canonical


def test_req_eng_062_nesting_over_limit_is_limit_exceeded() -> None:
    with pytest.raises(ParseError) as info:
        read(DOCTYPE + b"<body>" + b"<div>" * (MAX_DEPTH + 1) + b"x")
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_062_record_limit_is_limit_exceeded() -> None:
    limits = Limits(max_expanded_bytes=1 << 20, max_records=50, max_pages=1, max_seconds=30.0)
    with pytest.raises(ParseError) as info:
        read(DOCTYPE + b"<body>" + b"<p>x</p>" * 200, limits=limits)
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_062_long_addresses_count_toward_expanded_size() -> None:
    limits = Limits(max_expanded_bytes=1 << 20, max_records=100_000, max_pages=1, max_seconds=30.0)
    source = DOCTYPE + b"<body>" + b"<div>" * 100 + b"<p>x</p>" * 5000
    assert len(source) < limits.max_expanded_bytes
    with pytest.raises(ParseError) as info:
        read(source, limits=limits)
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_062_merged_cells_cannot_expand_past_grid_slot_limit() -> None:
    with pytest.raises(ParseError) as info:
        read(DOCTYPE + b"<body>" + b"<table><tr><td colspan=1000><tr><td></table>" * 300)
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED
