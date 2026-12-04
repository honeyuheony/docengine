"""REQ-CMP-004: 표 밖 문단 하나에 걸린 각주는 「(주: 1) 가; 2) 나)」 한 줄로 묶이고, 칸 안 각주는 각주 줄 없이 글만 칸 글의 줄이 된다.

근거: 3차 회사 대조. d10의 각주 274개는 표 밖 224개(문단 210개, 그중 둘 이상 든 문단 10개)와 칸 안 50개이고,
docparse의 「(주:」는 요소·청크 모두 210개다. 번호 모양이 아라비아 숫자가 아닌 각주는 번호를 지어내지 않고 표지를 비운다.
"""

import re
from collections import Counter

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docengine.api import parse
from docengine.model.types import NOTE_KINDS
from docparse._okf import _Flattener, _number_label, hwp_source, okf_elements
from docparse.assemble import _read
from docparse.chunk.merge import chunk_document
from docparse.document import Element, ElementKind, OkfDocument
from docparse.render import render_text

pytestmark = pytest.mark.corpus

#: 각주 줄 안의 각주 머리(줄 첫 「(주: 」나 「; 」 뒤의 「번호) 」).
NOTE_HEAD = re.compile(r"(?:^\(주: |; )(\d+)\) ")


@pytest.fixture(scope="module")
def d10_document() -> OkfDocument:
    return docparse.build_document(SAMPLES / COMPANY_SAMPLES["d10"])


@pytest.fixture(scope="module")
def d10(d10_document: OkfDocument) -> list[Element]:
    return d10_document.elements


def note_lines(texts: list[str]) -> list[str]:
    return [line for text in texts for line in text.split("\n") if line.startswith("(주: ")]


def test_d10_element_text_holds_one_note_line_per_owner_paragraph(d10: list[Element]) -> None:
    assert sum(element.text.count("(주:") for element in d10) == 210


def test_d10_note_lines_carry_all_224_notes_outside_tables(d10: list[Element]) -> None:
    heads = [NOTE_HEAD.findall(line) for line in note_lines([element.text for element in d10])]

    assert sum(map(len, heads)) == 224
    assert sum(len(numbers) >= 2 for numbers in heads) == 10


def test_no_element_text_has_two_note_lines(d10: list[Element]) -> None:
    assert [element.text for element in d10 if len(note_lines([element.text])) > 1] == []


def test_grouped_notes_are_joined_with_a_semicolon_in_one_line(d10: list[Element]) -> None:
    grouped = next(line for line in note_lines([element.text for element in d10]) if "; 4) " in line)

    assert grouped.startswith("(주: 3) 알바니아, ") and grouped.endswith(", 튀니지)")
    assert [int(number) for number in NOTE_HEAD.findall(grouped)] == [3, 4]


def test_d10_render_text_holds_the_same_210_note_lines(d10: list[Element]) -> None:
    assert render_text(d10).count("(주:") == 210


def test_d10_plain_chunks_hold_the_same_210_note_lines(d10_document: OkfDocument) -> None:
    assert sum(chunk.text.count("(주:") for chunk in chunk_document(d10_document, text_style="plain")) == 210


def test_cells_hold_no_note_line(d10: list[Element]) -> None:
    assert [cell.text for element in d10 if element.table for cell in element.table.cells if "(주:" in cell.text] == []


def test_note_paragraphs_inside_a_cell_follow_the_owner_line_without_a_label(d10: list[Element]) -> None:
    owner = "그림 2. WHO 지역 별 뇌사 및 생존 장기이식 비율(2015년)2)  "
    # 선 없는 행 풀기와 합친 뒤 이 칸은 1칸 행이라 번호 없는 문단으로 풀린다. 칸 글 규칙은 그대로다.
    texts = [e.text for e in d10] + [c.text for e in d10 if e.table for c in e.table.cells]
    cell = next(text for text in texts if text.startswith(owner))
    lines = cell.split("\n")

    assert lines[:2] == [owner, "http://www.transplant-observatory.org/reports/"]
    assert lines[2].startswith("WHO는 지역구분을 ①중동지중해 지역") and lines[2].endswith("으로 구분함.")


def test_paragraphs_unfolded_from_unruled_rows_hold_no_note_line(d10: list[Element]) -> None:
    # 3차 대조 1.9: docparse 「(주:」 210은 표 밖 문단 수와 같다. 풀린 칸 문단의 각주는 칸 글 규칙을 따른다.
    unfolded = [e.text for e in d10 if e.kind == ElementKind.PARAGRAPH and e.source_paragraph is None]

    assert [text for text in unfolded if "(주:" in text] == []


def test_every_d10_note_text_comes_out_exactly_once(d10: list[Element]) -> None:
    data, canonical, _ = _read(SAMPLES / COMPANY_SAMPLES["d10"])
    flattener = _Flattener(canonical, hwp_source(data), None)
    notes = [note for note in canonical.document.notes if note.kind in NOTE_KINDS and not note.hidden]
    texts = [e.text for e in d10 if e.text] + [c.text for e in d10 if e.table for c in e.table.cells]
    lines = note_lines(texts)
    plain = [text for text in texts if not text.startswith("(주: ")]
    in_line: Counter[str] = Counter()
    as_lines: Counter[str] = Counter()
    for note in notes:
        parts = list(flattener.note_parts(note))
        labelled = f"{flattener.label(note)} {' '.join(parts)}"
        if any(labelled in line for line in lines):
            in_line[labelled] += 1
        else:
            # 칸 줄은 3차 대조 1.6절대로 빈칸·U+00A0·U+3000 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷는다.
            as_lines["\n".join(re.sub("[ \u00a0\u3000]+", " ", part).strip(" ") for part in parts)] += 1

    assert (sum(in_line.values()), sum(as_lines.values())) == (224, 50)
    assert {text: sum(line.count(text) for line in lines) for text in in_line} == dict(in_line)
    assert {block: sum(f"\n{t}\n".count(f"\n{block}\n") for t in plain) for block in as_lines} == dict(as_lines)


def test_a_shape_other_than_arabic_digits_makes_an_empty_label() -> None:
    assert (_number_label(0, 3, ord(")"), 0), _number_label(0, 3, ord(")"), 1)) == ("3)", "")


def test_a_note_with_an_empty_label_has_no_made_up_number_in_the_body_or_the_note_line() -> None:
    path = SAMPLES / COMPANY_SAMPLES["d01"]
    data = path.read_bytes()
    source = hwp_source(data)
    source.note_labels = dict.fromkeys(source.note_labels, "")

    lines = [line for e in okf_elements(parse(data, path.name), source) for line in e.text.split("\n")]

    assert "(주: 보건복지부(Ministry of Health and Welfare) 자료　제공)" in lines
    assert "※ 연금 재정 전망" in lines and not any("전망1)" in line for line in lines)
