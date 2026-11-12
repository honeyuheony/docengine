"""정본 쪽 모델 한 쪽을 절대 위치 쪽 HTML로 그린다(REQ-VIEW-001). 스크립트·외부 자원 없이 한 파일이다.

글자는 절대 위치 span이고, 선·면·그림·경로는 그리는 차례를 지키며 인라인 SVG 층으로 넣는다.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from xml.sax.saxutils import escape

from docengine.model import DrawItem, GlyphRun, Page
from docengine.view.svg import SVG_NS, css_font_name, draw_items, drawn_width_ratio, font_faces, number

#: 글자 기준선 맞추기: 높이를 글자 크기의 이 배수로 둔 inline-block의 아래 끝이 기준선이다(글꼴 metric과 상관없음).
STRUT = 2.0
_STYLE = (
    "body{margin:0}"
    ".page{position:relative;overflow:hidden;background:#fff}"
    ".page svg{position:absolute;left:0;top:0}"
    ".g{position:absolute;line-height:0;white-space:pre;user-select:none}"
    ".g i{display:inline-block;width:0}"
    ".tl span{position:absolute;color:transparent;white-space:pre;line-height:1}"
)


def _css_family(name: str) -> str:
    cleaned = css_font_name(name)
    return f"'{cleaned}'" if cleaned else "serif"


def _glyph_spans(run: GlyphRun) -> Iterator[str]:
    strut = run.size * STRUT
    style = [f"font-size:{number(run.size)}pt", f"font-family:{_css_family(run.font_name)}"]
    if run.bold:
        style.append("font-weight:bold")
    if run.italic:
        style.append("font-style:italic")
    if run.color != "#000000":
        style.append(f"color:{run.color}")
    width_ratio = drawn_width_ratio(run)
    if abs(width_ratio - 100.0) > 0.1 or run.rotation:
        # 장평·회전은 기준선 위 원점을 축으로 바꾼다(쪽 SVG와 같음).
        rotate = f"rotate({number(-run.rotation)}deg) " if run.rotation else ""
        style.append(f"transform-origin:0 {number(strut)}pt;transform:{rotate}scaleX({number(width_ratio / 100)})")
    common = ";".join(style)
    for char, x in zip(run.text, run.x, strict=True):
        # 쪽 SVG처럼 제어 문자와 공백만 빼고 찍는다(사용자 정의 영역 글자도 찍는다).
        if char.isspace() or ord(char) < 0x20 or char in "\x7f\ufffe\uffff":
            continue
        place = f"left:{number(x)}pt;top:{number(run.baseline_y - strut)}pt"
        yield f'<span class="g" style="{place};{common}"><i style="height:{number(strut)}pt"></i>{escape(char)}</span>'


def _art(items: Sequence[DrawItem], page: Page, images: Mapping[str, tuple[bytes, str]], counter: list[int]) -> str:
    width, height = number(page.width), number(page.height)
    body = "".join(part for part in draw_items(items, images, counter) if part)
    return f'<svg xmlns="{SVG_NS}" width="{width}pt" height="{height}pt" viewBox="0 0 {width} {height}">{body}</svg>'


def _layers(page: Page, images: Mapping[str, tuple[bytes, str]]) -> Iterable[str]:
    counter = [0]
    pending: list[DrawItem] = []
    for item in page.items:
        if isinstance(item, GlyphRun) and item.invisible:
            continue
        if isinstance(item, GlyphRun):
            if pending:
                yield _art(pending, page, images, counter)
                pending = []
            yield from _glyph_spans(item)
        else:
            pending.append(item)
    if pending:
        yield _art(pending, page, images, counter)


def page_html(page: Page, images: Mapping[str, tuple[bytes, str]], text_layer: str = "") -> str:
    """text_layer는 view.text_layer.text_layer가 만든 투명 글 층 조각이다."""
    size = f"width:{number(page.width)}pt;height:{number(page.height)}pt"
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f"<style>{_STYLE}{font_faces(page.items)}</style></head><body>"
        f'<div class="page" style="{size}">{"".join(_layers(page, images))}{text_layer}</div>'
        "</body></html>"
    )
