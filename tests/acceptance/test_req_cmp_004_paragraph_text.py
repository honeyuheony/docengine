"""REQ-CMP-004: 표 밖 문단·제목·표 캡션 글의 공백 다듬기와 장식 줄 빼기.

근거: agent-w가 시험에 쓰는 hwp 양식 셋을 회사가 호환 계층과 docparse 0.4.0으로 각각 읽어 맞댄 요소 글(2026-12-04 회신).
docparse 요소 글은 문단 글 앞뒤 빈칸이 없고, 공백 묶음은 빈칸 하나이며, 낱자 하나씩을 두 칸 이상 띄운 말은 붙어 있고,
「*」만 되풀이한 문단은 요소가 아니다. 규칙마다의 근거 수준은 docs/compat/mapping.md 「문단 글 다듬기」에 있다.
입력은 양식과 같은 꼴의 정본을 손으로 만든다(양식 원본은 회사에만 있고 이 저장소에는 없다). hwp5 밖 형식은 다듬지 않고 장식 줄도 그대로 내며, 코드 블록은 어느 형식이든 다듬지 않는다.
"""

from pathlib import Path

import pytest
from external_inputs import corpus_root
from test_req_cmp_004_okf_headings import hwp, paragraph
from test_req_eng_040_docx import _docx, _para

import docparse
from docengine.api import parse
from docengine.model import (
    Border,
    Borders,
    CellInfo,
    Element,
    FormatCode,
    HeadingInfo,
    HeadingSource,
    Kind,
    Method,
    TableInfo,
)
from docengine.model.traverse import iter_all_elements
from docparse._okf import HwpSource, okf_elements
from docparse.document import ElementKind

CORPUS = corpus_root()
#: 표 캡션 사이에 「-」 42개 줄이 두 번 있는 공개 표본.
RULED_CAPTIONS = CORPUS / "oss/pyhwp/tests__hwp5_tests__fixtures__table-caption.hwp"
#: 「목  차」처럼 낱자를 띄운 줄이 있는 공개 표본.
SPACED_TITLE = CORPUS / "oss/rhwp/field-01.hwp"
#: 표 캡션에 두 칸 묶음(「표  위 캡션」)과 「-」 42개 캡션 둘이 있는 공개 hwpx 표본.
HWPX_CAPTIONS = CORPUS / "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/table-caption.hwpx"


def texts(
    *paragraphs: Element, styles: dict[str, str] | None = None, fmt: FormatCode = FormatCode.HWP5
) -> list[tuple[str, str]]:
    elements = okf_elements(hwp(*paragraphs, fmt=fmt), HwpSource(styles=styles or {}))
    return [(str(e.kind), e.text) for e in elements if e.kind != ElementKind.TABLE]


def built_texts(path: Path) -> list[tuple[str, str]]:
    return [(str(e.kind), e.text) for e in docparse.build_document(path).elements]


def test_paragraph_drops_spaces_at_both_ends_of_the_line() -> None:
    assert texts(paragraph("p0", "   ㅇ 신청 기간 : 접수 후 7일까지  ")) == [
        ("paragraph", "ㅇ 신청 기간 : 접수 후 7일까지")
    ]


def test_paragraph_folds_a_space_run_between_words_to_one_space() -> None:
    assert texts(paragraph("p0", "2024년  3월  15일"), paragraph("p1", "참고  2. 안내서 두 권.  이상.")) == [
        ("paragraph", "2024년 3월 15일"),
        ("paragraph", "참고 2. 안내서 두 권. 이상."),
    ]


def test_paragraph_joins_single_syllables_spaced_apart_by_two_or_more_spaces() -> None:
    assert texts(
        paragraph("p0", " 모  집  공  고"), paragraph("p1", "수    신 : 각 부서장"), paragraph("p2", "건  명: 예시")
    ) == [
        ("paragraph", "모집공고"),
        ("paragraph", "수신 : 각 부서장"),
        ("paragraph", "건명: 예시"),
    ]


