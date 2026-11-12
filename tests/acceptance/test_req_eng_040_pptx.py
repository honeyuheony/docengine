"""REQ-ENG-040의 pptx 부분: 원본 XML에서 문서 모델을 만든다. 표본은 시험 안에서 합성하고 data/에 기대지 않는다."""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import jsonschema
import pytest

from docengine import api
from docengine.engines import DEFAULT_LIMITS, REGISTRY, Limits
from docengine.engines.base import EngineOptions
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, Element, FormatCode, IdStability, Kind, MarkerType
from docengine.model.serialize import from_json, to_dict
from docengine.model.traverse import invariant_problems, iter_all_elements, iter_reading_order

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text("utf-8"))
NS = (
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
    'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" '
    'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
)
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Override PartName="/ppt/presentation.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/></Types>'
)
MASTER = (
    f"<p:sldMaster {NS}><p:cSld><p:spTree>"
    '<p:sp><p:nvSpPr><p:cNvPr id="90" name="제목"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
    '<p:spPr><a:xfrm><a:off x="0" y="100"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:t>마스터 제목 안내</a:t></a:r></a:p></p:txBody></p:sp>'
    '<p:sp><p:nvSpPr><p:cNvPr id="91" name="본문"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
    '<p:spPr><a:xfrm><a:off x="0" y="500000"/></a:xfrm></p:spPr><p:txBody><a:p><a:r><a:t>마스터 본문 안내</a:t></a:r></a:p></p:txBody></p:sp>'
    '<p:sp><p:nvSpPr><p:cNvPr id="92" name="회사"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:txBody><a:p><a:r><a:t>마스터 고정 글</a:t></a:r></a:p></p:txBody></p:sp>'
    "</p:spTree></p:cSld>"
    '<p:clrMap bg1="lt1" tx1="dk1"/>'
    '<p:txStyles><p:titleStyle><a:lvl1pPr><a:buNone/><a:defRPr sz="4400" b="1"/></a:lvl1pPr></p:titleStyle>'
    '<p:bodyStyle><a:lvl1pPr><a:buChar char="■"/><a:defRPr sz="2800"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill></a:defRPr></a:lvl1pPr>'
    '<a:lvl2pPr><a:buChar char="–"/><a:defRPr sz="2400"/></a:lvl2pPr></p:bodyStyle>'
    "<p:otherStyle/></p:txStyles></p:sldMaster>"
)
LAYOUT = (
    f"<p:sldLayout {NS}><p:cSld><p:spTree>"
    '<p:sp><p:nvSpPr><p:cNvPr id="80" name="부제"/><p:cNvSpPr/><p:nvPr><p:ph type="subTitle" idx="7"/></p:nvPr></p:nvSpPr>'
    "<p:txBody><a:lstStyle><a:lvl1pPr><a:buNone/></a:lvl1pPr></a:lstStyle><a:p><a:r><a:t>레이아웃 안내</a:t></a:r></a:p></p:txBody></p:sp>"
    "</p:spTree></p:cSld></p:sldLayout>"
)
THEME = f'<a:theme {NS}><a:themeElements><a:clrScheme name="t"><a:dk1><a:srgbClr val="112233"/></a:dk1><a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1></a:clrScheme><a:fontScheme name="f"><a:majorFont><a:latin typeface="Theme Major"/></a:majorFont><a:minorFont><a:latin typeface="Theme Minor"/></a:minorFont></a:fontScheme></a:themeElements></a:theme>'


def _rels(entries: list[tuple[str, str, str]]) -> str:
    """(rId, 종류, 대상). 대상이 http로 시작하면 외부 관계로 적는다."""
    body = "".join(
        f'<Relationship Id="{rid}" Type="{REL}/{kind}" Target="{target}"'
        + (' TargetMode="External"' if target.startswith("http") else "")
        + "/>"
        for rid, kind, target in entries
    )
    return f'<Relationships xmlns="{PACKAGE_RELS}">{body}</Relationships>'


