"""형식 엔진과 출력 생성을 메모리 상한을 건 별도 프로세스에서 돌린다(REQ-ENG-004·006·007).

엔진 프로세스가 죽으면 ENGINE_CRASH, 처리 시간이나 메모리 상한을 넘기면 LIMIT_EXCEEDED를 올린다.
"""

import ctypes
import io
import multiprocessing
import os
import pickle
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from functools import cache
from multiprocessing import spawn
from multiprocessing.connection import Connection
from multiprocessing.connection import wait as connection_wait
from multiprocessing.reduction import ForkingPickler
from pathlib import Path
from typing import Any, Protocol

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.detect import Detection
from docengine.engines.limits import (
    LimitGuard,
    Limits,
    limit_exceeded_by_memory,
    limit_exceeded_by_time,
    limits_for,
    memory_limit_bytes,
)
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode, Page, WarningRecord

# fork는 스레드가 있는 호출자(변환 서버)에서 잠금을 물려받아 멈출 수 있어 새 인터프리터를 띄운다.
#: POSIX는 daemon 프로세스 안에서도 띄울 수 있는 subprocess로, pass_fds가 없는 Windows는 multiprocessing spawn(daemon 안 불가)으로 띄운다.
_USES_SUBPROCESS = os.name == "posix"
_SPAWN = multiprocessing.get_context("spawn")
#: 자식이 메시지를 쓰다 죽으면 Connection은 EOFError가 아니라 OSError("got end of file during message")를 올린다(CPython 3.12 connection.py _recv).
_CHANNEL_CLOSED = (EOFError, OSError)
#: 엔진 안의 감시기가 LIMIT_EXCEEDED를 먼저 보고할 수 있게 강제 종료를 미루는 시간.
_KILL_GRACE_SECONDS = 1.0
_JOIN_SECONDS = 5.0


#: 측정함(2026-12-10): 엔진 직전 자식 주소 공간은 subprocess 150MiB(감시 스레드 arena·스택 72MiB 포함), spawn 78MiB(주 모듈이 pymupdf를 import하면 3,127MiB).
_USUAL_START_BYTES = 128 << 20


def _address_space_bytes() -> int:
    for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
        if line.startswith("VmSize:"):
            return int(line.split()[1]) * 1024
    raise RuntimeError("/proc/self/status에 VmSize가 없다")


def current_rss_bytes() -> int:
    """현재 프로세스 RSS(바이트). /proc가 없는 운영체제에서는 0이다."""
    if not sys.platform.startswith("linux"):
        return 0
    try:
        for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except OSError:
        # 프로세스 상태 파일을 읽지 못하는 환경에서는 RSS 검사를 건너뛴다.
        return 0
    return 0


@cache
def _glibc_malloc_trim() -> Any | None:
    if not sys.platform.startswith("linux"):
        return None
    try:
        libc = ctypes.CDLL("libc.so.6")
        trim = libc.malloc_trim
        trim.argtypes = [ctypes.c_size_t]
        trim.restype = ctypes.c_int
        return trim
    except (OSError, AttributeError):
        # musl 등 glibc가 아닌 환경에서는 malloc_trim이 없어 건너뛴다.
        return None


#: glibc mallopt 상수(<malloc.h>). 스레드풀 아레나 증식과 동적 mmap 문턱 상승에 따른 서버 RSS 고착(B-08)을 막는다.
_M_MMAP_THRESHOLD = -3
_M_ARENA_MAX = -8
_SERVER_MMAP_THRESHOLD_BYTES = 128 * 1024
_SERVER_ARENA_MAX = 2


def configure_server_allocator() -> None:
    """리눅스 glibc 서버 프로세스에서 아레나 수와 mmap 문턱을 고정해 대용량 버퍼가 힙에 고착되지 않게 한다."""
    if not sys.platform.startswith("linux"):
        return
    try:
        libc = ctypes.CDLL("libc.so.6")
        mallopt = libc.mallopt
        mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
        mallopt.restype = ctypes.c_int
    except (OSError, AttributeError):
        return
    if "MALLOC_ARENA_MAX" not in os.environ:
        mallopt(_M_ARENA_MAX, _SERVER_ARENA_MAX)
    if "MALLOC_MMAP_THRESHOLD_" not in os.environ:
        mallopt(_M_MMAP_THRESHOLD, _SERVER_MMAP_THRESHOLD_BYTES)


