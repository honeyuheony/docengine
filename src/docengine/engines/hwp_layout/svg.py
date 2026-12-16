"""Page를 SVG 문자열로 바꾼다. SVG 사용자 단위는 pt(HWPUNIT/100)로 PDF 좌표와 같다."""

from __future__ import annotations

import base64
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import replace
from xml.sax.saxutils import escape, quoteattr

from .borders import hatch_segments
from .equation.glyphs import EQUATION_FONTS
from .equation.unicode import FALLBACK_FONT_CHAIN, LEGACY_EQUATION_FAMILY, to_unicode
from .scene import Glyph, Image, Line, Page, Rect
from .symbols import font_has_symbol_glyph, needs_hancom_font, plain_text, pua_table, symbol_unicode, unicode_text

HU_PER_PT = 100.0
#: XML 1.0이 허용하지 않는 글자: 탭·줄바꿈·CR을 뺀 C0 제어 문자, 짝 없는 대리 코드, U+FFFE·U+FFFF.
_XML_FORBIDDEN = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
#: 글꼴 이름에서 빼는 글자: CSS 따옴표 문자열에 넣을 수 없는 제어 문자(줄바꿈 등)와 XML 금지 글자(짝 없는 대리 코드,
#: U+FFFE·U+FFFF). 빈 이름 판정 전에 빼야 뒤의 xml_safe가 지워 빈 패밀리 ''가 남지 않는다.
_CSS_DROPPED = re.compile("[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")
#: 기호 글꼴·한컴 전용 문자를 바꾼 유니코드 기호를 지정 글꼴보다 먼저 찾을 글꼴(Windows·Linux에 흔한 기호 글꼴).
#: 한글은 그 글자를 지정 글꼴이 아닌 기호·대체 글꼴로 찍는다. Segoe UI Symbol □는 굴림 빈 글자 상자와 같은 0.7em 네모다.
SYMBOL_FONT_CHAIN = "'Segoe UI Symbol', 'Noto Sans Symbols 2', 'Noto Sans Symbols', 'DejaVu Sans'"


def display_font(char: str, family: str) -> str:
    """기호 영역(U+F000~F0FF) 글자는 글꼴에 글리프가 없으면 기본 글꼴 목록에서 글리프가 있는 첫 글꼴로 그린다.

    기본 글꼴 목록은 fontinfo.dat [Default Fonts KOR] Symbol 줄이다(tools/build_pua_hangul.py).
    유니코드로 바꾸는 글자(symbols.symbol_unicode)는 기호 글꼴을 먼저 찾고 없으면 지정 글꼴로 그린다.
    """
    if symbol_unicode(char, family) is not None:
        return ", ".join(filter(None, (SYMBOL_FONT_CHAIN, css_font_name(family))))
    fallback = pua_table()["symbol_fallbacks"].get(f"{ord(char):X}") if len(char) == 1 else None
    if fallback is not None and not font_has_symbol_glyph(char, family):
        return css_font_name(fallback) or ""
    if fallback is None and any(needs_hancom_font(code) for code in map(ord, display_text(char))):
        # 한컴 전용 PUA(네모 숫자·글머리·겹낫표)와 옛한글 자모는 지정 글꼴에 없으면 브라우저 기본 글꼴의 빈 네모·빈칸이
        # 된다. 이 PC에서 그 글리프를 모두 가진 글꼴은 함초롬·한컴바탕뿐이라(fc-list: U+F02B1·F02F2·F0854·E38A·ECF0)
        # 함초롬바탕을 다음 글꼴로 둔다. 정답 PDF는 함초롬바탕 지정 글자만 같은 모양이고 나머지는 한글이 고른 글꼴이다.
        return ", ".join(filter(None, (css_font_name(family), "'함초롬바탕', 'HCR Batang'")))
    return css_font_name(family) or ""


def css_font_name(family: str) -> str | None:
    """글꼴 이름을 CSS 문자열로(제어 문자·대리 코드·U+FFFE·U+FFFF는 빼고 따옴표 이스케이프). 빈 이름은 None."""
    name = _CSS_DROPPED.sub("", family).strip()
    return "'" + name.replace("\\", "\\\\").replace("'", "\\'") + "'" if name else None


def display_text(text: str, font: str | None = None) -> str:
    """보여 주는 글: 기호 글꼴·한컴 전용 문자·C1 제어 문자와 옛한글 PUA를 유니코드로 바꾼다(symbols.unicode_text)."""
    return unicode_text(text, font)


def xml_safe(text: str) -> str:
    return _XML_FORBIDDEN.sub("", text)


