"""DrawingML 글 스타일 상속: 마스터 txStyles → 마스터·레이아웃 자리 표시자 lstStyle → 도형 lstStyle → 문단·글자 직접 속성."""

import re
from dataclasses import dataclass, replace

from docengine.engines.xml_tree import Node, as_int
from docengine.model import MarkerType, Script

DEFAULT_SIZE = 18.0
_LEVEL_STYLE = re.compile(r"lvl([1-9])pPr")
_OFF_VALUES = frozenset({"0", "false"})
_RGB = re.compile(r"[0-9A-Fa-f]{6}")
_NO_UNDERLINE = "none"
_NO_STRIKE = "noStrike"
#: buAutoNum type의 번호 체계와 앞뒤 글자. ECMA-376 ST_TextAutonumberScheme의 이름 규칙이다.
_AUTO_NUMBER = re.compile(r"(arabic|alphaLc|alphaUc|romanLc|romanUc)(Period|ParenR|ParenBoth|Plain)")
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))  # fmt: skip


@dataclass(frozen=True)
class Bullet:
    marker_type: MarkerType
    #: 글머리표 글자. 번호이면 buAutoNum의 type이다.
    value: str
    start: int = 1


@dataclass(frozen=True)
class TextStyle:
    """None은 이 층에서 정하지 않았다는 뜻이다. bullet의 NO_BULLET은 buNone으로 끈 것이다."""

    bullet: Bullet | None = None
    no_bullet: bool | None = None
    bold: bool | None = None
    italic: bool | None = None
    underline: bool | None = None
    strike: bool | None = None
    size: float | None = None
    color: str | None = None
    font: str | None = None
    script: Script | None = None

    def over(self, lower: "TextStyle") -> "TextStyle":
        """self가 위층이다. 위층이 정한 값이 이긴다."""
        merged = {name: getattr(self, name) if getattr(self, name) is not None else getattr(lower, name)
                  for name in self.__dataclass_fields__}  # fmt: skip
        if self.no_bullet:
            merged["bullet"] = None
        elif self.bullet is not None:
            merged["no_bullet"] = None
        return replace(lower, **merged)


def _hex_color(raw: str | None) -> str | None:
    """정본 색은 소문자 #rrggbb이다. 파일에 적힌 값이 깨졌으면 색을 정하지 않은 것으로 읽는다."""
    if raw is None or _RGB.fullmatch(raw) is None:
        return None
    return f"#{raw.lower()}"


class ThemeColors:
    """schemeClr를 RGB로 푼다. lumMod 같은 색 변환은 적용하지 않아 밝기가 다를 수 있다(문서 모델 글에는 영향이 없다)."""

    def __init__(self, theme: Node | None, color_map: Node | None) -> None:
        self._colors: dict[str, str] = {}
        self._map = dict(color_map.attributes) if color_map is not None else {}
        scheme = next((node for node in theme.descendants() if node.name == "clrScheme"), None) if theme else None
        if scheme is not None:
            for slot in scheme.children:
                value = next(slot.children, None)
                if value is not None and (
                    rgb := _hex_color(value.get("val") if value.name == "srgbClr" else value.get("lastClr"))
                ):
                    self._colors[slot.name] = rgb
        self._fonts: dict[str, str] = {}
        fonts = next((node for node in theme.descendants() if node.name == "fontScheme"), None) if theme else None
        if fonts is not None:
            for prefix, group in (("+mj", fonts.child("majorFont")), ("+mn", fonts.child("minorFont"))):
                for script in group.children if group is not None else ():
                    if script.name in ("latin", "ea", "cs") and (typeface := script.get("typeface")):
                        self._fonts[f"{prefix}-{'lt' if script.name == 'latin' else script.name}"] = typeface

    def font(self, typeface: str | None) -> str | None:
        """+mn-lt 같은 테마 글꼴 참조를 실제 이름으로 푼다. 테마에 없으면 이름을 정하지 않은 것으로 읽는다."""
        if typeface is None or not typeface.startswith("+"):
            return typeface
        return self._fonts.get(typeface)

    def color(self, fill: Node | None) -> str | None:
        """fill은 solidFill처럼 색 요소를 자식으로 가진 요소다."""
        value = next(fill.children, None) if fill is not None else None
        if value is None:
            return None
        if value.name == "srgbClr":
            return _hex_color(value.get("val"))
        if value.name == "schemeClr" and (name := value.get("val")):
            return self._colors.get(self._map.get(name, name))
        return None


