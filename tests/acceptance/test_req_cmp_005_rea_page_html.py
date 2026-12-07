"""REQ-CMP-005: agent-w가 저장해 둔 rea 서식을 쪽 HTML로 낼 때의 쪽 표지와 서식 형식 확인.

agent-w는 쪽 HTML에서 `<div data-page="`를 세고, render_rea_page_html이 낸 VersionMismatchError를 다른 형식 서식의 거절로 받는다.
근거와 추론한 부분: docs/mission/viewpath9.md
"""

import html
import re
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docparse.errors import VersionMismatchError
from docparse.render_rea import REA_LAYOUT_FORMAT, build_rea_layout, render_rea_page_html

D01 = corpus_root() / "oss" / "rhwp" / "143E433F503322BD33.hwp"
PAGE_MARK = '<div data-page="'


def stored_layout(*, layout_format: object = REA_LAYOUT_FORMAT, docparse_version: str = "0.4.0") -> dict:  # type: ignore[type-arg]
    page = {
        "width_pt": 595.0,
        "height_pt": 842.0,
        "svg": '<svg xmlns="http://www.w3.org/2000/svg" width="595pt" height="842pt"></svg>',
        "text_layer": "",
        "text_lines": [
            {"text": "본문", "x_pt": 72.0, "baseline_pt": 100.0, "size_pt": 10.0, "width_pt": 20.0, "paragraph": "0:0"}
        ],
    }
    return {
        "format": layout_format,
        "docparse_version": docparse_version,
        "rea_hwp_version": "0.2.13",
        "pages": [page, dict(page)],
    }


def test_each_page_html_opens_with_a_div_whose_first_attribute_is_its_page_number() -> None:
    pages = render_rea_page_html(stored_layout())

    assert [page[: len(PAGE_MARK) + 2] for page in pages] == [PAGE_MARK + '1"', PAGE_MARK + '2"']
    assert "".join(pages).count(PAGE_MARK) == 2


@pytest.mark.corpus
def test_page_marks_of_a_built_layout_count_its_pages(tmp_path: Path) -> None:
    layout = build_rea_layout(D01, tmp_path)

    html = "".join(render_rea_page_html(layout, image_url=lambda name: name))

    assert re.findall(r'<div data-page="(\d+)"', html) == [str(n) for n in range(1, len(layout["pages"]) + 1)]


@pytest.mark.parametrize("layout_format", [1, 3])
def test_version_mismatch_for_other_layout_format(layout_format: object) -> None:
    with pytest.raises(VersionMismatchError) as raised:
        render_rea_page_html(stored_layout(layout_format=layout_format))

    assert raised.value.found == layout_format


def test_older_compat_layout_still_renders_pages() -> None:
    pages = render_rea_page_html(stored_layout(docparse_version="0.3.0"))

    assert len(pages) == 2 and all('data-source-paragraph="0:0">본문</text>' in page for page in pages)


BIZ_PLAN = corpus_root() / "oss" / "rhwp" / "biz_plan.hwp"
LAYER_MARK = '<svg class="text-layer"'
LAYER_LINE = re.compile(r'<text style="white-space:pre" class="ln" ([^>]*)>(.*?)</text>')


def test_page_html_puts_the_stored_text_layer_right_after_the_page_svg() -> None:
    layout = stored_layout()
    layer = '<svg class="text-layer" viewBox="0 0 595 842"><text class="ln"><tspan x="72" y="100">지은 글</tspan></text></svg>'
    layout["pages"][1] = {**layout["pages"][1], "text_layer": layer}

    pages = render_rea_page_html(layout)

    assert pages[1].endswith(layout["pages"][1]["svg"] + layer + "</div>")


@pytest.mark.parametrize("stored", ["", '<div class="tl"><span data-eid="e1" data-off="0">본문</span></div>'])
def test_an_older_layout_without_a_docparse_text_layer_draws_its_text_lines_fitted(stored: str) -> None:
    layout = stored_layout()
    layout["pages"] = [{**layout["pages"][0], "text_layer": stored}]
    line = layout["pages"][0]["text_lines"][0]
    top = line["baseline_pt"] - 0.85 * line["size_pt"]
    bottom = line["baseline_pt"] + 0.15 * line["size_pt"]

    page = render_rea_page_html(layout)[0]

    assert page.count(LAYER_MARK) == 1 and 'class="tl"' not in page
    assert (
        '<text style="white-space:pre" class="ln fit" x="72" y="100" font-size="10" '
        'textLength="20" lengthAdjust="spacingAndGlyphs" '
        f'data-end="{line["x_pt"] + line["width_pt"]:g}" data-band="{top:g} {bottom - top:g}" '
        'data-source-paragraph="0:0">본문</text>'
    ) in page


@pytest.mark.corpus
def test_every_page_of_a_built_layout_has_one_text_layer_svg(tmp_path: Path) -> None:
    layout = build_rea_layout(BIZ_PLAN, tmp_path)

    pages = render_rea_page_html(layout, image_url=lambda name: name)

    assert len(pages) == 6
    assert [page.count(LAYER_MARK) for page in pages] == [1] * 6
    assert "".join(pages).count(LAYER_MARK) == 6


@pytest.mark.corpus
def test_text_layer_lines_copy_the_text_lines_and_sit_on_the_drawn_glyphs(tmp_path: Path) -> None:
    page = build_rea_layout(D01, tmp_path)["pages"][0]

    found = LAYER_LINE.findall(page["text_layer"])

    assert page["text_layer"].startswith(LAYER_MARK + ' style="') and len(found) == len(page["text_lines"]) > 0
    for (attributes, body), line in zip(found, page["text_lines"], strict=True):
        assert html.unescape(re.sub(r"<[^>]+>", "", body)) == line["text"]
        assert re.match(r'data-source-paragraph="([^"]*)"', attributes)[1] == line["paragraph"]  # type: ignore[index]
        xs = [float(x) for value in re.findall(r'<tspan x="([^"]*)"', body) for x in value.split()]
        assert xs and all(line["x_pt"] - 0.01 <= x < line["x_pt"] + line["width_pt"] for x in xs)


@pytest.mark.corpus
def test_text_layer_band_spans_the_glyph_box_and_ends_at_the_line_end(tmp_path: Path) -> None:
    page = build_rea_layout(D01, tmp_path)["pages"][0]
    line = page["text_lines"][0]

    attributes = LAYER_LINE.findall(page["text_layer"])[0][0]

    end = float(re.search(r'data-end="([^"]*)"', attributes)[1])  # type: ignore[index]
    top, height = map(float, re.search(r'data-band="([^"]*)"', attributes)[1].split())  # type: ignore[index]
    assert end == pytest.approx(line["x_pt"] + line["width_pt"], abs=0.01)
    assert top == pytest.approx(line["baseline_pt"] - 0.85 * line["size_pt"], abs=0.01)
    assert height == pytest.approx(line["size_pt"], abs=0.01)
