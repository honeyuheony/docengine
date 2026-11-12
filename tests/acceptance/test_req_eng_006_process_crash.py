"""REQ-ENG-006: 엔진은 별도 프로세스에서 돌고, 그 프로세스가 죽으면 호출한 프로세스는 ENGINE_CRASH를 받고 계속 동작한다."""

import os
import signal

import pytest
from test_req_eng_001_engine_interface import PDF_BYTES, FakePdfEngine, blank_page, canonical_of

from docengine.engines import Engine, EngineContext, EngineOptions, EngineRegistry, run
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode


class ExitEngine(Engine):
    name = "exit"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        os._exit(70)


class SigkillEngine(Engine):
    name = "sigkill"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        os.kill(os.getpid(), signal.SIGKILL)
        raise AssertionError("SIGKILL 뒤에는 도달하지 않는다")


class CrashAfterFirstPageEngine(Engine):
    name = "crash-after-page"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.emit_page(blank_page(1))
        os._exit(1)


class PidEngine(Engine):
    name = "pid"
    version = str(os.getpid())
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        return canonical_of(str(os.getpid()), FormatCode.PDF)


class RaisingEngine(Engine):
    name = "raising"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        raise ZeroDivisionError("엔진 안의 버그")


class CorruptEngine(Engine):
    name = "corrupt"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        raise ParseError(ErrorCode.CORRUPT, "xref 표가 망가졌다")


def registry_with(engine: Engine) -> EngineRegistry:
    registry = EngineRegistry()
    registry.register(engine)
    return registry


def crash_error(engine: Engine) -> ParseError:
    with pytest.raises(ParseError) as info:
        run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(engine)).result()
    return info.value


def test_req_eng_006_os_exit_becomes_engine_crash() -> None:
    error = crash_error(ExitEngine())
    assert error.code is ErrorCode.ENGINE_CRASH
    assert "70" in error.message


def test_req_eng_006_sigkill_becomes_engine_crash() -> None:
    error = crash_error(SigkillEngine())
    assert error.code is ErrorCode.ENGINE_CRASH
    assert str(-signal.SIGKILL) in error.message


def test_req_eng_006_caller_keeps_working_after_crash() -> None:
    assert crash_error(ExitEngine()).code is ErrorCode.ENGINE_CRASH
    result = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(FakePdfEngine(page_count=2))).result()
    assert result.pages is not None and [p.page for p in result.pages] == [1, 2]


def test_req_eng_006_pages_before_crash_are_delivered_then_crash() -> None:
    stream = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(CrashAfterFirstPageEngine()))
    received: list[int] = []
    with pytest.raises(ParseError) as info:
        for page in stream:
            received.append(page.page)
    assert received == [1]
    assert info.value.code is ErrorCode.ENGINE_CRASH


def test_req_eng_006_engine_runs_in_another_process() -> None:
    result = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry_with(PidEngine())).result()
    engine_pid = int(result.engine_log.engines[0].name)
    assert engine_pid != os.getpid()


def test_req_eng_006_unexpected_engine_exception_is_engine_crash() -> None:
    error = crash_error(RaisingEngine())
    assert error.code is ErrorCode.ENGINE_CRASH
    assert "ZeroDivisionError" in error.message


def test_req_eng_006_parse_error_from_engine_keeps_its_code() -> None:
    error = crash_error(CorruptEngine())
    assert error.code is ErrorCode.CORRUPT
    assert error.message == "xref 표가 망가졌다"
