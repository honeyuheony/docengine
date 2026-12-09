"""REQ-CMP-004: 호환 render_text·plain 청크의 표 행은 칸 앞뒤 공백을 빈칸 하나로 남긴다. markdown 청크는 그대로 걷는다.
근거와 추론 범위: docs/mission/bid13.md. 시험 글은 지은 글이다."""

from docparse.chunk.merge import chunk_document
from docparse.document import Cell, Element, ElementKind, OkfDocument, Table
from docparse.render import render_text


def edged_table() -> Element:
    cells = [Cell("구분", 0, 0), Cell("내용", 0, 1), Cell("\n① 신청 서류\n(사본 가능)\n", 1, 0), Cell("가  나", 1, 1)]
    return Element(ElementKind.TABLE, 1, table=Table(2, 2, cells))


def test_render_text_keeps_one_space_for_the_blank_edges_of_a_cell() -> None:
    assert render_text([edged_table()]).split("\n") == [
        "| 구분 | 내용 |",
        "| --- | --- |",
        "|  ① 신청 서류 (사본 가능)  | 가 나 |",
    ]


def test_plain_chunk_keeps_one_space_for_the_blank_edges_of_a_cell_like_render_text() -> None:
    (chunk,) = chunk_document(OkfDocument("a.hwp", "hwp", elements=[edged_table()]), ceiling=1177, text_style="plain")

    assert chunk.text == render_text([edged_table()])


def test_markdown_chunk_still_drops_the_blank_edges_of_a_cell() -> None:
    (chunk,) = chunk_document(OkfDocument("a.hwp", "hwp", elements=[edged_table()]))

    assert chunk.text.split("\n")[-1] == "| ① 신청 서류<br>(사본 가능) | 가 나 |"
