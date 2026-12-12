"""REQ-SRV-034: 비동기 작업 API(/v1/jobs) — 제출·상태·결과·취소·보관 상한·우선 배정·SIGTERM·디스크 미기록."""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import psutil
import pytest
from starlette.testclient import TestClient
from test_req_srv_020_server import hwp_bytes

from docengine.bench.perf import _multipart
from docengine.package import decrypt_package, verify_package
from docengine.server import ServerConfig, create_app

HEX_OR_URLSAFE_128BIT = re.compile(r"^[A-Za-z0-9_-]{22,128}$")


def wait_until(condition: Any, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.02)


def _csv_bytes(rows: int) -> bytes:
    return ("a,b,c,d\n" + "1,job,test,2\n" * rows).encode("utf-8")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_json(
    method: str,
    url: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()), json.loads(err.read().decode("utf-8"))


def _descendant_pids(root_pid: int) -> set[int]:
    try:
        return {child.pid for child in psutil.Process(root_pid).children(recursive=True)}
    except psutil.Error:
        return set()


@pytest.mark.corpus
def test_req_srv_034_submit_poll_result_matches_convert_and_uses_unpredictable_id() -> None:
    app = create_app(ServerConfig(max_active=2, ready_interval_seconds=3600.0))
    source = hwp_bytes()
    with TestClient(app) as client:
        sync_md = client.post("/v1/convert", files={"file": ("sample.hwp", source)}, data={"outputs": "markdown"})
        assert sync_md.status_code == 200

        submit = client.post("/v1/jobs", files={"file": ("sample.hwp", source)}, data={"outputs": "markdown"})
        assert submit.status_code == 202, submit.text
        created = submit.json()
        job_id = created["job_id"]
        assert HEX_OR_URLSAFE_128BIT.fullmatch(job_id)
        assert len(job_id) >= 32  # 128비트 이상 난수(hex 32자 이상)
        assert created["status_url"] == f"/v1/jobs/{job_id}"
        assert created["result_url"] == f"/v1/jobs/{job_id}/result"

        submit2 = client.post("/v1/jobs", files={"file": ("sample.hwp", source)}, data={"outputs": "package"})
        assert submit2.status_code == 202
        job_id2 = submit2.json()["job_id"]
        assert job_id2 != job_id

        wait_until(lambda: client.get(created["status_url"]).json()["status"] == "succeeded")
        status_body = client.get(created["status_url"]).json()
        assert status_body["job_id"] == job_id
        assert status_body["status"] == "succeeded"
        assert status_body["created_at"] and status_body["started_at"] and status_body["finished_at"]
        assert status_body["expires_at"]
        assert status_body["error"] is None

        result = client.get(created["result_url"])
        assert result.status_code == 200
        assert result.headers["content-type"] == sync_md.headers["content-type"]
        assert result.content == sync_md.content

        # 패키지 암호화 출력도 /v1/convert와 같은 규칙으로 동작한다.
        key = bytes(range(32))
        enc_submit = client.post(
            "/v1/jobs",
            files={"file": ("sample.hwp", source)},
            data={"outputs": "package", "key": key.hex()},
        )
        assert enc_submit.status_code == 202
        enc_urls = enc_submit.json()
        wait_until(lambda: client.get(enc_urls["status_url"]).json()["status"] == "succeeded")
        enc_result = client.get(enc_urls["result_url"])
        assert enc_result.status_code == 200
        assert enc_result.headers["content-type"] == "application/x-tar"
        with tarfile.open(fileobj=io.BytesIO(enc_result.content)) as archive:
            sealed = [(m.name, archive.extractfile(m).read()) for m in archive.getmembers()]  # type: ignore[union-attr]
        verify_package(decrypt_package(sealed, key))

        # 완료된 작업은 민감 입력(암호·키·파일 이름·원본 바이트)을 메모리에 남기지 않는다(m4).
        enc_record = app.state.jobs._jobs[enc_urls["job_id"]]
        assert enc_record.password is None
        assert enc_record.package_key is None
        assert enc_record.filename == ""
        assert enc_record.input_bytes is None

        # 모르는 id는 404와 작업 상태 본문(not_found)을 돌려준다.
        unknown = client.get("/v1/jobs/00000000000000000000000000000000")
        assert unknown.status_code == 404
        assert unknown.json()["status"] == "not_found"
        assert unknown.json()["job_id"] == "00000000000000000000000000000000"

    # 새 서버 인스턴스(재시작)에는 이전 작업이 남지 않고 404다.
    fresh_app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(fresh_app) as fresh_client:
        assert fresh_client.get(f"/v1/jobs/{job_id}").status_code == 404
        assert fresh_client.get(f"/v1/jobs/{job_id}/result").status_code == 404


