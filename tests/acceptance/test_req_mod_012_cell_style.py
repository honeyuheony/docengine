"""REQ-MOD-012: 표 칸은 네 변의 테두리(종류·굵기·색)와 배경색을 가진다."""

import os
import re
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.model import Fill, Kind, iter_all_elements, iter_draw_items

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"


def converted_cells() -> tuple[list, set[str]]:  # type: ignore[type-arg]
    path = CORPUS / TABLES
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes()).canonical
    cells = [e for e in iter_all_elements(canonical.document) if e.kind == Kind.TABLE_CELL]
    drawn = {
        item.paint.color
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, Fill) and item.paint.color
    }
    return cells, drawn


def test_req_mod_012_cells_have_four_borders() -> None:
    cells, _ = converted_cells()

    assert cells
    for cell in cells:
        assert cell.cell is not None
        borders = cell.cell.borders
        assert all(
            re.fullmatch(r"#[0-9a-f]{6}", b.color) for b in (borders.top, borders.right, borders.bottom, borders.left)
        )


def test_req_mod_012_cell_backgrounds_are_the_drawn_fill_colors() -> None:
    cells, drawn = converted_cells()

    backgrounds = {cell.cell.background for cell in cells if cell.cell is not None and cell.cell.background}

    assert backgrounds
    assert backgrounds <= drawn, backgrounds - drawn
