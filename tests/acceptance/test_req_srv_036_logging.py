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
from typing import Any

import pytest
from starlette.testclient import TestClient

from docengine.server import ENV_LOG_FORMAT, ServerConfig, create_app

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

    err = capsys.readouterr().err.strip()
    assert err
    assert not err.startswith("{")
    assert "request_id=text-log-1" in err
    assert "path=/v1/health" in err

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
