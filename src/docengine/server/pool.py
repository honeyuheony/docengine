"""변환 서버의 미리 띄운 엔진 작업자 풀과 감독(REQ-SRV-031).

작업자는 worker.py의 subprocess(POSIX)·spawn(Windows)과 생명선·RLIMIT_AS 규칙을 따르며,
작업마다 형식별 주소 공간 소프트 상한을 걸고 끝난 뒤 복원한다.
"""

from __future__ import annotations

import atexit
import ctypes
import gc
import logging
import os
import pickle
import subprocess
import sys
import threading
import time
import weakref
from collections import deque
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from multiprocessing import spawn
from multiprocessing.connection import Connection
from multiprocessing.reduction import ForkingPickler
from typing import Any

from docengine.engines import REGISTRY, EngineOptions, EngineRegistry, Finish, _image_extra_installed, prepare_run
from docengine.engines import worker as _worker_mod
from docengine.engines.base import Engine, EngineContext
from docengine.engines.detect import Detection
from docengine.engines.image.models import MODEL_DIR_ENV
from docengine.engines.limits import (
    LimitGuard,
    Limits,
    limit_exceeded_by_memory,
    limit_exceeded_by_time,
    limits_for,
    memory_limit_bytes,
)
from docengine.engines.render.backends import (
    ENV_OFFICE_RENDERER,
    acquire_profile_template_root,
    release_profile_template_root,
    use_parent_profile_template_root,
)
from docengine.engines.render.pages import observe_layout_backend
from docengine.engines.worker import (
    _CHANNEL_CLOSED,
    _JOIN_SECONDS,
    _KILL_GRACE_SECONDS,
    _M_ARENA_MAX,
    _M_MMAP_THRESHOLD,
    _NOT_FINISHED,
    _SPAWN,
    _USES_SUBPROCESS,
    RunOptions,
    _address_space_bytes,
    _Child,
    _completed,
    _crashed,
    _exit_when_caller_is_gone,
    _limit_blas_threads,
    _SubprocessChild,
    apply_job_address_space_limit,
    current_rss_bytes,
    release_unused_heap,
    restore_address_space_limit,
)
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode, Page, WarningRecord

#: 연속 시작 실패가 이 횟수에 닿으면 풀은 준비 안 됨 상태가 된다.
MAX_CONSECUTIVE_START_FAILURES = 3
#: 측정함(2026-12-12): 작업자 기동+OCR 사전 적재 약 0.30초. soak 4작업자 기준 100건은 약 5분 수명으로 건당 3ms 미만이다.
DEFAULT_MAX_JOBS_PER_WORKER = 100
#: 측정함(2026-12-12): 대형 HWP·8.3MB 이미지 OCR 뒤 작업자 안정 RSS 620~640MiB보다 여유를 두고 TH-61(2048MiB)의 절반으로 잡은 값.
DEFAULT_MAX_WORKER_RSS_MIB = 1024
#: 작업 뒤 malloc_trim을 거친 VmSize가 시작·모델 적재 직후 값보다 이만큼 넘게 커지면 작업자를 교체한다(상한이 누적 힙에 밀리지 않게 방지).
MAX_WORKER_VM_GROWTH_MIB = 256
#: 작업자 시작 응답 대기 상한(초). OCR 사전 적재(약 0.30초)와 느린 디스크 환경을 고려한 여유값.
_WORKER_START_TIMEOUT_SECONDS = 30.0
#: 작업 종료 뒤 작업자가 idle 보고를 보내길 기다리는 상한(초).
_IDLE_ACK_TIMEOUT_SECONDS = 5.0
#: 시작 실패 재시도 지수 백오프 기본 간격·상한(초).
_DEFAULT_BACKOFF_BASE_SECONDS = 0.2
_DEFAULT_BACKOFF_MAX_SECONDS = 30.0
#: 유휴 작업자 생존을 확인하는 감독 주기(초).
_SUPERVISOR_POLL_SECONDS = 1.0
_WAIT_POLL_SECONDS = 0.05
_MIB = 1 << 20
#: 비신뢰 문서 파서 작업자와 자식 soffice에 서버 서명 비밀 값이 넘어가지 않게 뺀다.
_STRIPPED_WORKER_ENV_VARS: tuple[str, ...] = ("DOCENGINE_HMAC_SECRET",)

_logger = logging.getLogger(__name__)
#: 측정함(2026-12-13, d1): 미적용 시 스레드 아레나 증식으로 단일 문서 24건 중 vm_growth 26~27회 교체. 2로 고정해 0회로 유지.
WORKER_ARENA_MAX: int | None = 2
#: 측정함(2026-12-13, d1): 128KiB·1·4MiB 고정 시 큰 HWP +2~18% 지연. None(glibc 동적 문턱)에서 4대형 문서 -1.5~-4.4%·soak p95 13.48s(76b8d0d 14.03s)·유휴 서버 RSS 130.8MiB.
WORKER_MMAP_THRESHOLD_BYTES: int | None = None
#: 측정함(2026-12-13, d1): 매 추론 축소는 3-09월 HWP +5.5~6.5%, 미축소는 vm_growth 12/12 교체. 작업 종료 뒤 1회 축소(약 24ms)로 지연 -3.3%·교체 0회 동시 달성.
WORKER_OCR_ARENA_SHRINKAGE: bool = True
#: 작업 종료 뒤 실행한 OCR 세션의 ONNX CPU 메모리 아레나를 1회 축소하는 콜백(작업자 프로세스 내부 상태).
_post_job_ocr_shrink: Callable[[], int] | None = None

#: 작업자 프로세스 부트스트랩: 부모의 sys.path 등을 받은 뒤 영속 작업자 루프로 진입한다.
_POOL_BOOTSTRAP = """\
import os
import sys
input_fd, result_fd, lifeline_fd, sentinel_fd = map(int, sys.argv[1:5])
for fd in (input_fd, result_fd, lifeline_fd, sentinel_fd):
    os.set_inheritable(fd, False)
from multiprocessing.connection import Connection
from multiprocessing.spawn import prepare
inputs = Connection(input_fd, writable=False)
preparation, preload_ocr = inputs.recv()
prepare(preparation)
from docengine.server.pool import _subprocess_pool_worker_main
_subprocess_pool_worker_main(inputs, Connection(result_fd, readable=False), lifeline_fd, preload_ocr)
"""

WorkerCommandFactory = Callable[[tuple[int, int, int, int]], list[str]]
CanonicalNeeded = Callable[[str], bool]
WorkerAcquiredCallback = Callable[[int | None], bool]

#: 작업자 교체 사유 라벨 목록(Prometheus docengine_worker_recycles_total{reason}).
RECYCLE_REASONS: tuple[str, ...] = ("max_jobs", "rss", "vm_growth", "limit_exceeded", "killed", "crash", "idle_dead")
#: 작업자 배정 우선순위(낮은 숫자가 먼저 배정된다): 공유 출력(0) > 대화형 요청(1) > 비동기 작업(2).
PRIORITY_SHARED = 0
PRIORITY_INTERACTIVE = 1
PRIORITY_JOB = 2
#: 대기 중인 작업이 있을 때 대화형 요청에 연속으로 먼저 내주는 최대 횟수. 이후 1회는 작업에 배정해 기아를 막는다.
MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB = 4


def _normalize_priority(priority: int | bool) -> int:
    if isinstance(priority, bool):
        return PRIORITY_SHARED if priority else PRIORITY_INTERACTIVE
    if priority not in (PRIORITY_SHARED, PRIORITY_INTERACTIVE, PRIORITY_JOB):
        raise ValueError(f"작업자 우선순위는 0·1·2 가운데 하나여야 한다: {priority!r}")
    return priority


def _default_worker_command(child_fds: tuple[int, int, int, int]) -> list[str]:
    flags: list[str] = subprocess._args_from_interpreter_flags()  # type: ignore[attr-defined]
    return [spawn.get_executable(), *flags, "-c", _POOL_BOOTSTRAP, *map(str, child_fds)]


