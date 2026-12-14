import hashlib
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from docengine import cli
from docengine.engines.image import models
from docengine.engines.image.models import OcrModelFile

REPO_ROOT = Path(__file__).resolve().parents[2]
#: 도움말에 적은 받기·해시 대조 실패 종료 코드. 사용법 오류(2)·문서 처리 실패(3)와 다르다
FETCH_FAILED = 1
DETECTION_BYTES = b"detection model bytes"
RECOGNITION_BYTES = b"recognition model bytes" * 1000
#: 경로 → 응답 본문. /truncated는 Content-Length보다 짧게 보내고 연결을 닫는다
BODIES = {"/det.onnx": DETECTION_BYTES, "/rec.onnx": RECOGNITION_BYTES, "/truncated": b"partial"}


class ModelServer:
    def __init__(self) -> None:
        self.requests: list[str] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                server.requests.append(self.path)
                body = BODIES.get(self.path)
                if body is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                announced = len(body) + 1000 if self.path == "/truncated" else len(body)
                self.send_header("Content-Length", str(announced))
                self.end_headers()
                self.wfile.write(body)
                if self.path == "/truncated":
                    self.close_connection = True

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"


@pytest.fixture
def model_server() -> Iterator[ModelServer]:
    server = ModelServer()
    thread = threading.Thread(target=server.httpd.serve_forever, daemon=True)
    thread.start()
    yield server
    server.httpd.shutdown()
    server.httpd.server_close()


def model(name: str, url: str, content: bytes) -> OcrModelFile:
    return OcrModelFile(name, url, hashlib.sha256(content).hexdigest())


def serve_models(monkeypatch: pytest.MonkeyPatch, *files: OcrModelFile) -> None:
    monkeypatch.setattr(models, "OCR_MODELS", files, raising=False)


def both_models(server: ModelServer) -> tuple[OcrModelFile, OcrModelFile]:
    return (
        model("det.onnx", f"{server.url}/det.onnx", DETECTION_BYTES),
        model("rec.onnx", f"{server.url}/rec.onnx", RECOGNITION_BYTES),
    )


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


def fetch(folder: Path, capsys: pytest.CaptureFixture[str]) -> tuple[object, str, str]:
    """명령이 없으면 argparse의 사용법 오류 코드를, 처리하지 않은 파일 오류는 그 예외 이름을 코드 대신 돌려준다."""
    try:
        code: object = cli.main(["fetch-ocr-models", str(folder)])
    except SystemExit as stopped:
        code = stopped.code
    except OSError as error:
        code = f"처리하지 않은 {type(error).__name__}"
    captured = capsys.readouterr()
    return code, captured.out, captured.err