def test_req_srv_034_hmac_and_input_validation_match_convert() -> None:
    secret = b"jobs-hmac-secret"
    app = create_app(ServerConfig(max_active=1, hmac_secret=secret, max_request_bytes=64 * 1024))
    with TestClient(app) as client:
        req = client.build_request(
            "POST", "/v1/jobs", files={"file": ("a.txt", b"hello\n")}, data={"outputs": "markdown"}
        )
        body = req.read()
        assert client.send(req).status_code == 401

        sig = hmac.new(secret, body, hashlib.sha256).hexdigest()
        ok = client.post("/v1/jobs", content=body, headers={**dict(req.headers), "x-docengine-signature": sig})
        assert ok.status_code == 202

        bad_key_req = client.build_request(
            "POST", "/v1/jobs", files={"file": ("a.txt", b"hello\n")}, data={"outputs": "package", "key": "not-hex"}
        )
        bad_key_body = bad_key_req.read()
        bad_key_sig = hmac.new(secret, bad_key_body, hashlib.sha256).hexdigest()
        bad_key_resp = client.post(
            "/v1/jobs",
            content=bad_key_body,
            headers={**dict(bad_key_req.headers), "x-docengine-signature": bad_key_sig},
        )
        assert (bad_key_resp.status_code, bad_key_resp.json()["error"]) == (400, "BAD_REQUEST")

        too_big = client.post("/v1/jobs", files={"file": ("big.txt", b"x" * (70 * 1024))})
        assert (too_big.status_code, too_big.json()["error"]) == (413, "TOO_LARGE")


def test_req_srv_034_result_is_409_while_running_and_returns_error_when_failed() -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    slow_csv = _csv_bytes(25000)
    with TestClient(app) as client:
        submit = client.post("/v1/jobs", files={"file": ("slow.csv", slow_csv)}, data={"outputs": "markdown"})
        assert submit.status_code == 202
        urls = submit.json()
        early = client.get(urls["result_url"])
        assert early.status_code == 409
        assert early.json()["status"] in ("queued", "running")
        assert early.json()["job_id"] == urls["job_id"]

        wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "succeeded")
        assert client.get(urls["result_url"]).status_code == 200

        bad = client.post(
            "/v1/jobs",
            files={"file": ("broken.pdf", b"%PDF-1.4\ncorrupt body")},
            data={"outputs": "markdown"},
        )
        assert bad.status_code == 202
        bad_urls = bad.json()
        wait_until(lambda: client.get(bad_urls["status_url"]).json()["status"] == "failed")
        bad_status = client.get(bad_urls["status_url"]).json()
        assert bad_status["error"]["error"] == "CORRUPT"
        assert bad_status["error"]["message"]
        bad_result = client.get(bad_urls["result_url"])
        assert bad_result.status_code == 422
        assert bad_result.json()["error"] == "CORRUPT"
        # 완료된 작업 삭제와 실패 작업 종료 뒤에는 보관 총량이 0으로 돌아온다(O3).
        assert client.delete(urls["status_url"]).status_code == 200
        assert app.state.jobs.store_bytes == 0
        assert "docengine_job_store_bytes 0\n" in client.get("/metrics").text


def test_req_srv_034_retention_expires_result_and_releases_store_bytes() -> None:
    app = create_app(
        ServerConfig(
            max_active=1,
            ready_interval_seconds=3600.0,
            job_retention_seconds=0.35,
        )
    )
    with TestClient(app) as client:
        submit = client.post("/v1/jobs", files={"file": ("a.txt", b"retain me\n")}, data={"outputs": "markdown"})
        assert submit.status_code == 202
        urls = submit.json()
        wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "succeeded")
        assert client.get(urls["result_url"]).status_code == 200
        assert app.state.jobs.store_bytes > 0

        wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "expired", timeout=5.0)
        assert app.state.jobs.store_bytes == 0
        expired_result = client.get(urls["result_url"])
        assert expired_result.status_code == 410
        assert expired_result.json()["status"] == "expired"


