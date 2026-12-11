"""저장하지 않는 변환 서버(REQ-SRV-020~030, REQ-API-040). Starlette 앱이고 uvicorn으로 띄운다.

원본·중간 결과는 요청 처리 중 메모리에만 두고 응답이 끝나면 버린다. 엔진은 요청마다 별도 프로세스에서 돈다.
OpenAPI 문서: docs/spec/openapi.yaml
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
import tarfile
import threading
import time
from collections import Counter
from collections.abc import AsyncGenerator, Callable, Iterator
from concurrent.futures import Future
from dataclasses import dataclass
from functools import partial
from importlib.metadata import version
from itertools import chain
from typing import Any, Protocol, TypeVar

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData
from starlette.exceptions import HTTPException
from starlette.formparsers import FormParser, MultiPartException, MultiPartParser
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from docengine.engines import REGISTRY, CappedCall, EngineOptions, Finish, detect, run
from docengine.errors import ERROR_CODES, ErrorCode, ParseError
from docengine.link import find_text, hit_test, locate, locate_cell
from docengine.model import SCHEMA_VERSION, Canonical, FormatCode, Page, from_json, page_from_json, to_json
from docengine.package import file_sealer, read_package, stream_files, stream_head, tail_files
from docengine.understand.chunks import chunk
from docengine.understand.markdown import to_markdown
from docengine.view.flow import flow_html, grid_html
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import page_view_from_json

T = TypeVar("T")
UNDERSTANDING_OUTPUTS = frozenset({"markdown", "chunks"})
KNOWN_OUTPUTS = frozenset({"package", "canonical"}) | UNDERSTANDING_OUTPUTS
SIGNATURE_HEADER = "x-docengine-signature"
#: 처리 시간 상한 뒤 error.json을 보낼 여유. 검증 안 됨: 멈춘 클라이언트가 자리를 쥐는 시간을 줄이려고 잡은 값.
SEND_GRACE_SECONDS = 10.0
#: 자리·공유 결과를 기다리다 멈춤 요청을 알아채는 주기. 검증 안 됨: 사람이 느끼지 못할 만큼 짧게 잡은 값.
WAIT_POLL_SECONDS = 0.05
_TAR_END = b"\0" * 1024
Converted = tuple[Canonical, dict[str, tuple[bytes, str]]]
_MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "svg": "image/svg+xml"}


@dataclass(frozen=True)
class ServerConfig:
    #: 동시에 변환하는 문서 수. 검증 안 됨: 기준 장비 4 vCPU에서 측정하지 않은 값.
    max_active: int = 2
    #: 기다릴 수 있는 요청 수. 넘으면 503(BUSY).
    max_waiting: int = 8
    retry_after_seconds: int = 5
    #: 요청 본문 상한. 넘으면 413(TOO_LARGE). 검증 안 됨: 말뭉치 최대 문서(약 60MB)를 넘게 잡은 값.
    max_request_bytes: int = 100 * 1024 * 1024
    #: 서버 전체 처리 시간 상한(TH-52 300초). 넘으면 504(TIMEOUT).
    timeout_seconds: float = 300.0
    #: 주면 이 키로 본문을 서명한 요청(HMAC-SHA256, 16진 문자열)만 받는다(REQ-SRV-029).
    hmac_secret: bytes | None = None
    #: 보관 정책 B: 결과를 메모리에만 이 시간 동안 둔다. 0이면 끈다(기본, REQ-SRV-026).
    retention_seconds: float = 0.0


class Gate:
    """동시 처리 수와 대기열 상한(REQ-SRV-024)."""

    def __init__(self, max_active: int, max_waiting: int) -> None:
        self._limit = max_active + max_waiting
        self._active = threading.Semaphore(max_active)
        self._lock = threading.Lock()
        self.admitted = 0

    def waiting(self) -> int:
        return self.admitted

    def admit(self) -> None:
        with self._lock:
            if self.admitted >= self._limit:
                raise ParseError(ErrorCode.BUSY, "변환 대기열이 찼다. Retry-After 뒤에 다시 보낸다")
            self.admitted += 1

    def dismiss(self) -> None:
        with self._lock:
            self.admitted -= 1

    def enter(self, give_up: threading.Event) -> bool:
        """동시 처리 자리를 얻으면 True, give_up이 먼저 켜지면 False."""
        while not self._active.acquire(timeout=WAIT_POLL_SECONDS):
            if give_up.is_set():
                return False
        return True

    def leave(self) -> None:
        self._active.release()

    @contextlib.contextmanager
    def slot(self) -> Iterator[None]:
        self.admit()
        try:
            with self._active:
                yield
        finally:
            self.dismiss()


class InFlight:
    """같은 열쇠의 작업이 처리 중이면 한 번만 하고 결과를 나눠 준다. 끝나면 결과를 버린다(REQ-SRV-025)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: dict[str, Future[Any]] = {}

    def pending(self) -> int:
        return len(self._running)

    def claim(self, key: str) -> tuple[Future[Any], bool]:
        """(결과를 담을 Future, 호출자가 변환을 맡았는가)를 돌려준다. 맡은 쪽은 settle을 반드시 부른다."""
        with self._lock:
            future = self._running.get(key)
            if future is not None:
                return future, False
            future = self._running[key] = Future()
            return future, True

    def settle(self, key: str, future: Future[Any], value: Any = None, error: BaseException | None = None) -> None:
        """이미 끝낸 Future면 아무것도 하지 않는다."""
        with self._lock:
            if future.done():
                return
            self._running.pop(key, None)
            if error is not None:
                future.set_exception(error)
            else:
                future.set_result(value)

    def run(self, key: str, work: Callable[[], T]) -> T:
        future, owner = self.claim(key)
        if not owner:
            result: T = future.result()
            return result
        try:
            value = work()
        except BaseException as error:
            self.settle(key, future, error=error)
            raise
        self.settle(key, future, value=value)
        return value