def test_words_longer_than_one_syllable_keep_one_space_between_them() -> None:
    # 단어 사이의 두 칸(양쪽 정렬의 흔적)은 붙이지 않는다. docparse가 같은지는 d11 「수신  내부결재」로 확인할 것으로 남겼다.
    assert texts(paragraph("p0", "수신  내부결재"), paragraph("p1", "각 종양의     직경")) == [
        ("paragraph", "수신 내부결재"),
        ("paragraph", "각 종양의 직경"),
    ]


def test_single_syllables_one_space_apart_stay_apart() -> None:
    assert texts(paragraph("p0", "□ 약 력")) == [("paragraph", "□ 약 력")]


def test_letters_one_space_apart_are_not_joined_across_a_wider_gap() -> None:
    assert texts(paragraph("p0", "한 국 대 학 교  총 장  귀 하")) == [("paragraph", "한 국 대 학 교 총 장 귀 하")]


def test_heading_text_is_tidied_like_a_paragraph() -> None:
    assert texts(paragraph("p0", "3. 검토 의견   * [작성자 메모]"), styles={"p0": "개요 1"}) == [
        ("heading", "3. 검토 의견 * [작성자 메모]")
    ]


def test_space_runs_fold_on_every_line_and_only_the_paragraph_ends_are_stripped() -> None:
    assert texts(paragraph("p0", "  가. 첫 줄  \n    나.  둘째 줄 ")) == [("paragraph", "가. 첫 줄 \n 나. 둘째 줄")]


def test_paragraph_of_one_repeated_star_is_left_out() -> None:
    assert texts(paragraph("p0", "공고문"), paragraph("p1", "*" * 102), paragraph("p2", "본문")) == [
        ("paragraph", "공고문"),
        ("paragraph", "본문"),
    ]


@pytest.mark.parametrize("rule", ["-" * 42, "=" * 10, "─" * 20, "–" * 30, "* * *"])
def test_paragraph_of_a_repeated_rule_character_is_left_out(rule: str) -> None:
    assert texts(paragraph("p0", rule), paragraph("p1", "본문")) == [("paragraph", "본문")]


@pytest.mark.parametrize("marks", ["○○○", "........", "~~~~~", "**"])
def test_symbol_lines_that_are_not_rules_stay(marks: str) -> None:
    assert texts(paragraph("p0", marks)) == [("paragraph", marks)]


def test_short_symbol_lines_with_text_marks_stay() -> None:
    assert texts(paragraph("p0", "  = ○○○○"), paragraph("p1", "     - △ △")) == [
        ("paragraph", "= ○○○○"),
        ("paragraph", "- △ △"),
    ]


def test_hwp5_cell_text_joins_single_syllables_spaced_apart() -> None:
    cell_paragraph = paragraph("t/c0/p0", "  건  명  ")
    line = Border("solid", 0.4, "#000000")
    boxed = CellInfo(0, 0, 1, 1, False, Borders(line, line, line, line))
    cell = Element("t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(cell_paragraph,), cell=boxed)
    table = Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,), table=TableInfo(1, 1))
    elements = okf_elements(hwp(table), HwpSource())

    assert [cell.text for e in elements if e.table for cell in e.table.cells] == ["건명"]


def test_code_block_keeps_its_indentation_and_space_runs() -> None:
    code = "def f():\n    if  x:\n        return 1"
    assert texts(paragraph("p0", code, kind=Kind.CODE_BLOCK)) == [("paragraph", code)]


def test_hwpx_paragraph_text_is_not_tidied() -> None:
    assert texts(paragraph("p0", "   모  집  공  고  "), fmt=FormatCode.HWPX) == [("paragraph", "   모  집  공  고  ")]


def test_hwpx_rule_line_is_kept() -> None:
    assert texts(paragraph("p0", "-" * 42), fmt=FormatCode.HWPX) == [("paragraph", "-" * 42)]


