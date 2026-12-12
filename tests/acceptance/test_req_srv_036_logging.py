"""REQ-SRV-036: 요청 ID(X-Request-Id) 왕복과 표준 오류 구조화 JSON/text 로그(금지 필드 미노출)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator
from starlette.testclient import TestClient

from docengine.server import ENV_LOG_FORMAT, ServerConfig, create_app

REPO = Path(__file__).resolve().parents[2]
OPENAPI_PATH = REPO / "docs" / "spec" / "openapi.yaml"
API_DOCS_PATH = REPO / "docs" / "api" / "README.md"

REQUIRED_LOG_FIELDS = {
    "ts",
    "request_id",
    "method",
    "path",
    "status",
    "error_code",
    "format",
    "bytes_in",
    "duration_ms",
    "ttfb_ms",
    "worker_pid",
    "shared",
    "job_id",
}
VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _wait_until(condition: Any, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.02)


def _json_lines(stderr_text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in stderr_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parsed = json.loads(stripped)
        assert isinstance(parsed, dict)
        records.append(parsed)
    return records


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_req_srv_036_request_id_roundtrip_and_invalid_header_replacement(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        # 1) 유효한 X-Request-Id는 그대로 응답 머리글과 로그에 돌려준다.
        valid_id = "req_Abc-0123_XYZ"
        r1 = client.get("/v1/health", headers={"X-Request-Id": valid_id})
        assert r1.status_code == 200
        assert r1.headers["x-request-id"] == valid_id

        # 2) 없는 경우 새로 생성한다.
        r2 = client.get("/v1/health")
        assert r2.status_code == 200
        gen_id = r2.headers["x-request-id"]
        assert VALID_REQUEST_ID.fullmatch(gen_id)

        # 3) 규칙 밖 X-Request-Id(공백·슬래시·특수문자·129자·빈 값)는 쓰지 않고 새로 생성한다.
        for bad in ("bad id/slash", "a" * 129, "bad!id@here", ""):
            r_bad = client.get("/v1/health", headers={"X-Request-Id": bad})
            assert r_bad.status_code == 200
            returned = r_bad.headers["x-request-id"]
            assert returned != bad
            assert VALID_REQUEST_ID.fullmatch(returned)

    records = _json_lines(capsys.readouterr().err)
    ids = [rec["request_id"] for rec in records]
    assert valid_id in ids
    assert gen_id in ids
    assert "bad id/slash" not in ids


def test_req_srv_036_json_log_has_required_fields_and_never_logs_forbidden_values(
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = b"hmac-secret-log-check"
    secret_filename = "비밀계약서_2026_confidential.txt"
    secret_body = "SENSITIVE_DOCUMENT_BODY_TOKEN_7744\n"
    secret_password = "SuperSecretPassword_9988"

    app = create_app(ServerConfig(max_active=1, hmac_secret=secret, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        req = client.build_request(
            "POST",
            "/v1/convert",
            files={"file": (secret_filename, secret_body.encode("utf-8"))},
            data={"outputs": "markdown", "password": secret_password},
        )
        raw_body = req.read()
        sig = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()

        ok = client.post(
            "/v1/convert",
            content=raw_body,
            headers={**dict(req.headers), "x-docengine-signature": sig, "X-Request-Id": "conv-ok-1"},
        )
        assert ok.status_code == 200
        assert ok.headers["x-request-id"] == "conv-ok-1"

        bad_sig = "f" * 64
        unauth = client.post(
            "/v1/convert",
            content=raw_body,
            headers={**dict(req.headers), "x-docengine-signature": bad_sig, "X-Request-Id": "conv-unauth-1"},
        )
        assert unauth.status_code == 401
        assert unauth.headers["x-request-id"] == "conv-unauth-1"

    stderr_text = capsys.readouterr().err
    # 금지 필드(원본 내용·파일 이름·암호·HMAC 서명)는 로그 어디에도 나타나지 않아야 한다.
    assert secret_filename not in stderr_text
    assert "SENSITIVE_DOCUMENT_BODY_TOKEN_7744" not in stderr_text
    assert secret_password not in stderr_text
    assert sig not in stderr_text
    assert bad_sig not in stderr_text

    records = _json_lines(stderr_text)
    by_id = {rec["request_id"]: rec for rec in records}
    assert "conv-ok-1" in by_id
    ok_rec = by_id["conv-ok-1"]
    assert set(ok_rec.keys()) == REQUIRED_LOG_FIELDS
    assert ok_rec["method"] == "POST"
    assert ok_rec["path"] == "/v1/convert"
    assert ok_rec["status"] == 200
    assert ok_rec["error_code"] is None
    assert ok_rec["format"] == "txt"
    assert ok_rec["bytes_in"] == len(raw_body)
    assert isinstance(ok_rec["duration_ms"], (int, float)) and ok_rec["duration_ms"] >= 0
    assert isinstance(ok_rec["ttfb_ms"], (int, float)) and ok_rec["ttfb_ms"] >= 0
    assert isinstance(ok_rec["worker_pid"], int) and ok_rec["worker_pid"] > 0
    assert ok_rec["shared"] is False
    assert ok_rec["job_id"] is None

    unauth_rec = by_id["conv-unauth-1"]
    assert set(unauth_rec.keys()) == REQUIRED_LOG_FIELDS
    assert unauth_rec["status"] == 401
    assert unauth_rec["error_code"] == "UNAUTHORIZED"


def test_req_srv_036_jobs_log_submit_and_completion_with_job_id_and_no_filename(
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret_filename = "사내급여명세서_secret.txt"
    secret_text = "JOB_BODY_SECRET_TOKEN_5511\n"
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        submit = client.post(
            "/v1/jobs",
            files={"file": (secret_filename, secret_text.encode("utf-8"))},
            data={"outputs": "markdown"},
            headers={"X-Request-Id": "job-trace-42"},
        )
        assert submit.status_code == 202
        assert submit.headers["x-request-id"] == "job-trace-42"
        urls = submit.json()
        job_id = urls["job_id"]
        _wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "succeeded")
        res = client.get(urls["result_url"], headers={"X-Request-Id": "job-fetch-42"})
        assert res.status_code == 200
        assert res.headers["x-request-id"] == "job-fetch-42"

    stderr_text = capsys.readouterr().err
    assert secret_filename not in stderr_text
    assert "JOB_BODY_SECRET_TOKEN_5511" not in stderr_text

    records = _json_lines(stderr_text)
    for rec in records:
        assert set(rec.keys()) == REQUIRED_LOG_FIELDS

    submit_logs = [r for r in records if r["method"] == "POST" and r["path"] == "/v1/jobs"]
    assert len(submit_logs) == 1
    assert submit_logs[0]["request_id"] == "job-trace-42"
    assert submit_logs[0]["status"] == 202
    assert submit_logs[0]["job_id"] == job_id

    done_logs = [r for r in records if r["method"] == "JOB" and r["job_id"] == job_id]
    assert len(done_logs) == 1
    assert done_logs[0]["request_id"] == "job-trace-42"
    assert done_logs[0]["path"] == f"/v1/jobs/{job_id}"
    assert done_logs[0]["status"] == 200
    assert done_logs[0]["format"] == "txt"
    assert isinstance(done_logs[0]["worker_pid"], int) and done_logs[0]["worker_pid"] > 0

    fetch_logs = [r for r in records if r["request_id"] == "job-fetch-42"]
    assert len(fetch_logs) == 1
    assert fetch_logs[0]["path"] == f"/v1/jobs/{job_id}/result"
    assert fetch_logs[0]["job_id"] == job_id


def test_req_srv_036_text_log_format_and_no_duplicate_uvicorn_access_log(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg = ServerConfig.from_cli_and_env(env={ENV_LOG_FORMAT: "text"})
    assert cfg.log_format == "text"
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0, log_format="text"))
    with TestClient(app) as client:
        resp = client.get("/v1/health", headers={"X-Request-Id": "text-log-1"})
        assert resp.status_code == 200
        # %0A 줄바꿈을 담은 모르는 작업 ID 경로도 text 로그에서 한 줄로 이스케이프되고 job_id를 오염시키지 않는다(m1).
        injected = client.get("/v1/jobs/%0Afake_injected=1", headers={"X-Request-Id": "text-log-2"})
        assert injected.status_code == 404

    err_lines = [line for line in capsys.readouterr().err.splitlines() if line.strip()]
    assert len(err_lines) == 2
    assert not err_lines[0].startswith("{")
    assert "request_id=text-log-1" in err_lines[0]
    assert "path=/v1/health" in err_lines[0]
    assert "request_id=text-log-2" in err_lines[1]
    assert "\\n" in err_lines[1]
    assert "job_id=-" in err_lines[1]

    # 실제 docengine serve(uvicorn) 기동 시 uvicorn.access 중복 접근 로그 없이 JSON 한 줄만 나간다.
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "docengine.cli",
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--max-active",
            "1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=os.environ.copy(),
    )
    try:
        _wait_until(lambda: _probe_health(base), timeout=20.0)
        req = urllib.request.Request(f"{base}/v1/health", headers={"X-Request-Id": "uv-dedup-1"})
        with urllib.request.urlopen(req, timeout=5.0) as r:
            assert r.status == 200
            assert r.headers["X-Request-Id"] == "uv-dedup-1"
    finally:
        proc.terminate()
        _, stderr_bytes = proc.communicate(timeout=15.0)

    stderr_lines = stderr_bytes.decode("utf-8", "replace").splitlines()
    json_hits = []
    for line in stderr_lines:
        if line.strip().startswith("{"):
            parsed = json.loads(line)
            if parsed.get("request_id") == "uv-dedup-1":
                json_hits.append(parsed)
    assert len(json_hits) == 1
    # uvicorn 기본 접근 로그 형식("GET /v1/health HTTP/1.1" 200)이 중복 출력되지 않아야 한다.
    assert not any('"GET /v1/health HTTP/1.1"' in line for line in stderr_lines)


def _probe_health(base: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base}/v1/health", timeout=1.0) as r:
            return bool(r.status == 200)
    except OSError:
        return False


def _schema_validator(spec: dict[str, Any], name: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": f"#/components/schemas/{name}", "components": spec["components"]})


def test_req_srv_036_openapi_and_api_docs_match_jobs_metrics_and_log_contract(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """계약 시험: 실제 /v1/jobs 응답·/metrics 지표 이름·구조화 로그 필드가 openapi.yaml 및 docs/api/README.md와 일치한다."""
    spec_text = OPENAPI_PATH.read_text(encoding="utf-8")
    spec = yaml.safe_load(spec_text)
    api_docs_text = API_DOCS_PATH.read_text(encoding="utf-8")

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    # 1) 모든 경로와 HTTP 메서드가 openapi.yaml과 일치한다.
    route_methods: dict[str, set[str]] = {}
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None)
        if path and methods:
            route_methods.setdefault(path, set()).update(m.lower() for m in methods if m != "HEAD")
    spec_methods = {
        path: {k.lower() for k in ops if k.lower() in {"get", "post", "put", "delete", "patch"}}
        for path, ops in spec["paths"].items()
    }
    assert route_methods == spec_methods

    v_created = _schema_validator(spec, "JobCreated")
    v_status = _schema_validator(spec, "JobStatus")
    v_notice = _schema_validator(spec, "JobStateNotice")
    v_error = _schema_validator(spec, "Error")

    with TestClient(app) as client:
        # 2) 실제 /v1/jobs 응답이 OpenAPI 스키마와 일치한다.
        created_resp = client.post("/v1/jobs", files={"file": ("ok.txt", b"contract\n")}, data={"outputs": "markdown"})
        assert created_resp.status_code == 202
        created = created_resp.json()
        assert list(v_created.iter_errors(created)) == []

        _wait_until(lambda: client.get(created["status_url"]).json()["status"] == "succeeded")
        st_ok = client.get(created["status_url"]).json()
        assert list(v_status.iter_errors(st_ok)) == []

        del_ok = client.delete(created["status_url"]).json()
        assert list(v_status.iter_errors(del_ok)) == []
        res_del = client.get(created["result_url"])
        assert res_del.status_code == 410
        assert list(v_notice.iter_errors(res_del.json())) == []

        not_found = client.get("/v1/jobs/00000000000000000000000000000000")
        assert not_found.status_code == 404
        assert list(v_notice.iter_errors(not_found.json())) == []

        failed_resp = client.post(
            "/v1/jobs", files={"file": ("bad.pdf", b"%PDF-1.4\nbroken")}, data={"outputs": "markdown"}
        )
        failed_urls = failed_resp.json()
        _wait_until(lambda: client.get(failed_urls["status_url"]).json()["status"] == "failed")
        st_fail = client.get(failed_urls["status_url"]).json()
        assert list(v_status.iter_errors(st_fail)) == []
        res_fail = client.get(failed_urls["result_url"])
        assert res_fail.status_code == 422
        assert list(v_error.iter_errors(res_fail.json())) == []

        # 3) 실제 /metrics가 내보내는 모든 지표 이름이 openapi.yaml과 docs/api/README.md에 문서화돼 있다.
        metrics_text = client.get("/metrics").text
        emitted_metrics = {line.split()[2] for line in metrics_text.splitlines() if line.startswith("# TYPE ")}
        assert emitted_metrics >= {
            "docengine_queue_length",
            "docengine_active",
            "docengine_waiting",
            "docengine_requests_total",
            "docengine_failures_total",
            "docengine_duration_seconds",
            "docengine_http_requests_total",
            "docengine_errors_total",
            "docengine_request_duration_seconds",
            "docengine_jobs",
            "docengine_job_store_bytes",
            "docengine_worker_recycles_total",
            "docengine_worker_start_failures_total",
            "docengine_ready",
            "docengine_server_rss_bytes",
        }
        for metric_name in emitted_metrics:
            assert metric_name in spec_text, f"openapi.yaml에 지표 {metric_name}이 없다"
            assert metric_name in api_docs_text, f"docs/api/README.md에 지표 {metric_name}이 없다"

    # 4) 실제 구조화 로그의 모든 필드와 새 엔드포인트·환경 변수가 openapi.yaml과 docs/api/README.md에 문서화돼 있다.
    records = _json_lines(capsys.readouterr().err)
    assert records
    actual_log_keys = set(records[0].keys())
    assert actual_log_keys == REQUIRED_LOG_FIELDS
    for field_name in actual_log_keys:
        assert field_name in api_docs_text, f"docs/api/README.md에 로그 필드 {field_name}이 없다"
        assert field_name in spec_text, f"openapi.yaml에 로그 필드 {field_name}이 없다"
    for required_doc_token in (
        "/v1/jobs",
        "/v1/jobs/{job_id}",
        "/v1/jobs/{job_id}/result",
        "X-Request-Id",
        "DOCENGINE_LOG_FORMAT",
        "DOCENGINE_SERVER_JOB_RETENTION_SECONDS",
        "DOCENGINE_SERVER_JOB_STORE_MAX_BYTES",
        "DOCENGINE_SERVER_MAX_QUEUED_JOBS",
        "DOCENGINE_SERVER_MAX_ACTIVE_JOBS",
    ):
        assert required_doc_token in api_docs_text, f"docs/api/README.md에 {required_doc_token}이 없다"
