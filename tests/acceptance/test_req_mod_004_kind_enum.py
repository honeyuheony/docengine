"""REQ-MOD-004: 요소 종류는 닫힌 집합이고, 스키마의 종류 열거형이 이 목록과 같다."""

import json
from pathlib import Path
from typing import Any

import pytest

from docengine.model import KIND_LABELS, Kind

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))

pytestmark = pytest.mark.schema

# 요구사항 정의서 rev135 REQ-MOD-004 문장의 나열을 순서 그대로 옮긴 것(29개).
REQ_MOD_004 = [
    "구역", "제목", "문단", "목록", "목록 항목", "표", "표 칸", "그림", "캡션", "글상자",
    "각주", "미주", "메모", "수식", "필드", "링크", "슬라이드", "노트", "시트", "쪽 나눔",
    "머리말", "꼬리말", "쪽 번호", "바탕쪽", "차트", "도형", "포함 개체", "코드 블록", "인용",
]  # fmt: skip


def test_requirement_list_has_29_kinds() -> None:
    assert len(REQ_MOD_004) == 29
    assert len(set(REQ_MOD_004)) == 29


def test_kind_labels_follow_requirement_order() -> None:
    assert [KIND_LABELS[kind] for kind in Kind] == REQ_MOD_004


def test_schema_kind_enum_equals_kind_values() -> None:
    assert SCHEMA["$defs"]["kind"]["enum"] == [kind.value for kind in Kind]


def test_schema_kind_labels_equal_requirement_list() -> None:
    assert SCHEMA["$defs"]["kind"]["x-labels"] == REQ_MOD_004
