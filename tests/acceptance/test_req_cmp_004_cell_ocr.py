"""REQ-CMP-004: 칸 안 그림 OCR 규칙은 hwp_views에서만 켠다. hwp_views는 칸 안 그림·글상자의 그림 OCR 글(method=ocr)을 칸 글 끝에
줄로 붙이고 칸 안 1×1 상자 판정에서 OCR 요소를 세지 않는다. build_document·read_table_grid 기본 경로는 이전 차례·판정 그대로다.

손으로 만든 정본 시험은 말뭉치 없이 돌고, 공개 hwp 시험은 corpus 표시를 단다. 규칙: docs/compat/mapping.md 「칸 안 그림 OCR」.
"""

import dataclasses
from pathlib import Path

import pytest
from external_inputs import corpus_root
from PIL import Image as PillowImage
from test_req_cmp_004_unfold_tables import (
    BOXED,
    cell,
    document,
    info,
    node,
    paragraph,
    shape,
    table,
    text_box_table,
    visible,
)

import docparse.assemble
from docengine.engines.hwp import convert
from docengine.engines.image.page_model import OcrLine
from docengine.model import Canonical, Element, FormatCode, Kind, Method, TableInfo
from docparse._okf import HwpSource, _sole_text_box, okf_elements
from docparse._unfold import is_text_box_table
from docparse.assemble import document_from_canonical, hwp_views
from docparse.document import Element as OkfElement

#: 표 칸 (3, 2) 가운데에 그림이 있고 그 뒤에 「※ 영구기록관리시스템 개발 산출물…」 문단이 이어진다.
MIDDLE_CELL_PICTURE = corpus_root() / "oss" / "rhwp" / "issue4514__sample1-repro.hwp"
AFTER_THE_PICTURE = "※ 영구기록관리시스템 개발 산출물"


def ocr(element_id: str, kind: Kind, *children: Element, **fields: object) -> Element:
    return Element(element_id, kind, element_id, Method.OCR, (), children=children, **fields)  # type: ignore[arg-type]


def ocr_paragraph(owner: str, block: int, text: str) -> Element:
    return ocr(f"{owner}/ocr1.{block}", Kind.PARAGRAPH, text=text)


def ocr_table(owner: str, block: int, rows: list[list[str]]) -> Element:
    top = f"{owner}/ocr1.{block}"
    cells = [
        ocr(f"{top}/r{r}c{c}", Kind.TABLE_CELL, ocr_paragraph(f"{top}/r{r}c{c}", 0, text), cell=info(r, c, BOXED))
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    ]
    return ocr(top, Kind.TABLE, *cells, table=TableInfo(len(rows), len(rows[0])))


def text_box(element_id: str, *children: Element) -> Element:
    return node(element_id, Kind.TEXT_BOX, *children)


def picture(element_id: str, *ocr_children: Element) -> Element:
    return node(element_id, Kind.PICTURE, *ocr_children)


def box_cell(*text_box_children: Element) -> Element:
    """1×1 상자 표 하나와 빈 문단만 든 글상자 하나를 담은 칸. 글상자 배경 그림의 OCR 글이 그 글상자에 붙는다."""
    return cell(
        "t",
        info(0, 0, BOXED),
        paragraph("a", "", text_box_table("box", "상자 글")),
        paragraph("b", "", text_box("tb", paragraph("tb.p0", " "), *text_box_children)),
    )


def box_with_text_box(*ocr_children: Element) -> Element:
    return table(
        "box", 1, 1, cell("box", info(0, 0, BOXED), paragraph("box.p0", "상자 글", text_box("tb", *ocr_children)))
    )


def paragraphs_around_a_picture(*ocr_children: Element) -> Element:
    return cell(
        "t",
        info(0, 0, BOXED),
        paragraph("a", "앞 글", picture("g", *ocr_children)),
        paragraph("b", "뒤 글"),
    )


def outer_table(first_cell: Element) -> Element:
    return table("t", 1, 2, first_cell, cell("t", info(0, 1, BOXED)))


NUMBERS = {"t": "0:5", "g": "0:7", "box": "0:8"}


