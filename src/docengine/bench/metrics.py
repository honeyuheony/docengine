"""요구사항 정의서 16.3절 지표. 지표 하나에 함수 하나를 두고, 독스트링 첫 줄에 16.3의 정의를 옮긴다."""

from __future__ import annotations

import collections
import difflib
import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from docengine.bench.reference import Placed, ReferenceChar, ReferencePage, edge_chars, merge_effect_strikes
from docengine.bench.result import Box, EngineGlyph, EnginePage, EngineResult, Rect

#: 16.3 무결 문서: 글자 재현율(차례 무관) 하한.
RECALL_MIN = 0.95
#: 16.3 무결 문서: 겹침으로 볼 세로 겹침 비율(글자 높이 기준).
OVERLAP_HEIGHT_RATIO = 0.3
#: 16.3 글자 원점 일치 허용 오차(pt). rea-hwp bench accuracy.TOLERANCE_PT와 같다.
ORIGIN_TOLERANCE_PT = 1.0
#: 16.3 잉크 F1: 밝기 이 값 미만이 잉크다.
INK_BRIGHTNESS = 160
#: 16.3 잉크 F1: 상대 잉크를 찾는 거리(화소).
INK_TOLERANCE_PX = 2
#: 한글 수식 글꼴 접두어(rea-hwp bench breakage.EQUATION_GLYPH_FIELDS). 이 글꼴 글자는 쪽 밖 넘침에서 뺀다.
EQUATION_FONTS = ("HYHWPEQ", "HANCOMEQN")
#: 정답 짝이 없는 출력 글자의 「제자리」 문턱: max(5pt, 글자 크기 × 0.1)(rea-hwp bench breakage).
SAME_PLACE_PT = 5.0
SAME_PLACE_SIZE_RATIO = 0.1
#: 정답 비트맵이 같은 쪽 출력 그림으로 이 비율 넘게 덮이면 그림이 있다고 본다. 검증 안 됨: docs/m0/h1-integrity.md의 표본 몇 쪽으로 정한 값.
IMAGE_COVER_RATIO = 0.5
IMAGE_GRID = 10
#: 정답 글자 상자와 이 비율 넘게 겹치고 높이가 그 글자의 GLYPH_IMAGE_HEIGHT배 이하인 비트맵은 글자 대신 찍은 비트맵이다. 검증 안 됨: 표본 하나로 정한 값.
GLYPH_IMAGE_COVER = 0.5
GLYPH_IMAGE_HEIGHT = 2.0
#: 다른 쪽에서 같은 그림을 찾을 때 폭·높이 허용 차(pt와 비율 가운데 큰 값). 검증 안 됨: 임의로 정한 값.
IMAGE_SIZE_SLACK_PT = 5.0
IMAGE_SIZE_SLACK_RATIO = 0.1
#: 폭이나 높이가 이 값(pt) 미만인 정답 비트맵은 보이지 않으므로 그림으로 세지 않는다(56644.xlsx의 폭 0 그림이 0.000061pt로 찍힘).
INVISIBLE_IMAGE_PT = 1.0
#: 쪽 밖 넘침을 정답 글자와 맞댈 때 가장자리를 따라 잰 위치 차의 상한(쪽 변 길이 비율). 측정함: Tables.xlsx 7쪽 상자 가운데 위치 차 0.0052, 0.02는 그 네 배 가까이로 정했다(추측함).
OVERFLOW_EDGE_SLACK = 0.02

