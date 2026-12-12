"""변환 서버의 Prometheus 운영 지표 수집·직렬화(REQ-SRV-035).

기존 호환 지표(docengine_queue_length, docengine_requests_total{format}, docengine_failures_total,
docengine_duration_seconds)는 이름과 라벨 구성을 유지하고, 운영 진단용 세분화 지표를 함께 내보낸다.
"""

from __future__ import annotations

import sys
import threading
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from docengine.engines.worker import current_rss_bytes
from docengine.server.jobs import JOB_STATES
from docengine.server.pool import RECYCLE_REASONS, PoolSnapshot

#: 측정함(baseline16·pool16): 소형 hwpx(0.03s)·pdf(0.18s)·hwp(0.44s), 오피스/OCR(1~6s), 대형 문서(13~30s),
#: 초대형 16,384쪽 문서(78~131s)와 기본 처리 시간 상한(300s)·여유 상한(600s) 구간을 고르게 덮는다.
DURATION_BUCKETS: tuple[float, ...] = (
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
    20.0,
    30.0,
    60.0,
    120.0,
    300.0,
    600.0,
)


def _format_bucket(bound: float) -> str:
    return str(int(bound)) if bound.is_integer() else f"{bound:g}"


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def server_rss_bytes() -> int:
    """현재 서버 프로세스의 RSS(바이트). 리눅스는 /proc, 비리눅스는 psutil·rusage 순으로 조회한다."""
    if sys.platform.startswith("linux"):
        return current_rss_bytes()
    rss = _psutil_rss_bytes()
    if rss is not None:
        return rss
    return _rusage_rss_bytes()


def _psutil_rss_bytes() -> int | None:
    try:
        import psutil  # type: ignore[import-untyped]

        return int(psutil.Process().memory_info().rss)
    except Exception:  # noqa: BLE001 - 비리눅스 환경에서 psutil 미설치·권한 오류 시 rusage로 내려간다
        return None


def _rusage_rss_bytes() -> int:
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS는 바이트, 그 밖의 POSIX는 KiB 단위다.
        return int(usage if sys.platform == "darwin" else usage * 1024)
    except Exception:  # noqa: BLE001 - Windows 등 resource 모듈이 없는 운영체제에서는 0을 돌려준다
        return 0


@dataclass
class _HistogramSeries:
    bucket_counts: list[int] = field(default_factory=lambda: [0] * len(DURATION_BUCKETS))
    count: int = 0
    total: float = 0.0

    def observe(self, seconds: float) -> None:
        value = max(0.0, seconds)
        self.count += 1
        self.total += value
        for idx, bound in enumerate(DURATION_BUCKETS):
            if value <= bound:
                self.bucket_counts[idx] += 1