def test_req_srv_034_store_byte_limit_and_queue_limit_reject_with_503_and_retry_after() -> None:
    # 1) 보관 총량 상한 초과 시 503 BUSY + Retry-After, DELETE로 메모리 비우면 다시 제출 가능
    app = create_app(
        ServerConfig(
            max_active=1,
            ready_interval_seconds=3600.0,
            job_store_max_bytes=700,
            retry_after_seconds=9,
        )
    )
    with TestClient(app) as client:
        # 360B 업로드와 그 markdown 결과(~400B)는 한도(700B) 안이라 성공한다.
        first = client.post("/v1/jobs", files={"file": ("a.txt", b"hello world\n" * 30)}, data={"outputs": "markdown"})
        assert first.status_code == 202
        first_urls = first.json()
        wait_until(lambda: client.get(first_urls["status_url"]).json()["status"] == "succeeded")
        assert 0 < app.state.jobs.store_bytes <= 700

        # 결과가 메모리에 남아 총량 상한을 채우므로 다음 360B 제출은 503 BUSY로 거절한다.
        second = client.post("/v1/jobs", files={"file": ("b.txt", b"hello world\n" * 30)}, data={"outputs": "markdown"})
        assert second.status_code == 503
        assert second.json()["error"] == "BUSY"
        assert second.headers["retry-after"] == "9"

        # 끝난 작업을 DELETE하면 결과가 메모리에서 지워지고 deleted 상태가 되어 다음 제출이 통과한다.
        deleted = client.delete(first_urls["status_url"])
        assert deleted.status_code == 200
        assert deleted.json()["status"] == "deleted"
        assert app.state.jobs.store_bytes == 0
        deleted_result = client.get(first_urls["result_url"])
        assert deleted_result.status_code == 410
        assert deleted_result.json()["status"] == "deleted"

        third = client.post("/v1/jobs", files={"file": ("c.txt", b"hello world\n" * 30)}, data={"outputs": "markdown"})
        assert third.status_code == 202

    # 2) 대기 작업 수 상한 초과 시 503 BUSY + Retry-After
    q_app = create_app(
        ServerConfig(
            max_active=1,
            ready_interval_seconds=3600.0,
            max_queued_jobs=1,
            retry_after_seconds=6,
        )
    )
    slow_csv = _csv_bytes(35000)
    with TestClient(q_app) as client:
        j1 = client.post("/v1/jobs", files={"file": ("s1.csv", slow_csv)}, data={"outputs": "markdown"})
        assert j1.status_code == 202
        wait_until(lambda: client.get(j1.json()["status_url"]).json()["status"] == "running")

        j2 = client.post("/v1/jobs", files={"file": ("s2.csv", slow_csv)}, data={"outputs": "markdown"})
        assert j2.status_code == 202

        j3 = client.post("/v1/jobs", files={"file": ("s3.csv", slow_csv)}, data={"outputs": "markdown"})
        assert j3.status_code == 503
        assert j3.json()["error"] == "BUSY"
        assert j3.headers["retry-after"] == "6"

        # 정리: 실행 중·대기 중 작업 취소 후 총량이 0으로 돌아온다.
        client.delete(j2.json()["status_url"])
        client.delete(j1.json()["status_url"])
        wait_until(lambda: q_app.state.jobs.store_bytes == 0)

    # 3) 업로드가 상한 안이더라도 변환 결과가 job_store_max_bytes를 넘으면 저장하지 않고 failed로 두고 총량 0을 유지한다(O2).
    cap_app = create_app(
        ServerConfig(
            max_active=1,
            ready_interval_seconds=3600.0,
            job_store_max_bytes=2000,
        )
    )
    with TestClient(cap_app) as client:
        medium_txt = b"docengine result cap test line.\n" * 50  # 1,600B (< 2,000B)
        over_multi = client.post(
            "/v1/jobs",
            files={"file": ("cap.txt", medium_txt)},
            data={"outputs": "canonical,markdown,chunks"},
        )
        assert over_multi.status_code == 202
        over_urls = over_multi.json()
        wait_until(lambda: client.get(over_urls["status_url"]).json()["status"] == "failed")
        assert client.get(over_urls["status_url"]).json()["error"]["error"] == "LIMIT_EXCEEDED"
        assert client.get(over_urls["result_url"]).status_code == 422
        assert cap_app.state.jobs.store_bytes == 0
        assert "docengine_job_store_bytes 0\n" in client.get("/metrics").text

        over_pkg = client.post(
            "/v1/jobs",
            files={"file": ("cap_pkg.txt", medium_txt)},
            data={"outputs": "package"},
        )
        assert over_pkg.status_code == 202
        pkg_urls = over_pkg.json()
        wait_until(lambda: client.get(pkg_urls["status_url"]).json()["status"] == "failed")
        assert client.get(pkg_urls["status_url"]).json()["error"]["error"] == "LIMIT_EXCEEDED"
        assert cap_app.state.jobs.store_bytes == 0


