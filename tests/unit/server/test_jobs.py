"""WorkerPool 3단계 배정 우선순위·기아 방지와 JobStore 바이트 회계 단위 시험."""

from __future__ import annotations

import threading
import time
from typing import Any

from docengine.model import FormatCode
from docengine.server.pool import (
    MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB,
    PRIORITY_INTERACTIVE,
    PRIORITY_JOB,
    WorkerPool,
)


def _wait_until(predicate: Any, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.01)


def _sleep_and_tag(seconds: float, tag: str) -> str:
    time.sleep(seconds)
    return tag


def test_pool_priority_orders_shared_before_interactive_before_job() -> None:
    pool = WorkerPool(1, max_jobs_per_worker=20, preload_ocr=False)
    order: list[str] = []
    order_lock = threading.Lock()
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)

        # 단일 작업자를 0.25초 동안 점유한다.
        blocker = threading.Thread(target=lambda: pool.call(_sleep_and_tag, (0.25, "blocker"), FormatCode.TXT).result())
        blocker.start()
        _wait_until(lambda: pool.snapshot().workers_busy == 1)

        def run_job() -> None:
            handle = pool.run(b"job\n", "j.txt", priority=PRIORITY_JOB)
            handle.result()
            with order_lock:
                order.append("job")

        def run_interactive() -> None:
            handle = pool.run(b"interactive\n", "i.txt", priority=PRIORITY_INTERACTIVE)
            handle.result()
            with order_lock:
                order.append("interactive")

        def run_shared() -> None:
            pool.call(_sleep_and_tag, (0.01, "shared"), FormatCode.TXT).result()
            with order_lock:
                order.append("shared")

        # 낮은 우선순위(job)를 먼저 대기시키고, 이어서 interactive, shared 순서로 대기시킨다.
        t_job = threading.Thread(target=run_job)
        t_job.start()
        _wait_until(lambda: len(pool._waiters[PRIORITY_JOB]) == 1)

        t_inter = threading.Thread(target=run_interactive)
        t_inter.start()
        _wait_until(lambda: len(pool._waiters[PRIORITY_INTERACTIVE]) == 1)

        t_shared = threading.Thread(target=run_shared)
        t_shared.start()
        _wait_until(lambda: len(pool._waiters[0]) == 1)

        for thread in (blocker, t_shared, t_inter, t_job):
            thread.join(timeout=15.0)

        assert order == ["shared", "interactive", "job"]
    finally:
        pool.close()


def test_pool_prevents_job_starvation_after_interactive_streak_limit() -> None:
    pool = WorkerPool(1, max_jobs_per_worker=30, preload_ocr=False)
    order: list[str] = []
    order_lock = threading.Lock()
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)

        blocker = threading.Thread(target=lambda: pool.call(_sleep_and_tag, (0.25, "blocker"), FormatCode.TXT).result())
        blocker.start()
        _wait_until(lambda: pool.snapshot().workers_busy == 1)

        def run_job() -> None:
            handle = pool.run(b"job\n", "j.txt", priority=PRIORITY_JOB)
            handle.result()
            with order_lock:
                order.append("job")

        def run_interactive(idx: int) -> None:
            handle = pool.run(f"i-{idx}\n".encode(), f"i{idx}.txt", priority=PRIORITY_INTERACTIVE)
            handle.result()
            with order_lock:
                order.append(f"interactive-{idx}")

        t_job = threading.Thread(target=run_job)
        t_job.start()
        _wait_until(lambda: len(pool._waiters[PRIORITY_JOB]) == 1)

        interactive_count = MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB + 3
        inter_threads: list[threading.Thread] = []
        for idx in range(interactive_count):
            t = threading.Thread(target=run_interactive, args=(idx,))
            t.start()
            inter_threads.append(t)
        _wait_until(lambda: len(pool._waiters[PRIORITY_INTERACTIVE]) == interactive_count)

        for thread in (blocker, t_job, *inter_threads):
            thread.join(timeout=15.0)

        assert "job" in order
        job_pos = order.index("job")
        # 대화형 요청이 먼저 실행되되, 연속 상한(MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB) 뒤에 작업이 반드시 배정된다.
        assert 1 <= job_pos <= MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB
    finally:
        pool.close()
