"""REQ-SRV-023: 변환 응답은 머리 목록과 첫 쪽을 먼저, 나머지 쪽을 쪽 순서대로, 완결 목록을 마지막에 보낸다."""

import hashlib
import io
import json
import socket
import tarfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.client import HTTPResponse
from typing import Any, Self

import pytest
import uvicorn
from external_inputs import corpus_root
from starlette.testclient import TestClient
from test_req_eng_001_engine_interface import PDF_BYTES, blank_page, canonical_of

import docengine.server
from docengine.bench.perf import TarProgress, _multipart
from docengine.engines import EngineOptions, run
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode, Image, Page, iter_draw_items
from docengine.package import build_package, decrypt_package, verify_package
from docengine.server import ServerConfig, create_app
from docengine.view.text_layer import page_spans

CORPUS = corpus_root()
PICTURE = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
MANY_PAGES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
WAIT_SECONDS = 10.0


class ScriptedRun:
    """첫 쪽을 낸 뒤 release가 켜져야 나머지를 내는 EngineRun 대역. kill하면 진짜처럼 ENGINE_CRASH로 풀린다."""

    def __init__(self, page_count: int = 2, failure: ParseError | None = None, fail_first: bool = False) -> None:
        self.pages = tuple(blank_page(number) for number in range(1, page_count + 1))
        self.images: dict[str, tuple[bytes, str]] = {}
        self.release = threading.Event()
        self.killed = threading.Event()
        self.failure = failure
        self.fail_first = fail_first

    def _wait_for_release(self) -> None:
        while not self.release.wait(0.01):
            if self.killed.is_set():
                raise ParseError(ErrorCode.ENGINE_CRASH, "엔진 프로세스가 끝났다")
        if self.failure is not None:
            raise self.failure

    def __iter__(self) -> Iterator[Page]:
        if self.fail_first and self.failure is not None:
            raise self.failure
        if not self.pages:
            return
        yield self.pages[0]
        self._wait_for_release()
        yield from self.pages[1:]

    def result(self) -> Any:
        self._wait_for_release()
        return canonical_of("scripted", FormatCode.PDF, self.pages or None)

    def kill(self) -> None:
        self.killed.set()

    def close(self) -> None:
        pass


class LiveServer:
    """응답 도착 시점을 보려면 실제 소켓이 필요해 스레드에서 uvicorn을 띄운다."""

    def __init__(self, config: ServerConfig) -> None:
        self.app = create_app(config)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.base = f"http://127.0.0.1:{probe.getsockname()[1]}"
            port = probe.getsockname()[1]
        self._server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="critical"))
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        wait_until(lambda: self._server.started)
        return self

    def __exit__(self, *_: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=WAIT_SECONDS)

    def open(self) -> HTTPResponse:
        body, content_type = _multipart({"outputs": "package"}, {"file": ("a.pdf", PDF_BYTES)})
        request = urllib.request.Request(f"{self.base}/v1/convert", data=body, headers={"Content-Type": content_type})
        response: HTTPResponse = urllib.request.urlopen(request, timeout=WAIT_SECONDS)
        return response


def wait_until(condition: Any) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while not condition():
        assert time.monotonic() < deadline, "시간 안에 조건이 채워지지 않았다"
        time.sleep(0.01)


def read_through_first_page(response: HTTPResponse) -> bytes:
    received = bytearray()
    progress = TarProgress()
    while chunk := response.read1(65536):
        received += chunk
        if "pages/0001.svg" in progress.feed(chunk):
            return bytes(received)
    raise AssertionError("첫 쪽이 오기 전에 응답이 끝났다")