class Retained:
    """보관 정책 B: 결과를 정한 시간 동안 메모리에만 둔다."""

    def __init__(self, seconds: float) -> None:
        self._seconds = seconds
        self._items: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def size(self) -> int:
        self._expire()
        return len(self._items)

    def _expire(self) -> None:
        now = time.monotonic()
        with self._lock:
            for key in [k for k, (expires, _) in self._items.items() if expires <= now]:
                del self._items[key]

    def get(self, key: str) -> Any:
        self._expire()
        found = self._items.get(key)
        return found[1] if found else None

    def put(self, key: str, value: Any) -> None:
        if self._seconds > 0:
            with self._lock:
                self._items[key] = (time.monotonic() + self._seconds, value)


@dataclass
class _Metrics:
    requests: Counter[str]
    failures: int = 0
    duration_sum: float = 0.0
    duration_count: int = 0


def _error(error: ParseError, retry_after: int | None = None) -> JSONResponse:
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    status = ERROR_CODES[error.code].http_status
    return JSONResponse({"error": error.code.value, "message": error.message}, status, headers=headers)


def _result_key(process_secret: bytes, data: bytes, filename: str, password: str | None) -> str:
    """보관·진행 중 공유의 키. 원본·파일 이름·비밀번호가 모두 같은 요청만 결과를 나눠 쓴다(REQ-SRV-025·026)."""
    # 비밀번호는 프로세스마다 새로 뽑은 비밀값을 씌운 HMAC 안에만 들어가 키에서 거꾸로 맞춰 볼 수 없다.
    material = json.dumps([hashlib.sha256(data).hexdigest(), filename, password]).encode("utf-8")
    return hmac.new(process_secret, material, hashlib.sha256).hexdigest()


async def _single_chunk(body: bytes) -> AsyncGenerator[bytes, None]:
    yield body


