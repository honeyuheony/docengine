"""hwpx 주 엔진(REQ-ENG-013). 문서 모델은 XML에서 읽고, 쪽 모델은 hwp5 레코드로 옮겨 한글 쪽 조판으로 만든다."""

import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from xml.etree import ElementTree

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import flow_canonical, flow_element
from docengine.engines.hwp.binary import HWP_CORE_VERSION
from docengine.engines.hwp.document import anchors_of, glyph_map_of
from docengine.engines.hwp.engine import ENGINE_NAME as LAYOUT_ENGINE_NAME
from docengine.engines.hwp.engine import with_breakage
from docengine.engines.hwp.pages import LinePiece, PageCollector, with_text_loss
from docengine.engines.hwp_layout import Page as ScenePage
from docengine.engines.hwp_layout import RenderOptions, render_pages
from docengine.engines.hwpx.document import HwpxNode, HwpxSource, open_hwpx, read_source
from docengine.engines.hwpx.hwp_document import synthesize
from docengine.engines.hwpx.owpml_values import integer
from docengine.engines.hwpx.record_writer import SynthesisTooLarge
from docengine.engines.limits import (
    HWPX_LAYOUT_CHARS_PER_PARAGRAPH,
    HWPX_LAYOUT_LARGE_LETTER_PT,
    HWPX_LAYOUT_MAX_CHARS,
)
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import (
    Anchor,
    Canonical,
    Element,
    EngineInfo,
    EngineRole,
    FormatCode,
    HeadingInfo,
    WarningRecord,
)

ENGINE_NAME = "docengine-hwpx"
ENGINE_VERSION = "1"
#: 조판 백엔드가 모두 실패한 오피스 문서와 같은 경고 코드를 쓴다. 쪽 보기가 없다는 뜻이 같기 때문이다.
_NO_PAGES = "hwpx를 조판하지 못해 쪽 모델 없이 흐름 보기만 낸다"
_NO_PAGE_DEFINITION = "구역에 쪽 정의(hp:pagePr)가 없어 쪽 크기를 알 수 없다"


@dataclass
class _Layout:
    """조판 결과. collected가 None이면 쪽을 만들지 못했고 reason이 그 이유다."""

    collected: PageCollector | None
    reason: str = ""
    #: 대응 레코드가 없어 쪽에 그리지 않은 개체의 (요소 이름, 수).
    unsupported: tuple[tuple[str, int], ...] = ()


def _letter_weights(header: ElementTree.Element) -> dict[str, float]:
    """글자 모양 id → 글자 하나를 몇 자로 셀지. 큰 글자는 쪽 깨짐 신호가 글자 상자 넓이만큼 격자를 돌아 넓이에 비례해 센다."""
    weights: dict[str, float] = {}
    for shape in header.iter("charPr"):
        relative = shape.find("relSz")
        percents = [integer(relative, language, 100) for language in relative.attrib] if relative is not None else [100]
        points = integer(shape, "height", 1000) / 100 * max(percents, default=100) / 100
        weights[shape.get("id", "")] = max(1.0, (points / HWPX_LAYOUT_LARGE_LETTER_PT) ** 2)
    return weights


def _too_large_to_lay_out(source: HwpxSource) -> str:
    """조판 시간·메모리가 문단 수와 글자 수에 비례하므로 그 둘로 크기를 본다. 기준 안이면 빈 문자열, 넘으면 이유다."""
    weights = _letter_weights(source.header)
    paragraphs = chars = 0
    weighted = 0.0
    for _, root in source.sections:
        for element in root.iter():
            if element.tag == "p":
                paragraphs += 1
            elif element.tag == "run":
                letters = sum(len(text) for child in element if child.tag == "t" for text in child.itertext())
                chars += letters
                weighted += letters * weights.get(element.get("charPrIDRef", ""), 1.0)
    size = round(weighted) + paragraphs * HWPX_LAYOUT_CHARS_PER_PARAGRAPH
    if size <= HWPX_LAYOUT_MAX_CHARS:
        return ""
    return (
        f"문서가 커서 조판하지 않는다(문단 {paragraphs:,}개·글자 {chars:,}자, "
        f"글자 환산 크기 {size:,} > 기준 {HWPX_LAYOUT_MAX_CHARS:,})"
    )


