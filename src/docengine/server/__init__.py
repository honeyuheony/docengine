"""저장하지 않는 변환 서버(REQ-SRV-020~033, REQ-API-040). Starlette 앱이고 uvicorn으로 띄운다.

원본·중간 결과는 요청 처리 중 메모리에만 두고 응답이 끝나면 버린다. 엔진과 출력 생성은 미리 띄운 작업자 풀에서 돈다.
OpenAPI 문서: docs/spec/openapi.yaml
"""

from __future__ import annotations

import asyncio
import contextlib
import gc
import hashlib
import hmac
import importlib.util
import json
import logging
import math
import os
import signal
import threading
import time
import weakref
from collections.abc import AsyncGenerator, Callable, Iterator, Mapping
from concurrent.futures import Future
from dataclasses import dataclass, field
from functools import partial
from importlib.metadata import version
from itertools import chain
from pathlib import Path
from typing import Any, Protocol, TypeVar

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData
from starlette.exceptions import HTTPException
from starlette.formparsers import FormParser, MultiPartException, MultiPartParser
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from docengine.engines import REGISTRY, CappedCall, EngineOptions, Finish, detect
from docengine.engines import run as _DEFAULT_RUN
from docengine.engines.image.models import MODEL_DIR_ENV, ocr_model_tag
from docengine.engines.render.backends import (
    ENV_OFFICE_RENDERER as ENV_OFFICE_RENDERER,
)
from docengine.engines.render.backends import (
    VALID_OFFICE_RENDERERS as VALID_OFFICE_RENDERERS,
)
from docengine.engines.render.backends import (
    detect_office_renderer,
    office_renderer_mode,
)
from docengine.engines.worker import configure_server_allocator, release_unused_heap
from docengine.errors import ERROR_CODES, ErrorCode, ParseError
from docengine.link import find_text, hit_test, locate, locate_cell
from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    FormatCode,
    Page,
    from_json,
    page_from_json,
)
from docengine.model import types as _model_types
from docengine.model.versions import parse_signature, view_signature
from docengine.package import (
    file_sealer,
    read_package,
    stream_head,
)
from docengine.server.jobs import (
    DEFAULT_JOB_RETENTION_SECONDS,
    DEFAULT_JOB_STORE_MAX_BYTES,
    DEFAULT_MAX_QUEUED_JOBS,
    JOB_ID_PATTERN,
    JobCompletionEvent,
    JobStore,
)
from docengine.server.observability import (
    MetricsRegistry,
    RequestLogContext,
    RequestLoggingMiddleware,
    StructuredLogger,
)
from docengine.server.outputs import (
    KNOWN_OUTPUTS as KNOWN_OUTPUTS,
)
from docengine.server.outputs import (
    UNDERSTANDING_OUTPUTS as UNDERSTANDING_OUTPUTS,
)
from docengine.server.outputs import (
    BadField as _BadField,
)
from docengine.server.outputs import (
    PackageTailResult as _PackageTailResult,
)
from docengine.server.outputs import (
    canonical_view_signature as _canonical_view_signature,
)
from docengine.server.outputs import (
    document_view_signature as _document_view_signature,
)
from docengine.server.outputs import (
    no_output as _no_output,
)
from docengine.server.outputs import (
    output_of as _output_of,
)
from docengine.server.outputs import (
    outputs_body as _outputs_body,
)
from docengine.server.outputs import (
    package_output_of as _package_output_of,
)
from docengine.server.outputs import (
    package_tail_and_meta as _package_tail_and_meta,
)
from docengine.server.outputs import (
    package_tar_chunks as _package_tar_chunks,
)
from docengine.server.outputs import (
    parse_convert_form as _parse_convert_form,
)
from docengine.server.outputs import (
    tar_chunks_with_error as _tar_chunks_with_error,
)
from docengine.server.pool import (
    DEFAULT_MAX_JOBS_PER_WORKER,
    DEFAULT_MAX_WORKER_RSS_MIB,
    CanonicalNeeded,
    PooledEngineRun,
    WorkerPool,
)
from docengine.server.readiness import ReadinessMonitor
from docengine.view.flow import flow_html, grid_html
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import page_view_from_json

# 기존 시험이 docengine.server.run을 monkeypatch해 대역 엔진을 주입하므로 모듈 이름을 유지한다.
run = _DEFAULT_RUN
_logger = logging.getLogger(__name__)

T = TypeVar("T")
SIGNATURE_HEADER = "x-docengine-signature"
#: 처리 시간 상한 뒤 error.json을 보낼 여유. 검증 안 됨: 멈춘 클라이언트가 자리를 쥐는 시간을 줄이려고 잡은 값.
SEND_GRACE_SECONDS = 10.0
#: 자리·공유 결과를 기다리다 멈춤 요청을 알아채는 주기. 검증 안 됨: 사람이 느끼지 못할 만큼 짧게 잡은 값.
WAIT_POLL_SECONDS = 0.05
Converted = tuple[Canonical, dict[str, tuple[bytes, str]]]
_MEDIA_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "gif": "image/gif",
    "bmp": "image/bmp",
    "svg": "image/svg+xml",
    "webp": "image/webp",
}

ENV_MAX_ACTIVE = "DOCENGINE_SERVER_MAX_ACTIVE"
ENV_MAX_WAITING = "DOCENGINE_SERVER_MAX_WAITING"
ENV_TIMEOUT_SECONDS = "DOCENGINE_SERVER_TIMEOUT_SECONDS"
ENV_MAX_JOBS_PER_WORKER = "DOCENGINE_SERVER_MAX_JOBS_PER_WORKER"
ENV_MAX_WORKER_RSS_MIB = "DOCENGINE_SERVER_MAX_WORKER_RSS_MIB"
ENV_READY_INTERVAL_SECONDS = "DOCENGINE_SERVER_READY_INTERVAL_SECONDS"
ENV_DRAIN_SECONDS = "DOCENGINE_SERVER_DRAIN_SECONDS"
ENV_JOB_RETENTION_SECONDS = "DOCENGINE_SERVER_JOB_RETENTION_SECONDS"
ENV_JOB_STORE_MAX_BYTES = "DOCENGINE_SERVER_JOB_STORE_MAX_BYTES"
ENV_MAX_QUEUED_JOBS = "DOCENGINE_SERVER_MAX_QUEUED_JOBS"
ENV_MAX_ACTIVE_JOBS = "DOCENGINE_SERVER_MAX_ACTIVE_JOBS"
ENV_LOG_FORMAT = "DOCENGINE_LOG_FORMAT"
ENV_HMAC_SECRET = "DOCENGINE_HMAC_SECRET"
VALID_LOG_FORMATS = frozenset({"json", "text"})


def _parse_env_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name}는 정수여야 한다: {raw!r}") from exc


def _parse_env_optional_int(env: Mapping[str, str], name: str) -> int | None:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name}는 정수여야 한다: {raw!r}") from exc


def _parse_env_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name}는 숫자여야 한다: {raw!r}") from exc


def _parse_env_optional_float(env: Mapping[str, str], name: str) -> float | None:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name}는 숫자여야 한다: {raw!r}") from exc


def _parse_env_str(env: Mapping[str, str], name: str, default: str) -> str:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower()


def _parse_env_optional_bytes(env: Mapping[str, str], name: str) -> bytes | None:
    raw = env.get(name)
    if raw is None or raw == "":
        return None
    # 빈 문자열만 미설정으로 보고 공백만 있는 값도 앞뒤를 자르지 않고 비밀 값으로 쓴다(다른 _parse_env_*와 구분).
    try:
        return raw.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(f"{name}는 유효한 UTF-8 문자열이어야 한다") from None


