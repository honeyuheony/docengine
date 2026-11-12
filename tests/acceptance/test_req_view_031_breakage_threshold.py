"""REQ-VIEW-031: 깨짐 판정 문턱(TH-16: 글 손실률 > 2%, 겹침률 > 0.5%, 넘침 ≥ 1, 그림 누락 ≥ 1, 실패 가운데 하나)으로 판정한다."""

import pytest

from docengine.model import PageSignals
from docengine.view.breakage import document_broken, is_broken

CLEAN = PageSignals(page=1, text_loss_ratio=0.0, overlap_ratio=0.0, overflow_count=0, missing_image_count=0,
                    failed=False, timed_out=False)  # fmt: skip


def with_(**changes: object) -> PageSignals:
    return PageSignals(**{**CLEAN.__dict__, **changes})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "broken"),
    [
        ({}, False),
        ({"text_loss_ratio": 0.02}, False),
        ({"text_loss_ratio": 0.0201}, True),
        ({"overlap_ratio": 0.005}, False),
        ({"overlap_ratio": 0.0051}, True),
        ({"overflow_count": 1}, True),
        ({"missing_image_count": 1}, True),
        ({"failed": True}, True),
        ({"timed_out": True}, True),
    ],
)
def test_req_view_031_th16_threshold(changes: dict[str, object], broken: bool) -> None:
    assert is_broken(with_(**changes)) is broken


def test_req_view_031_document_is_broken_when_any_page_is() -> None:
    assert document_broken((CLEAN, with_(page=2, overflow_count=1))) is True
    assert document_broken((CLEAN, with_(page=2))) is False
