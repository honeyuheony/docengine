"""docparse.errors. 상위 클래스는 docparse 0.4.0 계약 JSON의 bases다. code는 2차 계약 JSON에 있는 DocumentParseError·
UnknownFormatError(이 클래스를 상속)·VersionMismatchError만 확인했고 나머지는 이름으로 짝지었다(docs/compat/mapping.md)."""


class DocumentParseError(ValueError):
    """docengine ParseError를 옮겨 낸다. 원래 오류는 __cause__에 있다."""

    code = "parse_error"


class UnsupportedFormatError(DocumentParseError):
    code = "unsupported_format"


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
    """호환 계층은 render_rea_page_html이 다른 format의 rea 서식을 받을 때만 낸다(추론, docs/mission/viewpath9.md)."""

    code = "version_mismatch"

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
