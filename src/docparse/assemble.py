"""docparse.assemble. 문서를 docengine으로 읽어 OKF 요소 목록으로 바꾼다. 시그니처는 docparse 0.4.0 계약 JSON 그대로다."""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docengine.api import parse
from docengine.errors import ParseError
from docengine.model import Canonical, FormatCode, Kind
from docparse._gap import GAP_LOGGER
from docparse._okf import (
    HwpSource,
    furniture_metadata,
    furniture_tables,
    hwp_source,
    in_record_order,
    ocr_owners,
    okf_elements,
    picture_files,
    source_kind,
)
from docparse._table_look import table_looks
from docparse.document import Element, ElementKind, OkfDocument, Role
from docparse.extractors.hwp.extract import HwpExtractor
from docparse.extractors.select import translate_parse_error
from docparse.layout import TableLook
from docparse.render_rea import rea_layout

#: 1이면 hwp5 문서에서 docparse 규칙으로 정한 제목에 엔진 제목을 더한다. 없거나 0이면 docparse 0.4.0과 같은 출력이다.
#: 계약 시그니처를 바꾸지 않으려고 키워드 인자가 아니라 환경 변수로 받는다(docs/compat/mapping.md 「엔진 제목 선택지」).
ENGINE_HEADINGS_ENV = "DOCPARSE_ENGINE_HEADINGS"


@dataclass(frozen=True)
class TableGrid:
    elements: tuple[Element, ...]
    tables: dict[str, TableLook]


@dataclass(frozen=True)
class ReadFile:
    """read_hwp_view가 한 번 읽은 파일. 파일 격자 추출기의 document 인자로 넘겨 파일을 다시 읽지 않게 한다."""

    data: bytes
    canonical: Canonical


def engine_headings_from_env() -> bool:
    """0·1 밖의 값은 끔으로 읽는다. 설정 오타 하나로 모든 변환이 실패하지 않게 하고, agent-w가 parser_warnings로 세는 로거에 남긴다."""
    raw = os.environ.get(ENGINE_HEADINGS_ENV, "").strip()
    if raw == "1":
        return True
    if raw not in ("", "0"):
        GAP_LOGGER.warning(
            "%s 값은 0이나 1이어야 합니다(지금 %r). 엔진 제목을 더하지 않고 docparse 0.4.0과 같은 출력을 냅니다. "
            "켜려면 1을, 끄려면 0을 주거나 변수를 지웁니다.",
            ENGINE_HEADINGS_ENV,
            raw,
        )
    return False


def _read(path: str | os.PathLike[str]) -> tuple[bytes, Canonical, dict[str, tuple[bytes, str]]]:
    source = Path(path)
    data = source.read_bytes()
    images: dict[str, tuple[bytes, str]] = {}
    try:
        canonical = parse(data, source.name, images=images)
    except ParseError as error:
        raise translate_parse_error(error, source) from error
    return data, canonical, images


def _hwp_source(data: bytes, canonical: Canonical) -> HwpSource:
    return hwp_source(data) if canonical.metadata.format is FormatCode.HWP5 else HwpSource()


def build_document(path, role: Role = Role.BODY, *, doc_id: str | None = None, image_dir=None) -> OkfDocument:  # type: ignore[no-untyped-def]  # 계약의 path·image_dir에는 형 주석이 없다
    """image_dir를 주면 그림 파일을 그 폴더에 쓰고 요소의 image_path에 적는다."""
    data, canonical, images = _read(path)
    return document_from_canonical(data, canonical, images, os.fspath(path), role, doc_id=doc_id, image_dir=image_dir)


def document_from_canonical(
    data: bytes,
    canonical: Canonical,
    images: dict[str, tuple[bytes, str]],
    source: str,
    role: Role = Role.BODY,
    *,
    doc_id: str | None = None,
    image_dir: str | os.PathLike[str] | None = None,
    engine_headings: bool | None = None,
) -> OkfDocument:
    """이미 만든 정본으로 build_document와 같은 문서를 조립한다. data는 hwp5 원본 기록만, engine_headings가 None이면 환경 변수를 읽는다."""
    return _assembled_document(
        canonical,
        _hwp_source(data, canonical),
        images,
        source,
        role,
        doc_id=doc_id,
        image_dir=image_dir,
        engine_headings=engine_headings,
    )


