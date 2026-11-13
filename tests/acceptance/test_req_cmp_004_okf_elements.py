"""REQ-CMP-004: build_document는 docengine 정본 트리를 docparse OKF 요소 목록(네 종류의 평평한 목록)으로 바꾼다.

표본은 회사 출력 비교에 쓴 공개 rhwp 문서 d01(짧은 기사)·d09(수식·미주)와 개요 수준 제목이 있는 문서다.
d01의 source_paragraph 값은 회사가 docparse 0.4.0에서 측정한 값이다.
"""

import dataclasses
import os
from collections import Counter
from pathlib import Path

import pytest

import docparse
from docengine.api import parse
from docengine.model import Kind
from docengine.model.traverse import _depth_first, iter_all_elements, iter_reading_order
from docparse.document import Element, ElementKind, OkfDocument
from docparse.render import render_text

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"
D09 = CORPUS / "oss" / "rhwp" / "3-09월_교육_통합_2023.hwp"
HEADINGS = CORPUS / "oss" / "rhwp" / "hwp-multi-002.hwp"
#: 본문 표 칸 안에 그림 8개가 있는 문서.
CELL_PICTURES = CORPUS / "oss" / "rhwp" / "issue7482__original-no-ls-overlay-tac.hwp"
#: 제목이 되지 않는 자동 번호 문단(「가.」 아래 「1)」 등)이 있는 사업계획서.
BIZ_PLAN = CORPUS / "oss" / "rhwp" / "biz_plan.hwp"
_TEXT_KINDS = {Kind.PARAGRAPH, Kind.HEADING, Kind.LIST_ITEM, Kind.CAPTION, Kind.FORMULA}


def built(path: Path) -> OkfDocument:
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return docparse.build_document(path)


@pytest.fixture(scope="module")
def d01() -> OkfDocument:
    return built(D01)


@pytest.fixture(scope="module")
def d09() -> OkfDocument:
    return built(D09)


@pytest.fixture(scope="module")
def headed() -> OkfDocument:
    return built(HEADINGS)


def by_text(document: OkfDocument, text: str) -> Element:
    return next(element for element in document.elements if element.text == text)


def okf_texts(document: OkfDocument) -> list[str]:
    texts = [text for element in document.elements for text in (element.text, element.caption or "")]
    texts += [cell.text for element in document.elements if element.table for cell in element.table.cells]
    return texts


def characters(texts: list[str]) -> Counter[str]:
    return Counter(character for text in texts for character in text if not character.isspace())


@pytest.mark.corpus
def test_paragraph_source_paragraph_is_the_value_measured_from_docparse(d01: OkfDocument) -> None:
    assert by_text(d01, "중산층 이상 연금 줄어").source_paragraph == "0:38"
    assert by_text(d01, "국민연금법 당정 합의안 시행되면").source_paragraph == "0:16"


@pytest.mark.corpus
def test_reading_order_counts_from_one_without_gaps(d01: OkfDocument) -> None:
    assert [element.reading_order for element in d01.elements] == list(range(1, len(d01.elements) + 1))


@pytest.mark.corpus
def test_footnote_follows_its_paragraph_as_a_note_line(d01: OkfDocument) -> None:
    owner = d01.elements.index(by_text(d01, "※ 연금 재정 전망"))

    assert d01.elements[owner + 1].text.startswith("(주: 1) 보건복지부(Ministry of Health and Welfare)")
    assert d01.elements[owner + 1].text.endswith(")")


@pytest.mark.corpus
def test_table_caption_rides_on_the_table_and_not_as_a_paragraph(d01: OkfDocument) -> None:
    tables = [element for element in d01.elements if element.kind == ElementKind.TABLE]

    assert [table.caption for table in tables] == ["(단위: 조 원)"]
    assert all(element.text != "(단위: 조 원)" for element in d01.elements)


@pytest.mark.corpus
def test_auto_numbered_paragraph_keeps_its_text_and_carries_the_marker() -> None:
    # d01의 「1. 중산층 이상 연금 줄어」는 제목이 되어(docparse 0.4.0도 heading으로 냄) 표지가 없으므로 본문 번호 문단을 본다.
    item = by_text(built(BIZ_PLAN), "국가정보보안 기본지침 및 교육부 정보보안 기본지침 준수")

    assert (item.list_marker, item.list_level) == ("1)", 3)


@pytest.mark.corpus
@pytest.mark.parametrize("path", [D01, D09], ids=["d01", "d09"])
def test_every_canonical_character_reaches_the_okf_elements(path: Path) -> None:
    canonical = parse(path)
    expected = characters(
        [e.text for e in iter_all_elements(canonical.document) if e.kind in _TEXT_KINDS and e.text and not e.hidden]
    )
    document = built(path)

    found = characters(okf_texts(document) + list(document.metadata.values()))

    assert {c: n - found[c] for c, n in expected.items() if found[c] < n} == {}


