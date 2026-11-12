"""REQ-MOD-081·REQ-VER-001: 정본은 schema_version(주.부)과 결과 판(document_model, page_model)을 가진다."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import SCHEMA_VERSION, from_json

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")
SAMPLE: dict[str, Any] = json.loads(SAMPLE_TEXT)
VALIDATOR = Draft202012Validator(SCHEMA)

pytestmark = pytest.mark.schema


def test_schema_version_initial_value_is_1_0() -> None:
    assert SCHEMA_VERSION == "1.0"
    assert from_json(SAMPLE_TEXT).schema_version == "1.0"


@pytest.mark.parametrize("version", ["1.0", "1.12", "2.0"])
def test_major_minor_versions_are_accepted(version: str) -> None:
    assert VALIDATOR.is_valid({**SAMPLE, "schema_version": version})


@pytest.mark.parametrize("version", ["1", "1.0.0", "v1.0", ""])
def test_other_version_shapes_are_rejected(version: str) -> None:
    assert not VALIDATOR.is_valid({**SAMPLE, "schema_version": version})


def test_result_version_requires_document_and_page_model() -> None:
    assert set(SCHEMA["$defs"]["result_version"]["required"]) == {"document_model", "page_model"}
    assert not VALIDATOR.is_valid({**SAMPLE, "result_version": {"document_model": 1}})
