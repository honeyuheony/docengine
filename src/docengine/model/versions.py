"""저장된 정본·패키지를 다시 만들어야 하는지 판 정보로 판단한다(REQ-VER-009)."""

from dataclasses import dataclass
from enum import StrEnum

from docengine.model.types import RESULT_VERSION, SCHEMA_VERSION, VIEW_OUTPUT_VERSION, ResultVersion


class Reprocess(StrEnum):
    NONE = "none"
    RECOMMENDED = "recommended"
    REQUIRED = "required"


@dataclass(frozen=True)
class ReprocessAdvice:
    schema: Reprocess
    document_model: Reprocess
    page_model: Reprocess
    view_output: Reprocess


def _major(version: str) -> int:
    return int(version.split(".", 1)[0])


def needs_reprocess(
    schema_version: str,
    result_version: ResultVersion,
    view_output: int | None = None,
    *,
    current_schema: str = SCHEMA_VERSION,
    current_result: ResultVersion = RESULT_VERSION,
    current_view_output: int = VIEW_OUTPUT_VERSION,
) -> ReprocessAdvice:
    """스키마 주 판이 두 판 이상 뒤처졌을 때만 필수이고, 그 밖의 뒤처짐은 권고다. 더 새 판의 저장물은 다시 만들지 않는다.

    view_output은 저장된 패키지의 뷰 출력 판이다. 모르면(None) 뷰 출력은 판단하지 않는다.
    """
    behind = _major(current_schema) - _major(schema_version)
    if behind >= 2:
        schema = Reprocess.REQUIRED
    elif behind == 1 or (
        behind == 0 and schema_version != current_schema and _minor(schema_version) < _minor(current_schema)
    ):
        schema = Reprocess.RECOMMENDED
    else:
        schema = Reprocess.NONE

    def result_advice(stored: int, current: int) -> Reprocess:
        return Reprocess.RECOMMENDED if stored < current else Reprocess.NONE

    view = Reprocess.NONE
    if view_output is not None:
        view = result_advice(view_output, current_view_output)
    return ReprocessAdvice(
        schema,
        result_advice(result_version.document_model, current_result.document_model),
        result_advice(result_version.page_model, current_result.page_model),
        view,
    )


def _minor(version: str) -> int:
    """부 판이 없는 판("1")은 부 판 0("1.0")과 같다."""
    _, _, minor = version.partition(".")
    return int(minor) if minor else 0
