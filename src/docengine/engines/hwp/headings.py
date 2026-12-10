"""개요 수준을 쓰지 않은 한글 문서에서 문단 겉모양(스타일 이름·글자 크기·굵기)으로 제목을 고르고 번호 체계로 등급을 매긴다. hwp5·hwpx가 함께 쓴다.

규칙·문턱값의 근거와 절 경로 측정은 docs/mission/hwp-headings.md에 있다.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Protocol, Self

from docengine.engines.hwp.markers import typed_number
from docengine.model import HeadingSource, Kind

#: 정본 제목 등급 상한(REQ-MOD-009, 1~9). md는 문서 안 등급 차례로 #을 다시 매기고 7단계부터 굵은 문단으로 낸다.
MAX_LEVEL = 9
#: 이보다 긴 문단은 제목으로 보지 않는다. 추정값: 규칙 조정 12건에서 올린 제목은 최대 46글자였다(측정함).
MAX_HEADING_CHARS = 60
#: 제목 상자로 보는 표의 칸 수 상한. 표본의 제목 상자는 1×1(Ⅰ. 제목), 1×2(번호|제목), 1×3(붙임|제목)이었다.
MAX_BOX_CELLS = 3
#: 빈 칸을 더해 이 수까지는 상자로 본다(「Ⅱ」|빈 칸|「제목」처럼 빈 칸으로 꾸민 3×2 상자). 추정값: KTX 장 상자는 4칸이었다.
MAX_BOX_TABLE_CELLS = 6
#: 제목 상자 안 글 있는 문단 수 상한. 넘으면 요약·주의 상자로 보고 그 안 줄을 제목으로 올리지 않는다(측정함: 번호·붙임·제목 3줄).
MAX_BOX_PARAGRAPHS = 3
#: 문서 글에서 이 몫 이상을 담은 상자는 본문으로 본다. 추정값: 규정 전체가 상자 한 칸에 든 별표(issue1949)는 99%였다.
BODY_BOX_SHARE = 0.8
#: 본문보다 이만큼(pt) 커야 크게 쓴 글로 본다. 표본(국립국어원 업무계획)의 □ 제목 16pt와 본문 15pt를 가르는 값이다(측정함).
LARGER_BY = 1.0
#: 쪽 번호 꼬리 없는 목차 줄 묶음의 최소 줄 수. 추정값: 목차는 대개 항목이 셋 이상이다.
MIN_TOC_LINES = 3
#: 목차 구역을 찾을 때 목차 머리 뒤로 살피는 문단 수 상한. 추정값: 표본 목차는 60줄 안이었다.
_TOC_SPAN = 200
#: 목차 줄 끝의 탭+쪽 번호나 채움 점.
_TOC_TAIL = re.compile(r"\t\s*\d+\s*$|(?:\.{4,}|…{2,}|·{4,})\s*\d*\s*$")
#: 목차 머리(「목 차」「= 별첨자료 목차 =」「[ 차 례 ]」). 「추진 순서」처럼 앞에 글이 붙은 순서·차례는 제목일 수 있어 뺀다.
_TOC_HEAD = re.compile(r"[가-힣]{0,8}목차|차례|순서|contents", re.IGNORECASE)
_DECORATION = re.compile(r"[\s=\-–—\[\]<>【】〈〉《》()·*]+")
#: 문장 끝. 한글 다음 마침표(「~다.」「~함.」), 서술 끝 뒤 느낌표(「~바랍니다!」), 마침표 없는 서술 끝(「~수 있음」「~필요함」). 「무료통화!」 같은 제목은 남긴다.
_SENTENCE_END = re.compile(
    r"(?:[가-힣][.。]|[다요오라까][!！]|[있없았었였했됐겠않]음|[가-힣]{2}[함됨임])\s*[\"”’)\]]*\s*$"
)
#: 물음표로 끝나는 줄은 문항이나 문장이다. 「Q1.」「질문」으로 시작하는 질의응답 줄만 남긴다.
_QUESTION_END = re.compile(r"[?？]\s*[\"”’)]*\s*(?:\[[^\]]*\]\s*)?$")
_QA_START = re.compile(r"Q\s*\d+|Q\s*[.:)]|질문|문\s*\d+\s*[.)]")
#: 통째로 괄호에 싸인 글은 표·그림 제목이나 목차 머리다(「<국어사전 현황>」「[ 목 차 ]」).
_ENCLOSED = re.compile(r"^[<〈《\[【(].*[>〉》\]】)]$", re.DOTALL)
_CAPTION = re.compile(r"^[<\[〈]?\s*(?:표|그림|Table|Figure|Fig\.)\s*\d")
#: 개조식 하위 글머리표. □·■·◆·숫자 표지는 제목에도 쓰이므로 넣지 않았다.
_BULLETS = tuple("-–—ㅇ○❍◦•·∙※*⁃")
#: 제목 상자가 아니라 항목·내용 표로 보게 하는 글머리표. 「- 부제 -」 줄은 제목 상자에도 있어 뺐고, 상자 안에서 흔한 「․」「▪」를 더했다.
_BOX_BULLETS = (*(mark for mark in _BULLETS if mark not in "-–—"), "․", "▪", "▸", "‧")
_LETTER = re.compile(r"[가-힣A-Za-z]")
#: 「항목: 값」 줄(「가. 사업기간: 6개월」「□ 열람기간 : 년 월 일」).
_LABEL_VALUE = re.compile(r"\S\s*:\s*\S")
#: 서명란(「문화체육관광부장관 귀하」). 공백을 뗀 글에 맞춘다.
_SIGNATURE = re.compile(r"(?:귀하|귀중|좌하)$")
#: 공고·고시 번호 줄(「문화체육관광부 공고 제2026 – 0041호」).
_NOTICE_NUMBER = re.compile(r"(?:공고|고시|훈령|예규|지침)\s*제?\s*\d[\d\s\-–—]*호|제\s*\d{2,4}\s*[-–—]\s*\d+\s*호")
#: 날짜뿐인 줄(「2004. 11」「2022년 7월 27일(수)」).
_DATE_ONLY = re.compile(
    r"[(\[]?\s*['’]?\d{2,4}\s*[.년\-]\s*\d{1,2}\s*[.월\-]?\s*(?:\d{1,2}\s*[.일]?)?\s*\.?\s*(?:[(\[][월화수목금토일][)\]])?\s*[)\]]?"
)
#: 기관명·직함으로 끝나는 표지·서명 줄(「관 계 부 처 합 동」「기획재정부 대변인」「법 무 부 장 관」). 문서 제목 후보에서 뺀다. 마지막 어절에 맞춘다(`_issuer_line`).
_ORGANIZATION = re.compile(
    r"(?:[가-힣]{2,}부|[가-힣]{3,}처|[가-힣]{2,}청|부처합동|합동|위원회|연구원|진흥원|개발원|평가원|교육원|정보원|관리원"
    r"|공사|공단|본부|센터|재단|협회|학회|대학교|주식회사|장관|차관|청장|시장|도지사|군수|구청장|원장|사장|총장|대변인|본부장|이사장|회장)$"
)
#: 지명만 쓴 줄(「부천시」「강남구」). 표지·서명란의 기관 줄이다.
_PLACE = re.compile(r"[가-힣]{1,5}(?:특별자치시|특별자치도|특별시|광역시|시|군|구|도)")
#: 제목 앞머리 표지: 로마 숫자, □■◆◇▶▣▢￭, 검은 원 숫자, 네모 숫자(「1⃞」 U+20DE)와 키캡 숫자(U+20E3), 「Q1.」. 「1.」「가.」「제1장」은 typed_number가 찾는다.
_HEADING_SYMBOL = re.compile(r"[Ⅰ-Ⅻⅰ-ⅻ]|[□■◆◇▶▣▢￭]|[❶-❿➊-➓]|\d{1,2}\ufe0f?[\u20de\u20e3]|Q\d+\.")
#: 차례 수가 없는 기호 체계. 이 표지로 시작하는 줄은 약한 제목이다.
_SYMBOL_SYSTEMS = frozenset("□■◆◇▶▣▢￭")
#: 약한 제목(기호 줄, 겉모양만으로 고른 줄, 번호 없는 상자 줄)을 모두 올린다. 끔이 기본이다: 확인용 10건에서 켬은 경로 틀림 15.6%, 끔은 2.2%였다(측정함, docs/mission/hwp-headings.md).
#: 끔이어도 기호 줄은 같은 기호·자리·단계에서 본문이 딸린 줄이 둘 이상이면 올린다(H1 표본 74개 모두 원본의 절 머리, docs/mission/weakhead8.md).
WEAK_HEADINGS = False
#: 문서 제목 앞에 올 수 있는 본문 크기 문단의 글자 수 상한. 이보다 긴 문단이 앞에 있으면 첫 제목은 문서 제목이 아니다(추정값: 「보도자료」 같은 머리 꼬리표는 10글자 안이다).
_TITLE_PREFACE_LETTERS = 20
#: 시험지 표지 꼬리표(「홀수형」「제 1 교시」).
_EXAM_COVER = re.compile(r"[홀짝]수형|제\s*\d+\s*교시")
#: 앞붙이 제목. 문서 앞쪽의 이런 절은 뒤에 처음 나오는 장·절 번호 체계의 부모가 아니다. 공백을 뗀 글 전체에 맞춘다.
_FRONT_MATTER = re.compile(
    r"제출문|머리말|서문|발간사|인사말|일러두기|(?:국문|영문)?요약|요약문|초록|Abstract|ABSTRACT|감사의글"
)
#: 뒷붙이 제목. 붙임처럼 본문 장·절 번호 체계 아래로 들어가지 않는다. 공백을 뗀 글 전체에 맞춘다. 「부칙」은 법령·조례안 끝의 부칙 제목이다.
_BACK_MATTER = re.compile(r"참고문헌|참고자료|찾아보기|색인|부칙|References|REFERENCES|Bibliography")
#: 붙임·별첨 앞머리(「붙임1」「<별첨 2>」「[참고]」). 이 체계의 제목은 본문 번호 체계 아래로 들어가지 않는다.
_ATTACHMENT = re.compile(
    r"[<\[【〈《(]?\s*(?:붙\s*임|별\s*첨|첨\s*부|참\s*고|부\s*록)(?:\s*\d+)?\s*[>\]】〉》):.]?(?=\s|$|[^가-힣])"
)
#: 서식 앞머리(「【양식 1】」「[별지 제1호서식]」「별표 2」). 괄호로 시작하거나 번호가 따라야 한다(「서식의 제정」은 아니다).
_FORM = re.compile(
    r"[<\[【〈《(]\s*(?:양\s*식|서\s*식|별\s*지|별\s*표)|(?:양\s*식|서\s*식|별\s*지|별\s*표)\s*(?:제\s*)?\d"
)
#: 앞머리에 괄호로 붙은 꼬리표(「【양식 1】」「<별첨 2>」). 목차 줄과 본문 제목을 같은 글로 보려고 뗀다.
_LEADING_TAG = re.compile(r"^[<\[【〈《][^>\]】〉》]{0,12}[>\]】〉》]\s*")
#: 띄어쓰기 없이 글이 붙은 번호(「1.담배판매 촉진행위 금지」). typed_number는 표지 뒤에 공백을 요구한다. 점 뒤가 한글이라 소수·날짜와 겹치지 않는다.
_TIGHT_DECIMAL = re.compile(r"\d{1,2}\.(?=[가-힣])")
#: 한글 이름을 앞에 단 번호(「유형 1.」「강의 01.」). 이름이 같은 줄끼리 한 체계다. 「표 1.」 같은 표·그림 제목은 _excluded가 뺀다.
_LABELED_NUMBER = re.compile(r"([가-힣]{1,4})\s*\d{1,2}\.(?=\s|$)")
#: 점이 붙은 장·절 표지(「제1장. 행정업무 운영 개요」). typed_number는 표지 뒤에 공백이나 괄호만 받는다.
_DOTTED_CHAPTER = re.compile(r"제\s*\d+\s*([장편절관])\s*\.(?=\s|$)")
#: 「제N장」「제N편」「제N절」「제N관」. 굵기만으로도 장·절 제목으로 받는다. 「제N조」는 조문 줄이라 넣지 않는다.
_CHAPTER_SYSTEMS = frozenset({"article:장", "article:편", "article:절", "article:관"})
_HANGUL_ORDER = "가나다라마바사아자차카타파하"
_ROMAN = {
    "I": 1,
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "VIII": 8,
    "IX": 9,
    "X": 10,
    "XI": 11,
    "XII": 12,
}
#: 상자 다른 칸에 따로 쓴 숫자 표지(「1 | 추진배경」「01 | 개요」).
_BARE_NUMBER = re.compile(r"\d{1,2}")
_HEADING_STYLE = re.compile(r"(?:^|\s)(?:개요|제목|Heading|heading|장|절)\s*\d*$|제목|타이틀|[Tt]itle")
#: 표·그림 제목과 차례 줄 스타일(「표제목」「차례 개요 3」).
_NOT_HEADING_STYLE = re.compile(r"표|그림|차례|목차|캡션|쪽|[Cc]aption|TOC|toc")


@dataclass(frozen=True)
class ParagraphLook:
    text: str
    style_name: str
    #: 공백 아닌 글자 중 가장 큰 글자 크기(pt).
    size: float
    #: 공백 아닌 글자가 모두 굵다.
    bold: bool


class TreeNode(Protocol):
    @property
    def kind(self) -> Kind: ...
    @property
    def children(self) -> Sequence[Self]: ...


@dataclass(frozen=True)
class LookHeadings[N]:
    #: (문단, 등급, 출처). 본문 차례.
    headings: list[tuple[N, int, HeadingSource]]
    #: 고른 제목이 든 상자 표(제목 상자, 문서 글 대부분을 담은 본문 상자). md가 표 대신 본문과 제목 줄로 내도록 배치용 표로 표시해야 한다.
    boxes: list[N]
    #: 목차로 보고 판정에서 뺀 문단. docparse 호환 계층이 목차 줄을 제목으로 올리지 않도록 읽는다.
    toc: list[N] = field(default_factory=list)


@dataclass(frozen=True)
class _Seen[N]:
    node: N
    look: ParagraphLook
    top_level: bool
    #: 짧은 줄 몇 개만 든 표·글상자(제목 상자) 안 문단. 표 밖도 제목 상자도 아니면 요약·주의 상자 안 본문이다.
    in_title_box: bool
    #: 앞 문단과 이 문단 사이에 흐름 밖 개체(큰 표·그림 등)가 있었다.
    after_gap: bool
    #: 번호 체계. 제목 상자 안 문단은 같은 상자 다른 칸의 표지(「Ⅰ」「붙임1」)를 물려받는다.
    system: str | None
    #: 문단이 든 상자 표(칸이 적은 표). 표 밖 문단과 글상자 문단은 None.
    box: N | None = None
    #: 상자 한 칸에 표지만 쓴 글(「붙임 1」). 제목은 같은 상자의 다른 칸이다.
    bare_marker: bool = False
    #: 번호 체계를 같은 상자의 표지 칸에서 물려받았다.
    box_marked: bool = False
    #: 표지가 나타내는 차례 수(「3.」「다.」「Ⅲ」「붙임 3」→3). 앞 번호를 잇는지 볼 때 쓴다.
    ordinal: int | None = None
    #: 문단이 든 구역의 차례. 목차 구역은 구역을 넘지 않는다.
    section: int = 0
    #: 앞 판정 문단과 이 문단 사이에 판정에서 뺀 숫자 없는 글 문단(가린 본문 「○ ****」, 빈 서식 글머리 「o」)이 있었다.
    after_text: bool = False

    @property
    def candidate_place(self) -> bool:
        return self.top_level or self.in_title_box


@dataclass
class _Rank:
    """등급 차례에 열려 있는 한 단계. 같은 겉모양의 번호 없는 제목은 번호 체계 제목과 같은 단계에 묶는다."""

    keys: set[str]
    look: tuple[float, bool]
    numbered: bool
    attachment: bool = False
    front: bool = False
    #: 이 단계에 마지막으로 놓인 번호 제목의 차례 수.
    last: int | None = None
    #: 이 단계에 마지막으로 놓인 제목이 약한 제목이다. 약한 단계는 강한 제목의 조상이 될 수 없다.
    weak: bool = False


def look_headings[N: TreeNode](
    sections: Sequence[N], look_of: Callable[[N], ParagraphLook | None], *, weak: bool | None = None
) -> LookHeadings[N]:
    """본문 구역 트리에서 제목으로 올릴 문단과 등급·출처. look_of가 None이면 그 문단은 판정에서 뺀다. weak가 None이면 WEAK_HEADINGS를 따른다."""
    looks: dict[int, ParagraphLook | None] = {}

    def cached_look(node: N) -> ParagraphLook | None:
        # 상자 판정·글자 수 세기·판정이 같은 문단을 여러 번 읽는다. 16,384쪽 문서에서 1초쯤 줄인다(측정함).
        if id(node) not in looks:
            looks[id(node)] = look_of(node)
        return looks[id(node)]

    seen: list[_Seen[N]] = []
    # 판정에서 뺀 빈 문단이 표 뒤 빈틈 표시를 가져가지 않도록 다음 판정 문단까지 넘긴다.
    pending_gap = False
    pending_text = False
    for section, node, top_level, in_title_box, after_gap, box_marker, box in _body_flow(sections, cached_look):
        pending_gap |= after_gap
        if node is None:
            continue
        look = cached_look(node)
        if look is None or not _enough_letters(look.text):
            # 숫자가 든 짧은 줄(연도·쪽 번호)은 날짜뿐인 줄처럼 본문으로 세지 않는다(예: H1 표지 「Annual Report / 2012 / concept.」).
            pending_text |= look is not None and bool(look.text.strip()) and not any(c.isdigit() for c in look.text)
            continue
        text = look.text.strip()
        own = _system_of(text)
        if box_marker is None and own is None and not pending_gap and seen and _marker_line_before(seen[-1], top_level):
            # 표지를 따로 둔 머리(「붙임 1」 상자 뒤 제목 상자, 「【양식 1】」 줄 뒤 서식 제목 줄)도 같은 상자의 표지 칸처럼 물려받는다.
            box_marker = seen[-1].look.text.strip()
        inherited = own is None and box_marker is not None
        system = _bare_marker(box_marker) if inherited and box_marker else own
        bare = in_title_box and _bare_marker(text) is not None
        ordinal = _ordinal(box_marker if inherited and box_marker else text)
        seen.append(
            _Seen(
                node,
                look,
                top_level,
                in_title_box,
                pending_gap,
                system,
                box,
                bare,
                inherited,
                ordinal,
                section,
                pending_text,
            )
        )
        pending_gap = False
        pending_text = False
    # 마지막 판정 문단 뒤의 표·그림은 마지막 제목 아래 본문이다.
    trailing_gap = pending_gap
    if seen and _is_headline(seen):
        seen[0] = replace(seen[0], in_title_box=True)
    body_size = _body_size(seen)
    if body_size is None:
        return LookHeadings([], [])
    toc_keys = [_toc_key(item.look.text) for item in seen]
    toc = _toc_region(seen, toc_keys)
    found: dict[int, HeadingSource] = {}
    for index, item in enumerate(seen):
        if index in toc or not item.candidate_place:
            continue
        following = seen[index + 1] if index + 1 < len(seen) else None
        source = _source(item, seen[index - 1] if index else None, following, body_size)
        if source is not None:
            found[index] = source
    found |= _bold_marked_lines(seen, found, toc, body_size)
    toc |= _toc_lines(seen, set(found), toc_keys)
    found = {index: source for index, source in found.items() if index not in toc}
    found |= _siblings(seen, found, toc)
    found |= _numbered_successors(seen, found, toc, body_size)
    forms = _repeated_form_heads(seen, found, toc, body_size)
    found |= dict.fromkeys(forms, HeadingSource.FONT_EMPHASIS)
    strong = {index for index, source in found.items() if _is_strong(seen[index], source)} | forms
    title = _document_title(seen, found, body_size)
    if title is not None:
        strong.add(title)
    if not (WEAK_HEADINGS if weak is None else weak):
        found = {
            index: source for index, source in found.items() if index in strong or seen[index].system in _SYMBOL_SYSTEMS
        }
    levels = _levels(seen, sorted(found), strong, forms)
    while dropped := set(_empty_headings(seen, levels)) | _unconfirmed_weak(seen, levels, strong, trailing_gap):
        for index in dropped:
            del found[index]
        levels = _levels(seen, sorted(found), strong, forms)
    chosen = sorted(found)
    boxes = list({id(seen[i].box): seen[i].box for i in chosen if seen[i].box is not None}.values())
    return LookHeadings(
        [(seen[i].node, levels[i], found[i]) for i in chosen],
        [b for b in boxes if b is not None],
        [seen[i].node for i in sorted(toc)],
    )


def _enough_letters(text: str) -> bool:
    """한글·영문이 둘 이상이거나, 기호 표지 뒤에 한글·영문과 숫자가 합쳐 둘 이상이다(「■ 3월」). 숫자뿐인 기호 줄(「■ 3」)은 뺀다."""
    if len(_LETTER.findall(text)) >= 2:
        return True
    stripped = text.strip()
    if not stripped or stripped[0] not in _SYMBOL_SYSTEMS:
        return False
    rest = stripped[1:]
    return _LETTER.search(rest) is not None and len(re.findall(r"[가-힣A-Za-z0-9]", rest)) >= 2


def _body_flow[N: TreeNode](
    sections: Sequence[N], look_of: Callable[[N], ParagraphLook | None]
) -> Iterator[tuple[int, N | None, bool, bool, bool, str | None, N | None]]:
    """구역 바로 아래 문단과 표·글상자 안 문단을 (구역 차례, 문단, 표 밖, 제목 상자 안, 앞에 빈틈, 상자 표지 칸 글, 상자 표) 차례로 낸다.

    문서 글 대부분을 담은 상자(별표 서식 한 칸에 든 규정 전체)는 본문으로 보고 그 문단을 표 밖 문단처럼 낸다.
    """
    flow: list[tuple[int, N, list[N] | None, N | None]] = []
    for number, section in enumerate(sections):
        for node in section.children:
            if node.kind is Kind.PARAGRAPH:
                flow.append((number, node, None, None))
            elif node.kind is Kind.TABLE and _is_box(node, look_of):
                cells = [p for cell in node.children for p in cell.children if p.kind is Kind.PARAGRAPH]
                flow.append((number, node, cells, node))
            elif node.kind is Kind.TEXT_BOX:
                flow.append((number, node, [p for p in node.children if p.kind is Kind.PARAGRAPH], None))
            else:
                flow.append((number, node, [], None))

    def letters(paragraphs: Sequence[N]) -> int:
        return sum(len(_LETTER.findall(look.text)) for p in paragraphs if (look := look_of(p)) is not None)

    total = sum(letters([node] if inner is None else inner) for _, node, inner, _ in flow)
    gap = False
    for number, node, inner, table in flow:
        if inner is None:
            yield number, node, True, False, gap, None, None
            gap = False
            continue
        if not inner:
            # 칸이 많은 표·그림은 그 안 글을 제목 판정에 넣지 않고 흐름의 빈틈으로만 센다.
            gap = True
            continue
        if total and letters(inner) >= total * BODY_BOX_SHARE:
            for paragraph in inner:
                yield number, paragraph, True, False, gap, None, table
                gap = False
            continue
        texts = [look.text.strip() for p in inner if (look := look_of(p)) is not None and look.text.strip()]
        # 글머리표 줄이 든 상자는 「문의처 | ․ 연락처」 같은 항목·내용 표이고, 같은 기호로 시작하는 줄이 둘 이상이면 요약 상자(「◈ …」「◈ …」)다.
        title_box = (
            0 < len(texts) <= MAX_BOX_PARAGRAPHS
            and all(len(text) <= MAX_HEADING_CHARS for text in texts)
            and not any(text.startswith(_BOX_BULLETS) for text in texts)
            and not _repeated_symbol(texts)
        )
        # 안쪽 표를 품은 상자는 「목표 | [통계 표]」 같은 항목·내용 표다. 장식 그림은 제목 상자에도 있어 따지지 않는다.
        holds_table = _holds_objects(node, Kind.TABLE)
        box_marker = next((text for text in texts if _bare_marker(text)), None)
        for paragraph in inner:
            yield number, paragraph, False, title_box and not holds_table, gap, box_marker, table
            gap = False
    if gap:
        # 문서 끝의 표·그림: 문단 없이 빈틈만 알린다.
        yield len(sections) - 1, None, False, False, True, None, None


def _repeated_symbol(texts: Sequence[str]) -> bool:
    """글자·숫자가 아닌 같은 앞머리 기호로 시작하는 줄이 둘 이상이다."""
    leads = Counter(text[0] for text in texts if not text[0].isalnum())
    return any(count >= 2 for count in leads.values())


def _holds_objects(box: TreeNode, kind: Kind | None = None) -> bool:
    """칸이나 글상자에 문단이 아닌 자식(kind를 주면 그 종류만)이 있거나 문단에 그런 자식이 있다."""
    parts = (
        [child for cell in box.children for child in cell.children] if box.kind is Kind.TABLE else list(box.children)
    )
    nested = [part for part in parts if part.kind is not Kind.PARAGRAPH] + [c for part in parts for c in part.children]
    return any(kind is None or part.kind is kind for part in nested)


def _is_box[N: TreeNode](table: N, look_of: Callable[[N], ParagraphLook | None]) -> bool:
    """글 있는 칸이 MAX_BOX_CELLS 이하이고 전체 칸이 MAX_BOX_TABLE_CELLS 이하인 표."""
    if len(table.children) > MAX_BOX_TABLE_CELLS:
        return False
    filled = [
        cell
        for cell in table.children
        if any(
            (look := look_of(p)) is not None and look.text.strip() for p in cell.children if p.kind is Kind.PARAGRAPH
        )
    ]
    return len(filled) <= MAX_BOX_CELLS


def _marker_line_before(previous: _Seen[TreeNode], top_level: bool) -> bool:
    """바로 앞 문단이 표지만 쓴 상자 칸이거나(제목 상자끼리), 붙임·서식 표지만 쓴 표 밖 줄이다(표 밖 줄끼리)."""
    if not top_level:
        return previous.bare_marker
    return (
        previous.top_level
        and previous.system in {"attachment", "form"}
        and _bare_marker(previous.look.text.strip()) is not None
    )


def _is_headline(seen: Sequence[_Seen[TreeNode]]) -> bool:
    """문서 첫 줄이 요약 줄과 함께 상자에 들고, 같은 상자의 다른 줄보다 1pt 이상 크다(보도자료 머리 상자의 제목)."""
    first = seen[0]
    # 로고 그림이 든 머리 표(「로고 | 보 도 자 료 | 로고」)의 큰 글은 문서 제목이 아니라 문서 종류 표시다.
    if first.candidate_place or first.box is None or _holds_objects(first.box):
        return False
    others = [item.look.size for item in seen[1:] if item.box is first.box]
    return bool(others) and first.look.size >= max(others) + LARGER_BY


def _bare_marker(text: str) -> str | None:
    """상자 한 칸에 표지만 쓴 글(「Ⅰ」「1」「붙임1」)이면 그 체계."""
    if _BARE_NUMBER.fullmatch(text):
        return "box_number"
    system = _system_of(text)
    if system is None:
        return None
    if system == "attachment":
        rest = _ATTACHMENT.sub("", text, count=1)
    elif system == "form":
        rest = _LEADING_TAG.sub("", text, count=1)
    else:
        rest = _strip_marker(text)
    return system if len(_LETTER.findall(rest)) < 2 else None


def _system_of(text: str) -> str | None:
    """앞머리 표지의 번호 체계. 같은 체계의 제목은 한 문서에서 같은 등급이다."""
    if _ATTACHMENT.match(text):
        return "attachment"
    if _FORM.match(text):
        return "form"
    number = typed_number(text)
    if number is not None:
        if number.scheme == "article":
            return "article:" + re.sub(r"[\d\s의]", "", number.marker)[1:]
        if number.scheme == "decimal_dotted":
            return f"decimal_dotted:{number.marker.rstrip('.').count('.')}"
        return number.scheme
    dotted = _DOTTED_CHAPTER.match(text.lstrip())
    if dotted is not None:
        return "article:" + dotted.group(1)
    if _TIGHT_DECIMAL.match(text.lstrip()):
        return "decimal"
    labeled = _LABELED_NUMBER.match(text.lstrip())
    if labeled is not None:
        return "labeled:" + labeled.group(1)
    symbol = _HEADING_SYMBOL.match(text)
    if symbol is None:
        return None
    mark = symbol.group()
    if re.fullmatch(r"[Ⅰ-Ⅻⅰ-ⅻ]", mark):
        return "roman"
    if re.fullmatch(r"[❶-❿➊-➓]|\d{1,2}\ufe0f?[\u20de\u20e3]", mark):
        return "dingbat"
    if mark.startswith("Q"):
        return "question"
    return mark


def _ordinal(text: str) -> int | None:
    """앞머리 표지의 차례 수. 로마 숫자·한글 차례·원 숫자·검은 원 숫자·아라비아 숫자를 읽는다."""
    attachment = _ATTACHMENT.match(text)
    if attachment is not None:
        digits = re.search(r"\d+", attachment.group())
        return int(digits.group()) if digits else None
    head = text.lstrip(" <[【〈《(")
    if not head:
        return None
    first = head[0]
    if "Ⅰ" <= first <= "Ⅻ":
        return ord(first) - ord("Ⅰ") + 1
    if "①" <= first <= "⑳":
        return ord(first) - ord("①") + 1
    if "❶" <= first <= "❿":
        return ord(first) - ord("❶") + 1
    if "➊" <= first <= "➓":
        return ord(first) - ord("➊") + 1
    number = typed_number(head)
    marker = number.marker if number is not None else head
    if number is not None and number.scheme in {"hangul", "hangul_paren", "hangul_enclosed"}:
        letter = next(char for char in marker if "가" <= char <= "힣")
        return _HANGUL_ORDER.find(letter) + 1 if letter in _HANGUL_ORDER else None
    if number is not None and number.scheme == "roman":
        return _ROMAN.get(marker.rstrip(".").strip())
    digits = re.match(r"\D{0,3}?(\d{1,3})", marker)
    return int(digits.group(1)) if digits else None


def _strip_marker(text: str) -> str:
    number = typed_number(text)
    if number is not None:
        return text.lstrip()[len(number.marker) :]
    dotted = _DOTTED_CHAPTER.match(text.lstrip()) or _TIGHT_DECIMAL.match(text.lstrip())
    if dotted is not None:
        return text.lstrip()[dotted.end() :]
    return _HEADING_SYMBOL.sub("", text, count=1) if _HEADING_SYMBOL.match(text) else text


def _body_size(seen: Sequence[_Seen[TreeNode]]) -> float | None:
    """글자 수로 센 최빈 글자 크기. 표 밖 문단이 없으면 상자 안 문단으로 센다."""
    weights: Counter[float] = Counter()
    for item in [s for s in seen if s.top_level] or seen:
        weights[item.look.size] += sum(not char.isspace() for char in item.look.text)
    return weights.most_common(1)[0][0] if weights else None


def _excluded(text: str, system: str | None, in_title_box: bool = False) -> bool:
    """제목 모양이어도 제목이나 절의 조상으로 삼지 않는 글. 붙임 표지 줄은 괄호·쌍점이 있어도 받고, 제목 상자의 번호 있는 줄은 쌍점이 있어도 받는다.

    번호 있는 장 제목은 부제를 쌍점으로 잇지만(「Ⅲ. 중점 추진과제: …」), 기호 줄의 쌍점 뒤는 값이다(「■ 건설위치 : 경상북도 …」).
    """
    squeezed = re.sub(r"\s+", "", text)
    attachment = system == "attachment"
    return bool(
        len(text) > MAX_HEADING_CHARS
        or _SENTENCE_END.search(text)
        or (_QUESTION_END.search(text) and not _QA_START.match(text))
        or (_ENCLOSED.match(text) and not attachment)
        or _CAPTION.match(text)
        or text.startswith(_BULLETS)
        or (_LABEL_VALUE.search(text) and not attachment and not (in_title_box and _numbered(system)))
        or _SIGNATURE.search(squeezed)
        or _NOTICE_NUMBER.search(text)
        or _DATE_ONLY.fullmatch(text)
        or _EXAM_COVER.fullmatch(squeezed)
        or (_LEADING_TAG.match(text) and _LEADING_TAG.sub("", text).startswith(_BULLETS))
    )


def _numbered(system: str | None) -> bool:
    """차례 수가 있는 번호 체계(「1.」「가.」「Ⅰ」「제1장」「붙임 1」 등). 기호 체계(□■◆)는 아니다."""
    return system is not None and system not in _SYMBOL_SYSTEMS


def _is_toc_head(text: str) -> bool:
    return _TOC_HEAD.fullmatch(_DECORATION.sub("", text)) is not None


def _source(
    item: _Seen[TreeNode], previous: _Seen[TreeNode] | None, following: _Seen[TreeNode] | None, body_size: float
) -> HeadingSource | None:
    look = item.look
    text = look.text.strip()
    if item.bare_marker or _excluded(text, item.system, item.in_title_box):
        return None
    larger = look.size >= body_size + LARGER_BY
    if _HEADING_STYLE.search(look.style_name) and not _NOT_HEADING_STYLE.search(look.style_name):
        return HeadingSource.PARAGRAPH_STYLE if look.bold or larger else None
    marked = item.system is not None
    # 크기만 큰 글은 다음 문단보다도 커야 하고, 표 밖에서 표지 없이 앞 문단과 같은 모양이면 줄바꿈한 본문의 끝줄이다.
    continued = (
        item.top_level
        and previous is not None
        and previous.top_level
        and not item.after_gap
        and (previous.look.size, previous.look.bold) == (look.size, look.bold)
        and not marked
    )
    # 제목 상자 줄은 같은 상자의 다음 줄하고만 견준다. 상자 밖 다음 제목이 같은 크기여도 상자 줄은 제목이다.
    compared = following if following is not None and (not item.in_title_box or following.box is item.box) else None
    if larger and not continued and (compared is None or look.size > compared.look.size):
        return HeadingSource.FONT_EMPHASIS
    if larger and look.bold and marked:
        return HeadingSource.NUMBER_MARKER
    if look.bold and look.size >= body_size and item.system in _CHAPTER_SYSTEMS:
        return HeadingSource.NUMBER_MARKER
    if item.top_level and item.system == "attachment" and look.size >= body_size and _names_attachment(text):
        return HeadingSource.NUMBER_MARKER
    if item.top_level and look.bold and look.size >= body_size and _BACK_MATTER.fullmatch(re.sub(r"\s+", "", text)):
        # 본문 크기 이상으로 굵게 쓴 「부      칙」「참고문헌」. 이름이 정해진 뒷붙이 제목이라 본문보다 클 필요는 없다.
        return HeadingSource.FONT_EMPHASIS
    if item.in_title_box and (look.size >= body_size or item.box_marked):
        # 제목 상자: 굵은 줄은 다음 줄이 굵지 않을 때, 표지가 있는 줄은 그대로 제목이다. 표지 칸이 따로 있으면 크기를 보지 않는다.
        if look.bold and not (following and following.in_title_box and following.look.bold):
            return HeadingSource.FONT_EMPHASIS
        if marked:
            return HeadingSource.NUMBER_MARKER
    return None


def _bold_marked_lines(
    seen: Sequence[_Seen[TreeNode]], found: dict[int, HeadingSource], toc: set[int], body_size: float
) -> dict[int, HeadingSource]:
    """본문 크기의 굵은 표 밖 번호·기호 줄(「가. 과업목적」 13pt 굵게, 본문 13pt) 가운데 같은 체계·겉모양 줄이 둘 이상인 것.

    한 번만 나오는 굵은 번호 줄은 강조한 본문일 수 있어 올리지 않는다. 「제N조」는 조문 줄이고, 「제N장」은 _source가 따로 받는다.
    본문 없이 이어진 목록 줄은 빈 절 정리(_empty_headings)가 뺀다. 기호 줄은 약한 제목이라 _unconfirmed_weak도 거친다.
    """
    groups: dict[tuple[str | None, float, bool, bool], list[int]] = {}
    for index, item in enumerate(seen):
        if (
            index in found
            or index in toc
            or not item.top_level
            or not item.look.bold
            or item.look.size < body_size
            or not (_numbered(item.system) or item.system in _SYMBOL_SYSTEMS)
            or item.system == "attachment"
            or (item.system or "").startswith("article:")
            or _excluded(item.look.text.strip(), item.system, item.in_title_box)
        ):
            continue
        groups.setdefault(_sibling_key(item), []).append(index)
    return {index: HeadingSource.NUMBER_MARKER for members in groups.values() if len(members) >= 2 for index in members}


def _repeated_form_heads(
    seen: Sequence[_Seen[TreeNode]], found: dict[int, HeadingSource], toc: set[int], body_size: float
) -> set[int]:
    """같은 글로 둘 이상 되풀이되는 표 밖 굵은 괄호 줄(「< 규제 개요 >」) 가운데, 되풀이마다 바로 뒤에 본문이 있고 다음 번호 제목이 1로 다시 시작하는 것.

    규제마다 같은 서식을 되풀이하는 문서의 서식 단위 머리다. 다음 번호 제목이 앞 번호를 이으면 절 안의 꼬리표(「< 해외사례 분석 >」)라 뺀다.
    본문 없이 바로 번호 제목이 오면 그 제목을 자식으로 붙여 빈 절 정리에 걸리지 않으므로 여기서 뺀다.
    """
    numbered = [
        index for index in sorted(found) if _numbered(seen[index].system) and seen[index].system != "attachment"
    ]
    groups: dict[str, list[int]] = {}
    for index, item in enumerate(seen):
        text = item.look.text.strip()
        if (
            index in found
            or index in toc
            or not item.top_level
            or not item.look.bold
            or item.look.size < body_size
            or item.system is not None
            or len(text) > MAX_HEADING_CHARS
            or not _ENCLOSED.match(text)
            or _CAPTION.match(text)
        ):
            continue
        groups.setdefault(re.sub(r"\s+", "", text), []).append(index)

    def restarts_numbering(index: int) -> bool:
        following = next((at for at in numbered if at > index), None)
        return following is not None and seen[following].ordinal == 1

    def body_follows(index: int) -> bool:
        return index + 1 < len(seen) and (seen[index + 1].after_gap or index + 1 not in found)

    return {
        index
        for members in groups.values()
        if len(members) >= 2 and all(restarts_numbering(at) and body_follows(at) for at in members)
        for index in members
    }


def _names_attachment(text: str) -> bool:
    """붙임 표지 뒤에 붙임 이름이 온다(「<별첨 2: 주요 불공정 약관 조항>」). 「<붙임> 1. …」처럼 목록이 오면 붙임 목록 줄이다."""
    rest = _ATTACHMENT.sub("", text, count=1).lstrip(" :.>]】〉》)")
    return len(_LETTER.findall(rest)) >= 2 and typed_number(rest) is None


def _toc_key(text: str) -> str:
    """앞머리 꼬리표·표지와 쪽 번호를 뗀 글. 목차 줄 「【양식 1】 신청서」와 본문 「신청서」, 「Ⅰ. 사업개요」와 상자 「Ⅰ」|「사업개요」를 같게 본다."""
    body = _LEADING_TAG.sub("", _TOC_TAIL.sub("", text).strip())
    body = _ATTACHMENT.sub("", body, count=1) if _ATTACHMENT.match(body) else body
    return re.sub(r"[\s.]+", "", _strip_marker(body.strip()))


def _toc_region(seen: Sequence[_Seen[TreeNode]], keys: Sequence[str]) -> set[int]:
    """목차 머리부터, 목차 줄의 글이 본문에서 처음 다시 나오는 문단 앞까지. 같은 구역 안에서 다시 나오는 글이 없으면 머리만 뺀다. keys는 문단마다의 _toc_key다."""
    region: set[int] = set()
    for head, item in enumerate(seen):
        if not _is_toc_head(item.look.text.strip()):
            continue
        region.add(head)
        listed: set[str] = set()
        for index in range(head + 1, min(len(seen), head + 1 + _TOC_SPAN)):
            if seen[index].section != item.section:
                break
            if keys[index] in listed:
                region.update(range(head + 1, index))
                break
            if len(keys[index]) >= 2:
                listed.add(keys[index])
    return region


def _toc_lines(seen: Sequence[_Seen[TreeNode]], chosen: set[int], keys: Sequence[str]) -> set[int]:
    """쪽 번호 꼬리가 있는 줄, 그리고 본문에 같은 글이 다시 나오고 다음 문단도 목차 줄인 쪽 번호 없는 목차 줄.

    다음 문단이 목차 줄이려면 쪽 번호 꼬리가 있거나, 제목 모양이면서 본문의 같은 글이 지금 줄의 본문보다 뒤에 있어야 한다.
    목차 줄 바로 뒤에 붙은 제목 모양 줄도 목차 줄이다(목차의 마지막 줄).
    절마다 되풀이되는 제목(「2. 미국」 아래 「가. 생존 간 이식 통계」)은 이 차례 조건에 걸리지 않는다.
    """
    positions: dict[str, list[int]] = {}
    for index, key in enumerate(keys):
        positions.setdefault(key, []).append(index)

    def repeated_at(index: int) -> int | None:
        later = positions[keys[index]]
        at = bisect.bisect_right(later, index)
        return later[at] if at < len(later) else None

    def toc_line_after(index: int, body_at: int) -> bool:
        if index >= len(seen) or seen[index].after_gap:
            return False
        text = seen[index].look.text
        if _TOC_TAIL.search(text):
            return True
        repeated = repeated_at(index)
        heading_like = index in chosen or seen[index].system is not None
        return heading_like and repeated is not None and repeated > body_at

    #: 목차 줄 → 본문에서 같은 글이 다시 나오는 곳(없으면 -1).
    toc_lines: dict[int, int] = {}
    for index, item in enumerate(seen):
        body_at = repeated_at(index)
        if _TOC_TAIL.search(item.look.text):
            toc_lines[index] = -1 if body_at is None else body_at
            continue
        if body_at is None or not (index in chosen or item.system is not None):
            continue
        follows_toc = index - 1 in toc_lines and not item.after_gap and body_at > toc_lines[index - 1]
        if follows_toc or toc_line_after(index + 1, body_at):
            toc_lines[index] = body_at
    # 쪽 번호 꼬리 없는 목차는 줄이 MIN_TOC_LINES 이상 이어진다. 두 줄 묶음은 되풀이되는 절 구조(분기별·연도별 아래 같은 □ 소제목)와 가를 수 없다.
    runs: list[list[int]] = []
    for line in sorted(toc_lines):
        if runs and line == runs[-1][-1] + 1:
            runs[-1].append(line)
        else:
            runs.append([line])
    return {
        line
        for run in runs
        if len(run) >= MIN_TOC_LINES or any(_TOC_TAIL.search(seen[i].look.text) for i in run)
        for line in run
    }


def _siblings(
    seen: Sequence[_Seen[TreeNode]], found: dict[int, HeadingSource], toc: set[int]
) -> dict[int, HeadingSource]:
    """고른 제목과 번호 체계·겉모양·자리(표 밖·제목 상자)가 같은 줄. 같은 단계의 형제는 모두 제목이거나 모두 아니다."""
    sibling_keys = {_sibling_key(seen[index]) for index in found if seen[index].system is not None}
    return {
        index: HeadingSource.NUMBER_MARKER
        for index, item in enumerate(seen)
        if index not in found
        and index not in toc
        and item.candidate_place
        and not item.bare_marker
        and item.system is not None
        and (item.system != "attachment" or item.box_marked or _names_attachment(item.look.text.strip()))
        and _sibling_key(item) in sibling_keys
        and not _excluded(item.look.text.strip(), item.system, item.in_title_box)
    }


def _sibling_key(item: _Seen[TreeNode]) -> tuple[str | None, float, bool, bool]:
    return item.system, item.look.size, item.look.bold, item.in_title_box


def _numbered_successors(
    seen: Sequence[_Seen[TreeNode]], found: dict[int, HeadingSource], toc: set[int], body_size: float
) -> dict[int, HeadingSource]:
    """고른 번호 제목 다음 번호를 단 같은 체계·같은 자리의 첫 줄. 크기·굵기가 달라도 형제다(「1. 분기별 동향」 16pt 뒤 「2. 연도별 동향」 15pt).

    본문 번호 목록과 가르려고 다음을 요구한다: 그 체계의 줄 가운데 제목 바로 다음 줄이다(사이에 같은 체계의 목록 줄이 없다),
    앞 제목과 사이에 본문이 있다, 바로 뒤 문단이 같은 체계의 줄이 아니다, 본문 크기 이상이다, 제외 규칙(문장 끝·길이 등)에 걸리지 않는다.
    """
    added: dict[int, HeadingSource] = {}
    #: (체계, 표 밖) → 그 체계의 마지막 제목 (위치, 차례 수). 그 뒤 같은 체계의 줄이 제목이 아니면 None이다.
    last: dict[tuple[str, bool], tuple[int, int] | None] = {}
    for index, item in enumerate(seen):
        if not _numbered(item.system) or item.system == "attachment" or not item.candidate_place or item.bare_marker:
            continue
        assert item.system is not None
        key = (item.system, item.top_level)
        if index in found:
            last[key] = None if item.ordinal is None else (index, item.ordinal)
            continue
        previous = last.get(key)
        last[key] = None
        if previous is None or item.ordinal != previous[1] + 1 or index in toc:
            continue
        following = seen[index + 1] if index + 1 < len(seen) else None
        if (
            item.look.size >= body_size
            and (item.after_gap or any(i not in found for i in range(previous[0] + 1, index)))
            and not (following is not None and not following.after_gap and following.system == item.system)
            and not _excluded(item.look.text.strip(), item.system, item.in_title_box)
        ):
            added[index] = HeadingSource.NUMBER_MARKER
            last[key] = (index, item.ordinal)
    return added


def _is_strong(item: _Seen[TreeNode], source: HeadingSource) -> bool:
    """강한 제목: 문단 스타일 이름, 차례 수가 있는 번호 체계, 뒷붙이 제목(참고문헌)으로 고른 줄. 기호 줄·겉모양만 큰 줄·번호 없는 상자 줄은 약한 제목이다."""
    return (
        source is HeadingSource.PARAGRAPH_STYLE
        or _numbered(item.system)
        or _BACK_MATTER.fullmatch(re.sub(r"\s+", "", item.look.text)) is not None
    )


def _document_title(seen: Sequence[_Seen[TreeNode]], found: dict[int, HeadingSource], body_size: float) -> int | None:
    """문서 첫 제목이 번호 없이 다음 제목보다 작지 않고, 앞에 표 밖 본문 크기 문단이 없고, 기관명·직함·지명 줄이 아니면 문서 제목이다.

    본문보다 작은 머리 줄(주관 부서·문서 번호)과 상자 안 글(머리 요약 상자)은 앞에 와도 된다. 본문 크기는 붙임 앞 부분에서도 구해 작은 쪽을 쓴다.
    """
    chosen = sorted(found)
    if not chosen or seen[chosen[0]].system is not None:
        return None
    first = chosen[0]
    if _issuer_line(seen[first].look.text):
        return None
    # 붙임(큰 글자 연설문 등)이 문서 전체의 최빈 크기를 정하면 앞쪽 보도자료 본문이 머리 줄로 보인다.
    attachment = next((i for i in chosen if i > first and seen[i].system == "attachment"), len(seen))
    front_size = _body_size(seen[:attachment])
    preface_size = body_size if front_size is None else min(body_size, front_size)
    if any(
        item.top_level
        and item.look.size >= preface_size
        and len(_LETTER.findall(item.look.text)) > _TITLE_PREFACE_LETTERS
        for item in seen[:first]
    ):
        return None
    if len(chosen) > 1 and seen[chosen[1]].look.size > seen[first].look.size:
        return None
    return first


def _issuer_line(text: str) -> bool:
    """기관명·직함·지명만으로 된 줄. 끝말은 마지막 어절에, 글자마다 띄운 줄(「법 무 부 장 관」)은 공백을 뗀 글에 맞춘다."""
    words = text.split()
    if not words:
        return False
    squeezed = "".join(words)
    # 공백을 뗀 글 전체에 맞추면 「…조속 심의 요청」의 「의요청」이 「…청」(기관 끝말)에 걸린다(H1에서 측정함).
    tail = squeezed if all(len(word) == 1 for word in words) else words[-1]
    return _ORGANIZATION.search(tail) is not None or _PLACE.fullmatch(squeezed) is not None


def _larger(upper: tuple[float, bool], lower: tuple[float, bool]) -> bool:
    return upper[0] > lower[0] or (upper[0] == lower[0] and upper[1] and not lower[1])


def _levels(
    seen: Sequence[_Seen[TreeNode]], chosen: Sequence[int], strong: Collection[int], forms: Collection[int] = ()
) -> dict[int, int]:
    """번호 체계가 처음 나타난 포함 관계로 등급을 매긴다. 크기는 번호 없는 제목의 자리와 같은 겉모양 묶기에만 쓴다.

    - 이미 열린 체계의 제목은 그 단계로 돌아간다(형제).
    - 붙임·별첨과 되풀이되는 서식 머리(forms)는 본문 번호 체계 아래로 들어가지 않고, 자기보다 큰 번호 없는 제목(문서 제목) 바로 아래에 선다.
    - 번호 없는 제목이나 처음 나온 체계가 열린 단계와 겉모양(크기·굵기)이 같고 둘 중 하나가 번호 없는 제목이면 그 단계의 형제다.
    - 처음 나온 체계는 열린 단계 아래에 붙되, 자기보다 크지 않은 번호 없는 단계는 닫는다. 번호 없는 제목은 자기보다 큰 단계 아래에 붙는다.
    - 본문 없이 바로 뒤따르는 다른 체계의 제목은 앞 제목의 자식이다.
    - 붙임 뒤에서 그 앞에 열린 본문 번호가 다음 번호로 이어지면 그 붙임은 본문 안 참고 상자다. 본문 번호를 닫지 않는다.
    - 강한 제목(strong)은 약한 제목 아래로 들어가지 않는다. 놓기 전에 맨 위의 약한 단계를 닫는다.
    """
    stack: list[_Rank] = []
    levels: dict[int, int] = {}
    inline = _inline_attachments(seen, chosen)
    chosen_set = set(chosen)
    previous: int | None = None
    for index in chosen:
        item = seen[index]
        look = (item.look.size, item.look.bold)
        key = item.system or f"look:{look[0]}:{look[1]}"
        numbered = item.system is not None
        squeezed = re.sub(r"\s+", "", item.look.text)
        attachment = (
            (item.system == "attachment" and index not in inline)
            or _BACK_MATTER.fullmatch(squeezed) is not None
            or index in forms
        )
        front = _FRONT_MATTER.fullmatch(squeezed) is not None
        weak = index not in strong
        if not weak:
            while stack and stack[-1].weak:
                stack.pop()
        at = _open_rank(stack, key, item.ordinal)
        # 본문 없이 바로 뒤따르는 다른 체계의 제목은 앞 제목의 형제일 수 없다(형제라면 앞 절이 빈다). 자식으로 붙인다.
        # 같은 체계라도 「1」로 다시 시작하면(「1 | 관련 Q&A」 바로 뒤 「1 | 공통사항」) 하위 단계다.
        restarted = at is not None and at == len(stack) - 1 and item.ordinal == 1
        # 본문 안 참고 상자는 지금 단계의 자식이다. 크기가 커도 본문 단계를 닫지 않는다.
        glued = (index in inline and at is None and bool(stack)) or (
            (at is None or restarted)
            and previous is not None
            and stack
            and not attachment
            and look[0] < stack[-1].look[0] + LARGER_BY
            and not _has_body(seen, previous, index, chosen_set)
        )
        if glued:
            stack.append(_Rank({key}, look, numbered, attachment, front))
            depth = len(stack) - 1
        else:
            depth = _placed(stack, key, look, numbered, attachment, front, at)
        levels[index] = min(depth + 1, MAX_LEVEL)
        stack[depth].last = item.ordinal
        stack[depth].weak = weak
        previous = index
    return levels


def _inline_attachments(seen: Sequence[_Seen[TreeNode]], chosen: Sequence[int]) -> set[int]:
    """뒤에서 그 앞에 열린 번호 체계가 바로 다음 번호로 이어지는 붙임(「제1절」 … 「<참고>」 … 「제2절」)."""
    inline: set[int] = set()
    last: dict[str, int] = {}
    #: (붙임, 붙임 앞의 체계별 마지막 번호, 붙임 뒤에 이미 나온 체계)
    pending: list[tuple[int, dict[str, int], set[str]]] = []
    for index in chosen:
        item = seen[index]
        if item.system == "attachment":
            pending.append((index, dict(last), set()))
            continue
        if item.system is None or item.ordinal is None:
            continue
        for attachment, before, touched in pending:
            if item.system not in touched and before.get(item.system) == item.ordinal - 1:
                inline.add(attachment)
            touched.add(item.system)
        last[item.system] = item.ordinal
    return inline


def _open_rank(stack: list[_Rank], key: str, ordinal: int | None) -> int | None:
    """체계가 열린 단계의 깊이. 같은 체계 단계가 여럿이면 앞 번호를 잇는 단계, 없으면 가장 깊은 단계."""
    depths = [depth for depth in range(len(stack) - 1, -1, -1) if key in stack[depth].keys]
    following = next((depth for depth in depths if ordinal is not None and stack[depth].last == ordinal - 1), None)
    return following if following is not None else depths[0] if depths else None


def _placed(
    stack: list[_Rank],
    key: str,
    look: tuple[float, bool],
    numbered: bool,
    attachment: bool,
    front: bool,
    at: int | None,
) -> int:
    """제목 하나를 등급 차례(stack)에 놓고 그 깊이(0부터)를 돌려준다. stack을 고친다."""
    if at is None:
        at = next(
            (
                depth
                for depth in range(len(stack) - 1, -1, -1)
                if stack[depth].look == look and not (numbered and stack[depth].numbered)
            ),
            None,
        )
        if at is not None and attachment != stack[at].attachment:
            at = None
        if at is not None:
            stack[at].keys.add(key)
    if at is not None:
        del stack[at + 1 :]
        # 크기 비교는 그 단계의 가장 최근 제목으로 한다(장 표지 40pt 「Ⅲ」 뒤 20pt 주제 상자는 Ⅲ의 자식이다).
        stack[at].look = look
        return at
    if attachment:
        while stack and (stack[-1].numbered or not _larger(stack[-1].look, look)):
            stack.pop()
    elif numbered:
        # 처음 나온 체계가 열린 단계보다 1pt 이상 크면 그 단계의 자식이 아니다. 앞붙이 제목도 닫는다.
        while stack and (
            stack[-1].front
            or look[0] >= stack[-1].look[0] + LARGER_BY
            or (not stack[-1].numbered and not _larger(stack[-1].look, look))
        ):
            stack.pop()
    else:
        while stack and not _larger(stack[-1].look, look):
            stack.pop()
    stack.append(_Rank({key}, look, numbered, attachment, front))
    return len(stack) - 1


def _empty_headings(seen: Sequence[_Seen[TreeNode]], levels: dict[int, int]) -> list[int]:
    """본문 없이 형제나 윗단계 제목이 바로 이어지는 제목. 절이 비었으므로 목록·표지 줄로 보고 뺀다.

    본문 없이 이어진 같은 단계·같은 체계의 줄 묶음(목록, 표지의 여러 줄)은 마지막 줄도 함께 뺀다. 그대로 두면 뒤 본문 전체의 조상이 된다.
    묶음 바로 뒤에 표·그림이 몰려 오면(표를 다음 제목 문단에 고정한 문서) 표마다 어느 제목의 것인지 모른다.
    그 표들이 앞 형제 절로 번지지 않게 같은 부모 아래 앞 형제까지 함께 빼서 경로를 부모 제목에서 끊는다.
    큰 표·그림이 사이에 있으면(「4. 연구분담표」 다음 표, 그다음 「5. …」) 본문이 있는 것으로 본다.
    """
    chosen = sorted(levels)
    empty: set[int] = set()
    if len(chosen) >= 2 and _is_subtitle(seen, chosen[0], chosen[1], levels):
        empty.add(chosen[1])
    for at, (index, following) in enumerate(pairwise(chosen)):
        if levels[following] > levels[index] or _has_body(seen, index, following, levels):
            continue
        empty.add(index)
        last = _run_end(seen, chosen, levels, at)
        if last == at:
            continue
        after = chosen[last] + 1
        empty.update(chosen[at : last + 1])
        if after < len(seen) and seen[after].after_gap:
            empty.update(_earlier_siblings(seen, chosen, levels, at))
    return sorted(empty)


def _run_end(seen: Sequence[_Seen[TreeNode]], chosen: Sequence[int], levels: dict[int, int], at: int) -> int:
    """chosen[at]부터 본문 없이 이어진 같은 단계·같은 체계 제목 묶음의 마지막 위치(chosen 안)."""
    last = at
    while (
        last + 1 < len(chosen)
        and levels[chosen[last + 1]] == levels[chosen[at]]
        and seen[chosen[last + 1]].system == seen[chosen[at]].system
        and not _has_body(seen, chosen[last], chosen[last + 1], levels)
    ):
        last += 1
    return last


def _earlier_siblings(
    seen: Sequence[_Seen[TreeNode]], chosen: Sequence[int], levels: dict[int, int], at: int
) -> list[int]:
    """chosen[at]과 같은 부모 아래에서 앞선 같은 단계·같은 체계 제목."""
    level, system = levels[chosen[at]], seen[chosen[at]].system
    found: list[int] = []
    for index in reversed(chosen[:at]):
        if levels[index] < level:
            break
        if levels[index] == level and seen[index].system == system:
            found.append(index)
    return found


def _unconfirmed_weak(
    seen: Sequence[_Seen[TreeNode]], levels: dict[int, int], strong: Collection[int], trailing_gap: bool
) -> set[int]:
    """약한 제목 가운데 같은 표지·같은 자리·같은 단계에서 아래에 본문이나 표가 있는 제목이 둘 이상 되풀이되지 않는 것.

    한 번만 나오는 기호 줄·강조 줄은 제목인지 확신할 수 없다. 발행 기관 줄처럼 아래에 본문이 없는 줄도 여기서 빠진다.
    번호 없는 약한 제목은 같은 겉모양·같은 자리·같은 단계의 강한 제목도 되풀이로 센다(글에 번호가 없는 자동 번호 문단과 「2. …」).
    """
    chosen = sorted(levels)
    #: (표지, 표 밖, 단계) → 아래에 본문이 있는 제목 수와 약한 제목 목록
    filled_count: Counter[tuple[object, ...]] = Counter()
    weak: list[tuple[int, tuple[object, ...], bool]] = []
    for at, index in enumerate(chosen):
        item = seen[index]
        # 절의 끝은 같거나 윗단계인 다음 제목이다. 첫 자식이 소제목이어도 그 아래 본문은 이 제목의 본문이다.
        stop = next((later for later in chosen[at + 1 :] if levels[later] <= levels[index]), len(seen))
        filled = _holds_body(seen, index, stop, levels) or (stop == len(seen) and trailing_gap)
        look = ((item.look.size, item.look.bold), item.top_level, levels[index])
        if index in strong:
            filled_count[look] += filled
            continue
        group = (item.system, item.top_level, levels[index]) if item.system else look
        filled_count[group] += filled
        weak.append((index, group, filled))
    return {index for index, group, filled in weak if not filled or filled_count[group] < 2}


def _holds_body(seen: Sequence[_Seen[TreeNode]], start: int, stop: int, levels: Collection[int]) -> bool:
    """start 제목 뒤 stop 앞까지 제목도 날짜뿐인 줄도 아닌 본문 문단이나 표·그림이 있다."""
    if stop < len(seen) and (seen[stop].after_gap or seen[stop].after_text):
        return True
    return any(
        seen[index].after_gap
        or seen[index].after_text
        or (index not in levels and not _DATE_ONLY.fullmatch(seen[index].look.text.strip()))
        for index in range(start + 1, stop)
    )


def _is_subtitle(seen: Sequence[_Seen[TreeNode]], title: int, following: int, levels: dict[int, int]) -> bool:
    """문서 첫 제목 바로 뒤에 본문 없이 오는 번호 없는 더 깊은 제목(보도자료 부제). 부제는 뒤 절들의 조상이 아니다."""
    return (
        seen[title].system is None
        and seen[following].system is None
        and levels[following] > levels[title]
        and not _has_body(seen, title, following, levels)
    )


def _has_body(seen: Sequence[_Seen[TreeNode]], start: int, stop: int, levels: Collection[int]) -> bool:
    if seen[stop].after_gap or seen[stop].after_text:
        return True
    return any(
        index not in levels or seen[index].after_gap or seen[index].after_text for index in range(start + 1, stop)
    )
