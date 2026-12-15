"""REQ-SRV-039: 항목별 gzip(package_encoding), 바이트 색인(include_index), open_package 해제·검증(C2-3·C2-5·C2-6, A2-1·A2-2)."""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import io
import json
import re
import tarfile
import time
import urllib.request
from typing import Any

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from external_inputs import corpus_root
from starlette.testclient import TestClient
from test_req_eng_001_engine_interface import PDF_BYTES, blank_page, canonical_of
from test_req_srv_023_streaming import WAIT_SECONDS, LiveServer, ScriptedRun, scripted

import docengine.server
from docengine import api
from docengine.bench.perf import _multipart
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode, Image
from docengine.package import NONCE_BYTES, decrypt_package, read_package, write_tar
from docengine.server import ServerConfig, create_app

CORPUS = corpus_root()
PICTURE_HWP = CORPUS / "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
MULTI_PAGE_HWP = CORPUS / "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
HREF_PATTERN = re.compile(r'href="\.\./(images/[^"]+)"')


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


def _decrypt_one(name: str, sealed: bytes, key: bytes) -> bytes:
    cipher = AESGCM(key)
    return cipher.decrypt(sealed[:NONCE_BYTES], sealed[NONCE_BYTES:], name.encode("utf-8"))


def _svg_image_refs(svg_bytes: bytes) -> list[str]:
    return list(dict.fromkeys(HREF_PATTERN.findall(svg_bytes.decode("utf-8"))))


def _retar_with_complete_mutator(
    tar_bytes: bytes,
    mutate_complete: Any,
    key: bytes | None = None,
) -> bytes:
    raw_entries = _tar_entries(tar_bytes)
    out_entries: list[tuple[str, bytes]] = []
    for name, payload in raw_entries:
        if name == "complete.json":
            plain = _decrypt_one(name, payload, key) if key is not None else payload
            obj = json.loads(plain)
            mutate_complete(obj)
            new_plain = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            if key is not None:
                from docengine.package import file_sealer

                payload = file_sealer(key)(name, new_plain)
            else:
                payload = new_plain
        out_entries.append((name, payload))
    buf = io.BytesIO()
    write_tar(out_entries, buf)
    return buf.getvalue()


@pytest.mark.corpus
def test_req_srv_039_head_package_encoding_and_per_entry_gzip_rules() -> None:
    assert PICTURE_HWP.is_file(), f"HWP 표본 {PICTURE_HWP}이 없다"
    raw_doc = PICTURE_HWP.read_bytes()
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        default_resp = client.post(
            "/v1/convert",
            files={"file": (PICTURE_HWP.name, raw_doc)},
            data={"outputs": "package,chunks,markdown"},
        )
        assert default_resp.status_code == 200, default_resp.text
        default_raw = dict(_tar_entries(default_resp.content))
        default_head = json.loads(default_raw["head.json"])
        assert default_head.get("package_encoding") == "identity"
        default_complete = json.loads(default_raw["complete.json"])
        assert "entries" not in default_complete
        assert "page_images" not in default_complete

        gz_resp = client.post(
            "/v1/convert",
            files={"file": (PICTURE_HWP.name, raw_doc)},
            data={"outputs": "package,chunks,markdown", "package_encoding": "gzip"},
        )
        assert gz_resp.status_code == 200, gz_resp.text
        gz_raw = dict(_tar_entries(gz_resp.content))
        gz_head = json.loads(gz_raw["head.json"])
        assert gz_head.get("package_encoding") == "gzip"
        # head.json·complete.json·images/*는 압축하지 않는다(C2-3).
        assert gz_raw["head.json"][:2] != b"\x1f\x8b"
        assert gz_raw["complete.json"][:2] != b"\x1f\x8b"
        image_names = [name for name in gz_raw if name.startswith("images/")]
        assert image_names
        for image_name in image_names:
            assert gz_raw[image_name] == default_raw[image_name]

        # 나머지 항목은 gzip.compress(raw, compresslevel=6, mtime=0)과 바이트가 같다.
        for name, payload in gz_raw.items():
            if name in ("head.json", "complete.json") or name.startswith("images/"):
                continue
            assert payload[:2] == b"\x1f\x8b", name
            assert payload == gzip.compress(default_raw[name], compresslevel=6, mtime=0), name

        opened = dict(api.open_package(gz_resp.content))
        for name, value in opened.items():
            if name in ("head.json", "complete.json"):
                continue
            assert value == default_raw[name], name


