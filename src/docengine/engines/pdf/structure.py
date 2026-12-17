"""글줄의 위치와 글자 크기만으로 읽는 차례·문단·제목을 정한다(REQ-ENG-022·023의 규칙 부분).

문턱은 opendataloader-bench 200건에서 측정한 값이며 한국어 문서로는 측정하지 못했다.
"""

from __future__ import annotations

import itertools
import re
import statistics
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from docengine.model import Box, Element, HeadingInfo, HeadingSource, Kind, Method

#: XY-cut 문턱(글자 크기 배수): 위아래를 먼저 나누는 틈, 단을 나누는 틈, 줄을 나누는 틈. 측정함.
_BLOCK_GAP_RATIO = 1.0
#: 측정함: ODL 200건에서 1.0이면 글자 크기보다 좁은 단 사이 틈을 못 나눠 두 단을 한 줄씩 번갈아 읽었다. 0.6·0.4는 NID가 떨어지는 문서가 늘었다.
_COLUMN_GAP_RATIO = 0.8
_LINE_GAP_RATIO = 0.1
#: 본문 단으로 보는 조건: 줄 수가 (가로 틈으로 나뉜 덩어리 수 × 단 수)의 이 배수 이상이고, 가장 넓은 단이 가장 좁은 단의 이 배수 안이다.
#: 측정함: ODL 200건에서 가로 틈이 단에 걸쳐 맞은 본문 쪽(013·041·042·043·163)은 덩어리·단마다 평균 5.5줄 이상이고 단 폭 비가 1.2 안이었다. 표처럼 읽는 쪽(200)은 3줄 이하였다. 검증 안 됨: 폭 비 1.5는 다른 값과 비교하지 않았다.
_TEXT_COLUMN_LINES_PER_BLOCK = 4.0
_TEXT_COLUMN_WIDTH_RATIO = 1.5
#: 단 맨 아래 줄들이 바로 위 줄의 이 배수 이하 크기로 두 줄 이상 이어지면 각주다. 쪽 전체 크기와 비교하지 않는다(각주가 본문보다 많은 쪽이 있다).
#: 측정함: ODL 200건의 두 단 각주(008·009·011)는 본문의 0.80~0.84배였다. 검증 안 됨: 0.9는 다른 값과 비교하지 않았다.
_SMALL_PRINT_RATIO = 0.9
#: 각주로 떼는 단 끝 작은 글의 최소 줄 수. 측정함: ODL 200건에서 다른 조건을 채운 단 끝 작은 글은 한 줄인 곳이 19곳, 두 줄 이상인 곳이 17곳(008·009·011 등)이었다.
#: 검증 안 됨: 1로 낮춘 값과 ODL 점수를 비교하지 않았다.
_MIN_SMALL_PRINT_LINES = 2
#: 각주 바로 위에 같은 크기로 이어져야 하는 본문 줄 수. 측정함: ODL 200건에서 큰 숫자 아래 이름표(043), 두 줄 제목 아래 설명(183·184)이 각주로 잡히지 않는 가장 작은 값이다.
_MIN_BODY_LINES_ABOVE_SMALL_PRINT = 3
#: 각주 안에서 같은 크기로 치는 배수. 검증 안 됨: 반올림 차이만 넘기려는 값이다.
_SAME_SMALL_PRINT_RATIO = 1.05
#: 세로로 낮은 쪽 높이의 이 비율 넘게 겹치면 같은 줄의 조각이다. 검증 안 됨: 위 첨자 각주 번호(ODL 156은 62%)가 본문 줄과 묶이고 이웃 줄(겹침 20% 안팎)은 안 묶이는 값으로 골랐다.
_SAME_LINE_OVERLAP = 0.5
#: 높이가 이 비율보다 더 차이 나면 같은 줄의 조각이 아니다. 측정함: 여러 줄에 걸친 장식 큰 글자(ODL 007·079·080)를 옆 줄들과 묶으면 줄 차례가 뒤섞였다. 위 첨자는 본문의 0.59배(156), 두 줄 높이 큰 글자는 0.45배 아래다.
_SAME_LINE_HEIGHT_RATIO = 0.5
#: 문단 묶기: 글자 크기 차이(pt)와 기준선 거리(글자 크기 배수)의 상한. 측정함.
_SAME_SIZE_PT = 0.6
_PARAGRAPH_LEADING_RATIO = 1.6
#: 쪽 글줄 크기 중앙값의 이 배수 이상인 줄은 표제용 큰 글씨다. 크기가 달라도 붙어 있으면 한 표제로 묶는다.
#: 측정함: ODL 200건에서 두 크기로 쓴 표제(035·080·163)의 작은 쪽은 1.58~2.4배, 묶으면 안 되는 표제 위 꼬리표(103)는 1.40배였다.
_DISPLAY_SIZE_RATIO = 1.5
#: 세로로 작은 쪽 크기의 이 비율 넘게 겹친 두 줄은 겹쳐 그린 것이라 한 표제로 묶지 않는다. 묶으면 두 줄의 겹침이 한 글줄 안의 일이 되어 쪽 깨짐 신호의 겹침 비율에서 빠진다.
#: 측정함: ODL 200건에서 두 크기 표제로 이은 줄 쌍의 겹침은 0.014배(163)가 가장 컸고, 오피스 조판 PDF에서 겹쳐 그려진 두 줄은 1.05~1.15배였다. 검증 안 됨: 0.1은 그 사이에서 골랐다.
_MAX_STACKED_LINE_OVERLAP = 0.1
#: 제목: 본문보다 이 배수 넘게 크고 이 글자 수보다 짧으면 제목이다. 측정함.
_HEADING_SIZE_RATIO = 1.08
_HEADING_MAX_CHARS = 160
_BOLD_HEADING_MAX_CHARS = 100
_HEADING_MIN_CHARS = 2
#: 본문과 같은 크기로 치는 차이(pt). 측정함: ODL 103은 같은 글꼴 크기가 11.288·11.293으로 적혀 있었고, 0.6pt로 넓히면 ODL 200건에서 틀린 제목만 6개 늘었다.
_BODY_SIZE_ROUNDING_PT = 0.05
#: 측정함: ODL 200건에서 굵은 글 3줄 이상 묶음과 그림·표 설명이 잘못 잡힌 제목의 큰 몫이었다.
_MIN_EMPHASIZED_BLOCK = 3
_CAPTION = re.compile(
    r"\s*(?:figure|fig\.?|table|chart|diagram|그림|표|사진|도표|차트)\s*[\dIVX〈<\[(:]", re.IGNORECASE
)
#: 장·부 번호만 있는 줄은 본문 크기·보통 굵기여도 제목이다. 측정함: ODL 200건에서 이 꼴 6줄 중 본문 크기로 놓친 정답이 2줄(151·153)이었다. 영어 단어만 본다.
_CHAPTER_LABEL = re.compile(r"\s*(?:chapter|part)\s+(?:\d{1,3}|[ivxlc]+)\.?\s*", re.IGNORECASE)
#: 설명 줄 바로 아래 이어지는 줄로 보는 틈(설명 줄 높이 배수). 측정함: ODL 070·130의 이어진 줄은 0.3~0.5배였고, 이 값에서 ODL 맞은 제목은 줄지 않았다.
_CAPTION_LINE_GAP_RATIO = 0.6
#: 제목 앞에 따로 떨어져도 줄 조각으로 보지 않는 절 번호(「2.2.」「Ⅳ.」「3)」).
_LINE_MARKER = re.compile(r"[0-9IVXivxⅠ-Ⅻ]{1,4}(?:\.[0-9]{1,3}){0,2}[.)]?")
#: 측정함: ODL 200건에서 소문자로 시작하는 글은 문장 조각이었다. 문장 부호로 끝나는 글까지 빼면 MHS가 0.74에서 0.68로 떨어져 넣지 않았다.
_LOWERCASE_START = re.compile(r"\s*[a-z]")
#: 측정함: ODL 200건에서 점선 목차, 문장 부호로 시작하는 조각, 수치 위주 글이 잘못 잡혔다. 재현은 줄지 않았다.
_DOT_LEADER = re.compile(r"\.{4,}|…{2,}|(?:\. ){3,}")
#: 각주 표지(* † ‡)로 시작하는 글은 각주·메모다. 측정함: ODL 200건에서 이렇게 시작하는 문단 11개 중 정답 제목은 0개였다.
_LEADING_PUNCTUATION = re.compile(r"\s*[,.;:)\]}*†‡]")
#: 점 하나나 둘로 이은 목차 줄 끝의 쪽 번호. 측정함: ODL 200건.
_SHORT_LEADER_PAGE_NUMBER = re.compile(r"(?:\s\.|\.\.)\s*\d{1,4}\s*$")
#: 같은 높이로 치는 차이(pt). 측정함: 나란한 글을 빼면 ODL 제목 오탐 30건이 줄고 맞은 제목 6건을 잃어 F1이 오른다. 3개 이상일 때만 빼면 F1이 낮았다.
_SAME_ROW_PT = 3.0
#: 쪽 머리말로 보는 맨 위 행의 윗변 상한(pt). 측정함: ODL에서 머리말 행은 42pt 안, ODL 밖 한국어 PDF에서 제목을 잘못 뺀 행은 71pt 아래였다.
_RUNNING_HEADER_MAX_TOP_PT = 54.0
_MAX_HEADING_LEVEL = 6
#: 표 밖 글이 표 안 글의 이 비율보다 적으면 표 칸 글도 본문 크기 계산에 넣는다.
#: 측정함: 표가 곧 본문인 ODL 문서(047·088·089·090·182)는 0.075~0.093이었고, 칸 글을 넣으면 본문 줄 20여 개가 제목이 되는 ODL 밖 보도자료는 0.22~0.29였다. 검증 안 됨: 0.1은 그 사이에서 골랐다.
_MIN_TEXT_OUTSIDE_TABLES = 0.1
#: 본문 글꼴 그대로이고 굵지 않으며 번호·글머리 기호로 시작하지 않는 글은 본문보다 이 배수 넘게 커야 제목이다.
#: 측정함: ODL 200건에서 그런 글이 1.08~1.15배인 제목 5개가 모두 틀렸고(큰 글씨 본문, 저자 소속, 제목 아래 설명) 맞은 제목은 1.19배부터였다.
#: 글꼴이 본문과 다르거나 번호·글머리 기호로 시작하는 글은 예전처럼 1.08배부터다. ODL 밖 한국어 PDF 940건에서 이 두 조건 없이는 「47) …」 「다. …」 같은 항목 제목 400여 개가 빠졌다.
_PLAIN_HEADING_SIZE_RATIO = 1.15
#: 항목 제목 앞의 번호와 글머리 기호(「3)」「다.」「(2)」「Ⅱ.」「①」「제2조」「□」「•」).
_ITEM_MARKER = re.compile(
    r"\s*(?:\(?\d{1,3}[.)]|\(?[가-힣A-Za-z][.)]|[IVXivx]{1,4}[.)]|[Ⅰ-Ⅻⅰ-ⅻ①-⑳㉮-㉻]|제\s*\d+\s*[장절조항관]|[□■○●◦•▪◆◇▶▷☐※ㅇ❍▣\-])"
)
#: 굵지 않은 긴 글은 본문보다 이 배수 넘게 커야 제목이다. 측정함: ODL 200건에서 80자 넘는 굵지 않은 제목은 1.37배 이하 4개가 모두 틀렸고 맞은 1개는 2.44배였다. ODL 밖 한국어 PDF 940건에서 이 조건이 뺀 109개는 본문 문장이었다(표본). 검증 안 됨: 1.5는 그 사이에서 골랐다.
_PLAIN_SENTENCE_MIN_CHARS = 80
_PLAIN_SENTENCE_SIZE_RATIO = 1.5
#: 나란한 후보를 같은 꼴로 묶는 크기 비. 표 머리글과 저자 줄은 크기가 같고, 크기가 크게 다른 글이 같은 높이에 놓인 것은 우연이다. 검증 안 됨: ODL 163의 두 글은 3.3배였고 다른 값과 비교하지 않았다.
_SAME_ROW_STYLE_SIZE_RATIO = 1.2
#: 나란한 단 제목으로 보는 한 행의 후보 수와 본문 대비 크기. 측정함: ODL 200건에서 나란한 정답 제목은 세 개까지(181·183)이고 1.18배부터였다. 네 개인 행은 표 머리글이었다(200).
_MAX_COLUMN_HEADINGS = 3
_COLUMN_HEADING_SIZE_RATIO = 1.15
#: 단 제목 아래 글이 이어진다고 보는 틈(제목 줄 높이 배수). 측정함: ODL 200건의 나란한 정답 제목은 아래 글까지 0.4~1.7배였다. 검증 안 됨: 3은 넉넉히 잡았다.
_COLUMN_CONTENT_GAP_RATIO = 3.0
#: 단 제목 아래 글과 같은 높이의 쉼표 글을 찾을 때 보는 상자 수의 상한. 한 쪽에 줄이 수만 개여도 후보마다 이만큼만 본다.
#: 측정함: ODL 200건에서 답이 정해질 때까지 본 상자는 6개, 같은 높이 오른쪽의 쉼표 글은 4개가 가장 많았고 상한이 답을 바꾼 곳은 없다. 검증 안 됨: 64는 넉넉히 잡았다.
_MAX_BOXES_SCANNED_BELOW = 64
#: 한 쪽에 같은 크기·굵기의 큰 후보가 이만큼 있으면 도표·양식의 이름표다. 측정함: ODL 200건에서 맞은 제목은 한 쪽에 같은 크기 6개까지(103)였고 표 행 이름표는 16개(200)였다. 검증 안 됨: 10은 그 사이에서 골랐다.
_MIN_LABEL_CROWD = 10
#: 쪽 맨 위 꼬리표로 보는 조건: 바로 아래 제목이 이 배수 이상 크고, 틈이 꼬리표 높이의 이 배수 안이다. 측정함: ODL 200건의 꼬리표 6개(103·182·183·184·199·200)는 제목이 1.36~2.68배, 틈이 0.4~1.4배였다.
_KICKER_TITLE_SIZE_RATIO = 1.3
_KICKER_GAP_RATIO = 1.5
#: 장·부 번호 줄(「Chapter 4」「제2장」)은 표제 위에 작게 놓여도 제목이다.
_DIVISION_LABEL = re.compile(
    r"\s*(?:(?:chapter|part|section|unit|lesson|module|appendix|book|volume)\s+\S{1,6}|제\s*\d{1,3}\s*[장절편부과])\s*\.?\s*",
    re.IGNORECASE,
)
#: 쉼표·쌍반점으로 시작하는 글은 앞 글에 이어지는 나열이다.
_LIST_CONTINUATION = re.compile(r"\s*[,;]")
#: 숫자나 로마 숫자만 있는 글. 표제 바로 위에 크게 놓이면 장 번호다.
_BARE_NUMBER = re.compile(r"\s*(?:\d{1,3}|[IVXLC]{1,6})\.?\s*")
#: 장 번호로 보는 크기(본문 대비)와 아래 표제까지의 틈(번호 줄 높이 배수). 측정함: ODL 021의 장 번호는 본문의 2.7배, 틈은 0.5배였다. 검증 안 됨: 1.5배와 2배는 다른 값과 비교하지 않았다.
_CHAPTER_NUMBER_SIZE_RATIO = 1.5
_CHAPTER_NUMBER_GAP_RATIO = 2.0
#: 달 이름과 해만 적힌 글(「June 2023」「30 June 2023」)은 표지·머리말의 날짜다. 숫자와 「년·월·일」만 있는 날짜는 can_be_heading이 숫자 위주 글로 거른다.
#: 달 이름과 약자만 열거한다. 약자 뒤 아무 글자나 받으면 「Market 2025」「Decision 2024」 같은 제목이 날짜가 된다.
_DATE_ONLY = re.compile(
    r"\s*(?:\d{1,2}\s+)?(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\.?\s+(?:\d{1,2},?\s+)?\d{4}\s*",
    re.IGNORECASE,
)
#: 대문자 제목 줄로 보는 최소 글자 수. 검증 안 됨: 「A.」「II」 같은 표지를 빼려는 값이다.
MIN_CAPITAL_LETTERS = 4
#: 이 글자로 끝나는 굵은 줄은 다음 줄과 상관없이 머리말이다.
_LABEL_ENDINGS = frozenset(":：")
#: 목차 쪽 번호로 보는 글: 아라비아 숫자 네 자리까지 또는 로마 숫자.
#: 한 쪽에 이만큼 이상의 줄이 오른쪽에 쪽 번호를 두어야 목차로 본다. 제목 옆 연도 하나로 제목을 지우지 않으려는 값이다.
_MIN_TABLE_OF_CONTENTS_LINES = 3
_PAGE_NUMBER = re.compile(r"\d{1,4}|m{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})", re.IGNORECASE)


