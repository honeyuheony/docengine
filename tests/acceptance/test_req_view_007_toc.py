"""REQ-VIEW-007: 문서 목차는 제목 트리이고, 항목마다 요소 id와 쪽 번호를 가진다.

실제 정본에서 엔진이 낸 제목을 문단으로 되돌린 뒤 문단 몇 개를 제목 요소로 바꿔, 시험이 정한 제목으로 목차와 패키지 목차를 본다.
PDF 책갈피 대체는 PDF 엔진이 없어 이 시험 밖이다.
"""

import dataclasses
import json

import pytest
from external_inputs import corpus_root

from docengine.engines.hwp import convert
from docengine.model import Canonical, Element, HeadingInfo, HeadingSource, Kind
from docengine.package import build_package
from docengine.view.toc import table_of_contents

pytestmark = pytest.mark.corpus

CORPUS = corpus_root()
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


def without_headings(element: Element) -> Element:
    children = tuple(without_headings(child) for child in element.children)
    if element.kind == Kind.HEADING:
        return dataclasses.replace(element, kind=Kind.PARAGRAPH, heading=None, children=children)
    return dataclasses.replace(element, children=children)


def with_headings(levels: dict[int, int]) -> tuple[Canonical, list[Element]]:
    """본문 첫 구역의 n번째 글 있는 배치된 문단을 levels[n] 수준 제목으로 바꾼 정본과 바꾼 요소들."""
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    converted = convert(path.read_bytes()).canonical
    body = tuple(without_headings(e) for e in converted.document.body)
    canonical = dataclasses.replace(converted, document=dataclasses.replace(converted.document, body=body))
    section = canonical.document.body[0]
    children = list(section.children)
    candidates = [i for i, e in enumerate(children) if e.kind == Kind.PARAGRAPH and e.anchors and e.text]
    changed = []
    for position, level in levels.items():
        index = candidates[position]
        heading = dataclasses.replace(
            children[index], kind=Kind.HEADING, heading=HeadingInfo(level, HeadingSource.OUTLINE_LEVEL)
        )
        children[index] = heading
        changed.append(heading)
    body = (dataclasses.replace(section, children=tuple(children)), *canonical.document.body[1:])
    document = dataclasses.replace(canonical.document, body=body)
    return dataclasses.replace(canonical, document=document), changed


def test_toc_lists_headings_in_reading_order_with_id_page_and_level() -> None:
    canonical, headings = with_headings({0: 1, 2: 2, 4: 1})

    entries = table_of_contents(canonical)

    assert entries == [
        {"eid": h.id, "level": h.heading.level, "page": h.anchors[0].page, "title": h.text.strip()}
        for h in headings
        if h.heading is not None and h.text is not None
    ]


def test_toc_is_empty_without_headings() -> None:
    canonical, _ = with_headings({})

    assert table_of_contents(canonical) == []


def test_package_complete_json_carries_toc() -> None:
    canonical, _ = with_headings({0: 1, 1: 2})

    files = dict(build_package(canonical, {}))

    assert json.loads(files["complete.json"])["toc"] == table_of_contents(canonical)
