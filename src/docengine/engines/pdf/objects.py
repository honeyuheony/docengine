"""쪽 객체(경로·그림·셰이딩, 폼 안 객체 포함)를 정본 그리기 항목으로 옮긴다. 글자는 text.py가 옮긴다."""

from __future__ import annotations

import ctypes
import hashlib
import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pypdfium2.raw as pdfium  # type: ignore[import-untyped]

from docengine.engines.pdf.images import PageRaster, image_bytes
from docengine.engines.pdf.space import Matrix
from docengine.model import DECORATION, Box, Clip, DrawItem, Fill, Image, Line, Paint, PaintStyle, Stroke, VectorPath

#: 폼 안 폼을 따라갈 깊이 상한. 스스로를 부르는 폼에서 끝나지 않는 것을 막는다.
_MAX_FORM_DEPTH = 32
#: 행렬 값이 이보다 작으면 0으로 본다(회전·기울임 없는 그림 판별).
_AXIS_EPSILON = 1e-3
#: 사각형 경로의 변이 축과 나란한지 보는 오차(pt).
_RECT_EPSILON = 0.01
#: 굵기 0 선은 PDF에서 장치 화소 하나 굵기다. 쪽 모델에는 장치가 없어 이 굵기(pt)로 둔다. 검증 안 됨: 임의로 정한 값.
_HAIRLINE_PT = 0.25
#: 클립이 항목 상자를 이보다 더 깎지 않으면 클립을 두지 않는다(pt).
_CLIP_SLACK_PT = 0.5
_Point = tuple[float, float]


@dataclass
class PageObjects:
    items: list[DrawItem] = field(default_factory=list)
    #: 그림 SHA-256 → (바이트, media type).
    images: dict[str, tuple[bytes, str]] = field(default_factory=dict)
    #: 옮기지 못한 객체마다 (종류, 사유).
    dropped: list[tuple[str, str]] = field(default_factory=list)
    #: 내용 있는 객체를 몇 개 읽었는지. 처리 상한 감시에 쓴다.
    count: int = 0


def object_matrix(obj: Any) -> Matrix:
    raw = pdfium.FS_MATRIX()
    if not pdfium.FPDFPageObj_GetMatrix(obj, ctypes.byref(raw)):
        return Matrix(1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    return Matrix(raw.a, raw.b, raw.c, raw.d, raw.e, raw.f)


def _hex(red: int, green: int, blue: int, alpha: int) -> str:
    """정본 색은 불투명이고 쪽 배경은 흰색이므로 반투명 색은 흰 바탕에 섞은 색으로 둔다."""

    def blend(channel: int) -> int:
        return round((channel * alpha + 255 * (255 - alpha)) / 255)

    return f"#{blend(red):02x}{blend(green):02x}{blend(blue):02x}"


def _color(obj: Any, getter: Any) -> str | None:
    """알파가 0이면 칠하지 않는 색이라 None이다."""
    parts = [ctypes.c_uint() for _ in range(4)]
    # 패턴 색처럼 PDFium이 RGB를 내지 못하면 PDF 초기 색인 검정으로 그린다. 무늬 재현은 범위 밖이다.
    if not getter(obj, *(ctypes.byref(part) for part in parts)):
        return "#000000"
    red, green, blue, alpha = (part.value for part in parts)
    return _hex(red, green, blue, alpha) if alpha else None


def fill_color(obj: Any) -> str | None:
    return _color(obj, pdfium.FPDFPageObj_GetFillColor)


def stroke_color(obj: Any) -> str | None:
    return _color(obj, pdfium.FPDFPageObj_GetStrokeColor)


def _dash(obj: Any, scale: float) -> tuple[float, ...]:
    count = pdfium.FPDFPageObj_GetDashCount(obj)
    if count <= 0:
        return ()
    values = (ctypes.c_float * count)()
    if not pdfium.FPDFPageObj_GetDashArray(obj, values, count):
        return ()
    return tuple(round(value * scale, 3) for value in values)


def _scale(matrix: Matrix) -> float:
    return math.sqrt(abs(matrix.a * matrix.d - matrix.b * matrix.c))


def _segment(segment: Any) -> tuple[int, float, float, bool]:
    x, y = ctypes.c_float(), ctypes.c_float()
    pdfium.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))
    return pdfium.FPDFPathSegment_GetType(segment), x.value, y.value, bool(pdfium.FPDFPathSegment_GetClose(segment))


def _path_commands(
    segments: Iterator[tuple[int, float, float, bool]], matrix: Matrix
) -> list[tuple[str, list[_Point]]]:
    """PDFium 경로 조각을 쪽 좌표의 (명령, 점 목록)으로 묶는다. 베지어 조각 셋이 C 명령 하나다."""
    commands: list[tuple[str, list[_Point]]] = []
    pending: list[_Point] = []
    for kind, x, y, closed in segments:
        point = matrix.apply(x, y)
        if kind == pdfium.FPDF_SEGMENT_MOVETO:
            commands.append(("M", [point]))
        elif kind == pdfium.FPDF_SEGMENT_LINETO:
            commands.append(("L", [point]))
        elif kind == pdfium.FPDF_SEGMENT_BEZIERTO:
            pending.append(point)
            if len(pending) == 3:
                commands.append(("C", pending))
                pending = []
        if closed:
            commands.append(("Z", []))
    return commands


