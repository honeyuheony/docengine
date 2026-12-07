"""REQ-CMP-005: agent-w가 부르는 서식 보기·추출기·평가·OKF 쓰기 호출이 계약 표본 출력의 구조(키 이름과 형)대로 값을 낸다.

키 이름은 2차 계약 JSON의 sample.shapes에서 옮겼다. 뜻을 몰라 빈 값으로 둔 칸은 docs/compat/mapping.md에 있다.
"""

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from external_inputs import corpus_root

import docparse
from docparse._gap import CompatGapError
from docparse.chunk.model import Chunk
from docparse.document import Cell, Element, ElementKind, Table
from docparse.eval.hwp_source import read_grade_signals, read_table_shapes
from docparse.eval.tables import TableShape
from docparse.extractors.hwp import HwpExtractor
from docparse.extractors.select import UnknownFormatError
from docparse.layout import CellLook, Layout, TableLook
from docparse.render_rea import REA_LAYOUT_FORMAT, build_rea_layout, render_rea_page_html

CORPUS = corpus_root()
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"
SAMPLES = CORPUS / "_clones" / "rhwp" / "samples"
#: 계약 표본 출력의 키.
LAYOUT_KEYS = {"docparse_version", "format", "pages", "rea_hwp_version"}
PAGE_KEYS = {"height_pt", "svg", "text_layer", "text_lines", "width_pt"}
LINE_KEYS = {"baseline_pt", "paragraph", "size_pt", "text", "width_pt", "x_pt"}
OKF_KEYS = {
    "description",
    "docparse_chunk_index",
    "docparse_page_end",
    "docparse_page_start",
    "docparse_section_path",
    "generated",
    "sources",
    "tags",
    "title",
    "type",
}


@pytest.fixture(scope="module")
def layout(tmp_path_factory: pytest.TempPathFactory) -> dict:  # type: ignore[type-arg]
    return build_rea_layout(D01, tmp_path_factory.mktemp("images"))


@pytest.mark.corpus
def test_rea_layout_has_the_contract_keys_and_one_page_per_document_page(layout: dict) -> None:  # type: ignore[type-arg]
    assert set(layout) == LAYOUT_KEYS and layout["format"] == REA_LAYOUT_FORMAT
    assert len(layout["pages"]) == 1
    page = layout["pages"][0]
    assert set(page) == PAGE_KEYS and page["svg"].startswith("<svg")
    assert page["text_lines"] and all(set(line) == LINE_KEYS for line in page["text_lines"])


@pytest.mark.corpus
def test_rea_layout_carries_the_docparse_version_agent_w_records(layout: dict) -> None:  # type: ignore[type-arg]
    # 5차 회사 대조: agent-w가 기록하는 판은 docparse 0.4.0의 「0.4.0」이다.
    assert layout["docparse_version"] == "0.4.0"


@pytest.mark.corpus
def test_rea_text_line_paragraph_is_the_element_source_paragraph(layout: dict) -> None:  # type: ignore[type-arg]
    heading = next(e for e in docparse.build_document(D01).elements if e.text == "중산층 이상 연금 줄어")
    lines = [line for line in layout["pages"][0]["text_lines"] if "중산층 이상 연금 줄어" in line["text"]]

    assert [line["paragraph"] for line in lines] == [heading.source_paragraph]
    assert all(re.fullmatch(r"\d+:\d+", line["paragraph"]) for line in layout["pages"][0]["text_lines"])


@pytest.mark.corpus
def test_rea_layout_writes_pictures_into_image_dir_and_the_svg_points_at_them(tmp_path: Path) -> None:
    layout = build_rea_layout(D01, tmp_path)

    written = sorted(path.name for path in tmp_path.iterdir())
    assert written
    assert all(f'href="{name}"' in layout["pages"][0]["svg"] for name in written)


@pytest.mark.corpus
def test_read_hwp_view_returns_the_rea_layout_and_the_table_grid(layout: dict, tmp_path: Path) -> None:  # type: ignore[type-arg]
    view, grid = docparse.read_hwp_view(D01, tmp_path)

    assert view["pages"][0]["text_lines"] == layout["pages"][0]["text_lines"]
    assert grid == docparse.read_table_grid(D01)