def configure_worker_allocator(
    *,
    arena_max: int | None = WORKER_ARENA_MAX,
    mmap_threshold_bytes: int | None = WORKER_MMAP_THRESHOLD_BYTES,
    env: Mapping[str, str] | None = None,
    mallopt_fn: Callable[[int, int], int] | None = None,
) -> dict[int, int]:
    """리눅스 glibc 작업자 프로세스의 할당자 옵션을 적용한다. 서버 본체 설정과 분리한다."""
    if arena_max is None and mmap_threshold_bytes is None:
        return {}
    if mallopt_fn is None and not sys.platform.startswith("linux"):
        _logger.debug("작업자 glibc mallopt를 건너뛴다: 비리눅스 환경(%s)", sys.platform)
        return {}
    source_env = os.environ if env is None else env
    pending: list[tuple[int, int]] = []
    if arena_max is not None and "MALLOC_ARENA_MAX" not in source_env:
        pending.append((_M_ARENA_MAX, arena_max))
    if mmap_threshold_bytes is not None and "MALLOC_MMAP_THRESHOLD_" not in source_env:
        pending.append((_M_MMAP_THRESHOLD, mmap_threshold_bytes))
    if not pending:
        return {}
    if mallopt_fn is None:
        try:
            libc = ctypes.CDLL("libc.so.6")
            c_mallopt = libc.mallopt
            c_mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
            c_mallopt.restype = ctypes.c_int
            mallopt_fn = c_mallopt
        except (OSError, AttributeError) as exc:
            # musl 등 glibc가 아닌 환경에서는 mallopt가 없어 건너뛴다.
            _logger.warning("작업자 glibc mallopt를 적재하지 못해 건너뛴다: %s: %s", type(exc).__name__, exc)
            return {}
    applied: dict[int, int] = {}
    for param, value in pending:
        result = mallopt_fn(param, value)
        if result:
            applied[param] = value
        else:
            _logger.warning("작업자 glibc mallopt(%d, %d) 적용에 실패했다(반환값=%r)", param, value, result)
    return applied


def _shrink_preloaded_ocr_arenas() -> int:
    """직전 작업에서 실행된 사전 적재 OCR 세션의 ONNX CPU 아레나를 1회 축소하고 축소한 세션 수를 돌려준다."""
    if _post_job_ocr_shrink is None:
        return 0
    return _post_job_ocr_shrink()


def _preload_ocr_session(*, shrink_arena: bool = WORKER_OCR_ARENA_SHRINKAGE) -> bool:
    """DOCENGINE_OCR_MODEL_DIR과 image extras가 있으면 OCR 세션을 한 번 미리 만들고 프로세스 내 캐시한다."""
    global _post_job_ocr_shrink
    model_dir = os.environ.get(MODEL_DIR_ENV)
    if not model_dir or not _image_extra_installed():
        return False
    try:
        import numpy
        import onnxruntime  # type: ignore[import-untyped]

        from docengine.engines.image.ocr import OnnxPageOcr

        preloaded = OnnxPageOcr.from_environment()
    except (ImportError, ParseError):
        # 모델 파일이 없거나 손상된 경우 작업자 시작을 막지 않고, 이미지 변환 시 기존처럼 MISSING_COMPONENT를 낸다.
        return False

    if shrink_arena:
        shrink_options = onnxruntime.RunOptions()
        shrink_options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
        tracked: list[tuple[str, Any, str, Any, list[bool]]] = []
        for attr_name in vars(preloaded):
            session = getattr(preloaded, attr_name)
            if isinstance(session, onnxruntime.InferenceSession):
                orig_run = session.run
                used_flag = [False]
                input_name = session.get_inputs()[0].name
                height = 48 if attr_name == "_recognizer" else 32
                dummy = numpy.zeros((1, 3, height, 32), dtype=numpy.float32)
                tracked.append((attr_name, orig_run, input_name, dummy, used_flag))

                def _tracking_run(
                    output_names: Any,
                    input_feed: Any,
                    run_options: Any = None,
                    *,
                    _orig: Any = orig_run,
                    _flag: list[bool] = used_flag,
                ) -> Any:
                    _flag[0] = True
                    return _orig(output_names, input_feed, run_options)

                session.run = _tracking_run

        def _shrink_used_sessions() -> int:
            shrunk = 0
            for attr_name, orig_run, input_name, dummy, used_flag in tracked:
                if not used_flag[0]:
                    continue
                used_flag[0] = False
                try:
                    orig_run(None, {input_name: dummy}, shrink_options)
                    shrunk += 1
                except Exception as exc:  # noqa: BLE001 - ORT 예외(InvalidArgument 등)가 Exception을 직접 상속하므로 작업자를 죽이지 않고 VmSize 교체에 맡긴다
                    _logger.warning("작업자 OCR 아레나 축소 실패(%s): %s: %s", attr_name, type(exc).__name__, exc)
            return shrunk

        _post_job_ocr_shrink = _shrink_used_sessions
    else:
        _post_job_ocr_shrink = None

    original = OnnxPageOcr.from_environment

    def _cached_from_environment(cls: type[OnnxPageOcr]) -> OnnxPageOcr:
        if os.environ.get(MODEL_DIR_ENV) == model_dir:
            return preloaded
        return original()

    ocr_cls: Any = OnnxPageOcr
    ocr_cls.from_environment = classmethod(_cached_from_environment)
    return True


def _current_vm_bytes() -> int:
    if not sys.platform.startswith("linux"):
        return 0
    try:
        return _address_space_bytes()
    except (OSError, RuntimeError):
        return 0


def _run_pooled_engine_job(
    engine: Engine,
    data: bytes,
    options: EngineOptions,
    limits: Limits,
    detection: Detection,
    run_options: RunOptions,
    stream_pages: bool,
    conditional_canonical: bool,
    startup_vm_bytes: int | None,
    inputs: Connection,
    channel: Connection,
) -> bool:
    """엔진 작업 한 건을 실행한다. 메모리 상한 초과나 예기치 않은 예외면 작업자를 폐기하도록 True를 돌려준다."""
    limit_bytes = run_options.memory_limit_bytes
    finish = run_options.finish
    deliver = run_options.deliver_canonical
    out_of_memory = (ErrorCode.LIMIT_EXCEEDED.value, limit_exceeded_by_memory(limit_bytes).message)
    failure: tuple[str, str] | None = None
    discard_worker = False
    previous_rlimit: tuple[int, int] | None = None

    kept_pages: list[Page] = []
    kept_images: dict[str, tuple[bytes, str]] = {}

    def emit_page(page: Page) -> None:
        if finish is not None or conditional_canonical:
            kept_pages.append(page)
        if stream_pages:
            channel.send(("page", page))

    def emit_image(ref: str, image: bytes, media_type: str) -> None:
        if finish is not None or conditional_canonical:
            kept_images[ref] = (image, media_type)
        if stream_pages:
            channel.send(("image", ref, image, media_type))

    def on_layout_backend(backend: str, version: str, has_grids: bool) -> None:
        if stream_pages:
            channel.send(("layout_backend", backend, version, has_grids))

    try:
        channel.send(("job_started",))
        previous_rlimit = apply_job_address_space_limit(limit_bytes, startup_vm_bytes)
        ctx = EngineContext(detection, LimitGuard(limits), emit_page, emit_image)
        with observe_layout_backend(on_layout_backend):
            canonical = engine.parse(data, options, ctx)
        if ctx.guard.pages == 0:
            for page in canonical.pages or ():
                ctx.emit_page(page)
        stripped = canonical if not canonical.pages else _strip_pages(canonical)
        full: Canonical | None = None
        if finish is not None:
            channel.send(("parsed",))
            full = _completed(stripped, kept_pages, run_options.warnings)
            finished = finish(full, kept_images)
            if isinstance(finished, bytes):
                channel.send(("finished_bytes",))
                channel.send_bytes(finished)
            else:
                channel.send(("finished", finished))
        if conditional_canonical:
            fmt_label = canonical.metadata.format.value if canonical.metadata.format else "unknown"
            channel.send(("need_canonical", fmt_label))
            want = inputs.recv_bytes() == b"\x01"
            if want:
                if full is None:
                    full = _completed(stripped, kept_pages, run_options.warnings)
                channel.send(("done_full", full, kept_images))
            else:
                channel.send(("done", None))
        else:
            channel.send(("done", stripped if deliver else None))
    except ParseError as error:
        failure = (error.code.value, error.message)
        if error.code in (ErrorCode.LIMIT_EXCEEDED, ErrorCode.ENGINE_CRASH):
            discard_worker = True
    except MemoryError:
        failure = out_of_memory
        discard_worker = True
    except Exception as error:  # noqa: BLE001 - 엔진 버그도 호출자에게 ENGINE_CRASH로 알리고 작업자를 교체한다
        failure = (
            ErrorCode.ENGINE_CRASH.value,
            f"엔진 {engine.name}이 처리하지 않은 예외로 멈췄다: {type(error).__name__}: {error}",
        )
        discard_worker = True
    finally:
        # 주소 공간 상한을 먼저 복원해야 정리·오류 전송이 2차 MemoryError로 실패하지 않는다.
        restore_address_space_limit(previous_rlimit)
        kept_pages.clear()
        kept_images.clear()

    if failure is not None:
        channel.send(("error", *failure))
    return discard_worker


