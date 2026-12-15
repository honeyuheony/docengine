"""REQ-SRV-038: 패키지 tar에 chunks.json·markdown.md 동봉과 청크 옵션 3종(C2-1·C2-2, A1-1~A1-3)."""

from __future__ import annotations

import io
import json
import os
import tarfile
import time
from pathlib import Path
from typing import Any

import pytest
from external_inputs import REPO, corpus_root
from starlette.testclient import TestClient

from docengine import api
from docengine.errors import ErrorCode, ParseError
from docengine.server import ServerConfig, create_app
from docengine.understand.chunks import CHUNK_SCHEMA_VERSION

CORPUS = corpus_root()
HWP_SAMPLE = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
HWP_TABLE_SAMPLE = CORPUS / "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
PDF_SAMPLE = REPO / "data" / "odl-bench" / "pdfs" / "01030000000001.pdf"
DOCX_SAMPLE = REPO / "data" / "docx-sample" / "lo-timing-20261101" / "govuk__november14a.docx"


def _tar_entries(raw: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        return [(m.name, archive.extractfile(m).read()) for m in archive.getmembers()]  # type: ignore[union-attr]


def _wait_job_done(client: TestClient, status_url: str, timeout: float = 60.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot: dict[str, Any] = client.get(status_url).json()
        if snapshot["status"] in ("succeeded", "failed", "cancelled"):
            return snapshot
        time.sleep(0.05)
    raise AssertionError("작업이 제한 시간 안에 끝나지 않았다")


def _enable_test_soffice(monkeypatch: pytest.MonkeyPatch) -> None:
    lo_cmd = os.environ.get("DOCENGINE_TEST_LO_COMMAND")
    if lo_cmd and not os.environ.get("DOCENGINE_SOFFICE_COMMAND"):
        monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", lo_cmd)


@pytest.mark.corpus
@pytest.mark.parametrize(
    ("label", "sample_path"),
    [
        ("hwp", HWP_SAMPLE),
        ("pdf", PDF_SAMPLE),
        ("docx", DOCX_SAMPLE),
    ],
)
def test_req_srv_038_a1_1_package_with_chunks_for_hwp_pdf_docx(
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    sample_path: Path,
) -> None:
    assert sample_path.is_file(), f"{label} 표본 {sample_path}이 없다"
    _enable_test_soffice(monkeypatch)
    raw_doc = sample_path.read_bytes()
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/convert",
            files={"file": (sample_path.name, raw_doc)},
            data={"outputs": "package,chunks"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "application/x-tar"

        opened = api.open_package(resp.content)
        names = [name for name, _ in opened]
        files = dict(opened)
        assert names[0] == "head.json"
        assert "pages/0001.svg" in names
        assert "canonical.json" in names
        assert "chunks.json" in names
        assert "markdown.md" not in names
        assert names[-1] == "complete.json"
        assert (
            names.index("search.json")
            < names.index("canonical.json")
            < names.index("chunks.json")
            < names.index("complete.json")
        )

        chunks_payload = json.loads(files["chunks.json"])
        assert chunks_payload["schema_version"] == CHUNK_SCHEMA_VERSION
        assert isinstance(chunks_payload["chunks"], list) and len(chunks_payload["chunks"]) > 0
        expected_bytes = json.dumps(chunks_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        assert files["chunks.json"] == expected_bytes

        submitted = client.post(
            "/v1/jobs",
            files={"file": (sample_path.name, raw_doc)},
            data={"outputs": "package,chunks"},
        )
        assert submitted.status_code == 202, submitted.text
        urls = submitted.json()
        assert _wait_job_done(client, urls["status_url"])["status"] == "succeeded"
        job_resp = client.get(urls["result_url"])
        assert job_resp.status_code == 200
        assert job_resp.headers["content-type"] == "application/x-tar"
        job_opened = api.open_package(job_resp.content)
        assert [name for name, _ in job_opened] == names
        assert dict(job_opened)["chunks.json"] == files["chunks.json"]


@pytest.mark.corpus
def test_req_srv_038_a1_2_chunks_and_markdown_match_standalone_and_keep_tail_order() -> None:
    assert HWP_TABLE_SAMPLE.is_file(), f"HWP 표본 {HWP_TABLE_SAMPLE}이 없다"
    raw_doc = HWP_TABLE_SAMPLE.read_bytes()
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        standalone_chunks = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={
                "outputs": "chunks",
                "chunk_ceiling": "240",
                "chunk_context_header": "false",
                "chunk_table_format": "key_value",
            },
        )
        assert standalone_chunks.status_code == 200, standalone_chunks.text
        standalone_md = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "markdown"},
        )
        assert standalone_md.status_code == 200, standalone_md.text

        bundled = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={
                "outputs": "package,chunks,markdown",
                "chunk_ceiling": "240",
                "chunk_context_header": "false",
                "chunk_table_format": "key_value",
            },
        )
        assert bundled.status_code == 200, bundled.text
        assert bundled.headers["content-type"] == "application/x-tar"
        opened = api.open_package(bundled.content)
        names = [name for name, _ in opened]
        files = dict(opened)
        assert names[-5:] == ["search.json", "canonical.json", "chunks.json", "markdown.md", "complete.json"]
        assert json.loads(files["chunks.json"])["chunks"] == standalone_chunks.json()
        assert files["markdown.md"] == standalone_md.content

        md_only_pkg = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "package,markdown"},
        )
        assert md_only_pkg.status_code == 200, md_only_pkg.text
        md_names = [name for name, _ in api.open_package(md_only_pkg.content)]
        assert md_names[-4:] == ["search.json", "canonical.json", "markdown.md", "complete.json"]
        assert "chunks.json" not in md_names


