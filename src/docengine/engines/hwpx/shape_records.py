"""hwpx 그리기 개체(도형·그림·묶음·OLE)를 hwp5 개체 요소(SHAPE_COMPONENT)와 도형별 레코드로 옮긴다."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING, Any
from xml.etree.ElementTree import Element

from docengine.engines.hwp.binary import tags
from docengine.engines.hwp.binary.models import controls as control_models
from docengine.engines.hwp.binary.models import docinfo as fill_models
from docengine.engines.hwp.binary.models import shapes as models

from .owpml_values import (
    ARROW_SIZES,
    ARROW_STYLES,
    IMAGE_EFFECTS,
    LINE_TYPES,
    child,
    children,
    enum_value,
    flag,
    integer,
    signed,
    text_attribute,
    unsigned,
)
from .record_writer import encode

if TYPE_CHECKING:
    from .section_records import SectionRecords

#: 그리기 개체 요소 이름 → 도형 컨트롤 ID 글자.
SHAPE_IDS = {
    "rect": "$rec", "ellipse": "$ell", "arc": "$arc", "polygon": "$pol", "curve": "$cur", "line": "$lin",
    "connectLine": "$col", "pic": "$pic", "container": "$con", "ole": "$ole",
}  # fmt: skip
#: 선 정보·채우기 없이 행렬에서 끝나는 도형(binary/models/shapes.py _NO_LINE_INFO와 같다).
_NO_LINE_INFO = frozenset({"pic", "ole"})
_IDENTITY = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
#: 연결선 종류(hp:connectLine type) → ShapeLine.attr. 3 이상은 꺾인 선, 6 이상은 곡선이다(hwp_layout/objects.py).
_CONNECTOR_TYPES = {
    "STRAIGHT_NOARROW": 0, "STRAIGHT_ONEWAY": 1, "STRAIGHT_BOTH": 2, "STROKE_NOARROW": 3, "STROKE_ONEWAY": 4,
    "STROKE_BOTH": 5, "ARC_NOARROW": 6, "ARC_ONEWAY": 7, "ARC_BOTH": 8,
}  # fmt: skip
_ARC_TYPES = {"NORMAL": 0, "PIE": 1, "CHORD": 2}


def write_shape(section: SectionRecords, shape: Element, level: int) -> None:
    """그리기 개체 컨트롤: 개체 공통 속성, 캡션, 개체 요소와 그 아래 도형·글상자."""
    section.located[section.object_header(shape, tags.GSO_CTRL, level)] = shape
    section.captions(shape, level + 1)
    _component(section, shape, level + 1, owner=shape, top=True)


def write_placeholder(section: SectionRecords, element: Element, level: int) -> None:
    """그리지 못하는 개체 자리: 크기만 가진 선·채우기 없는 사각형 개체. 줄 안 자리와 본문 배치는 지켜진다."""
    section.object_header(element, tags.GSO_CTRL, level)
    size = child(element, "sz")
    width, height = unsigned(integer(size, "width")), unsigned(integer(size, "height"))
    values = _component_values("rect", None, width, height)
    values.update(gso_ctrl_id=values["ctrl_id"], line_color=0, line_width=0, line_attr=0, outline_style=0)
    payload = encode(models.GsoShapeComponent, **values) + _fill_tail(section, None)
    section.out.add(tags.SHAPE_COMPONENT, level + 1, payload)
    corners = [0, 0, signed(width), 0, signed(width), signed(height), 0, signed(height)]
    section.out.add(
        tags.SHAPE_COMPONENT_RECTANGLE, level + 2, encode(models.ShapeRectangle, round_ratio=0, corners=corners)
    )


def _matrix(element: Element | None) -> tuple[float, ...]:
    if element is None:
        return _IDENTITY
    values = []
    for index in range(1, 7):
        try:
            values.append(float(element.get(f"e{index}", "0")))
        except ValueError:
            values.append(0.0)
    return tuple(values)


def _component_values(name: str, shape: Element | None, width: int = 0, height: int = 0) -> dict[str, Any]:
    """개체 요소 속성(명세 표83). shape가 없으면 주어진 크기의 변환 없는 요소다."""
    offset, original, current = child(shape, "offset"), child(shape, "orgSz"), child(shape, "curSz")
    flip, rotation, rendering = child(shape, "flip"), child(shape, "rotationInfo"), child(shape, "renderingInfo")
    original_width = integer(original, "width", width)
    original_height = integer(original, "height", height)
    pairs = [
        (_matrix(scale), _matrix(turn))
        for scale, turn in zip(children(rendering, "scaMatrix"), children(rendering, "rotMatrix"), strict=False)
    ]
    return {
        "ctrl_id": tags.ctrl_id(SHAPE_IDS[name]),
        "offset_x": signed(integer(offset, "x")),
        "offset_y": signed(integer(offset, "y")),
        "group_level": integer(shape, "groupLevel") & 0xFFFF,
        "local_version": 1,
        "original_width": unsigned(original_width),
        "original_height": unsigned(original_height),
        # 현재 크기가 0으로 적힌 요소는 원래 크기를 쓴다(짝 shapecontainer-2·matrix: hwp5 값이 원래 크기와 같다).
        "current_width": signed(integer(current, "width") or original_width),
        "current_height": signed(integer(current, "height") or original_height),
        "flags": flag(flip, "horizontal") | flag(flip, "vertical") << 1,
        "rotation": signed(integer(rotation, "angle"), 16),
        "rotation_center_x": signed(integer(rotation, "centerX")),
        "rotation_center_y": signed(integer(rotation, "centerY")),
        "translation": _matrix(child(rendering, "transMatrix")),
        "scale_rotation": pairs or [(_IDENTITY, _IDENTITY)],
    }


def _line_attr(line: Element | None) -> int:
    """도형 선 속성: 선 종류(bit 0~5), 끝 모양(6~9), 화살표 모양(10~15, 16~21)·크기(22~25, 26~29)·채움(30, 31)."""
    if line is None:
        return 0
    attr = enum_value(LINE_TYPES, line, "style")
    attr |= {"ROUND": 0, "FLAT": 1}.get(text_attribute(line, "endCap", "FLAT"), 1) << 6
    attr |= enum_value(ARROW_STYLES, line, "headStyle") << 10 | enum_value(ARROW_STYLES, line, "tailStyle") << 16
    attr |= enum_value(ARROW_SIZES, line, "headSz", ARROW_SIZES["MEDIUM_MEDIUM"]) << 22
    attr |= enum_value(ARROW_SIZES, line, "tailSz", ARROW_SIZES["MEDIUM_MEDIUM"]) << 26
    attr |= flag(line, "headfill") << 30 | flag(line, "tailfill") << 31
    return unsigned(attr)


def _fill_tail(section: SectionRecords, brush: Element | None) -> bytes:
    """개체 요소의 선 정보 뒤에 오는 채우기 정보(명세 표28). 조판이 이 바이트를 직접 읽는다."""
    border_fill = fill_models.BorderFill()
    no_line = fill_models.BorderLine(0, 0, 0)
    border_fill.values.update(attr=0, borders=[no_line] * 4, diagonal=no_line, **section.info.fill_values(brush))
    # BorderFill의 채우기와 배치가 같아 그 인코딩에서 속성(2바이트)과 테두리 다섯 개(6바이트씩)를 뗀다.
    return border_fill.encode()[2 + 6 * 5 :]


def _component(section: SectionRecords, shape: Element, level: int, owner: Element, top: bool) -> None:
    """개체 요소 하나와 그 아래 글상자·도형 레코드. 묶음이면 자식 요소를 한 단 깊게 잇는다."""
    name = shape.tag
    values = _component_values(name, shape)
    parts = [item for item in shape if item.tag in SHAPE_IDS] if name == "container" else []
    tail = b""
    if name == "container":
        values["child_ctrl_ids"] = [tags.ctrl_id(SHAPE_IDS[part.tag]) for part in parts][:0xFFFF]
    elif name not in _NO_LINE_INFO:
        line = child(shape, "lineShape")
        outline = {"NORMAL": 0, "OUTER": 1, "INNER": 2}.get(text_attribute(line, "outlineStyle", "NORMAL"), 0)
        values.update(
            line_color=section.colors.of(text_attribute(line, "color", "#000000")),
            line_width=signed(integer(line, "width")),
            line_attr=_line_attr(line),
            outline_style=outline,
        )
        tail = _fill_tail(section, child(shape, "fillBrush"))
    if top:
        values["gso_ctrl_id"] = values["ctrl_id"]
    model = models.GsoShapeComponent if top else models.ShapeComponent
    section.out.add(tags.SHAPE_COMPONENT, level, encode(model, **values) + tail)
    text = child(shape, "drawText")
    if text is not None:
        count, attr = section.list_attributes(text)
        margin = child(text, "textMargin")
        header = encode(
            control_models.TextBoxListHeader,
            para_count=count,
            unknown=0,
            attr=attr,
            margins=[signed(integer(margin, side), 16) for side in ("left", "right", "top", "bottom")],
            max_width=unsigned(integer(text, "lastWidth")),
        )
        section.sub_list(text, level + 1, header)
    geometry = _GEOMETRY.get(name)
    if geometry is not None:
        record = geometry(section, shape, level + 1)
        if name == "pic":
            # 그림 레코드의 원본 위치는 그 그림을 담은 맨 위 개체 요소를 가리킨다(hwp5 TreeBuilder와 같다).
            section.located[record] = owner
    for part in parts:
        _component(section, part, level + 1, owner, top=False)


def _point(shape: Element, name: str) -> tuple[int, int]:
    element = child(shape, name)
    return signed(integer(element, "x")), signed(integer(element, "y"))


def _corners(shape: Element | None) -> list[int]:
    if shape is None:
        return [0] * 8
    return [value for name in ("pt0", "pt1", "pt2", "pt3") for value in _point(shape, name)]


def _rectangle(section: SectionRecords, shape: Element, level: int) -> int:
    payload = encode(models.ShapeRectangle, round_ratio=integer(shape, "ratio") & 0xFF, corners=_corners(shape))
    return section.out.add(tags.SHAPE_COMPONENT_RECTANGLE, level, payload)


def _line(section: SectionRecords, shape: Element, level: int) -> int:
    (start_x, start_y), (end_x, end_y) = _point(shape, "startPt"), _point(shape, "endPt")
    payload = encode(
        models.ShapeLine, start_x=start_x, start_y=start_y, end_x=end_x, end_y=end_y, attr=flag(shape, "isReverseHV")
    )
    return section.out.add(tags.SHAPE_COMPONENT_LINE, level, payload)


def _connect_line(section: SectionRecords, shape: Element, level: int) -> int:
    start, end = child(shape, "startPt"), child(shape, "endPt")
    points = children(child(shape, "controlPoints"), "point")
    payload = encode(
        models.ShapeLine,
        start_x=signed(integer(start, "x")),
        start_y=signed(integer(start, "y")),
        end_x=signed(integer(end, "x")),
        end_y=signed(integer(end, "y")),
        attr=enum_value(_CONNECTOR_TYPES, shape, "type"),
    )
    # 연결 대상(시작·끝의 개체 id와 순번), 꺾임점 수, 점마다 x·y·종류(ShapeLine.connector_points가 읽는 배치).
    targets = struct.pack(
        "<IIIII",
        unsigned(integer(start, "subjectIDRef")),
        unsigned(integer(start, "subjectIdx")),
        unsigned(integer(end, "subjectIDRef")),
        unsigned(integer(end, "subjectIdx")),
        len(points),
    )
    route = b"".join(
        struct.pack("<iiH", signed(integer(point, "x")), signed(integer(point, "y")), integer(point, "type") & 0xFFFF)
        for point in points
    )
    return section.out.add(tags.SHAPE_COMPONENT_LINE, level, payload + targets + route)


def _ellipse(section: SectionRecords, shape: Element, level: int) -> int:
    names = ("center", "ax1", "ax2", "start1", "end1", "start2", "end2")
    fields = ("center", "axis1", "axis2", "start", "end", "start2", "end2")
    values: dict[str, int] = {}
    for name, field in zip(names, fields, strict=True):
        values[f"{field}_x"], values[f"{field}_y"] = _point(shape, name)
    attr = flag(shape, "intervalDirty") | flag(shape, "hasArcPr") << 1 | enum_value(_ARC_TYPES, shape, "arcType") << 2
    return section.out.add(tags.SHAPE_COMPONENT_ELLIPSE, level, encode(models.ShapeEllipse, attr=attr, **values))


def _arc(section: SectionRecords, shape: Element, level: int) -> int:
    (center_x, center_y), (axis1_x, axis1_y), (axis2_x, axis2_y) = (
        _point(shape, "center"),
        _point(shape, "ax1"),
        _point(shape, "ax2"),
    )
    payload = encode(
        models.ShapeArc,
        arc_type=enum_value(_ARC_TYPES, shape, "type"),
        center_x=center_x,
        center_y=center_y,
        axis1_x=axis1_x,
        axis1_y=axis1_y,
        axis2_x=axis2_x,
        axis2_y=axis2_y,
    )
    return section.out.add(tags.SHAPE_COMPONENT_ARC, level, payload)


def _polygon(section: SectionRecords, shape: Element, level: int) -> int:
    points = [(signed(integer(point, "x")), signed(integer(point, "y"))) for point in children(shape, "pt")]
    # 한글은 점 뒤에 4바이트를 더 둔다(ShapePolygon의 tail).
    return section.out.add(tags.SHAPE_COMPONENT_POLYGON, level, encode(models.ShapePolygon, points=points) + bytes(4))


def _curve(section: SectionRecords, shape: Element, level: int) -> int:
    segments = children(shape, "seg")
    points = [(signed(integer(segments[0], "x1")), signed(integer(segments[0], "y1")))] if segments else []
    points += [(signed(integer(segment, "x2")), signed(integer(segment, "y2"))) for segment in segments]
    kinds = bytes(1 if segment.get("type", "CURVE") == "CURVE" else 0 for segment in segments)
    payload = encode(models.ShapeCurve, points=points, segment_types=kinds)
    return section.out.add(tags.SHAPE_COMPONENT_CURVE, level, payload + bytes(4))


def _picture(section: SectionRecords, shape: Element, level: int) -> int:
    clip, margin, image, line = (
        child(shape, "imgClip"),
        child(shape, "inMargin"),
        child(shape, "img"),
        child(shape, "lineShape"),
    )
    payload = encode(
        models.ShapePicture,
        border_color=section.colors.of(text_attribute(line, "color", "#000000")),
        border_width=signed(integer(line, "width")),
        border_attr=_line_attr(line),
        corners=_corners(child(shape, "imgRect")),
        crop_left=signed(integer(clip, "left")),
        crop_top=signed(integer(clip, "top")),
        crop_right=signed(integer(clip, "right")),
        crop_bottom=signed(integer(clip, "bottom")),
        inner_margins=[signed(integer(margin, side), 16) for side in ("left", "right", "top", "bottom")],
        brightness=signed(integer(image, "bright"), 8),
        contrast=signed(integer(image, "contrast"), 8),
        effect=enum_value(IMAGE_EFFECTS, image, "effect"),
        bin_data_id=section.info.bin_ids.get(text_attribute(image, "binaryItemIDRef"), 0) & 0xFFFF,
        border_alpha=integer(image, "alpha") & 0xFF,
        instance_id=unsigned(integer(shape, "instid")),
        effect_flags=0,
    )
    return section.out.add(tags.SHAPE_COMPONENT_PICTURE, level, payload)


def _ole(section: SectionRecords, shape: Element, level: int) -> int:
    extent, line = child(shape, "extent"), child(shape, "lineShape")
    payload = encode(
        models.ShapeOle,
        # 조판은 BinData 번호만 읽는다. 속성에는 표현 방식(내용 1)만 적는다.
        attr=1,
        extent_x=signed(integer(extent, "x")),
        extent_y=signed(integer(extent, "y")),
        bin_data_id=section.info.bin_ids.get(shape.get("binaryItemIDRef", ""), 0) & 0xFFFF,
        border_color=section.colors.of(text_attribute(line, "color", "#000000")),
        border_width=signed(integer(line, "width")),
        border_attr=_line_attr(line),
    )
    return section.out.add(tags.SHAPE_COMPONENT_OLE, level, payload)


_GEOMETRY = {
    "rect": _rectangle,
    "line": _line,
    "connectLine": _connect_line,
    "ellipse": _ellipse,
    "arc": _arc,
    "polygon": _polygon,
    "curve": _curve,
    "pic": _picture,
    "ole": _ole,
}
