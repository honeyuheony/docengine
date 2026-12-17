"""REQ-NFR-004·REQ-ENG-004: 문서마다 새 엔진 프로세스가 새 주소 공간 상한 아래에서 돌고, 앞 문서의 상태가 뒤 문서에 남지 않는다.

리눅스에서는 엔진 자식을 import만 끝낸 템플릿 프로세스에서 fork한다. DOCENGINE_CHILD_TEMPLATE=0이면 문서마다 새 인터프리터를 띄운다.
템플릿과 /proc을 직접 보는 시험이라 리눅스에서 돈다.
"""

import multiprocessing
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import docengine
import docengine.engines.base
from docengine.engines import CappedCall, worker
from docengine.engines.limits import MEMORY_LIMIT_ENV, memory_limit_bytes
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode

MIB = 1 << 20
#: 템플릿이 import를 마치고 자식을 fork할 때까지 기다리는 시간. 측정함(2026-12-17): import 약 0.2초.
TEMPLATE_READY_SECONDS = 60.0
#: 엔진 프로세스가 시작할 때 미리 잡는 주소 공간 몫(worker._USUAL_START_BYTES)과 감시 스레드 몫을 넘지 않는 여유.
HEADROOM_TOLERANCE = 16 * MIB
_SPAWN = multiprocessing.get_context("spawn")


def parent_of_engine_process() -> int:
    return os.getppid()


def pid_and_parent() -> tuple[int, int]:
    return os.getpid(), os.getppid()


def leave_a_module_global() -> object:
    seen = getattr(docengine.engines.base, "_left_by_previous_document", None)
    docengine.engines.base._left_by_previous_document = "previous document"  # type: ignore[attr-defined]
    return seen


def headroom_after_allocating(size: int) -> int:
    """size바이트를 잡았다 놓은 뒤 주소 공간 상한까지 남은 바이트."""
    import resource

    held = bytearray(size)
    del held
    soft, _ = resource.getrlimit(resource.RLIMIT_AS)
    return soft - worker._address_space_bytes()


def allocate(size: int) -> int:
    return len(bytes(size))


def docengine_location() -> str:
    return docengine.__file__