class Denied:
    """chmod로 막고, root·Windows처럼 권한으로 막히지 않는 환경에서는 같은 자리의 열기를 PermissionError로 막는다."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.restore: list[tuple[Path, int]] = []
        self.blocked: list[tuple[Path, str]] = []

    def writes_in(self, folder: Path) -> None:
        self._chmod(folder, 0o555)
        probe = folder / "probe"
        try:
            probe.touch()
        except PermissionError:
            return
        probe.unlink()
        self._block(folder, "write")

    def reading(self, path: Path) -> None:
        self._chmod(path, 0o000)
        try:
            path.read_bytes()
        except PermissionError:
            return
        self._block(path, "read")

    def _chmod(self, path: Path, mode: int) -> None:
        self.restore.append((path, path.stat().st_mode))
        path.chmod(mode)

    def _block(self, path: Path, kind: str) -> None:
        if not self.blocked:
            original_open, original_mkdir = Path.open, Path.mkdir
            blocked = self.blocked

            def guarded_open(self: Path, mode: str = "r", *args: object, **kwargs: object) -> object:
                writing = any(flag in mode for flag in "wax+")
                for where, what in blocked:
                    if (what == "write" and writing and self.parent == where) or (what == "read" and self == where):
                        raise PermissionError(13, "Permission denied", str(self))
                return original_open(self, mode, *args, **kwargs)  # type: ignore[call-overload]

            def guarded_mkdir(self: Path, *args: object, **kwargs: object) -> None:
                if any(what == "write" and self.parent == where for where, what in blocked):
                    raise PermissionError(13, "Permission denied", str(self))
                original_mkdir(self, *args, **kwargs)  # type: ignore[arg-type]

            self.monkeypatch.setattr(Path, "open", guarded_open)
            self.monkeypatch.setattr(Path, "mkdir", guarded_mkdir)
        self.blocked.append((path, kind))


@pytest.fixture
def denied(monkeypatch: pytest.MonkeyPatch) -> Iterator[Denied]:
    access = Denied(monkeypatch)
    yield access
    for path, mode in reversed(access.restore):
        path.chmod(mode)


def assert_file_failure(code: object, err: str, path: Path) -> None:
    assert code == FETCH_FAILED
    assert str(path) in err and "쓸 수 있는지" in err
    assert "HTTPS_PROXY" not in err


def test_fetch_writes_both_models_and_names_the_env_var(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    folder = tmp_path / "ocr"
    code, out, _ = fetch(folder, capsys)
    assert code == 0
    assert (folder / "det.onnx").read_bytes() == DETECTION_BYTES
    assert (folder / "rec.onnx").read_bytes() == RECOGNITION_BYTES
    assert sorted(path.name for path in folder.iterdir()) == ["det.onnx", "rec.onnx"]
    assert f"DOCENGINE_OCR_MODEL_DIR={folder.resolve()}" in out


def test_models_whose_hash_already_matches_are_not_downloaded_again(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    folder = tmp_path / "ocr"
    folder.mkdir()
    (folder / "det.onnx").write_bytes(DETECTION_BYTES)
    (folder / "rec.onnx").write_bytes(b"stale model")
    code, _, _ = fetch(folder, capsys)
    assert code == 0
    assert model_server.requests == ["/rec.onnx"]
    assert (folder / "rec.onnx").read_bytes() == RECOGNITION_BYTES
    assert fetch(folder, capsys)[0] == 0
    assert model_server.requests == ["/rec.onnx"]


def test_hash_mismatch_exits_nonzero_and_leaves_no_file(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong = OcrModelFile("det.onnx", f"{model_server.url}/det.onnx", hashlib.sha256(b"other").hexdigest())
    serve_models(monkeypatch, wrong)
    folder = tmp_path / "ocr"
    code, _, err = fetch(folder, capsys)
    assert code == FETCH_FAILED
    assert list(folder.iterdir()) == []
    assert hashlib.sha256(DETECTION_BYTES).hexdigest() in err and wrong.sha256 in err


def test_transfer_cut_short_exits_nonzero_and_leaves_no_file(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve_models(monkeypatch, model("det.onnx", f"{model_server.url}/truncated", b"partial"))
    folder = tmp_path / "ocr"
    code, _, err = fetch(folder, capsys)
    assert code == FETCH_FAILED
    assert list(folder.iterdir()) == []
    assert "연결이 끊겼다(받은 7 / 1007 바이트" in err and "다시 실행한다" in err


def test_http_error_exits_nonzero_with_the_url_and_what_to_do(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = model("det.onnx", f"{model_server.url}/gone.onnx", b"")
    serve_models(monkeypatch, missing)
    folder = tmp_path / "ocr"
    code, _, err = fetch(folder, capsys)
    assert code == FETCH_FAILED
    assert list(folder.iterdir()) == []
    assert missing.url in err and "404" in err and "HTTPS_PROXY" in err


def test_unreachable_server_exits_nonzero_with_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve_models(monkeypatch, model("det.onnx", f"http://127.0.0.1:{closed_port()}/det.onnx", b""))
    folder = tmp_path / "ocr"
    code, _, err = fetch(folder, capsys)
    assert code == FETCH_FAILED
    assert list(folder.iterdir()) == []
    assert "det.onnx" in err and "다시 실행한다" in err


def test_fixed_models_are_the_pp_ocrv5_files_and_dictionary_the_engine_reads() -> None:
    expected = (models.DETECTION_MODEL, models.RECOGNITION_MODEL, models.RECOGNITION_DICTIONARY)
    assert getattr(models, "OCR_MODELS", None) == expected
    # 허깅페이스 파일 이름은 inference.onnx·inference.yml이고 로컬 이름만 바꿔 저장하므로 확장자만 같다.
    assert all(
        item.url.startswith("https://") and item.url.rsplit(".", 1)[1] == item.name.rsplit(".", 1)[1]
        for item in models.OCR_MODELS
    )


def test_help_says_the_folder_goes_to_docengine_ocr_model_dir(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["fetch-ocr-models", "--help"])
    assert stopped.value.code == 0
    assert "DOCENGINE_OCR_MODEL_DIR" in " ".join(capsys.readouterr().out.split())


#: extras(numpy·onnxruntime·pillow·rea_hwp 등) 없이 명령이 도는지 보려고 import를 막는다
BLOCK_EXTRAS = """
import sys
BLOCKED = {"numpy", "onnxruntime", "PIL", "rea_hwp", "pypdfium2", "markdown_it", "starlette", "uvicorn", "cryptography"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"blocked {name}")
        return None