def _assembled_document(
    canonical: Canonical,
    located: HwpSource,
    images: Mapping[str, tuple[bytes, str]],
    source: str,
    role: Role,
    *,
    doc_id: str | None,
    image_dir: str | os.PathLike[str] | None,
    engine_headings: bool | None,
    ocr_block_prefix: str | None = None,
    cell_ocr: bool = False,
) -> OkfDocument:
    with_engine_headings = engine_headings_from_env() if engine_headings is None else engine_headings
    pictures = None
    if image_dir is not None:
        folder = Path(image_dir)
        folder.mkdir(parents=True, exist_ok=True)
        pictures = picture_files(canonical, images, folder)
    return OkfDocument(
        source=source,
        source_kind=source_kind(canonical),
        role=role,
        doc_id=doc_id,
        # docparse는 hwp의 기본 출력(visible_tables=True)에서만 칸 선으로 표를 나눈다. 다른 형식은 파일 격자 그대로다.
        elements=okf_elements(
            canonical,
            located,
            pictures,
            visible_tables=canonical.metadata.format is FormatCode.HWP5,
            engine_headings=with_engine_headings,
            ocr_block_prefix=ocr_block_prefix,
            cell_ocr=cell_ocr,
        ),
        # 근거: 계약 표본 출력에서 build_document(path)의 title은 NoneType이었다. docparse가 값을 채우는 경우는 미확인.
        title=None,
        metadata=furniture_metadata(canonical, tables_in_body=canonical.metadata.format is FormatCode.HWP5),
    )


def read_table_grid(path) -> TableGrid:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    """파일을 직접 열지 않고 extract_with_layout으로 만든다. docparse도 이 메서드를 거친다는 것은 추론이다(docs/compat/mapping.md)."""
    extractor = HwpExtractor(image_dir=None, strict=False, visible_tables=False)
    elements, layout = extractor.extract_with_layout(path)
    return TableGrid(tuple(elements), layout.tables)


def read_file_grid(path: str | os.PathLike[str], document: ReadFile | None = None) -> TableGrid:
    """파일 격자 추출기(visible_tables=False)가 내는 TableGrid를 만든다. document가 있으면 파일을 읽지 않는다."""
    if document is None:
        data, canonical, _ = _read(path)
        document = ReadFile(data, canonical)
    return _table_grid(
        document.data, document.canonical, _hwp_source(document.data, document.canonical), engine_headings_from_env()
    )


def _table_grid(
    data: bytes,
    canonical: Canonical,
    located: HwpSource,
    engine_headings: bool,
    *,
    ocr_tables: bool = True,
    cell_ocr: bool = False,
) -> TableGrid:
    """표는 파일 격자 그대로다. tables의 열쇠는 표의 source_paragraph라서 hwp 밖 형식의 표는 서식을 넣지 못한다."""
    elements = in_record_order(
        okf_elements(
            canonical,
            located,
            engine_headings=engine_headings,
            drop_decoration_lines=False,
            ocr_tables=ocr_tables,
            cell_ocr=cell_ocr,
        ),
        furniture_tables(canonical, located, ocr_tables=ocr_tables, cell_ocr=cell_ocr),
    )
    unkeyed = [e for e in elements if e.kind == ElementKind.TABLE and e.source_paragraph is None]
    if unkeyed:
        GAP_LOGGER.warning(
            "docparse 호환 계층의 미완성 호출: docparse.read_table_grid의 tables에 source_paragraph가 없는 표 %d개의 서식을 넣지 못합니다",
            len(unkeyed),
        )
    # CellLook.style은 빈 값이지만 경고를 남기지 않는다. agent-w가 이 로거의 경고 수를 표 기록에 저장하고, 회사 표 기록에서 docparse는 0건이었다.
    return TableGrid(tuple(elements), table_looks(canonical, located.paragraphs, elements, data))


def read_hwp_view(path, image_dir) -> tuple[dict, TableGrid]:  # type: ignore[no-untyped-def,type-arg]  # 계약 모양 그대로다
    """파일을 한 번 읽어 rea 서식 dict(build_rea_layout과 같음)와, 읽은 파일을 넘긴 파일 격자 추출기의 TableGrid를 돌려준다."""
    # 추론: docparse도 이 메서드를 거치고 document 인자로 읽은 파일을 넘긴다(docs/compat/mapping.md)
    data, canonical, images = _read(path)
    extractor = HwpExtractor(image_dir=None, strict=False, visible_tables=False)
    elements, layout = extractor.extract_with_layout(path, document=ReadFile(data, canonical))
    return rea_layout(data, canonical, images, Path(image_dir)), TableGrid(tuple(elements), layout.tables)


