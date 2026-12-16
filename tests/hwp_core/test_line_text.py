"""문단 본문 줄(TextLine.end 있는 줄)을 end·breaks대로 이으면 문단 글이 되는지(줄바꿈 자리 공백·강제 줄바꿈).

REA_HWP_LINE_TEXT_DOCS에 HWP 경로를 os.pathsep으로 나눠 적으면 그 문서도 함께 검사한다(코퍼스 밖 표본용).
"""

from __future__ import annotations

import collections
import os
from pathlib import Path

import pytest
from corpus_paths import CORPUS_ROOT, USER_CORPUS_ROOT

from docengine.engines.hwp.binary import HwpDocument
from docengine.engines.hwp_layout import paragraph_pages, render_pages
from docengine.engines.hwp_layout.layout import _LineTail
from docengine.engines.hwp_layout.scene import TextLine
from docengine.engines.hwp_layout.symbols import plain_text

REGULATORY = CORPUS_ROOT / "oss/rhwp/86712_regulatory_analysis.hwp"
# 문단 0:5010은 첫 저장 줄이 앞 공백 하나뿐이다(좁은 칸).
KOREAN_INSTITUTE = CORPUS_ROOT / "oss/rhwp/2022년 국립국어원 업무계획.hwp"
DOCUMENTS = [
    USER_CORPUS_ROOT / "user-parsing-test.hwp",
    USER_CORPUS_ROOT / "user-report-sensitive.hwp",
    USER_CORPUS_ROOT / "user-report-title.hwp",
    REGULATORY,
    KOREAN_INSTITUTE,
]
EXTRA_DOCUMENTS = [Path(path) for path in os.environ.get("REA_HWP_LINE_TEXT_DOCS", "").split(os.pathsep) if path]


@pytest.fixture(scope="module")
def rendered():
    # 같은 문서를 시험마다 다시 그리지 않고, 모듈이 끝나면 렌더 결과를 놓는다.
    cache: dict = {}

    def render(path: Path):
        if path not in cache:
            document = HwpDocument.open(path)
            cache[path] = (document, render_pages(document))
        return cache[path]

    return render


def _joined_paragraphs(pages) -> dict[str, str]:
    # 덧말·생성 글 줄(end None)은 같은 문단 id를 달아도 본문 줄이 아니라 잇지 않는다.
    joined: dict[str, str] = {}
    for page in pages:
        for line in page.text_lines:
            if line.paragraph is not None and line.end is not None:
                joined[line.paragraph] = joined.get(line.paragraph, "") + line.text + "\n" * line.breaks
    # Paragraph.text는 복사용 글 규칙(plain_text)으로 묶음 빈칸 등을 바꾸므로 이은 줄 글도 같은 규칙으로 비교한다.
    return {located: plain_text(text) for located, text in joined.items()}


def _expected_text(document: HwpDocument, located: str) -> str:
    section, index = (int(part) for part in located.split(":"))
    text = document.paragraph(section, index).text.replace("\r", "")
    # 강제 줄바꿈 앞과 문단 끝은 끝 공백을 자르고, 첫 글 앞 줄바꿈은 싣지 않는다(TextLine.breaks).
    return "\n".join(part.rstrip() for part in text.split("\n")).lstrip("\n")


def _without_spaces(text: str) -> str:
    return "".join(char for char in text if not char.isspace())


def _is_subsequence(short: str, long: str) -> bool:
    rest = iter(long)
    return all(char in rest for char in short)


def _compare_joined_lines(rendered, path: Path) -> collections.Counter:
    document, pages = rendered(path)
    outcome: collections.Counter = collections.Counter()
    for located, joined in _joined_paragraphs(pages).items():
        expected = _expected_text(document, located)
        if _without_spaces(joined) == _without_spaces(expected):
            # 공백류만 다를 수 있는 문단은 공백까지 원문과 같아야 한다.
            assert joined == expected, located
            outcome["compared"] += 1
        elif _is_subsequence(_without_spaces(expected), _without_spaces(joined)):
            # 머리 번호·수식 스크립트·캡션 번호처럼 원문에 없는 생성 글이 더 든 문단은 비교에서 뺀다.
            outcome["generated-text"] += 1
        else:
            outcome["other"] += 1
    return outcome


