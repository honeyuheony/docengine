"""xlsx ZIP 패키지의 부품을 스트리밍으로 읽는다: 관계 파일, 통합 문서, 공유 문자열, 스타일."""

import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from docengine.engines.limits import LimitGuard
from docengine.engines.ooxml import (
    ROOT_RELATIONSHIPS,
    IgnoreText,
    Relationship,
    corrupt,
    is_true,
    local_name,
    parse_part,
    read_relationships,
    relationships_part,
    require_entry_room,
    resolve_target,
)
from docengine.engines.xlsx.number_format import BUILTIN_FORMATS
from docengine.errors import ErrorCode, ParseError
from docengine.model import CellFormat

_DEFAULT_WORKBOOK = "xl/workbook.xml"
_DEFAULT_SHARED_STRINGS = "xl/sharedStrings.xml"
_DEFAULT_STYLES = "xl/styles.xml"
_DEFAULT_THEME = "xl/theme/theme1.xml"


_PRINT_AREA_NAME = "_xlnm.Print_Area"


@dataclass(frozen=True)
class SheetEntry:
    name: str
    part: str
    hidden: bool


class _WorkbookHandler(IgnoreText):
    def __init__(self, on_entry: Callable[[], None]) -> None:
        self.date1904 = False
        self.has_print_area = False
        self.tags: list[dict[str, str]] = []
        self._on_entry = on_entry

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        if local_name == "workbookPr":
            self.date1904 = is_true(attributes.get("date1904"))
        elif local_name == "definedName" and attributes.get("name") == _PRINT_AREA_NAME:
            self.has_print_area = True
        elif local_name == "sheet":
            self._on_entry()
            self.tags.append(attributes)


@dataclass(frozen=True)
class WorkbookParts:
    sheets: tuple[SheetEntry, ...]
    date1904: bool
    shared_strings_part: str | None
    styles_part: str | None
    has_print_area: bool = False
    theme_part: str | None = None


def _workbook_part(archive: zipfile.ZipFile, names: frozenset[str], guard: LimitGuard) -> str:
    if ROOT_RELATIONSHIPS not in names:
        return _DEFAULT_WORKBOOK
    try:
        relationships = read_relationships(archive, ROOT_RELATIONSHIPS, guard)
    except ParseError as error:
        if error.code is not ErrorCode.CORRUPT:
            raise
        # 최상위 관계 파일만 깨진 문서는 관례 위치의 통합 문서를 읽어 값을 살린다.
        return _DEFAULT_WORKBOOK
    for relationship in relationships.values():
        if relationship.kind.endswith("/officeDocument") and not relationship.external:
            return resolve_target("", relationship.target)
    return _DEFAULT_WORKBOOK


def _related_part(
    relationships: dict[str, Relationship], workbook_part: str, suffix: str, default_part: str, names: frozenset[str]
) -> str | None:
    """관계 파일에 없어도 관례 위치에 부품이 있으면 쓴다. 관계를 빠뜨린 파일을 Excel도 읽기 때문이다."""
    for relationship in relationships.values():
        if relationship.kind.endswith(suffix) and not relationship.external:
            part = resolve_target(workbook_part, relationship.target)
            if part in names:
                return part
    return default_part if default_part in names else None


def read_workbook(archive: zipfile.ZipFile, guard: LimitGuard) -> WorkbookParts:
    names = frozenset(archive.namelist())
    workbook_part = _workbook_part(archive, names, guard)
    if workbook_part not in names:
        raise corrupt(f"필수 부품 {workbook_part}이 없다")
    workbook: _WorkbookHandler | None = None

    def count_sheet() -> None:
        assert workbook is not None
        require_entry_room(len(workbook.tags) + 1, guard, "시트")

    workbook = _WorkbookHandler(count_sheet)
    parse_part(archive, workbook_part, workbook, guard)
    workbook_relationships = relationships_part(workbook_part)
    if workbook_relationships not in names:
        raise corrupt(f"필수 부품 {workbook_relationships}이 없다")
    relationships = read_relationships(archive, workbook_relationships, guard)
    return WorkbookParts(
        sheets=tuple(_worksheet_entries(workbook.tags, relationships, workbook_part, names)),
        date1904=workbook.date1904,
        shared_strings_part=_related_part(
            relationships, workbook_part, "/sharedStrings", _DEFAULT_SHARED_STRINGS, names
        ),
        styles_part=_related_part(relationships, workbook_part, "/styles", _DEFAULT_STYLES, names),
        has_print_area=workbook.has_print_area,
        theme_part=_related_part(relationships, workbook_part, "/theme", _DEFAULT_THEME, names),
    )


def _worksheet_entries(
    tags: list[dict[str, str]], relationships: dict[str, Relationship], workbook_part: str, names: frozenset[str]
) -> Iterator[SheetEntry]:
    seen_names: set[str] = set()
    for tag in tags:
        relationship_id = next((v for k, v in tag.items() if local_name(k) == "id"), None)
        relationship = relationships.get(relationship_id or "")
        if relationship is None:
            raise corrupt(f"시트 {tag.get('name')}의 관계 {relationship_id}가 없다")
        # chartsheet·dialogsheet·macrosheet에는 격자가 없다.
        if not relationship.kind.endswith("/worksheet"):
            continue
        name = tag.get("name", "")
        if name in seen_names:
            raise corrupt(f"시트 이름 {name}이 두 번 나온다")
        seen_names.add(name)
        part = resolve_target(workbook_part, relationship.target)
        if part not in names:
            raise corrupt(f"시트 {name}의 부품 {part}이 없다")
        yield SheetEntry(name, part, tag.get("state", "visible") != "visible")


