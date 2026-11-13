"""REQ-NFR-013: 변환 서버의 로그와 지표에는 문서 글을 남기지 않는다(성공·실패 모두)."""

import logging

import pytest
from test_req_srv_020_server import client, convert, hwp_bytes

from docengine.engines.hwp import convert as convert_hwp
from docengine.model import TEXT_BLOCK_KINDS, iter_all_elements

pytestmark = pytest.mark.corpus


def document_phrases() -> list[str]:
    elements = iter_all_elements(convert_hwp(hwp_bytes()).canonical.document)
    return [e.text.strip()[:8] for e in elements if e.kind in TEXT_BLOCK_KINDS and e.text and len(e.text.strip()) >= 8]


def test_req_nfr_013_logs_and_metrics_carry_no_document_text(caplog: pytest.LogCaptureFixture) -> None:
    phrases = document_phrases()
    caplog.set_level(logging.DEBUG)
    test_client = client()

    assert convert(test_client).status_code == 200
    broken = test_client.post("/v1/convert", files={"file": ("b.hwp", hwp_bytes()[:4096])}, data={"outputs": "package"})
    assert broken.status_code >= 400
    metrics = test_client.get("/metrics").text

    assert len(phrases) >= 10
    logged = caplog.text + metrics
    assert caplog.records
    assert [p for p in phrases if p in logged] == []