def _shape(
    shape_id: int, body: str, *, placeholder: str = "", text_box: bool = False, y: int | None = None, name: str = "s"
) -> str:
    position = f'<a:xfrm><a:off x="0" y="{y}"/></a:xfrm>' if y is not None else ""
    box = ' txBox="1"' if text_box else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr{box}/><p:nvPr>{placeholder}</p:nvPr></p:nvSpPr>'
        f"<p:spPr>{position}</p:spPr><p:txBody>{body}</p:txBody></p:sp>"
    )


def _p(text: str, properties: str = "") -> str:
    return f"<a:p>{properties}<a:r><a:t>{text}</a:t></a:r></a:p>"


def _pptx(
    slides: list[str],
    extra: dict[str, bytes] | None = None,
    slide_rels: list[list[tuple[str, str, str]]] | None = None,
    root: str = "",
) -> bytes:
    """slides는 spTree 안쪽 글이다. extra는 패키지 안 경로 → 내용이고, slide_rels로 슬라이드 관계를 더한다."""
    buffer = io.BytesIO()
    ids = "".join(f'<p:sldId id="{256 + index}" r:id="rId{index}"/>' for index in range(len(slides)))
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", _rels([("rId1", "officeDocument", "ppt/presentation.xml")]))
        archive.writestr(
            "ppt/presentation.xml", f"<p:presentation {NS}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>"
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels([(f"rId{index}", "slide", f"slides/slide{index}.xml") for index in range(len(slides))]),
        )
        archive.writestr("ppt/slideMasters/slideMaster1.xml", MASTER)
        archive.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels([("rId1", "theme", "/ppt/theme/theme1.xml")])
        )
        archive.writestr("ppt/theme/theme1.xml", THEME)
        archive.writestr("ppt/slideLayouts/slideLayout1.xml", LAYOUT)
        archive.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            _rels([("rId1", "slideMaster", "/ppt/slideMasters/slideMaster1.xml")]),
        )
        for index, inner in enumerate(slides):
            attributes = root if index == 0 else ""
            archive.writestr(
                f"ppt/slides/slide{index}.xml",
                f"<p:sld {NS}{attributes}><p:cSld><p:spTree>{inner}</p:spTree></p:cSld></p:sld>",
            )
            entries = [("rIdL", "slideLayout", "/ppt/slideLayouts/slideLayout1.xml")]
            if slide_rels and index < len(slide_rels):
                entries += slide_rels[index]
            archive.writestr(f"ppt/slides/_rels/slide{index}.xml.rels", _rels(entries))
        for path, content in (extra or {}).items():
            archive.writestr(path, content)
    return buffer.getvalue()


def _parse(data: bytes, **kwargs: object) -> Canonical:
    canonical = api.parse(data, filename="a.pptx", **kwargs)  # type: ignore[arg-type]
    assert invariant_problems(canonical) == []
    jsonschema.Draft202012Validator(SCHEMA).validate(to_dict(canonical))
    return canonical


def _find(canonical: Canonical, element_id: str) -> Element:
    return next(element for element in iter_all_elements(canonical.document) if element.id == element_id)


def _kinds(canonical: Canonical, kind: Kind) -> list[Element]:
    return [element for element in iter_all_elements(canonical.document) if element.kind is kind]


def test_req_eng_040_pptx_engine_is_registered_with_slides_in_presentation_order() -> None:
    assert REGISTRY.main_engine(FormatCode.PPTX).name == "docengine-pptx"
    canonical = _parse(_pptx([_shape(2, _p("첫째"), text_box=True), _shape(2, _p("둘째"), text_box=True)]))
    assert [slide.id for slide in canonical.document.body] == ["sl0", "sl1"]
    assert all(slide.kind is Kind.SLIDE for slide in canonical.document.body)
    assert _find(canonical, "sl1/sp2/p0").text == "둘째"
    assert canonical.metadata.format is FormatCode.PPTX
    assert canonical.metadata.sha256 is not None
    assert canonical.id_stability is IdStability.SOURCE
    assert canonical.pages == ()


