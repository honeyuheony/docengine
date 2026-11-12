"""docparse.extractors.select. 형식 판별은 docengine detect로 한다. 오류 형의 기반 클래스와 반환 값 표기는 추측이다."""

import os
from pathlib import Path

from docengine.api import detect
from docengine.errors import ErrorCode, ParseError
from docparse.errors import DocumentParseError


class FormatNotInstalledError(DocumentParseError):
    """docengine ErrorCode.MISSING_COMPONENT(형식에 필요한 선택 설치 묶음이 없음)."""


class UnknownFormatError(DocumentParseError):
    """docengine ErrorCode.UNSUPPORTED_FORMAT."""


def translate_parse_error(error: ParseError) -> DocumentParseError:
    if error.code is ErrorCode.UNSUPPORTED_FORMAT:
        return UnknownFormatError(error.message)
    if error.code is ErrorCode.MISSING_COMPONENT:
        return FormatNotInstalledError(error.message)
    return DocumentParseError(str(error))


def source_kind_of(path: str | os.PathLike[str]) -> str:
    """docengine FormatCode 값(hwp5, hwpx, pdf …)을 돌려준다. docparse의 값 표기는 확인하지 못했다(추측)."""
    source = Path(path)
    try:
        return detect(source.read_bytes(), source.name).format.value
    except ParseError as error:
        raise translate_parse_error(error) from error
