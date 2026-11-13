"""REQ-NFR-004: 문서는 서로 독립적으로 처리한다. 앞 문서를 처리한 프로세스와 새 프로세스의 결과가 같다."""

import os
import subprocess
import sys

import pytest
from test_req_api_001_public_api import CORPUS, TEXT, without_timings

from docengine import api

pytestmark = pytest.mark.corpus

OTHERS = [
    CORPUS / "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp",
    CORPUS / "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/outline.hwp",
]
PRINT_JSON = "import sys; from docengine import api; sys.stdout.write(api.to_json(api.parse(sys.argv[1])))"


def test_req_nfr_004_result_does_not_depend_on_documents_processed_before() -> None:
    for other in OTHERS:
        api.parse(other)
    after_others = api.to_json(api.parse(TEXT))

    fresh = subprocess.run(
        [sys.executable, "-c", PRINT_JSON, str(TEXT)],
        capture_output=True, text=True, check=True, timeout=300, env=os.environ.copy(),
    )  # fmt: skip

    assert without_timings(after_others) == without_timings(fresh.stdout)
