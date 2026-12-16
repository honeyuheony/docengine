"""한글 전용 코드(옛한글 PUA·기호 글꼴 글자·평면 15 PUA·C1 제어 문자)를 한글이 그리는 모양의 유니코드로 바꾼다.

표 출처: tools/build_pua_hangul.py(옛한글·대체 글꼴), tools/build_symbol_unicode.py(WG2 N4384·Adobe Symbol 대응표).
"""

from __future__ import annotations

import functools
import gzip
import json
from importlib import resources

#: 한글 전용 문자(평면 15 PUA) → 같은 모양의 유니코드. 한글은 이 글자를 함초롬바탕(PDF의 Haansoft Batang)으로 찍는다.
#: 모양은 함초롬바탕 글리프로 정했고 그중 8자는 정답 PDF로도 봤다(F03C5 hwp3-sample16 3쪽, F080F·F02EF·F0848 편람
#: 59·228·138쪽, F081C 복학원서 1쪽, F0854·F02B1 국립국어원 업무계획 6·19쪽, F02FB issue2007 8쪽).
#: 테두리 숫자는 숫자 + U+20DE. 테두리 친 한글 음절(F00DA·F0124·F012B·F0099)·F007F·F0090은 같은 모양 글자가 없어 뺐다.
HANCOM_PUA: dict[int, str] = {
    0xF003B: "\u2b07",  # 아래 굵은 화살표
    0xF0040: "\u223d",  # 닮음 ∽(3-09월 교육 통합 수식 「△O1CH1 ∽ △ACO」)
    0xF0095: "\u327e",  # 동그라미 친 「우」
    0xF02B1: "1\u20de",
    0xF02B2: "2\u20de",
    0xF02B3: "3\u20de",
    0xF02B4: "4\u20de",
    0xF02B5: "5\u20de",
    0xF02B6: "6\u20de",
    0xF02B7: "7\u20de",
    0xF02B8: "8\u20de",
    0xF02B9: "9\u20de",
    0xF02EF: "\u25c6",  # 작은 검은 마름모
    0xF02F2: "\u25b4",  # 작은 검은 위 삼각형
    0xF02FB: "\u25b8",  # 작은 검은 오른쪽 삼각형
    0xF02FC: "\u25b6",  # 반각 검은 오른쪽 삼각형
    0xF031C: "\u25a0",  # 반각 검은 네모
    0xF03A7: "\u229f",  # 네모 친 빼기
    0xF03A8: "\u229e",  # 네모 친 더하기
    0xF03C5: "\u25a2",  # 모서리 둥근 흰 네모
    0xF03DA: "\u25a2",
    0xF080C: "\u2514",  # 반각 └
    0xF080F: "\u2013",  # 반각 가로줄
    0xF081C: "\u2508",  # 반각 점선 가로줄
    0xF0848: "\u2013",
    0xF0852: "\u275d",  # 굵은 여는 큰따옴표 모양
    0xF0853: "\u275e",
    0xF0854: "\u300e",
    0xF0855: "\u300f",
}
#: 한글은 C1 제어 문자를 대체 글꼴(굴림)의 빈 글자 상자(.notdef)로 찍는다(task2093 5쪽 정답 PDF: 휴먼명조 U+009F 13자).
NOTDEF_BOX = "\u25a1"
#: 기호 글꼴 영역(U+F020~F0FF): 기호 글꼴의 글자 코드 0x20~0xFF를 PUA로 옮긴 자리.
SYMBOL_AREA = range(0xF020, 0xF100)


@functools.cache
def pua_table() -> dict:
    data = resources.files("docengine.engines.hwp_layout").joinpath("data/pua_hangul.json.gz").read_bytes()
    return json.loads(gzip.decompress(data))


@functools.cache
def _old_hangul() -> dict[int, str]:
    return {int(code, 16): text for code, text in pua_table()["jamo"].items()}


def needs_hancom_font(code: int) -> bool:
    """PUA와 첫가끝 자모(옛한글 조합)·방점. 대부분의 글꼴에 없어 빈 네모나 빈칸이 된다."""
    return (
        0xE000 <= code <= 0xF8FF
        or code >= 0xF0000
        or 0x1100 <= code <= 0x11FF
        or 0xA960 <= code <= 0xA97F
        or 0xD7B0 <= code <= 0xD7FF
        or code in (0x302E, 0x302F)
    )


@functools.cache
def _symbol_font_tables() -> dict[str, dict[int, str]]:
    """글꼴 이름(_font_key) → {글자 코드 0x20~0xFF → 유니코드}."""
    data = resources.files("docengine.engines.hwp_layout").joinpath("data/symbol_unicode.json.gz").read_bytes()
    return {
        _font_key(font): {int(code, 16): text for code, text in table.items()}
        for font, table in json.loads(gzip.decompress(data)).items()
    }


@functools.cache
def _symbol_coverage() -> dict[str, frozenset[int]]:
    return {_font_key(font): frozenset(codes) for font, codes in pua_table()["symbol_coverage"].items()}