def _unauthorized(error: PermissionError) -> JSONResponse:
    return JSONResponse({"error": "UNAUTHORIZED", "message": str(error)}, 401)


class _BadField(Exception):
    """폼 필드 값의 형식이 틀렸다. 400(BAD_REQUEST)으로 알린다."""


def _package_key(form: Any) -> bytes | None:
    text = str(form.get("key") or "")
    if not text:
        return None
    try:
        key = bytes.fromhex(text)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise _BadField("key는 64자리 16진 문자열(AES-256 키)이어야 한다")
    return key


class _ClientGone(Exception):
    """클라이언트 연결이 끊겼다."""


class _ConversionAbandoned(Exception):
    """변환을 맡은 요청이 결과 없이 끝났다. 기다리던 요청은 스스로 다시 변환한다."""


class _EngineHandle(Protocol):
    """서버가 엔진 실행 객체에서 쓰는 최소 계약. EngineRun과 시험용 ScriptedRun이 모두 따른다."""

    @property
    def images(self) -> dict[str, tuple[bytes, str]]: ...

    def __iter__(self) -> Iterator[Page]: ...

    def result(self) -> Canonical: ...

    def kill(self) -> None: ...

    def close(self) -> None: ...


class _CallHandle(Protocol):
    def result(self) -> Any: ...

    def kill(self) -> None: ...

    def close(self) -> None: ...


class _ServerRunner(Protocol):
    """서버의 엔진 실행과 출력 생성을 한 곳으로 모으는 실행기."""

    def start_engine(
        self,
        data: bytes,
        filename: str,
        options: EngineOptions,
        finish: Finish,
        stop_event: threading.Event,
    ) -> _EngineHandle: ...

    def start_call(
        self,
        task: Callable[..., Any],
        arguments: tuple[Any, ...],
        fmt: FormatCode | None,
        stop_event: threading.Event,
    ) -> _CallHandle: ...


class _DirectRunner:
    """요청마다 엔진·출력 프로세스를 직접 띄우는 기본 실행기."""

    def start_engine(
        self,
        data: bytes,
        filename: str,
        options: EngineOptions,
        finish: Finish,
        stop_event: threading.Event,
    ) -> _EngineHandle:
        return run(data, filename, options, finish=finish)

    def start_call(
        self,
        task: Callable[..., Any],
        arguments: tuple[Any, ...],
        fmt: FormatCode | None,
        stop_event: threading.Event,
    ) -> _CallHandle:
        return CappedCall(task, arguments, fmt)


