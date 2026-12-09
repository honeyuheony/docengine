"""docparse.chunk.merge. OKF 요소 목록을 docengine 요소로 되돌려 docengine 청크 규칙(docs/spec/chunk.md)으로 나눈다.
그래서 agent-w가 dataclasses.replace로 고친 요소와 손으로 만든 문서도 그대로 나뉜다. 차이: docs/compat/mapping.md"""

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import PurePath
from typing import cast

from docengine.api import chunk
from docengine.errors import ParseError
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Border,
    Borders,
    Canonical,
    CellInfo,
    Document,
    EngineLog,
    HeadingInfo,
    HeadingSource,
    IdStability,
    Kind,
    Metadata,
    Method,
    TableInfo,
)
from docengine.model import (
    Element as CanonicalElement,
)
from docengine.model.grid import GridBudget, grid_slots
from docparse._gap import logged_gap
from docparse._headings import title_like_list_line
from docparse.chunk.model import Chunk
from docparse.document import Element, ElementKind, OkfDocument
from docparse.extractors.select import translate_parse_error
from docparse.render import INDENT, edged_table_rows, indented_lines, list_depths

_NO_LINE = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_LINE, _NO_LINE, _NO_LINE, _NO_LINE)
_TEXT_STYLES = ("markdown", "plain")
_GFM_RULE = re.compile(r"^\|(?: --- \|)+$")
_GFM_RULE_LINE = re.compile(_GFM_RULE.pattern, re.MULTILINE)
#: 청크에 이 밖의 글자가 하나도 없으면 표 테두리와 구분 줄 조각뿐이라 내용이 없다.
_CONTENT = re.compile(r"[^\s|\-]")
#: 파이프 표 행의 칸 경계. 칸 글 안의 「|」는 md가 「\|」로 이스케이프한다.
_CELL_BORDER = re.compile(r"(?<!\\)\|")
#: 칸 안 줄바꿈 표지. docengine md는 글자 「<」를 「\<」로 이스케이프하므로 이스케이프되지 않은 <br>은 칸 줄바꿈뿐이다.
_CELL_BREAK = re.compile(r"(?<!\\)((?:\\\\)*)<br>")
_HEADING_MARK = re.compile(r"^#{1,6} ", re.MULTILINE)
_STRONG_LINE = re.compile(r"^\*\*(.*)\*\*$", re.MULTILINE)
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
#: plain 청크의 개조식 들여쓰기 한 단계를 md에 실어 보내는 표지. docengine md는 줄 앞 공백을 걷으므로 공백이 아닌 사용자 정의 영역 글자를
#: INDENT와 같은 길이로 쓰고 plain_text가 줄 앞에서만 되돌린다. 줄 앞에 이 두 글자를 그대로 쓴 원문은 빈칸으로 바뀐다(알려진 한계).
_INDENT_MARK = "\ue000\ue0ff"
_LEADING_INDENT_MARKS = re.compile(f"^(?:{_INDENT_MARK})+", re.MULTILINE)


def _canonical_element(element_id: str, kind: Kind, text: str | None = None, **fields: object) -> CanonicalElement:
    return CanonicalElement(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), text=text, **fields)  # type: ignore[arg-type]


