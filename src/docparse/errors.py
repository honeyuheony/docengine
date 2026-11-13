"""docparse.errors. 상위 클래스는 docparse 0.4.0 계약 JSON의 bases, code 값은 회사 리뷰 보고서에 적힌 값이다.
code가 어느 클래스의 값인지는 DocumentParseError만 확인했고 나머지는 이름으로 짝지었다(docs/compat/mapping.md)."""


class DocumentParseError(ValueError):
    """docengine ParseError를 옮겨 낸다. 원래 오류는 __cause__에 있다."""

    code = "parse_error"


class UnsupportedFormatError(DocumentParseError):
    code = "unsupported_format"  # 추론: 이름으로 짝지음


class EncryptedDocumentError(DocumentParseError):
    """상위 클래스는 추론이다(계약 JSON에 이름만 있다)."""

    code = "encrypted"  # 추론: 이름으로 짝지음


class DistributionDocumentError(DocumentParseError):
    """상위 클래스는 추론이다(계약 JSON에 이름만 있다)."""

    code = "distribution"  # 추론: 이름으로 짝지음


class DrmDocumentError(DocumentParseError):
    """상위 클래스는 추론이다(계약 JSON에 이름만 있다)."""

    code = "drm"  # 추론: 이름으로 짝지음


class TextLossError(DocumentParseError):
    """상위 클래스는 추론이다(계약 JSON에 이름만 있다)."""

    code = "text_loss"  # 추론: 이름으로 짝지음


class VersionMismatchError(ValueError):
    """호환 계층은 이 오류를 내지 않는다. 어떤 경우에 내는지 확인하지 못했다."""

    code = "version_mismatch"  # 추론: 이름으로 짝지음

    def __init__(self, found, minimum: str) -> None:  # type: ignore[no-untyped-def]  # 계약의 found에는 형 주석이 없다
        super().__init__(found, minimum)
        self.found = found
        self.minimum = minimum


__all__ = [
    "DistributionDocumentError",
    "DocumentParseError",
    "DrmDocumentError",
    "EncryptedDocumentError",
    "TextLossError",
    "UnsupportedFormatError",
    "VersionMismatchError",
]