def release_unused_heap() -> None:
    """glibc 할당자가 쥔 유휴 힙 페이지를 운영체제에 돌려준다. 비 glibc 환경에서는 아무것도 하지 않는다."""
    trim = _glibc_malloc_trim()
    if trim is not None:
        trim(0)


#: OpenBLAS(numpy)가 스레드 수를 읽는 환경 변수. 앞의 것이 우선한다. 하나라도 있으면 운영자가 정한 값으로 보고 OPENBLAS_NUM_THREADS를 따로 정하지 않는다.
_BLAS_THREAD_ENVS = ("OPENBLAS_NUM_THREADS", "GOTO_NUM_THREADS", "OMP_NUM_THREADS")


def _limit_blas_threads() -> None:
    """상한을 건 뒤 numpy를 처음 import할 때 OpenBLAS가 코어 수만큼 버퍼를 잡지 않게 한 스레드로 둔다."""
    # 측정함(2026-11-27): import numpy만으로 주소 공간이 1·6·12코어에서 119·319·559MiB다. 이미 import했으면 그 몫은 상한에 더해진다.
    if "numpy" not in sys.modules and not any(name in os.environ for name in _BLAS_THREAD_ENVS):
        os.environ["OPENBLAS_NUM_THREADS"] = "1"


def _effective_address_space_limit(
    limit_bytes: int, hard_limit: int, rlim_infinity: int, base_vm_bytes: int | None = None
) -> int:
    # 감시 스레드, 다시 읽은 주 모듈, sitecustomize, 사전 적재 모델이 미리 잡은 주소 공간은 변환이 쓰는 몫이 아니므로 상한에 더한다.
    measured_vm = _address_space_bytes() if base_vm_bytes is None else base_vm_bytes
    limit_bytes += _watcher_bytes + max(measured_vm - _watcher_bytes - _USUAL_START_BYTES, 0)
    if hard_limit != rlim_infinity:
        # 바깥에서 더 낮게 건 상한(ulimit -v)은 올릴 수 없으므로 그 값을 따른다.
        limit_bytes = min(limit_bytes, hard_limit)
    return limit_bytes


def _cap_address_space(limit_bytes: int) -> None:
    """이 프로세스와 이 프로세스가 띄우는 프로그램(LibreOffice 등)의 주소 공간을 묶는다. 리눅스에서만 지켜진다."""
    if not sys.platform.startswith("linux"):
        # macOS는 RLIMIT_AS를 지키지 않고 Windows에는 없다. 그 운영체제에서는 컨테이너 메모리 상한에 맡긴다.
        return
    import resource

    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    effective = _effective_address_space_limit(limit_bytes, hard, resource.RLIM_INFINITY)
    resource.setrlimit(resource.RLIMIT_AS, (effective, effective))


def apply_job_address_space_limit(limit_bytes: int, base_vm_bytes: int | None = None) -> tuple[int, int] | None:
    """재사용 작업자에서 작업 하나의 주소 공간 소프트 상한을 걸고 원래 (soft, hard)를 돌려준다.

    base_vm_bytes는 작업자 시작·모델 적재 직후 한 번 잰 주소 공간으로 고정해 앞 작업의 힙 증가로 상한이 오르지 않게 한다.
    """
    if not sys.platform.startswith("linux"):
        return None
    import resource

    previous = resource.getrlimit(resource.RLIMIT_AS)
    effective = _effective_address_space_limit(limit_bytes, previous[1], resource.RLIM_INFINITY, base_vm_bytes)
    resource.setrlimit(resource.RLIMIT_AS, (effective, previous[1]))
    return previous


def restore_address_space_limit(previous: tuple[int, int] | None) -> None:
    """apply_job_address_space_limit이 돌려준 원래 상한으로 복원한다."""
    if previous is None or not sys.platform.startswith("linux"):
        return
    import resource

    resource.setrlimit(resource.RLIMIT_AS, previous)


