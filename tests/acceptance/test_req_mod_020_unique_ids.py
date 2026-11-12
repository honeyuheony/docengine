"""REQ-MOD-020: 모든 요소는 문서 안에서 유일한 요소 id를 가진다."""

import dataclasses
from pathlib import Path

import pytest

from docengine.model import duplicate_ids, from_json, iter_all_elements

REPO = Path(__file__).resolve().parents[2]
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")

pytestmark = pytest.mark.schema


def test_sample_has_no_duplicate_ids() -> None:
    canonical = from_json(SAMPLE_TEXT)
    ids = [e.id for e in iter_all_elements(canonical.document)]
    assert len(ids) == 16
    assert duplicate_ids(canonical.document) == []


def test_id_repeated_between_body_and_notes_is_reported() -> None:
    canonical = from_json(SAMPLE_TEXT)
    note = canonical.document.notes[0]
    clash = dataclasses.replace(note, id="s0.p1")
    document = dataclasses.replace(canonical.document, notes=(clash,))
    assert duplicate_ids(document) == ["s0.p1"]
