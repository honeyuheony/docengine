"""REQ-CMP-002: docparse.layout·TableGrid 데이터 클래스가 docparse 0.4.0과 같은 방식으로 만들어지고 고쳐지지 않는다.

frozen 여부는 계약 JSON(2차 추출)의 frozen 값, Border 필드 순서는 회사 출력 비교에 실린 d01 값의 repr이 근거다.
"""

import dataclasses

import pytest

from docparse import TableGrid
from docparse.layout import Border, CellLook, TableLook


def test_border_is_built_from_positional_kind_width_and_color() -> None:
    border = Border("SOLID", 0.34, "#000000")

    assert (border.kind, border.width_pt, border.color) == ("SOLID", 0.34, "#000000")


@pytest.mark.parametrize(
    ("instance", "field"),
    [
        (TableGrid((), {}), "tables"),
        (TableLook({}), "cells"),
        (CellLook("구분", None, None, None, None, None, 50.0, 3.0, ""), "text"),
    ],
)
def test_table_look_classes_refuse_field_assignment(instance: object, field: str) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(instance, field, None)
