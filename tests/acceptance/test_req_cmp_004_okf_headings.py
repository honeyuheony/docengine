"""REQ-CMP-004: docparse 호환 계층의 hwp 제목 판정. 문단 스타일 이름과 개조식 번호·기호 줄 묶음으로 제목과 단계를 정한다.

근거(3차 대조)와 측정: docs/mission/compat-headings.md. 작은 정본 시험은 말뭉치 없이 돌고, 공개 말뭉치 시험은 corpus 표시를 단다.
"""

import functools
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docengine import api
from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    Document,
    Element,
    EngineLog,
    FormatCode,
    HeadingInfo,
    HeadingSource,
    IdStability,
    Kind,
    ListItemInfo,
    MarkerType,
    Metadata,
    Method,
    NoteRef,
    ResultVersion,
    TextRun,
)
from docparse._headings import raise_list_headings
from docparse._okf import HwpSource, okf_elements
from docparse.document import Element as OkfElement
from docparse.document import ElementKind, OkfDocument
from docparse.outline import recompute_section_paths

CORPUS = corpus_root()
D01 = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
#: 식약처 보도자료. docengine 정본에는 표 밖 제목이 없고 「■」 줄 셋이 절 제목이다.
SYMBOL_HEADED = CORPUS / "public/kr_156369125_190692515.hwp"
#: 개요 수준을 쓴 문서(회사 표본 d12). 호환 계층이 제목을 그대로 둔다.
D12 = CORPUS / "oss/rhwp/hwpspec.hwp"
#: 행정업무운영 편람(회사 표본 d11). 장 제목(장-제목 스타일)과 간지 제목(++간지제목 스타일), 절 표지·이름 줄이 글상자 안에 있다.
D11 = CORPUS / "oss/rhwp/2025 행정업무운영 편람(최종).hwp"
ISSUE2559 = CORPUS / "oss/rhwp/issue2559__1341000_research_report_footnotes.hwp"
KTX = CORPUS / "oss/rhwp/KTX.hwp"
PR1674 = CORPUS / "oss/rhwp/pr-1674.hwp"
#: 회사 표본 d27(법제처 서식).
LAW = CORPUS / "public/law_17649223.hwp"
#: 수학 모의고사. 과목 상자(「확률과 통계」 등)와 조건 상자(「㈎ …」)가 글상자 안에 있다.
MATH_EXAM = CORPUS / "oss/rhwp/3-10월_교육_통합_2022.hwp"
#: 지난 검토가 틀린 제목으로 판정한 「※」 덧붙임 줄 15개. 문단 스타일이 제목이 아니면 문단이다.
NOTE_ADDENDA = {
    ISSUE2559: [
        "※ 관련 교육규칙에 명시",
        "※ 관련 시행령, 규정 등에 명시",
        "※ 관련 시행령, 규정 등에 명시",
        "※ 교육공무원법(제12조)과 초중등교육법(교장자격기준 별표 1)의 관련 내용 개정",
        "※ 교원자격검정령(23조 ③)에 관련 조항 추가",
        "※ 관련 법령 개정에 따라 해당 내용 조정",
        "※ 학교내규 및 교육청의 교장 공모제 운영, 관리 관련 규정에 해당 사항을 명시",
        "※ 당해 학교 학교운영위원회 규정에 관련 사항 명시",
    ],
    KTX: ["※ 상세내용은 II. 사업 지원 내용 및 신청 안내 참조"],
    PR1674: [
        "※ (응시코드 A에 한함) ‘⑤ 전문지식과 그 응용능력’ 항목에 대하여는 세부평가 병행 실시",
        "※ “응시번호”는 서류전형 합격자 발표 전까지 휴대폰 SMS로 통보 예정",
        "※ 해당분야(응시코드 A)에 한함",
        "※ 해당분야(응시코드 B)에 한함",
        "※ 글씨크기 등은 작성자가 적절히 조절하여 워드프로세서로 작성 (기재사항이 많을 경우 여러 장으로 작성)",
        "※ 외국어로 기재된 증빙자료에는 반드시 한글번역본(공증 필) 함께 첨부",
    ],
}
#: 문단 스타일이 제목(소제목)이라 docparse 0.4.0 규칙으로 제목인 「※」 줄(3차 대조: 「※」 줄은 스타일이 제목일 때만 제목).
STYLED_NOTE_LINES = {"※ 해당분야(응시코드 A)에 한함", "※ 해당분야(응시코드 B)에 한함"}
#: 글상자 안의 제목 스타일 줄(3차 대조: d11의 장-제목 5개와 ++간지제목 4개가 제목).
BOXED_SECTION_TITLES = {
    D11: [
        "제1장. 행정업무 운영 개요",
        "제2장. 공문서 관리 등 행정업무의 처리",
        "제3장. 행정업무의 효율적 수행",
        "제4장. 행정업무의 관리",
        "제5장. 질의 및 답변",
        "행정업무",
        "운영 개요",
        "공문서 관리 등 \n행정업무의 처리",
        "행정업무의 관리",
    ],
}
#: 3차 대조의 d11 예(스타일이 제목이 아니어서 문단)인 줄의 기록 위치와 글. 같은 글의 줄은 이것 하나다(목차 줄은 끝에 쪽 번호가 붙는다).
D11_SECTION_TITLE_LINE = ("2:112", "제1절 공문서의 작성 및 처리")
BODY = 15.0


def run(text: str, size: float, bold: bool) -> TextRun:
    return TextRun(0, len(text), bold, False, False, False, "#000000", "바탕", size)


def paragraph(element_id: str, text: str, size: float = BODY, bold: bool = False, **fields: Any) -> Element:
    kind = fields.pop("kind", Kind.PARAGRAPH)
    return Element(
        element_id,
        kind,
        element_id,
        Method.SOURCE_STRUCTURE,
        (),
        text=text,
        runs=(run(text, size, bold),),
        **fields,
    )


def table(element_id: str) -> Element:
    return Element(element_id, Kind.TABLE, element_id, Method.SOURCE_STRUCTURE, ())


def picture(element_id: str) -> Element:
    return Element(element_id, Kind.PICTURE, element_id, Method.SOURCE_STRUCTURE, ())


def text_box(element_id: str, *children: Element) -> Element:
    return Element(element_id, Kind.TEXT_BOX, element_id, Method.SOURCE_STRUCTURE, (), children=children)


def engine_heading(element_id: str, text: str, level: int, size: float) -> Element:
    return paragraph(
        element_id, text, size, True, kind=Kind.HEADING, heading=HeadingInfo(level, HeadingSource.FONT_EMPHASIS)
    )


def body_text(element_id: str) -> Element:
    return paragraph(element_id, "이 문단은 본문이며 제목 판정에서 본문 글자 크기를 정하는 긴 글이다. " * 3)


def hwp(*children: Element, fmt: FormatCode = FormatCode.HWP5, notes: tuple[Element, ...] = ()) -> Canonical:
    section = Element("s0", Kind.SECTION, "s0", Method.SOURCE_STRUCTURE, (), children=children)
    return Canonical(
        SCHEMA_VERSION,
        ResultVersion(1, 1),
        Metadata(format=fmt),
        Document((section,), (), notes, (), 0.0),
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
        pages=(),
    )


def headings_of(canonical: Canonical, styles: dict[str, str] | None = None) -> list[tuple[str, int | None]]:
    source = HwpSource(styles=styles or {})
    return [(e.text, e.level) for e in okf_elements(canonical, source) if e.kind == ElementKind.HEADING]