def test_req_eng_040_pptx_title_and_subtitle_placeholders_are_headings() -> None:
    title = _shape(2, _p("큰 제목"), placeholder='<p:ph type="title"/>')
    subtitle = _shape(3, _p("작은 제목"), placeholder='<p:ph type="subTitle" idx="7"/>')
    canonical = _parse(_pptx([subtitle + title]))
    headings = _kinds(canonical, Kind.HEADING)
    # 제목 자리 표시자는 XML 차례와 위치에 상관없이 먼저 읽는다.
    assert [(h.text, h.heading.level) for h in headings if h.heading] == [("큰 제목", 1), ("작은 제목", 2)]


def test_req_eng_040_pptx_bullets_inherit_from_master_and_layout_can_turn_them_off() -> None:
    body = _shape(
        2,
        _p("상속 글머리") + _p("둘째 수준", '<a:pPr lvl="1"/>') + _p("끈 글머리", "<a:pPr><a:buNone/></a:pPr>"),
        placeholder='<p:ph idx="1"/>',
    )
    subtitle = _shape(3, _p("부제 글"), placeholder='<p:ph type="subTitle" idx="7"/>')
    canonical = _parse(_pptx([body + subtitle]))
    first = _find(canonical, "sl0/sp2/p0")
    second = _find(canonical, "sl0/sp2/p1")
    assert first.kind is Kind.LIST_ITEM and first.list_item is not None
    assert (first.list_item.marker, first.list_item.depth, first.list_item.marker_type) == ("■", 0, MarkerType.BULLET)
    assert second.list_item is not None and (second.list_item.marker, second.list_item.depth) == ("–", 1)
    assert _find(canonical, "sl0/sp2/p2").kind is Kind.PARAGRAPH
    # 레이아웃 lstStyle의 buNone이 마스터 bodyStyle의 글머리표를 끈다.
    assert _find(canonical, "sl0/sp3/p0").kind is Kind.HEADING


def test_req_eng_040_pptx_list_items_nest_under_list_groups() -> None:
    body = _shape(2, _p("가") + _p("나", '<a:pPr lvl="1"/>') + _p("다"), placeholder='<p:ph idx="1"/>')
    canonical = _parse(_pptx([body]))
    slide = canonical.document.body[0]
    assert [child.kind for child in slide.children] == [Kind.LIST]
    outer = slide.children[0]
    assert [item.text for item in outer.children] == ["가", "다"]
    assert [item.text for item in outer.children[0].children[0].children] == ["나"]


@pytest.mark.parametrize(
    ("scheme", "start", "expected"),
    [
        ("arabicPeriod", 1, ["1.", "2."]),
        ("alphaLcParenR", 3, ["c)", "d)"]),
        ("romanUcPeriod", 4, ["IV.", "V."]),
        ("arabicParenBoth", 1, ["(1)", "(2)"]),
    ],
)
def test_req_eng_040_pptx_auto_numbers_count_by_scheme(scheme: str, start: int, expected: list[str]) -> None:
    properties = f'<a:pPr><a:buAutoNum type="{scheme}" startAt="{start}"/></a:pPr>'
    canonical = _parse(_pptx([_shape(2, _p("가", properties) + _p("나", properties), text_box=True)]))
    items = _kinds(canonical, Kind.LIST_ITEM)
    assert [item.list_item.marker for item in items if item.list_item] == expected
    assert all(item.list_item.marker_type is MarkerType.NUMBER for item in items if item.list_item)


def test_req_eng_040_pptx_numbering_restarts_after_plain_paragraph() -> None:
    numbered = '<a:pPr><a:buAutoNum type="arabicPeriod"/></a:pPr>'
    canonical = _parse(
        _pptx(
            [
                _shape(
                    2,
                    _p("가", numbered) + _p("끊는 글", "<a:pPr><a:buNone/></a:pPr>") + _p("나", numbered),
                    text_box=True,
                )
            ]
        )
    )
    assert [i.list_item.marker for i in _kinds(canonical, Kind.LIST_ITEM) if i.list_item] == ["1.", "1."]


