"""요소·그릴 대상 순회와, JSON 스키마로 표현할 수 없는 정본 불변식 검사."""

from collections import Counter
from collections.abc import Iterable, Iterator

from docengine.errors import ParseError
from docengine.model.grid import GridBudget, grid_slots
from docengine.model.types import (
    DECORATION,
    Canonical,
    Clip,
    Document,
    DrawItem,
    Element,
    GlyphRun,
    Kind,
)


def _depth_first(elements: Iterable[Element]) -> Iterator[Element]:
    for element in elements:
        yield element
        yield from _depth_first(element.children)


def iter_reading_order(document: Document) -> Iterator[Element]:
    return _depth_first(document.body)


def iter_all_elements(document: Document) -> Iterator[Element]:
    yield from _depth_first(document.body)
    yield from _depth_first(document.furniture)
    yield from _depth_first(document.notes)


def iter_draw_items(items: Iterable[DrawItem]) -> Iterator[DrawItem]:
    for item in items:
        yield item
        if isinstance(item, Clip):
            yield from iter_draw_items(item.items)


def duplicate_ids(document: Document) -> list[str]:
    counts = Counter(e.id for e in iter_all_elements(document))
    return [element_id for element_id, count in counts.items() if count > 1]


def table_grid_problems(table: Element) -> list[str]:
    if table.table is None:
        return [f"{table.id}: 표 정보(table)가 없다"]
    rows, cols = table.table.rows, table.table.cols
    cells = [child.cell for child in table.children if child.cell is not None]
    spans = ((cell.row, cell.col, cell.row_span, cell.col_span) for cell in cells)
    try:
        GridBudget().add(grid_slots(rows, cols, spans), len(cells), f"표 {table.id}")
    except ParseError as error:
        return [f"{table.id}: {error.message}"]
    cover: Counter[tuple[int, int]] = Counter()
    problems: list[str] = []
    for child in table.children:
        if child.kind is not Kind.TABLE_CELL:
            continue
        if child.cell is None:
            problems.append(f"{table.id}: 칸 정보(cell)가 없는 표 칸 {child.id}")
            continue
        info = child.cell
        slots = [
            (r, c) for r in range(info.row, info.row + info.row_span) for c in range(info.col, info.col + info.col_span)
        ]
        if any(r >= rows or c >= cols for r, c in slots):
            problems.append(f"{table.id}: 격자 밖 칸 {child.id}")
        cover.update((r, c) for r, c in slots if r < rows and c < cols)
    for r in range(rows):
        for c in range(cols):
            if cover[(r, c)] == 0:
                problems.append(f"{table.id}: 빈 자리 ({r}, {c})")
            elif cover[(r, c)] > 1:
                problems.append(f"{table.id}: 겹친 자리 ({r}, {c})")
    return problems


def invariant_problems(canonical: Canonical) -> list[str]:
    document = canonical.document
    elements = list(iter_all_elements(document))
    ids = {e.id for e in elements}
    problems = [f"요소 id {element_id}가 두 번 이상 나온다" for element_id in duplicate_ids(document)]
    for element in elements:
        if element.kind is Kind.TABLE:
            problems.extend(table_grid_problems(element))

    runs: dict[str, GlyphRun] = {}
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            if item.element != DECORATION and item.element not in ids:
                problems.append(f"쪽 {page.page} 그릴 대상이 없는 요소 {item.element}를 가리킨다")
            if isinstance(item, GlyphRun):
                if item.id in runs:
                    problems.append(f"글자 조각 id {item.id}가 두 번 이상 나온다")
                runs[item.id] = item
                if item.advances and len(item.advances) != len(item.text):
                    problems.append(f"글자 조각 {item.id}의 advances 길이가 글자 수와 다르다")

    note_ids = {e.id for e in _depth_first(document.notes)}
    for element in elements:
        for entry in element.glyph_map:
            run = runs.get(entry.run)
            if run is None:
                problems.append(f"{element.id}: 없는 글자 조각 {entry.run}")
            elif run.element != element.id:
                problems.append(f"{element.id}: 글자 조각 {entry.run}의 소유 요소가 다르다")
            elif entry.offset + (entry.end - entry.start) > len(run.text):
                problems.append(f"{element.id}: 글자 조각 {entry.run}의 글자 수를 넘는 대응")
        problems.extend(
            f"{element.id}: 각주·미주 목록에 없는 {ref.note}를 가리킨다"
            for ref in element.note_refs
            if ref.note not in note_ids
        )
        if element.parent_cell is not None and element.parent_cell not in ids:
            problems.append(f"{element.id}: 없는 부모 칸 {element.parent_cell}")
    return problems
