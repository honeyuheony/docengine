"""비교 대상 「docengine」: 이 venv의 python으로 docengine_runner를 문서마다 별도 프로세스로 실행한다."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from docengine.bench.rea_hwp_adapter import RENDER_TIMEOUT_SECONDS, run_runner

ENGINE = {"name": "docengine", "runner": "docengine.bench.docengine_runner", "python": sys.executable}
#: 오피스 형식을 그릴 조판 백엔드 명령 틀(docs/night7/m3.md에서 잰 이 기계의 값). DOCENGINE_SOFFICE_COMMAND가 있으면 그 값을 쓴다.
DEFAULT_SOFFICE_COMMAND = (
    "docker run --rm --network none --memory {memory_mib}m --memory-swap {memory_mib}m --user {uid}:{gid} "
    "-e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice"
)

__all__ = ["ENGINE", "RENDER_TIMEOUT_SECONDS", "render"]


def render(document: Path, password: str | None, doc_id: str, output: Path, svg_dir: Path | None) -> None:
    """결과 파일을 output에 쓴다. 상한(rea-hwp 단독과 같은 300초) 초과와 비정상 종료도 그리기 실패로 남긴다."""
    command = [sys.executable, "-B", "-m", "docengine.bench.docengine_runner", str(document), str(output)]
    soffice = {"DOCENGINE_SOFFICE_COMMAND": os.environ.get("DOCENGINE_SOFFICE_COMMAND") or DEFAULT_SOFFICE_COMMAND}
    run_runner([*command, "--doc-id", doc_id], password, doc_id, output, svg_dir, ENGINE, soffice)
    record = json.loads(output.read_text(encoding="utf-8"))
    if "broken" not in record:
        # 상한 초과·비정상 종료로 러너가 결과를 남기지 못한 문서도 실패라는 깨짐 신호를 가진다(REQ-VIEW-030).
        record["broken"] = True
        output.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
