"""docparse.outline. 시그니처는 계약 JSON 그대로다. split_note_line·release_orphan_cell_pictures의 규칙은 3차 회사 대조가
docparse 0.4.0 소스에서 읽어 준 규칙이고, recompute_section_paths는 build_document 요소의 절 경로 규칙이다."""

import dataclasses

from docparse._okf import NOTE_CLOSE, NOTE_OPEN, element_section_paths
from docparse.document import Element, ElementKind

__all__ = ["NOTE_CLOSE", "NOTE_OPEN", "recompute_section_paths", "release_orphan_cell_pictures", "split_note_line"]


def split_note_line(text: str) -> tuple[str, str]:
    """글의 마지막 줄만 본다. 그 줄이 각주 줄 하나(NOTE_OPEN으로 시작해 NOTE_CLOSE로 끝남)일 때만 (앞 전체, 그 줄)로 나눈다."""
    head, newline, last = text.rpartition("\n")
    if newline and last.startswith(NOTE_OPEN) and last.endswith(NOTE_CLOSE):
        return head, last
    return text, ""


def release_orphan_cell_pictures(elements: list[Element]) -> list[Element]:
    """앞선 그림들을 건너뛴 바로 앞 요소가 표가 아닌 그림은 table_cell을 비운다. 새 목록을 돌려주고 받은 요소는 고치지 않는다."""
    released: list[Element] = []
    owner_kind: ElementKind | None = None
    for element in elements:
        if element.kind != ElementKind.IMAGE:
            owner_kind = element.kind
        elif element.table_cell is not None and owner_kind != ElementKind.TABLE:
            element = dataclasses.replace(element, table_cell=None)
        released.append(element)
    return released


def recompute_section_paths(elements: list[Element]) -> list[Element]:
    """새 목록을 돌려주고 받은 요소는 고치지 않는다. 제목 요소 자신은 자기 경로에 넣지 않는다(2차 대조의 docparse 규칙)."""
    return [
        dataclasses.replace(element, section_path=path)
        for element, path in zip(elements, element_section_paths(elements), strict=True)
    ]
