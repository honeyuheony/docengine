"""REQ-VIEW-007: 문서 목차는 제목 트리이고, 항목마다 요소 id와 쪽 번호를 가진다.

hwp5 엔진은 아직 제목을 판정하지 않으므로, 실제 정본의 문단 몇 개를 제목 요소로 바꿔 목차와 패키지 목차를 본다.
PDF 책갈피 대체는 PDF 엔진이 없어 이 시험 밖이다.
"""

import dataclasses
import json
import os
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.model import Canonical, Element, HeadingInfo, HeadingSource, Kind
from docengine.package import build_package
from docengine.view.toc import table_of_contents

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


def with_headings(levels: dict[int, int]) -> tuple[Canonical, list[Element]]:
    """본문 첫 구역의 n번째 글 있는 배치된 문단을 levels[n] 수준 제목으로 바꾼 정본과 바꾼 요소들."""
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes()).canonical
    section = canonical.document.body[0]
    candidates = [i for i, e in enumerate(section.children) if e.kind == Kind.PARAGRAPH and e.anchors and e.text]
    children = list(section.children)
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