@pytest.mark.corpus
def test_req_srv_039_a2_1_indexed_gzip_encrypted_tar_slices_match_files_sha256() -> None:
    assert PICTURE_HWP.is_file(), f"HWP 표본 {PICTURE_HWP}이 없다"
    raw_doc = PICTURE_HWP.read_bytes()
    key = bytes(range(32))
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/convert",
            files={"file": (PICTURE_HWP.name, raw_doc)},
            data={
                "outputs": "package,chunks,markdown",
                "include_index": "true",
                "package_encoding": "gzip",
                "key": key.hex(),
            },
        )
        assert resp.status_code == 200, resp.text
        tar_bytes = resp.content
        raw_tar_entries = _tar_entries(tar_bytes)
        assert raw_tar_entries[-1][0] == "complete.json"
        complete_plain = _decrypt_one("complete.json", raw_tar_entries[-1][1], key)
        complete = json.loads(complete_plain)

        assert "entries" in complete, "include_index=true인데 complete.json에 entries가 없다"
        assert "page_images" in complete, "include_index=true인데 complete.json에 page_images가 없다"
        entries = complete["entries"]
        assert "complete.json" not in entries
        assert set(entries) == set(complete["files"])

        for name, meta in entries.items():
            sliced = tar_bytes[meta["offset"] : meta["offset"] + meta["size"]]
            assert meta["encrypted"] is True
            decrypted = _decrypt_one(name, sliced, key)
            expected_encoding = "identity" if name == "head.json" or name.startswith("images/") else "gzip"
            assert meta["encoding"] == expected_encoding, (name, meta)
            restored = gzip.decompress(decrypted) if meta["encoding"] == "gzip" else decrypted
            assert len(restored) == meta["raw_size"]
            assert hashlib.sha256(restored).hexdigest() == complete["files"][name], name

        opened = dict(api.open_package(tar_bytes, key=key))
        assert json.loads(opened["head.json"])["package_encoding"] == "gzip"
        assert "chunks.json" in opened and "markdown.md" in opened


