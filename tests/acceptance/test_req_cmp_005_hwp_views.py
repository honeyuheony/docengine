"""REQ-CMP-005: docparse.assemble.hwp_views는 이미 만든 정본으로 OKF 문서·rea 서식·표 격자를 hwp_source 한 번으로 조립한다.

docparse 0.4.0에 없는 docengine 확장이다(docs/compat/mapping.md 「hwp_views」). 공개 말뭉치 hwp와 모의 PageOcr,
손으로 만든 정본으로 확인한다. 손으로 만든 정본 시험은 말뭉치 없이 돈다.
"""

import dataclasses
from pathlib import Path

import pytest
from external_inputs import corpus_root
from PIL import Image as PillowImage
from test_req_cmp_004_cell_ocr import ocr_paragraph, ocr_table
from test_req_cmp_004_unfold_tables import document, node, paragraph

import docparse
import docparse.assemble
import docparse.render_rea
from docengine.api import parse
from docengine.engines.hwp import convert
from docengine.engines.image.page_model import OcrLine
from docengine.model import Canonical, Element, Kind
from docparse._okf import hwp_source
from docparse.assemble import HwpViews, hwp_views
from docparse.document import ElementKind
from docparse.render_rea import rea_layout

CORPUS = corpus_root()
#: 1쪽 공개 보도자료(회사 대조 d01과 같은 문서).
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"
#: 표 칸 안 그림 넷. READABLE만 OCR 하한(72×24pt)보다 크다.
CELL_PICTURES = CORPUS / "oss" / "rhwp" / "hwp-img-001.hwp"
READABLE = "s0.p0.c2/r2c0/p0.c0"
#: 배경을 그림으로 채운 글상자 하나(요소 s0.p0.c2), 그 위 조판 글자 2개.
TEXT_BOX_BACKGROUND = CORPUS / "oss" / "pyhwp" / "tests__hwp5_tests__fixtures__shapecontainer-2.hwp"
TEXT_BOX = "s0.p0.c2"
#: 제목 스타일이 없는 보도자료. 엔진 제목을 켤 때만 PRESS_TITLE이 제목이 된다(test_req_cmp_004_engine_headings.py와 같은 문서).
PRESS_RELEASE = CORPUS / "public" / "kr_156369128_189359172.hwp"
PRESS_TITLE = "문화재보호법 시행령 일부개정 공포‧시행"
PREFIX = "[그림 속 글] "


class FixedOcr:
    name = "fixed-ocr"
    version = "1"

    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines

    def read_lines(self, picture: PillowImage.Image) -> list[OcrLine]:
        return list(self.lines)


#: 그림 안에서 위아래로 멀리 떨어진 두 줄. 그림 OCR이 문단 둘(…/ocr1.0, …/ocr1.1)로 묶는다.
TWO_BLOCKS = [
    OcrLine((2.0, 2.0, 42.0, 12.0), "첫글", (2.0, 12.0, 22.0, 32.0), 0.9),
    OcrLine((2.0, 60.0, 42.0, 70.0), "둘글", (2.0, 70.0, 22.0, 32.0), 0.9),
]


def parsed(path: Path) -> tuple[bytes, Canonical, dict[str, tuple[bytes, str]]]:
    data = path.read_bytes()
    images: dict[str, tuple[bytes, str]] = {}
    return data, parse(data, path.name, images=images), images


def read_with_ocr(path: Path) -> tuple[bytes, Canonical, dict[str, tuple[bytes, str]]]:
    data = path.read_bytes()
    conversion = convert(data, load_ocr=lambda: FixedOcr(TWO_BLOCKS))
    return data, conversion.canonical, conversion.images


@pytest.fixture
def hwp_source_calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """docparse.assemble과 docparse.render_rea가 부르는 hwp_source를 센다."""
    calls: list[int] = []

    def counted(data: bytes):  # type: ignore[no-untyped-def]
        calls.append(len(data))
        return hwp_source(data)

    monkeypatch.setattr(docparse.assemble, "hwp_source", counted)
    monkeypatch.setattr(docparse.render_rea, "hwp_source", counted)
    return calls


# --- 기존 세 호출과 같은 결과 ----------------------------------------------------------------------------


@pytest.mark.corpus
@pytest.mark.parametrize("path", [D01, CELL_PICTURES, TEXT_BOX_BACKGROUND], ids=lambda path: path.name)
def test_hwp_views_equals_build_document_read_hwp_view_and_read_table_grid(path: Path, tmp_path: Path) -> None:
    data, canonical, images = parsed(path)

    views = hwp_views(data, canonical, images, image_dir=tmp_path, include_ocr_tables=True)

    layout, grid = docparse.read_hwp_view(path, tmp_path)
    assert dataclasses.replace(views.document, source=str(path)) == docparse.build_document(path, image_dir=tmp_path)  # type: ignore[arg-type]
    assert views.rea == layout
    assert views.grid == grid == docparse.read_table_grid(path)
    assert (views.rea_error, views.grid_error, views.image_dir) == (None, None, tmp_path)


