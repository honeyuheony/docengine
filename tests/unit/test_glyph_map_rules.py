from docengine.engines.hwp.document import glyph_map_of
from docengine.engines.hwp.pages import LinePiece


def piece(text: str) -> LinePiece:
    return LinePiece(text, "para", 0, tuple(("r0", i) for i in range(len(text))))


def covered(text: str, line: str, control_points: frozenset[int] = frozenset()) -> list[int]:
    indices: set[int] = set()
    for entry in glyph_map_of(text, [piece(line)], control_points):
        indices.update(range(entry.start, entry.end))
    return sorted(indices)


def test_note_number_drawn_at_control_point_keeps_mapping() -> None:
    assert covered("재정 전망다음", "재정 전망1)다음", frozenset({5})) == [0, 1, 2, 3, 4, 5, 6]


def test_extra_letters_away_from_control_point_empty_the_map() -> None:
    assert covered("재정 전망다음", "재정 전망1)다음", frozenset({3})) == []


def test_note_number_drawn_over_space_at_control_point_keeps_mapping() -> None:
    assert covered("가 나", "가2)나", frozenset({1})) == [0, 2]


def test_old_hangul_jamo_map_to_the_drawn_pua_glyph() -> None:
    entries = glyph_map_of("ᄒᆞᆫ글", [piece("\uf53a글")], frozenset())

    assert [(e.start, e.end, e.offset) for e in entries] == [(0, 1, 0), (1, 2, 0), (2, 4, 0)]


def test_paragraph_drawn_again_on_later_pages_maps_to_first_drawing() -> None:
    assert covered("머리 글", "머리 글머리 글머리 글") == [0, 1, 2, 3]


def test_unrelated_letters_after_paragraph_empty_the_map() -> None:
    assert covered("머리 글", "머리 글다른") == []


def drawn_letters(text: str, line: str, control_points: frozenset[int] = frozenset()) -> dict[int, int]:
    entries = glyph_map_of(text, [piece(line)], control_points)
    return {i: e.offset + i - e.start for e in entries for i in range(e.start, e.end) if not text[i].isspace()}


def test_note_number_after_same_letter_maps_letter_before_the_number() -> None:
    text = "결의안(WHA 57.18)」은 권고함."
    point = text.index(")") + 1
    line = "결의안(WHA 57.18)137)」은 권고함."

    letters = drawn_letters(text, line, frozenset({point}))

    assert letters[point - 1] == line.index(")")
    assert letters[point] == line.index("」")
    assert len(letters) == len("".join(text.split()))


def test_equation_script_letters_are_skipped_at_control_points() -> None:
    text = "정삼각형 에서 \n"
    line = "정삼각형 rmBCD에서\nrm barCD = 6 root3"

    letters = drawn_letters(text, line, frozenset({5, 8}))

    assert letters == {0: 0, 1: 1, 2: 2, 3: 3, 5: line.index("에"), 6: line.index("서")}


def test_letter_continuing_paragraph_wins_over_scattered_equation_letters() -> None:
    letters = drawn_letters("값은  이다", "값은 이 다 이다", frozenset({4, 5, 6}))

    assert (letters[4], letters[5]) == (7, 8)


def test_paragraph_number_with_same_first_letter_maps_the_body_letter() -> None:
    assert drawn_letters("1", "1. 1") == {0: 3}


def test_hyphen_control_in_line_keeps_mapping() -> None:
    assert drawn_letters("예제로 :여기", "예제로\x1f:\x18여기") == {0: 0, 1: 1, 2: 2, 4: 4, 5: 6, 6: 7}


def test_paragraph_number_before_old_hangul_pua_maps_jamo_to_the_glyph() -> None:
    letters = drawn_letters("ᄒᆞᆫ글 수식", "4.3. \uf53a글 수식")

    assert (letters[0], letters[1], letters[2], letters[3]) == (5, 5, 5, 6)


def test_header_drawn_on_each_page_maps_to_first_drawing_despite_trailing_space() -> None:
    pieces = [LinePiece("주요 내용", "paragraph", 0, tuple(("r0", i) for i in range(5))) for _ in range(3)]

    entries = glyph_map_of("주요 내용 ", pieces)

    assert [(e.start, e.end, e.offset) for e in entries] == [(0, 5, 0)]


def test_page_number_drawn_at_control_point_on_each_page_maps_to_first_drawing() -> None:
    pieces = [LinePiece(f"－ {n} －", "paragraph", 0, tuple(("r0", i) for i in range(7))) for n in (304, 306)]

    entries = glyph_map_of("－  －", pieces, frozenset({2}))

    offsets = {i: e.offset + i - e.start for e in entries for i in range(e.start, e.end)}
    assert (offsets[0], offsets[3]) == (0, 6)


def test_undrawn_field_prompt_keeps_other_letters_mapped() -> None:
    text = "위의 사람은 피의자성명 에 대한"
    letters = drawn_letters(text, "위의 사람은  에 대한", frozenset({7, 12}))

    assert sorted(letters) == [0, 1, 3, 4, 5, 13, 15, 16]


def test_line_cut_at_box_end_maps_the_drawn_front() -> None:
    assert sorted(drawn_letters("민원인 기재란", "민원인")) == [0, 1, 2]


def test_equation_letters_then_cut_line_empty_the_map() -> None:
    assert covered("재정 전망다음", "재정 전망1)", frozenset({3})) == []


def test_line_sharing_no_letters_empties_the_map() -> None:
    assert covered("민원인 기재란", "다른 글") == []


def test_real_note_number_paragraph_maps_every_letter() -> None:
    text = '\t.11 "해사안전정보(MSI)"라 함은 항해 및 기상경보, 기상예보 및 기타 긴급한 안전 관련 메시지를 선박에 송신하는 것을 말한다.<개정 2024. 1. 1>'
    line = '\t.11 "해사안전정보(MSI)41)"라 함은 항해 및 기상경보, 기상예보 및 기타 긴급한 안전 관련 메시지를 선박에 송신하는 것을 말한다.<개정 2024. 1. 1>'

    letters = drawn_letters(text, line, frozenset({17}))

    assert len(letters) == len("".join(text.split()))
    assert all(line[letters[i]] == char for i, char in enumerate(text) if not char.isspace())


def test_letter_with_glyph_wins_over_same_letter_in_equation_script_without_glyph() -> None:
    equation = "f LEFT ( x RIGHT ) =C"
    line = f"{equation} (C는 상수)"
    slots = tuple(None if i < len(equation) else ("r0", i) for i in range(len(line)))
    pieces = [LinePiece(line, "paragraph", 0, slots)]

    entries = glyph_map_of(" (는 상수)", pieces, frozenset({0, 2}))

    offsets = {i: e.offset + i - e.start for e in entries for i in range(e.start, e.end)}
    assert offsets[1] == line.index("(C")
    assert offsets[2] == line.index("는")