@pytest.mark.corpus
def test_rea_page_html_marks_every_text_line_with_its_source_paragraph(layout: dict) -> None:  # type: ignore[type-arg]
    pages = render_rea_page_html(layout, image_url=lambda image: "image")

    assert len(pages) == len(layout["pages"])
    marked = re.findall(r'data-source-paragraph="([^"]*)"', pages[0])
    assert marked == [line["paragraph"] for line in layout["pages"][0]["text_lines"]]
    names = re.findall(r'<image\b[^>]*?\bhref="([^"]*)"', layout["pages"][0]["svg"])
    assert names and re.findall(r'<image\b[^>]*?\bhref="([^"]*)"', pages[0]) == ["image"] * len(names)
    assert not any(f'href="{name}"' in pages[0] for name in names)
    assert layout["pages"][0]["svg"] in render_rea_page_html(layout)[0]


@pytest.mark.corpus
def test_extractor_for_a_hwp_is_a_hwp_extractor() -> None:
    extractor = docparse.extractor_for(D01)

    assert isinstance(extractor, HwpExtractor) and extractor.image_dir is None


def test_extractor_for_other_formats_is_unfinished_and_unknown_names_are_refused() -> None:
    with pytest.raises(CompatGapError):
        docparse.extractor_for(Path("보고서.pdf"))
    with pytest.raises(UnknownFormatError):
        docparse.extractor_for(Path("보고서.알수없음"))


@pytest.mark.corpus
def test_grade_signals_count_nested_tables_as_the_tables_inside_cells() -> None:
    # 중첩 표를 내지 않던 코드와 표 수가 달랐던 만큼이다(d02 52 대 55, d07 96 대 112, docs/compat/mapping.md).
    assert read_grade_signals(SAMPLES / "2022년 국립국어원 업무계획.hwp").nested_table_count == 3
    assert read_grade_signals(SAMPLES / "kps-ai.hwp").nested_table_count == 16


@pytest.mark.corpus
def test_grade_signals_of_d01_count_its_text_box_and_no_equation() -> None:
    signals = read_grade_signals(D01)

    assert (signals.equation_count, signals.nested_table_count) == (0, 0)
    assert signals.textbox_count >= 1


@pytest.mark.corpus
def test_table_shapes_follow_the_table_grid() -> None:
    assert read_table_shapes(D01) == [TableShape(rows=6, cols=5, merged_cells=0, readable=False)]


@pytest.mark.corpus
def test_write_okf_writes_one_markdown_file_per_chunk_with_the_contract_front_matter(tmp_path: Path) -> None:
    chunks = docparse.chunk_document(docparse.build_document(D01))
    stamp = datetime(2026, 11, 13, tzinfo=UTC)

    written = docparse.write_okf(chunks, tmp_path, generated_at=stamp)

    assert len(written) == len(chunks) and all(path.suffix == ".md" for path in written)
    for index, (path, chunk) in enumerate(zip(written, chunks, strict=True)):
        text = path.read_text(encoding="utf-8")
        head, body = text[4:].split("\n---\n", 1)
        keys = dict(line.split(": ", 1) for line in head.splitlines())
        assert set(keys) == OKF_KEYS
        assert keys["docparse_chunk_index"] == str(index) and keys["generated"] == f'"{stamp.isoformat()}"'
        assert body == chunk.text + "\n"


def test_write_okf_of_no_chunks_writes_nothing(tmp_path: Path) -> None:
    assert docparse.write_okf([], tmp_path / "okf") == []
    assert list((tmp_path / "okf").iterdir()) == []


@pytest.mark.corpus
def test_read_table_grid_tables_are_keyed_only_by_table_elements() -> None:
    grid = docparse.read_table_grid(D01)

    keys = {e.source_paragraph for e in grid.elements if e.kind == ElementKind.TABLE}
    assert set(grid.tables) == keys


#: 빈 값 칸이 든 결과를 내는 호출 → WARNING에 들어갈 칸 이름. agent-w는 이 로거의 경고 수를 저장한다.
EMPTY_FIELD_CALLS = {
    "docparse.extractor_for": (lambda folder: docparse.extractor_for(Path("보고서.hwp")), "strict"),
    "docparse.write_okf": (lambda folder: docparse.write_okf([CHUNK], folder), "tags"),
}
CHUNK = Chunk(
    text="본문",
    source_name="a.hwp",
    source_kind="hwp",
    doc_id=None,
    role="body",
    heading_text=None,
    section_path=(),
    page_start=1,
    page_end=1,
    reading_order_start=1,
    reading_order_end=1,
    char_count=2,
)


def gap_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "docparse.extractors.hwp.extract"]