@pytest.mark.corpus
def test_hwp_views_reads_the_hwp_records_once(hwp_source_calls: list[int], tmp_path: Path) -> None:
    data, canonical, images = parsed(D01)

    hwp_views(data, canonical, images, image_dir=tmp_path)
    once = len(hwp_source_calls)
    docparse.build_document(D01, image_dir=tmp_path)
    docparse.read_hwp_view(D01, tmp_path)

    assert (once, len(hwp_source_calls) - once) == (1, 3)


@pytest.mark.corpus
def test_hwp_views_without_any_view_returns_none_for_each(tmp_path: Path) -> None:
    data, canonical, images = parsed(D01)

    views = hwp_views(data, canonical, images, image_dir=tmp_path, document=False, rea=False, grid=False)

    assert (views.document, views.rea, views.rea_error, views.grid, views.grid_error, views.grid_warnings) == (
        None,
        None,
        None,
        None,
        None,
        0,
    )


# --- rea와 표 격자의 실패는 서로 독립 ---------------------------------------------------------------------


@pytest.mark.corpus
def test_rea_failure_leaves_the_grid_and_the_document(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data, canonical, images = parsed(D01)

    def broken(*_: object, **__: object) -> dict:  # type: ignore[type-arg]
        raise RuntimeError("rea 서식 실패")

    monkeypatch.setattr(docparse.assemble, "rea_layout", broken)
    views = hwp_views(data, canonical, images, image_dir=tmp_path)

    assert (views.rea, views.rea_error) == (None, "RuntimeError")
    assert views.grid == docparse.read_table_grid(D01) and views.grid_error is None
    assert views.document is not None and views.document.elements


@pytest.mark.corpus
def test_grid_failure_leaves_rea(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data, canonical, images = parsed(D01)
    expected_rea = docparse.read_hwp_view(D01, tmp_path)[0]

    def broken(*_: object, **__: object) -> None:
        raise KeyError("표 격자 실패")

    monkeypatch.setattr(docparse.assemble, "_table_grid", broken)
    views = hwp_views(data, canonical, images, image_dir=tmp_path)

    assert (views.grid, views.grid_error) == (None, "KeyError")
    assert views.rea == expected_rea and views.rea_error is None


# --- rea 투명 OCR 글 층 --------------------------------------------------------------------------------


def ocr_text_lines(views: HwpViews) -> list[tuple[str, str]]:
    assert views.rea is not None
    return [
        (line["text"], line["paragraph"])
        for page in views.rea["pages"]
        for line in page["text_lines"]
        if line["text"] in {"첫글", "둘글"}
    ]


@pytest.mark.corpus
def test_ocr_lines_of_a_text_box_background_picture_join_the_rea_text_layer(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(TEXT_BOX_BACKGROUND)

    views = hwp_views(data, canonical, images, image_dir=tmp_path)

    owner = views.figure_paragraphs[TEXT_BOX]
    assert owner is not None and ocr_text_lines(views) == [("첫글", owner), ("둘글", owner)]
    assert views.rea is not None
    [layer] = [page["text_layer"] for page in views.rea["pages"] if "첫글" in page["text_layer"]]
    assert f"data-source-paragraph={owner!r}".replace("'", '"') in layer


@pytest.mark.corpus
def test_figure_paragraph_is_the_source_paragraph_of_the_picture_element(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(CELL_PICTURES)

    views = hwp_views(data, canonical, images, image_dir=tmp_path)

    assert views.document is not None
    images_by_paragraph = [e.source_paragraph for e in views.document.elements if e.kind == ElementKind.IMAGE]
    assert set(views.figure_paragraphs) == {figure.element for figure in canonical.figures}
    assert sorted(images_by_paragraph) == sorted(p for p in views.figure_paragraphs.values() if p is not None)
    assert ocr_text_lines(views) == [
        ("첫글", views.figure_paragraphs[READABLE]),
        ("둘글", views.figure_paragraphs[READABLE]),
    ]


@pytest.mark.corpus
def test_rea_layout_without_located_keeps_ocr_lines_out(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(TEXT_BOX_BACKGROUND)

    plain = rea_layout(data, canonical, images, tmp_path)

    assert plain == rea_layout(data, canonical, images, tmp_path, located=hwp_source(data).paragraphs)
    assert not [line for page in plain["pages"] for line in page["text_lines"] if line["text"] in {"첫글", "둘글"}]


# --- 그림 OCR 글 접두사 ------------------------------------------------------------------------------------


@pytest.mark.corpus
def test_prefix_goes_before_the_first_ocr_paragraph_of_a_text_box_only(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(TEXT_BOX_BACKGROUND)

    views = hwp_views(data, canonical, images, image_dir=tmp_path, ocr_block_prefix=PREFIX)

    assert views.document is not None
    assert [e.text for e in views.document.elements if e.text.endswith(("첫글", "둘글"))] == [PREFIX + "첫글", "둘글"]


@pytest.mark.corpus
def test_prefix_goes_once_before_the_ocr_lines_at_the_end_of_a_cell(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(CELL_PICTURES)

    views = hwp_views(data, canonical, images, image_dir=tmp_path, ocr_block_prefix=PREFIX)

    assert views.document is not None
    cells = [c.text for e in views.document.elements if e.table is not None for c in e.table.cells if "첫글" in c.text]
    assert len(cells) == 1 and cells[0].endswith(f"{PREFIX}첫글\n둘글") and cells[0].count(PREFIX) == 1


@pytest.mark.corpus
def test_without_prefix_the_document_equals_build_document_on_the_same_canonical(tmp_path: Path) -> None:
    data, canonical, images = read_with_ocr(TEXT_BOX_BACKGROUND)

    views = hwp_views(data, canonical, images, image_dir=tmp_path)

    expected = docparse.assemble.document_from_canonical(data, canonical, images, "", image_dir=tmp_path)
    assert views.document == expected


# --- 손으로 만든 정본: OCR 표와 접두사 --------------------------------------------------------------------


def picture_with_ocr(*children: Element) -> Element:
    return node("g", Kind.PICTURE, *children)


def body_picture_canonical() -> Canonical:
    """본문 문단 아래 그림 하나에 OCR 문단과 OCR 표가 붙은 hwpx 모양 정본(hwp 원본 기록 없이 조립된다)."""
    figure = picture_with_ocr(ocr_paragraph("g", 0, "그림 제목"), ocr_table("g", 1, [["가", "나"], ["다", "라"]]))
    return document(paragraph("a", "본문", figure))


def okf_tables(elements: object) -> list[list[str]]:
    return [[c.text for c in e.table.cells] for e in elements if e.table is not None]  # type: ignore[attr-defined]


def test_ocr_table_is_left_out_of_the_grid_by_default_and_kept_in_the_document(tmp_path: Path) -> None:
    views = hwp_views(b"", body_picture_canonical(), {}, image_dir=tmp_path, rea=False)

    assert views.grid is not None and views.document is not None
    assert okf_tables(views.grid.elements) == []
    assert okf_tables(views.document.elements) == [["가", "나", "다", "라"]]


def test_ocr_table_stays_in_the_grid_when_ocr_tables_are_included(tmp_path: Path) -> None:
    views = hwp_views(b"", body_picture_canonical(), {}, image_dir=tmp_path, rea=False, include_ocr_tables=True)

    assert views.grid is not None and okf_tables(views.grid.elements) == [["가", "나", "다", "라"]]


def test_grid_warnings_count_the_warning_for_an_ocr_table_without_a_source_paragraph(tmp_path: Path) -> None:
    included = hwp_views(b"", body_picture_canonical(), {}, image_dir=tmp_path, rea=False, include_ocr_tables=True)
    left_out = hwp_views(b"", body_picture_canonical(), {}, image_dir=tmp_path, rea=False)

    assert (included.grid_warnings, left_out.grid_warnings) == (1, 0)


def test_prefix_is_not_put_into_the_cells_of_an_ocr_table_in_the_body(tmp_path: Path) -> None:
    views = hwp_views(b"", body_picture_canonical(), {}, image_dir=tmp_path, rea=False, ocr_block_prefix=PREFIX)

    assert views.document is not None
    texts = [e.text for e in views.document.elements if e.kind == ElementKind.PARAGRAPH]
    assert texts == ["본문", PREFIX + "그림 제목"]
    assert okf_tables(views.document.elements) == [["가", "나", "다", "라"]]


def test_prefix_skips_an_ocr_table_that_comes_before_the_first_ocr_paragraph(tmp_path: Path) -> None:
    figure = picture_with_ocr(ocr_table("g", 0, [["가", "나"]]), ocr_paragraph("g", 1, "표 아래 글"))
    canonical = document(paragraph("a", "본문", figure))

    views = hwp_views(b"", canonical, {}, image_dir=tmp_path, rea=False, ocr_block_prefix=PREFIX)

    assert views.document is not None
    assert [e.text for e in views.document.elements if e.kind == ElementKind.PARAGRAPH] == [
        "본문",
        PREFIX + "표 아래 글",
    ]
    assert okf_tables(views.document.elements) == [["가", "나"]]


@pytest.mark.corpus
def test_engine_headings_argument_overrides_the_environment_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    data, canonical, images = parsed(PRESS_RELEASE)

    def headings(views: HwpViews) -> list[str]:
        assert views.document is not None
        return [e.text for e in views.document.elements if e.kind == ElementKind.HEADING]

    monkeypatch.setenv(docparse.assemble.ENGINE_HEADINGS_ENV, "1")
    off = hwp_views(data, canonical, images, image_dir=tmp_path, rea=False, grid=False, engine_headings=False)
    monkeypatch.delenv(docparse.assemble.ENGINE_HEADINGS_ENV)
    on = hwp_views(data, canonical, images, image_dir=tmp_path, rea=False, grid=False, engine_headings=True)

    assert PRESS_TITLE not in headings(off) and PRESS_TITLE in headings(on)