@dataclass(frozen=True)
class LineLayout:
    box: Box
    size: float
    rotated: bool
    #: 표처럼 읽는 차례에서 한 덩어리인 항목. 앞뒤 줄과 문단으로 묶지 않는다.
    standalone: bool = False
    #: 빈칸을 뺀 글자가 모두 굵은 줄.
    bold: bool = False
    #: 첫 글자가 굵은 줄.
    starts_bold: bool = False
    #: 줄의 첫 글자와 끝 글자(빈칸 제외). 문장이 다음 줄로 이어지는지 볼 때 쓴다.
    first_char: str = ""
    last_char: str = ""
    #: 글자 색이 하나뿐인 줄의 그 색과 첫 글자의 색. 색이 섞인 줄의 color는 빈 문자열이다.
    color: str = ""
    first_color: str = ""
    #: 글자가 MIN_CAPITAL_LETTERS개 이상이고 모두 대문자인 줄(all_capitals).
    capitals: bool = False
    #: 숫자(쪽 번호·수치)나 로마 숫자만 있는 줄.
    number: bool = False


def _bands(spans: Iterable[tuple[float, float, int]], min_gap: float) -> list[list[int]]:
    """빈 띠가 min_gap 이상인 곳마다 나눈다. 정렬 한 번으로 끝나 줄 수에 거의 비례한다."""
    bands: list[list[int]] = []
    reach = 0.0
    for start, end, index in sorted(spans):
        if not bands or start - reach >= min_gap:
            bands.append([])
            reach = end
        bands[-1].append(index)
        reach = max(reach, end)
    return bands