def test_req_eng_040_pptx_run_styles_inherit_and_direct_properties_win() -> None:
    body = (
        '<a:p><a:r><a:t>상속</a:t></a:r><a:r><a:rPr sz="1000" b="1" i="1" u="sng" strike="sngStrike" baseline="30000">'
        '<a:solidFill><a:srgbClr val="ff0000"/></a:solidFill><a:latin typeface="Arial"/></a:rPr><a:t>직접</a:t></a:r></a:p>'
    )
    canonical = _parse(_pptx([_shape(2, body, placeholder='<p:ph idx="1"/>')]))
    inherited, direct = _find(canonical, "sl0/sp2/p0").runs
    assert (inherited.size, inherited.color, inherited.bold) == (28.0, "#112233", False)
    assert (direct.start, direct.end, direct.size, direct.color, direct.font_name) == (2, 4, 10.0, "#ff0000", "Arial")
    assert direct.bold and direct.italic and direct.underline and direct.strike
    assert direct.script is not None and direct.script.value == "superscript"


def test_req_eng_040_pptx_theme_font_reference_resolves_to_real_name() -> None:
    body = '<a:p><a:r><a:rPr><a:latin typeface="+mn-lt"/></a:rPr><a:t>글</a:t></a:r></a:p>'
    canonical = _parse(_pptx([_shape(2, body, placeholder='<p:ph idx="1"/>')]))
    assert _find(canonical, "sl0/sp2/p0").runs[0].font_name == "Theme Minor"


def test_req_eng_040_pptx_broken_color_value_does_not_break_schema() -> None:
    body = '<a:p><a:r><a:rPr><a:solidFill><a:srgbClr val="zz"/></a:solidFill></a:rPr><a:t>글</a:t></a:r></a:p>'
    canonical = _parse(_pptx([_shape(2, body, text_box=True)]))
    assert _find(canonical, "sl0/sp2/p0").runs[0].color == "#000000"


def test_req_eng_040_pptx_line_break_and_field_text_are_read() -> None:
    body = '<a:p><a:r><a:t>윗줄</a:t></a:r><a:br/><a:fld id="{1}" type="datetime1"><a:t>2026-11-07</a:t></a:fld></a:p>'
    canonical = _parse(_pptx([_shape(2, body, text_box=True)]))
    assert _find(canonical, "sl0/sp2/p0").text == "윗줄\n2026-11-07"


def test_req_eng_040_pptx_reading_order_follows_position_but_address_follows_shape_id() -> None:
    lower = _shape(5, _p("아래"), text_box=True, y=3000000)
    upper = _shape(9, _p("위"), text_box=True, y=100000)
    canonical = _parse(_pptx([lower + upper]))
    assert [child.id for child in canonical.document.body[0].children] == ["sl0/sp9", "sl0/sp5"]


def test_req_eng_040_pptx_placeholder_position_is_inherited_from_master() -> None:
    # 본문 자리 표시자는 자기 위치가 없어 마스터의 y=500000을 물려받고, y=900000 글상자보다 먼저 온다.
    box = _shape(3, _p("글상자"), text_box=True, y=900000)
    body = _shape(4, _p("본문"), placeholder='<p:ph idx="1"/>')
    canonical = _parse(_pptx([box + body]))
    assert [child.kind for child in canonical.document.body[0].children] == [Kind.LIST, Kind.TEXT_BOX]


def test_req_eng_040_pptx_duplicate_shape_ids_get_distinct_addresses() -> None:
    canonical = _parse(_pptx([_shape(2, _p("가"), text_box=True) + _shape(2, _p("나"), text_box=True)]))
    assert len({child.id for child in canonical.document.body[0].children}) == 2


def test_req_eng_040_pptx_group_children_are_read_in_place() -> None:
    group = f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="10" name="g"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{_shape(11, _p("안쪽"), text_box=True)}</p:grpSp>'
    canonical = _parse(_pptx([group]))
    assert _find(canonical, "sl0/sp10").kind is Kind.SHAPE
    assert _find(canonical, "sl0/sp11/p0").text == "안쪽"