@pytest.mark.corpus
def test_req_srv_038_chunk_options_change_output_validate_when_requested_and_ignore_otherwise() -> None:
    assert HWP_TABLE_SAMPLE.is_file(), f"HWP 표본 {HWP_TABLE_SAMPLE}이 없다"
    raw_doc = HWP_TABLE_SAMPLE.read_bytes()
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        default_chunks = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "chunks"},
        )
        assert default_chunks.status_code == 200
        small_chunks = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "chunks", "chunk_ceiling": "80"},
        )
        assert small_chunks.status_code == 200
        assert len(small_chunks.json()) > len(default_chunks.json())

        max_ceiling = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "chunks", "chunk_ceiling": "10000"},
        )
        assert max_ceiling.status_code == 200

        no_header = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "chunks", "chunk_context_header": "0"},
        )
        assert no_header.status_code == 200
        assert no_header.json() != default_chunks.json()

        kv_table = client.post(
            "/v1/convert",
            files={"file": (HWP_TABLE_SAMPLE.name, raw_doc)},
            data={"outputs": "chunks", "chunk_table_format": "key_value"},
        )
        assert kv_table.status_code == 200
        assert kv_table.json() != default_chunks.json()

        # outputs에 chunks가 없으면 잘못된 청크 옵션도 무시한다(C2-2).
        for endpoint in ("/v1/convert", "/v1/jobs"):
            ignored = client.post(
                endpoint,
                files={"file": ("note.txt", b"hello\n")},
                data={
                    "outputs": "package,markdown",
                    "chunk_ceiling": "not-an-int",
                    "chunk_context_header": "maybe",
                    "chunk_table_format": "xml",
                },
            )
            assert ignored.status_code == (200 if endpoint == "/v1/convert" else 202), ignored.text

        # outputs에 chunks가 있으면 범위 밖·형식 오류는 400 BAD_REQUEST(C0-3·C2-2).
        invalid_cases = [
            ("chunk_ceiling", "79"),
            ("chunk_ceiling", "10001"),
            ("chunk_ceiling", "abc"),
            ("chunk_ceiling", "1200.5"),
            ("chunk_ceiling", ""),
            ("chunk_context_header", "maybe"),
            ("chunk_context_header", "True"),
            ("chunk_table_format", "html"),
            ("chunk_table_format", ""),
        ]
        for endpoint in ("/v1/convert", "/v1/jobs"):
            for outputs_val in ("chunks", "package,chunks"):
                for field, value in invalid_cases:
                    bad = client.post(
                        endpoint,
                        files={"file": ("note.txt", b"hello\n")},
                        data={"outputs": outputs_val, field: value},
                    )
                    assert bad.status_code == 400, (endpoint, outputs_val, field, value, bad.status_code, bad.text)
                    body = bad.json()
                    assert body["error"] == "BAD_REQUEST"
                    assert field in body["message"]


