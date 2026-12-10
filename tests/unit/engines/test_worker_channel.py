"""자식이 메시지를 쓰다 죽어 통로가 메시지 중간에 끊기면 OSError 대신 ENGINE_CRASH로 끝나고 통로를 닫는다."""

import time

import pytest

from docengine.engines.worker import CappedCall
from docengine.errors import ErrorCode, ParseError


class _TruncatedReader:
    def __init__(self) -> None:
        self.closed = False

    def poll(self, timeout: float) -> bool:
        return True

    def recv(self) -> object:
        raise OSError("got end of file during message")

    def close(self) -> None:
        self.closed = True


class _DeadProcess:
    exitcode = -9

    def is_alive(self) -> bool:
        return False

    def join(self, timeout: float | None = None) -> None:
        return None

    def kill(self) -> None:
        return None


class _Sender:
    def join(self, timeout: float | None = None) -> None:
        return None


def test_capped_call_turns_a_message_cut_by_a_dead_child_into_engine_crash() -> None:
    call = CappedCall.__new__(CappedCall)
    reader = _TruncatedReader()
    call._reader = reader  # type: ignore[assignment]
    call._process = _DeadProcess()  # type: ignore[assignment]
    call._sender = _Sender()  # type: ignore[assignment]
    call._deadline = time.monotonic() + 60

    with pytest.raises(ParseError) as caught:
        call.result()

    assert caught.value.code is ErrorCode.ENGINE_CRASH
    assert reader.closed
