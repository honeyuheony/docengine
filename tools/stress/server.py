"""측정 대상 변환 서버 자식 프로세스를 띄우고 자신의 pid만 정리한다."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

from docengine.bench import perf
from docengine.bench.docengine_adapter import DEFAULT_SOFFICE_COMMAND
from stress.client import get_text

SERVE_CONFIG_SCRIPT = Path(__file__).resolve().parent / "serve_config.py"


@dataclass(frozen=True)
class ManagedServerConfig:
    port: int = 18160
    host: str = "127.0.0.1"
    max_active: int | None = None
    max_waiting: int | None = None
    timeout_seconds: float | None = None

    @property
    def uses_default_cli(self) -> bool:
        return self.max_active is None and self.max_waiting is None and self.timeout_seconds is None

    def label(self) -> str:
        if self.uses_default_cli:
            return "default(max_active=2,max_waiting=8,timeout=300)"
        ma = self.max_active if self.max_active is not None else 2
        mw = self.max_waiting if self.max_waiting is not None else 8
        to = self.timeout_seconds if self.timeout_seconds is not None else 300.0
        return f"custom(max_active={ma},max_waiting={mw},timeout={to:g})"


def build_server_env(
    data_root: Path | None = None,
    soffice_command: str | None = None,
    ocr_model_dir: Path | None = None,
) -> dict[str, str]:
    """서버 자식 프로세스에 넘길 환경 변수를 준비한다."""
    env = dict(os.environ)
    if soffice_command:
        env["DOCENGINE_SOFFICE_COMMAND"] = soffice_command
    elif "DOCENGINE_SOFFICE_COMMAND" not in env and shutil.which("soffice") is None and shutil.which("docker"):
        env["DOCENGINE_SOFFICE_COMMAND"] = DEFAULT_SOFFICE_COMMAND
    if ocr_model_dir is not None:
        env["DOCENGINE_OCR_MODEL_DIR"] = str(ocr_model_dir)
    elif "DOCENGINE_OCR_MODEL_DIR" not in env and data_root is not None:
        candidate = data_root / "models" / "ocr"
        if candidate.is_dir():
            env["DOCENGINE_OCR_MODEL_DIR"] = str(candidate)
    return env


class ManagedServer:
    """docengine serve 또는 serve_config.py를 자식 프로세스로 띄우고 그 pid만 끝낸다."""

    def __init__(
        self,
        config: ManagedServerConfig,
        log_path: Path,
        env: dict[str, str] | None = None,
        start_timeout: float = perf.SERVER_START_SECONDS,
    ) -> None:
        self.config = config
        self.base_url = f"http://{config.host}:{config.port}"
        self._log_path = log_path
        self._env = env if env is not None else dict(os.environ)
        self._start_timeout = start_timeout
        self._process: subprocess.Popen[bytes] | None = None
        self._log_stream: Any = None

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    def is_alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def check_health(self, timeout: float = 5.0) -> bool:
        status, _, _ = get_text(self.base_url, "/v1/health", timeout=timeout)
        return status == 200

    def _command(self) -> list[str]:
        if self.config.uses_default_cli:
            return [
                sys.executable,
                "-m",
                "docengine.cli",
                "serve",
                "--host",
                self.config.host,
                "--port",
                str(self.config.port),
            ]
        return [
            sys.executable,
            str(SERVE_CONFIG_SCRIPT),
            "--host",
            self.config.host,
            "--port",
            str(self.config.port),
            "--max-active",
            str(self.config.max_active if self.config.max_active is not None else 2),
            "--max-waiting",
            str(self.config.max_waiting if self.config.max_waiting is not None else 8),
            "--timeout-seconds",
            str(self.config.timeout_seconds if self.config.timeout_seconds is not None else 300.0),
        ]

    def start(self) -> Self:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_stream = self._log_path.open("ab")
        self._process = subprocess.Popen(
            self._command(),
            stdout=self._log_stream,
            stderr=subprocess.STDOUT,
            env=self._env,
        )
        deadline = time.monotonic() + self._start_timeout
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                tail = self._log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
                self.stop()
                raise RuntimeError(f"변환 서버가 시작하지 못하고 종료했다(code={self._process.returncode}): {tail}")
            if self.check_health(timeout=2.0):
                return self
            time.sleep(0.1)
        self.stop()
        raise RuntimeError(
            f"변환 서버가 {self._start_timeout}초 안에 /v1/health에 응답하지 않았다. 로그: {self._log_path}"
        )

    def stop(self) -> None:
        if self._process is not None:
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=10.0)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=10.0)
            self._process = None
        if self._log_stream is not None:
            self._log_stream.close()
            self._log_stream = None

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.stop()