def captioned_table(*captions: str) -> tuple[Element, ...]:
    """칸 하나인 표와 그 표에 딸린 캡션들. 캡션은 표 앞 문단으로 나온다."""
    line = Border("solid", 0.4, "#000000")
    boxed = CellInfo(0, 0, 1, 1, False, Borders(line, line, line, line))
    cell = Element(
        "t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(paragraph("t/c0/p0", "값"),), cell=boxed
    )
    table = Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,), table=TableInfo(1, 1))
    return (table, *(paragraph(f"t/cap{index}", text, kind=Kind.CAPTION) for index, text in enumerate(captions)))


def engine_heading(element_id: str, text: str) -> Element:
    return paragraph(element_id, text, kind=Kind.HEADING, heading=HeadingInfo(1, HeadingSource.FONT_EMPHASIS))


def test_hwp5_table_caption_is_tidied_and_a_rule_caption_is_left_out() -> None:
    assert texts(*captioned_table("  표  1. 사업비  ", "-" * 42)) == [("paragraph", "표 1. 사업비")]


@pytest.mark.parametrize("fmt", [FormatCode.HWPX, FormatCode.DOCX])
def test_table_caption_outside_hwp5_keeps_its_spaces_and_rule_caption(fmt: FormatCode) -> None:
    assert texts(*captioned_table("  표  1. 사업비  ", "-" * 42), fmt=fmt) == [
        ("paragraph", "  표  1. 사업비  "),
        ("paragraph", "-" * 42),
    ]


def test_hwp5_heading_of_a_rule_line_is_left_out() -> None:
    # 제목 스타일은 글이 40자 이하일 때만 제목이 되므로, 제목 쪽 검사를 거치게 짧은 가로줄을 쓴다.
    assert texts(paragraph("p0", "-" * 10), paragraph("p1", "3. 검토"), styles={"p0": "개요 1", "p1": "개요 1"}) == [
        ("heading", "3. 검토")
    ]


@pytest.mark.parametrize("fmt", [FormatCode.HWPX, FormatCode.DOCX])
def test_heading_outside_hwp5_keeps_its_spaces_and_rule_line(fmt: FormatCode) -> None:
    assert texts(engine_heading("h0", "  3.  검토  의견 "), engine_heading("h1", "-" * 42), fmt=fmt) == [
        ("heading", "  3.  검토  의견 "),
        ("heading", "-" * 42),
    ]


@pytest.mark.parametrize("kind", [Kind.LIST_ITEM, Kind.QUOTE])
def test_list_item_and_quote_follow_the_paragraph_format_rule(kind: Kind) -> None:
    items = (paragraph("p0", "  가.  첫  항목 ", kind=kind), paragraph("p1", "-" * 42, kind=kind))

    assert texts(*items) == [("paragraph", "가. 첫 항목")]
    assert texts(*items, fmt=FormatCode.HWPX) == [("paragraph", "  가.  첫  항목 "), ("paragraph", "-" * 42)]


def test_markdown_code_block_keeps_its_indentation(tmp_path: Path) -> None:
    source = tmp_path / "sample.md"
    source.write_text("```\ndef f():\n    if x:\n        return 1\n```\n", encoding="utf-8")

    assert built_texts(source) == [("paragraph", "def f():\n    if x:\n        return 1\n")]


def test_markdown_paragraph_keeps_its_space_runs(tmp_path: Path) -> None:
    source = tmp_path / "sample.md"
    source.write_text("본문  두 칸과   세 칸.\n", encoding="utf-8")

    assert built_texts(source) == [("paragraph", "본문  두 칸과   세 칸.")]


