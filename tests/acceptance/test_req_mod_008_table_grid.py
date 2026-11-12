"""REQ-MOD-008: 표는 행·열 수와 칸별 시작 행·열, 병합 수, 머리글 여부를 가지고, 격자의 모든 자리는 칸 하나에만 덮인다."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from docengine.model import Element, Kind, from_json, iter_all_elements, table_grid_problems

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")

pytestmark = pytest.mark.schema


def _sample_table() -> Element:
    tables = [e for e in iter_all_elements(from_json(SAMPLE_TEXT).document) if e.kind is Kind.TABLE]
    assert len(tables) == 1
    return tables[0]


def _replace_cell(table: Element, index: int, **changes: int) -> Element:
    cells = list(table.children)
    cell = cells[index]
    assert cell.cell is not None
    cells[index] = dataclasses.replace(cell, cell=dataclasses.replace(cell.cell, **changes))
    return dataclasses.replace(table, children=tuple(cells))


def test_schema_cell_requires_grid_fields() -> None:
    assert set(SCHEMA["$defs"]["cell_info"]["required"]) >= {"row", "col", "row_span", "col_span", "header"}
    assert set(SCHEMA["$defs"]["table_info"]["required"]) == {"rows", "cols"}


def test_sample_table_covers_every_slot_once() -> None:
    assert table_grid_problems(_sample_table()) == []


def test_missing_cell_is_reported_as_empty_slot() -> None:
    table = _sample_table()
    holed = dataclasses.replace(table, children=table.children[:3])
    assert table_grid_problems(holed) == [f"{table.id}: 빈 자리 (1, 1)"]


def test_span_over_neighbour_is_reported_as_overlap() -> None:
    table = _sample_table()
    overlapped = _replace_cell(table, 0, col_span=2)
    assert table_grid_problems(overlapped) == [f"{table.id}: 겹친 자리 (0, 1)"]


def test_span_outside_grid_is_reported() -> None:
    table = _sample_table()
    outside = _replace_cell(table, 3, row_span=2)
    assert table_grid_problems(outside) == [f"{table.id}: 격자 밖 칸 {table.children[3].id}"]
