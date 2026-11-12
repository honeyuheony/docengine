"""REQ-ENG-004: 형식마다 풀린 크기, 기록 수, 쪽 수, 처리 시간 상한을 건다. 넘으면 LIMIT_EXCEEDED로 멈춘다."""

import io
import time
import zipfile
from collections.abc import Callable

import pytest
from test_req_eng_001_engine_interface import PDF_BYTES, blank_page, canonical_of
from test_req_eng_002_signature import content_types

from docengine.engines import (
    DEFAULT_LIMITS,
    Engine,
    EngineContext,
    EngineOptions,
    EngineRegistry,
    LimitGuard,
    Limits,
    run,
)
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode

#: TH-52의 상한(300초, 넘으면 TIMEOUT). 엔진 상한은 이보다 먼저 끝나야 한다.
TH52_CEILING_SECONDS = 300.0
SMALL = Limits(max_expanded_bytes=4 << 20, max_records=10_000, max_pages=50, max_seconds=3.0)


def zip_bomb() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types("wordprocessingml.document.main"))
        archive.writestr("word/document.xml", b"\0" * (64 << 20))
    return buffer.getvalue()


class ZipBombEngine(Engine):
    name = "zip-bomb"
    version = "0"
    formats = frozenset({FormatCode.DOCX})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            ctx.guard.read_zip_member(archive, "word/document.xml")
        return canonical_of(self.name, FormatCode.DOCX)


class CyclicReferenceEngine(Engine):
    name = "cyclic"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        references = {"1 0 R": "2 0 R", "2 0 R": "3 0 R", "3 0 R": "1 0 R"}
        current = "1 0 R"
        while True:
            ctx.guard.add_records(1)
            current = references[current]


class HugeTableEngine(Engine):
    name = "huge-table"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        for _row in range(1_000_000):
            ctx.guard.add_records(1000)
        return canonical_of(self.name, FormatCode.PDF)


class PageFloodEngine(Engine):
    name = "page-flood"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        for number in range(1, 1_000_000):
            ctx.emit_page(blank_page(number))
        return canonical_of(self.name, FormatCode.PDF)


class CooperativeSlowEngine(Engine):
    name = "slow-cooperative"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        while True:
            time.sleep(0.05)
            ctx.guard.check_time()


class StuckEngine(Engine):
    name = "stuck"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        while True:
            time.sleep(0.05)


class ThreePagesEngine(Engine):
    name = "three-pages"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        for number in (1, 2, 3):
            ctx.emit_page(blank_page(number))
        return canonical_of(self.name, FormatCode.PDF)


def run_with(engine: Engine, payload: bytes, filename: str, limits: Limits) -> tuple[ParseError, float]:
    registry = EngineRegistry()
    registry.register(engine)
    started = time.monotonic()
    with pytest.raises(ParseError) as info:
        run(payload, filename, EngineOptions(limits=limits), registry=registry).result()
    return info.value, time.monotonic() - started


def assert_limit_exceeded(error: ParseError, elapsed: float, limits: Limits) -> None:
    assert error.code is ErrorCode.LIMIT_EXCEEDED, error
    assert elapsed < limits.max_seconds + 5.0 < TH52_CEILING_SECONDS


def test_req_eng_004_zip_bomb_stops_at_expanded_size() -> None:
    error, elapsed = run_with(ZipBombEngine(), zip_bomb(), "bomb.docx", SMALL)
    assert_limit_exceeded(error, elapsed, SMALL)
    assert "풀린 크기" in error.message


def test_req_eng_004_cyclic_reference_stops_at_record_count() -> None:
    error, elapsed = run_with(CyclicReferenceEngine(), PDF_BYTES, "cycle.pdf", SMALL)
    assert_limit_exceeded(error, elapsed, SMALL)
    assert "기록 수" in error.message


def test_req_eng_004_huge_table_stops_at_record_count() -> None:
    error, elapsed = run_with(HugeTableEngine(), PDF_BYTES, "table.pdf", SMALL)
    assert_limit_exceeded(error, elapsed, SMALL)
    assert "기록 수" in error.message


def test_req_eng_004_page_flood_stops_at_page_count() -> None:
    error, elapsed = run_with(PageFloodEngine(), PDF_BYTES, "pages.pdf", SMALL)
    assert_limit_exceeded(error, elapsed, SMALL)
    assert "쪽 수" in error.message


def test_req_eng_004_cooperative_engine_stops_at_processing_time() -> None:
    limits = Limits(max_expanded_bytes=1 << 20, max_records=100, max_pages=10, max_seconds=1.0)
    error, elapsed = run_with(CooperativeSlowEngine(), PDF_BYTES, "slow.pdf", limits)
    assert_limit_exceeded(error, elapsed, limits)
    assert elapsed >= limits.max_seconds
    assert "처리 시간" in error.message


def test_req_eng_004_stuck_engine_is_stopped_by_worker() -> None:
    limits = Limits(max_expanded_bytes=1 << 20, max_records=100, max_pages=10, max_seconds=1.0)
    error, elapsed = run_with(StuckEngine(), PDF_BYTES, "stuck.pdf", limits)
    assert_limit_exceeded(error, elapsed, limits)
    assert elapsed >= limits.max_seconds
    assert "처리 시간" in error.message


def test_req_eng_004_every_format_has_limits_below_th52_ceiling() -> None:
    assert set(DEFAULT_LIMITS) == set(FormatCode)
    for fmt, limits in DEFAULT_LIMITS.items():
        assert 0 < limits.max_seconds < TH52_CEILING_SECONDS, fmt
        assert limits.max_expanded_bytes > 0 and limits.max_records > 0 and limits.max_pages > 0, fmt


@pytest.mark.parametrize(
    ("spend", "label"),
    [
        (lambda g: g.add_expanded(11), "풀린 크기"),
        (lambda g: g.add_records(11), "기록 수"),
        (lambda g: [g.add_page() for _ in range(11)], "쪽 수"),
    ],
)
def test_req_eng_004_guard_raises_only_past_limit(spend: Callable[[LimitGuard], object], label: str) -> None:
    limits = Limits(max_expanded_bytes=10, max_records=10, max_pages=10, max_seconds=60.0)
    exact = LimitGuard(limits)
    exact.add_expanded(10)
    exact.add_records(10)
    for _ in range(10):
        exact.add_page()
    guard = LimitGuard(limits)
    with pytest.raises(ParseError) as info:
        spend(guard)
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED
    assert label in info.value.message


def test_req_eng_004_guard_time_uses_clock() -> None:
    now = [0.0]
    guard = LimitGuard(Limits(1, 1, 1, max_seconds=2.0), clock=lambda: now[0])
    now[0] = 1.9
    guard.check_time()
    now[0] = 2.1
    with pytest.raises(ParseError) as info:
        guard.check_time()
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_004_read_zip_member_within_limit_returns_bytes() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a.xml", b"x" * 1000)
    guard = LimitGuard(SMALL)
    with zipfile.ZipFile(buffer) as archive:
        assert guard.read_zip_member(archive, "a.xml") == b"x" * 1000


def test_req_eng_004_normal_run_is_not_limited() -> None:
    registry = EngineRegistry()
    registry.register(ThreePagesEngine())
    result = run(PDF_BYTES, "a.pdf", EngineOptions(limits=SMALL), registry=registry).result()
    assert result.pages is not None and [p.page for p in result.pages] == [1, 2, 3]
