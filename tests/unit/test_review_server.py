"""docengine review 서버: 파일 목록, 변환과 결과 보관, 오류 표시, 출력·뷰 패키지, CSP, 127.0.0.1 바인딩."""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from docengine import review
from docengine.review import CSP, create_review_app

#: 화면이 쓰는 주소. TestClient 기본 Host(testserver)는 검토 서버의 Host 검사에 걸린다.
LOCAL = "http://127.0.0.1"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "docs"
    write(root / "a.md", "# 첫 제목\n\n첫 본문이다.\n")
    write(root / "sub" / "b.txt", "글 파일\n")
    (root / "bad.pdf").write_bytes(b"not a pdf")
    write(root / "notes.xyz", "읽을 수 없는 확장자\n")
    write(root / ".hidden.md", "숨긴 파일\n")
    write(root / ".git" / "c.md", "숨긴 폴더\n")
    return root


def listing(client: TestClient) -> dict[str, dict[str, Any]]:
    response = client.get("/api/files")
    assert response.status_code == 200
    return {item["id"]: item for item in response.json()["files"]}


def convert(client: TestClient, file_id: str) -> dict[str, Any]:
    response = client.post("/api/convert", params={"id": file_id})
    assert response.status_code == 200, response.text
    summary: dict[str, Any] = response.json()
    return summary


def test_listing_has_readable_files_in_subfolders_without_hidden_ones(folder: Path) -> None:
    files = listing(TestClient(create_review_app(folder), base_url=LOCAL))

    assert sorted(files) == ["a.md", "bad.pdf", "sub/b.txt"]
    assert {item["status"] for item in files.values()} == {"new"}