def paths_after_headings(canonical: Canonical) -> list[tuple[str, ...]]:
    """제목 바로 뒤의 제목 아닌 요소마다의 section_path. 제목 요소 자신의 경로에는 자신이 없으므로 절을 여는지는 이 값으로 본다."""
    elements = okf_elements(canonical, HwpSource())
    return [
        follower.section_path
        for heading, follower in pairwise(elements)
        if heading.kind == ElementKind.HEADING and follower.kind != ElementKind.HEADING
    ]


def test_symbol_line_group_becomes_headings_with_section_paths() -> None:
    canonical = hwp(
        paragraph("p0", "□ 추진 배경", 16.0),
        body_text("p1"),
        paragraph("p2", "□ 추진 계획", 16.0),
        body_text("p3"),
    )

    assert headings_of(canonical) == [("□ 추진 배경", 1), ("□ 추진 계획", 1)]
    assert [e.section_path for e in okf_elements(canonical, HwpSource())] == [
        (),
        ("□ 추진 배경",),
        (),
        ("□ 추진 계획",),
    ]
    assert paths_after_headings(canonical) == [("□ 추진 배경",), ("□ 추진 계획",)]


def test_child_heading_path_holds_its_parent_heading_but_not_itself() -> None:
    canonical = hwp(
        paragraph("p0", "□ 추진 배경", 16.0),
        paragraph("p1", "가. 세부 내용", 15.0),
        body_text("p2"),
        paragraph("p3", "나. 추가 내용", 15.0),
        body_text("p4"),
        paragraph("p5", "□ 추진 계획", 16.0),
        body_text("p6"),
    )

    assert headings_of(canonical) == [
        ("□ 추진 배경", 1),
        ("가. 세부 내용", 2),
        ("나. 추가 내용", 2),
        ("□ 추진 계획", 1),
    ]
    assert [e.section_path for e in okf_elements(canonical, HwpSource())][:3] == [
        (),
        ("□ 추진 배경",),
        ("□ 추진 배경", "가. 세부 내용"),
    ]


@pytest.mark.parametrize(
    ("style", "level"),
    [
        pytest.param("개요 3", 3, id="outline-ko"),
        pytest.param("heading 2", 2, id="heading-n"),
        pytest.param("Outline 1", 1, id="outline-en"),
        pytest.param("Title", 1, id="title"),
        pytest.param("소제목", 1, id="other-title-name"),
        pytest.param("표제목", 1, id="table-title-without-space"),
        pytest.param("장-제목", 1, id="chapter-title"),
        pytest.param("첫번째 제목", 1, id="first-ordinal"),
        pytest.param("두번째 제목", 2, id="second-ordinal"),
        pytest.param("부제목", None, id="subtitle"),
        pytest.param("표 제목", None, id="table-caption"),
        pytest.param("그림 제목", None, id="figure-caption"),
        pytest.param("차례 제목", None, id="toc-title"),
        pytest.param("차례 개요 3", None, id="toc-outline"),
        pytest.param("바탕글", None, id="body"),
    ],
)
def test_paragraph_style_name_decides_heading_and_level(style: str, level: int | None) -> None:
    canonical = hwp(body_text("p0"), paragraph("p1", "추진 배경", BODY), body_text("p2"))

    expected = [] if level is None else [("추진 배경", level)]
    assert headings_of(canonical, {"p1": style}) == expected


def test_heading_style_line_longer_than_forty_characters_stays_a_paragraph() -> None:
    line = "※ " + "가" * 39
    canonical = hwp(paragraph("p0", line, BODY), body_text("p1"), paragraph("p2", line[:40], BODY), body_text("p3"))

    assert headings_of(canonical, {"p0": "개요 4", "p2": "개요 4"}) == [(line[:40], 4)]


def test_heading_style_paragraph_in_a_table_cell_stays_cell_text() -> None:
    title = paragraph("t/c0/p0", "추진 배경", BODY)
    cell = Element("t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(title,))
    canonical = hwp(Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,)), body_text("p0"))

    assert headings_of(canonical, {"t/c0/p0": "개요 1"}) == []


def test_heading_style_paragraph_in_a_text_box_is_a_heading_and_other_box_lines_are_paragraphs() -> None:
    canonical = hwp(
        text_box("tb", paragraph("tb/p0", "행정업무", 20.0, True), paragraph("tb/p1", "제1절", 20.0, True)),
        body_text("p0"),
    )

    assert headings_of(canonical, {"tb/p0": "++간지제목", "tb/p1": "절 숫자"}) == [("행정업무", 1)]


def test_note_line_with_a_heading_style_is_a_heading() -> None:
    canonical = hwp(body_text("p0"), paragraph("p1", "※ 연금 재정 전망", BODY), body_text("p2"))

    assert headings_of(canonical, {"p1": "표제목"}) == [("※ 연금 재정 전망", 1)]


@pytest.mark.parametrize("following", [table("t0"), picture("g0"), text_box("tb", body_text("tb/p0"))])
def test_short_note_line_before_a_table_picture_or_box_without_a_heading_style_stays_a_paragraph(
    following: Element,
) -> None:
    canonical = hwp(paragraph("p0", "※ 연금 재정 전망", 16.0, True), following, body_text("p1"))

    assert headings_of(canonical, {"p0": "바탕글"}) == []


@pytest.mark.parametrize("head", ["※", "*", "＊"])
def test_note_lines_are_not_raised_as_a_list_group(head: str) -> None:
    canonical = hwp(
        paragraph("p0", f"{head} 참고 사항", BODY),
        body_text("p1"),
        paragraph("p2", f"{head} 관련 법령", BODY),
        body_text("p3"),
    )

    assert headings_of(canonical) == []


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("1. " + "가" * 38, "2. " + "나" * 38, id="over-40-characters"),
        pytest.param("1. 사업 기간: 6개월", "2. 사업 비용: 1억", id="colon"),
        pytest.param("1. 서류를 낸다.", "2. 심사를 한다.", id="period-end"),
        pytest.param("1. 서류를 낸다", "2. 심사를 한다", id="da-end"),
        pytest.param("1. 서류를 내야 함", "2. 심사를 해야 함", id="ham-end"),
        pytest.param("1. 제출 대상임", "2. 심사 대상임", id="im-end"),
        pytest.param("1. 서류를 받음", "2. 심사를 마침음", id="eum-end"),
    ],
)
def test_group_mostly_not_title_like_stays_paragraphs(first: str, second: str) -> None:
    canonical = hwp(paragraph("p0", first), body_text("p1"), paragraph("p2", second), body_text("p3"))

    assert headings_of(canonical) == []


def test_group_raises_when_more_than_half_are_title_like() -> None:
    canonical = hwp(
        paragraph("p0", "1. 사업 개요"),
        body_text("p1"),
        paragraph("p2", "2. 추진 계획"),
        body_text("p3"),
        paragraph("p4", "3. 사업 기간: 6개월"),
        body_text("p5"),
    )

    assert [text for text, _ in headings_of(canonical)] == ["1. 사업 개요", "2. 추진 계획", "3. 사업 기간: 6개월"]


def test_group_mostly_without_content_stays_paragraphs() -> None:
    canonical = hwp(
        paragraph("p0", "1. 사업 개요"),
        paragraph("p1", "2. 추진 계획"),
        paragraph("p2", "3. 기대 효과"),
        body_text("p3"),
    )

    assert headings_of(canonical) == []


def test_single_item_group_stays_a_paragraph_when_the_document_has_other_headings() -> None:
    # 같은 차례의 다른 기호(■ 뒤의 □)는 앞 묶음을 닫으므로 「□ 추진 배경」은 항목 하나뿐인 새 묶음이다.
    canonical = hwp(
        paragraph("p0", "■ 사업 목적", 16.0),
        body_text("p1"),
        paragraph("p2", "■ 사업 범위", 16.0),
        body_text("p3"),
        paragraph("p4", "□ 추진 배경", 16.0),
        body_text("p5"),
    )
    elements = okf_elements(canonical, HwpSource())

    assert headings_of(canonical) == [("■ 사업 목적", 1), ("■ 사업 범위", 1)]
    assert [e.kind for e in elements if e.text == "□ 추진 배경"] == [ElementKind.PARAGRAPH]


