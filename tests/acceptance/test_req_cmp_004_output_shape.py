"""REQ-CMP-004: 호환 계층 출력의 표·문단 모양과 캡션·각주·수식·머리말 표의 자리가 docparse 0.4.0과 같다.

근거는 회사의 2차 대조(공개 rhwp 표본 d01~d12를 docparse 0.4.0과 호환 계층에서 돌려 비교)다. 값이 적힌 단언
(d02·d08·d09의 source_paragraph, d09의 미주 표지, d12의 캡션 번호)은 그 대조에서 docparse가 낸 값이다.
"""

import json
import os
import re
from collections import Counter
from collections.abc import Sequence
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES
from test_req_cmp_004_text_once import in_cell, parent_index

import docparse
from docengine.api import chunk as engine_chunk
from docengine.engines.hwp.binary import HwpDocument
from docengine.engines.hwp.binary.models.controls import NoteCtrl
from docparse.chunk.merge import _canonical, _line_cut, _uncut_chunks, plain_text
from docparse.document import Cell, Element, ElementKind, OkfDocument, Table
from docparse.render import render_text

#: 회사에서 받은 docparse 0.4.0 추출 JSON 경로. 공개 저장소에 넣지 않으므로 환경 변수로만 받는다.
COMPANY_CONTRACT = os.environ.get("DOCPARSE_CONTRACT_JSON")
#: 각주 줄 안의 각주 머리(줄 첫 「(주: 」나 묶인 각주 사이 「; 」 뒤의 「번호) 」). 3차 대조: 표 밖 문단의 각주는 한 줄로 묶인다.
NOTE_HEAD = re.compile(r"(?:^\(주: |; )(\d+)\) ")


def merged_table() -> Element:
    cells = [
        Cell("소  속", 0, 0),
        Cell("이름", 0, 1, 1, 2),
        Cell("가\n나", 1, 0, 2, 1),
        Cell("다", 1, 1),
        Cell("", 1, 2),
        Cell("라", 2, 1),
        Cell("마", 2, 2),
    ]
    return Element(ElementKind.TABLE, 3, table=Table(3, 3, cells))


def small_document() -> OkfDocument:
    elements = [
        Element(ElementKind.PARAGRAPH, 1, text="첫 문단"),
        Element(ElementKind.PARAGRAPH, 2, text="둘째 문단"),
        merged_table(),
    ]
    return OkfDocument("a.hwp", "hwp", elements=elements)


def sample(name: str) -> Path:
    path = SAMPLES / COMPANY_SAMPLES[name]
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path


def note_numbers_by_place(path: Path) -> tuple[list[int], list[int]]:
    """원본 각주·미주 컨트롤의 번호를 (표 밖, 칸 안)으로 나눈다. 칸 안 판정은 text_once 시험과 같다."""
    document = HwpDocument.open(path.read_bytes())
    outside: list[int] = []
    inside: list[int] = []
    for section in document.section_numbers:
        records = document.section_records(section)
        for index, record in enumerate(records):
            if isinstance(record.model, NoteCtrl):
                owner = parent_index(records, index)
                assert owner is not None
                (inside if in_cell(records, owner) else outside).append(record.model.number)
    return outside, inside


def table_sources(elements: tuple[Element, ...] | list[Element]) -> list[str | None]:
    return [element.source_paragraph for element in elements if element.kind == ElementKind.TABLE]


def test_render_text_puts_a_rule_after_the_head_row_and_squeezes_spaces_in_cells() -> None:
    assert render_text([merged_table()]).split("\n") == [
        "| 소 속 | 이름 |  |",
        "| --- | --- | --- |",
        "| 가 나 | 다 |  |",
        "|  | 라 | 마 |",
    ]


def test_markdown_chunk_writes_a_merged_table_as_a_pipe_table_with_br() -> None:
    (chunk,) = docparse.chunk_document(small_document())

    assert chunk.text.split("\n\n") == [
        "첫 문단",
        "둘째 문단",
        "| 소 속 | 이름 |  |\n| --- | --- | --- |\n| 가<br>나 | 다 |  |\n|  | 라 | 마 |",
    ]


