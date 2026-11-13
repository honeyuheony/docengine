"""docparse.chunk.okf. 시그니처는 계약 JSON 그대로이고, OKF 개념 파일의 이름·머리말 형식을 몰라 부르면 오류를 낸다."""

from datetime import datetime
from pathlib import Path

from docparse._gap import CONTRACT_SOURCE, logged_gap
from docparse.chunk.model import Chunk


def write_okf(chunks: list[Chunk], out_dir: Path | str, *, generated_at: datetime | None = None) -> list[Path]:
    raise logged_gap(
        "docparse.write_okf",
        "청크마다 쓰는 파일의 이름 규칙과 머리말(title·description·tags·sources 등)의 값",
        f"{CONTRACT_SOURCE}의 write_okf 파일 구조",
    )
