"""REQ-SRV-031: 미리 띄운 엔진 작업자 풀·감독·교체·RLIMIT_AS 유지·OCR 사전 적재·서버 CLI/환경 설정."""

from __future__ import annotations

import concurrent.futures
import gc
import io
import os
import resource
import signal
import subprocess
import sys
import tarfile
import threading
import time
from typing import Any

import psutil
import pytest
from memory_bombs import BOMBS
from starlette.testclient import TestClient

from docengine import api
from docengine.engines.image.models import DETECTION_MODEL, MODEL_DIR_ENV
from docengine.engines.limits import MEMORY_LIMIT_ENV
from docengine.model import FormatCode
from docengine.server import ServerConfig, create_app
from docengine.understand.markdown import to_markdown

_LEAK_BUCKET: list[bytearray] = []


def wait_until(condition: Any, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.01)


def _csv_bytes(rows: int, tag: str = "x") -> bytes:
    header = "a,b,c,d\n"
    row = f"1,{tag},world,2\n"
    return (header + row * rows).encode("utf-8")


def _hold_and_report_rlimit(alloc_bytes: int, keep: bool) -> int:
    """작업자 안에서 메모리를 할당(선택적으로 유지)하고 현재 RLIMIT_AS 소프트 상한을 돌려준다."""
    buf = bytearray(alloc_bytes)
    for idx in range(0, alloc_bytes, 4096):
        buf[idx] = 1
    if keep:
        _LEAK_BUCKET.append(buf)
    soft, _hard = resource.getrlimit(resource.RLIMIT_AS)
    return soft


def _live_child_pids() -> set[int]:
    proc = psutil.Process(os.getpid())
    pids: set[int] = set()
    for child in proc.children(recursive=False):
        try:
            if child.is_running() and child.status() != psutil.STATUS_ZOMBIE:
                pids.add(child.pid)
        except psutil.Error:
            continue
    return pids


def _verify_tar_complete(body: bytes) -> set[str]:
    with tarfile.open(fileobj=io.BytesIO(body)) as archive:
        names = set(archive.getnames())
    assert "head.json" in names and "complete.json" in names
    return names


def test_req_srv_031_concurrent_shared_requests_never_exceed_max_active_workers() -> None:
    """B-07: max_active보다 많은 동시 요청과 같은 입력 공유(produce 포함)에서도 작업자 프로세스 수는 max_active 이하다."""
    max_active = 2
    gc.collect()
    pre_pids = _live_child_pids()
    app = create_app(ServerConfig(max_active=max_active, max_waiting=16, retention_seconds=0))
    shared_csv = _csv_bytes(8000, "shared")
    other_a = _csv_bytes(3000, "other_a")
    other_b = _csv_bytes(3000, "other_b")

    peak_children = 0
    stop_sampling = threading.Event()

    def sample_children() -> None:
        nonlocal peak_children
        while not stop_sampling.is_set():
            peak_children = max(peak_children, len(_live_child_pids() - pre_pids))
            time.sleep(0.005)

    with TestClient(app) as client:
        if hasattr(app.state, "pool"):
            assert app.state.pool.wait_until_warm(timeout=15.0)
        baseline_children = len(_live_child_pids() - pre_pids)
        assert baseline_children <= max_active

        sampler = threading.Thread(target=sample_children, daemon=True)
        sampler.start()
        try:
            jobs = [
                ("shared.csv", shared_csv, "package"),
                ("shared.csv", shared_csv, "markdown"),
                ("shared.csv", shared_csv, "chunks"),
                ("shared.csv", shared_csv, "canonical"),
                ("shared.csv", shared_csv, "markdown"),
                ("shared.csv", shared_csv, "chunks"),
                ("other_a.csv", other_a, "markdown"),
                ("other_b.csv", other_b, "package"),
            ]

            def send_one(spec: tuple[str, bytes, str]) -> tuple[int, str, bytes]:
                fname, payload, outputs = spec
                resp = client.post("/v1/convert", files={"file": (fname, payload)}, data={"outputs": outputs})
                return resp.status_code, outputs, resp.content

            with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as executor:
                results = list(executor.map(send_one, jobs))
        finally:
            stop_sampling.set()
            sampler.join(timeout=5.0)

        for status, outputs, body in results:
            assert status == 200, (outputs, body[:200])
            if outputs == "package":
                _verify_tar_complete(body)

        assert peak_children <= max_active, f"자식 프로세스 최대 {peak_children} > max_active({max_active})"
        snap = app.state.pool.snapshot()
        assert snap.workers_alive <= max_active


