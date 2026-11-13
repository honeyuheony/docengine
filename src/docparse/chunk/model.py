"""docparse.chunk.model. 필드 이름과 형은 회사 표본 출력(12칸)에서 옮겼고 순서·기본값을 몰라 키워드 전용으로 두었다."""

from dataclasses import dataclass


@dataclass(kw_only=True)
class Chunk:
    text: str
    source_name: str
    source_kind: str
    doc_id: str | None
    role: str | None
    heading_text: str | None
    section_path: tuple[str, ...]
    page_start: int | None
    page_end: int | None
    reading_order_start: int
    reading_order_end: int
    char_count: int
