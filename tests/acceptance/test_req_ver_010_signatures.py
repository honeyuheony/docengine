"""REQ-VER-010: parse_signature·view_signature 함수와 /v1/health·서버 head.json 서명 반영(C1-3·C1-4, A6-1~A6-3)."""

from __future__ import annotations

import hashlib
import inspect
import io
import json
import logging
import os
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

import pytest
from external_inputs import REPO
from starlette.testclient import TestClient

from docengine import api
from docengine.engines.image import models as ocr_models
from docengine.engines.image.models import (
    DETECTION_MODEL,
    MODEL_DIR_ENV,
    RECOGNITION_DICTIONARY,
    RECOGNITION_MODEL,
    OcrModelFile,
)
from docengine.model import types as model_types
from docengine.model import versions
from docengine.package import build_package
from docengine.server import ServerConfig, create_app
from docengine.server.readiness import _minimal_hwp5

MODEL_FOLDER = Path(os.environ.get(MODEL_DIR_ENV) or REPO / "data" / "models" / "ocr")
DEFAULT_PARSE_SIG = "s1.2:dm1:ocra4319856+92f0b778"
OFF_PARSE_SIG = "s1.2:dm1:ocroff"
DEFAULT_VIEW_SIG = "pm1:vo1"
FLOW_VIEW_SIG = f"{DEFAULT_VIEW_SIG}:fl{model_types.FLOW_VIEW_VERSION}"


def _tar_head(raw: bytes) -> dict[str, Any]:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        member = archive.extractfile("head.json")
        assert member is not None
        loaded: dict[str, Any] = json.loads(member.read())
        return loaded