def reading_order(lines: Sequence[LineLayout]) -> list[int]:
    """XY-cut(빈 띠로 쪽을 재귀적으로 자르는 방법)으로 줄 번호를 읽는 차례대로 돌려준다."""
    if not lines:
        return []
    size = statistics.median(line.size for line in lines)
    order: list[int] = []
    # 재귀 대신 스택을 쓴다. 줄이 많은 쪽에서도 호출 깊이 제한에 걸리지 않는다.
    stack = [list(range(len(lines)))]
    while stack:
        region = stack.pop()
        if len(region) == 1:
            order.append(region[0])
            continue
        rows = [(lines[i].box[1], lines[i].box[3], i) for i in region]
        columns = [(lines[i].box[0], lines[i].box[2], i) for i in region]
        parts = _bands(rows, size * _BLOCK_GAP_RATIO)
        if len(parts) > 1:
            parts = _text_columns_before_blocks(parts, lines, size) or parts
        else:
            parts = _bands(columns, size * _COLUMN_GAP_RATIO)
            if any(all(lines[i].number for i in column) for column in parts[1:]):
                # 오른쪽 단이 숫자뿐이면 목차의 쪽 번호나 수치 열이다. 단으로 나누지 않고 줄마다 왼쪽 글 뒤에 읽는다.
                order.extend(_pieces_of_a_line_left_to_right(region, lines))
                continue
            parts = _small_print_after_columns(parts, lines)
        if len(parts) == 1:
            parts = _bands(rows, size * _LINE_GAP_RATIO)
        if len(parts) == 1:
            order.extend(_pieces_of_a_line_left_to_right(region, lines))
        else:
            stack.extend(reversed(parts))
    return order


def _is_one_row(block: Sequence[int], lines: Sequence[LineLayout]) -> bool:
    """덩어리의 줄이 모두 한 줄 높이에 나란히 놓였다(쪽 머리말·꼬리말처럼 단에 걸쳐 흩어진 한 줄)."""
    top = min(lines[i].box[1] for i in block)
    bottom = max(lines[i].box[3] for i in block)
    # 측정함: ODL 200건(1,398번)에서 한 줄 덩어리는 가장 높은 줄의 1.47배 이하, 두 줄 이상 덩어리는 1.57배 이상이었다.
    return bottom - top <= 1.5 * max(lines[i].box[3] - lines[i].box[1] for i in block)


def _text_columns_before_blocks(
    blocks: list[list[int]], lines: Sequence[LineLayout], size: float
) -> list[list[int]] | None:
    """가로 틈으로 나뉜 덩어리들을 본문 단이 가로지르는 곳마다 단을 먼저 읽는 차례를 돌려준다(그런 곳이 없으면 None)."""
    parts: list[list[int]] = []
    found = False
    start = 0
    while start < len(blocks):
        # 한 줄짜리 덩어리(머리말·꼬리말)와 단 사이 틈을 막는 덩어리(쪽 폭 제목·그림 설명)는 단에 넣지 않고 제자리에 둔다.
        end = (
            start + 1
            if _is_one_row(blocks[start], lines)
            else _end_of_blocks_sharing_a_gutter(blocks, start, lines, size)
        )
        while end - start >= 2 and _is_one_row(blocks[end - 1], lines):
            end -= 1
        columns = _text_columns(blocks[start:end], lines, size) if end - start >= 2 else None
        if columns is None:
            parts.extend(blocks[start:end])
        else:
            parts.extend(_small_print_after_columns(columns, lines))
            found = True
        start = end
    return parts if found else None


def _columns_of(blocks: Sequence[Sequence[int]], lines: Sequence[LineLayout], size: float) -> list[list[int]]:
    spans = ((lines[i].box[0], lines[i].box[2], i) for block in blocks for i in block)
    return _bands(spans, size * _COLUMN_GAP_RATIO)


def _end_of_blocks_sharing_a_gutter(
    blocks: Sequence[Sequence[int]], start: int, lines: Sequence[LineLayout], size: float
) -> int:
    """blocks[start:end]가 단 사이 틈을 함께 가지는 가장 큰 end. 덩어리를 더하면 틈은 줄기만 하므로 두 배씩 늘려 본 뒤 이분 탐색한다."""
    if start + 2 > len(blocks) or len(_columns_of(blocks[start : start + 2], lines, size)) < 2:
        return start + 1
    reach, step = start + 2, 2
    while reach < len(blocks) and len(_columns_of(blocks[start : min(reach + step, len(blocks))], lines, size)) >= 2:
        reach = min(reach + step, len(blocks))
        step *= 2
    low, high = reach, min(reach + step, len(blocks))
    while low < high:
        middle = (low + high + 1) // 2
        if len(_columns_of(blocks[start:middle], lines, size)) >= 2:
            low = middle
        else:
            high = middle - 1
    return low


def _text_columns(blocks: Sequence[Sequence[int]], lines: Sequence[LineLayout], size: float) -> list[list[int]] | None:
    """덩어리들을 가로지르는 단이 폭이 비슷하고 줄이 넉넉하면 본문 단이다. 표처럼 덩어리마다 한두 줄씩 놓인 것은 아니다."""
    columns = _columns_of(blocks, lines, size)
    if len(columns) < 2:
        return None
    widths = [max(lines[i].box[2] for i in column) - min(lines[i].box[0] for i in column) for column in columns]
    if max(widths) > min(widths) * _TEXT_COLUMN_WIDTH_RATIO:
        return None
    if sum(map(len, columns)) < _TEXT_COLUMN_LINES_PER_BLOCK * len(blocks) * len(columns):
        return None
    return columns