def test_plain_chunk_has_no_blank_line_between_paragraphs_and_keeps_the_rule() -> None:
    (chunk,) = docparse.chunk_document(small_document(), text_style="plain")

    assert chunk.text.split("\n") == ["첫 문단", "둘째 문단", *render_text([merged_table()]).split("\n")]


def test_plain_row_fragment_without_closing_border_keeps_its_last_cell() -> None:
    # docengine은 상한보다 긴 표 행을 글 조각으로 나눈다. 첫 조각은 끝 「|」 없이 칸 글 가운데에서 끝난다.
    markdown = "| 가 | 나 |\n| --- | --- |\n|  | 제4조(직무대리) 기관장<br>부기관장이"

    assert plain_text(markdown).split("\n")[-1] == "|  | 제4조(직무대리) 기관장 부기관장이"


def test_plain_row_fragment_after_the_first_turns_br_into_one_space() -> None:
    # 긴 행의 둘째 조각부터는 「| 」로 시작하지 않는다. 그 안의 <br>도 칸 안 줄바꿈이다.
    markdown = (
        "| 가 | 나 |\n| --- | --- |\n|  | 제4조 기관장<br>부기관장이\n\n대리한다.<br>제7조(직무대리권의 범위) | 끝 |"
    )

    assert plain_text(markdown).split("\n")[-1] == "대리한다. 제7조(직무대리권의 범위) | 끝 |"


def test_plain_chunk_keeps_br_written_as_letters_in_a_paragraph_and_a_cell() -> None:
    table = Table(1, 1, [Cell("칸 <br> 글자", 0, 0)])
    elements = [
        Element(ElementKind.PARAGRAPH, 1, text="문단 <br> 글자"),
        Element(ElementKind.TABLE, 2, table=table),
    ]
    document = OkfDocument("a.hwp", "hwp", elements=elements)

    (chunk,) = docparse.chunk_document(document, text_style="plain")

    assert chunk.text.split("\n") == ["문단 <br> 글자", "| 칸 <br> 글자 |", "| --- |"]


@pytest.mark.corpus
def test_plain_chunks_of_d11_have_no_br() -> None:
    plain, _ = d11_chunks("plain")

    assert [line for text in plain for line in text.split("\n") if "<br>" in line] == []


@pytest.mark.corpus
def test_markdown_chunks_keep_the_head_row_of_tables_whose_rows_pass_the_ceiling() -> None:
    # 이 문서의 「현행 | 개정안」 표 가운데에는 데이터 행마다 머리 행과 함께 상한을 넘는 표가 있다.
    document = docparse.build_document(SAMPLES / "80168_regulatory_analysis.hwp")
    chunks = docparse.chunk_document(document)
    tables = [
        element.reading_order
        for element in document.elements
        if element.table is not None
        and [cell.text for cell in element.table.cells if cell.start_row == 0] == ["현행", "개정안"]
    ]

    missing = [
        order
        for order in tables
        if not any(
            "| 현행 | 개정안 |" in chunk.text
            for chunk in chunks
            if chunk.reading_order_start <= order <= chunk.reading_order_end
        )
    ]
    assert len(tables) == 10
    assert missing == []


def line_kind(line: str) -> str:
    """계약 JSON 줄 모양 요약의 세 종류: 글 줄 "", 표 행 "|", 구분 줄 "|---"."""
    return "|---" if line.startswith("| --- |") else "|" if line.startswith("| ") else ""


def reference_line_kind(marks: str) -> str:
    return "|---" if marks.startswith("|---") else "|" if marks.startswith("|") else ""


@pytest.mark.corpus
@pytest.mark.skipif(not COMPANY_CONTRACT, reason="DOCPARSE_CONTRACT_JSON에 회사에서 받은 추출 JSON 경로를 주면 돈다")
def test_render_text_and_plain_chunk_lines_have_the_kinds_of_the_company_sample() -> None:
    shapes = json.loads(Path(str(COMPANY_CONTRACT)).read_text(encoding="utf-8"))["sample"]["shapes"]
    document = docparse.build_document(sample("d01"))
    plain = "\n".join(chunk.text for chunk in docparse.chunk_document(document, text_style="plain"))

    for layout, text in (
        (shapes["render_text"]["layout"], render_text(document.elements)),
        (shapes["chunk_document_plain"], plain),
    ):
        lines = text.split("\n")
        assert (layout["blank_lines"], sum(not line.strip() for line in lines)) == (0, 0)
        assert {line_kind(line) for line in lines} == {reference_line_kind(m["marks"]) for m in layout["line_marks"]}


