"""hwp_layout 쪽(scene)을 정본 쪽 모델로 옮긴다. hwp_layout 좌표 HWPUNIT(1/7200인치)을 pt로 바꾼다."""

from __future__ import annotations

import base64
import hashlib
import math
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field

from docengine.engines.hwp_layout import Image as SceneImage
from docengine.engines.hwp_layout import Page as ScenePage
from docengine.engines.hwp_layout import TextLine, glyph_display
from docengine.engines.hwp_layout.scene import Glyph as SceneGlyph
from docengine.engines.hwp_layout.scene import Hatch as SceneHatch
from docengine.engines.hwp_layout.scene import Line as SceneLine
from docengine.engines.hwp_layout.scene import Rect as SceneRect
from docengine.engines.hwp_layout.svg import HATCH_CELL, TRANSPARENT_HATCH_CELL
from docengine.errors import WarningCode
from docengine.model import (
    DECORATION,
    TEXT_BLOCK_KINDS,
    Box,
    Clip,
    Document,
    DrawItem,
    Fill,
    FontClass,
    GlyphRun,
    GradientStop,
    Hatch,
    HatchKind,
    Image,
    Line,
    Page,
    Paint,
    PaintStyle,
    Stroke,
    VectorPath,
    WarningRecord,
    iter_all_elements,
)

HU_PER_PT = 100.0
#: 저장 줄 위치가 없는 글줄(쪽 번호 같은 생성 글)의 상자: 기준선 위 0.8em, 아래 0.2em. 검증 안 됨: 흔한 글꼴 비율로 정함.
ASCENT, DESCENT = 0.8, 0.2
_HEX_COLOR = re.compile(r"#[0-9a-f]{6}(?:[0-9a-f]{2})?")
#: 이름에 이것이 있으면 serif, 「체」로 끝나면 고정폭. 검증 안 됨: 한글 기본 글꼴 이름 관례로 정함.
_SERIF_MARKERS = ("명조", "바탕", "궁서", "batang", "myeongjo", "times", "serif", "신명", "필기")
#: hwp_layout Hatch.kind(SolidFill.pattern_type) → 무늬 종류. hwp_layout/borders.py HATCH_LINES와 같은 차례다.
_HATCH_KINDS = {
    0: HatchKind.HORIZONTAL,
    1: HatchKind.VERTICAL,
    2: HatchKind.BACKSLASH,
    3: HatchKind.SLASH,
    4: HatchKind.CROSS,
    5: HatchKind.DIAGONAL_CROSS,
}


def pt(value: float) -> float:
    return round(value / HU_PER_PT, 3)


def font_class(name: str) -> FontClass:
    lowered = name.lower()
    if name.endswith("체") or "mono" in lowered or "courier" in lowered:
        return FontClass.MONOSPACE
    if any(marker in lowered for marker in _SERIF_MARKERS):
        return FontClass.SERIF
    return FontClass.SANS_SERIF


def color(value: str | None) -> str | None:
    if value is None:
        return None
    lowered = value.lower()
    return lowered if _HEX_COLOR.fullmatch(lowered) else None


