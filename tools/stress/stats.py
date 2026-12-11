"""요청·프로세스 측정 기록의 통계 계산과 summary.json·summary.md 생성."""

from __future__ import annotations

import collections
import math
from collections.abc import Mapping, Sequence
from typing import Any


def percentile(values: Sequence[float], q: float) -> float | None:
    """가장 가까운 순위 방식의 q번째 백분위수(docengine.bench.perf.p95와 같은 정의)."""
    if not values:
        return None
    if not 0 < q <= 100:
        raise ValueError(f"백분위 q는 (0, 100] 범위여야 한다: {q}")
    ordered = sorted(values)
    rank = max(1, math.ceil(q * len(ordered) / 100.0))
    return float(ordered[rank - 1])


def latency_stats(values: Sequence[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "p50": None, "p95": None, "p99": None, "max": None, "mean": None}
    return {
        "count": len(values),
        "p50": _r(percentile(values, 50)),
        "p95": _r(percentile(values, 95)),
        "p99": _r(percentile(values, 99)),
        "max": _r(max(values)),
        "mean": _r(sum(values) / len(values)),
    }


def _r(value: float | None, digits: int = 4) -> float | None:
    return round(value, digits) if value is not None else None


def _mib(nbytes: float | None) -> float | None:
    if nbytes is None:
        return None
    return round(float(nbytes) / (1024 * 1024), 2)


def _compute_end_to_end_latencies(records: Sequence[Mapping[str, Any]]) -> list[float]:
    """첫 시도(503 재시도 포함)부터 최종 성공까지 걸린 논리 요청 지연(초)을 계산한다."""
    e2e: list[float] = []
    first_start_by_worker: dict[Any, float] = {}
    for rec in records:
        status = int(rec.get("status_code", 0))
        err = rec.get("error_code")
        worker = rec.get("worker")
        attempt = int(rec.get("attempt", 1))
        total_s = float(rec.get("total_seconds", 0.0))
        elapsed_s = rec.get("elapsed_s")

        if status == 200 and not err:
            explicit = rec.get("end_to_end_seconds")
            if explicit is not None:
                e2e.append(float(explicit))
                first_start_by_worker.pop(worker, None)
                continue
            if elapsed_s is not None and worker in first_start_by_worker:
                e2e.append(max(total_s, float(elapsed_s) - first_start_by_worker.pop(worker)))
            else:
                e2e.append(total_s)
                first_start_by_worker.pop(worker, None)
        elif status == 503 or err == "BUSY":
            if attempt == 1 and elapsed_s is not None:
                first_start_by_worker[worker] = float(elapsed_s) - total_s
        else:
            first_start_by_worker.pop(worker, None)
    return e2e


def _count_in_flight_overlaps(records: Sequence[Mapping[str, Any]]) -> int:
    """같은 문서·파일 이름의 진행 중 구간과 시작 시각이 겹친 성공 요청 수(InFlight 공유 추정)를 센다."""
    intervals_by_key: dict[tuple[str, str], list[tuple[float, float]]] = collections.defaultdict(list)
    for rec in records:
        if int(rec.get("status_code", 0)) != 200 or rec.get("error_code"):
            continue
        elapsed_s = rec.get("elapsed_s")
        if elapsed_s is None:
            continue
        end = float(elapsed_s)
        start = end - float(rec.get("total_seconds", 0.0))
        key = (str(rec.get("doc_id") or ""), str(rec.get("filename") or ""))
        intervals_by_key[key].append((start, end))

    overlaps = 0
    for intervals in intervals_by_key.values():
        ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
        active_max_end: float | None = None
        for start, end in ordered:
            if active_max_end is not None and start < active_max_end:
                overlaps += 1
            if active_max_end is None or end > active_max_end:
                active_max_end = end
    return overlaps


def summarize_requests(records: Sequence[Mapping[str, Any]], elapsed_seconds: float) -> dict[str, Any]:
    """requests.jsonl 레코드 묶음을 처리량·지연·상태 코드·오류 코드별로 요약한다."""
    status_counts: collections.Counter[str] = collections.Counter()
    error_counts: collections.Counter[str] = collections.Counter()
    output_counts: collections.Counter[str] = collections.Counter()
    by_format_total: dict[str, list[float]] = collections.defaultdict(list)
    by_format_ttfb: dict[str, list[float]] = collections.defaultdict(list)
    by_format_counts: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"requests": 0, "succeeded": 0, "failed": 0, "busy_503": 0}
    )
    succeeded_totals: list[float] = []
    succeeded_ttfb: list[float] = []
    all_non_503_totals: list[float] = []
    busy_503_count = 0
    succeeded_count = 0

    for rec in records:
        status = int(rec.get("status_code", 0))
        err = rec.get("error_code")
        fmt = str(rec.get("format") or "unknown")
        out_kind = str(rec.get("output_kind") or "unknown")
        total_s = float(rec.get("total_seconds", 0.0))
        ttfb_s = rec.get("ttfb_seconds")

        status_counts[str(status)] += 1
        output_counts[out_kind] += 1
        by_format_counts[fmt]["requests"] += 1

        if status == 503 or err == "BUSY":
            busy_503_count += 1
            by_format_counts[fmt]["busy_503"] += 1
            error_counts[str(err or "BUSY")] += 1
            continue

        all_non_503_totals.append(total_s)
        if status == 200 and not err:
            succeeded_count += 1
            by_format_counts[fmt]["succeeded"] += 1
            succeeded_totals.append(total_s)
            by_format_total[fmt].append(total_s)
            if ttfb_s is not None:
                succeeded_ttfb.append(float(ttfb_s))
                by_format_ttfb[fmt].append(float(ttfb_s))
        else:
            by_format_counts[fmt]["failed"] += 1
            error_counts[str(err or f"HTTP_{status}")] += 1

    minutes = elapsed_seconds / 60.0 if elapsed_seconds > 0 else 0.0
    non_503_total = len(records) - busy_503_count
    e2e_totals = _compute_end_to_end_latencies(records)
    overlap_count = _count_in_flight_overlaps(records)
    unique_succeeded = max(0, succeeded_count - overlap_count)
    by_format: dict[str, Any] = {}
    for fmt in sorted(by_format_counts):
        by_format[fmt] = {
            **by_format_counts[fmt],
            "latency_seconds": latency_stats(by_format_total[fmt]),
            "ttfb_seconds": latency_stats(by_format_ttfb[fmt]),
        }

    return {
        "elapsed_seconds": _r(elapsed_seconds, 2),
        "total_requests": len(records),
        "non_503_requests": non_503_total,
        "succeeded_requests": succeeded_count,
        "failed_non_503_requests": non_503_total - succeeded_count,
        "busy_503_count": busy_503_count,
        "in_flight_overlap_count": overlap_count,
        "unique_succeeded_requests": unique_succeeded,
        "throughput_docs_per_min": _r(succeeded_count / minutes, 2) if minutes > 0 else 0.0,
        "unique_throughput_docs_per_min": _r(unique_succeeded / minutes, 2) if minutes > 0 else 0.0,
        "all_completed_docs_per_min": _r(non_503_total / minutes, 2) if minutes > 0 else 0.0,
        "latency_seconds": latency_stats(succeeded_totals),
        "end_to_end_latency_seconds": latency_stats(e2e_totals),
        "ttfb_seconds": latency_stats(succeeded_ttfb),
        "all_non_503_latency_seconds": latency_stats(all_non_503_totals),
        "status_codes": dict(sorted(status_counts.items())),
        "error_codes": dict(sorted(error_counts.items())),
        "output_kinds": dict(sorted(output_counts.items())),
        "by_format": by_format,
    }


