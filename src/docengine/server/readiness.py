"""변환 서버 준비 상태 점검(/v1/ready, REQ-SRV-032).

저장소 파일이나 말뭉치를 쓰지 않고 코드 안에서 만든 극소 표본을 작업자 풀로 실제 변환해 결과를 캐시한다.
LibreOffice를 쓰는 형식은 docx 하나만 확인하고, GET /v1/ready는 캐시된 마지막 결과를 그대로 돌려준다.
"""

from __future__ import annotations

import io
import struct
import threading
import time
import zipfile
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from functools import cache
from typing import Any

from docengine.engines import REGISTRY, EngineOptions, EngineRegistry
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode
from docengine.server.pool import WorkerPool

#: 이 두 형식의 변환이 모두 성공해야 /v1/ready가 200을 돌려준다.
REQUIRED_FORMATS: tuple[FormatCode, ...] = (FormatCode.HWP5, FormatCode.PDF)
#: 단일 형식 점검의 대기 상한(초). 풀 시작 실패 시 점검 스레드가 영원히 묶이지 않게 한다.
_PROBE_TIMEOUT_SECONDS = 30.0
_ENDOFCHAIN = 0xFFFFFFFE
_FREESECT = 0xFFFFFFFF
_NOSTREAM = 0xFFFFFFFF
_FATSECT = 0xFFFFFFFD


def _cfb_dir_entry(name: str, kind: int, left: int, right: int, child: int, start: int, size: int) -> bytes:
    encoded = (name + "\0").encode("utf-16-le") if name else b""
    return (
        struct.pack(
            "<64sHBBIII16sIQQII",
            encoded,
            len(encoded),
            kind,
            1,
            left,
            right,
            child,
            b"\0" * 16,
            0,
            0,
            0,
            start,
            size,
        )
        + b"\0" * 4
    )


def _hwp_record(tag_id: int, level: int, payload: bytes) -> bytes:
    header = tag_id | (level << 10) | (len(payload) << 20)
    return struct.pack("<I", header) + payload