def test_req_srv_034_delete_cancels_queued_and_running_job_and_recycles_worker() -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    slow_csv = _csv_bytes(45000)
    with TestClient(app) as client:
        wait_until(lambda: app.state.pool.snapshot().workers_idle == 1)
        pid_before = app.state.pool.worker_pids()[0]
        replacements_before = app.state.pool.snapshot().replacements

        j1 = client.post("/v1/jobs", files={"file": ("run.csv", slow_csv)}, data={"outputs": "markdown"})
        assert j1.status_code == 202
        j1_urls = j1.json()
        wait_until(lambda: client.get(j1_urls["status_url"]).json()["status"] == "running")

        j2 = client.post("/v1/jobs", files={"file": ("queued.txt", b"never run\n")}, data={"outputs": "markdown"})
        assert j2.status_code == 202
        j2_urls = j2.json()
        assert client.get(j2_urls["status_url"]).json()["status"] == "queued"

        # 대기 중 작업 취소: 큐에서 빠지고 cancelled 상태가 된다.
        del_q = client.delete(j2_urls["status_url"])
        assert del_q.status_code == 200
        assert del_q.json()["status"] == "cancelled"
        assert client.get(j2_urls["status_url"]).json()["status"] == "cancelled"
        assert client.get(j2_urls["result_url"]).status_code == 409

        # 실행 중 작업 취소: 작업자가 종료·교체되고 cancelled 상태가 된다.
        del_r = client.delete(j1_urls["status_url"])
        assert del_r.status_code == 200
        assert del_r.json()["status"] == "cancelled"
        assert client.get(j1_urls["result_url"]).status_code == 409

        wait_until(
            lambda: (
                app.state.pool.snapshot().replacements > replacements_before
                and app.state.pool.snapshot().workers_idle == 1
            )
        )
        assert app.state.pool.worker_pids()[0] != pid_before
        assert app.state.jobs.store_bytes == 0
        assert "docengine_job_store_bytes 0\n" in client.get("/metrics").text

        # 교체된 새 작업자에서 다음 작업이 정상 성공한다.
        j3 = client.post("/v1/jobs", files={"file": ("after.txt", b"ok after cancel\n")}, data={"outputs": "markdown"})
        assert j3.status_code == 202
        wait_until(lambda: client.get(j3.json()["status_url"]).json()["status"] == "succeeded")
        assert "ok after cancel" in client.get(j3.json()["result_url"]).text


def test_req_srv_034_timeout_fails_job_with_timeout_and_recycles_worker() -> None:
    app = create_app(ServerConfig(max_active=1, timeout_seconds=0.4, ready_interval_seconds=3600.0))
    slow_csv = _csv_bytes(60000)
    with TestClient(app) as client:
        wait_until(lambda: app.state.pool.snapshot().workers_idle == 1)
        replacements_before = app.state.pool.snapshot().replacements

        submit = client.post("/v1/jobs", files={"file": ("slow.csv", slow_csv)}, data={"outputs": "markdown"})
        assert submit.status_code == 202
        urls = submit.json()

        wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "failed", timeout=15.0)
        body = client.get(urls["status_url"]).json()
        assert body["error"]["error"] == "TIMEOUT"
        res = client.get(urls["result_url"])
        assert res.status_code == 504
        assert res.json()["error"] == "TIMEOUT"
        assert app.state.jobs.store_bytes == 0
        assert "docengine_job_store_bytes 0\n" in client.get("/metrics").text

        wait_until(
            lambda: (
                app.state.pool.snapshot().replacements > replacements_before
                and app.state.pool.snapshot().workers_idle == 1
            )
        )
        ok = client.post("/v1/jobs", files={"file": ("fast.txt", b"recovered\n")}, data={"outputs": "markdown"})
        assert ok.status_code == 202
        wait_until(lambda: client.get(ok.json()["status_url"]).json()["status"] == "succeeded")


