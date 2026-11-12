import base64
import xml.etree.ElementTree as ET

import pymupdf

from docengine.model import (
    DECORATION,
    Clip,
    Fill,
    FontClass,
    GlyphRun,
    Hatch,
    HatchKind,
    Image,
    Line,
    Page,
    Paint,
    PaintStyle,
    Stroke,
    VectorPath,
)
from docengine.view.html import page_html
from docengine.view.svg import page_svg

SVG = "{http://www.w3.org/2000/svg}"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def run(text: str, x: tuple[float, ...], **changes: object) -> GlyphRun:
    fields: dict[str, object] = {
        "id": "r0", "element": "s0.p0", "text": text, "x": x, "baseline_y": 100.0, "font_name": "함초롬바탕",
        "font_class": FontClass.SERIF, "size": 10.0, "bold": False, "italic": False, "color": "#000000",
        "width_ratio": 100.0, "letter_spacing": 0.0,
    }  # fmt: skip
    fields.update(changes)
    return GlyphRun(**fields)  # type: ignore[arg-type]


def parse(page: Page, images: dict[str, tuple[bytes, str]] | None = None) -> ET.Element:
    return ET.fromstring(page_svg(page, images or {}))


def test_page_size_is_in_points() -> None:
    root = parse(Page(1, 595.3, 841.9, ()))
    assert (root.get("width"), root.get("height"), root.get("viewBox")) == ("595.3pt", "841.9pt", "0 0 595.3 841.9")


def test_each_glyph_is_drawn_at_its_own_x() -> None:
    root = parse(Page(1, 100, 200, (run("가<", (10.0, 20.5)),)))
    texts = [(t.text, t.get("x"), t.get("y"), t.get("font-size")) for t in root.iter(f"{SVG}text")]
    assert texts == [("가", "10", "100", "10"), ("<", "20.5", "100", "10")]


def test_width_ratio_and_rotation_use_transform_around_origin() -> None:
    root = parse(Page(1, 100, 200, (run("A", (10.0,), width_ratio=80.0, rotation=90.0),)))
    text = next(root.iter(f"{SVG}text"))
    assert text.get("transform") == "translate(10 100) rotate(-90) scale(0.8 1)"


def test_style_color_bold_italic() -> None:
    root = parse(Page(1, 100, 200, (run("A", (1.0,), bold=True, italic=True, color="#ff0000"),)))
    text = next(root.iter(f"{SVG}text"))
    assert (text.get("font-weight"), text.get("font-style"), text.get("fill")) == ("bold", "italic", "#ff0000")


def test_line_fill_path_are_drawn() -> None:
    items = (
        Line(DECORATION, (0.0, 1.0), (10.0, 1.0), 0.5, "#123456", (2.0, 1.0)),
        Fill(DECORATION, (1.0, 2.0, 11.0, 7.0), Paint(PaintStyle.SOLID, color="#00ff00")),
        VectorPath(DECORATION, "M0 0H5V5Z", Stroke(0.2, "#000000")),
    )
    root = parse(Page(1, 100, 200, items))
    line = next(root.iter(f"{SVG}line"))
    assert (line.get("x2"), line.get("stroke"), line.get("stroke-dasharray")) == ("10", "#123456", "2 1")
    rects = [(r.get("x"), r.get("width"), r.get("fill")) for r in root.iter(f"{SVG}rect")]
    assert ("1", "10", "#00ff00") in rects
    path = next(root.iter(f"{SVG}path"))
    assert (path.get("d"), path.get("fill"), path.get("stroke")) == ("M0 0H5V5Z", "none", "#000000")


def test_clipped_image_is_embedded_as_data_uri_inside_clip_group() -> None:
    clip = Clip(DECORATION, "M1 1H5V5H1Z", (Image(DECORATION, (0.0, 0.0, 8.0, 8.0), "ab" * 32, "image/png"),))
    root = parse(Page(1, 100, 200, (clip,)), {"ab" * 32: (PNG, "image/png")})
    image = next(root.iter(f"{SVG}image"))
    assert image.get("href") == "data:image/png;base64," + base64.b64encode(PNG).decode()
    group = next(g for g in root.iter(f"{SVG}g") if g.get("clip-path"))
    assert list(group) == [image]


