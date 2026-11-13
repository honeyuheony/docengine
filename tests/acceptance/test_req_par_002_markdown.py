"""REQ-PAR-002~014: 공통 규격 md. 실제 hwp5·md·html 표본과 작은 정본을 markdown-it으로 다시 읽어 판정한다."""

import re
from dataclasses import replace
from typing import Any

import pytest
from external_inputs import corpus_root
from markdown_it import MarkdownIt

from docengine import api, cli
from docengine.engines.hwp import convert
from docengine.model import (
    SCHEMA_VERSION,
    Border,
    Borders,
    Canonical,
    CellInfo,
    Document,
    Element,
    EngineLog,
    FormatCode,
    HeadingInfo,
    HeadingSource,
    IdStability,
    KeyValue,
    Kind,
    ListItemInfo,
    MarkerType,
    Metadata,
    Method,
    ResultVersion,
    TableInfo,
    iter_all_elements,
)
from docengine.understand.markdown import escape_inline

CORPUS = corpus_root()
TEXT = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
TABLES = CORPUS / "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
HEADINGS = CORPUS / "oss/rhwp/hwpctl_API_v2.4.hwp"
NOTES = CORPUS / "oss/rhwp/basic__interview.hwp"
FORMULAS = CORPUS / "oss/rhwp/eq-01.hwp"
PARSER = MarkdownIt("commonmark", {"html": True}).enable("table")


def element(kind: Kind, element_id: str, text: str | None = None, **fields: Any) -> Element:
    return Element(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), text=text, **fields)


def canonical_of(*body: Element, metadata: Metadata | None = None, **parts: Any) -> Canonical:
    document = Document(body, parts.get("furniture", ()), parts.get("notes", ()), parts.get("key_values", ()), 0.0)
    return Canonical(
        SCHEMA_VERSION,
        ResultVersion(1, 1),
        metadata or Metadata(),
        document,
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
        pages=(),
    )


def body_of(markdown: str) -> str:
    return markdown.split("---\n", 2)[2].strip() if markdown.startswith("---\n") else markdown.strip()


def heading(text: str, level: int) -> Element:
    return element(Kind.HEADING, text, text, heading=HeadingInfo(level, HeadingSource.OUTLINE_LEVEL))


def test_req_par_002_headings_compress_missing_levels_and_overflow_to_bold() -> None:
    headings = [heading(f"제목{level}", level) for level in (1, 3, 5, 6, 7, 8, 9)]
    lines = body_of(api.to_markdown(canonical_of(*headings))).split("\n\n")
    assert lines == ["# 제목1", "## 제목3", "### 제목5", "#### 제목6", "##### 제목7", "###### 제목8", "**제목9**"]


def test_req_par_002_overflow_heading_with_trailing_space_stays_bold() -> None:
    headings = [heading(f"제목{level}", level) for level in range(1, 7)] + [heading("제목7 ", 7)]

    lines = body_of(api.to_markdown(canonical_of(*headings))).split("\n\n")

    assert lines[-1] == "**제목7**"


def test_req_par_002_overflow_headings_seven_to_nine_with_surrounding_spaces_parse_as_bold() -> None:
    # 형식에 기대지 않고 정본을 직접 만든다. 공백이 굵게 표시 안쪽에 남으면 CommonMark가 `*`를 글자로 읽는다.
    headings = [heading(f"제목{level}", level) for level in range(1, 7)]
    headings += [heading(f" 제목{level}  ", level) for level in (7, 8, 9)]

    lines = body_of(api.to_markdown(canonical_of(*headings))).split("\n\n")
    strong = [
        "".join(child.content for child in token.children or [] if child.type == "text")
        for token in PARSER.parse("\n\n".join(lines[-3:]))
        if token.type == "inline" and any(child.type == "strong_open" for child in token.children or [])
    ]

    assert lines[-3:] == ["**제목7**", "**제목8**", "**제목9**"]
    assert strong == ["제목7", "제목8", "제목9"]


@pytest.mark.corpus
def test_req_par_002_real_document_headings_parse_as_headings_with_their_numbers() -> None:
    canonical = convert(HEADINGS.read_bytes()).canonical
    tokens = PARSER.parse(body_of(api.to_markdown(canonical)))
    found = [
        "".join(c.content for c in tokens[i + 1].children or [])
        for i, t in enumerate(tokens)
        if t.type == "heading_open"
    ]
    wanted = [e for e in iter_all_elements(canonical.document) if e.heading]
    assert len(found) == len(wanted) > 100
    numbered = next(e for e in wanted if e.numbering)
    assert numbered.numbering is not None
    assert any(numbered.numbering.marker in text and (numbered.text or "").strip() in text for text in found)