def test_req_srv_034_interactive_convert_gets_worker_while_jobs_fill_max_active_jobs() -> None:
    # max_active=2이면 max_active_jobs 기본값은 1이므로, 작업이 3건 몰려도 대화형 /v1/convert가 즉시 작업자를 얻는다.
    app = create_app(ServerConfig(max_active=2, ready_interval_seconds=3600.0))
    assert app.state.config.effective_max_active_jobs == 1
    slow_csv = _csv_bytes(45000)
    with TestClient(app) as client:
        wait_until(lambda: app.state.pool.snapshot().workers_idle == 2)
        submitted = [
            client.post("/v1/jobs", files={"file": (f"slow{i}.csv", slow_csv)}, data={"outputs": "markdown"}).json()
            for i in range(3)
        ]
        wait_until(lambda: client.get(submitted[0]["status_url"]).json()["status"] == "running")
        # max_active_jobs=1 상한으로 인해 두 번째·세 번째 작업은 queued 상태를 유지한다.
        assert client.get(submitted[1]["status_url"]).json()["status"] == "queued"
        assert client.get(submitted[2]["status_url"]).json()["status"] == "queued"

        # 대화형 /v1/convert는 남은 작업자 1개를 즉시 얻어 빠르게 성공한다.
        t0 = time.monotonic()
        interactive = client.post("/v1/convert", files={"file": ("small.txt", b"fast\n")}, data={"outputs": "markdown"})
        elapsed = time.monotonic() - t0
        assert interactive.status_code == 200
        assert "fast" in interactive.text
        assert elapsed < 1.5, f"대화형 요청이 작업 뒤에 밀렸다: {elapsed:.2f}s"

        for item in submitted:
            client.delete(item["status_url"])


def test_req_srv_034_interactive_convert_preempts_waiting_job_on_same_worker_pool() -> None:
    """작업이 먼저 WorkerPool 대기열에 들어가도 뒤늦은 대화형 /v1/convert가 작업자를 먼저 배정받는다(O3)."""
    from datetime import datetime

    app = create_app(ServerConfig(max_active=2, max_active_jobs=2, max_waiting=4, ready_interval_seconds=3600.0))
    long_blocker_csv = _csv_bytes(70000)
    medium_job_csv = _csv_bytes(20000)
    slow_job_csv = _csv_bytes(45000)
    results: dict[str, tuple[int, datetime]] = {}

    with TestClient(app) as client:
        wait_until(lambda: app.state.pool.snapshot().workers_idle == 2)

        def run_blocker() -> None:
            resp = client.post(
                "/v1/convert", files={"file": ("blocker.csv", long_blocker_csv)}, data={"outputs": "markdown"}
            )
            results["blocker"] = (resp.status_code, datetime.now().astimezone())

        def run_fast_interactive() -> None:
            resp = client.post(
                "/v1/convert", files={"file": ("urgent.txt", b"interactive first\n")}, data={"outputs": "markdown"}
            )
            results["interactive"] = (resp.status_code, datetime.now().astimezone())

        # 작업자 1: 긴 대화형 요청(Gate 1/2 점유), 작업자 2: 중간 길이 비동기 작업 j0(Gate 0 점유)
        t_blocker = threading.Thread(target=run_blocker, daemon=True)
        t_blocker.start()
        wait_until(lambda: app.state.pool.snapshot().workers_busy == 1)

        j0 = client.post("/v1/jobs", files={"file": ("j0.csv", medium_job_csv)}, data={"outputs": "markdown"}).json()
        wait_until(lambda: app.state.pool.snapshot().workers_busy == 2)

        # 작업 j1이 먼저 WorkerPool 대기열(PRIORITY_JOB)에 진입한다(max_active_jobs=2라 2번째 디스패처가 즉시 pool.run 진입).
        j1 = client.post(
            "/v1/jobs", files={"file": ("slow_job.csv", slow_job_csv)}, data={"outputs": "markdown"}
        ).json()
        wait_until(lambda: len(app.state.jobs._acquiring) == 1)
        wait_until(lambda: sum(len(q) for q in app.state.pool._waiters) == 1)

        # 그 뒤에 들어온 대화형 요청(PRIORITY_INTERACTIVE)이 Gate 여유 슬롯을 통과해 WorkerPool 대기열에 들어간다.
        t_interactive = threading.Thread(target=run_fast_interactive, daemon=True)
        t_interactive.start()
        wait_until(lambda: sum(len(q) for q in app.state.pool._waiters) == 2)

        t_interactive.join(timeout=20.0)
        wait_until(lambda: client.get(j1["status_url"]).json()["status"] == "succeeded", timeout=20.0)
        t_blocker.join(timeout=20.0)
        wait_until(lambda: client.get(j0["status_url"]).json()["status"] == "succeeded", timeout=20.0)

        assert results["blocker"][0] == 200
        assert results["interactive"][0] == 200
        j1_started = datetime.fromisoformat(client.get(j1["status_url"]).json()["started_at"])
        interactive_done = results["interactive"][1]
        # j0이 먼저 끝날 때 대화형 요청이 j1보다 먼저 작업자를 얻어야 한다(PRIORITY_JOB=1 변이 시 j1이 먼저 시작해 실패).
        assert (interactive_done - j1_started).total_seconds() < 0.2, (
            f"대화형 요청이 대기 작업 j1보다 먼저 배정되지 않았다: interactive_done={interactive_done}, j1_started={j1_started}"
        )