@pytest.mark.corpus
def test_formula_script_is_written_into_text_between_dollars(d09: OkfDocument) -> None:
    canonical = parse(D09)
    in_body_and_notes = [*iter_reading_order(canonical.document), *_depth_first(canonical.document.notes)]
    scripts = [e.text for e in in_body_and_notes if e.kind is Kind.FORMULA and e.text]
    joined = "\n".join(okf_texts(d09))

    assert len(scripts) > 1000
    assert [script for script in scripts if f"${script}$" not in joined] == []


@pytest.mark.corpus
def test_picture_in_a_table_cell_carries_its_cell_position() -> None:
    canonical = parse(CELL_PICTURES)
    expected = sorted(
        (cell.cell.row, cell.cell.col)
        for table in iter_reading_order(canonical.document)
        if table.kind is Kind.TABLE
        for cell in table.children
        if cell.cell is not None
        for inner in _depth_first(cell.children)
        if inner.kind is Kind.PICTURE
    )

    elements = built(CELL_PICTURES).elements
    found = sorted(e.table_cell for e in elements if e.kind == ElementKind.IMAGE and e.table_cell is not None)

    assert len(expected) == 8
    assert found == expected


@pytest.mark.corpus
def test_table_grid_also_holds_tables_inside_headers(d09: OkfDocument) -> None:
    grid = docparse.read_table_grid(D09)

    body_tables = sum(element.kind == ElementKind.TABLE for element in d09.elements)
    grid_tables = sum(element.kind == ElementKind.TABLE for element in grid.elements)
    assert (body_tables, grid_tables) == (2, 3)


@pytest.mark.corpus
def test_heading_section_path_includes_the_heading_itself(headed: OkfDocument) -> None:
    headings = [element for element in headed.elements if element.kind == ElementKind.HEADING]

    assert len(headings) == 47
    assert all(heading.section_path[-1] == heading.text for heading in headings)


@pytest.mark.corpus
def test_plain_chunks_drop_heading_marks_and_table_rules(headed: OkfDocument) -> None:
    markdown = docparse.chunk_document(headed)
    plain = docparse.chunk_document(headed, text_style="plain")

    markdown_lines = [line for chunk in markdown for line in chunk.text.split("\n")]
    plain_lines = [line for chunk in plain for line in chunk.text.split("\n")]
    assert any(line.startswith("#") for line in markdown_lines)
    assert not any(line.startswith(("#", "|---")) or "| --- |" in line for line in plain_lines)
    assert any(line.startswith("| ") and line.endswith(" |") for line in plain_lines)
    assert not any("<table>" in line or "<td" in line for line in plain_lines)


def test_chunk_page_is_null_when_any_member_page_is_unknown() -> None:
    document = OkfDocument(
        "a.hwp",
        "hwp",
        elements=[
            Element(ElementKind.PARAGRAPH, 1, text="첫 문단", page=1),
            Element(ElementKind.PARAGRAPH, 2, text="쪽 모르는 문단"),
        ],
    )

    (chunk,) = docparse.chunk_document(document)

    assert (chunk.page_start, chunk.page_end) == (None, None)
    assert (chunk.reading_order_start, chunk.reading_order_end) == (1, 2)
    assert (chunk.source_name, chunk.source_kind, chunk.heading_text) == ("a.hwp", "hwp", None)


@pytest.mark.corpus
def test_replaced_element_text_reaches_the_chunks(d01: OkfDocument) -> None:
    first = d01.elements[0]
    edited = dataclasses.replace(d01, elements=[dataclasses.replace(first, text="바꾼 첫 문단"), *d01.elements[1:]])

    chunks = docparse.chunk_document(edited)

    # d01 첫 문단은 제목 판정으로 heading이 되어 청크 글이 `# `로 시작할 수 있다. 제목 여부와 상관없이 바꾼 글을 본다.
    assert chunks[0].text.lstrip("#").lstrip(" ").startswith("바꾼 첫 문단")
    assert all(first.text not in chunk.text for chunk in chunks)


@pytest.mark.corpus
def test_render_text_lays_tables_out_as_cell_rows(d01: OkfDocument) -> None:
    lines = render_text(d01.elements).split("\n")

    assert "| 구분 | 적립금 | 수입 | 지출 | 비고 |" in lines
    assert "| 2010년 | 328 | 50 | 11 |  |" in lines


@pytest.mark.corpus
def test_image_dir_holds_only_the_files_of_image_elements(tmp_path: Path) -> None:
    document = docparse.build_document(D01, image_dir=tmp_path)

    paths = {Path(e.image_path) for e in document.elements if e.kind == ElementKind.IMAGE and e.image_path}
    assert len(paths) == 1
    assert set(tmp_path.iterdir()) == paths
