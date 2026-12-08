"""REQ-CMP-004: 호환 render_text와 plain 청크는 docparse 0.4.0처럼 개조식 항목을 깊이마다 빈칸 둘 들여쓰고,
hwp5 문단의 list_level은 원문 줄 앞 공백으로 중첩한다. 근거와 추론 범위: docs/mission/indent12.md. 시험 글은 지은 글이다."""

from dataclasses import replace

from test_req_cmp_004_okf_headings import hwp, paragraph, report_form

from docengine.model import FormatCode, ListItemInfo, MarkerType
from docparse._okf import HwpSource, okf_elements
from docparse.chunk.merge import chunk_document
from docparse.document import Element, ElementKind, OkfDocument
from docparse.render import render_text


def note(element_id: str, text: str) -> object:
    return paragraph(element_id, text, list_item=ListItemInfo(text.strip()[0], 0, MarkerType.ANNOTATION))


def item(element_id: str, text: str) -> object:
    return paragraph(element_id, text, list_item=ListItemInfo(text.strip()[0], 0, MarkerType.BULLET))


def notice(fmt: FormatCode = FormatCode.HWP5):  # type: ignore[no-untyped-def]
    """번호 항목 아래 참고 줄과 그 아래 하위 줄이 원문 줄 앞 공백으로만 깊어지는 안내문 꼴."""
    return hwp(
        paragraph("p0", "  가. 신청인은 서류를 모두 갖추어 기한 안에 내야 한다."),
        note("p1", "    ※ 서류가 빠지면 접수하지 않는다."),
        item("p2", "      - 다만 미리 알린 경우는 받는다."),
        note("p3", "    ※ 사본은 원본으로 보지 않는다."),
        paragraph("p4", "  나. 신청 기간은 공고일부터 열흘이다."),
        item("p5", "   ㅇ 기간 안에 낸 서류만 본다."),
        fmt=fmt,
    )


def levels(elements: list[Element]) -> list[tuple[str, int | None]]:
    return [(e.text, e.list_level) for e in elements if e.list_marker is not None]


def test_hwp5_list_lines_nest_by_their_leading_spaces_under_numbered_lines() -> None:
    assert levels(okf_elements(notice(), HwpSource())) == [
        ("※ 서류가 빠지면 접수하지 않는다.", 2),
        ("- 다만 미리 알린 경우는 받는다.", 3),
        ("※ 사본은 원본으로 보지 않는다.", 2),
        ("ㅇ 기간 안에 낸 서류만 본다.", 2),
    ]


def test_list_lines_outside_hwp5_keep_the_engine_level() -> None:
    assert [level for _, level in levels(okf_elements(notice(FormatCode.HWPX), HwpSource()))] == [1, 1, 1, 1]


def test_a_heading_closes_the_open_list_lines() -> None:
    canonical = hwp(
        item("p0", "  ㅇ 일정은 따로 알린다."),
        paragraph("h0", "추진 방법"),
        item("p1", "    - 예산은 나누어 쓴다."),
    )
    elements = okf_elements(canonical, HwpSource(styles={"h0": "개요 1"}))

    assert [level for _, level in levels(elements)] == [1, 1]


def test_a_line_indented_no_deeper_than_the_open_line_is_not_its_child() -> None:
    canonical = hwp(note("p0", "     * 담당 부서를 적는다."), item("p1", "    - 일정은 따로 알린다."))

    assert [level for _, level in levels(okf_elements(canonical, HwpSource()))] == [1, 1]


def test_a_list_line_of_an_open_marker_kind_is_its_sibling_even_when_indented_deeper() -> None:
    canonical = hwp(
        item("p0", "  ㅇ 첫째 항목은 서류를 받는 일이다."),
        item("p1", "    - 서류는 한 부만 받는다."),
        item("p2", "      ㅇ 둘째 항목은 서류를 돌려주는 일이다."),
    )

    assert [level for _, level in levels(okf_elements(canonical, HwpSource()))] == [1, 2, 1]


def test_render_text_indents_list_lines_below_raised_list_headings_but_not_reference_lines() -> None:
    elements = okf_elements(report_form(), HwpSource())
    elements.insert(4, Element(ElementKind.PARAGRAPH, 0, text="* 담당 부서", list_marker="*", list_level=1))

    assert render_text(elements).split("\n") == [
        "1. 사업 개요",
        "※ 배경 설명",
        "2. 추진 내용",
        "o 첫째 과제",
        "* 담당 부서",
        "  - 세부 일정",
        "o 둘째 과제",
        "  - 세부 예산",
        "3. 맺음말",
        "o 마지막 항목",
    ]


def test_render_text_indents_by_list_level_and_continuation_lines_one_step_more() -> None:
    elements = okf_elements(notice(), HwpSource())
    elements[2].text += "\n기한은 사흘이다."

    assert render_text(elements).split("\n") == [
        "가. 신청인은 서류를 모두 갖추어 기한 안에 내야 한다.",
        "  ※ 서류가 빠지면 접수하지 않는다.",
        "    - 다만 미리 알린 경우는 받는다.",
        "      기한은 사흘이다.",
        "  ※ 사본은 원본으로 보지 않는다.",
        "나. 신청 기간은 공고일부터 열흘이다.",
        "  ㅇ 기간 안에 낸 서류만 본다.",
    ]


def test_list_lines_under_a_style_heading_get_no_heading_depth() -> None:
    elements = [
        Element(ElementKind.HEADING, 1, text="사업 계획", level=1),
        Element(ElementKind.HEADING, 2, text="세부 계획", level=2),
        Element(ElementKind.PARAGRAPH, 3, text="- 첫 단계", list_marker="-", list_level=1),
    ]

    assert render_text(elements).split("\n") == ["사업 계획", "세부 계획", "- 첫 단계"]


def test_plain_chunks_indent_list_lines_like_render_text() -> None:
    document = OkfDocument("notice.hwp", "hwp", elements=okf_elements(notice(), HwpSource()))
    plain = "\n".join(chunk.text for chunk in chunk_document(document, text_style="plain"))

    assert plain.split("\n") == render_text(document.elements).split("\n")


def test_markdown_chunks_do_not_depend_on_list_fields() -> None:
    elements = okf_elements(notice(), HwpSource())
    unlisted = [replace(element, list_marker=None, list_level=None) for element in elements]

    def markdown(of: list[Element]) -> list[str]:
        return [chunk.text for chunk in chunk_document(OkfDocument("notice.hwp", "hwp", elements=of))]

    assert markdown(elements) == markdown(unlisted)


def test_plain_chunks_of_a_report_do_not_add_the_raised_heading_depth_that_render_text_adds() -> None:
    document = OkfDocument("report.hwp", "hwp", elements=okf_elements(report_form(), HwpSource()))
    plain = "\n".join(chunk.text for chunk in chunk_document(document, ceiling=1177, text_style="plain"))

    assert "o 첫째 과제\n- 세부 일정" in plain
    assert "o 첫째 과제\n  - 세부 일정" in render_text(document.elements)
