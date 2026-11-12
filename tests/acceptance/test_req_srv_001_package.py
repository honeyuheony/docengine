"""REQ-SRV-001·002·005·007·008·010: 뷰 패키지의 구성, 쪽 단위 꺼내기, 해시 검증, 판 기록, 크기 줄이기, 워터마크 없음."""

import hashlib
import io
import json
import os
import tarfile
from functools import cache
from pathlib import Path

import pytest

from docengine.engines.hwp import Conversion, convert
from docengine.errors import ErrorCode, ParseError
from docengine.package import build_package, read_package, write_tar

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
PICTURE = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"


@cache
def converted(relative: str) -> Conversion:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def package_files(relative: str = TABLES, **options: object) -> list[tuple[str, bytes]]:
    conversion = converted(relative)
    return build_package(conversion.canonical, conversion.images, **options)  # type: ignore[arg-type]


def test_req_srv_001_package_holds_head_pages_text_search_canonical_and_complete() -> None:
    files = package_files()
    names = [name for name, _ in files]
    pages = len(converted(TABLES).canonical.pages or ())
    assert names[0] == "head.json" and names[-1] == "complete.json"
    assert [n for n in names if n.startswith("pages/")] == [f"pages/{i:04d}.svg" for i in range(1, pages + 1)]
    assert [n for n in names if n.startswith("text/")] == [f"text/{i:04d}.json" for i in range(1, pages + 1)]
    assert {"search.json", "canonical.json"} <= set(names)


def test_req_srv_001_canonical_json_can_be_left_out() -> None:
    assert "canonical.json" not in [name for name, _ in package_files(include_canonical=False)]


def test_req_srv_001_text_layer_file_lists_element_range_and_box() -> None:
    text = json.loads(dict(package_files())["text/0001.json"])
    assert text["page"] == 1 and len(text["spans"]) > 10
    span = text["spans"][0]
    assert set(span) == {"eid", "off", "text", "box"} and len(span["box"]) == 4


def test_req_srv_002_head_and_first_page_come_first_so_viewer_can_start() -> None:
    names = [name for name, _ in package_files()]
    assert names[:2] == ["head.json", "pages/0001.svg"]
    assert names.index("text/0001.json") > names.index("pages/0002.svg")
    head = json.loads(dict(package_files())["head.json"])
    canonical = converted(TABLES).canonical
    assert head["page_sizes"][0] == [canonical.pages[0].width, canonical.pages[0].height]  # type: ignore[index]


def test_req_srv_005_complete_lists_sha256_of_every_other_file() -> None:
    files = package_files()
    complete = json.loads(dict(files)["complete.json"])
    assert complete["files"] == {name: hashlib.sha256(data).hexdigest() for name, data in files[:-1]}
    assert complete["page_count"] == len(converted(TABLES).canonical.pages or ())


def test_req_srv_005_tampered_file_is_rejected_as_package_corrupt() -> None:
    buffer = io.BytesIO()
    write_tar(package_files(), buffer)
    assert dict(read_package(buffer.getvalue()))["pages/0001.svg"].startswith(b"<svg")
    tampered = [(n, d.replace(b"#ffffff", b"#fffffe", 1) if n == "pages/0001.svg" else d) for n, d in package_files()]
    corrupt = io.BytesIO()
    write_tar(tampered, corrupt)
    with pytest.raises(ParseError) as info:
        read_package(corrupt.getvalue())
    assert info.value.code is ErrorCode.PACKAGE_CORRUPT


def test_req_srv_005_tar_keeps_package_order() -> None:
    buffer = io.BytesIO()
    write_tar(package_files(), buffer)
    with tarfile.open(fileobj=io.BytesIO(buffer.getvalue())) as archive:
        assert archive.getnames() == [name for name, _ in package_files()]


def test_req_srv_007_head_records_package_schema_and_result_versions() -> None:
    head = json.loads(dict(package_files())["head.json"])
    canonical = converted(TABLES).canonical
    assert head["package_version"] == "1.0"
    assert head["schema_version"] == canonical.schema_version
    assert head["result_version"] == {"document_model": 1, "page_model": 1}
    assert head["source_sha256"] == canonical.metadata.sha256


def test_req_srv_008_same_picture_is_stored_once_and_pages_point_at_it() -> None:
    files = package_files(PICTURE)
    images = [name for name, _ in files if name.startswith("images/")]
    assert len(images) == len(set(images)) == len(converted(PICTURE).images) == 1
    svg = dict(files)["pages/0001.svg"].decode("utf-8")
    assert f'href="../{images[0]}"' in svg and "data:image" not in svg


def test_req_srv_008_building_twice_gives_identical_bytes() -> None:
    first, second = io.BytesIO(), io.BytesIO()
    write_tar(package_files(), first)
    write_tar(package_files(), second)
    assert first.getvalue() == second.getvalue()


def test_req_srv_010_package_has_no_watermark() -> None:
    assert all(b"watermark" not in data.lower() for _, data in package_files())


def test_req_srv_008_picture_used_on_two_pages_is_stored_once() -> None:
    import dataclasses

    conversion = converted(PICTURE)
    first = (conversion.canonical.pages or ())[0]
    twice = dataclasses.replace(conversion.canonical, pages=(first, dataclasses.replace(first, page=2)))
    names = [name for name, _ in build_package(twice, conversion.images)]
    assert len([n for n in names if n.startswith("images/")]) == 1
