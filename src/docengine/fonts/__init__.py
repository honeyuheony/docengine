"""글꼴 대체표와 분류(REQ-FONT-001). 표: substitution.json. 표에 없는 이름은 이름 규칙으로 분류한다."""

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from docengine.model import FontSubstitution

_TABLE_PATH = Path(__file__).with_name("substitution.json")
#: 조판 백엔드에 함께 넘기는 파생 글꼴(OFL). 만드는 법: tools/make_layout_fonts.py.
LAYOUT_FONT_DIR = Path(__file__).with_name("layout")
_MONOSPACE_NAME = re.compile(r"mono|courier|consol|coding|고정폭|code", re.IGNORECASE)
_SERIF_NAME = re.compile(
    r"명조|바탕|궁서|batang|gungsuh|myeongjo|mincho|song|ming|(?<!sans[ -])serif|times|roman", re.IGNORECASE
)
#: PDF에 들어간 글꼴 이름의 앞머리(ABCDEF+)와 굵기 꼬리표.
_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")
_STYLE_SUFFIX = re.compile(r"[-, ]*(regular|bold|italic|oblique|medium|light)", re.IGNORECASE)
#: 바꾸기 표에 넣는 reference_pc 값. near_width는 same_width와 똑같이 바꾸고, 다른 점은 폭이 같다고 보장하지 않는다는 뜻뿐이다.
_REPLACED_ON_REFERENCE_PC = frozenset({"same_width", "near_width"})
_DEFAULT_GENERAL = {
    "serif": "Noto Serif CJK KR",
    "sans-serif": "Noto Sans CJK KR",
    "monospace": "Noto Sans Mono CJK KR",
}


@dataclass(frozen=True)
class FontEntry:
    font_class: str
    metric_compatible: str | None
    general: str
    in_table: bool
    #: 정답 PC(한국어판 Windows·Office 16)에서의 모습. same_width: metric_compatible과 폭이 같다, near_width: 폭이 같지 않으나 가장 가까운 공개 글꼴이다, missing: 없다.
    reference_pc: str | None = None


@cache
def _raw_table() -> dict[str, dict[str, str | None]]:
    raw: dict[str, dict[str, str | None]] = json.loads(_TABLE_PATH.read_text("utf-8"))["fonts"]
    return raw


@cache
def _table() -> dict[str, FontEntry]:
    return {
        normalized_name(name): FontEntry(
            str(value["class"]), value["metric_compatible"], str(value["general"]), True, value.get("reference_pc")
        )
        for name, value in _raw_table().items()
    }


def layout_replacements(aliases: Mapping[str, str]) -> dict[str, str]:
    """조판 백엔드에 넘길 (원래 글꼴 → 대체 글꼴). 문서 속 대체 이름(aliases, docx altName)은 정답 PC에 없다고 확인한 글꼴에만 쓴다."""
    # reference_pc는 o-office 정답 PDF의 글꼴 목록과 쪽 수로 확인한 항목에만 적었다(측정함). 적지 않은 글꼴과 표에 없는 글꼴은 그대로 둔다.
    pairs = {
        name: str(value["metric_compatible"])
        for name, value in _raw_table().items()
        if value.get("reference_pc") in _REPLACED_ON_REFERENCE_PC and value["metric_compatible"]
    }
    # reference_layout은 정답 PC가 그 글꼴 자리에 그린 글자 폭·줄 높이를 재현하는 LAYOUT_FONT_DIR의 글꼴이다(정답 PDF의 내장 글꼴로 측정함).
    pairs.update(
        {name: str(value["reference_layout"]) for name, value in _raw_table().items() if value.get("reference_layout")}
    )
    for name, alias in aliases.items():
        if classify(name).reference_pc == "missing" and normalized_name(name) != normalized_name(alias):
            pairs.setdefault(name, classify(alias).metric_compatible or alias)
    return pairs


def layout_font_files() -> list[Path]:
    return sorted(LAYOUT_FONT_DIR.glob("*.ttf"))


def normalized_name(name: str) -> str:
    """대소문자, 공백, 합성 방식, PDF 부분 글꼴 앞머리와 굵기 꼬리표를 무시한다."""
    plain = _SUBSET_PREFIX.sub("", unicodedata.normalize("NFC", name).strip())
    return _STYLE_SUFFIX.sub("", plain).replace(" ", "").replace("-", "").casefold()


def classify(name: str) -> FontEntry:
    """표에서 찾는다. 쉼표로 여러 이름을 적은 값은 첫 이름으로 찾는다. 표에 없으면 이름 규칙으로 분류하고 in_table을 거짓으로 둔다."""
    first = name.split(",")[0]
    entry = _table().get(normalized_name(first))
    if entry is not None:
        return entry
    font_class = (
        "monospace" if _MONOSPACE_NAME.search(first) else "serif" if _SERIF_NAME.search(first) else "sans-serif"
    )
    return FontEntry(font_class, None, _DEFAULT_GENERAL[font_class], False)


def substitution_kind(requested: str, used: frozenset[str]) -> FontSubstitution:
    """조판이 실제로 쓴 글꼴 이름 집합 used에 원본이나 폭 동일 대체가 있는지로 대체 종류를 정한다."""
    normalized_used = {normalized_name(name) for name in used}
    first = requested.split(",")[0]
    if normalized_name(first) in normalized_used:
        return FontSubstitution.ORIGINAL
    metric = classify(requested).metric_compatible
    if metric is not None and normalized_name(metric) in normalized_used:
        return FontSubstitution.METRIC_COMPATIBLE
    return FontSubstitution.GENERAL
