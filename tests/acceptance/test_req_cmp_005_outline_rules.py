"""REQ-CMP-005: docparse.outline·layout 호출이 3차 회사 대조(docparse 0.4.0 소스 확인)의 규칙대로 동작한다.

split_note_line의 앞 네 입력은 대조 보고서가 docparse 값을 밝힌 입력이고, 뒤 일곱 입력은 보고서가 「두 환경이 같은 값」이라고만 적어
같은 규칙(글의 마지막 줄 하나만 보고 「(주: 」로 시작해 「)」로 끝날 때만 나눔)으로 값이 정해지는 입력을 골랐다.
"""

import dataclasses

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docparse.document import Element, ElementKind
from docparse.layout import Gradient, ImageLook, Layout, TableLook
from docparse.outline import release_orphan_cell_pictures, split_note_line

REPORTED = [
    ("(주: 1) 가)", ("(주: 1) 가)", "")),
    ("본문\n(주: 1) 가)\n뒤 줄", ("본문\n(주: 1) 가)\n뒤 줄", "")),
    ("본문\n(주: 1) 가)\n(주: 2) 나)", ("본문\n(주: 1) 가)", "(주: 2) 나)")),
    ("본문\n(주: 1) 가", ("본문\n(주: 1) 가", "")),
]
BY_THE_RULE = [
    ("", ("", "")),
    ("본문", ("본문", "")),
    ("본문(주: 1) 가)", ("본문(주: 1) 가)", "")),
    ("첫 줄\n둘째 줄", ("첫 줄\n둘째 줄", "")),
    ("본문\n(주: 1) 가)", ("본문", "(주: 1) 가)")),
    ("본문\n(주: 1) 가; 2) 나)", ("본문", "(주: 1) 가; 2) 나)")),
    ("가\n나\n(주: 3) 다)", ("가\n나", "(주: 3) 다)")),
]


@pytest.mark.parametrize(("text", "expected"), REPORTED + BY_THE_RULE)
def test_split_note_line_splits_off_only_a_last_line_that_is_a_whole_note(text: str, expected: tuple[str, str]) -> None:
    assert split_note_line(text) == expected


def picture(cell: tuple[int, int] | None) -> Element:
    return Element(ElementKind.IMAGE, 0, table_cell=cell)


def test_cell_pictures_right_after_their_table_keep_the_cell() -> None:
    elements = [Element(ElementKind.TABLE, 1), picture((0, 0)), picture((1, 2))]

    assert [element.table_cell for element in release_orphan_cell_pictures(elements)] == [None, (0, 0), (1, 2)]


def test_cell_picture_after_a_paragraph_loses_the_cell() -> None:
    elements = [Element(ElementKind.TABLE, 1), Element(ElementKind.PARAGRAPH, 2, text="문단"), picture((0, 0))]

    assert release_orphan_cell_pictures(elements)[2].table_cell is None


def test_cell_picture_with_nothing_before_it_loses_the_cell() -> None:
    assert release_orphan_cell_pictures([picture((0, 0)), picture((0, 1))])[1].table_cell is None


def test_pictures_skipped_back_to_a_paragraph_all_lose_the_cell() -> None:
    elements = [Element(ElementKind.HEADING, 1, text="제목", level=1), picture((0, 0)), picture((0, 1))]

    assert [element.table_cell for element in release_orphan_cell_pictures(elements)] == [None, None, None]


def test_release_returns_a_new_list_and_leaves_the_given_pictures_alone() -> None:
    orphan = picture((0, 0))
    elements = [Element(ElementKind.PARAGRAPH, 1, text="문단"), orphan]

    released = release_orphan_cell_pictures(elements)

    assert released is not elements and orphan.table_cell == (0, 0)
    assert released[1] == dataclasses.replace(orphan, table_cell=None)


@pytest.mark.corpus
@pytest.mark.parametrize("sample", ["d04", "d08", "d12"])
def test_built_documents_put_every_cell_picture_right_after_its_table(sample: str) -> None:
    elements = docparse.build_document(SAMPLES / COMPANY_SAMPLES[sample]).elements

    assert release_orphan_cell_pictures(list(elements)) == list(elements)


@pytest.mark.corpus
def test_picture_of_a_table_the_cleanup_turns_into_paragraphs_loses_its_cell() -> None:
    # 3차 대조 부록 A 2.12: release_orphan_cell_pictures는 공용 정리 단계 끝에 돌아 펴진 표의 칸 그림은 칸 자리를 잃는다.
    path = SAMPLES / COMPANY_SAMPLES["d11"]
    built = {e.source_paragraph: e for e in docparse.build_document(path).elements if e.kind == ElementKind.IMAGE}
    grid = {e.source_paragraph: e for e in docparse.read_table_grid(path).elements if e.kind == ElementKind.IMAGE}

    assert (grid["3:675"].table_cell, built["3:675"].table_cell) == ((0, 0), None)


def test_layout_starts_with_empty_tables_and_images_of_its_own() -> None:
    first, second = Layout(), Layout()
    first.tables["0:1"] = TableLook({})
    first.images["0:2"] = ImageLook(10.0, 20.0)

    assert (second.tables, second.images) == ({}, {})
    assert [field.name for field in dataclasses.fields(Layout)] == ["tables", "images"]


def test_layout_takes_tables_and_images_by_position() -> None:
    layout = Layout({"0:1": TableLook({})}, {"0:2": ImageLook(10.0, 20.0)})

    assert layout.images["0:2"].height_pt == 20.0 and "0:1" in layout.tables


def test_gradient_and_image_look_are_frozen_with_the_reported_fields() -> None:
    gradient = Gradient("LINEAR", 90, 50, 50, ("#FFFFFF", "#000000"))

    assert [field.name for field in dataclasses.fields(Gradient)] == ["kind", "angle", "center_x", "center_y", "colors"]
    assert [field.name for field in dataclasses.fields(ImageLook)] == ["width_pt", "height_pt"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        gradient.angle = 0  # type: ignore[misc]
