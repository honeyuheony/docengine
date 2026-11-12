"""hwp5 문단의 목록·번호 표지와 배치용 표 판별(REQ-MOD-010·016, REQ-PAR의 layout_table).

원본 머리 종류(번호·글머리표)가 있으면 조판이 그린 표지를 쓰고, 보통 문단으로 친 표지는 글 앞머리의 형식으로 찾는다.
공개 정답이 없어 규칙의 일치율은 검증 안 됨: 표지가 한글 인쇄 PDF에 있는지만 대리 측정했다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from docengine.model import MarkerType

#: 표 칸 글이 이보다 길면 본문을 담은 배치용 표로 본다. 검증 안 됨: 정의서는 「칸이 긴 본문」이라고만 적었고 H1 표본을 보고 정한 값이다.
LONG_CELL_LETTERS = 200
_HANGUL_ORDER = "가나다라마바사아자차카타파하"
#: (체계, 표지 형식, 깊이). 깊이는 법령의 조·항·호·목과 공문서 항목 차례를 따른다. 위에서부터 먼저 맞는 것을 쓴다.
_NUMBER_SCHEMES = tuple(
    (name, re.compile(pattern), depth)
    for name, pattern, depth in (
        ("article", r"제\s?\d+\s?(?:조(?:의\s?\d+)?|장|절|편|관)(?=[\s(（]|$)", 0),
        ("circled", r"[①-⑳]", 1),
        ("decimal", r"\d{1,3}\.(?=\s|$)", 2),
        # 「0.7 mm」 같은 소수와 구별하려고 마침표로 끝나거나 점이 둘 이상인 것만 본다.
        ("decimal_dotted", r"\d{1,3}(?:\.\d{1,3})+\.(?=\s|$)|\d{1,3}(?:\.\d{1,3}){2,}(?=\s|$)", 2),
        ("roman", r"[IVX]{1,4}\.(?=\s|$)", 2),
        ("latin", r"[A-Za-z]\.(?=\s|$)", 3),
        ("hangul", rf"[{_HANGUL_ORDER}]\.(?=\s|$)", 3),
        ("decimal_paren", r"\d{1,3}\)(?=\s|$)", 4),
        ("hangul_paren", rf"[{_HANGUL_ORDER}]\)(?=\s|$)", 5),
        ("decimal_enclosed", r"[(（]\d{1,3}[)）](?=\s|$)", 6),
        ("hangul_enclosed", rf"[(（][{_HANGUL_ORDER}][)）](?=\s|$)", 7),
        ("hangul_circled", r"[㉮-㉻㉠-㉭㈎-㈛](?=\s|$)", 8),
    )
)
_TYPED_BULLET = re.compile(r"[□■○●◦◎▪▫▶▷◆◇∙•·ㅇ\-–—](?=\s)")
_TYPED_ANNOTATION = re.compile(r"[※*＊]")


@dataclass(frozen=True)
class TypedNumber:
    marker: str
    scheme: str
    depth: int


def scheme_of(marker: str) -> TypedNumber | None:
    stripped = marker.strip()
    for name, pattern, depth in _NUMBER_SCHEMES:
        if pattern.fullmatch(stripped):
            return TypedNumber(stripped, name, depth)
    return None


def typed_number(text: str) -> TypedNumber | None:
    """보통 문단 글이 번호 표지로 시작하면 그 표지."""
    stripped = text.lstrip()
    for name, pattern, depth in _NUMBER_SCHEMES:
        match = pattern.match(stripped)
        if match:
            return TypedNumber(match.group(), name, depth)
    return None


def typed_list_marker(text: str) -> tuple[str, MarkerType] | None:
    stripped = text.lstrip()
    if len(stripped) < 2:
        return None
    if match := _TYPED_BULLET.match(stripped):
        return match.group(), MarkerType.BULLET
    if match := _TYPED_ANNOTATION.match(stripped):
        return match.group(), MarkerType.ANNOTATION
    return None


def drawn_marker(text: str, line_text: str) -> str | None:
    """글줄에서 문단 글 앞에 그려진 표지. 문단 글에는 자동 번호가 없다. 앞머리를 찾지 못하면 None."""
    letters = [char for char in text if not char.isspace()]
    drawn = [(index, char) for index, char in enumerate(line_text) if not char.isspace()]
    only_chars = "".join(char for _, char in drawn)
    for head_length in (8, 3):
        head = "".join(letters[:head_length])
        position = only_chars.find(head) if head else -1
        if position == 0:
            return None
        if position > 0:
            marker = line_text[: drawn[position][0]].strip()
            return marker or None
    return None


def is_layout_table(cols: int, cell_texts: list[str]) -> bool:
    """정의서: 열이 하나인 표(글만 담은 1×1 표 포함), 칸이 긴 본문을 담은 표."""
    return cols <= 1 or any(len(text) > LONG_CELL_LETTERS for text in cell_texts)