def test_req_srv_031_worker_replaces_after_max_jobs_per_worker() -> None:
    """작업자가 max_jobs_per_worker건 처리하면 버리고 새 작업자로 교체한다."""
    app = create_app(ServerConfig(max_active=1, max_jobs_per_worker=3, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        assert app.state.pool.wait_until_warm(timeout=15.0)
        wait_until(lambda: app.state.readiness.check_count >= 1, timeout=15.0)
        # 초기 readiness 점검 뒤의 작업자 PID와 교체 수를 기준으로 잡는다.
        wait_until(lambda: len(app.state.pool.worker_pids()) == 1, timeout=15.0)
        before_pids = set(app.state.pool.worker_pids())
        before_replacements = app.state.pool.snapshot().replacements

        for idx in range(3):
            resp = client.post(
                "/v1/convert",
                files={"file": (f"job{idx}.txt", f"hello {idx}\n".encode())},
                data={"outputs": "markdown"},
            )
            assert resp.status_code == 200

        wait_until(
            lambda: (
                app.state.pool.snapshot().replacements > before_replacements
                and len(app.state.pool.worker_pids()) == 1
                and set(app.state.pool.worker_pids()) != before_pids
            ),
            timeout=15.0,
        )
        assert app.state.pool.snapshot().replacements >= before_replacements + 1
        assert set(app.state.pool.worker_pids()).isdisjoint(before_pids)

        after_resp = client.post("/v1/convert", files={"file": ("next.txt", b"after\n")}, data={"outputs": "markdown"})
        assert after_resp.status_code == 200
        assert "after" in after_resp.text


def test_req_srv_031_memory_limit_exceeded_replaces_worker_and_next_request_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RLIMIT_AS 상한을 넘은 입력은 LIMIT_EXCEEDED(422)로 끝나고, 그 작업자는 폐기·교체되어 다음 요청이 성공한다."""
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.setenv(MEMORY_LIMIT_ENV, "256")
    bomb_name, make_bomb = BOMBS["html_filler_cells"]
    bomb_data = make_bomb()

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        assert app.state.pool.wait_until_warm(timeout=15.0)
        wait_until(lambda: app.state.readiness.check_count >= 1, timeout=15.0)
        wait_until(lambda: len(app.state.pool.worker_pids()) == 1, timeout=15.0)
        before_pids = set(app.state.pool.worker_pids())
        before_replacements = app.state.pool.snapshot().replacements

        bomb_resp = client.post(
            "/v1/convert",
            files={"file": (bomb_name, bomb_data)},
            data={"outputs": "canonical"},
        )
        assert bomb_resp.status_code == 422, bomb_resp.text
        assert bomb_resp.json()["error"] == "LIMIT_EXCEEDED"

        wait_until(
            lambda: (
                app.state.pool.snapshot().replacements > before_replacements
                and len(app.state.pool.worker_pids()) == 1
                and set(app.state.pool.worker_pids()) != before_pids
            ),
            timeout=15.0,
        )
        assert set(app.state.pool.worker_pids()).isdisjoint(before_pids)

        ok_resp = client.post("/v1/convert", files={"file": ("ok.txt", b"healthy\n")}, data={"outputs": "markdown"})
        assert ok_resp.status_code == 200
        assert "healthy" in ok_resp.text


def test_req_srv_031_repeated_large_jobs_do_not_raise_rlimit_and_vm_drift_recycles_worker() -> None:
    """대형 작업을 반복해도 RLIMIT_AS 기준이 밀리지 않고, 잔류 VmSize가 허용치를 넘으면 작업자를 교체한다."""
    if not sys.platform.startswith("linux"):
        return
    from docengine.server.pool import WorkerPool

    # 교체 문턱을 200MiB로 두고 140MiB를 힙에 유지하면 작업자 VmSize가 watcher(72MiB)+128MiB=200MiB를
    # 확실히 넘기면서도 교체되지 않아, 고정 기준(startup_vm_bytes)이 깨진 변이(base=None)를 바로 잡아낸다(O3).
    pool = WorkerPool(1, max_jobs_per_worker=20, max_worker_vm_growth_mib=200, preload_ocr=False)
    try:
        pool.start()
        assert pool.wait_until_warm(timeout=15.0)
        initial_pids = set(pool.worker_pids())
        assert len(initial_pids) == 1

        rlimit_1 = pool.call(_hold_and_report_rlimit, (20 << 20, False), FormatCode.TXT).result()
        assert set(pool.worker_pids()) == initial_pids
        rlimit_2 = pool.call(_hold_and_report_rlimit, (140 << 20, True), FormatCode.TXT).result()
        assert set(pool.worker_pids()) == initial_pids
        rlimit_3 = pool.call(_hold_and_report_rlimit, (20 << 20, False), FormatCode.TXT).result()
        assert set(pool.worker_pids()) == initial_pids
        assert rlimit_1 == rlimit_2 == rlimit_3

        # 140MiB를 한 번 더 힙에 유지해 누적 VmSize 증가(약 +280MiB)가 200MiB를 넘으면 작업자가 교체되어야 한다.
        pool.call(_hold_and_report_rlimit, (140 << 20, True), FormatCode.TXT).result()
        wait_until(
            lambda: (
                pool.snapshot().replacements >= 1
                and len(pool.worker_pids()) == 1
                and set(pool.worker_pids()) != initial_pids
            ),
            timeout=15.0,
        )
        assert set(pool.worker_pids()).isdisjoint(initial_pids)
    finally:
        pool.close()


def test_req_srv_031_shared_request_attaching_mid_flight_without_retention_succeeds() -> None:
    """보관 꺼짐(retention_seconds=0) 상태에서 공유 합류 시에만 정본을 전달하고 단독 요청은 생략한다(보완 B·O3)."""
    app = create_app(ServerConfig(max_active=2, max_waiting=8, retention_seconds=0, ready_interval_seconds=3600.0))
    data = _csv_bytes(12000, "midflight")

    with TestClient(app) as client:
        assert app.state.pool.wait_until_warm(timeout=15.0)
        wait_until(lambda: app.state.readiness.check_count >= 1, timeout=15.0)

        before_snap = app.state.pool.snapshot()
        first_result: dict[str, Any] = {}
        second_result: dict[str, Any] = {}

        def send_first() -> None:
            resp = client.post("/v1/convert", files={"file": ("doc.csv", data)}, data={"outputs": "package"})
            first_result["status"] = resp.status_code
            first_result["body"] = resp.content

        def send_second() -> None:
            resp = client.post("/v1/convert", files={"file": ("doc.csv", data)}, data={"outputs": "markdown"})
            second_result["status"] = resp.status_code
            second_result["text"] = resp.text

        t1 = threading.Thread(target=send_first)
        t2 = threading.Thread(target=send_second)
        t1.start()
        wait_until(lambda: app.state.pool.snapshot().workers_busy >= 1, timeout=10.0)
        t2.start()
        t1.join(timeout=30.0)
        t2.join(timeout=30.0)

        assert first_result.get("status") == 200
        _verify_tar_complete(first_result["body"])
        assert second_result.get("status") == 200
        assert "midflight" in second_result.get("text", "")
        after_shared = app.state.pool.snapshot()
        # 진행 중 대기자가 합류했으므로 정본 전달이 정확히 1회 일어나고 생략은 늘지 않아야 한다(변이 m3a 검출).
        assert after_shared.canonical_delivered == before_snap.canonical_delivered + 1
        assert after_shared.canonical_skipped == before_snap.canonical_skipped

        # 단독 요청(공유 대기자 없음)은 정본 전달을 생략해야 하며(변이 m3b 검출), 출력 바이트는 같아야 한다.
        solo = client.post("/v1/convert", files={"file": ("solo.csv", b"k,v\n1,alpha\n")}, data={"outputs": "markdown"})
        assert solo.status_code == 200
        expected_md = to_markdown(api.parse(b"k,v\n1,alpha\n", "solo.csv"))
        assert solo.text == expected_md
        after_solo = app.state.pool.snapshot()
        assert after_solo.canonical_skipped == after_shared.canonical_skipped + 1
        assert after_solo.canonical_delivered == after_shared.canonical_delivered

        # 방금 해제된 같은 키로 곧바로 다시 요청해도 경합 없이 정상 처리된다.
        solo_again = client.post(
            "/v1/convert", files={"file": ("solo.csv", b"k,v\n1,alpha\n")}, data={"outputs": "markdown"}
        )
        assert solo_again.status_code == 200
        assert solo_again.text == expected_md


def test_req_srv_031_external_sigkill_returns_engine_crash_and_next_request_succeeds() -> None:
    """실행 중인 작업자를 밖에서 SIGKILL하면 진행 중 요청은 ENGINE_CRASH(500)이고, 새 작업자로 다음 요청이 성공한다."""
    if not hasattr(signal, "SIGKILL"):
        return
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    slow_csv = _csv_bytes(35000, "killme")

    with TestClient(app) as client:
        assert app.state.pool.wait_until_warm(timeout=15.0)
        wait_until(lambda: app.state.readiness.check_count >= 1, timeout=15.0)
        wait_until(lambda: len(app.state.pool.worker_pids()) == 1, timeout=15.0)
        victim_pid = app.state.pool.worker_pids()[0]

        outcome: dict[str, Any] = {}

        def run_request() -> None:
            resp = client.post("/v1/convert", files={"file": ("slow.csv", slow_csv)}, data={"outputs": "markdown"})
            outcome["status"] = resp.status_code
            outcome["body"] = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}

        req_thread = threading.Thread(target=run_request)
        req_thread.start()
        wait_until(lambda: app.state.pool.snapshot().workers_busy == 1, timeout=10.0)
        # 작업자가 job_started를 보내고 실제 변환에 들어간 뒤 SIGKILL을 보낸다.
        time.sleep(0.15)
        os.kill(victim_pid, signal.SIGKILL)
        req_thread.join(timeout=15.0)

        assert outcome.get("status") == 500, outcome
        assert outcome.get("body", {}).get("error") == "ENGINE_CRASH", outcome

        wait_until(
            lambda: len(app.state.pool.worker_pids()) == 1 and app.state.pool.worker_pids()[0] != victim_pid,
            timeout=15.0,
        )
        recovered = client.post("/v1/convert", files={"file": ("ok.txt", b"recovered\n")}, data={"outputs": "markdown"})
        assert recovered.status_code == 200
        assert "recovered" in recovered.text


def test_req_srv_031_three_consecutive_start_failures_mark_ready_503_and_recover() -> None:
    """작업자 시작이 연속 3회 실패하면 /v1/ready는 503이 되고, 명령이 복구되면 다시 200으로 돌아온다."""
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    # 시작 전 작업자 명령을 실패하는 명령으로 망가뜨리고 백오프를 짧게 줄여 연속 3회 실패를 재현한다.
    app.state.pool._backoff_base = 0.05
    app.state.pool._backoff_max = 0.1
    app.state.pool.set_worker_command_factory(lambda _fds: [sys.executable, "-c", "import sys; sys.exit(1)"])

    with TestClient(app) as client:
        wait_until(lambda: app.state.pool.snapshot().consecutive_start_failures >= 3, timeout=15.0)
        assert not app.state.pool.snapshot().ready

        not_ready = client.get("/v1/ready")
        assert not_ready.status_code == 503
        body = not_ready.json()
        assert body["ready"] is False
        assert body["pool_ready"] is False

        # /v1/health는 서버 프로세스가 살아 있으므로 여전히 200이다.
        assert client.get("/v1/health").status_code == 200

        # 작업자 명령을 정상으로 되돌리면 감독이 재시도로 복구하고 /v1/ready가 200이 된다.
        app.state.pool.set_worker_command_factory(None)
        wait_until(lambda: client.get("/v1/ready").status_code == 200, timeout=20.0)
        recovered = client.get("/v1/ready").json()
        assert recovered["ready"] is True
        assert recovered["pool_ready"] is True
        assert recovered["workers"] == 1


def test_req_srv_031_ocr_model_preload_in_pool_workers_matches_direct_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DOCENGINE_OCR_MODEL_DIR이 있으면 풀 작업자가 OCR 세션을 사전 적재하고, 없으면 기존처럼 동작한다."""
    # 모델 환경 변수가 없을 때도 풀은 정상 기동하고 비이미지 변환을 처리한다.
    monkeypatch.delenv(MODEL_DIR_ENV, raising=False)
    app_no_ocr = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app_no_ocr) as client:
        assert app_no_ocr.state.pool.wait_until_warm(timeout=15.0)
        assert app_no_ocr.state.pool.snapshot().ocr_preloaded_workers == 0
        resp = client.post("/v1/convert", files={"file": ("plain.txt", b"no ocr\n")}, data={"outputs": "markdown"})
        assert resp.status_code == 200

    # OCR 모델 파일이 있는 환경에서는 작업자 시작 시 세션을 사전 적재하고 직접 변환과 같은 출력을 낸다.
    from test_req_eng_030_ocr import MODEL_FOLDER, page_png

    if (MODEL_FOLDER / DETECTION_MODEL.name).is_file():
        monkeypatch.setenv(MODEL_DIR_ENV, str(MODEL_FOLDER))
        png = page_png()
        direct_md = to_markdown(api.parse(png, "sample.png"))
        app_ocr = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
        with TestClient(app_ocr) as client:
            assert app_ocr.state.pool.wait_until_warm(timeout=20.0)
            wait_until(lambda: app_ocr.state.readiness.check_count >= 1, timeout=20.0)
            assert app_ocr.state.pool.snapshot().ocr_preloaded_workers == 1
            pids_before = set(app_ocr.state.pool.worker_pids())
            replacements_before = app_ocr.state.pool.snapshot().replacements

            resp1 = client.post("/v1/convert", files={"file": ("sample1.png", png)}, data={"outputs": "markdown"})
            resp2 = client.post("/v1/convert", files={"file": ("sample2.png", png)}, data={"outputs": "markdown"})
            assert resp1.status_code == 200 and resp2.status_code == 200
            assert "HELLO" in resp1.text
            assert resp1.text == direct_md and resp2.text == direct_md
            # ONNX 메모리 아레나 축소 덕분에 일반 이미지 OCR 뒤에도 작업자가 교체되지 않고 풀을 재사용한다(O1).
            assert set(app_ocr.state.pool.worker_pids()) == pids_before
            assert app_ocr.state.pool.snapshot().replacements == replacements_before


def test_req_srv_031_serve_cli_flags_and_env_vars_validate_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    """B-10: docengine serve는 풀·대기열·시간 상한을 옵션과 환경 변수로 받고 잘못된 값은 시작 시 거부한다."""
    # 기본값은 max_active=2, max_waiting=8을 유지한다.
    for key in (
        "DOCENGINE_SERVER_MAX_ACTIVE",
        "DOCENGINE_SERVER_MAX_WAITING",
        "DOCENGINE_SERVER_TIMEOUT_SECONDS",
        "DOCENGINE_SERVER_MAX_JOBS_PER_WORKER",
    ):
        monkeypatch.delenv(key, raising=False)
    default_cfg = ServerConfig.from_cli_and_env()
    assert (default_cfg.max_active, default_cfg.max_waiting) == (2, 8)

    # 환경 변수로 설정을 읽고, CLI 옵션이 환경 변수보다 우선한다.
    monkeypatch.setenv("DOCENGINE_SERVER_MAX_ACTIVE", "4")
    monkeypatch.setenv("DOCENGINE_SERVER_MAX_WAITING", "24")
    monkeypatch.setenv("DOCENGINE_SERVER_TIMEOUT_SECONDS", "120")
    monkeypatch.setenv("DOCENGINE_SERVER_MAX_JOBS_PER_WORKER", "50")
    env_cfg = ServerConfig.from_cli_and_env()
    assert (env_cfg.max_active, env_cfg.max_waiting, env_cfg.timeout_seconds, env_cfg.max_jobs_per_worker) == (
        4,
        24,
        120.0,
        50,
    )
    cli_cfg = ServerConfig.from_cli_and_env(max_active=6, max_waiting=32, timeout_seconds=90.0, max_jobs_per_worker=40)
    assert (cli_cfg.max_active, cli_cfg.max_waiting, cli_cfg.timeout_seconds, cli_cfg.max_jobs_per_worker) == (
        6,
        32,
        90.0,
        40,
    )

    # 잘못된 CLI 값과 환경 변수 값은 시작 시 종료 코드 2로 끝난다.
    bad_cli = subprocess.run(
        [sys.executable, "-m", "docengine.cli", "serve", "--max-active", "0"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert bad_cli.returncode == 2
    assert bad_cli.stderr.strip()

    bad_env = os.environ.copy()
    bad_env["DOCENGINE_SERVER_MAX_WAITING"] = "-1"
    bad_env_proc = subprocess.run(
        [sys.executable, "-m", "docengine.cli", "serve"],
        capture_output=True,
        text=True,
        env=bad_env,
        check=False,
        timeout=30,
    )
    assert bad_env_proc.returncode == 2
    assert bad_env_proc.stderr.strip()


def test_req_srv_031_worker_leaves_its_startup_objects_out_of_garbage_collection() -> None:
    """작업 뒤 gc.collect가 시작 객체(수만 개)를 다시 순회하지 않도록 작업자는 시작 직후 그 객체를 고정한다."""
    from docengine.server.pool import WorkerPool

    pool = WorkerPool(1, max_jobs_per_worker=10, preload_ocr=False)
    try:
        frozen = pool.call(gc.get_freeze_count, (), None).result()
    finally:
        pool.close()
    assert frozen > 10_000, frozen