def _run_and_report(channel: Connection, limit_bytes: int, label: str, work: Callable[[], None]) -> None:
    """work의 실패를 (오류 코드, 문구)로 통로에 보내고 통로를 닫는다."""
    failure: tuple[str, str] | None = None
    # 메모리가 바닥난 except 블록 안에서는 문구도 만들 수 없으므로 미리 만든다.
    out_of_memory = (ErrorCode.LIMIT_EXCEEDED.value, limit_exceeded_by_memory(limit_bytes).message)
    try:
        _limit_blas_threads()
        _cap_address_space(limit_bytes)
        work()
    except ParseError as error:
        failure = (error.code.value, error.message)
    except MemoryError:
        # 큰 객체를 쥔 traceback은 이 블록을 나가야 풀리므로, 보고는 블록 밖에서 보낸다.
        failure = out_of_memory
    except Exception as error:  # noqa: BLE001 - 엔진 버그도 호출자에게는 ENGINE_CRASH로 알리고 프로세스를 정상 종료한다
        failure = (
            ErrorCode.ENGINE_CRASH.value,
            f"{label}이 처리하지 않은 예외로 멈췄다: {type(error).__name__}: {error}",
        )
    try:
        if failure is not None:
            channel.send(("error", *failure))
    finally:
        channel.close()


def _completed(canonical: Canonical, pages: list[Page], warnings: tuple[WarningRecord, ...]) -> Canonical:
    """엔진이 쪽을 따로 내보낸 정본에 그 쪽과 호출자가 붙인 경고를 되붙인다."""
    return replace(canonical, pages=tuple(pages) if pages else canonical.pages, warnings=warnings + canonical.warnings)


def _engine_process_main(
    engine: Engine,
    data: bytes,
    options: EngineOptions,
    limits: Limits,
    detection: Detection,
    run_options: "RunOptions",
    channel: Connection,
) -> None:
    deliver, finish = run_options.deliver_canonical, run_options.finish
    kept_pages: list[Page] = []
    kept_images: dict[str, tuple[bytes, str]] = {}

    def emit_page(page: Page) -> None:
        if finish is not None:
            kept_pages.append(page)
        if deliver:
            channel.send(("page", page))

    def emit_image(ref: str, image: bytes, media_type: str) -> None:
        if finish is not None:
            kept_images[ref] = (image, media_type)
        if deliver:
            channel.send(("image", ref, image, media_type))

    def parse() -> None:
        ctx = EngineContext(detection, LimitGuard(limits), emit_page, emit_image)
        canonical = engine.parse(data, options, ctx)
        if ctx.guard.pages == 0:
            for page in canonical.pages or ():
                ctx.emit_page(page)
        # 내보낸 쪽은 통로로 이미 보냈다. 빈 튜플과 None은 쪽 없는 흐름 형식과 격자 형식을 가르므로 그대로 넘긴다.
        stripped = replace(canonical, pages=None) if canonical.pages else canonical
        if finish is not None:
            # 출력을 먼저 만들어, 상한을 넘으면 정본을 호출자에게 보내지 않고 끝낸다. 출력 단계는 처리 시간 상한을 새로 받는다.
            channel.send(("parsed",))
            full = _completed(stripped, kept_pages, run_options.warnings)
            finished = finish(full, kept_images)
            if isinstance(finished, bytes):
                # 큰 출력 바이트를 pickle로 한 벌 더 만들지 않고 그대로 보낸다.
                channel.send(("finished_bytes",))
                channel.send_bytes(finished)
            else:
                channel.send(("finished", finished))
        channel.send(("done", stripped if deliver else None))

    _run_and_report(channel, run_options.memory_limit_bytes, f"엔진 {engine.name}", parse)


def _start_failure_message(exit_code: int | None) -> str:
    return (
        f"엔진 프로세스가 시작하지 못하고 종료 코드 {exit_code}로 끝났다. 원인은 호출자의 표준 오류에 남는다. 호출한"
        " 스크립트(주 모듈)에 정의한 함수·클래스나 그 객체를 넘기거나 Windows에서 돌리면 엔진 프로세스가 그 스크립트를 다시"
        ' 읽으므로, 엔진을 부르는 코드를 if __name__ == "__main__": 아래에 두고 표준 입력(python -)이 아닌 파일로 저장한'
        " 스크립트로 실행한다"
    )


def _crashed(exit_code: int | None, started: bool) -> ParseError:
    if started:
        return ParseError(ErrorCode.ENGINE_CRASH, f"엔진 프로세스가 종료 코드 {exit_code}로 끝났다")
    return ParseError(ErrorCode.ENGINE_CRASH, _start_failure_message(exit_code))


