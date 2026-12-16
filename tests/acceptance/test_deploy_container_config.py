from __future__ import annotations

import http.server
import os
import re
import socket
import subprocess
import sys
import threading
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_DIR = REPO_ROOT / "deploy"
DOCKERFILE = DEPLOY_DIR / "Dockerfile"
ENTRYPOINT = DEPLOY_DIR / "entrypoint.sh"
HEALTHCHECK = DEPLOY_DIR / "healthcheck.py"

sys.path.insert(0, str(REPO_ROOT / "tools"))
import build_offline_bundle as bundle


def test_dockerfile_enforces_offline_build_and_container_hardening_defaults() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "ARG BASE_IMAGE=python:3.12-slim" in text
    assert not text.lstrip().startswith("# syntax="), "원격 BuildKit 프론트엔드를 당겨 오면 --network none에서 실패한다"
    assert "apt-get update" not in text
    assert "https://" not in text and "http://" not in text
    assert "curl " not in text and "wget " not in text
    assert "ARG INCLUDE_LIBREOFFICE=1" in text
    assert "ARG INCLUDE_OCR_MODELS=1" in text
    assert f"ARG LIBREOFFICE_SHA256={bundle.LIBREOFFICE_SHA256}" in text
    assert "--no-index" in text and "--require-hashes" in text
    assert 'ENTRYPOINT ["/usr/bin/tini", "-e", "143", "--", "/usr/local/bin/docengine-entrypoint"]' in text
    assert "STOPSIGNAL SIGTERM" in text
    assert "USER 10001:10001" in text
    assert "HEALTHCHECK" in text and "/usr/local/bin/docengine-healthcheck" in text
    assert "HOME=/tmp" in text and "TMPDIR=/tmp" in text and "PYTHONDONTWRITEBYTECODE=1" in text


def test_dockerfile_purges_perl_base_after_every_package_install_and_before_switching_user() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    purge = text.find("dpkg --purge --force-remove-essential --force-depends perl-base")
    last_install = max(text.rfind("apt-get install"), text.rfind("dpkg -i"))
    assert last_install < purge < text.find("USER 10001:10001")


