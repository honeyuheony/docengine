"""docparse 0.4.0 계약을 확인하지 못해 호환 계층이 동작을 정하지 않은 이름이 내는 오류. 이름별 대응: docs/compat/mapping.md"""

from collections.abc import Callable
from enum import EnumType
from typing import NoReturn

#: 확정에 필요한 자료의 공통 앞부분. 이름마다 볼 docparse·agent-w 파일을 뒤에 붙인다.
CONTRACT_SOURCE = "회사 기계에서 tools/extract_docparse_contract.py로 뽑은 계약 JSON"


class CompatGapError(NotImplementedError):
    def __init__(self, name: str, unknown: str, needed: str) -> None:
        super().__init__(
            f"docparse 호환 계층은 {name}의 동작을 아직 정하지 않았습니다. "
            f"확인하지 못한 것: {unknown}. 확정에 필요한 자료: {needed}. 대응표: docs/compat/mapping.md"
        )
        self.contract_name = name
        self.unknown = unknown
        self.needed = needed

    def __reduce__(self) -> tuple[type["CompatGapError"], tuple[str, str, str]]:
        # 기본 복원은 args(문구 하나)로 __init__을 불러 TypeError가 난다. 작업 프로세스의 오류를 부모가 받으려면 필요하다.
        return type(self), (self.contract_name, self.unknown, self.needed)


class CompatGapAttributeError(CompatGapError, AttributeError):
    """없는 속성을 읽을 때 낸다. AttributeError이므로 hasattr는 False, getattr 기본값은 그대로 돌아온다."""


def unconfirmed_function(name: str, unknown: str, needed: str) -> Callable[..., NoReturn]:
    def call(*args: object, **kwargs: object) -> NoReturn:
        raise CompatGapError(name, unknown, needed)

    call.__name__ = call.__qualname__ = name.rpartition(".")[2]
    call.__doc__ = f"docparse 0.4.0 계약 미확인. 확인하지 못한 것: {unknown}"
    return call


class UnconfirmedClass:
    """만들면 CompatGapError를 낸다. 하위 클래스는 _unknown·_needed를 채운다."""

    _unknown = "필드 이름과 형"
    _needed = CONTRACT_SOURCE

    def __init__(self, *args: object, **kwargs: object) -> None:
        cls = type(self)
        raise CompatGapError(f"{cls.__module__}.{cls.__qualname__}", cls._unknown, cls._needed)


class UnconfirmedEnumType(EnumType):
    """구성원을 모르는 enum. 구성원을 읽거나 값으로 찾으면 CompatGapError를 낸다."""

    _unknown = "구성원 이름과 값"
    _needed = CONTRACT_SOURCE

    def __getattr__(cls, name: str) -> NoReturn:
        if name.startswith("_"):
            raise AttributeError(name)
        raise CompatGapAttributeError(f"{cls.__module__}.{cls.__qualname__}.{name}", cls._unknown, cls._needed)

    def __call__(cls, *args: object, **kwargs: object) -> NoReturn:
        raise CompatGapError(f"{cls.__module__}.{cls.__qualname__}", cls._unknown, cls._needed)