@pytest.mark.corpus
def test_req_srv_039_a2_2_page_images_matches_svg_hrefs_including_reused_and_empty_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert PICTURE_HWP.is_file(), f"HWP 표본 {PICTURE_HWP}이 없다"
    raw_doc = PICTURE_HWP.read_bytes()
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/convert",
            files={"file": (PICTURE_HWP.name, raw_doc)},
            data={"outputs": "package", "include_index": "true"},
        )
        assert resp.status_code == 200, resp.text
        opened = dict(api.open_package(resp.content))
        complete = json.loads(opened["complete.json"])
        assert "page_images" in complete
        expected_p1 = _svg_image_refs(opened["pages/0001.svg"])
        assert len(expected_p1) >= 1
        assert complete["page_images"]["1"] == expected_p1

        # 쪽이 없는 문서(flow.html)는 page_images가 빈 사전이고 flow.html도 gzip 대상이다.
        flow_resp = client.post(
            "/v1/convert",
            files={"file": ("plain.txt", b"hello flow\n")},
            data={"outputs": "package", "include_index": "true", "package_encoding": "gzip"},
        )
        assert flow_resp.status_code == 200
        flow_raw = dict(_tar_entries(flow_resp.content))
        assert flow_raw["flow.html"][:2] == b"\x1f\x8b"
        flow_opened = dict(api.open_package(flow_resp.content))
        flow_complete = json.loads(flow_opened["complete.json"])
        assert flow_complete["page_images"] == {}
        assert flow_complete["entries"]["flow.html"]["encoding"] == "gzip"

    # 1쪽: A·B·A(중복), 2쪽: 그림 없음([]), 3쪽: 1쪽에서 이미 담은 A 재참조.
    img_a = b"\x89PNG\r\n\x1a\nA"
    img_b = b"\xff\xd8\xffB"
    ref_a = hashlib.sha256(img_a).hexdigest()
    ref_b = hashlib.sha256(img_b).hexdigest()
    p1 = dataclasses.replace(
        blank_page(1),
        items=(
            Image("s0/p0", (0.0, 0.0, 10.0, 10.0), ref_a, "image/png"),
            Image("s0/p0", (10.0, 0.0, 20.0, 10.0), ref_b, "image/jpeg"),
            Image("s0/p0", (20.0, 0.0, 30.0, 10.0), ref_a, "image/png"),
        ),
    )
    p2 = blank_page(2)
    p3 = dataclasses.replace(blank_page(3), items=(Image("s0/p0", (0.0, 0.0, 10.0, 10.0), ref_a, "image/png"),))

    class _MultiImageRun:
        def __init__(self) -> None:
            self.pages = (p1, p2, p3)
            self.images = {ref_a: (img_a, "image/png"), ref_b: (img_b, "image/jpeg")}

        def __iter__(self) -> Any:
            return iter(self.pages)

        def result(self) -> Any:
            return canonical_of("multi", FormatCode.PDF, self.pages)

        def kill(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(docengine.server, "run", lambda *_a, **_kw: _MultiImageRun())
    with TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))) as client:
        multi_resp = client.post(
            "/v1/convert",
            files={"file": ("m.pdf", PDF_BYTES)},
            data={"outputs": "package", "include_index": "true"},
        )
        assert multi_resp.status_code == 200
        multi_opened = dict(api.open_package(multi_resp.content))
        multi_complete = json.loads(multi_opened["complete.json"])
        assert multi_complete["page_images"] == {
            "1": [f"images/{ref_a}.png", f"images/{ref_b}.jpg"],
            "2": [],
            "3": [f"images/{ref_a}.png"],
        }
        for num in (1, 2, 3):
            assert multi_complete["page_images"][str(num)] == _svg_image_refs(multi_opened[f"pages/{num:04d}.svg"])


@pytest.mark.corpus
def test_req_srv_039_streaming_convert_and_jobs_produce_identical_tar_bytes() -> None:
    assert MULTI_PAGE_HWP.is_file(), f"HWP 표본 {MULTI_PAGE_HWP}이 없다"
    raw_doc = MULTI_PAGE_HWP.read_bytes()

    for fields in (
        {"outputs": "package"},
        {
            "outputs": "package,chunks,markdown",
            "package_encoding": "gzip",
            "include_index": "true",
            "chunk_ceiling": "300",
        },
    ):
        app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
        with TestClient(app) as client:
            conv = client.post("/v1/convert", files={"file": (MULTI_PAGE_HWP.name, raw_doc)}, data=fields)
            assert conv.status_code == 200, conv.text

            submitted = client.post("/v1/jobs", files={"file": (MULTI_PAGE_HWP.name, raw_doc)}, data=fields)
            assert submitted.status_code == 202, submitted.text
            urls = submitted.json()
            assert _wait_job_done(client, urls["status_url"])["status"] == "succeeded"
            job_resp = client.get(urls["result_url"])
            assert job_resp.status_code == 200
            assert conv.content == job_resp.content

        retained_app = create_app(ServerConfig(max_active=1, retention_seconds=60.0, ready_interval_seconds=3600.0))
        with TestClient(retained_app) as client:
            first = client.post("/v1/convert", files={"file": (MULTI_PAGE_HWP.name, raw_doc)}, data=fields)
            second = client.post("/v1/convert", files={"file": (MULTI_PAGE_HWP.name, raw_doc)}, data=fields)
            assert first.status_code == 200 and second.status_code == 200
            assert first.content == second.content == conv.content


