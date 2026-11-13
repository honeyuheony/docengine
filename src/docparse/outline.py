"""docparse.outline. 시그니처는 계약 JSON 그대로다. recompute_section_paths만 docengine 청크의 절 경로 규칙으로 동작하고,
나머지 둘은 규칙을 몰라 부르면 오류를 낸다(docs/compat/mapping.md)."""

import dataclasses

from docparse._gap import CONTRACT_SOURCE, logged_gap
from docparse._okf import NOTE_CLOSE, NOTE_OPEN, section_paths
from docparse.document import Element

__all__ = ["NOTE_CLOSE", "NOTE_OPEN", "recompute_section_paths", "release_orphan_cell_pictures", "split_note_line"]


def split_note_line(text: str) -> tuple[str, str]:
    raise logged_gap(
        "docparse.outline.split_note_line",
        "주석 줄을 어디서 둘로 나누는지와 두 값이 무엇인지",
        f"{CONTRACT_SOURCE}에 없음. docparse outline.py의 규칙",
    )


def release_orphan_cell_pictures(elements: list[Element]) -> list[Element]:
    raise logged_gap(
        "docparse.outline.release_orphan_cell_pictures",
        "「주인 없는 칸 그림」의 판정과 풀어 낸 그림의 table_cell·차례",
        f"{CONTRACT_SOURCE}에 없음. docparse outline.py의 규칙",
    )


def recompute_section_paths(elements: list[Element]) -> list[Element]:
    """새 목록을 돌려주고 받은 요소는 고치지 않는다. 제목 자신도 경로에 든다(docengine 규칙, docparse 규칙은 미확인)."""
    return [
        dataclasses.replace(element, section_path=path)
        for element, path in zip(elements, section_paths(elements), strict=True)
    ]
