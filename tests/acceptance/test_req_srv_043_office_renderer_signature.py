"""REQ-SRV-043: 문서별 view_signature 접미사, /v1/health 조판기 필드, DOCENGINE_OFFICE_RENDERER=none(C4-1~C4-3, A7-1·A7-2)."""

from __future__ import annotations

import inspect
import io
import json
import os
import shlex
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient
from test_req_eng_002_signature import build_cfb

from docengine import cli
from docengine.bench.perf import _multipart
from docengine.model import types as model_types
from docengine.model import versions
from docengine.package import read_package
from docengine.server import ServerConfig, create_app
from docengine.server.readiness import _minimal_docx, _minimal_hwp5, _minimal_hwpx, _minimal_pdf

REAL_LO_COMMAND = os.environ.get("DOCENGINE_TEST_LO_COMMAND")


def _pdf_with_lo_producer(version_text: str = "26.2.6.3") -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length 32 >>\nstream\nBT /F1 12 Tf 72 720 Td (ok) Tj ET\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Producer (LibreOffice {version_text}) >>".encode("ascii"),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += str(number).encode("ascii") + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objects) + 1).encode("ascii") + b"\n0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        b"trailer\n<< /Size "
        + str(len(objects) + 1).encode("ascii")
        + b" /Root 1 0 R /Info 6 0 R >>\nstartxref\n"
        + str(xref).encode("ascii")
        + b"\n%%EOF\n"
    )
    return bytes(out)


