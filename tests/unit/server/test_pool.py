"""WorkerPool의 사전 기동·재사용·상한 유지·교체·감독·OCR 사전 적재 단위 시험."""

from __future__ import annotations

import ctypes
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
from docengine.server import pool as pool_mod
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


def _ocr_session_shrink_wrapped() -> tuple[str, str]:
    from docengine.engines.image.ocr import OnnxPageOcr

    ocr = OnnxPageOcr.from_environment()
    return (
        getattr(ocr._detector.run, "__name__", ""),
        getattr(ocr._recognizer.run, "__name__", ""),
    )


def _probe_thread_arena_vm_growth_mib(thread_count: int = 6) -> float | None:
    """여러 스레드가 동시에 malloc할 때 glibc 스레드 아레나 생성으로 늘어난 VmSize(MiB)를 실측한다."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        libc = ctypes.CDLL("libc.so.6")
        c_malloc = libc.malloc
        c_malloc.argtypes = [ctypes.c_size_t]
        c_malloc.restype = ctypes.c_void_p
        c_free = libc.free
        c_free.argtypes = [ctypes.c_void_p]
    except (OSError, AttributeError):
        return None
    vm_before = pool_mod._current_vm_bytes()
    ready = threading.Barrier(thread_count + 1)
    release = threading.Barrier(thread_count + 1)

    def touch() -> None:
        ptr = c_malloc(16 * 1024)
        if ptr:
            ctypes.memset(ptr, 1, 16 * 1024)
        ready.wait()
        release.wait()
        if ptr:
            c_free(ptr)

    threads = [threading.Thread(target=touch) for _ in range(thread_count)]
    for t in threads:
        t.start()
    ready.wait()
    vm_during = pool_mod._current_vm_bytes()
    release.wait()
    for t in threads:
        t.join()
    return (vm_during - vm_before) / (1 << 20)


def _run_large_ocr_detector_once() -> int:
    import numpy

    from docengine.engines.image.ocr import OnnxPageOcr

    ocr = OnnxPageOcr.from_environment()
    big = numpy.zeros((1, 3, 1120, 1600), dtype=numpy.float32)
    ocr._detector.run(None, {"x": big})
    wide = numpy.zeros((1, 3, 48, 640), dtype=numpy.float32)
    ocr._recognizer.run(None, {"x": wide})
    return os.getpid()


class _GlibcMallinfo2(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_size_t)
        for name in (
            "arena",
            "ordblks",
            "smblks",
            "hblks",
            "hblkhd",
            "usmblks",
            "fsmblks",
            "uordblks",
            "fordblks",
            "keepcost",
        )
    ]


def _probe_glibc_mmap_blocks(block_bytes: int, count: int) -> int | None:
    """glibc mallinfo2().hblks 증가량으로 해당 크기 할당이 mmap 경로를 타는지 실측한다."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        libc = ctypes.CDLL("libc.so.6")
        mallinfo2 = libc.mallinfo2
        mallinfo2.restype = _GlibcMallinfo2
        c_malloc = libc.malloc
        c_malloc.argtypes = [ctypes.c_size_t]
        c_malloc.restype = ctypes.c_void_p
        c_free = libc.free
        c_free.argtypes = [ctypes.c_void_p]
        c_trim = libc.malloc_trim
        c_trim.argtypes = [ctypes.c_size_t]
        c_trim.restype = ctypes.c_int
    except (OSError, AttributeError):
        return None
    # 동적 mmap 문턱이 켜져 있으면 같은 크기 1회 해제 뒤 문턱이 올라가 다음 할당이 힙을 쓴다.
    warm = c_malloc(block_bytes)
    if warm:
        c_free(warm)
    c_trim(0)
    before = mallinfo2()
    ptrs = [c_malloc(block_bytes) for _ in range(count)]
    after = mallinfo2()
    for ptr in ptrs:
        if ptr:
            c_free(ptr)
    return int(after.hblks - before.hblks)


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
        # 작업자가 job_started를 보낸 뒤 실행 중 상태에서 SIGKILL이 닿도록 잠시 기다린다.
        time.sleep(0.15)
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


