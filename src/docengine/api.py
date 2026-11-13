"""공개 API(REQ-API-001): 정본 만들기·저장·쪽 보기·뷰 패키지·연결 조회. 설명과 예제: docs/api/README.md

아직 없는 출력은 MISSING_COMPONENT를 올린다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from docengine import link, package
from docengine.engines import Detection, EngineOptions, run
from docengine.engines import detect as _detect
from docengine.errors import ErrorCode, ParseError
from docengine.model import Box, Canonical, from_json
from docengine.model import to_json as _to_json
from docengine.model.versions import Reprocess
from docengine.model.versions import needs_reprocess as _needs_reprocess
from docengine.understand.chunks import chunk as _chunk
from docengine.understand.markdown import to_markdown as _to_markdown
from docengine.view.docling import docling_document
from docengine.view.flow import flow_html, grid_html, sheet_html
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import text_layer

__all__ = [
    "build_package",
    "chunk",
    "detect",
    "export_docling",
    "find_text",
    "hit_test",
    "load",
    "locate",
    "locate_cell",
    "needs_reprocess",
    "open_package",
    "parse",
    "render_page",
    "render_sheet",
    "render_thumbnail",
    "to_json",
    "to_markdown",
]

Images = Mapping[str, tuple[bytes, str]]


def _missing(feature: str) -> ParseError:
    return ParseError(ErrorCode.MISSING_COMPONENT, f"{feature}은 아직 만들지 않았다")


def detect(data: bytes, filename: str | None = None) -> Detection:
    """파일 서명으로 형식을 판별한다(REQ-ENG-002)."""
    return _detect(data, filename)


def parse(
    source: str | Path | bytes,
    filename: str | None = None,
    password: str | None = None,
    options: EngineOptions | None = None,
    images: MutableMapping[str, tuple[bytes, str]] | None = None,
) -> Canonical:
    """파일 경로나 바이트를 정본으로 바꾼다. images를 주면 정본 그림 바이트를 채운다. 실패하면 ParseError."""
    if isinstance(source, bytes):
        data = source
    else:
        path = Path(source)
        data = path.read_bytes()
        filename = filename or path.name
    chosen = options or EngineOptions(password=password)
    if password is not None and chosen.password is None:
        chosen = replace(chosen, password=password)
    stream = run(data, filename, chosen)
    canonical = stream.result()
    if images is not None:
        images.update(stream.images)
    return canonical


def load(source: str | Path) -> Canonical:
    """저장한 정본 JSON 파일을 읽는다."""
    return from_json(Path(source).read_text(encoding="utf-8"))


def to_json(canonical: Canonical) -> str:
    return _to_json(canonical)


def to_markdown(canonical: Canonical, **options: Any) -> str:
    """옵션은 understand.markdown.to_markdown의 키워드(furniture, anchors, comments, table_style, forms, describe_picture)."""
    return _to_markdown(canonical, **options)


def chunk(canonical: Canonical, **options: Any) -> list[dict[str, object]]:
    """옵션은 understand.chunks.chunk의 키워드(ceiling, context_header, table_format, source_name)."""
    return _chunk(canonical, **options)


def export_docling(canonical: Canonical) -> dict[str, object]:
    return docling_document(canonical)


def render_page(canonical: Canonical, page: int, format: str = "svg", images: Images | None = None) -> str:
    """정본 한 쪽을 쪽 SVG 또는 글 층을 얹은 쪽 HTML로 그린다. 쪽 모델이 없는 형식의 html은 문서 전체 보기다(REQ-VIEW-006)."""
    if format == "html" and not canonical.pages:
        if canonical.grids:
            return grid_html(canonical)
        if canonical.pages == ():
            return flow_html(canonical)
    found = next((p for p in canonical.pages or () if p.page == page), None)
    if found is None:
        raise ParseError(ErrorCode.CORRUPT, f"{page}쪽이 없다")
    if format == "svg":
        return page_svg(found, images or {})
    if format == "html":
        return page_html(found, images or {}, text_layer(canonical, page))
    raise _missing(f"{format} 쪽 보기(래스터 백엔드)")


def render_sheet(canonical: Canonical, sheet: str) -> str:
    return sheet_html(canonical, sheet)


def render_thumbnail(
    canonical: Canonical, page: int, width: int = 160, rasterize: Callable[[str, int], bytes] | None = None
) -> bytes:
    """rasterize(SVG, 폭) → PNG가 있어야 한다. 배포용 래스터 라이브러리는 아직 정하지 않았다."""
    if rasterize is None:
        raise _missing("썸네일 래스터 백엔드")
    return rasterize(render_page(canonical, page, "svg"), width)


def build_package(
    canonical: Canonical, images: Images | None = None, include_canonical: bool = True, raster: bool = False
) -> list[tuple[str, bytes]]:
    return package.build_package(canonical, images or {}, include_canonical=include_canonical, raster=raster)


def open_package(data: bytes, key: bytes | None = None) -> list[tuple[str, bytes]]:
    """패키지 tar를 읽고(키를 주면 풀고) 완결 목록 해시로 검증한다. 어긋나면 PACKAGE_CORRUPT."""
    if key is None:
        return package.read_package(data)
    import io
    import tarfile

    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        sealed = [(m.name, archive.extractfile(m).read()) for m in archive.getmembers()]  # type: ignore[union-attr]
    opened = package.decrypt_package(sealed, key)
    package.verify_package(opened)
    return opened


def locate(
    canonical: Canonical, element_id: str, start: int | None = None, end: int | None = None
) -> list[tuple[int, Box]]:
    return link.locate(canonical, element_id, start, end)


def hit_test(canonical: Canonical, page: int, where: tuple[float, float] | Box) -> list[tuple[str, int, int]]:
    return link.hit_test(canonical, page, where)


def find_text(canonical: Canonical, phrase: str) -> list[tuple[str, int, int]]:
    return link.find_text(canonical, phrase)


def locate_cell(canonical: Canonical, table_id: str, row: int, col: int) -> list[tuple[int, Box]]:
    return link.locate_cell(canonical, table_id, row, col)


def needs_reprocess(canonical: Canonical) -> bool:
    """스키마·결과 판이 지금 판보다 뒤처진 정본이면 참이다. 더 새 판은 다시 만들지 않는다(REQ-VER-009)."""
    advice = _needs_reprocess(canonical.schema_version, canonical.result_version)
    return any(level is not Reprocess.NONE for level in (advice.schema, advice.document_model, advice.page_model))