def copy_text(text: str) -> str:
    """복사·검색용 줄 글(symbols.plain_text). 글꼴로 갈리는 기호는 layout이 줄 글에 넣을 때 이미 바꿨다."""
    return xml_safe(plain_text(text))


#: JS String.prototype.trim이 지우는 글자(ECMAScript WhiteSpace·LineTerminator).
_JS_TRIMMED = frozenset("\t\n\v\f\r \u00a0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff") | {
    chr(code) for code in range(0x2000, 0x200B)
}


def is_blank_copy_text(text: str) -> bool:
    """복사용 글(copy_text)이 뷰어 JS trim 뒤 비는지. 글 층에서 뺄 줄과 글줄을 내지 않을 줄을 같은 기준으로 정한다."""
    return all(char in _JS_TRIMMED for char in copy_text(text))


def format_pt(value: float) -> str:
    """HWPUNIT 값을 SVG 사용자 단위(pt) 글자로. 소수 셋째 자리까지 쓰고 끝의 0은 지운다."""
    text = f"{value / HU_PER_PT:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def glyph_display(glyph: Glyph, equation_fallback: bool = False) -> tuple[str, str]:
    """(CSS font-family 값, 그릴 글). XML 이스케이프 전 값이고, XML이 허용하지 않는 글자는 뺐다."""
    if glyph.font_family in EQUATION_FONTS and equation_fallback:
        return FALLBACK_FONT_CHAIN, xml_safe(to_unicode(glyph.char))
    if glyph.font_family in EQUATION_FONTS:
        # 수식 글꼴 PUA는 옛한글이 아니라 수식 기호라 그대로 찍는다.
        return xml_safe(glyph.font_family), xml_safe(glyph.char)
    if glyph.font_family == LEGACY_EQUATION_FAMILY:
        return f"'{LEGACY_EQUATION_FAMILY}', {FALLBACK_FONT_CHAIN}", xml_safe(glyph.char)
    # 한글은 U+00AD를 글꼴의 하이픈 모양으로 찍는다(task2093 3쪽 PDF: 텍스트는 U+00AD, 그림은 「-」 글머리표).
    # 브라우저는 소프트 하이픈으로 숨기므로 그릴 때만 「-」로 바꾸고 글자 값(복사·평가)은 그대로 둔다.
    family = xml_safe(display_font(glyph.char, glyph.font_family))
    return family, xml_safe(display_text(glyph.char, glyph.font_family).replace("\u00ad", "-"))


def glyph_family_and_text(glyph: Glyph, equation_fallback: bool = False) -> tuple[str, str]:
    """(font-family 속성 값(따옴표 포함), 그릴 글). 쪽 SVG와 뷰어 글 층이 같은 글꼴을 고르도록 함께 쓴다."""
    family, text = glyph_display(glyph, equation_fallback)
    return quoteattr(family), escape(text)


def glyph_style_attrs(glyph: Glyph) -> list[str]:
    style = []
    if glyph.bold:
        style.append('font-weight="bold"')
    if glyph.italic:
        style.append('font-style="italic"')
    return style


def _glyph(glyph: Glyph, equation_fallback: bool = False) -> str:
    style = glyph_style_attrs(glyph)
    if glyph.color != "#000000":
        style.append(f'fill="{glyph.color}"')
    attrs = " ".join(style)
    family, text = glyph_family_and_text(glyph, equation_fallback)
    if abs(glyph.scale_x - 1.0) > 0.001 or glyph.rotation:
        # 장평은 가로로만 줄이거나 늘린다. 원점을 기준으로 변환해 x 위치가 흔들리지 않게 한다.
        rotate = f" rotate({-glyph.rotation:g})" if glyph.rotation else ""
        return (
            f'<text transform="translate({format_pt(glyph.x)} {format_pt(glyph.y)}){rotate} '
            f'scale({glyph.scale_x:.4f} 1)" font-size="{format_pt(glyph.size)}" font-family={family} {attrs}>'
            f"{text}</text>"
        )
    return (
        f'<text x="{format_pt(glyph.x)}" y="{format_pt(glyph.y)}" font-size="{format_pt(glyph.size)}" '
        f"font-family={family} {attrs}>{text}</text>"
    )