class _RequestWork:
    """요청 하나가 쥔 Gate 자리와 엔진 실행. stop이 실행을 끝내면 막혀 있던 수신이 바로 풀린다."""

    def __init__(self, gate: Gate, runner: _ServerRunner) -> None:
        self._gate = gate
        self._runner = runner
        self._stopping = threading.Event()
        self._stop_reason: Exception | None = None
        self._admitted = False
        self._active = False
        self._engine: _EngineHandle | None = None
        self._call: _CallHandle | None = None
        self._output: tuple[Callable[..., Any], tuple[Any, ...]] = (_no_output, ())
        self._pages: Iterator[Page] = iter(())

    @property
    def images(self) -> dict[str, tuple[bytes, str]]:
        assert self._engine is not None
        return self._engine.images

    def stop(self, reason: Exception) -> None:
        """이벤트 루프에서만 부른다. start는 엔진을 띄운 뒤 멈춤을 다시 보므로 어느 순서든 프로세스가 끝난다."""
        if self._stop_reason is not None:
            return
        self._stop_reason = reason
        self._stopping.set()
        if self._engine is not None:
            self._engine.kill()
        # 출력 프로세스는 처리기 스레드가 바꿔 끼우므로 한 번 읽은 값으로 끝낸다.
        if (call := self._call) is not None:
            call.kill()

    def raise_if_stopped(self) -> None:
        if self._stop_reason is not None:
            raise self._stop_reason

    def admit(self) -> None:
        self._gate.admit()
        self._admitted = True

    def dismiss(self) -> None:
        if self._admitted:
            self._admitted = False
            self._gate.dismiss()

    def plan_output(self, task: Callable[..., Any], *arguments: Any) -> None:
        """정본에서 응답 출력을 만들 task(정본, *arguments)를 정한다. start 전에 부른다."""
        self._output = (task, arguments)

    def start(self, data: bytes, filename: str, password: str | None) -> Page | None:
        """자리를 기다려 엔진을 띄우고 첫 쪽을 돌려준다. 쪽이 없는 정본이면 끝까지 기다린 뒤 None을 돌려준다."""
        self._active = self._gate.enter(self._stopping)
        self.raise_if_stopped()
        finish = partial(_output_of, *self._output)
        self._engine = self._runner.start_engine(
            data, filename, EngineOptions(password=password), finish, self._stopping
        )
        self._pages = iter(self._engine)
        self.raise_if_stopped()
        return next(self.guarded(self._pages), None)

    def remaining_pages(self) -> Iterator[Page]:
        return self._pages

    @property
    def failed_in_output_stage(self) -> bool:
        return bool(getattr(self._engine, "in_output_stage", False))

    def result(self) -> Converted:
        assert self._engine is not None
        try:
            return self._engine.result(), self._engine.images
        except ParseError:
            self.raise_if_stopped()
            raise

    def produce(self, canonical: Canonical) -> Any:
        """이 요청이 실행한 엔진이 만든 출력을 받는다. 보관·공유 결과면 실행기를 통해 상한 아래에서 만든다."""
        finished = getattr(self._engine, "finished", None)
        if callable(finished):
            return finished()
        task, arguments = self._output
        self._call = self._runner.start_call(task, (canonical, *arguments), canonical.metadata.format, self._stopping)
        try:
            self.raise_if_stopped()
            return self._call.result()
        except ParseError:
            self.raise_if_stopped()
            raise
        finally:
            self._call.close()
            self._call = None

    def guarded(self, entries: Iterator[T]) -> Iterator[T]:
        try:
            for entry in entries:
                self.raise_if_stopped()
                yield entry
        except ParseError:
            # 프로세스를 일부러 끝내면 수신이 ENGINE_CRASH로 풀리므로 멈춘 이유로 바꿔 올린다.
            self.raise_if_stopped()
            raise

    async def wait_shared(self, future: Future[Any]) -> Any:
        while not future.done():
            self.raise_if_stopped()
            await asyncio.sleep(WAIT_POLL_SECONDS)
        return future.result()

    def release(self) -> None:
        if self._engine is not None:
            self._engine.kill()
            self._engine.close()
        if self._active:
            self._active = False
            self._gate.leave()
        self.dismiss()


def _tar_entry(name: str, content: bytes) -> bytes:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(content), 0, 0o644
    padding = b"\0" * ((512 - len(content) % 512) % 512)
    return info.tobuf(format=tarfile.USTAR_FORMAT) + content + padding


def _no_output(canonical: Canonical) -> None:
    return None


def _output_of(task: Callable[..., Any], arguments: tuple[Any, ...], canonical: Canonical, images: Any) -> Any:
    return task(canonical, *arguments)


def _outputs_body(canonical: Canonical, outputs: set[str], filename: str) -> tuple[bytes, str]:
    """(응답 본문, media type). 출력 하나는 그 형식 그대로, 여럿은 출력 이름을 키로 둔 JSON이다."""
    if outputs == {"canonical"}:
        return to_json(canonical).encode("utf-8"), "application/json"
    if outputs == {"markdown"}:
        return to_markdown(canonical).encode("utf-8"), "text/markdown; charset=utf-8"
    found: dict[str, Any] = {}
    if "canonical" in outputs:
        found["canonical"] = json.loads(to_json(canonical))
    if "markdown" in outputs:
        found["markdown"] = to_markdown(canonical)
    if "chunks" in outputs:
        found["chunks"] = chunk(canonical, source_name=filename)
    return bytes(JSONResponse(found["chunks"] if outputs == {"chunks"} else found).body), "application/json"


