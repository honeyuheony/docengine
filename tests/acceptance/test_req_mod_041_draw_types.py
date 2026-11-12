"""REQ-MOD-041: 그릴 대상 종류는 글자 조각, 선, 면(단색·그레이디언트·무늬), 그림, 벡터 경로, 잘라내기 영역이다."""

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[2]
SCHEMA: dict[str, Any] = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
DRAW_ITEM = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/draw_item"})

pytestmark = pytest.mark.schema

IMAGE = {
    "type": "image",
    "element": "s0.p3.c0",
    "box": [72.0, 200.0, 172.0, 260.0],
    "ref": "a" * 64,
    "media_type": "image/png",
}
LINEAR = {
    "type": "fill",
    "element": "decoration",
    "box": [0.0, 0.0, 10.0, 10.0],
    "paint": {
        "style": "linear",
        "angle": 90.0,
        "stops": [{"offset": 0.0, "color": "#ffffff"}, {"offset": 1.0, "color": "#000000"}],
    },
}

HATCH: dict[str, Any] = {
    "type": "fill",
    "element": "decoration",
    "box": [10.0, 20.0, 22.0, 26.0],
    "hatch": {"kind": "vertical", "color": "#0099ff", "spacing": 4.0, "origin": [0.0, 1.0]},
}


def test_draw_item_types_are_the_six_kinds() -> None:
    types = [
        SCHEMA["$defs"][ref["$ref"].split("/")[-1]]["properties"]["type"]["const"]
        for ref in SCHEMA["$defs"]["draw_item"]["oneOf"]
    ]
    assert types == ["glyph_run", "line", "fill", "image", "path", "clip"]


def test_image_item_is_valid() -> None:
    assert DRAW_ITEM.is_valid(IMAGE)


def test_gradient_fill_is_valid() -> None:
    assert DRAW_ITEM.is_valid(LINEAR)


def test_gradient_with_one_stop_is_rejected() -> None:
    one_stop = {**LINEAR, "paint": {"style": "radial", "stops": [{"offset": 0.0, "color": "#ffffff"}]}}
    assert not DRAW_ITEM.is_valid(one_stop)


def test_solid_fill_without_color_is_rejected() -> None:
    assert not DRAW_ITEM.is_valid({**LINEAR, "paint": {"style": "solid"}})


def test_unknown_draw_type_is_rejected() -> None:
    assert not DRAW_ITEM.is_valid({**IMAGE, "type": "text"})


def test_nested_clip_is_valid() -> None:
    clip = {
        "type": "clip",
        "element": "decoration",
        "d": "M0 0 H10 V10 Z",
        "items": [{"type": "clip", "element": "decoration", "d": "M0 0 H5 V5 Z", "items": [IMAGE]}],
    }
    assert DRAW_ITEM.is_valid(clip)


def test_hatch_fill_without_paint_is_valid() -> None:
    assert DRAW_ITEM.is_valid(HATCH)


def test_fill_without_paint_and_hatch_is_rejected() -> None:
    assert not DRAW_ITEM.is_valid({key: value for key, value in HATCH.items() if key != "hatch"})


def test_unknown_hatch_kind_is_rejected() -> None:
    assert not DRAW_ITEM.is_valid({**HATCH, "hatch": {**HATCH["hatch"], "kind": "dots"}})