def test_image_without_bytes_is_left_out() -> None:
    root = parse(Page(1, 100, 200, (Image(DECORATION, (0.0, 0.0, 8.0, 8.0), "cd" * 32, "image/png"),)))
    assert list(root.iter(f"{SVG}image")) == []


def test_control_characters_are_removed_from_text() -> None:
    root = parse(Page(1, 100, 200, (run("a\x01", (1.0, 2.0)),)))
    assert [t.text for t in root.iter(f"{SVG}text")] == ["a"]


def fraction_bar() -> GlyphRun:
    # 9pt, 장평 22.104배인 HyhwpEQ 분수선(U+E06D, 전진폭 0.5em): 조판 폭은 0.5 × 9 × 22.104 = 99.468pt다.
    return run("⎯", (129.7,), baseline_y=590.0, font_name="HYhwpEQ", size=9.0, width_ratio=2210.4, source_text="\ue06d")


def test_fraction_bar_drawn_as_fallback_glyph_spans_its_laid_out_width() -> None:
    svg = page_svg(Page(1, 595.28, 841.89, (fraction_bar(),)), {})
    with pymupdf.open(stream=svg.encode(), filetype="svg") as document:
        boxes = [char[3] for span in document[0].get_texttrace() for char in span["chars"] if char[0] == 0x23AF]
    assert len(boxes) == 1
    assert abs(boxes[0][0] - 129.7) < 0.01 and abs(boxes[0][2] - (129.7 + 99.468)) < 0.01


def test_page_html_scales_fraction_bar_like_page_svg() -> None:
    html = page_html(Page(1, 595.28, 841.89, (fraction_bar(),)), {})
    assert "scaleX(11.052)" in html


def test_other_fallback_glyphs_keep_their_width_ratio() -> None:
    root = parse(Page(1, 100, 200, (run("√", (10.0,), width_ratio=134.0, source_text="\ue05c"),)))
    assert next(root.iter(f"{SVG}text")).get("transform") == "translate(10 100) scale(1.34 1)"


def hatch_paths(root: ET.Element) -> list[tuple[str | None, str | None, str | None]]:
    return [(p.get("d"), p.get("stroke"), p.get("stroke-width")) for p in root.iter(f"{SVG}path")]


def test_vertical_hatch_lines_pass_pixel_centres_of_cells_from_origin() -> None:
    # 칸 4pt, 화소 0.5pt: 선은 원점 x 0에서 0.25pt 들어간 12.25·16.25·20.25를 지나고 굵기는 하한 0.75pt다.
    hatch = Hatch(HatchKind.VERTICAL, "#0099ff", 4.0, (0.0, 1.0))
    root = parse(Page(1, 100, 200, (Fill(DECORATION, (10.0, 20.0, 22.0, 26.0), hatch=hatch),)))
    assert hatch_paths(root) == [("M12.25 20L12.25 26M16.25 20L16.25 26M20.25 20L20.25 26", "#0099ff", "0.75")]


def test_hatch_without_paint_draws_no_rect() -> None:
    hatch = Hatch(HatchKind.CROSS, "#000000", 4.0, (0.0, 0.0))
    root = parse(Page(1, 100, 200, (Fill(DECORATION, (10.0, 20.0, 22.0, 26.0), hatch=hatch),)))
    assert len(list(root.iter(f"{SVG}rect"))) == 1


def test_diagonal_hatch_lines_are_cut_to_the_box_and_thinned_by_root_two() -> None:
    hatch = Hatch(HatchKind.BACKSLASH, "#000000", 4.0, (0.0, 0.0))
    root = parse(Page(1, 100, 200, (Fill(DECORATION, (0.0, 0.0, 8.0, 4.0), hatch=hatch),)))
    assert hatch_paths(root) == [("M0 0L4 4M4 0L8 4", "#000000", "0.53")]


def test_slash_hatch_lines_run_from_upper_right_to_lower_left() -> None:
    hatch = Hatch(HatchKind.SLASH, "#000000", 6.0, (0.0, 0.0))
    root = parse(Page(1, 100, 200, (Fill(DECORATION, (0.0, 0.0, 6.0, 6.0), hatch=hatch),)))
    assert hatch_paths(root) == [("M6 0L0 6", "#000000", "0.53")]


