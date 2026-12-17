"""hwpx section*.xml의 문단·컨트롤·표를 hwp5 BodyText 레코드로 옮긴다.

문단 글의 글자 위치는 hwp5와 같이 센다(컨트롤 자리 8, 문단 끝 13). hp:lineseg의 textpos가 그 위치를 가리킨다.
"""

from __future__ import annotations

import re
import struct
from collections import Counter
from xml.etree.ElementTree import Element

from docengine.engines.hwp.binary import tags
from docengine.engines.hwp.binary.models import controls as models
from docengine.engines.hwp.binary.models import paragraph as text_models

from . import shape_records
from .docinfo_records import DocInfoRecords
from .owpml_values import (
    APPLY_PAGE_TYPES,
    AUTO_NUMBER_KINDS,
    FIELD_CONTROL_IDS,
    HEIGHT_REL_TO,
    HORIZONTAL_ALIGN,
    HORZ_REL_TO,
    LINE_TYPES,
    NUMBER_FORMATS,
    NUMBERING_KINDS,
    OBJECT_ALIGN,
    PAGE_NUMBER_POSITIONS,
    TEXT_FLOW,
    TEXT_WRAP,
    UNKNOWN_FIELD_ID,
    VERT_REL_TO,
    VERTICAL_ALIGN,
    WIDTH_REL_TO,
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

#: hp:t 안의 빈 요소 → hwp5 문단 글의 1글자 제어 문자(줄바꿈 10, 하이픈 24, 묶음 빈칸 30, 고정폭 빈칸 31).
_INLINE_CHARS = {"lineBreak": "\n", "hyphen": "\x18", "nbSpace": "\x1e", "fwSpace": "\x1f"}
#: 글자 자리를 차지하지 않는 표식. hwp5에서는 문단 글이 아니라 범위 태그(PARA_RANGE_TAG)다.
_RANGE_MARKS = frozenset({"markpenBegin", "markpenEnd", "insertBegin", "insertEnd", "deleteBegin", "deleteEnd"})
#: 명세 표6 제어 문자 코드.
_SECTION_COLUMN, _FIELD_BEGIN, _FIELD_END, _TITLE_MARK, _OBJECT = 2, 3, 4, 8, 11
_HIDDEN_COMMENT, _HEADER_FOOTER, _NOTE, _AUTO_NUMBER, _PAGE_CONTROL, _MARK, _OVERLAY = 15, 16, 17, 18, 21, 22, 23
#: 컨트롤 요소 이름 → (제어 문자 코드, 컨트롤 ID). 그리기 개체와 필드는 control_code가 따로 정한다.
_CONTROL_CODES = {
    "secPr": (_SECTION_COLUMN, tags.SECTION_DEF_CTRL),
    "colPr": (_SECTION_COLUMN, tags.COLUMN_DEF_CTRL),
    "tbl": (_OBJECT, tags.TABLE_CTRL),
    "equation": (_OBJECT, tags.EQUATION_CTRL),
    "header": (_HEADER_FOOTER, tags.HEADER_CTRL),
    "footer": (_HEADER_FOOTER, tags.FOOTER_CTRL),
    "footNote": (_NOTE, tags.FOOTNOTE_CTRL),
    "endNote": (_NOTE, tags.ENDNOTE_CTRL),
    "autoNum": (_AUTO_NUMBER, tags.AUTO_NUMBER_CTRL),
    "newNum": (_PAGE_CONTROL, tags.NEW_NUMBER_CTRL),
    "pageNum": (_PAGE_CONTROL, tags.PAGE_NUMBER_POS_CTRL),
    "pageHiding": (_PAGE_CONTROL, tags.PAGE_HIDE_CTRL),
    "pageNumCtrl": (_PAGE_CONTROL, tags.PAGE_ODD_EVEN_CTRL),
    "bookmark": (_MARK, tags.BOOKMARK_CTRL),
    "indexmark": (_MARK, tags.INDEX_MARK_CTRL),
    "hiddenComment": (_HIDDEN_COMMENT, tags.HIDDEN_COMMENT_CTRL),
    "compose": (_OVERLAY, tags.OVERLAP_CTRL),
    "dutmal": (_OVERLAY, tags.DUTMAL_CTRL),
}
#: 글자 겹침 테두리 종류(hp:compose circleType) → OverlapCtrl.border_type. 검증 안 됨: 말뭉치에는 CHAR만 있다.
_OVERLAP_BORDERS = {
    "CHAR": 0, "SHAPE_CIRCLE": 1, "SHAPE_REVERSAL_CIRCLE": 2, "SHAPE_RECTANGLE": 3, "SHAPE_REVERSAL_RECTANGLE": 4,
    "SHAPE_TRIANGLE": 5, "SHAPE_REVERSAL_TIRANGLE": 6, "SHAPE_LIGHT": 7, "SHAPE_RHOMBUS": 8,
    "SHAPE_REVERSAL_RHOMBUS": 9, "SHAPE_ROUNDED_RECTANGLE": 10,
}  # fmt: skip
#: 표 하나의 행 수 상한(TABLE 레코드의 행 수가 u16).
_MAX_TABLE_ROWS = 0xFFFF
#: 바탕쪽 종류 → 구역 정의 속성 비트(hwp_layout/decor.py master_pages가 읽는 비트).
_MASTER_PAGE_BITS = {"BOTH": 29, "EVEN": 30, "ODD": 31}
_TEXT_DIRECTIONS = {"HORIZONTAL": 0, "VERTICAL": 1, "VERTICALALL": 2}
#: 요소 글에 그대로 적힌 0~31 문자. PARA_TEXT에 그대로 넣으면 8글자 제어 문자로 읽혀 글자 위치가 어긋난다.
_RAW_CONTROL = re.compile(r"([\x00-\x1f])")
_LINE_WRAPS = {"BREAK": 0, "SQUEEZE": 1, "KEEP": 2}


def control_char(code: int, ctrl_id: int = 0, data: bytes | None = None) -> text_models.ControlChar:
    """8글자 자리 제어 문자. 코드 뒤 12바이트(확장 컨트롤은 앞 4바이트가 컨트롤 ID)와 끝의 코드 반복이다."""
    body = data if data is not None else struct.pack("<I8x", ctrl_id)
    return text_models.ControlChar(code, body + struct.pack("<H", code))


class SectionRecords:
    """구역 하나의 레코드 목록과, 조판이 알려 주는 원본 위치를 XML 요소로 되돌리는 표."""

    def __init__(self, info: DocInfoRecords, master_pages: dict[str, Element], budget: RecordBudget) -> None:
        self.info = info
        self.colors = info.colors
        self.out = RecordWriter(budget)
        #: masterPage id → 그 부품(masterpageN.xml)의 뿌리 요소.
        self.master_pages = master_pages
        #: 바탕쪽은 구역의 첫 구역 정의에서 한 번만 펼친다. 바탕쪽 안이나 뒤 문단의 구역 정의가 다시 펼치면 작은 입력이 레코드를 불린다.
        self._master_pages_expanded = False
        #: 레코드 위치 → 그 레코드가 나타내는 XML 요소(문단 p, 표 tbl, 요소를 만드는 컨트롤, 그림을 담은 맨 위 개체).
        self.located: dict[int, Element] = {}
        #: 표 칸 첫 문단의 레코드 위치 → 칸 요소(tc).
        self.cell_firsts: dict[int, Element] = {}
        #: 대응 레코드를 만들지 못해 그리지 않는 개체의 요소 이름별 수.
        self.unsupported: Counter[str] = Counter()

    def build(self, root: Element) -> bytes:
        self.paragraphs(children(root, "p"), 0)
        return self.out.to_bytes()

    # --- 문단 ---------------------------------------------------------------------------------------

    def paragraphs(self, paragraphs: list[Element], level: int) -> None:
        for index, paragraph in enumerate(paragraphs):
            self.paragraph(paragraph, level, last=index == len(paragraphs) - 1)

    def paragraph(self, paragraph: Element, level: int, last: bool) -> None:
        text = _ParagraphText(self.info)
        for run in children(paragraph, "run"):
            text.start_run(run)
            for item in run:
                if item.tag == "t":
                    text.add_text_element(item)
                elif item.tag == "ctrl":
                    for control in item:
                        if control.tag == "fieldEnd":
                            text.add_control(_FIELD_END, 0)
                        else:
                            text.add_extended(control, *self.control_code(control))
                elif item.tag == "switch":
                    # hp:case는 새 형식(OOXML 차트), hp:default는 hwp5와 같은 개체(OLE)다.
                    for control in _switch_controls(item):
                        text.add_extended(control, *self.control_code(control))
                elif item.tag not in _RANGE_MARKS:
                    text.add_extended(item, *self.control_code(item))
        text.finish()
        segments = [
            text_models.LineSeg(
                unsigned(integer(segment, "textpos")),
                signed(integer(segment, "vertpos")),
                signed(integer(segment, "vertsize")),
                signed(integer(segment, "textheight")),
                signed(integer(segment, "baseline")),
                signed(integer(segment, "spacing")),
                signed(integer(segment, "horzpos")),
                signed(integer(segment, "horzsize")),
                unsigned(integer(segment, "flags")),
            )
            for array in children(paragraph, "linesegarray")
            for segment in children(array, "lineseg")
        ]
        control_names = {control.tag for control in text.controls}
        break_type = flag(paragraph, "pageBreak") << 2 | flag(paragraph, "columnBreak") << 3
        break_type |= ("secPr" in control_names) | ("colPr" in control_names) << 1
        header = self.out.add(
            tags.PARA_HEADER,
            level,
            encode(
                text_models.ParaHeader,
                raw_char_count=unsigned(text.position, 31) | (1 << 31 if last else 0),
                control_mask=unsigned(text.control_mask),
                para_shape_id=self.info.para_shape_id(paragraph.get("paraPrIDRef")) & 0xFFFF,
                style_id=self.info.style_ids.get(paragraph.get("styleIDRef", ""), 0) & 0xFF,
                break_type=break_type,
                char_shape_count=len(text.runs) & 0xFFFF,
                range_tag_count=0,
                line_seg_count=len(segments) & 0xFFFF,
                instance_id=unsigned(integer(paragraph, "id")),
                track_change_merge=0,
            ),
        )
        self.located[header] = paragraph
        if text.position > 1:
            self.out.add(tags.PARA_TEXT, level + 1, encode(text_models.ParaText, items=text.items))
        self.out.add(tags.PARA_CHAR_SHAPE, level + 1, encode(text_models.ParaCharShape, runs=text.runs))
        if segments:
            self.out.add(tags.PARA_LINE_SEG, level + 1, encode(text_models.ParaLineSeg, segments=segments))
        self.out.budget.charge_controls(len(text.controls))
        for control in text.controls:
            self.control(control, level + 1)

    # --- 컨트롤 -------------------------------------------------------------------------------------

    def control_code(self, control: Element) -> tuple[int, int]:
        """컨트롤 요소가 문단 글에 놓는 제어 문자 코드와 컨트롤 ID."""
        name = control.tag
        if name in _CONTROL_CODES:
            return _CONTROL_CODES[name]
        if name == "fieldBegin":
            return _FIELD_BEGIN, tags.ctrl_id(FIELD_CONTROL_IDS.get(control.get("type", ""), UNKNOWN_FIELD_ID))
        if name in shape_records.SHAPE_IDS or child(control, "sz") is not None:
            return _OBJECT, tags.GSO_CTRL
        # 모델이 없는 컨트롤: 자리와 번호만 차지하게 요소 이름 앞 네 글자로 컨트롤 ID를 만든다.
        return _MARK, tags.ctrl_id("".join(char if ord(char) < 0x80 else "?" for char in (name + "    ")[:4]))

    def control(self, control: Element, level: int) -> None:
        name = control.tag
        writer = _CONTROL_WRITERS.get(name)
        if writer is not None:
            writer(self, control, level)
        elif name in shape_records.SHAPE_IDS:
            shape_records.write_shape(self, control, level)
        elif child(control, "sz") is not None:
            # 크기가 있는 개체(글맵시·양식 개체 등)는 그리지 못해도 줄 안 자리는 지켜야 한다.
            self.unsupported[name] += 1
            shape_records.write_placeholder(self, control, level)
        else:
            _, ctrl_id = self.control_code(control)
            self.out.add(tags.CTRL_HEADER, level, encode(models.CtrlHeader, ctrl_id=ctrl_id))

    def list_attributes(self, owner: Element | None) -> tuple[int, int]:
        """목록 머리의 문단 수와 속성(글 방향, 줄바꿈, 세로 맞춤)."""
        sub = child(owner, "subList")
        attr = enum_value(_TEXT_DIRECTIONS, sub, "textDirection") | enum_value(_LINE_WRAPS, sub, "lineWrap") << 3
        attr |= enum_value(VERTICAL_ALIGN, sub, "vertAlign") << 5
        return len(children(sub, "p")) & 0x7FFF, attr

    def sub_list(self, owner: Element, level: int, header: bytes) -> int:
        """LIST_HEADER와 그 뒤 같은 level의 문단들. 첫 문단의 레코드 위치(문단이 없으면 -1)를 돌려준다."""
        self.out.add(tags.LIST_HEADER, level, header)
        first = len(self.out.records)
        paragraphs = [paragraph for sub in children(owner, "subList") for paragraph in children(sub, "p")]
        self.paragraphs(paragraphs, level)
        return first if paragraphs else -1

    def object_header(self, element: Element, ctrl_id: int, level: int) -> int:
        """개체 공통 속성(명세 표69)의 CTRL_HEADER."""
        size, position, margin = child(element, "sz"), child(element, "pos"), child(element, "outMargin")
        attr = flag(position, "treatAsChar") | flag(position, "affectLSpacing") << 2
        attr |= enum_value(VERT_REL_TO, position, "vertRelTo", VERT_REL_TO["PARA"]) << 3
        attr |= enum_value(OBJECT_ALIGN, position, "vertAlign") << 5
        attr |= enum_value(HORZ_REL_TO, position, "horzRelTo", HORZ_REL_TO["COLUMN"]) << 8
        attr |= enum_value(OBJECT_ALIGN, position, "horzAlign") << 10
        attr |= flag(position, "flowWithText") << 13 | flag(position, "allowOverlap") << 14
        attr |= enum_value(WIDTH_REL_TO, size, "widthRelTo", WIDTH_REL_TO["ABSOLUTE"]) << 15
        attr |= enum_value(HEIGHT_REL_TO, size, "heightRelTo", HEIGHT_REL_TO["ABSOLUTE"]) << 18
        attr |= flag(size, "protect") << 20
        attr |= enum_value(TEXT_WRAP, element, "textWrap") << 21 | enum_value(TEXT_FLOW, element, "textFlow") << 24
        attr |= enum_value(NUMBERING_KINDS, element, "numberingType") << 26
        comment = child(element, "shapeComment")
        return self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.ObjectCtrlHeader,
                ctrl_id=ctrl_id,
                attr=attr,
                vert_offset=signed(integer(position, "vertOffset")),
                horz_offset=signed(integer(position, "horzOffset")),
                width=unsigned(integer(size, "width")),
                height=unsigned(integer(size, "height")),
                z_order=signed(integer(element, "zOrder")),
                outer_margins=[signed(integer(margin, side), 16) for side in ("left", "right", "top", "bottom")],
                instance_id=unsigned(integer(element, "id")),
                prevent_page_break=0,
                description=(comment.text or "").replace("\n", "\r\n") if comment is not None else "",
            ),
        )

    def captions(self, owner: Element, level: int) -> None:
        for caption in children(owner, "caption"):
            count, attr = self.list_attributes(caption)
            side = {"LEFT": 0, "RIGHT": 1, "TOP": 2, "BOTTOM": 3}.get(caption.get("side", "BOTTOM"), 3)
            header = encode(
                models.CaptionListHeader,
                para_count=count,
                unknown=0,
                attr=attr,
                caption_attr=side | flag(caption, "fullSz") << 2,
                caption_width=unsigned(integer(caption, "width")),
                caption_gap=signed(integer(caption, "gap"), 16),
                max_width=unsigned(integer(caption, "lastWidth")),
            )
            # 한글이 캡션 목록 머리 끝에 두는 0바이트 8개(짝 hwp5 레코드와 같은 길이).
            self.sub_list(caption, level, header + bytes(8))

    def _section_def(self, section: Element, level: int) -> None:
        visibility, start, grid = child(section, "visibility"), child(section, "startNum"), child(section, "grid")
        border_show = text_attribute(visibility, "border", "SHOW_ALL")
        fill_show = text_attribute(visibility, "fill", "SHOW_ALL")
        attr = flag(visibility, "hideFirstHeader") | flag(visibility, "hideFirstFooter") << 1
        attr |= flag(visibility, "hideFirstMasterPage") << 2
        attr |= (border_show == "HIDE_FIRST") << 3 | (fill_show == "HIDE_FIRST") << 4
        attr |= flag(visibility, "hideFirstPageNum") << 5
        attr |= (border_show == "SHOW_FIRST") << 8 | (fill_show == "SHOW_FIRST") << 9
        attr |= enum_value(_TEXT_DIRECTIONS, section, "textDirection") << 16
        attr |= flag(visibility, "hideFirstEmptyLine") << 19
        attr |= enum_value(APPLY_PAGE_TYPES, start, "pageStartsOn") << 20
        masters: dict[str, Element] = {}
        references = [] if self._master_pages_expanded else children(section, "masterPage")
        self._master_pages_expanded = True
        for reference in references:
            master = self.master_pages.get(reference.get("idRef", ""))
            if master is not None:
                masters.setdefault(master.get("type", "BOTH"), master)
        for kind in masters:
            attr |= 1 << _MASTER_PAGE_BITS.get(kind, _MASTER_PAGE_BITS["BOTH"])
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.SectionDefCtrl,
                ctrl_id=tags.SECTION_DEF_CTRL,
                attr=unsigned(attr),
                column_gap=signed(integer(section, "spaceColumns"), 16),
                vert_grid=integer(grid, "lineGrid") & 0xFFFF,
                horz_grid=integer(grid, "charGrid") & 0xFFFF,
                default_tab=unsigned(integer(section, "tabStop", 8000)),
                numbering_para_shape_id=self.info.numbering_ids.get(section.get("outlineShapeIDRef", ""), 0) & 0xFFFF,
                page_start=integer(start, "page") & 0xFFFF,
                figure_start=integer(start, "pic") & 0xFFFF,
                table_start=integer(start, "tbl") & 0xFFFF,
                equation_start=integer(start, "equation") & 0xFFFF,
                reserved=bytes(8),
                language=0,
            ),
        )
        page = child(section, "pagePr")
        if page is not None:
            # 쪽 정의가 없는 구역은 PAGE_DEF 없이 두어 조판이 「쪽 크기를 알 수 없다」로 멈추게 한다.
            margin = child(page, "margin")
            gutter = {"LEFT_ONLY": 0, "LEFT_RIGHT": 1, "TOP_BOTTOM": 2}.get(page.get("gutterType", ""), 0)
            self.out.add(
                tags.PAGE_DEF,
                level + 1,
                encode(
                    models.PageDef,
                    paper_width=unsigned(integer(page, "width")),
                    paper_height=unsigned(integer(page, "height")),
                    margin_left=unsigned(integer(margin, "left")),
                    margin_right=unsigned(integer(margin, "right")),
                    margin_top=unsigned(integer(margin, "top")),
                    margin_bottom=unsigned(integer(margin, "bottom")),
                    margin_header=unsigned(integer(margin, "header")),
                    margin_footer=unsigned(integer(margin, "footer")),
                    margin_gutter=unsigned(integer(margin, "gutter")),
                    attr=(page.get("landscape", "WIDELY") == "NARROWLY") | gutter << 1,
                ),
            )
        self.out.add(tags.FOOTNOTE_SHAPE, level + 1, self._note_shape(child(section, "footNotePr"), endnote=False))
        self.out.add(tags.FOOTNOTE_SHAPE, level + 1, self._note_shape(child(section, "endNotePr"), endnote=True))
        fills = {fill.get("type", "BOTH"): fill for fill in children(section, "pageBorderFill")}
        for kind in ("BOTH", "EVEN", "ODD"):
            self.out.add(tags.PAGE_BORDER_FILL, level + 1, self._page_border_fill(fills.get(kind)))
        # 바탕쪽 목록은 양쪽·짝수·홀수 차례로 둔다(hwp_layout/decor.py master_pages가 이 차례로 읽는다).
        for kind in ("BOTH", "EVEN", "ODD"):
            master = masters.get(kind)
            if master is None:
                continue
            sub = child(master, "subList")
            count, list_attr = self.list_attributes(master)
            header = encode(
                models.MasterPageListHeader,
                para_count=count,
                unknown=0,
                attr=list_attr,
                text_width=unsigned(integer(sub, "textWidth")),
                text_height=unsigned(integer(sub, "textHeight")),
                text_ref=flag(sub, "hasTextRef"),
                number_ref=flag(sub, "hasNumRef"),
            )
            first = len(self.out.records)
            self.sub_list(master, level + 1, header + bytes(16))
            # 바탕쪽 문단은 요소 트리에 없다. 본문 요소와 섞이지 않게 원본 위치 표에서 뺀다.
            for index in [index for index in self.located if index >= first]:
                del self.located[index]

    def _page_border_fill(self, fill: Element | None) -> bytes:
        offset = child(fill, "offset")
        # textBorder가 PAPER이면 hwp5 속성 bit 0이 켜진다(짝 44쌍의 값 대조).
        attr = (text_attribute(fill, "textBorder", "PAPER") == "PAPER") | flag(fill, "headerInside") << 1
        attr |= flag(fill, "footerInside") << 2
        attr |= {"PAPER": 0, "PAGE": 1, "BORDER": 2}.get(text_attribute(fill, "fillArea", "PAPER"), 0) << 3
        return encode(
            models.PageBorderFill,
            attr=attr,
            margins=[signed(integer(offset, side, 1417), 16) for side in ("left", "right", "top", "bottom")],
            border_fill_id=self.info.border_fill_id(text_attribute(fill, "borderFillIDRef")) & 0xFFFF,
        )

    def _note_shape(self, note: Element | None, endnote: bool) -> bytes:
        number_format, line = child(note, "autoNumFormat"), child(note, "noteLine")
        spacing, numbering, placement = child(note, "noteSpacing"), child(note, "numbering"), child(note, "placement")
        places = (
            {"END_OF_DOCUMENT": 0, "END_OF_SECTION": 1}
            if endnote
            else {"EACH_COLUMN": 0, "MERGED_COLUMN": 1, "RIGHT_MOST_COLUMN": 2}
        )
        attr = enum_value(NUMBER_FORMATS, number_format, "type") & 0xFF
        attr |= enum_value(places, placement, "place") << 8
        attr |= {"CONTINUOUS": 0, "ON_SECTION": 1, "ON_PAGE": 2}.get(text_attribute(numbering, "type"), 0) << 10
        attr |= flag(number_format, "supscript") << 12 | flag(placement, "beneathText") << 13
        return encode(
            models.FootnoteShape,
            attr=attr,
            user_symbol=char_code(text_attribute(number_format, "userChar")),
            prefix_char=char_code(text_attribute(number_format, "prefixChar")),
            suffix_char=char_code(text_attribute(number_format, "suffixChar")),
            start_number=integer(numbering, "newNum", 1) & 0xFFFF,
            divider_length=signed(integer(line, "length", -1)),
            divider_margin_top=integer(spacing, "aboveLine") & 0xFFFF,
            divider_margin_bottom=integer(spacing, "belowLine") & 0xFFFF,
            note_spacing=integer(spacing, "betweenNotes") & 0xFFFF,
            divider_line_type=enum_value(LINE_TYPES, line, "type", LINE_TYPES["SOLID"]),
            divider_line_width=width_index(text_attribute(line, "width")),
            divider_line_color=self.colors.of(text_attribute(line, "color", "#000000")),
        )

    def _column_def(self, column: Element, level: int) -> None:
        count = min(max(integer(column, "colCount", 1), 1), 0xFF)
        same_width = flag(column, "sameSz")
        attr = {"NEWSPAPER": 0, "BALANCED_NEWSPAPER": 1, "PARALLEL": 2}.get(column.get("type", "NEWSPAPER"), 0)
        attr |= count << 2 | {"LEFT": 0, "RIGHT": 1, "MIRROR": 2}.get(column.get("layout", "LEFT"), 0) << 10
        attr |= same_width << 12
        line = child(column, "colLine")
        width_gaps: list[int] = []
        if not same_width:
            # 너비가 다른 단은 [너비, 간격, …, 너비] 2n-1개다. hp:colSz가 모자라면 0으로 채운다.
            sizes = children(column, "colSz")
            for index in range(count):
                size = sizes[index] if index < len(sizes) else None
                width_gaps.append(integer(size, "width") & 0xFFFF)
                if index < count - 1:
                    width_gaps.append(integer(size, "gap") & 0xFFFF)
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.ColumnDefCtrl,
                ctrl_id=tags.COLUMN_DEF_CTRL,
                attr=attr,
                gap=signed(integer(column, "sameGap"), 16),
                width_gaps=width_gaps,
                attr2=0,
                line_type=enum_value(LINE_TYPES, line, "type"),
                line_width=width_index(text_attribute(line, "width")),
                line_color=self.colors.of(text_attribute(line, "color", "#000000")),
            ),
        )

    def _table(self, table: Element, level: int) -> None:
        self.located[self.object_header(table, tags.TABLE_CTRL, level)] = table
        self.captions(table, level + 1)
        # 행 수는 실제 행만 센다. rowCnt·colCnt·칸 주소·병합 수는 믿을 수 없는 값이라 격자 안으로 자른다(조판이 그 수만큼 돈다).
        rows = children(table, "tr")[:_MAX_TABLE_ROWS]
        row_count = len(rows)
        col_count = min(max(integer(table, "colCnt"), 1), 0xFFFF)
        margin = child(table, "inMargin")
        attr = {"NONE": 0, "TABLE": 1, "CELL": 2}.get(table.get("pageBreak", "CELL"), 2)
        attr |= flag(table, "repeatHeader") << 2 | flag(table, "noAdjust") << 3
        zones = [
            models.CellZone(
                _within(integer(zone, "startRowAddr"), row_count),
                _within(integer(zone, "startColAddr"), col_count),
                _within(integer(zone, "endRowAddr"), row_count),
                _within(integer(zone, "endColAddr"), col_count),
                self.info.border_fill_id(zone.get("borderFillIDRef")) & 0xFFFF,
            )
            for zone_list in children(table, "cellzoneList")
            for zone in children(zone_list, "cellzone")
        ][:0xFFFF]
        cell_counts = [min(len(children(row, "tc")), 0xFFFF) for row in rows]
        record = self.out.add(
            tags.TABLE,
            level + 1,
            encode(
                models.Table,
                attr=attr,
                rows=row_count,
                cols=col_count,
                cell_spacing=integer(table, "cellSpacing") & 0xFFFF,
                margins=[integer(margin, side) & 0xFFFF for side in ("left", "right", "top", "bottom")],
                row_cell_counts=cell_counts,
                border_fill_id=self.info.border_fill_id(table.get("borderFillIDRef")) & 0xFFFF,
                zone_count=len(zones),
                zones=zones,
            ),
        )
        self.located[record] = table
        for row in rows:
            for cell in children(row, "tc")[:0xFFFF]:
                self._cell(cell, level + 1, row_count, col_count)

    def _cell(self, cell: Element, level: int, row_count: int, col_count: int) -> None:
        count, attr = self.list_attributes(cell)
        attr |= flag(cell, "hasMargin") << 16 | flag(cell, "protect") << 17 | flag(cell, "header") << 18
        attr |= flag(cell, "editable") << 19
        address, span, size = child(cell, "cellAddr"), child(cell, "cellSpan"), child(cell, "cellSz")
        margin = child(cell, "cellMargin")
        col, row = _within(integer(address, "colAddr"), col_count), _within(integer(address, "rowAddr"), row_count)
        row_span = min(max(integer(span, "rowSpan", 1), 1), row_count - row)
        self.out.budget.charge_row_span(row_span, row_count)
        header = encode(
            models.CellListHeader,
            para_count=count,
            unknown=0,
            attr=attr,
            col=col,
            row=row,
            col_span=min(max(integer(span, "colSpan", 1), 1), col_count - col),
            row_span=row_span,
            width=unsigned(integer(size, "width")),
            height=unsigned(integer(size, "height")),
            margins=[integer(margin, side) & 0xFFFF for side in ("left", "right", "top", "bottom")],
            border_fill_id=self.info.border_fill_id(cell.get("borderFillIDRef")) & 0xFFFF,
            text_width=unsigned(integer(size, "width")),
        )
        first = self.sub_list(cell, level, header)
        if first >= 0:
            self.cell_firsts[first] = cell

    def _equation(self, equation: Element, level: int) -> None:
        self.located[self.object_header(equation, tags.EQUATION_CTRL, level)] = equation
        script = child(equation, "script")
        self.out.add(
            tags.EQEDIT,
            level + 1,
            encode(
                models.EqEdit,
                attr=1 if equation.get("lineMode", "CHAR") == "LINE" else 0,
                script=(script.text or "") if script is not None else "",
                font_size=unsigned(integer(equation, "baseUnit", 1000)),
                color=self.colors.of(equation.get("textColor", "#000000")),
                baseline=signed(integer(equation, "baseLine"), 16),
                unknown=0,
                version=equation.get("version", ""),
                font_name=equation.get("font", ""),
            ),
        )

    def _header_footer(self, element: Element, level: int) -> None:
        ctrl_id = tags.HEADER_CTRL if element.tag == "header" else tags.FOOTER_CTRL
        apply_page = enum_value(APPLY_PAGE_TYPES, element, "applyPageType")
        self.located[
            self.out.add(
                tags.CTRL_HEADER, level, encode(models.HeaderFooterCtrl, ctrl_id=ctrl_id, attr=apply_page, unknown=0)
            )
        ] = element
        sub = child(element, "subList")
        count, attr = self.list_attributes(element)
        header = encode(
            models.HeaderFooterListHeader,
            para_count=count,
            unknown=0,
            attr=attr,
            text_width=unsigned(integer(sub, "textWidth")),
            text_height=unsigned(integer(sub, "textHeight")),
            text_ref=flag(sub, "hasTextRef"),
            number_ref=flag(sub, "hasNumRef"),
        )
        self.sub_list(element, level + 1, header + bytes(16))

    def _note(self, note: Element, level: int) -> None:
        kind = "FOOTNOTE" if note.tag == "footNote" else "ENDNOTE"
        # HWPX 각주·미주 요소에는 번호가 없다. 주석 글 안의 같은 종류 자동 번호에서 번호와 장식 문자를 얻는다.
        auto = next((item for item in note.iter("autoNum") if item.get("numType") == kind), None)
        style = child(auto, "autoNumFormat")
        self.located[
            self.out.add(
                tags.CTRL_HEADER,
                level,
                encode(
                    models.NoteCtrl,
                    ctrl_id=tags.FOOTNOTE_CTRL if kind == "FOOTNOTE" else tags.ENDNOTE_CTRL,
                    number=unsigned(integer(auto, "num", 1)),
                    prefix_char=char_code(text_attribute(style, "prefixChar")),
                    suffix_char=char_code(text_attribute(style, "suffixChar")),
                    number_shape=enum_value(NUMBER_FORMATS, style, "type"),
                    instance_id=unsigned(integer(note, "instId")),
                ),
            )
        ] = note
        count, attr = self.list_attributes(note)
        self.sub_list(note, level + 1, encode(models.ListHeader, para_count=count, unknown=0, attr=attr) + bytes(8))

    def _auto_number(self, auto: Element, level: int) -> None:
        style = child(auto, "autoNumFormat")
        attr = enum_value(AUTO_NUMBER_KINDS, auto, "numType") | (enum_value(NUMBER_FORMATS, style, "type") & 0xFF) << 4
        attr |= flag(style, "supscript") << 12
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.AutoNumberCtrl,
                ctrl_id=tags.AUTO_NUMBER_CTRL,
                attr=attr,
                number=integer(auto, "num", 1) & 0xFFFF,
                user_symbol=char_code(text_attribute(style, "userChar")),
                prefix_char=char_code(text_attribute(style, "prefixChar")),
                suffix_char=char_code(text_attribute(style, "suffixChar")),
            ),
        )

    def _new_number(self, new: Element, level: int) -> None:
        attr = enum_value(AUTO_NUMBER_KINDS, new, "numType")
        number = integer(new, "num", 1) & 0xFFFF
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(models.NewNumberCtrl, ctrl_id=tags.NEW_NUMBER_CTRL, attr=attr, number=number),
        )

    def _page_number(self, page: Element, level: int) -> None:
        attr = (enum_value(NUMBER_FORMATS, page, "formatType") & 0xFF) | enum_value(
            PAGE_NUMBER_POSITIONS, page, "pos"
        ) << 8
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.PageNumberPosCtrl,
                ctrl_id=tags.PAGE_NUMBER_POS_CTRL,
                attr=attr,
                user_symbol=0,
                prefix_char=0,
                suffix_char=0,
                dash_char=char_code(page.get("sideChar")),
            ),
        )

    def _page_hiding(self, hide: Element, level: int) -> None:
        names = ("hideHeader", "hideFooter", "hideMasterPage", "hideBorder", "hideFill", "hidePageNum")
        attr = sum(flag(hide, name) << bit for bit, name in enumerate(names))
        self.out.add(tags.CTRL_HEADER, level, encode(models.PageHideCtrl, ctrl_id=tags.PAGE_HIDE_CTRL, attr=attr))

    def _page_odd_even(self, control: Element, level: int) -> None:
        attr = enum_value(APPLY_PAGE_TYPES, control, "pageStartsOn")
        self.out.add(
            tags.CTRL_HEADER, level, encode(models.PageOddEvenCtrl, ctrl_id=tags.PAGE_ODD_EVEN_CTRL, attr=attr)
        )

    def _field_begin(self, begin: Element, level: int) -> None:
        parameters = child(begin, "parameters")
        named = {item.get("name", ""): item.text or "" for item in parameters} if parameters is not None else {}
        _, ctrl_id = self.control_code(begin)
        # 누름틀이 「수정됨」(bit 15)이면 조판이 안내문 가리기를 하지 않는다. HWPX는 그 상태를 dirty로 적는다.
        attr = flag(begin, "editable") | flag(begin, "dirty") << 15
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.FieldCtrl,
                ctrl_id=ctrl_id,
                attr=attr,
                extra_attr=0,
                command=named.get("Command", ""),
                field_id=unsigned(integer(begin, "fieldid")),
                memo_index=0,
            ),
        )

    def _index_mark(self, mark: Element, level: int) -> None:
        first, second = child(mark, "firstKey"), child(mark, "secondKey")
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.IndexMarkCtrl,
                ctrl_id=tags.INDEX_MARK_CTRL,
                keyword1=(first.text or "") if first is not None else "",
                keyword2=(second.text or "") if second is not None else "",
            ),
        )

    def _overlap(self, compose: Element, level: int) -> None:
        shapes = [integer(item, "prIDRef", 0xFFFFFFFF) for item in children(compose, "charPr")][:0xFF]
        shape_ids = [0xFFFFFFFF if ref == 0xFFFFFFFF else self.info.char_shape_ids.get(str(ref), 0) for ref in shapes]
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.OverlapCtrl,
                ctrl_id=tags.OVERLAP_CTRL,
                text=compose.get("composeText", ""),
                border_type=enum_value(_OVERLAP_BORDERS, compose, "circleType"),
                inner_char_size=signed(integer(compose, "charSz"), 8),
                expansion=1 if compose.get("composeType") == "OVERLAP" else 0,
                char_shape_count=len(shape_ids),
                char_shape_ids=shape_ids,
            ),
        )

    def _dutmal(self, dutmal: Element, level: int) -> None:
        main, sub = child(dutmal, "mainText"), child(dutmal, "subText")
        self.out.add(
            tags.CTRL_HEADER,
            level,
            encode(
                models.DutmalCtrl,
                ctrl_id=tags.DUTMAL_CTRL,
                main_text=(main.text or "") if main is not None else "",
                sub_text=(sub.text or "") if sub is not None else "",
                # 검증 안 됨: 말뭉치에 덧말이 없어 위치·맞춤 이름의 번호는 명세의 차례로 정했다.
                position={"TOP": 0, "BOTTOM": 1, "CENTER": 2}.get(dutmal.get("posType", "TOP"), 0),
                size_ratio=unsigned(integer(dutmal, "szRatio")),
                option=unsigned(integer(dutmal, "option")),
                style_id=unsigned(integer(dutmal, "styleIDRef")),
                align=enum_value(HORIZONTAL_ALIGN, dutmal, "align"),
            ),
        )