def test_supervisor_survives_os_pipe_emfile_and_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    """S1: os.pipe가 EMFILE 등 예기치 않은 예외를 내도 감독 스레드가 죽지 않고 준비 안 됨 전환 뒤 복구한다."""
    import errno

    if not sys.platform.startswith("linux"):
        return
    real_pipe = os.pipe
    failures_remaining = 4

    def flaky_pipe() -> tuple[int, int]:
        nonlocal failures_remaining
        if failures_remaining > 0:
            failures_remaining -= 1
            raise OSError(errno.EMFILE, "Too many open files")
        return real_pipe()

    monkeypatch.setattr(os, "pipe", flaky_pipe)
    pool = WorkerPool(1, preload_ocr=False, backoff_base=0.05, backoff_max=0.1)
    try:
        pool.start()
        _wait_until(lambda: not pool.is_ready and pool.snapshot().consecutive_start_failures >= 3)
        assert pool._supervisor is not None and pool._supervisor.is_alive()

        # EMFILE이 풀리면 감독 스레드가 살아 있으므로 자동으로 작업자를 띄워 복구한다.
        _wait_until(lambda: pool.is_ready and pool.snapshot().workers_idle == 1)
        assert pool.snapshot().consecutive_start_failures == 0
        assert pool.run(b"recovered", "a.txt").result().metadata.format is FormatCode.TXT
    finally:
        pool.close()


def test_pre_start_dead_worker_retries_once_without_engine_crash() -> None:
    """m1: 유휴 작업자가 _acquire 직후 job_started 이전에 죽어도 새 작업자로 한 번 다시 배정해 성공한다."""
    if not hasattr(signal, "SIGKILL"):
        return
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        original_acquire = pool._acquire
        killed_once = False

        def acquire_then_kill(*args: Any, **kwargs: Any) -> Any:
            nonlocal killed_once
            worker = original_acquire(*args, **kwargs)
            if not killed_once:
                killed_once = True
                assert worker.pid is not None
                os.kill(worker.pid, signal.SIGKILL)
                # 커널이 자식을 종료해 파이프 EOF가 바로 나오도록 잠깐 기다린다.
                _wait_until(lambda: not worker.is_alive(), timeout=5.0)
            return worker

        pool._acquire = acquire_then_kill  # type: ignore[method-assign]
        canonical = pool.run(b"hello retry\n", "retry.txt").result()
        assert canonical.metadata.format is FormatCode.TXT
        assert killed_once is True
        assert pool.snapshot().replacements >= 1
    finally:
        pool.close()


def test_configure_worker_allocator_applies_settings_and_respects_env_overrides() -> None:
    calls: list[tuple[int, int]] = []

    def record(param: int, value: int) -> int:
        calls.append((param, value))
        return 1

    configure = pool_mod.configure_worker_allocator
    arena_key = pool_mod._M_ARENA_MAX
    mmap_key = pool_mod._M_MMAP_THRESHOLD

    assert pool_mod.WORKER_ARENA_MAX == 2
    assert pool_mod.WORKER_MMAP_THRESHOLD_BYTES is None
    assert configure(env={}, mallopt_fn=record) == {arena_key: 2}
    assert calls == [(arena_key, 2)]

    calls.clear()
    assert configure(arena_max=None, mmap_threshold_bytes=None, env={}, mallopt_fn=record) == {}
    assert calls == []

    applied = configure(arena_max=2, mmap_threshold_bytes=4 << 20, env={}, mallopt_fn=record)
    assert applied == {arena_key: 2, mmap_key: 4 << 20}
    assert calls == [(arena_key, 2), (mmap_key, 4 << 20)]

    calls.clear()
    overridden = configure(
        arena_max=2,
        mmap_threshold_bytes=4 << 20,
        env={"MALLOC_ARENA_MAX": "4", "MALLOC_MMAP_THRESHOLD_": "131072"},
        mallopt_fn=record,
    )
    assert overridden == {}
    assert calls == []

    partial = configure(
        arena_max=2,
        mmap_threshold_bytes=4 << 20,
        env={"MALLOC_MMAP_THRESHOLD_": "131072"},
        mallopt_fn=record,
    )
    assert partial == {arena_key: 2}
    assert calls == [(arena_key, 2)]


