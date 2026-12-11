import dataclasses
import json
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from docengine import model

# 스키마 $defs 이름 → 정본 자료형. 손으로 쓴 스키마와 자료형의 필드·필수 목록을 맞대어 본다.
DEF_TYPES: dict[str, type[Any]] = {
    "result_version": model.ResultVersion,
    "protection": model.Protection,
    "metadata": model.Metadata,
    "anchor": model.Anchor,
    "font_usage": model.FontUsage,
    "figure": model.Figure,
    "figure_text": model.FigureText,
    "grid_anchor": model.GridAnchor,
    "flow_anchor": model.FlowAnchor,
    "text_run": model.TextRun,
    "glyph_map_entry": model.GlyphMapEntry,
    "note_ref": model.NoteRef,
    "heading_info": model.HeadingInfo,
    "list_item_info": model.ListItemInfo,
    "numbering_info": model.NumberingInfo,
    "table_info": model.TableInfo,
    "border": model.Border,
    "borders": model.Borders,
    "cell_info": model.CellInfo,
    "element": model.Element,
    "key_value": model.KeyValue,
    "document": model.Document,
    "gradient_stop": model.GradientStop,
    "paint": model.Paint,
    "hatch": model.Hatch,
    "stroke": model.Stroke,
    "glyph_run": model.GlyphRun,
    "line": model.Line,
    "fill": model.Fill,
    "image": model.Image,
    "path": model.VectorPath,
    "clip": model.Clip,
    "page": model.Page,
    "cell_format": model.CellFormat,
    "grid_cell": model.GridCell,
    "column_width": model.ColumnWidth,
    "row_height": model.RowHeight,
    "sheet": model.Sheet,
    "warning": model.WarningRecord,
    "engine_info": model.EngineInfo,
    "stage_timing": model.StageTiming,
    "engine_log": model.EngineLog,
    "page_signals": model.PageSignals,
    "document_part": model.DocumentPart,
    "page_part": model.PagePart,
}
DRAW_TYPES = {"glyph_run", "line", "fill", "image", "path", "clip"}


def _json_keys(cls: type[Any]) -> set[str]:
    return {f.name for f in dataclasses.fields(cls)}


def _required_keys(cls: type[Any]) -> set[str]:
    return {
        f.name
        for f in dataclasses.fields(cls)
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    }


def test_every_object_def_is_mapped(schema: dict[str, Any]) -> None:
    object_defs = {name for name, d in schema["$defs"].items() if d.get("type") == "object"}
    assert object_defs == set(DEF_TYPES)


@pytest.mark.parametrize("name", sorted(DEF_TYPES))
def test_def_properties_equal_dataclass_fields(schema: dict[str, Any], name: str) -> None:
    extra = {"type"} if name in DRAW_TYPES else set()
    assert set(schema["$defs"][name]["properties"]) == _json_keys(DEF_TYPES[name]) | extra
    assert schema["$defs"][name]["additionalProperties"] is False


@pytest.mark.parametrize("name", sorted(DEF_TYPES))
def test_def_required_equals_fields_without_default(schema: dict[str, Any], name: str) -> None:
    extra = {"type"} if name in DRAW_TYPES else set()
    assert set(schema["$defs"][name].get("required", [])) == _required_keys(DEF_TYPES[name]) | extra


def test_canonical_top_level_matches_dataclass(schema: dict[str, Any]) -> None:
    assert set(schema["properties"]) == _json_keys(model.Canonical)
    assert set(schema["required"]) == _required_keys(model.Canonical)


def test_sample_fixture_is_valid(schema: dict[str, Any], sample_text: str) -> None:
    errors = [f"{list(e.path)}: {e.message}" for e in Draft202012Validator(schema).iter_errors(json.loads(sample_text))]
    assert errors == []


def test_furniture_root_must_be_furniture_kind(schema: dict[str, Any], sample_text: str) -> None:
    broken = json.loads(sample_text)
    broken["document"]["furniture"][0]["kind"] = "paragraph"
    assert not Draft202012Validator(schema).is_valid(broken)


def test_notes_root_must_be_footnote_or_endnote(schema: dict[str, Any], sample_text: str) -> None:
    broken = json.loads(sample_text)
    broken["document"]["notes"][0]["kind"] = "comment"
    assert not Draft202012Validator(schema).is_valid(broken)


def test_table_cell_without_borders_is_rejected(schema: dict[str, Any], sample_text: str) -> None:
    broken = json.loads(sample_text)
    del broken["document"]["body"][0]["children"][2]["children"][0]["cell"]["borders"]
    assert not Draft202012Validator(schema).is_valid(broken)


def test_uppercase_color_is_rejected(schema: dict[str, Any], sample_text: str) -> None:
    broken = json.loads(sample_text)
    broken["pages"][0]["items"][0]["color"] = "#ABCDEF"
    assert not Draft202012Validator(schema).is_valid(broken)