@pytest.mark.parametrize("name", sorted(EMPTY_FIELD_CALLS))
def test_calls_with_empty_fields_leave_one_warning_naming_them(
    name: str, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    call, field = EMPTY_FIELD_CALLS[name]
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"):
        call(tmp_path)

    warnings = gap_warnings(caplog)
    assert len(warnings) == 1 and name in warnings[0] and field in warnings[0]


@pytest.mark.corpus
def test_table_grid_leaves_no_warning_and_table_shapes_leaves_one(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"):
        docparse.read_table_grid(D01)
    assert len(gap_warnings(caplog)) == 0, gap_warnings(caplog)

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"):
        read_table_shapes(D01)
    assert [message for message in gap_warnings(caplog) if "readable" in message] != []


#: 파일 격자 추출기를 바꿔 끼운 결과. agent-w 경고 집계 시험은 없는 파일 이름으로 read_table_grid를 부르고, 이 메서드를 바꿔 끼우는 것으로 추론했다.
SWAPPED_TABLE = Element(ElementKind.TABLE, 1, table=Table(1, 1, [Cell("바꿔 끼운 칸", 0, 0)]), source_paragraph="0:7")
SWAPPED_LOOK = TableLook({(0, 0): CellLook("바꿔 끼운 칸", None, None, None, None, None, 40.0, 10.0, "CENTER")})


@pytest.fixture
def swapped_extractor(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, bool, object]]:
    calls: list[tuple[object, bool, object]] = []

    def extract_with_layout(self, path, *, document=None):  # type: ignore[no-untyped-def]
        calls.append((path, self.visible_tables, document))
        logging.getLogger("docparse.extractors.hwp.extract").warning("바꿔 끼운 추출기의 경고")
        return [SWAPPED_TABLE], Layout(tables={"0:7": SWAPPED_LOOK})

    monkeypatch.setattr(HwpExtractor, "extract_with_layout", extract_with_layout)
    return calls


@pytest.mark.corpus
def test_read_table_grid_returns_what_the_grid_extractor_gives(
    swapped_extractor: list[tuple[object, bool, object]],
) -> None:
    grid = docparse.read_table_grid(D01)

    assert grid == docparse.TableGrid((SWAPPED_TABLE,), {"0:7": SWAPPED_LOOK})
    assert swapped_extractor == [(D01, False, None)]


def test_read_table_grid_leaves_the_file_to_the_extractor(
    swapped_extractor: list[tuple[object, bool, object]], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"):
        grid = docparse.read_table_grid(Path("없는 표 문서.hwp"))

    assert grid.elements == (SWAPPED_TABLE,) and grid.tables == {"0:7": SWAPPED_LOOK}
    assert gap_warnings(caplog) == ["바꿔 끼운 추출기의 경고"]


@pytest.mark.corpus
def test_file_grid_extractor_gives_the_grid_elements_and_their_table_looks() -> None:
    elements, layout = HwpExtractor(image_dir=None, strict=False, visible_tables=False).extract_with_layout(D01)

    tables = [element.source_paragraph for element in elements if element.kind == ElementKind.TABLE]
    assert isinstance(elements, list) and isinstance(layout, Layout)
    assert tables and set(layout.tables) == set(tables) and layout.images == {}


@pytest.mark.corpus
def test_read_hwp_view_takes_its_table_grid_from_the_grid_extractor_and_its_warning_is_counted(
    swapped_extractor: list[tuple[object, bool, object]], caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"):
        view, grid = docparse.read_hwp_view(D01, tmp_path)

    assert grid == docparse.TableGrid((SWAPPED_TABLE,), {"0:7": SWAPPED_LOOK})
    assert gap_warnings(caplog) == ["바꿔 끼운 추출기의 경고"]
    assert [(path, visible) for path, visible, _ in swapped_extractor] == [(D01, False)]
    assert len(view["pages"]) == 1


@pytest.mark.corpus
def test_read_hwp_view_reads_the_file_once_and_hands_it_to_the_grid_extractor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    parsed: list[str | None] = []
    real_parse = docparse.assemble.parse

    def counting_parse(data, name, **options):  # type: ignore[no-untyped-def]
        parsed.append(name)
        return real_parse(data, name, **options)

    monkeypatch.setattr(docparse.assemble, "parse", counting_parse)

    _, grid = docparse.read_hwp_view(D01, tmp_path)

    assert parsed == [D01.name]
    monkeypatch.setattr(docparse.assemble, "parse", real_parse)
    assert grid == docparse.read_table_grid(D01)


def test_grid_extractor_refuses_a_document_made_outside_the_compat_layer() -> None:
    extractor = HwpExtractor(image_dir=None, strict=False, visible_tables=False)

    with pytest.raises(CompatGapError):
        extractor.extract_with_layout(Path("없는 표 문서.hwp"), document=object())
