"""REQ-SRV-035: /metrics 운영 지표 — 오류 코드별 실패 수·지연 히스토그램·대기 분리·작업·작업자 교체·RSS."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import signal
import sys
import time
from typing import Any

from starlette.testclient import TestClient

from docengine.server import Gate, ServerConfig, create_app

_METRIC_LINE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*(?:\{[^}]*\})?)\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)$")


def _parse_metrics(text: str) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _METRIC_LINE.match(stripped)
        if match:
            parsed[match.group(1)] = float(match.group(2))
    return parsed


def _wait_until(condition: Any, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.02)


def test_req_srv_035_metrics_expose_http_requests_errors_and_exclude_preadmission_from_histogram() -> None:
    app = create_app(
        ServerConfig(
            max_active=1,
            max_waiting=0,
            max_request_bytes=4096,
            hmac_secret=b"secret-metrics",
            ready_interval_seconds=3600.0,
        )
    )
    with TestClient(app) as client:
        # 1) 401 UNAUTHORIZED (입장 전 거절 -> 히스토그램 미포함, errors_total 포함)
        r401 = client.post("/v1/convert", files={"file": ("a.txt", b"hello\n")}, data={"outputs": "markdown"})
        assert r401.status_code == 401

        # 2) 413 TOO_LARGE (입장 전 거절 -> 히스토그램 미포함, errors_total 포함)
        r413 = client.post("/v1/convert", files={"file": ("big.txt", b"x" * 6000)}, data={"outputs": "markdown"})
        assert r413.status_code == 413

        metrics_after_rejects = _parse_metrics(client.get("/metrics").text)
        assert metrics_after_rejects['docengine_errors_total{endpoint="/v1/convert",code="UNAUTHORIZED"}'] == 1.0
        assert metrics_after_rejects['docengine_errors_total{endpoint="/v1/convert",code="TOO_LARGE"}'] == 1.0
        assert (
            metrics_after_rejects['docengine_http_requests_total{endpoint="/v1/convert",format="unknown",status="401"}']
            == 1.0
        )
        assert (
            metrics_after_rejects['docengine_http_requests_total{endpoint="/v1/convert",format="unknown",status="413"}']
            == 1.0
        )
        # 입장 전 거절(401·413)은 지연 히스토그램에 들어가지 않아야 한다(B-12 (3)).
        hist_counts = [
            v for k, v in metrics_after_rejects.items() if k.startswith("docengine_request_duration_seconds_count")
        ]
        assert sum(hist_counts) == 0.0

    # 3) 503 BUSY + 정상 변환 + 변환 실패(422 CORRUPT)
    app2 = create_app(ServerConfig(max_active=1, max_waiting=0, ready_interval_seconds=3600.0))
    gate: Gate = app2.state.gate
    with TestClient(app2) as client:
        with gate.slot():
            r503 = client.post("/v1/convert", files={"file": ("a.txt", b"hi\n")}, data={"outputs": "markdown"})
            assert r503.status_code == 503

        m_after_503 = _parse_metrics(client.get("/metrics").text)
        assert m_after_503['docengine_errors_total{endpoint="/v1/convert",code="BUSY"}'] == 1.0
        assert sum(v for k, v in m_after_503.items() if k.startswith("docengine_request_duration_seconds_count")) == 0.0

        ok = client.post("/v1/convert", files={"file": ("ok.txt", b"hello\n")}, data={"outputs": "markdown"})
        assert ok.status_code == 200
        bad = client.post("/v1/convert", files={"file": ("bad.pdf", b"%PDF-1.4\nbroken")}, data={"outputs": "markdown"})
        assert bad.status_code == 422

        text = client.get("/metrics").text
        m = _parse_metrics(text)
        # 기존 호환 지표 유지
        assert m['docengine_requests_total{format="txt"}'] == 1.0
        assert m["docengine_failures_total"] == 2.0
        assert m["docengine_queue_length"] == m["docengine_active"] + m["docengine_waiting"]
        # 새 라벨 지표
        assert m['docengine_http_requests_total{endpoint="/v1/convert",format="txt",status="200"}'] == 1.0
        assert m['docengine_errors_total{endpoint="/v1/convert",code="CORRUPT"}'] == 1.0
        # 히스토그램 버킷(0.1~600, +Inf)과 단조 증가 확인
        assert "# TYPE docengine_request_duration_seconds histogram" in text
        assert m['docengine_request_duration_seconds_count{endpoint="/v1/convert",format="txt"}'] == 1.0
        assert (
            m['docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="txt",le="0.1"}']
            <= m['docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="txt",le="600"}']
        )
        assert (
            m['docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="txt",le="+Inf"}']
            == m['docengine_request_duration_seconds_count{endpoint="/v1/convert",format="txt"}']
        )


def test_req_srv_035_metrics_expose_active_waiting_jobs_store_bytes_ready_and_rss() -> None:
    app = create_app(ServerConfig(max_active=2, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        _wait_until(lambda: client.get("/v1/ready").status_code == 200)
        submit = client.post("/v1/jobs", files={"file": ("m.txt", b"hello metrics\n")}, data={"outputs": "markdown"})
        assert submit.status_code == 202
        urls = submit.json()
        _wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "succeeded")

        m = _parse_metrics(client.get("/metrics").text)
        assert m["docengine_ready"] == 1.0
        assert m["docengine_active"] == 0.0
        assert m["docengine_waiting"] == 0.0
        assert m["docengine_queue_length"] == 0.0
        assert m['docengine_jobs{state="succeeded"}'] == 1.0
        assert m['docengine_jobs{state="queued"}'] == 0.0
        assert m['docengine_jobs{state="running"}'] == 0.0
        assert m["docengine_job_store_bytes"] > 0.0
        assert m['docengine_request_duration_seconds_count{endpoint="/v1/jobs",format="txt"}'] == 1.0
        if sys.platform.startswith("linux"):
            assert m["docengine_server_rss_bytes"] > 0.0

        # 삭제 후 보관 바이트 0, 상태 게이지 반영
        assert client.delete(urls["status_url"]).status_code == 200
        m2 = _parse_metrics(client.get("/metrics").text)
        assert m2["docengine_job_store_bytes"] == 0.0
        assert m2['docengine_jobs{state="deleted"}'] == 1.0


def test_req_srv_035_metrics_expose_worker_recycles_by_reason_and_start_failures() -> None:
    app = create_app(ServerConfig(max_active=1, max_jobs_per_worker=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        _wait_until(lambda: app.state.pool.snapshot().workers_idle == 1)
        # 1) max_jobs 교체
        r = client.post("/v1/convert", files={"file": ("a.txt", b"hi\n")}, data={"outputs": "markdown"})
        assert r.status_code == 200
        _wait_until(lambda: app.state.pool.snapshot().workers_idle == 1)
        m1 = _parse_metrics(client.get("/metrics").text)
        assert m1['docengine_worker_recycles_total{reason="max_jobs"}'] >= 1.0
        assert m1["docengine_worker_start_failures_total"] == 0.0

        # 2) 유휴 작업자 강제 종료(SIGKILL) -> idle_dead 교체
        if hasattr(signal, "SIGKILL"):
            pid = app.state.pool.worker_pids()[0]
            os.kill(pid, signal.SIGKILL)
            _wait_until(
                lambda: app.state.pool.snapshot().workers_idle == 1 and app.state.pool.worker_pids()[0] != pid,
                timeout=15.0,
            )
            m2 = _parse_metrics(client.get("/metrics").text)
            assert m2['docengine_worker_recycles_total{reason="idle_dead"}'] >= 1.0

        # 3) 작업자 시작 실패 3회 -> docengine_worker_start_failures_total >= 3 및 docengine_ready == 0
        app.state.pool.set_worker_command_factory(lambda _fds: [sys.executable, "-c", "import sys; sys.exit(1)"])
        if hasattr(signal, "SIGKILL"):
            os.kill(app.state.pool.worker_pids()[0], signal.SIGKILL)
            _wait_until(lambda: not app.state.pool.is_ready, timeout=15.0)
            m3 = _parse_metrics(client.get("/metrics").text)
            assert m3["docengine_worker_start_failures_total"] >= 3.0
            assert m3["docengine_ready"] == 0.0
            app.state.pool.set_worker_command_factory(None)
            _wait_until(lambda: app.state.pool.is_ready, timeout=15.0)


def test_req_srv_035_legacy_duration_matches_154e789_and_cancelled_job_excluded_from_histogram() -> None:
    """S1·m2·m3: 기존 호환 지표는 154e789(/v1/convert 기준)를 유지하고, 새 히스토그램은 입장 전 거절·취소 작업을 뺀다."""
    secret = b"k" * 32
    app = create_app(
        ServerConfig(
            max_active=1,
            max_waiting=0,
            max_request_bytes=4096,
            hmac_secret=secret,
            ready_interval_seconds=3600.0,
        )
    )

    def post_signed(
        client: TestClient,
        path: str,
        files: dict[str, tuple[str, bytes]],
        data: dict[str, str],
        *,
        sign: bool = True,
    ) -> Any:
        req = client.build_request("POST", path, files=files, data=data)
        body = req.read()
        headers = dict(req.headers)
        if sign:
            headers["x-docengine-signature"] = hmac.new(secret, body, hashlib.sha256).hexdigest()
        return client.post(path, content=body, headers=headers)

    with TestClient(app) as client:
        # /v1/convert try 진입 7건: 200, 400, 415, 413, 401, 422, 입장 대기열 503
        assert (
            post_signed(client, "/v1/convert", {"file": ("a.txt", b"hello\n")}, {"outputs": "markdown"}).status_code
            == 200
        )
        assert (
            post_signed(
                client, "/v1/convert", {"file": ("b.txt", b"hello\n")}, {"outputs": "markdown", "key": "zz"}
            ).status_code
            == 400
        )
        assert (
            post_signed(client, "/v1/convert", {"file": ("c.txt", b"hello\n")}, {"outputs": "nope"}).status_code == 415
        )
        assert (
            post_signed(client, "/v1/convert", {"file": ("d.txt", b"x" * 8000)}, {"outputs": "markdown"}).status_code
            == 413
        )
        assert (
            post_signed(
                client, "/v1/convert", {"file": ("e.txt", b"hello\n")}, {"outputs": "markdown"}, sign=False
            ).status_code
            == 401
        )
        assert (
            post_signed(
                client, "/v1/convert", {"file": ("f.pdf", b"%PDF-1.4\nbroken")}, {"outputs": "markdown"}
            ).status_code
            == 422
        )
        gate: Gate = app.state.gate
        with gate.slot():
            assert (
                post_signed(client, "/v1/convert", {"file": ("g.txt", b"busy\n")}, {"outputs": "markdown"}).status_code
                == 503
            )

        # /v1/jobs 성공 1건: 기존 요약·카운터에 섞이지 않고 새 히스토그램에만 들어간다.
        j_ok = post_signed(client, "/v1/jobs", {"file": ("ok.txt", b"job ok\n")}, {"outputs": "markdown"})
        assert j_ok.status_code == 202
        _wait_until(lambda: client.get(j_ok.json()["status_url"]).json()["status"] == "succeeded")

        # drain 중 503(try 진입 전 반환)은 154e789와 같이 docengine_duration_seconds에 세지 않는다.
        app.state.begin_drain()
        assert (
            post_signed(client, "/v1/convert", {"file": ("h.txt", b"drain\n")}, {"outputs": "markdown"}).status_code
            == 503
        )

        m = _parse_metrics(client.get("/metrics").text)
        assert m["docengine_duration_seconds_count"] == 7.0
        assert m['docengine_requests_total{format="txt"}'] == 1.0
        assert m["docengine_failures_total"] == 4.0
        convert_hist = sum(
            v for k, v in m.items() if k.startswith('docengine_request_duration_seconds_count{endpoint="/v1/convert"')
        )
        assert convert_hist == 2.0
        jobs_hist = sum(
            v for k, v in m.items() if k.startswith('docengine_request_duration_seconds_count{endpoint="/v1/jobs"')
        )
        assert jobs_hist == 1.0

    # 실행 중 취소된 작업은 새 히스토그램에 들어가지 않는다(m3).
    cancel_app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    slow = ("a,b,c,d\n" + "1,2,3,4\n" * 45000).encode("utf-8")
    with TestClient(cancel_app) as client:
        sub = client.post("/v1/jobs", files={"file": ("run.csv", slow)}, data={"outputs": "markdown"})
        assert sub.status_code == 202
        urls = sub.json()
        _wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "running")
        assert client.delete(urls["status_url"]).status_code == 200
        _wait_until(lambda: cancel_app.state.pool.snapshot().workers_idle == 1)
        m_cancel = _parse_metrics(client.get("/metrics").text)
        cancel_hist = sum(
            v
            for k, v in m_cancel.items()
            if k.startswith('docengine_request_duration_seconds_count{endpoint="/v1/jobs"')
        )
        assert cancel_hist == 0.0
        assert m_cancel["docengine_duration_seconds_count"] == 0.0