def test_req_par_003_list_items_nest_two_spaces_and_parse_as_nested_lists() -> None:
    items = [
        element(Kind.LIST_ITEM, "a", "하나", list_item=ListItemInfo("1.", 0, MarkerType.NUMBER)),
        element(Kind.LIST_ITEM, "b", "안쪽", list_item=ListItemInfo("□", 1, MarkerType.BULLET)),
        element(Kind.LIST_ITEM, "c", "둘", list_item=ListItemInfo("2.", 0, MarkerType.NUMBER)),
    ]
    text = body_of(api.to_markdown(canonical_of(*items)))
    assert text.split("\n") == [r"- 1\. 하나", "  - □ 안쪽", r"- 2\. 둘"]
    assert [t.type for t in PARSER.parse(text)].count("bullet_list_open") == 2


@pytest.mark.corpus
def test_req_par_003_numbered_paragraphs_show_hierarchy_without_a_code_block() -> None:
    canonical = convert((CORPUS / "public/law_18543285.hwp").read_bytes()).canonical
    tokens = PARSER.parse(api.to_markdown(canonical))
    assert not [t for t in tokens if t.type == "code_block"]


def test_req_par_003_typed_dash_is_the_list_marker_not_doubled() -> None:
    item = element(Kind.PARAGRAPH, "a", "- 내용", list_item=ListItemInfo("-", 0, MarkerType.BULLET))
    assert body_of(api.to_markdown(canonical_of(item))) == "- 내용"


def test_req_par_003_number_after_a_typed_dash_stays_text() -> None:
    item = element(Kind.PARAGRAPH, "a", "- 2019. 12. 31. 자  -", list_item=ListItemInfo("-", 0, MarkerType.BULLET))
    tokens = PARSER.parse(body_of(api.to_markdown(canonical_of(item))))
    assert "ordered_list_open" not in [t.type for t in tokens]
    inline = next(t for t in tokens if t.type == "inline")
    assert "".join(c.content for c in inline.children or []) == "2019. 12. 31. 자  -"


@pytest.mark.corpus
def test_req_par_004_tables_use_gfm_without_merges_and_html_with_merges() -> None:
    canonical = convert(TABLES.read_bytes()).canonical
    markdown = api.to_markdown(canonical)
    tokens = PARSER.parse(markdown)
    assert "<table>" in markdown or "table_open" in {t.type for t in tokens}
    assert "colspan" in markdown or "rowspan" in markdown


@pytest.mark.corpus
def test_req_par_004_flatten_option_writes_only_gfm_tables() -> None:
    canonical = convert(TABLES.read_bytes()).canonical
    flattened = api.to_markdown(canonical, table_style="flatten")
    assert "<table>" not in flattened
    assert "table_open" in {t.type for t in PARSER.parse(flattened)}


def test_req_par_005_layout_table_is_written_as_body_text() -> None:
    canonical = api.parse("<table><tr><td>배치 글</td></tr></table>".encode(), filename="a.html")
    tables = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.TABLE]
    assert tables
    marked = _with_layout_flag(canonical)
    text = body_of(api.to_markdown(marked))
    assert "배치 글" in text and "|" not in text and "<table>" not in text


def _with_layout_flag(canonical: Canonical) -> Canonical:
    def flagged(item: Element) -> Element:
        table = replace(item.table, layout_table=True) if item.table else None
        return replace(item, table=table, children=tuple(flagged(c) for c in item.children))

    return replace(
        canonical,
        document=replace(canonical.document, body=tuple(flagged(e) for e in canonical.document.body)),
    )


_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)


def title_box(marker: str, title: Element) -> Element:
    """「붙임 1」|「제목」 1×2 배치용 상자."""
    cells = (
        element(
            Kind.TABLE_CELL,
            "t/c0",
            cell=CellInfo(0, 0, 1, 1, False, _NO_BORDERS),
            children=(element(Kind.PARAGRAPH, "t/c0/p0", marker),),
        ),
        element(Kind.TABLE_CELL, "t/c1", cell=CellInfo(0, 1, 1, 1, False, _NO_BORDERS), children=(title,)),
    )
    return element(Kind.TABLE, "t", table=TableInfo(1, 2, layout_table=True), children=cells)