class _InputUnpickler(pickle.Unpickler):
    """입력을 풀다가 주 모듈의 전역 이름을 처음 찾을 때 그 주 모듈을 불러온다. 찾지 않으면 불러오지 않는다."""

    def __init__(self, data: bytes, caller_main: dict[str, Any], channel: Connection) -> None:
        super().__init__(io.BytesIO(data))
        self._caller_main = caller_main
        self._channel = channel

    def find_class(self, module: str, name: str) -> Any:
        if module in _CALLER_MAIN_MODULES and self._caller_main:
            caller_main, self._caller_main = self._caller_main, {}
            _load_caller_main(caller_main, self._channel)
        return super().find_class(module, name)


def _child_main(inputs: Connection, channel: Connection, caller_main: dict[str, Any] | None = None) -> None:
    """caller_main은 subprocess 자식만 준다. spawn 자식은 시작할 때 이미 주 모듈을 읽었다."""
    channel.send(("started",))
    job = inputs.recv_bytes()
    inputs.close()
    target, arguments = _InputUnpickler(job, caller_main or {}, channel).load()
    target(*arguments, channel)


def _send_input(inputs: Connection, messages: tuple[memoryview, ...]) -> None:
    try:
        for message in messages:
            inputs.send_bytes(message)
    except OSError:
        # 자식이 받기 전에 죽었거나 끊겼다. 그 실패는 결과 통로의 EOF나 처리 시간 상한으로 호출자에게 올라간다.
        pass
    finally:
        inputs.close()


class _Child(Protocol):
    """multiprocessing.Process와 _SubprocessChild가 함께 갖는 이름."""

    @property
    def pid(self) -> int | None: ...

    @property
    def exitcode(self) -> int | None: ...

    def is_alive(self) -> bool: ...

    def join(self, timeout: float | None = None) -> None: ...

    def kill(self) -> None: ...


class _SubprocessChild:
    """subprocess로 띄운 자식. 부모가 쥔 생명선은 자식을 거두거나 부모가 죽을 때, 자식이 쥔 sentinel은 자식이 끝날 때 닫힌다."""

    def __init__(self, popen: "subprocess.Popen[bytes]", lifeline: int, sentinel: int) -> None:
        self._popen = popen
        self._lifeline: int | None = lifeline
        self._sentinel: int | None = sentinel
        self._lock = threading.Lock()

    @property
    def pid(self) -> int | None:
        return self._popen.pid

    @property
    def exitcode(self) -> int | None:
        return self._popen.poll()

    def is_alive(self) -> bool:
        return self._popen.poll() is None

    def join(self, timeout: float | None = None) -> None:
        """호출한 스레드만 부른다. Popen.wait(timeout)은 종료를 최대 50ms 간격으로 조회하므로 sentinel의 EOF를 먼저 기다린다."""
        if self._sentinel is not None and not connection_wait([self._sentinel], timeout):
            return
        try:
            # 자식이 sentinel만 먼저 닫았을 수도 있어 시간 상한을 두고 거둔다.
            self._popen.wait(timeout)
        except subprocess.TimeoutExpired:
            return
        if self._sentinel is not None:
            os.close(self._sentinel)
            self._sentinel = None
        self._close_lifeline()

    def kill(self) -> None:
        """다른 스레드에서 불러도 된다. 이미 거둔 자식에는 신호를 보내지 않는다(Popen.send_signal)."""
        self._popen.kill()
        self._close_lifeline()

    def _close_lifeline(self) -> None:
        # kill은 다른 스레드에서도 오므로, 같은 fd 번호를 두 번 닫아 다른 파일을 닫지 않게 잠근다.
        with self._lock:
            if self._lifeline is not None:
                os.close(self._lifeline)
                self._lifeline = None


#: spawn 작업자 안에서는 주 모듈이 __mp_main__이라는 이름으로 있다.
_CALLER_MAIN_MODULES = ("__main__", "__mp_main__")
_CALLER_MAIN_KEYS = ("init_main_from_name", "init_main_from_path")


