"""REQ-CMP-005: agent-w가 저장해 둔 rea 서식을 쪽 HTML로 낼 때의 쪽 표지와 서식 형식 확인.

agent-w는 쪽 HTML에서 `<div data-page="`를 세고, render_rea_page_html이 낸 VersionMismatchError를 다른 형식 서식의 거절로 받는다.
근거와 추론한 부분: docs/mission/viewpath9.md
"""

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
