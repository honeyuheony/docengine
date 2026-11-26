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
def test_footnote_rides_in_its_owner_paragraph_or_follows_its_owner_heading(d01: OkfDocument) -> None:
    # 2차 대조: docparse는 각주를 주인 문단 글에 줄바꿈 뒤로 붙이고 참조 번호(「…1)」)를 남긴다.
    # 주인이 제목이면(docparse d01의 제목 「※ 연금 재정 전망1)」) 바로 뒤 따로 된 문단이고 위치는 주인 기록(0:54)이다.
    note = "(주: 1) 보건복지부(Ministry of Health and Welfare) 자료\u3000제공)"
    owner = next(element for element in d01.elements if element.text.startswith("※ 연금 재정 전망"))
    texts = okf_texts(d01)

    if owner.kind == ElementKind.PARAGRAPH:
        assert owner.text == f"※ 연금 재정 전망1)\n{note}"
        assert [element.text for element in d01.elements if element.text.startswith("(주:")] == []
        assert owner.source_paragraph == "0:54"
    else:
        follower = d01.elements[d01.elements.index(owner) + 1]
        assert owner.text == "※ 연금 재정 전망1)"
        assert (follower.kind, follower.text, follower.source_paragraph) == (ElementKind.PARAGRAPH, note, "0:54")
    assert sum(text.count(note) for text in texts) == 1
    assert sum(text.count("전망1)") for text in texts) == 1


@pytest.mark.corpus
def test_table_caption_is_the_paragraph_right_before_the_table(d01: OkfDocument) -> None:
    # 2차 대조: docparse는 표 캡션·단위 줄을 표 caption 칸이 아니라 표 앞 문단으로 낸다.
    tables = [number for number, element in enumerate(d01.elements) if element.kind == ElementKind.TABLE]

    assert [d01.elements[number].caption for number in tables] == [None]
    before = [d01.elements[number - 1] for number in tables]
    assert [(element.kind, element.text) for element in before] == [(ElementKind.PARAGRAPH, "(단위: 조 원)")]


@pytest.mark.corpus
def test_auto_numbered_paragraph_keeps_its_text_and_carries_the_marker() -> None:
    # 제목이 된 번호 문단에는 표지가 없으므로 본문 번호 문단을 본다. 「개요 3」 스타일 문단은 제목이다(3차 대조의 스타일 규칙).
    item = by_text(built(BIZ_PLAN), "기타 과업지시서의 보안 특약사항 및 정보화사업 수행업체 보안요구사항 준수 및 확약")

    assert (item.list_marker, item.list_level) == ("다.", 2)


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
    # 3차 대조 부록 A 1.5: build_document도 머리말 안 표(d09 0:20)를 본문 표 요소로 낸다. 전에는 (2, 3)이었다.
    assert (body_tables, grid_tables) == (3, 3)


@pytest.mark.corpus
def test_heading_section_path_leaves_the_heading_out_and_chunk_path_keeps_it(headed: OkfDocument) -> None:
    # 2차 대조: docparse 제목 요소의 경로에는 자신이 없고, 청크의 경로에는 그 절의 제목 자신이 든다.
    elements = headed.elements
    headings = [number for number, element in enumerate(elements) if element.kind == ElementKind.HEADING]
    followed = [
        number for number in headings if number + 1 < len(elements) and elements[number + 1].kind != ElementKind.HEADING
    ]
    full_paths = {(*elements[number].section_path, elements[number].text) for number in headings}

    assert headings
    assert followed
    for number in followed:
        heading = elements[number]
        assert elements[number + 1].section_path == (*heading.section_path, heading.text)
    chunk_paths = [chunk.section_path for chunk in docparse.chunk_document(headed) if chunk.section_path]
    assert chunk_paths
    assert [path for path in chunk_paths if path not in full_paths] == []


def table_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = []
    for number, line in enumerate(lines):
        if line.startswith("| "):
            if number == 0 or not lines[number - 1].startswith("| "):
                blocks.append([])
            blocks[-1].append(line)
    return blocks


@pytest.mark.corpus
def test_plain_chunks_drop_heading_marks_and_blank_lines_and_keep_one_rule_per_table(headed: OkfDocument) -> None:
    # 2차 대조 계약 JSON: docparse plain 청크는 빈 줄이 0이고, 표는 머리 행 다음에 구분 줄 하나를 둔다.
    markdown = docparse.chunk_document(headed)
    plain = docparse.chunk_document(headed, text_style="plain")

    markdown_lines = [line for chunk in markdown for line in chunk.text.split("\n")]
    plain_lines = [line for chunk in plain for line in chunk.text.split("\n")]
    blocks = [block for chunk in plain for block in table_blocks(chunk.text.split("\n"))]
    assert any(line.startswith("#") for line in markdown_lines)
    assert not any(line.startswith("#") for line in plain_lines)
    assert [line for line in plain_lines if not line.strip()] == []
    assert not any("<table>" in line or "<td" in line for line in plain_lines)
    assert blocks
    for block in blocks:
        assert len(block) >= 2
        assert block[1] == "|" + " --- |" * block[0].count(" | ") + " --- |"
        assert not any(line.startswith("| --- |") for line in block[2:])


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