@pytest.mark.corpus
def test_table_caption_paragraph_carries_its_filled_number_and_picture_caption_stays_on_the_picture() -> None:
    elements = docparse.build_document(sample("d12")).elements
    first_table = next(number for number, element in enumerate(elements) if element.kind == ElementKind.TABLE)
    pictures = [element.caption for element in elements if element.kind == ElementKind.IMAGE and element.caption]

    assert (elements[first_table - 1].kind, elements[first_table - 1].text) == (ElementKind.PARAGRAPH, "표 1 자료형")
    assert [element for element in elements if element.kind == ElementKind.TABLE and element.caption] == []
    assert "그림 43 레코드 구조" in pictures
    assert not any("표  " in element.text or "그림  " in (element.caption or "") for element in elements)


@pytest.mark.corpus
def test_footnotes_ride_in_owner_paragraphs_and_follow_owner_headings_with_reference_numbers() -> None:
    elements = docparse.build_document(sample("d10")).elements
    cells = [cell.text for element in elements if element.table is not None for cell in element.table.cells]
    alone = [number for number, element in enumerate(elements) if element.text.startswith("(주:")]
    headings = [elements[number - 1] for number in alone]
    #: 각주 번호 → 그 각주 줄 바로 앞의 본문 줄(따로 된 문단이면 바로 앞 제목 글).
    referring: dict[int, list[str]] = {}
    for text in [element.text for element in elements] + cells:
        body = None
        for line in text.split("\n"):
            if body is not None and line.startswith("(주: "):
                for number in NOTE_HEAD.findall(line):
                    referring.setdefault(int(number), []).append(body)
            else:
                body = line
    for number, heading in zip(alone, headings, strict=True):
        for note in NOTE_HEAD.findall(elements[number].text):
            referring.setdefault(int(note), []).append(heading.text)

    assert [heading.kind for heading in headings] == [ElementKind.HEADING] * len(alone)
    assert [elements[number].source_paragraph for number in alone] == [heading.source_paragraph for heading in headings]
    assert headings[0].text == "1. Global1)"
    # 3차 대조 부록 A 1.9: 칸 안 각주는 각주 줄을 만들지 않으므로 각주 줄의 번호는 표 밖 각주뿐이다.
    outside, inside = note_numbers_by_place(sample("d10"))
    assert (len(outside), len(inside)) == (224, 50)
    assert sorted(outside + inside) == list(range(1, 275))
    assert sorted(referring) == sorted(outside)
    assert {number: len(bodies) for number, bodies in referring.items() if len(bodies) != 1} == {}
    assert [number for number, (body,) in referring.items() if f"{number})" not in body] == []


@pytest.mark.corpus
def test_endnote_label_takes_the_document_number_shape_and_formula_stays_in_place() -> None:
    elements = docparse.build_document(sample("d09")).elements

    first = elements[0].text.split("\n")
    assert first[0] == "문1）$3  ^{1- sqrt {5}}  TIMES 3  ^{1+ sqrt {5}}$의 값은?"
    assert first[1].startswith("(주: 문1） 23_09 교육 1) ⑤ $3^{1-sqrt5} times 3^{1+sqrt5}`$")
    assert first[1].endswith(")")


@pytest.mark.corpus
def test_table_source_paragraph_is_the_table_record_after_its_captions() -> None:
    assert table_sources(docparse.build_document(sample("d01")).elements) == ["0:75"]
    # d02의 첫 표 0:29는 기본 출력에서 문단으로 풀리므로(아래 시험) 파일 격자에서 본다(2차 대조 값도 격자 비교였다).
    assert table_sources(docparse.read_table_grid(sample("d02")).elements)[0] == "0:29"


