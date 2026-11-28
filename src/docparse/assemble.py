"""docparse.assemble. 문서를 docengine으로 읽어 OKF 요소 목록으로 바꾼다. 시그니처는 docparse 0.4.0 계약 JSON 그대로다."""

import os
from dataclasses import dataclass
from pathlib import Path

from docengine.api import parse
from docengine.errors import ParseError
from docengine.model import Canonical, FormatCode
from docparse._gap import GAP_LOGGER, log_empty_fields
from docparse._okf import (
    HwpSource,
    furniture_metadata,
    furniture_tables,
    hwp_source,
    in_record_order,
    okf_elements,
    picture_files,
    source_kind,
)
from docparse._table_look import table_looks
from docparse.document import Element, ElementKind, OkfDocument, Role
from docparse.extractors.select import translate_parse_error
from docparse.layout import TableLook
from docparse.render_rea import rea_layout


@dataclass(frozen=True)
class TableGrid:
    elements: tuple[Element, ...]
    tables: dict[str, TableLook]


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
) -> OkfDocument:
    """이미 만든 정본으로 build_document와 같은 문서를 조립한다. data는 hwp5 원본 기록을 읽는 데만 쓴다."""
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
            _hwp_source(data, canonical),
            pictures,
            visible_tables=canonical.metadata.format is FormatCode.HWP5,
        ),
        # 근거: 계약 표본 출력에서 build_document(path)의 title은 NoneType이었다. docparse가 값을 채우는 경우는 미확인.
        title=None,
        metadata=furniture_metadata(canonical, tables_in_body=canonical.metadata.format is FormatCode.HWP5),
    )


def read_table_grid(path) -> TableGrid:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    data, canonical, _ = _read(path)
    return _table_grid(data, canonical)


def _table_grid(data: bytes, canonical: Canonical) -> TableGrid:
    """표는 파일 격자 그대로다. tables의 열쇠는 표의 source_paragraph라서 hwp 밖 형식의 표는 서식을 넣지 못한다."""
    located = _hwp_source(data, canonical)
    elements = in_record_order(okf_elements(canonical, located), furniture_tables(canonical, located))
    unkeyed = [e for e in elements if e.kind == ElementKind.TABLE and e.source_paragraph is None]
    if unkeyed:
        GAP_LOGGER.warning(
            "docparse 호환 계층의 미완성 호출: docparse.read_table_grid의 tables에 source_paragraph가 없는 표 %d개의 서식을 넣지 못합니다",
            len(unkeyed),
        )
    looks = table_looks(canonical, located.paragraphs, elements, data)
    if looks:
        log_empty_fields("docparse.read_table_grid", "CellLook.style")
    return TableGrid(tuple(elements), looks)


def read_hwp_view(path, image_dir) -> tuple[dict, TableGrid]:  # type: ignore[no-untyped-def,type-arg]  # 계약 모양 그대로다
    """파일을 한 번 읽어 rea 서식 dict(build_rea_layout과 같음)와 read_table_grid 결과를 함께 돌려준다."""
    data, canonical, images = _read(path)
    return rea_layout(data, canonical, images, Path(image_dir)), _table_grid(data, canonical)