def _strip_pages(canonical: Canonical) -> Canonical:
    from dataclasses import replace

    return replace(canonical, pages=None)


def _run_pooled_call_job(
    task: Callable[..., Any],
    arguments: tuple[Any, ...],
    limit_bytes: int,
    startup_vm_bytes: int | None,
    channel: Connection,
) -> bool:
    """정본 출력 생성 호출 한 건을 실행한다. 메모리 상한 초과나 예외 시 True를 돌려준다."""
    out_of_memory = (ErrorCode.LIMIT_EXCEEDED.value, limit_exceeded_by_memory(limit_bytes).message)
    failure: tuple[str, str] | None = None
    discard_worker = False
    previous_rlimit: tuple[int, int] | None = None
    try:
        channel.send(("job_started",))
        previous_rlimit = apply_job_address_space_limit(limit_bytes, startup_vm_bytes)
        outcome = task(*arguments)
        channel.send(("done", outcome))
    except ParseError as error:
        failure = (error.code.value, error.message)
        if error.code in (ErrorCode.LIMIT_EXCEEDED, ErrorCode.ENGINE_CRASH):
            discard_worker = True
    except MemoryError:
        failure = out_of_memory
        discard_worker = True
    except Exception as error:  # noqa: BLE001 - 출력 생성 예외도 ENGINE_CRASH로 보고하고 작업자를 교체한다
        failure = (
            ErrorCode.ENGINE_CRASH.value,
            f"출력 생성이 처리하지 않은 예외로 멈췄다: {type(error).__name__}: {error}",
        )
        discard_worker = True
    finally:
        restore_address_space_limit(previous_rlimit)

    if failure is not None:
        channel.send(("error", *failure))
    return discard_worker


def _pool_worker_loop(inputs: Connection, channel: Connection, preload_ocr: bool) -> None:
    _limit_blas_threads()
    configure_worker_allocator()
    use_parent_profile_template_root()
    ocr_preloaded = _preload_ocr_session() if preload_ocr else False
    # 작업자 시작과 모델 적재 직후 주소 공간을 한 번 고정해, 뒤 작업이 남긴 힙만큼 상한이 오르지 않게 막는다.
    startup_vm = _current_vm_bytes()
    startup_vm_for_limit = startup_vm if startup_vm > 0 else None
    # 시작·모델 적재로 생긴 객체를 gc 순회에서 뺀다. 측정함(2026-12-17): 작업 뒤 gc.collect가 hwpx 한 건마다 12.4ms → 0.2ms, 응답이 그만큼 덜 기다린다.
    gc.collect()
    gc.freeze()
    try:
        channel.send(
            (
                "ready",
                {
                    "pid": os.getpid(),
                    "ocr_preloaded": ocr_preloaded,
                    "rss_bytes": current_rss_bytes(),
                    "vm_bytes": startup_vm,
                },
            )
        )
        while True:
            try:
                raw_job = inputs.recv_bytes()
            except _CHANNEL_CLOSED:
                break
            job = pickle.loads(raw_job)
            del raw_job
            kind = job[0]
            if kind == "shutdown":
                break
            if kind == "engine":
                _, engine, data, options, limits, detection, run_options, stream_pages, conditional_canonical = job
                should_exit = _run_pooled_engine_job(
                    engine,
                    data,
                    options,
                    limits,
                    detection,
                    run_options,
                    stream_pages,
                    conditional_canonical,
                    startup_vm_for_limit,
                    inputs,
                    channel,
                )
            elif kind == "call":
                _, task, arguments, limit_bytes = job
                should_exit = _run_pooled_call_job(task, arguments, limit_bytes, startup_vm_for_limit, channel)
            else:
                break
            del job
            if should_exit:
                break
            _shrink_preloaded_ocr_arenas()
            gc.collect()
            release_unused_heap()
            try:
                channel.send(("idle", current_rss_bytes(), _current_vm_bytes()))
            except _CHANNEL_CLOSED:
                break
    finally:
        inputs.close()
        channel.close()


def _subprocess_pool_worker_main(inputs: Connection, channel: Connection, lifeline: int, preload_ocr: bool) -> None:
    measures = sys.platform.startswith("linux")
    before = _address_space_bytes() if measures else 0
    threading.Thread(target=_exit_when_caller_is_gone, args=(lifeline,), daemon=True).start()
    if measures:
        _worker_mod._watcher_bytes = max(_address_space_bytes() - before, 0)
    _pool_worker_loop(inputs, channel, preload_ocr)


def _spawn_pool_worker_main(
    inputs: Connection, channel: Connection, preload_ocr: bool, office_renderer: str | None = None
) -> None:
    for key in _STRIPPED_WORKER_ENV_VARS:
        os.environ.pop(key, None)
    if office_renderer is not None:
        os.environ[ENV_OFFICE_RENDERER] = office_renderer
    _pool_worker_loop(inputs, channel, preload_ocr)


class _WorkerStartFailed(Exception):
    """작업자 프로세스가 ready 신호를 보내기 전에 실패했다."""


