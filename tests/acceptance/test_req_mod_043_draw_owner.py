"""REQ-MOD-043: 모든 그릴 대상은 만든 요소의 id를 가지고, 요소에 속하지 않는 대상은 decoration으로 표시한다."""

import dataclasses
from pathlib import Path

import pytest

from docengine.model import Page, from_json, invariant_problems

REPO = Path(__file__).resolve().parents[2]
SAMPLE_TEXT = (REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json").read_text(encoding="utf-8")

pytestmark = pytest.mark.schema


def test_sample_has_no_invariant_problems() -> None:
    assert invariant_problems(from_json(SAMPLE_TEXT)) == []


def test_draw_item_pointing_to_missing_element_is_reported() -> None:
    canonical = from_json(SAMPLE_TEXT)
    assert canonical.pages is not None
    page = canonical.pages[0]
    orphan = dataclasses.replace(page.items[0], element="s9.p9")
    broken_page: Page = dataclasses.replace(page, items=(orphan, *page.items[1:]))
    broken = dataclasses.replace(canonical, pages=(broken_page,))
    assert invariant_problems(broken) == [
        "쪽 0 그릴 대상이 없는 요소 s9.p9를 가리킨다",
        "s0.p0.c0/p0: 글자 조각 pg0.g6의 소유 요소가 다르다",
    ]
