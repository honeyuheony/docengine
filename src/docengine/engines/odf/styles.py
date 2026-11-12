"""ODF 스타일 상속: 형식별 기본 스타일 → 부모 사슬 → 자기 속성. 이름은 로컬 이름으로 비교한다."""

import re
from dataclasses import dataclass, fields

from docengine.engines.xml_tree import Node
from docengine.model import Script

DEFAULT_SIZE = 12.0
_RGB = re.compile(r"#[0-9A-Fa-f]{6}")
_LENGTH = re.compile(r"([0-9]*\.?[0-9]+)(pt|cm|mm|in|pc|px)")
_POINTS_PER_UNIT = {"pt": 1.0, "cm": 72 / 2.54, "mm": 72 / 25.4, "in": 72.0, "pc": 12.0, "px": 0.75}
_NONE_VALUES = frozenset({"none", ""})
_BOLD_VALUES = frozenset({"bold", "600", "700", "800", "900"})
_TITLE_LEVELS = {"Title": 1, "Subtitle": 2}


def length_points(raw: str | None) -> float | None:
    """ODF 길이를 pt로 읽는다. 백분율처럼 절대 길이가 아니면 None이다."""
    match = _LENGTH.fullmatch(raw.strip()) if raw else None
    return float(match.group(1)) * _POINTS_PER_UNIT[match.group(2)] if match else None


@dataclass(frozen=True)
class RunProperties:
    """None은 이 층에서 정하지 않았다는 뜻이다."""

    bold: bool | None = None
    italic: bool | None = None
    underline: bool | None = None
    strike: bool | None = None
    size: float | None = None
    color: str | None = None
    font: str | None = None
    script: Script | None = None

    def over(self, lower: "RunProperties") -> "RunProperties":
        return RunProperties(
            **{
                item.name: getattr(self, item.name)
                if getattr(self, item.name) is not None
                else getattr(lower, item.name)
                for item in fields(self)
            }
        )


def _run_properties(node: Node | None, font_faces: dict[str, str]) -> RunProperties:
    if node is None:
        return RunProperties()
    weight, slant, underline, strike = (
        node.get(name) for name in ("font-weight", "font-style", "text-underline-style", "text-line-through-style")
    )
    color = node.get("color")
    position = node.get("text-position") or ""
    script = None
    if position.startswith(("super", "sub", "-")) or (position[:1].isdigit() and not position.startswith("0")):
        script = Script.SUBSCRIPT if position.startswith(("sub", "-")) else Script.SUPERSCRIPT
    return RunProperties(
        bold=None if weight is None else weight in _BOLD_VALUES,
        italic=None if slant is None else slant in ("italic", "oblique"),
        underline=None if underline is None else underline not in _NONE_VALUES,
        strike=None if strike is None else strike not in _NONE_VALUES,
        size=length_points(node.get("font-size")),
        color=color.lower() if color and _RGB.fullmatch(color) else None,
        font=_font_name(node, font_faces),
        script=script,
    )


def _font_name(node: Node, font_faces: dict[str, str]) -> str | None:
    """style:font-name은 글꼴 선언의 별칭(Liberation Sans2 등)이므로 선언의 실제 이름으로 푼다."""
    declared = node.get("font-name")
    if declared is not None:
        return font_faces.get(declared, declared)
    family = node.get("font-family")
    return family.strip("'\"") if family else None


class Styles:
    """styles.xml과 content.xml의 스타일을 family·이름으로 찾는다. 뒤에 넣은 부품이 이긴다(본문이 쓰는 자동 스타일)."""

    def __init__(self, roots: list[Node]) -> None:
        self._styles: dict[tuple[str, str], Node] = {}
        self._defaults: dict[str, Node] = {}
        self._lists: dict[str, Node] = {}
        self._run_cache: dict[tuple[str, str | None], RunProperties] = {}
        self._font_faces: dict[str, str] = {}
        for root in roots:
            for declarations in root.children_named("font-face-decls"):
                for face in declarations.children_named("font-face"):
                    if (face_name := face.get("name")) and (family := face.get("font-family")):
                        self._font_faces[face_name] = family.strip("'\"")
            for group in root.children_named("styles", "automatic-styles"):
                for node in group.children:
                    if node.name == "style" and (name := node.get("name")):
                        self._styles[(node.get("family") or "", name)] = node
                    elif node.name == "default-style":
                        self._defaults[node.get("family") or ""] = node
                    elif node.name == "list-style" and (name := node.get("name")):
                        self._lists[name] = node

    def chain(self, family: str, name: str | None) -> list[Node]:
        """자기부터 조상까지. 부모 사슬이 되돌아오는 파일에서도 끝난다."""
        found: list[Node] = []
        seen: set[str] = set()
        while name and name not in seen:
            seen.add(name)
            node = self._styles.get((family, name))
            if node is None:
                break
            found.append(node)
            name = node.get("parent-style-name")
        return found

    def run(self, family: str, name: str | None) -> RunProperties:
        key = (family, name)
        if key not in self._run_cache:
            layers = [*reversed(self.chain(family, name))]
            default = self._defaults.get(family)
            merged = (
                _run_properties(default.child("text-properties"), self._font_faces)
                if default is not None
                else RunProperties()
            )
            for layer in layers:
                merged = _run_properties(layer.child("text-properties"), self._font_faces).over(merged)
            self._run_cache[key] = merged
        return self._run_cache[key]

    def paragraph_heading_level(self, name: str | None) -> int | None:
        """제목(Title)·부제(Subtitle) 스타일과 default-outline-level이 있는 문단 스타일을 제목으로 본다."""
        for node in self.chain("paragraph", name):
            if (style_name := node.get("name")) in _TITLE_LEVELS:
                return _TITLE_LEVELS[style_name]
            outline = node.get("default-outline-level")
            if outline and outline.isdecimal() and int(outline) > 0:
                return int(outline)
        return None

    def list_level(self, list_style: str | None, level: int) -> Node | None:
        """level은 1부터 센다."""
        style = self._lists.get(list_style or "")
        if style is None:
            return None
        return next((node for node in style.children if node.get("level") == str(level)), None)

    def property_of(self, family: str, name: str | None, properties: str, attribute: str) -> str | None:
        for node in self.chain(family, name):
            holder = node.child(properties)
            if holder is not None and (value := holder.get(attribute)) is not None:
                return value
        return None
