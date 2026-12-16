"""REQ-ENG-010: hwp5 주 엔진은 rea-hwp를 확장해 정본을 만든다.

접합부가 rea-hwp 결과를 잃지 않는지(그린 글자·그림·쪽)와 정본 계약(스키마, 원본 주소 id, 위치 근거)을 실제 H1 문서로 본다.
"""

import json
import re
import xml.etree.ElementTree as ET
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root
from jsonschema import Draft202012Validator

from docengine.engines import REGISTRY, EngineOptions, run
from docengine.engines.hwp import Conversion, convert
from docengine.engines.hwp.binary import HwpDocument
from docengine.engines.hwp_layout import Image as SceneImage
from docengine.engines.hwp_layout import RenderOptions, page_to_svg, render_pages
from docengine.model import (
    DECORATION,
    Fill,
    FormatCode,
    GlyphRun,
    Hatch,
    HatchKind,
    Image,
    Kind,
    Line,
    address,
    from_json,
    invariant_problems,
    iter_all_elements,
    iter_draw_items,
    to_json,
)
from docengine.view.svg import page_svg

#: REA_HWP_CORPUS로 준 H1 말뭉치. 주지 않으면 corpus 표시가 있는 시험을 건너뛴다.
CORPUS = corpus_root()
REPO = Path(__file__).resolve().parents[2]
SCHEMA = Draft202012Validator(
    json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text(encoding="utf-8"))
)
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
EQUATION_PICTURE = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
SAMPLES = [TEXT, TABLES, EQUATION_PICTURE]
#: 1쪽 표 칸 하나에 배경색 위 세로줄 무늬(#0099ff)가 있다.
HATCHED = "oss/pyhwp/tests__hwp5_tests__fixtures__sample-5017.hwp"


def corpus_bytes(relative: str) -> bytes:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path.read_bytes()


@cache
def converted(relative: str) -> Conversion:
    return convert(corpus_bytes(relative))


@cache
def scenes(relative: str) -> list[Any]:
    return render_pages(HwpDocument.open(corpus_bytes(relative)), options=RenderOptions.from_environment())


def drawn_glyphs(conversion: Conversion) -> list[tuple[int, str, float, float, float]]:
    pages = conversion.canonical.pages or ()
    return [
        (page.page, char, x, item.baseline_y, advance)
        for page in pages
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
        for char, x, advance in source_chars(item)
    ]


def source_chars(run: GlyphRun) -> list[tuple[str, float, float]]:
    """원본에 저장된 글자마다 (글자, x, 전진폭). 표시 글자로 바꾼 조각은 글리프 하나라 모든 글자가 첫 x에 있다."""
    advances = run.advances or (0.0,) * len(run.text)
    if run.source_text is None:
        return list(zip(run.text, run.x, advances, strict=True))
    return [(char, run.x[0], advances[0] if i == 0 else 0.0) for i, char in enumerate(run.source_text)]


def test_req_eng_010_hwp5_main_engine_is_rea_hwp() -> None:
    assert FormatCode.HWP5 in REGISTRY.registered_formats()
    assert REGISTRY.main_engine(FormatCode.HWP5).name == "rea-hwp"


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_req_eng_010_canonical_passes_schema_and_invariants(relative: str) -> None:
    canonical = converted(relative).canonical
    errors = [
        f"{list(error.absolute_path)}: {error.message}" for error in SCHEMA.iter_errors(json.loads(to_json(canonical)))
    ]
    assert errors[:5] == []
    assert invariant_problems(canonical) == []


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_req_eng_010_every_drawn_glyph_of_rea_hwp_is_kept_in_order(relative: str) -> None:
    expected = [
        (
            page.number,
            char,
            round(glyph.x / 100, 3),
            round(glyph.y / 100, 3),
            round(glyph.advance / 100, 3) if i == 0 else 0.0,
        )
        for page in scenes(relative)
        for glyph in page.glyphs
        for i, char in enumerate(glyph.char)
    ]
    assert drawn_glyphs(converted(relative)) == expected


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_req_eng_010_pages_match_rea_hwp_page_sizes(relative: str) -> None:
    pages = converted(relative).canonical.pages or ()
    assert [(p.page, p.width, p.height) for p in pages] == [
        (s.number, round(s.width / 100, 3), round(s.height / 100, 3)) for s in scenes(relative)
    ]