def _small_print_start(ordered: Sequence[int], lines: Sequence[LineLayout]) -> int:
    """위에서 아래로 둔 단의 줄에서 맨 아래 작은 글씨가 시작하는 자리. 없으면 줄 수를 돌려준다."""
    small = lines[ordered[-1]].size
    cut = len(ordered)
    while cut > 0 and lines[ordered[cut - 1]].size <= small * _SAME_SMALL_PRINT_RATIO:
        cut -= 1
    if cut < _MIN_BODY_LINES_ABOVE_SMALL_PRINT or len(ordered) - cut < _MIN_SMALL_PRINT_LINES:
        return len(ordered)
    body = lines[ordered[cut - 1]].size
    above = ordered[cut - _MIN_BODY_LINES_ABOVE_SMALL_PRINT : cut - 1]
    if any(abs(lines[i].size - body) >= _SAME_SIZE_PT for i in above):
        return len(ordered)
    return cut if small <= body * _SMALL_PRINT_RATIO else len(ordered)


def _small_print_after_columns(columns: list[list[int]], lines: Sequence[LineLayout]) -> list[list[int]]:
    """단마다 맨 아래 이어진 작은 글씨(각주)를 떼어 모든 단의 본문 뒤에 둔다. 끝 단에만 있으면 차례가 같아 그대로 둔다."""
    if len(columns) < 2:
        return columns
    bodies: list[list[int]] = []
    notes: list[list[int]] = []
    for column in columns:
        ordered = sorted(column, key=lambda i: (lines[i].box[1], lines[i].box[0]))
        cut = _small_print_start(ordered, lines)
        bodies.append(ordered[:cut])
        if cut < len(ordered):
            notes.append(ordered[cut:])
    if all(len(body) == len(column) for body, column in zip(bodies[:-1], columns[:-1], strict=True)):
        return columns
    return [*bodies, *notes]


def _pieces_of_a_line_left_to_right(region: Sequence[int], lines: Sequence[LineLayout]) -> list[int]:
    """빈 띠로 더 못 나눈 줄을 위에서 아래로 두되, 같은 줄에 걸친 조각은 왼쪽부터 둔다. 위 첨자는 윗변이 높아도 앞 글 뒤에 읽는다."""
    order: list[int] = []
    row: list[int] = []
    for index in sorted(region, key=lambda i: (lines[i].box[1], lines[i].box[0])):
        if row and not _on_the_same_line(lines[row[0]].box, lines[index].box):
            order.extend(sorted(row, key=lambda i: (lines[i].box[0], lines[i].box[1])))
            row = []
        row.append(index)
    order.extend(sorted(row, key=lambda i: (lines[i].box[0], lines[i].box[1])))
    return order


def _on_the_same_line(first: Box, second: Box) -> bool:
    low, high = sorted((first[3] - first[1], second[3] - second[1]))
    overlap = min(first[3], second[3]) - max(first[1], second[1])
    return low >= high * _SAME_LINE_HEIGHT_RATIO and overlap > _SAME_LINE_OVERLAP * low


def _bold_heading_line_above_body(previous: LineLayout, line: LineLayout) -> bool:
    """온통 굵은 줄 아래 줄이 보통 글로 시작하거나 다른 색으로 시작하고, 앞줄이 쌍점 머리말이거나 문장이 이어지지 않으면 앞줄은 제목이다."""
    if not previous.bold:
        return False
    # 색이 바뀌면 굵게 시작하든 소문자로 시작하든 다른 글이다(색 제목 아래 「l. 굵은 항목 이름」).
    if previous.color and line.first_color != previous.color:
        return previous.box[2] < line.box[2] - line.size
    # 굵게 시작하는 줄은 앞줄의 굵은 글에 이어진다.
    if line.starts_bold:
        return False
    if previous.last_char in _LABEL_ENDINGS:
        return True
    return _stops_short_of_the_next_sentence(previous, line)


def _stops_short_of_the_next_sentence(previous: LineLayout, line: LineLayout) -> bool:
    """다음 줄이 소문자로 시작하거나, 앞줄이 다음 줄 끝에서 한 글자 폭 안까지 닿으면 줄을 채운 문장이 이어진다."""
    return not line.first_char.islower() and previous.box[2] < line.box[2] - line.size


def _capitals_heading_line_above_body(paragraph: list[int], lines: Sequence[LineLayout], line: LineLayout) -> bool:
    """문단의 첫 줄이 온통 대문자이고 다음 줄은 아니며 문장이 이어지지 않으면 첫 줄은 대문자로 쓴 제목이다."""
    first = lines[paragraph[0]]
    return (
        len(paragraph) == 1 and first.capitals and not line.capitals and _stops_short_of_the_next_sentence(first, line)
    )


def _continues_paragraph(previous: LineLayout, line: LineLayout) -> bool:
    if previous.rotated or line.rotated or previous.standalone or line.standalone:
        return False
    if abs(previous.size - line.size) >= _SAME_SIZE_PT:
        return False
    if _bold_heading_line_above_body(previous, line):
        return False
    leading = line.box[3] - previous.box[3]
    overlaps = line.box[0] < previous.box[2] and previous.box[0] < line.box[2]
    return 0 < leading <= line.size * _PARAGRAPH_LEADING_RATIO and overlaps


def _is_bold_label(paragraph: list[int], lines: Sequence[LineLayout]) -> bool:
    """온통 굵은 한 줄이 쌍점으로 끝나면 아래 줄이 굵더라도 머리말 한 줄만으로 문단을 끝낸다(온통 굵은 안내문의 「As a boater:」).

    쌍점으로 시작하는 줄(양식 칸 사이에 따로 그린 「:」)은 머리말이 아니다.
    """
    line = lines[paragraph[0]]
    return (
        len(paragraph) == 1 and line.bold and line.last_char in _LABEL_ENDINGS and line.first_char not in _LABEL_ENDINGS
    )


def _continues_title_in_another_size(previous: LineLayout, line: LineLayout, display_size: float) -> bool:
    """둘 다 표제용 큰 글씨이고 문단 줄 간격으로 붙어 있으면 크기가 달라도 한 표제다(큰 장 번호 아래 표제, 두 크기로 쓴 표제)."""
    if previous.rotated or line.rotated or previous.standalone or line.standalone:
        return False
    if abs(previous.size - line.size) < _SAME_SIZE_PT or min(previous.size, line.size) < display_size:
        return False
    if previous.box[3] - line.box[1] > min(previous.size, line.size) * _MAX_STACKED_LINE_OVERLAP:
        return False
    leading = line.box[3] - previous.box[3]
    overlaps = line.box[0] < previous.box[2] and previous.box[0] < line.box[2]
    return 0 < leading <= line.size * _PARAGRAPH_LEADING_RATIO and overlaps


def group_paragraphs(lines: Sequence[LineLayout]) -> list[list[int]]:
    """읽는 차례로 이어지는 줄을 문단으로 묶어 줄 번호 목록을 돌려준다."""
    paragraphs: list[list[int]] = []
    display_size = statistics.median(line.size for line in lines) * _DISPLAY_SIZE_RATIO if lines else 0.0
    order = reading_order(lines)
    for position, index in enumerate(order):
        following = order[position + 1] if position + 1 < len(order) else None
        if paragraphs and _joins(paragraphs[-1], index, lines, display_size):
            paragraphs[-1].append(index)
        elif _wraps_under_a_page_number(paragraphs, index, following, lines) and _joins(
            paragraphs[-2], index, lines, display_size
        ):
            paragraphs[-2].append(index)
        else:
            paragraphs.append([index])
    return paragraphs