def test_single_item_group_stays_a_paragraph_when_the_document_has_a_style_heading() -> None:
    canonical = hwp(paragraph("p0", "사업 개요", BODY), paragraph("p1", "□ 추진 배경", 16.0), body_text("p2"))

    assert headings_of(canonical, {"p0": "개요 1"}) == [("사업 개요", 1)]


@pytest.mark.parametrize("line", ["1. 사업 개요", "1. 수출 실적", "□ 추진 배경", "■ 시행규칙 [별지 제1호서식]"])
def test_single_item_rises_in_a_document_without_headings(line: str) -> None:
    # 호환 끔에서 제목이 0개인 문서의 docparse 1단계 제목은 머리가 「1.」·□·■인 단독 줄이었다(5차 대조 7건).
    canonical = hwp(paragraph("p0", line), body_text("p1"))

    assert headings_of(canonical) == [(line, 1)]


@pytest.mark.parametrize(
    "line", ["① 첫째 답", "- 세부 내용", "- 다음 -", "가. 세부 내용", "● 이수 과목", "○ 추진 배경"]
)
def test_single_item_with_another_head_stays_a_paragraph_in_a_document_without_headings(line: str) -> None:
    canonical = hwp(paragraph("p0", line), body_text("p1"))

    assert headings_of(canonical) == []


@pytest.mark.parametrize(
    "line", ["1. 다음 가운데 옳은 것은?", "□ 질의 응답을 살펴보면,", "1. 다음 글의 주제로 알맞은 것 [3점]"]
)
def test_single_item_ending_like_a_question_or_clause_stays_a_paragraph_in_a_document_without_headings(
    line: str,
) -> None:
    assert headings_of(hwp(paragraph("p0", line), body_text("p1"))) == []


@pytest.mark.parametrize(
    "children",
    [
        (paragraph("p0", "1. 신청 기간 안에 서류를 낸다."), body_text("p1")),
        (body_text("p0"), paragraph("p1", "1. 사업 개요")),
    ],
    ids=["not-title-like", "without-content"],
)
def test_single_item_missing_a_group_condition_stays_a_paragraph_in_a_document_without_headings(
    children: tuple[Element, ...],
) -> None:
    assert headings_of(hwp(*children)) == []


def test_only_the_outermost_single_item_rises_in_a_document_without_headings() -> None:
    canonical = hwp(paragraph("p0", "1. 사업 개요"), paragraph("p1", "□ 세부 배경"), body_text("p2"))

    assert headings_of(canonical) == [("1. 사업 개요", 1)]


def test_child_group_rises_only_when_its_parent_group_rises() -> None:
    canonical = hwp(
        paragraph("p0", "□ 국세 체납으로 규제 중인 자는 신청할 수 없음"),
        paragraph("p1", "가. 세부 내용"),
        body_text("p2"),
        paragraph("p3", "나. 추가 내용"),
        body_text("p4"),
        paragraph("p5", "□ 서류를 허위로 기재한 자는 신청할 수 없음"),
        body_text("p6"),
    )

    assert headings_of(canonical) == []


def test_group_level_counts_from_the_style_heading_before_it() -> None:
    canonical = hwp(
        paragraph("p0", "사업 개요", BODY),
        paragraph("p1", "1. 추진 배경"),
        body_text("p2"),
        paragraph("p3", "2. 추진 계획"),
        body_text("p4"),
    )

    assert headings_of(canonical, {"p0": "개요 2"}) == [("사업 개요", 2), ("1. 추진 배경", 3), ("2. 추진 계획", 3)]


def test_style_heading_closes_list_items_open_before_it() -> None:
    canonical = hwp(
        paragraph("p0", "□ 국세 체납으로 규제 중인 자는 신청할 수 없음"),
        body_text("p1"),
        paragraph("p2", "사업 개요", BODY),
        paragraph("p3", "가. 추진 배경"),
        body_text("p4"),
        paragraph("p5", "나. 추진 계획"),
        body_text("p6"),
    )

    assert headings_of(canonical, {"p2": "개요 1"}) == [("사업 개요", 1), ("가. 추진 배경", 2), ("나. 추진 계획", 2)]


def test_heading_style_paragraph_in_a_table_cell_does_not_set_the_level_of_later_groups() -> None:
    title = paragraph("t/c0/p0", "추진 배경", BODY)
    cell = Element("t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(title,))
    canonical = hwp(
        Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,)),
        paragraph("p0", "1. 사업 개요"),
        body_text("p1"),
        paragraph("p2", "2. 추진 계획"),
        body_text("p3"),
    )

    assert headings_of(canonical, {"t/c0/p0": "개요 2"}) == [("1. 사업 개요", 1), ("2. 추진 계획", 1)]


def test_number_restarting_at_one_starts_a_new_group() -> None:
    canonical = hwp(
        paragraph("p0", "1. 추진 배경"),
        body_text("p1"),
        paragraph("p2", "2. 추진 계획"),
        body_text("p3"),
        paragraph("p4", "1. 신청 기간 안에 서류를 내야 한다."),
        body_text("p5"),
        paragraph("p6", "2. 서류를 허위로 적으면 선정을 취소한다."),
        body_text("p7"),
    )

    assert headings_of(canonical) == [("1. 추진 배경", 1), ("2. 추진 계획", 1)]


def test_outer_symbol_line_closes_inner_symbol_items_before_it() -> None:
    # 식약처 보도자료처럼 머리의 「○」 문장 줄 뒤에 「■」 절이 온다. 「■」 절은 「○」 항목의 자식이 아니다.
    canonical = hwp(
        paragraph("p0", "○ 식품의약품안전처는 일반식품에도 기능성 표시를 허용한다고 밝혔다."),
        body_text("p1"),
        paragraph("p2", "■ 식품산업 활성화"),
        body_text("p3"),
        paragraph("p4", "■ 소비자 선택권 보장"),
        body_text("p5"),
    )

    assert headings_of(canonical) == [("■ 식품산업 활성화", 1), ("■ 소비자 선택권 보장", 1)]


def test_roman_numeral_chapter_lines_are_not_list_items() -> None:
    # d02처럼 장 줄이 「Ⅰ.」「Ⅱ.」이면 장 줄은 문단이고, 그 아래 □ 묶음이 1단계 제목이다.
    canonical = hwp(
        paragraph("p0", "Ⅰ. 지난해 성과"),
        paragraph("p1", "□ 자료 기반 강화"),
        body_text("p2"),
        paragraph("p3", "□ 지원 체계 정비"),
        body_text("p4"),
        paragraph("p5", "Ⅱ. 올해 방향"),
        paragraph("p6", "□ 좋은 여건"),
        body_text("p7"),
        paragraph("p8", "□ 나쁜 여건"),
        body_text("p9"),
    )

    assert headings_of(canonical) == [
        ("□ 자료 기반 강화", 1),
        ("□ 지원 체계 정비", 1),
        ("□ 좋은 여건", 1),
        ("□ 나쁜 여건", 1),
    ]


