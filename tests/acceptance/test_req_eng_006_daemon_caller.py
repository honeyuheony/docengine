"""REQ-ENG-006: daemon 프로세스와 Pool 작업자 안에서도 엔진 프로세스를 띄우고, 엔진 프로세스는 호출자보다 오래 남지 않는다.

엔진 프로세스는 호출자의 주 모듈을 다시 읽지 않고, 넘기는 자료가 주 모듈의 함수·클래스를 가리킬 때만 읽는다.
"""

import multiprocessing
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root
from test_req_eng_001_engine_interface import canonical_of

from docengine.engines import CappedCall, Engine, EngineContext, EngineOptions, EngineRegistry, Limits, run
from docengine.engines.limits import MEMORY_LIMIT_ENV
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode

HWP = corpus_root() / "oss/rhwp/143E433F503322BD33.hwp"
_SPAWN = multiprocessing.get_context("spawn")
#: daemon 프로세스나 Pool 작업자 하나가 답할 때까지 기다리는 시간. hwp 한 건 변환과 프로세스 시작 둘을 넉넉히 담는다.
_ANSWER_SECONDS = 120
#: 시나리오 스크립트 하나를 기다리는 시간.
_SCENARIO_SECONDS = 60
TINY_LIMITS = Limits(max_expanded_bytes=1 << 30, max_records=10_000_000, max_pages=100_000, max_seconds=1.0)
#: 엔진 프로세스가 살아 있는 동안 심장 박동 파일에 한 바이트를 덧붙이는 간격과 최대 시간.
_BEAT_SECONDS = 0.05
_BEAT_FOR_SECONDS = 60.0
HEARTBEAT_ENV = "DOCENGINE_TEST_HEARTBEAT"


class ExitEngine(Engine):
    name = "exit"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        os._exit(70)


class SleepingEngine(Engine):
    name = "sleeping"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        time.sleep(60)
        return canonical_of(self.name, FormatCode.TXT, ())


def beat(path: str) -> None:
    deadline = time.monotonic() + _BEAT_FOR_SECONDS
    while time.monotonic() < deadline:
        with open(path, "ab") as stream:
            stream.write(b".")
        time.sleep(_BEAT_SECONDS)


class HeartbeatEngine(Engine):
    """심장 박동을 남기는 non-daemon 스레드를 두고 바로 정본을 돌려준다. 프로세스를 끝내 주지 않으면 그 스레드가 프로세스를 붙잡는다."""

    name = "heartbeat"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        threading.Thread(target=beat, args=(os.environ[HEARTBEAT_ENV],)).start()
        return canonical_of(self.name, FormatCode.TXT, ())


class LeavesAGrandchildEngine(Engine):
    """fd를 닫지 않는 하위 프로세스를 남기고 죽는다. 그 프로세스가 결과 통로를 물려받으면 호출자는 EOF를 받지 못한다."""

    name = "leaves-grandchild"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], close_fds=False)
        os._exit(3)


def registry_with(engine: Engine) -> EngineRegistry:
    registry = EngineRegistry()
    registry.register(engine)
    return registry


def allocate(size: int) -> bytes:
    return bytes(size)


def convert_hwp(path: str) -> tuple[int, int]:
    import docparse
    from docengine import api

    document = docparse.build_document(path)
    canonical = api.parse(path)
    return len(document.elements), len(canonical.pages or ())


def error_of(call: Callable[[], object]) -> tuple[str, str]:
    try:
        call()
    except ParseError as error:
        return error.code.value, error.message
    return "finished", ""


def engine_crash() -> tuple[str, str]:
    return error_of(lambda: run(b"x", "a.txt", registry=registry_with(ExitEngine())).result())


def engine_over_time_limit() -> tuple[str, str]:
    options = EngineOptions(limits=TINY_LIMITS)
    return error_of(lambda: run(b"x", "a.txt", options, registry=registry_with(SleepingEngine())).result())


def output_over_memory_limit() -> tuple[str, str]:
    return error_of(lambda: CappedCall(allocate, (1 << 30,), FormatCode.MD).result())


def outcome(task: Callable[..., Any], *arguments: Any) -> tuple[str, Any]:
    try:
        return "ok", task(*arguments)
    except Exception as error:  # noqa: BLE001 - daemon 안에서 난 예외를 부모의 단언에 문구로 넘긴다
        return "error", f"{type(error).__name__}: {error}"


