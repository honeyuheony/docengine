"""REQ-CMP-004: docparse 호환 계층의 hwp 제목 판정. 약한 제목과 기호·번호 머리 줄을 제목으로 내고 등급을 다시 매긴다.

근거와 측정: docs/mission/compat-headings.md. 작은 정본 시험은 말뭉치 없이 돌고, 공개 말뭉치 시험은 corpus 표시를 단다.
"""

import functools
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root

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
    Metadata,
    Method,
    NoteRef,
    ResultVersion,
    TextRun,
)
from docparse._headings import _renumbered
from docparse._okf import HwpSource, okf_elements
from docparse.document import ElementKind, OkfDocument
from docparse.outline import recompute_section_paths

CORPUS = corpus_root()
D01 = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
#: 식약처 보도자료. docengine 정본에는 표 밖 제목이 없고 「■」 줄 셋이 절 제목이다.
SYMBOL_HEADED = CORPUS / "public/kr_156369125_190692515.hwp"
#: 개요 수준을 쓴 문서(회사 표본 d12). 호환 계층이 제목을 그대로 둔다.
D12 = CORPUS / "oss/rhwp/hwpspec.hwp"
#: 제안요청서(회사 표본 d07). 본문 제목이 엔진 등급 3부터, 가장 얕은 등급은 뒤쪽 붙임 「용역사업 보안특약」에만 있다.
D07 = CORPUS / "oss/rhwp/kps-ai.hwp"
#: 행정업무운영 편람(회사 표본 d11). 장·절 제목이 글상자 안에 있다.
D11 = CORPUS / "oss/rhwp/2025 행정업무운영 편람(최종).hwp"
ISSUE2559 = CORPUS / "oss/rhwp/issue2559__1341000_research_report_footnotes.hwp"
KTX = CORPUS / "oss/rhwp/KTX.hwp"
PR1674 = CORPUS / "oss/rhwp/pr-1674.hwp"
ANNUAL_REPORT = CORPUS / "oss/hwp-rs/crates__hwp__tests__integration__naver_documents__files__annual_report.hwp"
ISSUE7336 = CORPUS / "oss/rhwp/issue7336__nested_table_fragment_cut.hwp"
TRADE_STATISTICS = CORPUS / "public/kr_156369238_189360878.hwp"
#: 수학 모의고사. 과목 상자(「확률과 통계」 등)와 조건 상자(「㈎ …」)가 글상자 안에 있다.
MATH_EXAM = CORPUS / "oss/rhwp/3-10월_교육_통합_2022.hwp"
#: 검토 담당이 새 표본에서 틀린 제목으로 판정한 「※」 덧붙임 줄 15개.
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
#: 엔진이 고른 글상자 안 장·절·붙임 제목. 글상자 안 줄을 모두 빼던 규칙에서는 문단이었다.
BOXED_SECTION_TITLES = {
    D11: [
        "제1장. 행정업무 운영 개요",
        "제2장. 공문서 관리 등 행정업무의 처리",
        "공문서의 작성 및 처리",
        "업무관리시스템의 구축·운영",
        "서식의 제정 및 활용",
        "관인의 관리",
        "제3장. 행정업무의 효율적 수행",
        "행정업무 혁신",
        "정책연구의 관리",
        "영상회의의 운영",
        "제4장. 행정업무의 관리",
        "제5장. 질의 및 답변",
        "행정업무의 운영 및 혁신에 관한 규정·시행규칙",
    ],
    ISSUE7336: [
        "모집개요",
        "모집분야 및 신청자격",
        "신청 제외대상",
        "지원내용",
        "지원방법",
        "추진일정",
        "선정자의 의무",
    ],
    PR1674: [
        "응시 결격사유 및 자격정지 등 관련 법령",
        "임용예정직위 직무기술서(응시코드 A)",
        "임용예정직위 직무기술서(응시코드 B)",
        "제출서류 안내",
    ],
    TRADE_STATISTICS: ["2018년 기업특성별 무역통계(요약)", "2018년 기업특성별 무역통계 결과"],
}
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