def test_decimal_number_line_closes_open_symbol_items_and_owns_the_symbol_group_after_it() -> None:
    # d02처럼 앞 절의 □ 항목 뒤에 「1.」 절 줄이 오면 「1.」 줄이 바깥 묶음이고 그 아래 □가 2단계다.
    canonical = hwp(
        paragraph("p0", "□ 좋은 여건"),
        body_text("p1"),
        paragraph("p2", "□ 나쁜 여건"),
        body_text("p3"),
        paragraph("p4", "1. 자료 확대 구축"),
        paragraph("p5", "□ 말뭉치 구축"),
        body_text("p6"),
        paragraph("p7", "□ 공유 체계 운영"),
        body_text("p8"),
        paragraph("p9", "2. 사전 기능 강화"),
        paragraph("p10", "□ 기준 사전 개편"),
        body_text("p11"),
        paragraph("p12", "□ 통합 사전 정비"),
        body_text("p13"),
    )

    assert headings_of(canonical) == [
        ("□ 좋은 여건", 1),
        ("□ 나쁜 여건", 1),
        ("1. 자료 확대 구축", 1),
        ("□ 말뭉치 구축", 2),
        ("□ 공유 체계 운영", 2),
        ("2. 사전 기능 강화", 1),
        ("□ 기준 사전 개편", 2),
        ("□ 통합 사전 정비", 2),
    ]


def test_latin_small_o_lines_form_a_symbol_group_like_circles() -> None:
    # 보고 양식처럼 「2.」 항목 아래 「o」 줄이 「-」 줄을 거느리면 「o」 묶음이 2단계 제목이다.
    canonical = hwp(
        paragraph("p0", "1. 한 줄 요약"),
        paragraph("p1", "※ 덧붙이는 설명"),
        paragraph("p2", "2. 관련 사항"),
        paragraph("p3", "o 첫째 사항"),
        paragraph("p4", "- 세부 내용"),
        paragraph("p5", "- 다른 세부 내용"),
        paragraph("p6", "o 둘째 사항"),
        paragraph("p7", "- 세부 내용"),
        paragraph("p8", "3. 참고 사항"),
        paragraph("p9", "o 문의처는 담당 부서다. 끝."),
    )

    assert headings_of(canonical) == [
        ("1. 한 줄 요약", 1),
        ("2. 관련 사항", 1),
        ("o 첫째 사항", 2),
        ("o 둘째 사항", 2),
        ("3. 참고 사항", 1),
    ]


@pytest.mark.parametrize("head", ["o", "ㅇ"])
def test_single_circle_like_child_with_content_rises_under_a_raised_item(head: str) -> None:
    # 특수 보고 양식처럼 올라간 「2.」 항목 아래 「o」 줄이 하나뿐이어도 「-」 줄을 거느리면 2단계 제목이다.
    canonical = hwp(
        paragraph("p0", "1. 한 줄 요약"),
        body_text("p1"),
        paragraph("p2", "2. 관련 사항"),
        paragraph("p3", f"{head} 첫째 사항"),
        paragraph("p4", "- 세부 내용"),
    )

    assert headings_of(canonical) == [("1. 한 줄 요약", 1), ("2. 관련 사항", 1), (f"{head} 첫째 사항", 2)]


@pytest.mark.parametrize(
    ("child", "after"),
    [
        pytest.param("o 문의처는 담당 부서다", "- 세부 내용", id="not-title-like"),
        pytest.param("o 첫째 사항", None, id="without-content"),
        pytest.param("○ 첫째 사항", "- 세부 내용", id="other-circle"),
        pytest.param("- 첫째 사항", "· 세부 내용", id="dash"),
        pytest.param("가. 첫째 사항", "- 세부 내용", id="hangul-number"),
    ],
)
def test_single_child_stays_a_paragraph_under_a_raised_item(child: str, after: str | None) -> None:
    lines = [paragraph("p0", "1. 한 줄 요약"), body_text("p1"), paragraph("p2", "2. 관련 사항"), paragraph("p3", child)]
    if after is not None:
        lines.append(paragraph("p4", after))
    else:
        lines.append(paragraph("p4", "3. 참고 사항"))
        lines.append(body_text("p5"))
    heads = [text for text, _ in headings_of(hwp(*lines))]

    assert child not in heads
    assert heads[:2] == ["1. 한 줄 요약", "2. 관련 사항"]


def test_single_circle_like_item_right_under_a_style_heading_stays_a_paragraph() -> None:
    canonical = hwp(paragraph("p0", "사업 개요", BODY), paragraph("p1", "o 추진 배경"), body_text("p2"))

    assert headings_of(canonical, {"p0": "개요 1"}) == [("사업 개요", 1)]


def test_single_circle_like_child_stays_a_paragraph_under_an_item_that_does_not_rise() -> None:
    canonical = hwp(
        paragraph("p0", "1. 신청서를 내면 담당자가 확인하여 결과를 알린다."),
        body_text("p1"),
        paragraph("p2", "2. 서류를 허위로 적으면 선정을 취소한다."),
        paragraph("p3", "o 첫째 사항"),
        paragraph("p4", "- 세부 내용"),
    )

    assert headings_of(canonical) == []


def test_latin_small_o_without_a_space_after_it_is_not_a_symbol_head() -> None:
    canonical = hwp(
        paragraph("p0", "ok 사인을 받은 항목"),
        body_text("p1"),
        paragraph("p2", "ok 사인을 받지 못한 항목"),
        body_text("p3"),
    )

    assert headings_of(canonical) == []


def test_decimal_number_line_keeps_open_symbol_items_whose_outer_item_is_a_sentence() -> None:
    # 시험지 첫머리처럼 문장인 「◦」 안내 줄 뒤의 문항 줄은 안내 줄의 자식으로 남아 제목이 되지 않는다.
    canonical = hwp(
        paragraph("p0", "◦ 이 시험지는 두 문항으로 되어 있습니다."),
        paragraph("p1", "◦ 답은 답안지에 적으십시오."),
        paragraph("p2", "1. 다음 가운데 옳은 것은?"),
        paragraph("p3", "① 첫째 답"),
        paragraph("p4", "② 둘째 답"),
        paragraph("p5", "2. 다음 가운데 틀린 것은?"),
        paragraph("p6", "① 첫째 답"),
        paragraph("p7", "② 둘째 답"),
    )

    assert headings_of(canonical) == []


def test_title_like_decimal_line_closes_a_sentence_symbol_item_in_a_document_without_headings() -> None:
    # 보도자료처럼 첫머리 요약 문장 줄(◇) 뒤에 절 번호 줄이 오면, 제목이 하나도 없는 문서에서는 절 번호 묶음이 1단계 제목이다.
    canonical = hwp(
        paragraph("p0", "◇ 시는 올해 지역 축제 안내 자료를 새로 펴냈다고 밝혔다."),
        body_text("p1"),
        paragraph("p2", "1. 봄 축제 일정"),
        body_text("p3"),
        paragraph("p4", "2. 가을 축제 일정"),
        body_text("p5"),
    )

    assert headings_of(canonical) == [("1. 봄 축제 일정", 1), ("2. 가을 축제 일정", 1)]


def test_sentence_decimal_line_keeps_a_sentence_symbol_item_open_in_a_document_without_headings() -> None:
    canonical = hwp(
        paragraph("p0", "◇ 시는 올해 지역 축제 안내 자료를 새로 펴냈다고 밝혔다."),
        body_text("p1"),
        paragraph("p2", "1. 신청서를 내면 담당자가 확인하여 결과를 알린다."),
        body_text("p3"),
        paragraph("p4", "2. 축제 일정"),
        body_text("p5"),
        paragraph("p6", "3. 참가 비용"),
        body_text("p7"),
    )

    assert headings_of(canonical) == []


def test_decimal_line_keeps_a_sentence_symbol_item_open_when_the_document_has_a_style_heading() -> None:
    canonical = hwp(
        paragraph("p0", "축제 안내", BODY),
        paragraph("p1", "◇ 시는 올해 지역 축제 안내 자료를 새로 펴냈다고 밝혔다."),
        body_text("p2"),
        paragraph("p3", "1. 봄 축제 일정"),
        body_text("p4"),
        paragraph("p5", "2. 가을 축제 일정"),
        body_text("p6"),
    )

    assert headings_of(canonical, {"p0": "개요 1"}) == [("축제 안내", 1)]