sys.meta_path.insert(0, Block())
from docengine.cli import main
sys.exit(main(["fetch-ocr-models", "--help"]))
"""


def test_command_runs_without_any_extras_installed() -> None:
    completed = subprocess.run(
        [sys.executable, "-c", BLOCK_EXTRAS], capture_output=True, text=True, check=False, cwd=REPO_ROOT
    )
    assert completed.returncode == 0, completed.stderr
    assert "fetch-ocr-models" in completed.stdout


def test_tools_script_runs_the_same_command() -> None:
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "fetch_ocr_models.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "usage: docengine fetch-ocr-models" in completed.stdout


def test_folder_path_that_is_a_regular_file_exits_with_a_file_error(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    folder = tmp_path / "ocr"
    folder.write_bytes(b"not a folder")
    code, _, err = fetch(folder, capsys)
    assert_file_failure(code, err, folder)
    assert folder.read_bytes() == b"not a folder"
    assert model_server.requests == []


def test_folder_under_a_read_only_parent_exits_with_a_file_error(
    tmp_path: Path,
    model_server: ModelServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    denied: Denied,
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    parent = tmp_path / "locked"
    parent.mkdir()
    denied.writes_in(parent)
    code, _, err = fetch(parent / "ocr", capsys)
    assert_file_failure(code, err, parent / "ocr")
    assert list(parent.iterdir()) == []
    assert model_server.requests == []


def test_directory_in_the_model_file_place_exits_with_a_file_error_and_leaves_no_part(
    tmp_path: Path, model_server: ModelServer, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    folder = tmp_path / "ocr"
    (folder / "det.onnx").mkdir(parents=True)
    code, _, err = fetch(folder, capsys)
    assert_file_failure(code, err, folder / "det.onnx")
    assert sorted(path.name for path in folder.iterdir()) == ["det.onnx"]
    assert list((folder / "det.onnx").iterdir()) == []


def test_read_only_model_folder_exits_with_a_file_error_not_a_network_hint(
    tmp_path: Path,
    model_server: ModelServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    denied: Denied,
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    folder = tmp_path / "ocr"
    folder.mkdir()
    denied.writes_in(folder)
    code, _, err = fetch(folder, capsys)
    assert_file_failure(code, err, folder / "det.onnx.part")
    assert list(folder.iterdir()) == []


def test_unreadable_existing_model_exits_with_a_file_error(
    tmp_path: Path,
    model_server: ModelServer,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    denied: Denied,
) -> None:
    serve_models(monkeypatch, *both_models(model_server))
    folder = tmp_path / "ocr"
    folder.mkdir()
    existing = folder / "det.onnx"
    existing.write_bytes(DETECTION_BYTES)
    denied.reading(existing)
    code, _, err = fetch(folder, capsys)
    assert_file_failure(code, err, existing)
    assert model_server.requests == []
