import io
import re
import zipfile

import pytest
from pptx_text_fixture import paragraph, part, placeholder, pptx, run, table_cell, table_frame, text_box

from docengine.engines.render.pptx_text import match_powerpoint_text_position

# PowerPoint 첫 줄 위 = 1.2×크기×(usWinAscent/(usWinAscent+usWinDescent) + 줄 간격 − 1), LibreOffice 26.2 = 크기(100%) 또는 0.96×크기×줄 간격(100% 미만).
# Calibri 18pt 100%: 18 − 1.2×18×1950/2500 = 1.152pt = 14630 EMU. 기본 여백 45720에서 위는 빼고 아래는 더한다.
CALIBRI_18 = 14630


def _insets(xml: str, element: str = "bodyPr") -> list[tuple[str | None, str | None]]:
    names = ("tIns", "bIns") if element == "bodyPr" else ("marT", "marB")
    found = []
    for tag in re.findall(rf"<a:{element}\b[^>]*>", xml):
        values = [re.search(rf'\s{name}="([^"]*)"', tag) for name in names]
        found.append(tuple(match.group(1) if match else None for match in values))
    return found


def test_text_box_first_line_moves_up_by_calibri_ascent_difference() -> None:
    source = pptx(text_box(paragraph(run("Hello"))))
    assert _insets(part(match_powerpoint_text_position(source))) == [(str(45720 - CALIBRI_18), str(45720 + CALIBRI_18))]


def test_existing_insets_shift_from_their_own_values() -> None:
    source = pptx(text_box(paragraph(run("Hello")), '<a:bodyPr lIns="0" tIns="0" rIns="0" bIns="12700" anchor="ctr"/>'))
    rewritten = part(match_powerpoint_text_position(source))
    assert _insets(rewritten) == [(str(-CALIBRI_18), str(12700 + CALIBRI_18))]
    assert 'lIns="0"' in rewritten
    assert 'anchor="ctr"' in rewritten


def test_body_placeholder_uses_master_spacing_size_and_theme_font() -> None:
    # 마스터 bodyStyle: 90%, 28pt, +mn-lt(Calibri). 0.96×28×0.9 − 1.2×28×(0.78 + 0.9 − 1) = 1.344pt = 17069 EMU.
    slide = placeholder("body", paragraphs=paragraph(run("Body", size=None)), index="1")
    layout = placeholder("body", index="1")
    rewritten = part(match_powerpoint_text_position(pptx(slide, layout, placeholder("body"))))
    assert _insets(rewritten) == [(str(45720 - 17069), str(45720 + 17069))]


def test_title_placeholder_uses_major_font_metrics() -> None:
    # titleStyle 44pt, +mj-lt(Arial 1854/434): 44 − 1.2×44×1854/2288 = 1.2154pt = 15435 EMU.
    slide = placeholder("title", paragraphs=paragraph(run("Title", size=None)))
    rewritten = part(match_powerpoint_text_position(pptx(slide, placeholder("title"), placeholder("title"))))
    assert _insets(rewritten) == [(str(45720 - 15435), str(45720 + 15435))]


def test_placeholder_insets_come_from_layout_before_master() -> None:
    slide = placeholder("title", paragraphs=paragraph(run("Title", size=None)))
    layout = placeholder("title", '<a:bodyPr tIns="0" bIns="0"/>')
    master = placeholder("title", '<a:bodyPr tIns="91440" bIns="91440"/>')
    rewritten = part(match_powerpoint_text_position(pptx(slide, layout, master)))
    assert _insets(rewritten) == [(str(-15435), str(15435))]


def test_table_cell_margins_move_like_text_box_insets() -> None:
    cell = table_cell(paragraph(run("Cell")), ' marT="0" marB="0"')
    rewritten = part(match_powerpoint_text_position(pptx(table_frame([cell]))))
    assert _insets(rewritten, "tcPr") == [(str(-CALIBRI_18), str(CALIBRI_18))]