@dataclass
class ConvertedPage:
    page: Page
    #: 정본 요소 id → 이 쪽에 놓인 글줄 상자 목록.
    line_boxes: dict[str, list[Box]]
    #: 정본 요소 id → 이 쪽에 그린 글자 중 공백이 아닌 글자 수.
    drawn_chars: dict[str, int]
    #: 정본 요소 id → 이 쪽에 그 요소가 그린 항목의 상자 목록(글자 상자는 크기로 어림한 값).
    drawn_boxes: dict[str, list[Box]] = field(default_factory=dict)
    #: 표 칸 요소 id → 이 쪽에 놓인 칸 조각 상자 목록.
    cell_boxes: dict[str, list[Box]] = field(default_factory=dict)
    #: 그림 SHA-256 → (바이트, media type).
    images: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    #: 정본 요소 id → 이 쪽에 놓인 글줄 조각(놓인 차례).
    lines: dict[str, list[LinePiece]] = field(default_factory=dict)
    #: 그리지 못하고 뺀 항목의 (종류, 이유).
    dropped: list[tuple[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class LinePiece:
    """hwp_layout 글줄 하나. end·breaks로 문단 글을 잇고, slots는 글줄 글자마다 그려진 (글자 조각 id, 조각 안 글자 번호)다."""

    text: str
    end: str | None
    breaks: int
    slots: tuple[tuple[str, int] | None, ...]


@dataclass
class _RunBuilder:
    owner: str
    key: tuple[object, ...]
    glyph: SceneGlyph
    text: list[str] = field(default_factory=list)
    x: list[float] = field(default_factory=list)
    advances: list[float] = field(default_factory=list)
    #: 표시 글자로 바꾼 글리프 하나의 원본 글자. 이 조각은 그 글리프 하나만 담는다.
    source_text: str | None = None
    #: (id(Glyph), 조각 안 첫 글자 번호). 조각 id가 정해지면 글자 자리로 옮긴다.
    glyphs: list[tuple[int, int]] = field(default_factory=list)


def _line_box(line: TextLine) -> Box:
    x0, x1 = pt(line.x), pt(line.x + line.width)
    top = line.top if line.top is not None else line.baseline - line.size * ASCENT
    bottom = line.bottom if line.bottom is not None else line.baseline + line.size * DESCENT
    return (x0, pt(min(top, bottom)), max(x0, x1), pt(max(top, bottom)))


def _rect_box(x: float, y: float, width: float, height: float) -> Box:
    return (pt(min(x, x + width)), pt(min(y, y + height)), pt(max(x, x + width)), pt(max(y, y + height)))


def _rect_path(box: Box) -> str:
    x0, y0, x1, y1 = box
    return f"M{x0:g} {y0:g}H{x1:g}V{y1:g}H{x0:g}Z"


@dataclass
class DocumentCache:
    """문서 한 건 동안 쪽마다 되풀이되는 계산을 한 번만 한다. 캐시를 넘기지 않으면 쪽마다 새로 계산한다."""

    #: data: 주소 → (그림 SHA-256, (바이트, media type)). data: 주소가 아니면 None. hwp_layout은 같은 그림에 같은 주소를 준다.
    images: dict[str, tuple[str, tuple[bytes, str]] | None] = field(default_factory=dict)
    #: (글자, 글꼴 이름) → glyph_display가 고른 그릴 글. 그릴 글은 이 둘로만 정해진다(hwp_layout/svg.py).
    shown_text: dict[tuple[str, str], str] = field(default_factory=dict)


def _image_bytes(href: str) -> tuple[bytes, str] | None:
    if not href.startswith("data:"):
        return None
    meta, _, payload = href[5:].partition(",")
    media, *parameters = meta.split(";")
    data = base64.b64decode(payload) if "base64" in parameters else urllib.parse.unquote_to_bytes(payload)
    return data, media or "application/octet-stream"


def _glyph_box(glyph: SceneGlyph) -> Box:
    width = glyph.advance or glyph.size * glyph.scale_x * 0.5
    return (pt(glyph.x), pt(glyph.y - glyph.size * ASCENT), pt(glyph.x + width), pt(glyph.y + glyph.size * DESCENT))


def _item_box(item: DrawItem) -> Box | None:
    if isinstance(item, Line):
        (x0, y0), (x1, y1) = item.start, item.end
        return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    if isinstance(item, Fill | Image):
        return item.box
    if isinstance(item, Clip):
        inner = [box for box in map(_item_box, item.items) if box is not None]
        return inner[0] if len(inner) == 1 else None
    return None


def convert_page(
    scene: ScenePage,
    element_of: Callable[[str], str | None],
    cell_of: Callable[[str], str | None],
    cache: DocumentCache | None = None,
) -> ConvertedPage:
    """element_of는 binary 원본 위치("구역:index")를 정본 요소 id로, cell_of는 칸 첫 문단 위치를 칸 요소 id로 바꾼다."""
    if cache is None:
        cache = DocumentCache()
    owners: dict[int, str] = {}
    line_boxes: dict[str, list[Box]] = {}
    for line in scene.text_lines:
        element = element_of(line.paragraph) if line.paragraph is not None else None
        if element is None:
            continue
        line_boxes.setdefault(element, []).append(_line_box(line))
        for glyph in line.glyphs:
            if glyph is not None:
                owners.setdefault(id(glyph), element)
    converted = ConvertedPage(Page(scene.number, pt(scene.width), pt(scene.height), ()), line_boxes, {})
    for located, (x, y, width, height) in scene.cell_boxes:
        cell = cell_of(located)
        if cell is not None:
            converted.cell_boxes.setdefault(cell, []).append(_rect_box(x, y, width, height))
    # item_sources를 채우지 않은 장면(옮기기 전 0.2.17 전 판)은 항목 출처 없이 둔다.
    sources = scene.item_sources if len(scene.item_sources) == len(scene.items) else [None] * len(scene.items)
    items: list[DrawItem] = []
    run: _RunBuilder | None = None
    #: id(Glyph) → (글자 조각 id, 조각 안 첫 글자 번호, 표시 글자로 바꿨는가).
    placed: dict[int, tuple[str, int, bool]] = {}

    def flush() -> None:
        nonlocal run
        if run is not None:
            drawn_run = _glyph_run(scene.number, len(items), run)
            items.append(drawn_run)
            for glyph_id, offset in run.glyphs:
                placed[glyph_id] = (drawn_run.id, offset, run.source_text is not None)
            run = None

    for item, source in zip(scene.items, sources, strict=True):
        made_by = (element_of(source) if source is not None else None) or DECORATION
        if isinstance(item, SceneGlyph):
            if item.size <= 0:
                converted.dropped.append(("glyph", f"크기 {item.size}"))
                continue
            owner = owners.get(id(item), made_by)
            if owner != DECORATION:
                converted.drawn_boxes.setdefault(owner, []).append(_glyph_box(item))
            if item.char.strip() and owner != DECORATION:
                converted.drawn_chars[owner] = converted.drawn_chars.get(owner, 0) + len(item.char.strip())
            key = (
                owner,
                item.font_family,
                item.size,
                item.bold,
                item.italic,
                item.color,
                item.scale_x,
                item.rotation,
                item.y,
            )
            shown = cache.shown_text.get((item.char, item.font_family))
            if shown is None:
                _, shown = glyph_display(item, equation_fallback=True)
                cache.shown_text[item.char, item.font_family] = shown
            if shown and shown != item.char:
                # 수식·기호 글꼴 PUA는 쪽 SVG처럼 유니코드로 그리고, 원본 글자는 source_text에 둔다.
                flush()
                run = _RunBuilder(owner, key, item, list(shown), [pt(item.x)] * len(shown), source_text=item.char)
                run.advances = [pt(item.advance)] + [0.0] * (len(shown) - 1)
                run.glyphs.append((id(item), 0))
                flush()
                continue
            if run is None or run.key != key or run.source_text is not None or item.x < run.x[-1] * HU_PER_PT:
                flush()
                run = _RunBuilder(owner, key, item)
            run.glyphs.append((id(item), len(run.text)))
            run.text.extend(item.char)
            run.x.extend([pt(item.x)] * len(item.char))
            # 여러 글자를 한 글리프로 그린 글자는 전진폭을 첫 글자에 둔다.
            run.advances.extend([pt(item.advance)] + [0.0] * (len(item.char) - 1))
            continue
        flush()
        for drawn in _draw_items(item, converted, made_by, scene.height, cache):
            items.append(drawn)
            if made_by != DECORATION and (box := _item_box(drawn)) is not None:
                converted.drawn_boxes.setdefault(made_by, []).append(box)
    flush()
    converted.page = Page(scene.number, pt(scene.width), pt(scene.height), tuple(items))
    for line in scene.text_lines:
        element = element_of(line.paragraph) if line.paragraph is not None else None
        if element is not None:
            converted.lines.setdefault(element, []).append(_line_piece(line, placed))
    return converted


@dataclass
class PageCollector:
    """조판이 끝낸 쪽을 정본 쪽으로 바꾸고, 요소별 상자·글줄·그린 글자 수와 그림·경고를 문서 단위로 모은다."""

    #: binary 원본 위치("구역:index") → 정본 요소 id.
    element_of: Callable[[str], str | None]
    #: 칸 첫 문단의 원본 위치 → 칸 요소 id.
    cell_of: Callable[[str], str | None]
    cache: DocumentCache = field(default_factory=DocumentCache)
    pages: list[Page] = field(default_factory=list)
    #: 정본 요소 id → 쪽 번호 → 글줄 상자 목록.
    line_boxes: dict[str, dict[int, list[Box]]] = field(default_factory=dict)
    #: 표 칸 요소 id → 쪽 번호 → 칸 조각 상자 목록.
    cell_boxes: dict[str, dict[int, list[Box]]] = field(default_factory=dict)
    #: 정본 요소 id → 쪽 번호 → 그 요소가 그린 항목의 상자 목록.
    drawn_boxes: dict[str, dict[int, list[Box]]] = field(default_factory=dict)
    #: 정본 요소 id → 놓인 차례대로의 글줄 조각.
    line_pieces: dict[str, list[LinePiece]] = field(default_factory=dict)
    #: 정본 요소 id → 그린 글자 중 공백이 아닌 글자 수.
    drawn_chars: dict[str, int] = field(default_factory=dict)
    #: 그림 SHA-256 → (바이트, media type).
    images: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    warnings: list[WarningRecord] = field(default_factory=list)
    #: 쪽 번호 → 그리지 못한 그림 수(조판이 뺀 개체와 정본으로 옮기지 못한 그림).
    missing_images: dict[int, int] = field(default_factory=dict)

    def convert(self, scene: ScenePage) -> ConvertedPage:
        return convert_page(scene, self.element_of, self.cell_of, self.cache)

    def keep(self, scene: ScenePage, converted: ConvertedPage, page: Page) -> list[str]:
        """page를 이 쪽의 정본 쪽으로 남기고 converted의 상자·글줄·그림·경고를 더한다. 이 쪽에서 처음 나온 그림 ref를 돌려준다."""
        self.pages.append(page)
        for element, boxes in converted.line_boxes.items():
            self.line_boxes.setdefault(element, {})[scene.number] = boxes
        for element, boxes in converted.cell_boxes.items():
            self.cell_boxes.setdefault(element, {})[scene.number] = boxes
        for element, boxes in converted.drawn_boxes.items():
            self.drawn_boxes.setdefault(element, {})[scene.number] = boxes
        for element, pieces in converted.lines.items():
            self.line_pieces.setdefault(element, []).extend(pieces)
        for element, count in converted.drawn_chars.items():
            self.drawn_chars[element] = self.drawn_chars.get(element, 0) + count
        new_refs = [ref for ref in converted.images if ref not in self.images]
        self.images.update(converted.images)
        dropped_images = sum(kind == "image" for kind, _ in converted.dropped)
        self.missing_images[scene.number] = len(scene.missing) + dropped_images
        self.warnings.extend(
            WarningRecord(
                WarningCode.UNSUPPORTED_CONTROL, f"그리지 못한 개체 {missing.kind}: {missing.reason}", page=scene.number
            )
            for missing in scene.missing
        )
        self.warnings.extend(
            WarningRecord(WarningCode.RENDER_DEGRADED, f"정본으로 옮기지 못한 {kind}: {reason}", page=scene.number)
            for kind, reason in converted.dropped
        )
        return new_refs


def with_text_loss(document: Document, drawn_chars: dict[str, int]) -> Document:
    """본문·각주 문단의 공백 아닌 글자 중 쪽에 그리지 못한 비율. 머리말·꼬리말은 쪽마다 되풀이되므로 세지 않는다."""
    expected = 0
    painted = 0
    for element in iter_all_elements(Document(document.body, (), document.notes, (), 0.0)):
        if element.text and element.kind in TEXT_BLOCK_KINDS:
            count = sum(1 for char in element.text if not char.isspace())
            expected += count
            # 문단 번호·자동 번호처럼 글에 없는 글자도 그려지므로 문단마다 글자 수를 넘지 않게 센다.
            painted += min(drawn_chars.get(element.id, 0), count)
    ratio = max(0.0, 1.0 - painted / expected) if expected else 0.0
    return Document(document.body, document.furniture, document.notes, document.key_values, round(ratio, 6))


def _line_piece(line: TextLine, placed: dict[int, tuple[str, int, bool]]) -> LinePiece:
    slots: list[tuple[str, int] | None] = []
    seen: dict[int, int] = {}
    for glyph in line.glyphs or [None] * len(line.text):
        where = placed.get(id(glyph)) if glyph is not None else None
        if glyph is None or where is None:
            slots.append(None)
            continue
        # 여러 글자를 한 글리프로 그린 글자는 글줄에서 같은 Glyph가 이어 나온다. 표시 글자로 바꾼 조각은 첫 글자에 댄다.
        nth = seen.get(id(glyph), 0)
        seen[id(glyph)] = nth + 1
        run_id, offset, shown = where
        slots.append((run_id, offset if shown else offset + nth))
    return LinePiece(line.text, line.end, line.breaks, tuple(slots))


def _glyph_run(page: int, index: int, run: _RunBuilder) -> GlyphRun:
    glyph = run.glyph
    return GlyphRun(
        id=f"pg{page}.d{index}",
        element=run.owner,
        text="".join(run.text),
        x=tuple(run.x),
        baseline_y=pt(glyph.y),
        font_name=glyph.font_family,
        font_class=font_class(glyph.font_family),
        size=pt(glyph.size),
        bold=glyph.bold,
        italic=glyph.italic,
        color=color(glyph.color) or "#000000",
        width_ratio=round(glyph.scale_x * 100, 3),
        letter_spacing=0.0,
        rotation=round(glyph.rotation, 3),
        advances=tuple(run.advances) if any(run.advances) else (),
        source_text=run.source_text,
    )


def _draw_items(
    item: object, converted: ConvertedPage, owner: str, page_height: float, cache: DocumentCache
) -> list[DrawItem]:
    if isinstance(item, SceneLine):
        dash = tuple(float(part) for part in item.dash.split()) if item.dash else ()
        line_color = color(item.color) or "#000000"
        return [Line(owner, (pt(item.x1), pt(item.y1)), (pt(item.x2), pt(item.y2)), pt(item.width), line_color, dash)]
    if isinstance(item, SceneRect) and item.hatch is not None:
        return _hatch_items(item, item.hatch, converted, owner, page_height)
    if isinstance(item, SceneRect):
        return _rect_items(item, owner)
    if isinstance(item, SceneImage):
        return _image_items(item, converted, owner, cache)
    converted.dropped.append((type(item).__name__, "정본 쪽 모델에 없는 그릴 대상"))
    return []


def _rect_items(rect: SceneRect, owner: str) -> list[DrawItem]:
    box = _rect_box(rect.x, rect.y, rect.width, rect.height)
    drawn: list[DrawItem] = []
    if rect.gradient is not None and len(rect.gradient.stops) >= 2:
        gradient = rect.gradient
        stops = tuple(GradientStop(round(offset, 4), color(value) or "#000000") for offset, value in gradient.stops)
        if gradient.radial:
            drawn.append(Fill(owner, box, Paint(PaintStyle.RADIAL, stops=stops)))
        else:
            angle = math.degrees(math.atan2(gradient.y2 - gradient.y1, gradient.x2 - gradient.x1))
            drawn.append(Fill(owner, box, Paint(PaintStyle.LINEAR, stops=stops, angle=round(angle, 3))))
    elif (fill := color(rect.fill)) is not None:
        drawn.append(Fill(owner, box, Paint(PaintStyle.SOLID, color=fill)))
    if (stroke := color(rect.stroke)) is not None and rect.stroke_width > 0:
        drawn.append(VectorPath(owner, _rect_path(box), Stroke(pt(rect.stroke_width), stroke)))
    return drawn


def _hatch_items(
    rect: SceneRect, hatch: SceneHatch, converted: ConvertedPage, owner: str, page_height: float
) -> list[DrawItem]:
    """hwp_layout page_to_svg처럼 무늬 Rect는 무늬만 긋는다(배경색·그러데이션은 따로 놓인 Rect가 칠한다)."""
    kind = _HATCH_KINDS.get(hatch.kind)
    hatch_color = color(hatch.color)
    if kind is None or hatch_color is None:
        converted.dropped.append(("hatch", f"무늬 종류 {hatch.kind}, 색 {hatch.color}"))
        return []
    # 무늬 칸과 격자 원점은 hwp_layout/svg.py _hatch와 같다: 배경 없는 무늬는 상자 왼쪽 위, 그 밖은 정수 pt로 자른 쪽 높이 기준.
    if hatch.transparent:
        cell, origin = TRANSPARENT_HATCH_CELL, (rect.x, rect.y)
    else:
        cell, origin = HATCH_CELL, (0.0, (page_height // HU_PER_PT * HU_PER_PT) % HATCH_CELL)
    box = _rect_box(rect.x, rect.y, rect.width, rect.height)
    return [Fill(owner, box, hatch=Hatch(kind, hatch_color, pt(cell), (pt(origin[0]), pt(origin[1]))))]


def _image_items(image: SceneImage, converted: ConvertedPage, owner: str, cache: DocumentCache) -> list[DrawItem]:
    if image.href not in cache.images:
        decoded = _image_bytes(image.href)
        cache.images[image.href] = None if decoded is None else (hashlib.sha256(decoded[0]).hexdigest(), decoded)
    known = cache.images[image.href]
    if known is None:
        converted.dropped.append(("image", f"data: 주소가 아닌 그림 {image.href[:40]}"))
        return []
    digest, decoded = known
    media_type = decoded[1]
    converted.images.setdefault(digest, decoded)
    shown = _rect_box(image.x, image.y, image.width, image.height)
    if image.crop is None:
        return [Image(owner, shown, digest, media_type)]
    left, top, right, bottom = image.crop
    # 잘라 쓴 그림은 원본 전체 상자에 그리고 보이는 영역으로 자른다(hwp_layout page_to_svg와 같은 규칙).
    full_w = image.width / max(right - left, 1e-9)
    full_h = image.height / max(bottom - top, 1e-9)
    full = _rect_box(image.x - left * full_w, image.y - top * full_h, full_w, full_h)
    return [Clip(owner, _rect_path(shown), (Image(owner, full, digest, media_type),))]
