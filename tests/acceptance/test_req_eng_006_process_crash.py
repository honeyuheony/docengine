"""REQ-ENG-006: 엔진은 별도 프로세스에서 돌고, 그 프로세스가 죽으면 호출한 프로세스는 ENGINE_CRASH를 받고 계속 동작한다."""

import os
import signal
import subprocess
import sys
from pathlib import Path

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


# 아래 시나리오는 고치기 전 코드에서 부모가 끝나지 않으므로 하위 프로세스로 돌리고 이 시간 안에 끝나는지 본다.
_SCENARIO_SECONDS = 30
#: 리눅스 파이프 버퍼(64KiB)보다 큰 입력. 이보다 작으면 자식이 죽어도 부모의 쓰기가 버퍼에 들어가 끝난다.
_LARGE_INPUT_BYTES = 256 << 10
_REPORT_ENGINE_ERROR = """
import sys
import time
from docengine.engines import EngineOptions, Limits, run
from docengine.errors import ParseError
started = time.monotonic()
try:
    run(b"x" * int(sys.argv[1]), "a.txt", EngineOptions(limits=LIMITS)).result()
    print("finished")
except ParseError as error:
    print(error.code.value)
    print(error.message)
print(round(time.monotonic() - started, 1))
"""
#: __main__ 보호가 없다. 엔진 프로세스는 주 모듈을 다시 읽지 않으므로 끝까지 돈다.
_UNGUARDED = "LIMITS = None\n" + _REPORT_ENGINE_ERROR
#: 스크립트가 시작한 뒤에 정하는 환경 변수라 엔진 프로세스만 물려받는다. 엔진 프로세스는 시작할 때(sitecustomize) 잠들어 입력을 받아 가지 않는다.
_CHILD_STALLS_BEFORE_INPUT = (
    "import os\n"
    "os.environ['DOCENGINE_TEST_STALL_SECONDS'] = '60'\n"
    "from docengine.engines import Limits\n"
    "LIMITS = Limits(max_expanded_bytes=1 << 30, max_records=10_000_000, max_pages=100_000, max_seconds=2.0)\n"
) + _REPORT_ENGINE_ERROR
#: 시나리오 폴더를 PYTHONPATH에 두므로 그 아래 모든 파이썬 프로세스가 시작할 때 이 모듈을 읽는다.
_STALL_WHEN_ASKED = """
import os
import time

if os.environ.get("DOCENGINE_TEST_STALL_SECONDS"):
    time.sleep(float(os.environ["DOCENGINE_TEST_STALL_SECONDS"]))
"""
_DIES_WHEN_UNPICKLED = """
import os


class DiesWhenUnpickled:
    def __reduce__(self):
        return (os._exit, (9,))
"""
#: 자식이 입력을 받는 도중 죽는다. 보호가 있는 정상 스크립트다.
_CHILD_DIES_WHILE_TAKING_INPUT = """
import sys
from dies_when_unpickled import DiesWhenUnpickled
from docengine.engines import CappedCall
from docengine.errors import ParseError

if __name__ == "__main__":
    try:
        CappedCall(len, (DiesWhenUnpickled(), b"x" * int(sys.argv[1])), None).result()
        print("finished")
    except ParseError as error:
        print(error.code.value)
        print(error.message)
"""


def run_scenario(tmp_path: Path, script: str, input_bytes: int, from_stdin: bool = False) -> list[str]:
    (tmp_path / "dies_when_unpickled.py").write_text(_DIES_WHEN_UNPICKLED, encoding="utf-8")
    (tmp_path / "sitecustomize.py").write_text(_STALL_WHEN_ASKED, encoding="utf-8")
    script_path = tmp_path / "scenario.py"
    script_path.write_text(script, encoding="utf-8")
    command = [sys.executable, "-" if from_stdin else str(script_path), str(input_bytes)]
    try:
        done = subprocess.run(
            command,
            input=script if from_stdin else None,
            capture_output=True,
            text=True,
            cwd=tmp_path,
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join(filter(None, [str(tmp_path), os.environ.get("PYTHONPATH")])),
            },
            timeout=_SCENARIO_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return [f"부모가 {_SCENARIO_SECONDS}초 안에 끝나지 않았다"]
    return done.stdout.splitlines() or [done.stderr[-2000:]]


def test_req_eng_006_unguarded_script_small_input_finishes(tmp_path: Path) -> None:
    assert run_scenario(tmp_path, _UNGUARDED, 1 << 10)[0] == "finished"


def test_req_eng_006_unguarded_script_large_input_finishes(tmp_path: Path) -> None:
    assert run_scenario(tmp_path, _UNGUARDED, _LARGE_INPUT_BYTES)[0] == "finished"


def test_req_eng_006_stdin_script_large_input_finishes(tmp_path: Path) -> None:
    assert run_scenario(tmp_path, _UNGUARDED, _LARGE_INPUT_BYTES, from_stdin=True)[0] == "finished"


def test_req_eng_006_child_dying_while_taking_large_input_is_engine_crash(tmp_path: Path) -> None:
    lines = run_scenario(tmp_path, _CHILD_DIES_WHILE_TAKING_INPUT, _LARGE_INPUT_BYTES)
    assert lines == [ErrorCode.ENGINE_CRASH.value, "엔진 프로세스가 종료 코드 9로 끝났다"]


def test_req_eng_006_time_limit_holds_while_child_does_not_take_input(tmp_path: Path) -> None:
    lines = run_scenario(tmp_path, _CHILD_STALLS_BEFORE_INPUT, _LARGE_INPUT_BYTES)
    assert lines[0] == ErrorCode.LIMIT_EXCEEDED.value, lines
    assert float(lines[2]) < 2.0 + 5.0, lines
