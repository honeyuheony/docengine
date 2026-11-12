"""hwp5 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다(REQ-ENG-008). 글자는 투명 글자 조각이라 그림 위에 글 층만 얹힌다.

PageOcr를 쓰므로 PDF 쪽과 같은 모델로 읽는다. 글이 나온 그림만 자식을 가진다.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace

from docengine.engines.image.page_model import OcrLine, PageOcr, text_from_lines
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    DECORATION,
    Box,
    Clip,
    Document,
    DrawItem,
    Element,
    GlyphMapEntry,
    GlyphRun,
    Image,
    Page,
    iter_draw_items,
)

#: PDF 쪽 picture_ocr와 같은 값. 검증 안 됨: 작은 아이콘을 건너뛰려는 어림값이고 재현율을 측정하지 못했다.
_MIN_PICTURE_WIDTH_PT = 72.0
_MIN_PICTURE_HEIGHT_PT = 24.0
#: 그림 위에 조판 글자가 이만큼 있으면 이미 있는 글로 보고 읽지 않는다. 검증 안 됨: PDF 쪽과 같은 어림값이다.
_MAX_GLYPHS_OVER_PICTURE = 3
_PATH_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_RASTER_MEDIA = frozenset({"image/png", "image/jpeg", "image/gif", "image/bmp", "image/tiff", "image/webp"})

OcrLoader = Callable[[], PageOcr]


def load_onnx_ocr() -> PageOcr:
    from docengine.engines.image.ocr import OnnxPageOcr

    return OnnxPageOcr.from_environment()


def _shifted(line: OcrLine, x: float, y: float) -> OcrLine:
    box = (line.box[0] + x, line.box[1] + y, line.box[2] + x, line.box[3] + y)
    return replace(line, box=box, x=tuple(place + x for place in line.x))


def _rect_of_path(path: str) -> Box | None:
    numbers = [float(n) for n in _PATH_NUMBER.findall(path)]
    if len(numbers) < 4:
        return None
    xs, ys = numbers[::2], numbers[1::2]
    return (min(xs), min(ys), max(xs), max(ys))


def _images_with_shown_box(items: Sequence[DrawItem], clip: Box | None = None) -> Iterator[tuple[Image, Box]]:
    """잘라 보인 그림은 Clip 안에 전체 상자로 들어 있다. 보이는 부분만 읽으려고 잘린 상자를 함께 돌려준다."""
    for item in items:
        if isinstance(item, Image):
            box = item.box
            if clip is not None:
                box = (max(box[0], clip[0]), max(box[1], clip[1]), min(box[2], clip[2]), min(box[3], clip[3]))
            yield item, box
        elif isinstance(item, Clip):
            yield from _images_with_shown_box(item.items, _rect_of_path(item.d) or clip)


def _lines_clear_of_the_page(
    lines: Sequence[OcrLine], page: Page, shown: Box, glyphs: Sequence[Box], scale_x: float, scale_y: float
) -> list[OcrLine]:
    """쪽 밖, 잘려 안 보이는 곳, 조판 글자나 먼저 고른 줄과 겹치는 줄을 뺀다. 측정함: 빼지 않으면 H1 표본 30건 중 무결 1건이 깨졌다."""
    kept: list[OcrLine] = []
    taken: list[Box] = []
    for line in sorted(lines, key=lambda found: -found.confidence):
        x0, y0, x1, y1 = line.box[0] * scale_x, line.box[1] * scale_y, line.box[2] * scale_x, line.box[3] * scale_y
        if x0 < 0 or y0 < 0 or x1 > page.width or y1 > page.height:
            continue
        if x0 < shown[0] or y0 < shown[1] or x1 > shown[2] or y1 > shown[3]:
            continue
        if any(x0 < b[2] and b[0] < x1 and y0 < b[3] and b[1] < y1 for b in (*glyphs, *taken)):
            continue
        taken.append((x0, y0, x1, y1))
        kept.append(line)
    return sorted(kept, key=lines.index)


def _renamed(
    picture: str, page: int, block: int, element: Element, runs: Sequence[GlyphRun]
) -> tuple[Element, list[GlyphRun]]:
    element_id = f"{picture}/ocr{page}.{block}"
    names = {run.id: f"{element_id}.g{number}" for number, run in enumerate(runs)}
    entries = tuple(GlyphMapEntry(e.start, e.end, names[e.run], e.offset) for e in element.glyph_map)
    renamed = replace(element, id=element_id, source_address=element_id, glyph_map=entries)
    return renamed, [replace(run, id=names[run.id], element=element_id) for run in runs]


@dataclass
class PictureReader:
    """쪽마다 그림을 읽는다. 같은 그림 요소는 처음 그려진 쪽에서만 자식을 만든다(머리말 로고 등)."""

    load: OcrLoader
    ocr: PageOcr | None = None
    unavailable: str | None = None
    skipped_for_no_model: set[str] = field(default_factory=set)
    undecodable: set[str] = field(default_factory=set)
    used: bool = False
    children: dict[str, list[Element]] = field(default_factory=dict)
    _lines: dict[str, tuple[list[OcrLine], tuple[int, int]]] = field(default_factory=dict)
    _seen: set[str] = field(default_factory=set)

    def _model(self) -> PageOcr | None:
        if self.ocr is None and self.unavailable is None:
            try:
                self.ocr = self.load()
            except ImportError as error:
                self.unavailable = str(error)
            except ParseError as error:
                # 모델이 없어도 변환은 계속한다. 읽지 못한 그림 수를 경고로 남긴다.
                if error.code is not ErrorCode.MISSING_COMPONENT:
                    raise
                self.unavailable = str(error)
        return self.ocr

    def _read(self, ocr: PageOcr, ref: str, data: bytes) -> tuple[list[OcrLine], tuple[int, int]] | None:
        """그림을 풀지 못하면 None. 그림 한 장 때문에 문서 변환이 실패하지 않게 하고 수는 경고로 남긴다."""
        if ref not in self._lines:
            from PIL import Image as PillowImage

            try:
                with PillowImage.open(io.BytesIO(data)) as source:
                    decoded = source.convert("RGB")
            except (OSError, ValueError, PillowImage.DecompressionBombError):
                self.undecodable.add(ref)
                return None
            self._lines[ref] = (ocr.read_lines(decoded), decoded.size)
        return self._lines[ref]

    def read_page(self, page: Page, images: Mapping[str, tuple[bytes, str]]) -> list[GlyphRun]:
        drawn = [item for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)]
        glyphs = [(x, run.baseline_y - run.size, x + run.size, run.baseline_y) for run in drawn for x in run.x]
        points = [(x, run.baseline_y) for run in drawn for x in run.x]
        added: list[GlyphRun] = []
        for item, shown in _images_with_shown_box(page.items):
            if item.element == DECORATION or item.element in self._seen:
                continue
            left, top, right, bottom = shown
            if right - left < _MIN_PICTURE_WIDTH_PT or bottom - top < _MIN_PICTURE_HEIGHT_PT:
                continue
            found = images.get(item.ref)
            if found is None or found[1] not in _RASTER_MEDIA:
                continue
            if sum(left <= x <= right and top <= y <= bottom for x, y in points) > _MAX_GLYPHS_OVER_PICTURE:
                continue
            ocr = self._model()
            if ocr is None:
                self.skipped_for_no_model.add(item.element)
                continue
            self._seen.add(item.element)
            added.extend(self._picture_text(ocr, page, item, shown, found[0], (*glyphs, *self._page_taken(added))))
        return added

    @staticmethod
    def _page_taken(runs: Sequence[GlyphRun]) -> list[Box]:
        return [(x, run.baseline_y - run.size, x + run.size, run.baseline_y) for run in runs for x in run.x]

    def _picture_text(
        self, ocr: PageOcr, page: Page, item: Image, shown: Box, data: bytes, glyphs: Sequence[Box]
    ) -> list[GlyphRun]:
        read = self._read(ocr, item.ref, data)
        if read is None or not read[0]:
            return []
        lines, (width, height) = read
        left, top, right, bottom = item.box
        scale_x, scale_y = (right - left) / width, (bottom - top) / height
        moved = [_shifted(line, left / scale_x, top / scale_y) for line in lines]
        kept = _lines_clear_of_the_page(moved, page, shown, glyphs, scale_x, scale_y)
        if not kept:
            return []
        runs, elements = text_from_lines(page.page, scale_x, scale_y, kept)
        added: list[GlyphRun] = []
        for block, element in enumerate(elements):
            own = [run for run in runs if run.element == element.id]
            renamed, renamed_runs = _renamed(item.element, page.page, block, element, own)
            self.children.setdefault(item.element, []).append(renamed)
            added.extend(renamed_runs)
        self.used = self.used or bool(added)
        return added


def _attach(elements: tuple[Element, ...], children: dict[str, list[Element]]) -> tuple[Element, ...]:
    attached = []
    for element in elements:
        own = children.pop(element.id, [])
        inner = _attach(element.children, children) if children else element.children
        attached.append(replace(element, children=(*inner, *own)) if own or inner != element.children else element)
    return tuple(attached)


def with_picture_text(document: Document, children: Mapping[str, list[Element]]) -> Document:
    """그림 요소를 찾지 못한 글은 본문 끝에 둔다. 글자 조각이 가리키는 요소가 정본에 있어야 한다."""
    if not children:
        return document
    left = dict(children)
    body = _attach(document.body, left)
    furniture = _attach(document.furniture, left)
    notes = _attach(document.notes, left)
    leftover = tuple(element for elements in left.values() for element in elements)
    return replace(document, body=(*body, *leftover), furniture=furniture, notes=notes)
