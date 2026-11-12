"""공개 오류 코드와 경고 코드. 표는 요구사항 정의서 12.4·12.5절을 그대로 옮긴다."""

from dataclasses import dataclass
from enum import StrEnum


class ErrorCode(StrEnum):
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    MISSING_COMPONENT = "MISSING_COMPONENT"
    ENCRYPTED = "ENCRYPTED"
    CORRUPT = "CORRUPT"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    PACKAGE_CORRUPT = "PACKAGE_CORRUPT"
    TOO_LARGE = "TOO_LARGE"
    BUSY = "BUSY"
    TIMEOUT = "TIMEOUT"
    ENGINE_CRASH = "ENGINE_CRASH"


@dataclass(frozen=True)
class ErrorSpec:
    meaning: str
    http_status: int
    cli_exit: int


#: 명령줄 종료 코드는 처리 실패가 모두 3이다(REQ-API-021).
ERROR_CODES: dict[ErrorCode, ErrorSpec] = {
    ErrorCode.UNSUPPORTED_FORMAT: ErrorSpec("2절 목록에 없는 형식", 415, 3),
    ErrorCode.MISSING_COMPONENT: ErrorSpec(
        "형식에 필요한 선택 설치 묶음이나 외부 프로그램이 없거나 지원 판 범위 밖", 501, 3
    ),
    ErrorCode.ENCRYPTED: ErrorSpec("암호가 없거나 틀림, 또는 풀 수 없는 암호 방식", 422, 3),
    ErrorCode.CORRUPT: ErrorSpec("형식 서명은 맞지만 구조가 손상됨", 422, 3),
    ErrorCode.LIMIT_EXCEEDED: ErrorSpec("REQ-ENG-004 상한 초과", 422, 3),
    ErrorCode.PACKAGE_CORRUPT: ErrorSpec("뷰 패키지 해시 불일치 또는 읽을 수 없는 판", 422, 3),
    ErrorCode.TOO_LARGE: ErrorSpec("요청 크기 상한 초과", 413, 3),
    ErrorCode.BUSY: ErrorSpec("대기열 상한 초과", 503, 3),
    ErrorCode.TIMEOUT: ErrorSpec("처리 시간 상한 초과", 504, 3),
    ErrorCode.ENGINE_CRASH: ErrorSpec("엔진 프로세스 비정상 종료", 500, 3),
}


class WarningCode(StrEnum):
    EXTENSION_MISMATCH = "EXTENSION_MISMATCH"
    UNSUPPORTED_CONTROL = "UNSUPPORTED_CONTROL"
    TEXT_LOSS = "TEXT_LOSS"
    PUA_UNMAPPED = "PUA_UNMAPPED"
    FONT_UNMAPPED = "FONT_UNMAPPED"
    FONT_SUBSTITUTED = "FONT_SUBSTITUTED"
    OCR_USED = "OCR_USED"
    VLM_UNAVAILABLE = "VLM_UNAVAILABLE"
    CONVERTED = "CONVERTED"
    RENDER_FALLBACK = "RENDER_FALLBACK"
    RENDER_DEGRADED = "RENDER_DEGRADED"
    LINK_UNRESOLVED = "LINK_UNRESOLVED"


WARNING_CODES: frozenset[WarningCode] = frozenset(WarningCode)


class ParseError(Exception):
    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message

    @property
    def http_status(self) -> int:
        return ERROR_CODES[self.code].http_status

    def to_json(self) -> dict[str, str]:
        return {"code": self.code.value, "message": self.message}
