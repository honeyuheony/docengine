"""REQ-MOD-021: 요소 id는 원본 주소 규칙으로만 만들고, 시각·난수·처리 순서에 기대지 않는다."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine.engines.hwp import convert
from docengine.model import address, iter_all_elements

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
PRINT_IDS = (
    "import sys; from pathlib import Path; from docengine.engines.hwp import convert; "
    "from docengine.model import iter_all_elements; "
    "print('\\n'.join(e.id for e in iter_all_elements(convert(Path(sys.argv[1]).read_bytes()).canonical.document)))"
)


def sample_path() -> Path:
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path


def test_req_mod_021_every_id_is_its_source_address() -> None:
    elements = list(iter_all_elements(convert(sample_path().read_bytes()).canonical.document))

    assert len(elements) > 100
    assert [e.id for e in elements] == [e.source_address for e in elements]
    assert all(address.is_hwp_address(e.id) for e in elements)


def test_req_mod_021_ids_do_not_change_with_hash_seed_or_process() -> None:
    def ids(seed: str) -> str:
        environment = os.environ | {"PYTHONHASHSEED": seed}
        completed = subprocess.run(
            [sys.executable, "-c", PRINT_IDS, str(sample_path())],
            capture_output=True, text=True, env=environment, check=True, timeout=300,
        )  # fmt: skip
        return completed.stdout

    assert ids("1") == ids("12345")
