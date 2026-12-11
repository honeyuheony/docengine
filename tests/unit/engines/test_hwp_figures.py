"""hwp5 그림 목록(collect_figures)과 그림 OCR 사유(PictureReader.texts)를 손으로 만든 쪽 모델로 확인한다."""

import hashlib
import io

from PIL import Image as PillowImage

from docengine.engines.hwp.figures import collect_figures
from docengine.engines.hwp.picture_ocr import PictureReader
from docengine.engines.image.page_model import OcrLine
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    DECORATION,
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
)


def png(width: int, height: int) -> bytes:
    out = io.BytesIO()
    PillowImage.new("RGB", (width, height), "white").save(out, "PNG")
    return out.getvalue()


LOGO = png(260, 50)
PHOTO = png(200, 100)
LOGO_REF = hashlib.sha256(LOGO).hexdigest()
PHOTO_REF = hashlib.sha256(PHOTO).hexdigest()
SVG_REF = "c" * 64
BROKEN_REF = "d" * 64
IMAGES = {
    LOGO_REF: (LOGO, "image/png"),
    PHOTO_REF: (PHOTO, "image/png"),
    SVG_REF: (b"<svg/>", "image/svg+xml"),
    BROKEN_REF: (b"not a picture", "image/png"),
}


def element(element_id: str, kind: Kind, *children: Element) -> Element:
    return Element(element_id, kind, element_id, Method.SOURCE_STRUCTURE, (), children=children)


def glyphs(element_id: str, xs: tuple[float, ...], baseline: float, invisible: bool = False) -> GlyphRun:
    return GlyphRun(
        f"{element_id}.g{xs[0]}",
        element_id,
        "가" * len(xs),
        xs,
        baseline,
        "바탕",
        FontClass.SERIF,
        10.0,
        False,
        False,
        "#000000",
        100.0,
        0.0,
        invisible=invisible,
    )


def document(body: tuple[Element, ...] = (), furniture: tuple[Element, ...] = ()) -> Document:
    return Document(body, furniture, (), (), 0.0)


def page(number: int, *items: object) -> Page:
    return Page(number, 600.0, 800.0, tuple(items))  # type: ignore[arg-type]


HEADER = element("s0.h0", Kind.HEADER, element("s0.h0/p0.c0", Kind.PICTURE))
LOGO_ON_EVERY_PAGE = tuple(
    page(n, Image("s0.h0/p0.c0", (50.0, 20.0, 310.0, 70.0), LOGO_REF, "image/png")) for n in (1, 2, 3)
)


def disabled(pages: tuple[Page, ...], doc: Document) -> list:  # type: ignore[type-arg]
    return list(collect_figures(pages, IMAGES, doc, None))


def test_header_logo_drawn_on_every_page_is_one_furniture_figure() -> None:
    [logo] = disabled(LOGO_ON_EVERY_PAGE, document(furniture=(HEADER,)))
    assert (logo.element, logo.owner_kind, logo.furniture) == ("s0.h0/p0.c0", Kind.PICTURE, True)
    assert (logo.pages, logo.draw_count, logo.ref_count) == ((1, 2, 3), 3, 1)


def test_element_drawn_twice_on_one_page_lists_the_page_once() -> None:
    drawn = page(
        1,
        Image("s0.p0.c0", (0.0, 0.0, 200.0, 100.0), PHOTO_REF, "image/png"),
        Image("s0.p0.c0", (0.0, 300.0, 200.0, 400.0), PHOTO_REF, "image/png"),
    )
    [figure] = disabled((drawn,), document())
    assert (figure.pages, figure.draw_count, figure.shown_box) == ((1,), 2, (0.0, 0.0, 200.0, 100.0))


def test_figure_carries_bytes_media_type_and_pixel_size() -> None:
    [logo] = disabled(LOGO_ON_EVERY_PAGE, document(furniture=(HEADER,)))
    assert (logo.ref, logo.media_type, logo.byte_size) == (LOGO_REF, "image/png", len(LOGO))
    assert (logo.pixel_width, logo.pixel_height) == (260, 50)


