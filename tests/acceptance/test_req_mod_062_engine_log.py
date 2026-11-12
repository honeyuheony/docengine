"""REQ-MOD-062·REQ-VER-007: 엔진 기록은 엔진·조판 백엔드·OCR의 이름과 판, 대조 엔진 사용 여부와 사유, 단계별 처리 시간을 가진다."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import EngineRole

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
ENGINE_LOG = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/engine_log"})

pytestmark = pytest.mark.schema

LOG = {
    "engines": [
        {"role": "main", "name": "rea-hwp", "version": "0.2.16"},
        {"role": "fallback", "name": "rhwp", "version": "0.4.0"},
    ],
    "fallback_used": True,
    "fallback_reason": "주 엔진 결과가 깨짐 판정",
    "timings": [{"stage": "parse", "ms": 10.0}],
}


def test_engine_log_requires_engines_fallback_and_timings() -> None:
    assert set(SCHEMA["$defs"]["engine_log"]["required"]) == {"engines", "fallback_used", "timings"}


def test_engine_requires_role_name_and_version() -> None:
    assert set(SCHEMA["$defs"]["engine_info"]["required"]) == {"role", "name", "version"}


def test_engine_roles_cover_engine_backend_ocr_and_converter() -> None:
    assert SCHEMA["$defs"]["engine_info"]["properties"]["role"]["enum"] == [r.value for r in EngineRole]
    assert [r.value for r in EngineRole] == ["main", "fallback", "layout_backend", "ocr", "converter"]


def test_fallback_log_is_valid() -> None:
    assert ENGINE_LOG.is_valid(LOG)


def test_fallback_used_without_reason_is_rejected() -> None:
    assert not ENGINE_LOG.is_valid({k: v for k, v in LOG.items() if k != "fallback_reason"})


def test_engine_without_version_is_rejected() -> None:
    assert not ENGINE_LOG.is_valid({**LOG, "engines": [{"role": "main", "name": "rea-hwp"}]})