def test_docx_paragraphs_keep_their_leading_indentation(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    source.write_bytes(_docx(_para("{") + _para('  "id": "a1",') + _para('    "items": [1,  2]') + _para("}")))

    assert built_texts(source) == [
        ("paragraph", "{"),
        ("paragraph", '  "id": "a1",'),
        ("paragraph", '    "items": [1,  2]'),
        ("paragraph", "}"),
    ]


def test_docx_fill_in_line_of_underscores_is_kept(tmp_path: Path) -> None:
    source = tmp_path / "sample.docx"
    source.write_bytes(_docx(_para("성명:") + _para("_" * 16)))

    assert built_texts(source) == [("paragraph", "성명:"), ("paragraph", "_" * 16)]


@pytest.mark.corpus
def test_rule_lines_between_table_captions_are_left_out_of_a_real_document() -> None:
    rule = "-" * 42
    canonical = parse(RULED_CAPTIONS)
    rules_in_source = [e for e in iter_all_elements(canonical.document) if e.text and e.text.strip() == rule]

    texts_out = [e.text for e in docparse.build_document(RULED_CAPTIONS).elements]

    assert (len(rules_in_source), rule in texts_out, "표 8 한 줄로 입력" in texts_out) == (2, False, True)


@pytest.mark.corpus
def test_table_captions_of_a_real_hwpx_document_keep_their_spaces_and_rule_lines() -> None:
    texts_out = [e.text for e in docparse.build_document(HWPX_CAPTIONS).elements]

    assert ("표  위 캡션" in texts_out, "표 위 캡션" in texts_out, texts_out.count("-" * 42)) == (True, False, 2)


@pytest.mark.corpus
def test_spaced_title_of_a_real_document_comes_out_joined() -> None:
    texts_out = [e.text for e in docparse.build_document(SPACED_TITLE).elements]

    assert ("목차" in texts_out, "목  차" in texts_out) == (True, False)


def boxed_cell_texts(text: str, fmt: FormatCode) -> list[str]:
    """선을 두른 칸 하나짜리 표에 문단 하나를 넣고, fmt 형식 정본으로 본 칸 글."""
    line = Border("solid", 0.4, "#000000")
    boxed = CellInfo(0, 0, 1, 1, False, Borders(line, line, line, line))
    cell = Element(
        "t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(paragraph("t/c0/p0", text),), cell=boxed
    )
    table = Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,), table=TableInfo(1, 1))
    elements = okf_elements(hwp(table, fmt=fmt), HwpSource())
    return [cell.text for e in elements if e.table for cell in e.table.cells]


@pytest.mark.parametrize("fmt", [FormatCode.HWPX, FormatCode.DOCX])
def test_cell_text_outside_hwp5_folds_spaces_but_keeps_syllables_apart(fmt: FormatCode) -> None:
    assert boxed_cell_texts("  성    명 :  ", fmt) == ["성 명 :"]


def test_hwp5_cell_keeps_words_spaced_apart_by_two_spaces_as_words() -> None:
    assert boxed_cell_texts("접수  기관", FormatCode.HWP5) == ["접수 기관"]


def grid_texts(*paragraphs: Element) -> list[str]:
    """read_table_grid 경로처럼 장식 줄을 빼지 않고 낸 요소 글."""
    elements = okf_elements(hwp(*paragraphs), HwpSource(), drop_decoration_lines=False)
    return [e.text for e in elements if e.kind != ElementKind.TABLE]


def test_table_grid_path_keeps_rule_lines_and_still_tidies_paragraphs() -> None:
    rule = "*" * 102
    assert grid_texts(paragraph("p0", " 참  가  안  내"), paragraph("p1", rule), paragraph("p2", "알림  글 ")) == [
        "참가안내",
        rule,
        "알림 글",
    ]


def test_table_grid_path_keeps_rule_captions() -> None:
    elements = okf_elements(
        hwp(*captioned_table("  표  1. 사업비  ", "-" * 42)), HwpSource(), drop_decoration_lines=False
    )

    assert [e.text for e in elements if e.kind != ElementKind.TABLE] == ["표 1. 사업비", "-" * 42]


@pytest.mark.corpus
@pytest.mark.parametrize("reader", ["read_table_grid", "read_hwp_view"])
def test_table_grid_of_a_real_document_keeps_the_rule_lines_between_captions(reader: str, tmp_path: Path) -> None:
    rule = "-" * 42
    grid = (
        docparse.read_table_grid(RULED_CAPTIONS)
        if reader == "read_table_grid"
        else docparse.read_hwp_view(RULED_CAPTIONS, tmp_path)[1]
    )
    texts_out = [e.text for e in grid.elements]

    assert (texts_out.count(rule), "표 8 한 줄로 입력" in texts_out) == (2, True)
