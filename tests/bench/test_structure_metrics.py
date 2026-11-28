import pytest

from docengine.bench.structure import (
    Block,
    TableCell,
    blocks_from_json,
    heading_score,
    ordered_letter_recall,
    reading_order,
    same_cell_text,
    table_pair,
    table_score,
)


def heading(level: int, text: str) -> Block:
    return Block("heading", text, level)


def paragraph(text: str) -> Block:
    return Block("paragraph", text)


def table(*cells: tuple[int, int, int, int, str]) -> Block:
    return Block("table", cells=tuple(TableCell(*cell) for cell in cells))


def test_heading_f1_counts_text_and_level_separately() -> None:
    gold = [heading(1, "Intro"), heading(2, "Method"), heading(2, "Result")]
    found = [heading(1, "intro "), heading(1, "Method"), heading(3, "Discussion")]

    score = heading_score(gold, found)

    assert (score.gold, score.found, score.text_hit, score.level_hit) == (3, 3, 2, 1)
    assert score.text_f1 == pytest.approx(4 / 6)
    assert score.level_f1 == pytest.approx(2 / 6)
    assert score.missed == ["Result"]
    assert score.extra == ["Discussion"]
    assert score.wrong_level == [("Method", 2, 1)]


def test_heading_f1_is_undefined_without_any_heading() -> None:
    score = heading_score([paragraph("a")], [paragraph("a")])

    assert score.text_f1 is None


def test_table_pair_scores_structure_and_content() -> None:
    gold = table((0, 0, 1, 1, "A"), (0, 1, 1, 1, "B"), (1, 0, 1, 2, "C"))
    found = table((0, 0, 1, 1, "A"), (0, 1, 1, 1, "X"), (1, 0, 1, 1, "C"), (1, 1, 1, 1, ""))

    structure, content = table_pair(gold.cells, found.cells)

    # 채점 칸: 정답 3, 예측 3(빈 칸 하나는 뺌). 위치·병합이 같은 칸 2개, 그 가운데 글도 같은 칸 1개.
    assert structure == pytest.approx(4 / 6)
    assert content == pytest.approx(2 / 6)


def test_table_pair_ignores_empty_rows_and_columns_at_the_edge() -> None:
    gold = table((0, 0, 1, 1, "a"), (0, 1, 1, 1, "b"), (1, 0, 1, 1, "c"))
    shifted = table((0, 0, 1, 1, ""), (1, 2, 1, 1, "a"), (1, 3, 1, 1, "b"), (2, 2, 1, 1, "c"))

    assert table_pair(gold.cells, shifted.cells) == (1.0, 1.0)


def test_table_pair_aligns_on_matching_cells_when_one_edge_cell_is_missing() -> None:
    gold = table((0, 1, 1, 3, ""), (2, 0, 1, 1, "State"), (2, 1, 1, 1, "Year"), (3, 0, 1, 1, "Ohio"))
    found = table((0, 0, 1, 1, "State"), (0, 1, 1, 1, "Year"), (1, 0, 1, 1, "Ohio"))

    structure, content = table_pair(gold.cells, found.cells)

    # 맨 위 빈 병합 칸 하나만 없다. 글이 같은 칸으로 위치를 맞추면 정답 4칸·예측 3칸 가운데 3칸이 맞는다.
    assert structure == pytest.approx(6 / 7)
    assert content == pytest.approx(6 / 7)


@pytest.mark.parametrize(
    ("gold", "found", "same"),
    [
        ("0.125", "12.5%", True),
        ("1234.5", "1,234.50", True),
        ("abc", "A B C", True),
        ("12", "13", False),
        ("45000", "2023-03-15", False),
        ("435.84", "436", True),
        ("8.3815384615384652", "8.38", True),
        ("0.025541251", "2.6%", True),
        ("435.84", "437", False),
        ("8.3815", "8.39", False),
    ],
)
def test_same_cell_text_accepts_display_format_differences_of_numbers(gold: str, found: str, same: bool) -> None:
    assert same_cell_text(gold, found) is same


def test_table_score_pairs_best_content_first_and_counts_the_larger_side() -> None:
    gold = [table((0, 0, 1, 1, "x")), table((0, 0, 1, 1, "a"), (0, 1, 1, 1, "b"))]
    found = [table((0, 0, 1, 1, "y")), table((0, 0, 1, 1, "a"), (0, 1, 1, 1, "b"))]

    score = table_score(gold, found)

    assert [(pair.gold, pair.predicted) for pair in score.pairs] == [(0, 0), (1, 1)]
    assert score.slots == 2
    assert score.content_sum == pytest.approx(1.0)
    assert score.structure_sum == pytest.approx(2.0)


def test_table_score_gives_zero_to_a_missing_table() -> None:
    gold = [table((0, 0, 1, 1, "a")), table((0, 0, 1, 1, "b"))]

    score = table_score(gold, [])

    assert (score.slots, score.content_sum) == (2, 0.0)


def test_ordered_letter_recall_uses_letters_in_order() -> None:
    gold = [paragraph("Ab c"), paragraph("1-2")]
    found = [paragraph("A c b"), paragraph("1 2")]

    # 정답 글자 Abc12(5개), 예측 Acb12. 최장 공통 부분열은 4글자다.
    assert ordered_letter_recall(gold, found) == (4, 5)


def test_ordered_letter_recall_normalizes_full_width_letters() -> None:
    assert ordered_letter_recall([paragraph("ＡＢ")], [paragraph("AB")]) == (2, 2)


def test_ordered_letter_recall_leaves_out_number_cells_of_tables() -> None:
    gold = [table((0, 0, 1, 1, "Gain"), (0, 1, 1, 1, "435.84"), (1, 0, 1, 1, "2,500 (b)"))]
    found = [table((0, 0, 1, 1, "Gain"), (0, 1, 1, 1, "436"), (1, 0, 1, 1, "2,500 (b)"))]

    # 숫자 칸(435.84, 436)은 빼고 「Gain」 4글자와 「2500b」 5글자를 센다. 숫자 칸 값은 표 칸 일치가 본다.
    assert ordered_letter_recall(gold, found) == (9, 9)


def test_reading_order_counts_the_longest_run_in_gold_order() -> None:
    gold = [paragraph("aaa111"), paragraph("bbb222"), paragraph("ccc333"), paragraph("zz")]
    found = [paragraph("ccc333"), paragraph("aaa111"), paragraph("bbb222 zz")]

    score = reading_order(gold, found, k=3)

    # 고정점 자리(중앙값): a 블록 7.5, b 블록 13.5, c 블록 1.5. 차례를 지킨 가장 긴 부분열은 a, b 둘이다.
    assert (score.eligible, score.located, score.in_order) == (3, 3, 2)


def test_reading_order_skips_blocks_whose_anchors_repeat() -> None:
    gold = [paragraph("aaa"), paragraph("aaa"), paragraph("bbb")]
    found = [paragraph("aaabbb")]

    score = reading_order(gold, found, k=3)

    assert (score.eligible, score.located, score.in_order) == (3, 1, 1)


def test_blocks_from_json_reads_parse_gold_blocks() -> None:
    blocks = blocks_from_json(
        [
            {"kind": "heading", "level": 2, "text": "제목"},
            {"kind": "paragraph", "text": "본문"},
            {"kind": "table", "rows": 1, "cols": 1, "cells": [[0, 0, 1, 1, "칸"]]},
        ]
    )

    assert blocks == [heading(2, "제목"), paragraph("본문"), table((0, 0, 1, 1, "칸"))]
