"""docparse.outline. 시그니처는 계약 JSON 그대로다. recompute_section_paths는 build_document 요소의 절 경로 규칙, split_note_line은
docparse가 각주를 주인 문단 글 뒤에 줄을 바꿔 붙이는 모양에서 추론한 규칙이다. release_orphan_cell_pictures는 부르면 오류를 낸다."""

import dataclasses

from docparse._gap import CONTRACT_SOURCE, logged_gap
from docparse._okf import NOTE_CLOSE, NOTE_OPEN, element_section_paths
from docparse.document import Element

__all__ = ["NOTE_CLOSE", "NOTE_OPEN", "recompute_section_paths", "release_orphan_cell_pictures", "split_note_line"]


def split_note_line(text: str) -> tuple[str, str]:
    """(본문, 각주 줄)로 나눈다. NOTE_OPEN으로 시작하는 첫 줄부터 끝까지가 각주 줄이다(추론: docs/compat/mapping.md)."""
    lines = text.split("\n")
    first_note = next((index for index, line in enumerate(lines) if line.startswith(NOTE_OPEN)), len(lines))
    return "\n".join(lines[:first_note]), "\n".join(lines[first_note:])


def release_orphan_cell_pictures(elements: list[Element]) -> list[Element]:
    raise logged_gap(
        "docparse.outline.release_orphan_cell_pictures",
        "「주인 없는 칸 그림」의 판정과 풀어 낸 그림의 table_cell·차례",
        f"{CONTRACT_SOURCE}에 없음. docparse outline.py의 규칙",
    )


def recompute_section_paths(elements: list[Element]) -> list[Element]:
    """새 목록을 돌려주고 받은 요소는 고치지 않는다. 제목 요소 자신은 자기 경로에 넣지 않는다(2차 대조의 docparse 규칙)."""
    return [
        dataclasses.replace(element, section_path=path)
        for element, path in zip(elements, element_section_paths(elements), strict=True)
    ]