def _tar_chunks(
    files: Iterator[tuple[str, bytes]], seal: Callable[[str, bytes], bytes] | None, on_failure: Callable[[], None]
) -> Iterator[bytes]:
    """첫 쪽 뒤에는 상태 코드를 바꿀 수 없으므로 실패를 끝 항목 error.json으로 알린다(REQ-SRV-023)."""
    try:
        for name, content in files:
            yield _tar_entry(name, seal(name, content) if seal else content)
    except ParseError as error:
        on_failure()
        report = json.dumps({"error": error.code.value, "message": error.message}, ensure_ascii=False).encode("utf-8")
        yield _tar_entry("error.json", seal("error.json", report) if seal else report)
    yield _TAR_END


class _PackageResponse(Response):
    """tar 조각을 만드는 대로 보낸다. StreamingResponse는 연결이 끊겼을 때 정리 시점을 보장하지 않아 따로 둔다."""

    def __init__(self, chunks: Iterator[bytes], send_deadline: float, on_end: Callable[[], None]) -> None:
        self.status_code = 200
        self.media_type = "application/x-tar"
        self.background = None
        self.init_headers()
        self._chunks = chunks
        self._send_deadline = send_deadline
        self._on_end = on_end

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
            while (chunk := await run_in_threadpool(next, self._chunks, None)) is not None:
                # 읽지 않는 클라이언트가 자리를 계속 쥐지 못하게 한다.
                async with asyncio.timeout(self._send_deadline - time.monotonic()):
                    await send({"type": "http.response.body", "body": chunk, "more_body": True})
            # 응답 끝을 본 클라이언트의 다음 요청이 BUSY를 받지 않도록 자리를 먼저 돌려준다.
            self._on_end()
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        except (_ClientGone, TimeoutError):
            return
        finally:
            self._on_end()


async def _stop_on_disconnect(receive: Receive, work: _RequestWork) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass
    work.stop(_ClientGone())


def _package_input(raw: bytes) -> tuple[str, dict[str, tuple[bytes, str]]]:
    files = dict(read_package(raw))
    if "canonical.json" not in files:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "정본 JSON을 뺀 패키지로는 쪽을 다시 그릴 수 없다")
    images = {}
    for name, data in files.items():
        if name.startswith("images/"):
            ref, _, extension = name[len("images/") :].partition(".")
            images[ref] = (data, _MEDIA_TYPES.get(extension, "application/octet-stream"))
    return files["canonical.json"].decode("utf-8"), images


async def _canonical_text_input(form: Any) -> tuple[str, dict[str, tuple[bytes, str]]]:
    if form.get("package") is not None:
        return _package_input(await form["package"].read())
    if form.get("canonical") is not None:
        return (await form["canonical"].read()).decode("utf-8"), {}
    raise ParseError(ErrorCode.CORRUPT, "package나 canonical 파일이 필요하다")


async def _document_input(form: Any) -> tuple[Canonical, dict[str, tuple[bytes, str]]]:
    text, images = await _canonical_text_input(form)
    return from_json(text), images


def _watermarked_svg(svg: str, text: str, width: float, height: float) -> str:
    from xml.sax.saxutils import escape

    mark = (
        f'<text x="{width / 2:.1f}" y="{height / 2:.1f}" font-size="{min(width, height) / 12:.1f}" fill="#000000" '
        f'fill-opacity="0.15" text-anchor="middle" transform="rotate(-30 {width / 2:.1f} {height / 2:.1f})">'
        f"{escape(text)}</text>"
    )
    return svg.replace("</svg>", mark + "\n</svg>")