def test_text_box_backgrounds_have_text_box_owner_and_count_glyphs_over_them() -> None:
    boxes = (element("s0.p1.c0", Kind.TEXT_BOX), element("s0.p2.c0", Kind.TEXT_BOX))
    drawn = page(
        1,
        Image("s0.p1.c0", (100.0, 100.0, 300.0, 200.0), PHOTO_REF, "image/png"),
        glyphs("s0.p1.c0/p0", tuple(110.0 + 10 * i for i in range(10)), 150.0),
        Image("s0.p2.c0", (100.0, 400.0, 300.0, 500.0), LOGO_REF, "image/png"),
        glyphs("s0.p2.c0/p0", (110.0, 120.0, 130.0), 450.0),
        glyphs("s0.p3", (110.0, 120.0), 650.0),
    )
    figures = disabled((drawn,), document(body=boxes))
    assert [(f.element, f.owner_kind, f.glyphs_over) for f in figures] == [
        ("s0.p1.c0", Kind.TEXT_BOX, 10),
        ("s0.p2.c0", Kind.TEXT_BOX, 3),
    ]


def test_invisible_ocr_glyphs_are_not_counted_over_a_figure() -> None:
    drawn = page(
        1,
        Image("s0.p1.c0", (100.0, 100.0, 300.0, 200.0), PHOTO_REF, "image/png"),
        glyphs("s0.p1.c0/ocr1.0", (110.0, 120.0, 130.0, 140.0, 150.0), 150.0, invisible=True),
        glyphs("s0.p1.c0/p0", (110.0,), 150.0),
    )
    [figure] = disabled((drawn,), document())
    assert figure.glyphs_over == 1


def test_document_with_only_svg_and_decoration_pictures_has_no_figures() -> None:
    drawn = page(
        1,
        Image("s0.p0.c0", (0.0, 0.0, 300.0, 300.0), SVG_REF, "image/svg+xml"),
        Image(DECORATION, (0.0, 300.0, 300.0, 600.0), PHOTO_REF, "image/png"),
    )
    assert disabled((drawn,), document()) == []


def test_two_elements_with_the_same_picture_bytes_have_ref_count_two() -> None:
    drawn = page(
        1,
        Image("s0.p0.c0", (0.0, 0.0, 200.0, 100.0), PHOTO_REF, "image/png"),
        Image("s0.p4.c0", (0.0, 300.0, 200.0, 400.0), PHOTO_REF, "image/png"),
        Image("s0.p5.c0", (0.0, 500.0, 200.0, 600.0), LOGO_REF, "image/png"),
    )
    assert [(f.element, f.ref_count) for f in disabled((drawn,), document())] == [
        ("s0.p0.c0", 2),
        ("s0.p4.c0", 2),
        ("s0.p5.c0", 1),
    ]


def test_figures_are_ordered_by_first_page_then_top_then_left() -> None:
    pages = (
        page(1, Image("right", (300.0, 100.0, 500.0, 200.0), PHOTO_REF, "image/png")),
        page(1, Image("left", (10.0, 100.0, 200.0, 200.0), LOGO_REF, "image/png")),
        page(1, Image("upper", (300.0, 10.0, 500.0, 90.0), LOGO_REF, "image/png")),
        page(2, Image("later", (0.0, 0.0, 100.0, 50.0), LOGO_REF, "image/png")),
    )
    assert [f.element for f in disabled(pages, document())] == ["upper", "left", "right", "later"]


def test_clipped_figure_keeps_its_shown_box() -> None:
    image = Image("s0.p0.c0", (0.0, 0.0, 400.0, 400.0), PHOTO_REF, "image/png")
    [figure] = disabled((page(1, Clip("s0.p0.c0", "M10 20H110V220H10Z", (image,))),), document())
    assert figure.shown_box == (10.0, 20.0, 110.0, 220.0)


def test_undecodable_picture_header_gives_no_pixel_size() -> None:
    drawn = page(1, Image("s0.p0.c0", (0.0, 0.0, 200.0, 100.0), BROKEN_REF, "image/png"))
    [figure] = disabled((drawn,), document())
    assert (figure.pixel_width, figure.pixel_height) == (None, None)


def test_figures_of_a_conversion_with_ocr_off_are_disabled() -> None:
    [logo] = disabled(LOGO_ON_EVERY_PAGE, document(furniture=(HEADER,)))
    assert logo.text == FigureText(OcrOutcome.DISABLED)


class FakeOcr:
    name = "fake-ocr"
    version = "1"

    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines

    def read_lines(self, picture: PillowImage.Image) -> list[OcrLine]:
        return list(self.lines)


WORDS = OcrLine((10.0, 10.0, 110.0, 30.0), "그림 속 글", (10.0, 40.0, 50.0, 70.0, 90.0), 0.8)
PICTURE_AT_100_200 = Image("s0.p1.c0", (100.0, 200.0, 300.0, 300.0), PHOTO_REF, "image/png")


