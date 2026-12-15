"""메모리 기반 비동기 변환 작업 API(/v1/jobs, REQ-SRV-034).

업로드 본문·진행 중 작업·완료 결과는 모두 서버 프로세스 메모리에만 두고 디스크에 쓰지 않는다(REQ-SRV-020).
서버를 재시작하면 모든 작업은 사라지며, 작업자 풀에서는 대화형 요청보다 낮은 우선순위로 배정한다.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from itertools import chain
from typing import Any

from docengine.engines import EngineOptions
from docengine.errors import ERROR_CODES, ErrorCode, ParseError
from docengine.model import FormatCode, Page
from docengine.model.versions import parse_signature
from docengine.package import file_sealer, stream_head
from docengine.server.outputs import (
    DEFAULT_CHUNK_OPTIONS,
    DEFAULT_IMAGE_OPTIONS,
    ChunkOptions,
    ImageOptions,
    PackageEncoding,
    PackageTailResult,
    document_view_signature,
    output_of,
    outputs_body,
    package_output_of,
    package_tail_and_meta,
    package_tar_chunks,
)
from docengine.server.pool import PRIORITY_JOB, PooledEngineRun, WorkerPool

JOB_STATES: tuple[str, ...] = ("queued", "running", "succeeded", "failed", "cancelled", "expired", "deleted")
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
#: 검증 안 됨: 작업 완료 뒤 클라이언트가 결과를 받아 갈 10분 여유(mission-10 jobs16 기본값).
DEFAULT_JOB_RETENTION_SECONDS = 600.0
#: 검증 안 됨: 서버 본체·작업자 풀 위 1GiB 메모리 보관 상한(mission-10 jobs16 기본값).
DEFAULT_JOB_STORE_MAX_BYTES = 1024 * 1024 * 1024
#: 검증 안 됨: 대형 문서 수십 건 대기를 허용하되 과도한 누적을 막는 상한(mission-10 jobs16 기본값).
DEFAULT_MAX_QUEUED_JOBS = 64
#: 검증 안 됨: 장기 운영 시 종료된 작업 메타데이터가 메모리에 무한히 쌓이지 않도록 두는 상한.
_MAX_TERMINAL_HISTORY = 10_000


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _error_payload(code: str, message: str) -> bytes:
    return json.dumps({"error": code, "message": message}, ensure_ascii=False).encode("utf-8")


def _state_payload(job_id: str, status: str, message: str) -> bytes:
    return json.dumps({"job_id": job_id, "status": status, "message": message}, ensure_ascii=False).encode("utf-8")


@dataclass(frozen=True)
class JobCompletionEvent:
    """작업이 끝 상태(succeeded·failed·cancelled)에 닿았을 때 지표·로그로 넘기는 요약."""

    job_id: str
    request_id: str | None
    status: str
    http_status: int
    error_code: str | None
    format_name: str | None
    bytes_in: int
    duration_seconds: float
    executed: bool
    worker_pid: int | None


@dataclass(eq=False)
class _JobRecord:
    job_id: str
    request_id: str | None
    filename: str
    outputs: set[str]
    password: str | None
    package_key: bytes | None
    bytes_in: int
    input_bytes: bytes | None
    stored_bytes: int
    ocr_images: bool = True
    ocr_furniture_pictures: bool = True
    picture_layout: bool = False
    chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS
    package_encoding: PackageEncoding = "identity"
    include_index: bool = False
    image_options: ImageOptions = DEFAULT_IMAGE_OPTIONS
    status: str = "queued"
    created_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    expires_at: str | None = None
    expires_at_mono: float | None = None
    started_mono: float | None = None
    format_name: str | None = None
    worker_pid: int | None = None
    result_bytes: bytes | None = None
    result_media_type: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    error_status: int | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    active_handle: PooledEngineRun | None = None
    timed_out: bool = False
    drain_aborted: bool = False
    abort_error: ParseError | None = None
    completion_emitted: bool = False

    def to_status_dict(self) -> dict[str, Any]:
        error_obj = (
            {"error": self.error_code, "message": self.error_message or ""}
            if self.status == "failed" and self.error_code is not None
            else None
        )
        return {
            "job_id": self.job_id,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "expires_at": self.expires_at,
            "error": error_obj,
        }


class JobStore:
    """메모리 보관 상한과 우선순위 배정을 지키는 비동기 작업 저장소·실행기."""

    def __init__(
        self,
        pool: WorkerPool,
        *,
        max_active_jobs: int,
        max_queued_jobs: int = DEFAULT_MAX_QUEUED_JOBS,
        job_store_max_bytes: int = DEFAULT_JOB_STORE_MAX_BYTES,
        job_retention_seconds: float = DEFAULT_JOB_RETENTION_SECONDS,
        timeout_seconds: float = 300.0,
        retry_after_seconds: int = 5,
        on_running_change: Callable[[int], None] | None = None,
        on_heap_release: Callable[[], None] | None = None,
        on_job_finished: Callable[[JobCompletionEvent], None] | None = None,
        ocr_tag: str | None = None,
    ) -> None:
        if max_active_jobs < 1:
            raise ValueError(f"max_active_jobs는 1 이상 정수여야 한다: {max_active_jobs!r}")
        self._pool = pool
        self._max_active_jobs = max_active_jobs
        self._max_queued_jobs = max_queued_jobs
        self._store_max_bytes = job_store_max_bytes
        self._retention_seconds = job_retention_seconds
        self._timeout_seconds = timeout_seconds
        self._retry_after_seconds = retry_after_seconds
        self._on_running_change = on_running_change
        self._on_heap_release = on_heap_release
        self._on_job_finished = on_job_finished
        self._ocr_tag = ocr_tag

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._jobs: dict[str, _JobRecord] = {}
        self._terminal_order: deque[str] = deque()
        self._queue: deque[_JobRecord] = deque()
        self._acquiring: set[_JobRecord] = set()
        self._running: set[_JobRecord] = set()
        self._store_bytes = 0
        self._draining = False
        self._started = False
        self._closed = False
        self._stop_sweeper = threading.Event()
        self._dispatchers: list[threading.Thread] = []
        self._sweeper: threading.Thread | None = None

    @property
    def store_bytes(self) -> int:
        self.purge_expired()
        with self._lock:
            return self._store_bytes

    def counts_by_state(self) -> dict[str, int]:
        self.purge_expired()
        counts = {state: 0 for state in JOB_STATES}
        with self._lock:
            for job in self._jobs.values():
                if job.status in counts:
                    counts[job.status] += 1
        return counts

    def active_count(self) -> int:
        with self._lock:
            return len(self._running)

    def queued_count(self) -> int:
        with self._lock:
            return len(self._queue) + len(self._acquiring)

    def start(self) -> None:
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
            self._stop_sweeper.clear()
            for idx in range(self._max_active_jobs):
                thread = threading.Thread(target=self._dispatcher_loop, name=f"docengine-job-{idx}", daemon=True)
                self._dispatchers.append(thread)
                thread.start()
            self._sweeper = threading.Thread(target=self._sweeper_loop, name="docengine-job-sweeper", daemon=True)
            self._sweeper.start()

    def ensure_started(self) -> None:
        if not self._started:
            self.start()

    def _clear_sensitive_inputs_locked(self, job: _JobRecord) -> None:
        job.input_bytes = None
        job.password = None
        job.package_key = None
        job.filename = ""

    def _release_job_bytes_locked(self, job: _JobRecord) -> int:
        freed = job.stored_bytes
        if freed > 0:
            self._store_bytes = max(0, self._store_bytes - freed)
            job.stored_bytes = 0
        self._clear_sensitive_inputs_locked(job)
        job.result_bytes = None
        return freed

    def _record_terminal_locked(self, job_id: str) -> None:
        self._terminal_order.append(job_id)
        while len(self._terminal_order) > _MAX_TERMINAL_HISTORY:
            oldest_id = self._terminal_order.popleft()
            oldest = self._jobs.get(oldest_id)
            if (
                oldest is not None
                and oldest.status in ("failed", "cancelled", "expired", "deleted")
                and oldest.stored_bytes == 0
            ):
                self._jobs.pop(oldest_id, None)

    def _purge_expired_locked(self, now_mono: float) -> int:
        freed_total = 0
        for job in self._jobs.values():
            if job.status == "succeeded" and job.expires_at_mono is not None and job.expires_at_mono <= now_mono:
                job.status = "expired"
                freed_total += self._release_job_bytes_locked(job)
                self._record_terminal_locked(job.job_id)
        return freed_total

    def purge_expired(self) -> int:
        now_mono = time.monotonic()
        with self._lock:
            freed = self._purge_expired_locked(now_mono)
        if freed > 0 and self._on_heap_release is not None:
            self._on_heap_release()
        return freed

    def submit(
        self,
        *,
        data: bytes,
        filename: str,
        outputs: set[str],
        password: str | None,
        package_key: bytes | None,
        ocr_images: bool = True,
        ocr_furniture_pictures: bool = True,
        picture_layout: bool = False,
        chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS,
        package_encoding: PackageEncoding = "identity",
        include_index: bool = False,
        image_options: ImageOptions = DEFAULT_IMAGE_OPTIONS,
        request_id: str | None = None,
    ) -> dict[str, str]:
        self.ensure_started()
        now_mono = time.monotonic()
        now_iso = _utc_now().isoformat()
        freed = 0
        with self._cond:
            freed = self._purge_expired_locked(now_mono)
            if self._draining or self._closed:
                raise ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다. Retry-After 뒤에 다시 보낸다")
            pending_count = len(self._queue) + len(self._acquiring)
            if pending_count >= self._max_queued_jobs:
                raise ParseError(ErrorCode.BUSY, "작업 대기열 상한을 넘었다. Retry-After 뒤에 다시 보낸다")
            if self._store_bytes >= self._store_max_bytes or self._store_bytes + len(data) > self._store_max_bytes:
                raise ParseError(ErrorCode.BUSY, "작업 메모리 보관 총량 상한을 넘었다. Retry-After 뒤에 다시 보낸다")
            job_id = secrets.token_hex(16)
            while job_id in self._jobs:
                job_id = secrets.token_hex(16)
            record = _JobRecord(
                job_id=job_id,
                request_id=request_id,
                filename=filename,
                outputs=set(outputs),
                password=password,
                package_key=package_key,
                bytes_in=len(data),
                input_bytes=data,
                stored_bytes=len(data),
                ocr_images=ocr_images,
                ocr_furniture_pictures=ocr_furniture_pictures,
                picture_layout=picture_layout,
                chunk_options=chunk_options,
                package_encoding=package_encoding,
                include_index=include_index,
                image_options=image_options,
                status="queued",
                created_at=now_iso,
            )
            self._jobs[job_id] = record
            self._store_bytes += len(data)
            self._queue.append(record)
            self._cond.notify()
        if freed > 0 and self._on_heap_release is not None:
            self._on_heap_release()
        return {
            "job_id": job_id,
            "status_url": f"/v1/jobs/{job_id}",
            "result_url": f"/v1/jobs/{job_id}/result",
        }

    def get_status(self, job_id: str) -> dict[str, Any] | None:
        now_mono = time.monotonic()
        freed = 0
        with self._lock:
            freed = self._purge_expired_locked(now_mono)
            job = self._jobs.get(job_id)
            snapshot = job.to_status_dict() if job is not None else None
        if freed > 0 and self._on_heap_release is not None:
            self._on_heap_release()
        return snapshot

    def get_result(self, job_id: str) -> tuple[int, dict[str, str] | None, bytes, str, str | None, str | None]:
        """(http_status, headers, body, media_type, error_code, format_name)를 돌려준다."""
        now_mono = time.monotonic()
        freed = 0
        result: tuple[int, dict[str, str] | None, bytes, str, str | None, str | None]
        with self._lock:
            freed = self._purge_expired_locked(now_mono)
            job = self._jobs.get(job_id)
            if job is None:
                result = (
                    404,
                    None,
                    _state_payload(
                        job_id,
                        "not_found",
                        "작업을 찾을 수 없다(서버를 재시작하면 메모리에 있던 작업은 사라진다)",
                    ),
                    "application/json",
                    None,
                    None,
                )
            elif job.status in ("queued", "running"):
                result = (
                    409,
                    None,
                    _state_payload(job_id, job.status, "작업이 아직 끝나지 않았다"),
                    "application/json",
                    None,
                    job.format_name,
                )
            elif job.status == "cancelled":
                result = (
                    409,
                    None,
                    _state_payload(job_id, "cancelled", "작업이 취소됐다"),
                    "application/json",
                    None,
                    job.format_name,
                )
            elif job.status == "expired":
                result = (
                    410,
                    None,
                    _state_payload(job_id, "expired", "작업 결과 보관 시간이 지났다"),
                    "application/json",
                    None,
                    job.format_name,
                )
            elif job.status == "deleted":
                result = (
                    410,
                    None,
                    _state_payload(job_id, "deleted", "작업 결과를 메모리에서 삭제했다"),
                    "application/json",
                    None,
                    job.format_name,
                )
            elif job.status == "failed":
                code = job.error_code or ErrorCode.ENGINE_CRASH.value
                status = job.error_status or 500
                headers = {"Retry-After": str(self._retry_after_seconds)} if code == ErrorCode.BUSY.value else None
                result = (
                    status,
                    headers,
                    _error_payload(code, job.error_message or "작업 변환에 실패했다"),
                    "application/json",
                    code,
                    job.format_name,
                )
            else:
                assert job.result_bytes is not None and job.result_media_type is not None
                result = (200, None, job.result_bytes, job.result_media_type, None, job.format_name)
        if freed > 0 and self._on_heap_release is not None:
            self._on_heap_release()
        return result

    def delete_job(self, job_id: str) -> dict[str, Any] | None:
        now_mono = time.monotonic()
        handle_to_kill: PooledEngineRun | None = None
        completion_event: JobCompletionEvent | None = None
        freed = 0
        with self._lock:
            freed += self._purge_expired_locked(now_mono)
            job = self._jobs.get(job_id)
            if job is None:
                snapshot = None
            elif job.status == "queued":
                try:
                    self._queue.remove(job)
                except ValueError:
                    pass
                job.status = "cancelled"
                job.finished_at = _utc_now().isoformat()
                job.stop_event.set()
                freed += self._release_job_bytes_locked(job)
                self._record_terminal_locked(job.job_id)
                if not job.completion_emitted:
                    job.completion_emitted = True
                    completion_event = JobCompletionEvent(
                        job_id=job.job_id,
                        request_id=job.request_id,
                        status="cancelled",
                        http_status=409,
                        error_code=None,
                        format_name=job.format_name,
                        bytes_in=job.bytes_in,
                        duration_seconds=0.0,
                        executed=False,
                        worker_pid=None,
                    )
                snapshot = job.to_status_dict()
            elif job.status == "running":
                job.status = "cancelled"
                job.finished_at = _utc_now().isoformat()
                job.stop_event.set()
                handle_to_kill = job.active_handle
                freed += self._release_job_bytes_locked(job)
                self._record_terminal_locked(job.job_id)
                snapshot = job.to_status_dict()
            elif job.status == "succeeded":
                job.status = "deleted"
                freed += self._release_job_bytes_locked(job)
                self._record_terminal_locked(job.job_id)
                snapshot = job.to_status_dict()
            else:
                snapshot = job.to_status_dict()
        if handle_to_kill is not None:
            handle_to_kill.kill()
        if completion_event is not None and self._on_job_finished is not None:
            self._on_job_finished(completion_event)
        if freed > 0 and self._on_heap_release is not None:
            self._on_heap_release()
        return snapshot

    def begin_drain(self) -> None:
        """SIGTERM 진입 시 새 제출을 막고 대기 작업을 failed(BUSY, 서버 종료)로 전환한다."""
        events: list[JobCompletionEvent] = []
        freed = 0
        now_iso = _utc_now().isoformat()
        shutdown_msg = "변환 서버가 종료 중이라 대기 작업을 중단했다"
        with self._cond:
            self._draining = True
            queued_jobs = list(self._queue)
            self._queue.clear()
            for job in queued_jobs:
                if job.status != "queued":
                    continue
                job.status = "failed"
                job.finished_at = now_iso
                job.error_code = ErrorCode.BUSY.value
                job.error_message = shutdown_msg
                job.error_status = ERROR_CODES[ErrorCode.BUSY].http_status
                job.stop_event.set()
                freed += self._release_job_bytes_locked(job)
                self._record_terminal_locked(job.job_id)
                if not job.completion_emitted:
                    job.completion_emitted = True
                    events.append(
                        JobCompletionEvent(
                            job_id=job.job_id,
                            request_id=job.request_id,
                            status="failed",
                            http_status=job.error_status,
                            error_code=job.error_code,
                            format_name=job.format_name,
                            bytes_in=job.bytes_in,
                            duration_seconds=0.0,
                            executed=False,
                            worker_pid=None,
                        )
                    )
            for job in list(self._acquiring):
                job.drain_aborted = True
                job.stop_event.set()
            self._cond.notify_all()
        for event in events:
            if self._on_job_finished is not None:
                self._on_job_finished(event)
        if freed > 0 and self._on_heap_release is not None:
            self._on_heap_release()

    def stop_active(self, reason: ParseError) -> None:
        """drain 시간 초과·강제 종료 시 실행 중인 작업을 중단한다."""
        handles: list[PooledEngineRun] = []
        with self._lock:
            for job in list(self._running):
                job.abort_error = reason
                job.stop_event.set()
                if job.active_handle is not None:
                    handles.append(job.active_handle)
            for job in list(self._acquiring):
                job.drain_aborted = True
                job.abort_error = reason
                job.stop_event.set()
        for handle in handles:
            handle.kill()

    def close(self) -> None:
        self.begin_drain()
        self.stop_active(ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다"))
        with self._cond:
            if self._closed:
                return
            self._closed = True
            self._cond.notify_all()
            dispatchers = list(self._dispatchers)
            sweeper = self._sweeper
        self._stop_sweeper.set()
        for thread in dispatchers:
            if thread is not threading.current_thread():
                thread.join(timeout=5.0)
        if sweeper is not None and sweeper is not threading.current_thread():
            sweeper.join(timeout=5.0)

    def _notify_running_count(self, count: int) -> None:
        if self._on_running_change is not None:
            self._on_running_change(count)

    def _sweeper_loop(self) -> None:
        interval = min(5.0, max(0.05, self._retention_seconds / 2.0))
        while not self._stop_sweeper.wait(timeout=interval):
            self.purge_expired()

    def _dispatcher_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._closed:
                    self._cond.wait(timeout=0.5)
                if self._closed:
                    return
                if not self._queue:
                    continue
                job = self._queue.popleft()
                if job.status != "queued":
                    continue
                data = job.input_bytes
                if data is None:
                    continue
                self._acquiring.add(job)
            self._execute_job(job, data)

    def _execute_job(self, job: _JobRecord, data: bytes) -> None:
        handle: PooledEngineRun | None = None
        timer: threading.Timer | None = None
        started_running = False
        result_body: bytes | None = None
        result_media_type: str | None = None
        failure: ParseError | None = None
        detected_format: str | None = None
        worker_pid: int | None = None

        def on_timeout() -> None:
            with self._lock:
                job.timed_out = True
                job.stop_event.set()
                active = job.active_handle
            if active is not None:
                active.kill()

        def on_worker_acquired(pid: int | None) -> bool:
            nonlocal started_running, timer, worker_pid
            with self._lock:
                self._acquiring.discard(job)
                if job.status != "queued" or job.stop_event.is_set() or self._draining or self._closed:
                    return False
                job.status = "running"
                job.started_at = _utc_now().isoformat()
                job.started_mono = time.monotonic()
                job.worker_pid = pid
                worker_pid = pid
                self._running.add(job)
                running_now = len(self._running)
                started_running = True
            self._notify_running_count(running_now)
            timer = threading.Timer(self._timeout_seconds, on_timeout)
            timer.daemon = True
            timer.start()
            return True

        try:
            wants_package = "package" in job.outputs
            if wants_package:
                finish = partial(
                    package_output_of, package_tail_and_meta, (job.outputs, job.filename, job.chunk_options)
                )
            else:
                finish = partial(output_of, outputs_body, (job.outputs, job.filename, job.chunk_options))

            handle = self._pool.run(
                data,
                job.filename,
                EngineOptions(
                    password=job.password,
                    ocr_images=job.ocr_images,
                    ocr_furniture_pictures=job.ocr_furniture_pictures,
                    picture_layout=job.picture_layout,
                ),
                finish=finish,
                deliver_canonical=False,
                stream_pages=wants_package,
                conditional_canonical=False,
                stop_event=job.stop_event,
                priority=PRIORITY_JOB,
                on_acquired=on_worker_acquired,
            )
            detected_format = handle.format_label
            with self._lock:
                job.format_name = detected_format
                job.active_handle = handle
                should_kill = job.stop_event.is_set() or job.status != "running"
            if should_kill:
                handle.kill()

            if not wants_package:
                handle.optional_result()
                produced: tuple[bytes, str] = handle.finished()
                result_body, result_media_type = produced
            else:
                pages_iter = iter(handle)
                first_page: Page | None = next(pages_iter, None)
                all_pages = chain(() if first_page is None else (first_page,), pages_iter)
                detected_fmt = FormatCode(handle.format_label)
                head = stream_head(
                    detected_fmt,
                    hashlib.sha256(data).hexdigest(),
                    first_page,
                    parse_signature=parse_signature(
                        ocr_tag=self._ocr_tag,
                        ocr_images=job.ocr_images,
                        ocr_furniture_pictures=job.ocr_furniture_pictures,
                        picture_layout=job.picture_layout,
                    ),
                    view_signature=document_view_signature(
                        detected_fmt,
                        has_pages=first_page is not None,
                        has_grids=handle.has_grids,
                        layout_backend=handle.layout_backend,
                    ),
                    package_encoding=job.package_encoding,
                )

                def finish_tail() -> PackageTailResult:
                    assert handle is not None
                    handle.optional_result()
                    tail_and_meta: PackageTailResult = handle.finished()
                    return tail_and_meta

                def check_job_stop() -> None:
                    if job.stop_event.is_set():
                        raise ParseError(ErrorCode.BUSY, "작업이 중단됐다")

                seal = file_sealer(job.package_key) if job.package_key is not None else None
                buffer = bytearray()
                for chunk_bytes in package_tar_chunks(
                    head,
                    all_pages,
                    handle.images,
                    finish_tail,
                    package_encoding=job.package_encoding,
                    include_index=job.include_index,
                    image_options=job.image_options,
                    seal=seal,
                    check_stop=check_job_stop,
                ):
                    check_job_stop()
                    if len(buffer) + len(chunk_bytes) > self._store_max_bytes:
                        buffer.clear()
                        raise ParseError(
                            ErrorCode.LIMIT_EXCEEDED,
                            f"작업 결과 크기가 메모리 보관 총량 상한({self._store_max_bytes}바이트)을 넘었다",
                        )
                    buffer += chunk_bytes
                result_body = bytes(buffer)
                result_media_type = "application/x-tar"
        except ParseError as error:
            failure = error
        finally:
            if timer is not None:
                timer.cancel()
            if handle is not None:
                handle.close()
            del data
            completion_event: JobCompletionEvent | None = None
            freed_bytes = 0
            running_after: int | None = None
            now_dt = _utc_now()
            now_iso = now_dt.isoformat()
            now_mono = time.monotonic()

            with self._lock:
                self._acquiring.discard(job)
                job.active_handle = None
                if started_running:
                    self._running.discard(job)
                    running_after = len(self._running)

                duration_s = max(0.0, now_mono - job.started_mono) if job.started_mono is not None else 0.0
                if detected_format is not None:
                    job.format_name = detected_format

                if job.status == "cancelled":
                    freed_bytes += self._release_job_bytes_locked(job)
                    if not job.completion_emitted:
                        job.completion_emitted = True
                        completion_event = JobCompletionEvent(
                            job_id=job.job_id,
                            request_id=job.request_id,
                            status="cancelled",
                            http_status=409,
                            error_code=None,
                            format_name=job.format_name,
                            bytes_in=job.bytes_in,
                            duration_seconds=duration_s,
                            executed=started_running,
                            worker_pid=worker_pid,
                        )
                elif job.timed_out:
                    job.status = "failed"
                    job.finished_at = now_iso
                    job.error_code = ErrorCode.TIMEOUT.value
                    job.error_message = f"처리 시간 상한 {self._timeout_seconds}초를 넘었다"
                    job.error_status = ERROR_CODES[ErrorCode.TIMEOUT].http_status
                    freed_bytes += self._release_job_bytes_locked(job)
                    self._record_terminal_locked(job.job_id)
                    if not job.completion_emitted:
                        job.completion_emitted = True
                        completion_event = JobCompletionEvent(
                            job_id=job.job_id,
                            request_id=job.request_id,
                            status="failed",
                            http_status=job.error_status,
                            error_code=job.error_code,
                            format_name=job.format_name,
                            bytes_in=job.bytes_in,
                            duration_seconds=duration_s,
                            executed=True,
                            worker_pid=worker_pid,
                        )
                elif job.abort_error is not None or (job.drain_aborted and not started_running):
                    abort = job.abort_error or ParseError(
                        ErrorCode.BUSY, "변환 서버가 종료 중이라 대기 작업을 중단했다"
                    )
                    job.status = "failed"
                    job.finished_at = now_iso
                    job.error_code = abort.code.value
                    job.error_message = abort.message
                    job.error_status = ERROR_CODES[abort.code].http_status
                    freed_bytes += self._release_job_bytes_locked(job)
                    self._record_terminal_locked(job.job_id)
                    if not job.completion_emitted:
                        job.completion_emitted = True
                        completion_event = JobCompletionEvent(
                            job_id=job.job_id,
                            request_id=job.request_id,
                            status="failed",
                            http_status=job.error_status,
                            error_code=job.error_code,
                            format_name=job.format_name,
                            bytes_in=job.bytes_in,
                            duration_seconds=duration_s,
                            executed=started_running,
                            worker_pid=worker_pid,
                        )
                elif failure is not None:
                    job.status = "failed"
                    job.finished_at = now_iso
                    job.error_code = failure.code.value
                    job.error_message = failure.message
                    job.error_status = ERROR_CODES[failure.code].http_status
                    freed_bytes += self._release_job_bytes_locked(job)
                    self._record_terminal_locked(job.job_id)
                    if not job.completion_emitted:
                        job.completion_emitted = True
                        completion_event = JobCompletionEvent(
                            job_id=job.job_id,
                            request_id=job.request_id,
                            status="failed",
                            http_status=job.error_status,
                            error_code=job.error_code,
                            format_name=job.format_name,
                            bytes_in=job.bytes_in,
                            duration_seconds=duration_s,
                            executed=True,
                            worker_pid=worker_pid,
                        )
                elif result_body is not None and result_media_type is not None:
                    freed_bytes += self._purge_expired_locked(now_mono)
                    result_size = len(result_body)
                    old_bytes = job.stored_bytes
                    projected_bytes = max(0, self._store_bytes - old_bytes) + result_size
                    if result_size > self._store_max_bytes or projected_bytes > self._store_max_bytes:
                        if result_size > self._store_max_bytes:
                            overflow_code = ErrorCode.LIMIT_EXCEEDED
                            overflow_msg = f"작업 결과 크기({result_size}바이트)가 메모리 보관 총량 상한({self._store_max_bytes}바이트)을 넘었다"
                        else:
                            overflow_code = ErrorCode.BUSY
                            overflow_msg = "작업 메모리 보관 총량 상한을 넘어 결과를 저장할 수 없다"
                        result_body = None
                        job.status = "failed"
                        job.finished_at = now_iso
                        job.error_code = overflow_code.value
                        job.error_message = overflow_msg
                        job.error_status = ERROR_CODES[overflow_code].http_status
                        freed_bytes += self._release_job_bytes_locked(job)
                        self._record_terminal_locked(job.job_id)
                        if not job.completion_emitted:
                            job.completion_emitted = True
                            completion_event = JobCompletionEvent(
                                job_id=job.job_id,
                                request_id=job.request_id,
                                status="failed",
                                http_status=job.error_status,
                                error_code=job.error_code,
                                format_name=job.format_name,
                                bytes_in=job.bytes_in,
                                duration_seconds=duration_s,
                                executed=True,
                                worker_pid=worker_pid,
                            )
                    else:
                        self._clear_sensitive_inputs_locked(job)
                        job.result_bytes = result_body
                        job.result_media_type = result_media_type
                        job.stored_bytes = result_size
                        self._store_bytes = projected_bytes
                        job.status = "succeeded"
                        job.finished_at = now_iso
                        job.expires_at_mono = now_mono + self._retention_seconds
                        job.expires_at = (now_dt + timedelta(seconds=self._retention_seconds)).isoformat()
                        if not job.completion_emitted:
                            job.completion_emitted = True
                            completion_event = JobCompletionEvent(
                                job_id=job.job_id,
                                request_id=job.request_id,
                                status="succeeded",
                                http_status=200,
                                error_code=None,
                                format_name=job.format_name,
                                bytes_in=job.bytes_in,
                                duration_seconds=duration_s,
                                executed=True,
                                worker_pid=worker_pid,
                            )
                else:
                    job.status = "failed"
                    job.finished_at = now_iso
                    job.error_code = ErrorCode.ENGINE_CRASH.value
                    job.error_message = "작업 결과가 비어 있다"
                    job.error_status = ERROR_CODES[ErrorCode.ENGINE_CRASH].http_status
                    freed_bytes += self._release_job_bytes_locked(job)
                    self._record_terminal_locked(job.job_id)

            if running_after is not None:
                self._notify_running_count(running_after)
            if completion_event is not None and self._on_job_finished is not None:
                self._on_job_finished(completion_event)
            if freed_bytes > 0 and self._on_heap_release is not None:
                self._on_heap_release()
