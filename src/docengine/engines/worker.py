"""형식 엔진과 출력 생성을 메모리 상한을 건 별도 프로세스에서 돌린다(REQ-ENG-004·006·007).

엔진 프로세스가 죽으면 ENGINE_CRASH, 처리 시간이나 메모리 상한을 넘기면 LIMIT_EXCEEDED를 올린다.
"""

import multiprocessing
import os
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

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

# fork는 스레드가 있는 호출자(변환 서버)에서 잠금을 물려받아 멈출 수 있어 spawn을 쓴다.
_CONTEXT = multiprocessing.get_context("spawn")
#: 엔진 안의 감시기가 LIMIT_EXCEEDED를 먼저 보고할 수 있게 강제 종료를 미루는 시간.
_KILL_GRACE_SECONDS = 1.0
_JOIN_SECONDS = 5.0


#: 측정함(2026-11-27): 엔진을 부르기 직전 spawn 자식의 주소 공간은 81MiB다. 주 모듈이 pymupdf를 import하면 3,100MiB로 시작한다.
_USUAL_START_BYTES = 128 << 20


def _address_space_bytes() -> int:
    for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
        if line.startswith("VmSize:"):
            return int(line.split()[1]) * 1024
    raise RuntimeError("/proc/self/status에 VmSize가 없다")


#: OpenBLAS(numpy)가 스레드 수를 읽는 환경 변수. 앞의 것이 우선한다. 하나라도 있으면 운영자가 정한 값으로 보고 OPENBLAS_NUM_THREADS를 따로 정하지 않는다.
_BLAS_THREAD_ENVS = ("OPENBLAS_NUM_THREADS", "GOTO_NUM_THREADS", "OMP_NUM_THREADS")


def _limit_blas_threads() -> None:
    """상한을 건 뒤 numpy를 처음 import할 때 OpenBLAS가 코어 수만큼 버퍼를 잡지 않게 한 스레드로 둔다."""
    # 측정함(2026-11-27): import numpy만으로 주소 공간이 1·6·12코어에서 119·319·559MiB다. 이미 import했으면 그 몫은 상한에 더해진다.
    if "numpy" not in sys.modules and not any(name in os.environ for name in _BLAS_THREAD_ENVS):
        os.environ["OPENBLAS_NUM_THREADS"] = "1"


def _cap_address_space(limit_bytes: int) -> None:
    """이 프로세스와 이 프로세스가 띄우는 프로그램(LibreOffice 등)의 주소 공간을 묶는다. 리눅스에서만 지켜진다."""
    if not sys.platform.startswith("linux"):
        # macOS는 RLIMIT_AS를 지키지 않고 Windows에는 없다. 그 운영체제에서는 컨테이너 메모리 상한에 맡긴다.
        return
    import resource

    # 호출자의 주 모듈을 spawn이 다시 import하며 미리 잡힌 주소 공간은 변환이 쓰는 몫이 아니므로 상한에 더한다.
    limit_bytes += max(_address_space_bytes() - _USUAL_START_BYTES, 0)
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        # 바깥에서 더 낮게 건 상한(ulimit -v)은 올릴 수 없으므로 그 값을 따른다.
        limit_bytes = min(limit_bytes, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))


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


def _crashed(exit_code: int | None) -> ParseError:
    return ParseError(ErrorCode.ENGINE_CRASH, f"엔진 프로세스가 종료 코드 {exit_code}로 끝났다")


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
        self._reader, writer = _CONTEXT.Pipe(duplex=False)
        run_options = RunOptions(memory_limit_bytes(detection.format), warnings, finish, deliver_canonical)
        self._process = _CONTEXT.Process(
            target=_engine_process_main,
            args=(engine, data, options, limits, detection, run_options, writer),
            daemon=True,
        )
        self._process.start()
        writer.close()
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

    def _receive_one(self) -> None:
        if self._error is not None:
            raise self._error
        remaining = self._deadline - time.monotonic()
        if remaining <= 0 or not self._reader.poll(remaining):
            self._fail(limit_exceeded_by_time(self._limits))
        try:
            message = self._reader.recv()
        except EOFError:
            self._process.join(timeout=_JOIN_SECONDS)
            self._fail(_crashed(self._process.exitcode))
        kind = message[0]
        if kind == "page":
            self._pages.append(message[1])
        elif kind == "image":
            self.images[message[1]] = (message[2], message[3])
        elif kind == "parsed":
            self.in_output_stage = True
            self._deadline = time.monotonic() + self._limits.max_seconds + _KILL_GRACE_SECONDS
        elif kind == "finished":
            self._finished = message[1]
        elif kind == "finished_bytes":
            self._finished = self._reader.recv_bytes()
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
        self._reader, writer = _CONTEXT.Pipe(duplex=False)
        self._process = _CONTEXT.Process(
            target=_output_process_main, args=(task, arguments, memory_limit_bytes(fmt), writer), daemon=True
        )
        self._process.start()
        writer.close()
        self._deadline = time.monotonic() + self._limits.max_seconds + _KILL_GRACE_SECONDS

    def result(self) -> Any:
        try:
            if not self._reader.poll(max(self._deadline - time.monotonic(), 0)):
                raise limit_exceeded_by_time(self._limits)
            try:
                message = self._reader.recv()
            except EOFError:
                self._process.join(timeout=_JOIN_SECONDS)
                raise _crashed(self._process.exitcode) from None
            if message[0] == "done":
                return message[1]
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