@dataclass(frozen=True)
class ServerConfig:
    #: 동시에 변환하는 문서 수(작업자 풀 크기). 기본값 2는 유지한다.
    max_active: int = 2
    #: 기다릴 수 있는 요청 수. 넘으면 503(BUSY). 기본값 8은 유지한다.
    max_waiting: int = 8
    retry_after_seconds: int = 5
    #: 요청 본문 상한. 넘으면 413(TOO_LARGE). 검증 안 됨: 말뭉치 최대 문서(약 60MB)를 넘게 잡은 값.
    max_request_bytes: int = 100 * 1024 * 1024
    #: 서버 전체 처리 시간 상한(TH-52 300초). 넘으면 504(TIMEOUT).
    timeout_seconds: float = 300.0
    #: 주면 이 키로 본문을 서명한 요청(HMAC-SHA256, 16진 문자열)만 받는다(REQ-SRV-029).
    hmac_secret: bytes | None = field(default=None, repr=False)
    #: 보관 정책 B: 결과를 메모리에만 이 시간 동안 둔다. 0이면 끈다(기본, REQ-SRV-026).
    retention_seconds: float = 0.0
    #: 작업자 하나가 이 건수를 처리하면 새 작업자로 교체한다.
    max_jobs_per_worker: int = DEFAULT_MAX_JOBS_PER_WORKER
    #: 작업 사이 작업자 RSS가 이 MiB를 넘으면 새 작업자로 교체한다.
    max_worker_rss_mib: int = DEFAULT_MAX_WORKER_RSS_MIB
    #: 배경 준비 상태 점검 주기(초). 0이면 시작 시 1회만 확인한다.
    ready_interval_seconds: float = 60.0
    #: 정상 종료 시 진행 중 요청을 기다리는 시간(초). None이면 timeout_seconds를 쓴다.
    drain_seconds: float | None = None
    #: 완료된 비동기 작업 결과를 메모리에 보관하는 시간(초). 검증 안 됨: 제출 뒤 회수 여유 10분.
    job_retention_seconds: float = DEFAULT_JOB_RETENTION_SECONDS
    #: 비동기 작업 업로드·결과 메모리 보관 총량 상한(바이트). 검증 안 됨: 서버 풀 위 1GiB 예산.
    job_store_max_bytes: int = DEFAULT_JOB_STORE_MAX_BYTES
    #: 비동기 작업 대기열 상한. 검증 안 됨: 대형 문서 수십 건 대기를 허용하는 상한.
    max_queued_jobs: int = DEFAULT_MAX_QUEUED_JOBS
    #: 동시에 실행하는 비동기 작업 수 상한. None이면 max_active>=2일 때 max_active-1, 1이면 1(대화형 여유 1개 보장).
    max_active_jobs: int | None = None
    #: 구조화 로그 출력 형식(json 또는 text).
    log_format: str = "json"
    #: 오피스 조판기 모드(libreoffice 또는 none). None이면 시작 시 DOCENGINE_OFFICE_RENDERER 환경 변수를 읽는다.
    office_renderer: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.max_active, bool) or self.max_active < 1:
            raise ValueError(f"max_active는 1 이상 정수여야 한다: {self.max_active!r}")
        if isinstance(self.max_waiting, bool) or self.max_waiting < 0:
            raise ValueError(f"max_waiting은 0 이상 정수여야 한다: {self.max_waiting!r}")
        if isinstance(self.retry_after_seconds, bool) or self.retry_after_seconds < 1:
            raise ValueError(f"retry_after_seconds는 1 이상 정수여야 한다: {self.retry_after_seconds!r}")
        if isinstance(self.max_request_bytes, bool) or self.max_request_bytes < 1:
            raise ValueError(f"max_request_bytes는 1 이상 정수여야 한다: {self.max_request_bytes!r}")
        if (
            isinstance(self.timeout_seconds, bool)
            or not math.isfinite(self.timeout_seconds)
            or self.timeout_seconds <= 0
        ):
            raise ValueError(f"timeout_seconds는 0보다 큰 유한한 수여야 한다: {self.timeout_seconds!r}")
        if (
            isinstance(self.retention_seconds, bool)
            or not math.isfinite(self.retention_seconds)
            or self.retention_seconds < 0
        ):
            raise ValueError(f"retention_seconds는 0 이상 유한한 수여야 한다: {self.retention_seconds!r}")
        if isinstance(self.max_jobs_per_worker, bool) or self.max_jobs_per_worker < 1:
            raise ValueError(f"max_jobs_per_worker는 1 이상 정수여야 한다: {self.max_jobs_per_worker!r}")
        if isinstance(self.max_worker_rss_mib, bool) or self.max_worker_rss_mib < 1:
            raise ValueError(f"max_worker_rss_mib는 1 이상 정수여야 한다: {self.max_worker_rss_mib!r}")
        if (
            isinstance(self.ready_interval_seconds, bool)
            or not math.isfinite(self.ready_interval_seconds)
            or self.ready_interval_seconds < 0
        ):
            raise ValueError(f"ready_interval_seconds는 0 이상 유한한 수여야 한다: {self.ready_interval_seconds!r}")
        if self.drain_seconds is not None and (
            isinstance(self.drain_seconds, bool) or not math.isfinite(self.drain_seconds) or self.drain_seconds < 0
        ):
            raise ValueError(f"drain_seconds는 0 이상 유한한 수여야 한다: {self.drain_seconds!r}")
        if (
            isinstance(self.job_retention_seconds, bool)
            or not math.isfinite(self.job_retention_seconds)
            or self.job_retention_seconds <= 0
        ):
            raise ValueError(f"job_retention_seconds는 0보다 큰 유한한 수여야 한다: {self.job_retention_seconds!r}")
        if isinstance(self.job_store_max_bytes, bool) or self.job_store_max_bytes < 1:
            raise ValueError(f"job_store_max_bytes는 1 이상 정수여야 한다: {self.job_store_max_bytes!r}")
        if isinstance(self.max_queued_jobs, bool) or self.max_queued_jobs < 0:
            raise ValueError(f"max_queued_jobs는 0 이상 정수여야 한다: {self.max_queued_jobs!r}")
        if self.max_active_jobs is not None and (
            isinstance(self.max_active_jobs, bool) or self.max_active_jobs < 1 or self.max_active_jobs > self.max_active
        ):
            raise ValueError(
                f"max_active_jobs는 1 이상 max_active({self.max_active}) 이하 정수여야 한다: {self.max_active_jobs!r}"
            )
        if self.log_format not in VALID_LOG_FORMATS:
            raise ValueError(f"log_format은 json 또는 text여야 한다: {self.log_format!r}")
        if self.office_renderer is not None and self.office_renderer not in VALID_OFFICE_RENDERERS:
            raise ValueError(f"office_renderer는 libreoffice 또는 none이어야 한다: {self.office_renderer!r}")

    @property
    def effective_drain_seconds(self) -> float:
        return self.timeout_seconds if self.drain_seconds is None else self.drain_seconds

    @property
    def effective_max_active_jobs(self) -> int:
        if self.max_active_jobs is not None:
            return self.max_active_jobs
        return self.max_active - 1 if self.max_active >= 2 else 1

    @classmethod
    def from_cli_and_env(
        cls,
        *,
        max_active: int | None = None,
        max_waiting: int | None = None,
        timeout_seconds: float | None = None,
        max_jobs_per_worker: int | None = None,
        job_retention_seconds: float | None = None,
        job_store_max_bytes: int | None = None,
        max_queued_jobs: int | None = None,
        max_active_jobs: int | None = None,
        log_format: str | None = None,
        office_renderer: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> ServerConfig:
        """명령줄 인자 > 환경 변수 > 기본값 순서로 설정을 만들고 검증한다."""
        source = os.environ if env is None else env
        defaults = cls()
        return cls(
            max_active=(
                max_active if max_active is not None else _parse_env_int(source, ENV_MAX_ACTIVE, defaults.max_active)
            ),
            max_waiting=(
                max_waiting
                if max_waiting is not None
                else _parse_env_int(source, ENV_MAX_WAITING, defaults.max_waiting)
            ),
            timeout_seconds=(
                timeout_seconds
                if timeout_seconds is not None
                else _parse_env_float(source, ENV_TIMEOUT_SECONDS, defaults.timeout_seconds)
            ),
            hmac_secret=_parse_env_optional_bytes(source, ENV_HMAC_SECRET),
            max_jobs_per_worker=(
                max_jobs_per_worker
                if max_jobs_per_worker is not None
                else _parse_env_int(source, ENV_MAX_JOBS_PER_WORKER, defaults.max_jobs_per_worker)
            ),
            max_worker_rss_mib=_parse_env_int(source, ENV_MAX_WORKER_RSS_MIB, defaults.max_worker_rss_mib),
            ready_interval_seconds=_parse_env_float(
                source, ENV_READY_INTERVAL_SECONDS, defaults.ready_interval_seconds
            ),
            drain_seconds=_parse_env_optional_float(source, ENV_DRAIN_SECONDS),
            job_retention_seconds=(
                job_retention_seconds
                if job_retention_seconds is not None
                else _parse_env_float(source, ENV_JOB_RETENTION_SECONDS, defaults.job_retention_seconds)
            ),
            job_store_max_bytes=(
                job_store_max_bytes
                if job_store_max_bytes is not None
                else _parse_env_int(source, ENV_JOB_STORE_MAX_BYTES, defaults.job_store_max_bytes)
            ),
            max_queued_jobs=(
                max_queued_jobs
                if max_queued_jobs is not None
                else _parse_env_int(source, ENV_MAX_QUEUED_JOBS, defaults.max_queued_jobs)
            ),
            max_active_jobs=(
                max_active_jobs if max_active_jobs is not None else _parse_env_optional_int(source, ENV_MAX_ACTIVE_JOBS)
            ),
            log_format=(
                log_format.strip().lower()
                if log_format is not None
                else _parse_env_str(source, ENV_LOG_FORMAT, defaults.log_format)
            ),
            office_renderer=(
                office_renderer.strip().lower() if office_renderer is not None else office_renderer_mode(source)
            ),
        )


class Gate:
    """동시 처리 수와 대기열 상한(REQ-SRV-024)."""

    def __init__(self, max_active: int, max_waiting: int) -> None:
        self._limit = max_active + max_waiting
        self._active = threading.Semaphore(max_active)
        self._lock = threading.Lock()
        self.admitted = 0
        self.active = 0

    def waiting(self) -> int:
        return self.admitted

    def active_count(self) -> int:
        with self._lock:
            return self.active

    def waiting_count(self) -> int:
        with self._lock:
            return max(0, self.admitted - self.active)

    def admit(self) -> None:
        with self._lock:
            if self.admitted >= self._limit:
                raise ParseError(ErrorCode.BUSY, "변환 대기열이 찼다. Retry-After 뒤에 다시 보낸다")
            self.admitted += 1

    def dismiss(self) -> None:
        with self._lock:
            self.admitted -= 1

    def enter(self, give_up: threading.Event) -> bool:
        """동시 처리 자리를 얻으면 True, give_up이 먼저 켜지면 False."""
        while not self._active.acquire(timeout=WAIT_POLL_SECONDS):
            if give_up.is_set():
                return False
        with self._lock:
            self.active += 1
        return True

    def leave(self) -> None:
        with self._lock:
            self.active = max(0, self.active - 1)
        self._active.release()

    @contextlib.contextmanager
    def slot(self) -> Iterator[None]:
        self.admit()
        try:
            with self._active:
                with self._lock:
                    self.active += 1
                try:
                    yield
                finally:
                    with self._lock:
                        self.active = max(0, self.active - 1)
        finally:
            self.dismiss()


class InFlight:
    """같은 열쇠의 작업이 처리 중이면 한 번만 하고 결과를 나눠 준다. 끝나면 결과를 버린다(REQ-SRV-025)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: dict[str, Future[Any]] = {}
        self._waiters: dict[Future[Any], int] = {}

    def pending(self) -> int:
        return len(self._running)

    def claim(self, key: str) -> tuple[Future[Any], bool]:
        """(결과를 담을 Future, 호출자가 변환을 맡았는가)를 돌려준다. 맡은 쪽은 settle을 반드시 부른다."""
        with self._lock:
            future = self._running.get(key)
            if future is not None:
                self._waiters[future] = self._waiters.get(future, 0) + 1
                return future, False
            future = self._running[key] = Future()
            self._waiters[future] = 0
            return future, True

    def leave_waiter(self, future: Future[Any]) -> None:
        with self._lock:
            remaining = self._waiters.get(future, 0) - 1
            if remaining > 0:
                self._waiters[future] = remaining
            else:
                self._waiters.pop(future, None)

    def needs_result_or_release(self, key: str, future: Future[Any]) -> bool:
        """대기자가 있으면 True(정본 전달 필요), 없으면 키를 원자적으로 닫고 False를 돌려준다."""
        with self._lock:
            if self._running.get(key) is not future:
                return False
            if self._waiters.get(future, 0) > 0:
                return True
            self._running.pop(key, None)
            self._waiters.pop(future, None)
            if not future.done():
                future.set_exception(_ConversionAbandoned())
            return False

    def settle(self, key: str, future: Future[Any], value: Any = None, error: BaseException | None = None) -> None:
        """이미 끝낸 Future면 아무것도 하지 않는다."""
        with self._lock:
            if future.done():
                return
            if self._running.get(key) is future:
                self._running.pop(key, None)
            self._waiters.pop(future, None)
            if error is not None:
                future.set_exception(error)
            else:
                future.set_result(value)

    def run(self, key: str, work: Callable[[], T]) -> T:
        future, owner = self.claim(key)
        if not owner:
            try:
                result: T = future.result()
                return result
            finally:
                self.leave_waiter(future)
        try:
            value = work()
        except BaseException as error:
            self.settle(key, future, error=error)
            raise
        self.settle(key, future, value=value)
        return value


class Retained:
    """보관 정책 B: 결과를 정한 시간 동안 메모리에만 둔다."""

    def __init__(self, seconds: float) -> None:
        self._seconds = seconds
        self._items: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def size(self) -> int:
        self._expire()
        return len(self._items)

    def _expire(self) -> None:
        now = time.monotonic()
        with self._lock:
            for key in [k for k, (expires, _) in self._items.items() if expires <= now]:
                del self._items[key]

    def get(self, key: str) -> Any:
        self._expire()
        found = self._items.get(key)
        return found[1] if found else None

    def put(self, key: str, value: Any) -> None:
        if self._seconds > 0:
            with self._lock:
                self._items[key] = (time.monotonic() + self._seconds, value)


def _error(error: ParseError, retry_after: int | None = None) -> JSONResponse:
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    status = ERROR_CODES[error.code].http_status
    return JSONResponse({"error": error.code.value, "message": error.message}, status, headers=headers)


def _result_key(
    process_secret: bytes,
    data: bytes,
    filename: str,
    password: str | None,
    *,
    ocr_images: bool = True,
    ocr_furniture_pictures: bool = True,
    picture_layout: bool = False,
) -> str:
    """보관·진행 중 공유의 키. 원본·파일 이름·비밀번호·OCR 옵션이 모두 같은 요청만 결과를 나눠 쓴다(REQ-SRV-025·026·037)."""
    # 비밀번호는 프로세스마다 새로 뽑은 비밀값을 씌운 HMAC 안에만 들어가 키에서 거꾸로 맞춰 볼 수 없다.
    material = json.dumps(
        [
            hashlib.sha256(data).hexdigest(),
            filename,
            password,
            ocr_images,
            ocr_furniture_pictures,
            picture_layout,
        ]
    ).encode("utf-8")
    return hmac.new(process_secret, material, hashlib.sha256).hexdigest()


async def _single_chunk(body: bytes) -> AsyncGenerator[bytes, None]:
    yield body


def _unauthorized(error: PermissionError) -> JSONResponse:
    return JSONResponse({"error": "UNAUTHORIZED", "message": str(error)}, 401)


class _ClientGone(Exception):
    """클라이언트 연결이 끊겼다."""


class _ConversionAbandoned(Exception):
    """변환을 맡은 요청이 결과 없이 끝났다. 기다리던 요청은 스스로 다시 변환한다."""


class _EngineHandle(Protocol):
    """서버가 엔진 실행 객체에서 쓰는 최소 계약. EngineRun과 시험용 ScriptedRun이 모두 따른다."""

    @property
    def images(self) -> dict[str, tuple[bytes, str]]: ...

    def __iter__(self) -> Iterator[Page]: ...

    def result(self) -> Canonical: ...

    def kill(self) -> None: ...

    def close(self) -> None: ...


class _CallHandle(Protocol):
    def result(self) -> Any: ...

    def kill(self) -> None: ...

    def close(self) -> None: ...


class _ServerRunner(Protocol):
    """서버의 엔진 실행과 출력 생성을 한 곳으로 모으는 실행기."""

    def start_engine(
        self,
        data: bytes,
        filename: str,
        options: EngineOptions,
        finish: Finish,
        stop_event: threading.Event,
        *,
        stream_pages: bool = True,
        conditional_canonical: bool = False,
        on_need_canonical: CanonicalNeeded | None = None,
    ) -> _EngineHandle: ...

    def start_call(
        self,
        task: Callable[..., Any],
        arguments: tuple[Any, ...],
        fmt: FormatCode | None,
        stop_event: threading.Event,
    ) -> _CallHandle: ...


class _PoolRunner:
    """엔진 실행과 공유·보관 출력 생성을 WorkerPool 작업자로 돌린다. run이 대역이면 그 대역을 부른다."""

    def __init__(self, pool: WorkerPool) -> None:
        self._pool = pool

    def start_engine(
        self,
        data: bytes,
        filename: str,
        options: EngineOptions,
        finish: Finish,
        stop_event: threading.Event,
        *,
        stream_pages: bool = True,
        conditional_canonical: bool = False,
        on_need_canonical: CanonicalNeeded | None = None,
    ) -> _EngineHandle:
        if run is not _DEFAULT_RUN:
            return run(data, filename, options, finish=finish)
        return self._pool.run(
            data,
            filename,
            options,
            finish=finish,
            stream_pages=stream_pages,
            conditional_canonical=conditional_canonical,
            on_need_canonical=on_need_canonical,
            stop_event=stop_event,
        )

    def start_call(
        self,
        task: Callable[..., Any],
        arguments: tuple[Any, ...],
        fmt: FormatCode | None,
        stop_event: threading.Event,
    ) -> _CallHandle:
        if run is not _DEFAULT_RUN:
            return CappedCall(task, arguments, fmt)
        return self._pool.call(task, arguments, fmt, stop_event=stop_event)


class _RequestWork:
    """요청 하나가 쥔 Gate 자리와 엔진 실행. stop이 실행을 끝내면 막혀 있던 수신이 바로 풀린다."""

    def __init__(self, gate: Gate, runner: _ServerRunner) -> None:
        self._gate = gate
        self._runner = runner
        self._stopping = threading.Event()
        self._stop_reason: Exception | None = None
        self._admitted = False
        self._active = False
        self._engine: _EngineHandle | None = None
        self._call: _CallHandle | None = None
        self._worker_pid: int | None = None
        self._output: tuple[Callable[..., Any], tuple[Any, ...]] = (_no_output, ())
        self._pass_images = False
        self._pages: Iterator[Page] = iter(())

    @property
    def worker_pid(self) -> int | None:
        if isinstance(self._engine, PooledEngineRun) and self._engine.worker_pid is not None:
            self._worker_pid = self._engine.worker_pid
        return self._worker_pid

    @property
    def images(self) -> dict[str, tuple[bytes, str]]:
        assert self._engine is not None
        return self._engine.images

    @property
    def is_pooled_engine(self) -> bool:
        return isinstance(self._engine, PooledEngineRun)

    @property
    def format_label(self) -> str:
        if isinstance(self._engine, PooledEngineRun):
            return self._engine.format_label
        return "unknown"

    @property
    def layout_backend(self) -> tuple[str, str] | None:
        if isinstance(self._engine, PooledEngineRun):
            return self._engine.layout_backend
        return None

    @property
    def has_grids(self) -> bool:
        if isinstance(self._engine, PooledEngineRun):
            return self._engine.has_grids
        return False

    def stop(self, reason: Exception) -> None:
        """이벤트 루프에서만 부른다. start는 엔진을 띄운 뒤 멈춤을 다시 보므로 어느 순서든 프로세스가 끝난다."""
        if self._stop_reason is not None:
            return
        self._stop_reason = reason
        self._stopping.set()
        if self._engine is not None:
            self._engine.kill()
        # 출력 프로세스는 처리기 스레드가 바꿔 끼우므로 한 번 읽은 값으로 끝낸다.
        if (call := self._call) is not None:
            call.kill()

    def raise_if_stopped(self) -> None:
        if self._stop_reason is not None:
            raise self._stop_reason

    def admit(self) -> None:
        self._gate.admit()
        self._admitted = True

    def dismiss(self) -> None:
        if self._admitted:
            self._admitted = False
            self._gate.dismiss()

    def plan_output(self, task: Callable[..., Any], *arguments: Any, pass_images: bool = False) -> None:
        """정본에서 응답 출력을 만들 task(정본, *arguments)를 정한다. start 전에 부른다."""
        self._output = (task, arguments)
        self._pass_images = pass_images

    def start(
        self,
        data: bytes,
        filename: str,
        options: EngineOptions,
        *,
        stream_pages: bool = True,
        conditional_canonical: bool = False,
        on_need_canonical: CanonicalNeeded | None = None,
    ) -> Page | None:
        """자리를 기다려 엔진을 띄우고 첫 쪽을 돌려준다. 쪽이 없거나 스트리밍하지 않으면 None을 돌려준다."""
        self._active = self._gate.enter(self._stopping)
        self.raise_if_stopped()
        finish = partial(_package_output_of if self._pass_images else _output_of, *self._output)
        try:
            self._engine = self._runner.start_engine(
                data,
                filename,
                options,
                finish,
                self._stopping,
                stream_pages=stream_pages,
                conditional_canonical=conditional_canonical,
                on_need_canonical=on_need_canonical,
            )
        except ParseError:
            self.raise_if_stopped()
            raise
        if isinstance(self._engine, PooledEngineRun):
            self._worker_pid = self._engine.worker_pid
        if not stream_pages:
            self._pages = iter(())
            self.raise_if_stopped()
            return None
        self._pages = iter(self._engine)
        self.raise_if_stopped()
        return next(self.guarded(self._pages), None)

    def remaining_pages(self) -> Iterator[Page]:
        return self._pages

    @property
    def failed_in_output_stage(self) -> bool:
        return bool(getattr(self._engine, "in_output_stage", False))

    def result(self) -> Converted:
        assert self._engine is not None
        try:
            return self._engine.result(), self._engine.images
        except ParseError:
            self.raise_if_stopped()
            raise

    def optional_result(self) -> Converted | None:
        """조건부 정본 전달에서 정본을 받았으면 (정본, 그림 표), 생략했으면 None을 돌려준다."""
        assert isinstance(self._engine, PooledEngineRun)
        try:
            canonical, images = self._engine.optional_result()
        except ParseError:
            self.raise_if_stopped()
            raise
        if canonical is None:
            return None
        return canonical, images

    def produce(self, canonical: Canonical | None, *extra_args: Any) -> Any:
        """이 요청이 실행한 엔진이 만든 출력을 받는다. 보관·공유 결과면 풀 작업자에서 상한 아래로 만든다."""
        finished = getattr(self._engine, "finished", None)
        if callable(finished):
            try:
                return finished()
            except ParseError:
                self.raise_if_stopped()
                raise
        assert canonical is not None
        task, arguments = self._output
        try:
            self._call = self._runner.start_call(
                task, (canonical, *arguments, *extra_args), canonical.metadata.format, self._stopping
            )
            call_pid = getattr(self._call, "worker_pid", None)
            if isinstance(call_pid, int):
                self._worker_pid = call_pid
        except ParseError:
            self.raise_if_stopped()
            raise
        try:
            self.raise_if_stopped()
            return self._call.result()
        except ParseError:
            self.raise_if_stopped()
            raise
        finally:
            self._call.close()
            self._call = None

    def guarded(self, entries: Iterator[T]) -> Iterator[T]:
        try:
            for entry in entries:
                self.raise_if_stopped()
                yield entry
        except ParseError:
            # 프로세스를 일부러 끝내면 수신이 ENGINE_CRASH로 풀리므로 멈춘 이유로 바꿔 올린다.
            self.raise_if_stopped()
            raise

    async def wait_shared(self, future: Future[Any]) -> Any:
        while not future.done():
            self.raise_if_stopped()
            await asyncio.sleep(WAIT_POLL_SECONDS)
        return future.result()

    def release(self) -> None:
        if self._engine is not None:
            self._engine.kill()
            self._engine.close()
            self._engine = None
        self._pages = iter(())
        if self._active:
            self._active = False
            self._gate.leave()
        self.dismiss()


class _PackageResponse(Response):
    """tar 조각을 만드는 대로 보낸다. StreamingResponse는 연결이 끊겼을 때 정리 시점을 보장하지 않아 따로 둔다."""

    def __init__(
        self,
        chunks: Iterator[bytes],
        send_deadline: float,
        on_end: Callable[[], None],
        on_sent: Callable[[], None] | None = None,
    ) -> None:
        self.status_code = 200
        self.media_type = "application/x-tar"
        self.background = None
        self.init_headers()
        self._chunks = chunks
        self._send_deadline = send_deadline
        self._on_end = on_end
        self._on_sent = on_sent

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
            while (chunk := await run_in_threadpool(next, self._chunks, None)) is not None:
                # 읽지 않는 클라이언트가 자리를 계속 쥐지 못하게 한다.
                async with asyncio.timeout(self._send_deadline - time.monotonic()):
                    await send({"type": "http.response.body", "body": chunk, "more_body": True})
            # 응답 끝을 본 클라이언트의 다음 요청이 BUSY를 받지 않도록 자리를 먼저 돌려준다.
            self._chunks = iter(())
            self._on_end()
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        except (_ClientGone, TimeoutError):
            return
        finally:
            self._chunks = iter(())
            self._on_end()
            if self._on_sent is not None:
                self._on_sent()


async def _stop_on_disconnect(receive: Receive, work: _RequestWork) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass
    work.stop(_ClientGone())


def _package_input(raw: bytes) -> tuple[str, dict[str, tuple[bytes, str]]]:
    files = dict(read_package(raw))
    if "canonical.json" not in files:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "정본 JSON을 뺀 패키지로는 쪽을 다시 그릴 수 없다")
    images = {}
    for name, data in files.items():
        if name.startswith("images/"):
            ref, _, extension = name[len("images/") :].partition(".")
            images[ref] = (data, _MEDIA_TYPES.get(extension, "application/octet-stream"))
    return files["canonical.json"].decode("utf-8"), images


async def _canonical_text_input(form: Any) -> tuple[str, dict[str, tuple[bytes, str]]]:
    if form.get("package") is not None:
        return _package_input(await form["package"].read())
    if form.get("canonical") is not None:
        return (await form["canonical"].read()).decode("utf-8"), {}
    raise ParseError(ErrorCode.CORRUPT, "package나 canonical 파일이 필요하다")


async def _document_input(form: Any) -> tuple[Canonical, dict[str, tuple[bytes, str]]]:
    text, images = await _canonical_text_input(form)
    return from_json(text), images


def _watermarked_svg(svg: str, text: str, width: float, height: float) -> str:
    from xml.sax.saxutils import escape

    mark = (
        f'<text x="{width / 2:.1f}" y="{height / 2:.1f}" font-size="{min(width, height) / 12:.1f}" fill="#000000" '
        f'fill-opacity="0.15" text-anchor="middle" transform="rotate(-30 {width / 2:.1f} {height / 2:.1f})">'
        f"{escape(text)}</text>"
    )
    return svg.replace("</svg>", mark + "\n</svg>")


class _DrainState:
    """정상 종료(SIGTERM) 중 새 요청 거절과 진행 중 요청·작업 완료 대기를 관리한다."""

    def __init__(self) -> None:
        self.draining = False
        self._converts: set[_RequestWork] = set()
        self._renders = 0
        self._running_jobs = 0
        self._zero: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self) -> asyncio.Event:
        self._loop = asyncio.get_running_loop()
        self._zero = asyncio.Event()
        self._sync_zero()
        return self._zero

    def _sync_zero(self) -> None:
        if self._zero is None:
            return
        if not self._converts and self._renders == 0 and self._running_jobs == 0:
            self._zero.set()
        else:
            self._zero.clear()

    def set_running_jobs(self, count: int) -> None:
        self._running_jobs = max(0, count)
        loop = self._loop
        if loop is not None and not loop.is_closed():
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(self._sync_zero)

    def begin_drain(self) -> bool:
        if self.draining:
            return False
        self.draining = True
        return True

    def enter_convert(self, work: _RequestWork) -> bool:
        if self.draining:
            return False
        self._converts.add(work)
        self._sync_zero()
        return True

    def leave_convert(self, work: _RequestWork) -> None:
        self._converts.discard(work)
        self._sync_zero()

    def enter_render(self) -> bool:
        if self.draining:
            return False
        self._renders += 1
        self._sync_zero()
        return True

    def leave_render(self) -> None:
        self._renders = max(0, self._renders - 1)
        self._sync_zero()

    def stop_active(self, reason: Exception) -> None:
        for work in list(self._converts):
            work.stop(reason)


def _image_extra_available() -> bool:
    """onnxruntime 등을 실제로 적재하지 않고 image 설치 묶음 존재 여부만 확인한다."""
    try:
        return all(importlib.util.find_spec(name) is not None for name in ("numpy", "onnxruntime", "PIL", "yaml"))
    except (ModuleNotFoundError, ValueError):
        # 설치 묶음을 막거나 sys.modules에 None을 둔 환경은 없는 경우와 같게 다룬다.
        return False


def _detect_server_ocr_tag() -> str | None:
    """서버 시작 시 한 번 image extras와 OCR 모델 세 파일을 onnxruntime 적재 없이 검증해 표지를 정한다."""
    folder = os.environ.get(MODEL_DIR_ENV)
    if not folder:
        return None
    if not _image_extra_available():
        _logger.warning("image 설치 묶음이 없어 OCR 없이(ocroff) 시작한다")
        return None
    try:
        return ocr_model_tag(Path(folder))
    except (ParseError, OSError) as error:
        # 모델 파일이 없거나 해시가 틀리면 서버 기동을 막지 않고 이유를 한 줄 남긴 뒤 ocroff로 시작한다.
        _logger.warning("OCR 모델 검증에 실패해 ocroff로 시작한다: %s", error)
        return None


_startup_objects_frozen = False


def _freeze_startup_objects_once() -> None:
    """프로세스에서 처음 시작하는 앱에서만 gc.freeze한다. 한 프로세스가 앱을 여러 번 만들어도 고정 객체가 쌓이지 않게 한다."""
    global _startup_objects_frozen
    if not _startup_objects_frozen:
        _startup_objects_frozen = True
        gc.collect()
        gc.freeze()


def create_app(config: ServerConfig | None = None) -> Starlette:
    config = config or ServerConfig()
    configured_office_renderer = (
        config.office_renderer if config.office_renderer is not None else office_renderer_mode(os.environ)
    )
    configure_server_allocator()
    server_ocr_tag = _detect_server_ocr_tag()
    office_renderer, libreoffice_version = detect_office_renderer(configured_office_renderer)
    gate = Gate(config.max_active, config.max_waiting)
    shared = InFlight()
    retained = Retained(config.retention_seconds)
    pool = WorkerPool(
        config.max_active,
        max_jobs_per_worker=config.max_jobs_per_worker,
        max_worker_rss_mib=config.max_worker_rss_mib,
        office_renderer=configured_office_renderer,
    )
    readiness = ReadinessMonitor(pool, interval_seconds=config.ready_interval_seconds)
    drain = _DrainState()
    runner: _ServerRunner = _PoolRunner(pool)
    metrics = MetricsRegistry()
    structured_logger = StructuredLogger(log_format=config.log_format)
    result_key_secret = os.urandom(32)
    request_limit = config.max_request_bytes
    trim_lock = threading.Lock()
    trim_timer: asyncio.TimerHandle | None = None
    last_trim_at = 0.0

    def trim_server_heap() -> None:
        nonlocal last_trim_at
        if not trim_lock.acquire(blocking=False):
            return
        try:
            gc.collect()
            release_unused_heap()
            last_trim_at = time.monotonic()
        finally:
            trim_lock.release()

    def schedule_heap_trim() -> None:
        """요청 프레임과 응답 버퍼가 풀린 뒤 gc+malloc_trim을 수행한다(보관 꺼짐일 때만)."""
        nonlocal trim_timer
        if config.retention_seconds != 0:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            trim_server_heap()
            return
        if trim_timer is not None and not trim_timer.cancelled():
            return
        # 부하 중에는 최소 2초 간격으로 묶고, 유휴 직후에는 0.2초 뒤 바로 회수한다.
        delay = 0.2 if time.monotonic() - last_trim_at >= 2.0 else 2.0

        def _fire() -> None:
            nonlocal trim_timer
            trim_timer = None
            loop.run_in_executor(None, trim_server_heap)

        trim_timer = loop.call_later(delay, _fire)

    def on_job_finished(event: JobCompletionEvent) -> None:
        if event.executed and event.status in ("succeeded", "failed"):
            fmt = event.format_name or "unknown"
            metrics.observe_conversion_duration("/v1/jobs", fmt, event.duration_seconds)
        if event.error_code is not None:
            metrics.record_error("/v1/jobs", event.error_code)
        structured_logger.emit_job_completion(event)

    jobs = JobStore(
        pool,
        max_active_jobs=config.effective_max_active_jobs,
        max_queued_jobs=config.max_queued_jobs,
        job_store_max_bytes=config.job_store_max_bytes,
        job_retention_seconds=config.job_retention_seconds,
        timeout_seconds=config.timeout_seconds,
        retry_after_seconds=config.retry_after_seconds,
        on_running_change=drain.set_running_jobs,
        on_heap_release=trim_server_heap,
        on_job_finished=on_job_finished,
        ocr_tag=server_ocr_tag,
    )

    def close_runtime() -> None:
        jobs.close()
        readiness.stop()
        pool.close()

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncGenerator[None, None]:
        loop = asyncio.get_running_loop()
        zero_event = drain.bind_loop()
        # uvicorn 기본 접근 로그와 구조화 로그가 겹치지 않도록 lifespan 동안 uvicorn.access를 끈다.
        uvicorn_access = logging.getLogger("uvicorn.access")
        prev_access_disabled = uvicorn_access.disabled
        uvicorn_access.disabled = True
        # 앱을 다 만든 뒤의 객체를 gc 순회에서 빼, 요청 사이 힙 정리(gc.collect)가 GIL을 쥐는 시간을 줄인다. 측정함(2026-12-17): 7ms → 0ms.
        _freeze_startup_objects_once()
        pool.start()
        jobs.start()
        readiness.start()

        prev_sigterm: Any = None
        installed_sigterm = False
        drain_task: asyncio.Task[None] | None = None

        async def drain_and_signal() -> None:
            drain.begin_drain()
            jobs.begin_drain()
            await run_in_threadpool(readiness.stop)
            wait_seconds = config.effective_drain_seconds
            if not zero_event.is_set() and wait_seconds > 0:
                try:
                    await asyncio.wait_for(zero_event.wait(), timeout=wait_seconds)
                except TimeoutError:
                    pass
            stop_reason = ParseError(ErrorCode.BUSY, "변환 서버가 정상 종료 시간을 넘어 작업을 중단했다")
            drain.stop_active(stop_reason)
            jobs.stop_active(stop_reason)
            if callable(prev_sigterm):
                prev_sigterm(signal.SIGTERM, None)
            elif installed_sigterm and prev_sigterm != signal.SIG_IGN:
                await run_in_threadpool(close_runtime)
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                signal.raise_signal(signal.SIGTERM)

        def on_sigterm(signum: int, frame: Any) -> None:
            nonlocal drain_task
            if not drain.begin_drain():
                # 두 번째 SIGTERM이면 대기를 멈추고 즉시 종료로 넘긴다(m5).
                def _force_stop() -> None:
                    if drain_task is not None:
                        drain_task.cancel()
                    force_reason = ParseError(ErrorCode.BUSY, "변환 서버 종료 신호로 작업을 중단했다")
                    jobs.begin_drain()
                    drain.stop_active(force_reason)
                    jobs.stop_active(force_reason)
                    if installed_sigterm and not callable(prev_sigterm) and prev_sigterm != signal.SIG_IGN:
                        close_runtime()
                        signal.signal(signal.SIGTERM, signal.SIG_DFL)
                        signal.raise_signal(signum)

                loop.call_soon_threadsafe(_force_stop)
                if callable(prev_sigterm):
                    prev_sigterm(signum, frame)
                return

            def _schedule_drain() -> None:
                nonlocal drain_task
                if drain_task is None:
                    drain_task = asyncio.create_task(drain_and_signal())

            loop.call_soon_threadsafe(_schedule_drain)

        if hasattr(signal, "SIGTERM") and threading.current_thread() is threading.main_thread():
            prev_sigterm = signal.getsignal(signal.SIGTERM)
            if prev_sigterm != signal.SIG_IGN:
                signal.signal(signal.SIGTERM, on_sigterm)
                installed_sigterm = True

        try:
            yield
        finally:
            drain.begin_drain()
            jobs.begin_drain()
            if drain_task is not None and not drain_task.done():
                drain_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await drain_task
            if installed_sigterm:
                signal.signal(signal.SIGTERM, prev_sigterm)
            if trim_timer is not None:
                trim_timer.cancel()
            shutdown_reason = ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다")
            drain.stop_active(shutdown_reason)
            jobs.stop_active(shutdown_reason)
            await run_in_threadpool(close_runtime)
            uvicorn_access.disabled = prev_access_disabled

    class InMemoryMultiPartParser(MultiPartParser):
        #: 업로드 파일이 임시 디스크 파일로 넘어가지 않도록 요청 상한까지 메모리에 둔다(REQ-SRV-020).
        spool_max_size = request_limit

    async def read_form(request: Request, body: bytes) -> FormData:
        """request.form()과 같게 읽되 spool 크기는 이 앱의 파서에만 둔다(Starlette 전역을 바꾸지 않음)."""
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        try:
            if content_type == "multipart/form-data":
                return await InMemoryMultiPartParser(request.headers, _single_chunk(body)).parse()
            if content_type == "application/x-www-form-urlencoded":
                return await FormParser(request.headers, _single_chunk(body)).parse()
        except MultiPartException as error:
            raise HTTPException(status_code=400, detail=error.message) from error
        return FormData()

    async def read_checked(request: Request) -> bytes:
        """길이를 알리지 않은 본문도 상한을 넘는 조각에서 읽기를 멈춘다. 서명 머리글이 없으면 본문을 읽지 않는다."""
        too_large = ParseError(ErrorCode.TOO_LARGE, f"요청 크기가 상한 {config.max_request_bytes}바이트를 넘었다")
        if int(request.headers.get("content-length") or 0) > config.max_request_bytes:
            raise too_large
        signature = request.headers.get(SIGNATURE_HEADER, "")
        if config.hmac_secret is not None and (
            len(signature) != hashlib.sha256().digest_size * 2 or not signature.isascii()
        ):
            raise PermissionError("서명이 없거나 맞지 않는다")
        received = bytearray()
        async for piece in request.stream():
            received += piece
            if len(received) > config.max_request_bytes:
                raise too_large
        body = bytes(received)
        if config.hmac_secret is not None:
            expected = hmac.new(config.hmac_secret, body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature):
                raise PermissionError("서명이 없거나 맞지 않는다")
        return body

    async def retained_or_shared(cache_key: str, work: _RequestWork) -> tuple[Converted | None, Future[Any] | None]:
        """(이미 있는 결과, 변환을 맡았을 때의 Future) 가운데 하나를 돌려준다."""
        while True:
            kept: Converted | None = retained.get(cache_key)
            if kept is not None:
                return kept, None
            work.admit()
            flight, owner = shared.claim(cache_key)
            if owner:
                return None, flight
            try:
                converted: Converted = await work.wait_shared(flight)
                return converted, None
            except _ConversionAbandoned:
                continue
            finally:
                shared.leave_waiter(flight)
                work.dismiss()

    def log_ctx_of(request: Request) -> RequestLogContext | None:
        ctx: RequestLogContext | None = getattr(request.state, "log_ctx", None)
        return ctx

    async def convert_endpoint(request: Request) -> Response:
        started = time.monotonic()
        log_ctx = log_ctx_of(request)
        work = _RequestWork(gate, runner)
        if not drain.enter_convert(work):
            metrics.record_http_request("/v1/convert", "unknown", 503)
            metrics.record_error("/v1/convert", ErrorCode.BUSY.value)
            if log_ctx is not None:
                log_ctx.error_code = ErrorCode.BUSY.value
            return _error(
                ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다. Retry-After 뒤에 다시 보낸다"),
                config.retry_after_seconds,
            )
        cache_key = ""
        flight: Future[Any] | None = None
        ready: Converted | None = None
        handed_off = False
        admitted_conversion = False
        detected_format = "unknown"
        recorded_status = 200
        timer: asyncio.TimerHandle | None = None
        watcher: asyncio.Task[None] | None = None
        ended = False

        def end_request() -> None:
            nonlocal ended, flight, ready
            if ended:
                return
            ended = True
            if timer is not None:
                timer.cancel()
            if watcher is not None:
                watcher.cancel()
            if flight is not None:
                shared.settle(cache_key, flight, error=_ConversionAbandoned())
                flight = None
            ready = None
            if log_ctx is not None:
                if detected_format != "unknown":
                    log_ctx.format_name = detected_format
                if work.worker_pid is not None:
                    log_ctx.worker_pid = work.worker_pid
            work.release()
            elapsed = time.monotonic() - started
            metrics.record_http_request("/v1/convert", detected_format, recorded_status)
            metrics.observe_legacy_duration(elapsed)
            if admitted_conversion:
                metrics.observe_conversion_duration("/v1/convert", detected_format, elapsed)
            schedule_heap_trim()

        def count_stream_failure(error: ParseError) -> None:
            metrics.record_legacy_failure()
            metrics.record_error("/v1/convert", error.code.value)
            if log_ctx is not None:
                log_ctx.error_code = error.code.value

        def conclude_conversion() -> Canonical:
            nonlocal detected_format
            converted = ready
            if converted is None:
                assert flight is not None
                converted = work.result()
                retained.put(cache_key, converted)
                shared.settle(cache_key, flight, value=converted)
            canonical = converted[0]
            fmt_name = canonical.metadata.format.value if canonical.metadata.format else "unknown"
            detected_format = fmt_name
            metrics.record_legacy_conversion_success(fmt_name)
            return canonical

        def conclude_pooled_unretained() -> None:
            nonlocal detected_format
            assert flight is not None
            converted = work.optional_result()
            if converted is not None:
                shared.settle(cache_key, flight, value=converted)
                canonical = converted[0]
                fmt_name = canonical.metadata.format.value if canonical.metadata.format else "unknown"
            else:
                fmt_name = work.format_label
            detected_format = fmt_name
            metrics.record_legacy_conversion_success(fmt_name)

        try:
            form = await read_form(request, await read_checked(request))
            parsed = await _parse_convert_form(form)
            outputs = parsed.outputs
            data = parsed.data
            filename = parsed.filename
            password = parsed.password
            package_key = parsed.package_key
            seal = file_sealer(package_key) if package_key is not None else None
            cache_key = _result_key(
                result_key_secret,
                data,
                filename,
                password,
                ocr_images=parsed.ocr_images,
                ocr_furniture_pictures=parsed.ocr_furniture_pictures,
                picture_layout=parsed.picture_layout,
            )
            timeout_error = ParseError(ErrorCode.TIMEOUT, f"처리 시간 상한 {config.timeout_seconds}초를 넘었다")
            timer = asyncio.get_running_loop().call_later(config.timeout_seconds, work.stop, timeout_error)
            watcher = asyncio.create_task(_stop_on_disconnect(request.receive, work))
            send_deadline = time.monotonic() + config.timeout_seconds + SEND_GRACE_SECONDS

            ready, flight = await retained_or_shared(cache_key, work)
            admitted_conversion = True
            if log_ctx is not None:
                log_ctx.shared = ready is not None
            use_conditional = ready is None and config.retention_seconds == 0 and run is _DEFAULT_RUN
            first_page = None
            if "package" in outputs:
                work.plan_output(
                    _package_tail_and_meta,
                    outputs,
                    filename,
                    parsed.chunk_options,
                    pass_images=True,
                )
            else:
                work.plan_output(_outputs_body, outputs, filename, parsed.chunk_options)
            if ready is None:
                assert flight is not None
                want_cb: CanonicalNeeded | None = (
                    (lambda _fmt: shared.needs_result_or_release(cache_key, flight)) if use_conditional else None
                )
                first_page = await run_in_threadpool(
                    work.start,
                    data,
                    filename,
                    parsed.engine_options(),
                    stream_pages="package" in outputs or not use_conditional,
                    conditional_canonical=use_conditional,
                    on_need_canonical=want_cb,
                )
                if work.format_label != "unknown":
                    detected_format = work.format_label
            if "package" not in outputs:
                if use_conditional and work.is_pooled_engine:
                    await run_in_threadpool(conclude_pooled_unretained)
                    body, media_type = await run_in_threadpool(work.produce, None)
                else:
                    canonical = await run_in_threadpool(conclude_conversion)
                    body, media_type = await run_in_threadpool(work.produce, canonical)
                return Response(body, media_type=media_type)
            if ready is None:
                pages: Iterator[Page] = chain(() if first_page is None else (first_page,), work.remaining_pages())
                images = work.images
                detected_fmt = detect(data, filename).format
                doc_view_sig = _document_view_signature(
                    detected_fmt,
                    has_pages=first_page is not None,
                    has_grids=work.has_grids,
                    layout_backend=work.layout_backend,
                )
            else:
                pages = iter(ready[0].pages or ())
                first_page = next(iter(ready[0].pages or ()), None)
                images = ready[1]
                detected_fmt = ready[0].metadata.format or detect(data, filename).format
                doc_view_sig = _canonical_view_signature(ready[0])
            detected_format = detected_fmt.value
            head = stream_head(
                detected_fmt,
                hashlib.sha256(data).hexdigest(),
                first_page,
                parse_signature=parse_signature(
                    ocr_tag=server_ocr_tag,
                    ocr_images=parsed.ocr_images,
                    ocr_furniture_pictures=parsed.ocr_furniture_pictures,
                    picture_layout=parsed.picture_layout,
                ),
                view_signature=doc_view_sig,
                package_encoding=parsed.package_encoding,
            )
            if use_conditional and work.is_pooled_engine:

                def finish_package_tail() -> _PackageTailResult:
                    conclude_pooled_unretained()
                    produced: _PackageTailResult = work.produce(None)
                    return produced
            else:

                def finish_package_tail() -> _PackageTailResult:
                    canonical = conclude_conversion()
                    media_types = {ref: mt for ref, (_, mt) in images.items()}
                    produced: _PackageTailResult = work.produce(canonical, media_types)
                    return produced

            chunks = _package_tar_chunks(
                head,
                pages,
                images,
                finish_package_tail,
                package_encoding=parsed.package_encoding,
                include_index=parsed.include_index,
                image_options=parsed.image_options,
                seal=seal,
                guard=work.guarded,
                check_stop=work.raise_if_stopped,
            )
            handed_off = True
            return _PackageResponse(
                _tar_chunks_with_error(chunks, seal, count_stream_failure),
                send_deadline,
                end_request,
                on_sent=lambda: drain.leave_convert(work),
            )
        except _ClientGone:
            # 받을 쪽이 없는 응답이다. 상태 코드는 기록용으로만 남는다.
            recorded_status = 499
            return Response(status_code=499)
        except PermissionError as error:
            recorded_status = 401
            metrics.record_error("/v1/convert", "UNAUTHORIZED")
            if log_ctx is not None:
                log_ctx.error_code = "UNAUTHORIZED"
            return _unauthorized(error)
        except _BadField as error:
            recorded_status = 400
            metrics.record_error("/v1/convert", "BAD_REQUEST")
            if log_ctx is not None:
                log_ctx.error_code = "BAD_REQUEST"
            return JSONResponse({"error": "BAD_REQUEST", "message": str(error)}, 400)
        except ParseError as error:
            recorded_status = error.http_status
            metrics.record_legacy_failure()
            metrics.record_error("/v1/convert", error.code.value)
            if log_ctx is not None:
                log_ctx.error_code = error.code.value
            if flight is not None:
                # 출력 단계의 실패는 이 요청의 outputs 탓이다. 기다리던 요청은 그 오류 대신 스스로 다시 변환한다(중복 변환 한 번).
                shared.settle(cache_key, flight, error=_ConversionAbandoned() if work.failed_in_output_stage else error)
            return _error(error, config.retry_after_seconds if error.code is ErrorCode.BUSY else None)
        finally:
            if not handed_off:
                end_request()
                drain.leave_convert(work)

    async def render_endpoint(request: Request) -> Response:
        log_ctx = log_ctx_of(request)
        if not drain.enter_render():
            metrics.record_http_request("/v1/render", "none", 503)
            metrics.record_error("/v1/render", ErrorCode.BUSY.value)
            if log_ctx is not None:
                log_ctx.error_code = ErrorCode.BUSY.value
            return _error(
                ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다. Retry-After 뒤에 다시 보낸다"),
                config.retry_after_seconds,
            )
        status_code = 200
        try:
            form = await read_form(request, await read_checked(request))
            text, images = await _canonical_text_input(form)
            number = int(str(form.get("page") or "1"))
            output = str(form.get("format") or "svg")
            if output == "svg":
                page = page_from_json(text, number)
                if page is None:
                    raise ParseError(ErrorCode.CORRUPT, f"{number}쪽이 없다")
                watermark = str(form.get("watermark") or "")
                svg = page_svg(page, images)
                return Response(
                    _watermarked_svg(svg, watermark, page.width, page.height) if watermark else svg,
                    media_type="image/svg+xml",
                )
            if output == "html":
                view = page_view_from_json(text, number)
                if view is not None:
                    return Response(page_html(view[0], images, view[1]), media_type="text/html")
                canonical = from_json(text)
                if not canonical.pages and canonical.grids:
                    return Response(grid_html(canonical), media_type="text/html")
                if canonical.pages == ():
                    return Response(flow_html(canonical), media_type="text/html")
                raise ParseError(ErrorCode.CORRUPT, f"{number}쪽이 없다")
            canonical = from_json(text)
            if not any(p.page == number for p in canonical.pages or ()):
                raise ParseError(ErrorCode.CORRUPT, f"{number}쪽이 없다")
            raise ParseError(
                ErrorCode.MISSING_COMPONENT, f"{output} 출력에는 래스터 백엔드가 필요하다(아직 정하지 않음)"
            )
        except PermissionError as error:
            status_code = 401
            metrics.record_error("/v1/render", "UNAUTHORIZED")
            if log_ctx is not None:
                log_ctx.error_code = "UNAUTHORIZED"
            return _unauthorized(error)
        except ParseError as error:
            status_code = error.http_status
            metrics.record_error("/v1/render", error.code.value)
            if log_ctx is not None:
                log_ctx.error_code = error.code.value
            return _error(error)
        finally:
            metrics.record_http_request("/v1/render", "none", status_code)
            drain.leave_render()

    async def locate_endpoint(request: Request) -> Response:
        log_ctx = log_ctx_of(request)
        status_code = 200
        try:
            form = await read_form(request, await read_checked(request))
            canonical, _ = await _document_input(form)
            query = json.loads(str(form.get("query") or "{}"))
            operation = query.get("op")
            results: list[Any]
            if operation == "locate":
                results = locate(canonical, query["element"], query.get("start"), query.get("end"))
            elif operation == "hit_test":
                results = hit_test(canonical, query["page"], tuple(query["where"]))
            elif operation == "find_text":
                results = find_text(canonical, query["phrase"])
            elif operation == "locate_cell":
                results = locate_cell(canonical, query["table"], query["row"], query["col"])
            else:
                raise ParseError(ErrorCode.CORRUPT, f"모르는 조회 {operation}")
            return JSONResponse({"results": [list(item) for item in results]})
        except PermissionError as error:
            status_code = 401
            metrics.record_error("/v1/locate", "UNAUTHORIZED")
            if log_ctx is not None:
                log_ctx.error_code = "UNAUTHORIZED"
            return _unauthorized(error)
        except ParseError as error:
            status_code = error.http_status
            metrics.record_error("/v1/locate", error.code.value)
            if log_ctx is not None:
                log_ctx.error_code = error.code.value
            return _error(error)
        finally:
            metrics.record_http_request("/v1/locate", "none", status_code)

    async def submit_job_endpoint(request: Request) -> Response:
        log_ctx = log_ctx_of(request)
        if drain.draining:
            metrics.record_http_request("/v1/jobs", "unknown", 503)
            metrics.record_error("/v1/jobs", ErrorCode.BUSY.value)
            if log_ctx is not None:
                log_ctx.error_code = ErrorCode.BUSY.value
            return _error(
                ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다. Retry-After 뒤에 다시 보낸다"),
                config.retry_after_seconds,
            )
        status_code = 202
        try:
            body = await read_checked(request)
            form = await read_form(request, body)
            parsed = await _parse_convert_form(form)
            created = jobs.submit(
                data=parsed.data,
                filename=parsed.filename,
                outputs=parsed.outputs,
                password=parsed.password,
                package_key=parsed.package_key,
                ocr_images=parsed.ocr_images,
                ocr_furniture_pictures=parsed.ocr_furniture_pictures,
                picture_layout=parsed.picture_layout,
                chunk_options=parsed.chunk_options,
                package_encoding=parsed.package_encoding,
                include_index=parsed.include_index,
                image_options=parsed.image_options,
                request_id=log_ctx.request_id if log_ctx is not None else None,
            )
            if log_ctx is not None:
                log_ctx.job_id = created["job_id"]
            return JSONResponse(created, status_code=202)
        except PermissionError as error:
            status_code = 401
            metrics.record_error("/v1/jobs", "UNAUTHORIZED")
            if log_ctx is not None:
                log_ctx.error_code = "UNAUTHORIZED"
            return _unauthorized(error)
        except _BadField as error:
            status_code = 400
            metrics.record_error("/v1/jobs", "BAD_REQUEST")
            if log_ctx is not None:
                log_ctx.error_code = "BAD_REQUEST"
            return JSONResponse({"error": "BAD_REQUEST", "message": str(error)}, 400)
        except ParseError as error:
            status_code = error.http_status
            metrics.record_error("/v1/jobs", error.code.value)
            if log_ctx is not None:
                log_ctx.error_code = error.code.value
            return _error(error, config.retry_after_seconds if error.code is ErrorCode.BUSY else None)
        finally:
            metrics.record_http_request("/v1/jobs", "unknown", status_code)

    def _loggable_job_id(job_id: str, *, exists: bool) -> str | None:
        if exists or JOB_ID_PATTERN.fullmatch(job_id) is not None:
            return job_id
        return None

    async def job_status_endpoint(request: Request) -> Response:
        job_id = str(request.path_params["job_id"])
        log_ctx = log_ctx_of(request)
        snapshot = jobs.get_status(job_id)
        if log_ctx is not None:
            log_ctx.job_id = _loggable_job_id(job_id, exists=snapshot is not None)
        if snapshot is None:
            metrics.record_http_request("/v1/jobs/{job_id}", "none", 404)
            return JSONResponse(
                {
                    "job_id": job_id,
                    "status": "not_found",
                    "message": "작업을 찾을 수 없다(서버를 재시작하면 메모리에 있던 작업은 사라진다)",
                },
                status_code=404,
            )
        metrics.record_http_request("/v1/jobs/{job_id}", "none", 200)
        return JSONResponse(snapshot)

    async def job_result_endpoint(request: Request) -> Response:
        job_id = str(request.path_params["job_id"])
        log_ctx = log_ctx_of(request)
        status, headers, payload, media_type, err_code, fmt = jobs.get_result(job_id)
        if log_ctx is not None:
            log_ctx.job_id = _loggable_job_id(job_id, exists=status != 404)
            log_ctx.error_code = err_code
            log_ctx.format_name = fmt
        metrics.record_http_request("/v1/jobs/{job_id}/result", fmt or "none", status)
        return Response(payload, status_code=status, media_type=media_type, headers=headers)

    async def delete_job_endpoint(request: Request) -> Response:
        job_id = str(request.path_params["job_id"])
        log_ctx = log_ctx_of(request)
        snapshot = jobs.delete_job(job_id)
        if log_ctx is not None:
            log_ctx.job_id = _loggable_job_id(job_id, exists=snapshot is not None)
        if snapshot is None:
            metrics.record_http_request("/v1/jobs/{job_id}", "none", 404)
            return JSONResponse(
                {
                    "job_id": job_id,
                    "status": "not_found",
                    "message": "작업을 찾을 수 없다(서버를 재시작하면 메모리에 있던 작업은 사라진다)",
                },
                status_code=404,
            )
        metrics.record_http_request("/v1/jobs/{job_id}", "none", 200)
        return JSONResponse(snapshot)

    async def health_endpoint(request: Request) -> Response:
        engines = [{"name": e.name, "version": e.version} for e in REGISTRY.engines()]
        metrics.record_http_request("/v1/health", "none", 200)
        return JSONResponse(
            {
                "engine_version": version("docengine"),
                "schema_version": SCHEMA_VERSION,
                "parse_signature": parse_signature(ocr_tag=server_ocr_tag),
                "view_signature": view_signature(),
                "office_renderer": office_renderer,
                "libreoffice_version": libreoffice_version,
                "flow_view_version": _model_types.FLOW_VIEW_VERSION,
                "formats": sorted(f.value for f in REGISTRY.registered_formats()),
                "engines": engines,
                "layout_backend": "unavailable",
                "vlm": "disabled",
            }
        )

    async def ready_endpoint(request: Request) -> Response:
        status, body = readiness.response(draining=drain.draining)
        metrics.record_http_request("/v1/ready", "none", status)
        return JSONResponse(body, status_code=status)

    async def metrics_endpoint(request: Request) -> Response:
        ready_status, _ = readiness.response(draining=drain.draining)
        body = metrics.render_prometheus(
            active=gate.active_count() + jobs.active_count(),
            waiting=gate.waiting_count() + jobs.queued_count(),
            job_counts=jobs.counts_by_state(),
            job_store_bytes=jobs.store_bytes,
            pool_snapshot=pool.snapshot(),
            is_ready=ready_status == 200,
        )
        return PlainTextResponse(body, media_type="text/plain; version=0.0.4")

    app = Starlette(
        routes=[
            Route("/v1/convert", convert_endpoint, methods=["POST"]),
            Route("/v1/jobs", submit_job_endpoint, methods=["POST"]),
            Route("/v1/jobs/{job_id}", job_status_endpoint, methods=["GET"]),
            Route("/v1/jobs/{job_id}", delete_job_endpoint, methods=["DELETE"]),
            Route("/v1/jobs/{job_id}/result", job_result_endpoint, methods=["GET"]),
            Route("/v1/render", render_endpoint, methods=["POST"]),
            Route("/v1/locate", locate_endpoint, methods=["POST"]),
            Route("/v1/health", health_endpoint, methods=["GET"]),
            Route("/v1/ready", ready_endpoint, methods=["GET"]),
            Route("/metrics", metrics_endpoint, methods=["GET"]),
        ],
        middleware=[Middleware(RequestLoggingMiddleware, logger=structured_logger)],
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.gate = gate
    app.state.retained = retained
    app.state.pool = pool
    app.state.jobs = jobs
    app.state.readiness = readiness
    app.state.begin_drain = drain.begin_drain
    weakref.finalize(app, close_runtime)
    return app
