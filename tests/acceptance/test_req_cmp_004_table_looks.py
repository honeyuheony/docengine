"""REQ-CMP-004: read_table_grid의 tables가 표의 source_paragraph마다 칸 서식(TableLook)을 docengine 정본에서 채운다.

기대값은 회사 출력 비교에 실린 docparse 0.4.0의 d01 첫 칸(「구분」) 값이다. 선 굵기는 3차 대조대로 줄이지 않은 값이다.
공개 법령 서식(law_17649223)의 장평 기대값은 원본 CHAR_SHAPE 기록에 든 한글 쪽 장평 값이다(docs/compat/mapping.md).
"""

import logging

import pytest
from external_inputs import corpus_root

import docparse
from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp.binary.models.controls import CellListHeader
from docparse.document import ElementKind
from docparse.layout import Border, CellLook, Run, TableLook, cell_look_for

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
#: 회사 출력 비교의 d01(짧은 기사·각주·표·그림). 같은 파일이 공개 rhwp 표본에 있다.
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"
SAMPLES = CORPUS / "_clones" / "rhwp" / "samples"
#: 공개 법령 서식. 첫 표 (11, 0) 칸에 앞에 공백이 있는 run과 공백만 있는 run이 있다.
LAW = CORPUS / "public" / "law_17649223.hwp"


@pytest.fixture(scope="module")
def first_cell() -> CellLook:
    grid = docparse.read_table_grid(D01)
    table = next(element for element in grid.elements if element.kind == ElementKind.TABLE)
    look = grid.tables[table.source_paragraph or ""]
    assert isinstance(look, TableLook)
    return look.cells[(0, 0)]


@pytest.fixture(scope="module")
def law_signature_cell() -> CellLook:
    grid = docparse.read_table_grid(LAW)
    table = next(element for element in grid.elements if element.kind == ElementKind.TABLE)
    return grid.tables[table.source_paragraph or ""].cells[(11, 0)]


def run_starting_with(cell: CellLook, text: str) -> Run:
    return next(run for run in cell.runs if run.text.startswith(text))


def test_cell_look_borders_follow_the_cell_lines(first_cell: CellLook) -> None:
    assert first_cell.left is None
    assert first_cell.right == Border("SOLID", 0.12 * (72 / 25.4), "#000000")


def test_cell_look_fill_and_width_follow_the_cell(first_cell: CellLook) -> None:
    assert first_cell.text == "구분"
    assert first_cell.fill == "#FFFF00"
    assert first_cell.width_pt == pytest.approx(50.45, abs=0.01)


def test_cell_look_runs_follow_the_cell_text_style(first_cell: CellLook) -> None:
    assert len(first_cell.runs) == 1
    run: Run = first_cell.runs[0]
    assert (run.text, run.font, run.size_pt, run.bold, run.color, run.ratio) == (
        "구분",
        "돋움체",
        10.0,
        True,
        "#0000FF",
        100,
    )


def test_every_table_with_a_source_paragraph_has_a_look_over_its_cells() -> None:
    grid = docparse.read_table_grid(SAMPLES / "kps-ai.hwp")
    tables = [element for element in grid.elements if element.kind == ElementKind.TABLE and element.table]

    assert tables and all(table.source_paragraph in grid.tables for table in tables)
    for table in tables:
        assert table.table is not None
        starts = {(cell.start_row, cell.start_col) for cell in table.table.cells}
        assert set(grid.tables[table.source_paragraph or ""].cells) == starts


def law_cell_ratios() -> set[int]:
    """첫 표 (11, 0) 칸 문단들이 쓰는 원본 글자 모양의 한글 장평."""
    document = HwpDocument.open(LAW.read_bytes())
    records = document.section_records(0)
    start = next(
        index
        for index, record in enumerate(records)
        if isinstance(header := record.model, CellListHeader) and (header.row, header.col) == (11, 0)
    )
    level = records[start].level
    ratios: set[int] = set()
    for index in range(start + 1, len(records)):
        if records[index].level < level or isinstance(records[index].model, CellListHeader):
            break
        if records[index].level == level and records[index].tag == tags.PARA_HEADER:
            ratios |= {
                document.styles.char_shapes[shape].ratios[0]
                for _, shape in document.paragraph(0, index).char_shape_runs
            }
    return ratios


def test_runs_starting_with_spaces_take_the_stored_ratio(law_signature_cell: CellLook) -> None:
    assert law_cell_ratios() == {100}
    assert run_starting_with(law_signature_cell, "   「산업표준화법」").ratio == 100
    assert run_starting_with(law_signature_cell, " (서명 또는 인)").ratio == 100


def test_runs_of_spaces_take_the_stored_ratio_too(law_signature_cell: CellLook) -> None:
    spaces = [run for run in law_signature_cell.runs if not run.text.strip()]
    assert law_cell_ratios() == {100}
    assert spaces and all(run.ratio == 100 for run in spaces)


def test_read_table_grid_leaves_no_warning_for_the_empty_paragraph_style(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"):
        grid = docparse.read_table_grid(LAW)

    warnings = [r.getMessage() for r in caplog.records if r.name == "docparse.extractors.hwp.extract"]
    assert grid.tables and all(cell.style is None for look in grid.tables.values() for cell in look.cells.values())
    assert len(warnings) == 0, warnings


@pytest.mark.parametrize("path", [D01, LAW], ids=["d01", "law"])
def test_cell_look_for_finds_every_grid_cell_by_its_own_text(path) -> None:  # type: ignore[no-untyped-def]
    grid = docparse.read_table_grid(path)
    tables = [element for element in grid.elements if element.kind == ElementKind.TABLE and element.table is not None]

    missing = [
        (table.source_paragraph, cell.start_row, cell.start_col)
        for table in tables
        for cell in table.table.cells  # type: ignore[union-attr]
        if cell_look_for(grid.tables[table.source_paragraph or ""], cell.start_row, cell.start_col, cell.text) is None
    ]
    assert tables and missing == []


@pytest.mark.parametrize("path", [D01, LAW], ids=["d01", "law"])
def test_cell_look_for_gives_no_look_for_another_cell_text(path) -> None:  # type: ignore[no-untyped-def]
    grid = docparse.read_table_grid(path)
    tables = [element for element in grid.elements if element.kind == ElementKind.TABLE and element.table is not None]

    found = [
        (table.source_paragraph, cell.start_row, cell.start_col)
        for table in tables
        for cell in table.table.cells  # type: ignore[union-attr]
        if cell_look_for(
            grid.tables[table.source_paragraph or ""], cell.start_row, cell.start_col, cell.text + "다른 글"
        )
        is not None
    ]
    assert tables and found == []