CONDITIONS = ("render", "page_count", "recall", "overflow", "image_missing", "overlap")
JUDGMENT_CHANGES = (
    "그림 누락: 화소가 모두 밝기 250 이상이거나 소프트 마스크가 모두 투명한 정답 비트맵은 보이지 않으므로 그림으로 세지 않는다.",
    "그림 누락: 출력이 정답 비트맵 안에 정답과 짝이 없는 글자를 그렸으면, 한글이 글을 비트맵으로 찍은 자리로 본다. 이전에는 비트맵 안에 정답 글자가 하나도 없을 때만 그렇게 봤다.",
    "그림 누락: 정답 글자나 출력 글자의 상자와 닿고 폭·높이가 그 글자 크기의 두 배 이하인 정답 비트맵은 글자 대신 찍은 비트맵으로 본다.",
    "그림 누락: 같은 쪽에서 있다고 판정한 다른 정답 비트맵과 크기가 같은 비트맵은 반사·그림자 같은 효과 사본으로 보고 누락으로 세지 않는다.",
    "그림 누락: 쪽 그림 목록에 없고 쪽 리소스의 tiling pattern 안 그림과 크기가 같은 정답 비트맵은 그림이 아니라 채우기 무늬로 보고 누락으로 세지 않는다(pattern_images). 무늬 자체가 빠졌는지는 잉크 F1이 본다.",
    "그림 누락: 빈 비트맵 여부는 쪽 내용 스트림의 그림 그리기(Do) 차례를 정답 비트맵 차례와 짝지어 그 비트맵의 xref로 정한다. 이전에는 화소 크기가 같은 그림이 모두 빈 것일 때만 빈 것으로 봤다. 개수나 크기가 맞지 않는 쪽(Form XObject·인라인 그림 등)은 이전 방식대로 본다.",
    "겹침: 두 글자가 모두 수식 글꼴이면 같은 수식 안의 배치로 보고 세지 않는다. 수식 글자와 일반 글자의 겹침은 그대로 센다.",
    "잉크 F1: MuPDF SVG 래스터화는 clip-path를 무시하므로, 사각형 clipPath 안의 그림은 잘린 범위만 남긴 그림으로 바꿔 브라우저처럼 잘린 모양으로 센다. 사각형이 아닌 clipPath는 그대로 둔다.",
    "그림 누락(2026-12-09, xlsxview13): 폭이나 높이가 1pt 미만인 정답 비트맵은 보이지 않으므로 그림으로 세지 않는다. 이전에는 폭이나 높이가 0 이하일 때만 뺐다(56644.xlsx의 폭 0 그림이 0.000061pt 비트맵으로 찍힘).",
    "넘침(2026-12-09, xlsxview13): 쪽 밖으로 나간 출력 글자라도, 정답 같은 쪽의 같은 글자가 같은 가장자리 밖으로 나가 있고 가장자리를 따라 잰 위치가 쪽 변 길이의 2% 안이면 정답에도 있는 넘침이므로 세지 않는다. 정답 글자는 쪽 상자 자르기를 끄고 그 쪽만 다시 읽어 찾는다(MuPDF 기본 읽기는 자르기 경로에 가린 글자를 뺀다). 정답 PDF는 인쇄 배율을 쪽 크기로 나타내므로 위치는 쪽 크기 비율로 비교한다(Tables.xlsx 7쪽: 앞 가로 쪽 칸에서 넘친 글이 Excel과 LibreOffice 모두 쪽 왼쪽 가장자리에 걸림).",
    "그림 누락(2026-12-09, pptxview14): 정답 쪽의 shading(그라데이션) 채우기는 비트맵이 아니므로 그림으로 세지 않는다(shading_images). MuPDF get_image_info가 화소 자료 없이(size 0) 채운 범위를 그림처럼 알려, 출력이 같은 그라데이션을 벡터로 그려도 누락으로 셌다(tdf105739.pptx 슬라이드 배경). 채우기 차이는 잉크 F1이 본다.",
    "정답 글자 읽기(2026-12-09, pptxview14): 정답 PDF의 사설 영역 글자를 출력 글자와 같은 규칙(canonical_result.symbol_text: 기호 글꼴 U+F020~F0FF는 cp1252 글자, 평면 15는 U+F000)으로 읽는다. 이전에는 출력만 바꿔 Office 정답의 Symbol 글자(예: U+F03D)와 짝짓지 못했고, 짝 없는 글자의 겹침을 정답 쌍과 비교하지 못해 겹침으로 셌다(tdf169088.pptx 수식 q=1). 한글 정답 PDF는 이미 cp1252 글자를 낸다.",
)


