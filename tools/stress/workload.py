"""동시 부하(load)와 장시간 연속 처리(soak) 실행기."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docengine.bench import perf
from stress.client import OUTPUT_KINDS, post_convert, run_job_roundtrip
from stress.inputs import InputSample, write_inputs_csv
from stress.monitor import DEFAULT_LO_IMAGE, RunMonitor, count_docker_containers, sample_process_tree
from stress.server import ManagedServer, ManagedServerConfig
from stress.stats import (
    latency_stats,
    render_load_summary_md,
    render_run_summary_md,
    summarize_procs,
    summarize_requests,
    summarize_soak_buckets,
)


@dataclass(frozen=True)
class ProfileSpec:
    name: str
    max_active: int | None
    max_waiting: int | None


def parse_profile(token: str) -> ProfileSpec:
    lowered = token.strip().lower()
    if lowered == "default":
        return ProfileSpec("default(2x8)", None, None)
    if lowered == "expanded":
        return ProfileSpec("expanded(4x32)", 4, 32)
    if "x" in lowered:
        left, _, right = lowered.partition("x")
        if left.isdecimal() and right.isdecimal():
            ma, mw = int(left), int(right)
            if ma > 0 and mw >= 0:
                return ProfileSpec(f"custom({ma}x{mw})", ma, mw)
    raise ValueError(f"알 수 없는 서버 설정 프로필: {token!r} (default, expanded, 또는 <active>x<waiting>)")


def _log(msg: str) -> None:
    print(f"[stress] {msg}", file=sys.stderr, flush=True)


def run_steady_workload(
    *,
    title: str,
    profile_name: str,
    base_url: str,
    server_pid: int | None,
    server_config_desc: str,
    samples: Sequence[InputSample],
    concurrency: int,
    duration_seconds: float,
    out_dir: Path,
    http_timeout: float = perf.HTTP_TIMEOUT_SECONDS,
    settle_seconds: float = 30.0,
    docker_image: str = DEFAULT_LO_IMAGE,
    docker_baseline: int | None = None,
    bucket_minutes: float | None = None,
    unique_filenames: bool = False,
) -> dict[str, Any]:
    """지정된 시간 동안 동시 요청을 보내고 requests/procs/metrics/summary를 기록한다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    write_inputs_csv(samples, out_dir / "inputs.csv")
    payloads = [sample.path.read_bytes() for sample in samples]
    baseline = docker_baseline if docker_baseline is not None else count_docker_containers(docker_image)

    requests_path = out_dir / "requests.jsonl"
    procs_path = out_dir / "procs.jsonl"
    metrics_path = out_dir / "metrics.jsonl"

    monitor = RunMonitor(
        base_url=base_url,
        root_pid=server_pid,
        procs_path=procs_path,
        metrics_path=metrics_path,
        docker_image=docker_image,
        docker_baseline=baseline,
    )
    records: list[dict[str, Any]] = []
    lock = threading.Lock()
    seq_counter = [0]

    _log(f"{title}: 시작(동시 {concurrency}, {duration_seconds:.0f}초, 표본 {len(samples)}건, docker 기준 {baseline})")
    monitor.start()
    started = time.monotonic()
    deadline = started + duration_seconds
    last_done = [started]

    with requests_path.open("w", encoding="utf-8") as req_stream:

        def worker(worker_id: int) -> None:
            pos = (worker_id * len(samples)) // max(1, concurrency) if len(samples) >= concurrency else worker_id
            step = 0
            while time.monotonic() < deadline:
                idx = (pos + step) % len(samples)
                sample = samples[idx]
                payload = payloads[idx]
                output_kind = OUTPUT_KINDS[(worker_id + step) % len(OUTPUT_KINDS)]
                filename = (
                    f"doc-{idx}-w{worker_id}-s{step}{sample.path.suffix}"
                    if unique_filenames
                    else f"doc-{idx}{sample.path.suffix}"
                )
                step += 1
                attempt = 1
                logical_started = time.monotonic()
                while time.monotonic() < deadline:
                    exchange = post_convert(
                        base_url=base_url,
                        payload=payload,
                        filename=filename,
                        output_kind=output_kind,
                        password=sample.password,
                        timeout=http_timeout,
                    )
                    now_mono = time.monotonic()
                    is_busy = exchange.status_code == 503 or exchange.error_code == "BUSY"
                    with lock:
                        seq_counter[0] += 1
                        seq = seq_counter[0]
                        last_done[0] = max(last_done[0], now_mono)
                        rec: dict[str, Any] = {
                            "ts": round(time.time(), 3),
                            "elapsed_s": round(now_mono - started, 3),
                            "seq": seq,
                            "worker": worker_id,
                            "doc_id": sample.doc_id,
                            "filename": filename,
                            "format": sample.format,
                            "bytes": sample.size_bytes,
                            "output_kind": output_kind,
                            "status_code": exchange.status_code,
                            "error_code": exchange.error_code,
                            "ttfb_seconds": round(exchange.ttfb_seconds, 4)
                            if exchange.ttfb_seconds is not None
                            else None,
                            "first_page_seconds": (
                                round(exchange.first_page_seconds, 4)
                                if exchange.first_page_seconds is not None
                                else None
                            ),
                            "total_seconds": round(exchange.total_seconds, 4),
                            "end_to_end_seconds": None if is_busy else round(now_mono - logical_started, 4),
                            "response_bytes": exchange.response_bytes,
                            "retry_after": exchange.retry_after,
                            "attempt": attempt,
                            "is_retry_after_503": attempt > 1,
                        }
                        records.append(rec)
                        req_stream.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        req_stream.flush()
                    if is_busy:
                        wait_s = exchange.retry_after if exchange.retry_after is not None else 5.0
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        time.sleep(min(wait_s, remaining))
                        attempt += 1
                        continue
                    break

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = [pool.submit(worker, wid) for wid in range(concurrency)]
            for future in futures:
                future.result()

    actual_elapsed = max(last_done[0] - started, time.monotonic() - started)
    monitor.set_phase("settle")
    if settle_seconds > 0:
        _log(f"{title}: 요청 종료, {settle_seconds:.0f}초 안정화 대기")
        time.sleep(settle_seconds)
    settled_snapshot = sample_process_tree(server_pid, docker_image, baseline)
    monitor.stop()

    summary: dict[str, Any] = {
        "title": title,
        "profile": profile_name,
        "server_config": server_config_desc,
        "concurrency": concurrency,
        "unique_filenames": unique_filenames,
        "target_seconds": duration_seconds,
        "settle_seconds": settle_seconds,
        "machine": perf.machine_info(),
        "requests": summarize_requests(records, actual_elapsed),
        "procs": summarize_procs(monitor.proc_samples, baseline, settled_snapshot),
    }
    if bucket_minutes is not None:
        summary["buckets"] = summarize_soak_buckets(records, monitor.proc_samples, bucket_minutes=bucket_minutes)

    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(render_run_summary_md(title, summary), encoding="utf-8")
    req_sum = summary["requests"]
    _log(
        f"{title}: 끝 — 성공 {req_sum['succeeded_requests']}, 실패 {req_sum['failed_non_503_requests']}, "
        f"503 {req_sum['busy_503_count']}, 처리량 {req_sum['throughput_docs_per_min']} 문서/분, "
        f"p95={req_sum['latency_seconds']['p95']}s"
    )
    return summary


