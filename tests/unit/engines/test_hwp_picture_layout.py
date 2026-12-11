"""hwp5 그림 OCR 레이아웃(PictureReader.layout)과 머리말 그림 건너뛰기를 손으로 만든 쪽과 그림으로 확인한다."""

import dataclasses
import hashlib
import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image as PillowImage
from PIL import ImageDraw

from docengine.engines import EngineOptions
from docengine.engines.hwp import engine as hwp_engine
from docengine.engines.hwp.figures import collect_figures
from docengine.engines.hwp.picture_ocr import PictureReader, with_picture_text
from docengine.engines.image.page_model import OcrLine
from docengine.model import (
    Box,
    Clip,
    Document,
    Element,
    FigureText,
    FontClass,
    GlyphRun,
    Image,
    Kind,
    Method,
    OcrOutcome,
    Page,
    from_json,
    invariant_problems,
)

SAMPLE = Path(__file__).parents[1] / "model" / "fixtures" / "sample_canonical.json"
PICTURE = "s0.p1.c0"
#: 400×200화소 그림을 쪽 (100pt, 200pt)부터 200×100pt로 그린다. 화소 하나가 0.5pt다.
AT_100_200: Box = (100.0, 200.0, 300.0, 300.0)


def encoded(picture: PillowImage.Image) -> tuple[str, bytes]:
    out = io.BytesIO()
    picture.save(out, "PNG")
    return hashlib.sha256(out.getvalue()).hexdigest(), out.getvalue()


def ruled_table_png() -> tuple[str, bytes]:
    """2×2 괘선 표. 바깥 테두리 (20, 20)~(380, 180)화소, 가운데 세로선 x=200, 가로선 y=100."""
    picture = PillowImage.new("RGB", (400, 200), "white")
    pen = ImageDraw.Draw(picture)
    for y in (20, 100, 180):
        pen.line([(20, y), (380, y)], fill="black", width=2)
    for x in (20, 200, 380):
        pen.line([(x, 20), (x, 180)], fill="black", width=2)
    return encoded(picture)


def cell_line(left: float, top: float, text: str) -> OcrLine:
    return OcrLine(
        (left, top, left + 20 * len(text), top + 24), text, tuple(left + 20 * i for i in range(len(text))), 0.9
    )


TABLE_REF, TABLE_PNG = ruled_table_png()
TABLE_LINES = [
    cell_line(40, 45, "품목"),
    cell_line(220, 45, "가격"),
    cell_line(40, 125, "사과"),
    cell_line(220, 125, "천원"),
]


def letter_ink(pen: ImageDraw.ImageDraw, left: int, top: int, count: int, width: int, height: int, stroke: int) -> None:
    """글자 대신 ㄷ 모양 획을 그린다. 제목 판정은 줄 안 잉크의 몸통 높이와 획 두께만 본다."""
    for i in range(count):
        x = left + i * width
        pen.rectangle([x + 2, top, x + width - 3, top + stroke - 1], fill="black")
        pen.rectangle([x + 2, top + height - stroke, x + width - 3, top + height - 1], fill="black")
        pen.rectangle([x + 2, top, x + 1 + stroke, top + height - 1], fill="black")


def titled_page_png() -> tuple[tuple[str, bytes], list[OcrLine]]:
    """굵고 큰 첫 줄 아래 본문 여섯 줄."""
    picture = PillowImage.new("RGB", (600, 400), "white")
    pen = ImageDraw.Draw(picture)
    letter_ink(pen, 40, 30, 4, 40, 36, 6)
    lines = [OcrLine((40, 26, 200, 70), "가나다라", tuple(40 + 40 * i for i in range(4)), 0.9)]
    for row in range(6):
        top = 110 + row * 30
        letter_ink(pen, 40, top, 20, 20, 16, 2)
        lines.append(OcrLine((40, top - 3, 440, top + 19), "본문" * 10, tuple(40 + 20 * i for i in range(20)), 0.9))
    return encoded(picture), lines


class FakeOcr:
    name = "fake-ocr"
    version = "1"

    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines

    def read_lines(self, picture: PillowImage.Image) -> list[OcrLine]:
        return list(self.lines)


def page_with(*items: Image) -> Page:
    return Page(1, 600.0, 800.0, items)


def read_table(layout: bool) -> tuple[PictureReader, list[GlyphRun], Page]:
    ocr = FakeOcr(TABLE_LINES)
    reader = PictureReader(lambda: ocr, layout=layout)
    drawn = page_with(Image(PICTURE, AT_100_200, TABLE_REF, "image/png"))
    runs = reader.read_page(drawn, {TABLE_REF: (TABLE_PNG, "image/png")})
    return reader, runs, dataclasses.replace(drawn, items=(*drawn.items, *runs))


