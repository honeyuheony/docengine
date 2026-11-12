"""/v1/render의 svg·html 출력은 요청한 쪽에 닿는 내용만 복원한다. 응답은 전체 복원 경로와 같아야 한다."""

import io
import json
import tarfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from docengine.model import Image, from_json, page_from_json
from docengine.model.serialize import CanonicalDecodeError
from docengine.package import build_package
from docengine.server import ServerConfig, create_app
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import text_layer

SAMPLE = Path(__file__).parent / "model" / "fixtures" / "sample_canonical.json"
PNG = (b"\x89PNG-image-bytes", "image/png")


@pytest.fixture
def text() -> str:
    return SAMPLE.read_text(encoding="utf-8")


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(ServerConfig()))


def with_broken_document(text: str) -> str:
    """쪽은 그대로 두고 문서 모델만 깨뜨린다."""
    root = json.loads(text)
    root["document"] = "문서 모델이 아니다"
    return json.dumps(root, ensure_ascii=False)


def render(client: TestClient, kind: str, content: bytes, page: int, output: str = "svg") -> Any:
    return client.post("/v1/render", files={kind: ("input", content)}, data={"page": str(page), "format": output})


def package_with_image(text: str) -> bytes:
    canonical = from_json(text)
    page = (canonical.pages or ())[0]
    image = Image(element="s0.p0", box=(0.0, 0.0, 10.0, 10.0), ref="img1", media_type=PNG[1])
    canonical = replace(canonical, pages=(replace(page, items=(*page.items, image)),))
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, content in build_package(canonical, {"img1": PNG}):
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def test_page_from_json_equals_full_decode(text: str) -> None:
    for page in from_json(text).pages or ():
        assert page_from_json(text, page.page) == page


def test_page_from_json_none_when_page_absent(text: str) -> None:
    assert page_from_json(text, 999) is None


def test_page_from_json_none_when_no_pages(text: str) -> None:
    root = json.loads(text)
    del root["pages"]
    assert page_from_json(json.dumps(root), 0) is None
    root["pages"] = None
    assert page_from_json(json.dumps(root), 0) is None


@pytest.mark.parametrize(
    ("content", "where"),
    [("[]", r"^\$:"), ('{"pages": {}}', r"^\$\.pages:")],
)
def test_page_from_json_checks_outer_shape(content: str, where: str) -> None:
    with pytest.raises(CanonicalDecodeError, match=where):
        page_from_json(content, 0)


def test_page_from_json_checks_requested_page(text: str) -> None:
    root = json.loads(text)
    root["pages"][0]["items"] = "그릴 대상이 아니다"
    with pytest.raises(CanonicalDecodeError, match=r"^\$\.pages\[0\]\.items:"):
        page_from_json(json.dumps(root), 0)


def test_canonical_input_svg_same_as_full_decode(client: TestClient, text: str) -> None:
    pages = from_json(text).pages or ()
    assert pages
    for page in pages:
        response = render(client, "canonical", text.encode("utf-8"), page.page)
        assert response.status_code == 200
        assert response.content == page_svg(page, {}).encode("utf-8")


def test_absent_page_answers_corrupt(client: TestClient, text: str) -> None:
    response = render(client, "canonical", text.encode("utf-8"), 999)
    assert response.status_code == 422
    assert response.json()["error"] == "CORRUPT"


def test_no_pages_answers_corrupt(client: TestClient, text: str) -> None:
    root = json.loads(text)
    del root["pages"]
    response = render(client, "canonical", json.dumps(root).encode("utf-8"), 0)
    assert response.status_code == 422
    assert response.json()["error"] == "CORRUPT"


def test_missing_input_answers_corrupt(client: TestClient) -> None:
    response = client.post("/v1/render", files={"other": ("input", b"x")}, data={"page": "0"})
    assert response.status_code == 422
    assert response.json()["error"] == "CORRUPT"


def test_package_input_includes_image(client: TestClient, text: str) -> None:
    package = package_with_image(text)
    response = render(client, "package", package, 0)
    assert response.status_code == 200
    canonical = dict(_tar_files(package))["canonical.json"].decode("utf-8")
    page = (from_json(canonical).pages or ())[0]
    assert response.content == page_svg(page, {"img1": PNG}).encode("utf-8")
    assert b"data:image/png;base64," in response.content


def test_other_parts_are_not_checked_for_svg(client: TestClient, text: str) -> None:
    """알고 넘어가는 동작 변화: 요청한 쪽 밖의 내용이 깨져도 그 쪽은 그려진다."""
    broken = with_broken_document(text)
    response = render(client, "canonical", broken.encode("utf-8"), 0)
    assert response.status_code == 200
    assert response.content == page_svg((from_json(text).pages or ())[0], {}).encode("utf-8")