def _table(rows: str, columns: int = 3, header: bool = True) -> str:
    grid = '<a:gridCol w="1"/>' * columns
    first_row = ' firstRow="1"' if header else ""
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="4" name="t"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="0" y="0"/></p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f"<a:tbl><a:tblPr{first_row}/><a:tblGrid>{grid}</a:tblGrid>{rows}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )


def _tc(text: str, attributes: str = "") -> str:
    return f"<a:tc{attributes}><a:txBody>{_p(text) if text else '<a:p/>'}</a:txBody></a:tc>"


def test_req_eng_040_pptx_table_merges_and_header_row() -> None:
    rows = (
        "<a:tr>" + _tc("머리", ' gridSpan="2"') + _tc("", ' hMerge="1"') + _tc("셋") + "</a:tr>"
        "<a:tr>" + _tc("세로", ' rowSpan="2"') + _tc("가") + _tc("나") + "</a:tr>"
        "<a:tr>" + _tc("", ' vMerge="1"') + _tc("다") + _tc("라") + "</a:tr>"
    )
    canonical = _parse(_pptx([_table(rows)]))
    table = _find(canonical, "sl0/sp4")
    assert table.table is not None and (table.table.rows, table.table.cols) == (3, 3)
    cells = {(c.cell.row, c.cell.col): c for c in table.children if c.cell}
    assert len(cells) == 7
    assert (cells[0, 0].cell.col_span, cells[0, 0].cell.header) == (2, True)
    assert (cells[1, 0].cell.row_span, cells[1, 0].cell.header) == (2, False)
    assert _find(canonical, "sl0/sp4/r2c2/p0").text == "라"


@pytest.mark.parametrize(
    "rows",
    [
        # 격자를 넘는 병합, 겹치는 병합, 칸이 모자란 행
        "<a:tr>" + _tc("가", ' gridSpan="9" rowSpan="9"') + "</a:tr><a:tr>" + _tc("나") + "</a:tr>",
        "<a:tr>"
        + _tc("가", ' rowSpan="2"')
        + _tc("나")
        + "</a:tr><a:tr>"
        + _tc("덮는 칸", ' gridSpan="2"')
        + "</a:tr>",
        "<a:tr>" + _tc("가") + "</a:tr><a:tr>" + _tc("나") + _tc("다") + _tc("라") + _tc("넘침") + "</a:tr>",
    ],
)
def test_req_eng_040_pptx_broken_merges_keep_table_invariant(rows: str) -> None:
    _parse(_pptx([_table(rows)]))  # _parse가 표 불변식과 스키마를 본다.


def test_req_eng_040_pptx_notes_keep_body_placeholder_only_and_stay_under_slide() -> None:
    notes = (
        f"<p:notes {NS}><p:cSld><p:spTree>"
        + _shape(2, _p("쪽 번호 글"), placeholder='<p:ph type="sldNum"/>')
        + _shape(3, _p("발표 메모"), placeholder='<p:ph type="body" idx="1"/>')
        + "</p:spTree></p:cSld></p:notes>"
    )
    data = _pptx(
        [_shape(2, _p("본문"), text_box=True)],
        {"ppt/notesSlides/n.xml": notes.encode()},
        [[("rN", "notesSlide", "/ppt/notesSlides/n.xml")]],
    )
    canonical = _parse(data)
    slide = canonical.document.body[0]
    assert slide.children[-1].kind is Kind.NOTES
    assert _find(canonical, "sl0/notes0/sp3/p0").text == "발표 메모"
    texts = [e.text for e in iter_all_elements(canonical.document)]
    assert "쪽 번호 글" not in texts


