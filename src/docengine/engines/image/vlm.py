"""VLM 연결 설정과 연결 확인(REQ-ENG-032·033). 쪽을 CPU 경로로 읽으면서 VLM을 못 쓴 까닭을 경고로 남긴다.

응답을 문서 모델로 바꾸는 일(REQ-ENG-031)은 쓸 모델과 서버가 정해지지 않아 아직 없다. 그래서 연결돼도 CPU 경로로 읽고 경고한다.
VLM은 선택 기능이므로 주소를 설정하지 않은 기본 프로필에서는 경고하지 않는다.
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import WarningRecord

URL_ENV = "DOCENGINE_VLM_URL"
MODEL_ENV = "DOCENGINE_VLM_MODEL"
TIMEOUT_ENV = "DOCENGINE_VLM_TIMEOUT_SECONDS"
#: 모델 이름 → 가중치 라이선스. 정의서 REQ-ENG-033의 후보이고, 모델 카드는 부록 C의 출처를 따랐다. 이 저장소에서 직접 확인하지는 않았다.
ALLOWED_MODELS = {"PaddleOCR-VL-1.6": "Apache-2.0", "MinerU2.5-Pro-2605": "Apache-2.0", "GLM-OCR": "MIT"}
#: 검증 안 됨: 실제 VLM 서버의 응답 시간을 측정하지 못한 어림값이다.
_DEFAULT_TIMEOUT_SECONDS = 30.0
_FIRST_SERVER_ERROR_STATUS = 500


@dataclass(frozen=True)
class VlmSettings:
    url: str
    model: str
    timeout_seconds: float


def settings_from_environment() -> VlmSettings | None:
    url = os.environ.get(URL_ENV)
    if not url:
        return None
    if urlsplit(url).scheme not in ("http", "https"):
        raise ParseError(ErrorCode.MISSING_COMPONENT, f"{URL_ENV}는 http 또는 https 주소여야 한다: {url}")
    model = os.environ.get(MODEL_ENV, "")
    if model not in ALLOWED_MODELS:
        raise ParseError(
            ErrorCode.MISSING_COMPONENT,
            f"{MODEL_ENV} 값 {model!r}은 허용 목록에 없다. 허용 목록: {', '.join(sorted(ALLOWED_MODELS))}",
        )
    return VlmSettings(url, model, float(os.environ.get(TIMEOUT_ENV, _DEFAULT_TIMEOUT_SECONDS)))


def _connection_problem(settings: VlmSettings) -> str | None:
    try:
        with urllib.request.urlopen(settings.url, timeout=settings.timeout_seconds):  # 위에서 http·https만 받는다.
            return None
    except urllib.error.HTTPError as error:
        # 4xx는 서버가 응답했다는 뜻이다. 첫 주소의 경로가 없어도 연결은 된 것이다.
        return f"서버 오류 {error.code}" if error.code >= _FIRST_SERVER_ERROR_STATUS else None
    except TimeoutError:
        return f"{settings.timeout_seconds}초 안에 응답하지 않음"
    except OSError as error:
        return f"연결 실패: {error}"


class VlmGate:
    """문서 하나에서 VLM이 필요한 쪽을 처음 만날 때 한 번만 연결을 확인하고 경고를 만든다."""

    def __init__(self) -> None:
        self._checked = False

    def warnings_for_page(self, page: int) -> list[WarningRecord]:
        if self._checked:
            return []
        self._checked = True
        settings = settings_from_environment()
        if settings is None:
            return []
        problem = _connection_problem(settings) or "응답을 문서 모델로 바꾸는 기능이 아직 없음"
        return [
            WarningRecord(
                WarningCode.VLM_UNAVAILABLE, f"VLM {settings.model}을 쓰지 못해 CPU 경로로 읽었다: {problem}", page=page
            )
        ]