class MetricsRegistry:
    """스레드 안전한 변환 서버 Prometheus 지표 저장소."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # 기존 호환 지표(이름과 라벨 구성 유지)
        self._legacy_requests: Counter[str] = Counter()
        self._legacy_failures = 0
        self._legacy_duration_sum = 0.0
        self._legacy_duration_count = 0
        # 신규 운영 지표(B-12)
        self._http_requests: Counter[tuple[str, str, str]] = Counter()
        self._errors: Counter[tuple[str, str]] = Counter()
        self._durations: dict[tuple[str, str], _HistogramSeries] = {}

    def record_legacy_conversion_success(self, fmt: str) -> None:
        with self._lock:
            self._legacy_requests[fmt] += 1

    def record_legacy_failure(self) -> None:
        with self._lock:
            self._legacy_failures += 1

    def record_http_request(self, endpoint: str, fmt: str, status: int) -> None:
        with self._lock:
            self._http_requests[(endpoint, fmt, str(status))] += 1

    def record_error(self, endpoint: str, code: str) -> None:
        with self._lock:
            self._errors[(endpoint, code)] += 1

    def observe_conversion_duration(self, endpoint: str, fmt: str, seconds: float) -> None:
        """입장 전 거절(503·413·401)을 뺀 실제 변환 성공·실패 시간만 히스토그램과 요약에 기록한다."""
        value = max(0.0, seconds)
        with self._lock:
            key = (endpoint, fmt)
            series = self._durations.get(key)
            if series is None:
                series = _HistogramSeries()
                self._durations[key] = series
            series.observe(value)
            if endpoint == "/v1/convert":
                self._legacy_duration_sum += value
                self._legacy_duration_count += 1

    def render_prometheus(
        self,
        *,
        active: int,
        waiting: int,
        job_counts: Mapping[str, int],
        job_store_bytes: int,
        pool_snapshot: PoolSnapshot,
        is_ready: bool,
    ) -> str:
        queue_length = active + waiting
        recycles = dict(pool_snapshot.recycles_by_reason)
        rss = server_rss_bytes()

        with self._lock:
            legacy_requests = sorted(self._legacy_requests.items())
            legacy_failures = self._legacy_failures
            legacy_dur_sum = self._legacy_duration_sum
            legacy_dur_count = self._legacy_duration_count
            http_requests = sorted(self._http_requests.items())
            errors = sorted(self._errors.items())
            durations = [
                (key, list(series.bucket_counts), series.count, series.total)
                for key, series in sorted(self._durations.items())
            ]

        lines: list[str] = [
            "# TYPE docengine_queue_length gauge",
            f"docengine_queue_length {queue_length}",
            "# TYPE docengine_active gauge",
            f"docengine_active {active}",
            "# TYPE docengine_waiting gauge",
            f"docengine_waiting {waiting}",
            "# TYPE docengine_requests_total counter",
            *(f'docengine_requests_total{{format="{_escape_label(fmt)}"}} {count}' for fmt, count in legacy_requests),
            "# TYPE docengine_failures_total counter",
            f"docengine_failures_total {legacy_failures}",
            "# TYPE docengine_duration_seconds summary",
            f"docengine_duration_seconds_sum {legacy_dur_sum:.3f}",
            f"docengine_duration_seconds_count {legacy_dur_count}",
            "# TYPE docengine_http_requests_total counter",
            *(
                f'docengine_http_requests_total{{endpoint="{_escape_label(ep)}",'
                f'format="{_escape_label(fmt)}",status="{_escape_label(st)}"}} {count}'
                for (ep, fmt, st), count in http_requests
            ),
            "# TYPE docengine_errors_total counter",
            *(
                f'docengine_errors_total{{endpoint="{_escape_label(ep)}",code="{_escape_label(code)}"}} {count}'
                for (ep, code), count in errors
            ),
            "# TYPE docengine_request_duration_seconds histogram",
        ]
        for (ep, fmt), buckets, count, total in durations:
            ep_esc = _escape_label(ep)
            fmt_esc = _escape_label(fmt)
            for bound, bcount in zip(DURATION_BUCKETS, buckets, strict=True):
                lines.append(
                    f'docengine_request_duration_seconds_bucket{{endpoint="{ep_esc}",'
                    f'format="{fmt_esc}",le="{_format_bucket(bound)}"}} {bcount}'
                )
            lines.append(
                f'docengine_request_duration_seconds_bucket{{endpoint="{ep_esc}",format="{fmt_esc}",le="+Inf"}} {count}'
            )
            lines.append(
                f'docengine_request_duration_seconds_sum{{endpoint="{ep_esc}",format="{fmt_esc}"}} {total:.6f}'
            )
            lines.append(f'docengine_request_duration_seconds_count{{endpoint="{ep_esc}",format="{fmt_esc}"}} {count}')

        lines.append("# TYPE docengine_jobs gauge")
        for state in JOB_STATES:
            lines.append(f'docengine_jobs{{state="{state}"}} {int(job_counts.get(state, 0))}')
        lines.extend(
            [
                "# TYPE docengine_job_store_bytes gauge",
                f"docengine_job_store_bytes {job_store_bytes}",
                "# TYPE docengine_worker_recycles_total counter",
                *(
                    f'docengine_worker_recycles_total{{reason="{reason}"}} {int(recycles.get(reason, 0))}'
                    for reason in RECYCLE_REASONS
                ),
                "# TYPE docengine_worker_start_failures_total counter",
                f"docengine_worker_start_failures_total {pool_snapshot.start_failures_total}",
                "# TYPE docengine_ready gauge",
                f"docengine_ready {1 if is_ready else 0}",
                "# TYPE docengine_server_rss_bytes gauge",
                f"docengine_server_rss_bytes {rss}",
            ]
        )
        return "\n".join(lines) + "\n"
