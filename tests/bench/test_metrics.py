import random

import pytest

from docengine.bench import metrics
from docengine.bench.metrics import InkMask, Ratio
from docengine.bench.reference import ReferenceChar, ReferencePage
from docengine.bench.result import EngineGlyph, EnginePage, EngineResult


def ref_char(char: str, x: float, y: float, size: float = 10.0, font: str = "Batang") -> ReferenceChar:
    return ReferenceChar(char, x, y, font, (x, y - size * 0.8, x + size, y + size * 0.2))


def glyph(
    char: str,
    x: float,
    y: float,
    line: int | None = 0,
    size: float = 10.0,
    font: str = "함초롬바탕",
    rotated: bool = False,
) -> EngineGlyph:
    box = None if rotated else (x + 1.0, y - 7.0, x + 9.0, y - 0.5)
    return EngineGlyph(char, x, y, size, box, line, font)


def engine_page(glyphs: list[EngineGlyph], images: tuple[tuple[float, float, float, float], ...] = ()) -> EnginePage:
    return EnginePage(width=200.0, height=300.0, glyphs=tuple(glyphs), images=images, svg=None)


def reference_page(
    chars: list[ReferenceChar], images: tuple[tuple[float, float, float, float], ...] = ()
) -> ReferencePage:
    return ReferencePage(width=200.0, height=300.0, chars=tuple(chars), images=images)


def rendered(pages: list[EnginePage]) -> EngineResult:
    return EngineResult("t:a", "ok", None, {"name": "test"}, tuple(pages), 0.1)


def mask(*rows: str) -> InkMask:
    return InkMask.from_rows(rows)


# --- 글자 재현율(차례대로) ---


def test_ordered_recall_counts_longest_common_subsequence_of_letters() -> None:
    assert metrics.ordered_char_recall(list("가나다라"), list("가다나라")) == Ratio(3, 4)


def test_ordered_recall_ignores_symbols_and_spaces_on_both_sides() -> None:
    assert metrics.ordered_char_recall(list("가, 나! 1"), list("가나-1?")) == Ratio(3, 3)


def test_ordered_recall_of_empty_output_is_zero_over_reference_letters() -> None:
    assert metrics.ordered_char_recall(list("ab12"), []) == Ratio(0, 4)


def test_lcs_length_matches_dynamic_programming_on_random_strings() -> None:
    generator = random.Random(20261101)
    for _ in range(200):
        a = [generator.choice("가나다ab") for _ in range(generator.randint(0, 30))]
        b = [generator.choice("가나다ab") for _ in range(generator.randint(0, 30))]
        table = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
        for i, x in enumerate(a):
            for j, y in enumerate(b):
                table[i + 1][j + 1] = table[i][j] + 1 if x == y else max(table[i][j + 1], table[i + 1][j])
        assert metrics.lcs_length(a, b) == table[len(a)][len(b)]


# --- 글자 재현율(차례 무관), 무결 조건의 일부 ---


def test_unordered_recall_is_multiset_intersection_over_reference_letters() -> None:
    assert metrics.unordered_char_recall(list("가가나"), list("나가나")) == Ratio(2, 3)


# --- 글자 원점 일치 ---


def test_origin_match_counts_paired_glyphs_within_one_point_distance() -> None:
    reference = [[ref_char("가", 10, 10), ref_char("나", 20, 10)], [ref_char("다", 10, 10)]]
    output = [[glyph("가", 10.5, 10.5), glyph("나", 22, 10)]]
    assert metrics.glyph_origin_match(reference, output) == Ratio(1, 3)


def test_origin_match_uses_euclidean_distance_not_per_axis_box() -> None:
    reference = [[ref_char("가", 10, 10)]]
    assert metrics.glyph_origin_match(reference, [[glyph("가", 10.9, 10.9)]]) == Ratio(0, 1)