def test_symbol_line_without_text_is_not_a_group_item() -> None:
    # 신청서의 빈 체크 칸처럼 기호만 있는 줄은 항목이 아니라 앞 항목에 딸린 내용이다.
    canonical = hwp(
        paragraph("p0", "□ 추진 배경"),
        body_text("p1"),
        paragraph("p2", "□"),
        body_text("p3"),
        paragraph("p4", "□ 추진 계획"),
        body_text("p5"),
    )
    elements = okf_elements(canonical, HwpSource())

    assert headings_of(canonical) == [("□ 추진 배경", 1), ("□ 추진 계획", 1)]
    assert [e.section_path for e in elements if e.text == "□"] == [("□ 추진 배경",)]


@pytest.mark.parametrize("first, second", [("1) 세부 배경", "2) 세부 경과"), ("(1) 세부 배경", "(2) 세부 경과")])
def test_other_number_lines_under_a_symbol_item_stay_its_children(first: str, second: str) -> None:
    canonical = hwp(
        paragraph("p0", "□ 추진 배경"),
        paragraph("p1", first),
        body_text("p2"),
        paragraph("p3", second),
        body_text("p4"),
        paragraph("p5", "□ 추진 계획"),
        body_text("p6"),
    )

    assert headings_of(canonical) == [("□ 추진 배경", 1), (first, 2), (second, 2), ("□ 추진 계획", 1)]


def test_section_marker_lines_form_a_list_group_like_other_numbers() -> None:
    canonical = hwp(paragraph("p0", "제1절"), body_text("p1"), paragraph("p2", "제2절"), body_text("p3"))

    assert headings_of(canonical) == [("제1절", 1), ("제2절", 1)]


def test_table_of_contents_lines_are_neither_headings_nor_group_items() -> None:
    canonical = hwp(
        paragraph("p0", "1. 사업 개요\t3"),
        paragraph("p1", "2. 추진 계획\t5"),
        paragraph("p2", "1. 사업 개요"),
        body_text("p3"),
        paragraph("p4", "2. 추진 계획"),
        body_text("p5"),
    )
    elements = okf_elements(canonical, HwpSource())

    assert headings_of(canonical) == [("1. 사업 개요", 1), ("2. 추진 계획", 1)]
    assert [e.kind for e in elements[:2]] == [ElementKind.PARAGRAPH] * 2


def test_body_groups_after_a_table_of_contents_are_not_children_of_its_chapter_lines() -> None:
    # d07(kps-ai)처럼 목차 표가 풀리면 쪽 번호 없는 장 줄만 목차 줄 사이에 남는다. 본문 묶음이 마지막 장 줄의 자식이 되면 안 된다.
    canonical = hwp(
        paragraph("p0", "Ⅰ. 사업개요"),
        paragraph("p1", "   1. 사업일반\t1"),
        paragraph("p2", "   2. 추진배경\t1"),
        paragraph("p3", "Ⅱ. 사업추진 방향"),
        paragraph("p4", "   1. 사업목표\t3"),
        paragraph("p5", "1. 사업일반"),
        body_text("p6"),
        paragraph("p7", "2. 추진배경"),
        body_text("p8"),
    )

    assert headings_of(canonical) == [("1. 사업일반", 1), ("2. 추진배경", 1)]


def test_table_of_contents_line_keeps_open_items_that_already_own_content() -> None:
    # 본문 예시 줄이 목차 줄 꼴(끝의 「……」)이어도, 내용을 이미 가진 항목은 닫지 않는다(d11 편람의 공문 예시).
    canonical = hwp(
        paragraph("p0", "1. 추진 배경"),
        body_text("p1"),
        paragraph("p2", "(결문) 수신자 기획재정부장관, 교육부장관, ……"),
        paragraph("p3", "가. 세부 배경"),
        body_text("p4"),
        paragraph("p5", "나. 세부 경과"),
        body_text("p6"),
        paragraph("p7", "2. 추진 계획"),
        body_text("p8"),
    )

    assert headings_of(canonical) == [
        ("1. 추진 배경", 1),
        ("가. 세부 배경", 2),
        ("나. 세부 경과", 2),
        ("2. 추진 계획", 1),
    ]


def okf_paragraph(text: str, source: str | None = None, page: int | None = None) -> OkfElement:
    return OkfElement(ElementKind.PARAGRAPH, 0, text=text, source_paragraph=source, page=page)


def is_note_line(line: str) -> bool:
    return line.startswith("(주: ") and line.endswith(")")


def test_list_groups_rise_over_finished_okf_paragraphs_without_source_records() -> None:
    # 선 없는 표 행을 푼 문단처럼 원본 기록 위치가 없는 문단도 묶음 판정에 든다.
    body = "이 문단은 본문이며 묶음 항목에 딸린 내용이 되는 긴 글이다."
    elements = [
        okf_paragraph("□ 추진 배경"),
        okf_paragraph(body),
        OkfElement(ElementKind.TABLE, 0),
        okf_paragraph("□ 추진 계획"),
        okf_paragraph(body),
    ]

    raised = raise_list_headings(elements, is_note_line)

    assert [(e.kind, e.text, e.level) for e in raised if e.kind == ElementKind.HEADING] == [
        (ElementKind.HEADING, "□ 추진 배경", 1),
        (ElementKind.HEADING, "□ 추진 계획", 1),
    ]
    assert [e.kind for e in elements] == [ElementKind.PARAGRAPH, ElementKind.PARAGRAPH, ElementKind.TABLE] + [
        ElementKind.PARAGRAPH
    ] * 2


def test_paragraph_of_numbered_lines_is_content_not_a_list_item() -> None:
    # d10처럼 1열 표에서 펴진 번호 목록 문단은 첫 번호로 바깥 묶음을 끊지 않고 앞 항목에 딸린 내용이 된다.
    body = "이 문단은 본문이며 묶음 항목에 딸린 내용이 되는 긴 글이다."
    block = "1. 이식 사례의 종류\n2. 기증자 정보\n3. 관계의 성격"
    elements = [
        okf_paragraph("4. 영국"),
        okf_paragraph("가. 법적 기준"),
        okf_paragraph(body),
        okf_paragraph("나. 승인 절차"),
        okf_paragraph(block),
        okf_paragraph("다. 사후 보고"),
        okf_paragraph(body),
        okf_paragraph("5. 독일"),
        okf_paragraph(body),
    ]

    raised = raise_list_headings(elements, is_note_line)

    assert [(e.text, e.level) for e in raised if e.kind == ElementKind.HEADING] == [
        ("4. 영국", 1),
        ("가. 법적 기준", 2),
        ("나. 승인 절차", 2),
        ("다. 사후 보고", 2),
        ("5. 독일", 1),
    ]


def test_paragraph_of_numbered_lines_that_continues_the_group_stays_an_item() -> None:
    # 시험지 답지처럼 「③ …\n④ …」가 앞 항목에 이어지는 형제면 항목으로 남아, 답지 줄 묶음이 딸린 내용 과반을 얻지 않는다.
    elements = [
        okf_paragraph("문28）함수의 값은?"),
        okf_paragraph("① $1$"),
        OkfElement(ElementKind.IMAGE, 0),
        okf_paragraph("② $2$"),
        okf_paragraph("③ $3$\n④ $4$"),
        okf_paragraph("⑤ $5$"),
    ]

    raised = raise_list_headings(elements, is_note_line)

    assert [e.text for e in raised if e.kind == ElementKind.HEADING] == []


