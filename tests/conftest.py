"""시험이 실행한 셸의 조판 백엔드 설정에 기대지 않게 한다. 실제 LibreOffice 시험은 DOCENGINE_TEST_LO_COMMAND로만 켠다."""

import os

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
