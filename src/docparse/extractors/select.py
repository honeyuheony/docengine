"""docparse.extractors.select. 오류의 상위 클래스와 시그니처는 docparse 0.4.0 계약 JSON 그대로다."""

from pathlib import PurePath

from docengine.errors import ErrorCode, ParseError
from docparse._gap import CONTRACT_SOURCE, logged_gap
from docparse.errors import DocumentParseError, EncryptedDocumentError, UnsupportedFormatError
from docparse.extractors import Extractor


class UnknownFormatError(UnsupportedFormatError):
    """docengine ErrorCode.UNSUPPORTED_FORMAT, 그리고 source_kind_of가 모르는 확장자."""


class FormatNotInstalledError(UnknownFormatError):
    """docengine ErrorCode.MISSING_COMPONENT(형식에 필요한 선택 설치 묶음이 없음)."""


#: 확장자 → docparse source_kind. 값의 종류는 회사 리뷰 2.4절, 확장자 목록은 추론이다(KNOWN_EXTENSIONS 미확인).
_KINDS_BY_SUFFIX: dict[str, str] = {
    ".hwp": "hwp",
    ".pdf": "pdf",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".bmp": "image",
    ".tif": "image",
    ".tiff": "image",
    ".webp": "image",
}


def translate_parse_error(error: ParseError) -> DocumentParseError:
    if error.code is ErrorCode.UNSUPPORTED_FORMAT:
        return UnknownFormatError(error.message)
    if error.code is ErrorCode.MISSING_COMPONENT:
        return FormatNotInstalledError(error.message)
    if error.code is ErrorCode.ENCRYPTED:
        return EncryptedDocumentError(error.message)
    return DocumentParseError(str(error))


def source_kind_of(path) -> str:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    """파일을 열지 않고 이름의 확장자만 본다(docparse 0.4.0은 없는 파일 이름에도 값을 돌려줬다)."""
    suffix = PurePath(path).suffix.lower()
    kind = _KINDS_BY_SUFFIX.get(suffix)
    if kind is None:
        raise UnknownFormatError(f"확장자 {suffix or '(없음)'}의 형식을 모릅니다")
    return kind


def extractor_for(path, *, image_dir=None) -> Extractor:  # type: ignore[no-untyped-def]  # 계약 모양 그대로다
    raise logged_gap(
        "docparse.extractor_for",
        "돌려주는 HwpExtractor의 strict·visible_tables 값과 메서드 출력",
        f"{CONTRACT_SOURCE}의 extractor_for 항목",
    )
