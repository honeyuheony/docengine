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


def sentence_item(order: int, path: tuple[str, ...], marker: str, length: int) -> Element:
    return paragraph(order, path, f"{marker} {body('라', length)}니다.")


def test_a_title_like_list_line_inside_a_section_over_the_ceiling_starts_a_chunk() -> None:
    title = "3. 그 밖의 안내"
    notice = document(
        heading(0, title),
        sentence_item(1, (title,), "가.", 500),
        sentence_item(2, (title,), "나.", 400),
        paragraph(3, (title,), "다. 문의처"),
        paragraph(4, (title,), f"ㅇ 접수 창구 {body('마', 60)}"),
        paragraph(5, (title,), f"※ 참고 사항 {body('바', 60)}"),
        paragraph(6, (title,), body("사", 300)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 2), (3, 6)]
    assert [chunk.section_path for chunk in chunks] == [(title,), (title,)]


def test_list_lines_shorter_than_the_floor_join_the_next_ones_but_not_a_part_that_already_reaches_it() -> None:
    title = "4. 제출 서류"
    names = ["1. 신청서", "2. 사업 계획서 원본", "3. 재무 상태 확인서", "4. 참여 인력 명단", "5. 보안 서약서"]
    notice = document(
        heading(0, title),
        sentence_item(1, (title,), "가.", 1100),
        *(paragraph(2 + index, (title,), f"{name} {body('아', 12)}") for index, name in enumerate(names)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    # 목록 줄은 하나에 20자 남짓이라 앞에서부터 넷을 이어야 하한 80자에 이르고, 남은 하나는 하한 미만이라 앞 묶음 뒤에 붙는다.
    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 1), (2, 6)]
    assert [len(chunk.text) >= 80 for chunk in chunks] == [True, True]


def test_list_lines_that_reach_the_floor_separately_stay_apart_inside_a_section_over_the_ceiling() -> None:
    title = "5. 제출 서류"
    names = ["1. 신청서", "2. 사업 계획서", "3. 확인서", "4. 인력 명단", "5. 서약서", "6. 위임장"]
    notice = document(
        heading(0, title),
        sentence_item(1, (title,), "가.", 1100),
        # 줄마다 제목처럼 읽히는 길이의 상한인 40자다.
        *(paragraph(2 + index, (title,), f"{name} {body('자', 39 - len(name))}") for index, name in enumerate(names)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    # 목록 줄 둘을 이으면 하한 80자에 이르므로 둘씩 묶이고, 묶음끼리는 상한 안이어도 합치지 않는다.
    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [
        (0, 1),
        (2, 3),
        (4, 5),
        (6, 7),
    ]


def test_a_title_like_list_line_does_not_cut_a_section_within_the_ceiling() -> None:
    title = "6. 평가"
    notice = document(
        heading(0, title),
        sentence_item(1, (title,), "가.", 300),
        paragraph(2, (title,), "나. 평가 장소"),
        sentence_item(3, (title,), "ㅇ", 300),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 3)]


def test_a_short_last_list_line_of_a_section_over_the_ceiling_stays_in_its_section() -> None:
    title, next_title = "7. 붙임 서류", "8. 공고 기관"
    notice = document(
        heading(0, title),
        sentence_item(1, (title,), "가.", 1100),
        paragraph(2, (title,), f"나. 과업 설명서 {body('차', 80)}"),
        paragraph(3, (title,), "다. 위임장 1부"),
        heading(4, next_title),
        paragraph(5, (next_title,), body("카", 200)),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 1), (2, 3), (4, 5)]
    assert [chunk.section_path for chunk in chunks] == [(title,), (title,), (next_title,)]


def test_a_subtitle_wrapped_in_dashes_does_not_start_a_chunk() -> None:
    notice = document(
        paragraph(0, (), "- 지역 축제 일정과 참가 방법 안내 -"),
        sentence_item(1, (), "ㅇ", 700),
        paragraph(2, (), "- 접수 기간 연장 -"),
        sentence_item(3, (), "ㅇ", 600),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    # 제목처럼 읽히는 줄에서만 하위 절을 열므로, 감싼 부제 앞에서는 끊지 않고 상한까지 채운다.
    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 2), (3, 3)]


def test_joined_chunks_of_a_section_cut_into_subsections_keep_every_letter_of_the_elements() -> None:
    title = "9. 문의와 붙임"
    elements = [
        heading(0, title),
        sentence_item(1, (title,), "가.", 900),
        paragraph(2, (title,), "나. 문의처"),
        Element(ElementKind.IMAGE, 3, (title,), "", page=1),
        paragraph(4, (title,), f"ㅇ 담당 부서 {body('타', 90)}"),
        paragraph(5, (title,), "1. 신청서"),
        paragraph(6, (title,), "2. 계획서"),
        paragraph(7, (title,), f"다. 붙임 서류 {body('파', 30)}"),
        sentence_item(8, (title,), "ㅇ", 400),
    ]

    chunks = docparse.chunk_document(document(*elements), ceiling=CEILING, text_style="plain")

    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 1), (2, 4), (5, 8)]
    assert "".join("".join(chunk.text.split()) for chunk in chunks) == "".join(
        "".join(e.text.split()) for e in elements
    )


@pytest.mark.parametrize(
    "lines",
    [
        ["1. 개요\t3", "2. 추진 배경\t5", "3. 세부 계획\t8"],
        ["가. 목적 ………… 3", "나. 범위 ………… 5", "다. 일정 ………… 8"],
        ["1. 성명\t홍길동", "2. 소속\t기획팀", "3. 직위\t주무관"],
    ],
    ids=["tab-page", "dot-leader", "tab-cells"],
)
def test_contents_lines_and_tabbed_lines_do_not_start_a_chunk(lines: list[str]) -> None:
    notice = document(
        sentence_item(0, (), "ㅇ", 1000),
        *(paragraph(1 + index, (), line) for index, line in enumerate(lines)),
        sentence_item(4, (), "ㅇ", 300),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 3), (4, 4)]


@pytest.mark.parametrize("marker", ["□", "○", "①", "1)", "가)", "(1)"])
def test_list_lines_outside_dotted_number_and_letter_schemes_do_not_start_a_chunk(marker: str) -> None:
    notice = document(
        sentence_item(0, (), "가.", 1000),
        paragraph(1, (), f"{marker} 추진 배경"),
        sentence_item(2, (), "나.", 300),
    )

    chunks = docparse.chunk_document(notice, ceiling=CEILING, text_style="plain")

    assert [(chunk.reading_order_start, chunk.reading_order_end) for chunk in chunks] == [(0, 1), (2, 2)]
