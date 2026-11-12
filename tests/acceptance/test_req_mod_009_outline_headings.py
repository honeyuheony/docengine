"""REQ-MOD-009: hwp5·hwpx 문단 모양의 머리 종류가 「개요」인 문단은 개요 수준을 등급으로 가진 제목 요소다."""

import os
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.engines.hwpx import read_tree
from docengine.model import TEXT_BLOCK_KINDS, HeadingSource, Kind, iter_all_elements

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
OUTLINE = CORPUS / "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/outline"


def test_outline_paragraphs_become_headings_with_levels() -> None:
    path = OUTLINE.with_suffix(".hwp")
    assert path.is_file(), f"쌍 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    elements = list(iter_all_elements(convert(path.read_bytes()).canonical.document))

    headings = [e for e in elements if e.kind == Kind.HEADING]

    assert headings
    assert all(e.heading is not None and e.heading.source == HeadingSource.OUTLINE_LEVEL for e in headings)
    levels = {e.heading.level for e in headings if e.heading is not None}
    assert levels <= set(range(1, 10)) and len(levels) >= 7, levels
    assert all((e.text or "").strip() for e in headings)


def test_hwpx_outline_paragraphs_are_headings_too() -> None:
    tree = read_tree(OUTLINE.with_suffix(".hwpx").read_bytes())

    hwpx_levels = [(n.id, n.heading_level) for section in tree.body for n in section.children if n.kind == Kind.HEADING]
    document = convert(OUTLINE.with_suffix(".hwp").read_bytes()).canonical.document
    hwp5_levels = [(e.id, e.heading.level) for e in iter_all_elements(document) if e.heading is not None]

    assert len(hwpx_levels) >= 7
    assert hwpx_levels == hwp5_levels


def test_headings_are_text_blocks() -> None:
    assert Kind.HEADING in TEXT_BLOCK_KINDS
