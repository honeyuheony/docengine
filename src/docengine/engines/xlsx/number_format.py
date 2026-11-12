"""ECMA-376 숫자 서식 문자열로 셀 값의 표시 문자열을 만든다(REQ-ENG-044). 지역은 미국 영어 Excel 표시를 따른다."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal
from enum import Enum, auto
from fractions import Fraction
from functools import lru_cache

#: ECMA-376 18.8.30의 내장 서식 번호. 지역에 따라 달라지는 번호는 미국 영어 표시이다.
BUILTIN_FORMATS: dict[int, str] = {
    0: "General",
    1: "0",
    2: "0.00",
    3: "#,##0",
    4: "#,##0.00",
    5: '"$"#,##0_);\\("$"#,##0\\)',
    6: '"$"#,##0_);[Red]\\("$"#,##0\\)',
    7: '"$"#,##0.00_);\\("$"#,##0.00\\)',
    8: '"$"#,##0.00_);[Red]\\("$"#,##0.00\\)',
    9: "0%",
    10: "0.00%",
    11: "0.00E+00",
    12: "# ?/?",
    13: "# ??/??",
    14: "m/d/yy",
    15: "d-mmm-yy",
    16: "d-mmm",
    17: "mmm-yy",
    18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM",
    20: "h:mm",
    21: "h:mm:ss",
    22: "m/d/yy h:mm",
    37: "#,##0 ;(#,##0)",
    38: "#,##0 ;[Red](#,##0)",
    39: "#,##0.00;(#,##0.00)",
    40: "#,##0.00;[Red](#,##0.00)",
    41: '_(* #,##0_);_(* \\(#,##0\\);_(* "-"_);_(@_)',
    42: '_("$"* #,##0_);_("$"* \\(#,##0\\);_("$"* "-"_);_(@_)',
    43: '_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)',
    44: '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)',
    45: "mm:ss",
    46: "[h]:mm:ss",
    47: "mmss.0",
    48: "##0.0E+0",
    49: "@",
}

_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
#: 1900 체계 일련번호를 7로 나눈 나머지 순서다. 일련번호 1이 일요일이다.
_WEEKDAYS = ("Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
_COLORS = frozenset({"black", "blue", "cyan", "green", "magenta", "red", "white", "yellow"})
_SECONDS_PER_DAY = 86400
#: 9999-12-31의 일련번호. Excel은 이 범위 밖의 날짜를 표시하지 못한다.
_LAST_SERIAL_1900 = 2958465
_LAST_SERIAL_1904 = 2957003
_LEAP_DAY_SERIAL_1900 = 60
#: Excel은 숫자를 유효 숫자 15자리까지만 표시한다.
_SIGNIFICANT_DIGITS = 15
#: double 최댓값의 정수 309자리와 소수 상한 300자리를 담는 정밀도. 더 긴 소수 자리는 0으로 채운다.
_MAX_ROUNDED_DECIMALS = 300
_DECIMAL_CONTEXT = Context(prec=700, rounding=ROUND_HALF_UP)
_GENERAL_WIDTH = 11
_GENERAL_PLAIN_LIMIT = 1e11
_GENERAL_SMALLEST_ROUNDED_EXPONENT = -4
_GENERAL_FIRST_SCIENTIFIC_EXPONENT = 11
_CONDITION = re.compile(r"(<=|>=|<>|<|>|=)\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)")
_COLOR_INDEX = re.compile(r"color\s*\d+", re.IGNORECASE)
_ELAPSED = re.compile(r"h+|m+|s+", re.IGNORECASE)
_HIJRI_EPOCH_ORDINAL = 227015
_HIJRI_DAYS_PER_30_YEARS = 10631


class _Kind(Enum):
    LITERAL = auto()
    DIGIT = auto()
    POINT = auto()
    COMMA = auto()
    SLASH = auto()
    PERCENT = auto()
    EXPONENT = auto()
    DATE = auto()
    ELAPSED = auto()
    AM_PM = auto()
    GENERAL = auto()
    TEXT = auto()


@dataclass(frozen=True)
class _Token:
    kind: _Kind
    text: str


@dataclass(frozen=True)
class _FractionParts:
    numerator_start: int
    denominator_start: int
    denominator_end: int
    fixed_denominator: int | None


@dataclass(frozen=True)
class _Section:
    tokens: tuple[_Token, ...]
    condition: tuple[str, float] | None
    hijri: bool
    has_general: bool
    has_text: bool
    is_date: bool
    has_digits: bool
    fraction: _FractionParts | None
    exponent_at: int | None


def _literal(text: str) -> _Token:
    return _Token(_Kind.LITERAL, text)


def _bracket_token(content: str) -> tuple[_Token | None, tuple[str, float] | None]:
    """대괄호 안을 경과 시간·통화 글자·조건으로 읽는다. 색과 지역 코드는 표시 글자가 아니다."""
    if _ELAPSED.fullmatch(content):
        return _Token(_Kind.ELAPSED, content.lower()), None
    if content.startswith("$"):
        symbol = content[1:].split("-", 1)[0]
        return (_literal(symbol) if symbol else None), None
    condition = _CONDITION.fullmatch(content.strip())
    if condition:
        return None, (condition.group(1), float(condition.group(2)))
    return None, None


def _run_end(code: str, start: int) -> int:
    letter = code[start].lower()
    end = start
    while end < len(code) and code[end].lower() == letter:
        end += 1
    return end


def _parse_section(code: str) -> _Section:
    tokens: list[_Token] = []
    condition: tuple[str, float] | None = None
    hijri = False
    at = 0
    while at < len(code):
        char = code[at]
        lower = char.lower()
        if char == '"':
            closing = code.find('"', at + 1)
            closing = len(code) if closing < 0 else closing
            tokens.append(_literal(code[at + 1 : closing]))
            at = closing + 1
        elif char == "\\":
            tokens.append(_literal(code[at + 1 : at + 2]))
            at += 2
        elif char == "_":
            tokens.append(_literal(" "))
            at += 2
        elif char == "*":
            # 채움 글자는 칸 너비에 따라 달라지므로 표시 문자열에 넣지 않는다.
            at += 2
        elif char == "[":
            closing = code.find("]", at + 1)
            closing = len(code) if closing < 0 else closing
            token, parsed_condition = _bracket_token(code[at + 1 : closing])
            if token is not None:
                tokens.append(token)
            condition = parsed_condition or condition
            at = closing + 1
        elif code[at : at + 7].lower() == "general":
            tokens.append(_Token(_Kind.GENERAL, ""))
            at += 7
        elif char in "0#?":
            tokens.append(_Token(_Kind.DIGIT, char))
            at += 1
        elif char == ".":
            tokens.append(_Token(_Kind.POINT, "."))
            at += 1
        elif char == ",":
            tokens.append(_Token(_Kind.COMMA, ","))
            at += 1
        elif char == "/":
            tokens.append(_Token(_Kind.SLASH, "/"))
            at += 1
        elif char == "%":
            tokens.append(_Token(_Kind.PERCENT, "%"))
            at += 1
        elif char == "@":
            tokens.append(_Token(_Kind.TEXT, "@"))
            at += 1
        elif lower == "e" and code[at + 1 : at + 2] in ("+", "-"):
            tokens.append(_Token(_Kind.EXPONENT, code[at + 1]))
            at += 2
        elif code[at : at + 5].lower() == "am/pm":
            tokens.append(_Token(_Kind.AM_PM, "AM/PM"))
            at += 5
        elif lower == "a" and code[at : at + 3].lower() == "a/p":
            tokens.append(_Token(_Kind.AM_PM, code[at : at + 3]))
            at += 3
        elif lower == "b" and code[at + 1 : at + 2] in ("1", "2"):
            hijri = code[at + 1] == "2"
            at += 2
        elif lower in "ymdhseb":
            end = _run_end(code, at)
            tokens.append(_Token(_Kind.DATE, code[at:end].lower()))
            at = end
        else:
            tokens.append(_literal(char))
            at += 1
    return _build_section(tokens, condition, hijri)


def _build_section(tokens: list[_Token], condition: tuple[str, float] | None, hijri: bool) -> _Section:
    is_date = any(t.kind in (_Kind.DATE, _Kind.ELAPSED, _Kind.AM_PM) for t in tokens)
    has_digits = any(t.kind is _Kind.DIGIT for t in tokens)
    numeric = has_digits and not is_date
    exponent_at = next((i for i, t in enumerate(tokens) if t.kind is _Kind.EXPONENT), None) if numeric else None
    return _Section(
        tokens=tuple(tokens),
        condition=condition,
        hijri=hijri,
        has_general=any(t.kind is _Kind.GENERAL for t in tokens),
        has_text=any(t.kind is _Kind.TEXT for t in tokens),
        is_date=is_date,
        has_digits=has_digits,
        fraction=_fraction_parts(tokens) if numeric and exponent_at is None else None,
        exponent_at=exponent_at,
    )


def _is_denominator_token(token: _Token) -> bool:
    return token.kind is _Kind.DIGIT or (token.kind is _Kind.LITERAL and token.text.isdecimal())


def _is_space(token: _Token) -> bool:
    return token.kind is _Kind.LITERAL and not token.text.strip()


def _fraction_parts(tokens: list[_Token]) -> _FractionParts | None:
    slash = next((i for i, t in enumerate(tokens) if t.kind is _Kind.SLASH), None)
    if slash is None:
        return None
    left = slash - 1
    while left >= 0 and _is_space(tokens[left]):
        left -= 1
    numerator_end = left + 1
    while left >= 0 and tokens[left].kind is _Kind.DIGIT:
        left -= 1
    numerator_start = left + 1
    right = slash + 1
    while right < len(tokens) and _is_space(tokens[right]):
        right += 1
    denominator_start = right
    while right < len(tokens) and _is_denominator_token(tokens[right]):
        right += 1
    if numerator_start == numerator_end or denominator_start == right:
        return None
    denominator_text = "".join(t.text for t in tokens[denominator_start:right])
    fixed = int(denominator_text) if denominator_text.isdecimal() and int(denominator_text) > 0 else None
    return _FractionParts(numerator_start, denominator_start, right, fixed)


def _split_sections(code: str) -> list[str]:
    sections: list[str] = []
    start = at = 0
    while at < len(code):
        char = code[at]
        if char == '"':
            closing = code.find('"', at + 1)
            at = len(code) if closing < 0 else closing + 1
        elif char == "[":
            closing = code.find("]", at + 1)
            at = len(code) if closing < 0 else closing + 1
        elif char in "\\_*":
            at += 2
        elif char == ";":
            sections.append(code[start:at])
            at += 1
            start = at
        else:
            at += 1
    sections.append(code[start:])
    return sections


@dataclass(frozen=True)
class _CompiledFormat:
    numeric: tuple[_Section, ...]
    text: _Section


_TEXT_ONLY = _parse_section("@")
_GENERAL = _parse_section("General")


@lru_cache(maxsize=4096)
def _compile(code: str) -> _CompiledFormat:
    """구역 수에 따라 수 구역과 글 구역을 가른다. 마지막 구역에 @가 있으면 그 구역이 글 구역이다."""
    sections = [_parse_section(part) for part in _split_sections(code)[:4]]
    if len(sections) == 4:
        return _CompiledFormat(tuple(sections[:3]), sections[3])
    if sections[-1].has_text:
        text = sections.pop()
        return _CompiledFormat(tuple(sections) or (_GENERAL,), text)
    return _CompiledFormat(tuple(sections), _TEXT_ONLY)


def display_text(text: str, code: str) -> str:
    """글 값을 글 구역으로 표시한다. 빈 글은 서식의 글자가 붙어도 빈 칸으로 보인다."""
    if not text:
        return ""
    parts = []
    for token in _compile(code).text.tokens:
        parts.append(text if token.kind in (_Kind.TEXT, _Kind.GENERAL) else token.text)
    return "".join(parts)


def display_number(value: float, code: str, date1904: bool = False) -> str:
    section, uses_absolute = _choose_section(_compile(code).numeric, value)
    if section.is_date:
        shown = abs(value) if uses_absolute else value
        return _render_date(section, shown, date1904)
    if section.has_general:
        return _render_general_section(section, value)
    if not section.has_digits:
        return "".join(token.text for token in section.tokens)
    magnitude = Decimal(f"{abs(value):.{_SIGNIFICANT_DIGITS}g}")
    sign = "-" if value < 0 and not uses_absolute else ""
    if section.exponent_at is not None:
        return sign + _render_exponent(section, section.exponent_at, magnitude)
    if section.fraction is not None:
        return sign + _render_fraction(section, section.fraction, abs(value))
    return sign + _render_decimal(section, magnitude)


def _matches(condition: tuple[str, float], value: float) -> bool:
    operator, limit = condition
    if operator == "<":
        return value < limit
    if operator == "<=":
        return value <= limit
    if operator == ">":
        return value > limit
    if operator == ">=":
        return value >= limit
    if operator == "=":
        return value == limit
    return value != limit


def _choose_section(sections: tuple[_Section, ...], value: float) -> tuple[_Section, bool]:
    """(구역, 절댓값으로 표시할지)를 고른다. 음수 구역은 부호를 서식이 직접 나타낸다."""
    if any(section.condition is not None for section in sections):
        return _choose_conditional_section(sections, value), False
    if len(sections) == 1:
        return sections[0], False
    if value < 0:
        return sections[1], True
    if value == 0 and len(sections) == 3:
        return sections[2], False
    return sections[0], False


def _choose_conditional_section(sections: tuple[_Section, ...], value: float) -> _Section:
    for index, section in enumerate(sections):
        condition = section.condition
        is_last = index == len(sections) - 1
        if condition is None:
            # 조건을 적지 않은 둘째 구역은 음수를 받고, 마지막 구역은 나머지를 모두 받는다.
            if is_last or (index == 1 and value < 0):
                return section
        elif _matches(condition, value):
            return section
    return _GENERAL


def _digit_slots(tokens: tuple[_Token, ...]) -> list[int]:
    return [index for index, token in enumerate(tokens) if token.kind is _Kind.DIGIT]


def _fill_integer_slots(placeholders: list[str], digits: str, grouped: bool = False) -> list[str]:
    """숫자를 오른쪽 자리부터 채운다. 자리가 모자라면 남은 숫자를 맨 왼쪽 자리에 모두 붙인다."""
    filled = [""] * len(placeholders)
    remaining = len(digits)
    for offset, index in enumerate(range(len(placeholders) - 1, -1, -1)):
        if index == 0 and remaining > 1:
            filled[0] = _group_overflow(digits[:remaining], offset, grouped)
            break
        if remaining > 0:
            remaining -= 1
            shown = digits[remaining]
        else:
            shown = {"0": "0", "?": " "}.get(placeholders[index], "")
        needs_comma = grouped and offset > 0 and offset % 3 == 0 and shown not in ("", " ")
        filled[index] = f"{shown}," if needs_comma else shown
    return filled


def _group_overflow(digits: str, offset: int, grouped: bool) -> str:
    if not grouped:
        return digits
    parts: list[str] = []
    for position, digit in enumerate(reversed(digits), offset):
        parts.append(f"{digit}," if position > 0 and position % 3 == 0 else digit)
    return "".join(reversed(parts))


def _fill_fraction_slots(placeholders: list[str], digits: str) -> list[str]:
    significant = digits.rstrip("0")
    return [
        significant[index] if index < len(significant) else {"0": "0", "?": " "}.get(placeholder, "")
        for index, placeholder in enumerate(placeholders)
    ]


def _integer_digits(number: Decimal) -> tuple[str, str]:
    whole, _, decimals = format(number, "f").partition(".")
    return whole.lstrip("0"), decimals


def _round_to_decimals(number: Decimal, decimals: int) -> Decimal:
    exponent = Decimal(1).scaleb(-min(decimals, _MAX_ROUNDED_DECIMALS))
    return number.quantize(exponent, rounding=ROUND_HALF_UP, context=_DECIMAL_CONTEXT)


def _comma_roles(tokens: tuple[_Token, ...]) -> tuple[bool, int, set[int]]:
    """(천 단위 구분 여부, 1000으로 나눌 횟수, 표시하지 않을 쉼표 위치)를 돌려준다."""
    grouped = False
    divisions = 0
    consumed: set[int] = set()
    for index, token in enumerate(tokens):
        if token.kind is not _Kind.COMMA:
            continue
        before = index - 1
        while before >= 0 and tokens[before].kind is _Kind.COMMA:
            before -= 1
        after = index + 1
        while after < len(tokens) and tokens[after].kind is _Kind.COMMA:
            after += 1
        if before < 0 or tokens[before].kind is not _Kind.DIGIT:
            continue
        consumed.add(index)
        if after < len(tokens) and tokens[after].kind is _Kind.DIGIT:
            grouped = True
        else:
            divisions += 1
    return grouped, divisions, consumed


def _render_decimal(section: _Section, magnitude: Decimal) -> str:
    tokens = section.tokens
    grouped, divisions, hidden_commas = _comma_roles(tokens)
    point = next((i for i, t in enumerate(tokens) if t.kind is _Kind.POINT), len(tokens))
    integer_slots = [i for i in _digit_slots(tokens) if i < point]
    decimal_slots = [i for i in _digit_slots(tokens) if i > point]
    percents = sum(1 for t in tokens if t.kind is _Kind.PERCENT)
    scale = percents * 2 - divisions * 3
    scaled = _DECIMAL_CONTEXT.scaleb(magnitude, scale)
    rounded = _round_to_decimals(scaled, len(decimal_slots))
    whole, decimals = _integer_digits(rounded)
    integer_fill = _fill_integer_slots([tokens[i].text for i in integer_slots], whole, grouped)
    decimal_fill = _fill_fraction_slots([tokens[i].text for i in decimal_slots], decimals)
    shown = dict(zip(integer_slots, integer_fill, strict=True)) | dict(zip(decimal_slots, decimal_fill, strict=True))
    parts: list[str] = []
    for index, token in enumerate(tokens):
        if index in hidden_commas:
            continue
        if index == point and not integer_slots:
            parts.append(whole)
        parts.append(shown.get(index, token.text))
    return "".join(parts)


def _render_exponent(section: _Section, exponent_at: int, magnitude: Decimal) -> str:
    tokens = section.tokens
    point = next((i for i, t in enumerate(tokens) if t.kind is _Kind.POINT), exponent_at)
    point = min(point, exponent_at)
    slots = _digit_slots(tokens)
    integer_slots = [i for i in slots if i < point]
    decimal_slots = [i for i in slots if point < i < exponent_at]
    exponent_slots = [i for i in slots if i > exponent_at]
    step = max(len(integer_slots), 1)
    exponent = 0
    rounded = Decimal(0)
    if magnitude:
        exponent = magnitude.adjusted() // step * step
        rounded = _round_to_decimals(_DECIMAL_CONTEXT.scaleb(magnitude, -exponent), len(decimal_slots))
        if rounded.adjusted() >= step:
            exponent += step
            rounded = _round_to_decimals(_DECIMAL_CONTEXT.scaleb(magnitude, -exponent), len(decimal_slots))
    whole, decimals = _integer_digits(rounded)
    shown = dict(zip(integer_slots, _fill_integer_slots([tokens[i].text for i in integer_slots], whole), strict=True))
    shown |= zip(decimal_slots, _fill_fraction_slots([tokens[i].text for i in decimal_slots], decimals), strict=True)
    exponent_digits = _fill_integer_slots([tokens[i].text for i in exponent_slots], str(abs(exponent)))
    shown |= zip(exponent_slots, exponent_digits, strict=True)
    sign_text = "-" if exponent < 0 else ("+" if tokens[exponent_at].text == "+" else "")
    parts: list[str] = []
    for index, token in enumerate(tokens):
        if index == exponent_at:
            parts.append(f"E{sign_text}")
        else:
            parts.append(shown.get(index, token.text))
    return "".join(parts)


def _best_fraction(remainder: Fraction, max_denominator: int) -> tuple[int, int]:
    """연분수의 수렴값 가운데 분모 상한을 넘지 않는 마지막 값을 돌려준다."""
    previous = (0, 1)
    current = (1, 0)
    term_source = remainder
    while True:
        term = term_source.numerator // term_source.denominator
        following = (term * current[0] + previous[0], term * current[1] + previous[1])
        if following[1] > max_denominator:
            return current
        previous, current = current, following
        tail = term_source - term
        if tail == 0:
            return current
        term_source = 1 / tail


def _render_fraction(section: _Section, parts: _FractionParts, magnitude: float) -> str:
    tokens = section.tokens
    whole_slots = [i for i in _digit_slots(tokens) if i < parts.numerator_start]
    is_mixed = bool(whole_slots)
    numerator_slots = [i for i in _digit_slots(tokens) if parts.numerator_start <= i < parts.denominator_start]
    denominator_tokens = tokens[parts.denominator_start : parts.denominator_end]
    # Excel처럼 double의 이진 값 그대로 근사한다(0.3은 2/7, 12.3은 1/3).
    exact = Fraction(magnitude)
    whole = int(exact)
    remainder = exact - whole
    if parts.fixed_denominator is not None:
        denominator = parts.fixed_denominator
        numerator = int(remainder * denominator + Fraction(1, 2))
    else:
        numerator, denominator = _best_fraction(remainder, 10 ** len(denominator_tokens) - 1)
    if numerator == denominator:
        whole, numerator, denominator = whole + 1, 0, 1 if parts.fixed_denominator is None else denominator
    if not is_mixed:
        numerator += whole * denominator
    numerator_placeholders = [tokens[i].text for i in numerator_slots]
    blank = is_mixed and numerator == 0 and "0" not in numerator_placeholders
    whole_digits = str(whole) if whole or numerator == 0 else ""
    shown: dict[int, str] = dict(
        zip(whole_slots, _fill_integer_slots([tokens[i].text for i in whole_slots], whole_digits), strict=True)
    )
    numerator_digits = "" if blank else str(numerator)
    shown |= zip(numerator_slots, _fill_integer_slots(numerator_placeholders, numerator_digits), strict=True)
    if parts.fixed_denominator is not None:
        denominator_width = len(denominator_tokens)
    else:
        denominator_width = sum(1 for t in denominator_tokens if t.text == "?")
    denominator_text = " " * denominator_width if blank else str(denominator).ljust(denominator_width)
    output: list[str] = []
    for index, token in enumerate(tokens):
        if parts.denominator_start < index < parts.denominator_end:
            continue
        if index == parts.denominator_start:
            output.append(denominator_text)
        elif token.kind is _Kind.SLASH:
            output.append(" " if blank else "/")
        else:
            output.append(shown.get(index, token.text))
    return "".join(output)


def _general_number(value: float) -> str:
    magnitude = abs(value)
    if magnitude == 0:
        return "0"
    sign = "-" if value < 0 else ""
    if magnitude < _GENERAL_PLAIN_LIMIT and magnitude == int(magnitude):
        return f"{sign}{int(magnitude)}"
    exact = Decimal(repr(magnitude))
    exponent = exact.adjusted()
    if _GENERAL_SMALLEST_ROUNDED_EXPONENT <= exponent < _GENERAL_FIRST_SCIENTIFIC_EXPONENT:
        decimals = max(_GENERAL_WIDTH - 2 - max(exponent, 0), 0)
        plain = format(_round_to_decimals(exact, decimals), "f")
    else:
        plain = format(exact, "f")
    plain = plain.rstrip("0").rstrip(".") if "." in plain else plain
    if len(plain) <= _GENERAL_WIDTH:
        return sign + plain
    mantissa, _, power = f"{magnitude:.5E}".partition("E")
    return f"{sign}{mantissa.rstrip('0').rstrip('.')}E{power}"


def _render_general_section(section: _Section, value: float) -> str:
    # 음수 구역에서도 General은 부호를 함께 표시한다(공개 벡터 기준).
    return "".join(_general_number(value) if t.kind is _Kind.GENERAL else t.text for t in section.tokens)


@dataclass(frozen=True)
class _DateParts:
    year: int
    month: int
    day: int
    weekday: int


def _hijri_month_start(year: int, month: int) -> int:
    days_in_prior_months = 29 * (month - 1) + (6 * month - 1) // 11
    days_in_prior_years = (year - 1) * 354 + (3 + 11 * year) // 30
    return _HIJRI_EPOCH_ORDINAL + days_in_prior_years + days_in_prior_months


def _hijri_from_ordinal(ordinal: int) -> tuple[int, int, int]:
    """30년 주기 산술 역법(tabular Islamic calendar)으로 날짜를 바꾼다."""
    year = (30 * (ordinal - _HIJRI_EPOCH_ORDINAL) + 10646) // _HIJRI_DAYS_PER_30_YEARS
    month = min((11 * (ordinal - _hijri_month_start(year, 1)) + 330) // 325, 12)
    return year, month, ordinal - _hijri_month_start(year, month) + 1


def _date_parts(serial: int, date1904: bool, hijri: bool) -> _DateParts:
    if date1904:
        actual = date(1904, 1, 1) + timedelta(days=serial)
        weekday = (actual.toordinal() + 1) % 7
    else:
        weekday = serial % 7
        if serial == 0 and not hijri:
            return _DateParts(1900, 1, 0, weekday)
        if serial == _LEAP_DAY_SERIAL_1900 and not hijri:
            # 1900년을 윤년으로 잘못 다루는 Excel의 동작을 그대로 따른다.
            return _DateParts(1900, 2, 29, weekday)
        base = date(1899, 12, 31) if serial < _LEAP_DAY_SERIAL_1900 else date(1899, 12, 30)
        actual = base + timedelta(days=serial)
    if hijri:
        year, month, day = _hijri_from_ordinal(actual.toordinal())
        return _DateParts(year, month, day, weekday)
    return _DateParts(actual.year, actual.month, actual.day, weekday)


def _minute_flags(tokens: tuple[_Token, ...]) -> set[int]:
    """m·mm은 바로 앞 시간 토큰이 시이거나 바로 뒤 토큰이 초이면 분이다."""
    timed = [(i, t.text[0]) for i, t in enumerate(tokens) if t.kind in (_Kind.DATE, _Kind.ELAPSED)]
    minutes: set[int] = set()
    for position, (index, letter) in enumerate(timed):
        if letter != "m" or tokens[index].kind is _Kind.ELAPSED or len(tokens[index].text) > 2:
            continue
        follows_hour = position > 0 and timed[position - 1][1] == "h"
        precedes_second = position + 1 < len(timed) and timed[position + 1][1] == "s"
        if follows_hour or precedes_second:
            minutes.add(index)
    return minutes


def _subsecond_tokens(tokens: tuple[_Token, ...]) -> dict[int, int]:
    """점 바로 뒤의 0 묶음 위치와 자릿수를 찾는다."""
    found: dict[int, int] = {}
    for index, token in enumerate(tokens):
        if token.kind is not _Kind.POINT:
            continue
        end = index + 1
        while end < len(tokens) and tokens[end].kind is _Kind.DIGIT and tokens[end].text == "0":
            end += 1
        if end > index + 1:
            found[index] = end - index - 1
    return found


def _date_word(
    token: _Token, index: int, parts: _DateParts, minute: int, second: int, hour: int, minutes: set[int]
) -> str:
    letter = token.text[0]
    length = len(token.text)
    if letter in "ye":
        if letter == "e" or length > 2:
            return f"{parts.year:04d}" if parts.year >= 0 else str(parts.year)
        return f"{parts.year % 100:02d}"
    if letter == "b":
        buddhist = parts.year + 543
        return f"{buddhist:04d}" if length > 2 else f"{buddhist % 100:02d}"
    if letter == "m":
        if index in minutes:
            return f"{minute:02d}" if length == 2 else str(minute)
        return _month_word(parts.month, length)
    if letter == "d":
        if length == 1:
            return str(parts.day)
        if length == 2:
            return f"{parts.day:02d}"
        weekday = _WEEKDAYS[parts.weekday]
        return weekday[:3] if length == 3 else weekday
    if letter == "h":
        return f"{hour:02d}" if length >= 2 else str(hour)
    return f"{second:02d}" if length >= 2 else str(second)


def _month_word(month: int, length: int) -> str:
    if length == 1:
        return str(month)
    if length == 2:
        return f"{month:02d}"
    name = _MONTHS[month - 1]
    if length == 3:
        return name[:3]
    return name[0] if length == 5 else name


def _elapsed_word(unit_text: str, total_seconds: int) -> str:
    divisor = {"h": 3600, "m": 60, "s": 1}[unit_text[0]]
    return str(total_seconds // divisor).rjust(len(unit_text), "0")


def _render_date(section: _Section, value: float, date1904: bool) -> str:
    last_serial = _LAST_SERIAL_1904 if date1904 else _LAST_SERIAL_1900
    if value < 0 or value >= last_serial + 1:
        return ""
    tokens = section.tokens
    subseconds = _subsecond_tokens(tokens)
    precision = max(subseconds.values(), default=0)
    exact_seconds = Decimal(repr(value)) * _SECONDS_PER_DAY
    rounded_seconds = exact_seconds.quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
    total_seconds = int(rounded_seconds)
    fraction_text = format(rounded_seconds - total_seconds, "f").partition(".")[2]
    days, day_seconds = divmod(total_seconds, _SECONDS_PER_DAY)
    if days > last_serial:
        return ""
    parts = _date_parts(days, date1904, section.hijri)
    hour_24, rest = divmod(day_seconds, 3600)
    minute, second = divmod(rest, 60)
    twelve_hour = any(t.kind is _Kind.AM_PM for t in tokens)
    hour = (hour_24 % 12 or 12) if twelve_hour else hour_24
    minutes = _minute_flags(tokens)
    consumed: set[int] = set()
    output: list[str] = []
    for index, token in enumerate(tokens):
        if index in consumed:
            continue
        if index in subseconds:
            count = subseconds[index]
            output.append("." + fraction_text[:count])
            consumed.update(range(index + 1, index + 1 + count))
        elif token.kind is _Kind.DATE:
            output.append(_date_word(token, index, parts, minute, second, hour, minutes))
        elif token.kind is _Kind.ELAPSED:
            output.append(_elapsed_word(token.text, total_seconds))
        elif token.kind is _Kind.AM_PM:
            output.append(_am_pm_word(token.text, hour_24))
        else:
            output.append(token.text)
    return "".join(output)


def _am_pm_word(pattern: str, hour_24: int) -> str:
    if pattern == "AM/PM":
        return "PM" if hour_24 >= 12 else "AM"
    return pattern[2] if hour_24 >= 12 else pattern[0]