_CONTROL_WRITERS = {
    "secPr": SectionRecords._section_def,
    "colPr": SectionRecords._column_def,
    "tbl": SectionRecords._table,
    "equation": SectionRecords._equation,
    "header": SectionRecords._header_footer,
    "footer": SectionRecords._header_footer,
    "footNote": SectionRecords._note,
    "endNote": SectionRecords._note,
    "autoNum": SectionRecords._auto_number,
    "newNum": SectionRecords._new_number,
    "pageNum": SectionRecords._page_number,
    "pageHiding": SectionRecords._page_hiding,
    "pageNumCtrl": SectionRecords._page_odd_even,
    "fieldBegin": SectionRecords._field_begin,
    "indexmark": SectionRecords._index_mark,
    "compose": SectionRecords._overlap,
    "dutmal": SectionRecords._dutmal,
}


def _within(index: int, count: int) -> int:
    """격자 주소를 0..count-1 안으로 자른다. 음수에 & 0xFFFF를 걸면 65,535가 된다."""
    return min(max(index, 0), max(count - 1, 0))


def _switch_controls(switch: Element) -> list[Element]:
    branch = child(switch, "default")
    if branch is None:
        branch = child(switch, "case")
    return list(branch) if branch is not None else []


class _ParagraphText:
    """문단 하나의 PARA_TEXT 항목, 글자 모양 구간, 확장 컨트롤 요소를 hwp5 글자 위치로 쌓는다."""

    def __init__(self, info: DocInfoRecords) -> None:
        self._info = info
        self.items: list[str | text_models.ControlChar] = []
        #: (시작 글자 위치, 글자 모양 순번).
        self.runs: list[tuple[int, int]] = []
        #: CTRL_HEADER가 되는 컨트롤 요소(문단 글에 놓인 차례).
        self.controls: list[Element] = []
        self.position = 0
        #: 문단에 나온 제어 문자 코드의 비트 묶음(PARA_HEADER control_mask).
        self.control_mask = 0

    def start_run(self, run: Element) -> None:
        shape_id = self._info.char_shape_id(run.get("charPrIDRef"))
        if not self.runs or self.runs[-1][1] != shape_id:
            self.runs.append((self.position, shape_id))

    def add_text(self, text: str) -> None:
        if not text:
            return
        if self.items and isinstance(self.items[-1], str):
            self.items[-1] += text
        else:
            self.items.append(text)
        # BMP 밖 글자는 대리 쌍 WCHAR 두 개다.
        self.position += len(text) + sum(1 for char in text if ord(char) > 0xFFFF)

    def add_control(self, code: int, ctrl_id: int, data: bytes | None = None) -> None:
        self.items.append(control_char(code, ctrl_id, data))
        self.position += 8
        self.control_mask |= 1 << code

    def add_extended(self, control: Element, code: int, ctrl_id: int) -> None:
        self.add_control(code, ctrl_id)
        self.controls.append(control)

    def add_text_element(self, element: Element) -> None:
        self.add_raw_text(element.text or "")
        for inline in element:
            if inline.tag == "tab":
                self.add_tab(integer(inline, "width"), integer(inline, "leader"), integer(inline, "type"))
            elif inline.tag in _INLINE_CHARS:
                self.add_text(_INLINE_CHARS[inline.tag])
                self.control_mask |= 1 << ord(_INLINE_CHARS[inline.tag])
            elif inline.tag == "titleMark":
                self.add_control(_TITLE_MARK, 0)
            self.add_raw_text(inline.tail or "")

    def add_tab(self, width: int, leader: int, kind: int) -> None:
        """탭 제어 문자: 폭(u32), 채움 종류, 탭 종류. 조판은 저장된 폭과 채움 종류를 그대로 쓴다."""
        self.add_control(text_models.TAB, 0, struct.pack("<IBB6x", unsigned(width), leader & 0xFF, kind & 0xFF))

    def add_raw_text(self, text: str) -> None:
        """요소 글. 그대로 적힌 탭은 폭 0인 탭, 줄바꿈은 줄바꿈 글자로 넣고 다른 0~31 문자는 뺀다(요소 트리 글과 같은 규칙)."""
        if _RAW_CONTROL.search(text) is None:
            self.add_text(text)
            return
        for piece in _RAW_CONTROL.split(text):
            if piece == "\t":
                self.add_tab(0, 0, 0)
            elif piece == "\n":
                self.add_text(piece)
                self.control_mask |= 1 << text_models.LINE_BREAK
            elif not _RAW_CONTROL.fullmatch(piece):
                self.add_text(piece)

    def finish(self) -> None:
        if not self.runs:
            self.runs.append((0, 0))
        self.add_text("\r")