def _wraps_under_a_page_number(
    paragraphs: list[list[int]], index: int, following: int | None, lines: Sequence[LineLayout]
) -> bool:
    """앞 줄 끝에 쪽 번호가 놓였고 이 줄 끝에는 없다. 두 줄짜리 목차 항목의 둘째 줄이면 번호를 건너 앞 줄에 잇는다."""
    if len(paragraphs) < 2 or not _number_ends_the_line(paragraphs[-2][-1], paragraphs[-1], lines):
        return False
    return following is None or not _number_ends_the_line(index, [following], lines)


def _joins(paragraph: list[int], index: int, lines: Sequence[LineLayout], display_size: float) -> bool:
    last, line = lines[paragraph[-1]], lines[index]
    if _is_bold_label(paragraph, lines) or _capitals_heading_line_above_body(paragraph, lines, line):
        return False
    return _continues_paragraph(last, line) or _continues_title_in_another_size(last, line, display_size)


def _number_ends_the_line(index: int, paragraph: list[int], lines: Sequence[LineLayout]) -> bool:
    """paragraph가 숫자 한 줄이고 index 줄의 오른쪽 같은 높이에 놓였다."""
    if len(paragraph) != 1:
        return False
    number, before = lines[paragraph[0]], lines[index]
    return number.number and number.box[0] >= before.box[2] and _on_the_same_line(before.box, number.box)


def _style_chars(element: Element) -> Counter[tuple[float, bool]]:
    chars: Counter[tuple[float, bool]] = Counter()
    for run in element.runs:
        chars[(run.size, run.bold)] += run.end - run.start
    return chars


def _body_size(elements: Sequence[Element]) -> float | None:
    sizes: Counter[float] = Counter()
    for element in elements:
        for (size, _), count in _style_chars(element).items():
            sizes[size] += count
    # 글자 수가 같으면 작은 크기를 본문으로 본다. 정렬로 고정해야 결과가 실행마다 같다.
    return min(sizes, key=lambda size: (-sizes[size], size)) if sizes else None


def _table_paragraphs(elements: Sequence[Element]) -> list[Element]:
    """글자층에서 찾은 표의 칸 문단."""
    return [
        paragraph
        for element in elements
        if element.kind == Kind.TABLE and element.method == Method.RULE
        for cell in element.children
        for paragraph in cell.children
    ]


def _paragraphs_that_set_the_body_size(candidates: Sequence[Element], elements: Sequence[Element]) -> list[Element]:
    """본문 크기를 정할 문단: 표 밖 문단, 그리고 표 밖 글이 표 안 글보다 아주 적으면(표가 곧 본문) 표 칸 문단."""
    cells = _table_paragraphs(elements)
    outside = sum(len(element.text or "") for element in candidates)
    inside = sum(len(paragraph.text or "") for paragraph in cells)
    if outside >= inside * _MIN_TEXT_OUTSIDE_TABLES:
        return list(candidates)
    return [*candidates, *cells]


def can_be_heading(text: str) -> bool:
    if (
        _CAPTION.match(text)
        or _LOWERCASE_START.match(text)
        or _DOT_LEADER.search(text)
        or _SHORT_LEADER_PAGE_NUMBER.search(text)
        or _LEADING_PUNCTUATION.match(text)
    ):
        return False
    if _mostly_not_letters(text):
        return False
    return len(text.strip()) >= _HEADING_MIN_CHARS and any(char.isalpha() for char in text)


def _mostly_not_letters(text: str) -> bool:
    letters = "".join(text.split())
    return sum(char.isalpha() for char in letters) * 2 < len(letters)


def _side_by_side_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """같은 높이에 나란한 제목 후보는 표 머리글이나 저자 목록이다. 제목은 한 줄을 혼자 차지한다."""
    rows: dict[tuple[int, int], list[str]] = {}
    for element in elements:
        if element.id in candidates and element.anchors and element.anchors[0].boxes:
            top = element.anchors[0].boxes[0][1]
            rows.setdefault((element.anchors[0].page, round(top / _SAME_ROW_PT)), []).append(element.id)
    return {element_id for ids in rows.values() if len(ids) > 1 for element_id in ids}


def _side_by_side_rows(elements: Sequence[Element], sizes: dict[str, float]) -> list[list[Element]]:
    """같은 쪽 같은 높이에 놓인 후보를 크기가 비슷한 것끼리 묶어, 둘 이상인 묶음을 위에서 아래 차례로 돌려준다."""
    placed = sorted(
        (
            (element.anchors[0].page, element.anchors[0].boxes[0][1], sizes[element.id], element.id, element)
            for element in elements
            if element.id in sizes and element.anchors and element.anchors[0].boxes
        ),
        key=lambda item: item[:4],
    )
    rows: list[list[Element]] = []
    start = 0
    for end in range(1, len(placed) + 1):
        if (
            end < len(placed)
            and placed[end][0] == placed[start][0]
            and placed[end][1] - placed[start][1] <= _SAME_ROW_PT
        ):
            continue
        by_size = sorted(placed[start:end], key=lambda item: item[2:4])
        group_start = 0
        for index in range(1, len(by_size) + 1):
            if index < len(by_size) and by_size[index][2] <= by_size[group_start][2] * _SAME_ROW_STYLE_SIZE_RATIO:
                continue
            if index - group_start > 1:
                rows.append([item[4] for item in by_size[group_start:index]])
            group_start = index
        start = end
    return rows


def _side_by_side_ids_on_drawn_pages(
    elements: Sequence[Element], enlarged: dict[str, float], emphasized: set[str], body: float
) -> set[str]:
    """나란한 후보 가운데 단 제목(본문보다 뚜렷이 크고 저마다 아래 글을 이끄는 두세 개)이 아닌 것."""
    rows = _side_by_side_rows(elements, {**dict.fromkeys(emphasized, body), **enlarged})
    boxes_of_page = _boxes_by_top(elements) if rows else {}
    excluded: set[str] = set()
    row_above: list[Element] = []
    for row in rows:
        is_heading_row = (
            len(row) <= _MAX_COLUMN_HEADINGS
            and all(enlarged.get(element.id, 0.0) >= body * _COLUMN_HEADING_SIZE_RATIO for element in row)
            and all(_has_text_right_below(element, *boxes_of_page[element.anchors[0].page]) for element in row)
        )
        if not is_heading_row or _large_text_under_headings(row, row_above, enlarged):
            excluded.update(element.id for element in row)
        # 큰 글로 뺀 행도 다음 행의 위 행이 된다. 받아들인 행만 두면 촘촘히 쌓인 행이 한 행 건너 제목이 된다.
        if is_heading_row:
            row_above = row
    return excluded


def _boxes_by_top(elements: Sequence[Element]) -> dict[int, tuple[list[float], list[Box]]]:
    """쪽마다 요소의 줄 상자(표는 표 상자)를 위 끝 차례로 둔다. (위 끝 목록, 상자 목록)이다."""
    boxes: dict[int, list[Box]] = {}
    for element in elements:
        for anchor in element.anchors:
            boxes.setdefault(anchor.page, []).extend(anchor.boxes)
    ordered = {page: sorted(found, key=lambda box: box[1]) for page, found in boxes.items()}
    return {page: ([box[1] for box in found], found) for page, found in ordered.items()}


def _has_text_right_below(element: Element, tops: Sequence[float], boxes: Sequence[Box], wider: bool = False) -> bool:
    """끝 줄 아래 가까이에 가로로 겹치는 글이 있다(wider면 끝 줄보다 넓은 글만 센다)."""
    first, last = element.anchors[0].boxes[0], element.anchors[0].boxes[-1]
    reach = last[3] + _COLUMN_CONTENT_GAP_RATIO * (first[3] - first[1])
    start = bisect_right(tops, last[1] + _SAME_ROW_PT)
    for index in range(start, min(start + _MAX_BOXES_SCANNED_BELOW, len(boxes))):
        if tops[index] > reach:
            return False
        box = boxes[index]
        if box[0] < last[2] and last[0] < box[2] and (not wider or box[2] - box[0] > last[2] - last[0]):
            return True
    return False


