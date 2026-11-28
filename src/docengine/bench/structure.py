"""파싱 품질 척도(PQ-01~05): 제목 F1, 표 칸 일치, 글자 재현(차례대로), 읽는 차례. 정의는 docs/spec/parse-quality.md.

정답과 예측은 같은 블록 형식(parse-gold/1의 blocks)으로 받는다. 이 모듈은 docengine 정본을 읽지 않는다.
"""

from __future__ import annotations

import bisect
import collections
import re
import statistics
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from docengine.bench.metrics import lcs_length

#: 읽는 차례 고정점의 글자 수. 검증 안 됨: 짧은 제목(6글자)도 고정점을 갖고 긴 문서에서도 유일한 묶음이 남도록 고른 값.
ANCHOR_LETTERS = 6
#: 블록마다 고정점 후보로 볼 시작 위치 수. 긴 문서의 메모리를 묶으려는 상한이다. 검증 안 됨: 고른 값.
ANCHORS_PER_BLOCK = 8
#: 숫자로 읽은 두 칸 값의 계산 오차 허용(상대). 검증 안 됨: 부동소수 저장 오차만 흡수하려고 고른 값.
NUMBER_TOLERANCE = 1e-9
_NUMBER_JUNK = re.compile(r"[,\s$€£₩¥]")


@dataclass(frozen=True)
class TableCell:
    row: int
    col: int
    row_span: int
    col_span: int
    text: str


@dataclass(frozen=True)
class Block:
    kind: str
    text: str = ""
    level: int | None = None
    cells: tuple[TableCell, ...] = ()


def blocks_from_json(rows: Iterable[Mapping[str, Any]]) -> list[Block]:
    blocks = []
    for row in rows:
        if row["kind"] == "table":
            cells = tuple(TableCell(*cell) for cell in row["cells"])
            blocks.append(Block("table", cells=cells))
        else:
            blocks.append(Block(row["kind"], row["text"], row.get("level")))
    return blocks


def block_text(block: Block) -> str:
    """글자 재현·읽는 차례가 보는 블록 글. 표는 숫자가 아닌 칸을 (행, 열) 차례로 이어 붙인다.

    숫자 칸은 저장 값과 표시 값(반올림·자릿수)이 달라 글자로 맞대면 표시 형식을 오류로 센다. 그 값은 표 칸 일치가 본다.
    """
    if block.kind != "table":
        return block.text
    cells = sorted(block.cells, key=lambda cell: (cell.row, cell.col))
    return "\n".join(cell.text for cell in cells if _number(cell.text) is None)


def text_key(text: str) -> str:
    """NFKC 정규화, 공백 제거, 대소문자 무시."""
    return "".join(unicodedata.normalize("NFKC", text).split()).casefold()


def letter_stream(text: str) -> str:
    """글자 재현·읽는 차례가 보는 글자: NFKC 정규화 뒤 str.isalnum()이 참인 글자."""
    return "".join(char for char in unicodedata.normalize("NFKC", text) if char.isalnum())


# --- PQ-01·02 제목 F1 ---------------------------------------------------------------------------------


@dataclass
class HeadingScore:
    gold: int = 0
    found: int = 0
    text_hit: int = 0
    level_hit: int = 0
    missed: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    #: 글은 맞았지만 단계가 다른 제목: (글, 정답 단계, 예측 단계).
    wrong_level: list[tuple[str, int, int]] = field(default_factory=list)

    @property
    def text_f1(self) -> float | None:
        return _f1(self.text_hit, self.gold, self.found)

    @property
    def level_f1(self) -> float | None:
        return _f1(self.level_hit, self.gold, self.found)


def _f1(hit: float, gold: int, found: int) -> float | None:
    return 2 * hit / (gold + found) if gold + found else None


def heading_score(gold: Sequence[Block], predicted: Sequence[Block]) -> HeadingScore:
    """정답 제목과 예측 제목을 글(text_key)의 다중집합으로 맞댄다. 단계 일치는 (글, 단계) 다중집합의 교집합이다."""
    gold_heads = [(text_key(b.text), b.level or 0, b.text) for b in gold if b.kind == "heading" and text_key(b.text)]
    found_heads = [
        (text_key(b.text), b.level or 0, b.text) for b in predicted if b.kind == "heading" and text_key(b.text)
    ]
    gold_text = collections.Counter(key for key, _, _ in gold_heads)
    found_text = collections.Counter(key for key, _, _ in found_heads)
    gold_level = collections.Counter((key, level) for key, level, _ in gold_heads)
    found_level = collections.Counter((key, level) for key, level, _ in found_heads)
    score = HeadingScore(
        gold=len(gold_heads),
        found=len(found_heads),
        text_hit=sum((gold_text & found_text).values()),
        level_hit=sum((gold_level & found_level).values()),
    )
    unmatched_found = found_text - gold_text
    unmatched_gold = gold_text - found_text
    score.missed = [text for key, _, text in gold_heads if _take(unmatched_gold, key)]
    score.extra = [text for key, _, text in found_heads if _take(unmatched_found, key)]
    found_levels: dict[str, list[int]] = collections.defaultdict(list)
    for key, level, _ in found_heads:
        found_levels[key].append(level)
    for key, level, text in gold_heads:
        if found_levels.get(key) and level not in found_levels[key]:
            score.wrong_level.append((text, level, found_levels[key][0]))
    return score


