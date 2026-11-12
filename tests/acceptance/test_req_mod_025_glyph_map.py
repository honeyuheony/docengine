"""REQ-MOD-025: 글을 가진 요소는 자기 글의 글자 번호가 쪽 모델의 어느 글자 조각·몇 번째 글자에 그려지는지 대응표를 가진다."""

import os
from functools import cache
from pathlib import Path

import pytest

from docengine.engines.hwp import Conversion, convert
from docengine.model import TEXT_BLOCK_KINDS, GlyphRun, Kind, iter_all_elements, iter_draw_items

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
#: 그려진 문단 글자 가운데 대응표가 있는 비율의 하한. 결과를 보기 전에 정했다(TH-42 hwp5 목표는 100%).
COVERAGE_MIN = 0.95


@cache
def converted(relative: str) -> Conversion:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def runs_of(conversion: Conversion) -> dict[str, GlyphRun]:
    pages = conversion.canonical.pages or ()
    return {item.id: item for page in pages for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)}


@pytest.mark.parametrize("relative", [TEXT, TABLES])
def test_req_mod_025_mapped_letters_are_the_drawn_letters(relative: str) -> None:
    runs = runs_of(converted(relative))
    wrong = []
    for element in iter_all_elements(converted(relative).canonical.document):
        for entry in element.glyph_map:
            run = runs[entry.run]
            drawn = run.text[entry.offset : entry.offset + entry.end - entry.start]
            if run.source_text is None and drawn != (element.text or "")[entry.start : entry.end]:
                wrong.append((element.id, entry))
    assert wrong == []


@pytest.mark.parametrize("relative", [TEXT, TABLES])
def test_req_mod_025_drawn_paragraph_letters_mostly_have_a_mapping(relative: str) -> None:
    canonical = converted(relative).canonical
    drawn = mapped = 0
    for element in iter_all_elements(canonical.document):
        if element.kind is not Kind.PARAGRAPH or not element.anchors or not (element.text or "").strip():
            continue
        covered = set()
        for entry in element.glyph_map:
            covered.update(range(entry.start, entry.end))
        letters = [i for i, char in enumerate(element.text or "") if not char.isspace()]
        drawn += len(letters)
        mapped += sum(i in covered for i in letters)
    assert drawn > 200
    assert mapped / drawn >= COVERAGE_MIN, (mapped, drawn)


def unmapped_letters(conversion: Conversion) -> list[tuple[str, str]]:
    missing = []
    for element in iter_all_elements(conversion.canonical.document):
        if element.kind in TEXT_BLOCK_KINDS and element.anchors and element.text:
            covered = {i for entry in element.glyph_map for i in range(entry.start, entry.end)}
            letters = "".join(c for i, c in enumerate(element.text) if not c.isspace() and i not in covered)
            if letters:
                missing.append((element.id, letters))
    return missing


@pytest.mark.parametrize(
    ("relative", "guide"),
    [
        ("oss/hwplib/sample_hwp__setting-fields.hwp", "이곳을 마우스로 누르고 내용을 입력하세요."),
        ("oss/rhwp/field-01-memo.hwp", "여기에 입력"),
        ("oss/rhwp/field-01.hwp", "목차 입력"),
        ("public/law_18543285.hwp", "피의자성명"),
    ],
)
def test_req_mod_025_unprinted_field_guide_text_is_not_element_text(relative: str, guide: str) -> None:
    document = converted(relative).canonical.document

    assert not [e.id for e in iter_all_elements(document) if guide in (e.text or "")]
    assert unmapped_letters(converted(relative)) == []


def test_req_mod_025_field_text_differing_from_its_guide_stays_and_is_mapped() -> None:
    document = converted("public/law_18543285.hwp").canonical.document

    assert [e for e in iter_all_elements(document) if "0000.00.00." in (e.text or "") and e.glyph_map]


def test_req_mod_025_text_around_a_removed_guide_keeps_its_runs() -> None:
    document = converted("oss/hwplib/sample_hwp__setting-fields.hwp").canonical.document

    paragraph = next(e for e in iter_all_elements(document) if (e.text or "").startswith("필드1"))
    assert paragraph.runs
    assert paragraph.runs[-1].end == len(paragraph.text or "")