def subtree(element: Element) -> list[Element]:
    return [element, *(inner for child in element.children for inner in subtree(child))]


def inside(box: Box, outer: Box) -> bool:
    return outer[0] <= box[0] <= box[2] <= outer[2] and outer[1] <= box[1] <= box[3] <= outer[3]


def test_ruled_table_inside_a_picture_at_100_200_is_one_table() -> None:
    reader, _, _ = read_table(layout=True)
    text = reader.texts[PICTURE]
    # 글자 수는 표 칸 문단 넷(두 글자씩)의 합이다.
    assert (text.outcome, text.tables, text.headings, text.lines, text.chars) == (OcrOutcome.READ, 1, 0, 4, 8)
    [table] = reader.children[PICTURE]
    assert (table.kind, table.table.rows, table.table.cols) == (Kind.TABLE, 2, 2)  # type: ignore[union-attr]
    cells = {(c.cell.row, c.cell.col): c.children[0].text for c in table.children}  # type: ignore[union-attr]
    assert cells == {(0, 0): "품목", (0, 1): "가격", (1, 0): "사과", (1, 1): "천원"}


def test_every_glyph_of_the_picture_table_starts_inside_the_shown_box() -> None:
    _, runs, _ = read_table(layout=True)
    assert len(runs) == 4
    assert all(AT_100_200[0] <= run.x[0] <= AT_100_200[2] for run in runs)
    assert all(AT_100_200[1] <= run.baseline_y <= AT_100_200[3] for run in runs)
    assert [run.x for run in runs] == [(120.0, 130.0), (210.0, 220.0), (120.0, 130.0), (210.0, 220.0)]


def test_every_box_of_the_picture_table_lies_on_the_page_inside_the_shown_box() -> None:
    reader, _, _ = read_table(layout=True)
    [table] = reader.children[PICTURE]
    boxes = [box for element in subtree(table) for anchor in element.anchors for box in anchor.boxes]
    assert len(boxes) == 9
    assert all(inside(box, AT_100_200) for box in boxes)
    # 첫 칸은 화소 (20, 20)~(200, 100)의 괘선 사이, 쪽에서는 (110, 210)~(200, 250)pt다. 선 두께 2화소만큼 어긋날 수 있다.
    first_cell = table.children[0].anchors[0].boxes[0]
    assert all(abs(got - want) <= 1.0 for got, want in zip(first_cell, (110.0, 210.0, 200.0, 250.0), strict=True))


def test_picture_table_and_its_descendants_are_named_under_the_ocr_block() -> None:
    reader, runs, _ = read_table(layout=True)
    [table] = reader.children[PICTURE]
    top = f"{PICTURE}/ocr1.0"
    assert [e.id for e in subtree(table)][:3] == [top, f"{top}/r0c0", f"{top}/r0c0/p0"]
    assert all(e.source_address == e.id for e in subtree(table))
    first = table.children[0].children[0]
    assert (first.parent_cell, [entry.run for entry in first.glyph_map]) == (f"{top}/r0c0", [f"{top}/r0c0/p0.g0"])
    assert (runs[0].id, runs[0].element) == (f"{top}/r0c0/p0.g0", f"{top}/r0c0/p0")
    assert reader.texts[PICTURE].elements == (top,)


def test_picture_table_elements_are_all_marked_ocr() -> None:
    reader, _, _ = read_table(layout=True)
    [table] = reader.children[PICTURE]
    assert {e.method for e in subtree(table)} == {Method.OCR}


def test_laid_out_picture_text_keeps_the_canonical_invariants() -> None:
    reader, _, drawn = read_table(layout=True)
    sample = from_json(SAMPLE.read_text(encoding="utf-8"))
    picture = Element(PICTURE, Kind.PICTURE, PICTURE, Method.SOURCE_STRUCTURE, ())
    document = with_picture_text(Document((picture,), (), (), (), 0.0), reader.children)
    canonical = dataclasses.replace(sample, document=document, pages=(drawn,), figures=())
    assert invariant_problems(canonical) == []
    assert len(document.body[0].children) == 1


def test_large_bold_first_line_of_a_picture_becomes_a_heading() -> None:
    (ref, data), lines = titled_page_png()
    ocr = FakeOcr(lines)
    reader = PictureReader(lambda: ocr, layout=True)
    reader.read_page(
        page_with(Image(PICTURE, (100.0, 200.0, 400.0, 400.0), ref, "image/png")), {ref: (data, "image/png")}
    )
    assert (reader.texts[PICTURE].headings, reader.texts[PICTURE].tables) == (1, 0)
    first = reader.children[PICTURE][0]
    assert (first.kind, first.text) == (Kind.HEADING, "가나다라")


