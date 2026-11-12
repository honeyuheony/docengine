"""REQ-CMP-001·008: 실제 호환 계층(src/docparse)의 동작.

대응이 분명한 이름은 docengine으로 동작하고, 계약을 확인하지 못한 이름은 CompatGapError로 무엇이 없는지 알린다.
docs/compat/mapping.md에는 부록 B 이름과 로거마다 한 줄이 있어야 한다.
"""

import importlib
import os
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from test_req_cmp_001_contract_names import APPENDIX_B, APPENDIX_B_LOGGERS, REPO_ROOT

import docparse
from docengine.model import Kind
from docengine.model.traverse import iter_all_elements
from docparse._gap import CompatGapError
from docparse.document import Cell, Element, ElementKind, OkfDocument, Table
from docparse.errors import DocumentParseError
from docparse.extractors.select import FormatNotInstalledError, UnknownFormatError, source_kind_of
from docparse.layout import CellLook, TableLook, cell_look_for
from docparse.render import render_text
from docparse.render_rea import build_rea_layout, render_rea_page_html

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
SAMPLE = CORPUS / "public" / "kr_156489675_196610490.hwp"
MAPPING = REPO_ROOT / "docs" / "compat" / "mapping.md"

UNCONFIRMED_CALLS: dict[str, Callable[[], object]] = {
    "docparse.extractor_for": lambda: docparse.extractor_for("a.hwp"),
    "docparse.read_hwp_view": lambda: docparse.read_hwp_view("a.hwp"),
    "docparse.write_okf": lambda: docparse.write_okf(None, "a.json"),
    "docparse.OUTPUT_VERSION['text']": lambda: docparse.OUTPUT_VERSION["text"],
    "docparse.document.OkfDocument()": lambda: OkfDocument(),
    "docparse.document.Cell": lambda: Cell(),
    "docparse.document.Element": lambda: Element(),
    "docparse.document.Table": lambda: Table(),
    "docparse.document.ElementKind.TABLE": lambda: ElementKind.TABLE,  # type: ignore[attr-defined]
    "docparse.document.ElementKind": lambda: ElementKind("table"),
    "docparse.layout.CellLook": lambda: CellLook(),
    "docparse.layout.TableLook": lambda: TableLook(),
    "docparse.layout.cell_look_for": lambda: cell_look_for(None),
    "docparse.render_rea.build_rea_layout": lambda: build_rea_layout(None),
    "docparse.outline.split_note_line": lambda: importlib.import_module("docparse.outline").split_note_line(None),
    "docparse.eval.hwp_source.read_table_shapes": lambda: importlib.import_module(
        "docparse.eval.hwp_source"
    ).read_table_shapes("a.hwp"),
}


@pytest.mark.parametrize("name", sorted(UNCONFIRMED_CALLS))
def test_unconfirmed_name_says_what_is_missing(name: str) -> None:
    with pytest.raises(CompatGapError) as raised:
        UNCONFIRMED_CALLS[name]()

    assert raised.value.contract_name == name
    assert "확인하지 못한 것" in str(raised.value) and "docs/compat/mapping.md" in str(raised.value)


def test_output_version_keys_are_known_but_values_are_not() -> None:
    assert list(docparse.OUTPUT_VERSION) == ["text", "view"]
    assert "text" in docparse.OUTPUT_VERSION
    with pytest.raises(KeyError):
        docparse.OUTPUT_VERSION["other"]


def test_error_types_share_one_base_and_one_class_per_name() -> None:
    assert docparse.UnknownFormatError is UnknownFormatError
    assert issubclass(UnknownFormatError, DocumentParseError)
    assert issubclass(FormatNotInstalledError, DocumentParseError)


def test_unknown_format_raises_unknown_format_error(tmp_path: Path) -> None:
    source = tmp_path / "noise.bin"
    source.write_bytes(b"\x00\x01noise" * 16)

    with pytest.raises(UnknownFormatError):
        docparse.build_document(source)
    with pytest.raises(UnknownFormatError):
        source_kind_of(source)


@pytest.fixture(scope="module")
def sample_document() -> OkfDocument:
    assert SAMPLE.is_file(), f"표본 {SAMPLE}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return docparse.build_document(SAMPLE)


def test_build_document_reads_hwp_text(sample_document: OkfDocument) -> None:
    text = render_text(sample_document)

    assert "소비자물가" in text
    assert source_kind_of(SAMPLE) == "hwp5"


def test_unconfirmed_document_field_raises(sample_document: OkfDocument) -> None:
    with pytest.raises(CompatGapError) as raised:
        _ = sample_document.elements

    assert raised.value.contract_name == "docparse.document.OkfDocument.elements"


def test_chunks_and_table_grids_come_from_docengine(sample_document: OkfDocument) -> None:
    chunks = docparse.chunk_document(sample_document)
    grids = docparse.read_table_grid(sample_document)

    assert chunks and all("text" in chunk for chunk in chunks)
    assert grids
    for grid in grids:
        assert len(grid.cells) == grid.rows and all(len(row) == grid.cols for row in grid.cells)
    assert any(cell for grid in grids for row in grid.cells for cell in row)


def test_table_grid_repeats_merged_cell_text_over_its_span(sample_document: OkfDocument) -> None:
    grids = {grid.table_id: grid for grid in docparse.read_table_grid(sample_document)}
    merged_with_text = 0
    for table in iter_all_elements(sample_document.canonical.document):
        if table.kind is not Kind.TABLE:
            continue
        grid = grids[table.id]
        for cell in (child.cell for child in table.children if child.cell is not None):
            if cell.row_span == 1 and cell.col_span == 1:
                continue
            origin = grid.cells[cell.row][cell.col]
            covered = [
                grid.cells[row][col]
                for row in range(cell.row, min(grid.rows, cell.row + cell.row_span))
                for col in range(cell.col, min(grid.cols, cell.col + cell.col_span))
            ]
            assert covered == [origin] * len(covered), (table.id, cell.row, cell.col)
            merged_with_text += bool(origin)

    assert merged_with_text > 0


def test_missing_document_field_behaves_as_missing_attribute(sample_document: OkfDocument) -> None:
    assert not hasattr(sample_document, "elements")
    assert getattr(sample_document, "elements", "기본값") == "기본값"
    with pytest.raises(AttributeError):
        _ = sample_document.elements


def test_missing_source_path_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        docparse.build_document(tmp_path / "없는 파일.hwp")


def test_page_html_comes_from_docengine_page_view(sample_document: OkfDocument) -> None:
    html = render_rea_page_html(sample_document, 1)

    assert html.startswith("<!doctype html>")
    with pytest.raises(CompatGapError):
        render_rea_page_html({"format": 2}, 1)  # type: ignore[arg-type]


def test_mapping_has_one_row_per_contract_name() -> None:
    rows = re.findall(r"^\| `([a-zA-Z_.]+)` \|", MAPPING.read_text(encoding="utf-8"), re.MULTILINE)
    expected = [f"{module}.{name}" for module, names in APPENDIX_B.items() for name in names]

    assert sorted(rows) == sorted([*expected, *APPENDIX_B_LOGGERS])