@dataclass(frozen=True)
class HwpViews:
    """hwp_views 결과. docparse 0.4.0에 없는 docengine 확장이다(docs/compat/mapping.md 「hwp_views」)."""

    document: OkfDocument | None
    rea: dict[str, Any] | None
    #: rea 서식을 만들다 난 예외의 클래스 이름. 성공했거나 rea=False면 None이다.
    rea_error: str | None
    grid: TableGrid | None
    grid_error: str | None
    #: 표 격자를 만드는 동안 로거 docparse.extractors.hwp.extract에 남은 WARNING 수.
    grid_warnings: int
    image_dir: Path
    #: 그림 목록의 Figure.element → 그 요소의 source_paragraph(「구역:기록」). 원본 위치를 모르면 None이다.
    figure_paragraphs: Mapping[str, str | None]


#: rea 글 층에 그림 OCR 글을 넣을 OCR 주인 종류. 표·도형 배경 그림의 OCR 글은 넣지 않는다.
_OCR_LAYER_OWNERS = frozenset({Kind.PICTURE, Kind.TEXT_BOX})


class _WarningCount(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        self.count += 1


def hwp_views(
    data: bytes,
    canonical: Canonical,
    images: Mapping[str, tuple[bytes, str]],
    *,
    image_dir: Path,
    document: bool = True,
    rea: bool = True,
    grid: bool = True,
    ocr_block_prefix: str | None = None,
    include_ocr_tables: bool = False,
    engine_headings: bool | None = None,
) -> HwpViews:
    """이미 만든 정본으로 build_document·read_hwp_view(rea 서식과 표 격자)를 hwp_source 한 번으로 조립한다. docparse 0.4.0에 없는 docengine 확장이다.

    rea와 grid는 따로 실패해 그 오류의 클래스 이름만 남기고, OKF 문서와 원본 기록 읽기의 오류는 그대로 올린다.
    칸 안 그림 OCR 규칙(cell_ocr)은 여기서만 켠다. document.source는 빈 글이다. 규칙: docs/compat/mapping.md 「hwp_views」.
    """
    located = _hwp_source(data, canonical)
    with_engine_headings = engine_headings_from_env() if engine_headings is None else engine_headings
    folder = Path(image_dir)
    okf = (
        _assembled_document(
            canonical,
            located,
            images,
            "",
            Role.BODY,
            doc_id=None,
            image_dir=folder,
            engine_headings=with_engine_headings,
            ocr_block_prefix=ocr_block_prefix,
            cell_ocr=True,
        )
        if document
        else None
    )
    layout: dict[str, Any] | None = None
    rea_error: str | None = None
    if rea:
        try:
            layout = rea_layout(data, canonical, images, folder, located=_with_ocr_paragraphs(canonical, located))
        except Exception as error:  # noqa: BLE001  # 요청 규약: rea 실패는 rea_error로만 알리고 표 격자를 막지 않는다
            rea_error = type(error).__name__
    table_grid: TableGrid | None = None
    grid_error: str | None = None
    warnings = _WarningCount()
    if grid:
        GAP_LOGGER.addHandler(warnings)
        try:
            table_grid = _table_grid(
                data, canonical, located, with_engine_headings, ocr_tables=include_ocr_tables, cell_ocr=True
            )
        except Exception as error:  # noqa: BLE001  # 요청 규약: 표 격자 실패는 grid_error로만 알리고 rea를 막지 않는다
            grid_error = type(error).__name__
        finally:
            GAP_LOGGER.removeHandler(warnings)
    return HwpViews(
        document=okf,
        rea=layout,
        rea_error=rea_error,
        grid=table_grid,
        grid_error=grid_error,
        grid_warnings=warnings.count,
        image_dir=folder,
        figure_paragraphs={figure.element: located.paragraphs.get(figure.element) for figure in canonical.figures},
    )


def _with_ocr_paragraphs(canonical: Canonical, located: HwpSource) -> dict[str, str]:
    """원본 위치 대응 사본에 그림 OCR 요소와 그 자손 id → 주인 그림·글상자의 원본 위치를 더한다. 주인 위치를 모르면 넣지 않는다."""
    paragraphs = dict(located.paragraphs)
    for element_id, owner in ocr_owners(canonical.document).items():
        if owner.kind in _OCR_LAYER_OWNERS and (position := located.paragraphs.get(owner.id)) is not None:
            paragraphs[element_id] = position
    return paragraphs