def headings_of(canonical: Canonical) -> list[tuple[str, int | None]]:
    return [(e.text, e.level) for e in okf_elements(canonical, HwpSource()) if e.kind == ElementKind.HEADING]


def paths_after_headings(canonical: Canonical) -> list[tuple[str, ...]]:
    """제목 바로 뒤의 제목 아닌 요소마다의 section_path. 제목 요소 자신의 경로에는 자신이 없으므로 절을 여는지는 이 값으로 본다."""
    elements = okf_elements(canonical, HwpSource())
    return [
        follower.section_path
        for heading, follower in pairwise(elements)
        if heading.kind == ElementKind.HEADING and follower.kind != ElementKind.HEADING
    ]


def test_symbol_line_once_becomes_a_heading_with_section_path() -> None:
    canonical = hwp(paragraph("p0", "□ 추진 배경", 16.0), body_text("p1"))

    assert headings_of(canonical) == [("□ 추진 배경", 1)]
    assert [e.section_path for e in okf_elements(canonical, HwpSource())] == [(), ("□ 추진 배경",)]
    assert paths_after_headings(canonical) == [("□ 추진 배경",)]


def test_child_heading_path_holds_its_parent_heading_but_not_itself() -> None:
    canonical = hwp(
        paragraph("p0", "□ 추진 배경", 16.0),
        body_text("p1"),
        paragraph("p2", "가. 세부 내용", 15.0, True),
        body_text("p3"),
    )

    assert headings_of(canonical) == [("□ 추진 배경", 1), ("가. 세부 내용", 2)]
    assert [e.section_path for e in okf_elements(canonical, HwpSource())] == [
        (),
        ("□ 추진 배경",),
        ("□ 추진 배경",),
        ("□ 추진 배경", "가. 세부 내용"),
    ]


def test_note_line_in_a_symbol_section_is_its_child_and_parent_of_no_later_heading() -> None:
    canonical = hwp(
        paragraph("p0", "□ 추진 배경", 16.0),
        body_text("p1"),
        paragraph("p2", "※ 참고 사항", 16.0),
        table("t0"),
        body_text("p3"),
        paragraph("p4", "가. 세부 내용", 15.0, True),
        body_text("p5"),
    )

    assert headings_of(canonical) == [("□ 추진 배경", 1), ("※ 참고 사항", 2), ("가. 세부 내용", 2)]


def test_repeated_unnumbered_larger_lines_become_headings_although_docengine_keeps_them_paragraphs() -> None:
    canonical = hwp(
        body_text("p0"),
        paragraph("p1", "추진 배경", 17.0),
        body_text("p2"),
        paragraph("p3", "추진 계획", 17.0),
        body_text("p4"),
    )

    assert headings_of(canonical) == [("추진 배경", 1), ("추진 계획", 1)]


def test_marked_line_before_any_heading_is_not_parent_of_body_sections_under_a_boxed_title() -> None:
    # kr_156489726: 문서 제목이 표 상자 안에 있어 엔진은 본문 번호 절을 2단계로 둔다. 머리의 「※」 줄이 그 절들의 부모가 되면 안 된다.
    title = paragraph("t/c0/p0", "감염병 보도 준칙", 22.0, True)
    cell = Element("t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(title,))
    box = Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,))
    canonical = hwp(
        box,
        paragraph("p0", "※ 12.31.(금) 0시 기준 병상 현황", 16.0, True),
        table("t0"),
        body_text("p1"),
        paragraph("p2", "1. 감염병 보도의 기본 내용", 17.0, True),
        body_text("p3"),
        paragraph("p4", "2. 신종 감염병의 보도", 17.0, True),
        body_text("p5"),
    )

    assert [e.section_path for e in okf_elements(canonical, HwpSource()) if e.kind == ElementKind.HEADING] == [
        (),
        (),
        (),
    ]
    assert paths_after_headings(canonical) == [
        ("※ 12.31.(금) 0시 기준 병상 현황",),
        ("1. 감염병 보도의 기본 내용",),
        ("2. 신종 감염병의 보도",),
    ]