def _large_text_under_headings(row: Sequence[Element], above: Sequence[Element], sizes: dict[str, float]) -> bool:
    """단 제목 꼴의 위 행 바로 아래에 놓여 왼쪽 끝이 둘 이상 맞고 그 행보다 작지 않은 행이다(큰 글로 쓴 본문)."""
    if not above or above[0].anchors[0].page != row[0].anchors[0].page:
        return False
    # 바로 아래의 범위는 단 제목이 아래 글을 이끈다고 보는 범위(_has_text_right_below)와 같다. 본문을 사이에 둔 다음 단 제목 행은 아니다.
    height = above[0].anchors[0].boxes[0][3] - above[0].anchors[0].boxes[0][1]
    reach = max(element.anchors[0].boxes[-1][3] for element in above) + _COLUMN_CONTENT_GAP_RATIO * height
    if min(element.anchors[0].boxes[0][1] for element in row) > reach:
        return False
    lefts = [element.anchors[0].boxes[0][0] for element in above]
    aligned = sum(any(abs(element.anchors[0].boxes[0][0] - left) <= _SAME_ROW_PT for left in lefts) for element in row)
    return aligned >= 2 and sizes[row[0].id] >= sizes[above[0].id]


def _ids_continued_by_a_comma(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """끝 줄 바로 오른쪽(줄 높이 두 배 안)에 쉼표로 시작하는 글이 같은 높이로 이어지는 후보는 나열의 한 조각이다(위 첨자로 끊긴 저자 이름)."""
    starts: dict[int, list[Box]] = {}
    for element in elements:
        if _LIST_CONTINUATION.match(element.text or "") and element.anchors and element.anchors[0].boxes:
            starts.setdefault(element.anchors[0].page, []).append(element.anchors[0].boxes[0])
    by_top = {page: sorted(boxes, key=lambda box: box[1]) for page, boxes in starts.items()}
    tops = {page: [box[1] for box in boxes] for page, boxes in by_top.items()}
    found: set[str] = set()
    for element in elements:
        if element.id not in candidates or not element.anchors or not element.anchors[-1].boxes:
            continue
        page, last = element.anchors[-1].page, element.anchors[-1].boxes[-1]
        if page not in tops:
            continue
        first = bisect_left(tops[page], last[1] - _SAME_ROW_PT)
        for start in by_top[page][first : first + _MAX_BOXES_SCANNED_BELOW]:
            if start[1] > last[1] + _SAME_ROW_PT:
                break
            # 측정함: ODL 200건에서 같은 높이 오른쪽에 쉼표 글이 있는 후보는 하나(185, 틈 0.40배)였다. 검증 안 됨: 2배는 _line_fragment_ids의 오른쪽 조각 문턱과 같게 잡았다.
            if 0 <= start[0] - last[2] <= 2 * (last[3] - last[1]):
                found.add(element.id)
                break
    return found


def _chapter_numbers(
    elements: Sequence[Element], numbers: dict[str, float], enlarged: dict[str, float]
) -> dict[str, float]:
    """크게 쓴 숫자 바로 아래 요소가 제목 후보이고 틈이 좁으면 그 숫자는 장 번호다. 요소 id → 크기를 돌려준다."""
    found: dict[str, float] = {}
    for element, below in itertools.pairwise(elements):
        if element.id not in numbers or below.id not in enlarged or not below.anchors or not below.anchors[0].boxes:
            continue
        number, title = element.anchors[0].boxes[0], below.anchors[0].boxes[0]
        same_page = element.anchors[0].page == below.anchors[0].page
        if same_page and 0 <= title[1] - number[3] <= _CHAPTER_NUMBER_GAP_RATIO * (number[3] - number[1]):
            found[element.id] = numbers[element.id]
    return found


def _crowded_label_ids(elements: Sequence[Element], styles: dict[str, tuple[float, bool]]) -> set[str]:
    """한 쪽에 같은 크기·굵기로 많이 흩어진 큰 후보 가운데 바로 아래에 제 폭보다 넓은 본문을 이끌지 않는 것(도표·양식의 이름표)."""
    groups: dict[tuple[int, float, bool], list[Element]] = {}
    for element in elements:
        if element.id in styles and element.anchors and element.anchors[0].boxes:
            groups.setdefault((element.anchors[0].page, *styles[element.id]), []).append(element)
    crowded = [group for group in groups.values() if len(group) >= _MIN_LABEL_CROWD]
    if not crowded:
        return set()
    body_boxes = _boxes_by_top([element for element in elements if element.id not in styles])
    found: set[str] = set()
    for group in crowded:
        # 본문이 딸린 소제목은 한 쪽에 많아도 남긴다. 두 줄 이름표의 둘째 줄이나 아래 칸 값은 이름표보다 좁아 본문으로 치지 않는다.
        page = group[0].anchors[0].page
        found.update(
            element.id
            for element in group
            if page not in body_boxes or not _has_text_right_below(element, *body_boxes[page], wider=True)
        )
    return found


def _kicker_ids(elements: Sequence[Element], enlarged: dict[str, float]) -> set[str]:
    """쪽의 맨 위 글이 한 줄짜리 후보이고 바로 아래에 훨씬 큰 후보가 붙어 있으면 표제 위에 작게 쓴 꼬리표다(슬라이드의 묶음 이름)."""
    top_of_page: dict[int, tuple[float, Element]] = {}
    larger: dict[int, list[tuple[Box, float]]] = {}
    for element in elements:
        if not element.anchors or not element.anchors[0].boxes or not (element.text or "").strip():
            continue
        page, first = element.anchors[0].page, element.anchors[0].boxes[0]
        if page not in top_of_page or first[1] < top_of_page[page][0]:
            top_of_page[page] = (first[1], element)
        if element.id in enlarged:
            larger.setdefault(page, []).append((first, enlarged[element.id]))
    found: set[str] = set()
    for page, (_, element) in top_of_page.items():
        boxes = element.anchors[0].boxes
        if element.id not in enlarged or len(boxes) != 1 or _DIVISION_LABEL.fullmatch(element.text or ""):
            continue
        label, size = boxes[0], enlarged[element.id]
        if any(
            other_size >= size * _KICKER_TITLE_SIZE_RATIO
            and 0 <= title[1] - label[3] <= _KICKER_GAP_RATIO * (label[3] - label[1])
            and title[0] < label[2]
            and label[0] < title[2]
            for title, other_size in larger[page]
        ):
            found.add(element.id)
    return found


def _top_row_side_by_side_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """쪽 위 여백 안의 맨 위 행에 한 줄짜리 글끼리 나란히 놓이면 그 행의 제목 후보는 쪽 머리말이다(문서 이름 | 과목 번호 같은 줄).

    여백 아래에서 시작하는 맨 위 행은 본문 첫 줄(왼쪽 제목 단 옆 본문, 표지 제목)이다. 두 단 문서의 단 첫 제목 옆에는
    여러 줄 문단이나 앞 단에서 이어진 문장 조각이 오므로, 행의 글이 모두 한 줄이고 소문자로 시작하는 글이 없을 때만 뺀다.
    """
    tops: dict[int, list[tuple[float, Element]]] = {}
    for element in elements:
        if element.kind == Kind.PARAGRAPH and element.anchors and element.anchors[0].boxes:
            tops.setdefault(element.anchors[0].page, []).append((element.anchors[0].boxes[0][1], element))
    found: set[str] = set()
    for row in tops.values():
        first = min(top for top, _ in row)
        if first > _RUNNING_HEADER_MAX_TOP_PT:
            continue
        top_row = [element for top, element in row if top - first <= _SAME_ROW_PT]
        if len(top_row) > 1 and all(
            len(element.anchors[0].boxes) == 1 and not _LOWERCASE_START.match(element.text or "") for element in top_row
        ):
            found.update(element.id for element in top_row if element.id in candidates)
    return found


def _page_number_boxes(elements: Sequence[Element]) -> dict[int, list[Box]]:
    """글이 쪽 번호로만 이루어진 요소의 줄 상자를 쪽 번호별로 모은다."""
    boxes: dict[int, list[Box]] = {}
    for element in elements:
        words = (element.text or "").split()
        if words and all(_PAGE_NUMBER.fullmatch(word) for word in words):
            for anchor in element.anchors:
                boxes.setdefault(anchor.page, []).extend(anchor.boxes)
    return boxes


def _table_of_contents_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """같은 높이 오른쪽에 쪽 번호만 놓인 줄이 한 쪽에 여럿이면 목차로 보고, 그런 줄을 가진 제목 후보를 돌려준다."""
    numbers = _page_number_boxes(elements)
    # 쪽 번호 → (요소 id, 줄 위쪽 높이, 줄 왼쪽 끝)
    entry_lines: dict[int, set[tuple[str, float, float]]] = {}
    for element in elements:
        for anchor in element.anchors:
            for line in anchor.boxes:
                middle = (line[1] + line[3]) / 2
                if any(
                    number[0] > line[2] and abs((number[1] + number[3]) / 2 - middle) <= _SAME_ROW_PT
                    for number in numbers.get(anchor.page, ())
                ):
                    entry_lines.setdefault(anchor.page, set()).add((element.id, line[1], line[0]))
    pages = {page: lines for page, lines in entry_lines.items() if len(lines) >= _MIN_TABLE_OF_CONTENTS_LINES}
    found = {element_id for lines in pages.values() for element_id, _, _ in lines if element_id in candidates}
    return found | _unnumbered_entry_ids(elements, candidates - found, pages, numbers)


def _unnumbered_entry_ids(
    elements: Sequence[Element],
    candidates: set[str],
    pages: dict[int, set[tuple[str, float, float]]],
    numbers: dict[int, list[Box]],
) -> set[str]:
    """목차 줄과 쪽 번호가 쪽 전체 줄의 절반 이상이고 쪽 번호가 오른쪽 끝을 맞춘 쪽에서, 목차 줄과 왼쪽 끝이 같고 글자 크기가 같은 후보가 둘 이상이면 쪽 번호 없는 목차 항목이다.

    목차 제목은 한 쪽에 하나뿐이므로 같은 크기의 짝이 없어 남는다.
    """
    line_counts: Counter[int] = Counter()
    for element in elements:
        for anchor in element.anchors:
            line_counts[anchor.page] += len(anchor.boxes)
    aligned: dict[tuple[int, float], list[str]] = {}
    for element in elements:
        if element.id not in candidates or len(element.anchors) != 1 or not element.anchors[0].boxes:
            continue
        page, left = element.anchors[0].page, element.anchors[0].boxes[0][0]
        lines = pages.get(page)
        page_numbers = numbers.get(page, [])
        # 절반: 검증 안 됨. ODL 목차 쪽 171·172는 0.91·0.92였고 다른 값과 비교하지 않았다. 목차 줄이 셋 이상인 ODL 25쪽 중 13쪽이 0.5 아래였다.
        if not lines or (len(lines) + len(page_numbers)) * 2 < line_counts[page] or not _right_aligned(page_numbers):
            continue
        # 왼쪽 끝 맞춤에 세로 문턱 _SAME_ROW_PT를 그대로 쓴다. 검증 안 됨: 가로 거리로 따로 측정하지 않았다.
        if any(abs(entry_left - left) <= _SAME_ROW_PT for _, _, entry_left in lines):
            (size, _), _ = min(_style_chars(element).items(), key=lambda item: (-item[1], item[0]))
            aligned.setdefault((page, size), []).append(element.id)
    return {element_id for ids in aligned.values() if len(ids) > 1 for element_id in ids}


def _right_aligned(boxes: Sequence[Box]) -> bool:
    """쪽 번호의 절반 이상이 오른쪽 끝을 맞춘 한 열에 있다. 양식 칸의 체크 상자 글리프(c·d·e로 읽힘)는 여러 열에 흩어진다."""
    rights = [box[2] for box in boxes]
    # 측정함: 목차 줄이 셋 이상인 ODL 25쪽은 쪽 번호가 한 열에 100% 모이거나(7쪽) 47% 이하였다. 가로 맞춤 폭 _SAME_ROW_PT는 따로 측정하지 않았다.
    return any(sum(abs(other - right) <= _SAME_ROW_PT for other in rights) * 2 >= len(rights) for right in rights)


def _caption_continuation_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """그림·표 설명 꼬리표 바로 오른쪽 줄이나 설명 줄 바로 아래 붙은 줄은 설명의 나머지다(「Diagram 2 | 기관별 참여 …」)."""
    pages: dict[int, list[Box]] = {}
    for element in elements:
        if element.kind == Kind.PARAGRAPH and _CAPTION.match(element.text or ""):
            for anchor in element.anchors:
                pages.setdefault(anchor.page, []).extend(anchor.boxes)
    lines = sorted(
        (element.anchors[0].page, element.anchors[0].boxes[0][1], element.id, element.anchors[0].boxes)
        for element in elements
        if element.id in candidates and len(element.anchors) == 1 and element.anchors[0].boxes
    )
    found: set[str] = set()
    for page, _, element_id, boxes in lines:
        first = boxes[0]
        if any(_beside_caption(first, caption) or _under_caption(first, caption) for caption in pages.get(page, ())):
            found.add(element_id)
            pages[page].extend(boxes)
    return found


def _beside_caption(line: Box, caption: Box) -> bool:
    height = caption[3] - caption[1]
    overlaps = line[1] < caption[3] and caption[1] < line[3]
    # 측정함: ODL 070의 꼬리표 옆 설명 줄은 1.14~1.33배였고 꼬리표 오른쪽 8배 안에 정답 제목은 없었다. 2배는 그 사이에서 고른 값이다.
    return overlaps and 0 <= line[0] - caption[2] <= 2 * height


def _under_caption(line: Box, caption: Box) -> bool:
    height = caption[3] - caption[1]
    overlaps = line[0] < caption[2] and caption[0] < line[2]
    return overlaps and 0 <= line[1] - caption[3] <= _CAPTION_LINE_GAP_RATIO * height


def _is_line_marker(text: str) -> bool:
    """괄호·글머리 기호·절 번호만 있는 글은 제목 앞에 따로 떨어진 표지다(「「」, 「□」, 「2.2.」)."""
    compact = "".join(text.split())
    return bool(_LINE_MARKER.fullmatch(compact)) or all(unicodedata.category(char)[0] in "PS" for char in compact)


def _line_fragment_ids(elements: Sequence[Element], candidates: set[str]) -> set[str]:
    """줄 가운데가 따로 떨어진 후보는 문장 줄의 조각이다. 제목은 줄을 스스로 시작하고 끝낸다.

    끝 줄 바로 오른쪽(줄 높이 두 배 안)에 소문자로 시작하는 글이 같은 높이로 붙거나, 첫 줄 바로 왼쪽(줄 높이 안)에 표지가 아닌 글이 같은 높이로 붙으면 조각이다.
    """
    starts: dict[int, list[Box]] = {}
    ends: dict[int, list[tuple[str, Box]]] = {}
    for element in elements:
        if _LOWERCASE_START.match(element.text or "") and element.anchors and element.anchors[0].boxes:
            starts.setdefault(element.anchors[0].page, []).append(element.anchors[0].boxes[0])
        if _is_line_marker(element.text or ""):
            continue
        for anchor in element.anchors:
            for box in anchor.boxes:
                ends.setdefault(anchor.page, []).append((element.id, box))
    found: set[str] = set()
    # 후보 수 × 쪽의 줄 수만큼 비교한다. 제목 후보가 쪽 줄 수에 가까워지는 문서가 나오면 높이별로 묶어 줄인다.
    for element in elements:
        if element.id not in candidates or not element.anchors or not element.anchors[0].boxes:
            continue
        first, last = element.anchors[0].boxes[0], element.anchors[-1].boxes[-1]
        # 측정함(ODL, 줄 높이 배수): 오른쪽 조각 0.56·1.15, 맞은 제목의 가장 가까운 오른쪽 소문자 글 4.88·왼쪽 이웃 1.26(두 단 논문)이라 왼쪽은 1배다.
        if any(
            abs(start[1] - last[1]) <= _SAME_ROW_PT and 0 <= start[0] - last[2] <= 2 * (last[3] - last[1])
            for start in starts.get(element.anchors[-1].page, ())
        ) or any(
            other != element.id
            and abs(end[1] - first[1]) <= _SAME_ROW_PT
            and 0 <= first[0] - end[2] <= first[3] - first[1]
            for other, end in ends.get(element.anchors[0].page, ())
        ):
            found.add(element.id)
    return found


def _without_emphasized_blocks(elements: Sequence[Element], emphasized: set[str]) -> set[str]:
    """굵은 줄이 여럿 잇달아 나오면 제목이 아니라 강조한 글 묶음(인용문 등)이다."""
    kept: set[str] = set()
    block: list[str] = []
    for element in (*elements, None):
        if element is not None and element.id in emphasized:
            block.append(element.id)
            continue
        if len(block) < _MIN_EMPHASIZED_BLOCK:
            kept.update(block)
        block = []
    return kept


def all_capitals(text: str) -> bool:
    """글자가 MIN_CAPITAL_LETTERS개 이상이고 모두 대문자다. 한글처럼 대소문자가 없는 글자가 섞인 글은 대문자로 쓴 글이 아니다."""
    letters = [char for char in text if char.isalpha()]
    return len(letters) >= MIN_CAPITAL_LETTERS and all(char.isupper() for char in letters)


def _dominant_font(element: Element) -> str:
    fonts: Counter[str] = Counter()
    for run in element.runs:
        fonts[run.font_name] += run.end - run.start
    return min(fonts, key=lambda name: (-fonts[name], name))


def _body_font(paragraphs: Sequence[Element], body: float) -> str:
    """본문 크기 글자에 가장 많이 쓰인 글꼴 이름."""
    fonts: Counter[str] = Counter()
    for paragraph in paragraphs:
        for run in paragraph.runs:
            if abs(run.size - body) <= _BODY_SIZE_ROUNDING_PT:
                fonts[run.font_name] += run.end - run.start
    return min(fonts, key=lambda name: (-fonts[name], name)) if fonts else ""


def _plain_text_too_small_for_a_heading(text: str, size_ratio: float, body_face: bool) -> bool:
    """굵지 않은 글이 본문 글꼴 그대로 조금만 크고 번호·글머리 기호도 없으면 큰 글씨로 쓴 본문이나 꼬리표다. 긴 글은 더 커야 제목으로 본다."""
    if body_face and size_ratio < _PLAIN_HEADING_SIZE_RATIO and not _ITEM_MARKER.match(text):
        return True
    return len(text) >= _PLAIN_SENTENCE_MIN_CHARS and size_ratio < _PLAIN_SENTENCE_SIZE_RATIO


def mark_headings(elements: Sequence[Element]) -> list[Element]:
    """문서 전체의 글자 크기로 제목과 등급을 정한다. 요소 id와 글은 그대로 두고 종류와 등급만 바꾼다."""
    candidates = [e for e in elements if e.method == Method.RULE and e.kind == Kind.PARAGRAPH and e.runs]
    body_paragraphs = _paragraphs_that_set_the_body_size(candidates, elements)
    body = _body_size(body_paragraphs)
    if body is None:
        return list(elements)
    body_font = _body_font(body_paragraphs, body)
    enlarged: dict[str, float] = {}
    enlarged_styles: dict[str, tuple[float, bool]] = {}
    emphasized: set[str] = set()
    large_numbers: dict[str, float] = {}
    for element in candidates:
        text = element.text or ""
        styles = _style_chars(element)
        (size, bold), _ = min(styles.items(), key=lambda item: (-item[1], item[0]))
        one_line = len(element.anchors) == 1 and len(element.anchors[0].boxes) == 1
        if one_line and _BARE_NUMBER.fullmatch(text) and size >= body * _CHAPTER_NUMBER_SIZE_RATIO:
            large_numbers[element.id] = size
        # 쪽을 넘어 이어 붙인 요소는 문단이다.
        if not can_be_heading(text) or len(element.anchors) > 1 or _DATE_ONLY.fullmatch(text):
            continue
        if all_capitals(text):
            # 작은 대문자로 쓴 글은 단어 첫 글자만 제 크기다. 가장 큰 글자가 그 글의 크기다.
            size = max(run_size for run_size, _ in styles)
        if size > body * _HEADING_SIZE_RATIO and len(text) < _HEADING_MAX_CHARS:
            body_face = _dominant_font(element) == body_font
            if bold or not _plain_text_too_small_for_a_heading(text, size / body, body_face):
                enlarged[element.id] = size
                enlarged_styles[element.id] = (size, bold)
        elif abs(size - body) <= _BODY_SIZE_ROUNDING_PT and (
            (bold and len(text) < _BOLD_HEADING_MAX_CHARS) or _CHAPTER_LABEL.fullmatch(text)
        ):
            emphasized.add(element.id)
    for element_id in _crowded_label_ids(elements, enlarged_styles):
        del enlarged[element_id]
    enlarged.update(_chapter_numbers(elements, large_numbers, enlarged))
    emphasized = _without_emphasized_blocks(elements, emphasized)
    found = {*enlarged, *emphasized}
    excluded = (
        _side_by_side_ids_on_drawn_pages(elements, enlarged, emphasized, body)
        | _ids_continued_by_a_comma(elements, found)
        | _ids_that_are_not_headings(elements, found)
    )
    # 꼬리표는 남은 제목 위에 놓인 것만 뺀다. 빠진 후보(단 제목 아래 큰 본문)는 표제가 아니다.
    titles = {element_id: size for element_id, size in enlarged.items() if element_id not in excluded}
    excluded |= _kicker_ids(elements, titles)
    return _with_heading_levels(elements, enlarged, emphasized, excluded)


def headings_from_candidates(
    elements: Sequence[Element], enlarged: dict[str, float], emphasized: set[str]
) -> list[Element]:
    """본문보다 큰 후보(요소 id → 크기)와 굵은 후보에서 표 머리글·목차·머리말·강조 묶음을 빼고 크기 차례로 등급을 매긴다."""
    emphasized = _without_emphasized_blocks(elements, emphasized)
    found = {*enlarged, *emphasized}
    excluded = _side_by_side_ids(elements, found) | _ids_that_are_not_headings(elements, found)
    return _with_heading_levels(elements, enlarged, emphasized, excluded)


def _ids_that_are_not_headings(elements: Sequence[Element], found: set[str]) -> set[str]:
    """목차 줄, 쪽 머리말, 그림·표 설명의 나머지, 문장 줄의 조각인 후보."""
    return (
        _table_of_contents_ids(elements, found)
        | _top_row_side_by_side_ids(elements, found)
        | _caption_continuation_ids(elements, found)
        | _line_fragment_ids(elements, found)
    )


def _with_heading_levels(
    elements: Sequence[Element], enlarged: dict[str, float], emphasized: set[str], excluded: set[str]
) -> list[Element]:
    enlarged = {element_id: size for element_id, size in enlarged.items() if element_id not in excluded}
    emphasized = emphasized - excluded
    levels = {size: order + 1 for order, size in enumerate(sorted(set(enlarged.values()), reverse=True))}
    emphasized_level = len(levels) + 1

    def with_heading(element: Element) -> Element:
        if element.id in enlarged:
            level = levels[enlarged[element.id]]
        elif element.id in emphasized:
            level = emphasized_level
        else:
            return element
        heading = HeadingInfo(min(level, _MAX_HEADING_LEVEL), HeadingSource.FONT_EMPHASIS)
        return replace(element, kind=Kind.HEADING, heading=heading)

    return [with_heading(element) for element in elements]