def test_without_layout_the_picture_table_lines_stay_paragraphs() -> None:
    reader, runs, _ = read_table(layout=False)
    assert (reader.texts[PICTURE].tables, reader.texts[PICTURE].headings) == (0, 0)
    assert {e.kind for e in reader.children[PICTURE]} == {Kind.PARAGRAPH}
    assert all(run.element.startswith(f"{PICTURE}/ocr1.") and "/r" not in run.element for run in runs)


def ocr_must_not_load() -> FakeOcr:
    raise AssertionError("머리말 그림을 건너뛰는데 OCR 모델을 불렀다")


def test_furniture_picture_is_skipped_before_ocr() -> None:
    reader = PictureReader(ocr_must_not_load, skip_furniture=lambda element: element == PICTURE)
    drawn = page_with(Image(PICTURE, AT_100_200, TABLE_REF, "image/png"))
    assert reader.read_page(drawn, {TABLE_REF: (TABLE_PNG, "image/png")}) == []
    assert (reader.texts[PICTURE], reader.children) == (FigureText(OcrOutcome.FURNITURE_SKIPPED), {})
    [figure] = collect_figures(
        (drawn,), {TABLE_REF: (TABLE_PNG, "image/png")}, Document((), (), (), (), 0.0), reader.texts
    )
    assert figure.text.outcome is OcrOutcome.FURNITURE_SKIPPED


def test_body_picture_is_still_read_when_furniture_is_skipped() -> None:
    ocr = FakeOcr(TABLE_LINES)
    reader = PictureReader(lambda: ocr, skip_furniture=lambda element: element == "s0.h0/p0.c0")
    reader.read_page(
        page_with(Image(PICTURE, AT_100_200, TABLE_REF, "image/png")), {TABLE_REF: (TABLE_PNG, "image/png")}
    )
    assert reader.texts[PICTURE].outcome is OcrOutcome.READ