@pytest.mark.corpus
@pytest.mark.parametrize(("name", "header_table"), [("d08", "0:27"), ("d09", "0:20")])
def test_table_grid_puts_a_header_table_at_its_record_position(name: str, header_table: str) -> None:
    grid = docparse.read_table_grid(sample(name))

    assert table_sources(grid.elements)[0] == header_table


@pytest.mark.corpus
def test_build_document_puts_the_d09_header_table_at_the_header_control_with_its_picture_next() -> None:
    # 3차 대조 부록 A 1.5: docparse에서 그 표는 reading_order 2·쪽 1, 칸 그림은 reading_order 3이고, 칸 글은 metadata에 없다.
    document = docparse.build_document(sample("d09"))
    table, picture = document.elements[1:3]

    assert (str(table.kind), table.reading_order, table.page, table.source_paragraph) == ("table", 2, 1, "0:20")
    assert (str(picture.kind), picture.reading_order, picture.page) == ("image", 3, 1)
    assert picture.table_cell is not None
    assert "머리말" not in document.metadata


@pytest.mark.corpus
def test_d08_footer_table_of_one_unruled_empty_cell_leaves_no_element() -> None:
    elements = docparse.build_document(sample("d08")).elements

    assert [e for e in elements if e.source_paragraph == "0:27" or str(e.source_paragraph).startswith("0:27:")] == []


@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_chunk_of_a_table_whose_head_row_passes_the_ceiling_is_cut_without_losing_letters(text_style: str) -> None:
    words = ["가나다라"] * 400
    table = Table(1, 1, [Cell(" ".join(words), 0, 0)])
    document = OkfDocument("a.hwp", "hwp", elements=[Element(ElementKind.TABLE, 1, table=table)])

    chunks = docparse.chunk_document(document, ceiling=1200, text_style=text_style)

    assert [len(chunk.text) for chunk in chunks if len(chunk.text) > 1200] == []
    assert "".join(chunk.text for chunk in chunks).count("가나다라") == len(words)
    assert [chunk.char_count for chunk in chunks] == [len(chunk.text) for chunk in chunks]


@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_chunk_of_a_long_head_row_whose_data_rows_pass_the_ceiling_has_no_chunk_without_content(
    text_style: str,
) -> None:
    cells = [Cell("머리" * 40, 0, 0), Cell("둘", 0, 1)]
    cells += [Cell(text, row, col) for row in (1, 2) for col, text in enumerate(["값 " * 60, f"끝{row}"])]
    document = OkfDocument("a.hwp", "hwp", elements=[Element(ElementKind.TABLE, 1, table=Table(3, 2, cells))])

    chunks = docparse.chunk_document(document, ceiling=100, text_style=text_style)

    assert [chunk.text for chunk in chunks if not has_content(chunk.text)] == []
    assert "".join(chunk.text for chunk in chunks).count("머리") == 40


def cell_text(element: Element, row: int, col: int) -> str:
    assert element.table is not None
    return next(cell.text for cell in element.table.cells if (cell.start_row, cell.start_col) == (row, col))


def table_at(elements: Sequence[Element], source_paragraph: str) -> Element:
    return next(e for e in elements if e.table is not None and e.source_paragraph == source_paragraph)


@pytest.mark.corpus
def test_cell_keeps_its_empty_paragraphs_as_empty_lines() -> None:
    # 2차 대조: docparse는 빈 문단만 있는 칸을 「\n」처럼 줄바꿈으로, 칸 첫머리의 빈 문단을 빈 줄로 남긴다.
    # 칸 글 규칙은 파일 격자와 기본 출력이 같다(3차 대조 1.6절). d02 0:29는 기본 출력에서 풀려 격자에서 본다.
    d02_grid = docparse.read_table_grid(sample("d02")).elements
    d12 = docparse.build_document(sample("d12")).elements

    assert cell_text(table_at(d02_grid, "0:29"), 2, 0) == "\n"
    assert cell_text(table_at(d12, "2:6405"), 24, 3) == "\n검정 동그라미 강조점"


