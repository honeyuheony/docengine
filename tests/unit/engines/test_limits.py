"""형식별 변환 프로세스 메모리 상한과 hwpx 조판 크기 기준(REQ-ENG-004)."""

import pytest

from docengine.engines import limits
from docengine.engines.limits import MEMORY_LIMIT_ENV, memory_limit_bytes
from docengine.model import FormatCode

MIB = 1 << 20


def test_hwpx_memory_limit_is_the_hwp5_limit_because_both_run_the_same_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MEMORY_LIMIT_ENV, raising=False)

    assert memory_limit_bytes(FormatCode.HWPX) == memory_limit_bytes(FormatCode.HWP5) == 6144 * MIB


def test_other_formats_keep_their_memory_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MEMORY_LIMIT_ENV, raising=False)

    assert memory_limit_bytes(FormatCode.MD) == 2048 * MIB
    assert memory_limit_bytes(FormatCode.DOCX) == 3584 * MIB
    assert memory_limit_bytes(FormatCode.IMAGE) == 3072 * MIB


def test_hwpx_layout_size_limit_stays_within_the_time_and_memory_it_was_measured_for() -> None:
    # 측정한 비율(limits.py 주석): 서버에서 글자 환산 100만에 45초, 작업자 최대 RSS 940MiB.
    size = getattr(limits, "HWPX_LAYOUT_MAX_CHARS", None)
    assert size is not None, "hwpx 조판 크기 기준이 없다"
    millions = size / 1_000_000

    assert millions * 45 <= 150
    assert millions * 940 <= 4096
    assert millions * 940 * MIB < memory_limit_bytes(FormatCode.HWPX)
