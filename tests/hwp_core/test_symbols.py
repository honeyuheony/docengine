"""기호 글꼴 글자·한컴 전용 문자·C1 제어 문자를 유니코드로 바꾸는 표(render.symbols)와 그 규칙을 쓰는 문단·복사 글."""

from __future__ import annotations

import pickle
import struct
from types import SimpleNamespace

from ole_builder import build_ole, deflate, file_header, record

from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp_layout import symbol_unicode, symbols
from docengine.engines.hwp_layout.layout import DocumentLayout, _line_char
from docengine.engines.hwp_layout.styles import DocStyles
from docengine.engines.hwp_layout.svg import SYMBOL_FONT_CHAIN, copy_text, display_font, display_text
from docengine.engines.hwp_layout.symbols import plain_text, unicode_text


def test_wingdings_codes_follow_wg2_n4384_source_reference():
    # N4384 7절: w-1159 → U+2022, w-1232 → U+1F87A, w-1167 → U+25AA, w-1118 → U+2756. 한글 PUA와 글꼴 코드 둘 다 받는다.
    assert symbol_unicode("\uf09f", "Wingdings") == "\u2022"
    assert symbol_unicode("\uf0e8", "Wingdings") == "\U0001f87a"
    assert symbol_unicode("\uf0a7", "Wingdings") == "\u25aa"
    assert symbol_unicode("v", "Wingdings") == "\u2756"


def test_other_symbol_fonts_use_their_own_tables():
    # Adobe Symbol: 0x61 → α, 0xA5 → ∞. N4384: w-2106(Wingdings 2 0x6A) → ①, w-0232(Webdings 0xE8) → Ⓟ.
    assert symbol_unicode("a", "Symbol") == "\u03b1"
    assert symbol_unicode("\uf0a5", "Symbol") == "\u221e"
    assert symbol_unicode("j", "Wingdings 2") == "\u2460"
    assert symbol_unicode("\uf0e8", "Webdings") == "\u24c5"


def test_symbol_area_in_font_without_its_glyph_uses_hancom_default_fallback_wingdings():
    # 기호 영역 글리프가 없는 글꼴은 한글이 fontinfo.dat 대체 글꼴 Wingdings로 찍는다.
    assert symbol_unicode("\uf0e8", "휴먼명조") == "\U0001f87a"
    assert symbol_unicode("\uf020", "휴먼명조") == " "


def test_symbol_area_drawn_from_covering_font_is_left_as_it_is():
    # 한컴 고딕은 U+F09F 글리프를 가져 한글이 그 글리프로 찍는다. 그 모양의 대응표는 없으므로 바꾸지 않는다.
    assert symbol_unicode("\uf09f", "한컴 고딕") is None
    assert display_font("\uf09f", "한컴 고딕") == "'한컴 고딕'"


def test_hancom_plane_15_pua_maps_to_same_shaped_unicode():
    assert symbol_unicode("\U000f03c5") == "\u25a2"
    assert symbol_unicode("\U000f0040") == "\u223d"
    assert symbol_unicode("\U000f02b3") == "3\u20de"
    assert symbol_unicode("\U000f0854") + symbol_unicode("\U000f0855") == "\u300e\u300f"
    # 동그라미 친 「예」는 같은 모양의 유니코드가 없어 그대로 둔다.
    assert symbol_unicode("\U000f0124") is None


def test_c1_controls_become_notdef_box_and_plain_letters_stay():
    assert [symbol_unicode(chr(code)) for code in (0x7F, 0x80, 0x9F)] == ["\u25a1"] * 3
    assert [symbol_unicode(char) for char in "가a\u2022\t"] == [None] * 4


def test_copy_text_maps_font_independent_chars_and_drops_controls():
    # 복사 글은 글꼴을 모르므로 기호 영역(U+F0A7)은 그대로 둔다. 줄 글의 기호는 layout이 글꼴로 미리 바꾼다.
    text = "가\x1e나\x1f\x18다\x9f\uf0a7\U000f02fb\t"
    assert copy_text(text) == "가 나 다\u25a1\uf0a7\u25b8\t"


def test_mapped_symbol_is_drawn_with_symbol_fonts_before_family():
    assert (
        display_font("\x9f", "휴먼명조")
        == "'Segoe UI Symbol', 'Noto Sans Symbols 2', 'Noto Sans Symbols', 'DejaVu Sans', '휴먼명조'"
    )