@pytest.mark.corpus
def test_req_eng_010_pictures_keep_bytes_and_uncropped_boxes() -> None:
    conversion = converted(EQUATION_PICTURE)
    pages = conversion.canonical.pages or ()
    images = [item for page in pages for item in iter_draw_items(page.items) if isinstance(item, Image)]
    expected = [item for page in scenes(EQUATION_PICTURE) for item in page.items if isinstance(item, SceneImage)]
    assert len(images) == len(expected) == 1
    assert {image.ref for image in images} == set(conversion.images)
    x, y = round(expected[0].x / 100, 3), round(expected[0].y / 100, 3)
    assert images[0].box[:2] == (x, y)


@pytest.mark.corpus
def test_req_eng_010_element_ids_are_source_addresses() -> None:
    elements = list(iter_all_elements(converted(TABLES).canonical.document))
    assert all(address.is_hwp_address(e.id) and e.id == e.source_address for e in elements)
    assert [e.id for e in converted(TABLES).canonical.document.body] == ["s0"]


@pytest.mark.corpus
def test_req_eng_010_table_cells_are_addressed_by_row_and_col() -> None:
    elements = list(iter_all_elements(converted(TABLES).canonical.document))
    cells = [e for e in elements if e.kind is Kind.TABLE_CELL]
    assert len(cells) > 10
    for cell in cells:
        assert cell.cell is not None
        assert cell.id.endswith(f"/r{cell.cell.row}c{cell.cell.col}")


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_req_eng_010_every_paragraph_with_text_has_anchor_on_a_rendered_page(relative: str) -> None:
    canonical = converted(relative).canonical
    page_numbers = {page.page for page in canonical.pages or ()}
    unanchored = []
    for element in iter_all_elements(canonical.document):
        has_text = element.kind is Kind.PARAGRAPH and (element.text or "").strip()
        if has_text and (not element.anchors or not {a.page for a in element.anchors} <= page_numbers):
            unanchored.append(element.id)
    assert unanchored == []


@pytest.mark.corpus
def test_req_eng_010_paragraph_glyphs_are_owned_by_their_paragraph() -> None:
    canonical = converted(TEXT).canonical
    texts = {e.id: e.text or "" for e in iter_all_elements(canonical.document)}
    owned: dict[str, str] = {}
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            if isinstance(item, GlyphRun) and item.element != DECORATION:
                owned[item.element] = owned.get(item.element, "") + item.text
    assert len(owned) > 3
    for element, drawn in owned.items():
        # 문단 번호(「1.」 등)는 그려지지만 문단 글에는 없다.
        assert "".join(texts[element].split()) in "".join(drawn.split()), element
        assert "\r" not in texts[element]


@pytest.mark.corpus
def test_req_eng_010_engine_run_streams_every_page_in_order() -> None:
    stream = run(corpus_bytes(TABLES), "a.hwp", EngineOptions())
    numbers = [page.page for page in stream]
    result = stream.result()
    assert numbers == [s.number for s in scenes(TABLES)]
    assert result.metadata.format is FormatCode.HWP5
    assert result.metadata.page_count == len(numbers)


def is_private_use(char: str) -> bool:
    return 0xE000 <= ord(char) <= 0xF8FF or ord(char) >= 0xF0000


@pytest.mark.corpus
def test_req_eng_010_equation_glyphs_are_drawn_as_unicode_and_keep_source() -> None:
    runs = [
        item
        for page in converted(EQUATION_PICTURE).canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun) and item.font_name == "HYhwpEQ"
    ]
    converted_runs = [run for run in runs if run.source_text is not None]
    assert len(converted_runs) > 100
    assert all(any(is_private_use(c) for c in run.source_text or "") for run in converted_runs)
    assert sum(any(is_private_use(c) for c in run.text) for run in runs) < 0.05 * len(runs)


def owners_of(relative: str, kind: type) -> dict[Kind, int]:
    canonical = converted(relative).canonical
    kinds = {e.id: e.kind for e in iter_all_elements(canonical.document)}
    counts: dict[Kind, int] = {}
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            if isinstance(item, kind) and item.element != DECORATION:
                counts[kinds[item.element]] = counts.get(kinds[item.element], 0) + 1
    return counts


@pytest.mark.corpus
def test_req_eng_010_table_borders_are_owned_by_tables() -> None:
    assert owners_of(TABLES, Line).get(Kind.TABLE, 0) > 20


@pytest.mark.corpus
def test_req_eng_010_pictures_are_owned_by_picture_elements() -> None:
    assert owners_of(EQUATION_PICTURE, Image) == {Kind.PICTURE: 1}


@pytest.mark.corpus
def test_req_eng_010_equation_glyphs_are_owned_by_formula_elements() -> None:
    assert owners_of(EQUATION_PICTURE, GlyphRun).get(Kind.FORMULA, 0) > 50


