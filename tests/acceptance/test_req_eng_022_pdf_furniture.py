"""REQ-ENG-022의 규칙 부분: 쪽 가장자리에서 되풀이되는 글과 쪽 번호를 부수 트리로 나눈다. 모델 부분은 다루지 않는다."""

from dataclasses import replace

import pymupdf

from docengine import api
from docengine.engines.pdf import convert
from docengine.engines.pdf.furniture import split_furniture
from docengine.model import Canonical, GlyphRun, Kind, Method, Page, iter_draw_items

Line = tuple[float, float, str, float, str]


def pdf_of(*pages: list[Line]) -> bytes:
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for x, y, text, size, font in lines:
            page.insert_text((x, y), text, fontsize=size, fontname=font)
    return document.tobytes()


def body_lines(label: str) -> list[Line]:
    return [(50, 200 + 40 * row, f"{label} body line {row}", 10, "helv") for row in range(8)]


def furnished_pdf(page_count: int = 4) -> bytes:
    return pdf_of(
        *[
            [
                (50, 40, "Quarterly Report", 10, "helv"),
                *body_lines(f"page{number}"),
                (50, 760, "Example Company", 10, "helv"),
                (300, 780, f"- {number} -", 10, "helv"),
            ]
            for number in range(1, page_count + 1)
        ]
    )


def furniture_of(canonical: Canonical) -> list[tuple[Kind, str | None]]:
    return [(element.kind, element.text) for element in canonical.document.furniture]


def body_of(canonical: Canonical) -> list[str]:
    return [element.text or "" for element in canonical.document.body]


def test_req_eng_022_repeated_edges_and_page_numbers_move_to_furniture() -> None:
    canonical = convert(furnished_pdf(2)).canonical
    assert furniture_of(canonical) == [
        (Kind.HEADER, "Quarterly Report"),
        (Kind.FOOTER, "Example Company"),
        (Kind.PAGE_NUMBER, "- 1 -"),
        (Kind.HEADER, "Quarterly Report"),
        (Kind.FOOTER, "Example Company"),
        (Kind.PAGE_NUMBER, "- 2 -"),
    ]
    assert not [
        text for text in body_of(canonical) if "Quarterly" in text or "Example" in text or text.startswith("- ")
    ]
    assert len(body_of(canonical)) == 16


def test_req_eng_022_page_number_with_a_constant_offset_moves_on_few_pages() -> None:
    pages = [
        [*body_lines(f"page{number}"), *([(300, 780, str(number + 10), 10, "helv")] if number <= 2 else [])]
        for number in range(1, 11)
    ]
    assert furniture_of(convert(pdf_of(*pages)).canonical) == [(Kind.PAGE_NUMBER, "11"), (Kind.PAGE_NUMBER, "12")]


def test_req_eng_022_edge_text_on_too_few_pages_stays_in_body() -> None:
    pages = [
        [*body_lines(f"page{number}"), *([(50, 40, "Only Sometimes", 10, "helv")] if number <= 2 else [])]
        for number in range(1, 11)
    ]
    canonical = convert(pdf_of(*pages)).canonical
    assert furniture_of(canonical) == []
    assert body_of(canonical).count("Only Sometimes") == 2


def test_req_eng_022_same_edge_text_at_a_different_position_stays_in_body() -> None:
    canonical = convert(
        pdf_of(
            [(50, 30, "Moving Note", 10, "helv"), *body_lines("a")],
            [(50, 80, "Moving Note", 10, "helv"), *body_lines("b")],
        )
    ).canonical
    assert furniture_of(canonical) == []


def test_req_eng_022_repeated_text_in_the_middle_of_a_page_stays_in_body() -> None:
    canonical = convert(
        pdf_of([(50, 400, "Repeated Middle", 10, "helv")], [(50, 400, "Repeated Middle", 10, "helv")])
    ).canonical
    assert furniture_of(canonical) == []


def test_req_eng_022_large_header_is_not_a_heading_and_does_not_set_body_size() -> None:
    wordy = "Long Running Header " * 3
    pages = [
        [(50, 40, wordy, 12, "helv"), (50, 200, "Real Title", 12, "hebo"), (50, 240, "plain text", 10, "helv")]
        for _ in range(4)
    ]
    canonical = convert(pdf_of(*pages)).canonical
    assert {element.kind for element in canonical.document.furniture} == {Kind.HEADER}
    assert all(element.heading is None for element in canonical.document.furniture)
    assert [element.text for element in canonical.document.body if element.kind == Kind.HEADING] == ["Real Title"] * 4


def test_req_eng_022_one_page_lone_last_number_is_a_page_number() -> None:
    canonical = convert(pdf_of([*body_lines("only"), (300, 780, "48", 10, "helv")])).canonical
    assert furniture_of(canonical) == [(Kind.PAGE_NUMBER, "48")]


def test_req_eng_022_one_page_numbers_side_by_side_at_the_bottom_stay_in_body() -> None:
    axis = [(100 + 100 * index, 760, str(value), 10, "helv") for index, value in enumerate((0, 5, 10))]
    canonical = convert(pdf_of([*body_lines("chart"), *axis])).canonical
    assert furniture_of(canonical) == []
    assert {"0", "5", "10"} <= set(body_of(canonical))


def test_req_eng_022_one_page_edge_text_that_is_not_a_number_stays_in_body() -> None:
    canonical = convert(pdf_of([*body_lines("only"), (300, 780, "Closing note", 10, "helv")])).canonical
    assert furniture_of(canonical) == []


def test_req_eng_022_emitted_pages_keep_ids_of_furniture_elements() -> None:
    emitted: list[Page] = []
    canonical = convert(furnished_pdf(), emit_page=emitted.append).canonical
    assert tuple(emitted) == canonical.pages
    furniture_ids = {element.id for element in canonical.document.furniture}
    run_elements = {
        item.element for page in emitted for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)
    }
    assert furniture_ids
    assert furniture_ids <= run_elements
    assert run_elements == furniture_ids | {element.id for element in canonical.document.body}


def test_req_eng_022_furniture_is_located_but_not_found_as_body_text() -> None:
    canonical = convert(furnished_pdf()).canonical
    header = canonical.document.furniture[0]
    assert [page for page, _ in api.locate(canonical, header.id)] == [header.anchors[0].page]
    assert api.find_text(canonical, "Quarterly") == []


def test_req_eng_022_furniture_split_is_repeatable() -> None:
    data = furnished_pdf()
    first, second = convert(data).canonical, convert(data).canonical
    assert first.document == second.document
    assert first.pages == second.pages


def test_req_eng_022_elements_not_made_by_rules_stay_in_body() -> None:
    canonical = convert(furnished_pdf(2)).canonical
    pages = canonical.pages
    assert pages is not None
    elements = [
        replace(element, method=Method.OCR) for element in (*canonical.document.furniture, *canonical.document.body)
    ]
    body, furniture = split_furniture(elements, {page.page: page.height for page in pages})
    assert furniture == []
    assert len(body) == len(elements)