def test_smartart_drawing_shape_is_moved() -> None:
    shape = (
        "<dsp:sp modelId='{0}'><dsp:nvSpPr><dsp:cNvPr id='1' name=''/><dsp:cNvSpPr/></dsp:nvSpPr><dsp:spPr/>"
        f"<dsp:txBody><a:bodyPr/><a:lstStyle/>{paragraph(run('Node', font='Courier New', size=2400))}</dsp:txBody></dsp:sp>"
    )
    rewritten = part(match_powerpoint_text_position(pptx("", drawing=shape)), "ppt/diagrams/drawing1.xml")
    # Courier New 1705/615 24pt: 24 − 1.2×24×1705/2320 = 2.8345pt = 35998 EMU.
    assert _insets(rewritten) == [(str(45720 - 35998), str(45720 + 35998))]


@pytest.mark.parametrize(
    ("body", "paragraphs"),
    [
        ('<a:bodyPr vert="vert"/>', paragraph(run("Vertical"))),
        ('<a:bodyPr><a:normAutofit fontScale="85000"/></a:bodyPr>', paragraph(run("Shrunk"))),
        ("<a:bodyPr/>", paragraph(run("Exact"), properties='<a:pPr><a:lnSpc><a:spcPts val="2000"/></a:lnSpc></a:pPr>')),
        (
            "<a:bodyPr/>",
            paragraph(run("Wide"), properties='<a:pPr><a:lnSpc><a:spcPct val="150000"/></a:lnSpc></a:pPr>'),
        ),
        ("<a:bodyPr/>", paragraph(run("Unmeasured font", font="Gill Sans"))),
        ("<a:bodyPr/>", paragraph(run("Mixed "), run("sizes", size=2400))),
        ("<a:bodyPr/>", paragraph(run("한글"))),
        ("<a:bodyPr/>", "<a:p><a:endParaRPr lang='en-US' sz='1800'/></a:p>"),
    ],
    ids=[
        "vertical",
        "font-scale",
        "exact-spacing",
        "spacing-over-100",
        "unknown-font",
        "mixed-size",
        "korean",
        "empty",
    ],
)
def test_text_without_checked_layout_rule_is_left_alone(body: str, paragraphs: str) -> None:
    source = pptx(text_box(paragraphs, body))
    assert match_powerpoint_text_position(source) is source


def test_only_the_body_tag_changes_and_other_parts_keep_their_bytes() -> None:
    source = pptx(text_box(paragraph(run("Hello")), '<a:bodyPr wrap="square"   anchor="t" />'))
    rewritten = match_powerpoint_text_position(source)
    with zipfile.ZipFile(io.BytesIO(source)) as before, zipfile.ZipFile(io.BytesIO(rewritten)) as after:
        assert before.namelist() == after.namelist()
        changed = [name for name in before.namelist() if before.read(name) != after.read(name)]
        old, new = before.read("ppt/slides/slide1.xml"), after.read("ppt/slides/slide1.xml")
    assert changed == ["ppt/slides/slide1.xml"]
    tag = b'<a:bodyPr wrap="square"   anchor="t" tIns="%d" bIns="%d"/>' % (45720 - CALIBRI_18, 45720 + CALIBRI_18)
    assert new == old.replace(b'<a:bodyPr wrap="square"   anchor="t" />', tag)


def _with_doctype(package: bytes, name: str) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as source, zipfile.ZipFile(output, "w") as target:
        for info in source.infolist():
            content = source.read(info)
            target.writestr(info, b"<!DOCTYPE x>" + content if info.filename == name else content)
    return output.getvalue()


@pytest.mark.parametrize(
    "source",
    [b"not a zip", _with_doctype(pptx(text_box(paragraph(run("Hello")))), "ppt/slides/slide1.xml")],
    ids=["not-zip", "dtd"],
)
def test_unreadable_package_is_passed_through(source: bytes) -> None:
    assert match_powerpoint_text_position(source) is source