@pytest.mark.corpus
def test_cell_of_one_space_only_paragraph_is_empty() -> None:
    # 2차 대조 4절: docparse에 공백 글자가 든 칸은 1개 안팎이다. 공백뿐인 문단은 빈 문단처럼 다룬다(값은 그 규칙에서 추론).
    d02 = docparse.build_document(sample("d02")).elements

    assert cell_text(table_at(d02, "0:786"), 0, 1) == ""


@pytest.mark.corpus
def test_cell_of_empty_and_space_only_paragraphs_keeps_only_line_breaks() -> None:
    # 2:5858의 12행은 기본 출력에서 선 없는 행으로 풀리므로(아래 시험) 파일 격자에서 본다.
    d11_grid = docparse.read_table_grid(sample("d11")).elements

    assert cell_text(table_at(d11_grid, "2:5858"), 12, 0) == "\n\n\n"


@pytest.mark.corpus
def test_d02_title_box_without_lines_comes_out_as_an_unnumbered_paragraph() -> None:
    elements = docparse.build_document(sample("d02")).elements

    assert [e for e in elements if e.source_paragraph == "0:29" or (e.source_paragraph or "").startswith("0:29:")] == []
    assert (elements[0].kind, elements[0].source_paragraph, elements[0].text) == (
        ElementKind.PARAGRAPH,
        None,
        "2022년 국립국어원 업무계획",
    )


@pytest.mark.corpus
def test_d11_form_table_splits_into_pieces_and_its_last_row_unfolds_into_paragraphs() -> None:
    elements = d11_document().elements
    first = next(n for n, e in enumerate(elements) if e.source_paragraph == "2:5858:0")

    assert [(e.kind, e.source_paragraph, e.text) for e in elements[first : first + 5]] == [
        (ElementKind.TABLE, "2:5858:0", ""),
        (ElementKind.TABLE, "2:5858:9", ""),
        (ElementKind.TABLE, "2:5858:11", ""),
        # 12행 칸의 겹 표 2:6060(선 없음)이 행마다 문단 하나로 풀린다.
        (ElementKind.PARAGRAPH, None, "○○○○부(처·청·위원회 등) 또는 ○○○○부(처·청·위원회 등)"),
        (ElementKind.PARAGRAPH, None, "○○○○국 ○○○○과"),
    ]


CEILING = 1200
#: 공백·「|」·「-」 밖의 글자. 이것이 없는 청크는 표 테두리와 구분 줄 조각뿐이다.
CONTENT = re.compile(r"[^\s|\-]")


@cache
def d11_document() -> OkfDocument:
    return docparse.build_document(sample("d11"))


@cache
def d11_chunks(text_style: str) -> tuple[list[str], list[str]]:
    """d11의 청크 글과, 줄 경계에서 자르기 전 청크 글(절마다 나눈 docengine 기록을 묶은 글)을 낸다."""
    document = d11_document()
    chunks = [chunk.text for chunk in docparse.chunk_document(document, ceiling=CEILING, text_style=text_style)]
    return chunks, [text for _, text in _uncut_chunks(document, CEILING, text_style)]


def whole_document_records(document: OkfDocument, text_style: str) -> list[str]:
    """양식 머리말(in_metadata)을 뺀 문서 전체를 docengine으로 한 번 나눈 기록 글을 낸다. plain이면 plain으로 바꾼 글을 낸다."""
    kept = [element for element in document.elements if not element.in_metadata]
    records = [str(record["text"]) for record in engine_chunk(_canonical(kept), ceiling=CEILING, context_header=False)]
    return records if text_style == "markdown" else [plain_text(text) for text in records]


def without_spaces(texts: list[str]) -> str:
    return "".join("".join(text.split()) for text in texts)


def by_record(chunks: list[str], records: list[str]) -> list[tuple[str, list[int]]]:
    """기록마다 (기록 글, 기록 안에서 청크가 시작하는 위치들). 청크가 기록 경계를 넘으면 실패한다."""
    grouped: list[tuple[str, list[int]]] = []
    texts = iter(chunks)
    for record in records:
        starts, at = [], 0
        while at < len(record):
            text = next(texts)
            assert record.startswith(text, at)
            starts.append(at)
            at += len(text)
        grouped.append((record, starts))
    return grouped


def has_content(text: str) -> bool:
    return CONTENT.search(text) is not None


