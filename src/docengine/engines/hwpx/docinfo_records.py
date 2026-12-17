"""hwpx header.xml의 글꼴·테두리·글자 모양·문단 모양·번호·스타일을 hwp5 DocInfo 레코드로 옮긴다."""

from __future__ import annotations

from typing import Any
from xml.etree.ElementTree import Element

from docengine.engines.hwp.binary import tags
from docengine.engines.hwp.binary.models import docinfo as models

from .owpml_values import (
    DIAGONAL_SHAPES,
    FONT_LANGUAGES,
    GRADATION_TYPES,
    HATCH_STYLES,
    HEADING_TYPES,
    HORIZONTAL_ALIGN,
    IMAGE_EFFECTS,
    IMAGE_FILL_MODES,
    LANGUAGES,
    LINE_SPACING_TYPES,
    LINE_TYPES,
    NO_COLOR,
    NUMBER_FORMATS,
    STROKE_SHAPES,
    Colors,
    char_code,
    child,
    children,
    enum_value,
    flag,
    integer,
    signed,
    text_attribute,
    unsigned,
    width_index,
)
from .record_writer import RecordBudget, RecordWriter, encode

#: 그림자 색 속성이 없을 때의 값. 한글이 새 글자 모양에 넣는 기본 그림자 색(0xB2B2B2)이다.
_DEFAULT_SHADOW_COLOR = 0xB2B2B2
#: 글자 모양 속성의 강조점 번호(bit 21~24) 차례.
_EMPHASIS_MARKS = (
    "NONE", "DOT_ABOVE", "RING_ABOVE", "TILDE", "CARON", "SIDE", "COLON", "GRAVE_ACCENT", "ACUTE_ACCENT",
    "CIRCUMFLEX", "MACRON", "HOOK_ABOVE", "DOT_BELOW",
)  # fmt: skip
_OUTLINE_TYPES = ("NONE", "SOLID", "DOT", "THICK", "DASH", "DASH_DOT", "DASH_DOT_DOT")
_FONT_TYPES = {"TTF": 1, "HFT": 2}
#: 문단 번호의 글자 모양 참조가 「지정 안 함」일 때 HWPX에 적히는 값.
_NO_CHAR_SHAPE = 0xFFFFFFFF


def without_switch(element: Element) -> list[Element]:
    """자식 목록에서 hp:switch를 풀어 준다. 값이 두 벌이면 hwp5 저장값과 같은 hp:default 쪽을 쓴다."""
    resolved: list[Element] = []
    for item in element:
        if item.tag != "switch":
            resolved.append(item)
            continue
        branch = child(item, "default")
        if branch is None:
            branch = child(item, "case")
        if branch is not None:
            resolved.extend(without_switch(branch))
    return resolved


