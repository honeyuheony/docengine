"""PDF를 PDFium(pypdfium2)으로 읽어 정본으로 옮긴다(REQ-ENG-020·021·022·023·024·025). 글자층을 못 쓰는 쪽만 OCR 경로로 보낸다."""

from __future__ import annotations

import hashlib
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

import pypdfium2  # type: ignore[import-untyped]
import pypdfium2.raw as pdfium  # type: ignore[import-untyped]

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.image.page_model import OcrLine, PageOcr, insert_in_reading_place
from docengine.engines.image.vlm import VlmGate
from docengine.engines.limits import LimitGuard
from docengine.engines.pdf.furniture import split_furniture
from docengine.engines.pdf.images import PageRaster
from docengine.engines.pdf.objects import page_objects
from docengine.engines.pdf.ocr_route import (
    MEDIA_TYPE as OCR_PICTURE_MEDIA_TYPE,
)
from docengine.engines.pdf.ocr_route import (
    OcrSource,
    load_onnx_ocr,
    read_page_with_ocr,
    text_layer_unusable,
)
from docengine.engines.pdf.page_tree import check_page_tree_cycles
from docengine.engines.pdf.picture_ocr import pictures_to_read, read_pictures
from docengine.engines.pdf.space import page_matrix
from docengine.engines.pdf.stitch import PageStitcher, merge_split_tables, merge_stitched
from docengine.engines.pdf.structure import mark_headings
from docengine.engines.pdf.tables import find_grids, find_rule_bands
from docengine.engines.pdf.text import page_text
from docengine.errors import ErrorCode, ParseError, WarningCode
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
    GlyphRun,
    Metadata,
    Page,
    Protection,
    StageTiming,
    WarningRecord,
    id_stability_for,
)
from docengine.model.grid import check_table_grids
from docengine.view.breakage import page_signals

ENGINE_NAME = "pdfium"
ENGINE_VERSION = str(pypdfium2.PDFIUM_INFO.version)


@dataclass(frozen=True)
class Conversion:
    canonical: Canonical
    #: 그림 SHA-256 → (바이트, media type). 정본의 그림 ref가 가리키는 바이트다.
    images: dict[str, tuple[bytes, str]]


def _open(data: bytes, password: str | None) -> Any:
    try:
        return pypdfium2.PdfDocument(data, password=password)
    except pypdfium2.PdfiumError as error:
        if getattr(error, "err_code", None) == pdfium.FPDF_ERR_PASSWORD:
            raise ParseError(ErrorCode.ENCRYPTED, f"PDF 암호가 없거나 틀렸다: {error}") from error
        raise ParseError(ErrorCode.CORRUPT, f"PDFium이 문서를 읽지 못했다: {error}") from error


