"""REQ-MOD-040: 쪽 모델은 쪽마다 크기(pt)와 그릴 대상 목록을 그리는 순서로 가진다."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import from_json, iter_draw_items

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")
SAMPLE: dict[str, Any] = json.loads(SAMPLE_TEXT)
PAGE = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/page"})

pytestmark = pytest.mark.schema


def test_page_requires_size_and_items() -> None:
    assert set(SCHEMA["$defs"]["page"]["required"]) == {"page", "width", "height", "items"}


@pytest.mark.parametrize("key", ["width", "height", "items"])
def test_page_without_key_is_rejected(key: str) -> None:
    page = copy.deepcopy(SAMPLE["pages"][0])
    del page[key]
    assert not PAGE.is_valid(page)


def test_non_positive_size_is_rejected() -> None:
    page = copy.deepcopy(SAMPLE["pages"][0])
    page["width"] = 0
    assert not PAGE.is_valid(page)


def test_draw_order_is_kept_including_clip_contents() -> None:
    page = from_json(SAMPLE_TEXT).pages
    assert page is not None
    order = [type(item).__name__ for item in iter_draw_items(page[0].items)]
    assert order == ["GlyphRun"] * 3 + ["Clip", "Fill", "Fill"] + ["Line"] * 6 + ["GlyphRun"] * 4 + [
        "VectorPath",
        "GlyphRun",
    ]