#: 부모의 sys.path 등(spawn 준비 자료)을 받은 뒤 docengine을 import한다. 손자가 통로를 물려받으면 부모가 EOF를 못 받으므로 상속을 끈다.
_BOOTSTRAP = """\
import os
import sys
input_fd, result_fd, lifeline_fd, sentinel_fd = map(int, sys.argv[1:5])
for fd in (input_fd, result_fd, lifeline_fd, sentinel_fd):
    os.set_inheritable(fd, False)
from multiprocessing.connection import Connection
from multiprocessing.spawn import prepare
inputs = Connection(input_fd, writable=False)
preparation, caller_main = inputs.recv()
prepare(preparation)
from docengine.engines.worker import _subprocess_child_main
_subprocess_child_main(inputs, Connection(result_fd, readable=False), lifeline_fd, caller_main)
"""
#: 생명선이 끊겨(부모가 죽어) 스스로 끝낼 때의 종료 코드. 부모가 없으므로 아무도 읽지 않는다.
_ORPHANED_EXIT_CODE = 1
#: 주 모듈을 다시 읽다 실패해 끝낼 때의 종료 코드. spawn 자식이 같은 실패로 끝날 때와 같다.
_CALLER_MAIN_FAILED_EXIT_CODE = 1
#: 부모 감시 스레드가 잡은 주소 공간(스택 8MiB와 스레드별 malloc arena 64MiB). 리눅스에서만 측정한다.
_watcher_bytes = 0


def _subprocess_child_main(inputs: Connection, channel: Connection, lifeline: int, caller_main: dict[str, Any]) -> None:
    global _watcher_bytes
    measures = sys.platform.startswith("linux")
    before = _address_space_bytes() if measures else 0
    threading.Thread(target=_exit_when_caller_is_gone, args=(lifeline,), daemon=True).start()
    if measures:
        _watcher_bytes = max(_address_space_bytes() - before, 0)
    _child_main(inputs, channel, caller_main)


def _exit_when_caller_is_gone(lifeline: int) -> None:
    # 부모만 쓰기 끝을 쥐고 아무것도 쓰지 않으므로, 읽기가 돌아오면 부모가 죽었거나 이 자식을 정리하는 중이다.
    os.read(lifeline, 1)
    os._exit(_ORPHANED_EXIT_CODE)


def _load_caller_main(caller_main: dict[str, Any], channel: Connection) -> None:
    """spawn처럼 호출자의 주 모듈을 __mp_main__으로 다시 읽는다. 읽다 실패하면 시작 실패 안내를 보내고 끝낸다."""
    current = multiprocessing.current_process()
    # spawn 자식과 같은 표지다. get_preparation_data가 이 표지를 보고 주 모듈을 읽는 중의 새 프로세스를 막는다.
    current._inheriting = True  # type: ignore[attr-defined]
    try:
        spawn.prepare(caller_main)
    except BaseException:  # noqa: BLE001 - 보호 없는 주 모듈의 RuntimeError, 표준 입력 스크립트의 FileNotFoundError, sys.exit 모두 시작 실패다
        traceback.print_exc()
        channel.send(("error", ErrorCode.ENGINE_CRASH.value, _start_failure_message(_CALLER_MAIN_FAILED_EXIT_CODE)))
        channel.close()
        os._exit(_CALLER_MAIN_FAILED_EXIT_CODE)
    finally:
        del current._inheriting  # type: ignore[attr-defined]


def _spawn_preparation() -> tuple[dict[str, Any], dict[str, Any]]:
    """(주 모듈 자리를 뺀 spawn 준비 자료, 주 모듈 자리). 주 모듈을 다시 읽는 중이면 multiprocessing이 RuntimeError를 올린다."""
    preparation = spawn.get_preparation_data("docengine-engine")
    # AuthenticationString은 spawn이 프로세스를 띄우는 중에만 pickle된다.
    preparation["authkey"] = bytes(preparation["authkey"])
    # 주 모듈 자리는 늘 넘기고, 자식이 입력을 풀다 주 모듈의 전역을 찾을 때만 쓴다(_InputUnpickler).
    caller_main = {key: preparation.pop(key) for key in _CALLER_MAIN_KEYS if key in preparation}
    return preparation, caller_main


def _start_subprocess_child(payload: memoryview) -> tuple[_Child, Connection, threading.Thread]:
    preparation, caller_main = _spawn_preparation()
    input_read, input_write = os.pipe()
    result_read, result_write = os.pipe()
    lifeline_read, lifeline_write = os.pipe()
    sentinel_read, sentinel_write = os.pipe()
    child_fds = (input_read, result_write, lifeline_read, sentinel_write)
    flags: list[str] = subprocess._args_from_interpreter_flags()  # type: ignore[attr-defined]  # spawn과 같은 -X·-W·-O 등
    command = [spawn.get_executable(), *flags, "-c", _BOOTSTRAP, *map(str, child_fds)]
    try:
        popen = subprocess.Popen(command, pass_fds=child_fds)
    except BaseException:
        for fd in (input_write, result_read, lifeline_write, sentinel_read):
            os.close(fd)
        raise
    finally:
        # 부모가 자식 쪽 끝을 닫아 두어야 자식이 죽었을 때 입력 쓰기는 EPIPE, 결과 읽기는 EOF로 끝난다.
        for fd in child_fds:
            os.close(fd)
    messages = (ForkingPickler.dumps((preparation, caller_main)), payload)
    sender = threading.Thread(target=_send_input, args=(Connection(input_write, readable=False), messages), daemon=True)
    sender.start()
    return _SubprocessChild(popen, lifeline_write, sentinel_read), Connection(result_read, writable=False), sender