def _flag(node: Node, name: str) -> bool | None:
    raw = node.get(name)
    return None if raw is None else raw.strip().lower() not in _OFF_VALUES


def run_style(properties: Node | None, colors: ThemeColors) -> TextStyle:
    """rPr·defRPr·endParaRPr 하나의 속성만 읽는다."""
    if properties is None:
        return TextStyle()
    underline = properties.get("u")
    strike = properties.get("strike")
    size = as_int(properties.get("sz"), 0)
    baseline = as_int(properties.get("baseline"), 0)
    script = None
    if baseline:
        script = Script.SUPERSCRIPT if baseline > 0 else Script.SUBSCRIPT
    latin = properties.child("latin")
    east_asian = properties.child("ea")
    font = next(
        (name for node in (latin, east_asian) if node is not None and (name := colors.font(node.get("typeface")))), None
    )
    return TextStyle(
        bold=_flag(properties, "b"),
        italic=_flag(properties, "i"),
        underline=None if underline is None else underline != _NO_UNDERLINE,
        strike=None if strike is None else strike != _NO_STRIKE,
        size=size / 100 if size > 0 else None,
        color=colors.color(properties.child("solidFill")),
        font=font,
        script=script,
    )


def paragraph_style(properties: Node | None, colors: ThemeColors) -> TextStyle:
    """pPr 또는 lvlNpPr 하나를 읽는다. 글자 기본값은 그 안의 defRPr에 있다."""
    if properties is None:
        return TextStyle()
    style = run_style(properties.child("defRPr"), colors)
    if properties.child("buNone") is not None:
        return replace(style, no_bullet=True)
    if (auto := properties.child("buAutoNum")) is not None:
        bullet = Bullet(MarkerType.NUMBER, auto.get("type") or "arabicPeriod", as_int(auto.get("startAt"), 1))
        return replace(style, bullet=bullet)
    if (char := properties.child("buChar")) is not None:
        return replace(style, bullet=Bullet(MarkerType.BULLET, char.get("char") or "•"))
    if properties.child("buBlip") is not None:
        return replace(style, bullet=Bullet(MarkerType.BULLET, "•"))
    return style


LevelStyles = dict[int, TextStyle]


def level_styles(list_style: Node | None, colors: ThemeColors) -> LevelStyles:
    """lstStyle·titleStyle·bodyStyle의 lvl1pPr~lvl9pPr를 0부터 세는 수준별로 읽는다."""
    if list_style is None:
        return {}
    styles: LevelStyles = {}
    for node in list_style.children:
        if match := _LEVEL_STYLE.fullmatch(node.name):
            styles[int(match.group(1)) - 1] = paragraph_style(node, colors)
    return styles


def merged_level(chain: tuple[LevelStyles, ...], level: int) -> TextStyle:
    """chain은 아래층부터 위층 순서다."""
    merged = TextStyle()
    for layer in chain:
        if level in layer:
            merged = layer[level].over(merged)
    return merged


def _alpha(number: int) -> str:
    letters = ""
    while number > 0:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("a") + remainder) + letters
    return letters or "a"


def _roman(number: int) -> str:
    letters = ""
    for value, symbol in _ROMAN:
        count, number = divmod(number, value)
        letters += symbol * count
    return letters


def number_marker(scheme: str, number: int) -> str:
    """buAutoNum 표지 글자. 표에 없는 체계(원 숫자, 한자 수 등)는 아라비아 숫자로 쓴다. 표지는 글이 아니라 표시 값이다."""
    match = _AUTO_NUMBER.fullmatch(scheme)
    kind, wrap = match.groups() if match else ("arabic", "Period")
    digits = {
        "arabic": str(number),
        "alphaLc": _alpha(number),
        "alphaUc": _alpha(number).upper(),
        "romanLc": _roman(number),
        "romanUc": _roman(number).upper(),
    }[kind]
    return {"Period": f"{digits}.", "ParenR": f"{digits})", "ParenBoth": f"({digits})", "Plain": digits}[wrap]
