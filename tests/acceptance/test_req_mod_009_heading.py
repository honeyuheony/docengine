"""REQ-MOD-009: 제목은 등급(1~9)과 등급 출처를 가진다."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import HeadingSource

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE: dict[str, Any] = json.loads(
    (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")
)
ELEMENT = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/element"})

pytestmark = pytest.mark.schema


def _heading() -> dict[str, Any]:
    heading = copy.deepcopy(SAMPLE["document"]["body"][0]["children"][0])
    assert heading["kind"] == "heading"
    return heading


def test_heading_source_enum_lists_seven_sources() -> None:
    assert SCHEMA["$defs"]["heading_info"]["properties"]["source"]["enum"] == [s.value for s in HeadingSource]
    assert len(HeadingSource) == 7


@pytest.mark.parametrize("level", [1, 9])
def test_level_within_1_to_9_is_accepted(level: int) -> None:
    heading = _heading()
    heading["heading"]["level"] = level
    assert ELEMENT.is_valid(heading)


@pytest.mark.parametrize("level", [0, 10])
def test_level_outside_1_to_9_is_rejected(level: int) -> None:
    heading = _heading()
    heading["heading"]["level"] = level
    assert not ELEMENT.is_valid(heading)


def test_heading_without_heading_info_is_rejected() -> None:
    heading = _heading()
    del heading["heading"]
    assert not ELEMENT.is_valid(heading)


def test_unknown_level_source_is_rejected() -> None:
    heading = _heading()
    heading["heading"]["source"] = "guess"
    assert not ELEMENT.is_valid(heading)
