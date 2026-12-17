"""조판하기 전에 hwp5 레코드로 조판 비용을 센다(REQ-ENG-004). 조판과 쪽 깨짐 신호가 입력 크기의 제곱으로 도는 곳을 hwpx와 같은 상한으로 막는다."""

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

#: 확장 컨트롤 글자 하나가 문단 글에서 차지하는 WCHAR 수.
_CONTROL_UNITS = 8


@dataclass
class _Table:
    rows: int = 0
    #: 칸마다 (row, row_span).
    cells: list[tuple[int, int]] = field(default_factory=list)


def layout_cost_excess(document: HwpDocument) -> str:
    """비용이 모두 상한 안이면 빈 문자열, 넘으면 넘은 비용과 상한을 적은 이유다."""
    if excess := _compression_excess(document):
        return excess
    weights = _letter_weights(document)
    row_span_cost = control_cost = 0
    large_letter_area = 0.0
    for stream in document.record_streams[1:]:
        tables, controls, letters = _scan(stream, weights)
        for table in tables:
            grid_rows = max([table.rows, *(row + span for row, span in table.cells)])
            row_span_cost += sum((span - 1) * grid_rows for _, span in table.cells if span > 1)
        control_cost += sum(count * count for count in controls)
        large_letter_area += letters
        if row_span_cost > HWPX_LAYOUT_MAX_ROW_SPAN_COST:
            return f"표의 행 병합 비용({row_span_cost:,})이 상한({HWPX_LAYOUT_MAX_ROW_SPAN_COST:,})을 넘는다"
        if control_cost > HWPX_LAYOUT_MAX_CONTROL_COST:
            return (
                f"한 문단에 든 컨트롤 수의 제곱 합({control_cost:,})이 상한({HWPX_LAYOUT_MAX_CONTROL_COST:,})을 넘는다"
            )
        if large_letter_area > HWPX_LAYOUT_MAX_CHARS:
            return (
                f"{HWPX_LAYOUT_LARGE_LETTER_PT:g}pt보다 큰 글자의 넓이 초과분({round(large_letter_area):,}자)이 "
                f"상한({HWPX_LAYOUT_MAX_CHARS:,}자)을 넘는다"
            )
    return ""


def _compression_excess(document: HwpDocument) -> str:
    """hwpx ZIP 부품과 같은 압축비 상한. 작은 파일이 레코드 수십만 개로 풀리는 입력을 조판 전에 멈춘다."""
    if not document.header.compressed:
        return ""
    for stream in document.record_streams:
        expanded = sum(
            len(record.payload) + (8 if record.extended_size or len(record.payload) >= EXTENDED_SIZE_MARK else 4)
            for record in stream.stream.records
        )
        stored = len(document.container.raw_streams[stream.name])
        if expanded >= ZIP_RATIO_MIN_BYTES and expanded > DEFAULT_MAX_ZIP_RATIO * stored:
            return (
                f"{stream.name} 스트림의 압축비({expanded / max(stored, 1):.1f}배, {stored:,}바이트가 {expanded:,}바이트로 풀림)가 "
                f"상한 {DEFAULT_MAX_ZIP_RATIO:g}배를 넘는다"
            )
    return ""


def _letter_weights(document: HwpDocument) -> list[float]:
    """글자 모양 id → 글자 하나의 넓이 초과분. 쪽 깨짐 신호는 글자 상자를 20pt 격자에 올려 넓이만큼 돈다."""
    weights = []
    for view in document.docinfo_records():
        if view.tag == tags.CHAR_SHAPE and isinstance(view.model, CharShape):
            points = view.model.base_size / 100 * max(view.model.rel_sizes or [100]) / 100
            weights.append(max(1.0, (points / HWPX_LAYOUT_LARGE_LETTER_PT) ** 2) - 1.0)
    return weights


def _scan(stream: DecodedStream, weights: list[float]) -> tuple[list[_Table], list[int], float]:
    """(표, 문단마다 컨트롤 수, 큰 글자 넓이 초과분 합). 레코드 깊이로 부모를 찾고 모델은 필요한 레코드만 해석한다."""
    records = stream.stream.records
    parents: list[int] = []
    controls: dict[int, int] = {}
    tables: dict[int, _Table] = {}
    shape_runs: dict[int, list[tuple[int, int]]] = {}
    texts: dict[int, int] = {}
    for index, record in enumerate(records):
        while parents and records[parents[-1]].level >= record.level:
            parents.pop()
        parent = parents[-1] if parents else -1
        if record.tag == tags.PARA_HEADER:
            controls[index] = 0
        elif parent in controls:
            if record.tag == tags.CTRL_HEADER:
                controls[parent] += 1
            elif record.tag == tags.PARA_CHAR_SHAPE and isinstance(model := stream.model(index), ParaCharShape):
                shape_runs[parent] = model.runs
            elif record.tag == tags.PARA_TEXT:
                texts[parent] = index
        elif record.tag == tags.TABLE and parent >= 0 and isinstance(table := stream.model(index), Table):
            tables.setdefault(parent, _Table()).rows = table.rows
        elif (
            record.tag == tags.LIST_HEADER
            and parent in tables
            and isinstance(cell := stream.model(index), CellListHeader)
        ):
            tables[parent].cells.append((cell.row, cell.row_span))
        parents.append(index)
    letters = 0.0
    for paragraph, text_index in texts.items():
        runs = shape_runs.get(paragraph) or [(0, 0)]
        if any(_weight(weights, shape) for _, shape in runs):
            text = stream.model(text_index)
            letters += _large_letter_area(text, runs, weights) if isinstance(text, ParaText) else 0.0
    return list(tables.values()), list(controls.values()), letters


def _weight(weights: list[float], shape: int) -> float:
    return weights[shape] if 0 <= shape < len(weights) else 0.0


def _large_letter_area(text: ParaText, runs: list[tuple[int, int]], weights: list[float]) -> float:
    area = 0.0
    position = run = 0
    for item in text.items:
        if not isinstance(item, str):
            position += _CONTROL_UNITS
            continue
        for char in item:
            while run + 1 < len(runs) and runs[run + 1][0] <= position:
                run += 1
            if ord(char) >= 32:
                area += _weight(weights, runs[run][1])
            position += 1
    return area