@cache
def _minimal_hwp5() -> bytes:
    """rea-hwp가 한 쪽으로 읽고 조판할 수 있는 최소 HWP 5.0 OLE2 바이트."""
    file_header = b"HWP Document File".ljust(32, b"\0") + struct.pack("<II", (5 << 24) | (3 << 8) | 2, 0) + b"\0" * 216
    id_map = struct.pack("<18I", 0, 1, 1, 1, 1, 1, 1, 1, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0)
    font_name = "Malgun Gothic"
    face = _hwp_record(19, 1, struct.pack("<BH", 0, len(font_name)) + font_name.encode("utf-16-le"))
    char_shape = _hwp_record(
        21,
        1,
        struct.pack(
            "<7H7B7b7B7bIIbbIIIIHH",
            *([0] * 7),
            *([100] * 7),
            *([0] * 7),
            *([100] * 7),
            *([0] * 7),
            1000,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
        ),
    )
    para_shape = _hwp_record(
        25, 1, struct.pack("<IiiiiiiiHHiiiiiiHH", 0, 0, 0, 0, 0, 0, 160, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)[:54]
    )
    doc_info = _hwp_record(16, 0, struct.pack("<H", 1) + b"\0" * 24) + _hwp_record(17, 0, id_map) + face * 7
    doc_info += char_shape + para_shape

    ctrl_secd = struct.pack("<H", 2) + b"dces" + b"\0" * 8 + struct.pack("<H", 2)
    para_text = ctrl_secd + "ok\r".encode("utf-16-le")
    nchars = len(para_text) // 2
    para_header = struct.pack("<IIHBBHHHIH", nchars | 0x80000000, 1 << 2, 0, 0, 0, 1, 0, 0, 1, 0)
    para_char_shape = _hwp_record(68, 1, struct.pack("<II", 0, 0))
    secd_ctrl = _hwp_record(71, 1, b"dces" + b"\0" * 34)
    page_def = _hwp_record(73, 2, struct.pack("<10I", 59528, 84188, 8504, 8504, 5668, 4252, 4252, 4252, 0, 0))
    section0 = _hwp_record(66, 0, para_header) + _hwp_record(67, 1, para_text) + para_char_shape + secd_ctrl + page_def

    mini = bytearray()
    minifat: list[int] = []
    locations: dict[str, tuple[int, int]] = {}
    for name, payload in (("FileHeader", file_header), ("DocInfo", doc_info), ("Section0", section0)):
        count = -(-len(payload) // 64)
        start = len(minifat) if count else _ENDOFCHAIN
        minifat += [len(minifat) + i + 1 for i in range(count - 1)] + ([_ENDOFCHAIN] if count else [])
        mini += payload.ljust(count * 64, b"\0")
        locations[name] = (start, len(payload))

    def sectors(nbytes: int) -> int:
        return -(-nbytes // 512)

    dir_count = sectors(5 * 128)
    minifat_count = sectors(len(minifat) * 4)
    container_count = sectors(len(mini))
    first_dir = 1
    first_minifat = first_dir + dir_count
    first_container = first_minifat + minifat_count

    fat = [_FATSECT]
    for first, count in ((first_dir, dir_count), (first_minifat, minifat_count), (first_container, container_count)):
        fat += [first + i + 1 for i in range(count - 1)] + ([_ENDOFCHAIN] if count else [])
    fat_sector = struct.pack("<128I", *(fat + [_FREESECT] * (128 - len(fat))))
    directory = (
        _cfb_dir_entry("Root Entry", 5, _NOSTREAM, _NOSTREAM, 1, first_container, len(mini))
        + _cfb_dir_entry("FileHeader", 2, _NOSTREAM, 2, _NOSTREAM, *locations["FileHeader"])
        + _cfb_dir_entry("DocInfo", 2, _NOSTREAM, 3, _NOSTREAM, *locations["DocInfo"])
        + _cfb_dir_entry("BodyText", 1, _NOSTREAM, _NOSTREAM, 4, 0, 0)
        + _cfb_dir_entry("Section0", 2, _NOSTREAM, _NOSTREAM, _NOSTREAM, *locations["Section0"])
    ).ljust(dir_count * 512, b"\0")
    minifat_bytes = struct.pack(f"<{len(minifat)}I", *minifat).ljust(minifat_count * 512, b"\xff")
    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16
    header += struct.pack(
        "<HHHHH6sIIIIIIIII",
        0x3E,
        3,
        0xFFFE,
        9,
        6,
        b"\0" * 6,
        0,
        1,
        first_dir,
        0,
        4096,
        first_minifat,
        minifat_count,
        _ENDOFCHAIN,
        0,
    )
    header += struct.pack("<109I", 0, *([_FREESECT] * 108))
    return header + fat_sector + directory + minifat_bytes + bytes(mini).ljust(container_count * 512, b"\0")


@cache
def _minimal_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
        b"5 0 obj << /Length 32 >> stream\nBT /F1 12 Tf 10 100 Td (ok) Tj ET\nendstream endobj\n"
        b"xref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n"
        b"0000000115 00000 n \n0000000241 00000 n \n0000000309 00000 n \n"
        b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n391\n%%EOF\n"
    )


@cache
def _minimal_hwpx() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), b"application/hwp+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("Contents/content.hpf", b'<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"/>')
        archive.writestr("Contents/header.xml", b'<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
        archive.writestr(
            "Contents/section0.xml",
            b'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            b'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
            b"<hp:p><hp:run><hp:t>ok</hp:t></hp:run></hp:p></hs:sec>",
        )
    return buffer.getvalue()


@cache
def _minimal_docx() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>ok</w:t></w:r></w:p></w:body></w:document>",
        )
    return buffer.getvalue()


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


@cache
def _minimal_png() -> bytes:
    width, height = 32, 32
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _png_chunk(b"IDAT", zlib.compress(raw))
        + _png_chunk(b"IEND", b"")
    )


