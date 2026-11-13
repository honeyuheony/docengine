"""docparse.eval.tables. 필드 이름과 형은 회사 표본 출력에서 옮겼고 순서·기본값을 몰라 키워드 전용으로 두었다."""

from dataclasses import dataclass


@dataclass(kw_only=True)
class TableShape:
    rows: int
    cols: int
    merged_cells: int
    readable: bool
