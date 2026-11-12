"""REQ-MOD-001: 정본은 문서 모델, 쪽 모델(또는 격자 모델), 메타데이터, 경고 목록, 엔진 기록으로 구성한다."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE: dict[str, Any] = json.loads(
    (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")
)

pytestmark = pytest.mark.schema


def test_schema_is_valid_draft_2020_12() -> None:
    assert SCHEMA["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(SCHEMA)


def test_sample_canonical_passes_with_zero_errors() -> None:
    errors = [e.message for e in Draft202012Validator(SCHEMA).iter_errors(SAMPLE)]
    assert errors == []


def test_top_level_requires_every_component() -> None:
    assert set(SCHEMA["required"]) == {
        "schema_version",
        "result_version",
        "metadata",
        "document",
        "warnings",
        "engine_log",
        "id_stability",
        "breakage",
    }


@pytest.mark.parametrize("key", ["document", "metadata", "warnings", "engine_log"])
def test_missing_component_is_rejected(key: str) -> None:
    broken = {k: v for k, v in SAMPLE.items() if k != key}
    assert not Draft202012Validator(SCHEMA).is_valid(broken)


def test_page_model_or_grid_model_must_exist() -> None:
    without_pages = {k: v for k, v in SAMPLE.items() if k != "pages"}
    assert not Draft202012Validator(SCHEMA).is_valid(without_pages)
    grids_only = {**without_pages, "grids": []}
    assert Draft202012Validator(SCHEMA).is_valid(grids_only)


def test_unknown_top_level_key_is_rejected() -> None:
    assert not Draft202012Validator(SCHEMA).is_valid({**SAMPLE, "extra": 1})
