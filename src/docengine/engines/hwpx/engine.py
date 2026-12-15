"""hwpx 주 엔진(REQ-ENG-013). hwpx 조판 엔진이 없어 쪽 모델 없이 문서 모델과 흐름 보기만 낸다."""

from dataclasses import replace

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import flow_canonical, flow_element
from docengine.engines.hwpx.document import HwpxNode, read_tree
from docengine.errors import WarningCode
from docengine.model import Canonical, Element, FormatCode, HeadingInfo, WarningRecord

ENGINE_NAME = "docengine-hwpx"
ENGINE_VERSION = "1"
#: 조판 백엔드가 모두 실패한 오피스 문서와 같은 경고 코드를 쓴다. 쪽 보기가 없다는 뜻이 같기 때문이다.
NO_PAGES = WarningRecord(WarningCode.RENDER_DEGRADED, "hwpx 조판 엔진이 없어 쪽 모델 없이 흐름 보기만 낸다")


def _element(node: HwpxNode) -> Element:
    heading = (
        HeadingInfo(node.heading_level, node.heading_source) if node.heading_level and node.heading_source else None
    )
    return flow_element(
        node.id,
        node.kind,
        node.text,
        children=tuple(_element(child) for child in node.children),
        heading=heading,
        table=node.table,
        cell=node.cell,
        image_ref=node.image_ref,
    )


class HwpxEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.HWPX})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        tree = read_tree(data, ctx.guard, ctx.emit_image)
        canonical = flow_canonical(data, FormatCode.HWPX, self.name, self.version, tuple(map(_element, tree.body)))
        document = replace(
            canonical.document,
            furniture=tuple(map(_element, tree.furniture)),
            notes=tuple(map(_element, tree.notes)),
        )
        return replace(canonical, document=document, warnings=(NO_PAGES,))
