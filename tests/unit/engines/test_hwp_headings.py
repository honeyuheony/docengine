"""개요 없는 한글 문서의 겉모양 제목 판정(docengine.engines.hwp.headings)."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from docengine.engines.hwp import headings as look_headings_module
from docengine.engines.hwp.document import Node, TreeBuilder
from docengine.engines.hwp.headings import ParagraphLook, _system_of, look_headings
from docengine.model import HeadingSource, Kind, TableInfo, TextRun

BODY = "본문 문장은 이렇게 길게 이어지고 마침표로 끝난다."


@pytest.fixture(autouse=True)
def weak_headings_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # 기본값은 끔이지만, 이 파일은 약한 제목 규칙까지 보므로 켬에서 돈다. 끔은 따로 바꿔 넣는 시험이 본다.
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", True)


@dataclass
class FakeNode:
    kind: Kind
    children: list[FakeNode] = field(default_factory=list)
    look: ParagraphLook | None = None


def para(text: str, size: float = 10.0, bold: bool = False, style: str = "바탕글") -> FakeNode:
    return FakeNode(Kind.PARAGRAPH, look=ParagraphLook(text, style, size, bold))


def box(*paragraphs: FakeNode) -> FakeNode:
    return FakeNode(Kind.TABLE, [FakeNode(Kind.TABLE_CELL, list(paragraphs))])


def cells(*texts: str | FakeNode) -> FakeNode:
    """칸마다 문단 하나인 한 줄 표. 글을 주면 본문 크기 문단, 빈 글이면 빈 칸이다."""
    row = [t if isinstance(t, FakeNode) else para(t) if t else FakeNode(Kind.PARAGRAPH, look=None) for t in texts]
    return FakeNode(Kind.TABLE, [FakeNode(Kind.TABLE_CELL, [cell]) for cell in row])


def levels(*nodes: FakeNode) -> list[tuple[str, int]]:
    return [(text, level) for text, level, _ in headings(*nodes)]


def big_table() -> FakeNode:
    return FakeNode(Kind.TABLE, [FakeNode(Kind.TABLE_CELL, [para("칸")]) for _ in range(4)])


def headings(*nodes: FakeNode) -> list[tuple[str, int, HeadingSource]]:
    section = FakeNode(Kind.SECTION, list(nodes))
    found = look_headings([section], lambda node: node.look).headings
    return [(node.look.text, level, source) for node, level, source in found if node.look]


def test_heading_style_name_with_bold_body_size_text_is_paragraph_style() -> None:
    found = headings(para(BODY), para("중산층 이상 연금 줄어", bold=True, style="소제목"), para(BODY))

    assert found == [("중산층 이상 연금 줄어", 1, HeadingSource.PARAGRAPH_STYLE)]


def test_heading_style_name_on_plain_body_size_text_is_not_heading() -> None:
    found = headings(para(BODY), para("① 응급도 1", style="개요 4"), para(BODY))

    assert found == []


def test_table_title_style_is_not_heading_style() -> None:
    found = headings(para(BODY), para("연금 재정 전망", bold=True, style="표제목"), para(BODY))

    assert found == []


def test_text_larger_than_body_and_next_paragraph_is_font_emphasis() -> None:
    found = headings(para("추진 배경", size=14), para(BODY))

    assert found == [("추진 배경", 1, HeadingSource.FONT_EMPHASIS)]


def test_larger_plain_line_followed_by_same_size_line_is_not_heading() -> None:
    # 크게 쓴 본문을 손으로 줄바꿈한 문단: 다음 줄과 크기가 같다.
    found = headings(
        para(BODY), para("가능한 언어모델 포함 솔루션", size=11), para("그리고 이어지는 마지막 줄", size=11), para(BODY)
    )

    assert found == []


def test_bold_larger_numbered_line_is_number_marker_even_before_same_size_line() -> None:
    found = headings(
        para(BODY), para("4. 연구분담표", size=12, bold=True), big_table(), para("5. 중요 연구변경", size=12, bold=True)
    )

    assert found == [
        ("4. 연구분담표", 1, HeadingSource.NUMBER_MARKER),
        ("5. 중요 연구변경", 1, HeadingSource.FONT_EMPHASIS),
    ]


@pytest.mark.parametrize("marker", ["Ⅱ.", "□", "➊", "1⃣", "1⃞", "Q3."])
def test_heading_symbols_count_as_number_markers(marker: str) -> None:
    # 기호 「□」 줄은 약한 제목이라 같은 표지가 본문과 함께 되풀이되어야 올라간다.
    found = headings(
        para(BODY),
        para(f"{marker} 추진 계획", size=12, bold=True),
        para("다음 제목", size=12, bold=True),
        para(BODY),
        para(f"{marker} 추진 일정", size=12, bold=True),
        para(BODY),
    )

    assert found[0] == (f"{marker} 추진 계획", 1, HeadingSource.NUMBER_MARKER)


def test_bold_unmarked_line_before_same_size_line_is_not_heading() -> None:
    found = headings(
        para(BODY),
        para("및 기타규범에 대한 질의응답", size=12, bold=True),
        para("구현 내용을 적는 줄이다.", size=12, bold=True),
        para(BODY),
    )

    assert found == []


def test_bold_body_size_line_in_title_box_is_font_emphasis() -> None:
    found = headings(para(BODY), box(para("Q1. 구매대행업자란?", bold=True)), para(BODY))

    assert found == [("Q1. 구매대행업자란?", 1, HeadingSource.FONT_EMPHASIS)]


def test_bold_body_size_line_outside_box_is_not_heading() -> None:
    found = headings(para(BODY), para("Q1. 구매대행업자란?", bold=True), para(BODY))

    assert found == []


def test_paragraphs_in_tables_with_more_than_three_cells_are_not_headings() -> None:
    table = FakeNode(Kind.TABLE, [FakeNode(Kind.TABLE_CELL, [para("구분 머리", size=14, bold=True)]) for _ in range(4)])

    found = headings(para(BODY), table, para(BODY))

    assert found == []


@pytest.mark.parametrize(
    "text",
    [
        "관세청은 등록제를 시행한다.",  # 문장
        "1. 사업일반\t1",  # 목차 줄(쪽 번호)
        "Ⅰ. 사업개요 ........ 3",  # 목차 줄(채움 점)
        "가. 사업기간: 계약일로부터 6개월",  # 항목: 값
        "- 특별한 변경사항 없음",  # 하위 글머리표
        "※ 연금 재정 전망",  # 부연 표지
        "<국립국어원 국어사전 현황>",  # 괄호에 싸인 표 제목
        "표 51. 수술 합병증 분류",  # 표 캡션
        "가" * 61,  # 너무 긴 문단
        "필히 숙지하시기 바랍니다!",  # 느낌표로 끝나는 강조 문장
        "1. 윗글의 내용과 일치하지 않는 것은?",  # 시험 문항
        "합격자를 결정하지 않을 수 있음",  # 마침표 없는 서술 끝
        "문화체육관광부장관 귀하",  # 서명란
        "문화체육관광부 공고 제2026 – 0041호",  # 공고 번호
        "2022년 7월 27일",  # 표지 날짜
        "관 계 부 처 합 동",  # 기관명
        "한국토지주택공사 인천지역본부",  # 기관명
        "부천시",  # 지명만 쓴 기관 줄
        "기획재정부 대변인",  # 서명 줄 직함
        "법 무 부 장 관",  # 글자 사이를 띄운 연설자 직함
        "홀수형",  # 시험지 표지 꼬리표
        "<별지 서식 제10호> ※ 해당자에 한하여 작성",  # 서식 번호 뒤 부연
    ],
)
def test_excluded_text_shapes_are_not_headings(text: str) -> None:
    # 첫 줄 자리에 둔다. 제외되지 않으면 문서 제목(강한 제목)이 된다.
    found = headings(para(text, size=16, bold=True), *[para(BODY)] * 4)

    assert found == []


def test_toc_lines_without_page_numbers_are_dropped_but_body_headings_kept() -> None:
    toc = [para("Ⅰ. 사업개요", size=16, bold=True), para("Ⅱ. 추진 방향", size=16, bold=True)]
    body = [
        box(para("Ⅰ"), para("사업개요", size=16, bold=True)),
        para(BODY),
        box(para("Ⅱ"), para("추진 방향", size=16, bold=True)),
        para(BODY),
    ]

    found = headings(para(BODY), *toc, big_table(), *body)

    assert [text for text, _, _ in found] == ["사업개요", "추진 방향"]


def test_same_heading_repeated_in_later_section_is_kept() -> None:
    first = [para("2. 미국", size=12, bold=True), para("가. 생존 간 이식 통계", size=11, bold=True), para(BODY)]
    second = [para("3. EU", size=12, bold=True), para("가. 생존 간 이식 통계", size=11, bold=True), para(BODY)]
    third = [para("2. 미국", size=12, bold=True), para(BODY)]

    found = headings(para(BODY), *first, *second, *third)

    assert [text for text, _, _ in found].count("2. 미국") == 2


def test_larger_text_gets_higher_level_and_bold_breaks_size_ties() -> None:
    found = headings(
        para("문서 제목", size=20),
        para(BODY),
        para("Ⅰ. 장 제목", size=14, bold=True),
        para(BODY),
        para("절 제목", size=14),
        para(BODY),
        para("다음 절 제목", size=14),
        para(BODY),
    )

    assert [(text, level) for text, level, _ in found] == [
        ("문서 제목", 1),
        ("Ⅰ. 장 제목", 2),
        ("절 제목", 3),
        ("다음 절 제목", 3),
    ]


def test_levels_stop_at_nine_like_canonical_headings() -> None:
    # 상한은 정본 제목 등급(1~9)이다. md는 7단계부터 굵은 문단으로 내고 청크 나누기는 그 등급을 그대로 쓴다.
    # 크기마다 같은 겉모양 제목을 둘씩 둔다. 겉모양만으로 고른 약한 제목은 되풀이되어야 올라간다.
    tiers = [para(f"제목 {size} {n}", size=size) for size in range(22, 12, -1) for n in (1, 2)]

    found = headings(*[para(BODY)] * 24, *[node for tier in tiers for node in (tier, para(BODY))])

    assert [level for _, level, _ in found] == [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 9, 9]


def test_body_size_is_most_common_size_outside_tables() -> None:
    # 표 칸 글(9pt)이 많아도 본문 크기는 표 밖 문단(14pt)으로 정한다. 14pt 문단은 제목이 아니다.
    small_box = box(*[para("작은 글씨로 쓴 상자 안의 긴 설명입니다", size=9) for _ in range(5)])

    found = headings(small_box, para(BODY, size=14), para("본문 크기 줄", size=14), para(BODY, size=14))

    assert found == []


def test_body_line_right_after_toc_is_kept_when_its_text_repeats_out_of_toc_order() -> None:
    # 목차 마지막 줄 바로 뒤 본문 첫 제목 「제1절 통계」: 표지를 뗀 「통계」가 뒤에 다시 나오지만 목차 차례보다 앞이다.
    toc = [para("1. 통계 개요\t1", size=11, bold=True), para("2. 국가별 현황\t5", size=11, bold=True)]
    body = [
        para("제1절 통계", size=14, bold=True),
        para(BODY),
        para("가. 통계", size=12, bold=True),
        para(BODY),
        para("2. 국가별 현황", size=12, bold=True),
        para(BODY),
    ]

    found = headings(*[para(BODY)] * 3, *toc, *body)

    assert "제1절 통계" in [text for text, _, _ in found]


def test_repeated_heading_followed_by_table_is_not_toc_line() -> None:
    # 통계 절: 제목 사이에 큰 표만 있어 다음 제목과 붙어 보여도 목차가 아니다.
    first = [para("4. 영국", size=12, bold=True), big_table(), para("5. 독일", size=12, bold=True), big_table()]
    second = [para("4. 영국", size=12, bold=True), para(BODY), para("5. 독일", size=12, bold=True), para(BODY)]

    found = headings(*[para(BODY)] * 3, *first, *second)

    assert [text for text, _, _ in found].count("4. 영국") == 2


def test_body_size_ignores_box_text_when_paragraphs_outside_tables_exist() -> None:
    # 상자 안 9pt 글이 가장 많아도 본문은 표 밖 14pt다. 14pt 줄은 12pt 주석 앞이어도 제목이 아니다.
    small_box = box(*[para("작은 글씨로 쓴 상자 안의 긴 설명입니다", size=9) for _ in range(8)])

    found = headings(
        small_box, *[para(BODY, size=14)] * 3, big_table(), para("핵심 요약", size=14), para("작은 주석이다.", size=12)
    )

    assert found == []


def hwp5_paragraph(node_id: str, text: str, size: float, outline_level: int | None = None) -> Node:
    run = TextRun(0, len(text), False, False, False, False, "#000000", "바탕", size)
    kind = Kind.HEADING if outline_level else Kind.PARAGRAPH
    return Node(node_id, kind, text=text, runs=(run,), heading_level=outline_level, style_name="바탕글")


def promoted_by_hwp5_builder(*paragraphs: Node) -> list[str]:
    builder = TreeBuilder.__new__(TreeBuilder)
    builder.body = [Node("s0", Kind.SECTION, children=list(paragraphs))]
    builder._promote_by_look()
    return [p.id for p in paragraphs if p.kind is Kind.HEADING and p.heading_source is not HeadingSource.OUTLINE_LEVEL]


def test_hwp5_builder_promotes_large_text_in_document_without_outline() -> None:
    found = promoted_by_hwp5_builder(
        hwp5_paragraph("s0.p0", "추진 배경", 14), *[hwp5_paragraph(f"s0.p{i}", BODY, 10) for i in range(1, 4)]
    )

    assert found == ["s0.p0"]


def test_hwp5_builder_leaves_document_with_outline_headings_alone() -> None:
    outline = hwp5_paragraph("s0.p0", "개요 제목", 10, outline_level=1)
    outline.heading_source = HeadingSource.OUTLINE_LEVEL

    found = promoted_by_hwp5_builder(
        outline, *[hwp5_paragraph(f"s0.p{i}", BODY, 10) for i in range(1, 4)], hwp5_paragraph("s0.p4", "추진 배경", 14)
    )

    assert found == []


def test_marker_cell_of_title_box_is_not_heading_and_title_cell_is_even_below_body_size() -> None:
    title = para("코로나19 예방접종 현황", size=9)
    table = cells("붙임 1", title)

    found = look_headings([FakeNode(Kind.SECTION, [para(BODY), table, para(BODY)])], lambda node: node.look)

    assert [(node.look.text, level) for node, level, _ in found.headings if node.look] == [
        ("코로나19 예방접종 현황", 1)
    ]
    assert found.boxes == [table]


def test_box_with_empty_decoration_cells_is_still_title_box() -> None:
    found = headings(para(BODY), cells("Ⅱ", "", "", para("사업 지원 내용", size=10)), para(BODY))

    assert [text for text, _, _ in found] == ["사업 지원 내용"]


def test_lines_in_box_with_many_lines_are_not_headings() -> None:
    summary = box(*[node for _ in range(2) for node in (para("◆ 요약 제목", size=14, bold=True), para(BODY))])

    found = headings(para(BODY), summary, para(BODY))

    assert found == []


def test_box_with_bullet_line_is_label_table_not_title_box() -> None:
    found = headings(box(para("문의처", bold=True), para("․ 부천시청 민원실")), para(BODY))

    assert found == []


def test_box_holding_most_of_document_is_read_as_body() -> None:
    rules = box(*[node for n in (1, 2) for node in (para(f"제{n}장 총칙", bold=True), *[para(BODY)] * 5)])

    found = headings(para("[별표]"), rules)

    assert [text for text, _, _ in found] == ["제1장 총칙", "제2장 총칙"]


def test_chapter_marker_makes_bold_body_size_line_heading_but_article_marker_does_not() -> None:
    found = headings(para(BODY), para("제1장 총칙", bold=True), para(BODY), para("제1조(목적)", bold=True), para(BODY))

    assert [text for text, _, _ in found] == ["제1장 총칙"]


def test_repeated_bold_body_size_numbered_lines_with_body_are_headings_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para(BODY), para("가. 과업목적", bold=True), para(BODY), para("나. 과업범위", bold=True), para(BODY)
    )

    assert found == [
        ("가. 과업목적", 1, HeadingSource.NUMBER_MARKER),
        ("나. 과업범위", 1, HeadingSource.NUMBER_MARKER),
    ]


def test_repeated_bold_body_size_article_lines_are_not_headings() -> None:
    found = headings(para(BODY), para("제1조(목적)", bold=True), para(BODY), para("제2조(정의)", bold=True), para(BODY))

    assert found == []


def test_bold_body_size_numbered_list_without_body_between_lines_is_not_headings() -> None:
    found = headings(
        para(BODY),
        para("1. 사업계획서", bold=True),
        para("2. 재무제표", bold=True),
        para("3. 법인등기부등본", bold=True),
        para(BODY),
    )

    assert found == []


def regulation(*, closing: str) -> list[FakeNode]:
    """규제영향분석서의 규제 하나: 괄호 서식 머리와 개요 표, 로마 숫자 장, 번호 절."""
    return [
        para("< 규제 개요 >", bold=True),
        big_table(),
        para("Ⅰ. 규제의 필요성", bold=True),
        para("1. 추진배경", bold=True),
        para(BODY),
        para("가. 현황", bold=True),
        para(BODY),
        para("나. 문제점", bold=True),
        para(BODY),
        para(closing, bold=True),
        para(BODY),
    ]


def test_repeated_form_head_restarting_numbering_closes_numbered_sections_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = levels(
        para("도심 복합개발 지원법 시행령", size=20),
        para(BODY),
        *regulation(closing="2. 종합결론"),
        *regulation(closing="2. 종합결론"),
    )

    one = [
        ("< 규제 개요 >", 2),
        ("Ⅰ. 규제의 필요성", 2),
        ("1. 추진배경", 3),
        ("가. 현황", 4),
        ("나. 문제점", 4),
        ("2. 종합결론", 3),
    ]
    assert found == [("도심 복합개발 지원법 시행령", 1), *one, *one]


def test_repeated_enclosed_label_inside_numbered_section_is_not_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    part = [
        para("1. 대안의 검토", bold=True),
        para(BODY),
        para("< 해외사례 분석 >", bold=True),
        para(BODY),
        para("2. 비용편익 분석", bold=True),
        para(BODY),
    ]

    found = levels(para(BODY), *part, *part)

    assert [text for text, _ in found] == ["1. 대안의 검토", "2. 비용편익 분석"] * 2


def test_repeated_form_head_without_body_is_not_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    part = [para("< 규제 개요 >", bold=True), para("Ⅰ. 규제의 필요성", bold=True), para(BODY)]

    found = levels(para(BODY), *part, *part)

    assert found == [("Ⅰ. 규제의 필요성", 1), ("Ⅰ. 규제의 필요성", 1)]


def test_enclosed_line_used_once_is_not_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = levels(para(BODY), *regulation(closing="2. 종합결론"), para("3. 향후계획", bold=True), para(BODY))

    assert "< 규제 개요 >" not in [text for text, _ in found]


def form_part(head: FakeNode) -> list[FakeNode]:
    """괄호 줄 뒤에 본문이 오고 번호 제목이 1로 다시 시작하는 서식 하나."""
    return [
        head,
        para(BODY),
        para("Ⅰ. 규제의 필요성", bold=True),
        para(BODY),
        para("1. 추진배경", bold=True),
        para(BODY),
    ]


def test_repeated_enclosed_line_not_bold_is_not_form_head(monkeypatch: pytest.MonkeyPatch) -> None:
    # 굵지 않은 표 제목 줄(「<규제대안 1 : …>」)이 서식 머리 조건을 모두 채워도 고르지 않는다.
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    part = form_part(para("<규제대안 1 : 현행 유지>"))

    found = levels(para(BODY), *part, *part)

    assert "<규제대안 1 : 현행 유지>" not in [text for text, _ in found]


def test_repeated_bold_enclosed_caption_is_not_form_head(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    part = form_part(para("<표 1 대안별 비용 비교>", bold=True))

    found = levels(para(BODY), *part, *part)

    assert "<표 1 대안별 비용 비교>" not in [text for text, _ in found]


def test_same_numbering_system_shares_level_regardless_of_size() -> None:
    found = levels(
        para(BODY),
        para("Ⅰ. 개요", size=20, bold=True),
        para(BODY),
        para("□ 추진 배경", size=16, bold=True),
        para(BODY),
        para("□ 추진 경과", size=14, bold=True),
        para(BODY),
    )

    assert found == [("Ⅰ. 개요", 1), ("□ 추진 배경", 2), ("□ 추진 경과", 2)]


def test_new_numbering_system_nests_under_the_open_one_in_order_of_appearance() -> None:
    found = levels(
        para(BODY),
        para("Ⅰ. 장 제목", size=14, bold=True),
        para(BODY),
        para("1. 절 제목", size=14, bold=True),
        para(BODY),
        para("가. 항 제목", size=14, bold=True),
        para(BODY),
        para("2. 절 제목", size=14, bold=True),
        para(BODY),
        para("Ⅱ. 장 제목", size=14, bold=True),
        para(BODY),
    )

    assert found == [("Ⅰ. 장 제목", 1), ("1. 절 제목", 2), ("가. 항 제목", 3), ("2. 절 제목", 2), ("Ⅱ. 장 제목", 1)]


def test_unnumbered_heading_with_same_look_as_numbered_heading_is_its_sibling() -> None:
    # 자동 번호 문단은 글에 번호가 없다. 같은 겉모양의 「2. …」와 같은 단계다.
    # 번호 없는 약한 제목은 강한 제목의 조상이 될 수 없으므로 그 아래 「가.」 줄은 두지 않는다.
    found = levels(
        para(BODY),
        para("Ⅰ. 서론", size=18, bold=True),
        para(BODY),
        para("연구의 목적", size=16, bold=True),
        para(BODY),
        para("2. 선행연구", size=16, bold=True),
        para(BODY),
    )

    assert found == [("Ⅰ. 서론", 1), ("연구의 목적", 2), ("2. 선행연구", 2)]


def test_attachment_does_not_nest_under_body_numbering() -> None:
    found = levels(
        para("보도자료 제목", size=24, bold=True),
        para(BODY),
        box(para("1. 추진 현황", size=12)),
        para(BODY),
        cells("붙임 1", para("예방접종 현황", size=12)),
        para(BODY),
    )

    assert found == [("보도자료 제목", 1), ("1. 추진 현황", 2), ("예방접종 현황", 2)]


def test_attachment_followed_by_continued_body_numbering_is_inline_reference() -> None:
    # 본문 4 뒤 「참고」, 그 뒤 본문 5: 참고는 본문 안 참고 상자라서 4의 자식이고 본문 번호는 열린 채로 남는다.
    found = levels(
        para("수출입 동향", size=20, bold=True),
        para(BODY),
        cells("4", para("수출 대응", size=12)),
        para(BODY),
        cells("참고", para("주요 품목 규모", size=13)),
        para(BODY),
        cells("5", para("품목별 수출 동향", size=12)),
        para(BODY),
    )

    assert found == [("수출입 동향", 1), ("수출 대응", 2), ("주요 품목 규모", 3), ("품목별 수출 동향", 2)]


def test_new_system_clearly_larger_than_open_heading_is_not_its_child() -> None:
    found = levels(
        para(BODY),
        para("Q1. 사적모임이란?", size=14, bold=True),
        para(BODY),
        para("□ 가족 모임 관련", size=16),
        para(BODY),
        para("□ 직장 관련", size=16),
        para(BODY),
    )

    assert found == [("Q1. 사적모임이란?", 1), ("□ 가족 모임 관련", 1), ("□ 직장 관련", 1)]


def test_front_matter_heading_does_not_parent_the_first_chapter() -> None:
    found = levels(
        para("제 출 문", size=28, bold=True),
        para(BODY),
        para("Ⅰ. 서론", size=18, bold=True),
        para(BODY),
    )

    assert found == [("제 출 문", 1), ("Ⅰ. 서론", 1)]


def test_heading_right_after_another_without_body_is_its_child() -> None:
    found = levels(
        para(BODY),
        box(para("Ⅲ. 중점 추진과제: 노동과 함께하는 성장", size=12)),
        box(para("노동시장 격차 해소", size=12)),
        para(BODY),
        box(para("노동이 존중받는 일터", size=12)),
        para(BODY),
    )

    assert found == [
        ("Ⅲ. 중점 추진과제: 노동과 함께하는 성장", 1),
        ("노동시장 격차 해소", 2),
        ("노동이 존중받는 일터", 2),
    ]


def test_same_marker_and_look_siblings_are_all_headings() -> None:
    found = headings(
        para("작은 주석", size=9),
        para("□ 설치목적", size=12),
        para("○ 상담 기관을 연계한다", size=12),
        para("□ 상담 현황", size=12),
        para("(단위: 건)", size=9),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["□ 설치목적", "□ 상담 현황"]


def test_summary_lines_without_body_between_are_not_headings() -> None:
    found = headings(
        para(BODY),
        para("◇ 비만 유병률 증가", size=14, bold=True),
        para("◇ 고위험음주 증가", size=14, bold=True),
        para(BODY),
        para(BODY),
    )

    assert found == []


def test_heading_followed_by_table_then_sibling_keeps_both_even_across_empty_paragraph() -> None:
    found = headings(
        para(BODY),
        para("4. 연구분담표", size=14, bold=True),
        big_table(),
        para(" "),
        para("5. 연구변경", size=14, bold=True),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["4. 연구분담표", "5. 연구변경"]


def test_subtitle_right_after_document_title_is_not_heading() -> None:
    found = headings(
        para("수출입 동향", size=20),
        box(para("7월 수출 554억 달러", size=16)),
        para(BODY),
        box(para("1. 수출입 개요", size=12)),
        para(BODY),
        box(para("8월 수출 전망", size=16)),
        para(BODY),
    )

    # 부제와 같은 겉모양 상자가 뒤에 한 번 더 있어도 부제는 뒤 절들의 조상이 아니다.
    assert [text for text, _, _ in found] == ["수출입 동향", "1. 수출입 개요"]


def test_toc_region_lines_are_not_headings_even_with_different_prefix() -> None:
    toc = [
        para("= 별첨자료 목차 =", size=20, bold=True),
        para("<별첨 1> 세부평가기준", size=16, bold=True),
        para("【양식 1】 제안응모 신청서", size=14, style="작은제목"),
    ]
    # 서식 제목은 겉모양만으로 고른 약한 제목이라 같은 겉모양이 본문과 함께 되풀이되어야 올라간다.
    body = [
        para("<별첨1> 세부평가기준", size=16, bold=True),
        para(BODY),
        para("제안응모 신청서", size=20, bold=True),
        para(BODY),
        para("제안사 재무 현황", size=20, bold=True),
        para(BODY),
    ]

    found = headings(*[para(BODY)] * 3, *toc, *body)

    assert [text for text, _, _ in found] == ["<별첨1> 세부평가기준", "제안응모 신청서", "제안사 재무 현황"]


def test_attachment_line_at_body_size_is_heading_but_attachment_list_line_is_not() -> None:
    found = headings(
        para(BODY),
        para("<붙임> 1. 검색광고 시장 현황"),
        para(BODY),
        para("<별첨 2: 주요 불공정 약관 조항>"),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["<별첨 2: 주요 불공정 약관 조항>"]


def test_marked_title_box_line_with_colon_is_heading() -> None:
    found = headings(para(BODY), box(para("Ⅲ. 중점 추진과제: 노동과 함께하는 성장")), para(BODY))

    assert [text for text, _, _ in found] == ["Ⅲ. 중점 추진과제: 노동과 함께하는 성장"]


def test_hwp5_builder_marks_title_box_holding_promoted_heading_as_layout_table() -> None:
    marker = Node("s0.p1.c0/r0c0", Kind.TABLE_CELL, children=[hwp5_paragraph("s0.p1.c0/r0c0/p0", "붙임 1", 10)])
    title = Node("s0.p1.c0/r0c1", Kind.TABLE_CELL, children=[hwp5_paragraph("s0.p1.c0/r0c1/p0", "운영 현황", 14)])
    table = Node("s0.p1.c0", Kind.TABLE, table=TableInfo(1, 2), children=[marker, title])
    builder = TreeBuilder.__new__(TreeBuilder)
    builder.body = [Node("s0", Kind.SECTION, children=[hwp5_paragraph("s0.p0", BODY, 10), table])]

    builder._promote_by_look()

    assert table.table == TableInfo(1, 2, layout_table=True)
    assert title.children[0].kind is Kind.HEADING


def test_back_matter_does_not_nest_under_last_chapter() -> None:
    found = levels(
        para(BODY),
        para("Ⅳ. 결론", size=40, bold=True),
        para(BODY),
        para("1. 요약", size=16, bold=True),
        para(BODY),
        box(para("참고문헌", size=20, bold=True)),
        para(BODY),
    )

    assert found == [("Ⅳ. 결론", 1), ("1. 요약", 2), ("참고문헌", 1)]


def test_size_check_uses_latest_heading_of_reopened_rank() -> None:
    found = levels(
        para(BODY),
        para("Ⅰ. 서론", size=18, bold=True),
        para(BODY),
        para("Ⅲ. 연결 맵 자료", size=40, bold=True),
        para(BODY),
        cells("1", para("안전·건강교육", size=20, bold=True)),
        para(BODY),
    )

    assert found == [("Ⅰ. 서론", 1), ("Ⅲ. 연결 맵 자료", 1), ("안전·건강교육", 2)]


def test_toc_region_ends_where_first_entry_reappears_in_body() -> None:
    # 목차 줄 사이에 설명 줄이 있어 빈 절 규칙으로는 걸러지지 않는다. 앞머리 꼬리표를 떼야 본문의 같은 글을 찾는다.
    toc = [
        para("목 차", size=20, bold=True),
        para("【양식 1】 제안응모 신청서", size=14, style="작은제목"),
        para("응모 신청서를 쓰는 방법을 적는다.", size=9),
        para("【양식 2】 제안사 재무 현황", size=14, style="작은제목"),
        para("재무 현황을 쓰는 방법을 적는다.", size=9),
    ]
    body = [
        para("제안응모 신청서", size=20, bold=True),
        para(BODY),
        para("제안사 재무 현황", size=20, bold=True),
        para(BODY),
    ]

    found = headings(*[para(BODY)] * 3, *toc, *body)

    assert [text for text, _, _ in found] == ["제안응모 신청서", "제안사 재무 현황"]


def test_first_line_of_leading_summary_box_is_document_title() -> None:
    summary = box(
        para("회의 결과", size=21),
        *[para(f"- 거리두기 연장 {n} -", size=15, bold=True) for n in range(5)],
    )

    found = levels(summary, para(BODY), cells("1", para("강화조치 연장", size=12)), para(BODY))

    assert found == [("회의 결과", 1), ("강화조치 연장", 2)]


def test_title_box_line_is_compared_only_with_lines_in_same_box() -> None:
    found = headings(
        box(para("2026년 공모", size=30), para("공모 안내서", size=30)),
        para(" "),
        cells("Ⅰ", "", para("사업 개요", size=30, bold=True)),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["공모 안내서", "사업 개요"]


def test_dash_subtitle_line_keeps_box_a_title_box() -> None:
    found = headings(
        para(BODY),
        box(para("회의 결과", size=21), para("- 거리두기 연장 -", size=15)),
        para(BODY),
        box(para("점검 결과", size=21), para("- 방역 점검 -", size=15)),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["회의 결과", "점검 결과"]


def test_number_one_right_after_same_system_heading_starts_lower_level() -> None:
    found = levels(
        para(BODY),
        cells("1", para("관련 질의응답", size=16)),
        cells("1", para("공통사항", size=16)),
        para(BODY),
        cells("2", para("가족 모임 관련", size=16)),
        para(BODY),
    )

    assert found == [("관련 질의응답", 1), ("공통사항", 2), ("가족 모임 관련", 2)]


def test_empty_heading_before_other_system_sibling_drops_only_the_empty_one() -> None:
    found = headings(
        para(BODY),
        para("Ⅰ. 장 제목", size=16, bold=True),
        para(BODY),
        para("추진 개요", size=14, bold=True),
        para(BODY),
        para("□ 첫 주제", size=14, bold=True),
        para(BODY),
        box(para("추진 결과", size=14, bold=True)),
        para("□ 둘째 주제", size=14, bold=True),
        para(BODY),
        para("추진 계획", size=14, bold=True),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["Ⅰ. 장 제목", "추진 개요", "□ 첫 주제", "□ 둘째 주제", "추진 계획"]


def test_exclamation_after_noun_phrase_title_is_kept() -> None:
    found = headings(para("희망의 전화, 1월부터 무료통화!", size=20), para(BODY))

    assert [text for text, _, _ in found] == ["희망의 전화, 1월부터 무료통화!"]


def test_number_continuing_outer_rank_returns_there_rather_than_to_deepest_same_system_rank() -> None:
    found = levels(
        para(BODY),
        cells("1", para("사적모임 질의응답", size=16)),
        cells("1", para("공통사항", size=16)),
        para(BODY),
        cells("2", para("가족 모임 관련", size=16)),
        para(BODY),
        cells("3", para("직장 관련", size=16)),
        para(BODY),
        cells("2", para("다중이용시설 질의응답", size=16)),
        cells("1", para("식당·카페", size=16)),
        para(BODY),
    )

    assert found == [
        ("사적모임 질의응답", 1),
        ("공통사항", 2),
        ("가족 모임 관련", 2),
        ("직장 관련", 2),
        ("다중이용시설 질의응답", 1),
        ("식당·카페", 2),
    ]


def test_question_line_with_q_number_but_no_dot_is_kept() -> None:
    found = headings(
        para(BODY),
        box(para("Q3 다중이용시설 내 식당은 어떻게 되나요?", bold=True)),
        para(BODY),
        box(para("Q4 카페 이용은 어떻게 되나요?", bold=True)),
        para(BODY),
    )

    assert [text for text, _, _ in found] == [
        "Q3 다중이용시설 내 식당은 어떻게 되나요?",
        "Q4 카페 이용은 어떻게 되나요?",
    ]


def test_box_holding_nested_table_is_not_title_box() -> None:
    holder = FakeNode(Kind.TABLE_CELL, [para(" "), big_table()])
    table = FakeNode(Kind.TABLE, [FakeNode(Kind.TABLE_CELL, [para("목표", size=14, bold=True)]), holder])

    found = headings(table, para(BODY))

    assert found == []


def test_first_line_of_leading_box_with_picture_is_not_document_title() -> None:
    picture = FakeNode(Kind.TABLE_CELL, [para(" "), FakeNode(Kind.PICTURE)])
    header = FakeNode(
        Kind.TABLE, [picture, FakeNode(Kind.TABLE_CELL, [para("보 도 자 료", size=20), *[para(BODY)] * 3])]
    )

    found = headings(header, para("기사 제목", size=16), para(BODY))

    assert [text for text, _, _ in found] == ["기사 제목"]


def test_text_box_with_decorative_pictures_keeps_chapter_title() -> None:
    banner = FakeNode(
        Kind.TEXT_BOX,
        [para("제1장. 행정업무 운영 개요", size=18), para("2025 업무 편람", size=9), FakeNode(Kind.PICTURE)],
    )

    found = headings(para(BODY), banner, para(BODY))

    assert [text for text, _, _ in found] == ["제1장. 행정업무 운영 개요"]


def test_section_numbering_continued_after_reference_box_returns_inside_chapter() -> None:
    found = levels(
        para(BODY),
        para("제2장 공문서 관리", size=18),
        para(BODY),
        cells("제1절", para("공문서의 작성", size=14)),
        para(BODY),
        para("<참고> 문서 작성 가이드", size=12),
        para(BODY),
        cells("제2절", para("업무관리시스템", size=14)),
        para(BODY),
    )

    assert found == [
        ("제2장 공문서 관리", 1),
        ("공문서의 작성", 2),
        ("<참고> 문서 작성 가이드", 3),
        ("업무관리시스템", 2),
    ]


@pytest.mark.parametrize(
    ("text", "system"),
    [
        ("【양식 1】 제안응모 신청서", "form"),
        ("[별지 제1호서식]", "form"),
        ("별표 2 분장사무", "form"),
        ("서식의 제정 및 활용", None),
    ],
)
def test_form_marker_needs_bracket_or_number(text: str, system: str | None) -> None:
    assert _system_of(text) == system


def test_chapter_marker_with_dot_is_chapter_system() -> None:
    found = headings(para(BODY), para("제1장. 행정업무 운영 개요", bold=True), para(BODY))

    assert [text for text, _, _ in found] == ["제1장. 행정업무 운영 개요"]


def test_toc_region_does_not_cross_into_next_section() -> None:
    toc = FakeNode(Kind.SECTION, [para(BODY), para("차    례", size=20), para("가나다 개요"), para("라마바 현황")])
    body = FakeNode(Kind.SECTION, [para("제1장 총칙", bold=True), para(BODY), para("가나다 개요"), para(BODY)])

    found = look_headings([toc, body], lambda node: node.look).headings

    assert [node.look.text for node, _, _ in found if node.look] == ["제1장 총칙"]


def test_weak_symbol_line_is_not_ancestor_of_numbered_sections() -> None:
    found = levels(
        para("공고 제목", size=20, bold=True),
        para(BODY),
        para("□ 사업 개요", size=13, bold=True),
        para(BODY),
        para("1. 모집 대상", size=12, bold=True),
        para(BODY),
        para("2. 신청 자격", size=12, bold=True),
        para(BODY),
        para("□ 추진 일정", size=13, bold=True),
        para(BODY),
    )

    assert dict(found)["1. 모집 대상"] == dict(found)["□ 사업 개요"]


def test_next_number_of_same_system_is_sibling_even_with_different_size() -> None:
    found = levels(
        para("보도자료 제목", size=20, bold=True),
        para(BODY),
        para("1. 분기별 동향", size=16),
        para(BODY),
        para("2. 연도별 동향"),
        para(BODY),
    )

    assert found == [("보도자료 제목", 1), ("1. 분기별 동향", 2), ("2. 연도별 동향", 2)]


def test_numbered_list_lines_after_numbered_heading_are_not_siblings() -> None:
    found = headings(
        para("공고 제목", size=20, bold=True),
        para(BODY),
        para("1. 제출 서류", size=16),
        para("1. 사업자등록증 사본", size=12),
        para("2. 법인 등기부등본", size=12),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["공고 제목", "1. 제출 서류"]


def test_symbol_line_used_once_is_not_heading() -> None:
    found = headings(para("문서 제목", size=20), para(BODY), para("◆ 추진 배경", size=14, bold=True), para(BODY))

    assert [text for text, _, _ in found] == ["문서 제목"]


def test_symbol_line_with_label_and_value_in_title_box_is_not_heading() -> None:
    found = headings(
        box(
            para("임대주택 입주자 모집공고", size=20, bold=True),
            para("■ 건설위치 : 경상북도 경주시", size=13, bold=True),
        ),
        para(BODY),
        box(para("■ 공급규모 : 국민임대 120호", size=13, bold=True)),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["임대주택 입주자 모집공고"]


def test_box_with_two_lines_of_same_symbol_is_summary_box_not_title_box() -> None:
    summary = box(
        para("◈ 백신 접종자 1차 46,646명", size=16, bold=True), para("◈ 재원중 위중증 환자 1,056명", size=16, bold=True)
    )

    found = headings(para("발생 현황", size=22), summary, para(BODY), summary, para(BODY))

    assert [text for text, _, _ in found] == ["발생 현황"]


@pytest.mark.parametrize("issuer", ["관 계 부 처 합 동", "한국토지주택공사 인천지역본부", "부천시"])
def test_issuer_line_once_under_cover_title_is_not_heading(issuer: str) -> None:
    found = headings(
        para("주거복지 로드맵", size=24, bold=True),
        para("2022. 7.", size=14),
        para(issuer, size=16, bold=True),
        *[para(BODY)] * 3,
        para("1. 추진 배경", size=12, bold=True),
        para(BODY),
    )

    assert [text for text, _, _ in found] == ["주거복지 로드맵", "1. 추진 배경"]


def test_issuer_line_at_end_without_body_is_not_heading() -> None:
    found = headings(
        para("입주자 모집공고", size=20, bold=True),
        para(BODY),
        para("1. 모집 대상", size=12, bold=True),
        para(BODY),
        para("2. 신청 자격", size=12, bold=True),
        para(BODY),
        para("대구경북지역본부 경북동부권주거복지지사", size=24, bold=True),
    )

    assert "대구경북지역본부 경북동부권주거복지지사" not in [text for text, _, _ in found]


def test_tables_gathered_after_headings_without_body_stay_under_parent_heading() -> None:
    # 표를 다음 제목 문단에 고정한 문서: 「□ 국가별」「□ 지역별」 뒤에 두 표가 몰려 나온다. 표마다 어느 제목의 것인지 모른다.
    found = levels(
        para("세부통계", size=20, bold=True),
        *[para(BODY)] * 3,
        para("1. 분기별 동향", size=16),
        para("□ 업종별 동향", size=15, bold=True),
        big_table(),
        para("□ 국가별 동향", size=15, bold=True),
        para("□ 지역별 동향", size=15, bold=True),
        big_table(),
        big_table(),
        para("2. 연도별 동향", size=16),
        para("□ 업종별 동향", size=15, bold=True),
        big_table(),
        para("□ 국가별 동향", size=15, bold=True),
        big_table(),
        para("□ 지역별 동향", size=15, bold=True),
        big_table(),
    )

    # 둘째 묶음이 같은 두 줄을 같은 차례로 되풀이해도, 쪽 번호 없는 두 줄은 목차로 보지 않는다.
    assert found == [
        ("세부통계", 1),
        ("1. 분기별 동향", 2),
        ("2. 연도별 동향", 2),
        ("□ 업종별 동향", 3),
        ("□ 국가별 동향", 3),
        ("□ 지역별 동향", 3),
    ]


def test_weak_heading_whose_first_child_is_subheading_still_holds_body() -> None:
    found = levels(
        para("제안요청서", size=24, bold=True),
        para(BODY),
        para("제안사 재무 현황", size=20, bold=True),
        para("▢ 재무구조", size=14, bold=True),
        para(BODY),
        para("▢ 신용도", size=14, bold=True),
        para(BODY),
        para("사업수행 조직", size=20, bold=True),
        para("▢ 조직도", size=14, bold=True),
        para(BODY),
        para("▢ 업무분장", size=14, bold=True),
        para(BODY),
    )

    assert [text for text, _ in found] == [
        "제안요청서",
        "제안사 재무 현황",
        "▢ 재무구조",
        "▢ 신용도",
        "사업수행 조직",
        "▢ 조직도",
        "▢ 업무분장",
    ]


def test_first_heading_after_body_paragraph_is_not_document_title() -> None:
    found = headings(para(BODY), para("추진 배경", size=14), para(BODY))

    assert found == []


def test_headline_whose_last_syllables_spell_an_agency_suffix_is_document_title() -> None:
    # 공백을 뗀 글의 끝 「의요청」은 기관 끝말 「…청」과 같은 꼴이지만 마지막 어절은 「요청」이다.
    found = headings(para("취약계층 지원을 위한 민생법안 조속 심의 요청", size=16, bold=True), *[para(BODY)] * 4)

    assert [(text, level) for text, level, _ in found] == [("취약계층 지원을 위한 민생법안 조속 심의 요청", 1)]


def test_line_after_smaller_body_is_not_document_title_when_larger_attachment_sets_body_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 보도자료 본문(10pt) 뒤 상자 줄, 그 뒤 글이 더 많은 큰 글자 붙임(12pt). 문서 전체 최빈 크기는 붙임의 12pt다.
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = levels(
        *[para(BODY)] * 4,
        box(para("정책 문의 안내", size=18, bold=True)),
        box(para("붙임", size=16), para("1차관 모두발언", size=16)),
        *[para(BODY, size=12)] * 8,
    )

    assert found == [("1차관 모두발언", 1)]


def test_number_without_space_before_hangul_is_decimal_system() -> None:
    assert _system_of("1.담배판매 촉진행위 금지") == "decimal"
    assert _system_of("1.5배 증가") is None


def test_title_line_after_form_marker_line_inherits_form_system(monkeypatch: pytest.MonkeyPatch) -> None:
    # 약한 제목을 끄면 물려받은 서식 체계가 있어야(강한 제목이어야) 남는다.
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = levels(
        para("제안요청서", size=24, bold=True),
        para(BODY),
        para("4. 기술지원", size=16, bold=True),
        para(BODY),
        para("【양식 1】", size=12),
        para("제안사 재무 현황", size=20, bold=True),
        para(BODY),
    )

    assert found == [("제안요청서", 1), ("4. 기술지원", 2), ("제안사 재무 현황", 2)]


def test_title_box_right_after_separate_marker_box_inherits_attachment() -> None:
    marker = FakeNode(Kind.TEXT_BOX, [para("붙임 1", size=17)])
    title = FakeNode(Kind.TEXT_BOX, [para("응시 결격사유 관련 법령", size=17)])

    found = levels(
        para("채용 공고", size=20), para(BODY), para("9. 안내 사항", size=15), para(BODY), marker, title, para(BODY)
    )

    assert found == [("채용 공고", 1), ("9. 안내 사항", 2), ("응시 결격사유 관련 법령", 2)]


def test_weak_headings_off_keeps_strong_headings_and_repeated_symbol_lines_with_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    nodes = [
        para("문서 제목", size=20),
        para(BODY),
        para("□ 첫 주제", size=14, bold=True),
        para(BODY),
        para("1. 첫 절", size=12, bold=True),
        para(BODY),
        para("□ 둘째 주제", size=14, bold=True),
        para(BODY),
    ]

    found = headings(*nodes)

    assert [text for text, _, _ in found] == ["문서 제목", "□ 첫 주제", "1. 첫 절", "□ 둘째 주제"]


def test_repeated_symbol_lines_naming_months_with_tables_are_headings_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para(BODY, size=11),
        para("■ 3월", size=14),
        big_table(),
        para("■ 4월", size=14),
        big_table(),
        para(BODY, size=11),
    )

    assert [text for text, _, _ in found] == ["■ 3월", "■ 4월"]


def test_symbol_line_with_digits_only_is_not_heading_with_weak_headings_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para(BODY, size=11), para("■ 3", size=14), big_table(), para("■ 4", size=14), big_table(), para(BODY, size=11)
    )

    assert found == []


def test_symbol_lines_whose_body_is_masked_with_asterisks_are_headings_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para(BODY, size=15),
        para("□ 추진배경", size=17),
        para("○ ****************", size=15),
        para("□ 추진계획", size=17),
        para("○ ****************", size=15),
        para(BODY, size=15),
    )

    assert [text for text, _, _ in found] == ["□ 추진배경", "□ 추진계획"]


def test_numbered_lines_parted_only_by_a_year_line_are_empty_sections() -> None:
    found = headings(
        para(BODY),
        para("1. 사업 개요", size=14, bold=True),
        para("2026", size=10),
        para("2. 추진 내용", size=14, bold=True),
        para(BODY),
    )

    assert found == []


def test_bold_body_size_supplementary_provisions_line_is_heading_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para("구세 조례 일부개정조례안", size=16, bold=True),
        para(BODY, size=14),
        para("제8조 중 「재산분」을 「사업소분」으로 한다.", size=14),
        para("부      칙", size=14, bold=True),
        para("이 조례는 공포한 날부터 시행한다.", size=14),
    )

    assert [(text, level) for text, level, _ in found] == [("구세 조례 일부개정조례안", 1), ("부      칙", 2)]


def test_plain_body_size_supplementary_provisions_line_is_not_heading() -> None:
    found = headings(para(BODY, size=14), para("부      칙", size=14), para(BODY, size=14))

    assert found == []


def test_repeated_bold_lines_numbered_after_a_label_are_headings_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(para(BODY), para("유형 1.", bold=True), para(BODY), para("유형 2.", bold=True), para(BODY))

    assert [(text, level) for text, level, _ in found] == [("유형 1.", 1), ("유형 2.", 1)]


def test_repeated_bold_table_captions_numbered_after_a_label_are_not_headings() -> None:
    found = headings(
        para(BODY), para("표 1. 연도별 현황", bold=True), big_table(), para("표 2. 지역별 현황", bold=True)
    )

    assert found == []


def test_single_symbol_line_with_body_is_dropped_with_weak_headings_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(para(BODY), para("□ 추진 배경", size=14, bold=True), para(BODY), para(BODY))

    assert found == []


def test_repeated_symbol_lines_without_body_are_dropped_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para(BODY),
        para("□ 추진 배경", size=14, bold=True),
        para("□ 추진 계획", size=14, bold=True),
        para("□ 기대 효과", size=14, bold=True),
    )

    assert found == []


def test_repeated_unnumbered_large_lines_with_body_are_dropped_with_weak_headings_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    found = headings(
        para(BODY), para("추진 배경", size=14, bold=True), para(BODY), para("추진 계획", size=14, bold=True), para(BODY)
    )

    assert found == []


def test_weak_argument_overrides_the_module_switch_for_one_call(monkeypatch: pytest.MonkeyPatch) -> None:
    # docparse 호환 계층은 엔진 기본값(끔)을 그대로 두고 한 번의 호출에서만 약한 제목을 켠다.
    monkeypatch.setattr(look_headings_module, "WEAK_HEADINGS", False)
    section = FakeNode(
        Kind.SECTION,
        [para(BODY), para("추진 배경", size=13), para(BODY), para("추진 계획", size=13), para(BODY)],
    )

    default = look_headings([section], lambda node: node.look).headings
    weak = look_headings([section], lambda node: node.look, weak=True).headings

    assert default == []
    assert [node.look.text for node, _, _ in weak if node.look] == ["추진 배경", "추진 계획"]


def test_table_of_contents_lines_are_reported_apart_from_headings() -> None:
    toc = [para("목    차", size=20), para("제1장 총칙", bold=True), para("제2장 보칙", bold=True)]
    body = [para("제1장 총칙", bold=True), para(BODY), para("제2장 보칙", bold=True), para(BODY)]

    judged = look_headings([FakeNode(Kind.SECTION, [*toc, *body])], lambda node: node.look)

    assert [node.look.text for node in judged.toc if node.look] == ["목    차", "제1장 총칙", "제2장 보칙"]
    assert [node for node, _, _ in judged.headings] == [body[0], body[2]]
