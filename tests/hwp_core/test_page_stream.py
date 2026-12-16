"""조판이 지나간 쪽부터 차례로 넘기는 render_pages(on_page=...).

말뭉치(REA_HWP_CORPUS)가 있어야 한다.
"""

from __future__ import annotations

import hashlib

import pytest
from corpus_paths import CORPUS_ROOT

from docengine.engines.hwp.binary import HwpDocument
from docengine.engines.hwp_layout import Page, render_pages
from docengine.engines.hwp_layout.layout import DocumentLayout

#: 구역 하나, 242쪽, 각주·여러 쪽 표. 쪽을 일찍 넘길 수 있다.
LONG = "oss/rhwp/task1725__text_footnote_tail_overpagination.hwp"
#: 꼬리말에 전체 쪽 수(「8/8」)와 확장 바탕쪽이 있다. 문서 끝까지 조판해야 쪽을 넘길 수 있다.
TOTAL_PAGES = "oss/rhwp/exam_eng.hwp"


def _open(relative: str) -> HwpDocument:
    path = CORPUS_ROOT / relative
    assert path.is_file(), f"{path}가 없다. REA_HWP_CORPUS에 공개 말뭉치 폴더를 준다."
    return HwpDocument.open(path)


def _streamed(relative: str, monkeypatch: pytest.MonkeyPatch) -> tuple[list[Page], list[tuple[Page, int]]]:
    """(돌려받은 쪽 목록, [(넘겨받은 쪽, 그때까지 만든 쪽 수)])."""
    created = 0
    original = DocumentLayout.new_page

    def counting(self, geometry):
        nonlocal created
        created += 1
        return original(self, geometry)

    monkeypatch.setattr(DocumentLayout, "new_page", counting)
    received: list[tuple[Page, int]] = []
    pages = render_pages(_open(relative), on_page=lambda page: received.append((page, created)))
    return pages, received


def _digest(pages: list[Page]) -> list[str]:
    return [
        hashlib.sha256(repr((p.number, p.items, p.text_lines, p.item_sources, p.cell_boxes)).encode()).hexdigest()
        for p in pages
    ]


def test_on_page_receives_every_returned_page_in_order(monkeypatch):
    pages, received = _streamed(LONG, monkeypatch)
    assert len(pages) > 200
    assert [id(page) for page, _ in received] == [id(page) for page in pages]


def test_first_page_arrives_before_later_pages_are_laid_out(monkeypatch):
    pages, received = _streamed(LONG, monkeypatch)
    assert received[0][1] <= 10 < len(pages)


def test_streamed_pages_equal_pages_laid_out_without_on_page(monkeypatch):
    pages, _ = _streamed(LONG, monkeypatch)
    assert _digest(pages) == _digest(render_pages(_open(LONG)))


def test_total_page_count_document_hands_pages_over_after_layout(monkeypatch):
    pages, received = _streamed(TOTAL_PAGES, monkeypatch)
    assert [page.number for page, _ in received] == [page.number for page in pages]
    assert {count for _, count in received} == {len(pages)}
