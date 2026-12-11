"""REQ-SRV-032: GET /v1/ready는 배경에서 설치된 형식의 극소 표본을 풀 작업자로 실제 변환해 준비 상태를 답한다."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from starlette.testclient import TestClient

from docengine.model import FormatCode
from docengine.server import ServerConfig, create_app

REPO = Path(__file__).resolve().parents[2]
OPENAPI = REPO / "docs" / "spec" / "openapi.yaml"
LO_OTHER_FORMATS = {"pptx", "xlsx", "odt", "odp", "ods", "doc", "ppt", "xls"}


def wait_until(condition: Any, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.01)


def _ready_validator() -> Draft202012Validator:
    spec = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    schema: dict[str, Any] = {
        "$ref": "#/components/schemas/Ready",
        "components": spec["components"],
    }
    return Draft202012Validator(schema)


def test_req_srv_032_ready_probes_installed_formats_and_matches_openapi_schema() -> None:
    """시작 시 배경 표본 변환이 끝나면 /v1/ready는 200과 OpenAPI Ready 규격 본문을 돌려주며, LO 형식은 docx만 점검한다."""
    app = create_app(ServerConfig(max_active=2, ready_interval_seconds=3600.0))
    validator = _ready_validator()

    with TestClient(app) as client:
        wait_until(lambda: client.get("/v1/ready").status_code == 200, timeout=30.0)
        resp = client.get("/v1/ready")
        assert resp.status_code == 200
        body = resp.json()

        errors = list(validator.iter_errors(body))
        assert not errors, [e.message for e in errors]

        assert body["ready"] is True
        assert body["draining"] is False
        assert body["pool_ready"] is True
        assert body["workers"] == 2
        assert body["workers_target"] == 2
        assert isinstance(body["replacements"], int)
        assert isinstance(body["checked_at"], str) and body["checked_at"]

        formats = body["formats"]
        assert formats["hwp5"]["ok"] is True
        assert formats["pdf"]["ok"] is True
        assert "docx" in formats
        # LibreOffice를 쓰는 형식은 docx 하나만 점검한다.
        assert LO_OTHER_FORMATS.isdisjoint(formats.keys())


def test_req_srv_032_ready_returns_cached_result_without_reconverting_per_request() -> None:
    """/v1/ready를 여러 번 호출해도 마지막 배경 점검 결과를 그대로 돌려주며 요청마다 다시 변환하지 않는다."""
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        wait_until(lambda: client.get("/v1/ready").status_code == 200, timeout=30.0)
        first = client.get("/v1/ready").json()
        checks_before = app.state.readiness.check_count
        replacements_before = app.state.pool.snapshot().replacements

        for _ in range(10):
            again = client.get("/v1/ready")
            assert again.status_code == 200
            assert again.json()["checked_at"] == first["checked_at"]

        assert app.state.readiness.check_count == checks_before
        assert app.state.pool.snapshot().replacements == replacements_before


def test_req_srv_032_ready_returns_503_when_required_format_probe_fails_while_health_stays_200(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """필수 형식(hwp5·pdf) 점검이 실패하면 /v1/ready는 503이지만 /v1/health는 200을 유지한다."""
    import docengine.server.readiness as readiness_mod

    original_probe_samples = readiness_mod.probe_samples

    def broken_hwp_samples(registry: Any = readiness_mod.REGISTRY) -> list[tuple[FormatCode, str, bytes]]:
        return [
            (fmt, filename, b"\xd0\xcf\x11\xe0corrupt" if fmt is FormatCode.HWP5 else data)
            for fmt, filename, data in original_probe_samples(registry)
        ]

    monkeypatch.setattr(readiness_mod, "probe_samples", broken_hwp_samples)
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        wait_until(lambda: app.state.readiness.check_count >= 1, timeout=30.0)
        ready = client.get("/v1/ready")
        assert ready.status_code == 503
        body = ready.json()
        assert body["ready"] is False
        assert body["pool_ready"] is True
        assert body["formats"]["hwp5"]["ok"] is False
        assert "error" in body["formats"]["hwp5"]

        health = client.get("/v1/health")
        assert health.status_code == 200
