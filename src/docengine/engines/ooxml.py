"""OOXML ZIP 패키지 공통 부분: 부품을 스트리밍으로 읽는 파서와 관계 파일."""

import lzma
import posixpath
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import Protocol
from xml.parsers import expat

from docengine.engines.limits import LimitGuard
from docengine.errors import ErrorCode, ParseError
from docengine.model import Metadata

_CHUNK_BYTES = 1 << 16
ROOT_RELATIONSHIPS = "_rels/.rels"
_FALSE_VALUES = frozenset({"0", "false"})
_EXPAT_NO_MEMORY = expat.errors.codes[expat.errors.XML_ERROR_NO_MEMORY]


class XmlHandler(Protocol):
    def start(self, local_name: str, attributes: dict[str, str]) -> None: ...

    def end(self, local_name: str) -> None: ...

    def text(self, characters: str) -> None: ...


def local_name(qualified: str) -> str:
    return qualified.rpartition("}")[2]


def is_true(attribute: str | None) -> bool:
    return attribute is not None and attribute.strip().lower() not in _FALSE_VALUES


#: ZIP 항목을 풀 때 올라오는 오류. bzip2·LZMA로 표시한 깨진 항목은 OSError·LZMAError를 올린다(퍼징이 찾았다).
ZIP_READ_ERRORS = (
    KeyError,
    zipfile.BadZipFile,
    zlib.error,
    EOFError,
    RuntimeError,
    NotImplementedError,
    OSError,
    lzma.LZMAError,
)


def corrupt(message: str, format_name: str = "OOXML") -> ParseError:
    return ParseError(ErrorCode.CORRUPT, f"{format_name} 파일이 손상됐다: {message}")


def _member_chunks(archive: zipfile.ZipFile, name: str, guard: LimitGuard) -> Iterator[bytes]:
    with archive.open(name) as member:
        while chunk := member.read(_CHUNK_BYTES):
            guard.add_expanded(len(chunk))
            yield chunk


def parse_part(
    archive: zipfile.ZipFile, name: str, handler: XmlHandler, guard: LimitGuard, format_name: str = "OOXML"
) -> None:
    """부품을 메모리에 모으지 않고 푸는 대로 파서에 넘긴다. 풀린 크기는 넘기기 전에 상한을 본다."""

    def refuse_doctype(*_declaration: object) -> None:
        # 내부 개체 폭탄과 외부 개체 읽기를 함께 막으려고 DTD가 있는 부품은 받지 않는다.
        raise corrupt("부품에 DTD가 있다", format_name)

    depth = 0
    max_depth = guard.limits.max_xml_depth

    def on_start(name_: str, attrs: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > max_depth:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"XML 중첩이 상한 {max_depth}단계를 넘었다")
        handler.start(local_name(name_), attrs)

    def on_end(name_: str) -> None:
        nonlocal depth
        depth -= 1
        handler.end(local_name(name_))

    parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = refuse_doctype
    parser.StartElementHandler = on_start
    parser.EndElementHandler = on_end
    parser.CharacterDataHandler = handler.text
    try:
        for chunk in _member_chunks(archive, name, guard):
            parser.Parse(chunk, False)
        parser.Parse(b"", True)
    except expat.ExpatError as error:
        if error.code == _EXPAT_NO_MEMORY:
            # 바르게 짜인 XML도 이름 하나가 크면 변환 프로세스 메모리 상한에 닿는다. 엔진 프로세스가 LIMIT_EXCEEDED로 보고한다.
            raise MemoryError(f"부품 {name}을 읽다 XML 파서가 메모리를 얻지 못했다") from error
        raise corrupt(f"부품 {name}의 XML이 깨졌다: {error}", format_name) from error
    except (LookupError, ValueError) as error:
        # XML 선언의 알 수 없는 부호화 이름은 LookupError·ValueError로 올라온다(퍼징이 찾았다).
        raise corrupt(f"부품 {name}의 XML이 깨졌다: {error}", format_name) from error
    except ZIP_READ_ERRORS as error:
        raise corrupt(f"부품 {name}을 풀 수 없다: {error}", format_name) from error


CORE_PROPERTIES = "docProps/core.xml"


class _CorePropertiesHandler:
    """docProps/core.xml의 뿌리 바로 아래 요소 글을 이름별로 모은다."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self._depth = 0
        self._pieces: list[str] = []

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        self._depth += 1
        self._pieces = []

    def text(self, characters: str) -> None:
        if self._depth == 2:
            self._pieces.append(characters)

    def end(self, local_name: str) -> None:
        if self._depth == 2:
            self.values[local_name] = "".join(self._pieces).strip()
        self._depth -= 1


def with_core_properties(archive: zipfile.ZipFile, metadata: Metadata, guard: LimitGuard) -> Metadata:
    """제목·작성자·만든 날·고친 날을 메타데이터에 옮긴다. 부품이 없으면 그대로 돌려준다."""
    if CORE_PROPERTIES not in archive.namelist():
        return metadata
    handler = _CorePropertiesHandler()
    parse_part(archive, CORE_PROPERTIES, handler, guard)
    values = handler.values
    return replace(
        metadata,
        title=values.get("title") or None,
        author=values.get("creator") or None,
        created=values.get("created") or None,
        modified=values.get("modified") or None,
    )


def require_entry_room(count: int, guard: LimitGuard, what: str) -> None:
    """짧은 XML 요소가 수억 개인 파일이 메모리를 채우지 못하게 목록 길이도 칸 수 상한으로 막는다."""
    if count > guard.limits.max_records:
        raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"{what} 수가 상한 {guard.limits.max_records}개를 넘었다")


class IgnoreText:
    def text(self, characters: str) -> None:
        pass

    def end(self, local_name: str) -> None:
        pass


@dataclass(frozen=True)
class Relationship:
    kind: str
    target: str
    external: bool


class _RelationshipsHandler(IgnoreText):
    def __init__(self, on_entry: Callable[[], None]) -> None:
        self.by_id: dict[str, Relationship] = {}
        self._on_entry = on_entry

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        if local_name == "Relationship" and "Id" in attributes and "Target" in attributes:
            self._on_entry()
            self.by_id[attributes["Id"]] = Relationship(
                attributes.get("Type", ""), attributes["Target"], attributes.get("TargetMode") == "External"
            )


def resolve_target(base_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(base_part), target))


def relationships_part(part: str) -> str:
    return posixpath.join(posixpath.dirname(part), "_rels", f"{posixpath.basename(part)}.rels")


def read_relationships(archive: zipfile.ZipFile, part: str, guard: LimitGuard) -> dict[str, Relationship]:
    handler: _RelationshipsHandler | None = None

    def count_entry() -> None:
        assert handler is not None
        require_entry_room(len(handler.by_id) + 1, guard, "관계")

    handler = _RelationshipsHandler(count_entry)
    parse_part(archive, part, handler, guard)
    return handler.by_id
