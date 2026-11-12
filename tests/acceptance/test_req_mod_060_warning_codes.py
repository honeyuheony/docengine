"""REQ-MOD-060: 경고는 경고 코드, 원본 주소, 설명과 함께 경고 목록에 남긴다. 코드는 12.5절 표와 같다."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.errors import WarningCode

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
WARNING = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/warning"})

pytestmark = pytest.mark.schema


def test_warning_code_enum_equals_errors_warning_code() -> None:
    assert SCHEMA["$defs"]["warning"]["properties"]["code"]["enum"] == [code.value for code in WarningCode]


def test_warning_requires_code_and_message() -> None:
    assert set(SCHEMA["$defs"]["warning"]["required"]) == {"code", "message"}


def test_warning_with_address_is_valid() -> None:
    assert WARNING.is_valid({"code": "PUA_UNMAPPED", "message": "변환표에 없는 글자 U+F02B", "source_address": "s0.p3"})


def test_unknown_warning_code_is_rejected() -> None:
    assert not WARNING.is_valid({"code": "SOMETHING_ELSE", "message": "x"})