def summarize_procs(
    records: Sequence[Mapping[str, Any]],
    docker_baseline: int | None,
    settled_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """procs.jsonl 기록에서 서버·자손 RSS 시작·최대·끝과 30초 뒤 잔류 수를 계산한다."""
    run_recs = [r for r in records if r.get("phase") == "run"] or list(records)
    server_rss = [int(r["server_rss_bytes"]) for r in run_recs if r.get("server_rss_bytes") is not None]
    total_rss = [int(r["total_rss_bytes"]) for r in run_recs if r.get("total_rss_bytes") is not None]
    desc_counts = [int(r["descendant_count"]) for r in run_recs if r.get("descendant_count") is not None]
    zombie_counts = [int(r["zombie_count"]) for r in run_recs if r.get("zombie_count") is not None]
    docker_deltas = [int(r["docker_lo_delta"]) for r in run_recs if r.get("docker_lo_delta") is not None]
    alive_flags = [bool(r["server_alive"]) for r in run_recs if r.get("server_alive") is not None]
    settled = settled_snapshot or (records[-1] if records else {})
    return {
        "samples": len(records),
        "server_died": any(not flag for flag in alive_flags),
        "server_rss_mib": {
            "start": _mib(server_rss[0]) if server_rss else None,
            "max": _mib(max(server_rss)) if server_rss else None,
            "end": _mib(server_rss[-1]) if server_rss else None,
        },
        "total_rss_mib": {
            "start": _mib(total_rss[0]) if total_rss else None,
            "max": _mib(max(total_rss)) if total_rss else None,
            "end": _mib(total_rss[-1]) if total_rss else None,
        },
        "descendants_max": max(desc_counts) if desc_counts else None,
        "zombies_max": max(zombie_counts) if zombie_counts else None,
        "docker_lo_baseline": docker_baseline,
        "docker_lo_delta_max": max(docker_deltas) if docker_deltas else None,
        "after_settle": {
            "server_alive": settled.get("server_alive"),
            "server_rss_mib": _mib(settled.get("server_rss_bytes")),
            "total_rss_mib": _mib(settled.get("total_rss_bytes")),
            "descendant_count": settled.get("descendant_count"),
            "zombie_count": settled.get("zombie_count"),
            "soffice_proc_count": settled.get("soffice_proc_count"),
            "docker_lo_containers": settled.get("docker_lo_containers"),
            "docker_lo_delta": settled.get("docker_lo_delta"),
        },
    }


def summarize_soak_buckets(
    req_records: Sequence[Mapping[str, Any]],
    proc_records: Sequence[Mapping[str, Any]],
    bucket_minutes: float = 10.0,
) -> list[dict[str, Any]]:
    """soak 실행을 bucket_minutes 구간별로 나눠 RSS·자손 수·처리량·지연 추이를 계산한다."""
    bucket_sec = bucket_minutes * 60.0
    if bucket_sec <= 0:
        raise ValueError(f"bucket_minutes는 양수여야 한다: {bucket_minutes}")
    run_procs = [r for r in proc_records if r.get("phase") == "run"]
    max_elapsed = max(
        [float(r.get("elapsed_s", 0.0)) for r in req_records] + [float(r.get("elapsed_s", 0.0)) for r in run_procs],
        default=0.0,
    )
    if max_elapsed <= 0 and not req_records and not run_procs:
        return []
    bucket_count = max(1, math.ceil(max_elapsed / bucket_sec))
    buckets: list[dict[str, Any]] = []
    for idx in range(bucket_count):
        lo = idx * bucket_sec
        hi = (idx + 1) * bucket_sec
        reqs = [r for r in req_records if lo <= float(r.get("elapsed_s", 0.0)) < hi]
        procs = [r for r in run_procs if lo <= float(r.get("elapsed_s", 0.0)) < hi]
        ok_lat = [
            float(r["total_seconds"]) for r in reqs if int(r.get("status_code", 0)) == 200 and not r.get("error_code")
        ]
        busy = sum(1 for r in reqs if int(r.get("status_code", 0)) == 503 or r.get("error_code") == "BUSY")
        failed = len(reqs) - len(ok_lat) - busy
        srv_rss = [int(r["server_rss_bytes"]) for r in procs if r.get("server_rss_bytes") is not None]
        tot_rss = [int(r["total_rss_bytes"]) for r in procs if r.get("total_rss_bytes") is not None]
        descs = [int(r["descendant_count"]) for r in procs if r.get("descendant_count") is not None]
        zombies = [int(r["zombie_count"]) for r in procs if r.get("zombie_count") is not None]
        d_deltas = [int(r["docker_lo_delta"]) for r in procs if r.get("docker_lo_delta") is not None]
        buckets.append(
            {
                "bucket": f"{idx * bucket_minutes:g}~{(idx + 1) * bucket_minutes:g}m",
                "requests": len(reqs),
                "succeeded": len(ok_lat),
                "failed": failed,
                "busy_503": busy,
                "throughput_docs_per_min": _r(len(ok_lat) / bucket_minutes, 2),
                "p50_s": _r(percentile(ok_lat, 50)),
                "p95_s": _r(percentile(ok_lat, 95)),
                "server_rss_med_mib": _mib(percentile(srv_rss, 50)) if srv_rss else None,
                "server_rss_max_mib": _mib(max(srv_rss)) if srv_rss else None,
                "total_rss_max_mib": _mib(max(tot_rss)) if tot_rss else None,
                "descendants_avg": _r(sum(descs) / len(descs), 2) if descs else None,
                "descendants_max": max(descs) if descs else None,
                "zombies_max": max(zombies) if zombies else None,
                "docker_delta_max": max(d_deltas) if d_deltas else None,
            }
        )
    return buckets


def _fmt_num(val: Any, suffix: str = "") -> str:
    if val is None:
        return "-"
    return f"{val}{suffix}"


def render_run_summary_md(title: str, summary: Mapping[str, Any]) -> str:
    """단일 실행(load 단계 하나 또는 soak)의 summary.md 텍스트를 만든다."""
    req = summary["requests"]
    proc = summary["procs"]
    lat = req["latency_seconds"]
    e2e = req.get("end_to_end_latency_seconds") or lat
    ttfb = req["ttfb_seconds"]
    lines = [
        f"# {title}",
        "",
        f"- 서버 설정: `{summary.get('server_config')}`",
        f"- 동시 수: `{summary.get('concurrency')}` / 경과 시간: `{req['elapsed_seconds']}초`",
        f"- 처리량(성공): `{req['throughput_docs_per_min']} 문서/분` (고유 변환 추정 `{req.get('unique_throughput_docs_per_min', req['throughput_docs_per_min'])} 문서/분`, InFlight 겹침 추정 `{req.get('in_flight_overlap_count', 0)}건`, 성공 {req['succeeded_requests']} / 503을 뺀 전체 {req['non_503_requests']} / 503 재시도 {req['busy_503_count']})",
        f"- 단일 성공 시도 지연: p50={_fmt_num(lat['p50'], 's')}, p95={_fmt_num(lat['p95'], 's')}, p99={_fmt_num(lat['p99'], 's')}, max={_fmt_num(lat['max'], 's')}",
        f"- 첫 시도~성공 지연(503 대기 포함): p50={_fmt_num(e2e['p50'], 's')}, p95={_fmt_num(e2e['p95'], 's')}, p99={_fmt_num(e2e['p99'], 's')}, max={_fmt_num(e2e['max'], 's')}",
        f"- TTFB(첫 바이트 수신, 성공): p50={_fmt_num(ttfb['p50'], 's')}, p95={_fmt_num(ttfb['p95'], 's')}, p99={_fmt_num(ttfb['p99'], 's')}",
        f"- 상태 코드별 수: `{req['status_codes']}`",
        f"- 오류 코드별 수: `{req['error_codes']}`",
        f"- 서버 RSS(MiB): 시작={_fmt_num(proc['server_rss_mib']['start'])}, 최대={_fmt_num(proc['server_rss_mib']['max'])}, 끝={_fmt_num(proc['server_rss_mib']['end'])} (자손 포함 최대={_fmt_num(proc['total_rss_mib']['max'])})",
        f"- 종료 후 안정화 시점 잔류: 자손={_fmt_num(proc['after_settle']['descendant_count'])}, 좀비={_fmt_num(proc['after_settle']['zombie_count'])}, docker_lo={_fmt_num(proc['after_settle']['docker_lo_containers'])} (기준 대비 {_fmt_num(proc['after_settle']['docker_lo_delta'])})",
        "",
        "## 형식별 지연(성공 요청 기준)",
        "",
        "| 형식 | 요청 | 성공 | 실패 | 503 | p50(s) | p95(s) | p99(s) | TTFB p50(s) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for fmt, entry in sorted(req["by_format"].items()):
        fl = entry["latency_seconds"]
        ft = entry["ttfb_seconds"]
        lines.append(
            f"| {fmt} | {entry['requests']} | {entry['succeeded']} | {entry['failed']} | {entry['busy_503']} "
            f"| {_fmt_num(fl['p50'])} | {_fmt_num(fl['p95'])} | {_fmt_num(fl['p99'])} | {_fmt_num(ft['p50'])} |"
        )
    buckets = summary.get("buckets")
    if buckets:
        lines.extend(
            [
                "",
                "## 구간별 추이",
                "",
                "| 구간 | 성공 | 실패 | 503 | 처리량(건/분) | p50(s) | p95(s) | 서버 RSS 중앙/최대(MiB) | 전체 RSS 최대(MiB) | 자손 평균/최대 | docker 증분 최대 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for b in buckets:
            lines.append(
                f"| {b['bucket']} | {b['succeeded']} | {b['failed']} | {b['busy_503']} | {b['throughput_docs_per_min']} "
                f"| {_fmt_num(b['p50_s'])} | {_fmt_num(b['p95_s'])} "
                f"| {_fmt_num(b['server_rss_med_mib'])} / {_fmt_num(b['server_rss_max_mib'])} "
                f"| {_fmt_num(b['total_rss_max_mib'])} "
                f"| {_fmt_num(b['descendants_avg'])} / {_fmt_num(b['descendants_max'])} "
                f"| {_fmt_num(b['docker_delta_max'])} |"
            )
    return "\n".join(lines) + "\n"


def render_load_summary_md(runs: Sequence[Mapping[str, Any]]) -> str:
    """여러 설정·동시 수의 load 실행을 한 표로 모은 summary.md 텍스트를 만든다."""
    lines = [
        "# 동시 부하 측정 요약(load)",
        "",
        "| 설정 | 동시 수 | 성공 | 실패 | 503 | 처리량(문서/분) | p50(s) | p95(s) | p99(s) | 서버 RSS 시작/최대/끝(MiB) | 전체 RSS 최대(MiB) | 30초 뒤 자손/docker 증분 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in runs:
        req = item["requests"]
        proc = item["procs"]
        lat = req["latency_seconds"]
        rss = proc["server_rss_mib"]
        settle = proc["after_settle"]
        lines.append(
            f"| {item['profile']} | {item['concurrency']} | {req['succeeded_requests']} "
            f"| {req['failed_non_503_requests']} | {req['busy_503_count']} | {req['throughput_docs_per_min']} "
            f"| {_fmt_num(lat['p50'])} | {_fmt_num(lat['p95'])} | {_fmt_num(lat['p99'])} "
            f"| {_fmt_num(rss['start'])}/{_fmt_num(rss['max'])}/{_fmt_num(rss['end'])} "
            f"| {_fmt_num(proc['total_rss_mib']['max'])} "
            f"| {_fmt_num(settle['descendant_count'])}/{_fmt_num(settle['docker_lo_delta'])} |"
        )
    return "\n".join(lines) + "\n"