def test_numbered_lines_return_to_their_own_level_even_when_sizes_differ() -> None:
    # 본문 크기의 굵은 번호 줄은 엔진이 고르지 않으므로 호환 계층이 끼워 넣는다(d04 「1. 수출 실적」 15pt, 「2. 수입 실적」 14pt).
    canonical = hwp(
        paragraph("p0", "1. 수출 실적", BODY, True),
        body_text("p1"),
        paragraph("p2", "가. 품목별", 14.0, True),
        body_text("p3"),
        paragraph("p4", "2. 수입 실적", 14.5, True),
        body_text("p5"),
    )

    assert headings_of(canonical) == [("1. 수출 실적", 1), ("가. 품목별", 2), ("2. 수입 실적", 1)]


def test_renumbering_starts_the_body_at_level_one_when_the_shallowest_depth_first_appears_later() -> None:
    # d07 kps-ai: 본문 제목은 깊이 3부터 시작하고, 가장 얕은 깊이 2는 뒤쪽 붙임의 「용역사업 보안특약」에서 처음 나온다.
    depths = [("p0", 3), ("p2", 4), ("p4", 3), ("p6", 2), ("p8", 3)]

    assert _renumbered(depths) == {"p0": 1, "p2": 2, "p4": 1, "p6": 1, "p8": 2}


def test_renumbering_keeps_one_order_when_the_first_heading_is_the_shallowest() -> None:
    depths = [("p0", 2), ("p2", 4), ("p4", 3), ("p6", 2)]

    assert _renumbered(depths) == {"p0": 1, "p2": 3, "p4": 2, "p6": 1}


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(paragraph("p0", "1. 수출 실적"), id="numbered-line-in-body-look"),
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


def test_table_of_contents_lines_without_page_numbers_stay_paragraphs() -> None:
    # d08처럼 목차 머리 아래 쪽 번호 없는 번호 줄이 본문에 같은 차례로 다시 나온다. 엔진이 목차로 판정한 줄은 올리지 않는다.
    canonical = hwp(
        paragraph("p0", "목 차", 16.0, True),
        paragraph("p1", "1. 사업 개요", BODY, True),
        paragraph("p2", "2. 추진 계획", BODY, True),
        paragraph("p3", "3. 기대 효과", BODY, True),
        paragraph("p4", "1. 사업 개요", BODY, True),
        body_text("p5"),
        paragraph("p6", "2. 추진 계획", BODY, True),
        body_text("p7"),
        paragraph("p8", "3. 기대 효과", BODY, True),
        body_text("p9"),
    )

    assert [e.section_path for e in okf_elements(canonical, HwpSource()) if e.kind == ElementKind.HEADING] == [
        (),
        (),
        (),
    ]
    assert paths_after_headings(canonical) == [("1. 사업 개요",), ("2. 추진 계획",), ("3. 기대 효과",)]
    assert [e.kind for e in okf_elements(canonical, HwpSource())[:4]] == [ElementKind.PARAGRAPH] * 4


def test_symbol_lines_running_without_anything_between_are_list_items() -> None:
    # issue7336의 신청 제외대상 목록: 「□ …자」 줄이 글·표 없이 이어진다. 표를 사이에 둔 절 제목(issue5699)은 남는다.
    table = Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, ())
    canonical = hwp(
        paragraph("p0", "□ 국세 체납으로 규제 중인 자", 16.0),
        paragraph("p1", "□ 서류를 허위로 기재한 자", 16.0),
        paragraph("p2", "□ 참여 제한으로 제재 중인 기업", 16.0),
        body_text("p3"),
        paragraph("p4", "□ 지원 내용", 16.0),
        table,
        paragraph("p5", "□ 제출 서류", 16.0),
        body_text("p6"),
    )

    assert headings_of(canonical) == [("□ 지원 내용", 1), ("□ 제출 서류", 1)]