def test_raised_list_heading_leaves_its_note_line_as_the_next_paragraph() -> None:
    body = "이 문단은 본문이며 묶음 항목에 딸린 내용이 되는 긴 글이다."
    elements = [
        okf_paragraph("1. 추진 배경1)\n(주: 1) 보건복지부 자료 제공)", "0:5", 2),
        okf_paragraph(body),
        okf_paragraph("2. 추진 계획"),
        okf_paragraph(body),
    ]

    raised = raise_list_headings(elements, is_note_line)

    assert [(e.kind, e.text, e.source_paragraph, e.page) for e in raised[:2]] == [
        (ElementKind.HEADING, "1. 추진 배경1)", "0:5", 2),
        (ElementKind.PARAGRAPH, "(주: 1) 보건복지부 자료 제공)", "0:5", 2),
    ]


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(paragraph("p0", "1. " + "가" * 78, bold=True), id="over-80-characters"),
        pytest.param(paragraph("p0", "1. 신청 기간 안에 서류를 내야 합니다.", bold=True), id="sentence-end"),
        pytest.param(paragraph("p0", "① ② ③", bold=True), id="answer-choices-without-letters"),
        pytest.param(
            paragraph("p0", "16. 여자가 하는 말의 주제로 가장 적절한 것은? [3점]", bold=True), id="exam-question"
        ),
        pytest.param(paragraph("p0", "가. 사업 기간: 계약일로부터 6개월", bold=True), id="label-value"),
        pytest.param(paragraph("p0", "□ 선정자는 사업계획을 성실히 이행하여야 함", 16.0), id="spaced-sentence-end"),
        pytest.param(paragraph("p0", "□ 질의 응답 중 경과조치를 살펴보면,", 16.0), id="comma-end"),
        pytest.param(paragraph("p0", "- 세부 항목", 16.0), id="dash-bullet"),
    ],
)
def test_marked_line_that_is_body_text_stays_a_paragraph(line: Element) -> None:
    assert headings_of(hwp(line, body_text("p1"))) == []


def test_numbered_line_in_body_look_stays_a_paragraph_when_the_document_has_a_style_heading() -> None:
    canonical = hwp(paragraph("h0", "사업 개요", BODY), paragraph("p0", "1. 수출 실적"), body_text("p1"))

    assert headings_of(canonical, {"h0": "개요 1"}) == [("사업 개요", 1)]


def footnote(element_id: str, text: str) -> Element:
    return Element(
        element_id,
        Kind.FOOTNOTE,
        element_id,
        Method.SOURCE_STRUCTURE,
        (),
        children=(paragraph(f"{element_id}/p0", text),),
    )


def engine_heading_items(source: HeadingSource) -> list[tuple[ElementKind, str | None]]:
    """목록 표지 「□」를 단 엔진 제목 문단(출처 source)을 호환 계층이 문단으로 낼 때의 (종류, 표지)."""
    item = ListItemInfo("□", 0, MarkerType.BULLET)
    heading = HeadingInfo(1, source)
    # 앞의 스타일 제목은 문서에 제목을 두어, 제목 없는 문서의 단독 「□」 줄 승격이 검사 대상 문단을 제목으로 바꾸지 않게 한다.
    canonical = hwp(
        paragraph("h0", "사업 개요", BODY),
        body_text("p0"),
        paragraph("p1", "□ 추진 배경", 14.0, True, kind=Kind.HEADING, heading=heading, list_item=item),
        body_text("p2"),
    )
    elements = okf_elements(canonical, HwpSource(styles={"h0": "개요 1"}))
    return [(e.kind, e.list_marker) for e in elements if e.text.endswith("추진 배경")]


@pytest.mark.parametrize("source", [HeadingSource.FONT_EMPHASIS, HeadingSource.NUMBER_MARKER])
def test_compat_paragraph_keeps_list_marker_of_engine_heading_chosen_by_look(source: HeadingSource) -> None:
    assert engine_heading_items(source) == [(ElementKind.PARAGRAPH, "□")]


@pytest.mark.parametrize("source", [HeadingSource.OUTLINE_LEVEL, HeadingSource.PARAGRAPH_STYLE])
def test_compat_paragraph_drops_list_marker_of_outline_or_style_engine_heading(source: HeadingSource) -> None:
    assert engine_heading_items(source) == [(ElementKind.PARAGRAPH, None)]


def test_footnote_of_a_document_title_line_that_becomes_a_paragraph_rides_in_its_text() -> None:
    text = "국민연금법 당정 합의안 시행되면"
    title = engine_heading("tb/p0", text, 1, 20.0)
    noted_title = replace(title, note_refs=(NoteRef(len(text), "n1"),))
    canonical = hwp(
        text_box("tb", noted_title),
        body_text("p0"),
        engine_heading("p1", "중산층 이상 연금 줄어", 2, 17.0),
        body_text("p2"),
        notes=(footnote("n1", "보건복지부 자료 제공"),),
    )
    elements = okf_elements(canonical, HwpSource())

    assert (elements[0].kind, elements[0].text) == (ElementKind.PARAGRAPH, f"{text}1)\n(주: 1) 보건복지부 자료 제공)")
    assert [e.text for e in elements if e.text.startswith("(주:")] == []


def test_footnote_of_a_note_line_raised_to_a_heading_follows_the_heading() -> None:
    text = "※ 연금 재정 전망"
    canonical = hwp(
        body_text("p0"),
        paragraph("p1", text, 16.0, note_refs=(NoteRef(len(text), "n1"),)),
        table("t0"),
        body_text("p2"),
        notes=(footnote("n1", "보건복지부 자료 제공"),),
    )
    elements = okf_elements(canonical, HwpSource(styles={"p1": "표제목"}))
    at = [e.text for e in elements].index(f"{text}1)")

    assert elements[at].kind == ElementKind.HEADING
    assert (elements[at + 1].kind, elements[at + 1].text) == (ElementKind.PARAGRAPH, "(주: 1) 보건복지부 자료 제공)")


def test_footnote_of_a_list_line_raised_to_a_heading_follows_the_heading() -> None:
    text = "1. 추진 배경"
    canonical = hwp(
        paragraph("p0", text, note_refs=(NoteRef(len(text), "n1"),)),
        body_text("p1"),
        paragraph("p2", "2. 추진 계획"),
        body_text("p3"),
        notes=(footnote("n1", "보건복지부 자료 제공"),),
    )
    elements = okf_elements(canonical, HwpSource())

    assert (elements[0].kind, elements[0].text, elements[0].section_path) == (ElementKind.HEADING, f"{text}1)", ())
    assert (elements[1].kind, elements[1].text, elements[1].section_path) == (
        ElementKind.PARAGRAPH,
        "(주: 1) 보건복지부 자료 제공)",
        (f"{text}1)",),
    )


@pytest.mark.parametrize(
    ("line", "following"),
    [
        pytest.param("※ 연금 재정 전망", body_text("p1"), id="body-text-follows"),
        pytest.param("※ 관련 교육규칙에 명시", table("t0"), id="addendum-end"),
        pytest.param("※ 상세내용은 사업 안내 참조", table("t0"), id="reference-end"),
        pytest.param("※ 2천만원 이상인 경우 작성", table("t0"), id="instruction-end"),
        pytest.param("※ 관련 법령 개정에 따라", table("t0"), id="particle-end"),
        pytest.param("※ (응시코드 A) 세부평가 병행", table("t0"), id="condition-start"),
        pytest.param("※ 기관별 사업 추진 일정과 세부 내용 및 역할 분담 현황", table("t0"), id="over-25-characters"),
    ],
)
def test_note_line_that_adds_to_the_item_before_stays_a_paragraph(line: str, following: Element) -> None:
    canonical = hwp(paragraph("p0", line, 16.0, True), following, body_text("p2"))

    assert headings_of(canonical) == []


