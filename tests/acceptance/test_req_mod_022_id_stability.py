"""REQ-MOD-022: 정본은 id_stability 값으로 요소 id의 안정성을 표시한다."""

import json
from pathlib import Path
from typing import Any

import pytest

from docengine.model import FormatCode, IdStability, id_stability_for

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))

pytestmark = pytest.mark.schema


def test_schema_enum_has_three_values() -> None:
    assert SCHEMA["properties"]["id_stability"] == {"$ref": "#/$defs/id_stability"}
    assert SCHEMA["$defs"]["id_stability"]["enum"] == ["source", "layout", "converted"]


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("pdf", "layout"),
        ("image", "layout"),
        ("doc", "converted"),
        ("ppt", "converted"),
        ("xls", "converted"),
        ("hwp3", "converted"),
    ],
)
def test_layout_and_converted_formats(fmt: str, expected: str) -> None:
    assert id_stability_for(FormatCode(fmt)) is IdStability(expected)


def test_every_other_format_is_source() -> None:
    special = {"pdf", "image", "doc", "ppt", "xls", "hwp3"}
    others = [f for f in FormatCode if f.value not in special]
    assert len(others) == 12
    assert {id_stability_for(f) for f in others} == {IdStability.SOURCE}