#: LibreOffice를 쓰는 형식(docx·pptx·xlsx·odt·odp·ods·doc·ppt·xls)은 docx 하나만 점검한다.
_PROBE_BUILDERS: tuple[tuple[FormatCode, str, Callable[[], bytes]], ...] = (
    (FormatCode.HWP5, "probe.hwp", _minimal_hwp5),
    (FormatCode.PDF, "probe.pdf", _minimal_pdf),
    (FormatCode.HWPX, "probe.hwpx", _minimal_hwpx),
    (FormatCode.CSV, "probe.csv", lambda: b"a,b\n1,2\n"),
    (FormatCode.TXT, "probe.txt", lambda: b"ok\n"),
    (FormatCode.MD, "probe.md", lambda: b"# ok\n"),
    (FormatCode.HTML, "probe.html", lambda: b"<html><body><p>ok</p></body></html>"),
    (FormatCode.IMAGE, "probe.png", _minimal_png),
    (FormatCode.DOCX, "probe.docx", _minimal_docx),
)


def probe_samples(registry: EngineRegistry = REGISTRY) -> list[tuple[FormatCode, str, bytes]]:
    """설치된 형식 가운데 점검 대상 표본 목록을 돌려준다."""
    installed = registry.registered_formats()
    return [(fmt, filename, build()) for fmt, filename, build in _PROBE_BUILDERS if fmt in installed]