def run_load_suite(
    *,
    samples: Sequence[InputSample],
    out_dir: Path,
    concurrencies: Sequence[int],
    profiles: Sequence[ProfileSpec],
    minutes: float,
    port: int,
    url: str | None,
    server_pid: int | None,
    server_env: dict[str, str],
    timeout_seconds: float | None,
    http_timeout: float,
    settle_seconds: float,
    docker_image: str,
    unique_filenames: bool = False,
) -> dict[str, Any]:
    """설정 프로필 × 동시 수 조합마다 서버를 새로 띄워 부하 측정을 수행한다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    write_inputs_csv(samples, out_dir / "inputs.csv")
    runs: list[dict[str, Any]] = []
    duration_seconds = minutes * 60.0

    active_profiles = [ProfileSpec("external", None, None)] if url else list(profiles)
    for profile in active_profiles:
        for conc in concurrencies:
            step_slug = f"{profile.name.split('(')[0]}_c{conc}"
            step_dir = out_dir / step_slug
            title = f"load {profile.name} c={conc}"
            baseline = count_docker_containers(docker_image)
            if url:
                run_summary = run_steady_workload(
                    title=title,
                    profile_name=profile.name,
                    base_url=url,
                    server_pid=server_pid,
                    server_config_desc=f"external({url})",
                    samples=samples,
                    concurrency=conc,
                    duration_seconds=duration_seconds,
                    out_dir=step_dir,
                    http_timeout=http_timeout,
                    settle_seconds=settle_seconds,
                    docker_image=docker_image,
                    docker_baseline=baseline,
                    unique_filenames=unique_filenames,
                )
            else:
                cfg = ManagedServerConfig(
                    port=port,
                    max_active=profile.max_active,
                    max_waiting=profile.max_waiting,
                    timeout_seconds=timeout_seconds,
                )
                with ManagedServer(cfg, step_dir / "server.log", env=server_env) as srv:
                    run_summary = run_steady_workload(
                        title=title,
                        profile_name=profile.name,
                        base_url=srv.base_url,
                        server_pid=srv.pid,
                        server_config_desc=cfg.label(),
                        samples=samples,
                        concurrency=conc,
                        duration_seconds=duration_seconds,
                        out_dir=step_dir,
                        http_timeout=http_timeout,
                        settle_seconds=settle_seconds,
                        docker_image=docker_image,
                        docker_baseline=baseline,
                        unique_filenames=unique_filenames,
                    )
            runs.append(run_summary)

    combined = {
        "kind": "load",
        "machine": perf.machine_info(),
        "minutes_per_step": minutes,
        "concurrencies": list(concurrencies),
        "profiles": [p.name for p in active_profiles],
        "runs": runs,
    }
    (out_dir / "summary.json").write_text(json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(render_load_summary_md(runs), encoding="utf-8")
    return combined


def run_soak_suite(
    *,
    samples: Sequence[InputSample],
    out_dir: Path,
    concurrency: int,
    minutes: float,
    max_active: int,
    max_waiting: int,
    port: int,
    url: str | None,
    server_pid: int | None,
    server_env: dict[str, str],
    timeout_seconds: float | None,
    http_timeout: float,
    settle_seconds: float,
    docker_image: str,
    bucket_minutes: float,
    unique_filenames: bool = False,
) -> dict[str, Any]:
    """동시 4 장시간 연속 처리(soak)를 실행하고 10분 구간별 추이를 기록한다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    duration_seconds = minutes * 60.0
    baseline = count_docker_containers(docker_image)
    title = f"soak c={concurrency} {minutes:g}m"
    if url:
        return run_steady_workload(
            title=title,
            profile_name="external",
            base_url=url,
            server_pid=server_pid,
            server_config_desc=f"external({url})",
            samples=samples,
            concurrency=concurrency,
            duration_seconds=duration_seconds,
            out_dir=out_dir,
            http_timeout=http_timeout,
            settle_seconds=settle_seconds,
            docker_image=docker_image,
            docker_baseline=baseline,
            bucket_minutes=bucket_minutes,
            unique_filenames=unique_filenames,
        )
    cfg = ManagedServerConfig(
        port=port,
        max_active=max_active,
        max_waiting=max_waiting,
        timeout_seconds=timeout_seconds,
    )
    with ManagedServer(cfg, out_dir / "server.log", env=server_env) as srv:
        return run_steady_workload(
            title=title,
            profile_name=f"soak({max_active}x{max_waiting})",
            base_url=srv.base_url,
            server_pid=srv.pid,
            server_config_desc=cfg.label(),
            samples=samples,
            concurrency=concurrency,
            duration_seconds=duration_seconds,
            out_dir=out_dir,
            http_timeout=http_timeout,
            settle_seconds=settle_seconds,
            docker_image=docker_image,
            docker_baseline=baseline,
            bucket_minutes=bucket_minutes,
            unique_filenames=unique_filenames,
        )


