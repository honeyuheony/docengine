"""시험이 저장소 밖에서 읽는 것(말뭉치·viewer npm·브라우저)의 위치와 없을 때 건너뛰는 사유를 한 곳에 둔다.

conftest가 시험의 표시(corpus·viewer_npm·browser)를 보고 이 함수들로 건너뛴다. conftest는 같은 이름 모듈이 둘이라 import하지 않는다.
"""

import os
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
#: REA_HWP_CORPUS를 주지 않았을 때 쓰는 없는 경로. 개발 기계의 말뭉치 경로를 기본값으로 두지 않는다.
CORPUS_UNSET = Path("/nonexistent/REA_HWP_CORPUS-unset")


def corpus_root() -> Path:
    return Path(os.environ.get("REA_HWP_CORPUS") or CORPUS_UNSET)


def rea_hwp_python() -> str:
    """점수판 비교 대상 「rea-hwp 단독」을 돌릴 외부 가상환경의 python. docengine은 rea-hwp를 설치하지 않는다."""
    value = os.environ.get("REA_HWP_PYTHON", "")
    assert Path(value).is_file(), f"REA_HWP_PYTHON({value or '없음'})에 rea-hwp를 설치한 가상환경의 python을 준다"
    return value


def missing_corpus() -> str | None:
    root = corpus_root()
    if root.is_dir():
        return None
    return f"말뭉치 폴더 {root}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더(정답 PDF ref2022 포함)를 준다"


def missing_viewer_npm() -> str | None:
    if shutil.which("npm") is None or shutil.which("node") is None:
        return "npm·node가 없다. viewer 시험은 node로 돈다"
    if not (REPO / "viewer" / "node_modules").is_dir():
        return "viewer/node_modules가 없다. viewer에서 npm ci를 먼저 실행한다"
    return None


def missing_browser() -> str | None:
    from docengine.bench.chromium import chromium_executable

    executable = chromium_executable()
    if executable.is_file():
        return None
    return f"chromium 실행 파일 {executable}이 없다. DOCENGINE_CHROMIUM에 경로를 주거나 playwright install chromium을 실행한다"


#: 표시 이름 → 없을 때의 사유를 돌려주는 함수.
MISSING = {"corpus": missing_corpus, "viewer_npm": missing_viewer_npm, "browser": missing_browser}