@dataclass(frozen=True)
class Ratio:
    hit: int
    total: int

    @property
    def value(self) -> float | None:
        return self.hit / self.total if self.total else None

    def __add__(self, other: Ratio) -> Ratio:
        return Ratio(self.hit + other.hit, self.total + other.total)


@dataclass(frozen=True)
class PageBreakMatch:
    ratio: Ratio
    first_mismatch: int | None


@dataclass(frozen=True)
class InkMask:
    """화소마다 1(잉크) 또는 0인 바이트를 행 순서로 담는다."""

    width: int
    height: int
    pixels: bytes

    @classmethod
    def from_rows(cls, rows: Sequence[str]) -> InkMask:
        return cls(len(rows[0]) if rows else 0, len(rows), bytes(char == "#" for row in rows for char in row))

    @classmethod
    def from_gray(cls, samples: bytes, width: int, height: int, stride: int) -> InkMask:
        table = bytes(int(value < INK_BRIGHTNESS) for value in range(256))
        rows = (samples[row * stride : row * stride + width].translate(table) for row in range(height))
        return cls(width, height, b"".join(rows))


@dataclass(frozen=True)
class InkScore:
    reference_ink: int = 0
    reference_hit: int = 0
    rendered_ink: int = 0
    rendered_hit: int = 0

    def __add__(self, other: InkScore) -> InkScore:
        return InkScore(
            self.reference_ink + other.reference_ink,
            self.reference_hit + other.reference_hit,
            self.rendered_ink + other.rendered_ink,
            self.rendered_hit + other.rendered_hit,
        )

    @property
    def recall(self) -> float:
        return self.reference_hit / self.reference_ink if self.reference_ink else 1.0

    @property
    def precision(self) -> float:
        return self.rendered_hit / self.rendered_ink if self.rendered_ink else 1.0

    @property
    def f1(self) -> float:
        total = self.recall + self.precision
        return 2 * self.recall * self.precision / total * 100 if total else 0.0


@dataclass
class IntegrityVerdict:
    conditions: dict[str, bool | None]
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(self.conditions.values())


def letters(chars: Iterable[str]) -> list[str]:
    """16.3의 「글자·숫자」: str.isalnum()이 참인 한 글자. 기호·공백은 뺀다(rea-hwp bench accuracy.letters와 같음)."""
    return [c for c in chars if len(c) == 1 and c.isalnum()]


def lcs_length(a: Sequence[str], b: Sequence[str]) -> int:
    """최장 공통 부분열 길이. 비트 병렬 방식(Hyyrö 2004)이라 O(len(a)·len(b)/워드 크기)다."""
    if len(a) > len(b):
        a, b = b, a
    if not a:
        return 0
    masks: dict[str, int] = collections.defaultdict(int)
    for index, char in enumerate(b):
        masks[char] |= 1 << index
    full = (1 << len(b)) - 1
    row = full
    for char in a:
        matched = row & masks.get(char, 0)
        row = ((row + matched) | (row - matched)) & full
    return len(b) - row.bit_count()


def ordered_char_recall(reference: Sequence[str], rendered: Sequence[str]) -> Ratio:
    """16.3 글자 재현율(차례대로): 정답 PDF의 글자·숫자를 출력과 순서대로 맞댄(최장 공통 부분열) 수 ÷ 정답 글자 수. 기호·공백은 뺀다."""
    reference_letters = letters(reference)
    return Ratio(lcs_length(reference_letters, letters(rendered)), len(reference_letters))


def unordered_char_recall(reference: Sequence[str], rendered: Sequence[str]) -> Ratio:
    """무결 문서 조건의 글자 재현율(차례 무관): 문서 전체 글자·숫자 다중집합의 교집합 크기 ÷ 정답 글자 수."""
    reference_counts = collections.Counter(letters(reference))
    common = reference_counts & collections.Counter(letters(rendered))
    return Ratio(sum(common.values()), sum(reference_counts.values()))


