"""REQ-MOD-023: 그려지는 요소는 위치 근거를 가진다. 여러 쪽에 걸치면 쪽마다 상자를 두고, 쪽 모델이 없는 보기는 시트·블록을 쓴다."""

import os
from functools import cache
from pathlib import Path

import pytest

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import Conversion, convert
from docengine.model import DECORATION, Canonical, Element, iter_all_elements, iter_draw_items

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
SAMPLES = [
    "oss/rhwp/143E433F503322BD33.hwp",
    "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp",
    "oss/rhwp/group-drawing-02.hwp",
    "oss/rhwp/hwpctl_API_v2.4.hwp",
    "oss/hwplib/sample_hwp__setting-fields.hwp",
]


@cache
def converted(relative: str) -> Conversion:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def drawn_pages(canonical: Canonical) -> dict[str, set[int]]:
    pages: dict[str, set[int]] = {}
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            owner = getattr(item, "element", None)
            if owner not in (None, DECORATION):
                pages.setdefault(owner, set()).add(page.page)
    return pages


def elements_of(canonical: Canonical) -> dict[str, Element]:
    return {e.id: e for e in iter_all_elements(canonical.document)}


@pytest.mark.parametrize("relative", SAMPLES)
def test_req_mod_023_every_drawn_element_has_boxes_on_every_drawn_page(relative: str) -> None:
    canonical = converted(relative).canonical
    elements = elements_of(canonical)
    drawn = drawn_pages(canonical)
    assert drawn
    missing = []
    for element_id, pages in drawn.items():
        element = elements[element_id]
        anchored = {a.page for a in element.anchors if a.boxes}
        if not element.hidden and pages - anchored:
            missing.append((element_id, element.kind.value, sorted(pages - anchored)))
    assert missing == []


@pytest.mark.parametrize("relative", SAMPLES)
def test_req_mod_023_boxes_are_ordered_pt_boxes_on_existing_pages(relative: str) -> None:
    canonical = converted(relative).canonical
    numbers = {p.page for p in canonical.pages or ()}
    wrong = [
        (element.id, anchor.page, box)
        for element in iter_all_elements(canonical.document)
        for anchor in element.anchors
        for box in anchor.boxes
        if anchor.page not in numbers or box[2] < box[0] or box[3] < box[1]
    ]
    assert wrong == []


def test_req_mod_023_csv_without_pages_uses_sheet_and_cell_range() -> None:
    canonical = run(b"a,b\n1,2\n", "a.csv", EngineOptions()).result()
    assert not canonical.pages
    grids = [e.grid_anchor for e in iter_all_elements(canonical.document) if e.grid_anchor is not None]
    assert grids and all(g.sheet and g.cells for g in grids)


def test_req_mod_023_markdown_without_pages_uses_block_and_letter_range() -> None:
    canonical = run("# 제목\n\n본문\n".encode(), "a.md", EngineOptions()).result()
    assert not canonical.pages
    texts = [e for e in iter_all_elements(canonical.document) if e.text]
    assert texts and all(e.flow_anchor is not None for e in texts)
