"""REQ-MOD-082: 문서 모델과 쪽 모델을 나눠 저장하고 따로 읽을 수 있으며, 합친 결과가 원래 정본과 같다."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import ResultVersion, from_json, load_split, merge, save_split, split, split_json

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")

pytestmark = pytest.mark.schema


def _part_validator(name: str) -> Draft202012Validator:
    return Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{name}"})


def test_split_files_merge_back_to_original(tmp_path: Path) -> None:
    original = from_json(SAMPLE_TEXT)
    doc_path, page_path = tmp_path / "document.json", tmp_path / "pages.json"
    save_split(original, doc_path, page_path)
    assert load_split(doc_path, page_path) == original


def test_each_part_passes_its_schema() -> None:
    document_text, page_text = split_json(from_json(SAMPLE_TEXT))
    assert list(_part_validator("document_part").iter_errors(json.loads(document_text))) == []
    assert list(_part_validator("page_part").iter_errors(json.loads(page_text))) == []


def test_document_part_has_no_page_model_and_page_part_has_no_document() -> None:
    document_text, page_text = split_json(from_json(SAMPLE_TEXT))
    assert "pages" not in json.loads(document_text)
    assert "document" not in json.loads(page_text)


def test_merge_rejects_parts_from_different_result_versions() -> None:
    document_part, page_part = split(from_json(SAMPLE_TEXT))
    stale = dataclasses.replace(page_part, result_version=ResultVersion(document_model=1, page_model=2))
    with pytest.raises(ValueError, match="result_version"):
        merge(document_part, stale)
