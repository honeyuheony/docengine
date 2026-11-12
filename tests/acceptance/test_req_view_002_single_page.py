"""REQ-VIEW-002·003: 쪽 보기는 쪽 번호를 지정해 한 쪽씩 만들고, 그림은 데이터 URI나 호출자 함수가 준 상대 URL로 넣는다."""

import base64
import os
import re
from functools import cache
from pathlib import Path

import pytest

from docengine.api import render_page
from docengine.engines.hwp import Conversion, convert
from docengine.errors import ErrorCode, ParseError
from docengine.view.svg import page_svg

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
PICTURE = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"


@cache
def converted(relative: str) -> Conversion:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def test_req_view_002_render_page_draws_only_the_requested_page() -> None:
    conversion = converted(TABLES)
    pages = conversion.canonical.pages or ()

    drawn = [render_page(conversion.canonical, page.page, images=conversion.images) for page in pages[:3]]

    assert drawn == [page_svg(page, conversion.images) for page in pages[:3]]
    assert len(set(drawn)) == 3


def test_req_view_002_missing_page_is_rejected() -> None:
    canonical = converted(TABLES).canonical
    last = max(page.page for page in canonical.pages or ())

    with pytest.raises(ParseError) as raised:
        render_page(canonical, last + 1)
    assert raised.value.code == ErrorCode.CORRUPT


def picture_page() -> tuple[object, dict[str, tuple[bytes, str]]]:
    conversion = converted(PICTURE)
    page = next(p for p in conversion.canonical.pages or () if "<image" in page_svg(p, conversion.images))
    return page, conversion.images


def test_req_view_003_images_default_to_data_uri_of_their_bytes() -> None:
    page, images = picture_page()

    hrefs = re.findall(r'<image [^>]*href="([^"]+)"', page_svg(page, images))  # type: ignore[arg-type]

    assert hrefs
    expected = {f"data:{t};base64,{base64.b64encode(d).decode('ascii')}" for d, t in images.values()}
    assert set(hrefs) <= expected


def test_req_view_003_images_use_relative_url_from_caller_function() -> None:
    page, images = picture_page()

    svg = page_svg(page, images, image_href=lambda ref, media_type: f"images/{ref}.{media_type.split('/')[1]}")  # type: ignore[arg-type]
    hrefs = re.findall(r'<image [^>]*href="([^"]+)"', svg)

    assert hrefs and all(re.fullmatch(r"images/[0-9a-f]{64}\.[a-z]+", href) for href in hrefs)
    assert "data:" not in svg