def _start_spawn_child(payload: memoryview) -> tuple[_Child, Connection, threading.Thread]:
    reader, writer = _SPAWN.Pipe(duplex=False)
    input_reader, input_writer = _SPAWN.Pipe(duplex=False)
    process = _SPAWN.Process(target=_child_main, args=(input_reader, writer), daemon=True)
    process.start()
    writer.close()
    # 부모가 읽기 끝을 닫아 두어야 자식이 죽었을 때 입력 쓰기가 막히지 않고 EPIPE로 끝난다.
    input_reader.close()
    sender = threading.Thread(target=_send_input, args=(input_writer, (payload,)), daemon=True)
    sender.start()
    return process, reader, sender


def _start_child(
    target: Callable[..., None], arguments: tuple[Any, ...]
) -> tuple[_Child, Connection, threading.Thread]:
    """대상과 인자는 시작 뒤 입력 통로로 보낸다. 3.12의 spawn은 자식이 죽어도 파이프 버퍼(64KiB)를 넘는 시작 자료를 끝없이 쓴다."""
    payload = ForkingPickler.dumps((target, arguments))
    if _USES_SUBPROCESS:
        return _start_subprocess_child(payload)
    return _start_spawn_child(payload)


#: 출력 생성 함수: (쪽과 경고를 되붙인 정본, 정본 그림 표) → 호출자에게 넘길 값.
Finish = Callable[[Canonical, dict[str, tuple[bytes, str]]], Any]


@dataclass(frozen=True)
class RunOptions:
    """엔진 프로세스에 넘기는 실행 설정. finish가 있으면 정본을 만든 프로세스 안에서 출력도 만든다."""

    memory_limit_bytes: int
    warnings: tuple[WarningRecord, ...] = ()
    finish: Finish | None = None
    #: 거짓이면 쪽·그림·정본을 호출자에게 보내지 않고 finish 결과만 보낸다.
    deliver_canonical: bool = True


_NOT_FINISHED = object()


