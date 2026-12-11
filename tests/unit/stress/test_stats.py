import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from stress.monitor import parse_prometheus_metrics
from stress.stats import latency_stats, percentile, summarize_procs, summarize_requests, summarize_soak_buckets
from stress.workload import parse_profile

from docengine.bench import perf


def test_percentile_matches_perf_p95_and_handles_edge_cases() -> None:
    assert percentile([], 50) is None
    assert percentile([3.5], 50) == 3.5
    assert percentile([3.5], 99) == 3.5

    sample = [10.0, 2.0, 5.0, 1.0, 8.0, 9.0, 3.0, 4.0, 6.0, 7.0]
    assert percentile(sample, 50) == 5.0
    assert percentile(sample, 95) == perf.p95(sample) == 10.0
    assert percentile(sample, 99) == 10.0

    larger = [float(i) for i in range(1, 101)]
    assert percentile(larger, 50) == 50.0
    assert percentile(larger, 95) == perf.p95(larger) == 95.0
    assert percentile(larger, 99) == 99.0

    with pytest.raises(ValueError):
        percentile(sample, 0)
    with pytest.raises(ValueError):
        percentile(sample, 101)


def test_latency_stats_computes_summary_fields() -> None:
    empty = latency_stats([])
    assert empty == {"count": 0, "p50": None, "p95": None, "p99": None, "max": None, "mean": None}

    stats = latency_stats([1.0, 2.0, 3.0, 4.0])
    assert stats["count"] == 4
    assert stats["p50"] == 2.0
    assert stats["p95"] == 4.0
    assert stats["p99"] == 4.0
    assert stats["max"] == 4.0
    assert stats["mean"] == 2.5


def test_summarize_requests_separates_503_and_groups_by_format() -> None:
    records = [
        {
            "format": "hwp",
            "output_kind": "package",
            "status_code": 200,
            "error_code": None,
            "ttfb_seconds": 0.2,
            "total_seconds": 1.0,
        },
        {
            "format": "hwp",
            "output_kind": "markdown",
            "status_code": 503,
            "error_code": "BUSY",
            "ttfb_seconds": 0.01,
            "total_seconds": 0.01,
        },
        {
            "format": "hwp",
            "output_kind": "markdown",
            "status_code": 200,
            "error_code": None,
            "ttfb_seconds": 0.4,
            "total_seconds": 2.0,
        },
        {
            "format": "pdf",
            "output_kind": "package",
            "status_code": 422,
            "error_code": "CORRUPT",
            "ttfb_seconds": 0.1,
            "total_seconds": 0.5,
        },
        {
            "format": "pdf",
            "output_kind": "package",
            "status_code": 200,
            "error_code": "LIMIT_EXCEEDED",
            "ttfb_seconds": 0.3,
            "total_seconds": 3.0,
        },
    ]
    summary = summarize_requests(records, elapsed_seconds=120.0)
    assert summary["total_requests"] == 5
    assert summary["busy_503_count"] == 1
    assert summary["non_503_requests"] == 4
    assert summary["succeeded_requests"] == 2
    assert summary["failed_non_503_requests"] == 2
    assert summary["throughput_docs_per_min"] == 1.0
    assert summary["status_codes"] == {"200": 3, "422": 1, "503": 1}
    assert summary["error_codes"] == {"BUSY": 1, "CORRUPT": 1, "LIMIT_EXCEEDED": 1}
    assert summary["latency_seconds"]["p50"] == 1.0
    assert summary["latency_seconds"]["p95"] == 2.0
    assert summary["by_format"]["hwp"]["busy_503"] == 1
    assert summary["by_format"]["hwp"]["succeeded"] == 2
    assert summary["by_format"]["pdf"]["failed"] == 2