def test_req_par_005_title_box_with_one_look_heading_is_one_heading_line() -> None:
    title = element(
        Kind.HEADING, "t/c1/p0", "코로나19 예방접종 현황", heading=HeadingInfo(1, HeadingSource.FONT_EMPHASIS)
    )
    before = element(Kind.PARAGRAPH, "p0", "앞 절의 본문이다.")
    after = element(Kind.PARAGRAPH, "p1", "붙임 절의 본문이다.")
    canonical = canonical_of(before, title_box("붙임 1", title), after)

    lines = body_of(api.to_markdown(canonical)).split("\n\n")
    chunks = api.chunk(canonical, ceiling=20, context_header=False)

    assert lines == ["앞 절의 본문이다.", "# 붙임 1 코로나19 예방접종 현황", "붙임 절의 본문이다."]
    assert [(chunk["section_path"], chunk["text"]) for chunk in chunks] == [
        ([], "앞 절의 본문이다."),
        (["코로나19 예방접종 현황"], "# 붙임 1 코로나19 예방접종 현황"),
        (["코로나19 예방접종 현황"], "붙임 절의 본문이다."),
    ]


def test_req_par_005_title_box_with_outline_heading_keeps_marker_as_its_own_line() -> None:
    title = element(Kind.HEADING, "t/c1/p0", "개요 제목", heading=HeadingInfo(1, HeadingSource.OUTLINE_LEVEL))

    lines = body_of(api.to_markdown(canonical_of(title_box("붙임 1", title)))).split("\n\n")

    assert lines == ["붙임 1", "# 개요 제목"]


@pytest.mark.corpus
def test_req_par_006_picture_uses_caption_then_alt_with_the_package_path() -> None:
    canonical = convert((CORPUS / "oss/rhwp/draw-group.hwp").read_bytes()).canonical
    text = body_of(api.to_markdown(canonical))
    assert re.search(r"!\[그림  레코드 구조\]\(images/[0-9a-f]{64}\.png\)", text)
    assert body_of(api.to_markdown(canonical_of(element(Kind.PICTURE, "p", "대체")))) == "![대체]()"


@pytest.mark.corpus
def test_req_par_007_note_reference_and_definition_are_paired() -> None:
    canonical = convert((CORPUS / "oss/pyhwp/tests__hwp5_tests__fixtures__footnote-endnote.hwp").read_bytes()).canonical
    markdown = api.to_markdown(canonical)
    references = set(re.findall(r"(?<!^)\[\^(\d+)\](?!:)", markdown, re.MULTILINE))
    definitions = set(re.findall(r"^\[\^(\d+)\]: ", markdown, re.MULTILINE))
    assert definitions and definitions == references


@pytest.mark.corpus
def test_req_par_007_formula_is_a_block_with_latex_and_link_is_inline() -> None:
    canonical = convert(FORMULAS.read_bytes()).canonical
    formula = next(e for e in iter_all_elements(canonical.document) if e.kind is Kind.FORMULA)
    assert f"$$\n{formula.latex}\n$$" in api.to_markdown(canonical)
    linked = api.parse("[글자](https://example.com/a) 뒤\n".encode(), filename="a.md")
    assert "[글자](https://example.com/a) 뒤" in api.to_markdown(linked)


@pytest.mark.corpus
def test_req_par_008_front_matter_and_furniture_option() -> None:
    canonical = convert((CORPUS / "oss/rhwp/pic-in-head-01.hwp").read_bytes()).canonical
    markdown = api.to_markdown(canonical)
    assert markdown.startswith(('---\nformat: "hwp5"\n', "---\ntitle:"))
    assert re.search(r"^sha256: \"[0-9a-f]{64}\"$", markdown, re.MULTILINE)
    header = element(Kind.HEADER, "h", children=(element(Kind.PARAGRAPH, "h/0", "머리말 글"),))
    small = canonical_of(element(Kind.PARAGRAPH, "b", "본문"), furniture=(header,))
    assert "머리말 글" not in api.to_markdown(small)
    assert "머리말 글" in api.to_markdown(small, furniture=True)


