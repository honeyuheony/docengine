"""Windows가 쓰는 multiprocessing spawn 경로와 POSIX의 subprocess 경로는 같은 결과·실패를 넘기고, 변환에 같은 주소 공간을 남긴다."""

import os
import sys
from multiprocessing.process import BaseProcess

import pytest

from docengine.engines import CappedCall, Engine, EngineContext, EngineOptions, EngineRegistry, run, worker
from docengine.engines.limits import MEMORY_LIMIT_ENV
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode


class ExitEngine(Engine):
    name = "exit"
    version = "0"
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        os._exit(70)


@pytest.fixture
def spawn_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "_USES_SUBPROCESS", False)


@pytest.mark.usefixtures("spawn_path")
def test_spawn_path_returns_the_output_and_the_engine_result() -> None:
    call = CappedCall(len, (b"x" * (256 << 10),), None)
    assert isinstance(call._process, BaseProcess)
    assert call.result() == 256 << 10
    assert run(b"hello", "a.txt").result().metadata.format is FormatCode.TXT


@pytest.mark.usefixtures("spawn_path")
def test_spawn_path_turns_a_dead_engine_into_engine_crash() -> None:
    registry = EngineRegistry()
    registry.register(ExitEngine())
    with pytest.raises(ParseError) as caught:
        run(b"x", "a.txt", registry=registry).result()
    assert (caught.value.code, caught.value.message) == (
        ErrorCode.ENGINE_CRASH,
        "엔진 프로세스가 종료 코드 70로 끝났다",
    )


def address_space_headroom() -> int | None:
    """엔진 프로세스 안에서 주소 공간 상한까지 남은 바이트. 상한이 걸리지 않는 리눅스 밖에서는 None이다."""
    if not sys.platform.startswith("linux"):
        return None
    import resource

    soft, _ = resource.getrlimit(resource.RLIMIT_AS)
    return soft - worker._address_space_bytes()


def test_both_paths_leave_the_same_address_space_to_the_conversion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "1024")
    own_path = CappedCall(address_space_headroom, (), None).result()
    monkeypatch.setattr(worker, "_USES_SUBPROCESS", False)
    spawn_path = CappedCall(address_space_headroom, (), None).result()
    if own_path is None or spawn_path is None:
        assert own_path == spawn_path
    else:
        assert abs(own_path - spawn_path) < 16 << 20, (own_path >> 20, spawn_path >> 20)