def _take(counter: collections.Counter[Any], key: Any) -> bool:
    if counter[key] > 0:
        counter[key] -= 1
        return True
    return False


# --- PQ-03 표 칸 일치 ----------------------------------------------------------------------------------


def _number(text: str) -> tuple[float, float] | None:
    """(값, 반올림 허용 폭). 허용 폭은 적힌 소수 자릿수의 반 단위다(「8.38」이면 0.005, 「2.6%」면 0.0005)."""
    cleaned = _NUMBER_JUNK.sub("", unicodedata.normalize("NFKC", text))
    scale = 1.0
    if cleaned.endswith("%"):
        cleaned, scale = cleaned[:-1], 0.01
    try:
        value = float(cleaned)
    except ValueError:
        return None
    mantissa = cleaned.lower().split("e")[0]
    decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
    return value * scale, 0.5 * 10.0**-decimals * scale


def same_cell_text(gold: str, predicted: str) -> bool:
    """칸 글이 같다: text_key가 같거나, 둘 다 숫자로 읽히고 자릿수가 적은 쪽으로 반올림한 값이 같다(표시 형식 차이)."""
    if text_key(gold) == text_key(predicted):
        return True
    a, b = _number(gold), _number(predicted)
    if a is None or b is None:
        return False
    allowed = max(a[1], b[1]) + NUMBER_TOLERANCE * max(abs(a[0]), abs(b[0]), 1.0)
    return abs(a[0] - b[0]) <= allowed


#: 칸 위치 맞춤 후보로 볼 이동량 수(같은 글 칸 쌍에서 나온 이동량의 많은 차례). 검증 안 됨: 고른 값.
ALIGNMENT_CANDIDATES = 5
CellKey = tuple[int, int, int, int]


def _scored_cells(cells: Sequence[TableCell]) -> dict[CellKey, str]:
    """채점하는 칸: 글이 있거나 병합한 칸. 키는 (행, 열, 행 병합, 열 병합)이다."""
    return {
        (c.row, c.col, c.row_span, c.col_span): c.text
        for c in cells
        if text_key(c.text) or c.row_span > 1 or c.col_span > 1
    }


def _offsets(gold: dict[CellKey, str], found: dict[CellKey, str]) -> list[tuple[int, int]]:
    """정답 칸 위치에 더할 (행, 열) 이동량 후보. 첫째는 채점 칸의 맨 위·맨 왼쪽을 맞추는 값,
    나머지는 글이 같은 칸 쌍이 가리키는 이동량이다(가장자리 칸 하나가 빠져도 표 전체가 밀리지 않게)."""
    first = (
        min(k[0] for k in found) - min(k[0] for k in gold),
        min(k[1] for k in found) - min(k[1] for k in gold),
    )
    positions: dict[str, list[CellKey]] = collections.defaultdict(list)
    for key, text in found.items():
        if text_key(text):
            positions[text_key(text)].append(key)
    votes: collections.Counter[tuple[int, int]] = collections.Counter()
    for key, text in gold.items():
        for other in positions.get(text_key(text), [])[:3]:
            votes[(other[0] - key[0], other[1] - key[1])] += 1
    return [first, *(offset for offset, _ in votes.most_common(ALIGNMENT_CANDIDATES) if offset != first)]


@dataclass(frozen=True)
class TablePair:
    gold: int
    predicted: int
    #: 칸 위치·병합만 본 F1.
    structure: float
    #: 칸 위치·병합·글을 함께 본 F1(PQ-03).
    content: float


def table_pair(gold: Sequence[TableCell], predicted: Sequence[TableCell]) -> tuple[float, float]:
    """(구조 F1, 내용 F1). 칸 키가 같으면 구조가 맞고 글까지 같으면 내용이 맞다. 이동량 후보 가운데 내용이 가장 많이 맞는 것을 쓴다."""
    a, b = _scored_cells(gold), _scored_cells(predicted)
    if not a and not b:
        return 1.0, 1.0
    total = len(a) + len(b)
    if not a or not b:
        return 0.0, 0.0
    best = (0, 0)
    for rows, cols in _offsets(a, b):
        moved = {(r + rows, c + cols, rs, cs): text for (r, c, rs, cs), text in a.items()}
        common = moved.keys() & b.keys()
        same = sum(same_cell_text(moved[key], b[key]) for key in common)
        best = max(best, (same, len(common)))
    return 2 * best[1] / total, 2 * best[0] / total


