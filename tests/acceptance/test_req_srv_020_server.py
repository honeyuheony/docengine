"""REQ-SRV-020~030, REQ-API-040·043: 저장하지 않는 변환 서버."""

import hashlib
import hmac
import io
import json
import os
import tarfile
import tempfile
import threading
import time
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from starlette.testclient import TestClient

from docengine.model import Canonical, from_json
from docengine.server import Gate, InFlight, ServerConfig, create_app
from docengine.understand.markdown import to_markdown

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
REPO = Path(__file__).resolve().parents[2]


@cache
def hwp_bytes() -> bytes:
    path = CORPUS / TEXT
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path.read_bytes()


def client(**config: Any) -> TestClient:
    return TestClient(create_app(ServerConfig(**config)))


def convert(test_client: TestClient, outputs: str = "package", **fields: str) -> Any:
    return test_client.post("/v1/convert", files={"file": ("a.hwp", hwp_bytes())}, data={"outputs": outputs, **fields})


def tar_names(body: bytes) -> list[str]:
    with tarfile.open(fileobj=io.BytesIO(body)) as archive:
        return archive.getnames()


def test_req_srv_020_conversion_leaves_no_file_in_temp_or_memory_fs(tmp_path: Path, monkeypatch: Any) -> None:
    spool = tmp_path / "tmp"
    spool.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spool))
    shm_before = set(os.listdir("/dev/shm"))
    test_client = client()
    assert convert(test_client).status_code == 200
    assert test_client.post("/v1/convert", files={"file": ("bad.hwp", b"\xd0\xcf\x11\xe0broken")}).status_code >= 400
    assert list(spool.iterdir()) == []
    # /dev/shm는 기계 전체를 함께 쓴다. sem.mp-*는 multiprocessing 세마포어 이름이며 어느 프로세스의 것인지는 확인하지 못함.
    left_in_shm = {name for name in set(os.listdir("/dev/shm")) - shm_before if not name.startswith("sem.mp-")}
    assert left_in_shm == set()


def test_req_srv_021_response_does_not_carry_source_bytes() -> None:
    body = convert(client(), "package").content
    source = hwp_bytes()
    for start in range(1024, len(source) - 64, len(source) // 8):
        assert source[start : start + 64] not in body


def test_req_srv_022_one_request_returns_package_with_canonical() -> None:
    response = convert(client(), "package,canonical")
    assert response.status_code == 200 and response.headers["content-type"] == "application/x-tar"
    names = tar_names(response.content)
    assert {"head.json", "pages/0001.svg", "canonical.json", "complete.json"} <= set(names)


def test_req_srv_022_canonical_alone_is_json() -> None:
    response = convert(client(), "canonical")
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["metadata"]["format"] == "hwp5"


def test_req_srv_022_package_with_understanding_output_is_missing_component() -> None:
    response = convert(client(), "package,markdown")
    assert (response.status_code, response.json()["error"]) == (501, "MISSING_COMPONENT")


def convert_json(test_client: TestClient) -> Canonical:
    return from_json(convert(test_client, "canonical").text)


def test_req_srv_022_markdown_output_is_the_public_function_result() -> None:
    response = convert(client(), "markdown")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.text == to_markdown(convert_json(client()))


def test_req_srv_022_chunks_output_is_a_json_array_of_chunks() -> None:
    response = convert(client(), "chunks")
    assert response.status_code == 200
    assert response.json()[0]["chunk_id"]


def test_req_srv_022_several_outputs_come_from_one_conversion_keyed_by_name() -> None:
    response = convert(client(), "canonical,markdown,chunks")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"canonical", "markdown", "chunks"}
    assert body["canonical"]["metadata"]["format"] == "hwp5"


def test_req_srv_023_stream_sends_head_first_and_complete_last() -> None:
    names = tar_names(convert(client()).content)
    assert names[0] == "head.json" and names[1] == "pages/0001.svg" and names[-1] == "complete.json"


def test_req_srv_006_server_encrypts_with_caller_key() -> None:
    key = bytes(range(32))
    response = convert(client(), "package", key=key.hex())
    from docengine.package import decrypt_package, verify_package

    with tarfile.open(fileobj=io.BytesIO(response.content)) as archive:
        sealed = [(m.name, archive.extractfile(m).read()) for m in archive.getmembers()]  # type: ignore[union-attr]
    verify_package(decrypt_package(sealed, key))


def test_req_srv_024_full_queue_answers_503_with_retry_after() -> None:
    app = create_app(ServerConfig(max_active=1, max_waiting=0, retry_after_seconds=7))
    gate: Gate = app.state.gate
    with gate.slot():
        response = TestClient(app).post("/v1/convert", files={"file": ("a.hwp", hwp_bytes())})
    assert (response.status_code, response.headers["retry-after"], response.json()["error"]) == (503, "7", "BUSY")


