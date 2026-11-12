"""REQ-ENG-003: 텍스트 형식(html, md, txt, csv)의 문자 부호화를 UTF-8, UTF-16(BOM), CP949 가운데에서 판별한다."""

import codecs

import pytest

from docengine.engines import TextEncoding, detect, detect_encoding
from docengine.model import FormatCode

KOREAN = "한글 문서 엔진의 부호화 판별 표본입니다. 가나다라 ABC 123\n둘째 줄, 쉼표\n"
HTML = "<!doctype html><html><head><title>제목</title></head><body>본문 글</body></html>"

SAMPLES: list[tuple[str, bytes, TextEncoding]] = [
    ("utf-8", KOREAN.encode("utf-8"), TextEncoding.UTF8),
    ("utf-8-bom", codecs.BOM_UTF8 + KOREAN.encode("utf-8"), TextEncoding.UTF8),
    ("utf-8-ascii", b"plain ascii only\n", TextEncoding.UTF8),
    ("utf-16-le-bom", codecs.BOM_UTF16_LE + KOREAN.encode("utf-16-le"), TextEncoding.UTF16),
    ("utf-16-be-bom", codecs.BOM_UTF16_BE + KOREAN.encode("utf-16-be"), TextEncoding.UTF16),
    ("cp949", KOREAN.encode("cp949"), TextEncoding.CP949),
    ("cp949-extended", "똠방각하 펲".encode("cp949"), TextEncoding.CP949),
]


@pytest.mark.parametrize(("label", "payload", "expected"), SAMPLES, ids=[s[0] for s in SAMPLES])
def test_req_eng_003_detect_encoding(label: str, payload: bytes, expected: TextEncoding) -> None:
    assert detect_encoding(payload) is expected


@pytest.mark.parametrize("extension", ["txt", "md", "csv"])
@pytest.mark.parametrize(("label", "payload", "expected"), SAMPLES, ids=[s[0] for s in SAMPLES])
def test_req_eng_003_text_formats_carry_encoding(
    extension: str, label: str, payload: bytes, expected: TextEncoding
) -> None:
    detection = detect(payload, f"a.{extension}")
    assert detection.format is FormatCode(extension)
    assert detection.encoding is expected


@pytest.mark.parametrize("encoding", [TextEncoding.UTF8, TextEncoding.UTF16, TextEncoding.CP949])
def test_req_eng_003_html_detected_after_decoding(encoding: TextEncoding) -> None:
    payload = HTML.encode(encoding.value)
    detection = detect(payload, "page.html")
    assert detection.format is FormatCode.HTML
    assert detection.encoding is encoding


def test_req_eng_003_decoded_text_matches_original() -> None:
    for _, payload, expected in SAMPLES:
        assert payload.decode(expected.value).lstrip("\ufeff") in {KOREAN, "plain ascii only\n", "똠방각하 펲"}


def test_req_eng_003_binary_is_not_text() -> None:
    assert detect_encoding(b"\x00\x01\x02\xff\xfe\x00\x00\x80") is None
    assert detect_encoding(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") is None


def test_req_eng_003_binary_formats_have_no_encoding() -> None:
    assert detect(b"%PDF-1.7\n", "a.pdf").encoding is None
