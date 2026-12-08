"""점수판과 시험이 띄울 chromium 머리 없는 판(headless shell)의 실행 파일을 찾는다.

뷰어 시험(JS)은 `python -m docengine.bench.chromium`이 찍는 경로를 받아 같은 규칙을 쓴다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: playwright가 chromium 머리 없는 판을 내려받는 폴더 이름의 앞부분. 뒤에 판 번호가 붙는다.
VERSION_PREFIX = "chromium_headless_shell-"
#: 판 폴더 안 실행 파일 위치. playwright-core 1.64.1 registry의 chromium-headless-shell 플랫폼 표를
#: linux-x64, linux-arm64, mac-x64, mac-arm64, win-x64 차례로 옮겼다.
EXECUTABLE_PATHS = (
    Path("chrome-headless-shell-linux64", "chrome-headless-shell"),
    Path("chrome-headless-shell-linux-arm64", "chrome-headless-shell"),
    Path("chrome-headless-shell-mac-x64", "chrome-headless-shell"),
    Path("chrome-headless-shell-mac-arm64", "chrome-headless-shell"),
    Path("chrome-headless-shell-win64", "chrome-headless-shell.exe"),
)


def playwright_browsers_root() -> Path | None:
    """playwright가 브라우저를 내려받는 폴더. PLAYWRIGHT_BROWSERS_PATH=0(패키지 안 설치)이면 찾지 않는다."""
    configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if configured == "0":
        return None
    if configured:
        return Path(configured)
    if sys.platform == "darwin":
        cache = Path.home() / "Library" / "Caches"
    elif sys.platform == "win32":
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "ms-playwright"


def _version(folder: Path) -> int | None:
    number = folder.name.removeprefix(VERSION_PREFIX)
    # isdigit()만 보면 '²'에서 int()가 ValueError를 내고 '١٣٠٠' 같은 다른 문자 체계 숫자를 판으로 읽는다.
    is_version = folder.name.startswith(VERSION_PREFIX) and number.isascii() and number.isdigit()
    return int(number) if is_version else None


def _runnable(path: Path) -> bool:
    """윈도에는 실행 권한 비트가 없어 파일이 있는지만 본다."""
    return path.is_file() and (sys.platform == "win32" or os.access(path, os.X_OK))


def _executable_in(folder: Path) -> Path | None:
    for relative in EXECUTABLE_PATHS:
        candidate = folder / relative
        if _runnable(candidate):
            return candidate
    return None


def installed_chromium(root: Path) -> Path | None:
    """root 아래 chromium_headless_shell 판 가운데 실행할 수 있는 파일이 있는 가장 높은 판의 실행 파일."""
    if not root.is_dir():
        return None
    versions = sorted(
        ((version, folder) for folder in root.iterdir() if (version := _version(folder)) is not None),
        reverse=True,
    )
    for _, folder in versions:
        if (executable := _executable_in(folder)) is not None:
            return executable
    return None


def chromium_executable() -> Path:
    """DOCENGINE_CHROMIUM, 설치된 가장 높은 판 순서로 고른다. 둘 다 없으면 찾아본 위치를 보여 주는 없는 경로를 돌려준다."""
    configured = os.environ.get("DOCENGINE_CHROMIUM")
    if configured:
        return Path(configured)
    root = playwright_browsers_root()
    if root is not None and (executable := installed_chromium(root)) is not None:
        return executable
    # 호출하는 쪽은 is_file()이 거짓인 경로로 건너뜀·검사불가 사유를 만든다.
    searched = root if root is not None else Path("PLAYWRIGHT_BROWSERS_PATH=0")
    return searched / f"{VERSION_PREFIX}*" / EXECUTABLE_PATHS[0]


if __name__ == "__main__":
    print(chromium_executable())