def pair_chars(reference: Sequence[Placed], rendered: Sequence[Placed]) -> dict[int, int]:
    """정답 번호 → 출력 번호. 글자 열 정렬 뒤 남은 글자는 1pt 안 같은 글자와 맺는다(rea-hwp bench pair_chars)."""
    matcher = difflib.SequenceMatcher(None, [c.char for c in reference], [c.char for c in rendered], autojunk=False)
    pairs = {block.a + k: block.b + k for block in matcher.get_matching_blocks() for k in range(block.size)}
    used = set(pairs.values())
    remaining: dict[str, list[int]] = collections.defaultdict(list)
    for index, char in enumerate(rendered):
        if index not in used:
            remaining[char.char].append(index)
    for a, char in enumerate(reference):
        if a in pairs:
            continue
        candidates = remaining.get(char.char, [])
        best = min(candidates, key=lambda b: _distance(rendered[b], char), default=None)
        if best is not None and _distance(rendered[best], char) <= ORIGIN_TOLERANCE_PT:
            candidates.remove(best)
            pairs[a] = best
    return pairs


def _distance(first: Placed, second: Placed) -> float:
    return math.dist((first.x, first.y), (second.x, second.y))


def glyph_origin_match(reference: Sequence[Sequence[Placed]], rendered: Sequence[Sequence[Placed]]) -> Ratio:
    """16.3 글자 원점 일치: 정답 PDF의 공백 아닌 글자 전체를 분모로, 짝지어진 출력 글자의 원점이 가로·세로 1pt 안에 드는 비율(rea-hwp bench의 방식)."""
    # rea-hwp bench 방식대로 두 원점 사이 거리 ≤ 1pt로 판정한다(가로·세로 각각 1pt보다 조금 엄격하다).
    within = total = 0
    for index, reference_page in enumerate(reference):
        output = rendered[index] if index < len(rendered) else []
        total += len(reference_page)
        pairs = pair_chars(reference_page, output)
        within += sum(_distance(reference_page[a], output[b]) <= ORIGIN_TOLERANCE_PT for a, b in pairs.items())
    return Ratio(within, total)


def page_break_match(reference: Sequence[Sequence[str]], rendered: Sequence[Sequence[str]]) -> PageBreakMatch:
    """16.3 쪽 나눔 일치율: 쪽마다 첫 글자와 마지막 글자가 정답 PDF와 같은 쪽의 비율. 처음 어긋난 쪽 번호를 함께 기록한다."""
    matched, first_mismatch = 0, None
    pages = max(len(reference), len(rendered))
    for number, (expected, actual) in enumerate(itertools.zip_longest(reference, rendered), start=1):
        same = (
            expected is not None and actual is not None and (expected[:1], expected[-1:]) == (actual[:1], actual[-1:])
        )
        matched += same
        if not same and first_mismatch is None:
            first_mismatch = number
    return PageBreakMatch(Ratio(matched, pages), first_mismatch)


def integrity_ratio(statuses: Sequence[str]) -> Ratio:
    """16.3 무결 문서 비율: 무결 문서 수 ÷ 묶음 문서 수. 검사불가 문서는 분모에 넣고 분자에서 뺀다."""
    return Ratio(sum(status == "pass" for status in statuses), len(statuses))


def _dilated(bits: int, row_bytes: int) -> int:
    across = bits
    for step in range(1, INK_TOLERANCE_PX + 1):
        across |= (bits << 8 * step) | (bits >> 8 * step)
    spread = across
    for step in range(1, INK_TOLERANCE_PX + 1):
        spread |= (across << 8 * step * row_bytes) | (across >> 8 * step * row_bytes)
    return spread


def _as_int(ink: InkMask, row_bytes: int, height: int) -> int:
    pad = bytes(INK_TOLERANCE_PX)
    rows = [
        pad + ink.pixels[row * ink.width : (row + 1) * ink.width] + bytes(row_bytes - INK_TOLERANCE_PX - ink.width)
        for row in range(ink.height)
    ]
    rows += [bytes(row_bytes)] * (height - ink.height)
    return int.from_bytes(b"".join(rows), "big")


