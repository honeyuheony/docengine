"""hwp5 레코드 목록을 쌓아 스트림 바이트로 만든다. payload는 binary 모델에 값을 채워 encode()한 바이트다."""

from __future__ import annotations

from typing import Any

from docengine.engines.hwp.binary.models.base import RecordModel
from docengine.engines.hwp.binary.record import Record, RecordStream
from docengine.engines.limits import LimitGuard

#: 레코드의 문자열 필드는 글자 수를 u16으로 적는다(binio.Writer.wstr).
_MAX_WSTR_UNITS = 0xFFFF


def _fit_wstr(text: str) -> str:
    """UTF-16 단위 수가 u16을 넘는 문자열을 그 안으로 자른다(잘린 대리 쌍 반쪽은 버린다)."""
    encoded = text.encode("utf-16-le", errors="surrogatepass")
    if len(encoded) // 2 <= _MAX_WSTR_UNITS:
        return text
    return encoded[: _MAX_WSTR_UNITS * 2].decode("utf-16-le", errors="ignore")


def encode(model_class: type[RecordModel], **fields: Any) -> bytes:
    """모델의 dataclass 필드(items·runs 등)는 속성으로, 그 밖의 이름은 values에 넣어 인코딩한다."""
    model = model_class()
    own_fields = model.__dataclass_fields__
    for name, value in fields.items():
        if name in own_fields:
            setattr(model, name, value)
        else:
            model.values[name] = _fit_wstr(value) if isinstance(value, str) else value
    return model.encode()


class SynthesisTooLarge(Exception):
    """옮긴 레코드가 hwp5 컨테이너 상한을 넘었다. 엔진은 조판하지 않고 흐름 보기로 끝낸다."""


#: 레코드 머리(태그·깊이·크기) 바이트. 크기가 4,095 이상이면 4바이트가 더 붙지만 예산은 작은 쪽으로 센다.
_RECORD_HEADER_BYTES = 4
#: 이 수의 레코드마다 처리 시간 상한을 본다.
_TIME_CHECK_RECORDS = 4096


class RecordBudget:
    """문서 하나(DocInfo와 모든 구역)가 함께 쓰는 레코드 수·바이트 예산. 작은 XML이 레코드를 불리는 입력을 일찍 멈춘다."""

    def __init__(
        self, guard: LimitGuard, max_records: int, max_bytes: int, max_row_span_cost: int, max_control_cost: int
    ) -> None:
        self.guard = guard
        self.max_records = max_records
        self.max_bytes = max_bytes
        self.max_row_span_cost = max_row_span_cost
        self.max_control_cost = max_control_cost
        self.records = 0
        self.bytes = 0
        self.row_span_cost = 0
        self.control_cost = 0

    def charge(self, payload_bytes: int) -> None:
        self.records += 1
        self.bytes += payload_bytes + _RECORD_HEADER_BYTES
        if self.records > self.max_records or self.bytes > self.max_bytes:
            raise SynthesisTooLarge(
                f"hwp5 레코드로 옮긴 크기(레코드 {self.records:,}개, {self.bytes:,}바이트)가 "
                f"상한(레코드 {self.max_records:,}개, {self.max_bytes:,}바이트)을 넘는다"
            )
        if self.records % _TIME_CHECK_RECORDS == 0:
            self.guard.check_time()

    def charge_controls(self, paragraph_controls: int) -> None:
        """조판은 떠 있는 개체마다 그 문단의 컨트롤을 모두 다시 본다. 문단마다 개수²을 더해 상한을 넘으면 옮기지 않는다."""
        self.control_cost += paragraph_controls * paragraph_controls
        if self.control_cost > self.max_control_cost:
            raise SynthesisTooLarge(
                f"한 문단에 든 컨트롤 수의 제곱 합({self.control_cost:,})이 상한({self.max_control_cost:,})을 넘는다"
            )

    def charge_row_span(self, spanned_rows: int, table_rows: int) -> None:
        """조판은 여러 행을 병합한 칸마다 표의 행 수만큼 다시 돈다. 그 합이 상한을 넘는 표는 옮기지 않는다."""
        self.row_span_cost += (spanned_rows - 1) * table_rows
        if self.row_span_cost > self.max_row_span_cost:
            raise SynthesisTooLarge(
                f"표의 행 병합 비용({self.row_span_cost:,})이 상한({self.max_row_span_cost:,})을 넘는다"
            )


class RecordWriter:
    def __init__(self, budget: RecordBudget) -> None:
        self.budget = budget
        self.records: list[Record] = []

    def add(self, tag: int, level: int, payload: bytes) -> int:
        """레코드를 더하고 스트림 안 위치(원본 위치 「구역:index」의 index)를 돌려준다."""
        self.budget.charge(len(payload))
        self.records.append(Record(tag, level, payload))
        return len(self.records) - 1

    def to_bytes(self) -> bytes:
        return RecordStream(self.records).to_bytes()
