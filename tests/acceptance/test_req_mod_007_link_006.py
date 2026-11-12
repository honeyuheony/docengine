"""REQ-MOD-007: 표 칸·글상자·각주는 자식 요소 트리를 가진다. REQ-LINK-006: 연결 조회는 정본 JSON만으로 같은 답을 낸다."""

import os
from functools import cache
from pathlib import Path

from docengine.engines.hwp import Conversion, convert
from docengine.link import find_text, hit_test, locate
from docengine.model import Kind, iter_all_elements
from docengine.model.serialize import from_json, to_json

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
NOTES = "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/footnote-endnote.hwp"
TEXTBOX = "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/textbox.hwp"


@cache
def converted(relative: str) -> Conversion:
    path = CORPUS / relative
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def kinds_with_text_children(relative: str, kind: Kind) -> list[bool]:
    elements = iter_all_elements(converted(relative).canonical.document)
    return [any(c.text for c in e.children) for e in elements if e.kind == kind]


def test_req_mod_007_cells_notes_and_text_boxes_hold_child_paragraphs() -> None:
    cells = kinds_with_text_children(TABLES, Kind.TABLE_CELL)
    notes = kinds_with_text_children(NOTES, Kind.FOOTNOTE) + kinds_with_text_children(NOTES, Kind.ENDNOTE)
    boxes = kinds_with_text_children(TEXTBOX, Kind.TEXT_BOX)

    assert cells and sum(cells) > len(cells) // 2
    assert notes and all(notes)
    assert boxes and all(boxes)


def test_req_link_006_lookups_from_canonical_json_match() -> None:
    canonical = converted(TABLES).canonical
    reloaded = from_json(to_json(canonical))
    paragraph = next(e for e in iter_all_elements(canonical.document) if e.kind == Kind.PARAGRAPH and e.glyph_map)
    page, box = locate(canonical, paragraph.id, 0, 3)[0]
    center = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)

    assert locate(reloaded, paragraph.id, 0, 3) == locate(canonical, paragraph.id, 0, 3)
    assert hit_test(reloaded, page, center) == hit_test(canonical, page, center)
    assert find_text(reloaded, (paragraph.text or "")[:6]) == find_text(canonical, (paragraph.text or "")[:6])
    assert hit_test(reloaded, page, center)