def test_req_eng_040_pptx_old_and_new_comments_are_kept() -> None:
    old = f'<p:cmLst {NS}><p:cm authorId="0"><p:text>옛 메모</p:text></p:cm></p:cmLst>'
    new = (
        '<p188:cmLst xmlns:p188="http://schemas.microsoft.com/office/powerpoint/2018/8/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p188:cm><p188:replyLst><p188:reply><p188:txBody>" + _p("답글") + "</p188:txBody></p188:reply></p188:replyLst>"
        "<p188:txBody>" + _p("새 메모") + "</p188:txBody></p188:cm></p188:cmLst>"
    )
    data = _pptx(
        ["" + _shape(2, _p("본문"), text_box=True)],
        {"ppt/comments/a.xml": old.encode(), "ppt/comments/b.xml": new.encode()},
        [[("rA", "comments", "/ppt/comments/a.xml"), ("rB", "comments", "/ppt/comments/b.xml")]],
    )
    canonical = _parse(data)
    comments = _kinds(canonical, Kind.COMMENT)
    assert {" ".join(c.text or "" for c in comment.children) for comment in comments} == {"옛 메모", "새 메모", "답글"}
    assert all(comment.id.startswith("sl0/cm") for comment in comments)


def test_req_eng_040_pptx_footer_placeholders_go_to_furniture_with_master_static_text() -> None:
    slide = (
        _shape(2, _p("본문"), text_box=True)
        + _shape(3, _p("꼬리 글"), placeholder='<p:ph type="ftr"/>')
        + _shape(4, _p("7"), placeholder='<p:ph type="sldNum"/>')
        + _shape(5, _p("2026"), placeholder='<p:ph type="dt"/>')
    )
    canonical = _parse(_pptx([slide]))
    furniture = {element.id: element.kind for element in canonical.document.furniture}
    assert furniture["sl0/sp3"] is Kind.FOOTER
    assert furniture["sl0/sp4"] is Kind.PAGE_NUMBER
    assert furniture["sl0/sp5"] is Kind.FOOTER
    masters = [element for element in canonical.document.furniture if element.kind is Kind.MASTER_PAGE]
    assert [element.id for element in masters] == ["mst0"]
    all_text = " ".join(e.text or "" for e in iter_all_elements(canonical.document))
    assert "마스터 고정 글" in all_text
    # 자리 표시자의 안내 문구는 화면 글이 아니다.
    assert "마스터 제목 안내" not in all_text and "레이아웃 안내" not in all_text
    body_text = " ".join(e.text or "" for e in _kinds(canonical, Kind.PARAGRAPH) if e.id.startswith("sl0/sp2"))
    assert body_text == "본문"


def _graphic(uri: str, inner: str) -> str:
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="6" name="g"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        f'<p:xfrm><a:off x="0" y="0"/></p:xfrm><a:graphic><a:graphicData uri="{uri}">{inner}</a:graphicData></a:graphic></p:graphicFrame>'
    )


