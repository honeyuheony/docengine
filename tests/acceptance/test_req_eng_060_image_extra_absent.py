"""REQ-ENG-060: [image] 묶음이 없으면 등록을 건너뛴다. 이 시험은 Pillow 없이도 돌아야 한다."""

import importlib.util

import pytest

from docengine import engines


def test_req_eng_060_extra_absent_when_a_module_cannot_be_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert engines._image_extra_installed() is False


def test_req_eng_060_extra_absent_when_finding_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(name: str) -> None:
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)

    monkeypatch.setattr(importlib.util, "find_spec", blocked)
    assert engines._image_extra_installed() is False
