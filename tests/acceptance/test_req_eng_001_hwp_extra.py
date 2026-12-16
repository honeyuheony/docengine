"""REQ-ENG-001: [hwp] 설치 묶음의 모듈(olefile·cryptography)이 없으면 hwp5·hwpx를 등록하지 않고 MISSING_COMPONENT로 답한다."""

import subprocess
import sys

import pytest

#: 패키지 하나가 설치되지 않은 것처럼(같은 ModuleNotFoundError) 만든 새 인터프리터에서 hwp5 조회 결과와 등록 여부를 찍는다.
PROBE = """
import sys
class NotInstalled:
    def find_spec(self, name, path=None, target=None):
        if name == {module!r}:
            raise ModuleNotFoundError(f"No module named {{name!r}}", name=name)
        return None
sys.meta_path.insert(0, NotInstalled())
from docengine.engines import REGISTRY
from docengine.errors import ParseError
from docengine.model import FormatCode
try:
    REGISTRY.main_engine(FormatCode.HWP5)
except ParseError as error:
    answer = error.code.value
else:
    answer = "registered"
registered = REGISTRY.registered_formats()
print(answer, FormatCode.HWPX in registered, FormatCode.CSV in registered)
"""


@pytest.mark.parametrize("module", ["olefile", "cryptography"])
def test_req_eng_001_hwp_formats_are_missing_component_without_hwp_extra_module(module: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-c", PROBE.format(module=module)], capture_output=True, text=True, check=False
    )
    assert completed.stdout.split() == ["MISSING_COMPONENT", "False", "True"], completed.stderr[-2000:]


def test_req_eng_001_other_missing_module_under_hwp_import_is_raised() -> None:
    module = "docengine.engines.hwp_layout"
    completed = subprocess.run(
        [sys.executable, "-c", PROBE.format(module=module)], capture_output=True, text=True, check=False
    )
    assert (completed.stdout.split(), completed.stderr.strip().splitlines()[-1:]) == (
        [],
        [f"ModuleNotFoundError: No module named {module!r}"],
    )
