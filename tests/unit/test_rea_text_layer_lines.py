"""rea 서식 글 층 한 줄의 모양: 글자 자리를 tspan x에 두고, 자리 없는 글자는 앞 글자에 잇고, 회전 글자 줄은 줄 폭에 맞춘다."""

import re

from docengine.model import FontClass, GlyphRun
from docparse.render_rea import _layer_line, _Line


def glyph_run(run_id: str, text: str, x: tuple[float, ...], *, rotation: float = 0.0, bold: bool = False) -> GlyphRun:
    return GlyphRun(
        run_id, "e1", text, x, 100.0, "바탕", FontClass.SERIF, 10.0, bold, False, "#000000", 100.0, 0.0, rotation
    )


def layer_line(text: str, runs: list[GlyphRun], placed: dict[int, tuple[str, int]]) -> str:
    line = _Line("e1", "0:3", runs[0].x[0], 100.0, 10.0, runs[-1].x[-1] + 10.0, "", (0, len(text)))
    for run in runs:
        line.runs.append(run)
    return _layer_line(line, {"e1": text}, {"e1": placed})


def test_an_undrawn_space_flows_after_its_word_and_the_next_word_starts_a_new_tspan() -> None:
    runs = [glyph_run("r1", "가나다라", (10.0, 20.0, 40.0, 50.0))]

    line = layer_line("가나 다라", runs, {0: ("r1", 0), 1: ("r1", 1), 3: ("r1", 2), 4: ("r1", 3)})

    assert '<tspan x="10 20" y="100 100" font-family="바탕" font-size="10">가나 </tspan>' in line
    assert '<tspan x="40 50" y="100 100" font-family="바탕" font-size="10">다라</tspan>' in line


def test_a_font_change_starts_a_new_tspan_with_the_font_attributes() -> None:
    runs = [glyph_run("r1", "가", (10.0,)), glyph_run("r2", "나", (20.0,), bold=True)]

    line = layer_line("가나", runs, {0: ("r1", 0), 1: ("r2", 0)})

    assert line.count("<tspan ") == 2
    assert '<tspan x="20" y="100" font-family="바탕" font-size="10" font-weight="bold">나</tspan>' in line


def test_letters_drawn_as_one_glyph_keep_only_the_first_position() -> None:
    runs = [glyph_run("r1", "갃", (10.0,))]

    line = layer_line("가ㄱㅅ", runs, {0: ("r1", 0), 1: ("r1", 0), 2: ("r1", 0)})

    assert '<tspan x="10" y="100" font-family="바탕" font-size="10">가ㄱㅅ</tspan>' in line


def test_an_undrawn_letter_at_the_line_head_sits_at_the_line_start() -> None:
    runs = [glyph_run("r1", "가", (30.0,))]

    line = layer_line(" 가", runs, {1: ("r1", 0)})

    assert '<tspan x="30 30" y="100 100" font-family="바탕" font-size="10"> 가</tspan>' in line


def test_a_line_with_turned_glyphs_is_fitted_to_the_line_width() -> None:
    runs = [glyph_run("r1", "AB", (30.0, 40.0), rotation=90.0)]

    line = layer_line("AB", runs, {0: ("r1", 0), 1: ("r1", 1)})

    assert line.startswith('<text class="ln fit" data-source-paragraph="0:3" style="white-space:pre" x="30" y="100"')
    assert 'textLength="20" lengthAdjust="spacingAndGlyphs"' in line and "<tspan" not in line
    assert line.endswith(">AB</text>")


def test_layer_line_names_its_class_then_its_paragraph_right_after_the_tag_name() -> None:
    """글 층 줄을 읽는 쪽이 태그 이름 바로 뒤의 class와 그 뒤의 문단 표지로 줄을 찾으므로 그 차례를 지킨다."""
    runs = [glyph_run("r1", "AB", (30.0, 40.0))]

    line = layer_line("AB", runs, {0: ("r1", 0), 1: ("r1", 1)})

    assert re.match(r'<text class="ln[^"]*" data-source-paragraph="\d+:\d+"', line)