def wait_until(condition: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def template_is_serving() -> bool:
    return bool(CappedCall(parent_of_engine_process, (), None).result() != os.getpid())


@pytest.fixture(params=["template", "new_interpreter"])
def child_path(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    if request.param == "new_interpreter":
        monkeypatch.setenv(worker.CHILD_TEMPLATE_ENV, "0")
    else:
        monkeypatch.delenv(worker.CHILD_TEMPLATE_ENV, raising=False)
        assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    yield request.param


def test_req_nfr_004_documents_run_in_children_forked_from_one_template_that_is_not_the_caller(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(worker.CHILD_TEMPLATE_ENV, raising=False)
    assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    first = CappedCall(pid_and_parent, (), None).result()
    second = CappedCall(pid_and_parent, (), None).result()
    assert first[0] != second[0]
    assert first[1] == second[1] != os.getpid()


def test_req_nfr_004_children_have_the_caller_as_parent_when_the_template_is_turned_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(worker.CHILD_TEMPLATE_ENV, "0")
    assert [CappedCall(parent_of_engine_process, (), None).result() for _ in range(3)] == [os.getpid()] * 3


def test_req_nfr_004_consecutive_documents_run_in_different_processes(child_path: str) -> None:
    first = CappedCall(pid_and_parent, (), None).result()
    second = CappedCall(pid_and_parent, (), None).result()
    assert first[0] != second[0] and os.getpid() not in (first[0], second[0])


def test_req_nfr_004_module_global_set_by_a_document_is_not_seen_by_the_next(child_path: str) -> None:
    assert CappedCall(leave_a_module_global, (), None).result() is None
    assert CappedCall(leave_a_module_global, (), None).result() is None


def test_req_eng_004_each_document_gets_a_fresh_address_space_limit(
    child_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "1024")
    if child_path == "template":
        assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    limit = memory_limit_bytes(FormatCode.MD)
    after_small = CappedCall(headroom_after_allocating, (1 * MIB,), FormatCode.MD).result()
    after_large = CappedCall(headroom_after_allocating, (600 * MIB,), FormatCode.MD).result()
    next_small = CappedCall(headroom_after_allocating, (1 * MIB,), FormatCode.MD).result()
    assert limit == 1024 * MIB
    assert limit - 256 * MIB < after_small <= limit, after_small >> 20
    assert abs(next_small - after_small) < HEADROOM_TOLERANCE, (after_small >> 20, after_large >> 20, next_small >> 20)


def test_req_eng_004_document_over_the_limit_ends_alone_and_the_next_document_finishes(
    child_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "512")
    if child_path == "template":
        assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    with pytest.raises(ParseError) as caught:
        CappedCall(allocate, (1 << 30,), FormatCode.MD).result()
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED
    assert CappedCall(allocate, (1 * MIB,), FormatCode.MD).result() == 1 * MIB


def test_req_nfr_004_engine_process_imports_docengine_from_the_callers_location(child_path: str) -> None:
    assert CappedCall(docengine_location, (), None).result() == docengine.__file__


def pipe_inodes(pid: int) -> set[int]:
    inodes = set()
    for entry in Path(f"/proc/{pid}/fd").iterdir():
        try:
            target = os.readlink(entry)
        except FileNotFoundError:
            continue
        if target.startswith("pipe:["):
            inodes.add(int(target[len("pipe:[") : -1]))
    return inodes


def wait_for_file(path: str) -> int:
    deadline = time.monotonic() + 60
    while not os.path.exists(path) and time.monotonic() < deadline:
        time.sleep(0.02)
    return os.getpid()


def test_req_nfr_004_template_holds_no_pipe_that_carries_the_document(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(worker.CHILD_TEMPLATE_ENV, raising=False)
    assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    release = tmp_path / "release"
    call = CappedCall(wait_for_file, (str(release),), None)
    try:
        template_pid = _template_pid_of(call)
        sentinel_inode = os.fstat(call._process._sentinel).st_ino  # type: ignore[attr-defined]
        result_inode = os.fstat(call._reader.fileno()).st_ino
        held = pipe_inodes(template_pid)
        assert held == {sentinel_inode}, (held, sentinel_inode, result_inode)
    finally:
        release.write_bytes(b"")
    assert call.result() != os.getpid()


def _template_pid_of(call: CappedCall) -> int:
    pid = call._process.pid
    assert pid is not None
    return int(Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[1])


#: 문서 두 건을 처리해 템플릿을 띄우고, 템플릿 pid를 적은 뒤 기다린다. 시험이 이 호출자를 SIGKILL로 끝낸다.
_CALLER_THAT_WAITS = """
import os
import sys
import time
from docengine.engines import CappedCall, worker


def parent():
    return os.getppid()


if __name__ == "__main__":
    deadline = time.monotonic() + 60
    while CappedCall(parent, (), None).result() == os.getpid() and time.monotonic() < deadline:
        time.sleep(0.05)
    template = CappedCall(parent, (), None).result()
    with open(sys.argv[1], "w", encoding="ascii") as out:
        out.write(str(template))
    time.sleep(120)
"""


def process_is_gone(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
    except FileNotFoundError:
        return True
    return state == "X"


def start_caller_with_template(tmp_path: Path) -> tuple[subprocess.Popen[bytes], int]:
    script = tmp_path / "caller.py"
    script.write_text(_CALLER_THAT_WAITS, encoding="utf-8")
    pid_file = tmp_path / "template.pid"
    caller = subprocess.Popen(
        [sys.executable, str(script), str(pid_file)], cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )  # fmt: skip
    if not wait_until(lambda: pid_file.exists() and pid_file.read_text() != "", 90):
        caller.kill()
        caller.wait()
        raise AssertionError("템플릿 pid를 받지 못했다")
    return caller, int(pid_file.read_text())


def test_req_nfr_004_template_ends_when_its_caller_is_killed(tmp_path: Path) -> None:
    caller, template_pid = start_caller_with_template(tmp_path)
    try:
        assert template_pid != caller.pid and not process_is_gone(template_pid)
        caller.send_signal(signal.SIGKILL)
        caller.wait(timeout=30)
        assert wait_until(lambda: process_is_gone(template_pid), 10), "호출자가 죽은 뒤 템플릿이 남아 있다"
    finally:
        if caller.poll() is None:
            caller.kill()
            caller.wait()


def test_req_nfr_004_stopped_template_ends_when_its_caller_is_killed(tmp_path: Path) -> None:
    caller, template_pid = start_caller_with_template(tmp_path)
    try:
        # 멈춘 템플릿은 제어 통로가 끊겨도 읽지 못하므로, 부모가 죽을 때 커널이 보내는 신호로만 끝난다.
        os.kill(template_pid, signal.SIGSTOP)
        caller.send_signal(signal.SIGKILL)
        caller.wait(timeout=30)
        assert wait_until(lambda: process_is_gone(template_pid), 10), "멈춘 템플릿이 호출자가 죽은 뒤에도 남아 있다"
    finally:
        if caller.poll() is None:
            caller.kill()
            caller.wait()
        if not process_is_gone(template_pid):
            os.kill(template_pid, signal.SIGKILL)


def template_pid_in_this_process() -> int:
    assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    return int(CappedCall(parent_of_engine_process, (), None).result())


def test_req_nfr_004_template_ends_with_the_daemon_pool_worker_that_started_it() -> None:
    with _SPAWN.Pool(1) as pool:
        template_pid = pool.apply_async(template_pid_in_this_process).get(120)
        assert not process_is_gone(template_pid)
    assert wait_until(lambda: process_is_gone(template_pid), 10), "풀 작업자가 끝난 뒤 템플릿이 남아 있다"


def test_req_nfr_004_changed_docengine_source_file_changes_the_template_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "docengine"
    package.mkdir()
    module = package / "module.py"
    module.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(worker, "_PACKAGE_ROOT", package)
    preparation, _ = worker._spawn_preparation()
    before = worker._template_key(preparation)
    assert worker._template_key(preparation) == before
    module.write_text("VALUE = 22\n", encoding="utf-8")
    assert worker._template_key(preparation) != before


def test_req_nfr_004_template_that_stops_answering_is_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(worker.CHILD_TEMPLATE_ENV, raising=False)
    assert wait_until(template_is_serving, TEMPLATE_READY_SECONDS), "템플릿이 자식을 fork하지 않았다"
    stopped = int(CappedCall(parent_of_engine_process, (), None).result())
    os.kill(stopped, signal.SIGSTOP)
    try:
        assert CappedCall(allocate, (3,), None).result() == 3
        assert wait_until(
            lambda: CappedCall(parent_of_engine_process, (), None).result() not in (os.getpid(), stopped),
            TEMPLATE_READY_SECONDS,
        ), "답하지 않는 템플릿을 새 템플릿으로 바꾸지 않았다"
        assert wait_until(lambda: process_is_gone(stopped), 10), "답하지 않는 템플릿이 남아 있다"
    finally:
        if not process_is_gone(stopped):
            os.kill(stopped, signal.SIGKILL)
