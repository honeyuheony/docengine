"""csv를 격자 모델과 표 하나인 문서 모델로 옮긴다(REQ-ENG-064). 값은 형 변환 없이 원문 문자열 그대로 둔다."""

import hashlib

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.csv_records import iter_csv_records
from docengine.engines.detect import decode_text
from docengine.engines.limits import LimitGuard
from docengine.engines.render import layout_backend_available, with_rendered_pages
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Border,
    Borders,
    Canonical,
    CellInfo,
    Document,
    Element,
    EngineInfo,
    EngineLog,
    EngineRole,
    FormatCode,
    GridAnchor,
    GridCell,
    IdStability,
    Kind,
    Metadata,
    Method,
    Sheet,
    TableInfo,
    address,
)

ENGINE_NAME = "docengine-csv"
ENGINE_VERSION = "1"
#: csv에는 시트 이름이 없다. 파일 이름을 쓰면 같은 바이트의 정본이 달라져 고정값을 쓴다(REQ-MOD-021).
SHEET_NAME = "Sheet1"
_NO_BORDER = Border("none", 0.0, "#000000")
_NO_BORDERS = Borders(_NO_BORDER, _NO_BORDER, _NO_BORDER, _NO_BORDER)
_CHECK_TIME_EVERY_RECORDS = 4096


class CsvEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.CSV})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.guard.add_expanded(len(data))
        rows = _read_rows(_decoded_text(data, ctx), _delimiter(ctx), ctx.guard)
        column_count = max(map(len, rows), default=0)
        canonical = Canonical(
            schema_version=SCHEMA_VERSION,
            result_version=RESULT_VERSION,
            metadata=Metadata(format=FormatCode.CSV, sha256=hashlib.sha256(data).hexdigest()),
            document=Document(
                body=(_sheet_element(rows, column_count),), furniture=(), notes=(), key_values=(), text_loss_ratio=0.0
            ),
            warnings=(),
            # 처리 시간을 넣으면 같은 바이트의 정본이 실행마다 달라져 비워 둔다.
            engine_log=EngineLog(
                engines=(EngineInfo(EngineRole.MAIN, ENGINE_NAME, ENGINE_VERSION),), fallback_used=False, timings=()
            ),
            id_stability=IdStability.SOURCE,
            breakage=(),
            grids=(_grid_sheet(rows),),
        )
        # 흐름 보기가 이 형식의 본래 보기라, 시도할 조판 백엔드가 없으면 RENDER_DEGRADED 없이 흐름 보기만 낸다. 빈 csv는 인쇄할 칸이 없다.
        if not rows or not layout_backend_available(FormatCode.CSV):
            return canonical
        return with_rendered_pages(canonical, _layout_source(rows), FormatCode.CSV, ctx, print_view=True)


def _layout_source(rows: list[list[str]]) -> bytes:
    """조판 백엔드의 csv 입력 필터가 받는 모양(UTF-8, 쉼표, 모든 필드 따옴표)으로 다시 쓴다. 따옴표 필드는 Calc가 값으로 바꾸지 않는다."""
    return "".join(",".join('"' + field.replace('"', '""') + '"' for field in fields) + "\n" for fields in rows).encode(
        "utf-8"
    )


def _decoded_text(data: bytes, ctx: EngineContext) -> str:
    encoding = ctx.detection.encoding
    text = decode_text(data, encoding) if encoding is not None else None
    if text is None:
        raise ParseError(ErrorCode.CORRUPT, f"csv를 판별한 문자 부호화 {encoding}로 풀 수 없다")
    return text


def _delimiter(ctx: EngineContext) -> str:
    delimiter = ctx.detection.delimiter
    if delimiter is None:
        raise ParseError(ErrorCode.CORRUPT, "csv 판별 결과에 구분자가 없다")
    return delimiter


def _read_rows(text: str, delimiter: str, guard: LimitGuard) -> list[list[str]]:
    """표 불변식 때문에 칸은 행×열만큼 생기므로, 메모리를 쓰기 전에 그 곱으로 상한을 본다."""
    cell_limit = guard.limits.max_records
    rows: list[list[str]] = []
    column_count = 0
    for record in iter_csv_records(text, delimiter, max_record_fields=cell_limit):
        if record.unterminated:
            raise ParseError(ErrorCode.CORRUPT, f"{len(rows) + 1}번째 레코드의 따옴표가 파일 끝까지 닫히지 않는다")
        rows.append(record.fields)
        column_count = max(column_count, len(record.fields))
        if len(rows) * column_count > cell_limit:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"칸 수(행×열)가 상한 {cell_limit}개를 넘었다")
        if len(rows) % _CHECK_TIME_EVERY_RECORDS == 0:
            guard.check_time()
    return rows


def _grid_sheet(rows: list[list[str]]) -> Sheet:
    return Sheet(
        name=SHEET_NAME,
        cells=tuple(
            GridCell(ref=address.cell_ref(row, col), value=value, display=value)
            for row, fields in enumerate(rows)
            for col, value in enumerate(fields)
            if value
        ),
    )


def _sheet_element(rows: list[list[str]], column_count: int) -> Element:
    children = (_table_element(rows, column_count),) if rows else ()
    return Element(
        id=SHEET_NAME,
        kind=Kind.SHEET,
        source_address=SHEET_NAME,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        children=children,
    )


def _table_element(rows: list[list[str]], column_count: int) -> Element:
    table_address = address.sheet_range(
        SHEET_NAME, address.cell_ref(0, 0), address.cell_ref(len(rows) - 1, column_count - 1)
    )
    return Element(
        id=table_address,
        kind=Kind.TABLE,
        source_address=table_address,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        table=TableInfo(rows=len(rows), cols=column_count),
        children=tuple(
            _cell_element(row, col, fields[col] if col < len(fields) else "")
            for row, fields in enumerate(rows)
            for col in range(column_count)
        ),
    )


def _cell_element(row: int, col: int, value: str) -> Element:
    ref = address.cell_ref(row, col)
    cell_address = address.sheet_cell(SHEET_NAME, ref)
    return Element(
        id=cell_address,
        kind=Kind.TABLE_CELL,
        source_address=cell_address,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        text=value,
        cell=CellInfo(row=row, col=col, row_span=1, col_span=1, header=False, borders=_NO_BORDERS),
        grid_anchor=GridAnchor(sheet=SHEET_NAME, cells=ref),
    )
