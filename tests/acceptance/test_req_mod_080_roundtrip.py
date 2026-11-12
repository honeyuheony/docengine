"""REQ-MOD-080: 정본은 공개 JSON 스키마를 따르고, 저장한 뒤 다시 읽으면 같은 정본이 된다."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import from_json, load, save, to_json

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")

pytestmark = pytest.mark.schema


def test_saved_json_passes_schema() -> None:
    saved = json.loads(to_json(from_json(SAMPLE_TEXT)))
    assert [e.message for e in Draft202012Validator(SCHEMA).iter_errors(saved)] == []


def test_saved_json_keeps_every_sample_value() -> None:
    assert json.loads(to_json(from_json(SAMPLE_TEXT))) == json.loads(SAMPLE_TEXT)


def test_file_roundtrip_returns_equal_canonical(tmp_path: Path) -> None:
    original = from_json(SAMPLE_TEXT)
    path = tmp_path / "canonical.json"
    save(original, path)
    assert load(path) == original


def test_second_save_is_byte_identical() -> None:
    first = to_json(from_json(SAMPLE_TEXT))
    assert to_json(from_json(first)) == first
