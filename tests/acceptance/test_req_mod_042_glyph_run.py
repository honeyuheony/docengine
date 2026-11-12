"""REQ-MOD-042: 글자 조각은 글자마다 가로 위치(pt)와 기준선·글꼴·글꼴 분류·크기·굵기·기울임·색·장평·자간을 가진다."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine.model import GlyphRun, from_json, invariant_problems, iter_draw_items

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")
SAMPLE: dict[str, Any] = json.loads(SAMPLE_TEXT)
GLYPH_RUN = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/glyph_run"})

pytestmark = pytest.mark.schema

REQUIRED = {
    "type",
    "id",
    "element",
    "text",
    "x",
    "baseline_y",
    "font_name",
    "font_class",
    "size",
    "bold",
    "italic",
    "color",
    "width_ratio",
    "letter_spacing",
}


def _run() -> dict[str, Any]:
    run = copy.deepcopy(SAMPLE["pages"][0]["items"][0])
    assert run["type"] == "glyph_run"
    return run


def test_glyph_run_requires_every_field() -> None:
    assert set(SCHEMA["$defs"]["glyph_run"]["required"]) == REQUIRED


def test_font_class_enum() -> None:
    assert SCHEMA["$defs"]["glyph_run"]["properties"]["font_class"]["enum"] == ["serif", "sans-serif", "monospace"]


def test_glyph_run_without_font_class_is_rejected() -> None:
    run = _run()
    del run["font_class"]
    assert not GLYPH_RUN.is_valid(run)


def test_every_sample_glyph_run_has_one_x_per_character() -> None:
    pages = from_json(SAMPLE_TEXT).pages
    assert pages is not None
    runs = [item for item in iter_draw_items(pages[0].items) if isinstance(item, GlyphRun)]
    assert len(runs) == 8
    assert all(len(run.x) == len(run.text) for run in runs)


def test_rotated_glyph_run_keeps_rotation_through_save_and_load() -> None:
    run = _run()
    run["rotation"] = 90.0
    assert GLYPH_RUN.is_valid(run)
    document = copy.deepcopy(SAMPLE)
    document["pages"][0]["items"][0] = run
    pages = from_json(json.dumps(document, ensure_ascii=False)).pages
    assert pages is not None
    loaded = pages[0].items[0]
    assert isinstance(loaded, GlyphRun) and loaded.rotation == 90.0


def test_unrotated_glyph_run_has_zero_rotation_by_default() -> None:
    pages = from_json(SAMPLE_TEXT).pages
    assert pages is not None
    runs = [item for item in iter_draw_items(pages[0].items) if isinstance(item, GlyphRun)]
    assert {run.rotation for run in runs} == {0.0}


def test_glyph_run_keeps_layout_advances_through_save_and_load() -> None:
    run = _run()
    run["advances"] = [10.5] + [0.0] * (len(run["text"]) - 1)
    assert GLYPH_RUN.is_valid(run)
    document = copy.deepcopy(SAMPLE)
    document["pages"][0]["items"][0] = run
    pages = from_json(json.dumps(document, ensure_ascii=False)).pages
    assert pages is not None
    loaded = pages[0].items[0]
    assert isinstance(loaded, GlyphRun) and loaded.advances == tuple(run["advances"])


def test_glyph_run_with_advances_of_wrong_length_breaks_invariant() -> None:
    document = copy.deepcopy(SAMPLE)
    run = document["pages"][0]["items"][0]
    run["advances"] = [1.0] * (len(run["text"]) + 1)
    canonical = from_json(json.dumps(document, ensure_ascii=False))
    assert any("advances" in problem for problem in invariant_problems(canonical))


def test_glyph_run_keeps_source_text_through_save_and_load() -> None:
    run = _run()
    run["source_text"] = ""
    assert GLYPH_RUN.is_valid(run)
    document = copy.deepcopy(SAMPLE)
    document["pages"][0]["items"][0] = run
    pages = from_json(json.dumps(document, ensure_ascii=False)).pages
    assert pages is not None
    loaded = pages[0].items[0]
    assert isinstance(loaded, GlyphRun) and loaded.source_text == ""