def _page_ink(reference: InkMask | None, rendered: InkMask | None) -> InkScore:
    if reference is None or rendered is None:
        present = reference or rendered
        ink = sum(present.pixels) if present else 0
        return InkScore(reference_ink=ink) if reference is not None else InkScore(rendered_ink=ink)
    # 화소 하나를 한 바이트(0 또는 1)로 둔 큰 정수에서 자리 이동으로 2화소 팽창을 만든다. 행 양끝에 빈 화소를 두어 행이 섞이지 않는다.
    row_bytes = max(reference.width, rendered.width) + 2 * INK_TOLERANCE_PX
    height = max(reference.height, rendered.height)
    expected, actual = _as_int(reference, row_bytes, height), _as_int(rendered, row_bytes, height)
    return InkScore(
        reference_ink=expected.bit_count(),
        reference_hit=(expected & _dilated(actual, row_bytes)).bit_count(),
        rendered_ink=actual.bit_count(),
        rendered_hit=(actual & _dilated(expected, row_bytes)).bit_count(),
    )


def ink_f1(reference: Sequence[InkMask], rendered: Sequence[InkMask]) -> InkScore:
    """16.3 잉크 F1: 쪽을 96dpi로 그려 밝기 160 미만 점을 잉크로 보고, 2px 안에 상대 잉크가 있는 비율로 재현율·정밀도를 구해 조화 평균한 값에 100을 곱한 값(0~100). 대상 문서의 전체 쪽을 합산한다."""
    # 「2px 안」은 가로·세로 각각 2화소 안(5×5 정사각형)으로 판정한다.
    total = InkScore()
    for expected, actual in itertools.zip_longest(reference, rendered):
        total += _page_ink(expected, actual)
    return total


@dataclass(frozen=True)
class _Kept:
    char: str
    x: float
    y: float
    glyph: EngineGlyph


def _is_equation(glyph: EngineGlyph) -> bool:
    return glyph.font.upper().startswith(EQUATION_FONTS)


def _overlaps_beyond_ratio(first: Box, second: Box) -> bool:
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    lower = min(first[3] - first[1], second[3] - second[1])
    return width > 0 and height > OVERLAP_HEIGHT_RATIO * lower


def _moved(box: Box, dx: float, dy: float) -> Box:
    return (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)


def _nearest_same_char(reference: Sequence[ReferenceChar], char: _Kept) -> int | None:
    limit = max(SAME_PLACE_PT, char.glyph.size * SAME_PLACE_SIZE_RATIO)
    best, best_distance = None, None
    for index, candidate in enumerate(reference):
        if candidate.char != char.char:
            continue
        distance = _distance(candidate, char)
        if distance <= limit and (best_distance is None or distance < best_distance):
            best, best_distance = index, distance
    return best


