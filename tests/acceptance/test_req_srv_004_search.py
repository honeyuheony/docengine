"""REQ-SRV-004: 문서 안 검색 색인은 공백·줄바꿈·전각 반각 차이를 정규화하고, 결과를 쪽 번호와 상자로 돌려준다."""

import json
import os
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.package import build_package, search_package

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


def files() -> dict[str, bytes]:
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    done = convert(path.read_bytes())
    return dict(build_package(done.canonical, done.images))


def test_req_srv_004_search_ignores_spacing_and_width_and_returns_page_boxes() -> None:
    package = files()
    hits = search_package(package, "수 출 입  현황")
    assert hits and all(page >= 1 and len(box) == 4 for page, box in hits)
    assert hits == search_package(package, "수출입현황")


def test_req_srv_004_search_finds_full_width_digits_as_half_width() -> None:
    package = files()
    page_text = "".join(span["text"] for span in json.loads(package["search.json"])["pages"][0]["spans"])
    digits = next(c for c in page_text if c.isdigit())
    full = chr(ord(digits) - ord("0") + ord("０"))
    assert search_package(package, full) == search_package(package, digits)


def test_req_srv_004_absent_phrase_has_no_hit() -> None:
    assert search_package(files(), "없는구절가나다라마바사") == []
