"""형식 엔진 인터페이스와 형식 코드별 엔진 등록표(REQ-ENG-001)."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar

from docengine.engines.detect import Detection
from docengine.engines.limits import LimitGuard, Limits
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, EngineRole, FormatCode, Page


@dataclass(frozen=True)
class EngineOptions:
    password: str | None = None
    #: None이면 형식별 기본 상한(DEFAULT_LIMITS)을 쓴다.
    limits: Limits | None = None
    #: 문서 안 그림의 글을 OCR로 읽어 그림 요소의 자식 글로 둔다(REQ-ENG-008). 모델이 없으면 경고만 남는다.
    ocr_images: bool = True
    #: 그림 OCR 줄을 제목·문단·표로 나눈다. 끄면 줄을 문단으로만 묶는다. 지금은 hwp5만 쓴다.
    picture_layout: bool = False
    #: 끄면 머리말·꼬리말 그림은 OCR하지 않고 그림 목록에 furniture_skipped로 남긴다. 지금은 hwp5만 쓴다.
    ocr_furniture_pictures: bool = True
    #: 끄면 흐름 보기가 본래 보기인 txt·html·md·csv는 조판 백엔드를 부르지 않는다. 서버 준비 점검이 엔진만 점검할 때 쓴다.
    flow_format_pages: bool = True


class EngineContext:
    """엔진 프로세스 안에서 상한 감시기와 쪽 내보내기 통로를 엔진에 건넨다."""

    def __init__(
        self,
        detection: Detection,
        guard: LimitGuard,
        send_page: Callable[[Page], None],
        send_image: Callable[[str, bytes, str], None] | None = None,
    ) -> None:
        self.detection = detection
        self.guard = guard
        self._send_page = send_page
        self._send_image = send_image
        self._last_page = 0

    def emit_page(self, page: Page) -> None:
        if page.page <= self._last_page:
            raise RuntimeError(f"쪽 순서가 어긋났다: {self._last_page}쪽 다음에 {page.page}쪽을 냈다")
        self.guard.add_page()
        self._last_page = page.page
        self._send_page(page)

    def emit_image(self, ref: str, data: bytes, media_type: str) -> None:
        """정본 그림 ref(SHA-256)가 가리키는 바이트를 호출자에게 넘긴다. 그림 바이트는 정본 밖에 둔다."""
        if self._send_image is not None:
            self._send_image(ref, data, media_type)


class Engine(ABC):
    name: ClassVar[str]
    version: ClassVar[str]
    formats: ClassVar[frozenset[FormatCode]]

    @abstractmethod
    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        """쪽 모델은 ctx.emit_page로 쪽 순서대로 내보낸다. 돌려준 정본의 pages는 내보낸 쪽이 없을 때만 쓴다."""


def interface_problems(engine: Engine) -> list[str]:
    problems: list[str] = []
    for attribute in ("name", "version"):
        value = getattr(engine, attribute, None)
        if not isinstance(value, str) or not value:
            problems.append(f"{attribute}가 비어 있지 않은 문자열이 아니다")
    formats = getattr(engine, "formats", None)
    if not isinstance(formats, frozenset) or not formats:
        problems.append("formats가 비어 있지 않은 frozenset이 아니다")
    elif not all(isinstance(fmt, FormatCode) for fmt in formats):
        problems.append("formats에 2절 형식 코드(FormatCode)가 아닌 값이 있다")
    if not callable(getattr(engine, "parse", None)):
        problems.append("parse를 구현하지 않았다")
    return problems


class EngineRegistry:
    def __init__(self) -> None:
        self._main: dict[FormatCode, Engine] = {}
        self._fallbacks: dict[FormatCode, list[Engine]] = {}

    def register(self, engine: Engine, role: EngineRole = EngineRole.MAIN) -> None:
        if problems := interface_problems(engine):
            raise ValueError(f"엔진 {type(engine).__name__}이 인터페이스를 지키지 않는다: {'; '.join(problems)}")
        if role not in (EngineRole.MAIN, EngineRole.FALLBACK):
            raise ValueError(f"형식 엔진 역할은 main이나 fallback이어야 한다: {role}")
        for fmt in engine.formats:
            if role is EngineRole.MAIN:
                if fmt in self._main:
                    raise ValueError(f"{fmt}에는 이미 주 엔진 {self._main[fmt].name}이 있다")
                self._main[fmt] = engine
            else:
                self._fallbacks.setdefault(fmt, []).append(engine)

    def engines(self) -> tuple[Engine, ...]:
        unique: dict[int, Engine] = {}
        for engine in [*self._main.values(), *(e for es in self._fallbacks.values() for e in es)]:
            unique.setdefault(id(engine), engine)
        return tuple(unique.values())

    def registered_formats(self) -> frozenset[FormatCode]:
        return frozenset(self._main)

    def missing_formats(self) -> frozenset[FormatCode]:
        return frozenset(FormatCode) - self.registered_formats()

    def main_engine(self, fmt: FormatCode) -> Engine:
        engine = self._main.get(fmt)
        if engine is None:
            raise ParseError(ErrorCode.MISSING_COMPONENT, f"{fmt} 형식의 주 엔진이 설치되지 않았다")
        return engine

    def fallback_engines(self, fmt: FormatCode) -> tuple[Engine, ...]:
        return tuple(self._fallbacks.get(fmt, ()))


#: 기본 등록표. docengine.engines를 import할 때 설치된 형식 엔진을 등록한다.
REGISTRY = EngineRegistry()