def _holed_glyph(glyph: Glyph, index: int, equation_fallback: bool = False) -> str:
    """구멍 글자(holes) 모양을 마스크로 비운 글자. 한글 PDF가 클립 경로로 낸 구멍처럼 아래 내용이 비쳐 보인다."""
    left, top, side = format_pt(glyph.x - glyph.size), format_pt(glyph.y - 2 * glyph.size), format_pt(4 * glyph.size)
    holes = "".join(_glyph(replace(hole, color="#000000"), equation_fallback) for hole in glyph.holes)
    mask = (
        f'<defs><mask id="hole{index}" maskUnits="userSpaceOnUse" x="{left}" y="{top}" width="{side}" '
        f'height="{side}"><rect x="{left}" y="{top}" width="{side}" height="{side}" fill="#ffffff"/>{holes}'
        "</mask></defs>"
    )
    # 장평·회전 글자는 transform으로 찍혀 마스크 좌표도 그 안에서 풀리므로, 마스크는 변환 없는 바깥 묶음에 건다.
    return f'{mask}<g mask="url(#hole{index})">{_glyph(glyph, equation_fallback)}</g>'


def _line(line: Line) -> str:
    dash = f' stroke-dasharray="{line.dash}"' if line.dash else ""
    return (
        f'<line x1="{format_pt(line.x1)}" y1="{format_pt(line.y1)}" '
        f'x2="{format_pt(line.x2)}" y2="{format_pt(line.y2)}" '
        f'stroke="{line.color}" stroke-width="{format_pt(line.width)}"{dash}/>'
    )


#: 한글 2022 PDF 무늬 칸 한 변(HU). 배경색이 있으면 8×8 화소 칸을 4pt에 찍은 타일 무늬이고 격자는 PDF 원점(정수 pt로
#: 자른 쪽의 왼쪽 아래)에 맞는다(sample-5017·issue1921·shaperect·basic__etc). 배경 없는 무늬는 96dpi 그림으로 찍혀
#: 칸이 8화소 = 6pt이고 격자가 상자 왼쪽 위에서 시작한다(hwpspec 23쪽 두 칸).
HATCH_CELL = 400.0
TRANSPARENT_HATCH_CELL = 600.0