@pytest.mark.corpus
def test_req_eng_010_cells_are_anchored_by_their_cell_boxes() -> None:
    canonical = converted(TABLES).canonical
    cells = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.TABLE_CELL]
    assert cells and all(cell.anchors for cell in cells)
    for cell in cells:
        # 칸 안 그림·글상자는 칸 밖에 떠 있을 수 있어 문단만 본다.
        for child in (c for c in cell.children if c.kind is Kind.PARAGRAPH):
            for anchor in child.anchors:
                frames = [a.boxes for a in cell.anchors if a.page == anchor.page]
                assert frames, (cell.id, child.id)
                for x0, y0, x1, y1 in anchor.boxes:
                    assert any(
                        f[0] - 1 <= x0 and f[1] - 1 <= y0 and y1 <= f[3] + 1 for boxes in frames for f in boxes
                    ), (cell.id, child.id)


#: 글이 없으면 그릴 것도 없는 요소. 표·칸·그림·수식·도형은 글이 없어도 위치 근거가 있어야 한다.
TEXT_ONLY_KINDS = {Kind.SECTION, Kind.PARAGRAPH, Kind.CAPTION, Kind.TEXT_BOX, Kind.HEADER, Kind.FOOTER, Kind.FOOTNOTE}


def has_text(element: Any) -> bool:
    return bool((element.text or "").strip()) or any(has_text(child) for child in element.children)


@pytest.mark.parametrize("relative", SAMPLES)
@pytest.mark.corpus
def test_req_eng_010_every_element_with_something_to_draw_has_anchor(relative: str) -> None:
    canonical = converted(relative).canonical
    missing = [
        e.id
        for e in iter_all_elements(canonical.document)
        if not e.anchors and not (e.kind in TEXT_ONLY_KINDS and not has_text(e))
    ]
    assert missing == []


@pytest.mark.corpus
def test_req_eng_010_engine_run_hands_over_picture_bytes_of_the_canonical() -> None:
    stream = run(corpus_bytes(EQUATION_PICTURE), "a.hwp", EngineOptions())
    result = stream.result()
    refs = {item.ref for page in result.pages or () for item in iter_draw_items(page.items) if isinstance(item, Image)}
    assert refs and set(stream.images) == refs
    assert stream.images == converted(EQUATION_PICTURE).images


def hatch_fills(relative: str) -> list[tuple[int, Fill]]:
    return [
        (page.page, item)
        for page in converted(relative).canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, Fill) and item.hatch is not None
    ]


@pytest.mark.corpus
def test_req_eng_010_hatch_rect_of_rea_hwp_is_kept_as_hatch_fill() -> None:
    # rea-hwp 장면 Rect(30514, 26637, 20227×2882 HU). 쪽 높이 841.88pt를 정수 pt로 자른 841을 4pt 칸으로 나눈 나머지가 격자 원점 y다.
    [(page, fill)] = hatch_fills(HATCHED)
    assert page == scenes(HATCHED)[0].number
    assert (fill.box, fill.paint, fill.hatch) == (
        (305.14, 266.37, 507.41, 295.19),
        None,
        Hatch(HatchKind.VERTICAL, "#0099ff", 4.0, (0.0, 1.0)),
    )


@pytest.mark.corpus
def test_req_eng_010_canonical_with_hatch_passes_schema_and_round_trips() -> None:
    canonical = converted(HATCHED).canonical
    text = to_json(canonical)
    assert [error.message for error in SCHEMA.iter_errors(json.loads(text))][:5] == []
    assert from_json(text).pages == canonical.pages


def stroked_paths(svg: str, color: str) -> list[tuple[list[float], str | None]]:
    paths = ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}path")
    return [
        ([float(value) for value in re.findall(r"-?[0-9.]+", path.get("d", ""))], path.get("stroke-width"))
        for path in paths
        if path.get("stroke") == color
    ]


@pytest.mark.corpus
def test_req_eng_010_page_svg_draws_hatch_where_rea_hwp_draws_it() -> None:
    conversion = converted(HATCHED)
    page = (conversion.canonical.pages or ())[0]
    [(ours, our_width)] = stroked_paths(page_svg(page, conversion.images), "#0099ff")
    [(theirs, their_width)] = stroked_paths(page_to_svg(scenes(HATCHED)[0], equation_fallback=True), "#0099ff")
    assert our_width == their_width
    assert len(ours) == len(theirs) > 8
    assert max(abs(a - b) for a, b in zip(ours, theirs, strict=True)) <= 0.002
