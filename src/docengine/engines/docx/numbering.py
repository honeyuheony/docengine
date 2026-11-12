"""numbering.xml을 읽어 번호 표지 문자열을 계산한다. 번호는 문서 차례대로 세므로 부품마다 NumberCounters를 새로 둔다."""

import re
from dataclasses import dataclass

from docengine.engines.docx.styles import Styles
from docengine.engines.docx.tree import XmlNode, int_value
from docengine.model import MarkerType

_LEVEL_REFERENCE = re.compile(r"%([1-9])")
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))  # fmt: skip
_GANADA = "가나다라마바사아자차카타파하"
_CHOSUNG = "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"
#: OOXML 번호 수준은 0~8이다. 이보다 큰 값이 목록 트리를 깊게 만들지 못하게 자른다.
MAX_LEVEL = 8


@dataclass(frozen=True)
class _Level:
    number_format: str
    text: str
    start: int


@dataclass(frozen=True)
class Marker:
    text: str
    marker_type: MarkerType
    scheme: str
    level: int


def _read_level(node: XmlNode) -> _Level:
    start = int_value(node.child("start"))
    return _Level(
        node.child_value("numFmt") or "decimal", node.child_value("lvlText") or "", 1 if start is None else start
    )


def _read_levels(parent: XmlNode) -> dict[int, _Level]:
    return {int_value(node, "ilvl") or 0: _read_level(node) for node in parent.children if node.name == "lvl"}


def _alphabetic(value: int) -> str:
    letters = ""
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        letters = chr(ord("a") + remainder) + letters
    return letters


def _roman(value: int) -> str:
    letters = ""
    for amount, symbol in _ROMAN:
        count, value = divmod(value, amount)
        letters += symbol * count
    return letters


def _format_number(value: int, number_format: str) -> str:
    """표에 없는 형식(한자 수 등)은 숫자로 낸다. 표지 문자열은 글이 아니라 표시용이다."""
    if value > 0:
        match number_format:
            case "lowerLetter":
                return _alphabetic(value)
            case "upperLetter":
                return _alphabetic(value).upper()
            case "lowerRoman" if value < 4000:
                return _roman(value)
            case "upperRoman" if value < 4000:
                return _roman(value).upper()
            case "ganada":
                return _GANADA[(value - 1) % len(_GANADA)]
            case "chosung":
                return _CHOSUNG[(value - 1) % len(_CHOSUNG)]
    return str(value)


class Numbering:
    def __init__(self, root: XmlNode | None, styles: Styles) -> None:
        self._abstract: dict[str, XmlNode] = {}
        self._nums: dict[str, XmlNode] = {}
        self._styles = styles
        if root is None:
            return
        for node in root.children:
            if node.name == "abstractNum" and (abstract_id := node.attribute("abstractNumId")) is not None:
                self._abstract[abstract_id] = node
            elif node.name == "num" and (num_id := node.attribute("numId")) is not None:
                self._nums[num_id] = node

    def abstract_id(self, num_id: str) -> str | None:
        num = self._nums.get(num_id)
        abstract_id = num.child_value("abstractNumId") if num is not None else None
        linked = self._abstract.get(abstract_id or "")
        style_link = linked.child_value("numStyleLink") if linked is not None else None
        if style_link is None:
            return abstract_id
        # numStyleLink는 스타일이 가리키는 번호 정의로 건너간다. 한 번만 따라가 순환을 막는다.
        reference = self._styles.numbering_reference(style_link)
        target = self._nums.get(reference[0]) if reference else None
        return (target.child_value("abstractNumId") if target is not None else None) or abstract_id

    def level(self, num_id: str, level: int) -> _Level | None:
        num = self._nums.get(num_id)
        abstract = self._abstract.get(self.abstract_id(num_id) or "")
        if num is None or abstract is None:
            return None
        for override in num.children:
            replaced = override.child("lvl") if override.name == "lvlOverride" else None
            if replaced is not None and (int_value(override, "ilvl") or 0) == level:
                return _read_level(replaced)
        levels = _read_levels(abstract)
        return levels.get(level) or levels.get(0)

    def start_override(self, num_id: str, level: int) -> int | None:
        num = self._nums.get(num_id)
        for override in num.children if num is not None else ():
            if override.name == "lvlOverride" and (int_value(override, "ilvl") or 0) == level:
                return int_value(override.child("startOverride"))
        return None


class NumberCounters:
    def __init__(self, numbering: Numbering) -> None:
        self._numbering = numbering
        #: 같은 abstractNum을 가리키는 num은 번호를 이어 센다. startOverride가 있는 num은 처음 쓸 때 다시 시작한다.
        self._values: dict[str, dict[int, int]] = {}
        self._restarted: set[tuple[str, int]] = set()

    def next_marker(self, num_id: str, level: int) -> Marker | None:
        definition = self._numbering.level(num_id, level)
        abstract_id = self._numbering.abstract_id(num_id)
        if num_id == "0" or definition is None or abstract_id is None or definition.number_format == "none":
            return None
        values = self._values.setdefault(abstract_id, {})
        start = self._numbering.start_override(num_id, level)
        if start is not None and (num_id, level) not in self._restarted:
            self._restarted.add((num_id, level))
            values[level] = start
        else:
            values[level] = values[level] + 1 if level in values else definition.start
        for deeper in [known for known in values if known > level]:
            del values[deeper]
        if definition.number_format == "bullet":
            return Marker(definition.text, MarkerType.BULLET, "bullet", level)
        return Marker(self._label(num_id, definition, values), MarkerType.NUMBER, definition.number_format, level)

    def _label(self, num_id: str, definition: _Level, values: dict[int, int]) -> str:
        def number_at(match: re.Match[str]) -> str:
            referenced = int(match.group(1)) - 1
            level = self._numbering.level(num_id, referenced)
            start = level.start if level is not None else 1
            number_format = level.number_format if level is not None else definition.number_format
            return _format_number(values.get(referenced, start), number_format)

        return _LEVEL_REFERENCE.sub(number_at, definition.text)
