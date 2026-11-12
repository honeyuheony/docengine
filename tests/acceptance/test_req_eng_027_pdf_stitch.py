"""REQ-ENG-027의 문단 부분: 쪽 끝에서 끊긴 문단을 요소 하나로 잇고 위치 근거는 쪽마다 둔다. 표 잇기는 아직 없다."""

import pymupdf

from docengine.engines.pdf import convert
from docengine.link import locate
from docengine.model import Canonical, Element, GlyphRun, Kind, Page, invariant_problems

Line = tuple[float, float, str, float]
LEFT = 50
LONG = "this paragraph line runs across the whole width of the page without stopping here now"


def pdf_of(*pages: list[Line]) -> bytes:
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for x, y, text, size in lines:
            page.insert_text((x, y), text, fontsize=size, fontname="helv")
    return document.tobytes()


def filler(label: str, first_y: float = 200, rows: int = 2) -> list[Line]:
    return [(LEFT, first_y + 60 * row, f"{label} separate paragraph {row}.", 10) for row in range(rows)]


def ending_page(label: str) -> list[Line]:
    """마지막 문단이 문장 부호 없이 쪽 오른쪽까지 차서 끝나는 쪽."""
    return [*filler(label), (LEFT, 640, f"{label} {LONG}", 10), (LEFT, 654, f"{label} {LONG}", 10)]


def starting_page(label: str, rest: str = "and it ends on this page.") -> list[Line]:
    return [(LEFT, 100, f"{label} {LONG}", 10), (LEFT, 114, rest, 10), *filler(label, 300)]


def stitched_of(canonical: Canonical) -> list[Element]:
    return [element for element in canonical.document.body if len(element.anchors) > 1]


def test_req_eng_027_paragraph_cut_at_page_end_becomes_one_element_with_anchor_per_page() -> None:
    canonical = convert(pdf_of(ending_page("one"), starting_page("two"))).canonical

    stitched = stitched_of(canonical)
    assert len(stitched) == 1
    element = stitched[0]
    assert element.kind == Kind.PARAGRAPH
    assert element.text == f"one {LONG} one {LONG}\ntwo {LONG} and it ends on this page."
    assert [anchor.page for anchor in element.anchors] == [1, 2]
    assert invariant_problems(canonical) == []
    assert not [e for e in canonical.document.body if (e.text or "").startswith("two this")]


def test_req_eng_027_runs_and_glyphs_of_second_page_point_to_the_joined_text() -> None:
    canonical = convert(pdf_of(ending_page("one"), starting_page("two"))).canonical
    element = stitched_of(canonical)[0]
    text = element.text or ""
    second_start = text.index("two ")

    assert element.runs[-1].end == len(text)
    runs = {item.id: item for page in canonical.pages for item in page.items if isinstance(item, GlyphRun)}
    pages_of_run = {item.id: page.page for page in canonical.pages for item in page.items if isinstance(item, GlyphRun)}
    second_page_entries = [entry for entry in element.glyph_map if pages_of_run[entry.run] == 2]
    assert second_page_entries and min(entry.start for entry in second_page_entries) == second_start
    for entry in second_page_entries:
        run = runs[entry.run]
        length = entry.end - entry.start
        assert run.element == element.id
        assert run.text[entry.offset : entry.offset + length] == text[entry.start : entry.end]


def test_req_eng_027_locate_finds_text_on_each_page_of_a_joined_paragraph() -> None:
    canonical = convert(pdf_of(ending_page("one"), starting_page("two"))).canonical
    element = stitched_of(canonical)[0]
    text = element.text or ""

    first = locate(canonical, element.id, text.index("one "), text.index("one ") + 3)
    second = locate(canonical, element.id, text.index("two "), text.index("two ") + 3)
    assert {page for page, _ in first} == {1}
    assert {page for page, _ in second} == {2}


def test_req_eng_027_three_page_chain_keeps_one_element_and_three_anchors() -> None:
    middle = [(LEFT, 100, f"two {LONG}", 10), (LEFT, 114, f"two {LONG}", 10)]
    canonical = convert(pdf_of(ending_page("one"), middle, starting_page("three"))).canonical

    stitched = stitched_of(canonical)
    assert len(stitched) == 1
    assert [anchor.page for anchor in stitched[0].anchors] == [1, 2, 3]
    assert invariant_problems(canonical) == []