def test_documents_other_than_hwp_keep_their_headings() -> None:
    heading = paragraph("p0", "개요", 12.0, kind=Kind.HEADING, heading=HeadingInfo(2, HeadingSource.PARAGRAPH_STYLE))
    canonical = hwp(heading, paragraph("p1", "□ 추진 배경", 16.0), body_text("p2"), fmt=FormatCode.DOCX)

    assert headings_of(canonical) == [("개요", 2)]


@pytest.fixture(scope="module")
def d01() -> OkfDocument:
    return docparse.build_document(D01)


@pytest.mark.corpus
def test_d01_body_subheadings_and_note_line_are_level_one_and_title_line_is_paragraph(d01: OkfDocument) -> None:
    headings = [(e.text, e.level) for e in d01.elements if e.kind == ElementKind.HEADING]
    title = next(e for e in d01.elements if e.text == "국민연금법 당정 합의안 시행되면")

    assert [level for _, level in headings] == [1, 1, 1]
    assert headings[0][0] == "중산층 이상 연금 줄어"
    assert headings[1][0].startswith("※ 연금 재정 전망")
    assert headings[2][0] == "재정 고갈(Running Low) 해결 안 돼"
    assert title.kind == ElementKind.PARAGRAPH


@pytest.mark.corpus
def test_symbol_headed_press_release_gets_headings_and_section_paths() -> None:
    canonical = api.parse(SYMBOL_HEADED.read_bytes(), SYMBOL_HEADED.name)
    document = docparse.build_document(SYMBOL_HEADED)
    first = "■ 기능성 및 안전성 담보를 통한 식품산업 활성화"
    first_at = [e.text for e in document.elements].index(first)
    after_first = document.elements[first_at + 1 :]

    assert [(e.text, e.heading.level) for e in iter_headings(canonical, tables=False)] == [
        (first, 1),
        ("■ 소비자 선택권 보장 및 피해예방", 1),
        ("■ 기능성 표시식품 관리 강화", 1),
    ]
    assert [(e.text, e.level) for e in document.elements if e.kind == ElementKind.HEADING] == [
        (first, 1),
        ("■ 소비자 선택권 보장 및 피해예방", 1),
        ("■ 기능성 표시식품 관리 강화", 1),
    ]
    body_after_first = [e for e in after_first if e.kind != ElementKind.HEADING]

    assert document.elements[first_at].section_path == ()
    assert body_after_first
    assert all(e.section_path[0].startswith("■ ") for e in body_after_first)
    assert [e.section_path for e in after_first if e.kind == ElementKind.HEADING] == [(), ()]
    assert next(e for e in after_first if e.text.lstrip().startswith("○ 먼저")).section_path == (first,)


#: 사회복지관 방역 현장점검 보도자료. 엔진은 「□ 점검 개요」「□ 세부 일정」을 겉모양(기호 줄)으로 제목으로 고르고, 호환 계층은 문단으로 낸다.
SYMBOL_ITEMS = CORPUS / "public/kr_156489599_196605864.hwp"


@pytest.mark.corpus
def test_press_release_symbol_items_chosen_by_engine_keep_list_markers_in_compat_output() -> None:
    canonical = api.parse(SYMBOL_ITEMS.read_bytes(), SYMBOL_ITEMS.name)
    document = docparse.build_document(SYMBOL_ITEMS)

    engine = {e.text.strip() for e in iter_headings(canonical, tables=False) if (e.text or "").startswith("□")}
    items = [(e.kind, e.list_marker, e.list_level) for e in document.elements if e.text.strip() in engine]

    assert engine == {"□ 점검 개요", "□ 세부 일정"}
    assert items == [(ElementKind.PARAGRAPH, "□", 1), (ElementKind.PARAGRAPH, "□", 1)]


@pytest.mark.corpus
def test_recompute_section_paths_keeps_the_paths_build_document_gave() -> None:
    elements = list(docparse.build_document(D12).elements)
    nested_headings = [e for e in elements if e.kind == ElementKind.HEADING and e.section_path]

    assert nested_headings
    assert [e.section_path for e in recompute_section_paths(elements)] == [e.section_path for e in elements]


@pytest.mark.corpus
def test_compat_headings_leave_docengine_markdown_and_chunks_unchanged() -> None:
    canonical = api.parse(D01.read_bytes(), D01.name)
    markdown, chunks = api.to_markdown(canonical), api.chunk(canonical)
    docparse.build_document(D01)

    assert [e.heading for e in iter_headings(canonical)] == [
        HeadingInfo(1, HeadingSource.FONT_EMPHASIS),
        HeadingInfo(2, HeadingSource.PARAGRAPH_STYLE),
        HeadingInfo(2, HeadingSource.PARAGRAPH_STYLE),
    ]
    assert (api.to_markdown(canonical), api.chunk(canonical)) == (markdown, chunks)


@pytest.mark.corpus
def test_outline_document_d12_keeps_docengine_heading_levels() -> None:
    canonical = api.parse(D12.read_bytes(), D12.name)
    document = docparse.build_document(D12)
    outside_tables = [(e.text, e.heading.level) for e in iter_headings(canonical, tables=False) if e.heading]

    assert [(e.text, e.level) for e in document.elements if e.kind == ElementKind.HEADING] == outside_tables
    assert len(outside_tables) == 235


@pytest.mark.corpus
@pytest.mark.parametrize("path", list(NOTE_ADDENDA), ids=lambda path: path.stem[:12])
def test_note_addendum_lines_are_paragraphs_unless_their_style_is_a_heading(path: Path) -> None:
    expected = NOTE_ADDENDA[path]
    found = [(e.text.strip(), e.kind) for e in okf_document(path).elements if e.text.strip() in expected]

    assert sorted(text for text, _ in found) == sorted(expected)
    assert {text: kind for text, kind in found if kind == ElementKind.HEADING} == dict.fromkeys(
        sorted(STYLED_NOTE_LINES & set(expected)), ElementKind.HEADING
    )


@pytest.mark.corpus
@pytest.mark.parametrize("path", list(BOXED_SECTION_TITLES), ids=lambda path: path.stem[:12])
def test_title_styled_lines_in_text_boxes_are_headings(path: Path) -> None:
    headings = [e.text.strip() for e in okf_document(path).elements if e.kind == ElementKind.HEADING]

    assert [title for title in BOXED_SECTION_TITLES[path] if title not in headings] == []


@pytest.mark.corpus
def test_d11_section_title_line_of_the_report_example_is_a_paragraph() -> None:
    position, text = D11_SECTION_TITLE_LINE
    found = [(e.source_paragraph, e.kind) for e in okf_document(D11).elements if e.text.strip() == text]

    assert found == [(position, ElementKind.PARAGRAPH)]


@pytest.mark.corpus
def test_math_exam_subject_and_condition_boxes_stay_paragraphs() -> None:
    elements = okf_document(MATH_EXAM).elements
    boxed = [e for e in elements if e.text.strip() in {"확률과 통계", "미적분", "기하"} or e.text.startswith("㈎")]

    assert [e.text for e in boxed if e.kind != ElementKind.PARAGRAPH] == []
    assert len(boxed) >= 4


def company_sample(name: str) -> Path:
    path = SAMPLES / COMPANY_SAMPLES[name]
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path


@pytest.mark.corpus
def test_d03_document_title_line_with_table_title_style_is_a_level_one_heading() -> None:
    headings = [
        (e.text, e.level) for e in okf_document(company_sample("d03")).elements if e.kind == ElementKind.HEADING
    ]

    assert headings == [("보건소의 부서별 분장사무(제13조 관련)", 1)]