def sole_box_id(holder: Element, *, skip_ocr: bool) -> str | None:
    found = _sole_text_box(holder, skip_ocr=skip_ocr)
    return None if found is None else found.id


@pytest.fixture
def views_document(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):  # type: ignore[no-untyped-def]
    """손으로 만든 정본을 hwp5로 표시해 hwp_views의 OKF 문서(docparse 기본 출력, visible_tables)를 만든다. 원본 기록 대응은 NUMBERS다."""
    monkeypatch.setattr(docparse.assemble, "hwp_source", lambda data: HwpSource(dict(NUMBERS)))

    def build(outer: Element) -> list[OkfElement]:
        canonical = document(outer)
        hwp5 = dataclasses.replace(canonical, metadata=dataclasses.replace(canonical.metadata, format=FormatCode.HWP5))
        views = hwp_views(b"", hwp5, {}, image_dir=tmp_path, rea=False, grid=False)
        assert views.document is not None
        return views.document.elements

    return build


# --- hwp_views 경로: 칸 안 그림 OCR 규칙을 켠다 ------------------------------------------------------------------


def test_hwp_views_box_judgement_ignores_ocr_text_beside_a_box_table() -> None:
    without_ocr = box_cell()
    with_ocr = box_cell(ocr_paragraph("tb", 0, "그림 속 글"))

    assert sole_box_id(without_ocr, skip_ocr=True) == sole_box_id(with_ocr, skip_ocr=True) == "box"


def test_hwp_views_box_judgement_ignores_an_ocr_table_inside_a_box_table() -> None:
    with_ocr = box_with_text_box(ocr_table("tb", 0, [["가", "나"], ["다", "라"]]))

    assert is_text_box_table(box_with_text_box(), skip_ocr=True) and is_text_box_table(with_ocr, skip_ocr=True)
    assert sole_box_id(cell("t", info(0, 0, BOXED), paragraph("a", "", with_ocr)), skip_ocr=True) == "box"


def test_hwp_views_cell_holding_a_box_table_keeps_the_box_text_and_puts_ocr_text_last(views_document) -> None:  # type: ignore[no-untyped-def]
    elements = views_document(outer_table(box_cell(ocr_paragraph("tb", 0, "그림 속 글"))))

    assert shape(elements) == [("table", "0:5", (1, 2, True, ("상자 글\n그림 속 글", "")))]


def test_hwp_views_puts_ocr_lines_of_a_picture_in_a_cell_after_the_cell_text(views_document) -> None:  # type: ignore[no-untyped-def]
    elements = views_document(
        outer_table(paragraphs_around_a_picture(ocr_paragraph("g", 0, "그림 첫 줄\n그림 둘째 줄")))
    )

    assert shape(elements)[0] == ("table", "0:5", (1, 2, True, ("앞 글\n뒤 글\n그림 첫 줄\n그림 둘째 줄", "")))


def test_hwp_views_grid_puts_ocr_lines_after_the_cell_text_too(tmp_path: Path) -> None:
    canonical = document(outer_table(paragraphs_around_a_picture(ocr_paragraph("g", 0, "그림 글"))))

    views = hwp_views(b"", canonical, {}, image_dir=tmp_path, rea=False, document=False)

    assert views.grid is not None
    [grid_table] = [e for e in views.grid.elements if e.table is not None]
    assert [c.text for c in grid_table.table.cells] == ["앞 글\n뒤 글\n그림 글", ""]  # type: ignore[union-attr]


def test_hwp_views_turns_an_ocr_table_in_a_cell_into_bar_joined_rows_instead_of_a_table(views_document) -> None:  # type: ignore[no-untyped-def]
    elements = views_document(outer_table(paragraphs_around_a_picture(ocr_table("g", 0, [["가", "나"], ["다", "라"]]))))

    assert shape(elements) == [
        ("table", "0:5", (1, 2, True, ("앞 글\n뒤 글\n가 | 나\n다 | 라", ""))),
        ("image", "0:7", (0, 0)),
    ]


