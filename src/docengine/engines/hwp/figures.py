"""hwp5 쪽 모델에 그린 래스터 그림을 Canonical.figures로 모은다. 보이는 상자·덮은 글자 계산은 그림 OCR도 같이 쓴다.

기준과 필드 뜻: docs/spec/canonical.md 「그림 목록」 절.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from docengine.model import (
    DECORATION,
    Box,
    Clip,
    Document,
    DrawItem,
    Figure,
    FigureText,
    GlyphRun,
    Image,
    OcrOutcome,
    Page,
    Point,
    iter_all_elements,
    iter_draw_items,
)

_PATH_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
RASTER_MEDIA = frozenset({"image/png", "image/jpeg", "image/gif", "image/bmp", "image/tiff", "image/webp"})


def _rect_of_path(path: str) -> Box | None:
    numbers = [float(n) for n in _PATH_NUMBER.findall(path)]
    if len(numbers) < 4:
        return None
    xs, ys = numbers[::2], numbers[1::2]
    return (min(xs), min(ys), max(xs), max(ys))


def images_with_shown_box(items: Sequence[DrawItem], clip: Box | None = None) -> Iterator[tuple[Image, Box]]:
    """잘라 보인 그림은 Clip 안에 전체 상자로 들어 있다. 보이는 부분만 읽으려고 잘린 상자를 함께 돌려준다."""
    for item in items:
        if isinstance(item, Image):
            box = item.box
            if clip is not None:
                box = (max(box[0], clip[0]), max(box[1], clip[1]), min(box[2], clip[2]), min(box[3], clip[3]))
            yield item, box
        elif isinstance(item, Clip):
            yield from images_with_shown_box(item.items, _rect_of_path(item.d) or clip)


def glyph_points(page: Page) -> list[Point]:
    """쪽에 조판한 글자마다 (가로 위치, 기준선). 그림 위 OCR 투명 글자는 뺀다."""
    drawn = [item for item in iter_draw_items(page.items) if isinstance(item, GlyphRun) and not item.invisible]
    return [(x, run.baseline_y) for run in drawn for x in run.x]


def glyphs_over(points: Sequence[Point], box: Box) -> int:
    left, top, right, bottom = box
    return sum(left <= x <= right and top <= y <= bottom for x, y in points)


@dataclass
class _Drawn:
    image: Image
    first_page: int
    shown_box: Box
    glyphs_over: int
    pages: set[int] = field(default_factory=set)
    count: int = 0


def _pixel_size(data: bytes) -> tuple[int | None, int | None]:
    """그림 파일 머리만 읽는다. Pillow([image] 묶음)가 없거나 머리를 읽지 못하면 (None, None)."""
    try:
        from PIL import Image as PillowImage
    except ImportError:
        return None, None
    try:
        with PillowImage.open(io.BytesIO(data)) as source:
            width, height = source.size
    except (OSError, ValueError, PillowImage.DecompressionBombError):
        return None, None
    return width, height


def collect_figures(
    pages: Sequence[Page],
    images: Mapping[str, tuple[bytes, str]],
    document: Document,
    texts: Mapping[str, FigureText] | None,
) -> tuple[Figure, ...]:
    """texts가 None이면 OCR을 끈 변환이라 모든 그림이 DISABLED다. 아니면 래스터 그림 요소마다 texts에 결과가 있다."""
    drawn: dict[str, _Drawn] = {}
    for page in pages:
        points = glyph_points(page)
        for image, shown in images_with_shown_box(page.items):
            found = images.get(image.ref)
            if image.element == DECORATION or found is None or found[1] not in RASTER_MEDIA:
                continue
            if image.element not in drawn:
                drawn[image.element] = _Drawn(image, page.page, shown, glyphs_over(points, shown))
            entry = drawn[image.element]
            entry.pages.add(page.page)
            entry.count += 1
    kinds = {element.id: element.kind for element in iter_all_elements(document)}
    furniture = {element.id for element in iter_all_elements(Document((), document.furniture, (), (), 0.0))}
    elements_of_ref: dict[str, set[str]] = {}
    for element, entry in drawn.items():
        elements_of_ref.setdefault(entry.image.ref, set()).add(element)
    sizes = {ref: _pixel_size(images[ref][0]) for ref in elements_of_ref}
    figures = []
    for element, entry in drawn.items():
        data, media_type = images[entry.image.ref]
        width, height = sizes[entry.image.ref]
        figures.append(
            Figure(
                element=element,
                owner_kind=kinds.get(element),
                ref=entry.image.ref,
                media_type=media_type,
                byte_size=len(data),
                pixel_width=width,
                pixel_height=height,
                pages=tuple(sorted(entry.pages)),
                shown_box=entry.shown_box,
                draw_count=entry.count,
                ref_count=len(elements_of_ref[entry.image.ref]),
                furniture=element in furniture,
                glyphs_over=entry.glyphs_over,
                text=FigureText(OcrOutcome.DISABLED) if texts is None else texts[element],
            )
        )
    return tuple(sorted(figures, key=lambda f: (f.pages[0], f.shown_box[1], f.shown_box[0], f.element)))
