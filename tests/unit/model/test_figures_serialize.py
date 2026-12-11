"""스키마 1.1의 Canonical.figures: 1.0 정본 읽기, 1.1 왕복, 스키마 검사, 나눠 저장하기."""

import dataclasses
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    Figure,
    FigureText,
    Kind,
    OcrOutcome,
    from_json,
    merge_json,
    split_json,
    to_json,
)

BASELINE = Path(__file__).resolve().parents[2] / "baseline"

READ = Figure(
    element="s0.p3.c0",
    owner_kind=Kind.TEXT_BOX,
    ref="a" * 64,
    media_type="image/png",
    byte_size=4309,
    pixel_width=260,
    pixel_height=50,
    pages=(1, 2),
    shown_box=(56.5, 28.75, 200.5, 56.25),
    draw_count=2,
    ref_count=1,
    furniture=False,
    glyphs_over=2,
    text=FigureText(
        OcrOutcome.READ,
        chars=4,
        lines=1,
        mean_confidence=0.9,
        text_area_ratio=0.25,
        elements=("s0.p3.c0/ocr1.0",),
    ),
)
UNKNOWN_OWNER = dataclasses.replace(
    READ, element="s0.p9.c0", owner_kind=None, pixel_width=None, pixel_height=None, text=FigureText(OcrOutcome.SMALL)
)


def with_figures(sample: Canonical) -> Canonical:
    return dataclasses.replace(sample, schema_version=SCHEMA_VERSION, figures=(READ, UNKNOWN_OWNER))


def test_version_1_0_sample_reads_with_no_figures(sample_text: str) -> None:
    assert json.loads(sample_text)["schema_version"] == "1.0"
    assert from_json(sample_text).figures == ()


def test_version_1_0_baseline_before_fonts_reads_with_no_figures() -> None:
    old = (BASELINE / "canonical_v1_0_before_fonts.json").read_text("utf-8")
    assert from_json(old).figures == ()


def test_canonical_without_figures_writes_no_figures_key(sample: Canonical) -> None:
    assert "figures" not in json.loads(to_json(sample))


def test_figures_round_trip_through_json(sample: Canonical) -> None:
    canonical = with_figures(sample)
    text = to_json(canonical)
    assert from_json(text) == canonical
    assert to_json(from_json(text)) == text


def test_figure_writes_unknown_owner_and_pixel_size_as_null(sample: Canonical) -> None:
    written = json.loads(to_json(with_figures(sample)))["figures"][1]
    assert written["owner_kind"] is None
    assert written["pixel_width"] is None and written["pixel_height"] is None
    assert written["text"] == {"outcome": "small"}


def test_canonical_with_figures_is_valid_against_the_schema(sample: Canonical, schema: dict[str, Any]) -> None:
    written = json.loads(to_json(with_figures(sample)))
    errors = [f"{list(e.path)}: {e.message}" for e in Draft202012Validator(schema).iter_errors(written)]
    assert errors == []


def test_schema_rejects_an_outcome_outside_the_agreed_set(sample: Canonical, schema: dict[str, Any]) -> None:
    written = json.loads(to_json(with_figures(sample)))
    written["figures"][0]["text"]["outcome"] = "seen"
    assert not Draft202012Validator(schema).is_valid(written)


def test_split_and_merge_keep_figures(sample: Canonical) -> None:
    canonical = with_figures(sample)
    document_text, page_text = split_json(canonical)
    assert "figures" in json.loads(document_text)
    assert merge_json(document_text, page_text) == canonical
