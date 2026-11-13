"""REQ-API-020·021: 하위 명령 10개와 종료 코드(성공 0, 사용법 오류 2, 처리 실패 3), 실패 시 표준 오류 JSON 한 줄."""

import io
import json
import tarfile
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine import cli

CORPUS = corpus_root()
TEXT = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
COMMANDS = ["parse", "md", "chunks", "render", "package", "locate", "find", "breakage-report", "bench", "serve"]


def test_req_api_020_ten_subcommands() -> None:
    assert sorted(cli.SUBCOMMANDS) == sorted(COMMANDS)


def parsed(tmp_path: Path) -> Path:
    out = tmp_path / "a.json"
    assert cli.main(["parse", str(TEXT), "-o", str(out)]) == 0
    return out


@pytest.mark.corpus
def test_req_api_020_parse_render_find_locate_package(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    canonical = parsed(tmp_path)
    assert json.loads(canonical.read_text(encoding="utf-8"))["metadata"]["format"] == "hwp5"
    svg = tmp_path / "p1.svg"
    assert cli.main(["render", str(canonical), "--page", "1", "--format", "svg", "-o", str(svg)]) == 0
    assert svg.read_text(encoding="utf-8").startswith("<svg")
    capsys.readouterr()
    assert cli.main(["find", str(canonical), "연금"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found and all(len(item) == 3 for item in found)
    assert cli.main(["locate", str(canonical), "--element", found[0][0]]) == 0
    assert json.loads(capsys.readouterr().out)
    package = tmp_path / "a.tar"
    assert cli.main(["package", str(TEXT), "-o", str(package)]) == 0
    with tarfile.open(package) as archive:
        names = archive.getnames()
    assert names[0] == "head.json" and names[-1] == "complete.json"


@pytest.mark.corpus
def test_req_api_020_breakage_report_counts_signals_without_document_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "canon"
    folder.mkdir()
    canonical = parsed(tmp_path)
    (folder / "a.json").write_bytes(canonical.read_bytes())
    capsys.readouterr()
    assert cli.main(["breakage-report", str(folder)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["documents"] == 1 and report["formats"] == {"hwp5": 1}
    assert set(report["signals"]) >= {"text_loss", "overlap", "overflow", "missing_image", "failed"}
    assert "연금" not in json.dumps(report, ensure_ascii=False)


def test_req_api_021_usage_error_exits_2() -> None:
    with pytest.raises(SystemExit) as info:
        cli.main(["render"])
    assert info.value.code == 2


@pytest.mark.corpus
def test_req_api_021_processing_failure_exits_3_with_json_on_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "x.bin"
    broken.write_bytes(b"\x00\x01not a document")
    assert cli.main(["parse", str(broken), "-o", str(tmp_path / "x.json")]) == 3
    line = capsys.readouterr().err.strip().splitlines()[-1]
    assert json.loads(line) == {"code": "UNSUPPORTED_FORMAT", "message": json.loads(line)["message"]}
    assert cli.main(["render", str(TEXT), "--page", "1", "--format", "png"]) == 3
    assert json.loads(capsys.readouterr().err.strip().splitlines()[-1])["code"] == "MISSING_COMPONENT"


def test_req_api_020_serve_builds_the_server_app(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[tuple[str, int]] = []

    def fake_run(app: object, host: str, port: int) -> None:
        started.append((host, port))

    import uvicorn

    monkeypatch.setattr(uvicorn, "run", fake_run)
    assert cli.main(["serve", "--host", "127.0.0.1", "--port", "8123"]) == 0
    assert started == [("127.0.0.1", 8123)]


@pytest.mark.corpus
def test_req_api_020_package_with_key_is_encrypted(tmp_path: Path) -> None:
    package = tmp_path / "e.tar"
    assert cli.main(["package", str(TEXT), "-o", str(package), "--key", bytes(range(32)).hex()]) == 0
    with tarfile.open(package) as archive:
        head = archive.extractfile("head.json").read()  # type: ignore[union-attr]
    # 암호문은 UTF-8도 JSON도 아니다(UnicodeDecodeError·JSONDecodeError 모두 ValueError).
    with pytest.raises(ValueError):
        json.loads(io.BytesIO(head).read())


def test_req_api_020_bench_engine_choices_match_scoring_adapters() -> None:
    from docengine.bench import pipeline

    assert set(cli.BENCH_ENGINES) == set(pipeline.ADAPTERS)