def test_conversion_reports_format_page_count_and_time(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    summary = convert(client, "a.md")

    assert (summary["status"], summary["format"], summary["pages"]) == ("done", "md", 0)
    assert summary["seconds"] > 0
    assert listing(client)["a.md"] == summary


def test_selecting_the_same_unchanged_file_does_not_convert_again(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    original = review.convert_file

    def counted(path: Path, filename: str) -> review.Converted:
        calls.append(filename)
        return original(path, filename)

    monkeypatch.setattr(review, "convert_file", counted)
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    first, second = convert(client, "a.md"), convert(client, "a.md")

    assert calls == ["a.md"]
    assert first == second


def test_same_file_selected_many_times_at_once_is_converted_once(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    original = review.convert_file

    def slow(path: Path, filename: str) -> review.Converted:
        calls.append(filename)
        time.sleep(0.5)
        return original(path, filename)

    monkeypatch.setattr(review, "convert_file", slow)
    store = review.ReviewStore(folder)

    with ThreadPoolExecutor(4) as pool:
        entries = list(pool.map(lambda _: store.convert("a.md"), range(4)))

    assert calls == ["a.md"]
    assert {entry.token for entry in entries} == {entries[0].token}


def test_at_most_two_different_files_convert_at_once(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = [f"n{number}.md" for number in range(5)]
    for name in names:
        write(folder / name, f"# {name}\n")
    original = review.convert_file
    lock = threading.Lock()
    running: list[str] = []
    peak = 0

    def tracked(path: Path, filename: str) -> review.Converted:
        nonlocal peak
        with lock:
            running.append(filename)
            peak = max(peak, len(running))
        time.sleep(0.3)
        with lock:
            running.remove(filename)
        return original(path, filename)

    monkeypatch.setattr(review, "convert_file", tracked)
    store = review.ReviewStore(folder)

    with ThreadPoolExecutor(len(names)) as pool:
        entries = list(pool.map(store.convert, names))

    assert peak == 2
    assert [entry.converted is not None for entry in entries] == [True] * len(names)


def test_changed_file_is_converted_again(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)
    convert(client, "a.md")
    before = client.get("/api/part/markdown", params={"id": "a.md"}).text
    write(folder / "a.md", "# 둘째 제목\n\n고친 본문이다.\n")
    os.utime(folder / "a.md", ns=(time.time_ns(), time.time_ns() + 10**9))

    assert listing(client)["a.md"]["status"] == "new"
    convert(client, "a.md")
    after = client.get("/api/part/markdown", params={"id": "a.md"}).text

    assert "첫 본문이다." in before and "첫 본문이다." not in after
    assert "고친 본문이다." in after


def test_results_beyond_the_count_limit_drop_the_least_recently_used(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOCENGINE_REVIEW_MAX_RESULTS", "2")
    client = TestClient(create_review_app(folder), base_url=LOCAL)
    first_token = convert(client, "a.md")["token"]
    convert(client, "sub/b.txt")
    convert(client, "a.md")

    convert(client, "bad.pdf")
    statuses = {file_id: item["status"] for file_id, item in listing(client).items()}

    assert statuses == {"a.md": "done", "sub/b.txt": "new", "bad.pdf": "failed"}
    assert client.get(f"/pkg/{first_token}/complete.json").status_code == 200


def test_results_beyond_the_size_limit_drop_the_oldest_but_keep_the_newest(folder: Path) -> None:
    probe = review.ReviewStore(folder)
    size = probe.convert("a.md").bytes_held
    store = review.ReviewStore(folder, max_bytes=size + size // 2)
    old_token = store.convert("a.md").token

    store.convert("sub/b.txt")
    alone = review.ReviewStore(folder, max_bytes=1)
    alone.convert("a.md")

    assert size > 1000
    assert (store.entry("a.md"), store.by_token(old_token)) == (None, None)
    assert store.entry("sub/b.txt") is not None
    assert alone.entry("a.md") is not None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DOCENGINE_REVIEW_MAX_RESULTS", "0"),
        ("DOCENGINE_REVIEW_MAX_RESULTS", "many"),
        ("DOCENGINE_REVIEW_MAX_MIB", "-1"),
    ],
)
def test_invalid_retention_limits_are_refused(
    folder: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match=name):
        create_review_app(folder)


def test_review_command_reports_an_invalid_retention_limit(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import uvicorn

    from docengine import cli

    served: list[object] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: served.append(app))
    monkeypatch.setenv("DOCENGINE_REVIEW_MAX_MIB", "none")

    assert cli.main(["review", str(folder)]) == 2
    assert "DOCENGINE_REVIEW_MAX_MIB" in capsys.readouterr().err
    assert served == []


def test_failed_conversion_shows_error_code_in_listing(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    summary = convert(client, "bad.pdf")

    assert (summary["status"], summary["error"]) == ("failed", "UNSUPPORTED_FORMAT")
    assert listing(client)["bad.pdf"]["error"] == "UNSUPPORTED_FORMAT"
    assert client.get("/api/part/markdown", params={"id": "bad.pdf"}).status_code == 404


def test_unreadable_file_is_listed_with_an_error_code(folder: Path) -> None:
    locked = write(folder / "locked.md", "# 잠근 문서\n")
    locked.chmod(0)
    try:
        client = TestClient(create_review_app(folder), base_url=LOCAL, raise_server_exceptions=False)

        response = client.post("/api/convert", params={"id": "locked.md"})
        listed = listing(client)["locked.md"]
    finally:
        locked.chmod(0o644)

    assert response.status_code == 200
    assert (response.json()["status"], response.json()["error"]) == ("failed", "ENGINE_CRASH")
    assert (listed["status"], listed["error"]) == ("failed", "ENGINE_CRASH")
    assert "locked.md" in listed["message"] and str(folder) not in listed["message"]


def test_file_made_readable_again_is_converted_again(folder: Path) -> None:
    locked = write(folder / "locked.md", "# 잠근 문서\n")
    locked.chmod(0)
    try:
        client = TestClient(create_review_app(folder), base_url=LOCAL, raise_server_exceptions=False)
        client.post("/api/convert", params={"id": "locked.md"})
    finally:
        locked.chmod(0o644)

    assert listing(client)["locked.md"]["status"] == "new"
    assert convert(client, "locked.md")["status"] == "done"


def test_parsed_outputs_come_from_one_conversion(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)
    convert(client, "a.md")

    def part(name: str) -> Any:
        response = client.get(f"/api/part/{name}", params={"id": "a.md"})
        assert response.status_code == 200
        return response.text if name == "markdown" else response.json()

    markdown = part("markdown")
    assert markdown.startswith('---\nformat: "md"\n') and markdown.endswith("---\n\n# 첫 제목\n\n첫 본문이다.\n")
    chunks = part("chunks")
    assert [(c["section_path"], c["char_count"]) for c in chunks] == [(["첫 제목"], len(chunks[0]["text"]))]
    assert [(e["kind"], e["text"]) for e in part("okf")["elements"]] == [
        ("heading", "첫 제목"),
        ("paragraph", "첫 본문이다."),
    ]
    assert part("canonical")["metadata"]["format"] == "md"


def test_okf_note_marks_formats_outside_docparse_extension_table(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    assert "source_kind_of" in convert(client, "a.md")["okf_note"]


def test_viewer_package_files_are_served_under_the_result_token(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)
    token = convert(client, "a.md")["token"]

    complete = client.get(f"/pkg/{token}/complete.json")
    flow = client.get(f"/pkg/{token}/flow.html")

    assert complete.status_code == 200 and complete.json()["page_count"] == 0
    assert flow.status_code == 200 and flow.headers["content-type"].startswith("text/html")
    assert "첫 본문이다." in flow.text
    assert client.get("/pkg/0000000000000000/complete.json").status_code == 404


def test_ids_outside_the_listing_are_refused(folder: Path) -> None:
    write(folder.parent / "outside.md", "폴더 밖 문서\n")
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    for file_id in ("../outside.md", "notes.xyz", ".hidden.md", str(folder / "a.md")):
        assert client.post("/api/convert", params={"id": file_id}).status_code == 404


def test_link_to_a_file_outside_the_folder_is_not_listed(folder: Path) -> None:
    outside = write(folder.parent / "outside.md", "폴더 밖 문서\n")
    os.symlink(outside, folder / "link-out.md")
    os.symlink(folder / "a.md", folder / "sub" / "link-in.md")
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    files = listing(client)

    assert sorted(files) == ["a.md", "bad.pdf", "sub/b.txt", "sub/link-in.md"]
    assert client.post("/api/convert", params={"id": "link-out.md"}).status_code == 404


def test_every_response_carries_the_strict_csp(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)
    token = convert(client, "a.md")["token"]

    for path in (
        "/",
        "/static/review.js",
        "/static/review.css",
        "/app/index.html",
        "/api/files",
        f"/pkg/{token}/head.json",
    ):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["content-security-policy"] == CSP, path
    assert "default-src 'none'" in CSP and "connect-src 'self'" in CSP


def test_error_responses_also_carry_the_strict_csp(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_scan(self: review.ReviewStore) -> list[str]:
        raise RuntimeError("시험용 고장")

    client = TestClient(create_review_app(folder), base_url=LOCAL, raise_server_exceptions=False)
    answers = {
        "router 404": client.get("/no-such-path"),
        "router 405": client.post("/"),
        "handler 404": client.get("/api/part/markdown", params={"id": "a.md"}),
    }
    monkeypatch.setattr(review.ReviewStore, "scan", broken_scan)
    answers["unhandled 500"] = client.get("/api/files")

    assert {name: answer.status_code for name, answer in answers.items()} == {
        "router 404": 404,
        "router 405": 405,
        "handler 404": 404,
        "unhandled 500": 500,
    }
    for name, answer in answers.items():
        assert answer.headers.get("content-security-policy") == CSP, name
        assert answer.headers.get("x-content-type-options") == "nosniff", name
    assert "RuntimeError" not in answers["unhandled 500"].text


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8010", "127.0.0.1.evil.example", "0.0.0.0:8010", ""])
def test_requests_for_another_host_name_are_refused(folder: Path, host: str) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)
    convert(client, "a.md")

    for path in ("/", "/api/files", "/api/part/markdown?id=a.md"):
        answer = client.get(path, headers={"host": host})
        assert answer.status_code == 400, path
        assert answer.json()["error"] == "BAD_HOST", path
        assert answer.headers["content-security-policy"] == CSP, path


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.1:8010", "localhost:8010", "LOCALHOST:8010"])
def test_loopback_host_names_are_accepted(folder: Path, host: str) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    assert client.get("/api/files", headers={"host": host}).status_code == 200


def test_host_must_carry_the_serving_port_when_it_is_known(folder: Path) -> None:
    client = TestClient(create_review_app(folder, port=8010), base_url=LOCAL)

    answers = {host: client.get("/api/files", headers={"host": host}).status_code for host in
               ("127.0.0.1:8010", "localhost:8010", "127.0.0.1:8011", "127.0.0.1")}  # fmt: skip

    assert answers == {"127.0.0.1:8010": 200, "localhost:8010": 200, "127.0.0.1:8011": 400, "127.0.0.1": 400}


@pytest.mark.parametrize("origin", ["http://evil.example", "http://localhost", "null"])
def test_conversion_from_another_origin_is_refused(folder: Path, origin: str) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    answer = client.post("/api/convert", params={"id": "a.md"}, headers={"origin": origin})

    assert answer.status_code == 403
    assert answer.json()["error"] == "BAD_ORIGIN"
    assert answer.headers["content-security-policy"] == CSP
    assert listing(client)["a.md"]["status"] == "new"


def test_conversion_from_the_same_origin_is_accepted(folder: Path) -> None:
    client = TestClient(create_review_app(folder), base_url=LOCAL)

    answer = client.post("/api/convert", params={"id": "a.md"}, headers={"origin": LOCAL})

    assert (answer.status_code, answer.json()["status"]) == (200, "done")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def listening_addresses(port: int) -> set[str]:
    """/proc/net/tcp·tcp6에서 port를 듣는(LISTEN, 상태 0A) 소켓의 로컬 주소(16진)."""
    found = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in Path(table).read_text().splitlines()[1:]:
            fields = line.split()
            address, local_port = fields[1].rsplit(":", 1)
            if int(local_port, 16) == port and fields[3] == "0A":
                found.add(address)
    return found


def test_review_command_listens_on_loopback_only(folder: Path) -> None:
    port = free_port()
    command = [sys.executable, "-m", "docengine.cli", "review", str(folder), "--port", str(port)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        deadline = time.monotonic() + 30
        while not listening_addresses(port) and time.monotonic() < deadline and process.poll() is None:
            time.sleep(0.1)

        assert listening_addresses(port) == {"0100007F"}, (
            process.stdout.read() if process.stdout and process.poll() is not None else ""
        )
        assert json.loads(urlopen_text(f"http://127.0.0.1:{port}/api/files"))["folder"] == folder.name
        assert host_status(port, "evil.example") == 400
        assert host_status(port, f"127.0.0.1:{port + 1}") == 400
        assert host_status(port, f"localhost:{port}") == 200
    finally:
        process.terminate()
        process.wait(timeout=10)


def host_status(port: int, host: str) -> int:
    import http.client

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("GET", "/api/files", headers={"Host": host})
        return connection.getresponse().status
    finally:
        connection.close()


def urlopen_text(url: str) -> str:
    import urllib.request

    with urllib.request.urlopen(url, timeout=10) as response:
        text: str = response.read().decode("utf-8")
        return text


def test_review_command_has_no_host_option(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from docengine import cli

    with pytest.raises(SystemExit) as stopped:
        cli.main(["review", str(folder), "--host", "0.0.0.0"])

    assert stopped.value.code == 2
    assert "--host" in capsys.readouterr().err
