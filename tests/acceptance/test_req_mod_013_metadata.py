"""REQ-MOD-013: 메타데이터는 아홉 가지 값을 가지고, 원본에 없는 값은 키를 뺀다."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import FormatCode, Metadata, from_json, to_json

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")
METADATA = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/metadata"})

pytestmark = pytest.mark.schema

NINE_KEYS = {
    "title",
    "author",
    "created",
    "modified",
    "format",
    "format_version",
    "page_count",
    "protection",
    "sha256",
}


def test_metadata_has_exactly_nine_keys_and_none_required() -> None:
    meta = SCHEMA["$defs"]["metadata"]
    assert set(meta["properties"]) == NINE_KEYS
    assert meta.get("required", []) == []
    assert meta["additionalProperties"] is False


def test_format_enum_lists_section_2_format_codes() -> None:
    assert SCHEMA["$defs"]["metadata"]["properties"]["format"]["enum"] == [f.value for f in FormatCode]
    assert len(FormatCode) == 18


def test_empty_metadata_is_valid() -> None:
    assert METADATA.is_valid({})


def test_bad_sha256_is_rejected() -> None:
    assert not METADATA.is_valid({"sha256": "ABC"})


def test_absent_values_are_omitted_when_saved() -> None:
    canonical = from_json(SAMPLE_TEXT)
    stripped = dataclasses.replace(canonical, metadata=Metadata(format=FormatCode.HWPX))
    assert json.loads(to_json(stripped))["metadata"] == {"format": "hwpx"}
