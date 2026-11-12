"""docparse.errors. 기반 클래스와 생성자 인자는 추측이다(docs/compat/mapping.md)."""


class DocumentParseError(Exception):
    """docengine ParseError를 옮겨 낸다. 원래 오류는 __cause__에 있다."""


class VersionMismatchError(DocumentParseError):
    pass
