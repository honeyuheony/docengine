"""REQ-SRV-025·026: 진행 중 공유와 보관 결과는 원본·파일 이름·비밀번호가 모두 같은 요청끼리만 나눠 쓴다."""

import json
import threading
import urllib.error
import urllib.request
from http.client import HTTPResponse

import pytest
from starlette.testclient import TestClient
from test_req_eng_001_engine_interface import PDF_BYTES
from test_req_srv_023_streaming import WAIT_SECONDS, LiveServer, ScriptedRun, corpus_bytes, scripted, wait_until

from docengine.bench.perf import _multipart
from docengine.errors import ErrorCode, ParseError
from docengine.model import to_json
from docengine.server import ServerConfig, create_app

ENCRYPTED_HWP = "oss/pyhwp/tests__hwp5_tests__fixtures__password-12345.hwp"
RIGHT_PASSWORD = "12345"


def open_convert(server: LiveServer, password: str, outputs: str = "package") -> HTTPResponse:
    body, content_type = _multipart({"outputs": outputs, "password": password}, {"file": ("a.pdf", PDF_BYTES)})
    request = urllib.request.Request(f"{server.base}/v1/convert", data=body, headers={"Content-Type": content_type})
    response: HTTPResponse = urllib.request.urlopen(request, timeout=WAIT_SECONDS)
    return response


def status_of(server: LiveServer, password: str, outputs: str) -> int:
    try:
        with open_convert(server, password, outputs) as response:
            response.read()
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (TimeoutError, urllib.error.URLError):
        return 0  # 시간 안에 응답이 오지 않음


def test_req_srv_025_wrong_password_does_not_join_right_password_in_flight(monkeypatch: pytest.MonkeyPatch) -> None:
    right = ScriptedRun()
    wrong = ScriptedRun(failure=ParseError(ErrorCode.ENCRYPTED, "암호가 틀렸다"), fail_first=True)
    started = scripted(monkeypatch, right, wrong)
    with LiveServer(ServerConfig()) as server, open_convert(server, "right") as first:
        first.read1(1)
        assert status_of(server, "wrong", "package") == 422
        right.release.set()
        first.read()
    assert started == [right, wrong]


def test_req_srv_025_right_password_does_not_take_wrong_password_error_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wrong = ScriptedRun(failure=ParseError(ErrorCode.ENCRYPTED, "암호가 틀렸다"))
    right = ScriptedRun()
    right.release.set()
    started = scripted(monkeypatch, wrong, right)
    wrong_status: list[int] = []
    with LiveServer(ServerConfig()) as server:
        waiter = threading.Thread(target=lambda: wrong_status.append(status_of(server, "wrong", "canonical")))
        waiter.start()
        wait_until(lambda: len(started) == 1)
        assert status_of(server, "right", "canonical") == 200
        wrong.release.set()
        waiter.join(timeout=WAIT_SECONDS)
    assert wrong_status == [422]
    assert started == [wrong, right]


def convert_status(client: TestClient, data: bytes, filename: str, password: str | None = None) -> int:
    fields = {"outputs": "canonical"} | ({"password": password} if password else {})
    return client.post("/v1/convert", files={"file": (filename, data)}, data=fields).status_code


@pytest.mark.corpus
def test_req_srv_026_retained_result_is_not_given_to_wrong_password() -> None:
    data = corpus_bytes(ENCRYPTED_HWP)
    app = create_app(ServerConfig(retention_seconds=60))
    client = TestClient(app)
    statuses = [
        convert_status(client, data, "a.hwp"),
        convert_status(client, data, "a.hwp", "wrong"),
        convert_status(client, data, "a.hwp", RIGHT_PASSWORD),
        convert_status(client, data, "a.hwp", "wrong"),
        convert_status(client, data, "a.hwp", RIGHT_PASSWORD),
    ]
    assert statuses == [422, 422, 200, 422, 200]
    assert app.state.retained.size() == 1


def test_req_srv_026_retained_result_is_not_shared_across_file_names() -> None:
    data = b"a,b\n1,2\n"
    app = create_app(ServerConfig(retention_seconds=60))
    client = TestClient(app)

    def detected(filename: str) -> str:
        response = client.post("/v1/convert", files={"file": (filename, data)}, data={"outputs": "canonical"})
        return str(response.json()["metadata"]["format"])

    assert [detected("a.csv"), detected("a.txt"), detected("a.csv")] == ["csv", "txt", "csv"]
    assert app.state.retained.size() == 2


@pytest.mark.corpus
def test_req_srv_025_password_is_not_kept_in_keys_results_metrics_or_errors() -> None:
    data = corpus_bytes(ENCRYPTED_HWP)
    wrong_password = "wrong-비밀번호-7781"
    app = create_app(ServerConfig(retention_seconds=60))
    client = TestClient(app)
    wrong = client.post("/v1/convert", files={"file": ("a.hwp", data)}, data={"password": wrong_password})
    assert wrong.status_code == 422 and wrong_password not in wrong.text
    assert convert_status(client, data, "a.hwp", RIGHT_PASSWORD) == 200
    kept = app.state.retained._items
    assert all(RIGHT_PASSWORD not in key for key in kept)
    assert all(RIGHT_PASSWORD not in to_json(canonical) for _, (canonical, _) in kept.values())
    metrics = client.get("/metrics").text
    assert wrong_password not in metrics and RIGHT_PASSWORD not in metrics
    assert json.loads(wrong.text)["error"] == "ENCRYPTED"