def test_req_srv_034_queued_job_does_not_starve_under_continuous_interactive_traffic() -> None:
    """대화형 요청이 연속으로 들어와도 대기 중인 작업이 영원히 굶지 않고 정해진 시간 안에 배정된다."""
    app = create_app(ServerConfig(max_active=1, max_waiting=16, ready_interval_seconds=3600.0))
    medium_csv = _csv_bytes(2500)
    stop_interactive = threading.Event()
    interactive_ok = 0
    interactive_lock = threading.Lock()

    with TestClient(app) as client:
        wait_until(lambda: app.state.pool.snapshot().workers_idle == 1)

        def flood_interactive() -> None:
            nonlocal interactive_ok
            while not stop_interactive.is_set():
                resp = client.post(
                    "/v1/convert",
                    files={"file": ("flood.csv", medium_csv)},
                    data={"outputs": "markdown"},
                )
                if resp.status_code == 200:
                    with interactive_lock:
                        interactive_ok += 1

        flooders = [threading.Thread(target=flood_interactive, daemon=True) for _ in range(3)]
        for thread in flooders:
            thread.start()
        try:
            wait_until(lambda: interactive_ok >= 1, timeout=10.0)
            submitted = client.post(
                "/v1/jobs",
                files={"file": ("waiting.txt", b"must not starve\n")},
                data={"outputs": "markdown"},
            )
            assert submitted.status_code == 202
            urls = submitted.json()
            wait_until(lambda: client.get(urls["status_url"]).json()["status"] == "succeeded", timeout=15.0)
            assert "must not starve" in client.get(urls["result_url"]).text
        finally:
            stop_interactive.set()
            for thread in flooders:
                thread.join(timeout=10.0)


