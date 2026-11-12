"""REQ-SRV-006: 호출자가 준 키로 패키지를 파일별 AES-256-GCM으로 암호화하고, 키는 남기지 않는다."""

import pytest

from docengine.errors import ErrorCode, ParseError
from docengine.package import decrypt_package, encrypt_package

FILES = [("head.json", b'{"a": 1}'), ("pages/0001.svg", b"<svg/>"), ("complete.json", b"{}")]
KEY = bytes(range(32))


def test_req_srv_006_each_file_is_encrypted_separately_and_round_trips() -> None:
    sealed = encrypt_package(FILES, KEY)
    assert [name for name, _ in sealed] == [name for name, _ in FILES]
    assert all(data != plain and plain not in data for (_, data), (_, plain) in zip(sealed, FILES, strict=True))
    assert decrypt_package(sealed, KEY) == FILES


def test_req_srv_006_nonce_is_random_per_file_and_per_call() -> None:
    first, second = encrypt_package(FILES, KEY), encrypt_package(FILES, KEY)
    assert all(a[1][:12] != b[1][:12] for a, b in zip(first, second, strict=True))
    assert len({data[:12] for _, data in first}) == len(FILES)


def test_req_srv_006_wrong_key_or_moved_file_is_package_corrupt() -> None:
    sealed = encrypt_package(FILES, KEY)
    with pytest.raises(ParseError) as info:
        decrypt_package(sealed, bytes(32))
    assert info.value.code is ErrorCode.PACKAGE_CORRUPT
    swapped = [(sealed[1][0], sealed[0][1]), sealed[0], sealed[2]]
    with pytest.raises(ParseError):
        decrypt_package(swapped, KEY)


def test_req_srv_006_key_must_be_256_bits() -> None:
    with pytest.raises(ValueError):
        encrypt_package(FILES, bytes(16))
