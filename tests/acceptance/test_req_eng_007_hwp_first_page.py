"""REQ-ENG-007: hwp5 엔진은 문서 전체를 조판하고 요소 트리를 다 만들기 전에 첫 쪽 모델을 넘긴다."""

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest
from rea_hwp.render.layout import DocumentLayout

from docengine.engines.hwp import convert
from docengine.engines.hwp.document import TreeBuilder
from docengine.model import Canonical, EngineLog, Page

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
#: 구역 하나, 242쪽, 각주·여러 쪽 표.
LONG = "oss/rhwp/task1725__text_footnote_tail_overpagination.hwp"


@dataclass
class FirstPage:
    page: Page
    #: 첫 쪽을 받았을 때까지 rea-hwp가 만든 쪽 수.
    laid_out: int
    #: 첫 쪽을 받았을 때까지 요소 id를 정한 원본 위치 수.
    located: int


def _data() -> bytes:
    path = CORPUS / LONG
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path.read_bytes()


def _streamed(monkeypatch: pytest.MonkeyPatch) -> tuple[FirstPage, list[Page], Canonical, TreeBuilder]:
    laid_out = 0
    builders: list[TreeBuilder] = []
    new_page = DocumentLayout.new_page
    builder_init = TreeBuilder.__init__

    def counting(self: DocumentLayout, geometry: Any) -> Any:
        nonlocal laid_out
        laid_out += 1
        return new_page(self, geometry)

    def capturing(self: TreeBuilder, *args: Any) -> None:
        builder_init(self, *args)
        builders.append(self)

    monkeypatch.setattr(DocumentLayout, "new_page", counting)
    monkeypatch.setattr(TreeBuilder, "__init__", capturing)
    emitted: list[Page] = []
    first: list[FirstPage] = []

    def emit(page: Page) -> None:
        if not emitted:
            first.append(FirstPage(page, laid_out, len(builders[0].located)))
        emitted.append(page)

    canonical = convert(_data(), emit_page=emit).canonical
    return first[0], emitted, canonical, builders[0]


def _without_timings(canonical: Canonical) -> Canonical:
    log = canonical.engine_log
    return replace(canonical, engine_log=EngineLog(log.engines, log.fallback_used, ()))


def test_req_eng_007_hwp_first_page_arrives_before_later_pages_are_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    first, _, canonical, _ = _streamed(monkeypatch)
    assert canonical.pages is not None
    assert first.page.page == 1
    assert first.laid_out <= 10 < len(canonical.pages)


def test_req_eng_007_hwp_first_page_arrives_before_element_tree_is_built(monkeypatch: pytest.MonkeyPatch) -> None:
    first, _, _, builder = _streamed(monkeypatch)
    assert first.located * 10 < len(builder.located)


def test_req_eng_007_hwp_streamed_result_equals_result_without_emit_page(monkeypatch: pytest.MonkeyPatch) -> None:
    _, emitted, canonical, _ = _streamed(monkeypatch)
    assert canonical.pages is not None
    assert emitted == list(canonical.pages)
    assert _without_timings(canonical) == _without_timings(convert(_data()).canonical)