@pytest.mark.corpus
def test_req_srv_038_a1_3_key_encrypts_chunks_and_markdown_and_open_package_decrypts() -> None:
    assert HWP_SAMPLE.is_file(), f"HWP 표본 {HWP_SAMPLE}이 없다"
    raw_doc = HWP_SAMPLE.read_bytes()
    key = bytes(range(32))
    wrong_key = bytes(32)
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        plain_resp = client.post(
            "/v1/convert",
            files={"file": (HWP_SAMPLE.name, raw_doc)},
            data={"outputs": "package,chunks,markdown"},
        )
        assert plain_resp.status_code == 200, plain_resp.text
        plain_files = dict(api.open_package(plain_resp.content))

        enc_resp = client.post(
            "/v1/convert",
            files={"file": (HWP_SAMPLE.name, raw_doc)},
            data={"outputs": "package,chunks,markdown", "key": key.hex()},
        )
        assert enc_resp.status_code == 200, enc_resp.text
        raw_tar = dict(_tar_entries(enc_resp.content))
        assert raw_tar["chunks.json"] != plain_files["chunks.json"]
        assert raw_tar["markdown.md"] != plain_files["markdown.md"]
        assert b"schema_version" not in raw_tar["chunks.json"]

        opened = dict(api.open_package(enc_resp.content, key=key))
        assert opened["chunks.json"] == plain_files["chunks.json"]
        assert opened["markdown.md"] == plain_files["markdown.md"]

        with pytest.raises(ParseError) as caught:
            api.open_package(enc_resp.content, key=wrong_key)
        assert caught.value.code is ErrorCode.PACKAGE_CORRUPT

        job_submit = client.post(
            "/v1/jobs",
            files={"file": (HWP_SAMPLE.name, raw_doc)},
            data={"outputs": "package,chunks,markdown", "key": key.hex()},
        )
        assert job_submit.status_code == 202
        urls = job_submit.json()
        assert _wait_job_done(client, urls["status_url"])["status"] == "succeeded"
        job_tar = client.get(urls["result_url"]).content
        job_raw = dict(_tar_entries(job_tar))
        assert job_raw["chunks.json"] != plain_files["chunks.json"]
        assert job_raw["markdown.md"] != plain_files["markdown.md"]
        job_opened = dict(api.open_package(job_tar, key=key))
        assert job_opened["chunks.json"] == plain_files["chunks.json"]
        assert job_opened["markdown.md"] == plain_files["markdown.md"]


def test_req_srv_038_retained_result_serves_different_chunk_options_without_splitting_result_key() -> None:
    text = ("첫째 문장입니다. " * 20 + "\n\n" + "둘째 문장입니다. " * 20 + "\n").encode("utf-8")
    app = create_app(ServerConfig(max_active=1, retention_seconds=60.0, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        r_small = client.post(
            "/v1/convert",
            files={"file": ("doc.txt", text)},
            data={"outputs": "package,chunks", "chunk_ceiling": "80"},
        )
        assert r_small.status_code == 200, r_small.text
        r_large = client.post(
            "/v1/convert",
            files={"file": ("doc.txt", text)},
            data={"outputs": "package,chunks", "chunk_ceiling": "1200"},
        )
        assert r_large.status_code == 200, r_large.text

        assert app.state.retained.size() == 1
        c_small = json.loads(dict(api.open_package(r_small.content))["chunks.json"])["chunks"]
        c_large = json.loads(dict(api.open_package(r_large.content))["chunks.json"])["chunks"]
        assert len(c_small) > len(c_large)


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize("bad_value", ["\u0661\u0662\u0660\u0660", "\uff11\uff12\uff10\uff10", "+300", "-100"])
def test_req_srv_038_chunk_ceiling_rejects_non_ascii_digits_and_signed_integers(endpoint: str, bad_value: str) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app)
    resp = client.post(
        endpoint,
        files={"file": ("note.txt", b"hello\n")},
        data={"outputs": "chunks", "chunk_ceiling": bad_value},
    )
    assert resp.status_code == 400, (endpoint, bad_value, resp.status_code, resp.text)
    body = resp.json()
    assert body["error"] == "BAD_REQUEST"
    assert "chunk_ceiling" in body["message"]


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
def test_req_srv_038_chunk_ceiling_accepts_ascii_leading_zero_like_existing_int_form_values(endpoint: str) -> None:
    text = ("첫째 문장입니다. " * 25 + "\n\n" + "둘째 문장입니다. " * 25 + "\n").encode("utf-8")
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        padded = client.post(
            endpoint,
            files={"file": ("doc.txt", text)},
            data={"outputs": "chunks", "chunk_ceiling": "0300"},
        )
        assert padded.status_code == (200 if endpoint == "/v1/convert" else 202), padded.text
        if endpoint == "/v1/convert":
            plain = client.post(
                endpoint,
                files={"file": ("doc.txt", text)},
                data={"outputs": "chunks", "chunk_ceiling": "300"},
            )
            assert plain.status_code == 200
            assert padded.json() == plain.json()


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize("huge_value", ["0" * 5000 + "300", "1" * 5000])
def test_req_srv_038_chunk_ceiling_rejects_huge_digit_strings_with_400(endpoint: str, huge_value: str) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post(
        endpoint,
        files={"file": ("note.txt", b"hello\n")},
        data={"outputs": "chunks", "chunk_ceiling": huge_value},
    )
    assert resp.status_code == 400, (endpoint, len(huge_value), resp.status_code, resp.text)
    body = resp.json()
    assert body["error"] == "BAD_REQUEST"
    assert "chunk_ceiling" in body["message"]
