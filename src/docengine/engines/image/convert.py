"""그림 파일을 쪽 그림과 OCR 줄로 읽어 정본을 만든다. 문서 모델은 문단뿐이다."""

from __future__ import annotations

import hashlib
import time
from dataclasses import replace

from docengine.engines.base import EngineContext
from docengine.engines.image.decode import open_image
from docengine.engines.image.page_model import PageOcr, PagePicture, page_from_text
from docengine.engines.image.page_structure import page_text_tables_and_headings
from docengine.engines.image.vlm import VlmGate
from docengine.errors import WarningCode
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
    Metadata,
    Page,
    Protection,
    StageTiming,
    WarningRecord,
    id_stability_for,
)
from docengine.view.breakage import page_signals


def convert(data: bytes, ocr: PageOcr, ctx: EngineContext, engine_name: str, engine_version: str) -> Canonical:
    started = time.monotonic()
    image = open_image(data, ctx.guard)
    pages: list[Page] = []
    body: list[Element] = []
    warnings: list[WarningRecord] = []
    vlm_gate = VlmGate()
    if image.dropped_frames:
        message = f"움직이는 그림의 첫 장만 쪽으로 만들고 {image.dropped_frames}장을 뺐다"
        warnings.append(WarningRecord(WarningCode.RENDER_DEGRADED, message, page=1))
    for number, decoded in enumerate(image.pages, start=1):
        picture = PagePicture(
            decoded.upright.width,
            decoded.upright.height,
            decoded.width_pt,
            decoded.height_pt,
            decoded.sha256,
            decoded.media_type,
        )
        runs, read_elements = page_text_tables_and_headings(
            number,
            decoded.upright,
            picture.width_pt / picture.pixel_width,
            picture.height_pt / picture.pixel_height,
            ocr.read_lines(decoded.upright),
        )
        page, elements = page_from_text(number, picture, runs, read_elements)
        ctx.emit_image(decoded.sha256, decoded.stored, decoded.media_type)
        ctx.emit_page(page)
        pages.append(page)
        body.extend(elements)
        warnings.append(WarningRecord(WarningCode.OCR_USED, f"{ocr.name}로 쪽 글을 읽었다", page=number))
        warnings.extend(vlm_gate.warnings_for_page(number))
    canonical = Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=RESULT_VERSION,
        metadata=Metadata(
            format=FormatCode.IMAGE,
            page_count=len(pages),
            protection=Protection(encrypted=False, distribution=False),
            sha256=hashlib.sha256(data).hexdigest(),
        ),
        document=Document(tuple(body), (), (), (), 0.0),
        warnings=tuple(warnings),
        engine_log=EngineLog(
            engines=(
                EngineInfo(EngineRole.MAIN, engine_name, engine_version),
                EngineInfo(EngineRole.OCR, ocr.name, ocr.version),
            ),
            fallback_used=False,
            timings=(StageTiming("convert", round((time.monotonic() - started) * 1000, 1)),),
        ),
        id_stability=id_stability_for(FormatCode.IMAGE),
        breakage=(),
        pages=tuple(pages),
    )
    return replace(canonical, breakage=page_signals(canonical, {}))