def test_numbered_question_lines_of_an_exam_paper_stay_paragraphs() -> None:
    # 배점 표시가 붙은 문항이 둘 이상이면 시험지다. 배점이 없는 문항 줄(「4. 함수」)과 엔진이 고른 문항 줄도 제목이 아니다.
    canonical = hwp(
        paragraph("p0", "1. 다음 값을 구하시오 [2점]", 16.0, True),
        body_text("p1"),
        paragraph("p2", "2. 다음 식을 계산하시오 [3점]", 16.0, True),
        body_text("p3"),
        paragraph("p4", "3. 함수", BODY, True),
        body_text("p5"),
    )

    assert headings_of(canonical) == []


def test_document_title_line_in_a_text_box_stays_a_paragraph() -> None:
    # d01: 엔진이 글상자 안 문서 제목 줄을 1단계로, 본문 소제목을 2단계로 고른다. docparse는 문서 제목 줄을 문단으로 낸다.
    title = engine_heading("tb/p0", "국민연금법 당정 합의안 시행되면", 1, 20.0)
    canonical = hwp(
        text_box("tb", title),
        body_text("p0"),
        engine_heading("p1", "중산층 이상 연금 줄어", 2, 17.0),
        body_text("p2"),
        engine_heading("p3", "재정 고갈 해결 안 돼", 2, 17.0),
        body_text("p4"),
    )

    assert headings_of(canonical) == [("중산층 이상 연금 줄어", 1), ("재정 고갈 해결 안 돼", 1)]


def footnote(element_id: str, text: str) -> Element:
    return Element(
        element_id,
        Kind.FOOTNOTE,
        element_id,
        Method.SOURCE_STRUCTURE,
        (),
        children=(paragraph(f"{element_id}/p0", text),),
    )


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
    elements = okf_elements(canonical, HwpSource())
    at = [e.text for e in elements].index(f"{text}1)")

    assert elements[at].kind == ElementKind.HEADING
    assert (elements[at + 1].kind, elements[at + 1].text) == (ElementKind.PARAGRAPH, "(주: 1) 보건복지부 자료 제공)")


def test_document_title_line_outside_text_boxes_stays_a_heading() -> None:
    canonical = hwp(
        engine_heading("p0", "국민연금법 당정 합의안 시행되면", 1, 20.0),
        body_text("p1"),
        engine_heading("p2", "중산층 이상 연금 줄어", 2, 17.0),
        body_text("p3"),
        engine_heading("p4", "재정 고갈 해결 안 돼", 2, 17.0),
        body_text("p5"),
    )

    assert headings_of(canonical) == [
        ("국민연금법 당정 합의안 시행되면", 1),
        ("중산층 이상 연금 줄어", 2),
        ("재정 고갈 해결 안 돼", 2),
    ]


def test_chapter_titles_docengine_chose_in_text_boxes_become_headings() -> None:
    # d11 편람: 장 제목이 장마다 글상자 안에 있다. 같은 단계 제목이 여럿이라 문서 제목 줄이 아니다.
    canonical = hwp(
        text_box("tb0", engine_heading("tb0/p0", "제1장. 행정업무 운영 개요", 1, 20.0)),
        body_text("p0"),
        text_box("tb1", engine_heading("tb1/p0", "제2장. 공문서 관리", 1, 20.0)),
        body_text("p1"),
    )

    assert headings_of(canonical) == [("제1장. 행정업무 운영 개요", 1), ("제2장. 공문서 관리", 1)]


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(paragraph("tb/p0", "㈎ 삼각형의 정사영은 정삼각형", 17.0, True), id="circled-letter-condition"),
        pytest.param(paragraph("tb/p0", "2만명 이상", 18.0, True), id="quantity"),
        pytest.param(paragraph("tb/p0", "확률과 통계", 18.0, True), id="exam-subject-box"),
    ],
)
def test_text_box_line_docengine_did_not_choose_stays_a_paragraph(line: Element) -> None:
    canonical = hwp(text_box("tb", line), body_text("p0"), paragraph("p1", "□ 추진 배경", 16.0), body_text("p2"))

    assert headings_of(canonical) == [("□ 추진 배경", 1)]