def _table_element(element_id: str, element: Element, budget: GridBudget) -> CanonicalElement:
    """칸마다 한 문단(칸 안 줄바꿈 그대로)이고 병합으로 덮인 자리는 빈 칸인 표. docengine md는 이런 표를 파이프 표로 낸다.

    근거: 2차 대조에서 docparse markdown 청크는 병합 칸이 있는 표도 파이프 표로, 칸 안 줄바꿈을 <br>로 냈다. 덮인 자리를 비우는 것은 추론이다.
    """
    table = element.table
    assert table is not None
    spans = [(cell.start_row, cell.start_col, cell.row_span, cell.col_span) for cell in table.cells]
    # 요소 목록은 호출자가 직접 만들 수 있어, 격자를 만들기 전에 docengine과 같은 기준으로 막는다.
    try:
        budget.add(grid_slots(table.num_rows, table.num_cols, spans), len(table.cells), "표")
    except ParseError as error:
        raise translate_parse_error(error) from error
    rows = max(table.num_rows, *(row + 1 for row, _, _, _ in spans), 1)
    cols = max(table.num_cols, *(col + 1 for _, col, _, _ in spans), 1)
    lines: dict[tuple[int, int], list[str]] = {}
    for cell in table.cells:
        # 칸 안의 이어진 공백은 render_text처럼 하나로 줄이고, 빈 줄은 md 칸에서 뜻이 없어 뺀다.
        shown = (" ".join(line.split()) for line in cell.text.split("\n"))
        lines.setdefault((cell.start_row, cell.start_col), []).extend(line for line in shown if line)
    cells = []
    for row in range(rows):
        for col in range(cols):
            cell_id = f"{element_id}/r{row}c{col}"
            text = "\n".join(lines.get((row, col), ()))
            paragraph = (_canonical_element(f"{cell_id}/p0", Kind.PARAGRAPH, text),) if text else ()
            info = CellInfo(row, col, 1, 1, False, _NO_BORDERS)
            cells.append(_canonical_element(cell_id, Kind.TABLE_CELL, cell=info, children=paragraph))
    return _canonical_element(element_id, Kind.TABLE, table=TableInfo(rows, cols), children=tuple(cells))


def _canonical_parts(elements: list[Element], *, indent_lists: bool = False) -> list[list[CanonicalElement]]:
    """요소 i는 id "e{i}"(표 칸은 "e{i}/…")가 된다. 그림은 캡션 글만 남긴다(docparse 청크의 그림 표기를 모른다).

    indent_lists면 개조식 항목 문단 줄 앞에 render_text와 같은 깊이의 들여쓰기 표지를 넣는다(plain 청크, 3차 대조 부록 A 2.10).
    """
    parts: list[list[CanonicalElement]] = []
    budget = GridBudget()
    depths = list_depths(elements) if indent_lists else [None] * len(elements)
    for number, (element, depth) in enumerate(zip(elements, depths, strict=True)):
        element_id = f"e{number}"
        part: list[CanonicalElement] = []
        if _is_heading(element):
            heading = HeadingInfo(element.level or 1, HeadingSource.PARAGRAPH_STYLE)
            part.append(_canonical_element(element_id, Kind.HEADING, element.text, heading=heading))
        elif element.kind == ElementKind.TABLE and element.table is not None:
            part.append(_table_element(element_id, element, budget))
        elif element.kind != ElementKind.IMAGE and element.text.strip():
            text = element.text if depth is None else "\n".join(indented_lines(element.text, depth, _INDENT_MARK))
            part.append(_canonical_element(element_id, Kind.PARAGRAPH, text))
        if element.kind in (ElementKind.TABLE, ElementKind.IMAGE) and element.caption:
            part.append(_canonical_element(f"{element_id}/caption", Kind.PARAGRAPH, element.caption))
        parts.append(part)
    return parts


def _is_heading(element: Element) -> bool:
    return element.kind == ElementKind.HEADING and bool(element.text.strip())


def _canonical(elements: list[Element]) -> Canonical:
    return _canonical_of([canonical for part in _canonical_parts(elements) for canonical in part])


def _canonical_of(body: list[CanonicalElement]) -> Canonical:
    return Canonical(
        SCHEMA_VERSION,
        RESULT_VERSION,
        Metadata(),
        Document(tuple(body), (), (), (), 0.0),
        (),
        EngineLog((), False, ()),
        IdStability.SOURCE,
        (),
    )


def _without_cell_breaks(text: str) -> str:
    return _CELL_BREAK.sub(r"\1 ", text)


def _plain_row(line: str) -> str:
    cells = _CELL_BORDER.split(line)[1:]
    # docengine이 긴 행을 글 조각으로 나누면 첫 조각은 끝 「|」 없이 끝난다. 그 마지막 칸 글도 남긴다.
    closed = not cells[-1].strip()
    shown = " | ".join(" ".join(_without_cell_breaks(cell).split()) for cell in (cells[:-1] if closed else cells))
    return f"| {shown} |" if closed else f"| {shown}"