def send_outcome(sender: Any, task: Callable[..., Any], *arguments: Any) -> None:
    sender.send(outcome(task, *arguments))
    sender.close()


def in_daemon_process(task: Callable[..., Any], *arguments: Any) -> tuple[str, Any]:
    receiver, sender = _SPAWN.Pipe(duplex=False)
    process = _SPAWN.Process(target=send_outcome, args=(sender, task, *arguments), daemon=True)
    process.start()
    sender.close()
    try:
        assert receiver.poll(_ANSWER_SECONDS), f"daemon 프로세스가 {_ANSWER_SECONDS}초 안에 답하지 않았다"
        answer: tuple[str, Any] = receiver.recv()
        return answer
    finally:
        receiver.close()
        process.join(timeout=10)
        if process.is_alive():
            process.kill()
            process.join()


def in_pool_worker(task: Callable[..., Any], *arguments: Any) -> tuple[str, Any]:
    with _SPAWN.Pool(1) as pool:
        answer: tuple[str, Any] = pool.apply_async(outcome, (task, *arguments)).get(_ANSWER_SECONDS)
        return answer


DAEMON_CALLERS = [in_daemon_process, in_pool_worker]
CALLER_IDS = ["daemon_process", "pool_worker"]


@pytest.mark.corpus
@pytest.mark.parametrize("caller", DAEMON_CALLERS, ids=CALLER_IDS)
def test_req_eng_006_hwp_converts_inside_a_daemon_caller(caller: Callable[..., tuple[str, Any]]) -> None:
    expected = convert_hwp(str(HWP))
    assert expected[0] > 0 and expected[1] > 0
    assert caller(convert_hwp, str(HWP)) == ("ok", expected)


@pytest.mark.parametrize("caller", DAEMON_CALLERS, ids=CALLER_IDS)
def test_req_eng_006_engine_crash_inside_a_daemon_caller(caller: Callable[..., tuple[str, Any]]) -> None:
    assert caller(engine_crash) == ("ok", (ErrorCode.ENGINE_CRASH.value, "엔진 프로세스가 종료 코드 70로 끝났다"))


@pytest.mark.parametrize("caller", DAEMON_CALLERS, ids=CALLER_IDS)
def test_req_eng_006_time_limit_inside_a_daemon_caller(caller: Callable[..., tuple[str, Any]]) -> None:
    status, answer = caller(engine_over_time_limit)
    assert (status, answer[0]) == ("ok", ErrorCode.LIMIT_EXCEEDED.value), answer


@pytest.mark.parametrize("caller", DAEMON_CALLERS, ids=CALLER_IDS)
def test_req_eng_006_memory_limit_inside_a_daemon_caller(
    caller: Callable[..., tuple[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "512")
    status, answer = caller(output_over_memory_limit)
    assert (status, answer[0]) == ("ok", ErrorCode.LIMIT_EXCEEDED.value), answer
    assert "512MiB" in answer[1]


def test_req_eng_006_engine_crash_is_reported_while_a_grandchild_lives_on() -> None:
    started = time.monotonic()
    with pytest.raises(ParseError) as caught:
        run(b"x", "a.txt", registry=registry_with(LeavesAGrandchildEngine())).result()
    assert (caught.value.code, caught.value.message) == (ErrorCode.ENGINE_CRASH, "엔진 프로세스가 종료 코드 3로 끝났다")
    assert time.monotonic() - started < 10


def heartbeat_stops(path: Path, within_seconds: float) -> bool:
    """심장 박동 파일이 박동 간격의 열 배 동안 자라지 않으면 엔진 프로세스가 끝났다고 본다."""
    deadline = time.monotonic() + within_seconds
    while time.monotonic() < deadline:
        before = path.stat().st_size
        time.sleep(_BEAT_SECONDS * 10)
        if path.stat().st_size == before:
            return True
    return False


def test_req_eng_006_engine_process_ends_after_the_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    heartbeat = tmp_path / "heartbeat"
    monkeypatch.setenv(HEARTBEAT_ENV, str(heartbeat))
    run(b"x", "a.txt", registry=registry_with(HeartbeatEngine())).result()
    assert heartbeat_stops(heartbeat, 10), "호출이 끝난 뒤에도 엔진 프로세스가 남아 있다"


_ENGINE_WITH_HEARTBEAT = """
import os
import time
from docengine.engines import Engine
from docengine.model import FormatCode


class HeartbeatEngine(Engine):
    name = "heartbeat"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data, options, ctx):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            with open(os.environ["DOCENGINE_TEST_HEARTBEAT"], "ab") as stream:
                stream.write(b".")
            time.sleep(0.05)
"""
_CALLER_OF_SLOW_ENGINE = """
from heartbeat_engine import HeartbeatEngine
from docengine.engines import EngineRegistry, run

if __name__ == "__main__":
    registry = EngineRegistry()
    registry.register(HeartbeatEngine())
    run(b"x", "a.txt", registry=registry).result()
"""


def scenario_environment(tmp_path: Path, **extra: str) -> dict[str, str]:
    paths = [str(tmp_path), os.environ.get("PYTHONPATH")]
    return {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, paths)), **extra}