def _paragraph_text_document(text: str) -> HwpDocument:
    units = text.encode("utf-16-le", errors="surrogatepass")
    header = struct.pack("<IIHBBHHHIH", len(units) // 2, 0, 0, 0, 0, 1, 0, 0, 0, 0)
    section = record(tags.PARA_HEADER, 0, header) + record(tags.PARA_TEXT, 1, units)
    docinfo = record(tags.DOCUMENT_PROPERTIES, 0, bytes(26))
    data = build_ole({"FileHeader": file_header(), "DocInfo": deflate(docinfo), "BodyText/Section0": deflate(section)})
    return HwpDocument.open(data)


def test_paragraph_text_uses_copy_rule_and_items_keep_stored_chars():
    # 글자 모양이 없는 문서라 글꼴을 몰라 기호 영역 U+F0E8은 그대로 둔다.
    paragraph = _paragraph_text_document("가\x1f\x9f\U000f02b1\uf0e8\x18\r").paragraph(0, 0)
    assert paragraph.text == "가 \u25a11\u20de\uf0e8\r"
    assert "".join(item for _, item in paragraph.items) == "가\x1f\x9f\U000f02b1\uf0e8\x18\r"


def test_symbol_font_codes_missing_from_table_still_hit_c1_rule():
    # Symbol 표에는 0x7F~0x9F가 없고 Wingdings·Webdings 표에는 0x7F가 없다. 그래도 제어 문자로 내보내지 않는다.
    assert symbol_unicode("\x85", "Symbol") == symbol_unicode("\x7f", "Wingdings") == "\u25a1"


def test_adobe_symbol_pua_targets_map_to_standard_unicode():
    # Adobe symbol.txt가 PUA(U+F6D9~F8FE)로 보낸 글자: ® © ™, 괄호 조각, 연장선은 유니코드 3.2의 같은 이름 글자로.
    assert [symbol_unicode(chr(0xF000 + code), "Symbol") for code in (0xD2, 0xE3, 0xD4)] == [
        "\u00ae",
        "\u00a9",
        "\u2122",
    ]
    assert [symbol_unicode(chr(0xF000 + code), "Symbol") for code in (0xE6, 0xEF, 0xFE)] == [
        "\u239b",
        "\u23aa",
        "\u23ad",
    ]
    assert [symbol_unicode(chr(0xF000 + code), "Symbol") for code in (0xBD, 0xBE)] == ["\u23d0", "\u23af"]


def test_symbol_font_name_ignores_case_and_surrounding_spaces():
    # 한글과 GDI는 글꼴 이름을 대소문자 구분 없이 찾는다.
    assert symbol_unicode("J", " wingdings ") == symbol_unicode("J", "WINGDINGS") == "\u263a"


def test_symbol_code_with_several_adobe_mappings_takes_non_compatibility_letter():
    # 같은 코드의 대응이 여럿이면 호환 글자(MICRO SIGN·OHM SIGN·NBSP)를 버리고 남은 첫 줄을 고른다.
    assert [symbol_unicode(char, "Symbol") for char in "mWD"] == ["\u03bc", "\u03a9", "\u0394"]


def test_plain_text_drops_lone_surrogates_and_noncharacters():
    assert plain_text("a\ud800b\ufffe\uffffc") == "abc"


def test_font_family_names_are_css_escaped_and_empty_name_dropped():
    assert display_font("\x9f", "it's\\") == f"{SYMBOL_FONT_CHAIN}, 'it\\'s\\\\'"
    assert display_font("\x9f", " ") == SYMBOL_FONT_CHAIN


def test_symbol_area_with_unknown_font_is_left_as_it_is():
    # 글꼴을 모르면 기호 영역 글자가 Symbol α인지 Wingdings ♋인지 몰라 바꾸지 않는다(줄 글은 layout이 글꼴로 바꾼다).
    assert symbol_unicode("\uf061") is None
    assert copy_text("\uf061\x9f") == "\uf061\u25a1"


def test_paragraph_text_does_not_read_fonts_and_keeps_symbol_font_chars(monkeypatch):
    # 문단 글은 글꼴과 상관없는 규칙만 쓴다: DocInfo가 깨져도 읽히고, 기호 글꼴 글자(U+F061)는 그대로 둔다.
    def broken_face_name(self, shape, slot):
        raise IndexError("broken char shape")

    monkeypatch.setattr(DocStyles, "face_name", broken_face_name)
    paragraph = _paragraph_text_document("a\uf061\x9f\ud800\ufffe\r").paragraph(0, 0)
    assert paragraph.text == "a\uf061\u25a1\r"


def test_paragraph_can_be_pickled():
    paragraph = _paragraph_text_document("a\r").paragraph(0, 0)
    assert pickle.loads(pickle.dumps(paragraph)) == paragraph


def test_empty_font_name_uses_hancom_default_fallback_wingdings():
    # DocInfo에 글꼴이 없으면 글꼴 이름이 빈 글자열이다. 한글은 이때도 기본 대체 글꼴로 찍는다.
    assert symbol_unicode("\uf061", "") == display_text("\uf061", "  ") == "\u264b"


def test_symbol_tables_do_not_grow_with_plain_font_names():
    for number in range(300):
        plain_text("\uf061", f"글꼴{number}")
        unicode_text("\uf061", f"글꼴{number}")
    assert symbols._display_table.cache_info().currsize < 10
    assert symbols._plain_table.cache_info().currsize < 10


def test_display_font_judges_covering_font_with_same_name_rule():
    # 한컴 고딕은 U+F09F 글리프를 가진다. 이름에 공백이 붙어도 SVG와 줄 글이 같은 판정을 한다.
    assert symbol_unicode("\uf09f", " 한컴 고딕 ") is None
    assert display_font("\uf09f", " 한컴 고딕 ") == "'한컴 고딕'"


def test_every_font_family_branch_is_css_escaped():
    assert display_font("가", "a'b") == "'a\\'b'"
    assert display_font("가", "X\nY") == "'XY'"
    assert display_font("가", "") == ""
    # Wingdings 표에 없는 기호 영역 코드(U+F0FF, Windows 깃발)는 원문 PUA를 대체 글꼴로 찍는다.
    assert display_font("\uf0ff", "휴먼명조") == "'Wingdings'"


def test_font_name_of_only_xml_forbidden_chars_is_dropped_from_family_list():
    # 짝 없는 대리 코드·U+FFFE만으로 된 글꼴 이름은 뒤에서 xml_safe가 지워 빈 패밀리 ''가 되므로 미리 뺀다.
    assert display_font("\x9f", "\ud800") == SYMBOL_FONT_CHAIN
    assert display_font("가", "\ufffe") == ""


def test_line_char_turns_undrawn_c1_into_space_and_keeps_nbsp():
    # draw_line은 U+0085(NEL)·NBSP의 글리프를 만들지 않는다. 줄 글에 보이는 글자(복사 글의 □·Symbol €)로 남기지 않는다.
    assert copy_text(_line_char("\x85", "Wingdings")) == " "
    assert _line_char("\xa0", "Symbol") == "\xa0"


def test_line_text_of_undrawn_char_reads_no_font():
    # 글꼴 번호가 목록 밖인 깨진 글자 모양: 그리지 않는 글자는 슬롯·글꼴을 찾지 않아 예외 없이 줄 글에 들어간다.
    def broken(*args):
        raise IndexError("face_ids out of range")

    layout = SimpleNamespace(measurer=SimpleNamespace(slot=broken), styles=SimpleNamespace(face_name=broken))
    assert [DocumentLayout.line_text(layout, char, None) for char in (" ", "\xa0", "\x85")] == [" ", "\xa0", " "]


def test_glyph_display_is_public_and_matches_svg_rules():
    from docengine.engines.hwp_layout import glyph_display
    from docengine.engines.hwp_layout.scene import Glyph

    equation = Glyph("", 0, 0, 1000, "HYhwpEQ")
    family, text = glyph_display(equation, equation_fallback=True)
    assert text == "A" and "Math" in family
    assert glyph_display(equation) == ("HYhwpEQ", "")
    assert glyph_display(Glyph("", 0, 0, 1000, "Wingdings"))[1] == "▪"
    assert glyph_display(Glyph("가", 0, 0, 1000, "함초롬바탕")) == ("'함초롬바탕'", "가")