def _pdf_partial_failure_after_first_page(version_text: str = "26.2.6.3") -> bytes:
    """1쪽은 정상 변환해 내보내고 2쪽 적재에서 PDFium 오류를 내는 2쪽 PDF(pages.py 부분 실패 분기용)."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 99 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length 32 >>\nstream\nBT /F1 12 Tf 72 720 Td (ok) Tj ET\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Producer (LibreOffice {version_text}) >>".encode("ascii"),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += str(number).encode("ascii") + b" 0 obj\n" + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 " + str(len(objects) + 1).encode("ascii") + b"\n0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        b"trailer\n<< /Size "
        + str(len(objects) + 1).encode("ascii")
        + b" /Root 1 0 R /Info 6 0 R >>\nstartxref\n"
        + str(xref).encode("ascii")
        + b"\n%%EOF\n"
    )
    return bytes(out)


def _minimal_xlsx(*, with_print_area: bool) -> bytes:
    defined = (
        '<definedNames><definedName name="_xlnm.Print_Area" localSheetId="0">Sheet1!$A$1:$B$2</definedName></definedNames>'
        if with_print_area
        else ""
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
            f"{defined}</workbook>",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>',
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>ok</t></is></c>'
            '<c r="B1"><v>42</v></c></row></sheetData></worksheet>',
        )
    return buf.getvalue()


def _minimal_doc() -> bytes:
    return build_cfb({"WordDocument": b"\xec\xa5" + b"\0" * 30, "1Table": b"\0" * 8})


def _make_fake_soffice(
    folder: Path,
    *,
    version_text: str = "26.2.6.3",
    pdf_bytes: bytes | None = None,
    fail_convert: bool = False,
    convert_delay: float = 0.0,
) -> tuple[str, Path]:
    pdf_path = folder / "out.pdf"
    pdf_path.write_bytes(pdf_bytes if pdf_bytes is not None else _pdf_with_lo_producer(version_text))
    log_path = folder / "lo_calls.jsonl"
    script_path = folder / "fake_soffice.py"
    script_path.write_text(
        "import json, pathlib, sys, time\n"
        f"log_path = pathlib.Path({str(log_path)!r})\n"
        f"pdf_bytes = pathlib.Path({str(pdf_path)!r}).read_bytes()\n"
        f"fail_convert = {fail_convert!r}\n"
        f"convert_delay = {convert_delay!r}\n"
        "args = sys.argv[1:]\n"
        "with log_path.open('a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(args) + '\\n')\n"
        "if '--version' in args:\n"
        f"    print('LibreOffice {version_text} 8221e31b3ac356a1623c672912a3d2b492f7e3d1')\n"
        "    raise SystemExit(0)\n"
        "if '--outdir' in args:\n"
        "    if convert_delay > 0:\n"
        "        time.sleep(convert_delay)\n"
        "    if fail_convert:\n"
        "        print('simulated soffice conversion failure', file=sys.stderr)\n"
        "        raise SystemExit(1)\n"
        "    outdir = pathlib.Path(args[args.index('--outdir') + 1])\n"
        "    outdir.mkdir(parents=True, exist_ok=True)\n"
        "    target = args[args.index('--convert-to') + 1].partition(':')[0]\n"
        "    (outdir / f'input.{target}').write_bytes(pdf_bytes)\n"
        "    raise SystemExit(0)\n"
        "raise SystemExit(1)\n",
        encoding="utf-8",
    )
    command = shlex.join([sys.executable, str(script_path)])
    return command, log_path


def _read_calls(log_path: Path) -> list[list[str]]:
    if not log_path.is_file():
        return []
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _tar_entries(raw: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        entries: dict[str, bytes] = {}
        for member in archive.getmembers():
            extracted = archive.extractfile(member)
            assert extracted is not None
            entries[member.name] = extracted.read()
        return entries


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _http_get_json(url: str, timeout: float = 15.0) -> tuple[int, dict[str, Any]]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


def _http_post_multipart(
    url: str,
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes]],
    timeout: float = 120.0,
) -> tuple[int, bytes]:
    body, content_type = _multipart(fields, files)
    req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def _read_server_json_logs(log_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not log_path.is_file():
        return records
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            records.append(parsed)
    return records


@contextmanager
def _live_uvicorn_server(
    env_overrides: dict[str, str | None],
    *,
    retention_seconds: float = 0.0,
    stderr_log: Path | None = None,
) -> Any:
    port = _free_port()
    env = os.environ.copy()
    for key, value in env_overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    code = (
        "import uvicorn\n"
        "from docengine.server import ServerConfig, create_app\n"
        f"config = ServerConfig(max_active=2, ready_interval_seconds=0.0, retention_seconds={retention_seconds!r})\n"
        f"uvicorn.run(create_app(config), host='127.0.0.1', port={port}, log_level='warning')\n"
    )
    log_handle = stderr_log.open("wb") if stderr_log is not None else None
    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        env=env,
        stdout=subprocess.PIPE,
        stderr=log_handle if log_handle is not None else subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 30.0
    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                if stderr_log is not None:
                    stderr = stderr_log.read_text(encoding="utf-8", errors="replace")
                else:
                    stderr = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
                raise AssertionError(f"서버가 기동 중 종료됐다(code={proc.returncode}): {stderr}")
            try:
                status, _ = _http_get_json(f"{base}/v1/health", timeout=2.0)
                if status == 200:
                    break
            except (urllib.error.URLError, OSError):
                time.sleep(0.05)
        else:
            raise AssertionError("서버가 제한 시간 안에 /v1/health에 응답하지 않았다")
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
        if log_handle is not None:
            log_handle.close()


def _wait_ready_checked(base: str, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, body = _http_get_json(f"{base}/v1/ready", timeout=5.0)
        if body.get("checked_at") is not None:
            return body
        time.sleep(0.05)
    raise AssertionError("/v1/ready 점검이 제한 시간 안에 끝나지 않았다")


def _submit_and_fetch_job(
    base: str,
    filename: str,
    data: bytes,
    outputs: str = "package",
    timeout: float = 120.0,
) -> tuple[int, bytes]:
    status, body = _http_post_multipart(f"{base}/v1/jobs", {"outputs": outputs}, {"file": (filename, data)})
    assert status == 202, body
    created = json.loads(body)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st, snap = _http_get_json(f"{base}{created['status_url']}", timeout=5.0)
        assert st == 200
        if snap["status"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(0.05)
    else:
        raise AssertionError("작업이 제한 시간 안에 끝나지 않았다")
    try:
        with urllib.request.urlopen(f"{base}{created['result_url']}", timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def test_req_srv_043_c4_1_view_signature_optional_arguments_and_suffix_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    params = set(inspect.signature(versions.view_signature).parameters)
    assert {"has_flow", "libreoffice_version"} <= params, f"view_signature 선택 인자가 없다: {params}"
    assert versions.view_signature() == "pm1:vo1"
    assert versions.view_signature(has_flow=False, libreoffice_version=None) == "pm1:vo1"
    assert versions.view_signature(has_flow=True) == "pm1:vo1:fl2"
    assert versions.view_signature(has_flow=False, libreoffice_version="26.2.6.3") == "pm1:vo1:lo26.2"
    assert versions.view_signature(has_flow=True, libreoffice_version="26.2.6.3") == "pm1:vo1:fl2:lo26.2"
    assert versions.view_signature(has_flow=True, libreoffice_version="unknown") == "pm1:vo1:fl2"

    monkeypatch.setattr(model_types, "FLOW_VIEW_VERSION", 3)
    assert versions.view_signature() == "pm1:vo1"
    assert versions.view_signature(has_flow=True) == "pm1:vo1:fl3"
    assert versions.view_signature(has_flow=True, libreoffice_version="26.2.6.3") == "pm1:vo1:fl3:lo26.2"


def test_req_srv_043_c4_2_health_reports_renderer_version_once_at_startup_and_null_when_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    lo_cmd, log_path = _make_fake_soffice(tmp_path, version_text="26.2.6.3")
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", lo_cmd)
    monkeypatch.delenv("DOCENGINE_OFFICE_RENDERER", raising=False)

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        first = client.get("/v1/health").json()
        second = client.get("/v1/health").json()
        third = client.get("/v1/health").json()
    assert first == second == third
    assert first.get("view_signature") == "pm1:vo1"
    assert first.get("office_renderer") == "libreoffice"
    assert first.get("libreoffice_version") == "26.2.6.3"
    assert type(first.get("flow_view_version")) is int
    assert first.get("flow_view_version") == 2

    version_calls = [args for args in _read_calls(log_path) if "--version" in args]
    assert len(version_calls) == 1, f"LibreOffice --version은 서버 시작 시 1회만 불러야 한다: {version_calls}"

    # 실행 파일이 없으면 office_renderer="none", libreoffice_version=None
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", str(tmp_path / "does-not-exist-soffice"))
    missing_health = (
        TestClient(create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))).get("/v1/health").json()
    )
    assert missing_health.get("office_renderer") == "none"
    assert "libreoffice_version" in missing_health and missing_health["libreoffice_version"] is None
    assert missing_health.get("flow_view_version") == 2


def test_req_srv_043_c4_3_a7_1_office_renderer_none_never_calls_libreoffice_and_degrades_office_docs(
    tmp_path: Path,
) -> None:
    lo_cmd, log_path = _make_fake_soffice(tmp_path, version_text="26.2.6.3")
    with _live_uvicorn_server({"DOCENGINE_SOFFICE_COMMAND": lo_cmd, "DOCENGINE_OFFICE_RENDERER": "none"}) as base:
        ready = _wait_ready_checked(base)
        assert ready["formats"]["docx"]["ok"] is True

        st, health = _http_get_json(f"{base}/v1/health")
        assert st == 200
        assert health.get("office_renderer") == "none"
        assert "libreoffice_version" in health and health["libreoffice_version"] is None
        assert health.get("flow_view_version") == 2
        assert health.get("view_signature") == "pm1:vo1"

        # docx: RENDER_DEGRADED + 흐름 보기 + view_signature pm1:vo1:fl2
        st_docx, raw_docx = _http_post_multipart(
            f"{base}/v1/convert", {"outputs": "package"}, {"file": ("a.docx", _minimal_docx())}
        )
        assert st_docx == 200
        docx_files = dict(read_package(raw_docx))
        assert "flow.html" in docx_files and "pages/0001.svg" not in docx_files
        assert json.loads(docx_files["head.json"]).get("view_signature") == "pm1:vo1:fl2"
        docx_warnings = {w["code"] for w in json.loads(docx_files["canonical.json"]).get("warnings", [])}
        assert "RENDER_DEGRADED" in docx_warnings

        # 인쇄 영역이 있는 xlsx도 조판기가 꺼져 있으면 RENDER_DEGRADED 흐름 보기로 끝난다
        st_xlsx, raw_xlsx = _http_post_multipart(
            f"{base}/v1/convert",
            {"outputs": "package"},
            {"file": ("a.xlsx", _minimal_xlsx(with_print_area=True))},
        )
        assert st_xlsx == 200
        xlsx_files = dict(read_package(raw_xlsx))
        assert "flow.html" in xlsx_files and "pages/0001.svg" not in xlsx_files
        assert json.loads(xlsx_files["head.json"]).get("view_signature") == "pm1:vo1:fl2"
        xlsx_warnings = {w["code"] for w in json.loads(xlsx_files["canonical.json"]).get("warnings", [])}
        assert "RENDER_DEGRADED" in xlsx_warnings

        # doc는 MISSING_COMPONENT(501)로 끝난다
        st_doc, raw_doc = _http_post_multipart(
            f"{base}/v1/convert", {"outputs": "package"}, {"file": ("a.doc", _minimal_doc())}
        )
        assert st_doc == 501
        assert json.loads(raw_doc).get("error") == "MISSING_COMPONENT"

    assert _read_calls(log_path) == [], (
        f"DOCENGINE_OFFICE_RENDERER=none인데 LibreOffice를 불렀다: {_read_calls(log_path)}"
    )


def test_req_srv_043_c4_3_invalid_office_renderer_refuses_server_startup(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for bad in ("off", "disabled", "pdf", "invalid"):
        monkeypatch.setenv("DOCENGINE_OFFICE_RENDERER", bad)
        with pytest.raises(ValueError):
            ServerConfig.from_cli_and_env()
        with pytest.raises(ValueError):
            create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
        code = cli.main(["serve"])
        assert code == 2, f"잘못된 DOCENGINE_OFFICE_RENDERER={bad!r}에서 종료 코드가 2여야 한다: {code}"
        assert capsys.readouterr().err.strip()

    env = os.environ.copy()
    env["DOCENGINE_OFFICE_RENDERER"] = "bogus"
    completed = subprocess.run(
        [sys.executable, "-m", "docengine.cli", "serve", "--port", str(_free_port())],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert completed.returncode == 2, (
        f"서브프로세스 docengine serve가 종료 코드 2로 거부해야 한다: {completed.returncode}"
    )
    assert completed.stderr.strip()


def test_req_srv_043_c4_1_a7_2_live_servers_match_all_five_contract_examples_across_paths(
    tmp_path: Path,
) -> None:
    if REAL_LO_COMMAND:
        lo_cmd = REAL_LO_COMMAND
        expected_lo_short = "26.2"
    else:
        lo_cmd, _ = _make_fake_soffice(tmp_path, version_text="26.2.6.3")
        expected_lo_short = "26.2"

    hwp_bytes = _minimal_hwp5()
    pdf_bytes = _minimal_pdf()
    docx_bytes = _minimal_docx()
    xlsx_printed_bytes = _minimal_xlsx(with_print_area=True)
    xlsx_flow_bytes = _minimal_xlsx(with_print_area=False)
    hwpx_bytes = _minimal_hwpx()
    md_bytes = b"# Title\n\nParagraph.\n"

    # 서버 A: LibreOffice 켜짐(retention_seconds=60으로 보관 경로도 함께 확인)
    with _live_uvicorn_server(
        {"DOCENGINE_SOFFICE_COMMAND": lo_cmd, "DOCENGINE_OFFICE_RENDERER": "libreoffice"},
        retention_seconds=60.0,
    ) as base_lo:
        st_h, health_lo = _http_get_json(f"{base_lo}/v1/health")
        assert st_h == 200
        assert health_lo.get("view_signature") == "pm1:vo1"
        assert health_lo.get("office_renderer") == "libreoffice"
        assert isinstance(health_lo.get("libreoffice_version"), str)
        assert health_lo["libreoffice_version"].startswith(f"{expected_lo_short}.")
        assert health_lo.get("flow_view_version") == 2

        # 1) hwp5·pdf: pm1:vo1 및 0.0.4 인수 조건(health 서명 = head.json 서명) 성립
        for fname, payload in (("sample.hwp", hwp_bytes), ("sample.pdf", pdf_bytes)):
            st, raw = _http_post_multipart(f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": (fname, payload)})
            assert st == 200
            files = dict(read_package(raw))
            head = json.loads(files["head.json"])
            assert head.get("view_signature") == "pm1:vo1" == health_lo["view_signature"]
            assert head.get("parse_signature") == health_lo["parse_signature"]
            assert "flow.html" not in files and "pages/0001.svg" in files

        # 2) LibreOffice docx: pm1:vo1:lo26.2 (스트리밍·보관·작업 API 바이트 일치)
        st_d1, raw_d1 = _http_post_multipart(
            f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": ("doc.docx", docx_bytes)}
        )
        st_d2, raw_d2 = _http_post_multipart(
            f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": ("doc.docx", docx_bytes)}
        )
        st_dj, raw_dj = _submit_and_fetch_job(base_lo, "doc.docx", docx_bytes)
        assert (st_d1, st_d2, st_dj) == (200, 200, 200)
        assert raw_d1 == raw_d2 == raw_dj
        docx_files = dict(read_package(raw_d1))
        assert "pages/0001.svg" in docx_files and "flow.html" not in docx_files
        assert json.loads(docx_files["head.json"]).get("view_signature") == f"pm1:vo1:lo{expected_lo_short}"

        # 3) LibreOffice xlsx(인쇄 영역 있음): pm1:vo1:fl2:lo26.2 (스트리밍·보관·작업 API 바이트 일치)
        st_x1, raw_x1 = _http_post_multipart(
            f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": ("sheet.xlsx", xlsx_printed_bytes)}
        )
        st_x2, raw_x2 = _http_post_multipart(
            f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": ("sheet.xlsx", xlsx_printed_bytes)}
        )
        st_xj, raw_xj = _submit_and_fetch_job(base_lo, "sheet.xlsx", xlsx_printed_bytes)
        assert (st_x1, st_x2, st_xj) == (200, 200, 200)
        assert raw_x1 == raw_x2 == raw_xj
        xlsx_files = dict(read_package(raw_x1))
        assert "pages/0001.svg" in xlsx_files and "flow.html" in xlsx_files and "flow.css" in xlsx_files
        assert json.loads(xlsx_files["head.json"]).get("view_signature") == f"pm1:vo1:fl2:lo{expected_lo_short}"

        # 인쇄 영역 없는 xlsx는 LibreOffice가 켜져 있어도 조판하지 않으므로 pm1:vo1:fl2
        st_xf, raw_xf = _http_post_multipart(
            f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": ("flow.xlsx", xlsx_flow_bytes)}
        )
        assert st_xf == 200
        xf_files = dict(read_package(raw_xf))
        assert "pages/0001.svg" not in xf_files and "flow.html" in xf_files
        assert json.loads(xf_files["head.json"]).get("view_signature") == "pm1:vo1:fl2"

        # 4) 쪽 정의가 없는 극소 hwpx는 조판하지 못해 흐름 보기로 끝난다: pm1:vo1:fl2
        #    (쪽 정의가 있는 hwpx의 pm1:vo1은 test_req_eng_013_hwpx_pages가 본다)
        for fname, payload in (("sample.hwpx", hwpx_bytes),):
            st, raw = _http_post_multipart(f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": (fname, payload)})
            assert st == 200
            files = dict(read_package(raw))
            assert "flow.html" in files and "pages/0001.svg" not in files
            assert json.loads(files["head.json"]).get("view_signature") == "pm1:vo1:fl2"

        # 5) md는 LibreOffice로 쪽을 내므로 docx처럼 pm1:vo1:lo26.2
        st_m, raw_m = _http_post_multipart(
            f"{base_lo}/v1/convert", {"outputs": "package"}, {"file": ("sample.md", md_bytes)}
        )
        assert st_m == 200
        md_files = dict(read_package(raw_m))
        assert "pages/0001.svg" in md_files and "flow.html" not in md_files
        assert json.loads(md_files["head.json"]).get("view_signature") == f"pm1:vo1:lo{expected_lo_short}"

    # 서버 A-2: InFlight 동시 공유 경로(retention_seconds=0)에서 실제 공유(shared=True, soffice 1회)와 서명·바이트 일치
    inflight_dir = tmp_path / "inflight_lo"
    inflight_dir.mkdir()
    lo_cmd_shared, shared_lo_calls = _make_fake_soffice(inflight_dir, version_text="26.2.6.3", convert_delay=0.6)
    inflight_stderr = tmp_path / "inflight_server.log"
    with _live_uvicorn_server(
        {"DOCENGINE_SOFFICE_COMMAND": lo_cmd_shared, "DOCENGINE_OFFICE_RENDERER": "libreoffice"},
        retention_seconds=0.0,
        stderr_log=inflight_stderr,
    ) as base_shared:
        _wait_ready_checked(base_shared)
        calls_before = len([c for c in _read_calls(shared_lo_calls) if "--convert-to" in c])
        results: list[tuple[int, bytes]] = []
        barrier = threading.Barrier(2)

        def _fetch() -> None:
            barrier.wait(timeout=10.0)
            results.append(
                _http_post_multipart(
                    f"{base_shared}/v1/convert", {"outputs": "package"}, {"file": ("shared.xlsx", xlsx_printed_bytes)}
                )
            )

        t1 = threading.Thread(target=_fetch)
        t2 = threading.Thread(target=_fetch)
        t1.start()
        t2.start()
        t1.join(timeout=120.0)
        t2.join(timeout=120.0)
        assert len(results) == 2 and results[0][0] == 200 and results[1][0] == 200
        assert results[0][1] == results[1][1]
        assert json.loads(_tar_entries(results[0][1])["head.json"]).get("view_signature") == (
            f"pm1:vo1:fl2:lo{expected_lo_short}"
        )
        convert_calls_after = len([c for c in _read_calls(shared_lo_calls) if "--convert-to" in c])
        assert convert_calls_after - calls_before == 1, (
            f"InFlight 동시 요청 2건이 조판기를 1회만 호출해야 한다: {convert_calls_after - calls_before}"
        )

    convert_logs = [
        rec
        for rec in _read_server_json_logs(inflight_stderr)
        if rec.get("method") == "POST" and rec.get("path") == "/v1/convert"
    ]
    assert len(convert_logs) == 2, f"InFlight 변환 로그가 2건이어야 한다: {convert_logs}"
    assert sorted(bool(rec.get("shared")) for rec in convert_logs) == [False, True], (
        f"InFlight 동시 요청 중 1건은 shared=True여야 한다: {convert_logs}"
    )

    # 서버 B: DOCENGINE_OFFICE_RENDERER=none -> 조판기 꺼진 docx pm1:vo1:fl2, hwp5는 여전히 pm1:vo1
    with _live_uvicorn_server(
        {"DOCENGINE_SOFFICE_COMMAND": lo_cmd, "DOCENGINE_OFFICE_RENDERER": "none"},
        retention_seconds=0.0,
    ) as base_none:
        st_hn, health_none = _http_get_json(f"{base_none}/v1/health")
        assert st_hn == 200
        assert health_none.get("office_renderer") == "none"
        assert health_none.get("libreoffice_version") is None

        # 5) 조판기 꺼진 docx: pm1:vo1:fl2 (/v1/convert 및 /v1/jobs 일치)
        st_dn, raw_dn = _http_post_multipart(
            f"{base_none}/v1/convert", {"outputs": "package"}, {"file": ("doc.docx", docx_bytes)}
        )
        st_dnj, raw_dnj = _submit_and_fetch_job(base_none, "doc.docx", docx_bytes)
        assert (st_dn, st_dnj) == (200, 200)
        assert raw_dn == raw_dnj
        dn_files = dict(read_package(raw_dn))
        assert "flow.html" in dn_files and "pages/0001.svg" not in dn_files
        assert json.loads(dn_files["head.json"]).get("view_signature") == "pm1:vo1:fl2"
        assert "RENDER_DEGRADED" in {w["code"] for w in json.loads(dn_files["canonical.json"]).get("warnings", [])}

        # hwp5는 여전히 pm1:vo1이고 health와 일치
        st_hwp, raw_hwp = _http_post_multipart(
            f"{base_none}/v1/convert", {"outputs": "package"}, {"file": ("sample.hwp", hwp_bytes)}
        )
        assert st_hwp == 200
        hwp_head = json.loads(dict(read_package(raw_hwp))["head.json"])
        assert hwp_head.get("view_signature") == "pm1:vo1" == health_none["view_signature"]
        assert hwp_head.get("parse_signature") == health_none["parse_signature"]


def test_req_srv_043_c4_1_libreoffice_partial_and_total_render_failure_signatures(tmp_path: Path) -> None:
    docx_bytes = _minimal_docx()
    xlsx_printed_bytes = _minimal_xlsx(with_print_area=True)

    # 1) 부분 실패: 1쪽을 내보낸 뒤 2쪽에서 PDF 변환이 실패하면 정본 engine_log에 layout_backend를 남겨 스트리밍·보관·작업 경로 서명이 모두 일치한다.
    partial_dir = tmp_path / "partial_lo"
    partial_dir.mkdir()
    partial_cmd, _ = _make_fake_soffice(
        partial_dir,
        version_text="26.2.6.3",
        pdf_bytes=_pdf_partial_failure_after_first_page("26.2.6.3"),
    )
    partial_log = tmp_path / "partial_server.log"
    with _live_uvicorn_server(
        {"DOCENGINE_SOFFICE_COMMAND": partial_cmd, "DOCENGINE_OFFICE_RENDERER": "libreoffice"},
        retention_seconds=60.0,
        stderr_log=partial_log,
    ) as base_partial:
        for fname, payload, expect_flow, expect_sig in (
            ("partial.docx", docx_bytes, False, "pm1:vo1:lo26.2"),
            ("partial.xlsx", xlsx_printed_bytes, True, "pm1:vo1:fl2:lo26.2"),
        ):
            st1, raw1 = _http_post_multipart(
                f"{base_partial}/v1/convert", {"outputs": "package"}, {"file": (fname, payload)}
            )
            st2, raw2 = _http_post_multipart(
                f"{base_partial}/v1/convert", {"outputs": "package"}, {"file": (fname, payload)}
            )
            stj, rawj = _submit_and_fetch_job(base_partial, fname, payload)
            assert (st1, st2, stj) == (200, 200, 200)
            files = dict(read_package(raw1))
            files2 = dict(read_package(raw2))
            filesj = dict(read_package(rawj))
            sig1 = json.loads(files["head.json"]).get("view_signature")
            sig2 = json.loads(files2["head.json"]).get("view_signature")
            sigj = json.loads(filesj["head.json"]).get("view_signature")
            assert sig1 == sig2 == sigj == expect_sig, (
                f"부분 실패 스트리밍·보관·작업 서명이 일치해야 한다: stream={sig1!r}, retained={sig2!r}, job={sigj!r}"
            )
            assert raw1 == raw2 == rawj

            assert "pages/0001.svg" in files and "pages/0002.svg" not in files
            assert ("flow.html" in files) is expect_flow

            canonical = json.loads(files["canonical.json"])
            warnings = {w["code"] for w in canonical.get("warnings", [])}
            assert "RENDER_DEGRADED" in warnings
            layout_engines = [
                e for e in canonical.get("engine_log", {}).get("engines", []) if e.get("role") == "layout_backend"
            ]
            assert layout_engines == [{"role": "layout_backend", "name": "libreoffice", "version": "26.2.6.3"}], (
                f"부분 실패 정본 engine_log에 layout_backend 항목이 있어야 한다: {canonical.get('engine_log')}"
            )

    partial_convert_logs = [
        rec
        for rec in _read_server_json_logs(partial_log)
        if rec.get("method") == "POST" and rec.get("path") == "/v1/convert"
    ]
    assert len(partial_convert_logs) == 4
    assert [bool(rec.get("shared")) for rec in partial_convert_logs] == [False, True, False, True]

    # 2) 전체 조판 실패: LibreOffice가 설치돼 있어도 조판이 0쪽 실패하면 :lo 없이 pm1:vo1:fl2로 스트리밍·보관이 일치한다.
    fail_dir = tmp_path / "fail_lo"
    fail_dir.mkdir()
    fail_cmd, _ = _make_fake_soffice(fail_dir, version_text="26.2.6.3", fail_convert=True)
    fail_log = tmp_path / "fail_server.log"
    with _live_uvicorn_server(
        {"DOCENGINE_SOFFICE_COMMAND": fail_cmd, "DOCENGINE_OFFICE_RENDERER": "libreoffice"},
        retention_seconds=60.0,
        stderr_log=fail_log,
    ) as base_fail:
        st_h, health_fail = _http_get_json(f"{base_fail}/v1/health")
        assert st_h == 200
        assert health_fail.get("office_renderer") == "libreoffice"
        assert health_fail.get("libreoffice_version") == "26.2.6.3"

        for fname, payload in (("fail.docx", docx_bytes), ("fail.xlsx", xlsx_printed_bytes)):
            st1, raw1 = _http_post_multipart(
                f"{base_fail}/v1/convert", {"outputs": "package"}, {"file": (fname, payload)}
            )
            st2, raw2 = _http_post_multipart(
                f"{base_fail}/v1/convert", {"outputs": "package"}, {"file": (fname, payload)}
            )
            assert (st1, st2) == (200, 200)
            assert raw1 == raw2
            files = dict(read_package(raw1))
            assert "flow.html" in files and "flow.css" in files and "pages/0001.svg" not in files
            assert json.loads(files["head.json"]).get("view_signature") == "pm1:vo1:fl2"
            canonical = json.loads(files["canonical.json"])
            assert "RENDER_DEGRADED" in {w["code"] for w in canonical.get("warnings", [])}
            assert not any(
                e.get("role") == "layout_backend" for e in canonical.get("engine_log", {}).get("engines", [])
            )

    fail_convert_logs = [
        rec
        for rec in _read_server_json_logs(fail_log)
        if rec.get("method") == "POST" and rec.get("path") == "/v1/convert"
    ]
    assert len(fail_convert_logs) == 4
    assert [bool(rec.get("shared")) for rec in fail_convert_logs] == [False, True, False, True]