@pytest.mark.corpus
def test_d04_document_title_line_is_a_paragraph() -> None:
    title = next(
        e for e in okf_document(company_sample("d04")).elements if e.text.strip().startswith("’24. 5월 수출입")
    )

    assert title.kind == ElementKind.PARAGRAPH


@pytest.mark.corpus
@pytest.mark.parametrize("path", [SAMPLES / COMPANY_SAMPLES["d09"], LAW], ids=["d09", "d27"])
def test_exam_and_law_form_samples_have_no_headings(path: Path) -> None:
    assert [e.text for e in okf_document(path).elements if e.kind == ElementKind.HEADING] == []


@pytest.mark.corpus
def test_d10_note_lines_are_headings_only_for_short_outline_style_lines() -> None:
    notes = [(e.text, e.level) for e in okf_document(company_sample("d10")).elements if e.kind == ElementKind.HEADING]

    assert [(text.strip(), level) for text, level in notes if text.strip().startswith("※")] == [
        ("※ 혈액투석 여부에서 “예” 는 크레아티닌 4.0으로 자동 대치", 4),
        ("※ MELD 점수 21점 이상은 추가점수 없음.", 4),
        ("※ MELD(i)가 11점보다 클 경우 아래 공식에 따라 재보정함.", 4),
    ]


@functools.cache
def okf_document(path: Path) -> OkfDocument:
    return docparse.build_document(path)


def iter_headings(canonical: Canonical, tables: bool = True) -> list[Element]:
    found: list[Element] = []

    def walk(elements: tuple[Element, ...]) -> None:
        for element in elements:
            if element.kind is Kind.HEADING:
                found.append(element)
            if tables or element.kind is not Kind.TABLE:
                walk(element.children)

    walk(canonical.document.body)
    return found


@pytest.mark.corpus
def test_d07_body_groups_after_the_unfolded_table_of_contents_are_headings() -> None:
    elements = okf_document(company_sample("d07")).elements
    chapter_lines = [e for e in elements if e.text in {"Ⅰ. 사업개요", "Ⅴ. 사업자 선정 방안"}]
    body = [(e.kind, e.level) for e in elements if e.source_paragraph in {"0:415", "0:441", "0:476", "0:533"}]

    assert [(e.kind, e.source_paragraph) for e in chapter_lines] == [(ElementKind.PARAGRAPH, None)] * 2
    assert body == [(ElementKind.HEADING, 1)] * 4


@pytest.mark.corpus
def test_d10_flattened_numbered_list_box_lines_are_paragraphs_and_their_group_rises() -> None:
    # 1×1 상자의 「1.」~「8.」 줄은 묶음 승격에서 한 문단(내용)으로 판정한 뒤 표지 줄마다 문단으로 나뉜다(bid13).
    elements = okf_document(company_sample("d10")).elements
    first = next(e for e in elements if e.text == "1. 이식 사례의 종류")
    box = [e for e in elements if e.source_paragraph == first.source_paragraph]
    after = elements[elements.index(box[-1]) + 1 :]
    report = next(e for e in after if e.text.strip() == "다. 사후 보고")

    assert [(e.kind, e.list_marker) for e in box] == [(ElementKind.PARAGRAPH, f"{n}.") for n in range(1, 9)]
    assert (report.kind, report.level) == (ElementKind.HEADING, 2)


def bullet(element_id: str, text: str) -> Element:
    """엔진이 글 앞머리 「-」를 글머리표로 읽은 문단(typed_list_marker와 같은 값)."""
    return paragraph(element_id, text, list_item=ListItemInfo("-", 0, MarkerType.BULLET))


def report_form(fmt: FormatCode = FormatCode.HWP5) -> Canonical:
    """번호 절 아래 「o」 묶음과 그 아래 「-」 줄, 마지막 절의 「o」 줄 하나가 있는 보고서 꼴(지은 글)."""
    return hwp(
        paragraph("p0", "1. 사업 개요"),
        paragraph("p1", "※ 배경 설명"),
        paragraph("p2", "2. 추진 내용"),
        paragraph("p3", "  o 첫째 과제"),
        bullet("p4", "    - 세부 일정"),
        paragraph("p5", "  o 둘째 과제"),
        bullet("p6", "    - 세부 예산"),
        paragraph("p7", "3. 맺음말"),
        paragraph("p8", "  o 마지막 항목"),
        fmt=fmt,
    )


def test_raised_list_headings_keep_their_marker_text() -> None:
    elements = okf_elements(report_form(), HwpSource())

    assert [(e.text, e.level, e.list_marker, e.list_level) for e in elements if e.kind == ElementKind.HEADING] == [
        ("1. 사업 개요", 1, "1.", None),
        ("2. 추진 내용", 1, "2.", None),
        ("o 첫째 과제", 2, "o", None),
        ("o 둘째 과제", 2, "o", None),
        ("3. 맺음말", 1, "3.", None),
    ]


def test_hwp5_paragraph_led_by_latin_o_carries_marker_o_at_level_one() -> None:
    last = okf_elements(report_form(), HwpSource())[-1]

    assert (last.kind, last.text, last.list_marker, last.list_level) == (
        ElementKind.PARAGRAPH,
        "o 마지막 항목",
        "o",
        1,
    )


def test_paragraph_led_by_latin_o_outside_hwp5_has_no_marker() -> None:
    # hwp5 밖 형식은 글을 다듬지 않으므로 줄 앞 빈칸 없이 「o」로 시작하는 줄을 넣는다.
    elements = okf_elements(hwp(paragraph("p0", "o 마지막 항목"), fmt=FormatCode.HWPX), HwpSource())

    assert [(e.text, e.list_marker, e.list_level) for e in elements] == [("o 마지막 항목", None, None)]


@pytest.mark.parametrize("source", [HeadingSource.OUTLINE_LEVEL, HeadingSource.PARAGRAPH_STYLE])
def test_outline_or_style_engine_heading_led_by_latin_o_gets_no_marker_as_a_paragraph(source: HeadingSource) -> None:
    canonical = hwp(
        paragraph("h0", "사업 개요", BODY),
        body_text("p0"),
        paragraph("p1", "o 추진 배경", 14.0, True, kind=Kind.HEADING, heading=HeadingInfo(1, source)),
        body_text("p2"),
    )
    elements = okf_elements(canonical, HwpSource(styles={"h0": "개요 1"}))

    assert [(e.kind, e.list_marker) for e in elements if e.text.endswith("추진 배경")] == [
        (ElementKind.PARAGRAPH, None)
    ]


#: 번호·원 번호·「o」·「-」 개조식 묶음이 제목으로 올라가고, 묶이지 않은 「o」 줄도 있는 공개 규제영향분석서.
REGULATORY_ANALYSIS = CORPUS / "oss/rhwp/issue6111__56345_regulatory_impact_analysis.hwp"


@pytest.mark.corpus
def test_real_report_keeps_marker_text_on_raised_headings_and_latin_o_paragraphs() -> None:
    elements = docparse.build_document(REGULATORY_ANALYSIS).elements
    headings = [(e.text, e.list_marker) for e in elements if e.kind == ElementKind.HEADING]
    o_lines = [(e.text, e.list_marker, e.list_level) for e in elements if e.text in {"o 해외사례", "o 타법사례"}]

    assert headings[:6] == [
        ("1. 추진배경 및 정부개입 필요성", "1."),
        ("2. 규제 대안 검토 및 선택", "2."),
        ("① 대안의 비교", "①"),
        ("o 규제대안의 내용", "o"),
        ("o 규제대안의 비교", "o"),
        ("② 이해관계자 의견수렴", "②"),
    ]
    assert o_lines == [("o 해외사례", "o", 1), ("o 타법사례", "o", 1)] * 2
