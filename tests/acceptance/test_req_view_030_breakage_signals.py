"""REQ-VIEW-030: 정답 자료 없이 쪽마다 깨짐 신호(글 손실률, 글자 상자 겹침률, 쪽 밖 넘침 수, 그림 누락 수, 실패)를 계산해 정본에 기록한다."""

import os
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.model import (
    DECORATION,
    SCHEMA_VERSION,
    Anchor,
    Canonical,
    Document,
    Element,
    EngineInfo,
    EngineLog,
    EngineRole,
    FontClass,
    GlyphRun,
    IdStability,
    Image,
    Kind,
    Metadata,
    Method,
    Page,
    ResultVersion,
)
from docengine.view.breakage import page_signals

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


def paragraph(element_id: str, text: str, page: int, box: tuple[float, float, float, float]) -> Element:
    return Element(element_id, Kind.PARAGRAPH, element_id, Method.SOURCE_STRUCTURE, (Anchor(page, (box,)),), text=text)


def run(run_id: str, owner: str, text: str, x0: float, baseline: float, size: float = 10.0) -> GlyphRun:
    return GlyphRun(
        id=run_id, element=owner, text=text, x=tuple(x0 + size * i for i in range(len(text))), baseline_y=baseline,
        font_name="함초롬바탕", font_class=FontClass.SERIF, size=size, bold=False, italic=False, color="#000000",
        width_ratio=200.0, letter_spacing=0.0,
    )  # fmt: skip


def canonical(elements: tuple[Element, ...], items: tuple[GlyphRun, ...], width: float = 200.0) -> Canonical:
    section = Element("s0", Kind.SECTION, "s0", Method.SOURCE_STRUCTURE, (), children=elements)
    return Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=ResultVersion(1, 1),
        metadata=Metadata(),
        document=Document((section,), (), (), (), 0.0),
        warnings=(),
        engine_log=EngineLog((EngineInfo(EngineRole.MAIN, "t", "0"),), False, ()),
        id_stability=IdStability.SOURCE,
        breakage=(),
        pages=(Page(1, width, 300.0, items),),
    )


def test_req_view_030_clean_page_has_no_signal() -> None:
    doc = canonical(
        (paragraph("s0.p0", "가나", 1, (10, 10, 60, 30)), paragraph("s0.p1", "다라", 1, (10, 40, 60, 60))),
        (run("r0", "s0.p0", "가나", 10, 25), run("r1", "s0.p1", "다라", 10, 55)),
    )
    signals = page_signals(doc, {})
    assert [(s.page, s.text_loss_ratio, s.overlap_ratio, s.overflow_count, s.missing_image_count) for s in signals] == [
        (1, 0.0, 0.0, 0, 0)
    ]


def test_req_view_030_undrawn_paragraph_letters_are_text_loss() -> None:
    doc = canonical((paragraph("s0.p0", "가나 다라", 1, (10, 10, 60, 30)),), (run("r0", "s0.p0", "가나", 10, 25),))
    assert page_signals(doc, {})[0].text_loss_ratio == 0.5


def test_req_view_030_glyphs_of_different_lines_on_top_of_each_other_overlap() -> None:
    doc = canonical(
        (paragraph("s0.p0", "가나", 1, (10, 10, 60, 30)), paragraph("s0.p1", "다라", 1, (10, 10, 60, 30))),
        (run("r0", "s0.p0", "가나", 10, 25), run("r1", "s0.p1", "다라", 10, 25)),
    )
    assert page_signals(doc, {})[0].overlap_ratio > 0.4


def test_req_view_030_glyphs_of_one_line_do_not_count_as_overlap() -> None:
    doc = canonical((paragraph("s0.p0", "가가", 1, (10, 10, 60, 30)),), (run("r0", "s0.p0", "가가", 10, 25),))
    tight = GlyphRun(**{**run("r0", "s0.p0", "가가", 10, 25).__dict__, "x": (10.0, 11.0)})
    assert page_signals(canonical(doc.document.body[0].children, (tight,)), {})[0].overlap_ratio == 0.0


def test_req_view_030_glyph_beyond_page_edge_is_overflow() -> None:
    doc = canonical(
        (paragraph("s0.p0", "가나", 1, (150, 10, 230, 30)),), (run("r0", "s0.p0", "가나", 185, 25),), width=200.0
    )
    assert page_signals(doc, {})[0].overflow_count == 1


def test_req_view_030_missing_images_are_counted_per_page() -> None:
    doc = canonical((paragraph("s0.p0", "가", 1, (10, 10, 60, 30)),), (run("r0", "s0.p0", "가", 10, 25),))
    assert page_signals(doc, {1: 2})[0].missing_image_count == 2


def test_req_view_030_hwp_engine_records_signals_for_every_page() -> None:
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    result = convert(path.read_bytes()).canonical
    pages = result.pages or ()
    assert [s.page for s in result.breakage] == [p.page for p in pages]
    assert all(s.text_loss_ratio < 0.02 and s.overflow_count == 0 and not s.failed for s in result.breakage)


def test_req_view_030_glyphs_of_one_formula_do_not_overlap_each_other() -> None:
    formula = Element("s0.p0.c0", Kind.FORMULA, "s0.p0.c0", Method.SOURCE_STRUCTURE, (), text="x^2")
    stacked = (run("r0", "s0.p0.c0", "x", 10, 25), run("r1", "s0.p0.c0", "2", 12, 22))
    assert page_signals(canonical((formula,), stacked), {})[0].overlap_ratio == 0.0


def test_req_view_030_picture_partly_off_page_is_not_overflow() -> None:
    picture = Element(
        "s0.p0.c0", Kind.PICTURE, "s0.p0.c0", Method.SOURCE_STRUCTURE, (Anchor(1, ((150, 10, 260, 60),)),)
    )
    image = Image("s0.p0.c0", (150.0, 10.0, 260.0, 60.0), "ab" * 32, "image/png")
    doc = canonical((picture,), ())
    doc = Canonical(**{**doc.__dict__, "pages": (Page(1, 200.0, 300.0, (image,)),)})
    assert page_signals(doc, {})[0].overflow_count == 0


def test_req_view_030_formula_glyph_beyond_page_edge_is_not_overflow() -> None:
    formula = Element("s0.p0.c0", Kind.FORMULA, "s0.p0.c0", Method.SOURCE_STRUCTURE, (), text="x")
    assert page_signals(canonical((formula,), (run("r0", "s0.p0.c0", "가나", 185, 25),)), {})[0].overflow_count == 0


def test_req_view_030_paragraph_never_laid_out_is_not_page_text_loss() -> None:
    hidden = Element("s0.p1", Kind.PARAGRAPH, "s0.p1", Method.SOURCE_STRUCTURE, (), text="안내문")
    doc = canonical((paragraph("s0.p0", "가나", 1, (10, 10, 60, 30)), hidden), (run("r0", "s0.p0", "가나", 10, 25),))
    assert page_signals(doc, {})[0].text_loss_ratio == 0.0


def test_req_view_030_shadow_copy_of_same_letter_is_not_overlap() -> None:
    shadow = (run("r0", DECORATION, "가", 10, 25), run("r1", DECORATION, "가", 10.5, 25.5))
    assert page_signals(canonical((), shadow), {})[0].overlap_ratio == 0.0
