"""REQ-ENG-022·023의 규칙 부분: 글자 위치와 크기로 읽는 차례·문단·제목을 정한다. 모델 부분은 다루지 않는다."""

import pymupdf

from docengine import api
from docengine.engines.pdf import convert
from docengine.engines.pdf.structure import LineLayout, group_paragraphs, reading_order
from docengine.model import Canonical, Element, GlyphRun, HeadingSource, Kind, Page, iter_draw_items


def pdf_of(*pages: list[tuple[float, float, str, float, str]]) -> bytes:
    document = pymupdf.open()
    for lines in pages:
        page = document.new_page(width=600, height=800)
        for x, y, text, size, font in lines:
            page.insert_text((x, y), text, fontsize=size, fontname=font)
    return document.tobytes()


def column(x: float, label: str, count: int = 8) -> list[tuple[float, float, str, float, str]]:
    return [(x, 100 + 14 * row, f"{label} line {row}", 10, "helv") for row in range(count)]


def report_pdf() -> bytes:
    title = (50, 50, "Annual Report", 20, "hebo")
    section = (50, 80, "Scope of Work", 14, "hebo")
    run_in = (50, 230, "Bold Note", 10, "hebo")
    number = (300, 400, "12", 20, "helv")
    return pdf_of([title, section, *column(50, "first"), run_in, number])


def body_of(canonical: Canonical) -> list[str]:
    return [element.text or "" for element in canonical.document.body]


def test_req_eng_022_two_columns_read_left_column_before_right() -> None:
    texts = body_of(convert(pdf_of([*column(50, "left"), *column(320, "right")])).canonical)
    assert texts == [
        " ".join(f"left line {row}" for row in range(8)),
        " ".join(f"right line {row}" for row in range(8)),
    ]


def test_req_eng_022_columns_with_a_gutter_narrower_than_the_text_size_read_one_after_the_other() -> None:
    left_text = "left column words"
    gutter = 9.0
    right_x = 50 + pymupdf.get_text_length(left_text, fontname="helv", fontsize=10) + gutter
    lines = [(50, 100 + 14 * row, left_text, 10, "helv") for row in range(8)]
    lines += [(right_x, 100 + 14 * row, "right column words", 10, "helv") for row in range(8)]
    texts = body_of(convert(pdf_of(lines)).canonical)
    assert texts == [" ".join([left_text] * 8), " ".join(["right column words"] * 8)]


def test_req_eng_022_block_above_columns_comes_first() -> None:
    wide = (50, 60, "A heading line that spans both of the columns on the page", 10, "helv")
    texts = body_of(convert(pdf_of([*column(320, "right"), *column(50, "left"), wide])).canonical)
    assert texts[0].startswith("A heading line")
    assert texts[1].startswith("left line 0")
    assert texts[2].startswith("right line 0")


def _paragraph_lines(
    x: float, y: float, label: str, count: int, size: float = 10
) -> list[tuple[float, float, str, float, str]]:
    return [(x, y + (size + 4) * row, f"{label} line {row}", size, "helv") for row in range(count)]


def _paragraph_text(label: str, count: int) -> str:
    return " ".join(f"{label} line {row}" for row in range(count))


def _two_columns_with_paragraph_gaps_at_the_same_height() -> list[tuple[float, float, str, float, str]]:
    return [
        *_paragraph_lines(50, 100, "left first", 6),
        *_paragraph_lines(50, 200, "left second", 6),
        *_paragraph_lines(320, 100, "right first", 6),
        *_paragraph_lines(320, 200, "right second", 6),
    ]


def test_req_eng_022_text_columns_whose_paragraph_gaps_line_up_are_read_one_after_the_other() -> None:
    texts = body_of(convert(pdf_of(_two_columns_with_paragraph_gaps_at_the_same_height())).canonical)
    assert texts == [
        _paragraph_text(label, 6) for label in ("left first", "left second", "right first", "right second")
    ]


def test_req_eng_022_text_columns_above_lines_that_span_the_page_are_read_one_after_the_other() -> None:
    wide = "two lines under the columns that run across the whole width of this page"
    spanning = [(50, 320 + 14 * row, wide, 10, "helv") for row in range(2)]
    texts = body_of(convert(pdf_of([*_two_columns_with_paragraph_gaps_at_the_same_height(), *spanning])).canonical)
    labels = ("left first", "left second", "right first", "right second")
    assert texts == [*(_paragraph_text(label, 6) for label in labels), " ".join([wide] * 2)]


def test_req_eng_022_three_text_columns_with_one_short_column_are_read_one_after_the_other() -> None:
    lines = [
        *_paragraph_lines(50, 100, "left first", 6),
        *_paragraph_lines(50, 200, "left second", 6),
        *_paragraph_lines(230, 100, "mid first", 2),
        *_paragraph_lines(230, 200, "mid second", 1),
        *_paragraph_lines(410, 100, "right first", 6),
        *_paragraph_lines(410, 200, "right second", 6),
    ]
    texts = body_of(convert(pdf_of(lines)).canonical)
    assert texts == [
        _paragraph_text("left first", 6),
        _paragraph_text("left second", 6),
        _paragraph_text("mid first", 2),
        _paragraph_text("mid second", 1),
        _paragraph_text("right first", 6),
        _paragraph_text("right second", 6),
    ]


def test_req_eng_022_one_line_header_above_text_columns_is_read_before_both_columns() -> None:
    header = [(50, 40, "18", 10, "helv"), (360, 40, "ALMANAC", 10, "helv")]
    texts = body_of(convert(pdf_of([*header, *_two_columns_with_paragraph_gaps_at_the_same_height()])).canonical)
    assert texts[:3] == ["18", "ALMANAC", _paragraph_text("left first", 6)]


def test_req_eng_022_rows_of_labels_and_values_are_read_row_by_row() -> None:
    rows = [
        line
        for row, (label, value) in enumerate((("Colour", "Blue"), ("Shape", "Round"), ("Weight", "Light")))
        for line in ((50, 100 + 30 * row, label, 10, "helv"), (320, 100 + 30 * row, value, 10, "helv"))
    ]
    assert body_of(convert(pdf_of(rows)).canonical) == ["Colour", "Blue", "Shape", "Round", "Weight", "Light"]


def test_req_eng_022_rows_of_two_line_cells_are_read_row_by_row() -> None:
    rows = [
        line
        for row, (label, value) in enumerate((("Colour", "Blue"), ("Shape", "Round"), ("Weight", "Light")))
        for line in (
            *_paragraph_lines(50, 100 + 50 * row, label, 2),
            *_paragraph_lines(320, 100 + 50 * row, value, 2),
        )
    ]
    texts = body_of(convert(pdf_of(rows)).canonical)
    assert texts == [
        _paragraph_text(cell, 2)
        for label, value in (("Colour", "Blue"), ("Shape", "Round"), ("Weight", "Light"))
        for cell in (label, value)
    ]


