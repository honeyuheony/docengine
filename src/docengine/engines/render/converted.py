"""doc·ppt·xls를 조판 백엔드로 OOXML로 바꾼 뒤 OOXML 엔진을 적용한다(REQ-ENG-045). 변환기 판과 CONVERTED 경고를 남긴다."""

import hashlib
import io
import re
import zipfile
from dataclasses import replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.detect import Detection
from docengine.engines.docx import DocxEngine
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, limit_exceeded_by_time
from docengine.engines.pptx import PptxEngine
from docengine.engines.render.backends import (
    DEFAULT_TIMEOUT_SECONDS,
    PROCESS_GRACE_SECONDS,
    LibreOfficeBackend,
    RenderFailed,
)
from docengine.engines.xlsx import XlsxEngine
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, EngineInfo, EngineRole, FormatCode, IdStability, WarningRecord

ENGINE_NAME = "docengine-converted"
ENGINE_VERSION = "1"
_TARGETS: dict[FormatCode, tuple[str, str, FormatCode, Engine]] = {
    FormatCode.DOC: (".doc", "docx", FormatCode.DOCX, DocxEngine()),
    FormatCode.PPT: (".ppt", "pptx", FormatCode.PPTX, PptxEngine()),
    FormatCode.XLS: (".xls", "xlsx", FormatCode.XLSX, XlsxEngine()),
}
_APP_VERSION = re.compile(rb"LibreOffice/([0-9][0-9.]*)")


def _converter_version(converted: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(converted)) as archive:
            match = _APP_VERSION.search(archive.read("docProps/app.xml"))
    except (zipfile.BadZipFile, KeyError):
        return "unknown"
    return match.group(1).rstrip(b".").decode("ascii") if match else "unknown"


class ConvertedEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset(_TARGETS)

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        source_format = ctx.detection.format
        extension, target, target_format, engine = _TARGETS[source_format]
        # 변환 프로세스는 시간 상한에 PROCESS_GRACE_SECONDS를 더해 기다리므로 그만큼 빼야 감시기 상한 안에서 끝난다.
        timeout = min(DEFAULT_TIMEOUT_SECONDS, max(ctx.guard.remaining_seconds() - PROCESS_GRACE_SECONDS, 1.0))
        try:
            converted = LibreOfficeBackend().convert_binary(data, extension, target, timeout)
        except RenderFailed as error:
            if ctx.guard.remaining_seconds() <= PROCESS_GRACE_SECONDS:
                raise limit_exceeded_by_time(ctx.guard.limits) from error
            raise ParseError(
                ErrorCode.MISSING_COMPONENT, f"{source_format}를 {target}로 바꾸지 못했다: {error}"
            ) from error
        if options.limits is None:
            # 기록 수 상한은 형식마다 측정했다(limits.py). 바꾼 OOXML을 읽는 동안은 그 형식의 상한을 쓰고, 시간은 남은 만큼만 준다.
            limits = replace(DEFAULT_LIMITS[target_format], max_seconds=ctx.guard.remaining_seconds())
            ctx.guard = LimitGuard(limits)
        ctx.guard.add_expanded(len(converted))
        ctx.detection = Detection(target_format)
        canonical = engine.parse(converted, options, ctx)
        message = f"LibreOffice로 {source_format}를 {target}로 바꾼 뒤 읽었다"
        return replace(
            canonical,
            metadata=replace(canonical.metadata, format=source_format, sha256=hashlib.sha256(data).hexdigest()),
            warnings=(WarningRecord(WarningCode.CONVERTED, message), *canonical.warnings),
            engine_log=replace(
                canonical.engine_log,
                engines=(
                    *canonical.engine_log.engines,
                    EngineInfo(EngineRole.CONVERTER, "libreoffice", _converter_version(converted)),
                ),
            ),
            id_stability=IdStability.CONVERTED,
        )
