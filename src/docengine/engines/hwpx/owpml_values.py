"""OWPML(hwpx) 속성 값을 hwp5 레코드의 수치로 바꾸는 표와 함수.

열거 이름의 번호는 같은 문서를 hwp5·hwpx로 저장한 짝 44쌍의 레코드 대조로 확인했다(docs/mission/hwpxpage20.md).
"""

from __future__ import annotations

import re
from xml.etree.ElementTree import Element

#: COLORREF에서 「색 없음」.
NO_COLOR = 0xFFFFFFFF
#: 명세 표26 굵기 번호 → mm.
WIDTH_MM = (0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0)
_LINE_NAMES = (
    "NONE", "SOLID", "DOT", "DASH", "DASH_DOT", "DASH_DOT_DOT", "LONG_DASH", "CIRCLE", "DOUBLE_SLIM", "SLIM_THICK",
    "THICK_SLIM", "SLIM_THICK_SLIM", "WAVE", "DOUBLE_WAVE", "THICK_3D", "THICK_3D_REVERSE", "3D", "3D_REVERSE",
)  # fmt: skip
#: 테두리·구분선·도형 선 종류(0 없음, 1 실선). hwp5 번호 2가 DOT, 3이 DASH다(docparse._table_look._LINE_KINDS와 같다).
LINE_TYPES = {name: index for index, name in enumerate(_LINE_NAMES)}
#: 밑줄·취소선 모양(0 실선): 선 종류에서 「없음」을 뺀 차례.
STROKE_SHAPES = {name: index - 1 for index, name in enumerate(_LINE_NAMES) if index}
#: 명세 표41 번호 모양.
NUMBER_FORMATS = {
    "DIGIT": 0, "CIRCLED_DIGIT": 1, "ROMAN_CAPITAL": 2, "ROMAN_SMALL": 3, "LATIN_CAPITAL": 4, "LATIN_SMALL": 5,
    "CIRCLED_LATIN_CAPITAL": 6, "CIRCLED_LATIN_SMALL": 7, "HANGUL_SYLLABLE": 8, "CIRCLED_HANGUL_SYLLABLE": 9,
    "HANGUL_JAMO": 10, "CIRCLED_HANGUL_JAMO": 11, "HANGUL_PHONETIC": 12, "IDEOGRAPH": 13, "CIRCLED_IDEOGRAPH": 14,
    "DECAGON_CIRCLE": 15, "DECAGON_CIRCLE_HANJA": 16, "SYMBOL": 0x80, "USER_CHAR": 0x81,
}  # fmt: skip
#: 글자 모양의 언어별 속성 이름(hwp5 배열 차례).
LANGUAGES = ("hangul", "latin", "hanja", "japanese", "other", "symbol", "user")
#: hh:fontface의 lang 값(hwp5 글꼴 목록 차례).
FONT_LANGUAGES = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
HORIZONTAL_ALIGN = {"JUSTIFY": 0, "LEFT": 1, "RIGHT": 2, "CENTER": 3, "DISTRIBUTE": 4, "DISTRIBUTE_SPACE": 5}
VERTICAL_ALIGN = {"TOP": 0, "CENTER": 1, "BOTTOM": 2}
HEADING_TYPES = {"NONE": 0, "OUTLINE": 1, "NUMBER": 2, "BULLET": 3}
LINE_SPACING_TYPES = {"PERCENT": 0, "FIXED": 1, "BETWEEN_LINES": 2, "AT_LEAST": 3}
VERT_REL_TO = {"PAPER": 0, "PAGE": 1, "PARA": 2}
HORZ_REL_TO = {"PAPER": 0, "PAGE": 1, "COLUMN": 2, "PARA": 3}
OBJECT_ALIGN = {"TOP": 0, "LEFT": 0, "CENTER": 1, "BOTTOM": 2, "RIGHT": 2, "INSIDE": 3, "OUTSIDE": 4}
WIDTH_REL_TO = {"PAPER": 0, "PAGE": 1, "COLUMN": 2, "PARA": 3, "ABSOLUTE": 4}
HEIGHT_REL_TO = {"PAPER": 0, "PAGE": 1, "ABSOLUTE": 2}
TEXT_WRAP = {"SQUARE": 0, "TOP_AND_BOTTOM": 1, "BEHIND_TEXT": 2, "IN_FRONT_OF_TEXT": 3}
TEXT_FLOW = {"BOTH_SIDES": 0, "LEFT_ONLY": 1, "RIGHT_ONLY": 2, "LARGEST_ONLY": 3}
NUMBERING_KINDS = {"NONE": 0, "PICTURE": 1, "TABLE": 2, "EQUATION": 3}
AUTO_NUMBER_KINDS = {"PAGE": 0, "FOOTNOTE": 1, "ENDNOTE": 2, "PICTURE": 3, "TABLE": 4, "EQUATION": 5, "TOTAL_PAGE": 6}
PAGE_NUMBER_POSITIONS = {
    "NONE": 0, "TOP_LEFT": 1, "TOP_CENTER": 2, "TOP_RIGHT": 3, "BOTTOM_LEFT": 4, "BOTTOM_CENTER": 5,
    "BOTTOM_RIGHT": 6, "OUTSIDE_TOP": 7, "OUTSIDE_BOTTOM": 8, "INSIDE_TOP": 9, "INSIDE_BOTTOM": 10,
}  # fmt: skip
APPLY_PAGE_TYPES = {"BOTH": 0, "EVEN": 1, "ODD": 2}
#: 채우기 무늬(SolidFill.pattern_type). 무늬가 없으면 -1.
HATCH_STYLES = {"HORIZONTAL": 0, "VERTICAL": 1, "BACK_SLASH": 2, "SLASH": 3, "CROSS": 4, "CROSS_DIAGONAL": 5}
GRADATION_TYPES = {"LINEAR": 1, "RADIAL": 2, "CONICAL": 3, "SQUARE": 4}
#: 명세 표31 이미지 채우기 유형.
IMAGE_FILL_MODES = {
    "TILE": 0, "TILE_HORZ_TOP": 1, "TILE_HORZ_BOTTOM": 2, "TILE_VERT_LEFT": 3, "TILE_VERT_RIGHT": 4, "TOTAL": 5,
    "CENTER": 6, "CENTER_TOP": 7, "CENTER_BOTTOM": 8, "LEFT_CENTER": 9, "LEFT_TOP": 10, "LEFT_BOTTOM": 11,
    "RIGHT_CENTER": 12, "RIGHT_TOP": 13, "RIGHT_BOTTOM": 14, "ZOOM": 15,
}  # fmt: skip
IMAGE_EFFECTS = {"REAL_PIC": 0, "GRAY_SCALE": 1, "BLACK_WHITE": 2}
#: 테두리/배경 대각선 모양 3비트. 검증 안 됨: 짝에는 NONE만 있어 명세의 비트 값으로 정했다.
DIAGONAL_SHAPES = {"NONE": 0, "CENTER": 0b010, "CENTER_BELOW": 0b011, "CENTER_ABOVE": 0b110, "ALL": 0b111}
#: 필드 종류 → 컨트롤 ID 글자. 짝에서 확인한 것은 HYPERLINK·FORMULA이고 나머지는 명세의 필드 ID다(검증 안 됨).
FIELD_CONTROL_IDS = {
    "CLICK_HERE": "%clk", "HYPERLINK": "%hlk", "BOOKMARK": "%bmk", "FORMULA": "%fmu", "SUMMARY": "%smr",
    "USER_INFO": "%usr", "DATE": "%dte", "DOC_DATE": "%ddt", "PATH": "%pat", "CROSSREF": "%xrf",
    "MAILMERGE": "%mmg", "MEMO": "%%me", "PROOFREADING_MARKS": "%cpr", "PRIVATE_INFO": "%pri",
    "METADATA": "%mtd", "CITATION": "%cit", "BIBLIOGRAPHY": "%bib", "TABLEOFCONTENTS": "%toc",
}  # fmt: skip
#: 대응 종류를 모르는 필드의 컨트롤 ID. 「%」로 시작해야 FieldCtrl 모델로 읽힌다.
UNKNOWN_FIELD_ID = "%unk"
#: 선 끝 화살표 모양과 크기(도형 선 속성 비트). 검증 안 됨: 짝에는 NORMAL·SMALL_SMALL만 있다.
ARROW_STYLES = {
    "NORMAL": 0, "ARROW": 1, "SPEAR": 2, "CONCAVE_ARROW": 3, "EMPTY_DIAMOND": 4, "EMPTY_CIRCLE": 5,
    "EMPTY_BOX": 6, "FILLED_DIAMOND": 7, "FILLED_CIRCLE": 8, "FILLED_BOX": 9,
}  # fmt: skip
ARROW_SIZES = {
    "SMALL_SMALL": 0, "SMALL_MEDIUM": 1, "SMALL_LARGE": 2, "MEDIUM_SMALL": 3, "MEDIUM_MEDIUM": 4,
    "MEDIUM_LARGE": 5, "LARGE_SMALL": 6, "LARGE_MEDIUM": 7, "LARGE_LARGE": 8,
}  # fmt: skip
#: 색을 #BBGGRR로 적는 저장 프로그램의 version.xml appVersion 앞머리. 짝 표본 14건과 미리보기 그림 대조로 확인했다.
BGR_APP_VERSION = "10, 0, 0, 5060"
_LEADING_NUMBER = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?)")


