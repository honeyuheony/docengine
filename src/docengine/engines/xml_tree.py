"""ZIP 패키지의 XML 부품을 글과 요소의 순서를 지키는 트리로 읽는다. 이름은 모두 로컬 이름이다. pptx·ODF가 함께 쓴다."""

import zipfile
from collections.abc import Iterator

from docengine.engines.limits import DEFAULT_MAX_XML_DEPTH, LimitGuard
from docengine.engines.ooxml import corrupt, local_name, parse_part
from docengine.errors import ErrorCode, ParseError

#: limits.DEFAULT_MAX_XML_DEPTH와 같은 값. 측정 근거는 limits.py에 적는다.
MAX_XML_DEPTH = DEFAULT_MAX_XML_DEPTH


class Node:
    __slots__ = ("attributes", "content", "name")

    def __init__(self, name: str, attributes: dict[str, str]) -> None:
        self.name = name
        self.attributes = attributes
        self.content: list[Node | str] = []

    @property
    def children(self) -> Iterator["Node"]:
        return (item for item in self.content if isinstance(item, Node))

    def child(self, name: str) -> "Node | None":
        return next((node for node in self.children if node.name == name), None)

    def children_named(self, *names: str) -> Iterator["Node"]:
        return (node for node in self.children if node.name in names)

    def get(self, attribute: str) -> str | None:
        return self.attributes.get(attribute)

    def descendants(self) -> Iterator["Node"]:
        for node in self.children:
            yield node
            yield from node.descendants()

    def text(self) -> str:
        """자기와 후손의 글을 문서 차례대로 잇는다."""
        return "".join(item if isinstance(item, str) else item.text() for item in self.content)


class _TreeHandler:
    def __init__(self, guard: LimitGuard, keep_space_in: frozenset[str]) -> None:
        self.root: Node | None = None
        self._guard = guard
        self._keep_space_in = keep_space_in
        self._stack: list[Node] = []
        self._pieces: list[str] = []
        self._shared_attributes: dict[tuple[tuple[str, str], ...], dict[str, str]] = {}

    def start(self, name: str, attributes: dict[str, str]) -> None:
        self._flush()
        max_depth = self._guard.limits.max_xml_depth
        if len(self._stack) >= max_depth:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"XML 중첩이 상한 {max_depth}단계를 넘었다")
        self._guard.add_records()
        node = Node(name, self._short_attributes(attributes))
        if self._stack:
            self._stack[-1].content.append(node)
        else:
            self.root = node
        self._stack.append(node)

    def end(self, name: str) -> None:
        self._flush()
        self._stack.pop()

    def text(self, characters: str) -> None:
        self._pieces.append(characters)

    def _flush(self) -> None:
        if not self._pieces:
            return
        joined = "".join(self._pieces)
        self._pieces = []
        # 요소 사이 들여쓰기 공백을 담지 않아 공백으로 부풀린 부품이 메모리를 채우지 못한다.
        if self._stack and (self._stack[-1].name in self._keep_space_in or joined.strip()):
            self._stack[-1].content.append(joined)

    def _short_attributes(self, attributes: dict[str, str]) -> dict[str, str]:
        kept = tuple((local_name(key), value) for key, value in attributes.items())
        return self._shared_attributes.setdefault(kept, dict(kept))


def read_tree(
    archive: zipfile.ZipFile,
    part: str,
    guard: LimitGuard,
    keep_space_in: frozenset[str] = frozenset({"t"}),
    format_name: str = "OOXML",
) -> Node:
    """keep_space_in에 든 요소 바로 아래의 글은 공백뿐이어도 담는다. 나머지 요소의 공백뿐인 글은 버린다."""
    handler = _TreeHandler(guard, keep_space_in)
    parse_part(archive, part, handler, guard, format_name)
    if handler.root is None:
        raise corrupt(f"부품 {part}에 뿌리 요소가 없다", format_name)
    return handler.root


def as_int(value: str | None, default: int) -> int:
    """파일에 적힌 수치가 깨졌으면 기본값으로 읽는다. 글을 잃지 않는 쪽을 고른다."""
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default
