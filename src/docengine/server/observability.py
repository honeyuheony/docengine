"""변환 서버의 Prometheus 운영 지표와 요청 ID 구조화 로그(REQ-SRV-035·036).

기존 호환 지표(docengine_queue_length, docengine_requests_total{format}, docengine_failures_total,
docengine_duration_seconds)는 이름과 라벨 구성을 유지하고, 운영 진단용 세분화 지표와 JSON/text 로그를 제공한다.
"""

from __future__ import annotations

import json
import re
import secrets
import sys
import threading
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from docengine.engines.worker import current_rss_bytes
from docengine.server.jobs import JOB_STATES, JobCompletionEvent
from docengine.server.pool import RECYCLE_REASONS, PoolSnapshot

REQUEST_ID_HEADER = "x-request-id"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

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

    def observe_legacy_duration(self, seconds: float) -> None:
        """기존 호환 요약(docengine_duration_seconds)을 154e789 기준(/v1/convert try 진입 요청 전체)으로 기록한다."""
        value = max(0.0, seconds)
        with self._lock:
            self._legacy_duration_sum += value
            self._legacy_duration_count += 1

    def observe_conversion_duration(self, endpoint: str, fmt: str, seconds: float) -> None:
        """입장 전 거절(503·413·401)과 취소 작업을 뺀 실제 변환 성공·실패 시간만 히스토그램에 기록한다."""
        value = max(0.0, seconds)
        with self._lock:
            key = (endpoint, fmt)
            series = self._durations.get(key)
            if series is None:
                series = _HistogramSeries()
                self._durations[key] = series
            series.observe(value)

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


def resolve_request_id(raw: str | None) -> str:
    """요청 머리글 X-Request-Id가 영문·숫자·-_ 1~128자면 그대로 쓰고, 아니면 128비트 난수로 새로 만든다."""
    if raw is not None and REQUEST_ID_PATTERN.fullmatch(raw):
        return raw
    return secrets.token_hex(16)


@dataclass
class RequestLogContext:
    """HTTP 요청 하나가 끝날 때 구조화 로그 한 줄로 남길 메타데이터(파일 이름·본문·암호·서명 미포함)."""

    request_id: str
    error_code: str | None = None
    format_name: str | None = None
    bytes_in: int = 0
    worker_pid: int | None = None
    shared: bool = False
    job_id: str | None = None


class StructuredLogger:
    """표준 오류에 요청·작업당 JSON 또는 text 한 줄을 스레드 안전하게 기록한다."""

    def __init__(self, log_format: str = "json") -> None:
        self._format = log_format
        self._lock = threading.Lock()

    def _escape_text_value(self, raw: str) -> str:
        """text 로그에서 줄바꿈·제어문자·공백을 치환해 가짜 로그 줄 주입을 막는다."""
        escaped: list[str] = []
        for ch in raw:
            if ch == "\\":
                escaped.append("\\\\")
            elif ch == "\n":
                escaped.append("\\n")
            elif ch == "\r":
                escaped.append("\\r")
            elif ch == "\t":
                escaped.append("\\t")
            elif ch == " ":
                escaped.append("%20")
            elif ord(ch) < 0x20 or ord(ch) == 0x7F:
                escaped.append(f"\\x{ord(ch):02x}")
            else:
                escaped.append(ch)
        return "".join(escaped)

    def _format_text(self, payload: Mapping[str, Any]) -> str:
        parts: list[str] = []
        for key, value in payload.items():
            if value is None:
                rendered = "-"
            elif isinstance(value, bool):
                rendered = "true" if value else "false"
            else:
                rendered = self._escape_text_value(str(value))
            parts.append(f"{key}={rendered}")
        return " ".join(parts)

    def emit(
        self,
        *,
        request_id: str,
        method: str,
        path: str,
        status: int,
        error_code: str | None,
        format_name: str | None,
        bytes_in: int,
        duration_ms: float,
        ttfb_ms: float | None,
        worker_pid: int | None,
        shared: bool,
        job_id: str | None,
    ) -> None:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "request_id": request_id,
            "method": method,
            "path": path,
            "status": status,
            "error_code": error_code,
            "format": format_name,
            "bytes_in": bytes_in,
            "duration_ms": round(max(0.0, duration_ms), 1),
            "ttfb_ms": round(max(0.0, ttfb_ms), 1) if ttfb_ms is not None else None,
            "worker_pid": worker_pid,
            "shared": shared,
            "job_id": job_id,
        }
        if self._format == "json":
            line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        else:
            line = self._format_text(payload)
        with self._lock:
            sys.stderr.write(line + "\n")
            sys.stderr.flush()

    def emit_job_completion(self, event: JobCompletionEvent) -> None:
        self.emit(
            request_id=event.request_id or resolve_request_id(None),
            method="JOB",
            path=f"/v1/jobs/{event.job_id}",
            status=event.http_status,
            error_code=event.error_code,
            format_name=event.format_name,
            bytes_in=event.bytes_in,
            duration_ms=event.duration_seconds * 1000.0,
            ttfb_ms=None,
            worker_pid=event.worker_pid,
            shared=False,
            job_id=event.job_id,
        )


class RequestLoggingMiddleware:
    """모든 HTTP 요청에 X-Request-Id를 왕복시키고 종료 시 구조화 로그 한 줄을 표준 오류에 쓴다."""

    def __init__(self, app: ASGIApp, *, logger: StructuredLogger) -> None:
        self.app = app
        self._logger = logger

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.monotonic()
        raw_req_id: str | None = None
        for name, value in scope.get("headers") or ():
            if name.lower() == b"x-request-id":
                raw_req_id = value.decode("latin-1")
                break
        request_id = resolve_request_id(raw_req_id)
        ctx = RequestLogContext(request_id=request_id)
        state = scope.setdefault("state", {})
        state["log_ctx"] = ctx

        status_code = 500
        ttfb_ms: float | None = None
        method = str(scope.get("method") or "GET")
        path = str(scope.get("path") or "/")

        async def tracked_receive() -> Message:
            message = await receive()
            if message["type"] == "http.request":
                body = message.get("body")
                if body:
                    ctx.bytes_in += len(body)
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal status_code, ttfb_ms
            msg_type = message["type"]
            if msg_type == "http.response.start":
                status_code = int(message["status"])
                raw_headers = [(k, v) for k, v in (message.get("headers") or ()) if k.lower() != b"x-request-id"]
                raw_headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": raw_headers}
            elif msg_type == "http.response.body" and ttfb_ms is None:
                if message.get("body") or not message.get("more_body", False):
                    ttfb_ms = (time.monotonic() - started) * 1000.0
            await send(message)

        try:
            await self.app(scope, tracked_receive, tracked_send)
        finally:
            duration_ms = (time.monotonic() - started) * 1000.0
            self._logger.emit(
                request_id=request_id,
                method=method,
                path=path,
                status=status_code,
                error_code=ctx.error_code,
                format_name=ctx.format_name,
                bytes_in=ctx.bytes_in,
                duration_ms=duration_ms,
                ttfb_ms=ttfb_ms,
                worker_pid=ctx.worker_pid,
                shared=ctx.shared,
                job_id=ctx.job_id,
            )
