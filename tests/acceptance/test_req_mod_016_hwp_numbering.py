"""REQ-MOD-010·016: hwp5 문단의 목록 항목과 번호 체계. 공개 정답이 없어 한글 인쇄 PDF에 표지가 있는지로 판정한다."""

import os
import re
from functools import cache
from pathlib import Path

import pymupdf
import pytest

from docengine.engines.hwp import convert
from docengine.model import Canonical, Element, MarkerType, iter_all_elements

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
HEADS = "oss/rhwp/hwpctl_API_v2.4"
BULLETS = "oss/pyhwp/tests__hwp5_tests__fixtures__lists"
TYPED_LAW = "public/law_18543285"
#: 표지가 정답 쪽에 있어야 하는 비율의 하한. 결과를 보기 전에 정했다.
MARKER_FOUND_MIN = 0.98


@cache
def canonical_of(name: str) -> Canonical:
    return convert((CORPUS / f"{name}.hwp").read_bytes()).canonical


def numbered(name: str) -> list[Element]:
    return [e for e in iter_all_elements(canonical_of(name).document) if e.numbering]


@pytest.mark.parametrize("name", [HEADS, BULLETS])
def test_req_mod_016_markers_are_printed_on_the_reference_page(name: str) -> None:
    pdf = pymupdf.open(CORPUS / "ref2022" / f"{name}.pdf")
    pages = [re.sub(r"\s", "", page.get_text()) for page in pdf]
    found = numbered(name)
    assert found
    printed = sum(
        re.sub(r"\s", "", e.numbering.marker) in pages[e.anchors[0].page - 1]
        for e in found
        if e.numbering and e.anchors
    )
    assert printed / len(found) >= MARKER_FOUND_MIN


def test_req_mod_016_automatic_number_is_not_in_the_element_text() -> None:
    automatic = [
        e for e in numbered(HEADS) if e.numbering and not (e.text or "").lstrip().startswith(e.numbering.marker)
    ]
    assert automatic
    assert {e.numbering.scheme for e in automatic if e.numbering} & {"decimal", "decimal_dotted"}


def test_req_mod_016_automatic_number_depth_follows_the_paragraph_level() -> None:
    by_marker = {e.numbering.marker: e.numbering for e in numbered(HEADS) if e.numbering}
    assert by_marker["1."].depth == 0
    assert by_marker["1.1."].depth == 1


def test_req_mod_010_bullet_paragraphs_have_marker_and_depth() -> None:
    items = [e for e in iter_all_elements(canonical_of(BULLETS).document) if e.list_item]
    assert items
    assert {e.list_item.marker_type for e in items if e.list_item} & {MarkerType.BULLET, MarkerType.NUMBER}
    assert all(e.list_item.marker for e in items if e.list_item)
    assert len({e.list_item.depth for e in items if e.list_item}) >= 2


def test_req_mod_016_marked_paragraphs_keep_their_kind_for_text_layer_and_link() -> None:
    elements = list(iter_all_elements(canonical_of(TYPED_LAW).document))
    typed = [e for e in elements if e.list_item or e.numbering]
    assert all(e.kind.value in {"paragraph", "heading"} for e in typed)
