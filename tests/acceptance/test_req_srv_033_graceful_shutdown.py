"""REQ-SRV-033: SIGTERM 정상 종료(drain) — /v1/ready 503·새 요청 503 거절·진행 중 요청 완료·자손 프로세스 0."""

from __future__ import annotations

import io
import json
import os
import signal
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import psutil

from docengine.bench.perf import _multipart


def wait_until(condition: Any, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.01)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_get(url: str, timeout: float = 5.0) -> tuple[int, dict[str, Any]]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def _http_post_multipart(
    url: str,
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes]],
    timeout: float = 30.0,
) -> tuple[int, dict[str, str], bytes]:
    body, content_type = _multipart(fields, files)
    req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), err.read()


def _descendant_pids(root_pid: int) -> set[int]:
    try:
        proc = psutil.Process(root_pid)
        return {child.pid for child in proc.children(recursive=True)}
    except psutil.Error:
        return set()


def _assert_pids_dead(pids: set[int], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        alive: list[int] = []
        for pid in pids:
            try:
                p = psutil.Process(pid)
                if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                    alive.append(pid)
            except psutil.NoSuchProcess:
                continue
            except psutil.Error:
                continue
        if not alive:
            return
        time.sleep(0.05)
    raise AssertionError(f"종료 뒤에도 살아 있는 자손 프로세스가 남았다: {alive}")


def _csv_bytes(rows: int) -> bytes:
    return ("a,b,c,d\n" + "1,drain,test,2\n" * rows).encode("utf-8")


def test_req_srv_033_sigterm_drains_in_flight_rejects_new_with_503_and_leaves_zero_descendants() -> None:
    """SIGTERM을 받으면 /v1/ready 503, 새 convert/render 503(BUSY·Retry-After), 진행 중 요청은 끝까지 200, 종료 뒤 자손 0."""
    if not hasattr(signal, "SIGTERM"):
        return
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
            "2",
            "--timeout-seconds",
            "30",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=os.environ.copy(),
    )
    observed_children: set[int] = set()
    try:
        wait_until(lambda: _safe_ready_status(base) == 200, timeout=30.0)
        observed_children |= _descendant_pids(proc.pid)
        assert len(observed_children) >= 2, f"미리 띄운 작업자 풀이 보이지 않는다: {observed_children}"

        # ~2.0초 걸리는 실제 패키지 변환 요청을 진행 중 상태로 띄운다.
        in_flight_data = _csv_bytes(25000)
        in_flight_result: dict[str, Any] = {}

        def run_in_flight() -> None:
            status, headers, body = _http_post_multipart(
                f"{base}/v1/convert",
                {"outputs": "package"},
                {"file": ("inflight.csv", in_flight_data)},
                timeout=30.0,
            )
            in_flight_result["status"] = status
            in_flight_result["headers"] = headers
            in_flight_result["body"] = body

        client_thread = threading.Thread(target=run_in_flight)
        client_thread.start()
        # 요청이 서버에 도착해 작업자 실행에 들어갈 때까지 잠시 기다린다.
        time.sleep(0.35)
        observed_children |= _descendant_pids(proc.pid)

        # SIGTERM 전송 -> 즉시 drain 상태로 들어가야 한다.
        proc.send_signal(signal.SIGTERM)
        wait_until(lambda: _safe_ready_status(base) == 503, timeout=5.0)

        ready_status, ready_body = _http_get(f"{base}/v1/ready")
        assert ready_status == 503
        assert ready_body["ready"] is False
        assert ready_body["draining"] is True

        # drain 중 새 /v1/convert는 503(BUSY, Retry-After)로 거절한다.
        conv_status, conv_headers, conv_body = _http_post_multipart(
            f"{base}/v1/convert",
            {"outputs": "markdown"},
            {"file": ("new.txt", b"rejected\n")},
            timeout=5.0,
        )
        assert conv_status == 503, (conv_status, conv_body)
        assert json.loads(conv_body.decode("utf-8"))["error"] == "BUSY"
        assert "Retry-After" in conv_headers or "retry-after" in {k.lower() for k in conv_headers}

        # drain 중 새 /v1/render도 503(BUSY, Retry-After)로 거절한다.
        render_status, render_headers, render_body = _http_post_multipart(
            f"{base}/v1/render",
            {"page": "1", "format": "svg"},
            {"canonical": ("c.json", b"{}")},
            timeout=5.0,
        )
        assert render_status == 503, (render_status, render_body)
        assert json.loads(render_body.decode("utf-8"))["error"] == "BUSY"
        assert "Retry-After" in render_headers or "retry-after" in {k.lower() for k in render_headers}

        # 진행 중이던 패키지 요청은 끝까지 200과 완결 패키지를 받아야 한다.
        client_thread.join(timeout=30.0)
        assert in_flight_result.get("status") == 200, in_flight_result
        with tarfile.open(fileobj=io.BytesIO(in_flight_result["body"])) as archive:
            names = set(archive.getnames())
        assert "head.json" in names and "complete.json" in names

        # 서버가 스스로 종료하고 자손 프로세스가 0이어야 한다.
        proc.wait(timeout=15.0)
        _assert_pids_dead(observed_children)
        assert _descendant_pids(proc.pid) == set()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)


def test_req_srv_033_sigterm_stops_stuck_request_after_drain_timeout_with_zero_descendants() -> None:
    """진행 중 요청이 drain_seconds 안에 끝나지 않으면 시간 만료 뒤 중단하고 자손 0으로 종료한다."""
    if not hasattr(signal, "SIGTERM"):
        return
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    serve_code = (
        "import uvicorn; "
        "from docengine.server import ServerConfig, create_app; "
        f"app = create_app(ServerConfig(max_active=1, timeout_seconds=30.0, drain_seconds=1.0, ready_interval_seconds=3600.0)); "
        f"uvicorn.run(app, host='127.0.0.1', port={port}, log_level='critical')"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", serve_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=os.environ.copy(),
    )
    observed_children: set[int] = set()
    try:
        wait_until(lambda: _safe_ready_status(base) == 200, timeout=30.0)
        observed_children |= _descendant_pids(proc.pid)
        assert len(observed_children) >= 1

        # ~4.5초 걸리는 요청을 시작해 drain_seconds(1.0초)를 넘게 만든다.
        slow_data = _csv_bytes(60000)
        outcome: dict[str, Any] = {}

        def send_slow() -> None:
            try:
                status, _headers, body = _http_post_multipart(
                    f"{base}/v1/convert",
                    {"outputs": "markdown"},
                    {"file": ("slow.csv", slow_data)},
                    timeout=15.0,
                )
                outcome["status"] = status
                outcome["body"] = body
            except (OSError, urllib.error.URLError) as err:
                outcome["error"] = repr(err)

        req_thread = threading.Thread(target=send_slow)
        req_thread.start()
        time.sleep(0.35)
        observed_children |= _descendant_pids(proc.pid)

        sent_at = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10.0)
        elapsed = time.monotonic() - sent_at
        # timeout_seconds(30초)를 기다리지 않고 drain_seconds(1초) 근처에서 끝나야 한다.
        assert elapsed < 8.0, f"drain_seconds=1.0인데 종료에 {elapsed:.2f}초 걸렸다"

        req_thread.join(timeout=5.0)
        _assert_pids_dead(observed_children)
        assert _descendant_pids(proc.pid) == set()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)


def _safe_ready_status(base: str) -> int | None:
    try:
        status, _body = _http_get(f"{base}/v1/ready", timeout=2.0)
        return status
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return None