def _font_key(font: str | None) -> str | None:
    """한글·GDI처럼 글꼴 이름의 대소문자와 앞뒤 공백을 가리지 않는다. None만 글꼴을 모르는 것이다.

    빈 이름("")은 DocInfo에 글꼴이 없는 문서의 이름이고, 한글은 이때도 기호 영역을 기본 대체 글꼴로 찍는다.
    """
    return None if font is None else font.strip().casefold()


def _table_key(font: str | None) -> str | None:
    """표를 가르는 키. 기호 표·기호 영역 글리프가 없는 글꼴은 모두 ""로 모아 글꼴 이름 수만큼 표가 늘지 않게 한다."""
    key = _font_key(font)
    if key is None or key in _symbol_font_tables() or key in _symbol_coverage():
        return key
    return ""


def font_has_symbol_glyph(char: str, font: str) -> bool:
    """지정 글꼴이 기호 영역(U+F020~F0FF) 글자의 글리프를 가지는지(symbol_coverage, 이름은 _font_key로 견줌)."""
    return len(char) == 1 and ord(char) in _symbol_coverage().get(_font_key(font) or "", ())


def _drawing_symbol_font(code: int, font: str | None) -> str | None:
    """한글이 이 글자를 찍는 기호 글꼴(표가 있는 것, _font_key). 글꼴을 모르면(None) 기호 영역도 정하지 않는다."""
    tables = _symbol_font_tables()
    if font in tables and (0x20 <= code <= 0xFF or code in SYMBOL_AREA):
        return font
    if font is None or code not in SYMBOL_AREA or code in _symbol_coverage().get(font, ()):
        # 지정 글꼴(한컴 고딕 등)이 이 영역 글리프를 가지면 그 글리프로 찍는다. 그 모양의 대응표는 없다.
        return None
    fallback = _font_key(pua_table()["symbol_fallbacks"].get(f"{code:X}"))
    return fallback if fallback in tables else None


@functools.cache
def _symbol_table(font: str | None) -> dict[int, str]:
    """symbol_unicode를 표 키(_table_key)마다 한 번 펼친 표. 키는 데이터의 글꼴 수 + 2개를 넘지 않는다."""
    table = dict(HANCOM_PUA)
    table.update(dict.fromkeys((0x7F, *range(0x80, 0xA0)), NOTDEF_BOX))
    tables = _symbol_font_tables()
    for code in (*range(0x20, 0x100), *SYMBOL_AREA):
        symbol_font = _drawing_symbol_font(code, font)
        mapped = None if symbol_font is None else tables[symbol_font].get(code & 0xFF)
        if code & 0xFF == 0x20 and symbol_font is not None:
            mapped = " "
        # 기호 글꼴 표에 없는 코드는 앞에서 넣은 규칙(C1·DEL → □)을 그대로 둔다.
        if mapped is not None:
            table[code] = mapped
    return table


@functools.cache
def _display_table(font: str | None) -> dict[int, str]:
    # 옛한글 PUA와 기호 표의 코드는 겹치지 않는다(옛한글 표는 기호 영역 U+F000~F0FF를 뺐다).
    return {**_old_hangul(), **_symbol_table(font)}


@functools.cache
def _plain_table(font: str | None) -> dict[int, str | None]:
    # 짝 없는 대리 코드와 U+FFFE·U+FFFF는 UTF-8로 내보낼 수 없거나 글자가 아니라 지운다.
    dropped = (
        *(code for code in range(0x20) if code not in (0x09, 0x0A, 0x0D)),
        *range(0xD800, 0xE000),
        0xFFFE,
        0xFFFF,
    )
    return {**_display_table(font), **dict.fromkeys(dropped), 0x1E: " ", 0x1F: " "}


def symbol_unicode(char: str, font: str | None = None) -> str | None:
    """기호 글꼴 글자·한컴 전용 문자·C1 제어 문자를 한글이 그리는 모양의 유니코드로. 바꾸지 않는 글자는 None.

    font는 그 글자를 찍는 글꼴 이름(대소문자·앞뒤 공백 무시, 빈 이름은 기본 대체 글꼴로 찍는 글꼴)이다.
    font를 주지 않으면(None) 글꼴에 따라 뜻이 갈리는 기호 영역(U+F020~F0FF)과 기호 글꼴 글자는 바꾸지 않는다.
    대응이 없는 PUA도 None(그대로 둠)이다. C1 제어 문자와 DEL은 글꼴과 상관없이 빈 글자 상자 □로 바꾼다.
    """
    return _symbol_table(_table_key(font)).get(ord(char)) if len(char) == 1 else None


def unicode_text(text: str, font: str | None = None) -> str:
    """보여 줄 글: symbol_unicode로 바꾸고, 옛한글 PUA는 첫가끝 자모로 바꾼다."""
    return text.translate(_display_table(_table_key(font)))


def plain_text(text: str, font: str | None = None) -> str:
    """복사·문단 글: unicode_text에 더해 묶음·고정폭 빈칸은 빈칸으로, 탭·줄바꿈·문단 끝을 뺀 C0 제어 문자는 지운다."""
    return text.translate(_plain_table(_table_key(font)))