class ReadinessMonitor:
    """배경에서 극소 표본 변환으로 엔진 준비 상태를 주기적으로 점검하고 마지막 결과를 보관한다."""

    def __init__(
        self,
        pool: WorkerPool,
        *,
        interval_seconds: float = 60.0,
        registry: EngineRegistry = REGISTRY,
        probe_timeout: float = _PROBE_TIMEOUT_SECONDS,
    ) -> None:
        self._pool = pool
        self._interval = interval_seconds
        self._registry = registry
        self._probe_timeout = probe_timeout
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._wake = threading.Event()
        self._checked_at: str | None = None
        self._formats: dict[str, dict[str, Any]] = {}
        self._check_count = 0
        self._started = False
        self._thread: threading.Thread | None = None
        self._active_handle: Any = None

    @property
    def check_count(self) -> int:
        with self._lock:
            return self._check_count

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._loop, name="docengine-ready", daemon=True)
            self._thread.start()

    def trigger_check(self) -> None:
        """배경 점검 스레드를 즉시 깨워 한 회 점검을 수행하게 한다."""
        self._wake.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake.set()
        with self._lock:
            active = self._active_handle
        if active is not None:
            active.kill()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5.0)

    def run_once(self) -> dict[str, dict[str, Any]]:
        """설치된 점검 대상 형식을 풀 작업자로 한 번씩 변환해 결과를 저장한다."""
        samples = probe_samples(self._registry)
        results: dict[str, dict[str, Any]] = {}
        with self._lock:
            previous_formats = {name: dict(entry) for name, entry in self._formats.items()}
        if not self._pool.wait_until_warm(timeout=min(self._probe_timeout, 10.0)) and not self._pool.is_ready:
            for fmt, _, _ in samples:
                results[fmt.value] = {"ok": False, "duration_ms": 0.0, "error": "POOL_NOT_READY"}
            self._store(results)
            return results

        for fmt, filename, data in samples:
            if self._stop_event.is_set():
                return results
            started = time.monotonic()
            handle = None
            exec_timer: threading.Timer | None = None
            exec_timed_out = threading.Event()
            try:
                if self._stop_event.is_set() or not self._pool.is_ready:
                    results[fmt.value] = {
                        "ok": False,
                        "duration_ms": round((time.monotonic() - started) * 1000.0, 1),
                        "error": "POOL_NOT_READY",
                    }
                    continue
                # 조판 경로는 docx 표본이 점검한다. txt·md·html·csv까지 조판하면 점검마다 LibreOffice를 네 번 더 부른다.
                handle = self._pool.run(
                    data,
                    filename,
                    EngineOptions(flow_format_pages=False),
                    registry=self._registry,
                    deliver_canonical=False,
                    stream_pages=False,
                    stop_event=self._stop_event,
                    acquire_timeout=self._probe_timeout,
                )
                with self._lock:
                    self._active_handle = handle
                if self._stop_event.is_set():
                    handle.kill()
                    return results

                def _abort_probe(target: Any = handle, flag: threading.Event = exec_timed_out) -> None:
                    flag.set()
                    target.kill()

                # 실행 시간 상한은 작업자를 배정받은 뒤부터 센다(포화 대기 시간과 분리, O2).
                exec_timer = threading.Timer(self._probe_timeout, _abort_probe)
                exec_timer.daemon = True
                exec_timer.start()
                handle.optional_result()
                results[fmt.value] = {
                    "ok": True,
                    "duration_ms": round((time.monotonic() - started) * 1000.0, 1),
                }
            except ParseError as error:
                if self._stop_event.is_set():
                    return results
                if handle is None and error.code is ErrorCode.BUSY:
                    # 풀이 정상 가동 중이지만 모든 작업자가 요청 처리로 바빠 슬롯 대기가 끝난 경우(O2).
                    pool_snap = self._pool.snapshot()
                    if pool_snap.ready and pool_snap.workers_alive > 0 and fmt.value in previous_formats:
                        results[fmt.value] = previous_formats[fmt.value]
                        continue
                    err_code = "BUSY" if pool_snap.ready else "POOL_NOT_READY"
                elif exec_timed_out.is_set():
                    err_code = ErrorCode.TIMEOUT.value
                else:
                    err_code = error.code.value
                results[fmt.value] = {
                    "ok": False,
                    "duration_ms": round((time.monotonic() - started) * 1000.0, 1),
                    "error": err_code,
                }
            finally:
                if exec_timer is not None:
                    exec_timer.cancel()
                with self._lock:
                    self._active_handle = None
                if handle is not None:
                    handle.close()
        if not self._stop_event.is_set():
            self._store(results)
        return results

    def _store(self, results: dict[str, dict[str, Any]]) -> None:
        timestamp = datetime.now(UTC).isoformat()
        with self._lock:
            self._formats = results
            self._checked_at = timestamp
            self._check_count += 1

    def _loop(self) -> None:
        was_pool_ready = self._pool.is_ready
        while not self._stop_event.is_set():
            self._wake.clear()
            self.run_once()
            was_pool_ready = self._pool.is_ready
            if self._interval <= 0:
                # 주기 점검이 꺼져 있어도 풀이 준비 안 됨에서 복구되면 다시 점검한다.
                while not self._stop_event.is_set():
                    if self._wake.wait(timeout=0.5):
                        break
                    now_ready = self._pool.is_ready
                    if not was_pool_ready and now_ready:
                        break
                    was_pool_ready = now_ready
                continue
            deadline = time.monotonic() + self._interval
            while not self._stop_event.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                if self._wake.wait(timeout=min(remaining, 0.5)):
                    break
                now_ready = self._pool.is_ready
                if not was_pool_ready and now_ready:
                    break
                was_pool_ready = now_ready

    def response(self, *, draining: bool) -> tuple[int, dict[str, Any]]:
        """GET /v1/ready 응답 (HTTP 상태 코드, JSON 본문)을 계산한다. 요청마다 변환하지 않는다."""
        pool_snap = self._pool.snapshot()
        with self._lock:
            checked_at = self._checked_at
            formats = {name: dict(entry) for name, entry in sorted(self._formats.items())}
        required_ok = checked_at is not None and all(
            formats.get(fmt.value, {}).get("ok") is True for fmt in REQUIRED_FORMATS
        )
        is_ready = (not draining) and pool_snap.ready and required_ok
        body: dict[str, Any] = {
            "ready": is_ready,
            "draining": draining,
            "pool_ready": pool_snap.ready,
            "workers": pool_snap.workers_alive,
            "workers_target": pool_snap.workers_target,
            "replacements": pool_snap.replacements,
            "consecutive_start_failures": pool_snap.consecutive_start_failures,
            "checked_at": checked_at,
            "formats": formats,
        }
        return (200 if is_ready else 503), body