def test_summarize_procs_and_soak_buckets() -> None:
    mib = 1024 * 1024
    proc_recs = [
        {
            "elapsed_s": 10.0,
            "phase": "run",
            "server_alive": True,
            "server_rss_bytes": 100 * mib,
            "total_rss_bytes": 300 * mib,
            "descendant_count": 2,
            "zombie_count": 0,
            "docker_lo_delta": 1,
        },
        {
            "elapsed_s": 650.0,
            "phase": "run",
            "server_alive": True,
            "server_rss_bytes": 150 * mib,
            "total_rss_bytes": 450 * mib,
            "descendant_count": 4,
            "zombie_count": 1,
            "docker_lo_delta": 2,
        },
    ]
    settled = {
        "server_alive": True,
        "server_rss_bytes": 120 * mib,
        "total_rss_bytes": 120 * mib,
        "descendant_count": 0,
        "zombie_count": 0,
        "soffice_proc_count": 0,
        "docker_lo_containers": 1,
        "docker_lo_delta": 0,
    }
    proc_sum = summarize_procs(proc_recs, docker_baseline=1, settled_snapshot=settled)
    assert proc_sum["server_died"] is False
    assert proc_sum["server_rss_mib"] == {"start": 100.0, "max": 150.0, "end": 150.0}
    assert proc_sum["total_rss_mib"]["max"] == 450.0
    assert proc_sum["descendants_max"] == 4
    assert proc_sum["zombies_max"] == 1
    assert proc_sum["after_settle"]["descendant_count"] == 0
    assert proc_sum["after_settle"]["docker_lo_delta"] == 0

    req_recs = [
        {"elapsed_s": 100.0, "status_code": 200, "error_code": None, "total_seconds": 2.0},
        {"elapsed_s": 700.0, "status_code": 200, "error_code": None, "total_seconds": 4.0},
    ]
    buckets = summarize_soak_buckets(req_recs, proc_recs, bucket_minutes=10.0)
    assert len(buckets) == 2
    assert buckets[0]["bucket"] == "0~10m"
    assert buckets[0]["succeeded"] == 1
    assert buckets[0]["server_rss_max_mib"] == 100.0
    assert buckets[1]["bucket"] == "10~20m"
    assert buckets[1]["succeeded"] == 1
    assert buckets[1]["server_rss_max_mib"] == 150.0


def test_parse_prometheus_metrics_and_profile() -> None:
    text = (
        "# TYPE docengine_queue_length gauge\n"
        "docengine_queue_length 3\n"
        'docengine_requests_total{format="hwp5"} 12\n'
        "docengine_duration_seconds_sum 45.678\n"
    )
    parsed = parse_prometheus_metrics(text)
    assert parsed == {
        "docengine_queue_length": 3.0,
        'docengine_requests_total{format="hwp5"}': 12.0,
        "docengine_duration_seconds_sum": 45.678,
    }

    assert parse_profile("default").max_active is None
    assert (parse_profile("expanded").max_active, parse_profile("expanded").max_waiting) == (4, 32)
    assert (parse_profile("8x64").max_active, parse_profile("8x64").max_waiting) == (8, 64)
    with pytest.raises(ValueError):
        parse_profile("invalid")


def test_summarize_requests_computes_end_to_end_latency_and_in_flight_overlap() -> None:
    records = [
        # worker 0: 503 후 5초 대기 뒤 재시도 성공(단일 시도 2.0s, 첫 시도~성공 7.01s)
        {
            "worker": 0,
            "doc_id": "d1",
            "filename": "doc-0.hwp",
            "format": "hwp",
            "output_kind": "package",
            "status_code": 503,
            "error_code": "BUSY",
            "elapsed_s": 1.01,
            "total_seconds": 0.01,
            "ttfb_seconds": 0.01,
            "attempt": 1,
        },
        {
            "worker": 0,
            "doc_id": "d1",
            "filename": "doc-0.hwp",
            "format": "hwp",
            "output_kind": "package",
            "status_code": 200,
            "error_code": None,
            "elapsed_s": 8.01,
            "total_seconds": 2.0,
            "ttfb_seconds": 0.5,
            "attempt": 2,
        },
        # worker 1: worker 0과 같은 (d1, doc-0.hwp) 구간(6.01~8.01) 안에 시작 → 겹침 1건
        {
            "worker": 1,
            "doc_id": "d1",
            "filename": "doc-0.hwp",
            "format": "hwp",
            "output_kind": "markdown",
            "status_code": 200,
            "error_code": None,
            "elapsed_s": 8.5,
            "total_seconds": 1.5,
            "ttfb_seconds": 1.5,
            "attempt": 1,
        },
        # worker 2: 다른 파일 이름으로 같은 doc_id 요청 → InFlight 겹침 아님
        {
            "worker": 2,
            "doc_id": "d1",
            "filename": "doc-0-w2-s1.hwp",
            "format": "hwp",
            "output_kind": "package",
            "status_code": 200,
            "error_code": None,
            "elapsed_s": 8.2,
            "total_seconds": 1.2,
            "ttfb_seconds": 0.4,
            "attempt": 1,
        },
    ]
    summary = summarize_requests(records, elapsed_seconds=60.0)
    assert summary["succeeded_requests"] == 3
    assert summary["busy_503_count"] == 1
    assert summary["in_flight_overlap_count"] == 1
    assert summary["unique_succeeded_requests"] == 2
    assert summary["throughput_docs_per_min"] == 3.0
    assert summary["unique_throughput_docs_per_min"] == 2.0
    assert summary["latency_seconds"]["max"] == 2.0
    assert summary["end_to_end_latency_seconds"]["max"] == 7.01
    assert summary["end_to_end_latency_seconds"]["p50"] == 1.5