def test_req_eng_022_wide_column_beside_a_narrow_one_keeps_reading_block_by_block() -> None:
    wide = "a wide line of the main text that runs across most of the page"
    lines = [
        *[(50, 100 + 14 * row, wide, 10, "helv") for row in range(6)],
        *[(50, 200 + 14 * row, wide, 10, "helv") for row in range(6)],
        *_paragraph_lines(480, 100, "aside one", 6),
        *_paragraph_lines(480, 200, "aside two", 6),
    ]
    texts = body_of(convert(pdf_of(lines)).canonical)
    assert texts == [
        " ".join([wide] * 6),
        _paragraph_text("aside one", 6),
        " ".join([wide] * 6),
        _paragraph_text("aside two", 6),
    ]


def _columns_with_text_below(below_size: float, body_lines: int = 4) -> list[tuple[float, float, str, float, str]]:
    """두 단의 본문 아래 작은 글을 서로 다른 높이에서 시작하게 둔다. 두 단에 걸친 가로 틈이 없다."""
    return [
        *_paragraph_lines(50, 100, "left body", body_lines),
        *_paragraph_lines(50, 104 + 14 * body_lines, "left note", 3, below_size),
        *_paragraph_lines(320, 100, "right body", body_lines + 2),
        *_paragraph_lines(320, 132 + 14 * body_lines, "right note", 3, below_size),
    ]


def test_req_eng_022_footnotes_under_two_columns_are_read_after_both_columns() -> None:
    texts = body_of(convert(pdf_of(_columns_with_text_below(8))).canonical)
    assert texts == [
        _paragraph_text("left body", 4),
        _paragraph_text("right body", 6),
        _paragraph_text("left note", 3),
        _paragraph_text("right note", 3),
    ]


def test_req_eng_022_text_a_little_smaller_under_a_column_stays_in_its_column() -> None:
    texts = body_of(convert(pdf_of(_columns_with_text_below(9.5))).canonical)
    assert texts[:2] == [_paragraph_text("left body", 4), _paragraph_text("left note", 3)]


def test_req_eng_022_small_text_under_a_two_line_heading_in_a_column_stays_in_its_column() -> None:
    texts = body_of(convert(pdf_of(_columns_with_text_below(8, body_lines=2))).canonical)
    assert texts[:2] == [_paragraph_text("left body", 2), _paragraph_text("left note", 3)]


def _contents_lines(entries: list[tuple[str, str]]) -> list[tuple[float, float, str, float, str]]:
    """항목 줄마다 오른쪽 끝에 쪽 번호를 둔다. 쪽 번호가 빈 문자열이면 앞 항목이 넘어온 줄이다."""
    lines = []
    for row, (entry, page_number) in enumerate(entries):
        lines.append((50, 100 + 14 * row, entry, 10, "helv"))
        if page_number:
            lines.append((500, 100 + 14 * row, page_number, 10, "helv"))
    return lines


def test_req_eng_022_page_numbers_in_a_column_of_their_own_are_read_after_their_entries() -> None:
    entries = [("1. Planting the Orchard", "7"), ("2. Pruning in Late Winter", "12"), ("3. Storing the Crop", "xxiv")]
    texts = body_of(convert(pdf_of(_contents_lines(entries))).canonical)
    assert texts == [text for entry in entries for text in entry]


def test_req_eng_022_contents_entry_that_wraps_under_its_page_number_stays_one_paragraph() -> None:
    entries = [("Soil Testing, Drainage Plans and Seasonal", "20"), ("Mulching", ""), ("Frost Protection", "25")]
    texts = body_of(convert(pdf_of(_contents_lines(entries))).canonical)
    assert texts == ["Soil Testing, Drainage Plans and Seasonal Mulching", "20", "Frost Protection", "25"]


def test_req_eng_022_column_of_words_beside_the_entries_is_still_read_as_a_column() -> None:
    entries = [
        ("1. Planting the Orchard", "two leaves"),
        ("2. Pruning in Late Winter", "four leaves"),
        ("3. Storing", "six leaves"),
    ]
    texts = body_of(convert(pdf_of(_contents_lines(entries))).canonical)
    assert texts == [" ".join(entry for entry, _ in entries), " ".join(note for _, note in entries)]


def test_req_eng_022_lines_join_and_a_wide_gap_starts_a_new_paragraph() -> None:
    lines = [(50, 100, "one", 10, "helv"), (50, 113, "two", 10, "helv"), (50, 160, "three", 10, "helv")]
    assert body_of(convert(pdf_of(lines)).canonical) == ["one two", "three"]


def test_req_eng_022_different_size_does_not_join() -> None:
    lines = [(50, 100, "small", 10, "helv"), (50, 113, "large", 11, "helv")]
    assert body_of(convert(pdf_of(lines)).canonical) == ["small", "large"]


def test_req_eng_022_paragraph_keeps_glyph_map_and_a_box_per_line() -> None:
    canonical = convert(
        pdf_of([(50, 100, "first words end", 10, "helv"), (50, 113, "second words go", 10, "helv")])
    ).canonical
    element = canonical.document.body[0]
    assert len(element.anchors[0].boxes) == 2
    assert element.text is not None
    uncovered = set(range(len(element.text)))
    for entry in element.glyph_map:
        uncovered -= set(range(entry.start, entry.end))
    assert [element.text[index] for index in uncovered] == [" "]


def test_req_eng_022_find_and_locate_return_one_element_and_a_box_per_line() -> None:
    canonical = convert(
        pdf_of([(50, 100, "first words end", 10, "helv"), (50, 113, "second words go", 10, "helv")])
    ).canonical
    spans = api.find_text(canonical, "words end second")
    assert len(spans) == 1
    assert len(api.locate(canonical, *spans[0])) == 2


def test_req_eng_022_find_keeps_separate_occurrences_in_one_element() -> None:
    canonical = convert(pdf_of([(50, 100, "red fox and red fox", 10, "helv")])).canonical
    assert [(start, end) for _, start, end in api.find_text(canonical, "red fox")] == [(0, 7), (12, 19)]


def test_req_eng_022_conversion_is_repeatable() -> None:
    data = pdf_of([*column(50, "left"), *column(320, "right")])
    first, second = convert(data).canonical, convert(data).canonical
    assert first.document == second.document
    assert first.pages == second.pages


def test_req_eng_022_glyph_runs_keep_drawing_order_of_the_page() -> None:
    data = pdf_of([*column(320, "right"), *column(50, "left")])
    pages = convert(data).canonical.pages
    assert pages is not None
    runs = [item for item in iter_draw_items(pages[0].items) if isinstance(item, GlyphRun)]
    assert runs[0].text == "right line 0"
    assert [run.id for run in runs] == [f"pg1.d{index}" for index in range(len(runs))]


def test_req_eng_022_emitted_page_ids_match_the_final_document() -> None:
    data = pdf_of([*column(50, "body"), (50, 50, "Early Title", 20, "hebo")], column(50, "next"))
    emitted: list[Page] = []
    canonical = convert(data, emit_page=emitted.append).canonical
    assert canonical.document.body[0].kind == Kind.HEADING
    assert tuple(emitted) == canonical.pages
    body_ids = {element.id for element in canonical.document.body}
    assert {
        item.element for page in emitted for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)
    } == body_ids