def test_req_srv_039_mid_stream_error_json_is_not_gzipped_and_still_encrypts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = bytes(range(32))
    for maybe_key in (None, key):
        engine = ScriptedRun(failure=ParseError(ErrorCode.LIMIT_EXCEEDED, "상한 초과"))
        engine.release.set()
        scripted(monkeypatch, engine)
        fields = {"outputs": "package", "package_encoding": "gzip", "include_index": "true"}
        if maybe_key is not None:
            fields["key"] = maybe_key.hex()
        with LiveServer(ServerConfig()) as server:
            body, content_type = _multipart(fields, {"file": ("a.pdf", PDF_BYTES)})
            req = urllib.request.Request(f"{server.base}/v1/convert", data=body, headers={"Content-Type": content_type})
            with urllib.request.urlopen(req, timeout=WAIT_SECONDS) as resp:
                raw_tar = resp.read()
        entries = _tar_entries(raw_tar)
        assert [name for name, _ in entries] == ["head.json", "pages/0001.svg", "error.json"]
        if maybe_key is not None:
            entries = decrypt_package(entries, maybe_key)
        by_name = dict(entries)
        assert json.loads(by_name["head.json"])["package_encoding"] == "gzip"
        assert by_name["pages/0001.svg"][:2] == b"\x1f\x8b"
        assert gzip.decompress(by_name["pages/0001.svg"]).startswith(b"<svg")
        assert by_name["error.json"][:2] != b"\x1f\x8b"
        assert json.loads(by_name["error.json"]) == {"error": "LIMIT_EXCEEDED", "message": "상한 초과"}