@pytest.mark.parametrize("path", DOCUMENTS + EXTRA_DOCUMENTS, ids=str)
def test_joined_line_text_keeps_spaces_at_line_breaks(rendered, path):
    if path in EXTRA_DOCUMENTS and not path.exists():
        pytest.skip(f"REA_HWP_LINE_TEXT_DOCS의 파일이 없음: {path}")
    outcome = _compare_joined_lines(rendered, path)
    assert outcome["compared"], outcome
    assert not outcome["other"], outcome


@pytest.mark.parametrize("path", DOCUMENTS, ids=str)
def test_every_line_paragraph_is_a_paragraph_pages_key(rendered, path):
    _, pages = rendered(path)
    located = {line.paragraph for page in pages for line in page.text_lines if line.paragraph is not None}
    assert located <= paragraph_pages(pages).keys()


def test_line_wrapped_at_space_keeps_space_at_line_end(rendered):
    # user-parsing-test 0:404는 「진행단계 」 뒤 공백에서 나뉘어, 공백이 윗줄 끝 글자(그린 글리프 없음)로 남는다.
    _, pages = rendered(USER_CORPUS_ROOT / "user-parsing-test.hwp")
    lines = [line for page in pages for line in page.text_lines if line.paragraph == "0:404"]
    assert [line.text for line in lines] == ["보통 진행단계 ", "표현시 사용"]
    assert lines[0].glyphs[-1] is None
    assert len(lines[0].char_x) == len(lines[0].text)


def test_space_only_wrapped_line_joins_next_line_head(rendered):
    # 국립국어원 0:5010의 첫 저장 줄은 앞 공백 하나뿐이다. 그 공백은 글줄을 따로 내지 않고 다음 글줄 머리에 붙는다.
    _, pages = rendered(KOREAN_INSTITUTE)
    lines = [line for page in pages for line in page.text_lines if line.paragraph == "0:5010"]
    assert lines[0].text == " 한국어교육 "
    assert "".join(line.text for line in lines) == " 한국어교육 내실화 및 교원 전문화"
    assert [line.end for line in lines] == ["wrap"] * (len(lines) - 1) + ["paragraph"]


def test_forced_break_line_records_break(rendered):
    # user-parsing-test 문단 0:166 「셀내부\n글상자」: 강제 줄바꿈 줄은 end "break"이고 이으면 줄바꿈이 남는다.
    _, pages = rendered(USER_CORPUS_ROOT / "user-parsing-test.hwp")
    lines = [line for page in pages for line in page.text_lines if line.paragraph == "0:166"]
    assert [(line.text, line.end, line.breaks) for line in lines] == [
        ("셀내부", "break", 1),
        ("글상자", "paragraph", 0),
    ]


def test_line_followed_by_break_only_line_records_break(rendered):
    # 편람 0:530: 「을, 」 뒤 「\n」만 든 저장 줄이 따로 있다. 앞 줄이 강제 줄바꿈 줄이 되어 끝 공백을 자른다.
    _, pages = rendered(CORPUS_ROOT / "oss/rhwp/2025 행정업무운영 편람(최종).hwp")
    lines = [line for page in pages for line in page.text_lines if line.paragraph == "0:530"]
    assert [(line.text, line.end, line.breaks) for line in lines] == [
        ("본 편람에서 ‘영’은 ｢행정업무의 운영 및 혁신에 관한 규정｣을,", "break", 1),
        ("‘규칙’은 ｢행정업무의 운영 및 혁신에 관한 규정 시행규칙｣을 ", "wrap", 0),
        ("의미함", "paragraph", 0),
    ]


def test_wrapped_line_followed_only_by_spaces_drops_trailing_spaces(rendered):
    # hwpx_sample2 0:2087은 「000262」 뒤 공백만 두 줄에 걸쳐 문단 끝까지 이어져, 첫 줄 끝 공백도 자른다.
    _, pages = rendered(CORPUS_ROOT / "oss/rhwp/hwpx_sample2.hwp")
    texts = [line.text for page in pages for line in page.text_lines if line.paragraph == "0:2087"]
    assert texts == ["[청약신청주택] 주택명 : 부도임대(경주금장로얄) , 관리번호 : 2026 - 000262"]


