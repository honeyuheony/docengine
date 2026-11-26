"""REQ-CMP-005: rea 서식의 그림 파일 이름과 쪽 HTML의 image_url이 3차 회사 대조의 docparse 규칙을 따른다.

그림 파일은 바이트의 SHA-256 16진 값 첫 16글자에 확장자를 붙여 이름 짓는다. render_rea_page_html은 쪽 SVG 그림 href의 파일 이름을 풀어
image_url에 넘기고 돌려받은 값으로 바꾼다. agent-w는 그림 폴더의 파일 이름 → data: URI 사전의 __getitem__을 넘긴다.
"""

import base64
import hashlib
import os
import re
from pathlib import Path

import pytest

from docparse.render_rea import build_rea_layout, render_rea_page_html

pytestmark = pytest.mark.corpus

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"
IMAGE_HREF = re.compile(r'<image\b[^>]*?\bhref="([^"]*)"')


def test_picture_files_are_named_by_the_first_16_hex_digits_of_their_sha256(tmp_path: Path) -> None:
    build_rea_layout(D01, tmp_path)
    files = sorted(tmp_path.iterdir())

    assert files
    assert all(re.fullmatch(r"[0-9a-f]{16}\.(png|jpg|gif|svg|bmp|bin)", path.name) for path in files)
    assert all(path.stem == hashlib.sha256(path.read_bytes()).hexdigest()[:16] for path in files)


def test_page_html_replaces_each_picture_href_with_what_image_url_returns(tmp_path: Path) -> None:
    layout = build_rea_layout(D01, tmp_path)
    pictures = {
        path.name: "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()
        for path in tmp_path.iterdir()
    }
    asked: list[str] = []

    def image_url(name: str) -> str:
        asked.append(name)
        return pictures[name]

    (page,) = render_rea_page_html(layout, image_url=image_url)

    assert IMAGE_HREF.findall(layout["pages"][0]["svg"]) == asked
    assert set(asked) == set(pictures)
    assert IMAGE_HREF.findall(page) == [pictures[name] for name in asked]


def test_page_html_without_image_url_keeps_the_file_names(tmp_path: Path) -> None:
    layout = build_rea_layout(D01, tmp_path)

    (page,) = render_rea_page_html(layout)

    assert layout["pages"][0]["svg"] in page
