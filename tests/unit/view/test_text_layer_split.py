import gc
import weakref
from functools import cache
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine.engines.hwp import convert
from docengine.model import Canonical, from_json
from docengine.view import text_layer
from docengine.view.text_layer import _page_segments, _reading_order, _segments_by_page, _selected_segments

SAMPLE = Path(__file__).parents[1] / "model" / "fixtures" / "sample_canonical.json"
#: 19쪽 표 문서. 쪽을 넘는 문단과 표 칸 글이 있다.
MANY_PAGES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


@cache
def many_pages() -> Canonical:
    return convert((corpus_root() / MANY_PAGES).read_bytes()).canonical


def per_page_rescan(canonical: Canonical, page: int) -> list[object]:
    return list(_selected_segments(_reading_order(canonical), canonical.pages or (), page))


def test_split_is_built_once_per_canonical_object() -> None:
    canonical = from_json(SAMPLE.read_text(encoding="utf-8"))
    assert _segments_by_page(canonical) is _segments_by_page(canonical)


def test_split_does_not_keep_the_canonical_alive() -> None:
    canonical = from_json(SAMPLE.read_text(encoding="utf-8"))
    _segments_by_page(canonical)
    reference = weakref.ref(canonical)
    del canonical
    gc.collect()
    assert reference() is None


def test_split_is_dropped_with_its_canonical() -> None:
    canonical = from_json(SAMPLE.read_text(encoding="utf-8"))
    element, segment = next(pair for pairs in _segments_by_page(canonical).values() for pair in pairs)
    held = [weakref.ref(element), weakref.ref(segment)]
    del canonical, element, segment
    gc.collect()
    assert text_layer._latest_split is None
    assert [reference() for reference in held] == [None, None]


def test_sample_page_segments_match_per_page_rescan() -> None:
    canonical = from_json(SAMPLE.read_text(encoding="utf-8"))
    for page in canonical.pages or ():
        assert list(_page_segments(canonical, page.page)) == per_page_rescan(canonical, page.page)


@pytest.mark.corpus
def test_every_page_segments_match_per_page_rescan() -> None:
    canonical = many_pages()
    assert len(canonical.pages or ()) > 1
    for page in canonical.pages or ():
        assert list(_page_segments(canonical, page.page)) == per_page_rescan(canonical, page.page)