def wait_for(condition: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def test_req_eng_006_engine_process_ends_when_its_caller_is_killed(tmp_path: Path) -> None:
    (tmp_path / "heartbeat_engine.py").write_text(_ENGINE_WITH_HEARTBEAT, encoding="utf-8")
    (tmp_path / "caller.py").write_text(_CALLER_OF_SLOW_ENGINE, encoding="utf-8")
    heartbeat = tmp_path / "heartbeat"
    caller = subprocess.Popen(
        [sys.executable, str(tmp_path / "caller.py")], cwd=tmp_path,
        env=scenario_environment(tmp_path, **{HEARTBEAT_ENV: str(heartbeat)}),
    )  # fmt: skip
    try:
        assert wait_for(heartbeat.is_file, _SCENARIO_SECONDS), "엔진 프로세스가 시작하지 않았다"
        caller.kill()
        caller.wait(timeout=_SCENARIO_SECONDS)
        assert heartbeat_stops(heartbeat, 10), "호출자가 죽은 뒤 10초가 지나도 엔진 프로세스가 남아 있다"
    finally:
        if caller.poll() is None:
            caller.kill()
            caller.wait()


#: 주 모듈이 실행될 때마다 __name__을 기록하고, 인자로 받은 파일을 txt 문서로 읽는다.
_MAIN_COUNTS_ITS_IMPORTS = """
import sys

with open(sys.argv[1], "a", encoding="utf-8") as log:
    log.write(__name__ + "\\n")

if __name__ == "__main__":
    from docengine.engines import run

    with open(sys.argv[2], "rb") as document:
        run(document.read(), "a.txt").result()
"""
#: 주 모듈 이름과 같은 글자가 든 문서. 주 모듈의 함수·클래스는 가리키지 않는다.
TEXT_NAMING_MAIN = b"if __name__ == '__main__': __mp_main__"
_MAIN_PASSES_ITS_OWN_FUNCTION = """
from docengine.engines import CappedCall


def doubled(value):
    return value * 2


if __name__ == "__main__":
    print(CappedCall(doubled, (21,), None).result())
"""
#: __main__ 보호 없이 주 모듈의 함수를 넘긴다. 엔진 프로세스가 주 모듈을 다시 읽다 엔진을 또 띄우려 해 시작하지 못한다.
_UNGUARDED_MAIN_PASSES_ITS_OWN_FUNCTION = """
import sys
from docengine.engines import CappedCall
from docengine.errors import ParseError


def measured(value):
    return len(value)


try:
    print(CappedCall(measured, (b"x" * int(sys.argv[1]),), None).result())
except ParseError as error:
    print(error.code.value)
    print(error.message)
"""


#: __main__ 보호 없이, 주 모듈 이름과 같은 글자가 든 문서를 읽는다. 주 모듈의 함수·클래스는 넘기지 않는다.
_UNGUARDED_MAIN_READS_TEXT_NAMING_MAIN = """
from docengine.engines import run
from docengine.errors import ParseError

try:
    run(b"if __name__ == '__main__': __mp_main__", "a.txt").result()
    print("finished")
except ParseError as error:
    print(error.code.value)
    print(error.message)
"""


#: 주 모듈의 싱글턴을 넘긴다. __reduce__가 문자열을 돌려주면 pickle은 그 객체를 주 모듈의 전역 이름으로 저장한다.
_MAIN_PASSES_ITS_SINGLETON = """
from docengine.engines import CappedCall


class Singleton:
    def __reduce__(self):
        return "SINGLETON"


SINGLETON = Singleton()

if __name__ == "__main__":
    print(CappedCall(bool, (SINGLETON,), None).result())
"""
#: __main__ 보호 없이, 다른 모듈에 속한 내장 메서드를 넘긴다. pickle은 이를 getattr로 저장하므로 주 모듈을 가리키지 않는다.
_UNGUARDED_MAIN_PASSES_BUILTIN_METHOD = """
import datetime
import sys
from docengine.engines import CappedCall

TASKS = {"bytes.fromhex": (bytes.fromhex, ("2a",)), "datetime.now": (datetime.datetime.now, ())}
task, arguments = TASKS[sys.argv[1]]
print(type(CappedCall(task, arguments, None).result()).__name__)
"""


def run_script(
    tmp_path: Path, script: str, *arguments: str, from_stdin: bool = False
) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "scenario.py"
    path.write_text(script, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-" if from_stdin else str(path), *arguments], input=script if from_stdin else None,
        cwd=tmp_path, env=scenario_environment(tmp_path), capture_output=True, text=True,
        timeout=_SCENARIO_SECONDS, check=False,
    )  # fmt: skip


@pytest.mark.parametrize("document", [b"hello", TEXT_NAMING_MAIN], ids=["plain_text", "text_naming_main"])
def test_req_eng_006_engine_process_does_not_reload_the_callers_main_module(tmp_path: Path, document: bytes) -> None:
    log = tmp_path / "imports.log"
    (tmp_path / "a.txt").write_bytes(document)
    done = run_script(tmp_path, _MAIN_COUNTS_ITS_IMPORTS, str(log), str(tmp_path / "a.txt"))
    assert done.returncode == 0, done.stderr[-2000:]
    assert log.read_text(encoding="utf-8").splitlines() == ["__main__"]


def test_req_eng_006_function_from_the_callers_main_module_runs_in_the_engine_process(tmp_path: Path) -> None:
    done = run_script(tmp_path, _MAIN_PASSES_ITS_OWN_FUNCTION)
    assert done.stdout.splitlines() == ["42"], done.stderr[-2000:]


#: 리눅스 파이프 버퍼(64KiB)보다 큰 입력. 자식이 시작하지 못해도 부모가 입력을 쓰다 멈추지 않아야 한다.
_LARGE_INPUT_BYTES = 256 << 10


@pytest.mark.parametrize("input_bytes", [1 << 10, _LARGE_INPUT_BYTES], ids=["small_input", "large_input"])
def test_req_eng_006_unguarded_main_passing_its_own_function_explains_start_failure(
    tmp_path: Path, input_bytes: int
) -> None:
    lines = run_script(tmp_path, _UNGUARDED_MAIN_PASSES_ITS_OWN_FUNCTION, str(input_bytes)).stdout.splitlines()
    assert lines[0] == ErrorCode.ENGINE_CRASH.value, lines
    assert "시작하지 못하고" in lines[1] and 'if __name__ == "__main__":' in lines[1], lines


@pytest.mark.parametrize("from_stdin", [False, True], ids=["script_file", "stdin_script"])
def test_req_eng_006_unguarded_script_reading_text_naming_main_finishes(tmp_path: Path, from_stdin: bool) -> None:
    lines = run_script(tmp_path, _UNGUARDED_MAIN_READS_TEXT_NAMING_MAIN, from_stdin=from_stdin).stdout.splitlines()
    assert lines == ["finished"]


def test_req_eng_006_singleton_from_the_callers_main_module_reaches_the_engine_process(tmp_path: Path) -> None:
    done = run_script(tmp_path, _MAIN_PASSES_ITS_SINGLETON)
    assert done.stdout.splitlines() == ["True"], done.stderr[-2000:]


@pytest.mark.parametrize(("method", "result_type"), [("bytes.fromhex", "bytes"), ("datetime.now", "datetime")])
def test_req_eng_006_unguarded_script_passing_a_builtin_method_finishes(
    tmp_path: Path, method: str, result_type: str
) -> None:
    done = run_script(tmp_path, _UNGUARDED_MAIN_PASSES_BUILTIN_METHOD, method)
    assert done.stdout.splitlines() == [result_type], done.stderr[-2000:]
