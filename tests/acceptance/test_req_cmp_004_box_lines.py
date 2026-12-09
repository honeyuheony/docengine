"""REQ-CMP-004: 호환 build_document는 hwp5 본문의 1×1 상자를 펼 때 개조식 표지 줄마다 문단을 나누고 그 단계를 원문 줄 앞 공백으로 센다.
근거와 추론 범위: docs/mission/bid13.md. 시험 글은 지은 글이다."""

from test_req_cmp_004_okf_headings import hwp, paragraph
from test_req_cmp_004_unfold_tables import BOXED, OPEN, cell, info, table

from docengine.model import Element as CanonicalElement
from docengine.model import FormatCode, ListItemInfo, MarkerType
from docparse._okf import HwpSource, okf_elements
from docparse.document import Element, ElementKind
from docparse.render import render_text


def box(anchor_id: str, anchor_text: str, *lines: str | CanonicalElement) -> tuple[CanonicalElement, CanonicalElement]:
    """기준 문단과 그 뒤 형제인 1×1 상자 표(엔진처럼 id는 「기준 문단 id.c0」)."""
    table_id = f"{anchor_id}.c0"
    parts = [
        part if isinstance(part, CanonicalElement) else paragraph(f"{table_id}.p{n}", part)
        for n, part in enumerate(lines)
    ]
    return paragraph(anchor_id, anchor_text), table(table_id, 1, 1, cell(table_id, info(0, 0, BOXED), *parts))


def bullet(element_id: str, text: str) -> CanonicalElement:
    return paragraph(element_id, text, list_item=ListItemInfo(text.strip()[0], 0, MarkerType.BULLET))


#: 문서 첫 제목(개요 스타일). 제목이 없는 문서에서는 단독 번호 줄이 제목으로 올라갈 수 있어 넣는다.
TITLE = ("h0", "신청 안내")
STYLES = {TITLE[0]: "개요 1"}


def guide(fmt: FormatCode = FormatCode.HWP5):  # type: ignore[no-untyped-def]
    """안내 문장, 번호 줄 둘, 둘째 번호 줄 아래 안쪽 상자(표지 없는 줄 둘), 더 들여쓴 참고 줄을 담은 상자."""
    inner = box("q3", " ", "【찾아보는 곳】", " 〔법령〕 누리집에서 찾는다.")
    return hwp(
        *box(
            "p0",
            "  ",
            "  모든 신청인은 아래 규정을 읽고 신청한다.",
            "",
            " 1. 신청 요령",
            " 2. 서류 목록",
            *inner,
            "   ※ 규정은 바뀔 수 있다.",
        ),
        fmt=fmt,
    )


def shown(elements: list[Element]) -> list[tuple[str, str, str | None, int | None]]:
    return [(str(e.kind), e.text, e.list_marker, e.list_level) for e in elements]


def test_hwp5_box_splits_at_list_marker_lines_and_joins_unmarked_lines_to_the_item_before() -> None:
    elements = okf_elements(guide(), HwpSource({"p0.c0": "0:5"}), visible_tables=True)

    assert [(kind, text, marker) for kind, text, marker, _ in shown(elements)] == [
        ("paragraph", "모든 신청인은 아래 규정을 읽고 신청한다.", None),
        ("paragraph", "1. 신청 요령", "1."),
        ("paragraph", "2. 서류 목록\n【찾아보는 곳】\n〔법령〕 누리집에서 찾는다.", "2."),
        ("paragraph", "※ 규정은 바뀔 수 있다.", "※"),
    ]
    assert {e.source_paragraph for e in elements} == {"0:5"}


def test_box_outside_hwp5_stays_one_paragraph() -> None:
    elements = okf_elements(guide(FormatCode.HWPX), HwpSource(), visible_tables=True)

    assert [(kind, marker) for kind, _, marker, _ in shown(elements)] == [("paragraph", None)]


def test_box_lines_are_no_shallower_than_the_box_anchor_line() -> None:
    canonical = hwp(
        paragraph(*TITLE),
        paragraph("p0", "  라. 그 밖의 유의 사항"),
        bullet("p1", "   ㅇ 제출한 뒤에는 반드시 확인한다."),
        *box("p2", "     ", "* 확인하는 방법", " ① 누리집에서 확인한다.", " ② 전화로 확인한다."),
    )
    elements = okf_elements(canonical, HwpSource(styles=STYLES), visible_tables=True)

    assert [(text, level) for _, text, marker, level in shown(elements) if marker in {"*", "①", "②"}] == [
        ("* 확인하는 방법", 3),
        ("① 누리집에서 확인한다.", 3),
        ("② 전화로 확인한다.", 3),
    ]