@pytest.mark.corpus
def test_req_par_009_every_block_has_an_id_comment_that_exists_in_the_canonical() -> None:
    canonical = convert(TEXT.read_bytes()).canonical
    markdown = api.to_markdown(canonical, anchors=True)
    ids = re.findall(r"^<!-- id:(.+?) -->$", markdown, re.MULTILINE)
    known = {e.id for e in iter_all_elements(canonical.document)}
    assert ids and set(ids) <= known
    blocks = body_of(markdown).split("\n\n")
    assert all(block.startswith("<!-- id:") for block in blocks if not block.startswith(("|", "    ", "  ")))


def test_req_par_010_comments_and_hidden_text_are_out_by_default() -> None:
    small = canonical_of(
        element(Kind.PARAGRAPH, "a", "보임"),
        element(Kind.PARAGRAPH, "b", "숨김", hidden=True),
        element(Kind.COMMENT, "c", "메모 글"),
    )
    plain = api.to_markdown(small)
    assert "보임" in plain and "숨김" not in plain and "메모 글" not in plain
    with_comments = body_of(api.to_markdown(small, comments=True))
    assert with_comments.endswith("## Comments\n\n메모 글") and "숨김" not in with_comments


def test_req_par_010_comment_text_in_a_child_paragraph_is_written() -> None:
    comment = element(Kind.COMMENT, "c", children=(element(Kind.PARAGRAPH, "c/0", "자식 메모"),))
    small = canonical_of(element(Kind.PARAGRAPH, "a", "본문"), comment)
    assert "자식 메모" not in api.to_markdown(small)
    assert body_of(api.to_markdown(small, comments=True)).endswith("## Comments\n\n자식 메모")


def test_req_par_011_forms_kv_writes_pairs_only_with_the_option() -> None:
    small = canonical_of(element(Kind.PARAGRAPH, "a", "본문"), key_values=(KeyValue("성명", "홍길동", Method.RULE),))
    assert "- 성명: 홍길동" not in api.to_markdown(small)
    assert "- 성명: 홍길동" in api.to_markdown(small, forms="kv")


def test_req_par_012_describe_function_fills_empty_alt_and_records_vlm() -> None:
    small = canonical_of(element(Kind.PICTURE, "p"))
    assert body_of(api.to_markdown(small)) == "![]()"
    text = body_of(api.to_markdown(small, describe_picture=lambda _: "설명"))
    assert text == "![설명]() <!-- method:vlm -->"


def test_req_par_012_describe_function_does_not_replace_the_original_alt() -> None:
    small = canonical_of(element(Kind.PICTURE, "p", "원본"))
    assert body_of(api.to_markdown(small, describe_picture=lambda _: "설명")) == "![원본]()"


def test_req_par_013_pdf_spread_hangul_is_joined_only_for_pdf() -> None:
    spread = element(Kind.PARAGRAPH, "a", "신 청 서 를 낸 뒤 두 글 자 는")
    pdf = canonical_of(spread, metadata=Metadata(format=FormatCode.PDF))
    assert "신청서를" in api.to_markdown(pdf)
    other = canonical_of(spread, metadata=Metadata(format=FormatCode.HWP5))
    assert "신 청 서" in api.to_markdown(other)


def test_req_par_014_chart_table_and_shape_text_are_in_the_body() -> None:
    table_cell = element(Kind.PARAGRAPH, "s/1", "도형 글")
    shape = element(Kind.SHAPE, "s", children=(table_cell,))
    chart = element(Kind.CHART, "c", "차트 제목")
    text = body_of(api.to_markdown(canonical_of(chart, shape)))
    assert text == "![차트 제목]()\n\n도형 글"


@pytest.mark.parametrize(
    "text",
    [
        "*별*",
        "_밑줄_",
        "[링크](x)",
        "`코드`",
        "# 제목 아님",
        "- 목록 아님",
        "1. 번호 아님",
        "> 인용 아님",
        "<b>태그</b>",
        "a\\b",
        "---",
        "a=1&#38;b=2",
        "&amp; &lt;",
    ],
)
def test_req_par_001_special_characters_stay_literal_after_parsing(text: str) -> None:
    tokens = PARSER.parse(escape_inline(text))
    assert [t.type for t in tokens] == ["paragraph_open", "inline", "paragraph_close"]
    assert "".join(c.content for c in tokens[1].children or []) == text


@pytest.mark.corpus
def test_req_api_020_md_and_chunks_commands_print_results(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["md", str(TEXT), "--anchors"]) == 0
    assert "<!-- id:" in capsys.readouterr().out
    assert cli.main(["chunks", str(TEXT), "--ceiling", "400", "--no-context-header"]) == 0
    assert '"chunk_id"' in capsys.readouterr().out
