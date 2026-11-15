"""docparse.chunk.okf. 시그니처와 머리말 키 이름은 계약 JSON 그대로다. 파일 이름 규칙과 type·description·tags의 값은 몰라
빈 값으로 둔다(docs/compat/mapping.md)."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path, PurePath

from docparse._gap import log_empty_fields
from docparse.chunk.model import Chunk


def write_okf(chunks: list[Chunk], out_dir: Path | str, *, generated_at: datetime | None = None) -> list[Path]:
    """청크마다 머리말이 붙은 md 파일 하나를 쓴다. 본문은 청크 글이다."""
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    generated = (generated_at or datetime.now(UTC)).isoformat()
    written = []
    if chunks:
        log_empty_fields("docparse.write_okf", "머리말 type·description·tags")
    for index, chunk in enumerate(chunks):
        path = folder / f"{_file_stem(chunk.source_name)}-{index:04d}.md"
        path.write_text(f"---\n{_front_matter(chunk, index, generated)}---\n{chunk.text}\n", encoding="utf-8")
        written.append(path)
    return written


def _file_stem(source_name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", PurePath(source_name).stem) or "chunk"


def _front_matter(chunk: Chunk, index: int, generated: str) -> str:
    """값은 JSON 표기로 써서 YAML로도 읽힌다. title은 절 제목, 없으면 원본 이름 줄기다(추론)."""
    values: dict[str, object] = {
        "type": "",
        "title": chunk.heading_text or PurePath(chunk.source_name).stem,
        "description": "",
        "tags": [],
        "sources": [chunk.source_name],
        "generated": generated,
        "docparse_chunk_index": index,
        "docparse_section_path": list(chunk.section_path),
        "docparse_page_start": chunk.page_start,
        "docparse_page_end": chunk.page_end,
    }
    return "".join(f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in values.items())
