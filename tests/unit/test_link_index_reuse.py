"""연결 조회 색인은 같은 정본 객체에서만 재사용한다."""

import dataclasses
import gc
import weakref
from pathlib import Path

import pytest

from docengine.link import _elements, _runs, locate
from docengine.model import Canonical, Element, from_json, iter_all_elements

SAMPLE = Path(__file__).parent / "model" / "fixtures" / "sample_canonical.json"


def canonical() -> Canonical:
    return from_json(SAMPLE.read_text(encoding="utf-8"))


def test_same_object_reuses_the_index() -> None:
    document = canonical()
    assert _elements(document) is _elements(document)
    assert _runs(document) is _runs(document)


def test_equal_but_different_object_gets_its_own_index() -> None:
    first, second = canonical(), canonical()
    assert first == second
    built = _elements(first)
    assert _elements(second) is not built


def test_replaced_canonical_answers_from_its_own_elements() -> None:
    document = canonical()
    target = next(e for e in iter_all_elements(document.document) if e.anchors)
    before = locate(document, target.id)
    assert before
    replaced = dataclasses.replace(document, document=dataclasses.replace(document.document, body=()))
    with pytest.raises(KeyError):
        locate(replaced, target.id)
    assert locate(document, target.id) == before


def test_index_does_not_keep_the_canonical_alive() -> None:
    document = canonical()
    _elements(document)
    reference = weakref.ref(document)
    del document
    gc.collect()
    assert reference() is None


def test_index_is_dropped_with_its_canonical() -> None:
    document = canonical()
    element = next(iter(_elements(document).values()))
    _run_id, (_page, run) = next(iter(_runs(document).items()))
    held = [weakref.ref(element), weakref.ref(run)]
    del document, element, run
    gc.collect()
    assert _elements._latest is None and _runs._latest is None
    assert [reference() for reference in held] == [None, None]


def test_element_is_frozen_so_the_index_cannot_go_stale() -> None:
    assert Element.__dataclass_params__.frozen and Canonical.__dataclass_params__.frozen  # type: ignore[attr-defined]