def outcome_of(drawn: Page, reader: PictureReader) -> FigureText:
    reader.read_page(drawn, IMAGES)
    [figure] = collect_figures((drawn,), IMAGES, document(), reader.texts)
    return figure.text


def reader_with(lines: list[OcrLine]) -> PictureReader:
    ocr = FakeOcr(lines)
    return PictureReader(lambda: ocr)


def test_picture_whose_ocr_keeps_a_line_is_read_with_its_counts() -> None:
    reader = reader_with([WORDS])
    text = outcome_of(page(1, PICTURE_AT_100_200), reader)
    assert text == FigureText(
        OcrOutcome.READ,
        chars=4,
        lines=1,
        mean_confidence=0.8,
        text_area_ratio=0.1,
        elements=("s0.p1.c0/ocr1.0",),
    )
    assert [child.id for child in reader.children["s0.p1.c0"]] == list(text.elements)


def test_picture_whose_ocr_finds_no_line_is_empty() -> None:
    assert outcome_of(page(1, PICTURE_AT_100_200), reader_with([])).outcome is OcrOutcome.EMPTY


def test_picture_whose_only_line_lies_over_laid_out_glyphs_is_empty() -> None:
    drawn = page(1, PICTURE_AT_100_200, glyphs("s0.p2", (120.0,), 225.0))
    assert outcome_of(drawn, reader_with([WORDS])).outcome is OcrOutcome.EMPTY


def test_picture_smaller_than_72_by_24_pt_is_small() -> None:
    drawn = page(1, Image("s0.p1.c0", (100.0, 200.0, 171.0, 300.0), PHOTO_REF, "image/png"))
    assert outcome_of(drawn, reader_with([WORDS])).outcome is OcrOutcome.SMALL


def test_picture_with_four_laid_out_glyphs_over_it_is_covered() -> None:
    drawn = page(1, PICTURE_AT_100_200, glyphs("s0.p2", (110.0, 130.0, 150.0, 170.0), 290.0))
    assert outcome_of(drawn, reader_with([WORDS])).outcome is OcrOutcome.COVERED


def test_picture_with_three_laid_out_glyphs_over_it_is_still_read() -> None:
    drawn = page(1, PICTURE_AT_100_200, glyphs("s0.p2", (110.0, 130.0, 150.0), 290.0))
    assert outcome_of(drawn, reader_with([WORDS])).outcome is OcrOutcome.READ


def test_picture_without_an_ocr_model_is_no_model() -> None:
    def missing() -> FakeOcr:
        raise ParseError(ErrorCode.MISSING_COMPONENT, "모델이 없다")

    assert outcome_of(page(1, PICTURE_AT_100_200), PictureReader(missing)).outcome is OcrOutcome.NO_MODEL


def test_picture_whose_bytes_do_not_decode_is_undecodable() -> None:
    drawn = page(1, Image("s0.p1.c0", (100.0, 200.0, 300.0, 300.0), BROKEN_REF, "image/png"))
    assert outcome_of(drawn, reader_with([WORDS])).outcome is OcrOutcome.UNDECODABLE


def test_picture_skipped_on_its_first_page_takes_the_result_of_a_later_read() -> None:
    reader = reader_with([WORDS])
    covered = page(1, PICTURE_AT_100_200, glyphs("s0.p2", (110.0, 130.0, 150.0, 170.0), 290.0))
    clear = page(2, PICTURE_AT_100_200)
    reader.read_page(covered, IMAGES)
    reader.read_page(clear, IMAGES)
    [figure] = collect_figures((covered, clear), IMAGES, document(), reader.texts)
    assert (figure.text.outcome, figure.glyphs_over, figure.pages) == (OcrOutcome.READ, 4, (1, 2))


def test_picture_never_read_keeps_the_reason_of_its_first_page() -> None:
    reader = reader_with([WORDS])
    covered = page(1, PICTURE_AT_100_200, glyphs("s0.p2", (110.0, 130.0, 150.0, 170.0), 290.0))
    small = page(2, Image("s0.p1.c0", (100.0, 200.0, 171.0, 300.0), PHOTO_REF, "image/png"))
    reader.read_page(covered, IMAGES)
    reader.read_page(small, IMAGES)
    assert reader.texts["s0.p1.c0"].outcome is OcrOutcome.COVERED
