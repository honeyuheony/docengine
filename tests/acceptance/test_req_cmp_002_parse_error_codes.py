"""REQ-CMP-002: build_document가 내는 오류의 code가 docparse 0.4.0과 같다.

docparse는 확장자로 형식을 고르므로, 아는 확장자인데 내용을 읽지 못하면 parse_error, 모르는 확장자면
unsupported_format이다(2차 회사 대조 보고: 깨진 hwp에 parse_error를 기대하는 agent-w 시험 5건).
"""

from pathlib import Path

import pytest

import docparse
from docengine.errors import ErrorCode, ParseError
from docparse.errors import DocumentParseError, EncryptedDocumentError, UnsupportedFormatError
from docparse.extractors.select import FormatNotInstalledError, translate_parse_error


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


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("slides.pptx", b"not really slides"),
        ("sheet.xlsx", b"PK\x03\x04 not a zip archive"),
        ("report.pdf", b""),
        ("report.pdf", b"%PDF-1.4\n%not a pdf body"),
    ],
)
def test_unreadable_file_of_a_format_needing_parts_says_the_parts_are_missing(
    tmp_path: Path, name: str, content: bytes
) -> None:
    # 3차 회사 대조 2.5·2.8: agent-w 환경의 docparse는 .pdf·.pptx·.xlsx를 열기 전에 FormatNotInstalledError로 멈춘다.
    unreadable = tmp_path / name
    unreadable.write_bytes(content)

    with pytest.raises(DocumentParseError) as raised:
        docparse.build_document(unreadable)

    assert type(raised.value) is FormatNotInstalledError


def test_readable_pdf_is_still_read_without_the_parts_error(tmp_path: Path) -> None:
    import pypdfium2 as pdfium

    readable = tmp_path / "blank.pdf"
    document = pdfium.PdfDocument.new()
    document.new_page(200, 200)
    document.save(readable)

    built = docparse.build_document(readable)

    assert built.source_kind == "pdf"


def test_encrypted_pdf_stays_an_encrypted_error_not_a_parts_error(tmp_path: Path) -> None:
    # 부품 없음 사유는 읽지 못한(형식 불일치·손상) 파일에만 쓴다. 암호 pdf는 자기 사유(encrypted)를 지킨다.
    encrypted = tmp_path / "locked.pdf"
    encrypted.write_bytes(b"%PDF-1.6\n1 0 obj\n<<>>\nendobj\ntrailer\n<< /Root 1 0 R /Encrypt 2 0 R >>\n%%EOF\n")

    with pytest.raises(DocumentParseError) as raised:
        docparse.build_document(encrypted)

    assert type(raised.value) is EncryptedDocumentError
    assert raised.value.code == "encrypted"


@pytest.mark.parametrize("name", ["report.pdf", "slides.pptx", "sheet.xlsx"])
@pytest.mark.parametrize("code", [ErrorCode.LIMIT_EXCEEDED, ErrorCode.TOO_LARGE])
def test_limit_error_of_a_format_needing_parts_stays_a_parse_error(name: str, code: ErrorCode) -> None:
    translated = translate_parse_error(ParseError(code, "상한을 넘었습니다"), name)

    assert type(translated) is DocumentParseError
    assert translated.code == "parse_error"