@pytest.mark.parametrize("following", [table("t0"), picture("g0"), text_box("tb", body_text("tb/p0"))])
def test_short_note_line_right_before_a_table_picture_or_box_becomes_a_heading(following: Element) -> None:
    canonical = hwp(paragraph("p0", "※ 연금 재정 전망", 16.0, True), following, body_text("p1"))

    assert headings_of(canonical) == [("※ 연금 재정 전망", 1)]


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


def test_outline_document_keeps_its_heading_levels() -> None:
    heading = paragraph("p0", "개요", 12.0, kind=Kind.HEADING, heading=HeadingInfo(3, HeadingSource.OUTLINE_LEVEL))
    canonical = hwp(heading, paragraph("p1", "□ 추진 배경", 16.0), body_text("p2"))

    assert headings_of(canonical) == [("개요", 3)]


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
def test_symbol_headed_press_release_without_docengine_headings_gets_headings_and_section_paths() -> None:
    canonical = api.parse(SYMBOL_HEADED.read_bytes(), SYMBOL_HEADED.name)
    document = docparse.build_document(SYMBOL_HEADED)
    first = "■ 기능성 및 안전성 담보를 통한 식품산업 활성화"
    first_at = [e.text for e in document.elements].index(first)
    after_first = document.elements[first_at + 1 :]

    assert iter_headings(canonical, tables=False) == []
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
def test_note_addendum_lines_of_public_documents_are_paragraphs(path: Path) -> None:
    expected = NOTE_ADDENDA[path]
    found = [(e.text.strip(), e.kind) for e in okf_document(path).elements if e.text.strip() in expected]

    assert sorted(text for text, _ in found) == sorted(expected)
    assert {kind for _, kind in found} == {ElementKind.PARAGRAPH}


@pytest.mark.corpus
@pytest.mark.parametrize("path", list(BOXED_SECTION_TITLES), ids=lambda path: path.stem[:12])
def test_section_titles_docengine_chose_in_text_boxes_are_headings(path: Path) -> None:
    headings = [e.text.strip() for e in okf_document(path).elements if e.kind == ElementKind.HEADING]

    assert [title for title in BOXED_SECTION_TITLES[path] if title not in headings] == []


@pytest.mark.corpus
def test_annual_report_box_headings_are_its_sections_without_quantity_lines() -> None:
    headings = [e.text.strip() for e in okf_document(ANNUAL_REPORT).elements if e.kind == ElementKind.HEADING]

    assert headings == ["Vision + Core Value", "CEO인사말", "2012 At a Glance", "2012 Financial Highlights", "Service"]


@pytest.mark.corpus
def test_math_exam_subject_and_condition_boxes_stay_paragraphs() -> None:
    elements = okf_document(MATH_EXAM).elements
    boxed = [e for e in elements if e.text.strip() in {"확률과 통계", "미적분", "기하"} or e.text.startswith("㈎")]

    assert [e.text for e in elements if e.kind == ElementKind.HEADING] == []
    assert len(boxed) >= 4


@pytest.mark.corpus
def test_d07_body_headings_start_at_level_one_before_the_back_attachment() -> None:
    headings = [(e.text.strip(), e.level) for e in okf_document(D07).elements if e.kind == ElementKind.HEADING]
    attachment = [text for text, _ in headings].index("용역사업 보안특약")

    assert headings[0] == ("1. 사업일반", 1)
    assert min(level for _, level in headings[:attachment]) == 1
    assert headings[attachment] == ("용역사업 보안특약", 1)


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
