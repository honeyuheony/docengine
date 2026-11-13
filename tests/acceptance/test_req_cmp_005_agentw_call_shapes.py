"""REQ-CMP-005: agent-w가 docparse 0.4.0을 부르는 모양 23개가 호환 계층에서도 docparse처럼 동작한다.

호출 모양은 회사 대조 보고서(심층 리뷰 2.4절 표)의 「agent-w가 부르는 모양」 칸에서 표의 줄 차례대로 옮겼다.
agent-w 코드와 파일은 옮기지 않았다. 회사가 쓴 호출 스크립트 자체는 받지 못했으므로 23개의 묶음은 표에서 다시 짰다.
기대값은 docparse 0.4.0의 실행 결과(같은 표의 「두 환경의 실행 결과」 칸)다. 아직 맞추지 못한 모양은 strict xfail로
이유와 예상 오류를 적었다. 맞춰지면 strict라서 실패로 드러난다. 같은 이유가 docs/compat/mapping.md에 있다.
"""

import dataclasses
import importlib.metadata
import os
from collections.abc import Callable
from pathlib import Path

import pytest

import docparse
from docparse._gap import CompatGapError
from docparse.document import Element, ElementKind, OkfDocument
from docparse.errors import DocumentParseError, VersionMismatchError
from docparse.extractors.select import FormatNotInstalledError, UnknownFormatError, source_kind_of
from docparse.layout import CellLook, TableLook, cell_look_for
from docparse.outline import recompute_section_paths, release_orphan_cell_pictures, split_note_line
from docparse.render import render_text
from docparse.render_rea import build_rea_layout, render_rea_page_html

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
#: 회사 출력 비교의 d01(짧은 기사·각주·표·그림). 같은 파일이 공개 rhwp 표본에 있다.
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"


@pytest.fixture(scope="module")
def d01() -> Path:
    assert D01.is_file(), f"표본 {D01}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return D01


@pytest.fixture(scope="module")
def document(d01: Path) -> OkfDocument:
    return docparse.build_document(d01)


def table_element(elements: list[Element] | tuple[Element, ...]) -> Element:
    return next(element for element in elements if element.kind == ElementKind.TABLE)


def test_01_output_version_text_is_the_stored_parser_version() -> None:
    assert docparse.OUTPUT_VERSION["text"] == "0.3.4"


def test_02_installed_docparse_version_is_readable() -> None:
    # docparse 0.4.0은 "0.4.0"을 내지만, 호환 계층은 1.x 판으로 낸다(근거: 요구사항 정의서 본문 13절 첫 문단,
    # 저장소 밖 문서라 지휘자가 전달함).
    version = importlib.metadata.version("docparse")

    assert version == f"1.0.0.dev0+docengine.{importlib.metadata.version('docengine')}"


@pytest.mark.corpus
def test_03_build_document_writes_pictures_into_image_dir(d01: Path, tmp_path: Path) -> None:
    built = docparse.build_document(d01, image_dir=tmp_path)

    images = [element for element in built.elements if element.kind == ElementKind.IMAGE]
    assert images and all(element.image_path is not None for element in images)
    assert all(Path(element.image_path).parent == tmp_path for element in images if element.image_path)
    assert all(Path(element.image_path).stat().st_size > 0 for element in images if element.image_path)


@pytest.mark.corpus
def test_04_build_document_takes_one_positional_path(document: OkfDocument) -> None:
    assert isinstance(document, OkfDocument)
    assert document.source_kind == "hwp"


@pytest.mark.corpus
def test_05_plain_chunks_are_objects_with_text_section_path_and_page(document: OkfDocument) -> None:
    chunks = docparse.chunk_document(document, ceiling=800, text_style="plain")

    assert chunks
    assert all(isinstance(chunk.text, str) and chunk.text for chunk in chunks)
    assert all(isinstance(chunk.section_path, tuple) for chunk in chunks)
    assert all(chunk.page_start is None or chunk.page_start >= 1 for chunk in chunks)
    assert all(chunk.char_count == len(chunk.text) <= 800 for chunk in chunks)


@pytest.mark.corpus
def test_06_read_table_grid_takes_a_path_and_keeps_the_file_grid(d01: Path) -> None:
    grid = docparse.read_table_grid(d01)

    assert isinstance(grid, docparse.TableGrid)
    table = table_element(grid.elements)
    assert table.table is not None and (table.table.num_rows, table.table.num_cols) == (6, 5)


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="TableLook을 채울 세로 정렬·자간·장평·문단 모양이 docengine 정본에 없다(mapping.md)",
)
def test_07_table_look_is_found_by_the_table_source_paragraph(d01: Path) -> None:
    grid = docparse.read_table_grid(d01)

    look = grid.tables.get(table_element(grid.elements).source_paragraph or "")
    assert isinstance(look, TableLook)


@pytest.mark.corpus
@pytest.mark.xfail(strict=True, raises=CompatGapError, reason="rea 서식 JSON 형식 2의 구조를 모른다(mapping.md)")
def test_08_read_hwp_view_returns_layout_and_table_grid(d01: Path, tmp_path: Path) -> None:
    layout, grid = docparse.read_hwp_view(d01, tmp_path)

    assert isinstance(layout, dict) and isinstance(grid, docparse.TableGrid)


