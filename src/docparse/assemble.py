"""docparse.assemble. 문서를 docengine으로 읽어 OKF 요소 목록으로 바꾼다. 시그니처는 docparse 0.4.0 계약 JSON 그대로다."""

import os
from dataclasses import dataclass
from pathlib import Path

from docengine.api import parse
from docengine.errors import ParseError
from docengine.model import Canonical, FormatCode
from docparse._gap import CONTRACT_SOURCE, GAP_LOGGER, logged_gap
from docparse._okf import (
    furniture_metadata,
    furniture_tables,
    hwp_source_paragraphs,
    okf_elements,
    picture_files,
    source_kind,
)
from docparse.document import Element, ElementKind, OkfDocument, Role
from docparse.extractors.select import translate_parse_error
from docparse.layout import TableLook


@dataclass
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
        raise translate_parse_error(error) from error
    return data, canonical, images


def _source_paragraphs(data: bytes, canonical: Canonical) -> dict[str, str]:
    return hwp_source_paragraphs(data) if canonical.metadata.format is FormatCode.HWP5 else {}


def build_document(path, role: Role = Role.BODY, *, doc_id: str | None = None, image_dir=None) -> OkfDocument:  # type: ignore[no-untyped-def]  # 계약의 path·image_dir에는 형 주석이 없다
    """image_dir를 주면 그림 파일을 그 폴더에 쓰고 요소의 image_path에 적는다."""
    data, canonical, images = _read(path)
    pictures = None
    if image_dir is not None:
        folder = Path(image_dir)
        folder.mkdir(parents=True, exist_ok=True)
        pictures = picture_files(canonical, images, folder)
    return OkfDocument(
        source=os.fspath(path),
        source_kind=source_kind(canonical),
        role=role,
        doc_id=doc_id,
        elements=okf_elements(canonical, _source_paragraphs(data, canonical), pictures),
        # 근거: 계약 표본 출력에서 build_document(path)의 title은 NoneType이었다. docparse가 값을 채우는 경우는 미확인.
        title=None,
        metadata=furniture_metadata(canonical),
    )


def read_table_grid(path) -> TableGrid:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    """표는 파일 격자 그대로다. 표 서식(TableLook)은 docengine 정본에 세로 정렬·자간·장평·문단 모양이 없어 비워 둔다."""
    data, canonical, _ = _read(path)
    located = _source_paragraphs(data, canonical)
    elements = okf_elements(canonical, located)
    elements += furniture_tables(canonical, located)
    tables = [element for element in elements if element.kind == ElementKind.TABLE]
    if tables:
        GAP_LOGGER.warning(
            "docparse 호환 계층의 미완성 호출: docparse.read_table_grid의 tables(표 %d개의 서식)를 비워 둡니다",
            len(tables),
        )
    return TableGrid(tuple(elements), {})


def read_hwp_view(path, image_dir) -> tuple[dict, TableGrid]:  # type: ignore[no-untyped-def,type-arg]  # 계약 모양 그대로다
    raise logged_gap(
        "docparse.read_hwp_view",
        "돌려주는 dict(rea 서식 JSON 형식 2)의 구조",
        f"{CONTRACT_SOURCE}의 read_hwp_view 항목",
    )
