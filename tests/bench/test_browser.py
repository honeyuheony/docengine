from pathlib import Path

import pytest

from docengine.bench.browser import Browser
from docengine.bench.ink import svg_ink_mask

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="144pt" height="72pt" viewBox="0 0 144 72">'
    '<rect width="144" height="72" fill="#ffffff"/><rect x="36" y="18" width="72" height="36" fill="#000000"/></svg>'
)
HTML = (
    '<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0}'
    ".g{user-select:none}.tl span{position:absolute;color:transparent}</style></head><body>"
    '<div style="position:relative;width:144pt;height:72pt;background:#fff">'
    '<div style="position:absolute;left:36pt;top:18pt;width:72pt;height:36pt;background:#000"></div>'
    '<span class="g" style="position:absolute;left:0;top:0">보이는글</span>'
    '<div class="tl"><span style="left:0;top:0">복사할 글</span></div></div></body></html>'
)


@pytest.mark.browser
def test_browser_draws_svg_and_html_at_ink_resolution(tmp_path: Path) -> None:
    (tmp_path / "a.svg").write_text(SVG, encoding="utf-8")
    (tmp_path / "a.html").write_text(HTML, encoding="utf-8")
    with Browser() as browser:
        svg_mask = browser.ink_mask(tmp_path / "a.svg", 144, 72)
        html_mask = browser.ink_mask(tmp_path / "a.html", 144, 72)
    assert (svg_mask.width, svg_mask.height) == (192, 96)
    assert (html_mask.width, html_mask.height) == (192, 96)
    # 검은 사각형 96×48 화소(72pt×36pt, 96dpi)가 잉크다. 보이는 글은 html에만 있어 html 잉크가 조금 더 많다.
    svg_ink = sum(svg_mask.pixels)
    assert 96 * 48 * 0.95 <= svg_ink <= 96 * 48 * 1.05
    reference = svg_ink_mask(tmp_path / "a.svg")
    assert (reference.width, reference.height) == (svg_mask.width, svg_mask.height)


@pytest.mark.browser
def test_browser_select_all_copies_text_layer_not_visible_glyphs(tmp_path: Path) -> None:
    (tmp_path / "a.html").write_text(HTML, encoding="utf-8")
    with Browser() as browser:
        copied = browser.select_all_text(tmp_path / "a.html")
    assert "".join(copied.split()) == "복사할글"