def test_page_html_draws_hatch_like_page_svg() -> None:
    hatch = Hatch(HatchKind.VERTICAL, "#0099ff", 4.0, (0.0, 1.0))
    html = page_html(Page(1, 100, 200, (Fill(DECORATION, (10.0, 20.0, 22.0, 26.0), hatch=hatch),)), {})
    assert 'd="M12.25 20L12.25 26M16.25 20L16.25 26M20.25 20L20.25 26"' in html


SERIF_FALLBACKS = (
    "local('Batang'),local('HCR Batang'),local('Noto Serif KR'),local('NotoSerifCJKkr-Regular'),local('AppleMyungjo')"
)
SANS_FALLBACKS = (
    "local('Malgun Gothic'),local('Gulim'),local('HCR Dotum'),local('Noto Sans KR'),local('NotoSansCJKkr-Regular'),"
    "local('AppleSDGothicNeo-Regular')"
)


def style_text(root: ET.Element) -> str:
    return "".join(style.text or "" for style in root.iter(f"{SVG}style"))


def test_each_font_name_gets_one_font_face_with_original_name_before_class_fallbacks() -> None:
    # 굵기를 선언하지 않아 굵은 글자는 찾은 글꼴을 합성 굵기로 그린다. Clip 안 글자의 글꼴도 넣는다.
    clipped = Clip(
        DECORATION, "M0 0H9V9Z", (run("나", (2.0,), font_name="HY헤드라인M", font_class=FontClass.SANS_SERIF),)
    )
    root = parse(Page(1, 100, 200, (run("가", (1.0,)), run("다", (3.0,), bold=True), clipped)))
    assert style_text(root) == (
        f"@font-face{{font-family:'함초롬바탕';src:local('함초롬바탕'),local('함초롬바탕 Regular'),{SERIF_FALLBACKS}}}"
        f"@font-face{{font-family:'HY헤드라인M';src:local('HY헤드라인M'),local('HY헤드라인M Regular'),{SANS_FALLBACKS}}}"
    )
    # 글자의 font-family는 원래 이름 그대로다(MuPDF는 <style>을 읽지 않으므로 MuPDF 그림이 바뀌지 않는다).
    assert [t.get("font-family") for t in root.iter(f"{SVG}text")] == ["함초롬바탕", "함초롬바탕", "HY헤드라인M"]


def test_fallback_font_used_as_original_name_is_listed_once() -> None:
    root = parse(Page(1, 100, 200, (run("가", (1.0,), font_name="GulimChe", font_class=FontClass.MONOSPACE),)))
    assert style_text(root) == (
        "@font-face{font-family:'GulimChe';src:local('GulimChe'),local('GulimChe Regular'),local('DotumChe'),"
        "local('NotoSansMonoCJKkr-Regular')}"
    )


def test_page_without_glyphs_has_no_style() -> None:
    root = parse(Page(1, 100, 200, (Line(DECORATION, (0.0, 0.0), (5.0, 5.0), 1.0, "#000000"),)))
    assert list(root.iter(f"{SVG}style")) == []


def test_font_face_name_drops_characters_a_css_string_cannot_hold() -> None:
    page = Page(1, 100, 200, (run("가", (1.0,), font_name="A'B\\C<&D"),))
    assert style_text(parse(page)).startswith("@font-face{font-family:'ABC&D';src:local('ABC&D'),")
    html = page_html(page, {})
    assert "@font-face{font-family:'ABC&D';src:local('ABC&D')," in html
    assert "font-family:'ABC&D'" in html.split("</style>", 1)[1]


def test_page_html_has_the_font_faces_of_page_svg() -> None:
    page = Page(
        1, 100, 200, (run("가", (1.0,)), run("나", (2.0,), font_name="한양중고딕", font_class=FontClass.SANS_SERIF))
    )
    faces = style_text(parse(page))
    html = page_html(page, {})
    assert faces.count("@font-face") == 2
    assert f"{faces}</style>" in html
