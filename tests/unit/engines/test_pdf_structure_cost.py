"""REQ-ENG-022의 제목·읽는 차례 규칙이 신뢰할 수 없는 큰 입력에서도 줄 수에 거의 비례해 끝나는지 본다.

문턱은 개발 기계 측정값(0.07~0.15초)의 7배 이상이다. 탐색 상한이나 이분 탐색을 없앤 코드는 같은 입력에서 2.2~4.7초가 걸린다.
"""

import time

from docengine.engines.pdf.structure import (
    LineLayout,
    _ids_continued_by_a_comma,
    _side_by_side_ids_on_drawn_pages,
    reading_order,
)
from docengine.model import Anchor, Box, Element, Kind, Method, TextRun


def _paragraph(element_id: str, box: Box, text: str, size: float, bold: bool = False) -> Element:
    run = TextRun(0, len(text), bold, False, False, False, "#000000", "Helvetica", size)
    return Element(
        id=element_id,
        kind=Kind.PARAGRAPH,
        source_address=element_id,
        method=Method.RULE,
        anchors=(Anchor(1, (box,)),),
        text=text,
        runs=(run,),
    )


def _seconds(call) -> float:
    started = time.monotonic()
    call()
    return time.monotonic() - started


def test_req_eng_022_text_columns_across_thousands_of_blocks_are_ordered_quickly() -> None:
    lines = [
        LineLayout((x, 100.0 + 50 * block + 7 * row, x + 200.0, 105.0 + 50 * block + 7 * row), 5.0, False)
        for block in range(2000)
        for x in (50.0, 300.0)
        for row in range(5)
    ]
    order: list[int] = []
    assert _seconds(lambda: order.extend(reading_order(lines))) < 2.0
    left = [index for index in range(len(lines)) if lines[index].box[0] == 50.0]
    assert order[: len(left)] == left


def test_req_eng_022_thousands_of_pieces_on_one_line_are_ordered_quickly() -> None:
    lines = [LineLayout((float(x), 100.0 - x % 2, x + 0.9, 110.0 - x % 2), 10.0, False) for x in range(20000)]
    order: list[int] = []
    assert _seconds(lambda: order.extend(reading_order(lines))) < 2.0
    assert order == list(range(20000))


def _rows_of_two_tall_labels(rows: int) -> tuple[list[Element], dict[str, float]]:
    """행마다 키 큰 이름표 둘을 가로로 어긋나게 둔다. 아래 모든 행이 「가까운 아래」에 들고 가로로는 겹치지 않아, 상한이 없으면 끝까지 찾는다."""
    elements = []
    for row in range(rows):
        for column in range(2):
            left = 30.0 * row + 12.0 * column
            box = (left, 4.0 * row, left + 10.0, 4.0 * row + 12000.0)
            elements.append(_paragraph(f"label-{row}-{column}", box, "Label", 13.0))
    return elements, {element.id: 13.0 for element in elements}


def test_req_eng_022_column_heading_search_looks_at_a_bounded_number_of_boxes_below() -> None:
    elements, enlarged = _rows_of_two_tall_labels(8000)
    excluded: set[str] = set()
    seconds = _seconds(lambda: excluded.update(_side_by_side_ids_on_drawn_pages(elements, enlarged, set(), 10.0)))
    assert seconds < 1.0
    assert len(excluded) == len(elements)


def test_req_eng_022_comma_continuation_search_looks_at_a_bounded_number_of_boxes() -> None:
    names = [
        _paragraph(f"name-{n}", (10.0 * n, 100.0, 10.0 * n + 4.0, 110.0), "Name", 12.0, bold=True) for n in range(6000)
    ]
    commas = [_paragraph(f"comma-{n}", (90000.0 + n, 100.0, 90000.5 + n, 110.0), ", x", 12.0) for n in range(6000)]
    found: set[str] = set()
    seconds = _seconds(lambda: found.update(_ids_continued_by_a_comma([*names, *commas], {e.id for e in names})))
    assert seconds < 1.0
    assert found == set()
