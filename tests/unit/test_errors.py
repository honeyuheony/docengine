import pytest

from docengine.errors import ERROR_CODES, WARNING_CODES, ErrorCode, ParseError, WarningCode


def test_error_codes_match_section_12_4() -> None:
    assert {code.value: (spec.http_status, spec.cli_exit) for code, spec in ERROR_CODES.items()} == {
        "UNSUPPORTED_FORMAT": (415, 3),
        "MISSING_COMPONENT": (501, 3),
        "ENCRYPTED": (422, 3),
        "CORRUPT": (422, 3),
        "LIMIT_EXCEEDED": (422, 3),
        "PACKAGE_CORRUPT": (422, 3),
        "TOO_LARGE": (413, 3),
        "BUSY": (503, 3),
        "TIMEOUT": (504, 3),
        "ENGINE_CRASH": (500, 3),
    }


def test_warning_codes_match_section_12_5() -> None:
    assert {code.value for code in WARNING_CODES} == {
        "EXTENSION_MISMATCH",
        "UNSUPPORTED_CONTROL",
        "TEXT_LOSS",
        "PUA_UNMAPPED",
        "FONT_UNMAPPED",
        "FONT_SUBSTITUTED",
        "OCR_USED",
        "VLM_UNAVAILABLE",
        "CONVERTED",
        "RENDER_FALLBACK",
        "RENDER_DEGRADED",
        "LINK_UNRESOLVED",
    }
    assert all(isinstance(code, WarningCode) for code in WARNING_CODES)


def test_parse_error_carries_code_and_serializes_for_cli() -> None:
    with pytest.raises(ParseError) as caught:
        raise ParseError(ErrorCode.ENCRYPTED, "암호가 필요합니다")
    assert caught.value.code is ErrorCode.ENCRYPTED
    assert caught.value.http_status == 422
    assert caught.value.to_json() == {"code": "ENCRYPTED", "message": "암호가 필요합니다"}