def test_req_srv_039_open_package_rejects_tampered_index_gzip_or_key() -> None:
    key = bytes(range(32))
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        plain_gz = client.post(
            "/v1/convert",
            files={"file": ("note.txt", b"index integrity check\n")},
            data={"outputs": "package", "package_encoding": "gzip", "include_index": "true"},
        ).content
        enc_gz = client.post(
            "/v1/convert",
            files={"file": ("note.txt", b"index integrity check\n")},
            data={"outputs": "package", "package_encoding": "gzip", "include_index": "true", "key": key.hex()},
        ).content

    assert dict(read_package(plain_gz))["flow.html"] == dict(api.open_package(enc_gz, key=key))["flow.html"]

    mutations = [
        lambda c: c["entries"]["flow.html"].__setitem__("offset", c["entries"]["flow.html"]["offset"] + 1),
        lambda c: c["entries"]["flow.html"].__setitem__("size", c["entries"]["flow.html"]["size"] - 1),
        lambda c: c["entries"]["flow.html"].__setitem__("raw_size", c["entries"]["flow.html"]["raw_size"] + 1),
        lambda c: c["entries"]["flow.html"].__setitem__("encoding", "identity"),
        lambda c: c["entries"]["flow.html"].__setitem__("encrypted", not c["entries"]["flow.html"]["encrypted"]),
        lambda c: c["entries"].pop("flow.html"),
        lambda c: c["entries"].__setitem__("complete.json", dict(c["entries"]["head.json"])),
    ]
    for mutate in mutations:
        bad_plain = _retar_with_complete_mutator(plain_gz, mutate)
        with pytest.raises(ParseError) as caught:
            api.open_package(bad_plain)
        assert caught.value.code is ErrorCode.PACKAGE_CORRUPT

        bad_enc = _retar_with_complete_mutator(enc_gz, mutate, key=key)
        with pytest.raises(ParseError) as caught_enc:
            api.open_package(bad_enc, key=key)
        assert caught_enc.value.code is ErrorCode.PACKAGE_CORRUPT

    # 손상된 gzip 바이트는 PACKAGE_CORRUPT.
    corrupt_gz_entries = [(n, b"not-gzip" if n == "flow.html" else d) for n, d in _tar_entries(plain_gz)]
    buf = io.BytesIO()
    write_tar(corrupt_gz_entries, buf)
    with pytest.raises(ParseError) as caught_gz:
        api.open_package(buf.getvalue())
    assert caught_gz.value.code is ErrorCode.PACKAGE_CORRUPT

    # 알 수 없는 package_encoding은 PACKAGE_CORRUPT.
    bad_enc_head_entries = []
    for name, payload in _tar_entries(plain_gz):
        if name == "head.json":
            head = json.loads(payload)
            head["package_encoding"] = "zstd"
            payload = json.dumps(head, sort_keys=True, separators=(",", ":")).encode("utf-8")
        bad_enc_head_entries.append((name, payload))
    buf2 = io.BytesIO()
    write_tar(bad_enc_head_entries, buf2)
    with pytest.raises(ParseError) as caught_enc_head:
        api.open_package(buf2.getvalue())
    assert caught_enc_head.value.code is ErrorCode.PACKAGE_CORRUPT


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("package_encoding", "deflate"),
        ("package_encoding", "GZIP"),
        ("package_encoding", ""),
        ("include_index", "maybe"),
        ("include_index", "yes"),
        ("include_index", "True"),
        ("include_index", ""),
    ],
)
def test_req_srv_039_invalid_package_encoding_or_include_index_returns_400(
    endpoint: str, field: str, value: str
) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app)
    resp = client.post(
        endpoint,
        files={"file": ("note.txt", b"hello\n")},
        data={"outputs": "package", field: value},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"] == "BAD_REQUEST"
    assert field in body["message"]


@pytest.mark.parametrize(
    "case",
    [
        "complete_not_json",
        "complete_missing_files",
        "duplicate_member_name",
        "head_not_json",
        "not_tar_plain",
        "not_tar_with_key",
    ],
)
def test_req_srv_039_read_package_and_open_package_reject_corrupt_inputs_as_package_corrupt(case: str) -> None:
    def _tar_from(entries: list[tuple[str, bytes]]) -> bytes:
        buf = io.BytesIO()
        write_tar(entries, buf)
        return buf.getvalue()

    head_ok = json.dumps({"package_encoding": "identity"}).encode("utf-8")
    flow_ok = b"<html>ok</html>"

    if case == "complete_not_json":
        payload = _tar_from([("head.json", head_ok), ("flow.html", flow_ok), ("complete.json", b"{broken-json")])
    elif case == "complete_missing_files":
        payload = _tar_from([("head.json", head_ok), ("flow.html", flow_ok), ("complete.json", b'{"page_count":0}')])
    elif case == "duplicate_member_name":
        digests = {
            "head.json": hashlib.sha256(head_ok).hexdigest(),
            "flow.html": hashlib.sha256(flow_ok).hexdigest(),
        }
        complete = json.dumps({"page_count": 0, "files": digests}).encode("utf-8")
        payload = _tar_from(
            [("head.json", head_ok), ("flow.html", b"first"), ("flow.html", flow_ok), ("complete.json", complete)]
        )
    elif case == "head_not_json":
        bad_head = b"{not-json"
        digests = {
            "head.json": hashlib.sha256(bad_head).hexdigest(),
            "flow.html": hashlib.sha256(flow_ok).hexdigest(),
        }
        complete = json.dumps({"page_count": 0, "files": digests}).encode("utf-8")
        payload = _tar_from([("head.json", bad_head), ("flow.html", flow_ok), ("complete.json", complete)])
    else:
        payload = b"definitely not a tar archive"

    if case == "not_tar_with_key":
        key = bytes(range(32))
        for reader_with_key in (lambda raw: api.open_package(raw, key=key), lambda raw: read_package(raw, key=key)):
            with pytest.raises(ParseError) as caught_key:
                reader_with_key(payload)
            assert caught_key.value.code is ErrorCode.PACKAGE_CORRUPT
        return

    for reader in (read_package, api.open_package):
        with pytest.raises(ParseError) as caught:
            reader(payload)
        assert caught.value.code is ErrorCode.PACKAGE_CORRUPT


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize("outputs_val", ["chunks", "markdown", "canonical"])
def test_req_srv_039_package_encoding_and_include_index_ignored_without_package(
    endpoint: str, outputs_val: str
) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            endpoint,
            files={"file": ("note.txt", b"hello\n")},
            data={
                "outputs": outputs_val,
                "package_encoding": "deflate",
                "include_index": "maybe",
            },
        )
        assert resp.status_code == (200 if endpoint == "/v1/convert" else 202), resp.text