def test_origin_match_pairs_out_of_order_glyph_by_nearest_same_char() -> None:
    reference = [[ref_char("가", 10, 10), ref_char("나", 50, 10), ref_char("다", 90, 10)]]
    output = [[glyph("다", 90.2, 10), glyph("가", 10, 10), glyph("나", 50, 10)]]
    assert metrics.glyph_origin_match(reference, output) == Ratio(3, 3)


# --- 쪽 나눔 일치율 ---


def test_page_break_match_compares_first_and_last_char_of_each_page() -> None:
    reference = [list("가나"), list("다라"), list("마")]
    output = [list("가나"), list("다마"), list("마")]
    assert metrics.page_break_match(reference, output) == metrics.PageBreakMatch(Ratio(2, 3), first_mismatch=2)


def test_page_break_match_counts_missing_output_page_as_mismatch() -> None:
    assert metrics.page_break_match([list("가"), list("나")], [list("가")]) == metrics.PageBreakMatch(
        Ratio(1, 2), first_mismatch=2
    )


# --- 무결 문서 비율 ---


def test_integrity_ratio_keeps_unchecked_documents_in_denominator() -> None:
    assert metrics.integrity_ratio(["pass", "fail", "unchecked", "pass"]) == Ratio(2, 4)


# --- 잉크 F1 ---


def test_ink_f1_counts_ink_within_two_pixels_as_matched() -> None:
    score = metrics.ink_f1([mask("#....", ".....", ".....")], [mask(".....", ".....", "..#..")])
    assert (score.recall, score.precision, score.f1) == (1.0, 1.0, 100.0)


def test_ink_f1_does_not_match_ink_three_pixels_away() -> None:
    score = metrics.ink_f1([mask("#...")], [mask("...#")])
    assert score.f1 == 0.0


def test_ink_f1_is_harmonic_mean_of_recall_and_precision_times_100() -> None:
    score = metrics.ink_f1([mask("#.........#")], [mask(".#.........")])
    assert (score.recall, score.precision) == (0.5, 1.0)
    assert score.f1 == pytest.approx(200 / 3)


def test_ink_f1_sums_all_pages_and_counts_missing_output_page_as_unmatched() -> None:
    score = metrics.ink_f1([mask("#."), mask("##")], [mask("#.")])
    assert (score.reference_ink, score.reference_hit, score.rendered_ink, score.rendered_hit) == (3, 1, 1, 1)


def test_ink_mask_treats_brightness_below_160_as_ink() -> None:
    ink = InkMask.from_gray(bytes([0, 159, 160, 255]), width=4, height=1, stride=4)
    assert ink.pixels == bytes([1, 1, 0, 0])


# --- 무결 문서 ---


def test_integrity_render_failure_fails_render_and_leaves_other_conditions_unjudged() -> None:
    verdict = metrics.integrity(EngineResult("t:a", "render_failed", "boom", {}, (), 1.0), [reference_page([])])
    assert verdict.conditions == {
        "render": False,
        "page_count": None,
        "recall": None,
        "overflow": None,
        "image_missing": None,
        "overlap": None,
    }
    assert not verdict.passed


def test_integrity_passes_document_matching_reference() -> None:
    reference = [reference_page([ref_char("가", 10, 20), ref_char("나", 20, 20)])]
    verdict = metrics.integrity(rendered([engine_page([glyph("가", 10, 20), glyph("나", 20, 20)])]), reference)
    assert verdict.passed and all(verdict.conditions.values())


def test_integrity_fails_page_count_mismatch() -> None:
    verdict = metrics.integrity(rendered([engine_page([]), engine_page([])]), [reference_page([])])
    assert verdict.conditions["page_count"] is False


