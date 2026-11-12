"""RFC 4180 따옴표 규칙의 csv 레코드 읽기. 구분자 판별과 csv 엔진이 같은 규칙으로 읽는다."""

import re
from collections.abc import Iterator
from typing import NamedTuple

from docengine.errors import ErrorCode, ParseError

_QUOTE = '"'


class CsvRecord(NamedTuple):
    fields: list[str]
    #: 따옴표가 필드 중간에 있거나 닫는 따옴표 뒤에 글자가 이어진다. 값은 표준 csv 모듈처럼 글자 그대로 남긴다.
    has_stray_quote: bool
    #: 파일 끝까지 닫는 따옴표가 없다. 마지막 레코드에서만 참이 된다.
    unterminated: bool


def iter_csv_records(text: str, delimiter: str, max_record_fields: int | None = None) -> Iterator[CsvRecord]:
    """줄 끝은 LF·CRLF·CR을 모두 받고, 따옴표 안의 줄 끝은 값에 그대로 남긴다. 빈 줄은 빈 필드 하나인 레코드다."""
    field_end = re.compile(f"[{re.escape(delimiter)}\r\n]")
    position = 0
    length = len(text)
    while position < length:
        fields: list[str] = []
        has_stray_quote = unterminated = False
        while True:
            if text.startswith(_QUOTE, position):
                value, position, closed = _read_quoted(text, position + 1)
                unterminated = not closed
                match = field_end.search(text, position)
                tail_end = match.start() if match else length
                if tail_end > position:
                    has_stray_quote = True
                    value += text[position:tail_end]
                    position = tail_end
            else:
                match = field_end.search(text, position)
                tail_end = match.start() if match else length
                value = text[position:tail_end]
                has_stray_quote = has_stray_quote or _QUOTE in value
                position = tail_end
            fields.append(value)
            if max_record_fields is not None and len(fields) > max_record_fields:
                raise ParseError(
                    ErrorCode.LIMIT_EXCEEDED, f"레코드 하나의 필드 수가 상한 {max_record_fields}개를 넘었다"
                )
            if position >= length:
                break
            if text[position] == delimiter:
                position += 1
                continue
            position += 2 if text.startswith("\r\n", position) else 1
            break
        yield CsvRecord(fields, has_stray_quote, unterminated)


def _read_quoted(text: str, start: int) -> tuple[str, int, bool]:
    """(값, 닫는 따옴표 다음 위치, 닫힘 여부)를 돌려준다. 두 번 쓴 따옴표는 따옴표 하나다."""
    pieces: list[str] = []
    position = start
    while True:
        quote_at = text.find(_QUOTE, position)
        if quote_at < 0:
            pieces.append(text[position:])
            return "".join(pieces), len(text), False
        if not text.startswith(_QUOTE, quote_at + 1):
            pieces.append(text[position:quote_at])
            return "".join(pieces), quote_at + 1, True
        pieces.append(text[position : quote_at + 1])
        position = quote_at + 2
