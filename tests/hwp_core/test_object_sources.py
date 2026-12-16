"""쪽 항목을 그린 개체의 원본 위치(Page.item_sources)와 표 칸 조각 상자(Page.cell_boxes).

말뭉치(REA_HWP_CORPUS)가 있어야 한다.
"""

from __future__ import annotations

import functools

from corpus_paths import CORPUS_ROOT

from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp.binary.models.controls import CellListHeader
from docengine.engines.hwp_layout import Image, Page, render_pages
from docengine.engines.hwp_layout.scene import Line

#: 그림(NewYear), 각주·여러 쪽 표(task1725), 머리말 그림·표(pic-in-head), 수식(latex).
PICTURES = "oss/rhwp/basic__NewYear_s_Day.hwp"
TABLES = "oss/rhwp/task1725__text_footnote_tail_overpagination.hwp"
HEADER_OBJECTS = "oss/rhwp/pic-in-head-01.hwp"
EQUATIONS = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
SPLIT_TABLES = "oss/rhwp/table_scattered_header_rowbreak.hwp"


@functools.cache
def _rendered(relative: str) -> tuple[HwpDocument, list[Page]]:
    path = CORPUS_ROOT / relative
    assert path.is_file(), f"{path}가 없다. REA_HWP_CORPUS에 공개 말뭉치 폴더를 준다."
    document = HwpDocument.open(path)
    return document, render_pages(document)


def _ctrl_name(document: HwpDocument, located: str) -> str:
    section, index = map(int, located.split(":"))
    record = document.section_records(section)[index]
    assert record.tag == tags.CTRL_HEADER, located
    return tags.ctrl_name(record.model.ctrl_id)


def _owned(document: HwpDocument, pages: list[Page], kind: type) -> dict[str, int]:
    names: dict[str, int] = {}
    for page in pages:
        for item, located in zip(page.items, page.item_sources, strict=True):
            if isinstance(item, kind) and located is not None:
                name = _ctrl_name(document, located)
                names[name] = names.get(name, 0) + 1
    return names


def test_item_sources_run_parallel_to_items_on_every_page():
    for relative in (PICTURES, TABLES, HEADER_OBJECTS, EQUATIONS):
        _, pages = _rendered(relative)
        assert [len(page.item_sources) for page in pages] == [len(page.items) for page in pages]


def test_pictures_are_owned_by_their_drawing_object():
    document, pages = _rendered(PICTURES)
    images = sum(isinstance(item, Image) for page in pages for item in page.items)
    assert images > 0
    assert _owned(document, pages, Image) == {"gso ": images}


def test_table_borders_are_owned_by_their_table():
    document, pages = _rendered(TABLES)
    owned = _owned(document, pages, Line)
    assert owned.get("tbl ", 0) > 20


def test_header_pictures_and_tables_are_owned_too():
    document, pages = _rendered(HEADER_OBJECTS)
    owned = {**_owned(document, pages, Image), **_owned(document, pages, Line)}
    assert {"gso ", "tbl "} <= set(owned)


def test_equation_glyphs_are_owned_by_their_equation():
    document, pages = _rendered(EQUATIONS)
    equation_glyphs = [
        located
        for page in pages
        for item, located in zip(page.items, page.item_sources, strict=True)
        if getattr(item, "font_family", "") == "HYhwpEQ"
    ]
    assert len(equation_glyphs) > 100
    assert {_ctrl_name(document, located) for located in equation_glyphs if located is not None} == {"eqed"}
    assert None not in equation_glyphs


def _level(document: HwpDocument, located: str) -> int:
    section, index = map(int, located.split(":"))
    return document.section_records(section)[index].level


def test_text_outside_objects_has_no_source():
    document, pages = _rendered(PICTURES)
    body_paragraphs = {
        line.paragraph
        for page in pages
        for line in page.text_lines
        if line.paragraph is not None and _level(document, line.paragraph) == 0
    }
    assert body_paragraphs
    for page in pages:
        sources = dict(zip(map(id, page.items), page.item_sources, strict=True))
        for line in page.text_lines:
            if line.paragraph in body_paragraphs:
                assert {sources[id(glyph)] for glyph in line.glyphs if glyph is not None} <= {None}


def test_record_id_names_ctrl_header_records():
    document, _ = _rendered(TABLES)
    records = document.section_records(0)
    ctrl = next(view for view in records if view.tag == tags.CTRL_HEADER)
    raw = document.sections[0].stream.records[ctrl.index]
    assert document.record_id(raw) == f"0:{ctrl.index}"


def _cell_of(document: HwpDocument, located: str) -> CellListHeader:
    section, index = map(int, located.split(":"))
    records = document.section_records(section)
    assert records[index].tag == tags.PARA_HEADER
    header = records[index - 1]
    assert isinstance(header.model, CellListHeader), located
    return header.model


def test_cell_boxes_name_first_paragraph_of_a_cell_and_hold_its_lines():
    for relative in (TABLES, SPLIT_TABLES):
        document, pages = _rendered(relative)
        checked = 0
        for page in pages:
            boxes: dict[str, list[tuple[float, float, float, float]]] = {}
            for located, box in page.cell_boxes:
                _cell_of(document, located)
                boxes.setdefault(located, []).append(box)
            for line in page.text_lines:
                if line.paragraph in boxes and line.text.strip():
                    inside = [
                        (x, y, w, h)
                        for x, y, w, h in boxes[line.paragraph]
                        if x - 1 <= line.x <= x + w + 1 and y - 1 <= line.baseline <= y + h + 1
                    ]
                    assert inside, (relative, page.number, line.paragraph, line.text)
                    checked += 1
        assert checked > 50, relative


def test_split_table_cells_get_a_box_on_each_page_they_cross():
    document, pages = _rendered(SPLIT_TABLES)
    pages_of: dict[str, set[int]] = {}
    for page in pages:
        for located, _ in page.cell_boxes:
            pages_of.setdefault(located, set()).add(page.number)
    assert any(len(numbers) > 1 for numbers in pages_of.values())
