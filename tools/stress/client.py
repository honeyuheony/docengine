"""변환 서버 HTTP 요청 클라이언트. docengine.bench.perf의 multipart·TarProgress를 재사용한다."""

from __future__ import annotations

import http.client
import json
import tarfile
import time
import urllib.parse
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO

from docengine.bench import perf

OUTPUT_KINDS = ("package", "markdown")


@dataclass(frozen=True)
class ConvertExchange:
    status_code: int
    error_code: str | None
    ttfb_seconds: float | None
    first_page_seconds: float | None
    total_seconds: float
    response_bytes: int
    retry_after: float | None = None
    matched_patterns: tuple[str, ...] = ()
    error_message: str | None = None


def _parse_retry_after(raw: str | None) -> float | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        return None


def _extract_tar_error(tar_bytes: bytes) -> tuple[str | None, str | None]:
    """패키지 스트림에 error.json이 들어 있으면 오류 코드와 문구를 꺼낸다."""
    try:
        with tarfile.open(fileobj=BytesIO(tar_bytes), mode="r:") as archive:
            for member in archive.getmembers():
                if member.name == "error.json":
                    extracted = archive.extractfile(member)
                    if extracted is None:
                        return "STREAM_ERROR", None
                    payload = json.loads(extracted.read().decode("utf-8", "replace"))
                    return str(payload.get("error") or "STREAM_ERROR"), str(payload.get("message") or "")
    except (tarfile.TarError, ValueError, OSError):
        return "TAR_CORRUPT", "패키지 tar 스트림을 끝까지 읽지 못했다"
    return None, None


def _connection(base_url: str, timeout: float) -> tuple[http.client.HTTPConnection, str]:
    parsed = urllib.parse.urlsplit(base_url)
    host = parsed.hostname or "127.0.0.1"
    if parsed.scheme == "https":
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(host, parsed.port or 443, timeout=timeout)
    else:
        conn = http.client.HTTPConnection(host, parsed.port or 80, timeout=timeout)
    prefix = parsed.path.rstrip("/")
    return conn, prefix


def post_convert(
    base_url: str,
    payload: bytes,
    filename: str,
    output_kind: str = "package",
    password: str | None = None,
    timeout: float = perf.HTTP_TIMEOUT_SECONDS,
    scan_patterns: Sequence[bytes] = (),
) -> ConvertExchange:
    """/v1/convert에 실제 HTTP 요청을 보내고 TTFB·전체 시간·상태·오류 코드를 잰다."""
    fields = {"outputs": output_kind}
    if password is not None:
        fields["password"] = password
    body, content_type = perf._multipart(fields, {"file": (filename, payload)})
    conn, prefix = _connection(base_url, timeout)
    started = time.perf_counter()
    ttfb: float | None = None
    first_page: float | None = None
    total_bytes = 0
    matched: set[str] = set()
    tail_window = b""
    max_pat_len = max((len(pat) for pat in scan_patterns), default=0)
    try:
        conn.request(
            "POST",
            f"{prefix}/v1/convert",
            body=body,
            headers={"Content-Type": content_type, "Content-Length": str(len(body))},
        )
        response = conn.getresponse()
        status = response.status
        retry_after = _parse_retry_after(response.getheader("Retry-After"))
        resp_content_type = (response.getheader("Content-Type") or "").partition(";")[0].strip().lower()
        is_tar = status == 200 and resp_content_type == "application/x-tar"
        progress = perf.TarProgress() if is_tar else None
        keep_body = status != 200 or is_tar
        # 오류 본문과 스트림 error.json 판독용 버퍼(패키지는 끝부분 error.json 감지를 위해 tar 항목 이름 추적).
        error_buf = bytearray()
        tar_saw_error = False
        tar_tail = bytearray()
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            now = time.perf_counter()
            if ttfb is None:
                ttfb = now - started
            total_bytes += len(chunk)
            if scan_patterns:
                window = tail_window + chunk
                for pat in scan_patterns:
                    if pat in window:
                        matched.add(pat.decode("utf-8", "replace"))
                tail_window = window[-(max_pat_len - 1) :] if max_pat_len > 1 else b""
            if progress is not None:
                completed = progress.feed(chunk)
                if first_page is None and ({"pages/0001.svg", "pages/0001.png"} & set(completed)):
                    first_page = now - started
                if "error.json" in completed:
                    tar_saw_error = True
            if keep_body:
                if status != 200 and len(error_buf) < 65536:
                    error_buf += chunk[: 65536 - len(error_buf)]
                elif is_tar:
                    # 스트림 뒤쪽 256KiB만 유지해 error.json이 붙었는지 확인(메모리 폭증 방지).
                    tar_tail += chunk
                    if len(tar_tail) > 262144:
                        del tar_tail[: len(tar_tail) - 262144]
        total = time.perf_counter() - started
        error_code: str | None = None
        error_message: str | None = None
        if status != 200:
            try:
                parsed_err = json.loads(error_buf.decode("utf-8", "replace"))
                error_code = str(parsed_err.get("error") or f"HTTP_{status}")
                error_message = str(parsed_err.get("message") or "")
            except ValueError:
                error_code = f"HTTP_{status}"
                error_message = error_buf.decode("utf-8", "replace")[:200]
        elif tar_saw_error:
            error_code, error_message = _extract_tar_error(bytes(tar_tail))
            if error_code is None:
                error_code = "STREAM_ERROR"
        return ConvertExchange(
            status_code=status,
            error_code=error_code,
            ttfb_seconds=ttfb,
            first_page_seconds=first_page,
            total_seconds=total,
            response_bytes=total_bytes,
            retry_after=retry_after,
            matched_patterns=tuple(sorted(matched)),
            error_message=error_message,
        )
    except TimeoutError:
        return ConvertExchange(
            status_code=0,
            error_code="CLIENT_TIMEOUT",
            ttfb_seconds=ttfb,
            first_page_seconds=first_page,
            total_seconds=time.perf_counter() - started,
            response_bytes=total_bytes,
            matched_patterns=tuple(sorted(matched)),
        )
    except (OSError, http.client.HTTPException) as error:
        return ConvertExchange(
            status_code=0,
            error_code=f"CONNECTION:{type(error).__name__}",
            ttfb_seconds=ttfb,
            first_page_seconds=first_page,
            total_seconds=time.perf_counter() - started,
            response_bytes=total_bytes,
            matched_patterns=tuple(sorted(matched)),
            error_message=str(error)[:200],
        )
    finally:
        conn.close()


