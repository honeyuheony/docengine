"""LibreOffice에 넘길 docx에서 Word와 다르게 배치되는 표 설정을 Word의 배치대로 고친 사본을 만든다(쪽 보기 전용).

문서 모델은 원본을 읽는다. 원본 바이트에서 고칠 태그만 바꿔 접두어·mc:Ignorable 같은 나머지 표기를 그대로 둔다.
"""

import io
import re
import zipfile
from dataclasses import dataclass, field
from xml.parsers import expat

from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, open_zip_archive
from docengine.engines.ooxml import ZIP_READ_ERRORS
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode

_WORD_NAMESPACES = frozenset(
    {"http://schemas.openxmlformats.org/wordprocessingml/2006/main", "http://purl.oclc.org/ooxml/wordprocessingml/main"}
)
#: Word가 한 줄 굵기로 세는 입체 테두리다. LibreOffice 26.2는 두 줄로 그려 칸 간격이 없는 표의 행마다 테두리 하나만큼 높다.
_THREE_D_BORDERS = frozenset({"outset", "inset"})
_BORDER_SIDES = frozenset({"top", "left", "bottom", "right", "start", "end", "insideH", "insideV"})
_BORDER_GROUPS = frozenset({"tcBorders", "tblBorders"})
#: 속성 값 안의 「>」를 건너뛰고 시작 태그 끝까지 맞춘다.
_TAG_BODY = re.compile(rb"""(?:[^>"']|"[^"]*"|'[^']*')*>""")
_THREE_D_VALUE = re.compile(rb"""(:val\s*=\s*)(["'])(?:outset|inset)\2""")


@dataclass
class _Table:
    floating: bool = False
    spacing: bool = False
    style: str | None = None
    header_spans: list[tuple[int, int]] = field(default_factory=list)
    border_tags: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class _TableStyles:
    based_on: dict[str, str] = field(default_factory=dict)
    with_spacing: set[str] = field(default_factory=set)
    default: str | None = None

    def has_spacing(self, style: str | None) -> bool:
        seen: set[str] = set()
        current = style if style is not None else self.default
        while current is not None and current not in seen:
            if current in self.with_spacing:
                return True
            seen.add(current)
            current = self.based_on.get(current)
        return False


def match_word_table_layout(data: bytes, guard: LimitGuard | None = None) -> bytes:
    """Word와 배치가 다른 표 설정이 없으면 data를 그대로 돌려준다."""
    active_guard = guard or LimitGuard(DEFAULT_LIMITS[FormatCode.DOCX])
    try:
        with open_zip_archive(data, active_guard.limits) as archive:
            changed: dict[str, bytes] = {}
            styles: _TableStyles | None = None
            for info in archive.infolist():
                if not info.filename.endswith(".xml") or info.is_dir():
                    continue
                raw = active_guard.read_zip_member(archive, info)
                if not _has_markers(raw):
                    continue
                styles = styles or _table_styles(archive, active_guard)
                rewritten_part = _rewrite_part(raw, styles, active_guard.limits.max_xml_depth)
                if rewritten_part != raw:
                    changed[info.filename] = rewritten_part
            if not changed:
                return data
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as rewritten:
                for info in archive.infolist():
                    content = (
                        changed[info.filename]
                        if info.filename in changed
                        else active_guard.read_zip_member(archive, info)
                    )
                    rewritten.writestr(info, content)
    except (*ZIP_READ_ERRORS, expat.ExpatError, _Unrewritable):
        # 고치지 못하는 패키지는 원본 그대로 넘긴다. 문서 모델은 이미 원본으로 읽었고, LibreOffice가 받던 입력과 같다.
        return data
    return output.getvalue()


class _Unrewritable(Exception):
    """바이트 위치로 고칠 수 없는 부품(UTF-8이 아닌 인코딩, DTD가 있는 부품)을 만나면 올린다."""


def _has_markers(raw: bytes) -> bool:
    return (b"tblpPr" in raw and b"tblHeader" in raw) or b"outset" in raw or b"inset" in raw


