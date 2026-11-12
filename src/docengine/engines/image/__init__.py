"""image 주 엔진(REQ-ENG-060·061). Pillow·onnxruntime은 parse할 때 읽어 다른 형식의 시작 시간을 늘리지 않는다."""

from typing import ClassVar

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.model import Canonical, FormatCode

ENGINE_NAME = "docengine-image"


class ImageEngine(Engine):
    name = ENGINE_NAME
    version = "1"
    formats: ClassVar[frozenset[FormatCode]] = frozenset({FormatCode.IMAGE})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        from docengine.engines.image.convert import convert
        from docengine.engines.image.ocr import OnnxPageOcr

        return convert(data, OnnxPageOcr.from_environment(), ctx, self.name, self.version)
