"""쪽 HTML·쪽 SVG를 브라우저(chromium)로 그려 잉크 표를 만들고, 쪽 전체 선택 복사 글을 얻는다(TH-14·TH-15).

점수판 전용이다. 쪽 출력 안에는 스크립트가 없고, 선택은 브라우저 자동화가 바깥에서 한다.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import pymupdf as _pymupdf
from playwright.sync_api import sync_playwright

from docengine.bench.ink import INK_DPI, gray_mask

pymupdf: Any = _pymupdf
#: 이 기계에 깔린 playwright chromium 머리 없는 실행 파일. 다른 기계는 DOCENGINE_CHROMIUM으로 준다.
DEFAULT_CHROMIUM = (
    Path.home()
    / ".cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell"
)
PX_PER_PT = INK_DPI / 72
_SELECT_ALL = "() => { const s = window.getSelection(); s.selectAllChildren(document.body); return s.toString(); }"


class Browser:
    def __init__(self) -> None:
        self._playwright: Any = None
        self._browser: Any = None

    def __enter__(self) -> Self:
        executable = Path(os.environ.get("DOCENGINE_CHROMIUM", DEFAULT_CHROMIUM))
        self._playwright = sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch(executable_path=str(executable))
        except BaseException:
            # 멈추지 않으면 playwright의 asyncio 루프가 실행 중으로 남아 다음 Sync API 호출이 실패한다.
            self._playwright.stop()
            raise
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._browser.close()
        self._playwright.stop()

    def _open(self, path: Path, width_pt: float, height_pt: float) -> Any:
        size = {"width": math.ceil(width_pt * PX_PER_PT), "height": math.ceil(height_pt * PX_PER_PT)}
        page = self._browser.new_page(viewport=size, device_scale_factor=1)
        page.goto(path.resolve().as_uri())
        return page

    def ink_mask(self, path: Path, width_pt: float, height_pt: float) -> Any:
        """쪽 크기만큼 96dpi로 찍은 회색조 잉크 표(InkMask)."""
        page = self._open(path, width_pt, height_pt)
        try:
            png = page.screenshot(full_page=False)
        finally:
            page.close()
        gray = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.Pixmap(png))
        return gray_mask(gray)

    def select_all_text(self, path: Path) -> str:
        page = self._open(path, 600, 800)
        try:
            text: str = page.evaluate(_SELECT_ALL)
        finally:
            page.close()
        return text