def test_req_eng_027_header_and_page_number_between_the_pages_stay_out_of_the_paragraph() -> None:
    def furnished(lines: list[Line], number: int) -> list[Line]:
        return [(LEFT, 40, "Quarterly Report", 10), *lines, (300, 780, f"- {number} -", 10)]

    pages = [furnished(ending_page("one"), 1), furnished(starting_page("two"), 2), furnished(filler("three"), 3)]
    canonical = convert(pdf_of(*pages)).canonical

    stitched = stitched_of(canonical)
    assert len(stitched) == 1
    assert "Quarterly" not in (stitched[0].text or "")
    assert "- 1 -" not in (stitched[0].text or "")
    assert [e.kind for e in canonical.document.furniture].count(Kind.HEADER) == 3
    assert [e.kind for e in canonical.document.furniture].count(Kind.PAGE_NUMBER) == 3


def test_req_eng_027_footnote_at_page_end_does_not_block_the_body_paragraph() -> None:
    first_page = [*ending_page("one"), (LEFT, 700, "1) a small footnote under the body", 7)]
    canonical = convert(pdf_of(first_page, starting_page("two"))).canonical

    stitched = stitched_of(canonical)
    assert len(stitched) == 1
    assert "footnote" not in (stitched[0].text or "")


def assert_not_stitched(first: list[Line], second: list[Line]) -> None:
    assert stitched_of(convert(pdf_of(first, second)).canonical) == []


def test_req_eng_027_sentence_end_does_not_join() -> None:
    first = [*filler("one"), (LEFT, 640, f"one {LONG}", 10), (LEFT, 654, f"one {LONG}.", 10)]
    assert_not_stitched(first, starting_page("two"))


def test_req_eng_027_short_last_line_does_not_join() -> None:
    first = [*filler("one"), (LEFT, 640, f"one {LONG}", 10), (LEFT, 654, "a short last line", 10)]
    assert_not_stitched(first, starting_page("two"))


def test_req_eng_027_list_marker_on_next_page_does_not_join() -> None:
    second = [(LEFT, 100, f"1. {LONG}", 10), (LEFT, 114, "and it ends on this page.", 10)]
    assert_not_stitched(ending_page("one"), second)


def test_req_eng_027_different_font_size_does_not_join() -> None:
    second = [(LEFT, 100, f"two {LONG[:50]}", 14), (LEFT, 120, "and it ends on this page.", 14)]
    assert_not_stitched(ending_page("one"), second)


def test_req_eng_027_indented_first_line_does_not_join() -> None:
    second = [(LEFT + 20, 100, f"two {LONG[:70]}", 10), (LEFT, 114, f"two {LONG}", 10)]
    assert_not_stitched(ending_page("one"), second)


def test_req_eng_027_joined_paragraph_does_not_become_a_heading() -> None:
    small_body = [
        (LEFT, 300 + 12 * row, "plain small body text sets the body size of this document here", 8) for row in range(8)
    ]
    wide = "this larger line runs to the page edge and stops"
    first = [*small_body, (LEFT, 640, f"one {wide}", 12)]
    second = [(LEFT, 100, f"two {wide}", 12), *small_body]
    canonical = convert(pdf_of(first, second)).canonical

    stitched = stitched_of(canonical)
    assert len(stitched) == 1
    assert stitched[0].kind == Kind.PARAGRAPH
    assert stitched[0].heading is None


def test_req_eng_027_emitted_pages_equal_canonical_pages() -> None:
    emitted: list[Page] = []
    canonical = convert(pdf_of(ending_page("one"), starting_page("two")), emit_page=emitted.append).canonical
    assert tuple(emitted) == canonical.pages


def test_req_eng_027_conversion_is_deterministic() -> None:
    data = pdf_of(ending_page("one"), starting_page("two"))
    assert convert(data).canonical.document == convert(data).canonical.document