class EngineRun:
    """돌고 있는 엔진 프로세스 하나. 순회하면 쪽을 받는 대로 내고, result()는 끝까지 받은 정본을 돌려준다."""

    def __init__(
        self,
        engine: Engine,
        data: bytes,
        options: EngineOptions,
        limits: Limits,
        detection: Detection,
        warnings: tuple[WarningRecord, ...] = (),
        finish: Finish | None = None,
        deliver_canonical: bool = True,
    ) -> None:
        self._limits = limits
        self._warnings = warnings
        self._pages: list[Page] = []
        #: 그림 SHA-256 → (바이트, media type). 엔진이 emit_image로 넘긴 정본 그림이다.
        self.images: dict[str, tuple[bytes, str]] = {}
        self._result: Canonical | None = None
        self._ended = False
        self._finished: Any = _NOT_FINISHED
        self._error: ParseError | None = None
        #: 참이면 엔진이 정본을 다 만들고 finish(출력 단계)에 들어갔다. 그 뒤의 실패는 정본이 아니라 출력 탓이다.
        self.in_output_stage = False
        self._started = False
        run_options = RunOptions(memory_limit_bytes(detection.format), warnings, finish, deliver_canonical)
        self._process, self._reader, self._sender = _start_child(
            _engine_process_main, (engine, data, options, limits, detection, run_options)
        )
        # 호출자가 쪽을 늦게 받아 가는 시간도 처리 시간에 들어간다.
        self._deadline = time.monotonic() + limits.max_seconds + _KILL_GRACE_SECONDS

    def __iter__(self) -> Iterator[Page]:
        index = 0
        while True:
            while index < len(self._pages):
                yield self._pages[index]
                index += 1
            if self._ended:
                return
            self._receive_one()

    def result(self) -> Canonical:
        while not self._ended:
            self._receive_one()
        if self._result is None:
            raise RuntimeError("deliver_canonical=False로 띄운 엔진은 정본을 돌려주지 않는다")
        return self._result

    def finished(self) -> Any:
        """finish가 만든 값을 받는다. finish 없이 띄운 엔진이면 LookupError를 올린다."""
        while self._finished is _NOT_FINISHED and not self._ended:
            self._receive_one()
        if self._finished is _NOT_FINISHED:
            raise LookupError("finish 없이 띄운 엔진이다")
        return self._finished

    def kill(self) -> None:
        """다른 스레드에서 불러도 된다. 막혀 있던 수신은 ENGINE_CRASH로 풀린다."""
        self._process.kill()

    def close(self) -> None:
        self._reader.close()
        if self._process.is_alive():
            self._process.join(timeout=0.1)
        if self._process.is_alive():
            self._process.kill()
        self._process.join(timeout=_JOIN_SECONDS)
        self._sender.join(timeout=_JOIN_SECONDS)

    def _receive_one(self) -> None:
        if self._error is not None:
            raise self._error
        remaining = self._deadline - time.monotonic()
        if remaining <= 0 or not self._reader.poll(remaining):
            self._fail(limit_exceeded_by_time(self._limits))
        try:
            message = self._reader.recv()
        except _CHANNEL_CLOSED:
            self._process.join(timeout=_JOIN_SECONDS)
            self._fail(_crashed(self._process.exitcode, self._started))
        kind = message[0]
        if kind == "started":
            self._started = True
        elif kind == "page":
            self._pages.append(message[1])
        elif kind == "image":
            self.images[message[1]] = (message[2], message[3])
        elif kind == "parsed":
            self.in_output_stage = True
            self._deadline = time.monotonic() + self._limits.max_seconds + _KILL_GRACE_SECONDS
        elif kind == "finished":
            self._finished = message[1]
        elif kind == "finished_bytes":
            try:
                self._finished = self._reader.recv_bytes()
            except _CHANNEL_CLOSED:
                self._process.join(timeout=_JOIN_SECONDS)
                self._fail(_crashed(self._process.exitcode, self._started))
        elif kind == "done":
            canonical: Canonical | None = message[1]
            self._result = None if canonical is None else _completed(canonical, self._pages, self._warnings)
            self._ended = True
            self.close()
        else:
            self._fail(ParseError(ErrorCode(message[1]), message[2]))

    def _fail(self, error: ParseError) -> None:
        self._error = error
        self.close()
        raise error


def _output_process_main(
    task: Callable[..., Any], arguments: tuple[Any, ...], limit_bytes: int, channel: Connection
) -> None:
    _run_and_report(channel, limit_bytes, "출력 생성", lambda: channel.send(("done", task(*arguments))))


class CappedCall:
    """정본에서 출력을 만드는 일 하나를 엔진과 같은 메모리 상한을 건 별도 프로세스에서 돌린다."""

    def __init__(self, task: Callable[..., Any], arguments: tuple[Any, ...], fmt: FormatCode | None) -> None:
        self._limits = limits_for(fmt)
        self._process, self._reader, self._sender = _start_child(
            _output_process_main, (task, arguments, memory_limit_bytes(fmt))
        )
        self._deadline = time.monotonic() + self._limits.max_seconds + _KILL_GRACE_SECONDS

    def result(self) -> Any:
        started = False
        try:
            while True:
                if not self._reader.poll(max(self._deadline - time.monotonic(), 0)):
                    raise limit_exceeded_by_time(self._limits)
                try:
                    message = self._reader.recv()
                except _CHANNEL_CLOSED:
                    self._process.join(timeout=_JOIN_SECONDS)
                    raise _crashed(self._process.exitcode, started) from None
                if message[0] == "started":
                    started = True
                elif message[0] == "done":
                    return message[1]
                else:
                    raise ParseError(ErrorCode(message[1]), message[2])
        finally:
            self.close()

    def kill(self) -> None:
        """다른 스레드에서 불러도 된다. 막혀 있던 수신은 ENGINE_CRASH로 풀린다."""
        self._process.kill()

    def close(self) -> None:
        self._reader.close()
        if self._process.is_alive():
            self._process.join(timeout=0.1)
        if self._process.is_alive():
            self._process.kill()
        self._process.join(timeout=_JOIN_SECONDS)
        self._sender.join(timeout=_JOIN_SECONDS)
