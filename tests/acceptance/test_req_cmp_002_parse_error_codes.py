"""REQ-CMP-002: build_document가 내는 오류의 code가 docparse 0.4.0과 같다.

docparse는 확장자로 형식을 고르므로, 아는 확장자인데 내용을 읽지 못하면 parse_error, 모르는 확장자면
unsupported_format이다(2차 회사 대조 보고: 깨진 hwp에 parse_error를 기대하는 agent-w 시험 5건).
"""

from pathlib import Path

import pytest

import docparse
from docparse.errors import DocumentParseError, UnsupportedFormatError


@pytest.mark.parametrize("content", [b"", b"not a hwp document", bytes(range(256)) * 2])
def test_hwp_name_without_a_hwp_signature_is_a_parse_error(tmp_path: Path, content: bytes) -> None:
    broken = tmp_path / "broken.hwp"
    broken.write_bytes(content)

    with pytest.raises(DocumentParseError) as raised:
        docparse.build_document(broken)

    assert raised.value.code == "parse_error"
    assert not isinstance(raised.value, UnsupportedFormatError)


def test_unknown_extension_stays_an_unsupported_format(tmp_path: Path) -> None:
    unknown = tmp_path / "notes.xyz"
    unknown.write_bytes(b"not a hwp document")

    with pytest.raises(UnsupportedFormatError) as raised:
        docparse.build_document(unknown)

    assert raised.value.code == "unsupported_format"