def _d(commands: list[tuple[str, list[_Point]]]) -> str:
    parts = []
    for name, points in commands:
        parts.append(name + " ".join(f"{x:.3f} {y:.3f}" for x, y in points))
    return "".join(parts)


def _bounds(commands: list[tuple[str, list[_Point]]]) -> Box | None:
    points = [point for _, points in commands for point in points]
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _axis_rect(commands: list[tuple[str, list[_Point]]]) -> Box | None:
    """축과 나란한 사각형 하나로 된 경로의 상자. 아니면 None이다."""
    names = [name for name, _ in commands if name != "Z"]
    if names not in (["M", "L", "L", "L"], ["M", "L", "L", "L", "L"]):
        return None
    points = [point for _, points in commands for point in points]
    if len(points) == 5 and math.dist(points[0], points[4]) > _RECT_EPSILON:
        return None
    a, b, c, d = points[:4]
    aligned = (
        abs(a[1] - b[1]) <= _RECT_EPSILON and abs(b[0] - c[0]) <= _RECT_EPSILON
        and abs(c[1] - d[1]) <= _RECT_EPSILON and abs(d[0] - a[0]) <= _RECT_EPSILON
    ) or (
        abs(a[0] - b[0]) <= _RECT_EPSILON and abs(b[1] - c[1]) <= _RECT_EPSILON
        and abs(c[0] - d[0]) <= _RECT_EPSILON and abs(d[1] - a[1]) <= _RECT_EPSILON
    )  # fmt: skip
    return _bounds(commands) if aligned else None


def _rounded(box: Box) -> Box:
    x0, y0, x1, y1 = box
    return (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3))


def _path_items(obj: Any, matrix: Matrix) -> list[DrawItem]:
    fill_mode, stroked = ctypes.c_int(), ctypes.c_int()
    if not pdfium.FPDFPath_GetDrawMode(obj, ctypes.byref(fill_mode), ctypes.byref(stroked)):
        return []
    fill = fill_color(obj) if fill_mode.value != pdfium.FPDF_FILLMODE_NONE else None
    stroke = stroke_color(obj) if stroked.value else None
    if fill is None and stroke is None:
        return []
    count = pdfium.FPDFPath_CountSegments(obj)
    segments = (_segment(pdfium.FPDFPath_GetPathSegment(obj, index)) for index in range(count))
    commands = _path_commands(segments, matrix)
    if not commands:
        return []
    if fill is not None and stroke is None and (box := _axis_rect(commands)) is not None:
        return [Fill(DECORATION, _rounded(box), Paint(PaintStyle.SOLID, color=fill))]
    outline = None
    if stroke is not None:
        width = ctypes.c_float()
        pdfium.FPDFPageObj_GetStrokeWidth(obj, ctypes.byref(width))
        scale = _scale(matrix)
        drawn = max(round(width.value * scale, 3), _HAIRLINE_PT)
        dash = _dash(obj, scale)
        names = [name for name, _ in commands]
        if fill is None and names == ["M", "L"]:
            (start,), (end,) = commands[0][1], commands[1][1]
            rounded_start = (round(start[0], 3), round(start[1], 3))
            rounded_end = (round(end[0], 3), round(end[1], 3))
            return [Line(DECORATION, rounded_start, rounded_end, drawn, stroke, dash)]
        outline = Stroke(drawn, stroke, dash)
    return [VectorPath(DECORATION, _d(commands), outline, fill)]


