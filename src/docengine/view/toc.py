"""문서 목차(REQ-VIEW-007): 본문의 제목 요소를 읽는 차례대로 모은 수준별 목록. PDF 책갈피 대체는 PDF 엔진이 생기면 더한다."""

from typing import Any

from docengine.model import Canonical, Kind, iter_all_elements


def table_of_contents(canonical: Canonical) -> list[dict[str, Any]]:
    """항목은 eid·level·page(첫 위치 근거의 쪽)·title. 위치 근거가 없는 제목은 쪽으로 갈 수 없어 뺀다."""
    document = canonical.document
    return [
        {"eid": e.id, "level": e.heading.level, "page": e.anchors[0].page, "title": (e.text or "").strip()}
        for e in iter_all_elements(type(document)(document.body, (), (), (), 0.0))
        if e.kind == Kind.HEADING and e.heading is not None and e.anchors
    ]