@dataclass
class TableScore:
    gold: int = 0
    found: int = 0
    pairs: list[TablePair] = field(default_factory=list)

    @property
    def slots(self) -> int:
        """분모: 정답 표 수와 예측 표 수 가운데 큰 값. 못 찾은 표와 없는 표를 만든 것이 모두 0점이다."""
        return max(self.gold, self.found)

    @property
    def content_sum(self) -> float:
        return sum(pair.content for pair in self.pairs)

    @property
    def structure_sum(self) -> float:
        return sum(pair.structure for pair in self.pairs)


def table_score(gold: Sequence[Block], predicted: Sequence[Block]) -> TableScore:
    """정답 표와 예측 표를 내용 F1이 큰 쌍부터 하나씩 맺는다(탐욕 정합). 맺지 못한 표는 0점이다."""
    gold_tables = [block.cells for block in gold if block.kind == "table"]
    found_tables = [block.cells for block in predicted if block.kind == "table"]
    candidates = []
    for i, gold_cells in enumerate(gold_tables):
        for j, found_cells in enumerate(found_tables):
            structure, content = table_pair(gold_cells, found_cells)
            if structure > 0 or content > 0:
                candidates.append((-content, -structure, i, j))
    candidates.sort()
    used_gold: set[int] = set()
    used_found: set[int] = set()
    score = TableScore(len(gold_tables), len(found_tables))
    for content, structure, i, j in candidates:
        if i in used_gold or j in used_found:
            continue
        used_gold.add(i)
        used_found.add(j)
        score.pairs.append(TablePair(i, j, -structure, -content))
    score.pairs.sort(key=lambda pair: pair.gold)
    return score


# --- PQ-04 글자 재현(차례대로) -------------------------------------------------------------------------


def document_letters(blocks: Sequence[Block]) -> str:
    return "".join(letter_stream(block_text(block)) for block in blocks)


def ordered_letter_recall(gold: Sequence[Block], predicted: Sequence[Block]) -> tuple[int, int]:
    """(차례대로 맞은 글자 수, 정답 글자 수). 맞은 글자는 두 글자 열의 최장 공통 부분열이다."""
    reference = document_letters(gold)
    return lcs_length(reference, document_letters(predicted)), len(reference)


# --- PQ-05 읽는 차례 ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderScore:
    #: 정답 블록 가운데 글자가 ANCHOR_LETTERS 이상인 블록 수.
    eligible: int
    #: 예측 글에서 자리를 찾은 블록 수(분모).
    located: int
    #: 자리를 찾은 블록 가운데 정답 차례를 지킨 가장 긴 부분열의 길이(분자).
    in_order: int


def _gram_counts(stream: str, wanted: set[str], k: int) -> collections.Counter[str]:
    counts: collections.Counter[str] = collections.Counter()
    for start in range(len(stream) - k + 1):
        gram = stream[start : start + k]
        if gram in wanted:
            counts[gram] += 1
    return counts


def _lis_length(values: Sequence[float]) -> int:
    tails: list[float] = []
    for value in values:
        index = bisect.bisect_left(tails, value)
        if index == len(tails):
            tails.append(value)
        else:
            tails[index] = value
    return len(tails)


def reading_order(gold: Sequence[Block], predicted: Sequence[Block], k: int = ANCHOR_LETTERS) -> OrderScore:
    """정답 블록마다 정답·예측 글 모두에서 한 번만 나오는 k글자 묶음(고정점)으로 예측 글 속 자리를 찾고,
    자리 차례가 정답 차례와 맞는 가장 긴 부분열의 비율을 낸다. 고정점이 없는 블록은 분모에서 뺀다."""
    gold_blocks = [letter_stream(block_text(block)).casefold() for block in gold]
    stream = "".join(letter_stream(block_text(block)).casefold() for block in predicted)
    starts: list[list[str]] = []
    for letters in gold_blocks:
        positions = range(len(letters) - k + 1)
        step = max(1, len(positions) // ANCHORS_PER_BLOCK)
        starts.append([letters[i : i + k] for i in positions[::step][:ANCHORS_PER_BLOCK]])
    wanted = {gram for grams in starts for gram in grams}
    gold_counts = _gram_counts("\x00".join(gold_blocks), wanted, k)
    found_counts = _gram_counts(stream, wanted, k)
    unique = {gram for gram in wanted if gold_counts[gram] == 1 and found_counts[gram] == 1}
    where = {stream[i : i + k]: i for i in range(len(stream) - k + 1) if stream[i : i + k] in unique}
    located: list[float] = []
    for grams in starts:
        found = [where[gram] for gram in grams if gram in where]
        if found:
            located.append(statistics.median(found))
    eligible = sum(1 for letters in gold_blocks if len(letters) >= k)
    return OrderScore(eligible, len(located), _lis_length(located))
