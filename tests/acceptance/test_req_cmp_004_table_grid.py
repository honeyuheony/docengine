"""REQ-CMP-004: read_table_grid는 파일 격자의 표를 모두(중첩 표와 머리말·각주 안 표 포함) 내고, 칸은 격자를 겹침 없이 덮는다.

근거: 회사 출력 비교에서 docparse read_table_grid의 표 수·칸 수는 표본 31건 모두 docengine 정본 전체(본문·머리말·각주)와 같았다.
표본은 그 비교에 쓴 공개 rhwp 문서 d01~d12다.
"""

import os
from collections import Counter
from pathlib import Path

import pytest

import docparse
from docengine.api import parse
from docengine.model import Canonical, Kind
from docengine.model.traverse import iter_all_elements
from docparse.assemble import TableGrid
from docparse.document import ElementKind, Table

#: 모든 시험이 말뭉치의 공개 rhwp 표본을 읽는다.
pytestmark = pytest.mark.corpus

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
SAMPLES = CORPUS / "_clones" / "rhwp" / "samples"
#: 회사 출력 비교의 표본 id → 공개 rhwp 표본 파일 이름.
COMPANY_SAMPLES = {
    "d01": "143E433F503322BD33.hwp",
    "d02": "2022년 국립국어원 업무계획.hwp",
    "d03": "21868765_별표2_보건소_분장사무.hwp",
    "d04": "156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp",
    "d05": "156457624_210622 7월부터 해외직구 구매대행업체 등록제 시행.hwp",
    "d06": "20250130-hongbo.hwp",
    "d07": "kps-ai.hwp",
    "d08": "k-water-rfp-2024.hwp",
    "d09": "3-09월_교육_통합_2023.hwp",
    "d10": "정책연구용역사업 중간진도보고서(살아있는 간장 기증자의 의학적 선별기준 연구).hwp",
    "d11": "2025 행정업무운영 편람(최종).hwp",
    "d12": "hwpspec.hwp",
}


@pytest.fixture(scope="module", params=sorted(COMPANY_SAMPLES))
def sample(request: pytest.FixtureRequest) -> tuple[Canonical, TableGrid]:
    path = SAMPLES / COMPANY_SAMPLES[request.param]
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return parse(path), docparse.read_table_grid(path)


def grid_tables(grid: TableGrid) -> list[Table]:
    return [element.table for element in grid.elements if element.kind == ElementKind.TABLE and element.table]


def test_grid_tables_and_cells_match_the_whole_canonical(sample: tuple[Canonical, TableGrid]) -> None:
    canonical, grid = sample
    canonical_tables = [element for element in iter_all_elements(canonical.document) if element.kind is Kind.TABLE]
    expected_cells = sum(1 for table in canonical_tables for cell in table.children if cell.cell is not None)

    tables = grid_tables(grid)

    assert (len(tables), sum(len(table.cells) for table in tables)) == (len(canonical_tables), expected_cells)


def test_merged_cells_cover_every_grid_slot_exactly_once(sample: tuple[Canonical, TableGrid]) -> None:
    problems = []
    for number, table in enumerate(grid_tables(sample[1])):
        slots = Counter(
            (row, col)
            for cell in table.cells
            for row in range(cell.start_row, cell.start_row + cell.row_span)
            for col in range(cell.start_col, cell.start_col + cell.col_span)
        )
        inside = {(row, col) for row in range(table.num_rows) for col in range(table.num_cols)}
        problems += [(number, "겹침", slot) for slot, count in slots.items() if count > 1]
        problems += [(number, "격자 밖", slot) for slot in set(slots) - inside]
        problems += [(number, "빈 자리", slot) for slot in inside - set(slots)]

    assert problems == []
