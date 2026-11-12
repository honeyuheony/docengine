import dataclasses
import json

import pytest

from docengine.model import Canonical, Page, from_json, to_json


def test_output_keys_are_sorted_at_every_level(sample: Canonical) -> None:
    def assert_sorted(value: object) -> None:
        if isinstance(value, dict):
            assert list(value) == sorted(value)
            for child in value.values():
                assert_sorted(child)
        elif isinstance(value, list):
            for child in value:
                assert_sorted(child)

    assert_sorted(json.loads(to_json(sample)))


def test_output_is_compact_utf8_without_escapes(sample: Canonical) -> None:
    text = to_json(sample)
    assert "\\u" not in text
    assert "보고서" in text
    assert ": " not in text and ", " not in text


def test_indent_option_changes_only_whitespace(sample: Canonical) -> None:
    assert json.loads(to_json(sample, indent=2)) == json.loads(to_json(sample))
    assert "\n  " in to_json(sample, indent=2)


def test_integer_given_for_float_field_is_written_as_float(sample: Canonical) -> None:
    assert sample.pages is not None
    page = dataclasses.replace(sample.pages[0], width=600)  # type: ignore[arg-type]
    text = to_json(dataclasses.replace(sample, pages=(page,)))
    assert '"width":600.0' in text
    assert to_json(from_json(text)) == text


def test_default_values_are_omitted(sample: Canonical) -> None:
    saved = json.loads(to_json(sample))
    paragraph = saved["document"]["body"][0]["children"][1]
    assert "hidden" not in paragraph and "confidence" not in paragraph and "children" not in paragraph


def test_hidden_true_is_written(sample: Canonical) -> None:
    paragraph = dataclasses.replace(sample.document.body[0].children[1], hidden=True)
    siblings = sample.document.body[0].children
    section = dataclasses.replace(sample.document.body[0], children=(siblings[0], paragraph, *siblings[2:]))
    document = dataclasses.replace(sample.document, body=(section,))
    saved = json.loads(to_json(dataclasses.replace(sample, document=document)))
    assert saved["document"]["body"][0]["children"][1]["hidden"] is True


def test_unknown_key_is_rejected(sample_text: str) -> None:
    broken = json.loads(sample_text)
    broken["document"]["body"][0]["colour"] = "red"
    with pytest.raises(ValueError, match="colour"):
        from_json(json.dumps(broken))


def test_missing_required_key_is_rejected(sample_text: str) -> None:
    broken = json.loads(sample_text)
    del broken["document"]["body"][0]["method"]
    with pytest.raises(ValueError, match="method"):
        from_json(json.dumps(broken))


def test_unknown_draw_type_is_rejected(sample_text: str) -> None:
    broken = json.loads(sample_text)
    broken["pages"][0]["items"][0]["type"] = "text"
    with pytest.raises(ValueError, match="text"):
        from_json(json.dumps(broken))


def test_nan_is_rejected(sample: Canonical) -> None:
    assert sample.pages is not None
    page: Page = dataclasses.replace(sample.pages[0], width=float("nan"))
    with pytest.raises(ValueError):
        to_json(dataclasses.replace(sample, pages=(page,)))


def test_glyph_run_decodes_to_typed_tuple(sample: Canonical) -> None:
    assert sample.pages is not None
    first = sample.pages[0].items[0]
    assert type(first).__name__ == "GlyphRun"
    assert first.x == (72.0, 81.0, 90.0)  # type: ignore[union-attr]