def test_decimal_number_line_closes_the_open_list_lines() -> None:
    canonical = hwp(
        paragraph(*TITLE),
        paragraph("p0", " 타. 문의할 곳"),
        bullet("p1", "  ㅇ 담당 부서에 묻는다."),
        *box("p2", "  ", " 1. 신청 요령", "   ※ 규정은 바뀔 수 있다."),
    )
    elements = okf_elements(canonical, HwpSource(styles=STYLES), visible_tables=True)

    assert [(text, level) for _, text, marker, level in shown(elements) if marker in {"1.", "※"}] == [
        ("1. 신청 요령", 1),
        ("※ 규정은 바뀔 수 있다.", 2),
    ]


def test_render_text_indents_the_unmarked_box_lines_as_continuation_lines_of_the_item() -> None:
    elements = okf_elements(guide(), HwpSource(), visible_tables=True)

    assert render_text(elements).split("\n") == [
        "모든 신청인은 아래 규정을 읽고 신청한다.",
        "1. 신청 요령",
        "2. 서류 목록",
        "  【찾아보는 곳】",
        "  〔법령〕 누리집에서 찾는다.",
        "  ※ 규정은 바뀔 수 있다.",
    ]


def test_list_group_raising_reads_the_box_as_one_paragraph_before_it_is_split() -> None:
    body = "이 문단은 본문이며 묶음 항목에 딸린 내용이 되는 긴 글이다."
    canonical = hwp(
        paragraph("p0", "1. 사업 개요"),
        paragraph("p1", body),
        *box("p2", "", "1. 신청 요령", "2. 서류 목록"),
        paragraph("p3", body),
        paragraph("p4", "2. 추진 내용"),
        paragraph("p5", body),
    )
    elements = okf_elements(canonical, HwpSource(), visible_tables=True)

    assert [(e.text, e.level) for e in elements if e.kind == ElementKind.HEADING] == [
        ("1. 사업 개요", 1),
        ("2. 추진 내용", 1),
    ]
    assert [(e.text, e.list_marker) for e in elements if e.text in {"1. 신청 요령", "2. 서류 목록"}] == [
        ("1. 신청 요령", "1."),
        ("2. 서류 목록", "2."),
    ]


def test_body_list_line_after_a_box_keeps_the_level_it_had_before_the_box() -> None:
    canonical = hwp(
        paragraph(*TITLE),
        bullet("p0", "  ㅇ 첫째 항목은 서류를 받는 일이다."),
        *box("p1", "", "※ 받은 서류는 돌려주지 않는다."),
        bullet("p2", "  ㅇ 둘째 항목은 서류를 살피는 일이다."),
    )
    elements = okf_elements(canonical, HwpSource(styles=STYLES), visible_tables=True)

    assert [(text, level) for _, text, marker, level in shown(elements) if marker == "ㅇ"] == [
        ("ㅇ 첫째 항목은 서류를 받는 일이다.", 1),
        ("ㅇ 둘째 항목은 서류를 살피는 일이다.", 1),
    ]


def test_decimal_number_line_in_the_body_does_not_close_the_open_list_lines() -> None:
    canonical = hwp(
        paragraph(*TITLE),
        bullet("p0", "ㅇ 신청 방법"),
        paragraph("p1", "  1. 누리집으로 낸다."),
        bullet("p2", "    - 첨부 파일은 하나로 묶는다."),
    )
    elements = okf_elements(canonical, HwpSource(styles=STYLES), visible_tables=True)

    assert [(text, level) for _, text, marker, level in shown(elements) if marker == "-"] == [
        ("- 첨부 파일은 하나로 묶는다.", 3)
    ]


def test_one_by_one_piece_of_a_multi_row_one_column_table_stays_one_paragraph() -> None:
    t = "p0.c0"
    canonical = hwp(
        paragraph(*TITLE),
        paragraph("p0", ""),
        table(
            t,
            3,
            1,
            cell(
                t,
                info(0, 0, BOXED),
                paragraph(f"{t}.p0", "ㅇ 서류를 받는다."),
                paragraph(f"{t}.p1", "ㅇ 서류를 살핀다."),
            ),
            cell(t, info(1, 0, OPEN), paragraph(f"{t}.p2", "가운데 행은 선이 없다.")),
            cell(t, info(2, 0, BOXED), paragraph(f"{t}.p3", "1. 신청 요령"), paragraph(f"{t}.p4", "2. 서류 목록")),
        ),
    )
    elements = okf_elements(canonical, HwpSource({t: "0:5"}, styles=STYLES), visible_tables=True)

    assert [(e.text, e.list_marker) for e in elements if e.source_paragraph in {"0:5:0", "0:5:2"}] == [
        ("ㅇ 서류를 받는다.\nㅇ 서류를 살핀다.", None),
        ("1. 신청 요령\n2. 서류 목록", None),
    ]
