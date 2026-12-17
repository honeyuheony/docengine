"""hwp5 레코드 목록을 쌓아 스트림 바이트로 만든다. payload는 binary 모델에 값을 채워 encode()한 바이트다."""

from __future__ import annotations

from typing import Any

from docengine.engines.hwp.binary.models.base import RecordModel
from docengine.engines.hwp.binary.record import Record, RecordStream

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


class RecordWriter:
    def __init__(self) -> None:
        self.records: list[Record] = []

    def add(self, tag: int, level: int, payload: bytes) -> int:
        """레코드를 더하고 스트림 안 위치(원본 위치 「구역:index」의 index)를 돌려준다."""
        self.records.append(Record(tag, level, payload))
        return len(self.records) - 1

    def to_bytes(self) -> bytes:
        return RecordStream(self.records).to_bytes()