def test_line_followed_by_generated_text_only_is_wrap(rendered):
    # task2070 178쪽 머리말 0:71393은 「…품목집중도    」 다음 줄에 쪽 번호 자동 번호 「167」만 있어도 이어지는 줄이다.
    _, pages = rendered(CORPUS_ROOT / "oss/rhwp/task2070__1130000-201900011_D0150004-1-002_2017년기준 시장구조조사.hwp")
    lines = [line for line in pages[177].text_lines if line.paragraph == "0:71393"]
    assert [(line.text, line.end) for line in lines] == [
        ("\t부록 – 2016년도 광업 및 제조업 품목집중도    ", "wrap"),
        ("167", "paragraph"),
    ]


def test_footnote_split_across_pages_keeps_wrap_on_previous_page(rendered):
    # task1725 각주 0:11971은 108쪽 「…"팽창식 」에서 109쪽으로 넘어간다. 쪽마다 새로 만든 문단 보기여도 앞 줄을 고친다.
    _, pages = rendered(CORPUS_ROOT / "oss/rhwp/task1725__text_footnote_tail_overpagination.hwp")
    lines = [(page.number, line) for page in pages for line in page.text_lines if line.paragraph == "0:11971"]
    assert [(number, line.text[-5:], line.end) for number, line in lines] == [
        (108, '"팽창식 ', "wrap"),
        (109, "조할 것.", "paragraph"),
    ]


def test_paragraph_last_line_drops_trailing_spaces(rendered):
    # 86712 문단 0:129 원문 「이름 」: 한 줄짜리 문단의 마지막 줄이라 끝 공백을 자른다.
    _, pages = rendered(REGULATORY)
    assert [line.text for page in pages for line in page.text_lines if line.paragraph == "0:129"] == ["이름"]


def _tail_line(text: str, tail: _LineTail, breaks: int = 0) -> TextLine:
    # draw_line처럼 글자마다 (x, 글리프 없음)을 붙여 끝 공백을 자른 글줄을 내고 tail에 적는다.
    full, marks = tail.take(text, [(float(k), None) for k in range(len(text))], 0.0)
    line = TextLine(full.rstrip(), 0, 0, float(len(full)), 1, "0:1", [x for x, _ in marks[: len(full.rstrip())]])
    tail.record(line, full, marks, breaks)
    return line


def test_tail_turns_previous_line_into_wrap_when_next_line_has_text():
    tail = _LineTail([], frozenset())
    first = _tail_line("보통 진행단계 ", tail)
    assert (first.text, first.end) == ("보통 진행단계", "paragraph")
    second = _tail_line("표현시 사용", tail)
    assert (first.text, first.end, len(first.char_x)) == ("보통 진행단계 ", "wrap", 8)
    assert (second.text, second.end) == ("표현시 사용", "paragraph")


def test_tail_moves_space_only_line_to_previous_line_end_or_next_line_head():
    # 공백뿐인 줄은 글줄을 내지 않고, 앞 글줄 끝 공백에 붙거나(앞 줄이 있으면) 다음 글줄 머리에 붙는다.
    tail = _LineTail([], frozenset())
    tail.hold_blank(" ", 0)
    head = _tail_line("한국어교육 ", tail)
    assert head.text == " 한국어교육"
    tail.hold_blank("  ", 0)
    _tail_line("내실화", tail)
    assert (head.text, head.end) == (" 한국어교육   ", "wrap")


def test_tail_gives_break_of_line_without_text_to_previous_line():
    # 편람 0:530처럼 「\n」만 든 줄은 글줄 없이 앞 줄을 강제 줄바꿈으로 고치고, 그 앞 공백은 다음 줄에 붙이지 않는다.
    tail = _LineTail([], frozenset())
    first = _tail_line("을, ", tail)
    tail.hold_blank(" ", 1)
    second = _tail_line("‘규칙’", tail)
    assert (first.text, first.end, first.breaks) == ("을,", "break", 1)
    assert second.text == "‘규칙’"


def test_tail_leaves_last_line_as_paragraph_end_without_trailing_spaces():
    tail = _LineTail([], frozenset())
    last = _tail_line("000262   ", tail)
    tail.hold_blank("   ", 0)
    assert (last.text, last.end) == ("000262", "paragraph")
