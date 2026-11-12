"""REQ-LINK-001~004: 정본만으로 locate·hit_test·find_text·locate_cell을 제공한다(REQ-LINK-006·007)."""

import os
from functools import cache
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.link import find_text, hit_test, locate, locate_cell
from docengine.model import Canonical, GlyphRun, Kind, iter_all_elements, iter_draw_items

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


@cache
def canonical() -> Canonical:
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes()).canonical


def mapped_paragraph() -> tuple[str, str]:
    for element in iter_all_elements(canonical().document):
        if element.kind is Kind.PARAGRAPH and element.glyph_map and len((element.text or "").strip()) > 6:
            return element.id, element.text or ""
    raise AssertionError("대응표가 있는 문단이 없다")


def test_req_link_001_locate_without_range_returns_anchor_boxes() -> None:
    element_id, _ = mapped_paragraph()
    element = next(e for e in iter_all_elements(canonical().document) if e.id == element_id)
    assert locate(canonical(), element_id) == [(a.page, box) for a in element.anchors for box in a.boxes]


def test_req_link_001_locate_range_covers_exactly_the_drawn_letters() -> None:
    element_id, text = mapped_paragraph()
    start = next(i for i, c in enumerate(text) if not c.isspace())
    boxes = locate(canonical(), element_id, start, start + 2)
    runs = {
        item.id: item
        for page in canonical().pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    }
    element = next(e for e in iter_all_elements(canonical().document) if e.id == element_id)
    entry = next(g for g in element.glyph_map if g.start <= start < g.end)
    run = runs[entry.run]
    x = run.x[entry.offset + start - entry.start]
    assert boxes and all(box[0] <= x + 0.01 for _, box in boxes)
    assert all(box[1] < run.baseline_y < box[3] for _, box in boxes)
    whole = locate(canonical(), element_id, 0, len(text))
    assert sum(b[2] - b[0] for _, b in boxes) < sum(b[2] - b[0] for _, b in whole)


def test_req_link_002_hit_test_at_a_letter_returns_its_element_and_range() -> None:
    element_id, text = mapped_paragraph()
    start = next(i for i, c in enumerate(text) if not c.isspace())
    page, box = locate(canonical(), element_id, start, start + 1)[0]
    centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    hits = hit_test(canonical(), page, centre)
    assert (element_id, start, start + 1) in hits


def test_req_link_003_find_text_ignores_spacing_and_width() -> None:
    element_id, text = mapped_paragraph()
    phrase = "".join(text.split())[:6]
    spaced = " ".join(phrase)
    found = find_text(canonical(), spaced)
    assert any(eid == element_id for eid, _, _ in found)
    for eid, start, end in found:
        element = next(e for e in iter_all_elements(canonical().document) if e.id == eid)
        assert "".join((element.text or "")[start:end].split()) in phrase or phrase.startswith(
            "".join((element.text or "")[start:end].split())
        )


def test_req_link_003_find_text_crosses_element_boundaries() -> None:
    texts = [
        e for e in iter_all_elements(canonical().document)
        if e.kind is Kind.PARAGRAPH and len("".join((e.text or "").split())) >= 3
    ]  # fmt: skip
    first, second = texts[0], texts[1]
    phrase = "".join((first.text or "").split())[-2:] + "".join((second.text or "").split())[:2]
    found = find_text(canonical(), phrase)
    assert {first.id, second.id} <= {eid for eid, _, _ in found}
    # 한 요소 안의 이어진 글자는 범위 하나로 묶는다.
    assert any(eid == first.id and end - start >= 2 for eid, start, end in found)
    assert any(eid == second.id and end - start >= 2 for eid, start, end in found)


def test_req_link_004_locate_cell_returns_the_cell_box_and_merged_cell_for_hidden_slot() -> None:
    tables = [e for e in iter_all_elements(canonical().document) if e.kind is Kind.TABLE]
    merged = next(
        (t, c)
        for t in tables
        for c in t.children
        if c.cell is not None and (c.cell.row_span > 1 or c.cell.col_span > 1)
    )
    table, cell = merged
    assert cell.cell is not None
    expected = [(a.page, box) for a in cell.anchors for box in a.boxes]
    assert locate_cell(canonical(), table.id, cell.cell.row, cell.cell.col) == expected
    hidden_row = cell.cell.row + cell.cell.row_span - 1
    hidden_col = cell.cell.col + cell.cell.col_span - 1
    assert locate_cell(canonical(), table.id, hidden_row, hidden_col) == expected