def _split_jobs_and_small_samples(samples: Sequence[InputSample]) -> tuple[list[InputSample], list[InputSample]]:
    large = [s for s in samples if s.is_top5]
    if not large:
        large = sorted(samples, key=lambda s: s.size_bytes, reverse=True)[: max(1, len(samples) // 5)]
    small = [s for s in samples if s.format in ("hwpx", "pdf") and not s.is_top5]
    if not small:
        small = [s for s in samples if s.format in ("hwpx", "pdf")]
    return large, small


def run_jobs_suite(
    *,
    samples: Sequence[InputSample],
    out_dir: Path,
    minutes: float,
    job_concurrency: int,
    interactive_concurrency: int,
    max_active: int,
    max_waiting: int,
    port: int,
    url: str | None,
    server_pid: int | None,
    server_env: dict[str, str],
    timeout_seconds: float | None,
    http_timeout: float,
    settle_seconds: float,
    docker_image: str,
    unique_filenames: bool = False,
) -> dict[str, Any]:
    """B-11 재현: 상위 5% 큰 문서를 /v1/jobs로 보내며 작은 hwpx·pdf를 /v1/convert로 동시 전송한다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    large_samples, small_samples = _split_jobs_and_small_samples(samples)
    write_inputs_csv(large_samples, out_dir / "large_inputs.csv")
    write_inputs_csv(small_samples, out_dir / "small_inputs.csv")
    large_payloads = [s.path.read_bytes() for s in large_samples]
    small_payloads = [s.path.read_bytes() for s in small_samples]
    duration_seconds = minutes * 60.0
    baseline = count_docker_containers(docker_image)
    title = f"jobs B-11 large(c={job_concurrency}) + small_convert(c={interactive_concurrency}) {minutes:g}m"

    def _run_against(base_url: str, pid: int | None, cfg_desc: str) -> dict[str, Any]:
        requests_path = out_dir / "requests.jsonl"
        jobs_path = out_dir / "jobs.jsonl"
        procs_path = out_dir / "procs.jsonl"
        metrics_path = out_dir / "metrics.jsonl"

        monitor = RunMonitor(
            base_url=base_url,
            root_pid=pid,
            procs_path=procs_path,
            metrics_path=metrics_path,
            docker_image=docker_image,
            docker_baseline=baseline,
        )
        req_records: list[dict[str, Any]] = []
        job_records: list[dict[str, Any]] = []
        lock = threading.Lock()
        seq = [0, 0]

        _log(
            f"{title}: 시작(큰 문서 {len(large_samples)}건 jobs c={job_concurrency}, "
            f"작은 문서 {len(small_samples)}건 convert c={interactive_concurrency}, {duration_seconds:.0f}초)"
        )
        monitor.start()
        started = time.monotonic()
        deadline = started + duration_seconds
        last_done = [started]

        with (
            requests_path.open("w", encoding="utf-8") as req_stream,
            jobs_path.open("w", encoding="utf-8") as job_stream,
        ):

            def job_worker(wid: int) -> None:
                step = 0
                while time.monotonic() < deadline:
                    idx = (wid + step) % len(large_samples)
                    sample = large_samples[idx]
                    payload = large_payloads[idx]
                    output_kind = OUTPUT_KINDS[(wid + step) % len(OUTPUT_KINDS)]
                    filename = (
                        f"job-{idx}-w{wid}-s{step}{sample.path.suffix}"
                        if unique_filenames
                        else f"job-{idx}{sample.path.suffix}"
                    )
                    step += 1
                    ex = run_job_roundtrip(
                        base_url=base_url,
                        payload=payload,
                        filename=filename,
                        output_kind=output_kind,
                        password=sample.password,
                        timeout=http_timeout,
                    )
                    now_mono = time.monotonic()
                    with lock:
                        seq[0] += 1
                        last_done[0] = max(last_done[0], now_mono)
                        rec = {
                            "ts": round(time.time(), 3),
                            "elapsed_s": round(now_mono - started, 3),
                            "seq": seq[0],
                            "worker": wid,
                            "doc_id": sample.doc_id,
                            "format": sample.format,
                            "bytes": sample.size_bytes,
                            "output_kind": output_kind,
                            "submit_status": ex.submit_status,
                            "final_status": ex.final_status,
                            "result_status": ex.result_status,
                            "error_code": ex.error_code,
                            "submit_seconds": round(ex.submit_seconds, 4),
                            "total_seconds": round(ex.total_seconds, 4),
                            "response_bytes": ex.response_bytes,
                        }
                        job_records.append(rec)
                        job_stream.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        job_stream.flush()
                    if ex.submit_status == 503 and ex.retry_after is not None:
                        rem = deadline - time.monotonic()
                        if rem > 0:
                            time.sleep(min(ex.retry_after, rem))

            def interactive_worker(wid: int) -> None:
                step = 0
                while time.monotonic() < deadline:
                    idx = (wid + step) % len(small_samples)
                    sample = small_samples[idx]
                    payload = small_payloads[idx]
                    output_kind = OUTPUT_KINDS[(wid + step) % len(OUTPUT_KINDS)]
                    filename = (
                        f"small-{idx}-w{wid}-s{step}{sample.path.suffix}"
                        if unique_filenames
                        else f"small-{idx}{sample.path.suffix}"
                    )
                    step += 1
                    attempt = 1
                    logical_started = time.monotonic()
                    while time.monotonic() < deadline:
                        ex = post_convert(
                            base_url=base_url,
                            payload=payload,
                            filename=filename,
                            output_kind=output_kind,
                            password=sample.password,
                            timeout=http_timeout,
                        )
                        now_mono = time.monotonic()
                        is_busy = ex.status_code == 503 or ex.error_code == "BUSY"
                        with lock:
                            seq[1] += 1
                            last_done[0] = max(last_done[0], now_mono)
                            rec = {
                                "ts": round(time.time(), 3),
                                "elapsed_s": round(now_mono - started, 3),
                                "seq": seq[1],
                                "worker": wid,
                                "doc_id": sample.doc_id,
                                "filename": filename,
                                "format": sample.format,
                                "bytes": sample.size_bytes,
                                "output_kind": output_kind,
                                "status_code": ex.status_code,
                                "error_code": ex.error_code,
                                "ttfb_seconds": round(ex.ttfb_seconds, 4) if ex.ttfb_seconds is not None else None,
                                "first_page_seconds": (
                                    round(ex.first_page_seconds, 4) if ex.first_page_seconds is not None else None
                                ),
                                "total_seconds": round(ex.total_seconds, 4),
                                "end_to_end_seconds": None if is_busy else round(now_mono - logical_started, 4),
                                "response_bytes": ex.response_bytes,
                                "retry_after": ex.retry_after,
                                "attempt": attempt,
                                "is_retry_after_503": attempt > 1,
                            }
                            req_records.append(rec)
                            req_stream.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            req_stream.flush()
                        if is_busy:
                            rem = deadline - time.monotonic()
                            if rem <= 0:
                                break
                            time.sleep(min(ex.retry_after if ex.retry_after is not None else 5.0, rem))
                            attempt += 1
                            continue
                        break

            with ThreadPoolExecutor(max_workers=job_concurrency + interactive_concurrency) as pool:
                futures = [pool.submit(job_worker, wid) for wid in range(job_concurrency)] + [
                    pool.submit(interactive_worker, wid) for wid in range(interactive_concurrency)
                ]
                for future in futures:
                    future.result()

        actual_elapsed = max(last_done[0] - started, time.monotonic() - started)
        monitor.set_phase("settle")
        if settle_seconds > 0:
            _log(f"{title}: 요청 종료, {settle_seconds:.0f}초 안정화 대기")
            time.sleep(settle_seconds)
        settled_snapshot = sample_process_tree(pid, docker_image, baseline)
        monitor.stop()

        job_ok = [r for r in job_records if r["final_status"] == "succeeded" and r["result_status"] == 200]
        job_busy = [r for r in job_records if r["submit_status"] == 503]
        job_fail = [r for r in job_records if r not in job_ok and r not in job_busy]
        jobs_summary: dict[str, Any] = {
            "total_jobs": len(job_records),
            "succeeded_jobs": len(job_ok),
            "failed_jobs": len(job_fail),
            "busy_503_count": len(job_busy),
            "throughput_jobs_per_min": round(len(job_ok) / (actual_elapsed / 60.0), 2) if actual_elapsed > 0 else 0.0,
            "submit_latency_seconds": latency_stats([float(r["submit_seconds"]) for r in job_ok]),
            "total_latency_seconds": latency_stats([float(r["total_seconds"]) for r in job_ok]),
        }
        summary: dict[str, Any] = {
            "kind": "jobs",
            "title": title,
            "profile": f"jobs({max_active}x{max_waiting})",
            "server_config": cfg_desc,
            "concurrency": interactive_concurrency,
            "job_concurrency": job_concurrency,
            "interactive_concurrency": interactive_concurrency,
            "unique_filenames": unique_filenames,
            "target_seconds": duration_seconds,
            "settle_seconds": settle_seconds,
            "machine": perf.machine_info(),
            "requests": summarize_requests(req_records, actual_elapsed),
            "jobs": jobs_summary,
            "procs": summarize_procs(monitor.proc_samples, baseline, settled_snapshot),
        }
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        md = render_run_summary_md(title, summary)
        md += (
            "\n## 비동기 큰 문서 작업(/v1/jobs) 요약\n\n"
            f"- 총 제출: `{jobs_summary['total_jobs']}`, 성공: `{jobs_summary['succeeded_jobs']}`, "
            f"실패: `{jobs_summary['failed_jobs']}`, 503: `{jobs_summary['busy_503_count']}`\n"
            f"- 작업 처리량: `{jobs_summary['throughput_jobs_per_min']} 문서/분`\n"
            f"- 제출 응답 지연: p50=`{jobs_summary['submit_latency_seconds']['p50']}s`, "
            f"p95=`{jobs_summary['submit_latency_seconds']['p95']}s`\n"
            f"- 제출~결과 완료 지연: p50=`{jobs_summary['total_latency_seconds']['p50']}s`, "
            f"p95=`{jobs_summary['total_latency_seconds']['p95']}s`, max=`{jobs_summary['total_latency_seconds']['max']}s`\n"
        )
        (out_dir / "summary.md").write_text(md, encoding="utf-8")
        req_sum = summary["requests"]
        _log(
            f"{title}: 끝 — 작은 convert 성공 {req_sum['succeeded_requests']} "
            f"(p95={req_sum['latency_seconds']['p95']}s, p99={req_sum['latency_seconds']['p99']}s), "
            f"큰 jobs 성공 {jobs_summary['succeeded_jobs']} (실패 {jobs_summary['failed_jobs']})"
        )
        return summary

    if url:
        return _run_against(url, server_pid, f"external({url})")
    cfg = ManagedServerConfig(
        port=port,
        max_active=max_active,
        max_waiting=max_waiting,
        timeout_seconds=timeout_seconds,
    )
    with ManagedServer(cfg, out_dir / "server.log", env=server_env) as srv:
        return _run_against(srv.base_url, srv.pid, cfg.label())
