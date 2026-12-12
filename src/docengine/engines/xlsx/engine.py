"""xlsx를 시트마다 격자 모델과 표 하나인 문서 모델로 옮긴다(REQ-ENG-044·REQ-MOD-044). 수식은 저장된 값만 읽는다."""

import hashlib
import zipfile

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.grid_model import check_sheet_grid, check_sheet_name, grid_sheet, sheet_element
from docengine.engines.limits import LimitGuard, open_zip_archive
from docengine.engines.ooxml import corrupt
from docengine.engines.render import with_rendered_pages
from docengine.engines.xlsx.korean_print import korean_print_copy
from docengine.engines.xlsx.package import read_shared_strings, read_styles, read_workbook
from docengine.engines.xlsx.worksheet import read_worksheet
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Canonical,
    Document,
    Element,
    EngineInfo,
    EngineLog,
    EngineRole,
    FormatCode,
    IdStability,
    Metadata,
    Sheet,
)

ENGINE_NAME = "docengine-xlsx"
ENGINE_VERSION = "1"


class XlsxEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.XLSX})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        grids, elements, has_print_area = _read_sheets(data, ctx.guard)
        canonical = Canonical(
            schema_version=SCHEMA_VERSION,
            result_version=RESULT_VERSION,
            metadata=Metadata(format=FormatCode.XLSX, sha256=hashlib.sha256(data).hexdigest()),
            document=Document(body=elements, furniture=(), notes=(), key_values=(), text_loss_ratio=0.0),
            warnings=(),
            # 처리 시간을 넣으면 같은 바이트의 정본이 실행마다 달라져 비워 둔다.
            engine_log=EngineLog(
                engines=(EngineInfo(EngineRole.MAIN, ENGINE_NAME, ENGINE_VERSION),), fallback_used=False, timings=()
            ),
            id_stability=IdStability.SOURCE,
            breakage=(),
            grids=grids,
        )
        # 인쇄 영역이 있는 통합 문서만 조판 백엔드로 인쇄 보기를 만든다(REQ-ENG-044).
        if not has_print_area:
            return canonical
        printed = korean_print_copy(data, ctx.guard)
        return with_rendered_pages(canonical, printed, FormatCode.XLSX, ctx, print_view=True)


def _read_sheets(data: bytes, guard: LimitGuard) -> tuple[tuple[Sheet, ...], tuple[Element, ...], bool]:
    try:
        archive = open_zip_archive(data, guard.limits)
    except zipfile.BadZipFile as error:
        raise corrupt(f"ZIP을 열 수 없다: {error}") from error
    with archive:
        workbook = read_workbook(archive, guard)
        shared_strings = read_shared_strings(archive, workbook.shared_strings_part, guard)
        styles = read_styles(archive, workbook.styles_part, guard)
        grids: list[Sheet] = []
        elements: list[Element] = []
        for entry in workbook.sheets:
            check_sheet_name(entry.name)
            sheet = read_worksheet(archive, entry.part, guard, shared_strings, styles, workbook.date1904)
            check_sheet_grid(entry.name, sheet, guard)
            grids.append(grid_sheet(entry.name, sheet))
            elements.append(sheet_element(entry.name, entry.hidden, sheet, guard))
    return tuple(grids), tuple(elements), workbook.has_print_area
