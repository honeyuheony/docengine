"""회사 리뷰 D14: 브라우저를 띄우지 못해도 playwright의 asyncio 루프를 남기지 않아 다음 시험의 Sync API가 깨지지 않는다."""

import asyncio
from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError

from docengine.bench.browser import Browser


def test_d14_failed_launch_leaves_no_running_event_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCENGINE_CHROMIUM", str(tmp_path / "missing-chrome"))
    with pytest.raises(PlaywrightError, match="executable doesn't exist"), Browser():
        pass
    with pytest.raises(RuntimeError, match="no running event loop"):
        asyncio.get_running_loop()
