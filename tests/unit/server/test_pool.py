"""WorkerPool의 사전 기동·재사용·상한 유지·교체·감독·OCR 사전 적재 단위 시험."""

from __future__ import annotations

import mmap
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from docengine.engines import Engine, EngineContext, EngineOptions, EngineRegistry
from docengine.engines.image.models import MODEL_DIR_ENV
from docengine.engines.limits import MEMORY_LIMIT_ENV
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    Document,
    EngineInfo,
    EngineLog,
    EngineRole,
    FormatCode,
    IdStability,
    Metadata,
    ResultVersion,
)
from docengine.server.pool import WorkerPool, _preload_ocr_session

_LEAKED_MMAPS: list[mmap.mmap] = []


def _wait_until(predicate: Any, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.02)


def _worker_pid_and_rlimit(allocate_bytes: int = 0) -> tuple[int, int | None]:
    if allocate_bytes > 0:
        buf = bytearray(allocate_bytes)
        buf[0] = 1
        del buf
    if not sys.platform.startswith("linux"):
        return os.getpid(), None
    import resource

    return os.getpid(), resource.getrlimit(resource.RLIMIT_AS)[0]


def _reserve_persistent_vm(size_bytes: int) -> int:
    _LEAKED_MMAPS.append(mmap.mmap(-1, size_bytes))
    return os.getpid()


def _allocate_bytes(size: int) -> int:
    return len(bytes(size))


def _sleep_and_return_pid(seconds: float) -> int:
    time.sleep(seconds)
    return os.getpid()


def _ocr_session_identity() -> tuple[int, int]:
    from docengine.engines.image.ocr import OnnxPageOcr

    return os.getpid(), id(OnnxPageOcr.from_environment())


class _AllocatingTxtEngine(Engine):
    name = "allocating-txt"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        _allocate_bytes(1 << 30)
        return Canonical(
            schema_version=SCHEMA_VERSION,
            result_version=ResultVersion(document_model=1, page_model=1),
            metadata=Metadata(format=FormatCode.TXT),
            document=Document(body=(), furniture=(), notes=(), key_values=(), text_loss_ratio=0.0),
            warnings=(),
            engine_log=EngineLog(
                engines=(EngineInfo(EngineRole.MAIN, self.name, self.version),), fallback_used=False, timings=()
            ),
            id_stability=IdStability.SOURCE,
            breakage=(),
            pages=(),
        )


def test_pool_prewarms_exact_worker_count_and_reuses_workers() -> None:
    pool = WorkerPool(2, max_jobs_per_worker=10, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        initial_pids = set(pool.worker_pids())
        assert len(initial_pids) == 2

        seen_pids: set[int] = set()
        for _ in range(4):
            pid, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
            seen_pids.add(pid)
        assert seen_pids <= initial_pids
        assert pool.snapshot().replacements == 0
    finally:
        pool.close()
    assert pool.worker_pids() == []


def test_pool_replaces_worker_after_max_jobs_per_worker() -> None:
    pool = WorkerPool(1, max_jobs_per_worker=2, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        pid1, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        pid2, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        assert pid1 == pid2
        _wait_until(lambda: pool.snapshot().replacements == 1 and pool.snapshot().workers_idle == 1)
        pid3, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        assert pid3 != pid1
    finally:
        pool.close()


def test_pool_enforces_per_job_rlimit_as_and_replaces_after_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "512")
    registry = EngineRegistry()
    registry.register(_AllocatingTxtEngine())
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        old_pid = pool.worker_pids()[0]
        with pytest.raises(ParseError) as caught:
            pool.run(b"boom", "a.txt", registry=registry).result()
        assert caught.value.code is ErrorCode.LIMIT_EXCEEDED
        assert "512MiB" in caught.value.message
        _wait_until(lambda: pool.snapshot().replacements >= 1 and pool.snapshot().workers_idle == 1)
        new_pid = pool.worker_pids()[0]
        assert new_pid != old_pid
        ok = pool.run(b"hello", "a.txt").result()
        assert ok.metadata.format is FormatCode.TXT
    finally:
        pool.close()


def test_pool_rlimit_as_does_not_creep_across_repeated_large_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "512")
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        limits: list[int] = []
        pids: list[int] = []
        for _ in range(4):
            pid, soft = pool.call(_worker_pid_and_rlimit, (128 << 20,), FormatCode.TXT).result()
            assert soft is not None
            pids.append(pid)
            limits.append(soft)
        assert len(set(pids)) == 1
        assert len(set(limits)) == 1
    finally:
        pool.close()


