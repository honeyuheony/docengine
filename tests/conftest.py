"""시험이 실행한 셸의 조판 백엔드 설정에 기대지 않게 한다. 실제 LibreOffice 시험은 DOCENGINE_TEST_LO_COMMAND로만 켠다.

말뭉치·viewer npm·브라우저 표시가 있는 시험은 그것이 없으면 external_inputs의 사유로 건너뛴다.
"""

import os

import pytest
from external_inputs import MISSING

# 엔진 등록(docengine.engines)이 import 때 백엔드 설정을 읽으므로 docengine을 불러오기 전에 지운다.
for name in [key for key in os.environ if key.startswith("DOCENGINE_RENDER_ORDER")] + [
    "DOCENGINE_SOFFICE_COMMAND",
    "DOCENGINE_OFFICE_NODE_URL",
    "DOCENGINE_COMMERCIAL_RENDER_COMMAND",
    "DOCENGINE_COMMERCIAL_RENDER_VERSION",
    "DOCENGINE_RENDER_TIMEOUT",
    "DOCENGINE_FONT_DIR",
]:
    os.environ.pop(name, None)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "corpus: REA_HWP_CORPUS의 말뭉치·정답 PDF를 읽는다. 폴더가 없으면 건너뛴다")
    config.addinivalue_line("markers", "viewer_npm: viewer의 npm·node_modules를 쓴다. 없으면 건너뛴다")
    config.addinivalue_line("markers", "browser: playwright chromium을 띄운다. 실행 파일이 없으면 건너뛴다")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    # fixture가 표본을 읽기 전에 건너뛰어야 하므로 tryfirst로 fixture 준비보다 먼저 본다.
    for marker, missing in MISSING.items():
        if item.get_closest_marker(marker) is not None and (reason := missing()) is not None:
            pytest.skip(reason)
