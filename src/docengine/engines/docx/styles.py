"""styles.xml을 읽어 문서 기본값, basedOn 사슬, 직접 서식 순으로 글자 서식과 제목 등급을 푼다."""

import re
from dataclasses import dataclass, replace

from docengine.engines.docx.tree import XmlNode, int_value
from docengine.model import HeadingInfo, HeadingSource, Script

_HEADING_NAME = re.compile(r"heading([1-9])")
_HEX_COLOR = re.compile(r"[0-9a-fA-F]{6}")
_OFF_VALUES = frozenset({"0", "false", "off"})
_MAX_OUTLINE_LEVEL = 8
#: ECMA-376 17.3.2.38: sz가 어디에도 없으면 10pt다. 표준에서 옮긴 값이고 Word로 측정하지 않았다.
_DEFAULT_SIZE = 10.0


@dataclass(frozen=True)
class RunStyle:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    hidden: bool = False
    color: str = "#000000"
    font_name: str = ""
    size: float = _DEFAULT_SIZE
    script: Script | None = None


def is_on(flag: XmlNode) -> bool:
    return flag.attributes.get("val", "").strip().lower() not in _OFF_VALUES


def _font_name(fonts: XmlNode) -> str | None:
    return fonts.attribute("ascii") or fonts.attribute("hAnsi") or fonts.attribute("eastAsia") or fonts.attribute("cs")


def _size_points(raw: str | None) -> float | None:
    """표시 속성이라 값이 이상하면 문서 전체를 버리지 않고 상속값을 둔다."""
    try:
        half_points = float(raw) if raw is not None else 0.0
    except ValueError:
        return None
    return half_points / 2 if 0 < half_points < 1e6 else None


def apply_run_properties(style: RunStyle, properties: XmlNode | None) -> RunStyle:
    if properties is None:
        return style
    changes: dict[str, object] = {}
    for node in properties.children:
        match node.name:
            case "b":
                changes["bold"] = is_on(node)
            case "i":
                changes["italic"] = is_on(node)
            case "strike" | "dstrike":
                changes["strike"] = is_on(node)
            case "vanish":
                changes["hidden"] = is_on(node)
            case "u":
                changes["underline"] = node.attributes.get("val", "single") != "none"
            case "color":
                value = node.attributes.get("val", "")
                if value == "auto":
                    changes["color"] = "#000000"
                elif _HEX_COLOR.fullmatch(value):
                    changes["color"] = f"#{value.lower()}"
            case "rFonts":
                if name := _font_name(node):
                    changes["font_name"] = name
            case "sz":
                if (size := _size_points(node.attributes.get("val"))) is not None:
                    changes["size"] = size
            case "vertAlign":
                value = node.attributes.get("val", "")
                changes["script"] = Script(value) if value in ("superscript", "subscript") else None
    return replace(style, **changes) if changes else style  # type: ignore[arg-type]


class Styles:
    def __init__(self, root: XmlNode | None) -> None:
        self._by_id: dict[str, XmlNode] = {}
        self._default_paragraph: str | None = None
        self._base = RunStyle()
        self._resolved: dict[tuple[str | None, str | None], RunStyle] = {}
        if root is None:
            return
        for node in root.children:
            if node.name == "docDefaults":
                defaults = node.child("rPrDefault")
                self._base = apply_run_properties(self._base, defaults.child("rPr") if defaults is not None else None)
            elif node.name == "style" and (style_id := node.attribute("styleId")):
                self._by_id[style_id] = node
                if node.attribute("type") == "paragraph" and is_on_attribute(node.attribute("default")):
                    self._default_paragraph = style_id

    def _chain(self, style_id: str | None) -> list[XmlNode]:
        """자기 자신부터 조상 순으로 돌려준다. 순환하는 basedOn은 처음 만난 곳에서 끊는다."""
        chain: list[XmlNode] = []
        seen: set[str] = set()
        while style_id and style_id in self._by_id and style_id not in seen:
            seen.add(style_id)
            style = self._by_id[style_id]
            chain.append(style)
            style_id = style.child_value("basedOn")
        return chain

    def run_style(self, paragraph_style: str | None, character_style: str | None) -> RunStyle:
        """토글 속성의 스타일 간 XOR 규칙은 넣지 않고 나중 값이 이긴다. XOR이 필요한 문서가 나오면 여기를 고친다."""
        key = (paragraph_style, character_style)
        if (cached := self._resolved.get(key)) is not None:
            return cached
        style = self._base
        for start in (paragraph_style or self._default_paragraph, character_style):
            for node in reversed(self._chain(start)):
                style = apply_run_properties(style, node.child("rPr"))
        self._resolved[key] = style
        return style

    def heading(self, style_id: str | None) -> HeadingInfo | None:
        for style in self._chain(style_id):
            name = (style.child_value("name") or "").lower().replace(" ", "")
            if match := _HEADING_NAME.fullmatch(name):
                return HeadingInfo(int(match.group(1)), HeadingSource.PARAGRAPH_STYLE)
            if name == "title":
                return HeadingInfo(1, HeadingSource.PARAGRAPH_STYLE)
            properties = style.child("pPr")
            if properties is not None and (info := outline_heading(properties)) is not None:
                return info
        return None

    def numbering_reference(self, style_id: str | None) -> tuple[str, int | None] | None:
        for style in self._chain(style_id):
            properties = style.child("pPr")
            reference = properties.child("numPr") if properties is not None else None
            if reference is not None and (num_id := reference.child_value("numId")) is not None:
                return num_id, int_value(reference.child("ilvl"))
        return None


def is_on_attribute(raw: str | None) -> bool:
    return raw is not None and raw.strip().lower() not in _OFF_VALUES


def outline_heading(properties: XmlNode) -> HeadingInfo | None:
    level = int_value(properties.child("outlineLvl"))
    if level is None or not 0 <= level <= _MAX_OUTLINE_LEVEL:
        return None
    return HeadingInfo(level + 1, HeadingSource.OUTLINE_LEVEL)