def _parser() -> expat.XMLParserType:
    parser = expat.ParserCreate(namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def refuse_doctype(*_declaration: object) -> None:
        raise _Unrewritable("DTD")

    parser.StartDoctypeDeclHandler = refuse_doctype
    return parser


def _word_name(qualified: str) -> str | None:
    namespace, _, local = qualified.rpartition("}")
    return local if namespace in _WORD_NAMESPACES else None


def _table_styles(archive: zipfile.ZipFile, guard: LimitGuard) -> _TableStyles:
    styles = _TableStyles()
    names = [name for name in archive.namelist() if name.endswith("/styles.xml")]
    if not names:
        return styles
    parser = _parser()
    max_depth = guard.limits.max_xml_depth
    path: list[str | None] = []
    # 열린 w:style마다 표 스타일이면 그 id를, 아니면 None을 쌓는다.
    open_styles: list[str | None] = []

    def start(qualified: str, attributes: dict[str, str]) -> None:
        if len(path) >= max_depth:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"XML 중첩이 상한 {max_depth}단계를 넘었다")
        local = _word_name(qualified)
        values = {key.rpartition("}")[2]: value for key, value in attributes.items()}
        table_style = open_styles[-1] if open_styles else None
        if local == "style":
            style_id = values.get("styleId", "") if values.get("type") == "table" else None
            open_styles.append(style_id)
            if style_id is not None and values.get("default") in {"1", "true", "on"}:
                styles.default = style_id
        elif table_style is not None and local == "basedOn" and path[-1] == "style":
            styles.based_on[table_style] = values.get("val", "")
        elif table_style is not None and local == "tblCellSpacing":
            styles.with_spacing.add(table_style)
        path.append(local)

    def end(qualified: str) -> None:
        if path.pop() == "style":
            open_styles.pop()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(guard.read_zip_member(archive, names[0]), True)
    return styles


def _rewrite_part(raw: bytes, styles: _TableStyles, max_depth: int) -> bytes:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or re.match(
        rb"<\?xml[^>]*encoding=[\"'](?!utf-8)", raw, re.IGNORECASE
    ):
        raise _Unrewritable("UTF-8이 아닌 부품")
    parser = _parser()
    path: list[str | None] = []
    tables: list[_Table] = []
    open_headers: list[int] = []
    edits: list[tuple[int, int, bytes]] = []

    def tag_end(start: int) -> int:
        match = _TAG_BODY.match(raw, start + 1)
        if match is None:
            raise _Unrewritable("시작 태그 끝을 찾지 못했다")
        return match.end()

    def start(qualified: str, attributes: dict[str, str]) -> None:
        if len(path) >= max_depth:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"XML 중첩이 상한 {max_depth}단계를 넘었다")
        local = _word_name(qualified)
        parent = path[-1] if path else None
        grandparent = path[-2] if len(path) > 1 else None
        if local == "tbl":
            tables.append(_Table())
        elif tables and local is not None:
            table = tables[-1]
            begin = parser.CurrentByteIndex
            if local == "tblpPr" and parent == "tblPr" and grandparent == "tbl":
                table.floating = True
            elif local == "tblStyle" and parent == "tblPr" and grandparent == "tbl":
                table.style = next((v for k, v in attributes.items() if k.endswith("}val")), None)
            elif local == "tblCellSpacing":
                table.spacing = True
            elif local == "tblHeader" and parent == "trPr":
                end = tag_end(begin)
                if raw[end - 2 : end - 1] == b"/":
                    table.header_spans.append((begin, end))
                else:
                    open_headers.append(begin)
            elif local in _BORDER_SIDES and parent in _BORDER_GROUPS:
                value = next((v for k, v in attributes.items() if k.endswith("}val")), None)
                if value in _THREE_D_BORDERS:
                    table.border_tags.append((begin, tag_end(begin)))
        path.append(local)

    def end(qualified: str) -> None:
        local = path.pop()
        if local == "tblHeader" and open_headers and tables:
            begin = open_headers.pop()
            close = raw.index(b">", parser.CurrentByteIndex) + 1
            tables[-1].header_spans.append((begin, close))
        elif local == "tbl" and tables:
            edits.extend(_table_edits(tables.pop(), styles, raw))

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(raw, True)
    out = bytearray(raw)
    for begin, finish, replacement in sorted(edits, reverse=True):
        out[begin:finish] = replacement
    return bytes(out)


def _table_edits(table: _Table, styles: _TableStyles, raw: bytes) -> list[tuple[int, int, bytes]]:
    edits: list[tuple[int, int, bytes]] = []
    # Word는 글 둘러싸기가 켜진(떠 있는) 표에서 머리글 행을 반복하지 않는다. 근거: govuk Customs 정답 PDF에서 25쪽에 시작한 떠 있는 표의 26~35쪽에 머리글 행이 없다.
    if table.floating:
        edits.extend((begin, finish, b"") for begin, finish in table.header_spans)
    # 근거: govuk Non_Preferential 정답의 행 간격이 outset 테두리 하나(0.75pt)만 더한 값이다. 칸 간격을 적은 bug59058 표는 둘을 더했다.
    if not table.spacing and not styles.has_spacing(table.style):
        edits.extend(
            (begin, finish, _THREE_D_VALUE.sub(rb"\1\2single\2", raw[begin:finish], count=1))
            for begin, finish in table.border_tags
        )
    return edits