def test_integrity_fails_unordered_recall_below_095() -> None:
    reference = [reference_page([ref_char(c, 10 * i, 20) for i, c in enumerate("가나다라마바사아자차")])]
    output = [engine_page([glyph(c, 10 * i, 20) for i, c in enumerate("가나다라마바사아자")])]
    verdict = metrics.integrity(rendered(output), reference)
    assert verdict.details["recall"] == 0.9
    assert verdict.conditions["recall"] is False


def test_integrity_fails_glyph_box_outside_page() -> None:
    verdict = metrics.integrity(
        rendered([engine_page([glyph("가", 195, 20)])]), [reference_page([ref_char("가", 195, 20)])]
    )
    assert verdict.conditions["overflow"] is False


def test_integrity_overflow_ignores_equation_font_and_rotated_glyphs() -> None:
    output = [engine_page([glyph("가", 195, 20, font="HYhwpEQ"), glyph("나", 195, 40, rotated=True)])]
    reference = [reference_page([ref_char("가", 195, 20), ref_char("나", 195, 40)])]
    assert metrics.integrity(rendered(output), reference).conditions["overflow"] is True


def test_integrity_fails_overlap_of_glyphs_on_different_lines_apart_in_reference() -> None:
    output = [engine_page([glyph("가", 10, 20, line=0), glyph("나", 12, 22, line=1)])]
    reference = [reference_page([ref_char("가", 10, 20), ref_char("나", 10, 40)])]
    verdict = metrics.integrity(rendered(output), reference)
    assert verdict.conditions["overlap"] is False
    assert verdict.details["overlap"] == 1


def test_integrity_overlap_ignores_pair_also_overlapping_in_reference() -> None:
    output = [engine_page([glyph("가", 10, 20, line=0), glyph("나", 12, 22, line=1)])]
    reference = [reference_page([ref_char("가", 10, 20), ref_char("나", 12, 22)])]
    assert metrics.integrity(rendered(output), reference).conditions["overlap"] is True


def test_integrity_overlap_ignores_glyphs_on_the_same_line() -> None:
    output = [engine_page([glyph("가", 10, 20, line=0), glyph("나", 12, 20, line=0)])]
    reference = [reference_page([ref_char("가", 10, 20), ref_char("나", 30, 20)])]
    assert metrics.integrity(rendered(output), reference).conditions["overlap"] is True


def test_integrity_overlap_needs_vertical_overlap_above_30_percent_of_glyph_height() -> None:
    output = [engine_page([glyph("가", 10, 20, line=0), glyph("나", 12, 25, line=1)])]
    reference = [reference_page([ref_char("가", 10, 20), ref_char("나", 10, 40)])]
    assert metrics.integrity(rendered(output), reference).conditions["overlap"] is True


def test_integrity_fails_reference_image_without_rendered_image() -> None:
    verdict = metrics.integrity(rendered([engine_page([])]), [reference_page([], images=((50, 50, 60, 60),))])
    assert verdict.conditions["image_missing"] is False


def test_integrity_image_covered_by_rendered_image_on_same_page_is_present() -> None:
    output = [engine_page([], images=((52, 52, 60, 60),))]
    verdict = metrics.integrity(rendered(output), [reference_page([], images=((50, 50, 60, 60),))])
    assert verdict.conditions["image_missing"] is True


def test_integrity_bitmap_covering_reference_glyph_is_not_a_picture() -> None:
    reference = [reference_page([ref_char("「", 50, 60)], images=((50, 52, 10, 10),))]
    verdict = metrics.integrity(rendered([engine_page([glyph("「", 50, 60)])]), reference)
    assert verdict.conditions["image_missing"] is True


def test_integrity_bitmap_where_only_output_has_text_is_text_bitmap() -> None:
    reference = [reference_page([], images=((40, 40, 100, 30),))]
    verdict = metrics.integrity(rendered([engine_page([glyph("가", 50, 60)])]), reference)
    assert verdict.conditions["image_missing"] is True


# --- 판정 정밀화(docs/m0/h1-integrity.md의 오검출) ---