def test_text_of_short_lines_is_cut_only_at_line_ends() -> None:
    # docengine 청크 기록에는 짧은 줄 여럿으로 상한을 넘는 것이 없어(여러 줄로 상한을 넘는 표는 docengine이 행 경계에서 먼저 나눈다) 자르는 함수를 직접 부른다.
    text = "\n".join(f"| {number}행 글 가나다 | 값 |" for number in range(200))

    pieces = list(_line_cut(text, CEILING))

    assert "".join(pieces) == text
    assert [piece[-20:] for piece in pieces[:-1] if not piece.endswith("\n")] == []


@pytest.mark.corpus
@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_chunks_join_back_to_the_record_texts_without_loss_or_overlap(text_style: str) -> None:
    chunks, records = d11_chunks(text_style)

    assert "".join(chunks) == "".join(records)


@pytest.mark.corpus
@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_texts_before_line_cutting_hold_the_letters_of_the_whole_document_records(text_style: str) -> None:
    # 절마다 나눈 글이 문서 전체를 한 번 나눈 기록 글을 잃거나 겹치지 않는다. 절 사이 빈 줄만 다를 수 있어 공백을 걷는다.
    _, uncut = d11_chunks(text_style)

    assert without_spaces(uncut) == without_spaces(whole_document_records(d11_document(), text_style))


@pytest.mark.corpus
@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_every_chunk_stays_within_the_ceiling(text_style: str) -> None:
    chunks, _ = d11_chunks(text_style)

    assert [len(text) for text in chunks if len(text) > CEILING] == []


@pytest.mark.corpus
@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_cutting_a_record_with_content_leaves_no_chunk_of_only_spaces_pipes_and_dashes(text_style: str) -> None:
    # 나누기 전부터 내용이 없는 기록은 자르기 탓이 아니므로 뺀다.
    empty = []
    for record, starts in by_record(*d11_chunks(text_style)):
        if has_content(record):
            ends = [*starts[1:], len(record)]
            empty += [
                record[start:end] for start, end in zip(starts, ends, strict=True) if not has_content(record[start:end])
            ]

    assert empty == []


@pytest.mark.corpus
@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_chunks_are_cut_inside_a_line_only_when_no_line_boundary_fits_under_the_ceiling(text_style: str) -> None:
    # 쓸 수 있는 줄 경계: 앞 조각이 상한 이하이고 앞뒤 어느 쪽도 내용 없는 조각이 되지 않는 경계.
    cut_lines = []
    for record, starts in by_record(*d11_chunks(text_style)):
        for start, cut in pairwise(starts):
            if "\n" in (record[cut - 1], record[cut]):
                continue
            boundaries = [at + 1 for at, letter in enumerate(record[start : start + CEILING], start) if letter == "\n"]
            if any(has_content(record[start:at]) and has_content(record[at:]) for at in boundaries):
                cut_lines.append(record[record.rfind("\n", 0, cut) + 1 : cut])

    assert cut_lines == []


@pytest.mark.corpus
@pytest.mark.parametrize("text_style", ["markdown", "plain"])
def test_chunks_never_cut_through_a_rule_line(text_style: str) -> None:
    rules_cut = []
    for record, starts in by_record(*d11_chunks(text_style)):
        rules = [match.span() for match in re.finditer(r"^\|(?: --- \|)+$", record, re.MULTILINE)]
        rules_cut += [record[begin:end] for cut in starts for begin, end in rules if begin < cut < end]

    assert rules_cut == []


#: 글자 비교에서 뺄 표기: 줄바꿈 표지, 표 테두리, 이스케이프, 제목·강조 표지.
MARKUP = re.compile(r"<br>|[|\\#*]|\s")


def letters(texts: list[str]) -> Counter[str]:
    lines = "\n".join(texts).split("\n")
    return Counter(MARKUP.sub("", "\n".join(line for line in lines if not re.fullmatch(r"\|(?: --- \|)+", line))))


@pytest.mark.corpus
def test_plain_chunks_hold_the_same_letters_as_markdown_chunks() -> None:
    markdown, _ = d11_chunks("markdown")
    plain, _ = d11_chunks("plain")

    assert letters(plain) == letters(markdown)