def test_req_eng_040_pptx_chart_uses_cached_values_without_recalculating() -> None:
    chart = (
        f"<c:chartSpace {NS}><c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>분기 매출</a:t></a:r></a:p></c:rich></c:tx></c:title>"
        '<c:plotArea><c:barChart><c:ser><c:tx><c:strRef><c:f>x</c:f><c:strCache><c:pt idx="0"><c:v>판매</c:v></c:pt></c:strCache></c:strRef></c:tx>'
        '<c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>1분기</c:v></c:pt><c:pt idx="1"><c:v>2분기</c:v></c:pt></c:strCache></c:strRef></c:cat>'
        '<c:val><c:numRef><c:f>SUM(A1)</c:f><c:numCache><c:pt idx="0"><c:v>10</c:v></c:pt><c:pt idx="1"><c:v>20</c:v></c:pt></c:numCache></c:numRef></c:val>'
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    frame = _graphic("http://schemas.openxmlformats.org/drawingml/2006/chart", '<c:chart r:id="rC"/>')
    canonical = _parse(_pptx([frame], {"ppt/charts/c.xml": chart.encode()}, [[("rC", "chart", "/ppt/charts/c.xml")]]))
    element = _find(canonical, "sl0/sp6")
    assert element.kind is Kind.CHART and element.text == "분기 매출"
    table = _find(canonical, "sl0/sp6/tbl0")
    assert table.table is not None and (table.table.rows, table.table.cols) == (3, 2)
    assert _find(canonical, "sl0/sp6/tbl0/r0c1/p0").text == "판매"
    assert _find(canonical, "sl0/sp6/tbl0/r2c0/p0").text == "2분기"
    assert _find(canonical, "sl0/sp6/tbl0/r2c1/p0").text == "20"


def test_req_eng_040_pptx_smartart_text_comes_from_data_model() -> None:
    data_model = (
        f"<dgm:dataModel {NS}><dgm:ptLst>"
        '<dgm:pt modelId="1" type="doc"><dgm:prSet/></dgm:pt>'
        '<dgm:pt modelId="2"><dgm:t><a:bodyPr/>' + _p("단계 하나") + "</dgm:t></dgm:pt>"
        '<dgm:pt modelId="3" type="pres"><dgm:t>' + _p("표시 사본") + "</dgm:t></dgm:pt>"
        '<dgm:pt modelId="4" type="sibTrans"><dgm:t>' + _p("연결") + "</dgm:t></dgm:pt>"
        "</dgm:ptLst></dgm:dataModel>"
    )
    frame = _graphic(
        "http://schemas.openxmlformats.org/drawingml/2006/diagram", '<dgm:relIds r:dm="rD" r:lo="x" r:qs="y" r:cs="z"/>'
    )
    canonical = _parse(
        _pptx([frame], {"ppt/diagrams/d.xml": data_model.encode()}, [[("rD", "diagramData", "/ppt/diagrams/d.xml")]])
    )
    texts = [e.text for e in iter_reading_order(canonical.document) if e.text]
    assert texts == ["단계 하나"]
    assert _find(canonical, "sl0/sp6").kind is Kind.SHAPE


def test_req_eng_040_pptx_picture_keeps_alt_and_bytes_follow_images_argument() -> None:
    image = b"\x89PNG\r\n\x1a\nfake"
    picture = (
        '<p:pic><p:nvPicPr><p:cNvPr id="7" name="p" descr="오리 그림"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rI"/></p:blipFill><p:spPr/></p:pic>'
    )
    data = _pptx([picture], {"ppt/media/i.png": image}, [[("rI", "image", "/ppt/media/i.png")]])
    images: dict[str, tuple[bytes, str]] = {}
    canonical = _parse(data, images=images)
    element = _find(canonical, "sl0/sp7")
    assert element.kind is Kind.PICTURE and element.text == "오리 그림"
    assert images == {hashlib.sha256(image).hexdigest(): (image, "image/png")}


def test_req_eng_040_pptx_external_relationship_is_never_opened() -> None:
    picture = (
        '<p:pic><p:nvPicPr><p:cNvPr id="7" name="p"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rI"/></p:blipFill><p:spPr/></p:pic>'
    )
    data = _pptx([picture], None, [[("rI", "image", "http://example.invalid/x.png")]])
    images: dict[str, tuple[bytes, str]] = {}
    canonical = _parse(data, images=images)
    assert _find(canonical, "sl0/sp7").kind is Kind.PICTURE
    assert images == {}


def test_req_eng_040_pptx_embedded_object_is_recorded_without_opening_it() -> None:
    frame = _graphic(
        "http://schemas.openxmlformats.org/presentationml/2006/ole", '<p:oleObj name="Worksheet" r:id="rO"/>'
    )
    canonical = _parse(_pptx([frame]))
    assert _find(canonical, "sl0/sp6").kind is Kind.EMBEDDED_OBJECT


def test_req_eng_040_pptx_alternate_content_reads_choice_only() -> None:
    alternate = (
        '<mc:AlternateContent><mc:Choice Requires="a14">'
        + _shape(2, _p("선택"), text_box=True)
        + "</mc:Choice><mc:Fallback>"
        + _shape(3, _p("대체"), text_box=True)
        + "</mc:Fallback></mc:AlternateContent>"
    )
    canonical = _parse(_pptx([alternate]))
    assert [e.text for e in iter_reading_order(canonical.document) if e.text] == ["선택"]


def test_req_eng_040_pptx_hidden_slide_is_marked_and_kept() -> None:
    canonical = _parse(_pptx([_shape(2, _p("숨은 글"), text_box=True)], root=' show="0"'))
    assert canonical.document.body[0].hidden is True
    assert _find(canonical, "sl0/sp2/p0").text == "숨은 글"


def test_req_eng_040_pptx_missing_slide_part_warns_instead_of_failing() -> None:
    buffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(_pptx([_shape(2, _p("글"), text_box=True)]))) as source,
        zipfile.ZipFile(buffer, "w") as target,
    ):
        for name in source.namelist():
            if name != "ppt/slides/slide0.xml":
                target.writestr(name, source.read(name))
    canonical = _parse(buffer.getvalue())
    assert canonical.document.body == ()
    assert "TEXT_LOSS" in [warning.code.value for warning in canonical.warnings]