def test_hwp_views_ocr_table_row_keeps_the_place_of_an_empty_cell(views_document) -> None:  # type: ignore[no-untyped-def]
    elements = views_document(outer_table(paragraphs_around_a_picture(ocr_table("g", 0, [["", "나"], ["", ""]]))))

    assert shape(elements)[0][2] == (1, 2, True, ("앞 글\n뒤 글\n | 나", ""))


# --- 기본 경로(build_document·read_table_grid): 이전 차례·판정 그대로 ----------------------------------------------


def test_default_box_judgement_still_counts_ocr_text_beside_a_box_table() -> None:
    assert sole_box_id(box_cell(ocr_paragraph("tb", 0, "그림 속 글")), skip_ocr=False) is None
    assert sole_box_id(box_cell(), skip_ocr=False) == "box"


def test_default_box_judgement_still_counts_an_ocr_table_inside_a_box_table() -> None:
    assert not is_text_box_table(box_with_text_box(ocr_table("tb", 0, [["가", "나"]])))


def test_default_document_keeps_ocr_lines_where_the_picture_is() -> None:
    outer = outer_table(paragraphs_around_a_picture(ocr_paragraph("g", 0, "그림 첫 줄\n그림 둘째 줄")))

    elements = visible(document(outer), NUMBERS)

    assert shape(elements)[0] == ("table", "0:5", (1, 2, True, ("앞 글\n그림 첫 줄\n그림 둘째 줄\n뒤 글", "")))


def test_default_grid_keeps_ocr_lines_where_the_picture_is() -> None:
    outer = outer_table(paragraphs_around_a_picture(ocr_paragraph("g", 0, "그림 글")))

    elements = okf_elements(document(outer), HwpSource(dict(NUMBERS)))

    [grid_table] = [e for e in elements if e.table is not None]
    assert [c.text for c in grid_table.table.cells] == ["앞 글\n그림 글\n뒤 글", ""]  # type: ignore[union-attr]


def test_default_document_keeps_an_ocr_table_in_a_cell_as_its_own_table() -> None:
    outer = outer_table(paragraphs_around_a_picture(ocr_table("g", 0, [["가", "나"], ["다", "라"]])))

    elements = visible(document(outer), NUMBERS)

    assert [content for kind, _, content in shape(elements) if kind == "table"] == [
        (1, 2, True, ("앞 글\n뒤 글", "")),
        (2, 2, True, ("가", "나", "다", "라")),
    ]


# --- 공개 hwp와 모의 OCR ----------------------------------------------------------------------------------------


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def read_lines(self, picture: PillowImage.Image) -> list[OcrLine]:
        return [OcrLine((2.0, 2.0, 42.0, 12.0), "첫글", (2.0, 12.0, 22.0, 32.0), 0.9)]


def read_with_ocr(path: Path) -> tuple[bytes, Canonical, dict[str, tuple[bytes, str]]]:
    data = path.read_bytes()
    conversion = convert(data, load_ocr=FixedOcr)
    return data, conversion.canonical, conversion.images


def cell_text_with_ocr(elements: list[OkfElement]) -> str:
    [text] = [c.text for e in elements if e.table is not None for c in e.table.cells if "첫글" in c.text]
    return text


@pytest.mark.corpus
def test_build_document_with_ocr_keeps_the_ocr_line_where_the_picture_is_in_a_cell() -> None:
    data, canonical, images = read_with_ocr(MIDDLE_CELL_PICTURE)

    text = cell_text_with_ocr(document_from_canonical(data, canonical, images, "").elements)

    assert text.index("첫글") < text.index(AFTER_THE_PICTURE)


@pytest.mark.corpus
def test_hwp_views_with_ocr_puts_the_ocr_line_at_the_end_of_that_cell(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(MIDDLE_CELL_PICTURE)

    views = hwp_views(data, canonical, images, image_dir=tmp_path, rea=False, grid=False)

    assert views.document is not None
    text = cell_text_with_ocr(views.document.elements)
    assert text.index(AFTER_THE_PICTURE) < text.index("첫글") and text.endswith("첫글")