def test_pool_replaces_worker_when_vm_growth_exceeds_limit() -> None:
    if not sys.platform.startswith("linux"):
        return
    pool = WorkerPool(1, max_jobs_per_worker=10, max_worker_vm_growth_mib=64, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        pid1 = pool.call(_reserve_persistent_vm, (96 << 20,), FormatCode.TXT).result()
        _wait_until(lambda: pool.snapshot().replacements == 1 and pool.snapshot().workers_idle == 1)
        pid2, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        assert pid2 != pid1
    finally:
        pool.close()


def test_pool_replaces_worker_when_inter_job_rss_exceeds_limit() -> None:
    if not sys.platform.startswith("linux"):
        return
    pool = WorkerPool(1, max_jobs_per_worker=10, max_worker_rss_mib=1, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        pid1, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        _wait_until(lambda: pool.snapshot().replacements == 1 and pool.snapshot().workers_idle == 1)
        pid2, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        assert pid2 != pid1
    finally:
        pool.close()


def test_pool_external_sigkill_returns_engine_crash_and_recovers() -> None:
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        victim_pid = pool.worker_pids()[0]
        outcome: list[object] = []

        def run_slow() -> None:
            try:
                pool.call(_sleep_and_return_pid, (10.0,), FormatCode.TXT).result()
                outcome.append("ok")
            except ParseError as error:
                outcome.append(error.code)

        worker_thread = threading.Thread(target=run_slow)
        worker_thread.start()
        _wait_until(lambda: pool.snapshot().workers_busy == 1)
        os.kill(victim_pid, signal.SIGKILL)
        worker_thread.join(timeout=10.0)
        assert outcome == [ErrorCode.ENGINE_CRASH]
        _wait_until(lambda: pool.snapshot().workers_idle == 1)
        new_pid, _ = pool.call(_worker_pid_and_rlimit, (), FormatCode.TXT).result()
        assert new_pid != victim_pid
        assert pool.snapshot().replacements >= 1
    finally:
        pool.close()


def test_pool_marks_not_ready_after_three_consecutive_start_failures_and_recovers() -> None:
    attempts = 0

    def broken_command(child_fds: tuple[int, int, int, int]) -> list[str]:
        nonlocal attempts
        attempts += 1
        return [sys.executable, "-c", "import sys; sys.exit(1)"]

    pool = WorkerPool(
        1,
        preload_ocr=False,
        backoff_base=0.05,
        backoff_max=0.1,
        worker_command_factory=broken_command,
    )
    try:
        pool.start()
        _wait_until(lambda: not pool.is_ready and pool.snapshot().consecutive_start_failures >= 3)
        assert attempts >= 3
        assert pool.snapshot().ready is False

        pool.set_worker_command_factory(None)
        _wait_until(lambda: pool.is_ready and pool.snapshot().workers_idle == 1)
        assert pool.snapshot().consecutive_start_failures == 0
        assert pool.run(b"recovered", "a.txt").result().metadata.format is FormatCode.TXT
    finally:
        pool.close()


def test_preload_ocr_session_returns_false_without_model_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MODEL_DIR_ENV, raising=False)
    assert _preload_ocr_session() is False


def test_pool_preloads_and_reuses_ocr_session_when_models_present(monkeypatch: pytest.MonkeyPatch) -> None:
    from docengine.engines.image.models import DETECTION_MODEL

    model_dir = Path(__file__).resolve().parents[3] / "data" / "models" / "ocr"
    if not (model_dir / DETECTION_MODEL.name).is_file():
        return
    monkeypatch.setenv(MODEL_DIR_ENV, str(model_dir))
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=True)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=30.0)
        assert pool.snapshot().ocr_preloaded_workers == 1
        pid1, session1 = pool.call(_ocr_session_identity, (), FormatCode.IMAGE).result()
        pid2, session2 = pool.call(_ocr_session_identity, (), FormatCode.IMAGE).result()
        assert pid1 == pid2
        assert session1 == session2
    finally:
        pool.close()


def test_gate_serves_waiters_in_strict_fifo_order() -> None:
    from docengine.server import Gate

    gate = Gate(max_active=1, max_waiting=8)
    stop = threading.Event()
    assert gate.enter(stop) is True
    entered_order: list[int] = []
    ready_events = [threading.Event() for _ in range(5)]

    def waiter(idx: int) -> None:
        ready_events[idx].set()
        assert gate.enter(stop) is True
        entered_order.append(idx)
        gate.leave()

    threads: list[threading.Thread] = []
    for idx in range(5):
        t = threading.Thread(target=waiter, args=(idx,))
        t.start()
        ready_events[idx].wait(timeout=2.0)
        # 다음 대기자가 줄 서기 전에 이 스레드가 _waiters에 등록되도록 기다린다.
        _wait_until(lambda expected=idx + 1: len(gate._waiters) == expected)
        threads.append(t)

    gate.leave()
    for t in threads:
        t.join(timeout=5.0)
    assert entered_order == [0, 1, 2, 3, 4]