class SharedStringsHandler:
    """si마다 t를 잇는다. 읽기 힌트 rPh 안의 t는 셀 값이 아니다."""

    def __init__(self, guard: LimitGuard) -> None:
        self.strings: list[str] = []
        self._guard = guard
        self._pieces: list[str] = []
        self._in_item = False
        self._in_text = False
        self._phonetic_depth = 0

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        if local_name == "si":
            self._in_item = True
            self._pieces = []
        elif local_name == "rPh":
            self._phonetic_depth += 1
        elif local_name == "t" and self._in_item and not self._phonetic_depth:
            self._in_text = True

    def end(self, local_name: str) -> None:
        if local_name == "si":
            require_entry_room(len(self.strings) + 1, self._guard, "공유 문자열")
            self.strings.append("".join(self._pieces))
            self._in_item = False
        elif local_name == "rPh":
            self._phonetic_depth -= 1
        elif local_name == "t":
            self._in_text = False

    def text(self, characters: str) -> None:
        if self._in_text:
            self._pieces.append(characters)


@dataclass(frozen=True)
class CellStyle:
    number_format: str
    #: 서식이 기본값(일반·굵기 없음·기울임 없음)이면 None이다.
    cell_format: CellFormat | None


class _StylesHandler(IgnoreText):
    """numFmts·fonts·cellXfs만 읽는다. dxfs와 cellStyleXfs의 같은 이름 요소는 셀 스타일이 아니다."""

    def __init__(self, guard: LimitGuard) -> None:
        self.custom_formats: dict[int, str] = {}
        self.fonts: list[tuple[bool, bool]] = []
        self.cell_xfs: list[tuple[int, int]] = []
        self._guard = guard
        self._section: str | None = None
        self._font_flags: list[bool] | None = None

    def start(self, local_name: str, attributes: dict[str, str]) -> None:
        if local_name in ("numFmts", "fonts", "cellXfs"):
            self._section = local_name
        elif local_name in ("dxfs", "cellStyleXfs", "cellStyles"):
            self._section = None
        elif self._section == "numFmts" and local_name == "numFmt":
            require_entry_room(len(self.custom_formats) + 1, self._guard, "숫자 서식")
            format_id = _optional_int(attributes.get("numFmtId"))
            if format_id is not None:
                self.custom_formats[format_id] = attributes.get("formatCode", "General")
        elif self._section == "fonts" and local_name == "font":
            self._font_flags = [False, False]
        elif self._font_flags is not None and local_name in ("b", "i"):
            is_set = attributes.get("val") is None or is_true(attributes.get("val"))
            self._font_flags[0 if local_name == "b" else 1] = is_set
        elif self._section == "cellXfs" and local_name == "xf":
            require_entry_room(len(self.cell_xfs) + 1, self._guard, "셀 스타일")
            self.cell_xfs.append(
                (_optional_int(attributes.get("numFmtId")) or 0, _optional_int(attributes.get("fontId")) or 0)
            )

    def end(self, local_name: str) -> None:
        if local_name == "font" and self._font_flags is not None:
            require_entry_room(len(self.fonts) + 1, self._guard, "글꼴")
            self.fonts.append((self._font_flags[0], self._font_flags[1]))
            self._font_flags = None
        elif local_name in ("numFmts", "fonts", "cellXfs"):
            self._section = None


def _optional_int(attribute: str | None) -> int | None:
    if attribute is None:
        return None
    try:
        return int(attribute)
    except ValueError as error:
        raise corrupt(f"정수여야 할 속성 값이 {attribute!r}이다") from error


def _cell_style(number_format_id: int, font_id: int, handler: _StylesHandler) -> CellStyle:
    code = handler.custom_formats.get(number_format_id) or BUILTIN_FORMATS.get(number_format_id, "General")
    bold, italic = handler.fonts[font_id] if 0 <= font_id < len(handler.fonts) else (False, False)
    is_default = code == "General" and not bold and not italic
    return CellStyle(code, None if is_default else CellFormat(number_format=code, bold=bold, italic=italic))


def read_styles(archive: zipfile.ZipFile, part: str | None, guard: LimitGuard) -> tuple[CellStyle, ...]:
    if part is None:
        return ()
    handler = _StylesHandler(guard)
    parse_part(archive, part, handler, guard)
    return tuple(_cell_style(number_format_id, font_id, handler) for number_format_id, font_id in handler.cell_xfs)


def read_shared_strings(archive: zipfile.ZipFile, part: str | None, guard: LimitGuard) -> list[str]:
    if part is None:
        return []
    handler = SharedStringsHandler(guard)
    parse_part(archive, part, handler, guard)
    return handler.strings