def test_worker_process_uses_worker_allocator_not_server_128k_mmap_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.delenv("MALLOC_MMAP_THRESHOLD_", raising=False)
    monkeypatch.delenv("MALLOC_ARENA_MAX", raising=False)
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        # 서버 본체의 128KiB 고정 문턱과 달리 작업자는 동적 mmap 문턱으로 512KiB·2MiB 할당이 힙을 재사용한다.
        hblks_delta = pool.call(_probe_glibc_mmap_blocks, (512 * 1024, 4), FormatCode.TXT).result()
        if hblks_delta is None:
            return
        assert hblks_delta == 0
        mid_delta = pool.call(_probe_glibc_mmap_blocks, (2 << 20, 2), FormatCode.TXT).result()
        assert mid_delta == 0
        above_max_dyn = pool.call(_probe_glibc_mmap_blocks, (36 << 20, 1), FormatCode.TXT).result()
        assert above_max_dyn == 1
        # 작업자에는 M_ARENA_MAX=2가 적용되어 동시 6스레드 할당에서도 64MiB 스레드 아레나가 증식하지 않는다.
        arena_vm_growth = pool.call(_probe_thread_arena_vm_growth_mib, (6,), FormatCode.TXT).result()
        assert arena_vm_growth is not None and arena_vm_growth < 220.0
    finally:
        pool.close()

    # 운영자가 MALLOC_MMAP_THRESHOLD_=131072·MALLOC_ARENA_MAX=8을 주면 작업자도 환경 변수를 존중한다.
    monkeypatch.setenv("MALLOC_MMAP_THRESHOLD_", str(128 * 1024))
    monkeypatch.setenv("MALLOC_ARENA_MAX", "8")
    pool_override = WorkerPool(1, max_jobs_per_worker=10, max_worker_vm_growth_mib=1024, preload_ocr=False)
    try:
        pool_override.start()
        assert pool_override.wait_until_warm(timeout=15.0)
        override_delta = pool_override.call(_probe_glibc_mmap_blocks, (512 * 1024, 4), FormatCode.TXT).result()
        assert override_delta == 4
        override_vm_growth = pool_override.call(_probe_thread_arena_vm_growth_mib, (6,), FormatCode.TXT).result()
        assert override_vm_growth is not None and override_vm_growth >= 300.0
    finally:
        pool_override.close()


def test_pool_ocr_preload_shrinks_arena_once_after_job_without_recycling(monkeypatch: pytest.MonkeyPatch) -> None:
    from docengine.engines.image.models import DETECTION_MODEL

    model_dir = Path(__file__).resolve().parents[3] / "data" / "models" / "ocr"
    if not (model_dir / DETECTION_MODEL.name).is_file():
        return
    monkeypatch.setenv(MODEL_DIR_ENV, str(model_dir))
    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=True)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=30.0)
        det_name, rec_name = pool.call(_ocr_session_shrink_wrapped, (), FormatCode.IMAGE).result()
        assert det_name == "_tracking_run"
        assert rec_name == "_tracking_run"

        # 대형 OCR 추론을 두 번 연달아 실행해도 작업 종료 뒤 1회 아레나 축소 덕분에 vm_growth 교체 없이 재사용된다.
        pid1 = pool.call(_run_large_ocr_detector_once, (), FormatCode.IMAGE).result()
        pid2 = pool.call(_run_large_ocr_detector_once, (), FormatCode.IMAGE).result()
        assert pid1 == pid2
        assert pool.snapshot().replacements == 0
    finally:
        pool.close()


def test_preload_ocr_session_toggles_arena_shrinkage_wrapper(monkeypatch: pytest.MonkeyPatch) -> None:
    from docengine.engines.image.models import DETECTION_MODEL
    from docengine.engines.image.ocr import OnnxPageOcr

    model_dir = Path(__file__).resolve().parents[3] / "data" / "models" / "ocr"
    if not (model_dir / DETECTION_MODEL.name).is_file():
        return
    monkeypatch.setenv(MODEL_DIR_ENV, str(model_dir))
    original_from_env = OnnxPageOcr.from_environment
    original_shrink = pool_mod._post_job_ocr_shrink
    try:
        assert _preload_ocr_session(shrink_arena=False) is True
        ocr_no_shrink = OnnxPageOcr.from_environment()
        assert getattr(ocr_no_shrink._detector.run, "__name__", "") != "_tracking_run"
        assert getattr(ocr_no_shrink._recognizer.run, "__name__", "") != "_tracking_run"
        assert pool_mod._shrink_preloaded_ocr_arenas() == 0

        OnnxPageOcr.from_environment = original_from_env  # type: ignore[method-assign]
        assert _preload_ocr_session(shrink_arena=True) is True
        ocr_shrink = OnnxPageOcr.from_environment()
        assert getattr(ocr_shrink._detector.run, "__name__", "") == "_tracking_run"
        assert getattr(ocr_shrink._recognizer.run, "__name__", "") == "_tracking_run"
        # 추론 전에는 축소할 세션이 0개이며, 추론 뒤에는 실행된 세션만 1회 축소한다.
        assert pool_mod._shrink_preloaded_ocr_arenas() == 0
        import numpy

        ocr_shrink._detector.run(None, {"x": numpy.zeros((1, 3, 32, 32), dtype=numpy.float32)})
        assert pool_mod._shrink_preloaded_ocr_arenas() == 1
        assert pool_mod._shrink_preloaded_ocr_arenas() == 0
    finally:
        OnnxPageOcr.from_environment = original_from_env  # type: ignore[method-assign]
        pool_mod._post_job_ocr_shrink = original_shrink