def _hatch(rect: Rect, page_height: float) -> str:
    """무늬 선을 경로 하나로 긋는다. MuPDF SVG는 <pattern>을 검게 칠하고 clipPath를 무시해 선분을 상자로 잘라 둔다."""
    hatch = rect.hatch
    if hatch is None:
        return ""
    if hatch.transparent:
        cell, origin = TRANSPARENT_HATCH_CELL, (rect.x, rect.y)
    else:
        cell, origin = HATCH_CELL, (0.0, (page_height // HU_PER_PT * HU_PER_PT) % HATCH_CELL)
    segments, width = hatch_segments(hatch.kind, (rect.x, rect.y, rect.width, rect.height), cell, origin)
    if not segments:
        return ""
    path = "".join(f"M{format_pt(x1)} {format_pt(y1)}L{format_pt(x2)} {format_pt(y2)}" for x1, y1, x2, y2 in segments)
    return f'<path d="{path}" fill="none" stroke="{hatch.color}" stroke-width="{format_pt(width)}"/>'


def _rect(rect: Rect, index: int, page_height: float = 0.0) -> str:
    if rect.hatch is not None:
        return _hatch(rect, page_height)
    fill = rect.fill or "none"
    definition = ""
    if rect.gradient is not None:
        gradient = rect.gradient
        stops = "".join(f'<stop offset="{offset:g}" stop-color="{color}"/>' for offset, color in gradient.stops)
        if gradient.radial:
            center = f'cx="{format_pt(gradient.x1)}" cy="{format_pt(gradient.y1)}"'
            shape = f'radialGradient id="grad{index}" {center} r="{format_pt(gradient.x2)}"'
        else:
            shape = (
                f'linearGradient id="grad{index}" x1="{format_pt(gradient.x1)}" y1="{format_pt(gradient.y1)}" '
                f'x2="{format_pt(gradient.x2)}" y2="{format_pt(gradient.y2)}"'
            )
        definition = f'<defs><{shape} gradientUnits="userSpaceOnUse">{stops}</{shape.split()[0]}></defs>'
        fill = f"url(#grad{index})"
    stroke = f' stroke="{rect.stroke}" stroke-width="{format_pt(rect.stroke_width)}"' if rect.stroke else ""
    return (
        f'{definition}<rect x="{format_pt(rect.x)}" y="{format_pt(rect.y)}" '
        f'width="{format_pt(rect.width)}" height="{format_pt(rect.height)}" '
        f'fill="{fill}"{stroke}/>'
    )


def _image(image: Image, index: int, href: str) -> str:
    href = quoteattr(xml_safe(href))
    if image.crop is None:
        return (
            f'<image x="{format_pt(image.x)}" y="{format_pt(image.y)}" '
            f'width="{format_pt(image.width)}" height="{format_pt(image.height)}" '
            f'preserveAspectRatio="none" href={href}/>'
        )
    left, top, right, bottom = image.crop
    span_x, span_y = max(right - left, 1e-9), max(bottom - top, 1e-9)
    full_w, full_h = image.width / span_x, image.height / span_y
    clip = f"clip{index}"
    return (
        f'<clipPath id="{clip}"><rect x="{format_pt(image.x)}" y="{format_pt(image.y)}" '
        f'width="{format_pt(image.width)}" height="{format_pt(image.height)}"/></clipPath>'
        f'<image clip-path="url(#{clip})" x="{format_pt(image.x - left * full_w)}" '
        f'y="{format_pt(image.y - top * full_h)}" '
        f'width="{format_pt(full_w)}" height="{format_pt(full_h)}" preserveAspectRatio="none" href={href}/>'
    )


def equation_fonts(page: Page) -> set[str]:
    """쪽에 수식 글꼴로 찍은 글자가 있으면 그 글꼴 이름들."""
    return {glyph.font_family for glyph in page.glyphs if glyph.font_family in EQUATION_FONTS}


#: 그림 바이트와 mime을 받아 SVG <image href>에 넣을 주소를 돌려주는 함수.
ImageHref = Callable[[bytes, str], str]


def image_data(href: str) -> tuple[bytes, str] | None:
    """data: URI의 (바이트, mime). data: URI가 아니면 None."""
    if not href.startswith("data:"):
        return None
    meta, _, payload = href[5:].partition(",")
    mime, *parameters = meta.split(";")
    if "base64" in parameters:
        return base64.b64decode(payload), mime or "text/plain"
    return urllib.parse.unquote_to_bytes(payload), mime or "text/plain"


def page_to_svg(page: Page, equation_fallback: bool = False, *, image_href: ImageHref | None = None) -> str:
    """equation_fallback이면 수식 글꼴 PUA를 유니코드로 바꿔 OFL 수학 글꼴 이름 사슬로 그린다(수식 글꼴이 없는 PC용).

    image_href를 주면 그림마다 (바이트, mime)으로 불러 돌려준 주소를 쓰고, 주지 않으면 data: URI를 그대로 넣는다.

    mime은 래스터 그림이면 image/png·image/jpeg·image/gif 등(BMP·TIFF·PCX는 PNG로 바꿔 넘긴다, 바꾸지 못한 BMP는
    image/bmp), 그리기 도형·WMF·글맵시를 옮긴 벡터 그림이면 image/svg+xml이다. 같은 그림은 같은 바이트로 넘어온다.
    """
    resolved: dict[str, str] = {}

    def href_of(image: Image) -> str:
        if image_href is None:
            return image.href
        if image.href not in resolved:
            decoded = image_data(image.href)
            resolved[image.href] = image.href if decoded is None else image_href(*decoded)
        return resolved[image.href]

    width, height = format_pt(page.width), format_pt(page.height)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}pt" height="{height}pt" '
        f'viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
    ]
    for index, item in enumerate(page.items):
        if isinstance(item, Glyph):
            parts.append(
                _holed_glyph(item, index, equation_fallback) if item.holes else _glyph(item, equation_fallback)
            )
        elif isinstance(item, Line):
            parts.append(_line(item))
        elif isinstance(item, Rect):
            parts.append(_rect(item, index, page.height))
        elif isinstance(item, Image):
            parts.append(_image(item, index, href_of(item)))
    parts.append("</svg>")
    return "\n".join(parts)


def symbol_text(char: str) -> str:
    """기호 글꼴 PUA(U+F020~F0FF)는 PDF 텍스트에서 아래 바이트의 cp1252 글자로 나온다(basic__sungeo: U+F09F → Ÿ).

    한컴 전용 기호(평면 15 PUA)는 PDF 텍스트에서 모두 U+F000이다(hwp3-sample16: U+F03C5, 해외직접투자: U+F02B1 등).
    """
    if len(char) != 1:
        return char
    code = ord(char)
    if 0xF0000 <= code <= 0xFFFFD:
        return "\uf000"
    if 0xF020 <= code <= 0xF0FF:
        try:
            return bytes([code & 0xFF]).decode("cp1252")
        except UnicodeDecodeError:
            return char
    return char


def page_glyph_table(page: Page) -> list[list]:
    """정확도 비교용 글자 원점 목록 [글자, x pt, y pt]."""
    return [
        [symbol_text(glyph.char), round(glyph.x / HU_PER_PT, 3), round(glyph.y / HU_PER_PT, 3)]
        for glyph in page.glyphs
        if glyph.char.strip()
    ]