def _wait_job_done(client: TestClient, status_url: str, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot: dict[str, Any] = client.get(status_url).json()
        if snapshot["status"] in ("succeeded", "failed", "cancelled"):
            return snapshot
        time.sleep(0.05)
    raise AssertionError("작업이 제한 시간 안에 끝나지 않았다")


def test_req_ver_010_signature_functions_follow_c1_3_format() -> None:
    parse_sig = getattr(versions, "parse_signature", None)
    view_sig = getattr(versions, "view_signature", None)
    assert callable(parse_sig), "versions.parse_signature가 없다"
    assert callable(view_sig), "versions.view_signature가 없다"

    tag = "a4319856+92f0b778"
    assert parse_sig(ocr_tag=tag) == DEFAULT_PARSE_SIG
    assert parse_sig(ocr_tag=None) == OFF_PARSE_SIG
    assert parse_sig(ocr_tag=tag, ocr_images=False) == OFF_PARSE_SIG
    assert parse_sig(ocr_tag=tag, ocr_images=False, ocr_furniture_pictures=False, picture_layout=True) == OFF_PARSE_SIG
    assert parse_sig(ocr_tag=None, ocr_furniture_pictures=False, picture_layout=True) == OFF_PARSE_SIG
    assert parse_sig(ocr_tag=tag, ocr_furniture_pictures=False) == f"{DEFAULT_PARSE_SIG}:nofurn"
    assert parse_sig(ocr_tag=tag, picture_layout=True) == f"{DEFAULT_PARSE_SIG}:playout"
    assert parse_sig(ocr_tag=tag, ocr_furniture_pictures=False, picture_layout=True) == (
        f"{DEFAULT_PARSE_SIG}:nofurn:playout"
    )
    assert view_sig() == DEFAULT_VIEW_SIG


def test_req_ver_010_a6_1_health_and_server_head_signatures_match_and_reflect_request_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (MODEL_FOLDER / DETECTION_MODEL.name).is_file(), f"OCR 모델 폴더 {MODEL_FOLDER}이 없다"
    monkeypatch.setenv(MODEL_DIR_ENV, str(MODEL_FOLDER))
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        health = client.get("/v1/health").json()
        assert health.get("parse_signature") == DEFAULT_PARSE_SIG
        assert health.get("view_signature") == DEFAULT_VIEW_SIG

        conv_hwp = client.post("/v1/convert", files={"file": ("a.hwp", _minimal_hwp5())}, data={"outputs": "package"})
        assert conv_hwp.status_code == 200
        head_hwp = _tar_head(conv_hwp.content)
        assert head_hwp.get("parse_signature") == health["parse_signature"] == DEFAULT_PARSE_SIG
        assert head_hwp.get("view_signature") == health["view_signature"] == DEFAULT_VIEW_SIG

        conv_default = client.post("/v1/convert", files={"file": ("a.txt", b"hello\n")}, data={"outputs": "package"})
        assert conv_default.status_code == 200
        head_default = _tar_head(conv_default.content)
        assert head_default.get("parse_signature") == health["parse_signature"] == DEFAULT_PARSE_SIG
        assert head_default.get("view_signature") == FLOW_VIEW_SIG

        conv_opts = client.post(
            "/v1/convert",
            files={"file": ("a.txt", b"hello\n")},
            data={"outputs": "package", "ocr_furniture_pictures": "false", "picture_layout": "true"},
        )
        assert conv_opts.status_code == 200
        head_opts = _tar_head(conv_opts.content)
        assert head_opts.get("parse_signature") == f"{DEFAULT_PARSE_SIG}:nofurn:playout"
        assert head_opts.get("view_signature") == FLOW_VIEW_SIG

        conv_off = client.post(
            "/v1/convert",
            files={"file": ("a.txt", b"hello\n")},
            data={"outputs": "package", "ocr_images": "false", "ocr_furniture_pictures": "false"},
        )
        assert conv_off.status_code == 200
        assert _tar_head(conv_off.content).get("parse_signature") == OFF_PARSE_SIG

        submitted = client.post("/v1/jobs", files={"file": ("a.txt", b"hello\n")}, data={"outputs": "package"})
        assert submitted.status_code == 202
        created = submitted.json()
        assert _wait_job_done(client, created["status_url"])["status"] == "succeeded"
        job_head = _tar_head(client.get(created["result_url"]).content)
        assert job_head.get("parse_signature") == health["parse_signature"] == DEFAULT_PARSE_SIG
        assert job_head.get("view_signature") == FLOW_VIEW_SIG

        submitted_opts = client.post(
            "/v1/jobs",
            files={"file": ("a.txt", b"hello\n")},
            data={"outputs": "package", "ocr_furniture_pictures": "0"},
        )
        assert submitted_opts.status_code == 202
        created_opts = submitted_opts.json()
        assert _wait_job_done(client, created_opts["status_url"])["status"] == "succeeded"
        job_opts_head = _tar_head(client.get(created_opts["result_url"]).content)
        assert job_opts_head.get("parse_signature") == f"{DEFAULT_PARSE_SIG}:nofurn"
        assert job_opts_head.get("view_signature") == FLOW_VIEW_SIG


def test_req_ver_010_a6_2_bumping_view_output_version_changes_only_view_signature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(MODEL_DIR_ENV, raising=False)
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        before = client.get("/v1/health").json()
        assert before.get("parse_signature") == OFF_PARSE_SIG
        assert before.get("view_signature") == DEFAULT_VIEW_SIG

        bumped = model_types.VIEW_OUTPUT_VERSION + 1
        monkeypatch.setattr(model_types, "VIEW_OUTPUT_VERSION", bumped)
        after = client.get("/v1/health").json()
        assert after.get("parse_signature") == before["parse_signature"]
        assert after.get("view_signature") == f"pm1:vo{bumped}"

        pkg = client.post("/v1/convert", files={"file": ("a.txt", b"hello\n")}, data={"outputs": "package"})
        assert pkg.status_code == 200
        head = _tar_head(pkg.content)
        assert head.get("view_output") == bumped
        assert head.get("view_signature") == f"pm1:vo{bumped}:fl{model_types.FLOW_VIEW_VERSION}"
        assert head.get("parse_signature") == before["parse_signature"]


def test_req_ver_010_a6_3_ocr_model_presence_and_change_updates_only_parse_signature(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    assert (MODEL_FOLDER / DETECTION_MODEL.name).is_file(), f"OCR 모델 폴더 {MODEL_FOLDER}이 없다"

    # 1) 모델 폴더가 있을 때와 없을 때 비교
    monkeypatch.setenv(MODEL_DIR_ENV, str(MODEL_FOLDER))
    with_models = (
        TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
    )

    monkeypatch.delenv(MODEL_DIR_ENV, raising=False)
    without_models = (
        TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
    )

    assert with_models.get("parse_signature") == DEFAULT_PARSE_SIG
    assert without_models.get("parse_signature") == OFF_PARSE_SIG
    assert with_models.get("view_signature") == without_models.get("view_signature") == DEFAULT_VIEW_SIG

    # 2) 폴더에 파일이 없거나 SHA-256이 틀리면 ocroff
    bad_dir = tmp_path / "bad_ocr"
    bad_dir.mkdir()
    (bad_dir / DETECTION_MODEL.name).write_bytes(b"corrupt")
    monkeypatch.setenv(MODEL_DIR_ENV, str(bad_dir))
    bad_health = (
        TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
    )
    assert bad_health.get("parse_signature") == OFF_PARSE_SIG
    assert bad_health.get("view_signature") == DEFAULT_VIEW_SIG

    # 3) 모델 파일이 새 해시로 바뀌면 parse_signature만 새 표지로 바뀐다
    alt_dir = tmp_path / "alt_ocr"
    alt_dir.mkdir()
    det_bytes, rec_bytes, dict_bytes = b"det-v2", b"rec-v2", b"PostProcess:\n  character_dict: ['a']\n"
    (alt_dir / DETECTION_MODEL.name).write_bytes(det_bytes)
    (alt_dir / RECOGNITION_MODEL.name).write_bytes(rec_bytes)
    (alt_dir / RECOGNITION_DICTIONARY.name).write_bytes(dict_bytes)
    alt_det = OcrModelFile(DETECTION_MODEL.name, DETECTION_MODEL.url, hashlib.sha256(det_bytes).hexdigest())
    alt_rec = OcrModelFile(RECOGNITION_MODEL.name, RECOGNITION_MODEL.url, hashlib.sha256(rec_bytes).hexdigest())
    alt_dict = OcrModelFile(
        RECOGNITION_DICTIONARY.name, RECOGNITION_DICTIONARY.url, hashlib.sha256(dict_bytes).hexdigest()
    )
    monkeypatch.setattr(ocr_models, "DETECTION_MODEL", alt_det)
    monkeypatch.setattr(ocr_models, "RECOGNITION_MODEL", alt_rec)
    monkeypatch.setattr(ocr_models, "RECOGNITION_DICTIONARY", alt_dict)
    monkeypatch.setattr(ocr_models, "OCR_MODELS", (alt_det, alt_rec, alt_dict))
    monkeypatch.setenv(MODEL_DIR_ENV, str(alt_dir))

    changed = TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
    expected_tag = f"{alt_det.sha256[:8]}+{alt_rec.sha256[:8]}"
    assert changed.get("parse_signature") == f"s1.2:dm1:ocr{expected_tag}"
    assert changed.get("parse_signature") != with_models["parse_signature"]
    assert changed.get("view_signature") == DEFAULT_VIEW_SIG

    # 4) image extras가 없으면 ocroff
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    no_extra = (
        TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
    )
    assert no_extra.get("parse_signature") == OFF_PARSE_SIG
    assert no_extra.get("view_signature") == DEFAULT_VIEW_SIG


def test_req_ver_010_server_startup_avoids_onnxruntime_import_and_logs_ocroff_reason(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    assert (MODEL_FOLDER / DETECTION_MODEL.name).is_file(), f"OCR 모델 폴더 {MODEL_FOLDER}이 없다"
    env = os.environ.copy()
    env[MODEL_DIR_ENV] = str(MODEL_FOLDER)
    probe = (
        "import json, sys\n"
        "from starlette.testclient import TestClient\n"
        "from docengine.server import ServerConfig, create_app\n"
        "app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))\n"
        "health = TestClient(app).get('/v1/health').json()\n"
        "print(json.dumps({\n"
        "    'parse_signature': health.get('parse_signature'),\n"
        "    'onnxruntime_loaded': 'onnxruntime' in sys.modules,\n"
        "    'ocr_module_loaded': 'docengine.engines.image.ocr' in sys.modules,\n"
        "}))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    result = json.loads(completed.stdout.strip().splitlines()[-1])
    assert result["parse_signature"] == DEFAULT_PARSE_SIG
    assert result["onnxruntime_loaded"] is False
    assert result["ocr_module_loaded"] is False

    missing_dir = tmp_path / "missing_models"
    missing_dir.mkdir()
    monkeypatch.setenv(MODEL_DIR_ENV, str(missing_dir))
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="docengine.server"):
        missing_health = (
            TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
        )
    assert missing_health.get("parse_signature") == OFF_PARSE_SIG
    assert any("ocroff" in rec.getMessage() and DETECTION_MODEL.name in rec.getMessage() for rec in caplog.records)

    corrupt_dir = tmp_path / "corrupt_models"
    corrupt_dir.mkdir()
    (corrupt_dir / DETECTION_MODEL.name).write_bytes(b"corrupt")
    monkeypatch.setenv(MODEL_DIR_ENV, str(corrupt_dir))
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="docengine.server"):
        corrupt_health = (
            TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
        )
    assert corrupt_health.get("parse_signature") == OFF_PARSE_SIG
    assert any("ocroff" in rec.getMessage() and "SHA-256" in rec.getMessage() for rec in caplog.records)


def test_req_ver_010_build_package_omits_signatures_by_default_and_accepts_optional_kwargs() -> None:
    canonical = api.parse(b"hello\n", filename="a.txt")
    plain_head = json.loads(dict(build_package(canonical, {}))["head.json"])
    assert "parse_signature" not in plain_head
    assert "view_signature" not in plain_head

    sig_kwargs: dict[str, Any] = {"parse_signature": DEFAULT_PARSE_SIG, "view_signature": DEFAULT_VIEW_SIG}
    params = set(inspect.signature(build_package).parameters)
    signed = build_package(canonical, {}, **{k: v for k, v in sig_kwargs.items() if k in params})
    signed_head = json.loads(dict(signed)["head.json"])
    assert signed_head.get("parse_signature") == DEFAULT_PARSE_SIG
    assert signed_head.get("view_signature") == DEFAULT_VIEW_SIG
