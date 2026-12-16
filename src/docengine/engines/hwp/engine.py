"""hwp5 문서를 binary로 읽고 hwp_layout으로 그려 정본 하나로 옮긴다. 엔진 기록 이름(ENGINE_NAME)은 옮기기 전 그대로다."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.hwp.binary import (
    HWP_CORE_VERSION,
    CorruptFileError,
    DrmProtectedError,
    HwpDocument,
    LimitExceededError,
    PasswordRequiredError,
    ReaHwpError,
    UnsupportedFormatError,
    WrongPasswordError,
)
from docengine.engines.hwp.document import TreeBuilder, anchors_of, freeze
from docengine.engines.hwp.figures import collect_figures
from docengine.engines.hwp.pages import DocumentCache, LinePiece, convert_page
from docengine.engines.hwp.picture_ocr import OcrLoader, PictureReader, load_onnx_ocr, with_picture_text
from docengine.engines.hwp_layout import Page as ScenePage
from docengine.engines.hwp_layout import RenderOptions, render_pages
from docengine.engines.limits import LimitGuard
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    TEXT_BLOCK_KINDS,
    Box,
    Canonical,
    Document,
    EngineInfo,
    EngineLog,
    EngineRole,
    FormatCode,
    IdStability,
    Metadata,
    Page,
    Protection,
    StageTiming,
    WarningRecord,
    iter_all_elements,
)
from docengine.model.grid import check_table_grids
from docengine.view.breakage import page_signals

ENGINE_NAME = "rea-hwp"
_ERROR_CODES: tuple[tuple[type[ReaHwpError], ErrorCode], ...] = (
    (PasswordRequiredError, ErrorCode.ENCRYPTED),
    (WrongPasswordError, ErrorCode.ENCRYPTED),
    (DrmProtectedError, ErrorCode.ENCRYPTED),
    (LimitExceededError, ErrorCode.LIMIT_EXCEEDED),
    (UnsupportedFormatError, ErrorCode.UNSUPPORTED_FORMAT),
    (CorruptFileError, ErrorCode.CORRUPT),
)


@dataclass(frozen=True)
class Conversion:
    canonical: Canonical
    #: 그림 SHA-256 → (바이트, media type). 정본의 그림 ref가 가리키는 바이트다.
    images: dict[str, tuple[bytes, str]]


def _parse_error(error: ReaHwpError) -> ParseError:
    code = next((code for kind, code in _ERROR_CODES if isinstance(error, kind)), ErrorCode.CORRUPT)
    return ParseError(code, f"rea-hwp가 문서를 읽지 못했다: {type(error).__name__}: {error}")


def convert(
    data: bytes,
    password: str | None = None,
    guard: LimitGuard | None = None,
    emit_page: Callable[[Page], None] | None = None,
    emit_image: Callable[[str, bytes, str], None] | None = None,
    ocr_images: bool = True,
    load_ocr: OcrLoader = load_onnx_ocr,
    picture_layout: bool = False,
    ocr_furniture_pictures: bool = True,
) -> Conversion:
    """emit_page를 주면 hwp_layout이 끝낸 쪽부터 쪽 순서대로 넘긴다. 요소 트리는 그 쪽에 필요한 데까지만 앞서 만든다."""
    started = time.monotonic()
    try:
        document = HwpDocument.open(data, password)
        if guard is not None:
            guard.add_records(sum(len(stream.stream.records) for stream in document.record_streams))
    except ReaHwpError as error:
        raise _parse_error(error) from error
    read_done = time.monotonic()
    builder = TreeBuilder(document)
    pages: list[Page] = []
    line_boxes: dict[str, dict[int, list[Box]]] = {}
    cell_boxes: dict[str, dict[int, list[Box]]] = {}
    drawn_boxes: dict[str, dict[int, list[Box]]] = {}
    line_pieces: dict[str, list[LinePiece]] = {}
    drawn: dict[str, int] = {}
    images: dict[str, tuple[bytes, str]] = {}
    cache = DocumentCache()
    warnings: list[WarningRecord] = []
    missing_images: dict[int, int] = {}
    pictures = PictureReader(
        load_ocr, layout=picture_layout, skip_furniture=None if ocr_furniture_pictures else builder.in_furniture
    )

    def add_page(scene: ScenePage) -> None:
        converted = convert_page(scene, builder.element_of, builder.cell_of, cache)
        page = converted.page
        if ocr_images:
            if guard is not None:
                guard.check_time()
            picture_runs = pictures.read_page(page, {**images, **converted.images})
            if picture_runs:
                page = replace(page, items=(*page.items, *picture_runs))
        pages.append(page)
        for element, boxes in converted.line_boxes.items():
            line_boxes.setdefault(element, {})[scene.number] = boxes
        for element, boxes in converted.cell_boxes.items():
            cell_boxes.setdefault(element, {})[scene.number] = boxes
        for element, boxes in converted.drawn_boxes.items():
            drawn_boxes.setdefault(element, {})[scene.number] = boxes
        for element, pieces in converted.lines.items():
            line_pieces.setdefault(element, []).extend(pieces)
        for element, count in converted.drawn_chars.items():
            drawn[element] = drawn.get(element, 0) + count
        if emit_image is not None:
            # 쪽 SVG의 href가 그림의 media type을 쓰므로 그림이 쪽보다 먼저 넘어가야 한다.
            for ref, (image, media_type) in converted.images.items():
                if ref not in images:
                    emit_image(ref, image, media_type)
        images.update(converted.images)
        dropped_images = sum(kind == "image" for kind, _ in converted.dropped)
        missing_images[scene.number] = len(scene.missing) + dropped_images
        warnings.extend(
            WarningRecord(
                WarningCode.UNSUPPORTED_CONTROL, f"그리지 못한 개체 {missing.kind}: {missing.reason}", page=scene.number
            )
            for missing in scene.missing
        )
        warnings.extend(
            WarningRecord(WarningCode.RENDER_DEGRADED, f"정본으로 옮기지 못한 {kind}: {reason}", page=scene.number)
            for kind, reason in converted.dropped
        )
        if emit_page is not None:
            emit_page(page)

    try:
        # 쪽마다 add_page가 요소 트리를 앞서 만들므로 트리를 읽다 난 binary 오류도 여기서 나온다.
        render_pages(document, options=RenderOptions.from_environment(), on_page=add_page)
        layout_done = time.monotonic()
        tree = builder.build()
    except ReaHwpError as error:
        raise _parse_error(error) from error
    anchors = anchors_of([*tree.body, *tree.furniture, *tree.notes], line_boxes, cell_boxes, drawn_boxes)
    body = Document(
        body=tuple(freeze(node, anchors, line_pieces) for node in tree.body),
        furniture=tuple(freeze(node, anchors, line_pieces) for node in tree.furniture),
        notes=tuple(freeze(node, anchors, line_pieces) for node in tree.notes),
        key_values=(),
        text_loss_ratio=0.0,
    )
    # 표 레코드의 행·열 수와 칸 병합 크기는 파일에 적힌 UINT16 그대로라, 뒤에서 격자를 만들기 전에 막는다.
    check_table_grids(body, guard.grids if guard is not None else None)
    warnings.extend(_unmapped_pua(body))
    if pictures.skipped_for_no_model:
        message = f"OCR 모델이나 [image] 묶음이 없어 그림 {len(pictures.skipped_for_no_model)}개 속의 글을 읽지 못했다"
        warnings.append(WarningRecord(WarningCode.TEXT_LOSS, message))
    if pictures.undecodable:
        message = f"그림 {len(pictures.undecodable)}개를 풀지 못해 OCR로 읽지 못했다"
        warnings.append(WarningRecord(WarningCode.TEXT_LOSS, message))
    if pictures.used and pictures.ocr is not None:
        warnings.append(WarningRecord(WarningCode.OCR_USED, f"{pictures.ocr.name}로 그림 속 글을 읽었다"))
    header = document.header
    # 그림 속 글은 조판이 그린 글이 아니므로 글 손실률을 계산한 뒤에 붙인다.
    finished = with_picture_text(_with_text_loss(body, drawn), pictures.children)
    canonical = Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=RESULT_VERSION,
        metadata=Metadata(
            format=FormatCode.HWP5,
            format_version=".".join(str(part) for part in header.version),
            page_count=len(pages),
            protection=Protection(encrypted=header.password_protected, distribution=header.distributed),
            sha256=hashlib.sha256(data).hexdigest(),
        ),
        document=finished,
        warnings=tuple(warnings),
        engine_log=EngineLog(
            engines=(
                EngineInfo(EngineRole.MAIN, ENGINE_NAME, HWP_CORE_VERSION),
                *(
                    (EngineInfo(EngineRole.OCR, pictures.ocr.name, pictures.ocr.version),)
                    if pictures.used and pictures.ocr is not None
                    else ()
                ),
            ),
            fallback_used=False,
            timings=(
                StageTiming("read", round((read_done - started) * 1000, 1)),
                StageTiming("layout", round((layout_done - read_done) * 1000, 1)),
                StageTiming("convert", round((time.monotonic() - layout_done) * 1000, 1)),
            ),
        ),
        id_stability=IdStability.SOURCE,
        breakage=(),
        pages=tuple(pages),
        figures=collect_figures(pages, images, finished, pictures.texts if ocr_images else None),
    )
    canonical = replace(canonical, breakage=page_signals(canonical, missing_images))
    return Conversion(canonical, images)


def _unmapped_pua(document: Document) -> list[WarningRecord]:
    """변환표(hwp_layout plain_text)로 바꾸지 못하고 글에 남은 PUA 글자를 요소마다 경고한다(REQ-ENG-016)."""
    records = []
    for element in iter_all_elements(document):
        left = sorted({char for char in element.text or "" if _is_pua(char)})
        if left:
            listed = ", ".join(f"U+{ord(char):04X}" for char in left)
            records.append(WarningRecord(WarningCode.PUA_UNMAPPED, f"변환표에 없는 PUA 글자 {listed}", element.id))
    return records


def _is_pua(char: str) -> bool:
    code = ord(char)
    return 0xE000 <= code <= 0xF8FF or 0xF0000 <= code <= 0x10FFFD


def _with_text_loss(document: Document, drawn: dict[str, int]) -> Document:
    """본문·각주 문단의 공백 아닌 글자 중 쪽에 그리지 못한 비율. 머리말·꼬리말은 쪽마다 되풀이되므로 세지 않는다."""
    expected = 0
    painted = 0
    for element in iter_all_elements(Document(document.body, (), document.notes, (), 0.0)):
        if element.text and element.kind in TEXT_BLOCK_KINDS:
            count = sum(1 for char in element.text if not char.isspace())
            expected += count
            # 문단 번호·자동 번호처럼 글에 없는 글자도 그려지므로 문단마다 글자 수를 넘지 않게 센다.
            painted += min(drawn.get(element.id, 0), count)
    ratio = max(0.0, 1.0 - painted / expected) if expected else 0.0
    return Document(document.body, document.furniture, document.notes, document.key_values, round(ratio, 6))


class HwpEngine(Engine):
    name = ENGINE_NAME
    version = HWP_CORE_VERSION
    formats = frozenset({FormatCode.HWP5})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        return convert(
            data,
            options.password,
            ctx.guard,
            ctx.emit_page,
            ctx.emit_image,
            ocr_images=options.ocr_images,
            picture_layout=options.picture_layout,
            ocr_furniture_pictures=options.ocr_furniture_pictures,
        ).canonical
