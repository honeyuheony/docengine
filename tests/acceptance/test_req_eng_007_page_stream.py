"""REQ-ENG-007: 형식 엔진은 쪽 모델을 쪽 순서대로 내보내고, 호출자는 문서 전체가 끝나기 전에 첫 쪽을 받는다."""

import time
from pathlib import Path

import pytest
from test_req_eng_001_engine_interface import PDF_BYTES, blank_page, canonical_of

from docengine.engines import Engine, EngineContext, EngineOptions, EngineRegistry, run
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode


class GatedEngine(Engine):
    """첫 쪽을 낸 뒤 호출자가 만든 표시 파일이 생겨야 나머지 쪽을 낸다."""

    name = "gated"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def __init__(self, gate: Path, page_count: int) -> None:
        self.gate = gate
        self.page_count = page_count

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.emit_page(blank_page(1))
        deadline = time.monotonic() + 10.0
        while not self.gate.exists():
            if time.monotonic() > deadline:
                raise ParseError(ErrorCode.CORRUPT, "호출자가 첫 쪽을 받기 전에 문서 전체를 기다렸다")
            time.sleep(0.01)
        for number in range(2, self.page_count + 1):
            ctx.emit_page(blank_page(number))
        return canonical_of(self.name, FormatCode.PDF)


class OutOfOrderEngine(Engine):
    name = "out-of-order"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.emit_page(blank_page(2))
        ctx.emit_page(blank_page(1))
        return canonical_of(self.name, FormatCode.PDF)


class ReturnedPagesEngine(Engine):
    name = "returned-pages"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        return canonical_of(self.name, FormatCode.PDF, pages=(blank_page(1), blank_page(2)))


def registry_with(engine: Engine) -> EngineRegistry:
    registry = EngineRegistry()
    registry.register(engine)
    return registry


def test_req_eng_007_first_page_arrives_before_document_finishes(tmp_path: Path) -> None:
    gate = tmp_path / "first-page-received"
    stream = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(GatedEngine(gate, page_count=4)))
    pages = iter(stream)
    assert next(pages).page == 1
    gate.touch()
    assert [p.page for p in pages] == [2, 3, 4]
    result = stream.result()
    assert result.pages is not None and [p.page for p in result.pages] == [1, 2, 3, 4]


def test_req_eng_007_pages_arrive_in_order(tmp_path: Path) -> None:
    gate = tmp_path / "open"
    gate.touch()
    stream = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(GatedEngine(gate, page_count=30)))
    assert [p.page for p in stream] == list(range(1, 31))


def test_req_eng_007_out_of_order_page_is_rejected() -> None:
    with pytest.raises(ParseError) as info:
        run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(OutOfOrderEngine())).result()
    assert info.value.code is ErrorCode.ENGINE_CRASH
    assert "쪽 순서" in info.value.message


def test_req_eng_007_returned_pages_are_streamed_in_order() -> None:
    stream = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(ReturnedPagesEngine()))
    assert [p.page for p in stream] == [1, 2]
    result = stream.result()
    assert result.pages is not None and [p.page for p in result.pages] == [1, 2]
