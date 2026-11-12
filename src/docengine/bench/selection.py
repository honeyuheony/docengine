"""TH-13 잉크 F1의 「선별 10건」을 평가 묶음에서 결정적 규칙으로 고른다."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

#: 잉크 F1은 전체 쪽을 그리므로 쪽 수가 이보다 많은 문서는 고르지 않는다. 검증 안 됨: 채점 시간을 줄이려고 정한 값.
MAX_PAGES = 30
SELECTION_SIZE = 10


@dataclass(frozen=True)
class DocumentFeatures:
    """정답 PDF에서 읽은 특징. 엔진 출력과 무관하게 정해진다."""

    pages: int
    table: bool
    image: bool
    equation: bool


Profile = tuple[str, Callable[[DocumentFeatures], bool]]


def _plain(f: DocumentFeatures) -> bool:
    return not (f.table or f.image or f.equation)


PROFILES: tuple[Profile, ...] = (
    ("1쪽 글만", lambda f: f.pages == 1 and _plain(f)),
    ("1쪽 표", lambda f: f.pages == 1 and f.table and not f.image and not f.equation),
    ("1쪽 그림", lambda f: f.pages == 1 and f.image and not f.equation),
    ("1~5쪽 수식", lambda f: f.pages <= 5 and f.equation),
    ("2~5쪽 표", lambda f: 2 <= f.pages <= 5 and f.table and not f.image and not f.equation),
    ("2~5쪽 그림", lambda f: 2 <= f.pages <= 5 and f.image and not f.equation),
    ("2~30쪽 글만", lambda f: 2 <= f.pages and _plain(f)),
    ("6~30쪽 표", lambda f: 6 <= f.pages and f.table and not f.image and not f.equation),
    ("6~30쪽 표와 그림", lambda f: 6 <= f.pages and f.table and f.image and not f.equation),
    ("6~30쪽 수식", lambda f: 6 <= f.pages and f.equation),
)

SELECTION_RULE = (
    f"정답 PDF가 {MAX_PAGES}쪽 이하인 문서를 목록의 sha256 오름차순으로 늘어놓고, 다음 열 가지 유형마다 아직 고르지 않은 "
    "첫 문서를 고른다: "
    + ", ".join(name for name, _ in PROFILES)
    + ". 유형에 맞는 문서가 없으면 아직 고르지 않은 첫 문서로 "
    "채운다. 표는 길이 20pt 넘는 가로선과 세로선이 각각 4개 이상인 쪽이 있는 문서, 그림은 글자 대신 찍은 것이 아닌 비트맵이 "
    "있는 문서, 수식은 한글 수식 글꼴(HyhwpEQ) 글자가 있는 문서다."
)


def select_ink_documents(candidates: Sequence[tuple[str, str, DocumentFeatures]]) -> list[tuple[str, str]]:
    """(doc_id, sha256, 특징) 목록에서 (doc_id, 유형 이름)을 최대 SELECTION_SIZE건 고른다."""
    ordered = sorted((sha, doc_id, f) for doc_id, sha, f in candidates if f.pages <= MAX_PAGES)
    chosen: list[tuple[str, str]] = []
    used: set[str] = set()
    for name, matches in PROFILES:
        found = next((doc_id for _, doc_id, f in ordered if doc_id not in used and matches(f)), None)
        label = name
        if found is None:
            found = next((doc_id for _, doc_id, _ in ordered if doc_id not in used), None)
            label = f"대체(해당 문서 없음: {name})"
        if found is None:
            break
        used.add(found)
        chosen.append((found, label))
    return chosen[:SELECTION_SIZE]