def _lay_out(archive: zipfile.ZipFile, source: HwpxSource, ctx: EngineContext) -> _Layout:
    """hwp5 레코드로 옮겨 조판한다. 쪽은 끝까지 조판한 뒤에만 돌려주므로 중간에 실패하면 흐름 보기로 돌아갈 수 있다."""
    if too_large := _too_large_to_lay_out(source):
        return _Layout(None, too_large)
    try:
        synthesized = synthesize(archive, ctx.guard, source)
        if not synthesized.has_page_definition:
            return _Layout(None, _NO_PAGE_DEFINITION)
        node_ids = source.node_ids

        def element_of(located: str) -> str | None:
            element = synthesized.located.get(located)
            return node_ids.get(id(element)) if element is not None else None

        def cell_of(located: str) -> str | None:
            cell = synthesized.cell_firsts.get(located)
            return node_ids.get(id(cell)) if cell is not None else None

        collected = PageCollector(element_of, cell_of)

        def add_page(scene: ScenePage) -> None:
            ctx.guard.check_time()
            converted = collected.convert(scene)
            collected.keep(scene, converted, converted.page)
            ctx.guard.check_pages(len(collected.pages))

        render_pages(synthesized.document, options=RenderOptions.from_environment(), on_page=add_page)
    except MemoryError:
        raise
    except ParseError as error:
        # 상한·시간 초과는 문서 전체의 실패다. 조판만 읽는 부품(version.xml, 바탕쪽)이 깨진 것은 흐름 보기로 낸다.
        if error.code in (ErrorCode.LIMIT_EXCEEDED, ErrorCode.TIMEOUT):
            raise
        return _Layout(None, str(error))
    except SynthesisTooLarge as error:
        return _Layout(None, str(error))
    except Exception as error:  # noqa: BLE001 - 조판만 못 한 문서는 읽은 문서 모델을 버리지 않고 흐름 보기로 낸다(경고에 이유를 남김).
        return _Layout(None, f"{type(error).__name__}: {error}")
    return _Layout(collected, unsupported=tuple(sorted(synthesized.unsupported.items())))


def _element(
    node: HwpxNode, anchors: Mapping[str, Sequence[Anchor]], lines: Mapping[str, Sequence[LinePiece]]
) -> Element:
    heading = (
        HeadingInfo(node.heading_level, node.heading_source) if node.heading_level and node.heading_source else None
    )
    element = flow_element(
        node.id,
        node.kind,
        node.text,
        children=tuple(_element(child, anchors, lines) for child in node.children),
        heading=heading,
        table=node.table,
        cell=node.cell,
        image_ref=node.image_ref,
    )
    placed = tuple(anchors.get(node.id, ()))
    pieces = lines.get(node.id)
    if not placed and not pieces:
        return element
    glyph_map = glyph_map_of(node.text, pieces, node.control_points) if node.text and pieces else ()
    return replace(element, anchors=placed, glyph_map=glyph_map)


class HwpxEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.HWPX})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        emitted: set[str] = set()

        def emit_image(ref: str, image: bytes, media_type: str) -> None:
            if ref not in emitted:
                emitted.add(ref)
                ctx.emit_image(ref, image, media_type)

        with open_hwpx(data, ctx.guard) as archive:
            source = read_source(archive, ctx.guard, emit_image)
            layout = _lay_out(archive, source, ctx)
        tree = source.tree
        collected = layout.collected
        anchors: dict[str, list[Anchor]] = {}
        lines: Mapping[str, Sequence[LinePiece]] = {}
        if collected is not None:
            roots = [*tree.body, *tree.furniture, *tree.notes]
            anchors = anchors_of(roots, collected.line_boxes, collected.cell_boxes, collected.drawn_boxes)
            lines = collected.line_pieces
        canonical = flow_canonical(
            data, FormatCode.HWPX, self.name, self.version, tuple(_element(node, anchors, lines) for node in tree.body)
        )
        document = replace(
            canonical.document,
            furniture=tuple(_element(node, anchors, lines) for node in tree.furniture),
            notes=tuple(_element(node, anchors, lines) for node in tree.notes),
        )
        if collected is None:
            warning = WarningRecord(WarningCode.RENDER_DEGRADED, f"{_NO_PAGES}: {layout.reason}")
            return replace(canonical, document=document, warnings=(warning,))
        # 쪽 SVG의 href가 그림의 media type을 쓰므로 그림이 쪽보다 먼저 넘어가야 한다.
        for ref, (image, media_type) in collected.images.items():
            emit_image(ref, image, media_type)
        for page in collected.pages:
            ctx.emit_page(page)
        warnings = [
            *collected.warnings,
            *(
                WarningRecord(WarningCode.UNSUPPORTED_CONTROL, f"쪽에 그리지 못한 개체 {name} {count}개")
                for name, count in layout.unsupported
            ),
        ]
        paged = replace(
            canonical,
            metadata=replace(canonical.metadata, page_count=len(collected.pages)),
            document=with_text_loss(document, collected.drawn_chars),
            warnings=tuple(warnings),
            engine_log=replace(
                canonical.engine_log,
                engines=(
                    *canonical.engine_log.engines,
                    EngineInfo(EngineRole.LAYOUT_BACKEND, LAYOUT_ENGINE_NAME, HWP_CORE_VERSION),
                ),
            ),
            pages=tuple(collected.pages),
        )
        return with_breakage(paged, collected.missing_images)
