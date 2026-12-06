"""REQ-CMP-004: chunk_document는 docparse 0.4.0처럼 절(제목)마다 청크를 끊고, 80자 미만 절만 이웃 절에 붙이며,
양식 머리말로 표시한 요소(in_metadata)를 청크에 넣지 않는다. 근거와 추론 구분은 docs/compat/mapping.md 「청크」 절이다.
"""

import dataclasses
from itertools import pairwise

import pytest
from external_inputs import corpus_root

import docparse
from docparse.document import Element, ElementKind, OkfDocument

#: agent-w가 기본 설정으로 쓰는 청크 상한(3차 대조에서 받은 값).
CEILING = 1177
BIZ_PLAN = corpus_root() / "oss" / "rhwp" / "biz_plan.hwp"


def heading(order: int, text: str, page: int | None = 1) -> Element:
    return Element(ElementKind.HEADING, order, (), text, level=1, page=page)


def paragraph(order: int, path: tuple[str, ...], text: str, page: int | None = 1) -> Element:
    return Element(ElementKind.PARAGRAPH, order, path, text, page=page)


def document(*elements: Element) -> OkfDocument:
    return OkfDocument("문서.hwp", "hwp", elements=list(elements))


def body(letter: str, length: int) -> str:
    return letter * length


def test_each_section_of_a_notice_that_fits_the_ceiling_gets_its_own_chunk() -> None:
    first, second = "1. 사업 개요", "2. 참가 조건"
    notice = document(
        paragraph(0, (), body("가", 120)),
        heading(1, first),
        paragraph(2, (first,), body("나", 200)),
        heading(3, second),
        paragraph(4, (second,), body("다", 200)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [chunk.section_path for chunk in chunks] == [(), (first,), (second,)]
    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 0), (1, 2), (3, 4)]


def test_a_heading_without_body_joins_the_next_section_and_takes_its_path() -> None:
    lone, next_heading = "3. 하도급 : 없음", "4. 서류 제출"
    notice = document(
        paragraph(0, (), body("가", 120)),
        heading(1, lone),
        heading(2, next_heading),
        paragraph(3, (next_heading,), body("나", 200)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [chunk.section_path for chunk in chunks] == [(), (next_heading,)]
    assert chunks[1].text.split("\n")[:2] == [lone, next_heading]


def test_a_document_shorter_than_the_floor_is_one_chunk_with_the_path_of_its_first_paragraph() -> None:
    first, second = "1. 요약", "2. 세부 사항"
    short = document(
        paragraph(0, (), "대외비 문서"),
        heading(1, first),
        paragraph(2, (first,), "설명 한 줄"),
        heading(3, second),
        paragraph(4, (second,), "- 끝."),
    )

    (chunk,) = docparse.chunk_document(short, ceiling=CEILING, text_style="plain")

    assert chunk.section_path == ()
    assert chunk.text.split("\n") == ["대외비 문서", first, "설명 한 줄", second, "- 끝."]


def test_a_short_last_section_joins_the_section_before_it() -> None:
    first, last = "1. 본문", "2. 붙임"
    notice = document(
        heading(0, first),
        paragraph(1, (first,), body("가", 300)),
        heading(2, last),
        paragraph(3, (last,), "신청서 1부"),
    )

    (chunk,) = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert chunk.section_path == (first,)
    assert chunk.text.split("\n")[-2:] == [last, "신청서 1부"]


def test_a_section_that_passes_the_ceiling_is_cut_inside_but_never_shares_a_chunk_with_the_next() -> None:
    first, second = "1. 긴 절", "2. 다음 절"
    notice = document(
        heading(0, first),
        *(paragraph(number, (first,), body("가", 500)) for number in range(1, 4)),
        heading(4, second),
        paragraph(5, (second,), body("나", 100)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [chunk.section_path for chunk in chunks] == [(first,), (first,), (second,)]
    assert all(chunk.char_count <= CEILING for chunk in chunks)


def test_markdown_heading_marks_keep_the_depth_of_the_whole_document() -> None:
    chapter, section = "제1장 총칙", "제1조 목적"
    law = document(
        heading(0, chapter),
        paragraph(1, (chapter,), body("가", 200)),
        dataclasses.replace(heading(2, section), section_path=(chapter,), level=2),
        paragraph(3, (chapter, section), body("나", 200)),
    )

    chunks = docparse.chunk_document(law, ceiling=CEILING)

    assert [chunk.text.split("\n")[0] for chunk in chunks] == [f"# {chapter}", f"## {section}"]


def test_markdown_heading_marks_do_not_count_a_heading_marked_as_form_header() -> None:
    header, section = "보고서 양식", "사업 요약"
    form = document(
        dataclasses.replace(heading(0, header), in_metadata=True),
        dataclasses.replace(heading(1, section), level=2),
        paragraph(2, (section,), body("가", 200)),
    )

    (chunk,) = docparse.chunk_document(form, ceiling=CEILING)

    # 머리말을 뺀 문서에는 2단계 제목 하나뿐이라, 문서 전체를 그린 markdown처럼 「#」 하나다.
    assert chunk.text.split("\n")[0] == f"# {section}"


def test_metadata_elements_of_a_form_header_stay_out_of_the_chunks() -> None:
    first = "1. 요약"
    form = document(
        paragraph(0, (), "대외비 문서"),
        paragraph(1, (), "작성 일시 : 2026.01.05 10:00"),
        paragraph(2, (), "보고 제목"),
        heading(3, first),
        paragraph(4, (first,), "설명 한 줄"),
    )
    marked = dataclasses.replace(
        form,
        elements=[dataclasses.replace(element, in_metadata=element.reading_order == 1) for element in form.elements],
    )

    for text_style in ("markdown", "plain"):
        chunks = docparse.chunk_document(marked, ceiling=CEILING, text_style=text_style)
        assert [chunk.text for chunk in chunks if "작성 일시" in chunk.text] == []
        assert "대외비 문서" in chunks[0].text


def test_chunk_pages_come_from_the_members_of_that_chunk() -> None:
    first, second = "1. 첫 쪽 절", "2. 둘째 쪽 절"
    notice = document(
        heading(0, first, page=1),
        paragraph(1, (first,), body("가", 200), page=1),
        heading(2, second, page=2),
        paragraph(3, (second,), body("나", 200), page=2),
        paragraph(4, (second,), body("다", 200), page=3),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [(chunk.page_start, chunk.page_end) for chunk in chunks] == [(1, 1), (2, 3)]


@pytest.mark.corpus
def test_sections_of_a_business_plan_each_start_a_chunk() -> None:
    plan = docparse.build_document(BIZ_PLAN)
    sizes: list[tuple[Element, int]] = []
    for element in plan.elements:
        if element.kind == ElementKind.HEADING and element.text.strip():
            sizes.append((element, 0))
        elif sizes:
            cells = element.table.cells if element.table else []
            sizes[-1] = (sizes[-1][0], sizes[-1][1] + len(element.text) + sum(len(cell.text) for cell in cells))
    # 앞 절도 본문이 넉넉해 이 절 앞에 붙는 짧은 절이 없는 경우만 본다.
    standalone = [current for (_, before), (current, size) in pairwise(sizes) if before >= 100 and size >= 100]

    chunks = docparse.chunk_document(plan, ceiling=CEILING, text_style="plain")

    starts = {chunk.reading_order_start: chunk.section_path for chunk in chunks}
    assert len(standalone) >= 4
    for section in standalone:
        assert starts.get(section.reading_order) == (*section.section_path, section.text)