@pytest.mark.corpus
def test_09_document_fields_read_and_replace(document: OkfDocument) -> None:
    assert document.elements and all(isinstance(element, Element) for element in document.elements)
    # 계약 표본 출력에서 build_document(path)의 title은 NoneType이었다. 「원본 이름 줄기」는 JSON 내보내기 값이다.
    assert document.title is None
    assert document.metadata.get("머리말") == "상공신문"

    renamed = dataclasses.replace(document, title="바뀐 제목")

    assert renamed.title == "바뀐 제목" and renamed.elements == document.elements


@pytest.mark.corpus
def test_10_element_kind_compares_and_element_is_replaced(document: OkfDocument) -> None:
    table = table_element(document.elements)

    promoted = dataclasses.replace(table, kind=ElementKind.HEADING)

    assert table.kind == ElementKind.TABLE == "table"
    assert promoted.kind is ElementKind.HEADING and promoted.reading_order == table.reading_order


@pytest.mark.xfail(strict=True, raises=CompatGapError, reason="주석 줄을 나누는 규칙을 모른다(mapping.md)")
def test_11_split_note_line_splits_a_note_line_in_two() -> None:
    head, body = split_note_line("(주: 1) 보건복지부 자료)")

    assert isinstance(head, str) and isinstance(body, str)


@pytest.mark.corpus
@pytest.mark.xfail(strict=True, raises=CompatGapError, reason="주인 없는 칸 그림의 판정 규칙을 모른다(mapping.md)")
def test_12_release_orphan_cell_pictures_returns_an_element_list(document: OkfDocument) -> None:
    released = release_orphan_cell_pictures(list(document.elements))

    assert all(isinstance(element, Element) for element in released)


def test_13_recompute_section_paths_follows_heading_levels() -> None:
    elements = [
        Element(ElementKind.HEADING, 1, text="가", level=1),
        Element(ElementKind.PARAGRAPH, 2, text="본문"),
        Element(ElementKind.HEADING, 3, text="나", level=2),
        Element(ElementKind.PARAGRAPH, 4, text="본문"),
        Element(ElementKind.HEADING, 5, text="다", level=1),
        Element(ElementKind.PARAGRAPH, 6, text="본문"),
    ]

    paths = [element.section_path for element in recompute_section_paths(elements)]

    assert paths == [("가",), ("가",), ("가", "나"), ("가", "나"), ("다",), ("다",)]


def test_14_cell_look_for_finds_the_cell_look_at_its_start_position() -> None:
    cell = CellLook("구분", None, None, None, None, None, 50.0, 3.0, "CENTER")
    look = TableLook({(0, 0): cell})

    assert cell_look_for(look, 0, 0, "구분") is cell
    assert cell_look_for(look, 1, 0, "") is None


@pytest.mark.corpus
def test_15_render_text_takes_the_element_list(document: OkfDocument) -> None:
    text = render_text(document.elements)

    assert "중산층 이상 연금 줄어" in text and "적립금" in text
    assert not text.startswith("---")


@pytest.mark.corpus
def test_16_render_text_refuses_the_document_itself(document: OkfDocument) -> None:
    with pytest.raises(TypeError):
        render_text(document)  # type: ignore[arg-type]


@pytest.mark.corpus
@pytest.mark.xfail(strict=True, raises=CompatGapError, reason="rea 서식 JSON 형식 2의 구조를 모른다(mapping.md)")
def test_17_build_rea_layout_returns_a_layout_dict(d01: Path, tmp_path: Path) -> None:
    layout = build_rea_layout(d01, tmp_path)

    assert isinstance(layout, dict)


@pytest.mark.corpus
@pytest.mark.xfail(strict=True, raises=CompatGapError, reason="rea 서식 JSON 형식 2의 구조를 모른다(mapping.md)")
def test_18_render_rea_page_html_renders_every_page_of_a_stored_layout(d01: Path, tmp_path: Path) -> None:
    layout = build_rea_layout(d01, tmp_path)
    image_url: Callable[[object], str] = lambda image: "image"

    html = "".join(render_rea_page_html(layout, image_url=image_url))

    assert html


@pytest.mark.corpus
def test_19_parse_error_is_a_value_error_with_a_code(d01: Path, tmp_path: Path) -> None:
    broken = tmp_path / "broken.hwp"
    broken.write_bytes(d01.read_bytes()[:4096])

    with pytest.raises(DocumentParseError) as raised:
        docparse.build_document(broken)

    assert isinstance(raised.value, ValueError)
    assert raised.value.code == "parse_error"


def test_20_version_mismatch_is_caught_apart_from_parse_errors() -> None:
    error = VersionMismatchError("0.3.0", "0.3.4")

    assert isinstance(error, ValueError)
    assert not isinstance(error, DocumentParseError)


def test_21_missing_component_is_caught_as_unknown_format() -> None:
    try:
        raise FormatNotInstalledError("pdf")
    except UnknownFormatError as caught:
        assert isinstance(caught, FormatNotInstalledError)


def test_22_source_kind_of_reads_only_the_name() -> None:
    assert source_kind_of(Path("없는이름.hwp")) == "hwp"
    assert source_kind_of(Path("x.png")) == "image"
    with pytest.raises(UnknownFormatError):
        source_kind_of(Path("x.알수없음"))


@pytest.mark.corpus
def test_23_source_kind_of_an_existing_hwp_is_hwp(d01: Path) -> None:
    assert source_kind_of(d01) == "hwp"
