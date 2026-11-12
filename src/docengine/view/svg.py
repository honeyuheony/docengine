"""정본 쪽 모델 한 쪽을 SVG로 그린다. 길이 단위는 pt이고 SVG 사용자 단위 하나가 1pt다.

그림 바이트는 정본 밖에 있어 호출자가 SHA-256 → (바이트, media type)으로 넘기고, data: URI로 넣는다.
"""

from __future__ import annotations

import base64
import math
from collections.abc import Callable, Iterable, Mapping
from xml.sax.saxutils import escape, quoteattr

from docengine.model import (
    Box,
    Clip,
    DrawItem,
    Fill,
    FontClass,
    GlyphRun,
    Hatch,
    HatchKind,
    Image,
    Line,
    Page,
    PaintStyle,
    VectorPath,
    iter_draw_items,
)

SVG_NS = "http://www.w3.org/2000/svg"
#: 그림 SHA-256과 media type을 받아 쪽 파일에서 그 그림을 가리킬 상대 URL을 돌려준다.
ImageHref = Callable[[str, str], str]
#: XML 1.0이 허용하지 않는 제어 문자. 탭·줄바꿈·복귀는 허용되지만 글자 하나씩 그리는 <text>에는 쓸 일이 없다.
_CONTROL = {code: None for code in (*range(0x20), 0x7F, 0xFFFE, 0xFFFF)}
#: 수식 PUA → (원래, 표시 글자 「⎯」) 전진폭 em. 원래: HyhwpEQ·HancomEQN GDI 폭 표, 표시: MuPDF가 쓰는 Noto Sans Math U+23AF.
_FALLBACK_ADVANCES_EM = {"\ue059": (0.5, 1.0), "\ue06d": (0.5, 1.0)}
#: 원래 글꼴이 없을 때 local()로 차례로 찾을 분류별 대체 글꼴(full name·PostScript 이름, 글꼴 파일은 넣지 않는다).
FALLBACK_FONTS = {
    # 확인: Batang·HCR Batang(Windows 글꼴 폴더), Noto Serif KR(개발 기계). 추정: HCR은 한컴오피스 설치본, 뒤 둘은 Linux·macOS
    FontClass.SERIF: ("Batang", "HCR Batang", "Noto Serif KR", "NotoSerifCJKkr-Regular", "AppleMyungjo"),
    # 확인: Malgun Gothic·Gulim·HCR Dotum(Windows 글꼴 폴더), Noto Sans KR(개발 기계). 추정: 뒤 둘은 Linux·macOS
    FontClass.SANS_SERIF: (
        "Malgun Gothic", "Gulim", "HCR Dotum", "Noto Sans KR", "NotoSansCJKkr-Regular", "AppleSDGothicNeo-Regular",
    ),
    # 확인: GulimChe·DotumChe(Windows 글꼴 폴더). 추정: NotoSansMonoCJKkr-Regular는 Linux
    FontClass.MONOSPACE: ("GulimChe", "DotumChe", "NotoSansMonoCJKkr-Regular"),
}  # fmt: skip
#: 한컴 수식 글꼴 이름. 사용권이 없어 이 이름의 글자는 아래 공개 수학 글꼴로 그린다(REQ-ENG-017).
_EQUATION_FONTS = frozenset({"HYhwpEQ", "HyhwpEQ", "HancomEQN"})
#: rea-hwp render/equation/unicode.py FALLBACK_FONT_CHAIN과 같은 차례. Cambria Math만 공개 글꼴이 아니고 Windows 대비용이다.
_EQUATION_FALLBACKS = ("STIX Two Math", "Latin Modern Math", "Noto Sans Math", "Cambria Math", "STIXGeneral")
#: 무늬 칸 8×8 화소에서 칠하는 줄("-" 0행, "|" 0열, "\" (r, r), "/" (r, 7−r)). rea-hwp render/borders.py HATCH_LINES를 옮겼다.
_HATCH_LINES = {
    HatchKind.HORIZONTAL: "-",
    HatchKind.VERTICAL: "|",
    HatchKind.BACKSLASH: "\\",
    HatchKind.SLASH: "/",
    HatchKind.CROSS: "-|",
    HatchKind.DIAGONAL_CROSS: "\\/",
}
#: 무늬 칸 한 변의 화소 수(한글 PDF 무늬 칸은 8×8 화소 그림).
_HATCH_PIXELS = 8
#: 무늬 선 굵기 하한(pt, 96dpi 화소 하나). rea-hwp HATCH_MIN_PIXEL 75 HU와 같다.
_HATCH_MIN_WIDTH = 0.75


