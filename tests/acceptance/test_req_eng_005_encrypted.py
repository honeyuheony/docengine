"""REQ-ENG-005: 암호 문서(HWP, PDF, OOXML, ODF)는 암호가 주어지면 풀고, 없거나 틀리면 ENCRYPTED로 거부한다.

이 시험은 판별과 암호 확인 단계까지 본다. 실제로 암호를 푸는 일은 형식 엔진의 몫이다.
"""

import os
from pathlib import Path

import pytest
from test_req_eng_001_engine_interface import FakePdfEngine
from test_req_eng_002_signature import build_cfb, build_zip, hwp5_file_header

from docengine.engines import EngineOptions, EngineRegistry, detect, require_password, run
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode

HWP_ENCRYPTED_FLAG = 0x02
HWP_DISTRIBUTION_FLAG = 0x04
#: 말뭉치 manifest.csv에서 「암호 문서」·「배포용 문서」로 적힌 hwp5 표본.
REAL_ENCRYPTED_HWP = "oss/pyhwp/tests__hwp5_tests__fixtures__password-12345.hwp"
REAL_DISTRIBUTION_HWP = "oss/pyhwp/tests__hwp5_tests__fixtures__viewtext.hwp"

ODF_ENCRYPTED_MANIFEST = (
    b'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
    b'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml">'
    b'<manifest:encryption-data manifest:checksum-type="SHA1/1K" manifest:checksum="AA=="/>'
    b"</manifest:file-entry></manifest:manifest>"
)
ODF_PLAIN_MANIFEST = (
    b'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
    b'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
    b"</manifest:manifest>"
)
OOXML_ENCRYPTED = build_cfb({"EncryptionInfo": b"\x04\x00\x04\x00" + b"\0" * 60, "EncryptedPackage": b"\0" * 64})

ENCRYPTED: list[tuple[str, bytes, FormatCode]] = [
    ("a.hwp", build_cfb({"FileHeader": hwp5_file_header(flags=HWP_ENCRYPTED_FLAG)}), FormatCode.HWP5),
    ("a.pdf", b"%PDF-1.6\n1 0 obj\n<<>>\nendobj\ntrailer\n<< /Root 1 0 R /Encrypt 2 0 R >>\n%%EOF\n", FormatCode.PDF),
    ("a.docx", OOXML_ENCRYPTED, FormatCode.DOCX),
    ("a.pptx", OOXML_ENCRYPTED, FormatCode.PPTX),
    ("a.xlsx", OOXML_ENCRYPTED, FormatCode.XLSX),
    ("a.odt", build_zip([("mimetype", b"application/vnd.oasis.opendocument.text"),
                         ("META-INF/manifest.xml", ODF_ENCRYPTED_MANIFEST)]), FormatCode.ODT),
    ("a.hwpx", build_zip([("mimetype", b"application/hwp+zip"),
                          ("META-INF/manifest.xml", ODF_ENCRYPTED_MANIFEST)]), FormatCode.HWPX),
]  # fmt: skip

PLAIN: list[tuple[str, bytes, FormatCode]] = [
    ("a.hwp", build_cfb({"FileHeader": hwp5_file_header()}), FormatCode.HWP5),
    ("a.pdf", b"%PDF-1.6\n1 0 obj\n<<>>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n", FormatCode.PDF),
    ("a.odt", build_zip([("mimetype", b"application/vnd.oasis.opendocument.text"),
                         ("META-INF/manifest.xml", ODF_PLAIN_MANIFEST)]), FormatCode.ODT),
]  # fmt: skip


def corpus_file(relative: str, fallback: bytes) -> bytes:
    corpus = os.environ.get("REA_HWP_CORPUS")
    path = Path(corpus, relative) if corpus else None
    # 말뭉치가 없는 기계에서는 같은 FileHeader 속성을 가진 손으로 만든 바이트로 대신한다.
    return path.read_bytes() if path and path.is_file() else fallback


@pytest.mark.parametrize(("name", "payload", "expected"), ENCRYPTED, ids=[n for n, _, _ in ENCRYPTED])
def test_req_eng_005_encrypted_is_detected(name: str, payload: bytes, expected: FormatCode) -> None:
    detection = detect(payload, name)
    assert detection.format is expected
    assert detection.encrypted is True


@pytest.mark.parametrize(("name", "payload", "expected"), PLAIN, ids=[n for n, _, _ in PLAIN])
def test_req_eng_005_plain_is_not_encrypted(name: str, payload: bytes, expected: FormatCode) -> None:
    detection = detect(payload, name)
    assert detection.format is expected
    assert detection.encrypted is False


@pytest.mark.parametrize(("name", "payload", "expected"), ENCRYPTED, ids=[n for n, _, _ in ENCRYPTED])
def test_req_eng_005_missing_password_is_encrypted_error(name: str, payload: bytes, expected: FormatCode) -> None:
    with pytest.raises(ParseError) as info:
        require_password(detect(payload, name), None)
    assert info.value.code is ErrorCode.ENCRYPTED


def test_req_eng_005_real_encrypted_hwp() -> None:
    payload = corpus_file(REAL_ENCRYPTED_HWP, ENCRYPTED[0][1])
    detection = detect(payload, "password.hwp")
    assert (detection.format, detection.encrypted, detection.distribution) == (FormatCode.HWP5, True, False)


def test_req_eng_005_real_distribution_hwp_needs_no_password() -> None:
    fallback = build_cfb({"FileHeader": hwp5_file_header(flags=HWP_DISTRIBUTION_FLAG)})
    detection = detect(corpus_file(REAL_DISTRIBUTION_HWP, fallback), "viewtext.hwp")
    assert (detection.format, detection.encrypted, detection.distribution) == (FormatCode.HWP5, False, True)
    require_password(detection, None)


def test_req_eng_005_encrypted_ooxml_without_known_extension_is_encrypted_error() -> None:
    with pytest.raises(ParseError) as info:
        detect(OOXML_ENCRYPTED, "a.bin")
    assert info.value.code is ErrorCode.ENCRYPTED


def test_req_eng_005_run_rejects_encrypted_pdf_without_password() -> None:
    registry = EngineRegistry()
    registry.register(FakePdfEngine())
    with pytest.raises(ParseError) as info:
        run(ENCRYPTED[1][1], "a.pdf", EngineOptions(), registry=registry)
    assert info.value.code is ErrorCode.ENCRYPTED


def test_req_eng_005_run_passes_encrypted_pdf_with_password_to_engine() -> None:
    registry = EngineRegistry()
    registry.register(FakePdfEngine(page_count=1))
    result = run(ENCRYPTED[1][1], "a.pdf", EngineOptions(password="pw"), registry=registry).result()
    assert result.pages is not None and len(result.pages) == 1
