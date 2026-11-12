"""REQ-SRV-009·REQ-VIEW-004: 래스터 함수를 주면 썸네일과 쪽 PNG만 담는 raster 방식 패키지를 만든다."""

import json
import os
from pathlib import Path

import pytest

from docengine.engines.hwp import convert
from docengine.errors import ErrorCode, ParseError
from docengine.package import build_package

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
PNG = b"\x89PNG\r\n\x1a\nfake"


def fake_rasterize(svg: str, width_px: int) -> bytes:
    return PNG + str(width_px).encode()


def conversion():  # type: ignore[no-untyped-def]
    path = CORPUS / TEXT
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def test_req_view_004_thumbnails_at_160_and_320_px_when_rasterizer_is_given() -> None:
    done = conversion()
    files = dict(build_package(done.canonical, done.images, rasterize=fake_rasterize))
    assert files["thumbs/0001-160.png"] == PNG + b"160"
    assert files["thumbs/0001-320.png"] == PNG + b"320"


def test_req_srv_009_raster_package_has_page_png_and_no_svg_or_text_layer() -> None:
    done = conversion()
    files = build_package(done.canonical, done.images, rasterize=fake_rasterize, raster=True)
    names = [name for name, _ in files]
    assert "pages/0001.png" in names
    assert not [n for n in names if n.endswith(".svg") or n.startswith("text/") or n == "canonical.json"]
    search = json.loads(dict(files)["search.json"])
    assert all(set(span) == {"eid", "off", "box"} for page in search["pages"] for span in page["spans"])


def test_req_srv_009_raster_without_rasterizer_is_missing_component() -> None:
    done = conversion()
    with pytest.raises(ParseError) as info:
        build_package(done.canonical, done.images, raster=True)
    assert info.value.code is ErrorCode.MISSING_COMPONENT