def _page_overlaps(kept: Sequence[_Kept], reference: Sequence[ReferenceChar]) -> dict[str, Any]:
    """서로 다른 줄의 글자 상자가 높이 30% 넘게 겹치는 쌍 가운데, 정답의 같은 쌍은 겹치지 않는 것을 센다."""
    to_reference = {b: a for a, b in pair_chars(reference, kept).items()}
    for b, char in enumerate(kept):
        if b not in to_reference:
            found = _nearest_same_char(reference, char)
            if found is not None:
                to_reference[b] = found
    grid: dict[tuple[int, int], list[int]] = collections.defaultdict(list)
    for b, char in enumerate(kept):
        box = char.glyph.box
        if box is None or box[2] <= box[0] or box[3] <= box[1]:
            continue
        for gx in range(int(box[0] // 20), int(box[2] // 20) + 1):
            for gy in range(int(box[1] // 20), int(box[3] // 20) + 1):
                grid[gx, gy].append(b)
    counts: dict[str, Any] = {"overlap": 0, "overlap_unpaired": 0, "overlap_equation": 0, "examples": []}
    seen: set[tuple[int, int]] = set()
    for cell in grid.values():
        for i, b in enumerate(cell):
            for c in cell[i + 1 :]:
                key = (min(b, c), max(b, c))
                first, second = kept[b].glyph, kept[c].glyph
                if key in seen or (first.line == second.line and first.line is not None):
                    continue
                seen.add(key)
                # 수식 글꼴 글자끼리는 같은 수식 안의 배치다. 늘린 가로줄(분수선·근호 윗줄)에 글자 몸통 상자를 씌워 생긴 오검출을 뺀다.
                if _is_equation(first) and _is_equation(second):
                    continue
                assert first.box is not None and second.box is not None
                if not _overlaps_beyond_ratio(first.box, second.box):
                    continue
                a_b, a_c = to_reference.get(b), to_reference.get(c)
                if a_b is not None and a_c is not None:
                    ref_b, ref_c = reference[a_b], reference[a_c]
                    moved_b = _moved(first.box, ref_b.x - kept[b].x, ref_b.y - kept[b].y)
                    moved_c = _moved(second.box, ref_c.x - kept[c].x, ref_c.y - kept[c].y)
                    if _overlaps_beyond_ratio(moved_b, moved_c):
                        continue
                else:
                    counts["overlap_unpaired"] += 1
                counts["overlap"] += 1
                counts["overlap_equation"] += _is_equation(first) or _is_equation(second)
                if len(counts["examples"]) < 2:
                    counts["examples"].append(f"{kept[b].char!r}·{kept[c].char!r} ({kept[b].x:.0f},{kept[b].y:.0f})")
    return counts


def _crossed_edges(box: Box, width: float, height: float) -> list[tuple[str, float]]:
    """상자가 넘은 가장자리마다 (가장자리, 그 가장자리를 따라 잰 상자 가운데 위치 ÷ 변 길이)."""
    y_share = (box[1] + box[3]) / 2 / height if height else 0.0
    x_share = (box[0] + box[2]) / 2 / width if width else 0.0
    edges = [("left", box[0] < 0, y_share), ("top", box[1] < 0, x_share)]
    edges += [("right", box[2] > width, y_share), ("bottom", box[3] > height, x_share)]
    return [(edge, position) for edge, crossed, position in edges if crossed]


def _also_outside_in_reference(char: _Kept, edges: list[tuple[str, float]], reference: ReferencePage | None) -> bool:
    if reference is None:
        return False
    outside = [
        _crossed_edges(other.box, reference.width, reference.height)
        for other in (*reference.chars, *edge_chars(reference))
        if other.char == char.char
    ]
    return all(
        any(edge == other_edge and abs(position - other_position) <= OVERFLOW_EDGE_SLACK
            for edges_of_other in outside for other_edge, other_position in edges_of_other)
        for edge, position in edges
    )  # fmt: skip


def _overflow(page: EnginePage, kept: Sequence[_Kept], reference: ReferencePage | None) -> tuple[int, int]:
    plain = equation = 0
    for char in kept:
        box = char.glyph.box
        if box is None:
            continue
        edges = _crossed_edges(box, page.width, page.height)
        if edges and not _also_outside_in_reference(char, edges, reference):
            if _is_equation(char.glyph):
                equation += 1
            else:
                plain += 1
    return plain, equation


def is_glyph_image(image: Rect, glyph_boxes: Sequence[Box]) -> bool:
    x, y, w, h = image
    covered, tallest = 0.0, 0.0
    for gx0, gy0, gx1, gy1 in glyph_boxes:
        ix = min(x + w, gx1) - max(x, gx0)
        iy = min(y + h, gy1) - max(y, gy0)
        if ix > 0 and iy > 0:
            covered += ix * iy
            tallest = max(tallest, gy1 - gy0)
    return covered > GLYPH_IMAGE_COVER * w * h and h <= GLYPH_IMAGE_HEIGHT * tallest


def _covered_share(image: Rect, covers: Sequence[Rect], page_width: float, page_height: float) -> float:
    x0, y0 = max(image[0], 0.0), max(image[1], 0.0)
    x1, y1 = min(image[0] + image[2], page_width), min(image[1] + image[3], page_height)
    if x1 <= x0 or y1 <= y0:
        return 1.0
    points = [
        (x0 + (x1 - x0) * (i + 0.5) / IMAGE_GRID, y0 + (y1 - y0) * (j + 0.5) / IMAGE_GRID)
        for i in range(IMAGE_GRID)
        for j in range(IMAGE_GRID)
    ]
    inside = sum(any(cx <= px <= cx + cw and cy <= py <= cy + ch for cx, cy, cw, ch in covers) for px, py in points)
    return inside / len(points)


def _inside(x: float, y: float, rect: Rect) -> bool:
    return rect[0] <= x <= rect[0] + rect[2] and rect[1] <= y <= rect[1] + rect[3]


def _same_size(first: Rect, second: Rect) -> bool:
    slack_w = max(IMAGE_SIZE_SLACK_PT, first[2] * IMAGE_SIZE_SLACK_RATIO)
    slack_h = max(IMAGE_SIZE_SLACK_PT, first[3] * IMAGE_SIZE_SLACK_RATIO)
    return abs(second[2] - first[2]) <= slack_w and abs(second[3] - first[3]) <= slack_h


def _touches(image: Rect, box: Box) -> bool:
    return min(image[0] + image[2], box[2]) > max(image[0], box[0]) and min(image[1] + image[3], box[3]) > max(
        image[1], box[1]
    )


def _is_glyph_sized(image: Rect, reference_page: ReferencePage, kept: Sequence[_Kept]) -> bool:
    """글자 상자와 닿고 폭·높이가 그 글자 크기의 GLYPH_IMAGE_HEIGHT배 이하인 비트맵. 정답 글자는 상자 높이, 출력 글자는 글자 크기를 쓴다."""
    sizes = [char.box[3] - char.box[1] for char in reference_page.chars if _touches(image, char.box)]
    sizes += [char.glyph.size for char in kept if char.glyph.box is not None and _touches(image, char.glyph.box)]
    limit = GLYPH_IMAGE_HEIGHT * max(sizes, default=0.0)
    return image[2] <= limit and image[3] <= limit


def _missing_images(
    result: EngineResult, reference: Sequence[ReferencePage], kept_pages: Sequence[Sequence[_Kept]]
) -> dict[str, Any]:
    """정답 PDF의 비트맵 가운데 그림인 것마다, 같은 쪽 출력 그림으로 덮이지 않고 크기가 같은 출력 그림도 없으면 누락이다."""
    # docs/m0/h1-integrity.md 측정 뒤 더한 판정: 빈 비트맵, 정답에 없는 출력 글이 든 비트맵, 글자 크기 비트맵, 효과 사본, tiling pattern 무늬는 그림이 아니다.
    all_rendered = [image for page in result.pages for image in page.images]
    missing: list[str] = []
    counts: collections.Counter[str] = collections.Counter()
    for index, reference_page in enumerate(reference):
        page = result.pages[index] if index < len(result.pages) else None
        kept = kept_pages[index] if index < len(kept_pages) else []
        glyph_boxes = [char.box for char in reference_page.chars]
        paired = set(pair_chars(reference_page.chars, kept).values())
        present: list[Rect] = []
        uncovered: list[Rect] = []
        for number, image in enumerate(reference_page.images):
            if image[2] < INVISIBLE_IMAGE_PT or image[3] < INVISIBLE_IMAGE_PT:
                continue
            if is_glyph_image(image, glyph_boxes):
                counts["glyph_images"] += 1
            elif number in reference_page.blank_images:
                counts["blank_images"] += 1
            elif number in reference_page.pattern_images:
                counts["pattern_images"] += 1
            elif number in reference_page.shading_images:
                counts["shading_images"] += 1
            elif page is not None and _covered_share(image, page.images, page.width, page.height) > IMAGE_COVER_RATIO:
                present.append(image)
            else:
                uncovered.append(image)
        for image in uncovered:
            x, y, w, h = image
            has_reference_text = any(_inside(char.x, char.y, image) for char in reference_page.chars)
            inside = [b for b, char in enumerate(kept) if _inside(char.x, char.y, image)]
            if inside and (not has_reference_text or any(b not in paired for b in inside)):
                counts["text_bitmaps"] += 1
            elif _is_glyph_sized(image, reference_page, kept):
                counts["glyph_sized_images"] += 1
            elif any(_same_size(image, original) for original in present):
                counts["effect_copies"] += 1
            elif not any(_same_size(image, other) for other in all_rendered):
                missing.append(f"{index + 1}쪽 ({x:.0f},{y:.0f}) {w:.0f}x{h:.0f}pt")
    return {"missing_images": missing} | {
        key: counts[key]
        for key in (
            "glyph_images",
            "blank_images",
            "pattern_images",
            "shading_images",
            "text_bitmaps",
            "glyph_sized_images",
            "effect_copies",
        )
    }


def integrity(result: EngineResult, reference: Sequence[ReferencePage]) -> IntegrityVerdict:
    """16.3 무결 문서: 그리기 성공, 쪽 수가 정답과 같음, 글자 재현율(차례 무관) 0.95 이상, 쪽 밖 넘침 0, 그림 누락 0, 겹침 0. 겹침은 서로 다른 줄의 글자 상자가 글자 높이의 30% 넘게 겹치는데 정답 PDF의 같은 글자 쌍은 겹치지 않는 경우다."""
    # 16.3 문장보다 정밀하게 판정한 곳은 JUDGMENT_CHANGES에 있다(그림 누락 여덟, 겹침 하나, 넘침 하나, 정답 글자 읽기 하나, docs/m0/h1-integrity.md의 오검출 대응).
    if not result.rendered:
        return IntegrityVerdict(dict.fromkeys(CONDITIONS, None) | {"render": False}, {"error": result.error})
    kept_pages = [
        merge_effect_strikes([_Kept(glyph.char, glyph.x, glyph.y, glyph) for glyph in page.glyphs])
        for page in result.pages
    ]
    recall = unordered_char_recall(
        [char.char for page in reference for char in page.chars],
        [char.char for page in kept_pages for char in page],
    )
    totals: collections.Counter[str] = collections.Counter()
    examples: list[str] = []
    for index, (page, kept) in enumerate(zip(result.pages, kept_pages, strict=True)):
        plain, equation = _overflow(page, kept, reference[index] if index < len(reference) else None)
        totals["overflow"] += plain
        totals["overflow_equation"] += equation
        overlaps = _page_overlaps(kept, reference[index].chars if index < len(reference) else ())
        examples += [f"{index + 1}쪽 {example}" for example in overlaps.pop("examples")]
        totals.update(overlaps)
    images = _missing_images(result, reference, kept_pages)
    recall_value = recall.value if recall.total else 1.0
    conditions: dict[str, bool | None] = {
        "render": True,
        "page_count": len(result.pages) == len(reference),
        "recall": recall_value is not None and recall_value >= RECALL_MIN,
        "overflow": totals["overflow"] == 0,
        "image_missing": not images["missing_images"],
        "overlap": totals["overlap"] == 0,
    }
    details: dict[str, Any] = {
        "recall": recall_value,
        "recall_letters": recall.total,
        "overflow": totals["overflow"],
        "overflow_equation": totals["overflow_equation"],
        "overlap": totals["overlap"],
        "overlap_unpaired": totals["overlap_unpaired"],
        "overlap_equation": totals["overlap_equation"],
        "overlap_examples": examples[:5],
        "missing_image_count": len(images["missing_images"]),
        "missing_images": images["missing_images"][:5],
        **{key: value for key, value in images.items() if key != "missing_images"},
    }
    return IntegrityVerdict(conditions, details)