def test_req_srv_025_same_source_and_options_in_flight_converts_once() -> None:
    calls = 0
    release = threading.Event()

    def slow() -> str:
        nonlocal calls
        calls += 1
        release.wait(5)
        return "result"

    shared = InFlight()
    results: list[str] = []
    threads = [threading.Thread(target=lambda: results.append(shared.run("k", slow))) for _ in range(3)]
    for thread in threads:
        thread.start()
    time.sleep(0.2)
    release.set()
    for thread in threads:
        thread.join()
    assert (calls, results) == (1, ["result"] * 3)
    assert shared.pending() == 0


def test_req_srv_026_retention_is_off_by_default_and_memory_only_when_on() -> None:
    plain = create_app(ServerConfig())
    TestClient(plain).post("/v1/convert", files={"file": ("a.hwp", hwp_bytes())})
    assert plain.state.retained.size() == 0
    kept = create_app(ServerConfig(retention_seconds=60))
    TestClient(kept).post("/v1/convert", files={"file": ("a.hwp", hwp_bytes())})
    assert kept.state.retained.size() == 1


def test_req_srv_027_health_reports_versions_formats_and_backends() -> None:
    health = client().get("/v1/health").json()
    assert "hwp5" in health["formats"]
    assert health["schema_version"] == "1.0" and health["engine_version"]
    assert set(health) >= {"engines", "layout_backend", "vlm"}


def test_req_srv_027_metrics_are_prometheus_text() -> None:
    test_client = client()
    convert(test_client)
    text = test_client.get("/metrics").text
    assert "docengine_queue_length 0" in text
    assert 'docengine_requests_total{format="hwp5"} 1' in text
    assert "docengine_failures_total 0" in text


def test_req_srv_028_two_servers_give_the_same_answer() -> None:
    first = tar_names(convert(client()).content)
    assert first == tar_names(convert(client()).content)


def test_req_srv_029_too_large_request_is_413() -> None:
    response = client(max_request_bytes=1000).post("/v1/convert", files={"file": ("a.hwp", hwp_bytes())})
    assert (response.status_code, response.json()["error"]) == (413, "TOO_LARGE")


def test_req_srv_029_hmac_signed_requests_only_when_secret_is_set() -> None:
    secret = b"shared-secret"
    test_client = client(hmac_secret=secret)
    request = test_client.build_request("POST", "/v1/convert", files={"file": ("a.hwp", hwp_bytes())})
    body = request.read()
    unsigned = test_client.send(request)
    assert unsigned.status_code == 401
    signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
    signed = test_client.post(
        "/v1/convert", content=body, headers={**dict(request.headers), "x-docengine-signature": signature}
    )
    assert signed.status_code == 200


def test_req_srv_030_render_page_with_watermark_from_package() -> None:
    test_client = client()
    package = convert(test_client, "package").content
    response = test_client.post(
        "/v1/render",
        files={"package": ("p.tar", package)},
        data={"page": "1", "format": "svg", "watermark": "열람자 A"},
    )
    assert response.status_code == 200 and response.headers["content-type"].startswith("image/svg+xml")
    assert "열람자 A" in response.text and response.text.startswith("<svg")


def test_req_srv_030_locate_from_canonical() -> None:
    test_client = client()
    canonical = convert(test_client, "canonical").content
    found = test_client.post(
        "/v1/locate",
        files={"canonical": ("c.json", canonical)},
        data={"query": json.dumps({"op": "find_text", "phrase": "연금"})},
    ).json()
    assert found["results"] and all(len(item) == 3 for item in found["results"])


def test_req_api_040_server_has_the_five_endpoints() -> None:
    app = create_app(ServerConfig())
    paths = {route.path for route in app.routes}  # type: ignore[attr-defined]
    assert paths >= {"/v1/convert", "/v1/render", "/v1/locate", "/v1/health", "/metrics"}


def test_req_api_043_openapi_document_matches_routes_and_health_shape() -> None:
    document = yaml.safe_load((REPO / "docs" / "spec" / "openapi.yaml").read_text(encoding="utf-8"))
    assert document["openapi"].startswith("3.1")
    app = create_app(ServerConfig())
    assert set(document["paths"]) == {route.path for route in app.routes}  # type: ignore[attr-defined]
    schemas = document["components"]["schemas"]
    health = Draft202012Validator({"$ref": "#/components/schemas/Health", "components": {"schemas": schemas}})
    assert list(health.iter_errors(TestClient(app).get("/v1/health").json())) == []
    error = Draft202012Validator({"$ref": "#/components/schemas/Error", "components": {"schemas": schemas}})
    assert list(error.iter_errors(convert(TestClient(app), "package,markdown").json())) == []


def test_req_srv_020_large_upload_is_not_spooled_to_a_disk_file(monkeypatch: Any) -> None:
    opened: list[object] = []
    real = tempfile.TemporaryFile

    def recording(*args: Any, **kwargs: Any) -> Any:
        opened.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(tempfile, "TemporaryFile", recording)
    big = b"\x00" * (3 * 1024 * 1024)
    response = client().post("/v1/convert", files={"file": ("big.bin", big)})
    assert response.status_code >= 400
    assert opened == []
