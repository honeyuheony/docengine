"""docparse Run.ratio는 run 범위와 겹치는 글자 조각의 장평에서 고른다. 규칙은 docs/compat/mapping.md 「표 서식(TableLook)」이다."""

from docengine.model import Element, FontClass, GlyphMapEntry, GlyphRun, Kind, Method, TextRun
from docparse._table_look import _drawn_ratio

TEXT = "  가나다라마바사"


def glyph(run_id: str, width_ratio: float) -> GlyphRun:
    return GlyphRun(run_id, "p", "", (), 0.0, "바탕", FontClass.SERIF, 10.0, False, False, "#000000", width_ratio, 0.0)


def paragraph(*entries: GlyphMapEntry) -> Element:
    return Element("p", Kind.PARAGRAPH, "", Method.SOURCE_STRUCTURE, (), text=TEXT, glyph_map=entries)


def text_run(start: int, end: int) -> TextRun:
    return TextRun(start, end, False, False, False, False, "#000000", "바탕", 10.0)


GLYPHS = {"g1": glyph("g1", 97.0), "g2": glyph("g2", 100.0), "g3": glyph("g3", 90.0)}


def test_a_run_starting_with_undrawn_spaces_takes_the_ratio_of_the_glyphs_after_them() -> None:
    drawn = paragraph(GlyphMapEntry(2, 7, "g2", 0))

    assert _drawn_ratio(text_run(0, 7), drawn, GLYPHS) == 100


def test_a_run_drawn_with_mixed_ratios_takes_the_ratio_that_draws_the_most_characters() -> None:
    drawn = paragraph(GlyphMapEntry(2, 3, "g1", 0), GlyphMapEntry(3, 7, "g2", 0))

    assert _drawn_ratio(text_run(0, 7), drawn, GLYPHS) == 100


def test_a_tie_in_drawn_characters_takes_the_ratio_of_the_earlier_glyph() -> None:
    drawn = paragraph(GlyphMapEntry(2, 4, "g3", 0), GlyphMapEntry(4, 6, "g2", 0))

    assert _drawn_ratio(text_run(2, 6), drawn, GLYPHS) == 90


def test_only_the_characters_inside_the_run_are_counted() -> None:
    drawn = paragraph(GlyphMapEntry(2, 7, "g1", 0), GlyphMapEntry(7, 9, "g2", 0))

    assert _drawn_ratio(text_run(6, 9), drawn, GLYPHS) == 100


def test_a_run_with_no_overlapping_drawn_glyph_keeps_the_empty_ratio() -> None:
    drawn = paragraph(GlyphMapEntry(2, 7, "g2", 0), GlyphMapEntry(0, 2, "missing", 0))

    assert _drawn_ratio(text_run(0, 2), drawn, GLYPHS) == 0
