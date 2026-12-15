"""스키마 1.2의 Element.image_ref: 1.0·1.1 정본 읽기, 1.2 왕복, 스키마 검사, needs_reprocess 판정."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine import api
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Canonical,
    Element,
    Kind,
    Method,
    ResultVersion,
    from_json,
    iter_all_elements,
    merge_json,
    split_json,
    to_json,
)
from docengine.model.versions import Reprocess, needs_reprocess

BASELINE = Path(__file__).resolve().parents[2] / "baseline"
SAMPLE_SHA = "a" * 64


def _picture_element(image_ref: str | None = None) -> Element:
    fields = {f.name for f in dataclasses.fields(Element)}
    assert "image_ref" in fields, "Element에 image_ref 필드가 없다"
    kwargs: dict[str, Any] = {"image_ref": image_ref}
    return Element("s0.p0.c0", Kind.PICTURE, "s0.p0.c0", Method.SOURCE_STRUCTURE, (), **kwargs)


def test_schema_version_is_1_2_and_result_version_unchanged() -> None:
    assert SCHEMA_VERSION == "1.2"
    assert RESULT_VERSION == ResultVersion(1, 1)


def test_version_1_0_and_1_1_canonical_read_with_image_ref_none(sample_text: str) -> None:
    assert "image_ref" in {f.name for f in dataclasses.fields(Element)}
    loaded_1_0 = from_json(sample_text)
    assert loaded_1_0.schema_version == "1.0"
    assert all(getattr(el, "image_ref", "MISSING") is None for el in iter_all_elements(loaded_1_0.document))

    raw_1_1 = json.loads(sample_text)
    raw_1_1["schema_version"] = "1.1"
    loaded_1_1 = from_json(json.dumps(raw_1_1))
    assert loaded_1_1.schema_version == "1.1"
    assert all(getattr(el, "image_ref", "MISSING") is None for el in iter_all_elements(loaded_1_1.document))

    old = (BASELINE / "canonical_v1_0_before_fonts.json").read_text("utf-8")
    loaded_old = from_json(old)
    assert all(getattr(el, "image_ref", "MISSING") is None for el in iter_all_elements(loaded_old.document))


def test_needs_reprocess_recommends_for_1_0_and_1_1_and_none_for_1_2(sample: Canonical) -> None:
    stored = ResultVersion(1, 1)
    assert needs_reprocess("1.0", stored).schema is Reprocess.RECOMMENDED
    assert needs_reprocess("1.1", stored).schema is Reprocess.RECOMMENDED
    assert needs_reprocess("1.2", stored).schema is Reprocess.NONE
    assert needs_reprocess("1.3", stored).schema is Reprocess.NONE

    c_1_1 = dataclasses.replace(sample, schema_version="1.1", result_version=stored)
    c_1_2 = dataclasses.replace(sample, schema_version="1.2", result_version=stored)
    assert api.needs_reprocess(c_1_1) is True
    assert api.needs_reprocess(c_1_2) is False


def test_element_image_ref_omitted_when_none_and_round_trips_when_set(
    sample: Canonical, schema: dict[str, Any]
) -> None:
    pic_without = _picture_element(None)
    pic_with = dataclasses.replace(_picture_element(SAMPLE_SHA), id="s0.p0.c1", source_address="s0.p0.c1")
    doc = dataclasses.replace(sample.document, body=(*sample.document.body, pic_without, pic_with))
    canonical = dataclasses.replace(sample, schema_version=SCHEMA_VERSION, document=doc)

    text = to_json(canonical)
    raw = json.loads(text)
    assert "image_ref" not in raw["document"]["body"][-2]
    assert raw["document"]["body"][-1]["image_ref"] == SAMPLE_SHA

    errors = [f"{list(e.path)}: {e.message}" for e in Draft202012Validator(schema).iter_errors(raw)]
    assert errors == []

    assert from_json(text) == canonical
    assert to_json(from_json(text)) == text
    doc_text, page_text = split_json(canonical)
    assert merge_json(doc_text, page_text) == canonical


@pytest.mark.parametrize("bad_ref", ["not-a-sha256", "A" * 64, "http://example.invalid/a.png", ""])
def test_schema_rejects_invalid_image_ref_value(sample: Canonical, schema: dict[str, Any], bad_ref: str) -> None:
    raw = json.loads(to_json(sample))
    assert "image_ref" in schema["$defs"]["element"]["properties"]
    raw["document"]["body"].append(
        {
            "id": "s0.p99.c0",
            "kind": "picture",
            "source_address": "s0.p99.c0",
            "method": "source_structure",
            "anchors": [],
            "image_ref": bad_ref,
        }
    )
    assert not Draft202012Validator(schema).is_valid(raw)
