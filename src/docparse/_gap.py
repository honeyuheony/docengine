"""docparse 0.4.0의 동작을 확인하지 못해 호환 계층이 결과를 내지 않는 이름이 내는 오류. 이름별 대응: docs/compat/mapping.md
agent-w는 일부 호출을 넓은 except Exception으로 받으므로, 오류를 내기 전에 로거에 WARNING을 남긴다."""

import logging

#: 확정에 필요한 자료의 공통 앞부분. 이름마다 볼 docparse·agent-w 자료를 뒤에 붙인다.
CONTRACT_SOURCE = "회사 기계에서 tools/extract_docparse_contract.py --sample로 뽑은 출력 구조"
#: agent-w가 추출 경고 수를 세는 로거다. 미완성 호출도 그 수에 들어가게 같은 로거에 남긴다.
GAP_LOGGER = logging.getLogger("docparse.extractors.hwp.extract")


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


def logged_gap(name: str, unknown: str, needed: str) -> CompatGapError:
    """미완성 호출을 로거에 남기고 낼 오류를 돌려준다."""
    error = CompatGapError(name, unknown, needed)
    GAP_LOGGER.warning("docparse 호환 계층의 미완성 호출: %s(확인하지 못한 것: %s)", name, unknown)
    return error


def log_empty_fields(name: str, fields: str) -> None:
    """뜻을 모르거나 정본에 없어 빈 값으로 채운 칸을 미완성 호출과 같은 로거에 남긴다. 결과는 그대로 돌려준다."""
    GAP_LOGGER.warning("docparse 호환 계층의 빈 값 칸: %s(%s)", name, fields)


class UnconfirmedClass:
    """만들면 CompatGapError를 낸다. 하위 클래스는 _unknown·_needed를 채운다."""

    _unknown = "필드 이름과 형"
    _needed = CONTRACT_SOURCE

    def __init__(self, *args: object, **kwargs: object) -> None:
        cls = type(self)
        raise logged_gap(f"{cls.__module__}.{cls.__qualname__}", cls._unknown, cls._needed)