def child(element: Element | None, name: str) -> Element | None:
    if element is None:
        return None
    return next((item for item in element if item.tag == name), None)


def children(element: Element | None, name: str) -> list[Element]:
    return [item for item in element if item.tag == name] if element is not None else []


def text_attribute(element: Element | None, name: str, default: str = "") -> str:
    return element.get(name, default) if element is not None else default


def integer(element: Element | None, name: str, default: int = 0) -> int:
    """정수 속성. 없거나 숫자가 아니면 default다(다른 프로그램이 쓴 「1.0」 같은 값은 내림한다)."""
    text = text_attribute(element, name).strip()
    if not text:
        return default
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return int(float(text))
    except (ValueError, OverflowError):
        return default


def flag(element: Element | None, name: str) -> int:
    return 0 if text_attribute(element, name, "0").strip().lower() in ("", "0", "false") else 1


def unsigned(value: int, bits: int = 32) -> int:
    return value & ((1 << bits) - 1)


def signed(value: int, bits: int = 32) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def enum_value(table: dict[str, int], element: Element | None, name: str, default: int = 0) -> int:
    return table.get(text_attribute(element, name), default)


def width_index(text: str | None) -> int:
    """「0.12 mm」 같은 굵기 글에 가장 가까운 명세 표26 굵기 번호."""
    found = _LEADING_NUMBER.match(text or "")
    if found is None:
        return 0
    millimetres = float(found.group(1))
    return min(range(len(WIDTH_MM)), key=lambda index: abs(WIDTH_MM[index] - millimetres))


def char_code(text: str | None) -> int:
    """글자 하나를 담는 속성의 UTF-16 코드. 비었거나 BMP 밖 글자면 0."""
    if not text or ord(text[0]) > 0xFFFF:
        return 0
    return ord(text[0])


class Colors:
    """색 글을 COLORREF(0x00BBGGRR)로 바꾼다. bgr이면 글의 바이트 차례가 #BBGGRR이다."""

    def __init__(self, bgr: bool = False) -> None:
        self.bgr = bgr

    def of(self, text: str | None, default: int = 0) -> int:
        """none·빈 값은 색 없음, 여덟 자리(#AARRGGBB)는 상위 바이트에 AA를 둔다. 읽지 못하면 default다."""
        if text is None:
            return default
        cleaned = text.strip()
        if not cleaned or cleaned.lower() == "none":
            return NO_COLOR
        digits = cleaned.lstrip("#")
        try:
            value = int(digits, 16)
        except ValueError:
            return default
        alpha = value >> 24 & 0xFF if len(digits) > 6 else 0
        first, green, last = value >> 16 & 0xFF, value >> 8 & 0xFF, value & 0xFF
        red, blue = (last, first) if self.bgr else (first, last)
        return alpha << 24 | blue << 16 | green << 8 | red
