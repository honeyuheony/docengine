"""docx 부품을 필요한 만큼만 담은 가벼운 XML 트리로 읽는다. 이름은 모두 로컬 이름이라 Strict 네임스페이스도 같게 읽는다."""

import zipfile
from collections.abc import Iterator

from docengine.engines.limits import LimitGuard
from docengine.engines.ooxml import corrupt, local_name, parse_part

#: 읽지 않는 부분은 트리에 담지 않아 메모리를 아낀다. 지운 글, 대체 표현, 구역 속성(머리말은 관계로 찾는다)이다.
_DROPPED_SUBTREES = frozenset({"del", "moveFrom", "Fallback", "sectPr", "instrText", "delText", "tblPr"})
#: 속성 묶음에서 엔진이 읽는 자식만 담는다. szCs·lang·tcW처럼 읽지 않는 속성이 큰 문서의 메모리를 차지하기 때문이다.
_READ_PROPERTIES = {
    "rPr": frozenset(
        {"b", "i", "strike", "dstrike", "vanish", "u", "color", "rFonts", "sz", "vertAlign", "rStyle", "nor"}
    ),
    "pPr": frozenset({"pStyle", "numPr", "outlineLvl", "rPr"}),
    "tcPr": frozenset({"gridSpan", "vMerge"}),
    "trPr": frozenset({"gridBefore", "gridAfter", "tblHeader"}),
}
_TEXT_NODE = "t"
_NO_ATTRIBUTES: dict[str, str] = {}


_NO_CHILDREN: list["XmlNode"] = []


class XmlNode:
    """attributes와 빈 children은 노드끼리 공유하므로 읽기만 한다. 채우는 곳은 _TreeHandler뿐이다."""

    __slots__ = ("attributes", "children", "name", "text")

    def __init__(self, name: str, attributes: dict[str, str]) -> None:
        self.name = name
        self.attributes = attributes
        self.children: list[XmlNode] = _NO_CHILDREN
        self.text = ""

    def child(self, name: str) -> "XmlNode | None":
        return next((node for node in self.children if node.name == name), None)

    def attribute(self, name: str) -> str | None:
        return self.attributes.get(name)

    def child_value(self, name: str) -> str | None:
        node = self.child(name)
        return None if node is None else node.attributes.get("val")

    def iter_descendants(self) -> Iterator["XmlNode"]:
        for node in self.children:
            yield node
            yield from node.iter_descendants()


def int_value(node: XmlNode | None, name: str = "val") -> int | None:
    if node is None or (raw := node.attributes.get(name)) is None:
        return None
    try:
        return int(raw)
    except ValueError as error:
        raise corrupt(f"{node.name}의 {name} 값 {raw!r}이 정수가 아니다") from error


class _TreeHandler:
    def __init__(self, guard: LimitGuard, all_text: bool) -> None:
        self.root: XmlNode | None = None
        self._guard = guard
        self._all_text = all_text
        self._stack: list[XmlNode] = []
        self._dropped_depth = 0
        self._pieces: list[str] = []
        self._shared_attributes: dict[tuple[tuple[str, str], ...], dict[str, str]] = {}

    def start(self, local_name_: str, attributes: dict[str, str]) -> None:
        parent = self._stack[-1] if self._stack else None
        if self._dropped_depth or local_name_ in _DROPPED_SUBTREES or _is_unread_property(parent, local_name_):
            self._dropped_depth += 1
            return
        self._guard.add_records()
        node = XmlNode(local_name_, self._short_attributes(attributes))
        if parent is None:
            self.root = node
        elif parent.children is _NO_CHILDREN:
            parent.children = [node]
        else:
            parent.children.append(node)
        self._stack.append(node)

    def _short_attributes(self, attributes: dict[str, str]) -> dict[str, str]:
        if not attributes:
            return _NO_ATTRIBUTES
        kept = tuple(
            (short, value)
            for short, value in ((local_name(key), value) for key, value in attributes.items())
            if not short.startswith("rsid")
        )
        return self._shared_attributes.setdefault(kept, dict(kept))

    def end(self, local_name_: str) -> None:
        if self._dropped_depth:
            self._dropped_depth -= 1
            return
        node = self._stack.pop()
        if self._pieces:
            node.text = "".join(self._pieces).strip() if self._all_text else "".join(self._pieces)
            self._pieces = []

    def text(self, characters: str) -> None:
        # t 밖의 글(들여쓰기 공백 등)은 모으지 않아 공백으로 부풀린 부품이 메모리를 채우지 못한다.
        if not self._dropped_depth and self._stack and (self._all_text or self._stack[-1].name == _TEXT_NODE):
            self._pieces.append(characters)


def _is_unread_property(parent: XmlNode | None, name: str) -> bool:
    read = _READ_PROPERTIES.get(parent.name) if parent is not None else None
    return read is not None and name not in read


def read_tree(archive: zipfile.ZipFile, part: str, guard: LimitGuard, all_text: bool = False) -> XmlNode:
    """all_text가 거짓이면 글은 t 요소의 것만 담는다. docProps처럼 요소 글을 값으로 쓰는 부품은 참으로 읽는다."""
    handler = _TreeHandler(guard, all_text)
    parse_part(archive, part, handler, guard)
    if handler.root is None:
        raise corrupt(f"부품 {part}에 뿌리 요소가 없다")
    return handler.root