def test_req_srv_034_sigterm_fails_queued_jobs_and_drains_running_jobs() -> None:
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
            "1",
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

        slow_csv = _csv_bytes(35000)
        body1, ct1 = _multipart({"outputs": "markdown"}, {"file": ("run.csv", slow_csv)})
        st1, _, j1 = _http_json("POST", f"{base}/v1/jobs", body=body1, headers={"Content-Type": ct1})
        assert st1 == 202
        wait_until(lambda: _http_json("GET", f"{base}{j1['status_url']}")[2]["status"] == "running")

        body2, ct2 = _multipart({"outputs": "markdown"}, {"file": ("wait.csv", slow_csv)})
        st2, _, j2 = _http_json("POST", f"{base}/v1/jobs", body=body2, headers={"Content-Type": ct2})
        assert st2 == 202
        assert _http_json("GET", f"{base}{j2['status_url']}")[2]["status"] == "queued"

        proc.send_signal(signal.SIGTERM)
        wait_until(lambda: _safe_ready_status(base) == 503, timeout=5.0)

        # SIGTERM 뒤 새 작업 제출은 503 BUSY + Retry-After로 거절한다.
        body3, ct3 = _multipart({"outputs": "markdown"}, {"file": ("new.txt", b"hi\n")})
        st3, hdr3, err3 = _http_json("POST", f"{base}/v1/jobs", body=body3, headers={"Content-Type": ct3})
        assert st3 == 503
        assert err3["error"] == "BUSY"
        assert "retry-after" in {k.lower() for k in hdr3}

        # 대기 중이던 작업은 failed(BUSY, 종료 메시지)로 바뀐다.
        wait_until(lambda: _http_json("GET", f"{base}{j2['status_url']}")[2]["status"] == "failed", timeout=5.0)
        j2_body = _http_json("GET", f"{base}{j2['status_url']}")[2]
        assert j2_body["error"]["error"] == "BUSY"
        assert "종료" in j2_body["error"]["message"]

        # 실행 중이던 작업이 끝난 뒤 서버가 정상 종료하고 자손 0을 남긴다.
        proc.wait(timeout=25.0)
        assert _descendant_pids(proc.pid) == set()

        # 실행 중이던 j1은 SIGTERM drain 안에서 200 성공 완료 로그를 남기고, 대기 j2는 503 BUSY 실패 로그를 남긴다(O3).
        stderr_text = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr is not None else ""
        job_events: dict[str, dict[str, Any]] = {}
        for line in stderr_text.splitlines():
            stripped = line.strip()
            if not stripped.startswith("{"):
                continue
            rec = json.loads(stripped)
            if rec.get("method") == "JOB" and isinstance(rec.get("job_id"), str):
                job_events[rec["job_id"]] = rec
        assert j1["job_id"] in job_events, f"실행 중 작업 j1 완료 로그가 없다: {job_events}"
        assert job_events[j1["job_id"]]["status"] == 200
        assert job_events[j1["job_id"]]["error_code"] is None
        assert j2["job_id"] in job_events
        assert job_events[j2["job_id"]]["status"] == 503
        assert job_events[j2["job_id"]]["error_code"] == "BUSY"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)


@pytest.mark.corpus
def test_req_srv_034_jobs_leave_no_file_in_tmpdir_or_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spool = tmp_path / "tmpdir"
    spool.mkdir()
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spool))
    monkeypatch.setenv("TMPDIR", str(spool))
    monkeypatch.chdir(workdir)

    opened_temp: list[object] = []
    real_temp = tempfile.TemporaryFile

    def recording_temp(*args: Any, **kwargs: Any) -> Any:
        opened_temp.append(args)
        return real_temp(*args, **kwargs)

    monkeypatch.setattr(tempfile, "TemporaryFile", recording_temp)

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        # 시작 준비 점검(워커 초기화)이 끝난 시점의 TMPDIR 기준선을 잡아 작업 중 새 파일 생성만 본다.
        wait_until(lambda: app.state.readiness.check_count >= 1, timeout=30.0)
        spool_before = set(spool.iterdir())
        cwd_before = set(workdir.iterdir())

        # 3MiB 업로드(Starlette 기본 1MiB 스풀 기준 초과)도 임시 파일 없이 메모리에만 둔다.
        big_txt = b"docengine memory only test line\n" * (100 * 1024)
        s1 = client.post("/v1/jobs", files={"file": ("big.txt", big_txt)}, data={"outputs": "markdown"})
        assert s1.status_code == 202
        wait_until(lambda: client.get(s1.json()["status_url"]).json()["status"] == "succeeded")
        assert client.get(s1.json()["result_url"]).status_code == 200
        assert client.delete(s1.json()["status_url"]).status_code == 200

        s2 = client.post("/v1/jobs", files={"file": ("real.hwp", hwp_bytes())}, data={"outputs": "package"})
        assert s2.status_code == 202
        wait_until(lambda: client.get(s2.json()["status_url"]).json()["status"] == "succeeded")
        assert client.get(s2.json()["result_url"]).status_code == 200

        assert set(spool.iterdir()) - spool_before == set()
        assert set(workdir.iterdir()) - cwd_before == set()

    assert opened_temp == []


def _safe_ready_status(base: str) -> int | None:
    try:
        status, _, _ = _http_json("GET", f"{base}/v1/ready", timeout=2.0)
        return status
    except (OSError, urllib.error.URLError, json.JSONDecodeError):
        return None
