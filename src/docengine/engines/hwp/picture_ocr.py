"""hwp5 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다(REQ-ENG-008). 글자는 투명 글자 조각이라 그림 위에 글 층만 얹힌다.

PageOcr를 쓰므로 PDF 쪽과 같은 모델로 읽는다. 글이 나온 그림만 자식을 가진다.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from docengine.engines.hwp.figures import RASTER_MEDIA, glyph_points, glyphs_over, images_with_shown_box
from docengine.engines.image.page_model import OcrLine, PageOcr, text_from_lines
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    DECORATION,
    Anchor,
    Box,
    Document,
    Element,
    FigureText,
    GlyphMapEntry,
    GlyphRun,
    Image,
    Kind,
    Method,
    OcrOutcome,
    Page,
    iter_draw_items,
)

if TYPE_CHECKING:
    from PIL.Image import Image as PillowImage

#: PDF 쪽 picture_ocr와 같은 값. 검증 안 됨: 작은 아이콘을 건너뛰려는 어림값이고 재현율을 측정하지 못했다.
_MIN_PICTURE_WIDTH_PT = 72.0
_MIN_PICTURE_HEIGHT_PT = 24.0
#: 그림 위에 조판 글자가 이만큼 있으면 이미 있는 글로 보고 읽지 않는다. 검증 안 됨: PDF 쪽과 같은 어림값이다.
_MAX_GLYPHS_OVER_PICTURE = 3

OcrLoader = Callable[[], PageOcr]
FurnitureCheck = Callable[[str], bool]
PixelBox = tuple[int, int, int, int]
#: (그림 ref, 남은 OCR 줄 번호, 가로 배율, 세로 배율, 잘라 낸 화소 영역). 같으면 그 영역 안 좌표의 레이아웃 결과가 같다.
LayoutKey = tuple[str, tuple[int, ...], float, float, PixelBox]


def load_onnx_ocr() -> PageOcr:
    from docengine.engines.image.ocr import OnnxPageOcr

    return OnnxPageOcr.from_environment()


def _shifted(line: OcrLine, x: float, y: float) -> OcrLine:
    box = (line.box[0] + x, line.box[1] + y, line.box[2] + x, line.box[3] + y)
    return replace(line, box=box, x=tuple(place + x for place in line.x))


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


def _subtree(element: Element) -> list[Element]:
    return [element, *(inner for child in element.children for inner in _subtree(child))]


def _shown_pixels(shown: Box, picture: Box, scale_x: float, scale_y: float, size: tuple[int, int]) -> PixelBox:
    """보이는 상자(pt)를 덮는 그림 안 화소 영역. 잘라 보인 그림에서 안 보이는 곳의 선으로 표를 찾지 않으려고 쓴다."""
    left, top = picture[0], picture[1]
    return (
        max(0, math.floor((shown[0] - left) / scale_x)),
        max(0, math.floor((shown[1] - top) / scale_y)),
        min(size[0], math.ceil((shown[2] - left) / scale_x)),
        min(size[1], math.ceil((shown[3] - top) / scale_y)),
    )


def _inside(box: Box, shown: Box) -> Box:
    """선 없는 표 격자는 글줄 높이만큼 여백을 두어 보이는 상자 밖으로 나갈 수 있어 보이는 상자 안으로 자른다."""
    x0, y0 = min(max(box[0], shown[0]), shown[2]), min(max(box[1], shown[1]), shown[3])
    return (x0, y0, max(x0, min(box[2], shown[2])), max(y0, min(box[3], shown[3])))


def _moved_box(box: Box, x: float, y: float) -> Box:
    return (round(box[0] + x, 3), round(box[1] + y, 3), round(box[2] + x, 3), round(box[3] + y, 3))


def _laid_out_on_the_page(
    picture: str,
    page: int,
    elements: Sequence[Element],
    runs: Sequence[GlyphRun],
    origin: tuple[float, float],
    shown: Box,
) -> tuple[list[Element], list[GlyphRun]]:
    """그림 안 좌표로 읽은 표·제목·문단을 origin(pt)만큼 옮겨 보이는 상자 안에 놓고, 그림 요소 아래 id로 바꾼다.

    맨 위 요소는 {그림}/ocr{쪽}.{블록}, 자손은 맨 위 id 뒤에 원래 맨 위 id 아래의 경로를 붙인다(…/ocr3.2/r0c1/p0).
    """
    x, y = origin
    names: dict[str, str] = {}
    for block, top in enumerate(elements):
        renamed = f"{picture}/ocr{page}.{block}"
        for inner in _subtree(top):
            if inner.id != top.id and not inner.id.startswith(f"{top.id}/"):
                raise ValueError(f"그림 OCR 요소 {inner.id}가 맨 위 요소 {top.id} 아래 주소가 아니다")
            names[inner.id] = renamed + inner.id[len(top.id) :]
    run_names: dict[str, str] = {}
    for run in runs:
        if not run.id.startswith(run.element):
            raise ValueError(f"그림 OCR 글자 조각 {run.id}가 요소 {run.element}의 주소로 시작하지 않는다")
        run_names[run.id] = names[run.element] + run.id[len(run.element) :]

    def moved(element: Element) -> Element:
        cell = element.cell
        if cell is not None:
            cell = replace(
                cell,
                row_headers=tuple(names[h] for h in cell.row_headers),
                col_headers=tuple(names[h] for h in cell.col_headers),
            )
        return replace(
            element,
            id=names[element.id],
            source_address=names[element.id],
            # 이미지 엔진은 그은 선으로 찾은 표·칸을 RULE로 둔다. 그림 OCR이 만든 요소임을 OCR로 알린다.
            method=Method.OCR,
            # 레이아웃 결과는 다른 쪽에서 읽은 것을 다시 쓸 수 있어 쪽 번호를 지금 쪽으로 둔다.
            anchors=tuple(
                Anchor(page, tuple(_inside(_moved_box(box, x, y), shown) for box in anchor.boxes))
                for anchor in element.anchors
            ),
            children=tuple(moved(child) for child in element.children),
            glyph_map=tuple(replace(entry, run=run_names[entry.run]) for entry in element.glyph_map),
            parent_cell=names[element.parent_cell] if element.parent_cell is not None else None,
            cell=cell,
        )

    placed_runs = [
        replace(
            run,
            id=run_names[run.id],
            element=names[run.element],
            x=tuple(round(place + x, 3) for place in run.x),
            baseline_y=round(run.baseline_y + y, 3),
        )
        for run in runs
    ]
    return [moved(element) for element in elements], placed_runs


@dataclass
class PictureReader:
    """쪽마다 그림을 읽는다. 같은 그림 요소는 처음 읽은 쪽에서만 자식을 만든다(머리말 로고 등).

    texts는 래스터 그림 요소마다 OCR 결과다. 읽지 않은 그림은 처음 그려진 쪽의 사유를 두고, 뒤 쪽에서 읽으면 그 결과로 바꾼다.
    """

    load: OcrLoader
    #: 참이면 OCR 줄을 이미지 엔진 규칙(page_text_tables_and_headings)으로 제목·문단·표로 나눈다.
    layout: bool = False
    #: 주면 이 판정이 참인 그림(머리말·꼬리말)은 OCR하지 않고 furniture_skipped로 둔다.
    skip_furniture: FurnitureCheck | None = None
    ocr: PageOcr | None = None
    unavailable: str | None = None
    skipped_for_no_model: set[str] = field(default_factory=set)
    undecodable: set[str] = field(default_factory=set)
    used: bool = False
    children: dict[str, list[Element]] = field(default_factory=dict)
    texts: dict[str, FigureText] = field(default_factory=dict)
    _lines: dict[str, tuple[list[OcrLine], tuple[int, int]]] = field(default_factory=dict)
    #: 그림 안 좌표의 레이아웃 결과. 같은 그림을 쓰는 요소가 많은 문서에서 다시 나누지 않으려고 둔다.
    _layouts: dict[LayoutKey, tuple[tuple[Element, ...], tuple[GlyphRun, ...]]] = field(default_factory=dict)
    #: 그림 요소 하나를 처리하는 동안만 드는 (ref, 풀어 낸 그림). 처리가 끝나면 놓는다.
    _pixels: tuple[str, PillowImage] | None = None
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

    def _decoded(self, ref: str, data: bytes) -> PillowImage | None:
        """그림을 풀지 못하면 None. 그림 한 장 때문에 문서 변환이 실패하지 않게 하고 수는 경고로 남긴다."""
        from PIL import Image as Pillow

        try:
            with Pillow.open(io.BytesIO(data)) as source:
                return source.convert("RGB")
        except (OSError, ValueError, Pillow.DecompressionBombError):
            self.undecodable.add(ref)
            return None

    def _read(self, ocr: PageOcr, ref: str, data: bytes) -> tuple[list[OcrLine], tuple[int, int]] | None:
        if ref not in self._lines:
            decoded = self._pixels_of(ref, data)
            if decoded is None:
                return None
            self._lines[ref] = (ocr.read_lines(decoded), decoded.size)
        return self._lines[ref]

    def _pixels_of(self, ref: str, data: bytes) -> PillowImage | None:
        if self._pixels is None or self._pixels[0] != ref:
            decoded = self._decoded(ref, data)
            if decoded is None:
                return None
            self._pixels = (ref, decoded)
        return self._pixels[1]

    def read_page(self, page: Page, images: Mapping[str, tuple[bytes, str]]) -> list[GlyphRun]:
        drawn = [item for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)]
        glyphs = [(x, run.baseline_y - run.size, x + run.size, run.baseline_y) for run in drawn for x in run.x]
        points = glyph_points(page)
        added: list[GlyphRun] = []
        for item, shown in images_with_shown_box(page.items):
            if item.element == DECORATION or item.element in self._seen:
                continue
            found = images.get(item.ref)
            if found is None or found[1] not in RASTER_MEDIA:
                continue
            if self.skip_furniture is not None and self.skip_furniture(item.element):
                self.texts.setdefault(item.element, FigureText(OcrOutcome.FURNITURE_SKIPPED))
                continue
            left, top, right, bottom = shown
            if right - left < _MIN_PICTURE_WIDTH_PT or bottom - top < _MIN_PICTURE_HEIGHT_PT:
                self.texts.setdefault(item.element, FigureText(OcrOutcome.SMALL))
                continue
            if glyphs_over(points, shown) > _MAX_GLYPHS_OVER_PICTURE:
                self.texts.setdefault(item.element, FigureText(OcrOutcome.COVERED))
                continue
            ocr = self._model()
            if ocr is None:
                self.skipped_for_no_model.add(item.element)
                self.texts.setdefault(item.element, FigureText(OcrOutcome.NO_MODEL))
                continue
            self._seen.add(item.element)
            try:
                runs, text = self._picture_text(ocr, page, item, shown, found[0], (*glyphs, *self._page_taken(added)))
            finally:
                # 큰 그림의 화소를 쪽마다 쌓지 않는다. OCR 줄과 레이아웃 결과만 ref별로 남는다.
                self._pixels = None
            self.texts[item.element] = text
            added.extend(runs)
        return added

    @staticmethod
    def _page_taken(runs: Sequence[GlyphRun]) -> list[Box]:
        return [(x, run.baseline_y - run.size, x + run.size, run.baseline_y) for run in runs for x in run.x]

    def _picture_text(
        self, ocr: PageOcr, page: Page, item: Image, shown: Box, data: bytes, glyphs: Sequence[Box]
    ) -> tuple[list[GlyphRun], FigureText]:
        read = self._read(ocr, item.ref, data)
        if read is None:
            return [], FigureText(OcrOutcome.UNDECODABLE)
        if not read[0]:
            return [], FigureText(OcrOutcome.EMPTY)
        lines, (width, height) = read
        left, top, right, bottom = item.box
        scale_x, scale_y = (right - left) / width, (bottom - top) / height
        moved = [_shifted(line, left / scale_x, top / scale_y) for line in lines]
        kept = _lines_clear_of_the_page(moved, page, shown, glyphs, scale_x, scale_y)
        if not kept:
            return [], FigureText(OcrOutcome.EMPTY)
        if self.layout:
            number_of = {id(shifted): number for number, shifted in enumerate(moved)}
            numbers = tuple(number_of[id(line)] for line in kept)
            crop = _shown_pixels(shown, item.box, scale_x, scale_y, (width, height))
            laid_out = self._laid_out(item, page.page, data, lines, numbers, (scale_x, scale_y), crop, shown)
            if laid_out is None:
                return [], FigureText(OcrOutcome.UNDECODABLE)
            children, added = laid_out
        else:
            children, added = self._paragraphs(item, page.page, kept, scale_x, scale_y)
        self.children.setdefault(item.element, []).extend(children)
        self.used = self.used or bool(added)
        line_area = sum((b[2] - b[0]) * scale_x * (b[3] - b[1]) * scale_y for b in (line.box for line in kept))
        shown_area = (shown[2] - shown[0]) * (shown[3] - shown[1])
        everything = [inner for child in children for inner in _subtree(child)]
        return added, FigureText(
            OcrOutcome.READ,
            chars=sum(not char.isspace() for inner in everything for char in inner.text or ""),
            lines=len(kept),
            mean_confidence=round(sum(line.confidence for line in kept) / len(kept), 6),
            # 남긴 줄은 보이는 상자 안에 있고 서로 겹치지 않아 1을 넘지 않는다. 부동소수 오차만 자른다.
            text_area_ratio=round(min(1.0, line_area / shown_area), 6),
            tables=sum(inner.kind is Kind.TABLE for inner in everything),
            headings=sum(inner.kind is Kind.HEADING for inner in everything),
            elements=tuple(child.id for child in children),
        )

    @staticmethod
    def _paragraphs(
        item: Image, page: int, kept: Sequence[OcrLine], scale_x: float, scale_y: float
    ) -> tuple[list[Element], list[GlyphRun]]:
        """쪽 좌표로 옮긴 줄을 문단으로만 묶는다."""
        runs, elements = text_from_lines(page, scale_x, scale_y, kept)
        added: list[GlyphRun] = []
        children: list[Element] = []
        for block, element in enumerate(elements):
            own = [run for run in runs if run.element == element.id]
            renamed, renamed_runs = _renamed(item.element, page, block, element, own)
            children.append(renamed)
            added.extend(renamed_runs)
        return children, added

    def _laid_out(
        self,
        item: Image,
        page: int,
        data: bytes,
        lines: Sequence[OcrLine],
        kept: tuple[int, ...],
        scale: tuple[float, float],
        crop: PixelBox,
        shown: Box,
    ) -> tuple[list[Element], list[GlyphRun]] | None:
        """lines는 그림 안 화소 좌표의 OCR 줄, kept는 남긴 줄 번호다. 잉크·선은 그림 화소에서 측정하므로 쪽 좌표로 옮기기 전에 나눈다.

        crop은 보이는 상자에 해당하는 화소 영역이다. 그 영역만 잘라 나누므로 결과는 영역 왼쪽 위 기준 좌표다.
        """
        from docengine.engines.image.page_structure import page_text_tables_and_headings

        scale_x, scale_y = scale
        key = (item.ref, kept, scale_x, scale_y, crop)
        if key not in self._layouts:
            decoded = self._pixels_of(item.ref, data)
            if decoded is None:
                return None
            in_crop = [_shifted(lines[i], -crop[0], -crop[1]) for i in kept]
            # 잘리지 않은 그림은 화소를 한 번 더 복사하지 않는다.
            visible = decoded if crop == (0, 0, *decoded.size) else decoded.crop(crop)
            new_runs, new_elements = page_text_tables_and_headings(page, visible, scale_x, scale_y, in_crop)
            self._layouts[key] = (tuple(new_elements), tuple(new_runs))
        elements, runs = self._layouts[key]
        origin = (item.box[0] + crop[0] * scale_x, item.box[1] + crop[1] * scale_y)
        return _laid_out_on_the_page(item.element, page, elements, runs, origin, shown)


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
