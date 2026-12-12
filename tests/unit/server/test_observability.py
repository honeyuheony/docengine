"""MetricsRegistry 히스토그램 버킷·라벨 이스케이프·지표 출력 단위 시험."""

from __future__ import annotations

from docengine.server.jobs import JOB_STATES
from docengine.server.observability import (
    DURATION_BUCKETS,
    REQUEST_ID_PATTERN,
    MetricsRegistry,
    resolve_request_id,
)
from docengine.server.pool import RECYCLE_REASONS, PoolSnapshot


def test_metrics_registry_histogram_buckets_and_prometheus_format() -> None:
    registry = MetricsRegistry()
    registry.record_legacy_conversion_success("hwp5")
    registry.record_http_request("/v1/convert", "hwp5", 200)
    registry.record_error("/v1/convert", "BUSY")
    registry.observe_conversion_duration("/v1/convert", "hwp5", 0.05)
    registry.observe_conversion_duration("/v1/convert", "hwp5", 1.5)
    registry.observe_conversion_duration("/v1/convert", "hwp5", 700.0)

    snap = PoolSnapshot(
        ready=True,
        workers_alive=2,
        workers_target=2,
        workers_idle=1,
        workers_busy=1,
        replacements=3,
        consecutive_start_failures=0,
        ocr_preloaded_workers=0,
        start_failures_total=2,
        recycles_by_reason=(("max_jobs", 2), ("killed", 1)),
    )
    text = registry.render_prometheus(
        active=1,
        waiting=2,
        job_counts={"queued": 2, "running": 1, "succeeded": 3},
        job_store_bytes=4096,
        pool_snapshot=snap,
        is_ready=True,
    )

    assert "docengine_queue_length 3" in text
    assert "docengine_active 1" in text
    assert "docengine_waiting 2" in text
    assert 'docengine_requests_total{format="hwp5"} 1' in text
    assert "docengine_failures_total 0" in text
    assert 'docengine_http_requests_total{endpoint="/v1/convert",format="hwp5",status="200"} 1' in text
    assert 'docengine_errors_total{endpoint="/v1/convert",code="BUSY"} 1' in text
    assert 'docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="hwp5",le="0.1"} 1' in text
    assert 'docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="hwp5",le="2.5"} 2' in text
    assert 'docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="hwp5",le="600"} 2' in text
    assert 'docengine_request_duration_seconds_bucket{endpoint="/v1/convert",format="hwp5",le="+Inf"} 3' in text
    assert 'docengine_request_duration_seconds_count{endpoint="/v1/convert",format="hwp5"} 3' in text
    assert "docengine_worker_start_failures_total 2" in text
    assert 'docengine_worker_recycles_total{reason="max_jobs"} 2' in text
    assert 'docengine_worker_recycles_total{reason="killed"} 1' in text
    assert "docengine_job_store_bytes 4096" in text
    assert "docengine_ready 1" in text
    for reason in RECYCLE_REASONS:
        assert f'docengine_worker_recycles_total{{reason="{reason}"}}' in text
    for state in JOB_STATES:
        assert f'docengine_jobs{{state="{state}"}}' in text
    assert DURATION_BUCKETS[0] == 0.1 and DURATION_BUCKETS[-1] == 600.0


def test_resolve_request_id_accepts_valid_and_replaces_invalid() -> None:
    assert resolve_request_id("a") == "a"
    assert resolve_request_id("A-Z_0-9" * 10) == "A-Z_0-9" * 10
    assert resolve_request_id("x" * 128) == "x" * 128
    for bad in (None, "", "x" * 129, "bad id", "a/b", "한글", "line\nbreak"):
        generated = resolve_request_id(bad)
        assert generated != bad
        assert REQUEST_ID_PATTERN.fullmatch(generated)