def members(raw: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        return [(item.name, archive.extractfile(item).read()) for item in archive.getmembers()]  # type: ignore[union-attr]


def scripted(monkeypatch: pytest.MonkeyPatch, *runs: ScriptedRun) -> list[ScriptedRun]:
    started: list[ScriptedRun] = []
    waiting = list(runs)

    def fake_run(*_: object, **__: object) -> ScriptedRun:
        started.append(waiting.pop(0))
        return started[-1]

    monkeypatch.setattr(docengine.server, "run", fake_run)
    return started


def corpus_bytes(relative: str) -> bytes:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return path.read_bytes()


def post_document(client: TestClient, data: bytes, **fields: str) -> bytes:
    response = client.post("/v1/convert", files={"file": ("a.hwp", data)}, data={"outputs": "package", **fields})
    assert response.status_code == 200
    return response.content


def test_req_srv_023_first_page_arrives_while_engine_is_still_running(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = ScriptedRun()
    scripted(monkeypatch, engine)
    with LiveServer(ServerConfig()) as server, server.open() as response:
        early = read_through_first_page(response)
        assert not engine.release.is_set()
        engine.release.set()
        raw = early + response.read()
    entries = members(raw)
    names = [name for name, _ in entries]
    assert names == [
        "head.json", "pages/0001.svg", "pages/0002.svg", "text/0001.json", "text/0002.json",
        "search.json", "canonical.json", "complete.json",
    ]  # fmt: skip
    verify_package(entries)
    head = json.loads(dict(entries)["head.json"])
    assert head["page_sizes"] == [[595.0, 842.0]]
    assert head["metadata"] == {"format": "pdf", "sha256": hashlib.sha256(PDF_BYTES).hexdigest()}
    assert json.loads(dict(entries)["complete.json"])["page_sizes"] == [[595.0, 842.0], [595.0, 842.0]]


def test_req_srv_023_disconnect_kills_engine_and_returns_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = ScriptedRun()
    scripted(monkeypatch, engine)
    with LiveServer(ServerConfig(max_active=1, max_waiting=0)) as server:
        response = server.open()
        read_through_first_page(response)
        assert server.app.state.gate.waiting() == 1
        response.close()
        wait_until(engine.killed.is_set)
        wait_until(lambda: server.app.state.gate.waiting() == 0)
        assert server.app.state.gate.enter(threading.Event())


def test_req_srv_023_timeout_after_first_page_ends_with_error_file(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = ScriptedRun()
    scripted(monkeypatch, engine)
    with LiveServer(ServerConfig(timeout_seconds=0.5)) as server, server.open() as response:
        entries = members(response.read())
        wait_until(lambda: server.app.state.gate.waiting() == 0)
    assert engine.killed.is_set()
    assert [name for name, _ in entries] == ["head.json", "pages/0001.svg", "error.json"]
    assert json.loads(entries[-1][1])["error"] == "TIMEOUT"


def test_req_srv_023_engine_failure_after_first_page_ends_with_error_file(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = ScriptedRun(failure=ParseError(ErrorCode.LIMIT_EXCEEDED, "처리 시간이 상한을 넘었다"))
    engine.release.set()
    scripted(monkeypatch, engine)
    with LiveServer(ServerConfig()) as server, server.open() as response:
        entries = members(response.read())
    assert [name for name, _ in entries] == ["head.json", "pages/0001.svg", "error.json"]
    assert json.loads(entries[-1][1]) == {"error": "LIMIT_EXCEEDED", "message": "처리 시간이 상한을 넘었다"}


def test_req_srv_023_failure_before_first_page_is_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    scripted(monkeypatch, ScriptedRun(failure=ParseError(ErrorCode.CORRUPT, "못 읽는다"), fail_first=True))
    with LiveServer(ServerConfig()) as server:
        with pytest.raises(urllib.error.HTTPError) as caught:
            server.open()
        assert caught.value.code == 422
        wait_until(lambda: server.app.state.gate.waiting() == 0)


def test_req_srv_023_waiting_request_reconverts_when_first_client_leaves(monkeypatch: pytest.MonkeyPatch) -> None:
    leaving, taking_over = ScriptedRun(), ScriptedRun()
    taking_over.release.set()
    started = scripted(monkeypatch, leaving, taking_over)
    received: list[bytes] = []
    with LiveServer(ServerConfig(max_active=1, max_waiting=1)) as server:
        first = server.open()
        read_through_first_page(first)
        waiter = threading.Thread(target=lambda: received.append(server.open().read()))
        waiter.start()
        wait_until(lambda: server.app.state.gate.waiting() == 2)
        assert len(started) == 1
        first.close()
        waiter.join(timeout=WAIT_SECONDS)
    assert started == [leaving, taking_over]
    assert [name for name, _ in members(received[0])][-1] == "complete.json"


def test_req_srv_023_same_document_in_flight_converts_once_and_gives_same_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = ScriptedRun()
    started = scripted(monkeypatch, engine)
    received: list[bytes] = []
    with LiveServer(ServerConfig(max_active=1, max_waiting=1)) as server, server.open() as first:
        early = read_through_first_page(first)
        waiter = threading.Thread(target=lambda: received.append(server.open().read()))
        waiter.start()
        wait_until(lambda: server.app.state.gate.waiting() == 2)
        engine.release.set()
        whole = early + first.read()
        waiter.join(timeout=WAIT_SECONDS)
    assert started == [engine]
    assert received == [whole]


def test_req_srv_023_document_without_pages_keeps_package_order(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = ScriptedRun(page_count=0)
    engine.release.set()
    scripted(monkeypatch, engine)
    with LiveServer(ServerConfig()) as server, server.open() as response:
        entries = members(response.read())
    assert [name for name, _ in entries] == [
        "head.json",
        "flow.html",
        "flow.css",
        "search.json",
        "canonical.json",
        "complete.json",
    ]
    verify_package(entries)


@pytest.mark.corpus
def test_req_srv_023_retained_result_gives_same_bytes_as_first_response() -> None:
    data = corpus_bytes(PICTURE)
    client = TestClient(create_app(ServerConfig(retention_seconds=60)))
    assert post_document(client, data) == post_document(client, data)


@pytest.mark.corpus
def test_req_srv_023_stream_files_match_build_package_on_real_document() -> None:
    data = corpus_bytes(MANY_PAGES)
    entries = members(post_document(TestClient(create_app(ServerConfig())), data))
    verify_package(entries)
    stream = run(data, "a.hwp", EngineOptions())
    canonical = stream.result()
    built = dict(build_package(canonical, dict(stream.images)))
    received = dict(entries)
    assert set(received) == set(built)
    assert {name for name in built if received[name] != built[name]} == {"head.json", "complete.json"}
    pages = canonical.pages or ()
    numbers = [name for name, _ in entries if name.startswith("pages/")]
    assert len(pages) > 1 and numbers == sorted(numbers)
    assert json.loads(received["complete.json"])["page_sizes"] == [[page.width, page.height] for page in pages]
    assert json.loads(received["canonical.json"])["engine_log"]["timings"] == []
    for page in pages[:3]:
        expected = page_spans(canonical, page.page)
        assert json.loads(received[f"text/{page.page:04d}.json"])["spans"] == expected


@pytest.mark.corpus
def test_req_srv_023_encrypted_stream_keeps_order_and_plaintext_hashes() -> None:
    key = bytes(range(32))
    data = corpus_bytes(PICTURE)
    entries = members(post_document(TestClient(create_app(ServerConfig())), data, key=key.hex()))
    names = [name for name, _ in entries]
    assert names[:2] == ["head.json", "pages/0001.svg"] and names[-1] == "complete.json"
    verify_package(decrypt_package(entries, key))


@pytest.mark.corpus
def test_req_srv_023_engine_hands_over_page_pictures_before_the_page() -> None:
    stream = run(corpus_bytes(PICTURE), "a.hwp", EngineOptions())
    pictures = 0
    for page in stream:
        for item in iter_draw_items(page.items):
            if isinstance(item, Image):
                pictures += 1
                assert item.ref in stream.images
    assert pictures > 0
