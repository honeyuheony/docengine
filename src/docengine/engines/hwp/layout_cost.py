"""hwp5 조판 비용을 hwpx와 같은 상한으로 센다(REQ-ENG-004). 조판과 쪽 깨짐 신호가 입력 크기의 제곱으로 도는 곳을 막는다.

조판 전에는 레코드로 세고(문단은 조판의 ParagraphView.build처럼 읽는다), 조판 중에는 쪽에 그린 글자로 큰 글자 넓이를 다시 센다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp.binary.document import DecodedStream
from docengine.engines.hwp.binary.models.controls import CellListHeader, Table
from docengine.engines.hwp.binary.models.docinfo import CharShape
from docengine.engines.hwp.binary.models.paragraph import ParaCharShape, ParaText
from docengine.engines.hwp.binary.record import EXTENDED_SIZE_MARK
from docengine.engines.limits import (
    DEFAULT_MAX_ZIP_RATIO,
    HWPX_LAYOUT_LARGE_LETTER_PT,
    HWPX_LAYOUT_MAX_CHARS,
    HWPX_LAYOUT_MAX_CONTROL_COST,
    HWPX_LAYOUT_MAX_ROW_SPAN_COST,
    ZIP_RATIO_MIN_BYTES,
)
from docengine.model import GlyphRun, Page, iter_draw_items


@dataclass
class _Table:
    rows: int = 0
    #: 칸마다 (row, row_span).
    cells: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class _Paragraph:
    controls: int = 0
    #: 조판처럼 첫 PARA_CHAR_SHAPE·PARA_TEXT 레코드 위치만 쓴다.
    shape_index: int | None = None
    text_index: int | None = None


def layout_cost_excess(document: HwpDocument) -> str:
    """조판 전 비용이 모두 상한 안이면 빈 문자열, 넘으면 넘은 비용과 상한을 적은 이유다."""
    if excess := _compression_excess(document):
        return excess
    weights = _letter_weights(document)
    row_span_cost = control_cost = 0
    large_letter_area = 0.0
    for stream in document.record_streams[1:]:
        tables, paragraphs = _scan(stream)
        for table in tables:
            grid_rows = max([table.rows, *(row + span for row, span in table.cells)])
            row_span_cost += sum((span - 1) * grid_rows for _, span in table.cells if span > 1)
        control_cost += sum(paragraph.controls * paragraph.controls for paragraph in paragraphs)
        large_letter_area += sum(_paragraph_letter_area(stream, paragraph, weights) for paragraph in paragraphs)
        if row_span_cost > HWPX_LAYOUT_MAX_ROW_SPAN_COST:
            return f"표의 행 병합 비용({row_span_cost:,})이 상한({HWPX_LAYOUT_MAX_ROW_SPAN_COST:,})을 넘는다"
        if control_cost > HWPX_LAYOUT_MAX_CONTROL_COST:
            return (
                f"한 문단에 든 컨트롤 수의 제곱 합({control_cost:,})이 상한({HWPX_LAYOUT_MAX_CONTROL_COST:,})을 넘는다"
            )
        if large_letter_area > HWPX_LAYOUT_MAX_CHARS:
            return _large_letter_reason("", large_letter_area)
    return ""


class DrawnLetterArea:
    """쪽에 그린 큰 글자 넓이 초과분을 쪽마다 더한다. 머리말·바탕쪽처럼 쪽마다 되풀이해 그린 글자도 센다."""

    def __init__(self) -> None:
        self.area = 0.0

    def add(self, page: Page) -> str:
        """이 쪽까지의 합이 상한 안이면 빈 문자열, 넘으면 이유다."""
        for item in iter_draw_items(page.items):
            # 쪽 깨짐 신호(view.breakage)가 겹침을 세지 않는 글자(돌린 글자, 그리지 않는 OCR 글자, 공백)는 뺀다.
            if isinstance(item, GlyphRun) and not item.rotation and not item.invisible:
                excess = _area_over_one_letter(item.size)
                if excess:
                    self.area += excess * sum(1 for char in item.text if not char.isspace())
        return _large_letter_reason("쪽에 그린 ", self.area) if self.area > HWPX_LAYOUT_MAX_CHARS else ""


def _large_letter_reason(where: str, area: float) -> str:
    return (
        f"{where}{HWPX_LAYOUT_LARGE_LETTER_PT:g}pt보다 큰 글자의 넓이 초과분({round(area):,}자)이 "
        f"상한({HWPX_LAYOUT_MAX_CHARS:,}자)을 넘는다"
    )


def _area_over_one_letter(points: float) -> float:
    """20pt 격자에서 글자 하나가 20pt 글자보다 더 덮는 넓이(글자 수 단위). 20pt 이하(음수 크기 포함)는 0이다."""
    if points <= HWPX_LAYOUT_LARGE_LETTER_PT:
        return 0.0
    return (points / HWPX_LAYOUT_LARGE_LETTER_PT) ** 2 - 1.0


def _compression_excess(document: HwpDocument) -> str:
    """hwpx ZIP 부품과 같은 압축비 상한을 스트림마다와 DocInfo·구역 스트림 전체 합에 건다.

    스트림을 1MiB 아래로 나누면 스트림마다 검사를, 다른 스트림에 압축되지 않는 바이트를 붙이면 전체 합 검사를 피한다.
    """
    if not document.header.compressed:
        return ""
    sizes = [
        (
            stream.name,
            len(document.container.raw_streams[stream.name]),
            sum(
                len(record.payload) + (8 if record.extended_size or len(record.payload) >= EXTENDED_SIZE_MARK else 4)
                for record in stream.stream.records
            ),
        )
        for stream in document.record_streams
    ]
    total = ("DocInfo·구역 스트림", sum(stored for _, stored, _ in sizes), sum(expanded for _, _, expanded in sizes))
    for name, stored, expanded in [*((f"{name} 스트림", s, e) for name, s, e in sizes), total]:
        if expanded >= ZIP_RATIO_MIN_BYTES and expanded > DEFAULT_MAX_ZIP_RATIO * stored:
            return (
                f"{name}의 압축비({expanded / max(stored, 1):.1f}배, {stored:,}바이트가 {expanded:,}바이트로 풀림)가 "
                f"상한 {DEFAULT_MAX_ZIP_RATIO:g}배를 넘는다"
            )
    return ""


def _letter_weights(document: HwpDocument) -> list[float]:
    """글자 모양 id(조판의 DocStyles.char_shapes와 같은 차례) → 글자 하나의 넓이 초과분."""
    weights = []
    for view in document.docinfo_records():
        if view.tag == tags.CHAR_SHAPE and isinstance(view.model, CharShape):
            base_size, relative = view.model.base_size, view.model.rel_sizes
            # 잘린 레코드의 None 필드는 세지 않는다. 그 문서는 조판이 0.0.7과 같은 오류로 끝낸다.
            if base_size is None:
                weights.append(0.0)
                continue
            points = base_size / 100 * max([size for size in relative or [] if size is not None] or [100]) / 100
            weights.append(_area_over_one_letter(points))
    return weights


def _scan(stream: DecodedStream) -> tuple[list[_Table], list[_Paragraph]]:
    """레코드 깊이로 부모를 찾아 표와 문단을 모은다. 모델은 필요한 레코드만 해석한다."""
    records = stream.stream.records
    parents: list[int] = []
    paragraphs: dict[int, _Paragraph] = {}
    tables: dict[int, _Table] = {}
    for index, record in enumerate(records):
        while parents and records[parents[-1]].level >= record.level:
            parents.pop()
        parent = parents[-1] if parents else -1
        if record.tag == tags.PARA_HEADER:
            paragraphs[index] = _Paragraph()
        elif (paragraph := paragraphs.get(parent)) is not None:
            if record.tag == tags.CTRL_HEADER:
                paragraph.controls += 1
            elif record.tag == tags.PARA_CHAR_SHAPE and paragraph.shape_index is None:
                paragraph.shape_index = index
            elif record.tag == tags.PARA_TEXT and paragraph.text_index is None:
                paragraph.text_index = index
        elif record.tag == tags.TABLE and parent >= 0 and isinstance(table := stream.model(index), Table):
            # 조판(tables.collect_cells)처럼 마지막 TABLE 레코드의 행 수를 쓴다.
            tables.setdefault(parent, _Table()).rows = table.rows or 0
        elif (
            record.tag == tags.LIST_HEADER
            and parent in tables
            and isinstance(cell := stream.model(index), CellListHeader)
            # 잘린 레코드는 뒤 필드부터 None이라 row_span이 있으면 row도 있다.
            and cell.row_span is not None
        ):
            tables[parent].cells.append((cell.row, cell.row_span))
        parents.append(index)
    return list(tables.values()), list(paragraphs.values())


def _paragraph_letter_area(stream: DecodedStream, paragraph: _Paragraph, weights: list[float]) -> float:
    """조판의 ParagraphView.build와 같은 규칙으로 글자마다 글자 모양을 정해 넓이 초과분을 더한다."""
    if paragraph.text_index is None:
        return 0.0
    runs: list[tuple[int, int]] = [(0, 0)]
    if paragraph.shape_index is not None:
        shape = stream.model(paragraph.shape_index)
        if isinstance(shape, ParaCharShape) and shape.__dict__.get("runs"):
            runs = shape.runs
    if not any(_weight(weights, shape_id) for _, shape_id in runs):
        return 0.0
    text = stream.model(paragraph.text_index)
    if not isinstance(text, ParaText):
        return 0.0
    area = 0.0
    run = 0
    for position, item in text.positioned():
        while run + 1 < len(runs) and runs[run + 1][0] <= position:
            run += 1
        if isinstance(item, str) and not item.isspace():
            area += _weight(weights, runs[run][1])
    return area


def _weight(weights: list[float], shape_id: int) -> float:
    return weights[shape_id] if 0 <= shape_id < len(weights) else 0.0