def create_app(config: ServerConfig | None = None) -> Starlette:
    config = config or ServerConfig()
    gate = Gate(config.max_active, config.max_waiting)
    shared = InFlight()
    retained = Retained(config.retention_seconds)
    runner: _ServerRunner = _DirectRunner()
    metrics = _Metrics(Counter())
    result_key_secret = os.urandom(32)
    request_limit = config.max_request_bytes

    class InMemoryMultiPartParser(MultiPartParser):
        #: 업로드 파일이 임시 디스크 파일로 넘어가지 않도록 요청 상한까지 메모리에 둔다(REQ-SRV-020).
        spool_max_size = request_limit

    async def read_form(request: Request, body: bytes) -> FormData:
        """request.form()과 같게 읽되 spool 크기는 이 앱의 파서에만 둔다(Starlette 전역을 바꾸지 않음)."""
        content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        try:
            if content_type == "multipart/form-data":
                return await InMemoryMultiPartParser(request.headers, _single_chunk(body)).parse()
            if content_type == "application/x-www-form-urlencoded":
                return await FormParser(request.headers, _single_chunk(body)).parse()
        except MultiPartException as error:
            raise HTTPException(status_code=400, detail=error.message) from error
        return FormData()

    async def read_checked(request: Request) -> bytes:
        """길이를 알리지 않은 본문도 상한을 넘는 조각에서 읽기를 멈춘다. 서명 머리글이 없으면 본문을 읽지 않는다."""
        too_large = ParseError(ErrorCode.TOO_LARGE, f"요청 크기가 상한 {config.max_request_bytes}바이트를 넘었다")
        if int(request.headers.get("content-length") or 0) > config.max_request_bytes:
            raise too_large
        signature = request.headers.get(SIGNATURE_HEADER, "")
        if config.hmac_secret is not None and len(signature) != hashlib.sha256().digest_size * 2:
            raise PermissionError("서명이 없거나 맞지 않는다")
        received = bytearray()
        async for piece in request.stream():
            received += piece
            if len(received) > config.max_request_bytes:
                raise too_large
        body = bytes(received)
        if config.hmac_secret is not None:
            expected = hmac.new(config.hmac_secret, body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature):
                raise PermissionError("서명이 없거나 맞지 않는다")
        return body

    async def retained_or_shared(cache_key: str, work: _RequestWork) -> tuple[Converted | None, Future[Any] | None]:
        """(이미 있는 결과, 변환을 맡았을 때의 Future) 가운데 하나를 돌려준다."""
        while True:
            kept: Converted | None = retained.get(cache_key)
            if kept is not None:
                return kept, None
            work.admit()
            flight, owner = shared.claim(cache_key)
            if owner:
                return None, flight
            try:
                converted: Converted = await work.wait_shared(flight)
                return converted, None
            except _ConversionAbandoned:
                continue
            finally:
                work.dismiss()

    async def convert_endpoint(request: Request) -> Response:
        started = time.monotonic()
        work = _RequestWork(gate, runner)
        cache_key = ""
        flight: Future[Any] | None = None
        ready: Converted | None = None
        handed_off = False
        timer: asyncio.TimerHandle | None = None
        watcher: asyncio.Task[None] | None = None
        ended = False

        def end_request() -> None:
            nonlocal ended
            if ended:
                return
            ended = True
            if timer is not None:
                timer.cancel()
            if watcher is not None:
                watcher.cancel()
            if flight is not None:
                shared.settle(cache_key, flight, error=_ConversionAbandoned())
            work.release()
            metrics.duration_sum += time.monotonic() - started
            metrics.duration_count += 1

        def count_failure() -> None:
            metrics.failures += 1

        def conclude_conversion() -> Canonical:
            converted = ready
            if converted is None:
                assert flight is not None
                converted = work.result()
                retained.put(cache_key, converted)
                shared.settle(cache_key, flight, value=converted)
            canonical = converted[0]
            metrics.requests[canonical.metadata.format.value if canonical.metadata.format else "unknown"] += 1
            return canonical

        try:
            form = await read_form(request, await read_checked(request))
            outputs = {item.strip() for item in str(form.get("outputs") or "package").split(",") if item.strip()}
            unknown = outputs - KNOWN_OUTPUTS
            if unknown:
                raise ParseError(ErrorCode.UNSUPPORTED_FORMAT, f"모르는 출력 {sorted(unknown)}")
            if "package" in outputs and outputs & UNDERSTANDING_OUTPUTS:
                # 패키지는 쪽을 받는 대로 흘려보내므로 md·청크를 함께 담는 형식을 아직 정하지 않았다.
                missing = sorted(outputs & UNDERSTANDING_OUTPUTS)
                raise ParseError(ErrorCode.MISSING_COMPONENT, f"package와 {missing}을 한 응답에 담지 않는다")
            upload = form.get("file")
            if upload is None or isinstance(upload, str):
                raise ParseError(ErrorCode.CORRUPT, "file 필드에 문서가 없다")
            data = await upload.read()
            filename = upload.filename or ""
            password = str(form["password"]) if form.get("password") else None
            package_key = _package_key(form)
            seal = file_sealer(package_key) if package_key is not None else None
            cache_key = _result_key(result_key_secret, data, filename, password)
            timeout_error = ParseError(ErrorCode.TIMEOUT, f"처리 시간 상한 {config.timeout_seconds}초를 넘었다")
            timer = asyncio.get_running_loop().call_later(config.timeout_seconds, work.stop, timeout_error)
            watcher = asyncio.create_task(_stop_on_disconnect(request.receive, work))
            send_deadline = time.monotonic() + config.timeout_seconds + SEND_GRACE_SECONDS

            ready, flight = await retained_or_shared(cache_key, work)
            first_page = None
            if "package" in outputs:
                work.plan_output(tail_files)
            else:
                work.plan_output(_outputs_body, outputs, filename)
            if ready is None:
                first_page = await run_in_threadpool(work.start, data, filename, password)
            if "package" not in outputs:
                canonical = await run_in_threadpool(conclude_conversion)
                body, media_type = await run_in_threadpool(work.produce, canonical)
                return Response(body, media_type=media_type)
            if ready is None:
                pages: Iterator[Page] = chain(() if first_page is None else (first_page,), work.remaining_pages())
                images = work.images
            else:
                pages = iter(ready[0].pages or ())
                first_page = next(iter(ready[0].pages or ()), None)
                images = ready[1]
            head = stream_head(detect(data, filename).format, hashlib.sha256(data).hexdigest(), first_page)
            files = work.guarded(stream_files(head, pages, images, conclude_conversion, work.produce))
            handed_off = True
            return _PackageResponse(_tar_chunks(files, seal, count_failure), send_deadline, end_request)
        except _ClientGone:
            # 받을 쪽이 없는 응답이다. 상태 코드는 기록용으로만 남는다.
            return Response(status_code=499)
        except PermissionError as error:
            return _unauthorized(error)
        except _BadField as error:
            return JSONResponse({"error": "BAD_REQUEST", "message": str(error)}, 400)
        except ParseError as error:
            metrics.failures += 1
            if flight is not None:
                # 출력 단계의 실패는 이 요청의 outputs 탓이다. 기다리던 요청은 그 오류 대신 스스로 다시 변환한다(중복 변환 한 번).
                shared.settle(cache_key, flight, error=_ConversionAbandoned() if work.failed_in_output_stage else error)
            return _error(error, config.retry_after_seconds if error.code is ErrorCode.BUSY else None)
        finally:
            if not handed_off:
                end_request()

    async def render_endpoint(request: Request) -> Response:
        try:
            form = await read_form(request, await read_checked(request))
            text, images = await _canonical_text_input(form)
            number = int(str(form.get("page") or "1"))
            output = str(form.get("format") or "svg")
            if output == "svg":
                page = page_from_json(text, number)
                if page is None:
                    raise ParseError(ErrorCode.CORRUPT, f"{number}쪽이 없다")
                watermark = str(form.get("watermark") or "")
                svg = page_svg(page, images)
                return Response(
                    _watermarked_svg(svg, watermark, page.width, page.height) if watermark else svg,
                    media_type="image/svg+xml",
                )
            if output == "html":
                view = page_view_from_json(text, number)
                if view is not None:
                    return Response(page_html(view[0], images, view[1]), media_type="text/html")
                canonical = from_json(text)
                if not canonical.pages and canonical.grids:
                    return Response(grid_html(canonical), media_type="text/html")
                if canonical.pages == ():
                    return Response(flow_html(canonical), media_type="text/html")
                raise ParseError(ErrorCode.CORRUPT, f"{number}쪽이 없다")
            canonical = from_json(text)
            if not any(p.page == number for p in canonical.pages or ()):
                raise ParseError(ErrorCode.CORRUPT, f"{number}쪽이 없다")
            raise ParseError(
                ErrorCode.MISSING_COMPONENT, f"{output} 출력에는 래스터 백엔드가 필요하다(아직 정하지 않음)"
            )
        except PermissionError as error:
            return _unauthorized(error)
        except ParseError as error:
            return _error(error)

    async def locate_endpoint(request: Request) -> Response:
        try:
            form = await read_form(request, await read_checked(request))
            canonical, _ = await _document_input(form)
            query = json.loads(str(form.get("query") or "{}"))
            operation = query.get("op")
            results: list[Any]
            if operation == "locate":
                results = locate(canonical, query["element"], query.get("start"), query.get("end"))
            elif operation == "hit_test":
                results = hit_test(canonical, query["page"], tuple(query["where"]))
            elif operation == "find_text":
                results = find_text(canonical, query["phrase"])
            elif operation == "locate_cell":
                results = locate_cell(canonical, query["table"], query["row"], query["col"])
            else:
                raise ParseError(ErrorCode.CORRUPT, f"모르는 조회 {operation}")
            return JSONResponse({"results": [list(item) for item in results]})
        except PermissionError as error:
            return _unauthorized(error)
        except ParseError as error:
            return _error(error)

    async def health_endpoint(request: Request) -> Response:
        engines = [{"name": e.name, "version": e.version} for e in REGISTRY.engines()]
        return JSONResponse(
            {
                "engine_version": version("docengine"),
                "schema_version": SCHEMA_VERSION,
                "formats": sorted(f.value for f in REGISTRY.registered_formats()),
                "engines": engines,
                "layout_backend": "unavailable",
                "vlm": "disabled",
            }
        )

    async def metrics_endpoint(request: Request) -> Response:
        lines = [
            "# TYPE docengine_queue_length gauge",
            f"docengine_queue_length {gate.waiting()}",
            "# TYPE docengine_requests_total counter",
            *(f'docengine_requests_total{{format="{fmt}"}} {count}' for fmt, count in sorted(metrics.requests.items())),
            "# TYPE docengine_failures_total counter",
            f"docengine_failures_total {metrics.failures}",
            "# TYPE docengine_duration_seconds summary",
            f"docengine_duration_seconds_sum {metrics.duration_sum:.3f}",
            f"docengine_duration_seconds_count {metrics.duration_count}",
        ]
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    app = Starlette(
        routes=[
            Route("/v1/convert", convert_endpoint, methods=["POST"]),
            Route("/v1/render", render_endpoint, methods=["POST"]),
            Route("/v1/locate", locate_endpoint, methods=["POST"]),
            Route("/v1/health", health_endpoint, methods=["GET"]),
            Route("/metrics", metrics_endpoint, methods=["GET"]),
        ]
    )
    app.state.gate = gate
    app.state.retained = retained
    return app
