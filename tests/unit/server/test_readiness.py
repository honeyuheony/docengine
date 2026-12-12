"""ReadinessMonitor와 극소 표본 준비 점검 단위 시험."""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

from docengine.engines import Engine, EngineContext, EngineOptions, EngineRegistry
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode
from docengine.server.pool import WorkerPool
from docengine.server.readiness import ReadinessMonitor, probe_samples


def _wait_until(predicate: Any, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.02)


class _FailingPdfEngine(Engine):
    name = "failing-pdf"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        raise ParseError(ErrorCode.CORRUPT, "점검 실패 유도")


class _HangingPdfEngine(Engine):
    name = "hanging-pdf"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        time.sleep(10.0)
        raise ParseError(ErrorCode.CORRUPT, "unreachable")


def _sleep_worker(seconds: float) -> str:
    time.sleep(seconds)
    return "slept"


def test_probe_samples_includes_docx_only_among_libreoffice_formats() -> None:
    samples = probe_samples()
    formats = {fmt for fmt, _, _ in samples}
    assert FormatCode.HWP5 in formats
    assert FormatCode.PDF in formats
    assert FormatCode.DOCX in formats
    assert formats.isdisjoint(
        {
            FormatCode.PPTX,
            FormatCode.XLSX,
            FormatCode.ODT,
            FormatCode.ODP,
            FormatCode.ODS,
            FormatCode.DOC,
            FormatCode.PPT,
            FormatCode.XLS,
        }
    )


def test_readiness_monitor_caches_results_and_never_reconverts_on_response_call() -> None:
    pool = WorkerPool(1, max_jobs_per_worker=50, preload_ocr=False)
    monitor = ReadinessMonitor(pool, interval_seconds=60.0)
    try:
        pool.start()
        monitor.start()
        _wait_until(lambda: monitor.check_count >= 1)
        status1, body1 = monitor.response(draining=False)
        assert status1 == 200
        assert body1["ready"] is True
        assert body1["formats"]["hwp5"]["ok"] is True
        assert body1["formats"]["pdf"]["ok"] is True
        assert body1["checked_at"] is not None
        assert body1["workers"] == 1
        assert body1["replacements"] == 0

        checks_before = monitor.check_count
        checked_at_before = body1["checked_at"]
        for _ in range(5):
            status_n, body_n = monitor.response(draining=False)
            assert status_n == 200
            assert body_n["checked_at"] == checked_at_before
        assert monitor.check_count == checks_before
    finally:
        monitor.stop()
        pool.close()


def test_readiness_monitor_returns_503_when_required_format_fails() -> None:
    registry = EngineRegistry()
    from docengine.engines.hwp import HwpEngine

    registry.register(HwpEngine())
    registry.register(_FailingPdfEngine())
    pool = WorkerPool(1, max_jobs_per_worker=50, preload_ocr=False)
    monitor = ReadinessMonitor(pool, interval_seconds=0.0, registry=registry)
    try:
        pool.start()
        monitor.run_once()
        status, body = monitor.response(draining=False)
        assert status == 503
        assert body["ready"] is False
        assert body["formats"]["hwp5"]["ok"] is True
        assert body["formats"]["pdf"]["ok"] is False
        assert body["formats"]["pdf"]["error"] == "CORRUPT"
    finally:
        monitor.stop()
        pool.close()


def test_readiness_monitor_returns_503_when_draining_or_pool_not_ready() -> None:
    def broken(child_fds: tuple[int, int, int, int]) -> list[str]:
        return [sys.executable, "-c", "import sys; sys.exit(1)"]

    pool = WorkerPool(1, preload_ocr=False, backoff_base=0.05, backoff_max=0.1, worker_command_factory=broken)
    monitor = ReadinessMonitor(pool, interval_seconds=0.0)
    try:
        pool.start()
        monitor.start()
        _wait_until(lambda: not pool.is_ready)
        status, body = monitor.response(draining=False)
        assert status == 503
        assert body["pool_ready"] is False
        assert body["consecutive_start_failures"] >= 3

        pool.set_worker_command_factory(None)
        _wait_until(lambda: monitor.response(draining=False)[0] == 200)

        status_drain, body_drain = monitor.response(draining=True)
        assert status_drain == 503
        assert body_drain["ready"] is False
        assert body_drain["draining"] is True
    finally:
        monitor.stop()
        pool.close()


def test_busy_pool_does_not_flip_ready_to_503() -> None:
    """O2: 풀이 정상 가동 중이고 작업자가 모두 요청 처리로 바빠도 /v1/ready가 503 ENGINE_CRASH로 바뀌지 않는다."""
    pool = WorkerPool(1, max_jobs_per_worker=50, preload_ocr=False)
    monitor = ReadinessMonitor(pool, interval_seconds=0.0, probe_timeout=0.8)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        monitor.run_once()
        assert monitor.response(draining=False)[0] == 200

        # 유일한 작업자 1개를 2.5초 동안 점유한 채 probe_timeout=0.8초로 배경 점검을 돌린다.
        blocker = threading.Thread(target=lambda: pool.call(_sleep_worker, (2.5,), FormatCode.TXT).result())
        blocker.start()
        _wait_until(lambda: pool.snapshot().workers_busy == 1, timeout=5.0)
        try:
            monitor.run_once()
            status, body = monitor.response(draining=False)
            assert status == 200, body
            assert body["ready"] is True
            assert body["formats"]["hwp5"]["ok"] is True
            assert body["formats"]["pdf"]["ok"] is True
        finally:
            blocker.join(timeout=10.0)
    finally:
        monitor.stop()
        pool.close()


def test_hung_probe_inside_worker_returns_503_timeout() -> None:
    """O2: 작업자를 배정받은 뒤 극소 표본 변환 자체가 멈추면 TIMEOUT으로 실패해 503을 돌려준다."""
    registry = EngineRegistry()
    from docengine.engines.hwp import HwpEngine

    registry.register(HwpEngine())
    registry.register(_HangingPdfEngine())
    pool = WorkerPool(1, max_jobs_per_worker=50, preload_ocr=False)
    monitor = ReadinessMonitor(pool, interval_seconds=0.0, registry=registry, probe_timeout=0.8)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        monitor.run_once()
        status, body = monitor.response(draining=False)
        assert status == 503
        assert body["ready"] is False
        assert body["formats"]["pdf"]["ok"] is False
        assert body["formats"]["pdf"]["error"] == "TIMEOUT"
    finally:
        monitor.stop()
        pool.close()
