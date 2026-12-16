"""비교 대상 「rea-hwp 단독」: rea-hwp venv의 python으로 rea_hwp_runner.py를 문서마다 별도 프로세스로 실행한다."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from docengine.bench.result import failed_result

#: rea-hwp를 설치한 외부 가상환경의 python. docengine은 rea-hwp를 설치하지 않으므로 이 값이 없으면 이 비교 대상을 돌리지 못한다.
REA_HWP_PYTHON = os.environ.get("REA_HWP_PYTHON") or None
MISSING_PYTHON = (
    "REA_HWP_PYTHON에 rea-hwp를 설치한 가상환경의 python을 지정해야 한다(docengine에는 rea-hwp가 들어 있지 않다)."
)
RUNNER = Path(__file__).with_name("rea_hwp_runner.py")
#: TH-52 상한 300초. 넘으면 그리기 실패로 센다.
RENDER_TIMEOUT_SECONDS = 300
ENGINE = {"name": "rea-hwp", "runner": str(RUNNER), "python": REA_HWP_PYTHON}


def render(document: Path, password: str | None, doc_id: str, output: Path, svg_dir: Path | None) -> None:
    """결과 파일을 output에 쓴다. 상한 초과와 비정상 종료도 그리기 실패 결과 파일로 남긴다."""
    if REA_HWP_PYTHON is None:
        raise RuntimeError(MISSING_PYTHON)
    command = [REA_HWP_PYTHON, "-I", "-B", str(RUNNER), str(document), str(output), "--doc-id", doc_id]
    run_runner(command, password, doc_id, output, svg_dir, ENGINE)


def run_runner(
    command: list[str],
    password: str | None,
    doc_id: str,
    output: Path,
    svg_dir: Path | None,
    engine: dict[str, Any],
    extra_environment: dict[str, str] | None = None,
) -> None:
    """러너 명령을 상한 안에서 돌린다. 러너가 결과 파일을 남기지 못하면 그리기 실패 결과 파일을 대신 쓴다."""
    if password:
        command = [*command, "--password", password]
    if svg_dir is not None:
        command = [*command, "--svg-dir", str(svg_dir)]
    environment = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"} | (extra_environment or {})
    started = time.monotonic()
    output.unlink(missing_ok=True)
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=RENDER_TIMEOUT_SECONDS, env=environment, check=False
        )
    except subprocess.TimeoutExpired:
        _write_failure(output, doc_id, engine, f"TIMEOUT: {RENDER_TIMEOUT_SECONDS}초 넘음", started)
        return
    if completed.returncode != 0 or not output.exists():
        tail = (completed.stderr or completed.stdout).strip().splitlines()[-1:] or [""]
        _write_failure(output, doc_id, engine, f"ENGINE_CRASH: 종료 코드 {completed.returncode}: {tail[0]}", started)


def _write_failure(output: Path, doc_id: str, engine: dict[str, Any], error: str, started: float) -> None:
    record: dict[str, Any] = failed_result(doc_id, engine, error, round(time.monotonic() - started, 3))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