def get_text(base_url: str, path: str, timeout: float = 5.0) -> tuple[int, str, str | None]:
    """GET 요청을 보내 (status_code, body_text, error)를 돌려준다."""
    conn, prefix = _connection(base_url, timeout)
    try:
        conn.request("GET", f"{prefix}{path}")
        response = conn.getresponse()
        body = response.read().decode("utf-8", "replace")
        return response.status, body, None
    except (OSError, http.client.HTTPException) as error:
        return 0, "", f"{type(error).__name__}: {error}"
    finally:
        conn.close()


@dataclass(frozen=True)
class JobExchange:
    submit_status: int
    final_status: str
    result_status: int
    error_code: str | None
    submit_seconds: float
    total_seconds: float
    response_bytes: int
    retry_after: float | None = None


def run_job_roundtrip(
    base_url: str,
    payload: bytes,
    filename: str,
    output_kind: str = "package",
    password: str | None = None,
    timeout: float = perf.HTTP_TIMEOUT_SECONDS,
    poll_interval: float = 0.25,
) -> JobExchange:
    """POST /v1/jobs -> 상태 폴링 -> 결과 내려받기 -> DELETE 정리를 한 번 수행한다."""
    fields = {"outputs": output_kind}
    if password is not None:
        fields["password"] = password
    body, content_type = perf._multipart(fields, {"file": (filename, payload)})
    started = time.perf_counter()
    conn, prefix = _connection(base_url, timeout)
    try:
        conn.request(
            "POST",
            f"{prefix}/v1/jobs",
            body=body,
            headers={"Content-Type": content_type, "Content-Length": str(len(body))},
        )
        resp = conn.getresponse()
        submit_status = resp.status
        retry_after = _parse_retry_after(resp.getheader("Retry-After"))
        raw = resp.read()
        submit_seconds = time.perf_counter() - started
    except (OSError, http.client.HTTPException) as error:
        return JobExchange(
            submit_status=0,
            final_status="connection_error",
            result_status=0,
            error_code=f"CONNECTION:{type(error).__name__}",
            submit_seconds=time.perf_counter() - started,
            total_seconds=time.perf_counter() - started,
            response_bytes=0,
        )
    finally:
        conn.close()

    if submit_status != 202:
        err_code: str | None = None
        try:
            err_code = str(json.loads(raw.decode("utf-8", "replace")).get("error") or f"HTTP_{submit_status}")
        except ValueError:
            err_code = f"HTTP_{submit_status}"
        return JobExchange(
            submit_status=submit_status,
            final_status="rejected",
            result_status=submit_status,
            error_code=err_code,
            submit_seconds=submit_seconds,
            total_seconds=submit_seconds,
            response_bytes=len(raw),
            retry_after=retry_after,
        )

    created = json.loads(raw.decode("utf-8"))
    status_url = str(created["status_url"])
    result_url = str(created["result_url"])

    deadline = started + timeout
    final_status = "timeout"
    error_code: str | None = None
    while time.perf_counter() < deadline:
        st_code, st_body, st_err = get_text(base_url, status_url, timeout=min(10.0, timeout))
        if st_err is not None or st_code != 200:
            return JobExchange(
                submit_status=submit_status,
                final_status="poll_error",
                result_status=st_code,
                error_code=st_err or f"HTTP_{st_code}",
                submit_seconds=submit_seconds,
                total_seconds=time.perf_counter() - started,
                response_bytes=0,
            )
        parsed = json.loads(st_body)
        status = str(parsed.get("status") or "")
        if status in ("succeeded", "failed", "cancelled", "expired", "deleted"):
            final_status = status
            if isinstance(parsed.get("error"), dict):
                error_code = str(parsed["error"].get("error") or "")
            break
        time.sleep(poll_interval)

    result_status = 0
    response_bytes = 0
    if final_status == "succeeded":
        rconn, rprefix = _connection(base_url, timeout)
        try:
            rconn.request("GET", f"{rprefix}{result_url}")
            rresp = rconn.getresponse()
            result_status = rresp.status
            while chunk := rresp.read(65536):
                response_bytes += len(chunk)
        except (OSError, http.client.HTTPException) as error:
            error_code = f"RESULT:{type(error).__name__}"
        finally:
            rconn.close()

    # 측정 중 보관 메모리 한도에 걸리지 않도록 완료된 작업 결과는 즉시 DELETE로 정리한다.
    dconn, dprefix = _connection(base_url, 5.0)
    try:
        dconn.request("DELETE", f"{dprefix}{status_url}")
        dconn.getresponse().read()
    except (OSError, http.client.HTTPException):
        pass
    finally:
        dconn.close()

    return JobExchange(
        submit_status=submit_status,
        final_status=final_status,
        result_status=result_status,
        error_code=error_code,
        submit_seconds=submit_seconds,
        total_seconds=time.perf_counter() - started,
        response_bytes=response_bytes,
    )
