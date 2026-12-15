"""REQ-SRV-037: /v1/convert·/v1/jobs의 OCR 옵션 폼 필드 전달, 결과 공유 키 분리, 잘못된 값 400 거절(C1-1·C1-2, A3-1~A3-3)."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from external_inputs import REPO, corpus_root
from starlette.testclient import TestClient
from test_req_eng_001_engine_interface import PDF_BYTES, canonical_of
from test_req_srv_023_streaming import WAIT_SECONDS, LiveServer, wait_until

import docengine.server
from docengine.bench.perf import _multipart
from docengine.engines import EngineOptions
from docengine.engines.image.models import DETECTION_MODEL, MODEL_DIR_ENV
from docengine.model import Canonical, FormatCode, Page
from docengine.server import ServerConfig, create_app

CORPUS = corpus_root()
HEADER_LOGO = CORPUS / "oss/rhwp/pic-in-head-01.hwp"
LOGO = "s0.p0.c3/p0.c0/r0c0/p0.c0"
SMALL_LOGO = "s0.p0.c3/p0.c0/r0c1/p2.c0"
BODY_PICTURES = CORPUS / "oss/rhwp/hwp-img-001.hwp"
READABLE = "s0.p0.c2/r2c0/p0.c0"
MODEL_FOLDER = Path(os.environ.get(MODEL_DIR_ENV) or REPO / "data" / "models" / "ocr")


def _figure_outcomes(canonical_json: dict[str, Any]) -> dict[str, str]:
    return {item["element"]: item["text"]["outcome"] for item in canonical_json["figures"]}


def _option_marker(options: EngineOptions) -> str:
    return (
        f"ocr_images={options.ocr_images},"
        f"ocr_furniture_pictures={options.ocr_furniture_pictures},"
        f"picture_layout={options.picture_layout}"
    )


class _OptionEchoRun:
    def __init__(self, options: EngineOptions, barrier: threading.Barrier | None = None) -> None:
        self.options = options
        self.images: dict[str, tuple[bytes, str]] = {}
        self._barrier = barrier

    def __iter__(self) -> Iterator[Page]:
        return iter(())

    def result(self) -> Canonical:
        if self._barrier is not None:
            try:
                self._barrier.wait(timeout=1.5)
            except threading.BrokenBarrierError:
                pass
        return canonical_of(_option_marker(self.options), FormatCode.PDF, pages=())

    def kill(self) -> None:
        pass

    def close(self) -> None:
        pass


def _wait_job_done(client: TestClient, status_url: str, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot: dict[str, Any] = client.get(status_url).json()
        if snapshot["status"] in ("succeeded", "failed", "cancelled"):
            return snapshot
        time.sleep(0.05)
    raise AssertionError("작업이 제한 시간 안에 끝나지 않았다")


@pytest.mark.corpus
def test_req_srv_037_a3_1_header_picture_furniture_skipped_and_body_picture_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (MODEL_FOLDER / DETECTION_MODEL.name).is_file(), f"OCR 모델 폴더 {MODEL_FOLDER}이 없다"
    monkeypatch.setenv(MODEL_DIR_ENV, str(MODEL_FOLDER))
    header_bytes = HEADER_LOGO.read_bytes()
    body_bytes = BODY_PICTURES.read_bytes()
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        skipped = client.post(
            "/v1/convert",
            files={"file": (HEADER_LOGO.name, header_bytes)},
            data={"outputs": "canonical", "ocr_furniture_pictures": "false"},
        )
        assert skipped.status_code == 200
        assert _figure_outcomes(skipped.json()) == {
            LOGO: "furniture_skipped",
            SMALL_LOGO: "furniture_skipped",
        }

        default = client.post(
            "/v1/convert",
            files={"file": (HEADER_LOGO.name, header_bytes)},
            data={"outputs": "canonical"},
        )
        assert default.status_code == 200
        assert _figure_outcomes(default.json()) == {LOGO: "read", SMALL_LOGO: "small"}

        body_resp = client.post(
            "/v1/convert",
            files={"file": (BODY_PICTURES.name, body_bytes)},
            data={"outputs": "canonical", "ocr_furniture_pictures": "false"},
        )
        assert body_resp.status_code == 200
        assert _figure_outcomes(body_resp.json())[READABLE] == "read"

        submitted = client.post(
            "/v1/jobs",
            files={"file": (HEADER_LOGO.name, header_bytes)},
            data={"outputs": "canonical", "ocr_furniture_pictures": "false"},
        )
        assert submitted.status_code == 202
        created = submitted.json()
        status = _wait_job_done(client, created["status_url"])
        assert status["status"] == "succeeded", status
        job_result = client.get(created["result_url"])
        assert job_result.status_code == 200
        assert _figure_outcomes(job_result.json()) == {
            LOGO: "furniture_skipped",
            SMALL_LOGO: "furniture_skipped",
        }


def test_req_srv_037_a3_2_concurrent_requests_with_different_options_do_not_share_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    barrier = threading.Barrier(2)
    seen: list[EngineOptions] = []
    lock = threading.Lock()

    def fake_run(_data: bytes, _filename: str, options: EngineOptions, **_kwargs: Any) -> _OptionEchoRun:
        with lock:
            seen.append(options)
        return _OptionEchoRun(options, barrier=barrier)

    monkeypatch.setattr(docengine.server, "run", fake_run)

    def send(server: LiveServer, ocr_images: str) -> dict[str, Any]:
        body, content_type = _multipart(
            {"outputs": "canonical", "ocr_images": ocr_images},
            {"file": ("same.pdf", PDF_BYTES)},
        )
        req = urllib.request.Request(f"{server.base}/v1/convert", data=body, headers={"Content-Type": content_type})
        with urllib.request.urlopen(req, timeout=WAIT_SECONDS) as resp:
            loaded: dict[str, Any] = json.loads(resp.read())
            return loaded

    with LiveServer(ServerConfig(max_active=2, max_waiting=4)) as server, ThreadPoolExecutor(max_workers=2) as pool:
        f_true = pool.submit(send, server, "true")
        f_false = pool.submit(send, server, "false")
        resp_on = f_true.result(timeout=WAIT_SECONDS)
        resp_off = f_false.result(timeout=WAIT_SECONDS)

    assert len(seen) == 2
    assert {opt.ocr_images for opt in seen} == {True, False}
    assert (
        resp_on["engine_log"]["engines"][0]["name"]
        == "ocr_images=True,ocr_furniture_pictures=True,picture_layout=False"
    )
    assert (
        resp_off["engine_log"]["engines"][0]["name"]
        == "ocr_images=False,ocr_furniture_pictures=True,picture_layout=False"
    )


def test_req_srv_037_result_key_distinguishes_all_three_options_and_accepts_binary_spellings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[EngineOptions] = []

    def fake_run(_data: bytes, _filename: str, options: EngineOptions, **_kwargs: Any) -> _OptionEchoRun:
        seen.append(options)
        return _OptionEchoRun(options)

    monkeypatch.setattr(docengine.server, "run", fake_run)
    app = create_app(ServerConfig(retention_seconds=60))
    client = TestClient(app)

    def convert_text(fields: dict[str, str]) -> str:
        resp = client.post(
            "/v1/convert", files={"file": ("doc.pdf", PDF_BYTES)}, data={"outputs": "canonical", **fields}
        )
        assert resp.status_code == 200, resp.text
        return str(resp.json()["engine_log"]["engines"][0]["name"])

    t_default = convert_text({})
    t_equiv = convert_text({"ocr_images": "1", "ocr_furniture_pictures": "true", "picture_layout": "0"})
    t_no_ocr = convert_text({"ocr_images": "0"})
    t_no_furn = convert_text({"ocr_furniture_pictures": "0"})
    t_layout = convert_text({"picture_layout": "1"})

    assert t_default == "ocr_images=True,ocr_furniture_pictures=True,picture_layout=False"
    assert t_equiv == t_default
    assert t_no_ocr == "ocr_images=False,ocr_furniture_pictures=True,picture_layout=False"
    assert t_no_furn == "ocr_images=True,ocr_furniture_pictures=False,picture_layout=False"
    assert t_layout == "ocr_images=True,ocr_furniture_pictures=True,picture_layout=True"
    assert len(seen) == 4
    assert app.state.retained.size() == 4


def test_req_srv_037_jobs_passes_all_three_options_to_engine_options(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[EngineOptions] = []
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    real_run = app.state.pool.run

    def spy_run(data: bytes, filename: str, options: EngineOptions, *args: Any, **kwargs: Any) -> Any:
        captured.append(options)
        return real_run(data, filename, options, *args, **kwargs)

    monkeypatch.setattr(app.state.pool, "run", spy_run)
    with TestClient(app) as client:
        wait_until(lambda: app.state.readiness.check_count >= 1)
        captured.clear()
        resp = client.post(
            "/v1/jobs",
            files={"file": ("note.txt", b"hello\n")},
            data={
                "outputs": "markdown",
                "ocr_images": "0",
                "ocr_furniture_pictures": "false",
                "picture_layout": "1",
            },
        )
        assert resp.status_code == 202
        status = _wait_job_done(client, resp.json()["status_url"])
        assert status["status"] == "succeeded"

    assert len(captured) == 1
    assert captured[0] == EngineOptions(
        password=None,
        ocr_images=False,
        ocr_furniture_pictures=False,
        picture_layout=True,
    )


@pytest.mark.parametrize("endpoint", ["/v1/convert", "/v1/jobs"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ocr_images", "maybe"),
        ("ocr_furniture_pictures", "yes"),
        ("picture_layout", "2"),
        ("ocr_images", ""),
        ("picture_layout", "True"),
    ],
)
def test_req_srv_037_a3_3_invalid_boolean_options_return_400_bad_request(endpoint: str, field: str, value: str) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    client = TestClient(app)
    resp = client.post(
        endpoint,
        files={"file": ("note.txt", b"hello\n")},
        data={"outputs": "markdown", field: value},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"] == "BAD_REQUEST"
    assert field in body["message"]
