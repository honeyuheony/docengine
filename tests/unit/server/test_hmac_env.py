"""DOCENGINE_HMAC_SECRET 환경 변수 읽기와 docengine serve 요청 서명 검증 시험(C5-1·C5-2)."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

import docengine.server as server_mod
from docengine import cli
from docengine.server import ServerConfig, create_app
from docengine.server.pool import WorkerPool

HMAC_ENV_NAME = "DOCENGINE_HMAC_SECRET"
SIGNATURE_HEADER = "X-Docengine-Signature"
HMAC_TEST_PORT = 18202
SAMPLE_TEXT = "HMAC 실서버 검증 본문\n"


@dataclass
class _LiveServer:
    base_url: str
    pid: int
    stdout_path: Path
    stderr_path: Path


def _multipart_body(
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes]],
) -> tuple[bytes, str]:
    boundary = "docengine-hmac-env-boundary"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for name, (filename, payload) in files.items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n".encode()
            + payload
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _http_get(url: str, timeout: float = 10.0) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def _http_post_multipart(
    url: str,
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes]],
    *,
    signature: str | None = None,
    sign_secret: bytes | None = None,
    timeout: float = 30.0,
) -> tuple[int, bytes]:
    body, content_type = _multipart_body(fields, files)
    headers = {"Content-Type": content_type}
    if sign_secret is not None:
        headers[SIGNATURE_HEADER] = hmac.new(sign_secret, body, hashlib.sha256).hexdigest()
    elif signature is not None:
        headers[SIGNATURE_HEADER] = signature
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


@contextmanager
def _run_docengine_serve(
    log_dir: Path,
    env_overrides: dict[str, str | None],
    *,
    port: int = HMAC_TEST_PORT,
) -> Iterator[_LiveServer]:
    env = os.environ.copy()
    env.setdefault("DOCENGINE_SERVER_READY_INTERVAL_SECONDS", "0")
    for key, value in env_overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    stdout_path = log_dir / "serve.stdout.log"
    stderr_path = log_dir / "serve.stderr.log"
    with stdout_path.open("wb") as out_file, stderr_path.open("wb") as err_file:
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
            env=env,
            stdout=out_file,
            stderr=err_file,
        )
        base_url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 30.0
        try:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace")
                    raise AssertionError(f"docengine serve가 시작 중 종료됐다(code={proc.returncode}): {stderr_text}")
                try:
                    status, _ = _http_get(f"{base_url}/v1/health", timeout=2.0)
                    if status == 200:
                        break
                except (urllib.error.URLError, OSError):
                    time.sleep(0.05)
            else:
                raise AssertionError("docengine serve가 제한 시간 안에 /v1/health에 응답하지 않았다")
            yield _LiveServer(base_url=base_url, pid=proc.pid, stdout_path=stdout_path, stderr_path=stderr_path)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)


def test_env_hmac_secret_constant_name() -> None:
    assert getattr(server_mod, "ENV_HMAC_SECRET", None) == HMAC_ENV_NAME


def test_from_cli_and_env_reads_hmac_secret_and_preserves_whitespace_and_utf8() -> None:
    assert ServerConfig.from_cli_and_env(env={}).hmac_secret is None
    assert ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: ""}).hmac_secret is None
    assert ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: "plain-secret"}).hmac_secret == b"plain-secret"
    assert (
        ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: "  padded secret \t\n "}).hmac_secret
        == b"  padded secret \t\n "
    )
    assert ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: "   "}).hmac_secret == b"   "
    utf8_secret = "비밀-서명키-utf8"
    assert ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: utf8_secret}).hmac_secret == utf8_secret.encode("utf-8")


def _forbidden_secret_forms(secret_text: str) -> tuple[str, ...]:
    secret_bytes = secret_text.encode("utf-8")
    return (
        secret_text,
        secret_bytes.hex(),
        secret_bytes.hex().upper(),
        base64.b64encode(secret_bytes).decode("ascii"),
        base64.urlsafe_b64encode(secret_bytes).decode("ascii"),
    )


def test_server_config_repr_and_str_omit_hmac_secret() -> None:
    secret_text = f"HMAC-REPR-CANARY-{secrets.token_hex(12)}"
    direct = ServerConfig(hmac_secret=secret_text.encode("utf-8"))
    for text in (repr(direct), str(direct)):
        assert "hmac_secret" not in text
        for form in _forbidden_secret_forms(secret_text):
            assert form not in text
    from_env = ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: secret_text})
    assert from_env.hmac_secret == secret_text.encode("utf-8")
    for text in (repr(from_env), str(from_env)):
        assert "hmac_secret" not in text
        for form in _forbidden_secret_forms(secret_text):
            assert form not in text


def test_docengine_serve_enforces_hmac_secret_from_env(tmp_path: Path) -> None:
    secret_text = "  hmac-live-검증-키-18202  "
    secret_bytes = secret_text.encode("utf-8")
    stripped_bytes = secret_text.strip().encode("utf-8")
    sample_files = {"file": ("sample.txt", SAMPLE_TEXT.encode("utf-8"))}

    with _run_docengine_serve(tmp_path, {HMAC_ENV_NAME: secret_text}) as server:
        convert_url = f"{server.base_url}/v1/convert"

        status, raw = _http_post_multipart(convert_url, {"outputs": "markdown"}, sample_files)
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(convert_url, {"outputs": "markdown"}, sample_files, signature="short")
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(convert_url, {"outputs": "markdown"}, sample_files, signature="0" * 64)
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(convert_url, {"outputs": "markdown"}, sample_files, signature="\xe9" * 64)
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(
            convert_url, {"outputs": "markdown"}, sample_files, sign_secret=stripped_bytes
        )
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(convert_url, {"outputs": "markdown"}, sample_files, sign_secret=secret_bytes)
        assert status == 200
        assert "HMAC 실서버 검증 본문" in raw.decode("utf-8")

        status, canonical_bytes = _http_post_multipart(
            convert_url, {"outputs": "canonical"}, sample_files, sign_secret=secret_bytes
        )
        assert status == 200

        jobs_url = f"{server.base_url}/v1/jobs"
        status, raw = _http_post_multipart(jobs_url, {"outputs": "markdown"}, sample_files)
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(jobs_url, {"outputs": "markdown"}, sample_files, signature="f" * 64)
        assert status == 401
        assert json.loads(raw)["error"] == "UNAUTHORIZED"

        status, raw = _http_post_multipart(jobs_url, {"outputs": "markdown"}, sample_files, sign_secret=secret_bytes)
        assert status == 202
        assert json.loads(raw)["job_id"]

        canonical_files = {"canonical": ("canonical.json", canonical_bytes)}
        for endpoint, fields in (
            ("/v1/render", {"page": "1", "format": "html"}),
            ("/v1/locate", {"query": json.dumps({"op": "find_text", "phrase": "HMAC"})}),
        ):
            endpoint_url = f"{server.base_url}{endpoint}"
            status, raw = _http_post_multipart(endpoint_url, fields, canonical_files)
            assert status == 401
            assert json.loads(raw)["error"] == "UNAUTHORIZED"

            status, raw = _http_post_multipart(endpoint_url, fields, canonical_files, signature="a" * 64)
            assert status == 401
            assert json.loads(raw)["error"] == "UNAUTHORIZED"

            status, _ = _http_post_multipart(endpoint_url, fields, canonical_files, sign_secret=secret_bytes)
            assert status == 200


@pytest.mark.parametrize("secret_env", [None, ""])
def test_docengine_serve_allows_unsigned_when_hmac_secret_unset_or_empty(
    tmp_path: Path, secret_env: str | None
) -> None:
    sample_files = {"file": ("unsigned.txt", "무서명 허용 본문\n".encode())}
    with _run_docengine_serve(tmp_path, {HMAC_ENV_NAME: secret_env}) as server:
        status, raw = _http_post_multipart(f"{server.base_url}/v1/convert", {"outputs": "markdown"}, sample_files)
        assert status == 200
        assert "무서명 허용 본문" in raw.decode("utf-8")


@pytest.mark.parametrize("log_format", ["json", "text"])
def test_docengine_serve_never_leaks_hmac_secret_in_logs_health_metrics_or_errors(
    tmp_path: Path, log_format: str
) -> None:
    secret_text = f"HMAC-CANARY-{secrets.token_hex(16)}"
    secret_bytes = secret_text.encode("utf-8")
    forbidden = _forbidden_secret_forms(secret_text)
    sample_files = {"file": ("sample.txt", SAMPLE_TEXT.encode("utf-8"))}
    observed_bodies: dict[str, str] = {}

    with _run_docengine_serve(
        tmp_path,
        {HMAC_ENV_NAME: secret_text, "DOCENGINE_LOG_FORMAT": log_format},
    ) as server:
        status, health_raw = _http_get(f"{server.base_url}/v1/health")
        assert status == 200
        observed_bodies["health"] = health_raw.decode("utf-8", errors="replace")

        _, ready_raw = _http_get(f"{server.base_url}/v1/ready")
        observed_bodies["ready"] = ready_raw.decode("utf-8", errors="replace")

        status, metrics_before_raw = _http_get(f"{server.base_url}/metrics")
        assert status == 200
        observed_bodies["metrics_before"] = metrics_before_raw.decode("utf-8", errors="replace")

        sample_body, _ = _multipart_body({"outputs": "markdown"}, sample_files)
        expected_convert_digest = hmac.new(secret_bytes, sample_body, hashlib.sha256).hexdigest()

        status, unsigned_raw = _http_post_multipart(
            f"{server.base_url}/v1/convert", {"outputs": "markdown"}, sample_files
        )
        assert status == 401
        observed_bodies["convert_401_unsigned"] = unsigned_raw.decode("utf-8", errors="replace")

        status, bad_sig_raw = _http_post_multipart(
            f"{server.base_url}/v1/convert", {"outputs": "markdown"}, sample_files, signature="deadbeef" * 8
        )
        assert status == 401
        observed_bodies["convert_401_wrong_sig"] = bad_sig_raw.decode("utf-8", errors="replace")

        status, bad_req_raw = _http_post_multipart(
            f"{server.base_url}/v1/convert",
            {"outputs": "package", "key": "zz"},
            sample_files,
            sign_secret=secret_bytes,
        )
        assert status == 400
        observed_bodies["convert_400_bad_request"] = bad_req_raw.decode("utf-8", errors="replace")

        status, unsupported_raw = _http_post_multipart(
            f"{server.base_url}/v1/convert",
            {"outputs": "unknown_output"},
            sample_files,
            sign_secret=secret_bytes,
        )
        assert status == 415
        observed_bodies["convert_415_unsupported"] = unsupported_raw.decode("utf-8", errors="replace")

        status, ok_raw = _http_post_multipart(
            f"{server.base_url}/v1/convert",
            {"outputs": "markdown"},
            sample_files,
            sign_secret=secret_bytes,
        )
        assert status == 200
        observed_bodies["convert_200"] = ok_raw.decode("utf-8", errors="replace")

        status, jobs_401_raw = _http_post_multipart(
            f"{server.base_url}/v1/jobs", {"outputs": "markdown"}, sample_files, signature="1" * 64
        )
        assert status == 401
        observed_bodies["jobs_401_wrong_sig"] = jobs_401_raw.decode("utf-8", errors="replace")

        status, metrics_after_raw = _http_get(f"{server.base_url}/metrics")
        assert status == 200
        observed_bodies["metrics_after"] = metrics_after_raw.decode("utf-8", errors="replace")

        stdout_path = server.stdout_path
        stderr_path = server.stderr_path

    stdout_text = stdout_path.read_text(encoding="utf-8", errors="replace")
    stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace")
    combined_logs = stdout_text + "\n" + stderr_text

    assert "Application startup complete" in combined_logs or "Uvicorn running" in combined_logs
    assert "/v1/health" in stderr_text
    assert "/v1/convert" in stderr_text
    assert "UNAUTHORIZED" in stderr_text
    assert "BAD_REQUEST" in stderr_text
    assert 'code="UNAUTHORIZED"' in observed_bodies["metrics_after"]

    forbidden_all = (*forbidden, expected_convert_digest, expected_convert_digest.upper())
    observed_bodies["stdout"] = stdout_text
    observed_bodies["stderr"] = stderr_text
    for source_name, content in observed_bodies.items():
        for form in forbidden_all:
            assert form not in content, f"{source_name}에 비밀 값 또는 기대 서명 표현이 노출됐다"


def test_cli_serve_invalid_config_error_does_not_leak_hmac_secret(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    secret_text = f"HMAC-STARTUP-ERR-{secrets.token_hex(12)}"
    monkeypatch.setenv(HMAC_ENV_NAME, secret_text)
    monkeypatch.setenv("DOCENGINE_SERVER_MAX_ACTIVE", "0")
    assert cli.main(["serve"]) == 2
    captured = capsys.readouterr()
    assert captured.err.strip()
    for form in _forbidden_secret_forms(secret_text):
        assert form not in captured.out
        assert form not in captured.err


def test_from_cli_and_env_rejects_non_utf8_hmac_secret_without_leaking_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_secret = "canary-pre-\udcff-canary-post"
    leaked_markers = ("canary-pre", "canary-post", "udcff", "surrogate", "position", "11")
    with pytest.raises(ValueError) as exc_info:
        ServerConfig.from_cli_and_env(env={HMAC_ENV_NAME: bad_secret})
    message = str(exc_info.value)
    assert HMAC_ENV_NAME in message
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__suppress_context__ is True
    for marker in leaked_markers:
        assert marker not in message

    monkeypatch.setattr(os, "environ", {**os.environ, HMAC_ENV_NAME: bad_secret})
    assert cli.main(["serve"]) == 2
    captured = capsys.readouterr()
    assert HMAC_ENV_NAME in captured.err
    for marker in leaked_markers:
        assert marker not in captured.err
        assert marker not in captured.out


def _asgi_post(app: Any, path: str, body: bytes, headers: list[tuple[bytes, bytes]]) -> tuple[int, bytes]:
    sent = False
    status_code = 0
    response_body = bytearray()

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            response_body.extend(message.get("body") or b"")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 80),
    }

    async def run_request() -> None:
        try:
            await app(scope, receive, send)
        except Exception:
            # ASGI ServerErrorMiddleware는 500 응답을 보낸 뒤 예외를 다시 올린다.
            if status_code == 0:
                raise

    asyncio.run(run_request())
    return status_code, bytes(response_body)


def test_non_ascii_signature_header_returns_401_instead_of_500() -> None:
    app = create_app(ServerConfig(hmac_secret=b"non-ascii-sig-secret"))
    body, content_type = _multipart_body({"outputs": "markdown"}, {"file": ("sample.txt", SAMPLE_TEXT.encode())})
    status, raw = _asgi_post(
        app,
        "/v1/convert",
        body,
        [(b"content-type", content_type.encode("ascii")), (b"x-docengine-signature", b"\xe9" * 64)],
    )
    assert status == 401
    assert json.loads(raw)["error"] == "UNAUTHORIZED"


def test_worker_pool_strips_hmac_secret_from_worker_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    secret_text = f"HMAC-POOL-CANARY-{secrets.token_hex(12)}"
    monkeypatch.setenv(HMAC_ENV_NAME, secret_text)
    pool = WorkerPool(1)
    pool.start()
    try:
        handle = pool.call(os.getenv, (HMAC_ENV_NAME,), None)
        try:
            assert handle.result() is None
        finally:
            handle.close()
    finally:
        pool.close()


def test_docengine_serve_worker_process_environ_excludes_hmac_secret(tmp_path: Path) -> None:
    secret_text = f"HMAC-PROC-CANARY-{secrets.token_hex(12)}"
    secret_bytes = secret_text.encode("utf-8")
    sample_files = {"file": ("sample.txt", SAMPLE_TEXT.encode())}

    with _run_docengine_serve(
        tmp_path,
        {HMAC_ENV_NAME: secret_text, "DOCENGINE_LOG_FORMAT": "json"},
    ) as server:
        status, _ = _http_post_multipart(
            f"{server.base_url}/v1/convert",
            {"outputs": "markdown"},
            sample_files,
            sign_secret=secret_bytes,
        )
        assert status == 200

        worker_pid: int | None = None
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and worker_pid is None:
            for line in server.stderr_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.startswith("{"):
                    continue
                record = json.loads(line)
                if record.get("path") == "/v1/convert" and isinstance(record.get("worker_pid"), int):
                    worker_pid = record["worker_pid"]
                    break
            if worker_pid is None:
                time.sleep(0.05)
        assert worker_pid is not None

        if sys.platform.startswith("linux"):
            parent_env = Path(f"/proc/{server.pid}/environ").read_bytes()
            assert f"{HMAC_ENV_NAME}=".encode() in parent_env
            worker_env = Path(f"/proc/{worker_pid}/environ").read_bytes()
            assert HMAC_ENV_NAME.encode() not in worker_env
            assert secret_bytes not in worker_env
