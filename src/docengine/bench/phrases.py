"""구절 적중률(TH-44): 문서마다 무작위 구절을 find_text → locate로 찾아, 그 상자가 정답 PDF 글자 상자를 IoU 0.5 이상으로 덮는 비율."""

import random
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any

from docengine.bench.reference import ReferencePage
from docengine.link import find_text, locate
from docengine.model import TEXT_BLOCK_KINDS, Canonical, iter_all_elements

#: 정의서 17절 TH-44 측정 방법의 「문서마다 무작위 구절 20개」.
PHRASES_PER_DOCUMENT = 20
#: 구절 하나의 공백 아닌 글자 수. 검증 안 됨: 한 줄 안에 들기 쉬운 길이로 정한 값.
PHRASE_LETTERS = 8
#: 정의서 17절 TH-44 「IoU 0.5 이상」.
MIN_IOU = 0.5
#: 구절을 고르는 시도 횟수 상한. 검증 안 됨: 짧은 문서에서 무한히 돌지 않게 정한 값.
MAX_ATTEMPTS = 400

Box = tuple[float, float, float, float]


def _folded(char: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", char) if not c.isspace())


def _reading_letters(canonical: Canonical) -> list[tuple[str, str, int]]:
    """find_text와 같은 차례(본문·각주의 문단·캡션)로 (정규화한 글자, 요소 id, 원래 글자 번호)."""
    document = canonical.document
    letters: list[tuple[str, str, int]] = []
    for element in iter_all_elements(type(document)(document.body, (), document.notes, (), 0.0)):
        if element.kind in TEXT_BLOCK_KINDS and element.text:
            for index, char in enumerate(element.text):
                letters.extend((folded, element.id, index) for folded in _folded(char))
    return letters


def sample_phrases(canonical: Canonical, seed: str) -> list[str]:
    """한 요소 안에서 공백 아닌 글자 PHRASE_LETTERS개로 된 구절 가운데, 문서에 한 번만 나오는 것을 seed로 고른다."""
    letters = _reading_letters(canonical)
    joined = "".join(char for char, _, _ in letters)
    texts = {e.id: e.text for e in iter_all_elements(canonical.document) if e.text}
    starts = [
        i for i in range(len(letters) - PHRASE_LETTERS + 1) if letters[i][1] == letters[i + PHRASE_LETTERS - 1][1]
    ]
    rng = random.Random(seed)
    phrases: list[str] = []
    for _ in range(MAX_ATTEMPTS):
        if len(phrases) == PHRASES_PER_DOCUMENT or not starts:
            break
        start = rng.choice(starts)
        wanted = joined[start : start + PHRASE_LETTERS]
        if joined.count(wanted) != 1:
            continue
        _, element_id, first = letters[start]
        last = letters[start + PHRASE_LETTERS - 1][2]
        phrase = texts[element_id][first : last + 1]
        if phrase not in phrases:
            phrases.append(phrase)
    return phrases


def _union(boxes: Iterable[Box]) -> Box:
    x0s, y0s, x1s, y1s = zip(*boxes, strict=True)
    return min(x0s), min(y0s), max(x1s), max(y1s)


def _boxes_by_page(page_boxes: Iterable[tuple[int, Box]]) -> dict[int, Box]:
    grouped: dict[int, list[Box]] = {}
    for page, box in page_boxes:
        grouped.setdefault(page, []).append(box)
    return {page: _union(boxes) for page, boxes in grouped.items()}


def phrase_records(canonical: Canonical, seed: str) -> list[dict[str, Any]]:
    """구절마다 locate 상자를 쪽별로 합친 [쪽 순번, x0, y0, x1, y1] 목록. 결과 JSON에 그대로 싣는다."""
    # 정답 PDF 쪽과는 정본 쪽 목록의 순번으로 맞춘다(hwp5 정본 쪽 번호는 rea-hwp를 따라 1부터다).
    order = {page.page: index for index, page in enumerate(canonical.pages or ())}
    records = []
    for phrase in sample_phrases(canonical, seed):
        located = [box for span in find_text(canonical, phrase) for box in locate(canonical, *span)]
        boxes = [[order[page], *box] for page, box in sorted(_boxes_by_page(located).items())]
        records.append({"text": phrase, "boxes": boxes})
    return records


def _iou(left: Box, right: Box) -> float:
    width = min(left[2], right[2]) - max(left[0], right[0])
    height = min(left[3], right[3]) - max(left[1], right[1])
    if width <= 0 or height <= 0:
        return 0.0
    overlap = width * height
    area = (left[2] - left[0]) * (left[3] - left[1]) + (right[2] - right[0]) * (right[3] - right[1])
    return overlap / (area - overlap)


def phrase_hits(phrases: Sequence[dict[str, Any]], reference: Sequence[ReferencePage]) -> tuple[int, int, int]:
    """(맞힘, 판정한 구절, 검사불가). 정답 PDF 글에서 구절이 정확히 한 번 나오지 않으면 정답 상자를 정할 수 없어 검사불가다."""
    letters = [
        (folded, number, char.box)
        for number, page in enumerate(reference)
        for char in page.chars
        for folded in _folded(char.char)
    ]
    joined = "".join(char for char, _, _ in letters)
    hit = checked = unchecked = 0
    for phrase in phrases:
        wanted = _folded(phrase["text"])
        position = joined.find(wanted)
        if not wanted or position < 0 or joined.find(wanted, position + 1) >= 0:
            unchecked += 1
            continue
        checked += 1
        answer = _boxes_by_page((page, box) for _, page, box in letters[position : position + len(wanted)])
        located = {int(page): (x0, y0, x1, y1) for page, x0, y0, x1, y1 in phrase["boxes"]}
        if located.keys() == answer.keys() and all(_iou(located[p], answer[p]) >= MIN_IOU for p in answer):
            hit += 1
    return hit, checked, unchecked