def test_hwp_engine_hands_both_picture_options_to_the_converter(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake_convert(*_: object, **options: object) -> SimpleNamespace:
        seen.update(options)
        return SimpleNamespace(canonical="정본")

    monkeypatch.setattr(hwp_engine, "convert", fake_convert)
    ctx = SimpleNamespace(guard=None, emit_page=None, emit_image=None)
    options = EngineOptions(picture_layout=True, ocr_furniture_pictures=False)
    assert hwp_engine.HwpEngine().parse(b"", options, ctx) == "정본"  # type: ignore[arg-type]
    assert (seen["picture_layout"], seen["ocr_furniture_pictures"]) == (True, False)


def read_shared_table(reader: PictureReader, number: int, box: Box, element: str) -> list[GlyphRun]:
    drawn = Page(number, 600.0, 800.0, (Image(element, box, TABLE_REF, "image/png"),))
    return reader.read_page(drawn, {TABLE_REF: (TABLE_PNG, "image/png")})


AT_50_400: Box = (50.0, 400.0, 250.0, 500.0)


def test_element_sharing_a_picture_gets_the_same_layout_as_a_fresh_read() -> None:
    ocr = FakeOcr(TABLE_LINES)
    shared = PictureReader(lambda: ocr, layout=True)
    read_shared_table(shared, 1, AT_100_200, PICTURE)
    shared_runs = read_shared_table(shared, 2, AT_50_400, "s0.p9.c0")
    fresh = PictureReader(lambda: ocr, layout=True)
    fresh_runs = read_shared_table(fresh, 2, AT_50_400, "s0.p9.c0")
    assert (shared.children["s0.p9.c0"], shared_runs) == (fresh.children["s0.p9.c0"], fresh_runs)
    assert shared.texts["s0.p9.c0"] == fresh.texts["s0.p9.c0"]
    [table] = shared.children["s0.p9.c0"]
    assert {anchor.page for e in subtree(table) for anchor in e.anchors} == {2}
    assert all(inside(box, AT_50_400) for e in subtree(table) for anchor in e.anchors for box in anchor.boxes)


def test_layout_and_decoding_of_a_shared_picture_run_once_per_picture_and_scale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import PIL.Image

    from docengine.engines.image import page_structure

    calls = {"layout": 0, "decode": 0}
    real_layout, real_open = page_structure.page_text_tables_and_headings, PIL.Image.open

    def counted_layout(*arguments, **options):  # type: ignore[no-untyped-def]
        calls["layout"] += 1
        return real_layout(*arguments, **options)

    def counted_open(*arguments, **options):  # type: ignore[no-untyped-def]
        calls["decode"] += 1
        return real_open(*arguments, **options)

    monkeypatch.setattr(page_structure, "page_text_tables_and_headings", counted_layout)
    monkeypatch.setattr(PIL.Image, "open", counted_open)
    ocr = FakeOcr(TABLE_LINES)
    reader = PictureReader(lambda: ocr, layout=True)
    read_shared_table(reader, 1, AT_100_200, PICTURE)
    read_shared_table(reader, 2, AT_50_400, "s0.p9.c0")
    assert calls == {"layout": 1, "decode": 1}
    # 그린 크기가 두 배면 배율이 달라 다시 나눈다.
    read_shared_table(reader, 3, (100.0, 200.0, 500.0, 400.0), "s0.p10.c0")
    assert calls == {"layout": 2, "decode": 2}
    assert reader.texts["s0.p10.c0"].tables == 1


def test_element_whose_page_hides_one_line_of_a_shared_picture_is_laid_out_again() -> None:
    ocr = FakeOcr(TABLE_LINES)
    # 둘째 쪽에서는 조판 글자 하나가 "사과" 줄(그림 화소 (40, 125), 쪽 (75, 462.5)) 위에 있어 그 줄이 빠진다.
    cover = GlyphRun(
        "s0.p3.g0", "s0.p3", "가", (75.0,), 470.0, "바탕", FontClass.SERIF, 10.0, False, False, "#000000", 100.0, 0.0
    )
    pages = (
        Page(1, 600.0, 800.0, (Image(PICTURE, AT_100_200, TABLE_REF, "image/png"),)),
        Page(2, 600.0, 800.0, (Image("s0.p9.c0", AT_50_400, TABLE_REF, "image/png"), cover)),
    )
    shared = PictureReader(lambda: ocr, layout=True)
    for drawn in pages:
        shared.read_page(drawn, {TABLE_REF: (TABLE_PNG, "image/png")})
    fresh = PictureReader(lambda: ocr, layout=True)
    fresh.read_page(pages[1], {TABLE_REF: (TABLE_PNG, "image/png")})
    assert (shared.texts["s0.p9.c0"].lines, shared.texts[PICTURE].lines) == (3, 4)
    assert shared.children["s0.p9.c0"] == fresh.children["s0.p9.c0"]


def read_clipped(box: Box, clip: str) -> PictureReader:
    ocr = FakeOcr(TABLE_LINES)
    reader = PictureReader(lambda: ocr, layout=True)
    drawn = page_with(Clip(PICTURE, clip, (Image(PICTURE, box, TABLE_REF, "image/png"),)))  # type: ignore[arg-type]
    reader.read_page(drawn, {TABLE_REF: (TABLE_PNG, "image/png")})
    return reader


def boxes_of(reader: PictureReader) -> list[Box]:
    return [box for child in reader.children[PICTURE] for e in subtree(child) for a in e.anchors for box in a.boxes]


def test_ruled_lines_hidden_by_a_clip_make_no_boxes_outside_the_shown_part() -> None:
    # 2×2 괘선 표 그림의 오른쪽 반 (200, 200)~(300, 300)pt만 보인다. 왼쪽 칸 글은 보이지 않아 빠진다.
    reader = read_clipped(AT_100_200, "M200 200H300V300H200Z")
    assert reader.texts[PICTURE].lines == 2
    assert all(inside(box, (200.0, 200.0, 300.0, 300.0)) for box in boxes_of(reader))


def test_picture_starting_off_the_page_and_clipped_makes_no_negative_boxes() -> None:
    # 그림은 (-50, -20)pt에서 시작하고 (40, 0)~(150, 80)pt만 보인다.
    reader = read_clipped((-50.0, -20.0, 150.0, 80.0), "M40 0H150V80H40Z")
    assert reader.texts[PICTURE].lines == 2
    assert all(inside(box, (40.0, 0.0, 150.0, 80.0)) for box in boxes_of(reader))


def unruled_table_png() -> tuple[tuple[str, bytes], list[OcrLine]]:
    """선 없이 세 열·네 행으로 늘어선 짧은 글. 첫 열이 그림 왼쪽 끝(2화소)에 붙어 있다."""
    picture = PillowImage.new("RGB", (400, 200), "white")
    pen = ImageDraw.Draw(picture)
    lines = []
    for row in range(4):
        for left in (2, 150, 300):
            top = 10 + row * 46
            for i in range(3):
                pen.rectangle([left + i * 20 + 2, top + 4, left + i * 20 + 16, top + 20], fill="black")
            lines.append(cell_line(left, top, "가나다"))
    return encoded(picture), lines


def test_padded_unruled_table_at_the_picture_edge_stays_inside_the_shown_box() -> None:
    (ref, data), lines = unruled_table_png()
    ocr = FakeOcr(lines)
    reader = PictureReader(lambda: ocr, layout=True)
    reader.read_page(page_with(Image(PICTURE, AT_100_200, ref, "image/png")), {ref: (data, "image/png")})
    assert reader.texts[PICTURE].tables == 1
    assert all(inside(box, AT_100_200) for box in boxes_of(reader))


def ruled_png(horizontal: tuple[int, int], verticals: tuple[int, ...]) -> tuple[str, bytes]:
    """y=20·100·180화소에 horizontal 범위의 가로선, verticals 위치에 세로선(20~180화소)을 그은 400×200 그림."""
    picture = PillowImage.new("RGB", (400, 200), "white")
    pen = ImageDraw.Draw(picture)
    for y in (20, 100, 180):
        pen.line([(horizontal[0], y), (horizontal[1], y)], fill="black", width=2)
    for x in verticals:
        pen.line([(x, 20), (x, 180)], fill="black", width=2)
    return encoded(picture)


RIGHT_HALF = "M200 200H300V300H200Z"


def read_drawn(ref: str, data: bytes, lines: list[OcrLine], *drawn: tuple[str, Box, str | None]) -> PictureReader:
    ocr = FakeOcr(lines)
    reader = PictureReader(lambda: ocr, layout=True)
    for number, (element, box, clip) in enumerate(drawn, start=1):
        image = Image(element, box, ref, "image/png")
        item = Clip(element, clip, (image,)) if clip else image
        reader.read_page(Page(number, 600.0, 800.0, (item,)), {ref: (data, "image/png")})  # type: ignore[arg-type]
    return reader


def test_hidden_vertical_rules_do_not_turn_shown_text_into_a_table() -> None:
    # 세로선은 안 보이는 x=20·110화소와 보이는 x=380화소뿐이라, 보이는 오른쪽 반에는 표를 이룰 세로선이 하나다.
    ref, data = ruled_png((20, 380), (20, 110, 380))
    lines = [cell_line(220, 45, "가격표"), cell_line(220, 125, "천원")]
    reader = read_drawn(ref, data, lines, (PICTURE, AT_100_200, RIGHT_HALF))
    assert (reader.texts[PICTURE].lines, reader.texts[PICTURE].tables) == (2, 0)


def test_table_in_the_shown_part_of_a_clipped_picture_is_placed_where_it_is_shown() -> None:
    # 오른쪽 반(210~390화소)에만 2×2 괘선 표가 있다. 첫 칸은 화소 (210, 20)~(300, 100), 쪽 (205, 210)~(250, 250)pt다.
    ref, data = ruled_png((210, 390), (210, 300, 390))
    lines = [cell_line(40, 45, "숨은"), cell_line(220, 45, "가격"), cell_line(310, 45, "수량")]
    lines += [cell_line(220, 125, "천원"), cell_line(310, 125, "두개")]
    reader = read_drawn(ref, data, lines, (PICTURE, AT_100_200, RIGHT_HALF))
    [table] = reader.children[PICTURE]
    cells = {(c.cell.row, c.cell.col): c.children[0].text for c in table.children}  # type: ignore[union-attr]
    assert cells == {(0, 0): "가격", (0, 1): "수량", (1, 0): "천원", (1, 1): "두개"}
    first_cell = table.children[0].anchors[0].boxes[0]
    assert all(abs(got - want) <= 1.0 for got, want in zip(first_cell, (205.0, 210.0, 250.0, 250.0), strict=True))
    assert all(inside(box, (200.0, 200.0, 300.0, 300.0)) for box in boxes_of(reader))


def test_same_picture_with_a_different_clip_is_laid_out_again() -> None:
    # 두 요소가 같은 그림과 같은 남은 줄(오른쪽 반의 글)을 쓰지만, 둘째는 오른쪽 반만 보여 안 보이는 세로선을 쓰지 않아야 한다.
    ref, data = ruled_png((20, 380), (20, 110, 380))
    lines = [cell_line(220, 45, "가격표"), cell_line(220, 125, "천원")]
    reader = read_drawn(ref, data, lines, ("s0.p8.c0", AT_100_200, None), (PICTURE, AT_100_200, RIGHT_HALF))
    assert (reader.texts["s0.p8.c0"].tables, reader.texts[PICTURE].tables) == (1, 0)
