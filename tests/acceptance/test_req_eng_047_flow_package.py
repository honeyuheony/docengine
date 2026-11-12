"""REQ-ENG-047·REQ-VER-001: 쪽 모델 없는 문서의 패키지에 흐름 보기가 들고, 패키지 머리에 뷰 출력 판이 있다."""

import dataclasses
import json
import os
from pathlib import Path

import pytest

from docengine import api
from docengine.errors import WarningCode
from docengine.model import Canonical, FormatCode, WarningRecord
from docengine.package import VIEW_OUTPUT_VERSION, build_package, stream_files, stream_head, verify_package

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))


def degraded(content: bytes, name: str) -> Canonical:
    """조판 백엔드가 모두 실패한 정본과 같은 모양: 문서 모델은 있고 pages=()에 RENDER_DEGRADED 경고가 있다."""
    canonical = api.parse(content, filename=name)
    warning = WarningRecord(WarningCode.RENDER_DEGRADED, "조판 백엔드가 모두 실패해 쪽 모델 없이 끝냈다")
    return dataclasses.replace(canonical, warnings=(*canonical.warnings, warning))


@pytest.mark.parametrize(
    ("name", "content"), [("a.md", "# 제목\n\n본문 글\n".encode()), ("a.html", "<p>본문 글</p>".encode())]
)
def test_req_eng_047_degraded_document_package_has_a_verified_flow_view(name: str, content: bytes) -> None:
    files = dict(build_package(degraded(content, name), {}))
    verify_package(list(files.items()))
    assert "본문 글" in files["flow.html"].decode("utf-8")
    assert not [file for file in files if file.startswith("pages/")]


def test_req_eng_047_parsed_body_is_still_made_when_layout_failed() -> None:
    canonical = degraded("# 제목\n\n본문 글\n".encode(), "a.md")
    assert "본문 글" in api.to_markdown(canonical)
    assert api.chunk(canonical)
    assert "본문 글" in api.render_page(canonical, 0, "html")


def test_req_eng_047_streamed_package_has_the_same_flow_view() -> None:
    canonical = degraded("본문 글\n".encode(), "a.txt")
    head = stream_head(FormatCode.TXT, canonical.metadata.sha256 or "", None)
    streamed = dict(stream_files(head, (), {}, lambda: canonical))
    assert streamed["flow.html"] == dict(build_package(canonical, {}))["flow.html"]
    verify_package(list(streamed.items()))


def test_req_view_006_csv_package_flow_view_is_the_grid() -> None:
    files = dict(build_package(api.parse(b"a,b\n1,2\n", filename="a.csv"), {}))
    assert "data-sheet" in files["flow.html"].decode("utf-8")


def test_req_eng_047_document_with_pages_has_no_flow_view() -> None:
    canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp")
    assert "flow.html" not in dict(build_package(canonical, {}))


def test_req_ver_001_package_head_has_view_output_beside_result_versions() -> None:
    canonical = api.parse("글\n".encode(), filename="a.txt")
    built = json.loads(dict(build_package(canonical, {}))["head.json"])
    stream = json.loads(stream_head(FormatCode.TXT, "0" * 64, None))
    for head in (built, stream):
        assert head["view_output"] == VIEW_OUTPUT_VERSION
        assert set(head["result_version"]) == {"document_model", "page_model"}
        assert head["schema_version"]