def test_healthcheck_queries_ready_endpoint_and_maps_status_to_exit_code() -> None:
    status_box = [200]
    seen_paths: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen_paths.append(self.path)
            self.send_response(status_box[0])
            self.end_headers()
            self.wfile.write(b'{"ready": true}')

        def log_message(self, format: str, *args: object) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env = {**os.environ, "DOCENGINE_PORT": str(port)}
        ok = subprocess.run([sys.executable, str(HEALTHCHECK)], env=env, capture_output=True, text=True, check=False)
        assert ok.returncode == 0
        assert seen_paths == ["/v1/ready"]

        status_box[0] = 503
        not_ready = subprocess.run(
            [sys.executable, str(HEALTHCHECK)], env=env, capture_output=True, text=True, check=False
        )
        assert not_ready.returncode == 1
        assert seen_paths == ["/v1/ready", "/v1/ready"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    # 닫힌 포트에서는 비정상(종료 코드 1)으로 끝난다.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed_port = sock.getsockname()[1]
    refused = subprocess.run(
        [sys.executable, str(HEALTHCHECK)],
        env={**os.environ, "DOCENGINE_PORT": str(closed_port)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1


def test_entrypoint_sets_soffice_command_only_when_soffice_is_present_and_respects_overrides(tmp_path: Path) -> None:
    bin_with_lo = tmp_path / "with-lo"
    bin_with_lo.mkdir()
    fake_soffice = bin_with_lo / "soffice"
    fake_soffice.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_soffice.chmod(0o755)

    bin_without_lo = tmp_path / "without-lo"
    bin_without_lo.mkdir()

    def run_ep(path_dir: Path, extra_env: dict[str, str], cmd: list[str]) -> subprocess.CompletedProcess[str]:
        env = {"PATH": f"{path_dir}:/usr/bin:/bin", **extra_env}
        return subprocess.run(
            ["/bin/sh", str(ENTRYPOINT), *cmd],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    # soffice가 있으면 기본 DOCENGINE_SOFFICE_COMMAND를 채운다.
    res_with = run_ep(
        bin_with_lo,
        {},
        ["/bin/sh", "-c", 'printf "%s" "${DOCENGINE_SOFFICE_COMMAND-<UNSET>}"'],
    )
    assert res_with.returncode == 0
    assert res_with.stdout == "timeout -k 5 {timeout} soffice"

    # soffice가 없으면 미설정으로 두어 RENDER_DEGRADED 경로가 동작하게 한다.
    res_without = run_ep(
        bin_without_lo,
        {},
        ["/bin/sh", "-c", 'printf "%s" "${DOCENGINE_SOFFICE_COMMAND-<UNSET>}"'],
    )
    assert res_without.returncode == 0
    assert res_without.stdout == "<UNSET>"

    # 운영자가 명시적으로 비우거나 덮어쓰면 그 값을 유지한다.
    res_override = run_ep(
        bin_with_lo,
        {"DOCENGINE_SOFFICE_COMMAND": "custom soffice", "DOCENGINE_OCR_MODEL_DIR": "/custom/ocr"},
        ["/bin/sh", "-c", 'printf "%s|%s" "${DOCENGINE_SOFFICE_COMMAND}" "${DOCENGINE_OCR_MODEL_DIR}"'],
    )
    assert res_override.returncode == 0
    assert res_override.stdout == "custom soffice|/custom/ocr"

    # 빈 문자열로 넘겨도 LO가 있는 이미지에서는 timeout 감싸기 기본값을 유지해 맨 soffice 실행을 막는다.
    res_empty = run_ep(
        bin_with_lo,
        {"DOCENGINE_SOFFICE_COMMAND": ""},
        ["/bin/sh", "-c", 'printf "%s" "${DOCENGINE_SOFFICE_COMMAND-<UNSET>}"'],
    )
    assert res_empty.returncode == 0
    assert res_empty.stdout == "timeout -k 5 {timeout} soffice"

    # 반면 DOCENGINE_OCR_MODEL_DIR=""는 빈 문자열을 유지해 런타임 OCR 비활성화를 허용한다.
    res_ocr_empty = run_ep(
        bin_without_lo,
        {"DOCENGINE_OCR_MODEL_DIR": ""},
        ["/bin/sh", "-c", 'printf "[%s]" "${DOCENGINE_OCR_MODEL_DIR-<UNSET>}"'],
    )
    assert res_ocr_empty.returncode == 0
    assert res_ocr_empty.stdout == "[]"

    # 인자가 없으면 DOCENGINE_HOST·DOCENGINE_PORT로 docengine serve를 실행한다.
    fake_docengine = bin_without_lo / "docengine"
    fake_docengine.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    fake_docengine.chmod(0o755)
    res_default = run_ep(bin_without_lo, {"DOCENGINE_HOST": "127.0.0.1", "DOCENGINE_PORT": "18164"}, [])
    assert res_default.returncode == 0
    assert res_default.stdout.splitlines() == ["serve", "--host", "127.0.0.1", "--port", "18164"]


def test_compose_and_k8s_manifests_configure_ready_probe_and_grace_period() -> None:
    compose = (DEPLOY_DIR / "compose.yaml").read_text(encoding="utf-8")
    k8s = (DEPLOY_DIR / "k8s-deployment.yaml").read_text(encoding="utf-8")

    assert "/v1/ready" in compose
    assert "stop_grace_period:" in compose
    assert "read_only: true" in compose

    assert "/v1/ready" in k8s
    assert "readinessProbe:" in k8s
    assert "livenessProbe:" in k8s
    assert "terminationGracePeriodSeconds:" in k8s
    assert "runAsNonRoot: true" in k8s
    assert "readOnlyRootFilesystem: true" in k8s
    grace_match = re.search(r"terminationGracePeriodSeconds:\s*(\d+)", k8s)
    assert grace_match is not None and int(grace_match.group(1)) > 300