class _WorkerProcess:
    """풀에 속한 영속 엔진 작업자 프로세스 하나."""

    def __init__(
        self,
        child: _Child,
        inputs: Connection,
        reader: Connection,
        ocr_preloaded: bool,
        rss_bytes: int,
        startup_vm_bytes: int,
    ) -> None:
        self._child = child
        self.inputs = inputs
        self.reader = reader
        self.ocr_preloaded = ocr_preloaded
        self.rss_bytes = rss_bytes
        self.startup_vm_bytes = startup_vm_bytes
        self.vm_bytes = startup_vm_bytes
        self.jobs_done = 0
        self._closed = False
        self._lock = threading.Lock()

    @property
    def pid(self) -> int | None:
        return self._child.pid

    @property
    def exitcode(self) -> int | None:
        return self._child.exitcode

    def is_alive(self) -> bool:
        return not self._closed and self._child.is_alive()

    def kill(self) -> None:
        """다른 스레드에서 불러도 된다. 진행 중 작업의 수신을 즉시 깨뜨린다."""
        with self._lock:
            self._child.kill()

    def terminate_and_reap(self, graceful: bool = False) -> None:
        """프로세스를 완전히 끝내고 거둔다. 이 호출이 끝나야 슬롯이 비어 새 작업자를 띄울 수 있다."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if graceful and self._child.is_alive():
            try:
                self.inputs.send_bytes(ForkingPickler.dumps(("shutdown",)))
            except OSError:
                # 이미 끊긴 통로는 아래 강제 종료 경로에서 정리한다.
                pass
        try:
            self.inputs.close()
        except OSError:
            pass
        try:
            self.reader.close()
        except OSError:
            pass
        if graceful and self._child.is_alive():
            self._child.join(timeout=1.0)
        if self._child.is_alive():
            self._child.kill()
        self._child.join(timeout=_JOIN_SECONDS)


def _send_bytes_safely(conn: Connection, payload: memoryview, error_box: list[BaseException]) -> None:
    try:
        conn.send_bytes(payload)
    except BaseException as exc:  # noqa: BLE001 - 자식이 죽어 EPIPE가 나면 결과 통로 EOF로 호출자가 감지한다
        error_box.append(exc)


def _spawn_worker_process(
    preload_ocr: bool,
    start_timeout: float,
    command_factory: WorkerCommandFactory | None = None,
    office_renderer: str | None = None,
) -> _WorkerProcess:
    if _USES_SUBPROCESS:
        return _spawn_subprocess_worker(preload_ocr, start_timeout, command_factory, office_renderer)
    return _spawn_mp_worker(preload_ocr, start_timeout, office_renderer)


def _spawn_subprocess_worker(
    preload_ocr: bool,
    start_timeout: float,
    command_factory: WorkerCommandFactory | None = None,
    office_renderer: str | None = None,
) -> _WorkerProcess:
    opened_fds: list[int] = []
    try:
        preparation = spawn.get_preparation_data("docengine-pool-worker")
        preparation["authkey"] = bytes(preparation["authkey"])
        for key in ("init_main_from_name", "init_main_from_path"):
            preparation.pop(key, None)

        input_read, input_write = os.pipe()
        opened_fds.extend((input_read, input_write))
        result_read, result_write = os.pipe()
        opened_fds.extend((result_read, result_write))
        lifeline_read, lifeline_write = os.pipe()
        opened_fds.extend((lifeline_read, lifeline_write))
        sentinel_read, sentinel_write = os.pipe()
        opened_fds.extend((sentinel_read, sentinel_write))
        child_fds = (input_read, result_write, lifeline_read, sentinel_write)
        command = (command_factory or _default_worker_command)(child_fds)
        worker_env = dict(os.environ)
        for key in _STRIPPED_WORKER_ENV_VARS:
            worker_env.pop(key, None)
        if office_renderer is not None:
            worker_env[ENV_OFFICE_RENDERER] = office_renderer
        popen = subprocess.Popen(command, pass_fds=child_fds, env=worker_env)
    except BaseException as exc:
        for fd in opened_fds:
            try:
                os.close(fd)
            except OSError:
                pass
        raise _WorkerStartFailed(f"작업자 프로세스를 띄우지 못했다: {exc}") from exc

    for fd in child_fds:
        os.close(fd)

    child: _Child = _SubprocessChild(popen, lifeline_write, sentinel_read)
    inputs = Connection(input_write, readable=False)
    reader = Connection(result_read, writable=False)
    init_payload = ForkingPickler.dumps((preparation, preload_ocr))
    send_errors: list[BaseException] = []
    sender = threading.Thread(target=_send_bytes_safely, args=(inputs, init_payload, send_errors), daemon=True)
    sender.start()
    return _await_worker_ready(child, inputs, reader, sender, start_timeout)


def _spawn_mp_worker(preload_ocr: bool, start_timeout: float, office_renderer: str | None = None) -> _WorkerProcess:
    opened_conns: list[Connection] = []
    try:
        reader, writer = _SPAWN.Pipe(duplex=False)
        opened_conns.extend((reader, writer))
        input_reader, input_writer = _SPAWN.Pipe(duplex=False)
        opened_conns.extend((input_reader, input_writer))
        process = _SPAWN.Process(
            target=_spawn_pool_worker_main, args=(input_reader, writer, preload_ocr, office_renderer), daemon=True
        )
        process.start()
    except BaseException as exc:
        for conn in opened_conns:
            try:
                conn.close()
            except OSError:
                pass
        raise _WorkerStartFailed(f"작업자 프로세스를 띄우지 못했다: {exc}") from exc
    writer.close()
    input_reader.close()
    return _await_worker_ready(process, input_writer, reader, None, start_timeout)


def _await_worker_ready(
    child: _Child,
    inputs: Connection,
    reader: Connection,
    sender: threading.Thread | None,
    start_timeout: float,
) -> _WorkerProcess:
    try:
        if not reader.poll(start_timeout):
            raise _WorkerStartFailed(f"작업자가 {start_timeout:.1f}초 안에 준비 신호를 보내지 않았다")
        message = reader.recv()
        if not isinstance(message, tuple) or len(message) != 2 or message[0] != "ready":
            raise _WorkerStartFailed(f"작업자가 예상 밖 시작 응답을 보냈다: {message!r}")
        info = message[1]
        if sender is not None:
            sender.join(timeout=_JOIN_SECONDS)
        return _WorkerProcess(
            child=child,
            inputs=inputs,
            reader=reader,
            ocr_preloaded=bool(info.get("ocr_preloaded", False)),
            rss_bytes=int(info.get("rss_bytes", 0)),
            startup_vm_bytes=int(info.get("vm_bytes", 0)),
        )
    except BaseException as exc:
        try:
            inputs.close()
        except OSError:
            pass
        try:
            reader.close()
        except OSError:
            pass
        child.kill()
        child.join(timeout=_JOIN_SECONDS)
        if sender is not None:
            sender.join(timeout=_JOIN_SECONDS)
        if isinstance(exc, _WorkerStartFailed):
            raise
        raise _WorkerStartFailed(f"작업자 시작 중 종료됐다(code={child.exitcode}): {exc}") from exc


@dataclass(frozen=True)
class PoolSnapshot:
    ready: bool
    workers_alive: int
    workers_target: int
    workers_idle: int
    workers_busy: int
    replacements: int
    consecutive_start_failures: int
    ocr_preloaded_workers: int
    canonical_delivered: int = 0
    canonical_skipped: int = 0
    start_failures_total: int = 0
    recycles_by_reason: tuple[tuple[str, int], ...] = ()


class PooledEngineRun:
    """풀 작업자 하나를 빌려 엔진 변환을 실행하는 핸들. EngineRun과 같은 순회·결과 계약을 지킨다."""

    def __init__(
        self,
        pool: WorkerPool,
        worker: _WorkerProcess,
        engine: Engine,
        data: bytes,
        options: EngineOptions,
        limits: Limits,
        detection: Detection,
        warnings: tuple[WarningRecord, ...],
        finish: Finish | None,
        deliver_canonical: bool,
        stream_pages: bool,
        conditional_canonical: bool,
        on_need_canonical: CanonicalNeeded | None,
        stop_event: threading.Event | None = None,
        priority: int = PRIORITY_INTERACTIVE,
    ) -> None:
        self._pool = pool
        self._worker = worker
        self._priority = priority
        self._deliver_canonical = deliver_canonical
        self._limits = limits
        self._warnings = warnings
        self._stream_pages = stream_pages
        self._conditional_canonical = conditional_canonical
        self._on_need_canonical = on_need_canonical
        self._stop_event = stop_event
        self._pages: list[Page] = []
        self.images: dict[str, tuple[bytes, str]] = {}
        self._result: Canonical | None = None
        self._format_label: str = detection.format.value
        self._layout_backend: tuple[str, str] | None = None
        self._has_grids: bool = False
        self._ended = False
        self._finished: Any = _NOT_FINISHED
        self._error: ParseError | None = None
        self.in_output_stage = False
        self._started = False
        self._retried_pre_start = False
        self._killed = False
        self._released = False
        self._tainted = False
        self._taint_reason: str | None = None
        self._lock = threading.Lock()

        run_options = RunOptions(memory_limit_bytes(detection.format), warnings, finish, deliver_canonical)
        self._payload: memoryview | None = ForkingPickler.dumps(
            ("engine", engine, data, options, limits, detection, run_options, stream_pages, conditional_canonical)
        )
        self._send_errors: list[BaseException] = []
        self._sender = threading.Thread(
            target=_send_bytes_safely, args=(worker.inputs, self._payload, self._send_errors), daemon=True
        )
        self._sender.start()
        self._deadline = time.monotonic() + limits.max_seconds + _KILL_GRACE_SECONDS

    @property
    def worker_pid(self) -> int | None:
        return self._worker.pid

    @property
    def format_label(self) -> str:
        return self._format_label

    @property
    def layout_backend(self) -> tuple[str, str] | None:
        return self._layout_backend

    @property
    def has_grids(self) -> bool:
        return self._has_grids

    def __iter__(self) -> Iterator[Page]:
        index = 0
        while True:
            while index < len(self._pages):
                page = self._pages[index]
                if self._conditional_canonical or not self._deliver_canonical:
                    # 스트리밍만 필요한 경로에서는 내보낸 쪽 객체를 서버 힙에 쌓아 두지 않는다.
                    self._pages[index] = None  # type: ignore[call-overload]
                yield page
                index += 1
            if self._ended:
                return
            self._receive_one()

    def result(self) -> Canonical:
        while not self._ended:
            self._receive_one()
        if self._result is None:
            raise RuntimeError("deliver_canonical=False로 실행한 작업은 정본을 돌려주지 않는다")
        return self._result

    def optional_result(self) -> tuple[Canonical | None, dict[str, tuple[bytes, str]]]:
        """조건부 정본 전달 경로에서 끝까지 기다린 뒤 (정본 또는 None, 그림 표)를 돌려준다."""
        while not self._ended:
            self._receive_one()
        return self._result, self.images

    def finished(self) -> Any:
        while self._finished is _NOT_FINISHED and not self._ended:
            self._receive_one()
        if self._finished is _NOT_FINISHED:
            raise LookupError("finish 없이 실행한 작업이다")
        return self._finished

    def kill(self) -> None:
        with self._lock:
            if self._released:
                return
            self._killed = True
            self._tainted = True
            if self._taint_reason is None:
                self._taint_reason = "killed"
            worker = self._worker
        worker.kill()

    def close(self) -> None:
        reason = self._taint_reason or ("killed" if not self._ended else "crash")
        self._release_worker(tainted=self._tainted or not self._ended, reason=reason)
        self._pages.clear()
        self._result = None
        self.images = {}
        self._finished = _NOT_FINISHED
        self._payload = None

    def _retry_with_fresh_worker(self) -> bool:
        """job_started 이전에 유휴 작업자가 죽은 경우 새 작업자로 한 번 다시 보낸다(m1)."""
        with self._lock:
            if self._started or self._killed or self._released or self._retried_pre_start or not self._payload:
                return False
            self._retried_pre_start = True
            dead_worker = self._worker
            payload = self._payload
        dead_worker.kill()
        self._sender.join(timeout=_JOIN_SECONDS)
        self._pool._discard_busy(dead_worker, reason="crash")
        try:
            fresh = self._pool._acquire(
                self._stop_event,
                priority=self._priority,
                acquire_timeout=max(0.0, self._deadline - time.monotonic()),
            )
        except ParseError:
            return False
        with self._lock:
            if self._killed or self._released:
                self._pool._discard_busy(fresh, reason="killed")
                return False
            self._worker = fresh
        self._send_errors = []
        self._sender = threading.Thread(
            target=_send_bytes_safely, args=(fresh.inputs, payload, self._send_errors), daemon=True
        )
        self._sender.start()
        return True

    def _release_worker(self, tainted: bool, reason: str = "crash") -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
            was_killed = self._killed
            discard = tainted or was_killed
            final_reason = self._taint_reason or ("killed" if was_killed else reason)
        if discard:
            self._worker.kill()
        self._sender.join(timeout=_JOIN_SECONDS)
        if discard:
            self._pool._discard_busy(self._worker, reason=final_reason)
            return
        # 정상 완료 뒤 작업자가 gc+malloc_trim 후 보내는 idle(rss, vm) 신호를 받아 수명·RSS·VmSize를 판정한다.
        stats = _receive_idle_stats(self._worker)
        if stats is None:
            self._pool._discard_busy(self._worker, reason="crash")
        else:
            self._pool._return_busy(self._worker, stats[0], stats[1])

    def _receive_one(self) -> None:
        if self._error is not None:
            raise self._error
        remaining = self._deadline - time.monotonic()
        if remaining <= 0 or not self._worker.reader.poll(remaining):
            self._tainted = True
            self._taint_reason = self._taint_reason or "limit_exceeded"
            self._fail(limit_exceeded_by_time(self._limits))
        try:
            message = self._worker.reader.recv()
        except _CHANNEL_CLOSED:
            if self._retry_with_fresh_worker():
                return
            self._tainted = True
            self._taint_reason = self._taint_reason or "crash"
            self._worker.terminate_and_reap(graceful=False)
            self._fail(_crashed(self._worker.exitcode, True))
        kind = message[0]
        if kind == "job_started":
            self._started = True
            self._payload = None
        elif kind == "page":
            self._pages.append(message[1])
        elif kind == "image":
            self.images[message[1]] = (message[2], message[3])
        elif kind == "layout_backend":
            self._layout_backend = (str(message[1]), str(message[2]))
            self._has_grids = bool(message[3])
        elif kind == "parsed":
            self.in_output_stage = True
            self._deadline = time.monotonic() + self._limits.max_seconds + _KILL_GRACE_SECONDS
        elif kind == "finished":
            self._finished = message[1]
        elif kind == "finished_bytes":
            try:
                self._finished = self._worker.reader.recv_bytes()
            except _CHANNEL_CLOSED:
                self._tainted = True
                self._taint_reason = self._taint_reason or "crash"
                self._worker.terminate_and_reap(graceful=False)
                self._fail(_crashed(self._worker.exitcode, True))
        elif kind == "need_canonical":
            self._format_label = str(message[1])
            want = bool(self._on_need_canonical(self._format_label)) if self._on_need_canonical is not None else False
            self._sender.join(timeout=_JOIN_SECONDS)
            try:
                self._worker.inputs.send_bytes(b"\x01" if want else b"\x00")
            except OSError:
                self._tainted = True
                self._taint_reason = self._taint_reason or "crash"
                self._worker.terminate_and_reap(graceful=False)
                self._fail(_crashed(self._worker.exitcode, True))
        elif kind == "done_full":
            self._result = message[1]
            self.images = message[2]
            if self._conditional_canonical:
                self._pool._record_canonical_outcome(delivered=True)
            self._ended = True
            self._release_worker(tainted=False)
        elif kind == "done":
            canonical: Canonical | None = message[1]
            if canonical is not None:
                live_pages = [page for page in self._pages if page is not None]
                self._result = _completed(canonical, live_pages, self._warnings)
            else:
                self._result = None
                if self._conditional_canonical:
                    self._pool._record_canonical_outcome(delivered=False)
            self._ended = True
            self._release_worker(tainted=False)
        elif kind == "error":
            code = ErrorCode(message[1])
            if code is ErrorCode.LIMIT_EXCEEDED:
                self._tainted = True
                self._taint_reason = self._taint_reason or "limit_exceeded"
            elif code is ErrorCode.ENGINE_CRASH:
                self._tainted = True
                self._taint_reason = self._taint_reason or "crash"
            self._fail(ParseError(code, message[2]))
        else:
            self._tainted = True
            self._taint_reason = self._taint_reason or "crash"
            self._fail(ParseError(ErrorCode.ENGINE_CRASH, f"작업자가 알 수 없는 응답을 보냈다: {kind!r}"))

    def _fail(self, error: ParseError) -> None:
        self._error = error
        self._ended = True
        self._release_worker(tainted=self._tainted, reason=self._taint_reason or "crash")
        raise error


class PooledCall:
    """풀 작업자 하나를 빌려 정본 출력 생성을 실행하는 핸들. CappedCall과 같은 계약을 지킨다."""

    def __init__(
        self,
        pool: WorkerPool,
        worker: _WorkerProcess,
        task: Callable[..., Any],
        arguments: tuple[Any, ...],
        fmt: FormatCode | None,
        *,
        stop_event: threading.Event | None = None,
    ) -> None:
        self._pool = pool
        self._worker = worker
        self._limits = limits_for(fmt)
        self._stop_event = stop_event
        self._started = False
        self._retried_pre_start = False
        self._killed = False
        self._tainted = False
        self._taint_reason: str | None = None
        self._released = False
        self._done = False
        self._lock = threading.Lock()
        self._payload: memoryview | None = ForkingPickler.dumps(("call", task, arguments, memory_limit_bytes(fmt)))
        self._send_errors: list[BaseException] = []
        self._sender = threading.Thread(
            target=_send_bytes_safely, args=(worker.inputs, self._payload, self._send_errors), daemon=True
        )
        self._sender.start()
        self._deadline = time.monotonic() + self._limits.max_seconds + _KILL_GRACE_SECONDS

    @property
    def worker_pid(self) -> int | None:
        return self._worker.pid

    def _retry_with_fresh_worker(self) -> bool:
        with self._lock:
            if self._started or self._killed or self._released or self._retried_pre_start or not self._payload:
                return False
            self._retried_pre_start = True
            dead_worker = self._worker
            payload = self._payload
        dead_worker.kill()
        self._sender.join(timeout=_JOIN_SECONDS)
        self._pool._discard_busy(dead_worker)
        try:
            fresh = self._pool._acquire(
                self._stop_event,
                priority=True,
                acquire_timeout=max(0.0, self._deadline - time.monotonic()),
            )
        except ParseError:
            return False
        with self._lock:
            if self._killed or self._released:
                self._pool._discard_busy(fresh)
                return False
            self._worker = fresh
        self._send_errors = []
        self._sender = threading.Thread(
            target=_send_bytes_safely, args=(fresh.inputs, payload, self._send_errors), daemon=True
        )
        self._sender.start()
        return True

    def result(self) -> Any:
        try:
            while True:
                remaining = self._deadline - time.monotonic()
                if remaining <= 0 or not self._worker.reader.poll(remaining):
                    self._tainted = True
                    self._taint_reason = self._taint_reason or "limit_exceeded"
                    raise limit_exceeded_by_time(self._limits)
                try:
                    message = self._worker.reader.recv()
                except _CHANNEL_CLOSED:
                    if self._retry_with_fresh_worker():
                        continue
                    self._tainted = True
                    self._taint_reason = self._taint_reason or "crash"
                    self._worker.terminate_and_reap(graceful=False)
                    raise _crashed(self._worker.exitcode, True) from None
                kind = message[0]
                if kind == "job_started":
                    self._started = True
                    self._payload = None
                    continue
                if kind == "done":
                    self._done = True
                    return message[1]
                if kind == "error":
                    code = ErrorCode(message[1])
                    if code is ErrorCode.LIMIT_EXCEEDED:
                        self._tainted = True
                        self._taint_reason = self._taint_reason or "limit_exceeded"
                    elif code is ErrorCode.ENGINE_CRASH:
                        self._tainted = True
                        self._taint_reason = self._taint_reason or "crash"
                    raise ParseError(code, message[2])
                self._tainted = True
                self._taint_reason = self._taint_reason or "crash"
                raise ParseError(ErrorCode.ENGINE_CRASH, f"작업자가 알 수 없는 응답을 보냈다: {kind!r}")
        finally:
            self.close()

    def kill(self) -> None:
        with self._lock:
            if self._released:
                return
            self._killed = True
            self._tainted = True
            if self._taint_reason is None:
                self._taint_reason = "killed"
            worker = self._worker
        worker.kill()

    def close(self) -> None:
        with self._lock:
            if self._released:
                return
            self._released = True
            self._payload = None
            discard = self._tainted or self._killed or not self._done
            final_reason = self._taint_reason or ("killed" if self._killed or not self._done else "crash")
        if discard:
            self._worker.kill()
        self._sender.join(timeout=_JOIN_SECONDS)
        if discard:
            self._pool._discard_busy(self._worker, reason=final_reason)
            return
        stats = _receive_idle_stats(self._worker)
        if stats is None:
            self._pool._discard_busy(self._worker, reason="crash")
        else:
            self._pool._return_busy(self._worker, stats[0], stats[1])


def _receive_idle_stats(worker: _WorkerProcess) -> tuple[int, int] | None:
    """작업 뒤 작업자가 보내는 idle(rss_bytes, vm_bytes) 메시지를 받는다. 실패하면 폐기하도록 None."""
    try:
        if not worker.reader.poll(_IDLE_ACK_TIMEOUT_SECONDS):
            return None
        message = worker.reader.recv()
    except _CHANNEL_CLOSED:
        return None
    if isinstance(message, tuple) and len(message) == 3 and message[0] == "idle":
        return int(message[1]), int(message[2])
    return None


class WorkerPool:
    """max_active개의 미리 띄운 엔진 작업자를 감독·재사용·교체한다.

    불변식: 살아 있는 작업자(유휴 + 실행 중)와 교체 정리 중인 작업자의 합은 늘 max_active 이하다.
    """

    def __init__(
        self,
        size: int,
        *,
        max_jobs_per_worker: int = DEFAULT_MAX_JOBS_PER_WORKER,
        max_worker_rss_mib: int = DEFAULT_MAX_WORKER_RSS_MIB,
        max_worker_vm_growth_mib: int = MAX_WORKER_VM_GROWTH_MIB,
        preload_ocr: bool = True,
        start_timeout: float = _WORKER_START_TIMEOUT_SECONDS,
        backoff_base: float = _DEFAULT_BACKOFF_BASE_SECONDS,
        backoff_max: float = _DEFAULT_BACKOFF_MAX_SECONDS,
        worker_command_factory: WorkerCommandFactory | None = None,
        office_renderer: str | None = None,
    ) -> None:
        if size < 1:
            raise ValueError(f"작업자 풀 크기는 1 이상이어야 한다: {size}")
        if max_jobs_per_worker < 1:
            raise ValueError(f"작업자당 최대 작업 수는 1 이상이어야 한다: {max_jobs_per_worker}")
        if max_worker_rss_mib < 1:
            raise ValueError(f"작업자 RSS 상한은 1MiB 이상이어야 한다: {max_worker_rss_mib}")
        if max_worker_vm_growth_mib < 1:
            raise ValueError(f"작업자 VmSize 증가 상한은 1MiB 이상이어야 한다: {max_worker_vm_growth_mib}")
        self._size = size
        self._max_jobs = max_jobs_per_worker
        self._max_rss_bytes = max_worker_rss_mib * _MIB
        self._max_vm_growth_bytes = max_worker_vm_growth_mib * _MIB
        self._preload_ocr = preload_ocr
        self._start_timeout = start_timeout
        self._backoff_base = backoff_base
        self._backoff_max = backoff_max
        self._command_factory = worker_command_factory
        self._office_renderer = office_renderer

        self._lock = threading.Lock()
        self._available = threading.Condition(self._lock)
        self._wake_supervisor = threading.Event()
        self._idle: deque[_WorkerProcess] = deque()
        self._busy: set[_WorkerProcess] = set()
        self._waiters: tuple[deque[threading.Event], deque[threading.Event], deque[threading.Event]] = (
            deque(),
            deque(),
            deque(),
        )
        self._interactive_streak = 0
        self._retiring = 0
        self._lingering_retiring: list[_WorkerProcess] = []
        self._spawning = 0

        self._started = False
        self._closed = False
        self._pool_ready = True
        self._consecutive_start_failures = 0
        self._start_failures_total = 0
        self._replacements = 0
        self._recycles_by_reason: dict[str, int] = {reason: 0 for reason in RECYCLE_REASONS}
        self._canonical_delivered = 0
        self._canonical_skipped = 0
        self._supervisor: threading.Thread | None = None

        self._self_ref = weakref.ref(self)
        atexit.register(_close_pool_ref, self._self_ref)

    @property
    def size(self) -> int:
        return self._size

    @property
    def is_ready(self) -> bool:
        with self._lock:
            return self._pool_ready and not self._closed

    def set_worker_command_factory(self, factory: WorkerCommandFactory | None) -> None:
        """시험에서 작업자 명령을 교체하거나 복구할 때 쓴다."""
        with self._lock:
            self._command_factory = factory
        self._wake_supervisor.set()

    def _record_canonical_outcome(self, *, delivered: bool) -> None:
        with self._lock:
            if delivered:
                self._canonical_delivered += 1
            else:
                self._canonical_skipped += 1

    def snapshot(self) -> PoolSnapshot:
        with self._lock:
            live_idle = [w for w in self._idle if w.is_alive()]
            live_busy = [w for w in self._busy if w.is_alive()]
            all_live = live_idle + live_busy
            return PoolSnapshot(
                ready=self._pool_ready and not self._closed,
                workers_alive=len(all_live),
                workers_target=self._size,
                workers_idle=len(live_idle),
                workers_busy=len(live_busy),
                replacements=self._replacements,
                consecutive_start_failures=self._consecutive_start_failures,
                ocr_preloaded_workers=sum(1 for w in all_live if w.ocr_preloaded),
                canonical_delivered=self._canonical_delivered,
                canonical_skipped=self._canonical_skipped,
                start_failures_total=self._start_failures_total,
                recycles_by_reason=tuple(
                    (reason, self._recycles_by_reason.get(reason, 0)) for reason in RECYCLE_REASONS
                ),
            )

    def worker_pids(self) -> list[int]:
        with self._lock:
            return [w.pid for w in (*self._idle, *self._busy) if w.is_alive() and w.pid is not None]

    def start(self) -> None:
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
            # 작업자가 LibreOffice 첫 시작 프로필을 한 번만 만들어 문서마다 복사하도록, 작업자를 띄우기 전에 템플릿 폴더를 만든다.
            acquire_profile_template_root()
            self._supervisor = threading.Thread(target=self._supervisor_loop, name="docengine-pool", daemon=True)
            self._supervisor.start()
        self._wake_supervisor.set()

    def ensure_started(self) -> None:
        if not self._started:
            self.start()

    def wait_until_warm(self, timeout: float = 30.0) -> bool:
        """모든 작업자가 뜨거나 준비 안 됨 상태가 될 때까지 기다린다."""
        self.ensure_started()
        deadline = time.monotonic() + timeout
        with self._available:
            while not self._closed:
                if len(self._idle) + len(self._busy) >= self._size:
                    return True
                if not self._pool_ready:
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._available.wait(timeout=min(remaining, _WAIT_POLL_SECONDS))
        return False

    def _job_due_locked(self) -> bool:
        return bool(self._waiters[PRIORITY_JOB]) and (
            self._interactive_streak >= MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB
        )

    def _record_grant_locked(self, level: int) -> None:
        if level == PRIORITY_JOB or not self._waiters[PRIORITY_JOB]:
            self._interactive_streak = 0
        elif level == PRIORITY_INTERACTIVE:
            self._interactive_streak += 1

    def _next_priority_locked(self) -> int | None:
        if self._waiters[PRIORITY_SHARED]:
            return PRIORITY_SHARED
        if self._job_due_locked():
            return PRIORITY_JOB
        if self._waiters[PRIORITY_INTERACTIVE]:
            return PRIORITY_INTERACTIVE
        if self._waiters[PRIORITY_JOB]:
            return PRIORITY_JOB
        return None

    def _wake_next_waiter_locked(self) -> None:
        nxt = self._next_priority_locked()
        if nxt is not None:
            self._waiters[nxt][0].set()

    def _is_next_waiter_locked(self, ticket: threading.Event, level: int) -> bool:
        nxt = self._next_priority_locked()
        if nxt != level:
            return False
        queue = self._waiters[level]
        return bool(queue) and queue[0] is ticket

    def _acquire(
        self,
        stop_event: threading.Event | None = None,
        *,
        priority: int | bool = PRIORITY_INTERACTIVE,
        acquire_timeout: float | None = None,
    ) -> _WorkerProcess:
        self.ensure_started()
        level = _normalize_priority(priority)
        queue = self._waiters[level]
        ticket: threading.Event | None = None
        deadline = None if acquire_timeout is None else time.monotonic() + acquire_timeout
        try:
            while True:
                dead_worker: _WorkerProcess | None = None
                wait_ticket: threading.Event | None = None
                with self._available:
                    if self._closed:
                        raise ParseError(ErrorCode.BUSY, "변환 서버가 종료 중이다")
                    if stop_event is not None and stop_event.is_set():
                        raise ParseError(ErrorCode.BUSY, "작업자 슬롯 대기 중 취소됐다")
                    if deadline is not None and time.monotonic() >= deadline:
                        raise ParseError(ErrorCode.BUSY, "작업자 풀 슬롯 대기 시간을 넘었다")
                    if ticket is None:
                        blocked_by_due_job = level == PRIORITY_INTERACTIVE and self._job_due_locked()
                        can_take_now = (not blocked_by_due_job) and all(
                            not self._waiters[idx] for idx in range(level + 1)
                        )
                        if can_take_now and self._idle:
                            candidate = self._idle.popleft()
                            if candidate.is_alive():
                                self._busy.add(candidate)
                                self._record_grant_locked(level)
                                return candidate
                            dead_worker = candidate
                            self._retiring += 1
                            self._replacements += 1
                            self._recycles_by_reason["idle_dead"] += 1
                        else:
                            ticket = threading.Event()
                            queue.append(ticket)
                            if self._idle and self._is_next_waiter_locked(ticket, level):
                                ticket.set()
                            wait_ticket = ticket
                    else:
                        if self._idle and self._is_next_waiter_locked(ticket, level):
                            candidate = self._idle.popleft()
                            if candidate.is_alive():
                                queue.popleft()
                                ticket = None
                                self._busy.add(candidate)
                                self._record_grant_locked(level)
                                if self._idle:
                                    self._wake_next_waiter_locked()
                                return candidate
                            # 유휴 상태였다가 외부 SIGKILL 등으로 죽은 작업자를 정리하고 교체를 요청한다.
                            dead_worker = candidate
                            self._retiring += 1
                            self._replacements += 1
                            self._recycles_by_reason["idle_dead"] += 1
                        else:
                            ticket.clear()
                            if self._idle and self._is_next_waiter_locked(ticket, level):
                                ticket.set()
                            wait_ticket = ticket
                if dead_worker is not None:
                    self._finish_retire(dead_worker, graceful=False)
                    continue
                if wait_ticket is not None:
                    wait_s = _WAIT_POLL_SECONDS
                    if deadline is not None:
                        wait_s = min(wait_s, max(0.0, deadline - time.monotonic()))
                    wait_ticket.wait(timeout=wait_s)
        finally:
            if ticket is not None:
                with self._available:
                    try:
                        queue.remove(ticket)
                    except ValueError:
                        pass
                    if not self._waiters[PRIORITY_JOB]:
                        self._interactive_streak = 0
                    if self._idle:
                        self._wake_next_waiter_locked()

    def _return_unused_busy(self, worker: _WorkerProcess) -> None:
        """작업을 시작하기 전에 취소된 경우 건강한 작업자를 폐기하지 않고 유휴 풀로 되돌린다."""
        retire_now = False
        with self._available:
            if worker not in self._busy:
                return
            self._busy.discard(worker)
            if self._closed or not worker.is_alive():
                self._retiring += 1
                if not self._closed:
                    self._replacements += 1
                    self._recycles_by_reason["crash"] += 1
                retire_now = True
            else:
                self._idle.append(worker)
                self._wake_next_waiter_locked()
                self._available.notify()
        if retire_now:
            self._finish_retire(worker, graceful=False)

    def run(
        self,
        data: bytes,
        filename: str | None = None,
        options: EngineOptions | None = None,
        *,
        registry: EngineRegistry = REGISTRY,
        finish: Finish | None = None,
        deliver_canonical: bool = True,
        stream_pages: bool = True,
        conditional_canonical: bool = False,
        on_need_canonical: CanonicalNeeded | None = None,
        stop_event: threading.Event | None = None,
        acquire_timeout: float | None = None,
        priority: int = PRIORITY_INTERACTIVE,
        on_acquired: WorkerAcquiredCallback | None = None,
    ) -> PooledEngineRun:
        prepared = prepare_run(data, filename, options, registry)
        worker = self._acquire(stop_event, priority=priority, acquire_timeout=acquire_timeout)
        if on_acquired is not None:
            try:
                proceed = on_acquired(worker.pid)
            except BaseException:
                self._return_unused_busy(worker)
                raise
            if not proceed:
                self._return_unused_busy(worker)
                raise ParseError(ErrorCode.BUSY, "작업자 슬롯 대기 중 취소됐다")
        try:
            return PooledEngineRun(
                self,
                worker,
                prepared.engine,
                prepared.data,
                prepared.options,
                prepared.limits,
                prepared.detection,
                prepared.warnings,
                finish,
                deliver_canonical,
                stream_pages,
                conditional_canonical,
                on_need_canonical,
                stop_event=stop_event,
                priority=priority,
            )
        except BaseException:
            self._discard_busy(worker)
            raise

    def call(
        self,
        task: Callable[..., Any],
        arguments: tuple[Any, ...],
        fmt: FormatCode | None,
        *,
        stop_event: threading.Event | None = None,
    ) -> PooledCall:
        # 공유·보관 결과의 짧은 출력 생성은 새 변환 대기자보다 우선 배정해 꼬리 지연을 줄인다.
        worker = self._acquire(stop_event, priority=PRIORITY_SHARED)
        try:
            return PooledCall(self, worker, task, arguments, fmt, stop_event=stop_event)
        except BaseException:
            self._discard_busy(worker)
            raise

    def _vm_drifted(self, worker: _WorkerProcess, vm_bytes: int) -> bool:
        return (
            worker.startup_vm_bytes > 0
            and vm_bytes > 0
            and (vm_bytes - worker.startup_vm_bytes) > self._max_vm_growth_bytes
        )

    def _return_busy(self, worker: _WorkerProcess, rss_bytes: int, vm_bytes: int) -> None:
        worker.jobs_done += 1
        worker.rss_bytes = rss_bytes
        worker.vm_bytes = vm_bytes
        recycle_reason: str | None = None
        if not worker.is_alive():
            recycle_reason = "crash"
        elif worker.jobs_done >= self._max_jobs:
            recycle_reason = "max_jobs"
        elif rss_bytes > 0 and rss_bytes > self._max_rss_bytes:
            recycle_reason = "rss"
        elif self._vm_drifted(worker, vm_bytes):
            recycle_reason = "vm_growth"
        retire_now = False
        with self._available:
            self._busy.discard(worker)
            if self._closed or recycle_reason is not None:
                self._retiring += 1
                if not self._closed and recycle_reason is not None:
                    self._replacements += 1
                    self._recycles_by_reason[recycle_reason] = self._recycles_by_reason.get(recycle_reason, 0) + 1
                retire_now = True
            else:
                self._idle.append(worker)
                self._wake_next_waiter_locked()
                self._available.notify()
        if retire_now:
            self._finish_retire(worker, graceful=True)

    def _discard_busy(self, worker: _WorkerProcess, *, reason: str = "crash") -> None:
        with self._available:
            if worker not in self._busy:
                return
            self._busy.discard(worker)
            self._retiring += 1
            if not self._closed:
                self._replacements += 1
                key = reason if reason in self._recycles_by_reason else "crash"
                self._recycles_by_reason[key] += 1
        self._finish_retire(worker, graceful=False)

    def _finish_retire(self, worker: _WorkerProcess, *, graceful: bool) -> None:
        # 반드시 이전 프로세스를 거둔 뒤에 슬롯을 비워 동시 프로세스 수가 max_active를 넘지 않게 지킨다(m8).
        worker.terminate_and_reap(graceful=graceful)
        still_alive = worker.is_alive()
        with self._available:
            if still_alive:
                self._lingering_retiring.append(worker)
            else:
                self._retiring -= 1
            self._available.notify_all()
        self._wake_supervisor.set()

    def _reap_lingering_retiring(self) -> None:
        with self._available:
            if not self._lingering_retiring:
                return
            candidates = list(self._lingering_retiring)
            self._lingering_retiring.clear()
        still_alive: list[_WorkerProcess] = []
        reaped = 0
        for worker in candidates:
            worker.terminate_and_reap(graceful=False)
            if worker.is_alive():
                still_alive.append(worker)
            else:
                reaped += 1
        with self._available:
            if still_alive:
                self._lingering_retiring.extend(still_alive)
            if reaped:
                self._retiring -= reaped
                self._available.notify_all()

    def _reap_dead_idle_workers(self) -> None:
        dead: list[_WorkerProcess] = []
        with self._available:
            if self._closed:
                return
            kept: deque[_WorkerProcess] = deque()
            while self._idle:
                worker = self._idle.popleft()
                if worker.is_alive():
                    kept.append(worker)
                else:
                    dead.append(worker)
                    self._retiring += 1
                    self._replacements += 1
                    self._recycles_by_reason["idle_dead"] += 1
            self._idle = kept
        for worker in dead:
            self._finish_retire(worker, graceful=False)

    def _supervisor_loop(self) -> None:
        while True:
            self._wake_supervisor.clear()
            self._reap_lingering_retiring()
            self._reap_dead_idle_workers()
            with self._lock:
                if self._closed:
                    return
                total_slots = len(self._idle) + len(self._busy) + self._retiring + self._spawning
                need_spawn = total_slots < self._size
                if need_spawn:
                    self._spawning += 1
                    command_factory = self._command_factory
            if not need_spawn:
                self._wake_supervisor.wait(timeout=_SUPERVISOR_POLL_SECONDS)
                continue

            spawned: _WorkerProcess | None = None
            try:
                spawned = _spawn_worker_process(
                    self._preload_ocr, self._start_timeout, command_factory, self._office_renderer
                )
            except Exception:  # noqa: BLE001 - EMFILE 등 예기치 않은 기동 예외로 감독 스레드가 죽지 않게 시작 실패로 집계한다(S1)
                spawned = None

            backoff: float | None = None
            discard_spawned = False
            with self._available:
                self._spawning -= 1
                if spawned is not None:
                    if self._closed:
                        discard_spawned = True
                    else:
                        self._consecutive_start_failures = 0
                        self._pool_ready = True
                        self._idle.append(spawned)
                        self._wake_next_waiter_locked()
                        self._available.notify_all()
                else:
                    if not self._closed:
                        self._consecutive_start_failures += 1
                        self._start_failures_total += 1
                        if self._consecutive_start_failures >= MAX_CONSECUTIVE_START_FAILURES:
                            self._pool_ready = False
                        exponent = self._consecutive_start_failures - 1
                        backoff = min(self._backoff_base * (2**exponent), self._backoff_max)
                        self._available.notify_all()
            if discard_spawned and spawned is not None:
                spawned.terminate_and_reap(graceful=False)
                return
            if backoff is not None:
                self._wake_supervisor.wait(timeout=backoff)

    def close(self) -> None:
        with self._available:
            if self._closed:
                return
            self._closed = True
            idle_workers = list(self._idle)
            self._idle.clear()
            busy_workers = list(self._busy)
            self._busy.clear()
            supervisor = self._supervisor
            for queue in self._waiters:
                for waiter in queue:
                    waiter.set()
            self._available.notify_all()
        self._wake_supervisor.set()
        for worker in idle_workers:
            worker.terminate_and_reap(graceful=True)
        for worker in busy_workers:
            worker.terminate_and_reap(graceful=False)
        if supervisor is not None and supervisor is not threading.current_thread():
            supervisor.join(timeout=self._start_timeout + _JOIN_SECONDS)
        # 감독 종료 직전에 들어왔을 수 있는 잔여 작업자까지 마저 정리한다.
        with self._lock:
            leftover = list(self._idle) + list(self._busy)
            self._idle.clear()
            self._busy.clear()
        for worker in leftover:
            worker.terminate_and_reap(graceful=False)
        if self._started:
            release_profile_template_root()


def _close_pool_ref(ref: weakref.ReferenceType[WorkerPool]) -> None:
    pool = ref()
    if pool is not None:
        pool.close()