def test_req_eng_022_rotated_line_stays_its_own_paragraph() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for row in range(3):
        page.insert_text((50, 100 + 13 * row), f"body {row}", fontsize=10)
    page.insert_text((80, 200), "margin", fontsize=10, rotate=90)
    texts = body_of(convert(document.tobytes()).canonical)
    assert "margin" in texts
    assert "body 0 body 1 body 2" in texts


def test_req_eng_022_many_lines_on_a_page_order_quickly() -> None:
    lines = [LineLayout((0.0, row * 12.0, 100.0, row * 12.0 + 10.0), 10.0, False) for row in range(20000)]
    assert reading_order(lines) == list(range(20000))
    assert group_paragraphs(lines) == [list(range(20000))]


def test_req_eng_022_raised_mark_at_the_end_of_a_line_is_read_after_the_line() -> None:
    line = LineLayout((40.0, 80.0, 120.0, 94.0), 14.0, False)
    mark = LineLayout((123.0, 76.0, 128.0, 85.0), 8.0, False)
    assert reading_order([mark, line]) == [1, 0]


def test_req_eng_022_footnote_mark_after_a_heading_follows_the_heading_in_the_body() -> None:
    end = 50 + pymupdf.get_text_length("Seed Saving", fontname="helv", fontsize=14)
    lines = [
        (50, 100, "Seed Saving", 14, "helv"),
        (end + 1, 94, "2", 8, "helv"),
        *[(50, 140 + 14 * row, "ordinary words of the sheet carry on below", 10, "helv") for row in range(6)],
    ]
    assert body_of(convert(pdf_of(lines)).canonical)[:2] == ["Seed Saving", "2"]


def test_req_eng_022_lines_beside_a_tall_initial_letter_keep_their_order() -> None:
    initial = LineLayout((50.0, 100.0, 80.0, 150.0), 40.0, False)
    beside = [LineLayout((85.0, 100.0 + 14 * row, 300.0, 112.0 + 14 * row), 12.0, False) for row in range(3)]
    below = LineLayout((50.0, 142.0, 300.0, 154.0), 12.0, False)
    assert reading_order([initial, *beside, below]) == [0, 1, 2, 3, 4]


def test_req_eng_023_size_ranks_headings_over_the_whole_document() -> None:
    body = {element.text: element for element in convert(report_pdf()).canonical.document.body}
    assert body["Annual Report"].kind == Kind.HEADING
    assert body["Annual Report"].heading is not None
    assert body["Annual Report"].heading.level == 1
    assert body["Annual Report"].heading.source == HeadingSource.FONT_EMPHASIS
    assert body["Scope of Work"].heading is not None
    assert body["Scope of Work"].heading.level == 2
    assert body["Bold Note"].heading is not None
    assert body["Bold Note"].heading.level == 3


def test_req_eng_023_large_number_and_body_text_are_not_headings() -> None:
    body = {element.text: element for element in convert(report_pdf()).canonical.document.body}
    assert body["12"].kind == Kind.PARAGRAPH
    assert body["12"].heading is None
    plain = [text for text in body if text.startswith("first line")]
    assert plain
    assert body[plain[0]].heading is None


def test_req_eng_023_level_stays_at_six_with_many_sizes() -> None:
    sizes = [(50, 40 + 60 * order, f"Title {order}", 40 - 3 * order, "helv") for order in range(8)]
    lines = [*sizes, *[(50, 560 + 14 * row, "plain body text of the document " * 2, 10, "helv") for row in range(10)]]
    levels = [e.heading.level for e in convert(pdf_of(lines)).canonical.document.body if e.heading]
    assert levels == [1, 2, 3, 4, 5, 6, 6, 6]