def _metadata(document: Any, data: bytes, page_count: int) -> Metadata:
    info = document.get_metadata_dict(skip_empty=True)
    version = document.get_version()
    return Metadata(
        title=info.get("Title"),
        author=info.get("Author"),
        created=info.get("CreationDate"),
        modified=info.get("ModDate"),
        format=FormatCode.PDF,
        format_version=f"{version // 10}.{version % 10}" if version else None,
        page_count=page_count,
        protection=Protection(encrypted=pdfium.FPDF_GetSecurityHandlerRevision(document.raw) != -1, distribution=False),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def _page_warnings(number: int, dropped: list[tuple[str, str]], outside: int, invisible: int) -> list[WarningRecord]:
    records = [
        WarningRecord(WarningCode.RENDER_DEGRADED, f"정본으로 옮기지 못한 {kind}: {reason}", page=number)
        for kind, reason in dropped
    ]
    if outside:
        message = f"쪽 상자 밖으로 완전히 나간 글자 {outside}개를 쪽 모델에서 뺐다"
        records.append(WarningRecord(WarningCode.RENDER_DEGRADED, message, page=number))
    if invisible:
        message = f"보이지 않는 글자(그리기 방식 3·7) {invisible}개를 쪽 모델에서 뺐다"
        records.append(WarningRecord(WarningCode.RENDER_DEGRADED, message, page=number))
    return records


@dataclass(frozen=True)
class _ConvertedPage:
    page: Page
    elements: list[Element]
    images: dict[str, tuple[bytes, str]]
    warnings: list[WarningRecord]
    missing_images: int
    #: 이 쪽을 읽은 OCR. 글자층을 그대로 쓴 쪽은 None이다.
    ocr: PageOcr | None = None
    #: PDFium이 읽은 쪽 글의 글자 수. OCR 쪽은 비어 있다.
    read_letters: Counter[str] = field(default_factory=Counter)
    drawn_total: int = 0
    #: 글자층을 쓴 쪽에서 그림 속 글을 읽은 OCR.
    picture_ocr: PageOcr | None = None


def _letters(text: str) -> Counter[str]:
    return Counter(char for char in unicodedata.normalize("NFKC", text) if not char.isspace() and char != "\ufffe")


def _element_text(element: Element) -> str:
    return " ".join(part for part in (element.text or "", *map(_element_text, element.children)) if part)


def _text_loss_ratio(read_letters: Counter[str], drawn_total: int, kept: Iterable[Element], hidden_total: int) -> float:
    """글자층을 쓴 쪽의 글과 문서 모델의 글을 글자 단위로 맞댄다(REQ-MOD-061). 그리지 않은 글자는 손실로 세지 않는다."""
    if not drawn_total:
        return 0.0
    in_model = _letters(" ".join(map(_element_text, kept)))
    return round(max(sum((read_letters - in_model).values()) - hidden_total, 0) / drawn_total, 6)


def _convert_page(
    page: Any,
    number: int,
    guard: LimitGuard | None,
    ocr_source: OcrSource,
    read_picture_lines: dict[str, list[OcrLine]],
    ocr_images: bool,
) -> _ConvertedPage:
    left, bottom, right, top = page.get_bbox()
    rotation = page.get_rotation()
    width, height = page.get_size()
    matrix = page_matrix(left, bottom, right, top, rotation)
    objects = page_objects(page.raw, page.pdf.raw, matrix, PageRaster(page.render, width, height))
    text_page = page.get_textpage()
    try:
        raw_text = text_page.get_text_range()
        text = page_text(
            text_page.raw,
            matrix,
            number,
            rotation,
            width,
            height,
            find_grids(objects.items),
            find_rule_bands(objects.items),
        )
    finally:
        text_page.close()
    if guard is not None:
        guard.add_records(objects.count + len(text.runs))
    warnings = _page_warnings(number, objects.dropped, text.outside, text.invisible)
    if text_layer_unusable(text, objects):
        ocr = ocr_source.get()
        if ocr is not None:
            read = read_page_with_ocr(page, number, width, height, ocr)
            if guard is not None:
                # 쪽 그림은 문서 끝까지 메모리에 남는다. 이 호출이 OCR 쪽 사이의 시간 상한도 확인한다.
                guard.add_expanded(len(read.picture))
            used = WarningRecord(WarningCode.OCR_USED, f"{ocr.name}로 쪽 글을 읽었다", page=number)
            images = {read.sha256: (read.picture, OCR_PICTURE_MEDIA_TYPE)}
            return _ConvertedPage(read.page, read.elements, images, [used], 0, ocr)
        message = "글자층을 쓸 수 없는데 OCR 모델이나 [image] 묶음이 없어 이 쪽의 글을 읽지 못했다"
        warnings.append(WarningRecord(WarningCode.TEXT_LOSS, message, page=number))
    elements = text.elements
    picture_runs: list[GlyphRun] = []
    picture_ocr: PageOcr | None = None
    glyph_points = [(run.x[i], run.baseline_y) for run in text.runs for i in range(len(run.x))]
    pictures = pictures_to_read(objects.items, glyph_points) if ocr_images else []
    if pictures:
        ocr = ocr_source.get()
        if ocr is None:
            message = f"OCR 모델이나 [image] 묶음이 없어 그림 {len(pictures)}개 속의 글을 읽지 못했다"
            warnings.append(WarningRecord(WarningCode.TEXT_LOSS, message, page=number))
        else:
            read_text = read_pictures(page, number, width, height, pictures, glyph_points, ocr, read_picture_lines)
            picture_runs = read_text.runs
            if picture_runs:
                picture_ocr = ocr
                warnings.append(WarningRecord(WarningCode.OCR_USED, f"{ocr.name}로 그림 속 글을 읽었다", page=number))
            elements = insert_in_reading_place(elements, read_text.elements)
    # 정본에는 글자와 객체의 앞뒤 차례가 없다. 글자를 위에 둬야 면에 가려 글이 사라지지 않는다.
    converted = Page(number, round(width, 3), round(height, 3), (*objects.items, *text.runs, *picture_runs))
    missing_images = sum(kind in ("그림", "셰이딩") for kind, _ in objects.dropped)
    expected = _letters(raw_text)
    # 쪽 밖과 보이지 않는 글자는 그려지지 않으므로 뺀다. 경고에 수가 남는다.
    drawn_total = max(sum(expected.values()) - text.outside - text.invisible, 0)
    return _ConvertedPage(
        converted,
        elements,
        objects.images,
        warnings,
        missing_images,
        read_letters=expected,
        drawn_total=drawn_total,
        picture_ocr=picture_ocr,
    )


def convert(
    data: bytes,
    password: str | None = None,
    guard: LimitGuard | None = None,
    emit_page: Callable[[Page], None] | None = None,
    load_ocr: Callable[[], PageOcr] = load_onnx_ocr,
    emit_image: Callable[[str, bytes, str], None] | None = None,
    ocr_images: bool = True,
) -> Conversion:
    """emit_page를 주면 끝낸 쪽부터 쪽 순서대로 넘긴다. emit_image를 주면 Conversion.images는 비어 있다."""
    started = time.monotonic()
    document = _open(data, password)
    read_done = time.monotonic()
    pages: list[Page] = []
    elements: list[Element] = []
    images: dict[str, tuple[bytes, str]] = {}
    emitted_refs: set[str] = set()
    warnings: list[WarningRecord] = []
    missing_images: dict[int, int] = {}
    read_letters: Counter[str] = Counter()
    drawn_total = 0
    ocr_source = OcrSource(load_ocr)
    ocr_used: PageOcr | None = None
    read_picture_lines: dict[str, list[OcrLine]] = {}
    stitcher = PageStitcher()
    vlm_gate = VlmGate()
    try:
        page_count = len(document)
        if guard is not None:
            guard.check_pages(page_count)
        check_page_tree_cycles(data, guard)
        for index in range(page_count):
            number = index + 1
            page = document[index]
            try:
                converted = _convert_page(page, number, guard, ocr_source, read_picture_lines, ocr_images)
            finally:
                page.close()
            if converted.ocr is None:
                stitched_page, stitched_elements = stitcher.stitch(converted.page, converted.elements)
                converted = replace(converted, page=stitched_page, elements=stitched_elements)
            else:
                stitcher.forget_tail()
                warnings.extend(vlm_gate.warnings_for_page(number))
            pages.append(converted.page)
            elements.extend(converted.elements)
            if emit_image is None:
                images.update(converted.images)
            else:
                # 쪽 SVG의 href가 그림의 media type을 쓰므로 그림이 쪽보다 먼저 넘어가야 한다.
                # 넘긴 그림의 바이트를 들고 있으면 스캔 문서에서 쪽당 약 1MB씩 메모리가 는다(측정함).
                for ref, (image, media_type) in converted.images.items():
                    if ref not in emitted_refs:
                        emit_image(ref, image, media_type)
                        emitted_refs.add(ref)
            warnings.extend(converted.warnings)
            missing_images[number] = converted.missing_images
            read_letters.update(converted.read_letters)
            drawn_total += converted.drawn_total
            ocr_used = converted.ocr or converted.picture_ocr or ocr_used
            if emit_page is not None:
                emit_page(converted.page)
        metadata = _metadata(document, data, len(pages))
    except pypdfium2.PdfiumError as error:
        raise ParseError(ErrorCode.CORRUPT, f"PDFium이 쪽을 읽지 못했다: {error}") from error
    finally:
        document.close()
    # 제목 판단 전에 나눠야 머리말이 본문 크기 계산과 제목에 들어가지 않는다.
    page_heights = {page.page: page.height for page in pages}
    body, furniture = split_furniture(merge_stitched(elements), page_heights)
    body = merge_split_tables(body, page_heights)
    # 쪽마다 격자 자리를 막아도, 쪽을 넘어 이은 표는 쪽 수만큼 자리가 늘어난다.
    check_table_grids(Document(tuple(body), tuple(furniture), (), (), 0.0), guard.grids if guard is not None else None)
    hidden_total = sum(read_letters.values()) - drawn_total
    text_loss = _text_loss_ratio(read_letters, drawn_total, (*body, *furniture), hidden_total)
    layout_done = time.monotonic()
    canonical = Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=RESULT_VERSION,
        metadata=metadata,
        document=Document(
            body=tuple(mark_headings(body)),
            furniture=tuple(furniture),
            notes=(),
            key_values=(),
            text_loss_ratio=text_loss,
        ),
        warnings=tuple(warnings),
        engine_log=EngineLog(
            engines=(
                EngineInfo(EngineRole.MAIN, ENGINE_NAME, ENGINE_VERSION),
                *(() if ocr_used is None else (EngineInfo(EngineRole.OCR, ocr_used.name, ocr_used.version),)),
            ),
            fallback_used=False,
            timings=(
                StageTiming("read", round((read_done - started) * 1000, 1)),
                StageTiming("layout", round((layout_done - read_done) * 1000, 1)),
                StageTiming("convert", round((time.monotonic() - layout_done) * 1000, 1)),
            ),
        ),
        id_stability=id_stability_for(FormatCode.PDF),
        breakage=(),
        pages=tuple(pages),
    )
    return Conversion(replace(canonical, breakage=page_signals(canonical, missing_images)), images)


class PdfEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.PDF})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        return convert(
            data, options.password, ctx.guard, ctx.emit_page, emit_image=ctx.emit_image, ocr_images=options.ocr_images
        ).canonical