def test_integrity_blank_bitmap_is_not_a_picture() -> None:
    reference = [ReferencePage(200.0, 300.0, (), ((50, 50, 60, 60),), blank_images=frozenset({0}))]
    assert metrics.integrity(rendered([engine_page([])]), reference).conditions["image_missing"] is True


def test_integrity_tiling_pattern_bitmap_is_counted_as_pattern_fill_not_missing() -> None:
    reference = [ReferencePage(200.0, 300.0, (), ((0, 296, 4, 4),), pattern_images=frozenset({0}))]
    verdict = metrics.integrity(rendered([engine_page([])]), reference)
    assert verdict.conditions["image_missing"] is True
    assert verdict.details["pattern_images"] == 1


def test_integrity_bitmap_holding_output_text_missing_from_reference_text_is_text_bitmap() -> None:
    reference = [reference_page([ref_char("화", 60, 60)], images=((40, 40, 100, 30),))]
    output = [engine_page([glyph("2", 45, 60), glyph("화", 60, 60)])]
    assert metrics.integrity(rendered(output), reference).conditions["image_missing"] is True


def test_integrity_bitmap_behind_paired_text_is_still_missing() -> None:
    reference = [reference_page([ref_char("R", 60, 60)], images=((40, 40, 200, 30),))]
    output = [engine_page([glyph("R", 60, 60)])]
    assert metrics.integrity(rendered(output), reference).conditions["image_missing"] is False


def test_integrity_glyph_sized_bitmap_over_reference_glyph_is_not_a_picture() -> None:
    reference = [reference_page([ref_char("‧", 100, 62)], images=((100, 50, 17, 19),))]
    output = [engine_page([glyph("‧", 100, 62)])]
    assert metrics.integrity(rendered(output), reference).conditions["image_missing"] is True


def test_integrity_glyph_sized_bitmap_touching_only_output_glyph_is_not_a_picture() -> None:
    reference = [reference_page([], images=((100, 50, 17, 19),))]
    output = [engine_page([glyph("｢", 95, 70)])]
    assert metrics.integrity(rendered(output), reference).conditions["image_missing"] is True


def test_integrity_bitmap_larger_than_twice_the_glyph_is_still_missing() -> None:
    reference = [reference_page([ref_char("가", 100, 62)], images=((100, 50, 60, 60),))]
    output = [engine_page([glyph("가", 100, 62)])]
    assert metrics.integrity(rendered(output), reference).conditions["image_missing"] is False


def test_integrity_effect_copy_of_present_picture_is_not_missing() -> None:
    reference = [reference_page([], images=((50, 50, 60, 60), (50, 115, 61, 61)))]
    output = [engine_page([], images=((52, 52, 45, 45),))]
    assert metrics.integrity(rendered(output), reference).conditions["image_missing"] is True


def test_integrity_same_size_bitmaps_without_present_original_are_missing() -> None:
    reference = [reference_page([], images=((50, 50, 60, 60), (50, 115, 61, 61)))]
    assert metrics.integrity(rendered([engine_page([])]), reference).conditions["image_missing"] is False


def test_integrity_overlap_skips_pair_of_equation_glyphs() -> None:
    output = [
        engine_page([glyph("", 10, 20, line=None, font="HYhwpEQ"), glyph("5", 12, 22, line=None, font="HYhwpEQ")])
    ]
    reference = [reference_page([ref_char("", 10, 20), ref_char("5", 10, 40)])]
    assert metrics.integrity(rendered(output), reference).conditions["overlap"] is True


def test_integrity_overlap_counts_equation_glyph_over_text_glyph() -> None:
    output = [engine_page([glyph("수", 10, 20, line=0), glyph("", 12, 22, line=None, font="HYhwpEQ")])]
    reference = [reference_page([ref_char("수", 10, 20), ref_char("", 10, 40)])]
    assert metrics.integrity(rendered(output), reference).conditions["overlap"] is False