def test_req_eng_040_pptx_core_properties_become_metadata() -> None:
    core = (
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/">'
        "<dc:title>발표 제목</dc:title><dc:creator>작성자</dc:creator><dcterms:created>2026-01-02T00:00:00Z</dcterms:created></cp:coreProperties>"
    )
    canonical = _parse(_pptx([""], {"docProps/core.xml": core.encode()}))
    assert (canonical.metadata.title, canonical.metadata.author, canonical.metadata.created) == (
        "발표 제목",
        "작성자",
        "2026-01-02T00:00:00Z",
    )


def test_req_eng_040_pptx_formula_keeps_text_and_latex() -> None:
    body = "<a:p><a14:m><m:oMathPara><m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath></m:oMathPara></a14:m></a:p>"
    canonical = _parse(_pptx([_shape(2, body, text_box=True)]))
    assert [(element.text, element.latex) for element in _kinds(canonical, Kind.FORMULA)] == [("x=1", "x=1")]


def test_req_eng_040_pptx_same_bytes_give_same_canonical_and_json_round_trips() -> None:
    data = _pptx([_shape(2, _p("가"), text_box=True)])
    first, second = _parse(data), _parse(data)
    assert api.to_json(first) == api.to_json(second)
    assert from_json(api.to_json(first)) == first


def test_req_eng_040_pptx_refuses_dtd_and_broken_xml() -> None:
    bomb = b'<!DOCTYPE x [<!ENTITY a "b">]><p:sld ' + NS.encode() + b"/>"
    good = _pptx([""])
    for broken in (bomb, b"<p:sld"):
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(good)) as source, zipfile.ZipFile(buffer, "w") as target:
            for name in source.namelist():
                target.writestr(name, broken if name == "ppt/slides/slide0.xml" else source.read(name))
        with pytest.raises(ParseError) as caught:
            api.parse(buffer.getvalue(), filename="a.pptx")
        assert caught.value.code is ErrorCode.CORRUPT


def test_req_eng_040_pptx_missing_main_part_is_corrupt() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
    with pytest.raises(ParseError) as caught:
        api.parse(buffer.getvalue(), filename="a.pptx")
    assert caught.value.code is ErrorCode.CORRUPT


@pytest.mark.parametrize(
    "limits",
    [
        Limits(max_expanded_bytes=200, max_records=10**6, max_pages=10, max_seconds=60.0),
        Limits(max_expanded_bytes=1 << 30, max_records=5, max_pages=10, max_seconds=60.0),
    ],
)
def test_req_eng_040_pptx_limits_stop_with_limit_exceeded(limits: Limits) -> None:
    data = _pptx([_shape(2, _p("가") * 200, text_box=True)])
    with pytest.raises(ParseError) as caught:
        api.parse(data, filename="a.pptx", options=EngineOptions(limits=limits))
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_040_pptx_xml_nesting_limit() -> None:
    deep = "<a:x>" * 400 + "</a:x>" * 400
    with pytest.raises(ParseError) as caught:
        api.parse(_pptx([deep]), filename="a.pptx")
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_040_pptx_has_its_own_record_limit() -> None:
    assert DEFAULT_LIMITS[FormatCode.PPTX].max_records == 4_000_000
