"""형식 엔진 공통 계약: 서명 판별, 상한, 암호 확인, 별도 프로세스 실행(REQ-ENG-001~007)."""

import importlib.util
from dataclasses import dataclass

from docengine.engines.base import REGISTRY, Engine, EngineContext, EngineOptions, EngineRegistry, interface_problems
from docengine.engines.detect import (
    EXTENSIONS,
    Detection,
    TextEncoding,
    decode_text,
    detect,
    detect_encoding,
    require_password,
)
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, Limits
from docengine.engines.worker import CappedCall, EngineRun, Finish
from docengine.errors import WarningCode
from docengine.model import WarningRecord

__all__ = [
    "DEFAULT_LIMITS",
    "EXTENSIONS",
    "REGISTRY",
    "CappedCall",
    "Detection",
    "Engine",
    "EngineContext",
    "EngineOptions",
    "EngineRegistry",
    "EngineRun",
    "Finish",
    "LimitGuard",
    "Limits",
    "PreparedRun",
    "TextEncoding",
    "decode_text",
    "detect",
    "detect_encoding",
    "interface_problems",
    "prepare_run",
    "require_password",
    "run",
]


@dataclass(frozen=True)
class PreparedRun:
    engine: Engine
    data: bytes
    options: EngineOptions
    limits: Limits
    detection: Detection
    warnings: tuple[WarningRecord, ...]


def prepare_run(
    data: bytes,
    filename: str | None = None,
    options: EngineOptions | None = None,
    registry: EngineRegistry = REGISTRY,
) -> PreparedRun:
    """서명 판별·암호 확인·주 엔진과 상한 조회를 묶는다."""
    resolved = options or EngineOptions()
    detection = detect(data, filename)
    require_password(detection, resolved.password)
    engine = registry.main_engine(detection.format)
    limits = resolved.limits or DEFAULT_LIMITS[detection.format]
    warnings: tuple[WarningRecord, ...] = ()
    if detection.extension_mismatch:
        message = f"파일 이름 {filename}의 확장자와 달리 서명은 {detection.format} 형식이라 서명을 따른다"
        warnings = (WarningRecord(WarningCode.EXTENSION_MISMATCH, message),)
    return PreparedRun(engine, data, resolved, limits, detection, warnings)


def run(
    data: bytes,
    filename: str | None = None,
    options: EngineOptions | None = None,
    registry: EngineRegistry = REGISTRY,
    finish: Finish | None = None,
    deliver_canonical: bool = True,
) -> EngineRun:
    """finish를 주면 엔진 프로세스가 정본을 만든 뒤 같은 메모리 상한 아래에서 finish(정본, 그림 표)까지 돌린다."""
    prepared = prepare_run(data, filename, options, registry)
    return EngineRun(
        prepared.engine,
        prepared.data,
        prepared.options,
        prepared.limits,
        prepared.detection,
        prepared.warnings,
        finish,
        deliver_canonical,
    )


def _image_extra_installed() -> bool:
    """실제로 import하지 않고 찾기만 한다. onnxruntime import가 다른 형식의 시작 시간을 늘리기 때문이다."""
    try:
        return all(importlib.util.find_spec(name) is not None for name in ("numpy", "onnxruntime", "PIL"))
    except ModuleNotFoundError:
        # 설치 묶음을 막은 환경은 찾기 단계에서 이 오류를 올린다. 없는 경우와 같게 다룬다.
        return False


def _md_extra_installed() -> bool:
    try:
        return importlib.util.find_spec("markdown_it") is not None
    except ModuleNotFoundError:
        # 설치 묶음을 막은 환경은 찾기 단계에서 이 오류를 올린다. 없는 경우와 같게 다룬다.
        return False


def _register_installed_engines() -> None:
    # 외부 패키지가 필요 없는 엔진은 hwp 설치 묶음 유무와 상관없이 등록한다.
    from docengine.engines.csv_engine import CsvEngine
    from docengine.engines.docx import DocxEngine
    from docengine.engines.html_engine import HtmlEngine
    from docengine.engines.odf import OdfEngine
    from docengine.engines.pptx import PptxEngine
    from docengine.engines.txt_engine import TxtEngine
    from docengine.engines.xlsx import XlsxEngine

    REGISTRY.register(CsvEngine())
    REGISTRY.register(DocxEngine())
    REGISTRY.register(HtmlEngine())
    REGISTRY.register(OdfEngine())
    REGISTRY.register(PptxEngine())
    REGISTRY.register(TxtEngine())
    REGISTRY.register(XlsxEngine())
    from docengine.engines.render import any_backend_configured

    if any_backend_configured():
        # LibreOffice가 없으면 doc·ppt·xls는 MISSING_COMPONENT로 남는다(REQ-ENG-001·045).
        from docengine.engines.render.converted import ConvertedEngine

        REGISTRY.register(ConvertedEngine())
    if _md_extra_installed():
        # [md] 설치 묶음이 없으면 md는 MISSING_COMPONENT로 남는다(REQ-ENG-001).
        from docengine.engines.md_engine import MdEngine

        REGISTRY.register(MdEngine())
    try:
        from docengine.engines.hwp import HwpEngine

        # hwpx 읽기 코드는 hwp 패키지의 문단 글 규칙을 쓰므로 같은 [hwp] 설치 묶음이 있어야 import된다.
        from docengine.engines.hwpx import HwpxEngine
    except ModuleNotFoundError as error:
        if error.name not in {"olefile", "cryptography"}:
            raise
        # [hwp] 설치 묶음이 없으면 hwp5·hwpx는 MISSING_COMPONENT로 남는다(REQ-ENG-001).
    else:
        REGISTRY.register(HwpEngine())
        REGISTRY.register(HwpxEngine())
    if _image_extra_installed():
        # [image] 설치 묶음이 없으면 image는 MISSING_COMPONENT로 남는다(REQ-ENG-001).
        from docengine.engines.image import ImageEngine

        REGISTRY.register(ImageEngine())
    try:
        from docengine.engines.pdf import PdfEngine
    except ModuleNotFoundError as error:
        if error.name is None or not error.name.startswith("pypdfium2"):
            raise
    else:
        REGISTRY.register(PdfEngine())


_register_installed_engines()
