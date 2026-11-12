"""REQ-MOD-026: 모든 요소는 생성 방법을 가지고, model·ocr·vlm이면 0~1 신뢰도를 가진다."""

import copy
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
ELEMENT = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/element"})

pytestmark = pytest.mark.schema


def _paragraph(**changes: Any) -> dict[str, Any]:
    paragraph = copy.deepcopy(SAMPLE["document"]["body"][0]["children"][1])
    paragraph.update(changes)
    return paragraph


def test_method_enum_is_closed_set() -> None:
    assert SCHEMA["$defs"]["method"]["enum"] == ["source_structure", "rule", "model", "ocr", "vlm"]


def test_method_is_required() -> None:
    paragraph = _paragraph()
    del paragraph["method"]
    assert not ELEMENT.is_valid(paragraph)


@pytest.mark.parametrize("method", ["model", "ocr", "vlm"])
def test_inferred_method_without_confidence_is_rejected(method: str) -> None:
    assert not ELEMENT.is_valid(_paragraph(method=method))
    assert ELEMENT.is_valid(_paragraph(method=method, confidence=0.75))


@pytest.mark.parametrize("confidence", [-0.1, 1.5])
def test_confidence_outside_0_to_1_is_rejected(confidence: float) -> None:
    assert not ELEMENT.is_valid(_paragraph(method="ocr", confidence=confidence))


def test_rule_method_needs_no_confidence() -> None:
    assert ELEMENT.is_valid(_paragraph(method="rule"))
