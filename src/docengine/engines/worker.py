"""형식 엔진을 별도 프로세스에서 돌리고 쪽을 받는 순서대로 내보낸다(REQ-ENG-006·007).

엔진 프로세스가 죽으면 ENGINE_CRASH, 처리 시간 상한을 넘기면 프로세스를 끝내고 LIMIT_EXCEEDED를 올린다.
"""

import multiprocessing
import time
from collections.abc import Iterator
from dataclasses import replace
from multiprocessing.connection import Connection

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.detect import Detection
from docengine.engines.limits import LimitGuard, Limits, limit_exceeded_by_time
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, Page, WarningRecord

# fork는 스레드가 있는 호출자(변환 서버)에서 잠금을 물려받아 멈출 수 있어 spawn을 쓴다.
_CONTEXT = multiprocessing.get_context("spawn")
#: 엔진 안의 감시기가 LIMIT_EXCEEDED를 먼저 보고할 수 있게 강제 종료를 미루는 시간.
_KILL_GRACE_SECONDS = 1.0
_JOIN_SECONDS = 5.0


def _engine_process_main(
    engine: Engine, data: bytes, options: EngineOptions, limits: Limits, detection: Detection, channel: Connection
) -> None:
    ctx = EngineContext(
        detection,
        LimitGuard(limits),
        lambda page: channel.send(("page", page)),
        lambda ref, image, media_type: channel.send(("image", ref, image, media_type)),
    )
    try:
        canonical = engine.parse(data, options, ctx)
        if ctx.guard.pages == 0:
            for page in canonical.pages or ():
                ctx.emit_page(page)
        # 내보낸 쪽은 통로로 이미 보냈다. 빈 튜플과 None은 쪽 없는 흐름 형식과 격자 형식을 가르므로 그대로 넘긴다.
        channel.send(("done", replace(canonical, pages=None) if canonical.pages else canonical))
    except ParseError as error:
        channel.send(("error", error.code.value, error.message))
    except Exception as error:  # noqa: BLE001 - 엔진 버그도 호출자에게는 ENGINE_CRASH로 알리고 프로세스를 정상 종료한다
        message = f"엔진 {engine.name}이 처리하지 않은 예외로 멈췄다: {type(error).__name__}: {error}"
        channel.send(("error", ErrorCode.ENGINE_CRASH.value, message))
    finally:
        channel.close()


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
    ) -> None:
        self._limits = limits
        self._warnings = warnings
        self._pages: list[Page] = []
        #: 그림 SHA-256 → (바이트, media type). 엔진이 emit_image로 넘긴 정본 그림이다.
        self.images: dict[str, tuple[bytes, str]] = {}
        self._result: Canonical | None = None
        self._error: ParseError | None = None
        self._reader, writer = _CONTEXT.Pipe(duplex=False)
        self._process = _CONTEXT.Process(
            target=_engine_process_main, args=(engine, data, options, limits, detection, writer), daemon=True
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
            if self._result is not None:
                return
            self._receive_one()

    def result(self) -> Canonical:
        while self._result is None:
            self._receive_one()
        return self._result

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
            exit_code = self._process.exitcode
            self._fail(ParseError(ErrorCode.ENGINE_CRASH, f"엔진 프로세스가 종료 코드 {exit_code}로 끝났다"))
        kind = message[0]
        if kind == "page":
            self._pages.append(message[1])
        elif kind == "image":
            self.images[message[1]] = (message[2], message[3])
        elif kind == "done":
            canonical: Canonical = message[1]
            self._result = replace(
                canonical,
                pages=tuple(self._pages) if self._pages else canonical.pages,
                warnings=self._warnings + canonical.warnings,
            )
            self.close()
        else:
            self._fail(ParseError(ErrorCode(message[1]), message[2]))

    def _fail(self, error: ParseError) -> None:
        self._error = error
        self.close()
        raise error