def _image_item(
    obj: Any, matrix: Matrix, page: Any, document: Any, raster: PageRaster, objects: PageObjects
) -> list[DrawItem]:
    corners = [matrix.apply(x, y) for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    box = (min(xs), min(ys), max(xs), max(ys))
    if box[2] <= box[0] or box[3] <= box[1]:
        return []
    upright = abs(matrix.b) < _AXIS_EPSILON and abs(matrix.c) < _AXIS_EPSILON and matrix.a > 0 and matrix.d < 0
    # 정본 그림은 축과 나란한 상자뿐이라 돌리거나 뒤집은 그림은 그려진 모습을 잘라 넣는다.
    found = image_bytes(obj, page, document) if upright else None
    return _store(objects, raster, box, found, "그림")


def _store(
    objects: PageObjects, raster: PageRaster, box: Box, found: tuple[bytes, str] | None, kind: str
) -> list[DrawItem]:
    if found is None:
        cropped = raster.crop(box)
        if cropped is None:
            objects.dropped.append((kind, "쪽 비트맵에서 잘라 낼 수 없다"))
            return []
        found = (cropped, "image/png")
    digest = hashlib.sha256(found[0]).hexdigest()
    objects.images[digest] = found
    return [Image(DECORATION, _rounded(box), digest, found[1])]


def _shading_item(obj: Any, matrix: Matrix, raster: PageRaster, objects: PageObjects) -> list[DrawItem]:
    """셰이딩 객체는 PDFium이 그린 쪽 비트맵에서 그 상자를 잘라 그림으로 넣는다."""
    left, bottom, right, top = ctypes.c_float(), ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    if not pdfium.FPDFPageObj_GetBounds(
        obj, ctypes.byref(left), ctypes.byref(bottom), ctypes.byref(right), ctypes.byref(top)
    ):
        objects.dropped.append(("셰이딩", "상자를 읽지 못했다"))
        return []
    corners = [matrix.apply(x, y) for x in (left.value, right.value) for y in (bottom.value, top.value)]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    box = (min(xs), min(ys), max(xs), max(ys))
    if box[2] <= box[0] or box[3] <= box[1]:
        return []
    return _store(objects, raster, box, None, "셰이딩")


def _clip_paths(obj: Any, container: Matrix) -> list[list[tuple[str, list[_Point]]]]:
    """객체의 클립 경로들. PDFium 클립 좌표는 객체를 담은 곳의 좌표라 container를 곱한다."""
    clip = pdfium.FPDFPageObj_GetClipPath(obj)
    if not clip:
        return []
    paths = []
    for index in range(pdfium.FPDFClipPath_CountPaths(clip)):
        count = pdfium.FPDFClipPath_CountPathSegments(clip, index)
        segments = (_segment(pdfium.FPDFClipPath_GetPathSegment(clip, index, seg)) for seg in range(count))
        if commands := _path_commands(segments, container):
            paths.append(commands)
    return paths


def _item_bounds(item: DrawItem) -> Box | None:
    if isinstance(item, Line):
        return (
            min(item.start[0], item.end[0]) - item.width,
            min(item.start[1], item.end[1]) - item.width,
            max(item.start[0], item.end[0]) + item.width,
            max(item.start[1], item.end[1]) + item.width,
        )
    if isinstance(item, Fill | Image):
        return item.box
    return None


def _contains(rect: Box, inner: Box) -> bool:
    return (
        rect[0] - _CLIP_SLACK_PT <= inner[0] and rect[1] - _CLIP_SLACK_PT <= inner[1]
        and inner[2] <= rect[2] + _CLIP_SLACK_PT and inner[3] <= rect[3] + _CLIP_SLACK_PT
    )  # fmt: skip


def _clipped(items: list[DrawItem], clips: list[list[tuple[str, list[_Point]]]]) -> list[DrawItem]:
    """항목을 깎는 클립만 Clip으로 감싼다. 항목을 그대로 담는 사각 클립은 쪽 모델을 불리기만 해서 뺀다."""
    wrapped = []
    for item in items:
        bounds = _item_bounds(item)
        current = item
        for commands in clips:
            rect = _axis_rect(commands)
            if rect is not None and bounds is not None and _contains(rect, bounds):
                continue
            current = Clip(DECORATION, _d(commands), (current,))
        wrapped.append(current)
    return wrapped


def _children(container: Any) -> Iterator[Any]:
    for index in range(pdfium.FPDFFormObj_CountObjects(container)):
        yield pdfium.FPDFFormObj_GetObject(container, index)


def _walk(
    objs: Iterator[Any],
    container: Matrix,
    page: Any,
    document: Any,
    raster: PageRaster,
    objects: PageObjects,
    depth: int,
) -> None:
    for obj in objs:
        objects.count += 1
        kind = pdfium.FPDFPageObj_GetType(obj)
        if kind == pdfium.FPDF_PAGEOBJ_FORM:
            # 폼 안 객체의 좌표는 폼 행렬을 바깥쪽까지 차례로 곱해야 쪽 좌표가 된다.
            if depth >= _MAX_FORM_DEPTH:
                objects.dropped.append(("폼", f"폼 깊이가 {_MAX_FORM_DEPTH}을 넘었다"))
                continue
            _walk(_children(obj), object_matrix(obj).then(container), page, document, raster, objects, depth + 1)
            continue
        items: list[DrawItem]
        if kind == pdfium.FPDF_PAGEOBJ_PATH:
            items = _path_items(obj, object_matrix(obj).then(container))
        elif kind == pdfium.FPDF_PAGEOBJ_IMAGE:
            items = _image_item(obj, object_matrix(obj).then(container), page, document, raster, objects)
        elif kind == pdfium.FPDF_PAGEOBJ_SHADING:
            items = _shading_item(obj, container, raster, objects)
        else:
            continue
        objects.items.extend(_clipped(items, _clip_paths(obj, container)) if items else ())


def page_objects(page: Any, document: Any, matrix: Matrix, raster: PageRaster) -> PageObjects:
    objects = PageObjects()
    roots = (pdfium.FPDFPage_GetObject(page, index) for index in range(pdfium.FPDFPage_CountObjects(page)))
    _walk(roots, matrix, page, document, raster, objects, 0)
    return objects