def test_html_rejects_broken_document(client: TestClient, text: str) -> None:
    response = render(client, "canonical", text.encode("utf-8"), 0, "html")
    assert response.status_code == 200
    broken = with_broken_document(text)
    with pytest.raises(CanonicalDecodeError):
        render(client, "canonical", broken.encode("utf-8"), 0, "html")


def full_decode_html(text: str, number: int) -> bytes:
    canonical = from_json(text)
    page = next(p for p in canonical.pages or () if p.page == number)
    return page_html(page, {}, text_layer(canonical, number)).encode("utf-8")


def with_paragraph_across_pages(text: str) -> str:
    """s0.p1 글 뒷부분을 1쪽 Clip 안의 run에 그린 두 쪽 정본."""
    root = json.loads(text)
    first = root["pages"][0]
    run = next(i for i in first["items"] if i.get("id") == "pg0.g1")
    clipped = {**run, "id": "pg1.g0"}
    clip = {"type": "clip", "element": "s0.p1", "d": "M0 0", "items": [clipped]}
    root["pages"].append({**first, "page": 1, "items": [clip]})
    paragraph = next(e for e in root["document"]["body"][0]["children"] if e["id"] == "s0.p1")
    paragraph["glyph_map"] = [
        {"start": 0, "end": 3, "run": "pg0.g1", "offset": 0},
        {"start": 3, "end": 6, "run": "pg1.g0", "offset": 0},
    ]
    return json.dumps(root, ensure_ascii=False)


def test_html_same_as_full_decode(client: TestClient, text: str) -> None:
    response = render(client, "canonical", text.encode("utf-8"), 0, "html")
    assert response.content == full_decode_html(text, 0)


@pytest.mark.parametrize("number", [0, 1])
def test_html_same_as_full_decode_when_element_spans_pages(client: TestClient, text: str, number: int) -> None:
    spanning = with_paragraph_across_pages(text)
    response = render(client, "canonical", spanning.encode("utf-8"), number, "html")
    assert response.status_code == 200
    assert response.content == full_decode_html(spanning, number)
    assert b'data-eid="s0.p1"' in response.content


def test_html_absent_page_answers_corrupt(client: TestClient, text: str) -> None:
    response = render(client, "canonical", text.encode("utf-8"), 999, "html")
    assert response.status_code == 422
    assert response.json()["error"] == "CORRUPT"


def test_html_ignores_broken_content_off_the_requested_page(client: TestClient, text: str) -> None:
    """알고 넘어가는 동작 변화: 요청한 쪽에 닿지 않는 내용이 깨져도 그 쪽은 그려진다."""
    root = json.loads(text)
    root["metadata"] = "메타데이터가 아니다"
    root["document"]["body"][0]["children"].append(
        {"kind": "paragraph", "text": "다른 쪽", "anchors": [{"page": 7, "boxes": []}], "모르는 키": 1}
    )
    response = render(client, "canonical", json.dumps(root, ensure_ascii=False).encode("utf-8"), 0, "html")
    assert response.status_code == 200
    assert response.content == full_decode_html(text, 0)


@pytest.mark.parametrize(
    ("break_paragraph", "where"),
    [
        (lambda e: e.update(모르는_키=1), r"^\$\.document\.body\[0\]\.children\[1\]: 모르는 키"),
        (lambda e: e.update(anchors=[{"boxes": []}]), r"^\$: 이 쪽에 닿는 내용"),
    ],
)
def test_html_rejects_broken_element_on_the_requested_page(
    client: TestClient, text: str, break_paragraph: Any, where: str
) -> None:
    root = json.loads(text)
    break_paragraph(root["document"]["body"][0]["children"][1])
    with pytest.raises(CanonicalDecodeError, match=where):
        render(client, "canonical", json.dumps(root, ensure_ascii=False).encode("utf-8"), 0, "html")


def test_html_rejects_broken_page_holding_a_run_of_a_picked_element(client: TestClient, text: str) -> None:
    root = json.loads(with_paragraph_across_pages(text))
    root["pages"][1]["width"] = "수가 아니다"
    with pytest.raises(CanonicalDecodeError, match=r"^\$\.pages\[1\]\.width:"):
        render(client, "canonical", json.dumps(root, ensure_ascii=False).encode("utf-8"), 0, "html")


def _tar_files(content: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:") as archive:
        return [(m.name, archive.extractfile(m).read()) for m in archive.getmembers() if m.isfile()]  # type: ignore[union-attr]
