"""REQ-ENG-013: hwpx는 hwp5와 같은 문서 모델을 만든다.

같은 내용을 hwp5와 hwpx로 저장한 쌍(hwpjs 시험 자료)에서 두 문서 모델의 요소 id·종류·글과 제목 단계·출처가 100% 같은지 본다.
조판 모델(쪽)과 H2 무결 문서 비율(TH-02)은 hwpx 조판과 짝 정답 PDF가 없어 이 시험 밖이다.
"""

import io
import zipfile
from collections.abc import Iterable, Iterator
from functools import cache

import pytest
from external_inputs import corpus_root

from docengine import api
from docengine.engines.hwp import convert
from docengine.engines.hwpx import HwpxNode, read_tree
from docengine.model import Document, HeadingSource, Kind, iter_all_elements

CORPUS = corpus_root()
PAIR_DIR = "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures"
#: 같은 이름의 .hwp·.hwpx가 함께 있는 쌍. password-12345는 암호 문서라 뺐다.
PAIRS = (
    "aligns", "borderfill", "charshape", "charstyle", "chart", "example", "facename", "facename2",
    "footnote-endnote", "headerfooter", "hwpSummaryInformation", "hyperlink",
    "issue144-fields-crossing-lineseg-boundary", "issue30", "latex", "linespacing", "lists-bullet", "lists",
    "matrix", "multicolumns-in-common-controls", "multicolumns-layout", "multicolumns-widths", "multicolumns",
    "noori", "outline", "page", "pagedefs", "parashape", "sample-5017-pics", "sample-5017", "selfintroduce",
    "shapecontainer-2", "shapeline", "shapepict-scaled", "shaperect", "strikethrough", "tabdef", "table-bug",
    "table-caption", "table-position", "table", "table2", "textbox", "underline-styles",
)  # fmt: skip

Row = tuple[str, Kind, str | None]
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"


def pair_bytes(name: str, suffix: str) -> bytes:
    path = CORPUS / PAIR_DIR / f"{name}.{suffix}"
    assert path.is_file(), f"쌍 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path.read_bytes()


def hwpx_rows(nodes: Iterable[HwpxNode]) -> Iterator[Row]:
    for node in nodes:
        yield node.id, node.kind, node.text
        yield from hwpx_rows(node.children)


@cache
def hwp5_rows(name: str) -> tuple[Row, ...]:
    document = convert(pair_bytes(name, "hwp")).canonical.document
    return tuple((e.id, e.kind, e.text) for e in iter_all_elements(document))


def all_hwpx_rows(name: str) -> tuple[Row, ...]:
    tree = read_tree(pair_bytes(name, "hwpx"))
    return (*hwpx_rows(tree.body), *hwpx_rows(tree.furniture), *hwpx_rows(tree.notes))


@pytest.mark.parametrize("name", PAIRS)
@pytest.mark.corpus
def test_hwpx_pair_has_same_ids_kinds_and_text(name: str) -> None:
    assert all_hwpx_rows(name) == hwp5_rows(name)


HeadingRow = tuple[str, int, HeadingSource]


def heading_rows(document: Document) -> tuple[HeadingRow, ...]:
    return tuple((e.id, e.heading.level, e.heading.source) for e in iter_all_elements(document) if e.heading)


@cache
def hwp5_document(name: str) -> Document:
    return convert(pair_bytes(name, "hwp")).canonical.document


def hwpx_document(name: str) -> Document:
    return api.parse(pair_bytes(name, "hwpx"), "a.hwpx").document


@pytest.mark.parametrize("name", PAIRS)
@pytest.mark.corpus
def test_hwpx_pair_has_same_heading_levels_and_sources(name: str) -> None:
    assert heading_rows(hwpx_document(name)) == heading_rows(hwp5_document(name))


def layout_rows(document: Document) -> tuple[tuple[str, bool], ...]:
    return tuple((e.id, e.table.layout_table) for e in iter_all_elements(document) if e.table is not None)


@pytest.mark.parametrize("name", PAIRS)
@pytest.mark.corpus
def test_hwpx_pair_marks_same_tables_as_layout_tables(name: str) -> None:
    assert layout_rows(hwpx_document(name)) == layout_rows(hwp5_document(name))


@pytest.mark.corpus
def test_pairs_cover_headings_chosen_by_look() -> None:
    sources = {source for name in PAIRS for _, _, source in heading_rows(hwp5_document(name))}

    assert {HeadingSource.OUTLINE_LEVEL, HeadingSource.FONT_EMPHASIS, HeadingSource.NUMBER_MARKER} <= sources


@pytest.mark.corpus
def test_pairs_cover_tables_notes_furniture_and_shapes() -> None:
    kinds = {kind for name in PAIRS for _, kind, _ in hwp5_rows(name)}

    assert {Kind.TABLE, Kind.TABLE_CELL, Kind.FOOTNOTE, Kind.ENDNOTE, Kind.HEADER, Kind.FOOTER} <= kinds
    assert {Kind.PICTURE, Kind.TEXT_BOX, Kind.SHAPE, Kind.FORMULA, Kind.CAPTION} <= kinds


def hwpx_with_section(section_xml: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/section0.xml", section_xml)
        archive.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
    return buffer.getvalue()


def test_field_end_is_not_counted_as_control() -> None:
    # hwp5에서 필드 시작은 확장 컨트롤(CTRL_HEADER)이고 필드 끝은 인라인 컨트롤이라 번호를 차지하지 않는다.
    section = (
        f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p><hp:run>'
        '<hp:ctrl><hp:fieldBegin type="HYPERLINK"/></hp:ctrl><hp:t>링크</hp:t><hp:ctrl><hp:fieldEnd/></hp:ctrl>'
        '<hp:tbl rowCnt="1" colCnt="1"><hp:tr><hp:tc><hp:cellAddr colAddr="0" rowAddr="0"/>'
        "<hp:subList><hp:p><hp:run><hp:t>칸</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr></hp:tbl>"
        "</hp:run></hp:p></hs:sec>"
    )

    rows = list(hwpx_rows(read_tree(hwpx_with_section(section)).body))

    assert rows == [
        ("s0", Kind.SECTION, None),
        ("s0.p0", Kind.PARAGRAPH, "링크"),
        ("s0.p0.c1", Kind.TABLE, None),
        ("s0.p0.c1/r0c0", Kind.TABLE_CELL, None),
        ("s0.p0.c1/r0c0/p0", Kind.PARAGRAPH, "칸"),
    ]
