"""보통 문단 표지 형식과 그려진 표지 찾기, 배치용 표 규칙."""

import pytest

from docengine.engines.hwp.markers import (
    LONG_CELL_LETTERS,
    drawn_marker,
    is_layout_table,
    scheme_of,
    typed_list_marker,
    typed_number,
)
from docengine.model import MarkerType


@pytest.mark.parametrize(
    ("text", "marker", "scheme", "depth"),
    [
        ("제1조(목적) 이 법은", "제1조", "article", 0),
        ("제 3 조 정의", "제 3 조", "article", 0),
        ("제2조의2 특례", "제2조의2", "article", 0),
        ("① 누구든지", "①", "circled", 1),
        ("1. 총칙", "1.", "decimal", 2),
        ("가. 범위", "가.", "hangul", 3),
        ("1) 정의", "1)", "decimal_paren", 4),
        ("가) 항목", "가)", "hangul_paren", 5),
        ("(1) 항목", "(1)", "decimal_enclosed", 6),
        ("(가) 항목", "(가)", "hangul_enclosed", 7),
        ("㉠ 항목", "㉠", "hangul_circled", 8),
        ("1.2. 구조", "1.2.", "decimal_dotted", 2),
        ("1.2.3 구조", "1.2.3", "decimal_dotted", 2),
    ],
)
def test_typed_number(text: str, marker: str, scheme: str, depth: int) -> None:
    found = typed_number(text)
    assert found is not None
    assert (found.marker, found.scheme, found.depth) == (marker, scheme, depth)


@pytest.mark.parametrize(
    "text",
    [
        "0.7 mm",
        "1.5배 늘었다",
        "2024.1.1부터",
        "10% 증가",
        "제1차 회의",
        "가나다 순",
        "다.음",
        "(주)회사",
        "3명",
        "100",
    ],
)
def test_ordinary_text_is_not_a_number(text: str) -> None:
    assert typed_number(text) is None


@pytest.mark.parametrize(
    ("text", "marker", "kind"),
    [
        ("□ 추진 배경", "□", MarkerType.BULLET),
        ("○ 세부 내용", "○", MarkerType.BULLET),
        ("- 내용", "-", MarkerType.BULLET),
        ("※ 참고", "※", MarkerType.ANNOTATION),
        ("*주석", "*", MarkerType.ANNOTATION),
    ],
)
def test_typed_list_marker(text: str, marker: str, kind: MarkerType) -> None:
    assert typed_list_marker(text) == (marker, kind)


@pytest.mark.parametrize("text", ["-5도", "내용", "□", "·내용", "ㅇ"])
def test_ordinary_text_is_not_a_list_marker(text: str) -> None:
    assert typed_list_marker(text) is None


@pytest.mark.parametrize(
    ("text", "line", "marker"),
    [
        ("서버 구성", "1.1. 서버 구성", "1.1."),
        ("서버 구성", "서버 구성", None),
        ("내용 입니다", "● 내용입니다", "●"),
        ("찾지 못하는 글", "전혀 다른 글줄", None),
        ("가", "1) 가", "1)"),
    ],
)
def test_drawn_marker(text: str, line: str, marker: str | None) -> None:
    assert drawn_marker(text, line) == marker


def test_scheme_of_unknown_marker_is_none() -> None:
    assert scheme_of("★★") is None
    found = scheme_of(" 1. ")
    assert found is not None and found.scheme == "decimal"


@pytest.mark.parametrize(
    ("cols", "texts", "layout"),
    [
        (1, ["짧은 글"], True),
        (1, ["행1", "행2"], True),
        (3, ["이름", "값", "비고"], False),
        (2, ["가" * LONG_CELL_LETTERS, "값"], False),
        (2, ["가" * (LONG_CELL_LETTERS + 1), "값"], True),
    ],
)
def test_layout_table_rule(cols: int, texts: list[str], layout: bool) -> None:
    assert is_layout_table(cols, texts) is layout