def _page_with_a_table(outside: list[tuple[float, float, str, float]], cell_text: str) -> list[Element]:
    """3×3 표(칸 글 10pt)와 표 밖 (x, y, 글, 크기) 줄이 있는 쪽의 본문 요소."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for x, y, text, size in outside:
        page.insert_text((x, y), text, fontsize=size)
    for y in (100, 130, 160, 190):
        page.draw_line((100, y), (460, y))
    for x in (100, 220, 340, 460):
        page.draw_line((x, 100), (x, 190))
    for row in range(3):
        for col in range(3):
            page.insert_text((105 + 120 * col, 120 + 30 * row), f"{cell_text} {row}{col}", fontsize=10)
    return list(convert(document.tobytes()).canonical.document.body)


def test_req_eng_022_title_above_a_table_holding_nearly_all_of_the_page_text_is_a_heading() -> None:
    body = _page_with_a_table([(100, 60, "Harvest Totals", 20)], "sample reading")
    assert [element.kind for element in body] == [Kind.HEADING, Kind.TABLE]
    assert body[0].text == "Harvest Totals"


def test_req_eng_022_body_lines_larger_than_the_text_of_a_table_beside_them_are_not_headings() -> None:
    paragraph = [(100, 230 + 16 * row, "ordinary prose printed bigger here", 12) for row in range(3)]
    body = _page_with_a_table([*paragraph, (100, 300, "More prose follows", 12)], "sample reading")
    assert [element.text for element in body if element.heading] == []


def _headings_of(*lines: tuple[float, str, float, str]) -> list[str]:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for row in range(12):
        page.insert_text(
            (50, 500 + row * 14),
            "plain body text that sets the body size of this page here",
            fontsize=10,
            fontname="helv",
        )
    for y, text, size, font in lines:
        page.insert_text((50, y), text, fontsize=size, fontname=font)
    body = convert(document.tobytes()).canonical.document.body
    return [element.text or "" for element in body if element.heading]


def test_req_eng_022_figure_and_table_captions_are_not_headings() -> None:
    assert (
        _headings_of((100, "Figure 2.1: Surveyed firms", 10, "hebo"), (200, "Table: accredited observers", 12, "helv"))
        == []
    )


def test_req_eng_022_diagram_caption_is_not_a_heading() -> None:
    assert _headings_of((100, "Diagram 2", 10, "hebo"), (200, "Diagrams Explained", 12, "helv")) == [
        "Diagrams Explained"
    ]


def _page_headings(*lines: tuple[float, float, str, float, str]) -> list[str]:
    """본문 크기를 정하는 10pt 본문 줄 12개 위에 (x, y, 글, 크기, 글꼴) 줄을 더한 쪽의 제목을 돌려준다."""
    body = [
        (50, 500 + row * 14, "plain body text that sets the body size of this page here", 10, "helv")
        for row in range(12)
    ]
    canonical = convert(pdf_of([*body, *lines])).canonical
    return [element.text or "" for element in canonical.document.body if element.heading]


def test_req_eng_022_bold_title_beside_a_diagram_label_is_part_of_the_caption() -> None:
    lines = [
        (60, 105, "Diagram 2", 10, "hebo"),
        (120, 100, "Participation of Institutions in the Meeting of", 10, "hebo"),
        (120, 113, "Indonesia 2021.", 10, "hebo"),
    ]
    assert _page_headings(*lines) == []


def test_req_eng_022_bold_line_right_under_a_table_caption_is_part_of_the_caption() -> None:
    caption = (50, 100, "Table 15.6. Observations of Returns on the Portfolio", 9, "hebo")
    assert _page_headings(caption, (120, 112, "New Investment", 10, "hebo")) == []


def test_req_eng_022_heading_a_paragraph_gap_below_a_caption_stays_a_heading() -> None:
    caption = (50, 100, "Table 15.6. Observations of Returns on the Portfolio", 9, "hebo")
    assert _page_headings(caption, (120, 130, "New Investment", 10, "hebo")) == ["New Investment"]


def test_req_eng_022_korean_captions_are_not_headings_but_words_starting_alike_are() -> None:
    lines = [(100, "그림 3 조사 대상", 12, "korea"), (200, "표준 절차", 12, "korea")]
    assert _headings_of(*lines) == ["표준 절차"]


def test_req_eng_022_lowercase_fragment_is_not_a_heading() -> None:
    assert _headings_of((100, "below the line graph", 12, "helv"), (200, "Real Heading", 12, "helv")) == [
        "Real Heading"
    ]


def _line_with_a_footnote_mark(rest_gap: float) -> list[tuple[float, float, str, float, str]]:
    """「Review Figure 2.10」 끝에 위첨자 각주 번호를 달고 rest_gap만큼 띄워 소문자로 이어지는 글을 둔다."""
    end = 50 + pymupdf.get_text_length("Review Figure 2.10", fontname="helv", fontsize=12)
    return [
        (50, 100, "Review Figure 2.10", 12, "helv"),
        (end, 95, "23", 8, "helv"),
        (end + rest_gap, 100, "below, which shows a line graph", 12, "helv"),
    ]


def test_req_eng_022_start_of_a_sentence_line_cut_by_a_footnote_mark_is_not_a_heading() -> None:
    assert _page_headings(*_line_with_a_footnote_mark(rest_gap=12)) == []


def _bold_words_after_a_raised_mark(
    gap: float, lead: str = "If the value n"
) -> list[tuple[float, float, str, float, str]]:
    """보통 글 lead 끝에 위첨자 「2」를 달고 gap만큼 띄워 굵은 글을 둔다."""
    end = 50 + pymupdf.get_text_length(lead, fontname="helv", fontsize=10)
    return [
        (50, 100, lead, 10, "helv"),
        (end, 95, "2", 6, "helv"),
        (end + 4 + gap, 100, "Is Odd Then", 10, "hebo"),
    ]


def test_req_eng_022_bold_words_right_after_other_text_on_the_same_line_are_not_a_heading() -> None:
    assert _page_headings(*_bold_words_after_a_raised_mark(gap=3)) == []


def test_req_eng_022_bold_heading_far_right_of_a_short_label_on_the_same_line_stays_a_heading() -> None:
    assert _page_headings(*_bold_words_after_a_raised_mark(gap=200)) == ["Is Odd Then"]


def test_req_eng_022_bold_heading_right_after_a_section_number_and_a_mark_stays_a_heading() -> None:
    assert _page_headings(*_bold_words_after_a_raised_mark(gap=3, lead="1.2")) == ["Is Odd Then"]


def test_req_eng_022_heading_with_lowercase_text_far_to_its_right_stays_a_heading() -> None:
    assert _page_headings(*_line_with_a_footnote_mark(rest_gap=200)) == ["Review Figure 2.10"]


def test_req_eng_022_block_of_bold_lines_is_not_headings() -> None:
    block = [(100 + 40 * row, f"Quoted line number {row}", 10, "hebo") for row in range(3)]
    assert _headings_of(*block) == []


def test_req_eng_022_bold_line_right_above_plain_body_lines_is_a_heading_of_its_own() -> None:
    lines = [
        (100, "4.3.2 Alignment Tuning", 10, "hebo"),
        (114, "As we utilize the method for practical tuning of the model", 10, "helv"),
        (128, "we compare several datasets in the following experiments", 10, "helv"),
    ]
    assert _headings_of(*lines) == ["4.3.2 Alignment Tuning"]


def test_req_eng_022_bold_words_at_the_start_of_a_line_do_not_split_the_paragraph() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "Run-in", fontsize=10, fontname="hebo")
    page.insert_text((90, 100), "words then plain text on the line", fontsize=10, fontname="helv")
    page.insert_text((50, 114), "and the paragraph goes on here", fontsize=10, fontname="helv")
    assert body_of(convert(document.tobytes()).canonical) == [
        "Run-in words then plain text on the line and the paragraph goes on here"
    ]


def test_req_eng_022_bold_sentence_filling_its_line_runs_on_into_the_plain_line_below() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "This notice applies only to tenants who signed", fontsize=10, fontname="hebo")
    page.insert_text((50, 114), "Before the end of the month and it is", fontsize=10, fontname="helv")
    assert body_of(convert(document.tobytes()).canonical) == [
        "This notice applies only to tenants who signed Before the end of the month and it is"
    ]


def test_req_eng_022_short_bold_line_followed_by_a_lowercase_line_stays_one_paragraph() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "All numbers comply with", fontsize=10, fontname="hebo")
    page.insert_text((50, 114), "the published guidance on customer service lines here", fontsize=10, fontname="helv")
    assert body_of(convert(document.tobytes()).canonical) == [
        "All numbers comply with the published guidance on customer service lines here"
    ]


def test_req_eng_022_bold_line_followed_by_a_partly_bold_line_stays_one_paragraph() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "Applicants must register", fontsize=10, fontname="hebo")
    page.insert_text((50, 114), "Within ten days", fontsize=10, fontname="hebo")
    page.insert_text((130, 114), "of the notice or lose the place", fontsize=10, fontname="helv")
    assert body_of(convert(document.tobytes()).canonical) == [
        "Applicants must register Within ten days of the notice or lose the place"
    ]


def _pieces_on_a_line(
    x: float, y: float, *pieces: tuple[str, float, str]
) -> list[tuple[float, float, str, float, str]]:
    """(글, 크기, 글꼴) 조각을 한 기준선에 이어 붙인 줄."""
    placed = []
    for piece, size, font in pieces:
        placed.append((x, y, piece, size, font))
        x += pymupdf.get_text_length(piece, fontname=font, fontsize=size)
    return placed


def test_req_eng_022_bold_line_above_a_plain_line_with_a_bold_word_inside_is_a_heading_of_its_own() -> None:
    lines = [
        (50, 100, "Irrigation", 10, "hebo"),
        *_pieces_on_a_line(
            50,
            114,
            ("Each plot gets a ", 10, "helv"),
            ("dark ", 10, "hebo"),
            ("stake beside its gate", 10, "helv"),
        ),
        (50, 128, "so the rows stay easy to tell apart", 10, "helv"),
    ]
    assert _page_headings(*lines) == ["Irrigation"]


def _coloured_line_above_a_bold_item(colour: tuple[float, float, float]) -> list[str]:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    item = "a. Reuse Jars."
    page.insert_text((50, 100), "Reuse", fontsize=10, fontname="hebo", color=colour)
    page.insert_text((50, 114), item, fontsize=10, fontname="hebo")
    rest = 54 + pymupdf.get_text_length(item, fontname="hebo", fontsize=10)
    page.insert_text((rest, 114), "Jars keep dry beans for many months", fontsize=10, fontname="helv")
    page.insert_text((50, 128), "when the lids are closed tight each time", fontsize=10, fontname="helv")
    return body_of(convert(document.tobytes()).canonical)


def test_req_eng_022_bold_line_in_another_colour_than_the_bold_item_below_is_a_paragraph_of_its_own() -> None:
    assert _coloured_line_above_a_bold_item((0.2, 0.6, 0.3))[0] == "Reuse"


def test_req_eng_022_bold_line_in_the_same_colour_as_the_bold_item_below_stays_in_its_paragraph() -> None:
    assert _coloured_line_above_a_bold_item((0, 0, 0))[0].startswith("Reuse a. Reuse Jars.")


_PLAIN_BELOW_CAPITALS = "Growers kept a weekly note of the yield from every plot they tended"


def test_req_eng_022_line_in_capitals_above_a_sentence_is_a_paragraph_of_its_own() -> None:
    lines = [(50, 100, "3. YIELD NOTEBOOKS", 10, "helv"), (50, 114, _PLAIN_BELOW_CAPITALS, 10, "helv")]
    assert body_of(convert(pdf_of(lines)).canonical) == ["3. YIELD NOTEBOOKS", _PLAIN_BELOW_CAPITALS]


def test_req_eng_022_line_in_capitals_inside_a_paragraph_does_not_split_it() -> None:
    lines = [
        (50, 100, "The cooperative changed its name in the autumn of that year to", 10, "helv"),
        (50, 114, "VALLEY GROWERS UNION", 10, "helv"),
        (50, 128, "After the change it grew steadily over the next few seasons", 10, "helv"),
    ]
    assert len(body_of(convert(pdf_of(lines)).canonical)) == 1


def test_req_eng_022_line_in_capitals_that_fills_its_line_runs_on_into_the_next() -> None:
    lines = [
        (50, 100, "NOTICE TO EVERY GROWER WHO RENTS A PLOT IN THE NORTH FIELD AND", 10, "helv"),
        (50, 114, "Their families who help with the harvest each year", 10, "helv"),
    ]
    assert len(body_of(convert(pdf_of(lines)).canonical)) == 1


def test_req_eng_022_short_marker_in_capitals_on_its_own_line_stays_with_the_text_below() -> None:
    lines = [
        (50, 100, "A.", 10, "helv"),
        (50, 114, "Each grower brings one basket to the shed on Monday", 10, "helv"),
        (50, 160, "XIV.", 10, "helv"),
        (50, 174, "Every plot is checked for weeds before the rain comes", 10, "helv"),
    ]
    assert body_of(convert(pdf_of(lines)).canonical) == [
        "A. Each grower brings one basket to the shed on Monday",
        "XIV. Every plot is checked for weeds before the rain comes",
    ]


def test_req_eng_022_word_of_four_capitals_above_a_sentence_is_a_paragraph_of_its_own() -> None:
    lines = [
        (50, 100, "NOTE", 10, "helv"),
        (50, 114, "Each grower brings one basket to the shed on Monday", 10, "helv"),
    ]
    assert body_of(convert(pdf_of(lines)).canonical) == ["NOTE", "Each grower brings one basket to the shed on Monday"]


def test_req_eng_022_korean_line_with_a_capital_word_runs_on_into_the_korean_line_below() -> None:
    lines = [
        (50, 100, "마을 도서관의 IT 교실", 10, "korea"),
        (50, 114, "주민 누구나 들을 수 있는 수업 일정을 오늘 알렸다", 10, "korea"),
    ]
    assert body_of(convert(pdf_of(lines)).canonical) == [
        "마을 도서관의 IT 교실 주민 누구나 들을 수 있는 수업 일정을 오늘 알렸다"
    ]


def test_req_eng_022_korean_text_with_one_capital_and_a_large_symbol_is_not_a_heading() -> None:
    fragment = _pieces_on_a_line(50, 100, ("무게는 W", 10, "korea"), ("(", 20, "helv"))
    assert _page_headings(*fragment) == []


def test_req_eng_022_heading_in_small_capitals_takes_the_size_of_its_capital_letters() -> None:
    small_capitals = _pieces_on_a_line(
        50,
        100,
        ("H", 14, "helv"),
        ("ARVEST ", 11, "helv"),
        ("N", 14, "helv"),
        ("OTES", 11, "helv"),
    )
    assert _page_headings(*small_capitals) == ["HARVEST NOTES"]


def test_req_eng_022_bold_label_ending_with_a_colon_splits_from_the_lowercase_line_below() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "This stage:", fontsize=10, fontname="hebo")
    page.insert_text((50, 114), "https://example.org/spec/v2.1/os/spec-v2.1-os.html", fontsize=10, fontname="helv")
    assert body_of(convert(document.tobytes()).canonical) == [
        "This stage:",
        "https://example.org/spec/v2.1/os/spec-v2.1-os.html",
    ]


def test_req_eng_022_bold_label_ending_with_a_colon_splits_from_the_bold_lines_below() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "As a boater:", fontsize=10, fontname="hebo")
    page.insert_text((70, 114), "Check tidal conditions beforehand", fontsize=10, fontname="hebo")
    page.insert_text((70, 128), "Stay within marked channels", fontsize=10, fontname="hebo")
    assert body_of(convert(document.tobytes()).canonical) == [
        "As a boater:",
        "Check tidal conditions beforehand Stay within marked channels",
    ]


def test_req_eng_022_lone_bold_colon_between_form_cells_does_not_split_the_bold_line_below() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((150, 100), ":", fontsize=10, fontname="hebo")
    page.insert_text((50, 112), "Evaluation item quantitative", fontsize=10, fontname="hebo")
    assert body_of(convert(document.tobytes()).canonical) == [": Evaluation item quantitative"]


def test_req_eng_022_bold_line_ending_with_a_colon_inside_a_bold_paragraph_does_not_split_it() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "Members who signed before the deadline", fontsize=10, fontname="hebo")
    page.insert_text((50, 114), "may choose one of these options:", fontsize=10, fontname="hebo")
    page.insert_text((50, 128), "Keep the current plan for the year", fontsize=10, fontname="hebo")
    assert body_of(convert(document.tobytes()).canonical) == [
        "Members who signed before the deadline may choose one of these options: Keep the current plan for the year"
    ]


def test_req_eng_022_two_separate_bold_lines_stay_headings() -> None:
    assert _headings_of((100, "First Part", 10, "hebo"), (200, "Second Part", 10, "hebo")) == [
        "First Part",
        "Second Part",
    ]


def test_req_eng_022_bold_line_written_a_rounding_step_larger_than_the_body_is_a_heading() -> None:
    assert _headings_of((100, "01 - Find Open Resources", 10.005, "hebo")) == ["01 - Find Open Resources"]


def test_req_eng_022_chapter_number_line_at_body_size_is_a_heading() -> None:
    assert _headings_of((100, "CHAPTER 1.", 10, "helv"), (130, "CALIFORNIA", 12, "hebo")) == [
        "CHAPTER 1.",
        "CALIFORNIA",
    ]


def test_req_eng_022_chapter_number_inside_a_body_line_is_not_a_heading() -> None:
    assert _headings_of((100, "Chapter 1 explains the method", 10, "helv")) == []


def test_req_eng_022_dotted_table_of_contents_line_is_not_a_heading() -> None:
    assert _headings_of((100, "Viewing prepared slides.......................32", 10, "hebo")) == []


def test_req_eng_022_table_of_contents_line_with_a_short_dot_leader_is_not_a_heading() -> None:
    assert _headings_of((100, "GENETICS AND STATISTICS . 80", 10, "hebo")) == []
    assert _headings_of((100, "Record your traits:.. 97", 10, "hebo")) == []


def test_req_eng_022_heading_ending_with_a_numbered_section_stays_a_heading() -> None:
    assert _headings_of((100, "Results of Study 2", 10, "hebo"), (200, "Results of Phase 1.2", 10, "hebo")) == [
        "Results of Study 2",
        "Results of Phase 1.2",
    ]


def test_req_eng_022_table_of_contents_entry_with_a_page_number_on_its_right_is_not_a_heading() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for row in range(12):
        page.insert_text(
            (50, 500 + row * 14),
            "plain body text that sets the body size of this page here",
            fontsize=10,
            fontname="helv",
        )
    page.insert_text((50, 60), "Contents Page Title", fontsize=16, fontname="hebo")
    for row, (entry, number) in enumerate([("Executive Summary", "4"), ("Legal Framework", "12"), ("Annex", "iv")]):
        page.insert_text((50, 100 + 14 * row), entry, fontsize=12, fontname="hebo")
        page.insert_text((400, 100 + 14 * row), number, fontsize=10, fontname="helv")
    body = convert(document.tobytes()).canonical.document.body
    assert [element.text for element in body if element.heading] == ["Contents Page Title"]


def _contents_page_headings(parts: list[str], entries_per_part: int, body_rows: int = 0) -> list[str]:
    """제목 아래에 굵은 장 줄(쪽 번호 없음)과 쪽 번호를 단 절 줄을 번갈아 두고, 그 아래에 본문 줄을 body_rows만큼 둔다."""
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 60), "Contents", fontsize=16, fontname="hebo")
    y = 100
    for part in parts:
        page.insert_text((50, y), part, fontsize=12, fontname="hebo")
        for row in range(entries_per_part):
            y += 15
            page.insert_text((50, y), f"Section {row + 1} of {part}", fontsize=10, fontname="helv")
            page.insert_text((400, y), str(y // 10), fontsize=10, fontname="helv")
        y += 30
    for row in range(body_rows):
        page.insert_text((50, y + 14 * row), "plain body text that sets the body size of this page", fontsize=10)
    body = convert(document.tobytes()).canonical.document.body
    return [element.text or "" for element in body if element.heading]


def test_req_eng_022_chapter_lines_without_page_numbers_on_a_contents_page_are_not_headings() -> None:
    assert _contents_page_headings(["Part One Overview", "Part Two Methods"], entries_per_part=3) == ["Contents"]


def test_req_eng_022_headings_beside_a_few_numbered_lines_on_a_body_page_stay_headings() -> None:
    parts = ["Part One Overview", "Part Two Methods"]
    assert _contents_page_headings(parts, entries_per_part=3, body_rows=16) == ["Contents", *parts]


def test_req_eng_022_headings_on_a_form_page_with_check_boxes_read_as_letters_stay_headings() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    y = 100
    for heading in ["Mission Type", "Technology Field"]:
        page.insert_text((50, y), heading, fontsize=12, fontname="hebo")
        for row, x in enumerate([150, 260, 370]):
            y += 15
            page.insert_text((50, y), f"Option {row + 1}", fontsize=10, fontname="helv")
            page.insert_text((x, y), "c", fontsize=10, fontname="helv")
        y += 30
    body = convert(document.tobytes()).canonical.document.body
    assert [element.text for element in body if element.heading] == ["Mission Type", "Technology Field"]


def test_req_eng_022_single_unnumbered_line_on_a_contents_page_stays_a_heading() -> None:
    assert _contents_page_headings(["Part One Overview"], entries_per_part=4) == ["Contents", "Part One Overview"]


def test_req_eng_022_heading_with_one_number_on_its_right_stays_a_heading() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for row in range(12):
        page.insert_text(
            (50, 500 + row * 14),
            "plain body text that sets the body size of this page here",
            fontsize=10,
            fontname="helv",
        )
    page.insert_text((50, 100), "Annual Results", fontsize=16, fontname="hebo")
    page.insert_text((400, 100), "2024", fontsize=10, fontname="helv")
    body = convert(document.tobytes()).canonical.document.body
    assert [element.text for element in body if element.heading] == ["Annual Results"]


def test_req_eng_022_fragment_starting_with_punctuation_is_not_a_heading() -> None:
    assert _headings_of((100, ", Chanjun Park", 12, "helv")) == []


def test_req_eng_022_bold_note_starting_with_a_footnote_mark_is_not_a_heading() -> None:
    assert _headings_of((100, "*Double these amounts for long tubes", 10, "hebo")) == []


def test_req_eng_022_mostly_numeric_text_is_not_a_heading() -> None:
    assert _headings_of((100, "0.23496 1.7", 12, "helv")) == []


def test_req_eng_022_side_by_side_labels_are_not_headings() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for row in range(12):
        page.insert_text(
            (50, 500 + row * 14),
            "plain body text that sets the body size of this page here",
            fontsize=10,
            fontname="helv",
        )
    page.insert_text((50, 100), "Service Stage", fontsize=12, fontname="helv")
    page.insert_text((300, 100), "Function Name", fontsize=12, fontname="helv")
    page.insert_text((50, 200), "Alone On Its Line", fontsize=12, fontname="helv")
    body = convert(document.tobytes()).canonical.document.body
    assert [element.text for element in body if element.heading] == ["Alone On Its Line"]


def test_req_eng_022_plain_line_slightly_larger_than_the_body_is_not_a_heading() -> None:
    assert _headings_of((100, "Office of Orchard Studies", 11.2, "helv")) == []


def test_req_eng_022_numbered_line_slightly_larger_than_the_body_stays_a_heading() -> None:
    assert _headings_of((100, "12) Seed Storage Rules", 11.2, "helv")) == ["12) Seed Storage Rules"]


def test_req_eng_022_line_in_another_typeface_slightly_larger_than_the_body_stays_a_heading() -> None:
    assert _headings_of((100, "Office of Orchard Studies", 11.2, "tiro")) == ["Office of Orchard Studies"]


def test_req_eng_022_bold_line_slightly_larger_than_the_body_stays_a_heading() -> None:
    assert _headings_of((100, "Office of Orchard Studies", 11.2, "hebo")) == ["Office of Orchard Studies"]


_LONG_LINES = ("Growers across the valley picked more apples this", "season than during the ten years before it")


def test_req_eng_022_long_plain_sentence_in_somewhat_larger_type_is_not_a_heading() -> None:
    assert len(" ".join(_LONG_LINES)) >= 80
    assert _headings_of((100, _LONG_LINES[0], 13, "helv"), (116, _LONG_LINES[1], 13, "helv")) == []


def test_req_eng_022_long_bold_line_in_somewhat_larger_type_stays_a_heading() -> None:
    assert _headings_of((100, _LONG_LINES[0], 12, "hebo"), (115, _LONG_LINES[1], 12, "hebo")) == [" ".join(_LONG_LINES)]


def test_req_eng_022_long_plain_line_in_much_larger_type_stays_a_heading() -> None:
    assert _headings_of((100, _LONG_LINES[0], 16, "helv"), (119, _LONG_LINES[1], 16, "helv")) == [" ".join(_LONG_LINES)]


def test_req_eng_022_date_alone_in_large_type_is_not_a_heading() -> None:
    dates = [(100, "March 2031", 15, "helv"), (200, "14 March 2031", 15, "helv"), (300, "Oct. 9, 2031", 15, "helv")]
    assert _headings_of(*dates) == []


def test_req_eng_022_heading_that_starts_with_a_date_stays_a_heading() -> None:
    assert _headings_of((100, "March 2031 Review", 15, "helv")) == ["March 2031 Review"]


def test_req_eng_022_word_that_starts_like_a_month_before_a_year_stays_a_heading() -> None:
    words = [(100, "Market 2031", 15, "helv"), (200, "Decision 2031", 15, "helv"), (300, "Juniors 2031", 15, "helv")]
    assert _headings_of(*words) == ["Market 2031", "Decision 2031", "Juniors 2031"]


def _row_of(
    y: float, size: float, texts: tuple[str, ...], pitch: float = 180
) -> list[tuple[float, float, str, float, str]]:
    return [(60 + pitch * column, y, text, size, "helv") for column, text in enumerate(texts)]


_COLUMN_LABELS = ("Fresh Seeds", "Rich Soil", "Clean Water")
_COLUMN_NOTES = ("note under the first", "note under the second", "note under the third")


def test_req_eng_022_large_labels_side_by_side_above_their_own_text_are_column_headings() -> None:
    lines = [*_row_of(200, 13, _COLUMN_LABELS), *_row_of(222, 10, _COLUMN_NOTES)]
    assert _page_headings(*lines) == list(_COLUMN_LABELS)


def test_req_eng_022_four_large_labels_side_by_side_are_a_table_header() -> None:
    labels = ("Plot", "Crop", "Yield", "Notes")
    notes = ("entry one", "entry two", "entry three", "entry four")
    assert _page_headings(*_row_of(200, 13, labels, pitch=130), *_row_of(222, 10, notes, pitch=130)) == []


def test_req_eng_022_larger_text_under_column_headings_is_not_a_heading() -> None:
    statements = ("Grown Nearby", "Picked By Hand", "Sold Fresh")
    assert _page_headings(*_row_of(200, 13, _COLUMN_LABELS), *_row_of(230, 18, statements)) == list(_COLUMN_LABELS)


def test_req_eng_022_larger_text_with_notes_below_under_column_headings_is_not_a_heading() -> None:
    statements = ("Grown Nearby", "Picked By Hand", "Sold Fresh")
    lines = [*_row_of(200, 13, _COLUMN_LABELS), *_row_of(230, 18, statements), *_row_of(252, 10, _COLUMN_NOTES)]
    assert _page_headings(*lines) == list(_COLUMN_LABELS)


def test_req_eng_022_second_row_of_column_headings_further_down_the_page_stays_headings() -> None:
    lower = ("Dry Beans", "Cut Flowers", "Fresh Herbs")
    lines = [
        *_row_of(100, 13, _COLUMN_LABELS),
        *[line for row in range(6) for line in _row_of(122 + 14 * row, 10, _COLUMN_NOTES)],
        *_row_of(300, 13, lower),
        *_row_of(322, 10, _COLUMN_NOTES),
    ]
    assert sorted(_page_headings(*lines)) == sorted([*_COLUMN_LABELS, *lower])


def test_req_eng_022_rows_stacked_right_under_column_headings_are_not_headings() -> None:
    lines = []
    for row in range(5):
        lines += _row_of(100 + 30 * row, 13, (f"Bed {row} North", f"Bed {row} Middle", f"Bed {row} South"))
        lines += _row_of(114 + 30 * row, 10, _COLUMN_NOTES)
    assert sorted(_page_headings(*lines)) == ["Bed 0 Middle", "Bed 0 North", "Bed 0 South"]


def test_req_eng_022_smaller_headings_under_column_headings_stay_headings() -> None:
    large, small = ("Spring", "Summer", "Autumn"), ("Early Apples", "Late Pears", "Wild Plums")
    lines = [*_row_of(200, 23, large), *_row_of(226, 13, small), *_row_of(246, 10, _COLUMN_NOTES)]
    assert sorted(_page_headings(*lines)) == sorted([*large, *small])


def test_req_eng_022_headings_of_very_different_sizes_at_the_same_height_are_not_a_row() -> None:
    label = (60, 200, "As a member:", 10, "hebo")
    banner = (300, 218, "MEADOWS", 33, "hebo")
    assert sorted(_page_headings(label, banner)) == ["As a member:", "MEADOWS"]


_KICKER = (60, 50, "Orchard Guide", 13, "helv")
_TITLE_UNDER_KICKER = (60, 76, "Caring for young fruit trees", 22, "helv")


def test_req_eng_022_small_label_right_above_the_title_at_the_top_of_a_page_is_not_a_heading() -> None:
    assert _page_headings(_KICKER, _TITLE_UNDER_KICKER) == ["Caring for young fruit trees"]


def test_req_eng_022_chapter_label_right_above_the_title_stays_a_heading() -> None:
    label = (60, 50, "Chapter Twelve", 13, "helv")
    assert _page_headings(label, _TITLE_UNDER_KICKER) == ["Chapter Twelve", "Caring for young fruit trees"]


def test_req_eng_022_small_heading_above_a_larger_one_below_other_text_stays_a_heading() -> None:
    lines = [
        (60, 40, "a plain opening remark sits up here", 10, "helv"),
        (60, 100, "Orchard Guide", 13, "helv"),
        (60, 126, "Caring for young fruit trees", 22, "helv"),
    ]
    assert _page_headings(*lines) == ["Orchard Guide", "Caring for young fruit trees"]


def test_req_eng_022_small_heading_at_the_top_with_a_larger_title_below_off_to_the_side_stays_a_heading() -> None:
    lines = [(60, 50, "Orchard Guide", 13, "helv"), (330, 76, "Young fruit trees", 22, "helv")]
    assert _page_headings(*lines) == ["Orchard Guide", "Young fruit trees"]


def _labels_down_the_page(count: int) -> list[tuple[float, float, str, float, str]]:
    return [(60, 40 + 40 * row, f"Label number {row}", 12, "hebo") for row in range(count)]


def test_req_eng_022_ten_large_labels_of_one_style_on_a_page_are_not_headings() -> None:
    assert _page_headings(*_labels_down_the_page(10)) == []


def _labels_above_a_plain_line(below: str) -> list[tuple[float, float, str, float, str]]:
    return [
        line
        for row in range(10)
        for line in ((60, 40 + 40 * row, f"Label number {row}", 12, "hebo"), (60, 53 + 40 * row, below, 10, "helv"))
    ]


def test_req_eng_022_ten_headings_of_one_style_that_each_lead_wider_body_text_stay_headings() -> None:
    lines = _labels_above_a_plain_line("ordinary words under the label that reach past it")
    assert _page_headings(*lines) == [f"Label number {row}" for row in range(10)]


def test_req_eng_022_ten_large_labels_above_a_narrower_second_line_are_not_headings() -> None:
    assert _page_headings(*_labels_above_a_plain_line("and its tail")) == []


def test_req_eng_022_nine_large_headings_of_one_style_on_a_page_stay_headings() -> None:
    assert _page_headings(*_labels_down_the_page(9)) == [f"Label number {row}" for row in range(9)]


def test_req_eng_022_large_chapter_number_right_above_its_title_is_one_heading_with_it() -> None:
    lines = [(60, 60, "3", 25, "hebo"), (60, 84, "Growing Seasons", 17, "hebo")]
    assert _page_headings(*lines) == ["3 Growing Seasons"]


def test_req_eng_022_title_set_in_two_sizes_is_one_heading() -> None:
    lines = [(60, 100, "MEADOWS", 33, "hebo"), (60, 126, "BY THE OLD MILL", 24, "hebo")]
    assert _page_headings(*lines) == ["MEADOWS BY THE OLD MILL"]


def test_req_eng_022_two_large_lines_drawn_over_each_other_are_not_one_heading() -> None:
    lines = [(60, 100, "MEADOWS", 33, "hebo"), (60, 104, "BY THE OLD", 24, "hebo")]
    assert _page_headings(*lines) == ["MEADOWS", "BY THE OLD"]


def test_req_eng_022_large_number_a_wide_gap_above_the_title_stays_apart() -> None:
    lines = [(60, 100, "2", 30, "helv"), (60, 160, "The River Path", 24, "hebo")]
    canonical = convert(
        pdf_of([*lines, *[(50, 500 + row * 14, "plain body text here", 10, "helv") for row in range(12)]])
    )
    assert body_of(canonical.canonical)[:2] == ["2", "The River Path"]


def _name_before_a_comma(gap: float) -> list[tuple[float, float, str, float, str]]:
    """굵은 이름 끝에 위 첨자 표지를 달고 gap만큼 띄워 쉼표로 시작하는 다음 이름을 둔다."""
    end = 50 + pymupdf.get_text_length("First Author", fontname="hebo", fontsize=11.5)
    return [
        (50, 100, "First Author", 11.5, "hebo"),
        (end, 95, "*", 7, "helv"),
        (end + gap, 100, ", Second Author", 11.5, "hebo"),
    ]


def test_req_eng_022_bold_name_followed_by_a_comma_on_its_line_is_not_a_heading() -> None:
    assert _page_headings(*_name_before_a_comma(gap=6)) == []


def test_req_eng_022_bold_heading_with_a_comma_far_to_its_right_stays_a_heading() -> None:
    assert _page_headings(*_name_before_a_comma(gap=200)) == ["First Author"]


def _number_above_a_title(title_y: float) -> list[str]:
    return _page_headings((200, 150, "2", 30, "helv"), (110, title_y, "The River Path", 24, "hebo"))


def test_req_eng_022_large_number_close_above_a_title_is_a_chapter_number_heading() -> None:
    assert _number_above_a_title(200) == ["2", "The River Path"]


def test_req_eng_022_large_number_far_above_a_title_is_not_a_heading() -> None:
    assert _number_above_a_title(260) == ["The River Path"]


def test_req_eng_022_section_number_and_title_with_a_wide_gap_stay_one_line() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    for row in range(12):
        page.insert_text(
            (50, 500 + row * 14),
            "plain body text that sets the body size of this page here",
            fontsize=10,
            fontname="helv",
        )
    page.insert_text((50, 100), "7", fontsize=12, fontname="helv")
    page.insert_text((80, 100), "Variants of Models", fontsize=12, fontname="helv")
    body = convert(document.tobytes()).canonical.document.body
    assert [element.text for element in body if element.heading] == ["7 Variants of Models"]


def test_req_eng_022_number_far_from_the_next_word_stays_apart() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "12", fontsize=10, fontname="helv")
    page.insert_text((300, 100), "far away", fontsize=10, fontname="helv")
    assert [element.text for element in convert(document.tobytes()).canonical.document.body] == ["12", "far away"]


def test_req_eng_022_word_with_the_same_gap_is_not_treated_as_a_section_number() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_text((50, 100), "Total", fontsize=10, fontname="helv")
    page.insert_text((105, 100), "Sum", fontsize=10, fontname="helv")
    assert [element.text for element in convert(document.tobytes()).canonical.document.body] == ["Total", "Sum"]


def _top_row_headings(beside: list[tuple[float, float, str, float, str]]) -> list[str]:
    """쪽 맨 위 행 왼쪽에 큰 글 한 줄을 두고 beside를 더한다. 본문은 그 아래 왼쪽 단에 둔다."""
    lines = [(50, 60, "Community College Name", 14, "helv"), *beside, *column(50, "body", count=12)]
    body = convert(pdf_of(lines)).canonical.document.body
    return [element.text or "" for element in body if element.heading]


def test_req_eng_022_large_line_beside_a_short_label_in_the_top_row_is_a_running_header() -> None:
    assert _top_row_headings([(450, 60, "BIO181", 12, "helv")]) == []


def test_req_eng_022_column_heading_beside_a_paragraph_in_the_top_row_stays_a_heading() -> None:
    paragraph = [(320, 57 + 14 * row, f"Right column sentence {row}", 10, "helv") for row in range(6)]
    assert _top_row_headings(paragraph) == ["Community College Name"]


def test_req_eng_022_column_heading_beside_a_lowercase_fragment_in_the_top_row_stays_a_heading() -> None:
    assert _top_row_headings([(320, 57, "and the end of a sentence.", 10, "helv")]) == ["Community College Name"]


def test_req_eng_022_heading_beside_a_body_line_in_the_top_row_below_the_top_margin_stays_a_heading() -> None:
    document = pymupdf.open()
    page = document.new_page(width=600, height=800)
    page.insert_font(fontname="kr", fontbuffer=pymupdf.Font("cjk").buffer)
    page.insert_text((56, 141), "● 본론", fontsize=13, fontname="kr")
    for row in range(10):
        text = f"본문 {row}번째 줄은 오른쪽 단에 이어지는 문장입니다."
        page.insert_text((165, 138 + 17 * row), text, fontsize=9, fontname="kr")
    body = convert(document.tobytes()).canonical.document.body
    assert [element.text for element in body if element.heading] == ["● 본론"]