def plain_text(markdown: str) -> str:
    """제목·강조 표지와 이스케이프를 걷고 빈 줄을 뺀다. 표는 render_text처럼 행마다 「| 칸 | 칸 |」와 머리 행 뒤 구분 줄이다.

    근거: 2차 대조 계약 JSON에서 docparse plain 청크의 줄 모양(빈 줄 0, 표 행과 구분 줄)이 render_text와 같았다.
    """
    lines = []
    for line in markdown.replace("  \n", "\n").split("\n"):
        if not line.strip():
            continue
        if line.startswith("| ") and not _GFM_RULE.match(line):
            lines.append(_plain_row(line))
        else:
            # docengine이 긴 표 행을 나눈 둘째 조각부터는 「| 」로 시작하지 않는다. 그 안의 칸 줄바꿈도 공백 하나로 바꾼다.
            lines.append(_without_cell_breaks(line))
    text = _STRONG_LINE.sub(r"\1", _HEADING_MARK.sub("", "\n".join(lines)))
    text = _LEADING_INDENT_MARKS.sub(lambda marks: INDENT * (len(marks.group()) // len(_INDENT_MARK)), text)
    return _ESCAPED.sub(r"\1", text)


def _has_content(text: str, start: int, end: int) -> bool:
    return _CONTENT.search(text, start, end) is not None


def _cut_candidates(text: str, limit: int) -> Iterator[int]:
    """앞 조각이 limit 글자 이하가 되는 자를 위치를 선호 순서로 낸다: 줄 경계, 구분 줄 밖의 공백 앞뒤."""
    if text[limit] == "\n":
        yield limit
    newline = text.rfind("\n", 0, limit)
    while newline >= 0:
        yield newline + 1
        newline = text.rfind("\n", 0, newline)
    rules = [match.span() for match in _GFM_RULE_LINE.finditer(text) if match.start() < limit]
    for cut in range(limit, 0, -1):
        at_space = text[cut - 1] == " " or (cut == limit and text[cut] == " ")
        if at_space and not any(start < cut < end for start, end in rules):
            yield cut


def _line_cut(text: str, limit: int) -> Iterator[str]:
    """줄 경계에서 자르고, 한 줄이 limit보다 길 때만 그 줄의 공백에서 자른다. 글자는 잃지 않는다.

    앞뒤 어느 쪽도 내용 없는 조각(공백·「|」·「-」뿐)이 되지 않는 위치만 쓰고, 그런 위치가 없으면 limit에서 자른다.
    """
    while len(text) > limit:
        usable = (
            cut
            for cut in _cut_candidates(text, limit)
            if _has_content(text, 0, cut) and _has_content(text, cut, len(text))
        )
        cut = next(usable, limit)
        yield text[:cut]
        text = text[cut:]
    if text:
        yield text


#: docparse 청크 하한이다. 3차 대조 부록에 따르면 이보다 짧은 절은 다음 절 앞에, 다음 절이 없으면 앞 절 뒤에 붙는다.
_FLOOR = 80


@dataclass(frozen=True)
class _Record:
    """docengine 청크 기록 하나의 markdown 글과 그 글이 나온 요소 번호를 담는다."""

    markdown: str
    numbers: frozenset[int]


#: 제목 경계로 나눈 절 하나의 기록 목록이다. 하한으로 합친 절은 이것의 목록이다.
_Section = list[_Record]


def _subsection_numbers(numbers: list[int], elements: list[Element]) -> list[list[int]]:
    """상한을 넘는 절을 제목처럼 읽히는 「1.」·「가.」 번호 문단마다 나눈다. 추론: 6차 대조 입찰 공고의 상한을 넘는 세 절에서 docparse 청크 경계 9곳과 맞는다."""
    subsections: list[list[int]] = [[]]
    for number in numbers:
        element = elements[number]
        starts = element.kind == ElementKind.PARAGRAPH and title_like_list_line(element.text)
        if starts and subsections[-1]:
            subsections.append([])
        subsections[-1].append(number)
    return subsections


def _section_numbers(elements: list[Element]) -> list[list[int]]:
    """제목마다 절을 새로 연다. 양식 머리말로 표시한 요소(in_metadata)는 어느 절에도 넣지 않는다."""
    sections: list[list[int]] = [[]]
    for number, element in enumerate(elements):
        if element.in_metadata:
            continue
        if _is_heading(element) and sections[-1]:
            sections.append([])
        sections[-1].append(number)
    return [numbers for numbers in sections if numbers]


def _level_markers(parts: list[list[CanonicalElement]]) -> list[CanonicalElement]:
    """문서에 있는 제목 단계마다 글 없는 제목을 하나씩 만든다. docengine md는 글 없는 제목을 그리지 않지만 `#` 수를 정할 때 단계로 센다."""
    levels = sorted({element.heading.level for part in parts for element in part if element.heading})
    return [
        _canonical_element(f"level{level}", Kind.HEADING, "", heading=HeadingInfo(level, HeadingSource.PARAGRAPH_STYLE))
        for level in levels
    ]


def _records(
    numbers: list[int], parts: list[list[CanonicalElement]], level_markers: list[CanonicalElement], ceiling: int
) -> _Section:
    """절 하나만 docengine으로 나눈다. 절 안에는 맨 앞 말고 제목이 없어 docengine이 다른 절과 합치지 않는다."""
    # 단계 표지를 함께 넣어야 절마다 따로 그려도 제목의 `#` 수가 문서 전체로 그린 것과 같다.
    body = [*level_markers, *(canonical for number in numbers for canonical in parts[number])]
    return [
        _Record(
            cast(str, record["text"]),
            frozenset(int(element_id.split("/")[0][1:]) for element_id in cast(list[str], record["element_ids"])),
        )
        for record in chunk(_canonical_of(body), ceiling=ceiling, context_header=False)
    ]


def _joined(records: Iterable[_Record]) -> str:
    return "\n\n".join(record.markdown for record in records)


def _settle_short_sections(sections: list[list[_Section]], size: Callable[[str], int]) -> list[list[_Section]]:
    """하한보다 짧은 절을 다음 절 앞에, 다음 절이 없으면 앞 절 뒤에 붙인다. 붙일 때마다 처음부터 다시 본다."""

    def measured(group: list[_Section]) -> int:
        return size(_joined(record for section in group for record in section))

    sizes = [measured(group) for group in sections]
    while len(sections) > 1:
        short = next((index for index, value in enumerate(sizes) if value < _FLOOR), None)
        if short is None:
            break
        first = short if short + 1 < len(sections) else short - 1
        merged = sections[first] + sections[first + 1]
        sections[first : first + 2] = [merged]
        sizes[first : first + 2] = [measured(merged)]
    return sections


def _packs(group: list[_Section], ceiling: int, size: Callable[[str], int]) -> list[list[_Record]]:
    """절 안의 docengine 기록은 그대로 두고, 하한으로 붙인 절의 이음매만 상한 안이면 한 청크로 잇는다."""
    packs: list[list[_Record]] = []
    for section in group:
        for index, record in enumerate(section):
            if index == 0 and packs and size(_joined([*packs[-1], record])) <= ceiling:
                packs[-1].append(record)
            else:
                packs.append([record])
    return packs


def _chunk_path(members: list[Element]) -> tuple[str, ...]:
    """청크에 든 첫 비제목 요소의 절 경로를 낸다. 제목뿐인 청크는 마지막 제목까지의 경로를 낸다(forms JSON 세 양식에서 추론했다)."""
    for member in members:
        if not _is_heading(member):
            return tuple(member.section_path)
    return (*members[-1].section_path, members[-1].text)


def chunk_document(document: OkfDocument, *, ceiling: int = 1200, text_style: str = "markdown") -> list[Chunk]:
    """절(제목)마다 청크를 끊고 하한보다 짧은 절만 이웃 절에 붙인다. 상한보다 긴 절은 하위 절로 나눈 뒤 docengine 규칙으로 안에서 나눈다."""
    if text_style not in _TEXT_STYLES:
        raise logged_gap(
            f"docparse.chunk_document(text_style={text_style!r})",
            "markdown·plain 밖의 text_style 값이 무엇을 내는지",
            "docparse chunk.merge의 text_style 처리",
        )
    return [
        chunk
        for members, whole in _uncut_chunks(document, ceiling, text_style)
        for chunk in _chunks(document, members, whole, ceiling)
    ]


def _uncut_chunks(document: OkfDocument, ceiling: int, text_style: str) -> list[tuple[list[Element], str]]:
    """줄 경계에서 자르기 전의 청크마다 그 청크에 든 요소 목록과 글을 짝으로 낸다."""
    elements = list(document.elements)
    parts = _canonical_parts(elements, indent_lists=text_style == "plain")
    style = _style(text_style, elements)

    def size(markdown: str) -> int:
        return len(style(markdown))

    # 머리말로 표시한 제목은 청크에 들지 않으므로 `#` 수를 정하는 단계에서도 뺀다.
    markers = _level_markers([part for part, element in zip(parts, elements, strict=True) if not element.in_metadata])
    sections: list[list[_Section]] = []
    for numbers in _section_numbers(elements):
        records = _records(numbers, parts, markers, ceiling)
        subsections = _subsection_numbers(numbers, elements) if size(_joined(records)) > ceiling else [numbers]
        if len(subsections) == 1:
            sections.append([records])
            continue
        # 하위 절은 절처럼 하한으로만 서로 붙고, 짧은 끝 하위 절은 다음 절이 아니라 같은 절의 앞 하위 절에 붙는다(추론).
        sections.extend(_settle_short_sections([[_records(sub, parts, markers, ceiling)] for sub in subsections], size))
    uncut = []
    for group in _settle_short_sections(sections, size):
        for pack in _packs(group, ceiling, size):
            numbers = sorted({number for record in pack for number in record.numbers})
            uncut.append(([elements[number] for number in numbers], style(_joined(pack))))
    return uncut


def _style(text_style: str, elements: list[Element]) -> Callable[[str], str]:
    if text_style != "plain":
        return str
    budget = GridBudget()
    edged: dict[str, str] = {}
    for element in elements:
        if element.kind == ElementKind.TABLE and element.table is not None:
            edged.update(edged_table_rows(element.table, budget))
    if not edged:
        return plain_text
    # md 정본은 markdown 청크와 같게 두어 docengine이 표를 같은 자리에서 나누고, 칸 앞뒤 빈칸은 plain 글에서 render_text 행으로 되돌린다.
    # 상한보다 길어 docengine이 조각낸 행은 되돌리지 않는다(알려진 한계).
    return lambda markdown: "\n".join(edged.get(line, line) for line in plain_text(markdown).split("\n"))


def _chunks(document: OkfDocument, members: list[Element], whole: str, ceiling: int) -> list[Chunk]:
    path = _chunk_path(members)
    pages = [member.page for member in members]
    known_pages = [page for page in pages if page is not None]
    # docengine은 상한보다 긴 파이프 표 머리 행을 자르지 않고 낸다. 표 행이 조각나지 않게 줄 경계부터 본다.
    return [
        Chunk(
            text=text,
            source_name=PurePath(document.source).name,
            source_kind=document.source_kind,
            doc_id=document.doc_id,
            role=document.role.value if document.role is not None else None,
            heading_text=path[-1] if path else None,
            section_path=path,
            # docparse 규칙: 쪽을 모르는 요소가 하나라도 섞이면 null(회사 출력 비교의 청크 대응표).
            page_start=min(known_pages) if len(known_pages) == len(pages) else None,
            page_end=max(known_pages) if len(known_pages) == len(pages) else None,
            reading_order_start=min(member.reading_order for member in members),
            reading_order_end=max(member.reading_order for member in members),
            char_count=len(text),
        )
        for text in _line_cut(whole, ceiling)
    ]