class DocInfoRecords:
    """header.xml 한 부품. 본문이 참조하는 id를 hwp5 순번으로 바꾸는 표를 함께 가진다."""

    def __init__(self, head: Element, bin_parts: list[tuple[str, str]], colors: Colors, budget: RecordBudget) -> None:
        self.head = head
        self.colors = colors
        self.budget = budget
        references = child(head, "refList")
        self._references = references if references is not None else Element("refList")
        #: manifest 차례의 (항목 id, BinData 부품 경로). hwp5 BinData 번호는 이 차례의 1부터다.
        self.bin_parts = bin_parts
        self.bin_ids = {item_id: index for index, (item_id, _) in enumerate(bin_parts, 1)}
        self.border_fill_ids = self._index("borderFills", "borderFill", first=1)
        self.char_shape_ids = self._index("charProperties", "charPr")
        self.para_shape_ids = self._index("paraProperties", "paraPr")
        self.tab_def_ids = self._index("tabProperties", "tabPr")
        self.style_ids = self._index("styles", "style")
        self.numbering_ids = self._index("numberings", "numbering", first=1)
        self.bullet_ids = self._index("bullets", "bullet", first=1)

    def _items(self, group: str, name: str) -> list[Element]:
        return children(child(self._references, group), name)

    def _index(self, group: str, name: str, first: int = 0) -> dict[str, int]:
        return {item.get("id", ""): index for index, item in enumerate(self._items(group, name), first)}

    def char_shape_id(self, reference: str | None) -> int:
        return self.char_shape_ids.get(reference or "", 0)

    def para_shape_id(self, reference: str | None) -> int:
        return self.para_shape_ids.get(reference or "", 0)

    def border_fill_id(self, reference: str | None) -> int:
        """hwp5 테두리/배경 참조는 1부터 세고 0은 없음이다."""
        return self.border_fill_ids.get(reference or "", 0)

    def build(self) -> bytes:
        out = RecordWriter(self.budget)
        begin = child(self.head, "beginNum")
        out.add(
            tags.DOCUMENT_PROPERTIES,
            0,
            encode(
                models.DocumentProperties,
                section_count=integer(self.head, "secCnt", 1) & 0xFFFF,
                page_start=integer(begin, "page", 1) & 0xFFFF,
                footnote_start=integer(begin, "footnote", 1) & 0xFFFF,
                endnote_start=integer(begin, "endnote", 1) & 0xFFFF,
                picture_start=integer(begin, "pic", 1) & 0xFFFF,
                table_start=integer(begin, "tbl", 1) & 0xFFFF,
                equation_start=integer(begin, "equation", 1) & 0xFFFF,
                caret_list_id=0,
                caret_para_id=0,
                caret_char_pos=0,
            ),
        )
        faces = {face.get("lang", ""): children(face, "font") for face in self._items("fontfaces", "fontface")}
        face_lists = [faces.get(language, []) for language in FONT_LANGUAGES]
        # 아래에서 내보내는 레코드 수와 같아야 한다. id가 겹친 항목도 레코드는 하나씩 나간다.
        counts = [
            len(self.bin_parts),
            *(len(fonts) for fonts in face_lists),
            len(self._items("borderFills", "borderFill")),
            len(self._items("charProperties", "charPr")),
            len(self._items("tabProperties", "tabPr")),
            len(self._items("numberings", "numbering")),
            len(self._items("bullets", "bullet")),
            len(self._items("paraProperties", "paraPr")),
            len(self._items("styles", "style")),
            0,
        ]
        out.add(tags.ID_MAPPINGS, 0, encode(models.IdMappings, counts=counts))
        for index, (_, part) in enumerate(self.bin_parts, 1):
            # 종류 1(파일 포함), 압축 0(저장소 기본값): FileHeader를 압축 안 함으로 두므로 바이트를 그대로 읽는다.
            out.add(tags.BIN_DATA, 1, encode(models.BinData, attr=1, bin_id=index, extension=extension_of(part)))
        for fonts in face_lists:
            for font in fonts:
                out.add(tags.FACE_NAME, 1, self._face_name(font))
        for fill in self._items("borderFills", "borderFill"):
            out.add(tags.BORDER_FILL, 1, self._border_fill(fill))
        for shape in self._items("charProperties", "charPr"):
            out.add(tags.CHAR_SHAPE, 1, self._char_shape(shape))
        for tab in self._items("tabProperties", "tabPr"):
            out.add(tags.TAB_DEF, 1, self._tab_def(tab))
        for numbering in self._items("numberings", "numbering"):
            out.add(tags.NUMBERING, 1, self._numbering(numbering))
        for bullet in self._items("bullets", "bullet"):
            out.add(tags.BULLET, 1, self._bullet(bullet))
        for shape in self._items("paraProperties", "paraPr"):
            out.add(tags.PARA_SHAPE, 1, self._para_shape(shape))
        for style in self._items("styles", "style"):
            out.add(tags.STYLE, 1, self._style(style))
        return out.to_bytes()

    def _face_name(self, font: Element) -> bytes:
        substitute = child(font, "substFont")
        attr = _FONT_TYPES.get(font.get("type", ""), 0)
        if substitute is None:
            return encode(models.FaceName, attr=attr, name=font.get("face", ""))
        return encode(
            models.FaceName,
            attr=attr | 1 << 7,
            name=font.get("face", ""),
            alt_type=_FONT_TYPES.get(substitute.get("type", ""), 0),
            alt_name=substitute.get("face", ""),
        )

    def _side_line_model(self, element: Element | None) -> models.BorderLine:
        if element is None:
            return models.BorderLine(0, 0, 0)
        return models.BorderLine(
            enum_value(LINE_TYPES, element, "type", LINE_TYPES["SOLID"]),
            width_index(element.get("width")),
            self.colors.of(element.get("color")),
        )

    def fill_values(self, brush: Element | None) -> dict[str, Any]:
        """hc:fillBrush를 채우기 정보(명세 표28)의 값으로. BorderFill과 도형 요소가 같은 배치를 쓴다."""
        values: dict[str, Any] = {"fill_type": 0, "fill_extra": b""}
        if brush is None:
            return values
        fill_type = 0
        alphas: list[int] = []
        solid, gradation, image = child(brush, "winBrush"), child(brush, "gradation"), child(brush, "imgBrush")
        if solid is not None:
            fill_type |= models.FILL_SOLID
            values["solid"] = models.SolidFill(
                self.colors.of(solid.get("faceColor"), NO_COLOR),
                self.colors.of(solid.get("hatchColor")),
                HATCH_STYLES.get(solid.get("hatchStyle", ""), -1),
            )
            alphas.append(integer(solid, "alpha") & 0xFF)
        if gradation is not None:
            fill_type |= models.FILL_GRADIENT
            stops = [self.colors.of(item.get("value")) for item in children(gradation, "color")]
            # hwp5는 색이 셋 이상이면 색마다 위치를 저장한다. HWPX에는 없어 고르게 나눈다(검증 안 됨).
            positions = [round(100 * index / (len(stops) - 1)) for index in range(len(stops))] if len(stops) > 2 else []
            values["gradient"] = models.GradientFill(
                enum_value(GRADATION_TYPES, gradation, "type", GRADATION_TYPES["LINEAR"]),
                signed(integer(gradation, "angle")),
                signed(integer(gradation, "centerX")),
                signed(integer(gradation, "centerY")),
                signed(integer(gradation, "step")),
                stops,
                positions,
            )
            values["fill_extra"] = bytes([integer(gradation, "stepCenter", 50) & 0xFF])
            alphas.append(integer(gradation, "alpha") & 0xFF)
        if image is not None:
            fill_type |= models.FILL_IMAGE
            picture = child(image, "img")
            values["image"] = models.ImageFill(
                enum_value(IMAGE_FILL_MODES, image, "mode"),
                signed(integer(picture, "bright"), 8),
                signed(integer(picture, "contrast"), 8),
                enum_value(IMAGE_EFFECTS, picture, "effect"),
                self.bin_ids.get(text_attribute(picture, "binaryItemIDRef"), 0),
            )
            alphas.append(integer(picture, "alpha") & 0xFF)
        values["fill_type"] = fill_type
        if alphas:
            values["fill_alphas"] = alphas
        return values

    def _border_fill(self, fill: Element) -> bytes:
        slash, back_slash = child(fill, "slash"), child(fill, "backSlash")
        attr = flag(fill, "threeD") | flag(fill, "shadow") << 1
        attr |= enum_value(DIAGONAL_SHAPES, slash, "type") << 2 | enum_value(DIAGONAL_SHAPES, back_slash, "type") << 5
        attr |= flag(slash, "Crooked") << 8 | flag(back_slash, "Crooked") << 10
        attr |= flag(slash, "isCounter") << 11 | flag(back_slash, "isCounter") << 12
        attr |= (fill.get("centerLine", "NONE") != "NONE") << 13
        sides = ("leftBorder", "rightBorder", "topBorder", "bottomBorder")
        return encode(
            models.BorderFill,
            attr=attr,
            borders=[self._side_line_model(child(fill, side)) for side in sides],
            diagonal=self._side_line_model(child(fill, "diagonal")),
            **self.fill_values(child(fill, "fillBrush")),
        )

    def _char_shape(self, shape: Element) -> bytes:
        def per_language(name: str, default: int) -> list[int]:
            element = child(shape, name)
            return [integer(element, language, default) for language in LANGUAGES]

        underline, strike = child(shape, "underline"), child(shape, "strikeout")
        outline, shadow = child(shape, "outline"), child(shape, "shadow")
        attr = (child(shape, "italic") is not None) << 0 | (child(shape, "bold") is not None) << 1
        if underline is not None and underline.get("type", "NONE") != "NONE":
            attr |= {"BOTTOM": 1, "CENTER": 2, "TOP": 3}.get(underline.get("type", ""), 1) << 2
            attr |= enum_value(STROKE_SHAPES, underline, "shape") << 4
        outline_type = text_attribute(outline, "type", "NONE")
        attr |= (_OUTLINE_TYPES.index(outline_type) if outline_type in _OUTLINE_TYPES else 0) << 8
        attr |= {"NONE": 0, "DROP": 1, "CONTINUOUS": 2}.get(text_attribute(shadow, "type", "NONE"), 0) << 11
        attr |= (child(shape, "emboss") is not None) << 13 | (child(shape, "engrave") is not None) << 14
        attr |= (child(shape, "supscript") is not None) << 15 | (child(shape, "subscript") is not None) << 16
        if strike is not None and strike.get("shape", "NONE") != "NONE":
            # 한글이 「취소선 있음」으로 읽는 값은 bit 18~20이 0이 아니고 모양이 선 종류 안에 있는 경우다.
            attr |= 1 << 18 | enum_value(STROKE_SHAPES, strike, "shape") << 26
        mark = shape.get("symMark", "NONE")
        attr |= (_EMPHASIS_MARKS.index(mark) if mark in _EMPHASIS_MARKS else 0) << 21
        attr |= flag(shape, "useFontSpace") << 25 | flag(shape, "useKerning") << 30
        return encode(
            models.CharShape,
            face_ids=[integer(child(shape, "fontRef"), language) & 0xFFFF for language in LANGUAGES],
            ratios=[value & 0xFF for value in per_language("ratio", 100)],
            spacings=[signed(value, 8) for value in per_language("spacing", 0)],
            rel_sizes=[value & 0xFF for value in per_language("relSz", 100)],
            offsets=[signed(value, 8) for value in per_language("offset", 0)],
            base_size=signed(integer(shape, "height", 1000)),
            attr=attr,
            shadow_gap_x=signed(integer(shadow, "offsetX", 10), 8),
            shadow_gap_y=signed(integer(shadow, "offsetY", 10), 8),
            text_color=self.colors.of(shape.get("textColor")),
            underline_color=self.colors.of(text_attribute(underline, "color", "#000000")),
            shade_color=self.colors.of(shape.get("shadeColor"), NO_COLOR),
            shadow_color=self.colors.of(shadow.get("color") if shadow is not None else None, _DEFAULT_SHADOW_COLOR),
            border_fill_id=self.border_fill_id(shape.get("borderFillIDRef")),
            strike_color=self.colors.of(text_attribute(strike, "color", "#000000")),
        )

    def _tab_def(self, tab: Element) -> bytes:
        kinds = {"LEFT": 0, "RIGHT": 1, "CENTER": 2, "DECIMAL": 3}
        items = [
            models.Tab(
                unsigned(integer(item, "pos")),
                enum_value(kinds, item, "type"),
                enum_value(LINE_TYPES, item, "leader"),
                0,
            )
            for item in without_switch(tab)
            if item.tag == "tabItem"
        ]
        attr = flag(tab, "autoTabLeft") | flag(tab, "autoTabRight") << 1
        return encode(models.TabDef, attr=attr, count=len(items), tabs=items)

    def _numbering_level(self, head: Element | None) -> models.NumberingLevel:
        if head is None:
            return models.NumberingLevel(0, 0, 0, -1, "")
        attr = {"LEFT": 0, "CENTER": 1, "RIGHT": 2}.get(head.get("align", "LEFT"), 0)
        attr |= flag(head, "useInstWidth") << 2 | flag(head, "autoIndent") << 3
        attr |= (head.get("textOffsetType", "PERCENT") != "PERCENT") << 4
        attr |= enum_value(NUMBER_FORMATS, head, "numFormat") << 5
        reference = integer(head, "charPrIDRef", _NO_CHAR_SHAPE)
        shape_id = -1 if reference == _NO_CHAR_SHAPE else self.char_shape_ids.get(str(reference), -1)
        return models.NumberingLevel(
            attr,
            signed(integer(head, "widthAdjust"), 16),
            signed(integer(head, "textOffset"), 16),
            shape_id,
            head.text or "",
        )

    def _numbering(self, numbering: Element) -> bytes:
        heads = {integer(head, "level", 1): head for head in children(numbering, "paraHead")}
        levels = [self._numbering_level(heads.get(level)) for level in range(1, 11)]
        starts = [unsigned(integer(heads.get(level), "start", 1)) for level in range(1, 11)]
        return encode(
            models.Numbering,
            levels=levels[:7],
            start_number=integer(numbering, "start") & 0xFFFF,
            level_start_numbers=starts[:7],
            extended_levels=levels[7:],
            extended_start_numbers=starts[7:],
        )

    def _bullet(self, bullet: Element) -> bytes:
        head = self._numbering_level(child(bullet, "paraHead"))
        return encode(
            models.Bullet,
            attr=head.attr,
            width_adjust=head.width_adjust,
            distance=head.distance,
            char_shape_id=head.char_shape_id,
            char=char_code(bullet.get("char")),
            image_bullet_id=0,
            image_contrast=0,
            image_brightness=0,
            image_effect=0,
            image_id=0,
            check_char=char_code(bullet.get("checkedChar")),
        )

    def _para_shape(self, shape: Element) -> bytes:
        parts = {item.tag: item for item in without_switch(shape)}
        align, breaks, border = parts.get("align"), parts.get("breakSetting"), parts.get("border")
        margin, spacing, auto_spacing = parts.get("margin"), parts.get("lineSpacing"), parts.get("autoSpacing")
        # 개요 8~10수준은 hp:switch의 hp:case 쪽에만 개요로 적혀 있어 처음 나오는 hh:heading을 쓴다.
        heading = next(iter(shape.iter("heading")), None)
        heading_type = text_attribute(heading, "type", "NONE")
        level = integer(heading, "level")
        spacing_type = enum_value(LINE_SPACING_TYPES, spacing, "type")
        attr1 = spacing_type | enum_value(HORIZONTAL_ALIGN, align, "horizontal") << 2
        attr1 |= {"KEEP_WORD": 0, "HYPHENATION": 1, "BREAK_WORD": 2}.get(
            text_attribute(breaks, "breakLatinWord"), 0
        ) << 5
        attr1 |= (text_attribute(breaks, "breakNonLatinWord", "KEEP_WORD") == "KEEP_WORD") << 7
        attr1 |= flag(shape, "snapToGrid") << 8 | (integer(shape, "condense") & 0x7F) << 9
        attr1 |= flag(breaks, "widowOrphan") << 16 | flag(breaks, "keepWithNext") << 17
        attr1 |= flag(breaks, "keepLines") << 18 | flag(breaks, "pageBreakBefore") << 19
        attr1 |= {"BASELINE": 0, "TOP": 1, "CENTER": 2, "BOTTOM": 3}.get(text_attribute(align, "vertical"), 0) << 20
        attr1 |= flag(shape, "fontLineHeight") << 22 | HEADING_TYPES.get(heading_type, 0) << 23
        # 속성의 수준 3비트는 6에서 멈춘다. 7 이상은 뒤의 개요 수준 필드가 담는다(ParaShape.level).
        attr1 |= min(max(level, 0), 6) << 25 | flag(border, "connect") << 28 | flag(border, "ignoreMargin") << 29
        reference = text_attribute(heading, "idRef", "0")
        if heading_type == "BULLET":
            numbering_id = self.bullet_ids.get(reference, 0)
        elif heading_type == "NUMBER":
            numbering_id = self.numbering_ids.get(reference, 0)
        else:
            numbering_id = 0
        attr2 = {"BREAK": 0, "SQUEEZE": 1, "KEEP": 2}.get(text_attribute(breaks, "lineWrap"), 0)
        attr2 |= flag(auto_spacing, "eAsianEng") << 4 | flag(auto_spacing, "eAsianNum") << 5
        line_spacing = integer(spacing, "value", 160)
        offsets = ("offsetLeft", "offsetRight", "offsetTop", "offsetBottom")
        return encode(
            models.ParaShape,
            attr1=attr1,
            left_margin=signed(integer(child(margin, "left"), "value")),
            right_margin=signed(integer(child(margin, "right"), "value")),
            indent=signed(integer(child(margin, "intent"), "value")),
            space_before=signed(integer(child(margin, "prev"), "value")),
            space_after=signed(integer(child(margin, "next"), "value")),
            legacy_line_spacing=signed(line_spacing),
            tab_def_id=self.tab_def_ids.get(shape.get("tabPrIDRef", ""), 0),
            numbering_id=numbering_id,
            border_fill_id=self.border_fill_id(text_attribute(border, "borderFillIDRef")),
            border_spacing=[signed(integer(border, name), 16) for name in offsets],
            attr2=attr2,
            attr3=spacing_type,
            new_line_spacing=unsigned(line_spacing),
            outline_level=min(max(level, 0), 9),
        )

    def _style(self, style: Element) -> bytes:
        return encode(
            models.Style,
            local_name=style.get("name", ""),
            name=style.get("engName", ""),
            attr=1 if style.get("type") == "CHAR" else 0,
            next_style_id=self.style_ids.get(style.get("nextStyleIDRef", ""), 0) & 0xFF,
            lang_id=signed(integer(style, "langID"), 16),
            para_shape_id=self.para_shape_id(style.get("paraPrIDRef")),
            char_shape_id=self.char_shape_id(style.get("charPrIDRef")),
            unknown_0=0,
        )


def extension_of(part: str) -> str:
    name = part.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""
