from docengine.engines.hwp.document import glyph_map_of
from docengine.engines.hwp.pages import LinePiece
from docengine.model import GlyphMapEntry


def piece(text: str, end: str = "paragraph", run: str = "r0", start: int = 0, breaks: int = 0) -> LinePiece:
    return LinePiece(text, end, breaks, tuple((run, start + i) for i in range(len(text))))


def test_identical_text_maps_every_letter_to_its_run_offset() -> None:
    assert glyph_map_of("가나", [piece("가나")]) == (GlyphMapEntry(0, 2, "r0", 0),)


def test_wrapped_lines_and_forced_breaks_join_into_paragraph_text() -> None:
    pieces = [piece("가 ", "wrap"), piece("나", "break", "r1", breaks=1), piece("다", run="r2")]
    assert glyph_map_of("가 나\n다", pieces) == (
        GlyphMapEntry(0, 2, "r0", 0), GlyphMapEntry(2, 3, "r1", 0), GlyphMapEntry(4, 5, "r2", 0)
    )  # fmt: skip


def test_fixed_width_space_in_line_stands_for_paragraph_space() -> None:
    assert glyph_map_of("가 나", [piece("가\x1f나")]) == (GlyphMapEntry(0, 3, "r0", 0),)


def test_trailing_space_trimmed_from_line_is_left_unmapped() -> None:
    assert glyph_map_of("가나 ", [piece("가나")]) == (GlyphMapEntry(0, 2, "r0", 0),)


def test_symbol_font_letter_converted_in_line_maps_to_its_glyph() -> None:
    assert glyph_map_of("가", [piece("⬝가")]) == (GlyphMapEntry(0, 2, "r0", 0),)


def test_any_other_difference_leaves_the_map_empty() -> None:
    assert glyph_map_of("가나다", [piece("가라다")]) == ()
    assert glyph_map_of("가나", [piece("가나다")]) == ()


def test_paragraph_number_drawn_before_the_text_is_skipped() -> None:
    assert glyph_map_of("가나", [piece("1. 가나")]) == (GlyphMapEntry(0, 2, "r0", 3),)


def test_letters_inserted_in_the_middle_still_leave_the_map_empty() -> None:
    assert glyph_map_of("가나", [piece("가1나")]) == ()
