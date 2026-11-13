"""REQ-ENG-011: 배포용 문서(본문을 AES-128로 잠근 hwp5)를 풀어 읽는다."""

import pytest
from external_inputs import corpus_root

from docengine.engines import EngineOptions, run
from docengine.model import GlyphRun, iter_draw_items

pytestmark = pytest.mark.corpus

#: REA_HWP_CORPUS로 준 H1 말뭉치. 주지 않으면 corpus 표시가 있는 시험을 건너뛴다.
CORPUS = corpus_root()
DISTRIBUTION = "oss/hwplib/sample_hwp__distribution.hwp"


def test_req_eng_011_distribution_document_converts_with_text_and_protection_flag() -> None:
    path = CORPUS / DISTRIBUTION
    assert path.is_file(), f"배포용 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    stream = run(path.read_bytes(), path.name, EngineOptions())
    pages = list(stream)
    result = stream.result()
    assert result.metadata.protection is not None
    assert (result.metadata.protection.distribution, result.metadata.protection.encrypted) == (True, False)
    drawn = "".join(item.text for page in pages for item in iter_draw_items(page.items) if isinstance(item, GlyphRun))
    assert len(drawn.strip()) > 20
    assert result.document.text_loss_ratio < 0.05