def drawn_width_ratio(run: GlyphRun) -> float:
    """표시 글자로 바꿔 그리는 수식 조각은 그린 폭이 조판 폭(원래 글자 전진폭 × 장평)과 같도록 장평을 고친다."""
    original_em, shown_em = _FALLBACK_ADVANCES_EM.get(run.source_text or "", (1.0, 1.0))
    return run.width_ratio * original_em / shown_em


def number(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def css_font_name(name: str) -> str:
    """CSS 문자열에 넣을 수 없는 글자(제어 문자·따옴표·역슬래시·꺾쇠)를 뺀 글꼴 이름."""
    return "".join(char for char in name if char.isprintable() and char not in "\\'\"<>")


def font_faces(items: Iterable[DrawItem]) -> str:
    """글꼴 이름마다 @font-face 하나. PC에 없는 이름을 Chromium이 시스템에서 찾는 비용(쪽마다 수백 ms)을 없앤다."""
    rules: dict[str, str] = {}
    for item in iter_draw_items(items):
        if not isinstance(item, GlyphRun) or item.invisible:
            continue
        name = css_font_name(item.font_name)
        if name and name not in rules:
            # 굵기를 선언하지 않는다: bold face에 「이름 Bold」만 두면 시스템 찾기가 되살아나고, 대체를 두면 합성 굵기가 빠진다.
            sources = (
                dict.fromkeys(_EQUATION_FALLBACKS)
                if item.font_name in _EQUATION_FONTS
                else dict.fromkeys((name, f"{name} Regular", *FALLBACK_FONTS[item.font_class]))
            )
            local = ",".join(f"local('{source}')" for source in sources)
            rules[name] = f"@font-face{{font-family:'{name}';src:{local}}}"
    return "".join(rules.values())


def _text(char: str) -> str:
    return escape(char.translate(_CONTROL))


def _glyphs(run: GlyphRun) -> Iterable[str]:
    style = []
    if run.bold:
        style.append('font-weight="bold"')
    if run.italic:
        style.append('font-style="italic"')
    if run.color != "#000000":
        style.append(f'fill="{run.color}"')
    attrs = " ".join([f'font-size="{number(run.size)}"', f"font-family={quoteattr(run.font_name)}", *style])
    y = number(run.baseline_y)
    width_ratio = drawn_width_ratio(run)
    transformed = abs(width_ratio - 100.0) > 0.1 or run.rotation
    for char, x in zip(run.text, run.x, strict=True):
        text = _text(char)
        if not text.strip():
            continue
        if transformed:
            # 장평·회전은 원점을 기준으로 바꿔 글자 원점이 흔들리지 않게 한다.
            rotate = f" rotate({number(-run.rotation)})" if run.rotation else ""
            transform = f"translate({number(x)} {y}){rotate} scale({number(width_ratio / 100)} 1)"
            yield f'<text transform="{transform}" {attrs}>{text}</text>'
        else:
            yield f'<text x="{number(x)}" y="{y}" {attrs}>{text}</text>'


def _fill(fill: Fill, index: int) -> str:
    x0, y0, x1, y1 = fill.box
    paint = fill.paint
    if paint is None:
        return ""
    definition = ""
    color = paint.color or "none"
    if paint.style is not PaintStyle.SOLID:
        stops = "".join(f'<stop offset="{number(s.offset)}" stop-color="{s.color}"/>' for s in paint.stops)
        if paint.style is PaintStyle.RADIAL:
            shape = f'radialGradient id="g{index}"'
        else:
            angle = math.radians(paint.angle or 0.0)
            end = f'x1="0" y1="0" x2="{number(math.cos(angle))}" y2="{number(math.sin(angle))}"'
            shape = f'linearGradient id="g{index}" {end}'
        definition = f"<defs><{shape}>{stops}</{shape.split()[0]}></defs>"
        color = f"url(#g{index})"
    return (
        f'{definition}<rect x="{number(x0)}" y="{number(y0)}" width="{number(x1 - x0)}" height="{number(y1 - y0)}" '
        f'fill="{color}"/>'
    )


def hatch_segments(hatch: Hatch, box: Box) -> tuple[list[tuple[float, float, float, float]], float]:
    """상자 안에 그을 무늬 선분 [(x1, y1, x2, y2)]과 선 굵기. rea-hwp render/borders.py hatch_segments를 pt 단위로 옮겼다."""
    left, top, right, bottom = box
    origin_x, origin_y = hatch.origin
    cell = hatch.spacing
    pixel = cell / _HATCH_PIXELS
    directions = _HATCH_LINES[hatch.kind]

    def steps(low: float, high: float, phase: float) -> list[float]:
        first = math.ceil((low - phase) / cell)
        last = math.floor((high - phase) / cell)
        return [phase + index * cell for index in range(first, last + 1)]

    segments: list[tuple[float, float, float, float]] = []
    for direction in directions:
        if direction == "-":
            segments += [(left, y, right, y) for y in steps(top, bottom, origin_y + pixel / 2)]
        elif direction == "|":
            segments += [(x, top, x, bottom) for x in steps(left, right, origin_x + pixel / 2)]
        elif direction == "\\":
            # x − y = difference인 선을 상자로 자른다.
            for difference in steps(left - bottom, right - top, origin_x - origin_y):
                low, high = max(top, left - difference), min(bottom, right - difference)
                if high > low:
                    segments.append((low + difference, low, high + difference, high))
        else:
            # x + y = total인 선을 상자로 자른다.
            for total in steps(left + top, right + bottom, origin_x + origin_y):
                low, high = max(top, total - right), min(bottom, total - left)
                if high > low:
                    segments.append((total - low, low, total - high, high))
    thickness = max(pixel, _HATCH_MIN_WIDTH)
    return segments, thickness if directions[:1] in ("-", "|") else thickness / math.sqrt(2)


def _hatch(fill: Fill) -> str:
    """무늬 선을 경로 하나로 긋는다. MuPDF SVG가 <pattern>을 검게 칠하고 clipPath를 무시해 선분을 상자로 잘라 둔다."""
    if fill.hatch is None:
        return ""
    segments, width = hatch_segments(fill.hatch, fill.box)
    if not segments:
        return ""
    d = "".join(f"M{number(x1)} {number(y1)}L{number(x2)} {number(y2)}" for x1, y1, x2, y2 in segments)
    return f'<path d="{d}" fill="none" stroke="{fill.hatch.color}" stroke-width="{number(width)}"/>'


def _image(image: Image, images: Mapping[str, tuple[bytes, str]], image_href: ImageHref | None) -> str:
    found = images.get(image.ref)
    if found is None:
        return ""
    data, media_type = found
    x0, y0, x1, y1 = image.box
    href = (
        image_href(image.ref, media_type)
        if image_href is not None
        else f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"
    )
    return (
        f'<image x="{number(x0)}" y="{number(y0)}" width="{number(x1 - x0)}" height="{number(y1 - y0)}" '
        f'preserveAspectRatio="none" href="{href}"/>'
    )


def draw_items(
    items: Iterable[DrawItem],
    images: Mapping[str, tuple[bytes, str]],
    counter: list[int],
    image_href: ImageHref | None = None,
) -> Iterable[str]:
    for item in items:
        counter[0] += 1
        index = counter[0]
        if isinstance(item, GlyphRun):
            if not item.invisible:
                yield from _glyphs(item)
        elif isinstance(item, Line):
            dash = f' stroke-dasharray="{" ".join(number(d) for d in item.dash)}"' if item.dash else ""
            yield (
                f'<line x1="{number(item.start[0])}" y1="{number(item.start[1])}" x2="{number(item.end[0])}" '
                f'y2="{number(item.end[1])}" stroke="{item.color}" stroke-width="{number(item.width)}"{dash}/>'
            )
        elif isinstance(item, Fill):
            yield _fill(item, index)
            yield _hatch(item)
        elif isinstance(item, Image):
            yield _image(item, images, image_href)
        elif isinstance(item, VectorPath):
            stroke = (
                f' stroke="{item.stroke.color}" stroke-width="{number(item.stroke.width)}"'
                if item.stroke is not None
                else ""
            )
            yield f'<path d={quoteattr(item.d)} fill="{item.fill or "none"}"{stroke}/>'
        elif isinstance(item, Clip):
            yield f'<clipPath id="c{index}"><path d={quoteattr(item.d)}/></clipPath><g clip-path="url(#c{index})">'
            yield from draw_items(item.items, images, counter, image_href)
            yield "</g>"


def page_svg(page: Page, images: Mapping[str, tuple[bytes, str]], image_href: ImageHref | None = None) -> str:
    """image_href를 주면 그림을 그 함수가 돌려준 상대 URL로, 주지 않으면 data: URI로 넣는다(REQ-VIEW-003)."""
    width, height = number(page.width), number(page.height)
    faces = font_faces(page.items)
    parts = [
        f'<svg xmlns="{SVG_NS}" width="{width}pt" height="{height}pt" viewBox="0 0 {width} {height}">',
        *([f"<style>{escape(faces)}</style>"] if faces else []),
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        *(part for part in draw_items(page.items, images, [0], image_href) if part),
        "</svg>",
    ]
    return "\n".join(parts)
