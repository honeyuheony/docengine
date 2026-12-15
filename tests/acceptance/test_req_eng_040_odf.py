"""REQ-ENG-040·044의 ODF 부분: odt·odp·ods를 원본 XML에서 읽는다. 표본은 시험 안에서 합성하고 data/에 기대지 않는다."""

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import jsonschema
import pytest

from docengine import api
from docengine.engines import REGISTRY
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, Element, FormatCode, IdStability, Kind, MarkerType
from docengine.model.serialize import to_dict
from docengine.model.traverse import invariant_problems, iter_all_elements, iter_reading_order
from docengine.view.flow import flow_css, sheet_html

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text("utf-8"))
NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
    'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
    'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" '
    'xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0" xmlns:math="http://www.w3.org/1998/Math/MathML"'
)
MIME = {"odt": "text", "odp": "presentation", "ods": "spreadsheet"}
BODY = {"odt": "text", "odp": "presentation", "ods": "spreadsheet"}


def _odf(fmt: str, inner: str, styles: str = "", automatic: str = "", extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    content = (
        f"<office:document-content {NS}><office:automatic-styles>{automatic}</office:automatic-styles>"
        f"<office:body><office:{BODY[fmt]}>{inner}</office:{BODY[fmt]}></office:body></office:document-content>"
    )
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", f"application/vnd.oasis.opendocument.{MIME[fmt]}", zipfile.ZIP_STORED)
        archive.writestr("content.xml", content)
        if styles:
            archive.writestr("styles.xml", f"<office:document-styles {NS}>{styles}</office:document-styles>")
        for path, value in (extra or {}).items():
            archive.writestr(path, value)
    return buffer.getvalue()


def _parse(data: bytes, fmt: str, **kwargs: object) -> Canonical:
    canonical = api.parse(data, filename=f"a.{fmt}", **kwargs)  # type: ignore[arg-type]
    assert invariant_problems(canonical) == []
    jsonschema.Draft202012Validator(SCHEMA).validate(to_dict(canonical))
    return canonical


def _find(canonical: Canonical, element_id: str) -> Element:
    return next(element for element in iter_all_elements(canonical.document) if element.id == element_id)


def _kinds(canonical: Canonical, kind: Kind) -> list[Element]:
    return [element for element in iter_all_elements(canonical.document) if element.kind is kind]


@pytest.mark.parametrize(("fmt", "code"), [("odt", FormatCode.ODT), ("odp", FormatCode.ODP), ("ods", FormatCode.ODS)])
def test_req_eng_040_odf_engine_registered_with_source_ids(fmt: str, code: FormatCode) -> None:
    assert REGISTRY.main_engine(code).name == "docengine-odf"
    canonical = _parse(_odf(fmt, ""), fmt)
    assert canonical.metadata.format is code
    assert canonical.id_stability is IdStability.SOURCE


def test_req_eng_040_odt_addresses_follow_xml_position_and_whitespace_rules() -> None:
    inner = (
        "<text:sequence-decls/>"
        '<text:h text:outline-level="2">제목</text:h>'
        '<text:p>  앞 공백\n  줄바꿈   여러 칸<text:s text:c="2"/>끝<text:tab/>탭<text:line-break/>다음</text:p>'
    )
    canonical = _parse(_odf("odt", inner), "odt")
    heading = _find(canonical, "b1")
    assert heading.kind is Kind.HEADING and heading.heading is not None and heading.heading.level == 2
    assert _find(canonical, "b2").text == "앞 공백 줄바꿈 여러 칸  끝\t탭\n다음"


def test_req_eng_040_odt_styles_inherit_through_parent_chain_and_span_wins() -> None:
    styles = (
        '<office:styles><style:default-style style:family="paragraph"><style:text-properties fo:font-size="11pt"/></style:default-style>'
        '<style:style style:name="Base" style:family="paragraph"><style:text-properties fo:font-weight="bold" fo:color="#112233" style:font-name="Noto"/></style:style>'
        '<style:style style:name="Child" style:family="paragraph" style:parent-style-name="Base"><style:text-properties fo:font-style="italic"/></style:style>'
        '<style:style style:name="Loop" style:family="paragraph" style:parent-style-name="Loop"/></office:styles>'
    )
    automatic = '<style:style style:name="T1" style:family="text"><style:text-properties fo:font-weight="normal" style:text-underline-style="solid" style:text-position="super 58%"/></style:style>'
    inner = '<text:p text:style-name="Child">상속<text:span text:style-name="T1">글자</text:span></text:p><text:p text:style-name="Loop">고리</text:p>'
    canonical = _parse(_odf("odt", inner, styles, automatic), "odt")
    inherited, direct = _find(canonical, "b0").runs
    assert (inherited.bold, inherited.italic, inherited.color, inherited.font_name, inherited.size) == (
        True,
        True,
        "#112233",
        "Noto",
        11.0,
    )
    assert (direct.bold, direct.underline, direct.italic) == (False, True, True)
    assert direct.script is not None and direct.script.value == "superscript"
    assert _find(canonical, "b1").text == "고리"


def test_req_eng_040_odt_font_face_alias_resolves_to_real_family() -> None:
    faces = '<office:font-face-decls><style:font-face style:name="Liberation Sans2" svg:font-family="&apos;Liberation Sans&apos;"/></office:font-face-decls>'
    styles = (
        faces
        + '<office:styles><style:style style:name="B" style:family="paragraph"><style:text-properties style:font-name="Liberation Sans2"/></style:style></office:styles>'
    )
    canonical = _parse(_odf("odt", '<text:p text:style-name="B">글</text:p>', styles), "odt")
    assert _find(canonical, "b0").runs[0].font_name == "Liberation Sans"


def test_req_eng_040_odt_title_styles_are_headings() -> None:
    styles = '<office:styles><style:style style:name="Title" style:family="paragraph"/><style:style style:name="Subtitle" style:family="paragraph"/><style:style style:name="Mine" style:family="paragraph" style:parent-style-name="Title"/></office:styles>'
    inner = '<text:p text:style-name="Mine">큰 제목</text:p><text:p text:style-name="Subtitle">부제</text:p>'
    canonical = _parse(_odf("odt", inner, styles), "odt")
    assert [(h.text, h.heading.level) for h in _kinds(canonical, Kind.HEADING) if h.heading] == [
        ("큰 제목", 1),
        ("부제", 2),
    ]


LIST_STYLE = (
    '<text:list-style style:name="L1"><text:list-level-style-number text:level="1" style:num-format="1" style:num-suffix="."/>'
    '<text:list-level-style-number text:level="2" style:num-format="a" style:num-prefix="(" style:num-suffix=")" text:display-levels="1"/>'
    '<text:list-level-style-bullet text:level="3" text:bullet-char="◆"/></text:list-style>'
)


def test_req_eng_040_odt_nested_lists_number_by_style_and_depth() -> None:
    inner = (
        '<text:list text:style-name="L1"><text:list-item><text:p>하나</text:p>'
        "<text:list><text:list-item><text:p>가</text:p><text:list><text:list-item><text:p>점</text:p></text:list-item></text:list></text:list-item>"
        "<text:list-item><text:p>나</text:p></text:list-item></text:list></text:list-item>"
        "<text:list-item><text:p>둘</text:p></text:list-item></text:list>"
    )
    canonical = _parse(_odf("odt", inner, automatic=LIST_STYLE), "odt")
    items = {e.text: e.list_item for e in _kinds(canonical, Kind.LIST_ITEM)}
    assert {text: (info.marker, info.depth) for text, info in items.items() if info} == {
        "하나": ("1.", 0), "가": ("(a)", 1), "점": ("◆", 2), "나": ("(b)", 1), "둘": ("2.", 0),
    }  # fmt: skip
    assert items["점"] is not None and items["점"].marker_type is MarkerType.BULLET
    assert canonical.document.body[0].kind is Kind.LIST


def test_req_eng_040_odt_list_continue_numbering_and_item_paragraphs() -> None:
    inner = (
        '<text:list text:style-name="L1"><text:list-item><text:p>하나</text:p><text:p>덧붙임</text:p></text:list-item></text:list>'
        "<text:p>사이</text:p>"
        '<text:list text:style-name="L1" text:continue-numbering="true"><text:list-item><text:p>둘</text:p></text:list-item></text:list>'
        '<text:list text:style-name="L1"><text:list-item text:start-value="7"><text:p>일곱</text:p></text:list-item></text:list>'
    )
    canonical = _parse(_odf("odt", inner, automatic=LIST_STYLE), "odt")
    markers = {e.text: e.list_item.marker for e in _kinds(canonical, Kind.LIST_ITEM) if e.list_item}
    assert markers == {"하나": "1.", "둘": "2.", "일곱": "7."}
    first = next(e for e in _kinds(canonical, Kind.LIST_ITEM) if e.text == "하나")
    assert [child.text for child in first.children] == ["덧붙임"]


def test_req_eng_040_odt_numbered_heading_keeps_number_outside_text() -> None:
    inner = '<text:list text:style-name="L1"><text:list-item><text:h text:outline-level="1"><text:number>1.</text:number>장 제목</text:h></text:list-item></text:list>'
    canonical = _parse(_odf("odt", inner, automatic=LIST_STYLE), "odt")
    heading = _kinds(canonical, Kind.HEADING)[0]
    assert heading.text == "장 제목"
    assert heading.numbering is not None and heading.numbering.marker == "1."
    assert _kinds(canonical, Kind.LIST_ITEM) == []


def test_req_eng_040_odt_table_spans_repeats_header_and_nested_table() -> None:
    inner = (
        '<table:table><table:table-column table:number-columns-repeated="3"/>'
        '<table:table-header-rows><table:table-row><table:table-cell table:number-columns-spanned="2"><text:p>머리</text:p></table:table-cell><table:covered-table-cell/><table:table-cell><text:p>셋</text:p></table:table-cell></table:table-row></table:table-header-rows>'
        '<table:table-row><table:table-cell table:number-rows-spanned="2"><text:p>세로</text:p></table:table-cell><table:table-cell table:number-columns-repeated="2"><text:p>같음</text:p></table:table-cell></table:table-row>'
        "<table:table-row><table:covered-table-cell/><table:table-cell><table:table><table:table-row><table:table-cell><text:p>안쪽</text:p></table:table-cell></table:table-row></table:table></table:table-cell><table:table-cell/></table:table-row>"
        "</table:table>"
    )
    canonical = _parse(_odf("odt", inner), "odt")
    table = _find(canonical, "b0/tbl0")
    assert table.table is not None and (table.table.rows, table.table.cols) == (3, 3)
    cells = {(c.cell.row, c.cell.col): c for c in table.children if c.cell}
    assert (cells[0, 0].cell.col_span, cells[0, 0].cell.header) == (2, True)
    assert (cells[1, 0].cell.row_span, cells[1, 0].cell.header) == (2, False)
    assert _find(canonical, "b0/tbl0/r1c2/p0").text == "같음"
    inner_table = _find(canonical, "b0/tbl0/r2c1/tbl0")
    assert inner_table.parent_cell == "b0/tbl0/r2c1"


@pytest.mark.parametrize(
    "rows",
    [
        '<table:table-row><table:table-cell table:number-columns-spanned="9" table:number-rows-spanned="9"><text:p>가</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell><text:p>나</text:p></table:table-cell></table:table-row>',
        '<table:table-row><table:table-cell table:number-rows-spanned="2"><text:p>가</text:p></table:table-cell><table:table-cell><text:p>나</text:p></table:table-cell></table:table-row><table:table-row><table:table-cell table:number-columns-spanned="2"><text:p>덮음</text:p></table:table-cell></table:table-row>',
    ],
)
def test_req_eng_040_odt_broken_spans_keep_table_invariant(rows: str) -> None:
    _parse(_odf("odt", f"<table:table>{rows}</table:table>"), "odt")


def test_req_eng_040_odt_huge_repeat_in_text_table_stops_with_limit() -> None:
    inner = '<table:table><table:table-row table:number-rows-repeated="100000000"><table:table-cell table:number-columns-repeated="100000000"><text:p>폭탄</text:p></table:table-cell></table:table-row></table:table>'
    with pytest.raises(ParseError) as caught:
        api.parse(_odf("odt", inner), filename="a.odt")
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_040_odt_notes_and_comments() -> None:
    inner = (
        '<text:p>본문<text:note text:note-class="footnote"><text:note-citation>1</text:note-citation><text:note-body><text:p>각주 글</text:p></text:note-body></text:note>뒤'
        '<text:note text:note-class="endnote"><text:note-citation>i</text:note-citation><text:note-body><text:p>미주 글</text:p></text:note-body></text:note>'
        "<office:annotation><dc:creator>작성자</dc:creator><text:p>메모 글</text:p></office:annotation></text:p>"
    )
    canonical = _parse(_odf("odt", inner), "odt")
    paragraph = _find(canonical, "b0")
    assert paragraph.text == "본문뒤"
    assert [(ref.offset, ref.note) for ref in paragraph.note_refs] == [(2, "fn0"), (3, "en0")]
    assert [(note.id, note.kind) for note in canonical.document.notes] == [
        ("fn0", Kind.FOOTNOTE),
        ("en0", Kind.ENDNOTE),
    ]
    assert _find(canonical, "fn0/p0").text == "각주 글"
    assert [c.children[0].text for c in _kinds(canonical, Kind.COMMENT)] == ["메모 글"]


def test_req_eng_040_odt_tracked_deletions_and_ruby_text_are_not_read() -> None:
    inner = (
        "<text:tracked-changes><text:changed-region><text:deletion><text:p>지운 글</text:p></text:deletion></text:changed-region></text:tracked-changes>"
        "<text:p>남은 글<text:ruby><text:ruby-base>본</text:ruby-base><text:ruby-text>토</text:ruby-text></text:ruby></text:p>"
    )
    canonical = _parse(_odf("odt", inner), "odt")
    assert [e.text for e in iter_reading_order(canonical.document) if e.text] == ["남은 글본"]


def test_req_eng_040_odt_section_and_toc_flatten_in_place() -> None:
    inner = "<text:table-of-content><text:table-of-content-source/><text:index-body><text:p>목차 줄</text:p></text:index-body></text:table-of-content><text:section><text:p>구역 글</text:p></text:section>"
    canonical = _parse(_odf("odt", inner), "odt")
    assert _find(canonical, "b0/p0").text == "목차 줄"
    assert _find(canonical, "b1/p0").text == "구역 글"


def test_req_eng_040_odt_headers_footers_go_to_furniture_and_metadata_is_read() -> None:
    styles = '<office:master-styles><style:master-page style:name="Standard"><style:header><text:p>머리 글</text:p></style:header><style:footer><text:p>꼬리 글</text:p></style:footer></style:master-page></office:master-styles>'
    meta = f"<office:document-meta {NS}><office:meta><dc:title>문서 제목</dc:title><meta:initial-creator>처음</meta:initial-creator><dc:creator>나중</dc:creator><meta:creation-date>2026-01-02</meta:creation-date><dc:date>2026-01-03</dc:date></office:meta></office:document-meta>"
    canonical = _parse(_odf("odt", "<text:p>본문</text:p>", styles, extra={"meta.xml": meta.encode()}), "odt")
    assert {e.kind for e in canonical.document.furniture} == {Kind.HEADER, Kind.FOOTER}
    assert (
        canonical.metadata.title,
        canonical.metadata.author,
        canonical.metadata.created,
        canonical.metadata.modified,
    ) == ("문서 제목", "처음", "2026-01-02", "2026-01-03")


def test_req_eng_040_odt_picture_alt_external_link_and_embedded_preview() -> None:
    image = b"\x89PNG\r\n\x1a\nfake"
    inner = (
        '<text:p><draw:frame><draw:image xlink:href="Pictures/a.png"/><svg:title>오리</svg:title></draw:frame></text:p>'
        '<text:p><draw:frame><draw:image xlink:href="http://example.invalid/x.png"/></draw:frame></text:p>'
        '<text:p><draw:frame><draw:image xlink:href="Pictures/../../secret.png"/></draw:frame></text:p>'
    )
    images: dict[str, tuple[bytes, str]] = {}
    canonical = _parse(_odf("odt", inner, extra={"Pictures/a.png": image}), "odt", images=images)
    pictures = _kinds(canonical, Kind.PICTURE)
    assert len(pictures) == 3 and pictures[0].text == "오리"
    assert images == {hashlib.sha256(image).hexdigest(): (image, "image/png")}


def test_req_eng_040_odt_text_box_in_paragraph_is_kept() -> None:
    inner = "<text:p>앞<draw:frame><draw:text-box><text:p>글상자 글</text:p></draw:text-box></draw:frame></text:p>"
    canonical = _parse(_odf("odt", inner), "odt")
    assert _kinds(canonical, Kind.TEXT_BOX)[0].children[0].text == "글상자 글"


def test_req_eng_040_odt_math_object_keeps_star_math_and_latex() -> None:
    math = f'<math:math {NS}><math:semantics><math:mrow><math:msup><math:mi>x</math:mi><math:mn>2</math:mn></math:msup><math:mo>+</math:mo><math:mfrac><math:mi>a</math:mi><math:mi>β</math:mi></math:mfrac></math:mrow><math:annotation math:encoding="StarMath 5.0">x^2 + y^2</math:annotation></math:semantics></math:math>'
    inner = '<text:p><draw:frame><draw:object xlink:href="./Object 1"/><draw:image xlink:href="./ObjectReplacements/Object 1"/></draw:frame></text:p>'
    canonical = _parse(_odf("odt", inner, extra={"Object 1/content.xml": math.encode()}), "odt")
    formula = _kinds(canonical, Kind.FORMULA)[0]
    assert formula.text == "x^2 + y^2"
    assert formula.latex == r"x^{2}+\frac{a}{\beta}"
    assert "UNSUPPORTED_CONTROL" not in [w.code.value for w in canonical.warnings]


def _page(inner: str, attributes: str = "") -> str:
    return f'<draw:page draw:name="p"{attributes}>{inner}</draw:page>'


def _frame(role: str | None, text: str, y: str = "1cm", x: str = "1cm") -> str:
    kind = f' presentation:class="{role}"' if role else ""
    return (
        f'<draw:frame{kind} svg:x="{x}" svg:y="{y}"><draw:text-box><text:p>{text}</text:p></draw:text-box></draw:frame>'
    )


def test_req_eng_040_odp_slides_title_first_reading_order_by_position() -> None:
    inner = _page(
        _frame(None, "아래", y="10cm")
        + _frame("outline", "위 본문", y="3cm")
        + _frame("title", "제목", y="20cm")
        + _frame("subtitle", "부제", y="5cm")
    )
    canonical = _parse(_odf("odp", inner), "odp")
    slide = canonical.document.body[0]
    assert slide.kind is Kind.SLIDE and slide.id == "sl0"
    assert [(e.kind, e.text) for e in iter_reading_order(canonical.document) if e.text] == [
        (Kind.HEADING, "제목"), (Kind.PARAGRAPH, "위 본문"), (Kind.HEADING, "부제"), (Kind.PARAGRAPH, "아래"),
    ]  # fmt: skip


def test_req_eng_040_odp_notes_shapes_tables_and_groups() -> None:
    inner = _page(
        '<draw:custom-shape svg:y="1cm"><text:p>도형 글</text:p></draw:custom-shape>'
        "<draw:g><draw:custom-shape><text:p>묶음 글</text:p></draw:custom-shape></draw:g>"
        '<draw:frame svg:y="9cm"><table:table><table:table-row><table:table-cell><text:p>칸</text:p></table:table-cell></table:table-row></table:table></draw:frame>'
        '<presentation:notes><draw:frame presentation:class="page"/><draw:frame presentation:class="notes"><draw:text-box><text:p>발표 메모</text:p></draw:text-box></draw:frame></presentation:notes>'
    )
    canonical = _parse(_odf("odp", inner), "odp")
    slide = canonical.document.body[0]
    assert slide.children[-1].kind is Kind.NOTES
    assert (
        " ".join(e.text or "" for e in iter_all_elements(canonical.document) if e.text)
        == "도형 글 칸 묶음 글 발표 메모"
    )
    assert len(_kinds(canonical, Kind.TABLE)) == 1


def test_req_eng_040_odp_declared_footer_master_text_and_hidden_slide() -> None:
    styles = (
        '<office:master-styles><style:master-page style:name="M"><draw:frame presentation:class="title"><draw:text-box><text:p>안내</text:p></draw:text-box></draw:frame>'
        "<draw:custom-shape><text:p>고정 글</text:p></draw:custom-shape></style:master-page></office:master-styles>"
    )
    automatic = '<style:style style:name="dp1" style:family="drawing-page"><style:drawing-page-properties presentation:visibility="hidden"/></style:style>'
    inner = '<presentation:footer-decl presentation:name="f1">꼬리 글</presentation:footer-decl>' + _page(
        _frame("outline", "본문"), ' draw:master-page-name="M" presentation:use-footer-name="f1" draw:style-name="dp1"'
    )
    canonical = _parse(_odf("odp", inner, styles, automatic), "odp")
    kinds = {e.kind for e in canonical.document.furniture}
    assert kinds == {Kind.FOOTER, Kind.MASTER_PAGE}
    texts = " ".join(e.text or "" for e in iter_all_elements(canonical.document))
    assert "꼬리 글" in texts and "고정 글" in texts and "안내" not in texts
    assert canonical.document.body[0].hidden is True


def _cell(value: str, display: str, kind: str = "float", extra: str = "") -> str:
    return f'<table:table-cell office:value-type="{kind}" office:value="{value}"{extra}><text:p>{display}</text:p></table:table-cell>'


def test_req_eng_044_ods_values_and_display_come_from_file() -> None:
    inner = (
        '<table:table table:name="집계"><table:table-row>'
        + _cell("1234.5", "1,234.50")
        + _cell("0.5", "50%", "percentage")
        + '<table:table-cell office:value-type="date" office:date-value="2026-01-02"><text:p>26년 1월 2일</text:p></table:table-cell>'
        + '<table:table-cell office:value-type="boolean" office:boolean-value="true"><text:p>참</text:p></table:table-cell>'
        + '<table:table-cell table:formula="of:=SUM(A1)" office:value-type="float" office:value="9"><text:p>9.0</text:p></table:table-cell>'
        + '<table:table-cell office:value-type="string"><text:p>첫 줄</text:p><text:p>둘째 줄</text:p></table:table-cell>'
        + "</table:table-row></table:table>"
    )
    canonical = _parse(_odf("ods", inner), "ods")
    sheet = canonical.grids[0]
    assert sheet.name == "집계"
    assert [(c.ref, c.value, c.display) for c in sheet.cells] == [
        ("A1", 1234.5, "1,234.50"), ("B1", 0.5, "50%"), ("C1", "2026-01-02", "26년 1월 2일"),
        ("D1", True, "참"), ("E1", 9.0, "9.0"), ("F1", "첫 줄\n둘째 줄", "첫 줄\n둘째 줄"),
    ]  # fmt: skip
    assert _find(canonical, "집계").kind is Kind.SHEET
    assert _find(canonical, "집계!A1").text == "1,234.50"


def test_req_eng_044_ods_repeats_blank_tail_merges_and_covered_cells() -> None:
    inner = (
        '<table:table table:name="S"><table:table-column table:number-columns-repeated="1024"/>'
        '<table:table-row table:number-rows-repeated="2"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
        '<table:table-row><table:table-cell table:number-columns-repeated="2"/>'
        + _cell("7", "7", extra=' table:number-columns-repeated="2"')
        + '<table:table-cell table:number-columns-repeated="1000000"/></table:table-row>'
        '<table:table-row><table:table-cell office:value-type="string" table:number-columns-spanned="2" table:number-rows-spanned="1"><text:p>병합</text:p></table:table-cell><table:covered-table-cell><text:p>덮인 글</text:p></table:covered-table-cell></table:table-row>'
        '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
        "</table:table>"
    )
    canonical = _parse(_odf("ods", inner), "ods")
    sheet = canonical.grids[0]
    assert [c.ref for c in sheet.cells] == ["C3", "D3", "A4"]
    assert sheet.merges == ("A4:B4",)
    table = _kinds(canonical, Kind.TABLE)[0]
    assert table.table is not None and (table.table.rows, table.table.cols) == (2, 4)


def test_req_eng_044_ods_cell_repeat_bomb_stops_with_limit() -> None:
    inner = (
        '<table:table table:name="S"><table:table-row table:number-rows-repeated="1000000">'
        + _cell("1", "1", extra=' table:number-columns-repeated="16384"')
        + "</table:table-row></table:table>"
    )
    with pytest.raises(ParseError) as caught:
        api.parse(_odf("ods", inner), filename="a.ods")
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_044_ods_format_widths_frozen_and_hidden_sheet() -> None:
    automatic = (
        '<style:style style:name="ce1" style:family="table-cell"><style:table-cell-properties fo:background-color="#FF0000"/><style:text-properties fo:font-weight="bold" fo:color="#00FF00"/></style:style>'
        '<style:style style:name="co1" style:family="table-column"><style:table-column-properties style:column-width="2.54cm"/></style:style>'
        '<style:style style:name="ro1" style:family="table-row"><style:table-row-properties style:row-height="1in" style:use-optimal-row-height="false"/></style:style>'
        '<style:style style:name="ta1" style:family="table"><style:table-properties table:display="false"/></style:style>'
    )
    inner = (
        '<table:table table:name="S" table:style-name="ta1"><table:table-column table:style-name="co1" table:number-columns-repeated="1000"/>'
        '<table:table-row table:style-name="ro1">'
        + _cell("1", "1", extra=' table:style-name="ce1"')
        + "</table:table-row></table:table>"
    )
    settings = (
        f'<office:document-settings {NS}><office:settings><config:config-item-map-indexed><config:config-item-map-named><config:config-item-map-entry config:name="S">'
        '<config:config-item config:name="HorizontalSplitMode">2</config:config-item><config:config-item config:name="HorizontalSplitPosition">1</config:config-item>'
        '<config:config-item config:name="VerticalSplitMode">2</config:config-item><config:config-item config:name="VerticalSplitPosition">3</config:config-item>'
        "</config:config-item-map-entry></config:config-item-map-named></config:config-item-map-indexed></office:settings></office:document-settings>"
    )
    canonical = _parse(_odf("ods", inner, automatic=automatic, extra={"settings.xml": settings.encode()}), "ods")
    sheet = canonical.grids[0]
    cell_format = sheet.cells[0].format
    assert cell_format is not None and (cell_format.bold, cell_format.color, cell_format.background) == (
        True,
        "#00ff00",
        "#ff0000",
    )
    assert [(w.col, w.width) for w in sheet.col_widths] == [(1, 13.714)]
    assert [(h.row, h.height) for h in sheet.row_heights] == [(1, 72.0)]
    assert (sheet.frozen_rows, sheet.frozen_cols) == (3, 1)
    assert canonical.document.body[0].hidden is True


def test_req_eng_040_odt_page_anchored_shape_at_body_level_is_kept() -> None:
    inner = "<text:p>본문</text:p><draw:custom-shape><text:p>쪽 고정 글</text:p></draw:custom-shape>"
    canonical = _parse(_odf("odt", inner), "odt")
    assert _find(canonical, "b1").kind is Kind.SHAPE
    assert _find(canonical, "b1/p0").text == "쪽 고정 글"


def test_req_eng_044_ods_shapes_on_sheet_keep_text_under_sheet() -> None:
    inner = (
        '<table:table table:name="S"><table:shapes><draw:custom-shape><text:p>시트 도형</text:p></draw:custom-shape></table:shapes>'
        "<table:table-row><table:table-cell><draw:custom-shape><text:p>칸 도형</text:p></draw:custom-shape></table:table-cell></table:table-row></table:table>"
    )
    canonical = _parse(_odf("ods", inner), "ods")
    assert [e.text for e in iter_all_elements(canonical.document) if e.text] == ["시트 도형", "칸 도형"]


def test_req_eng_040_odf_refuses_dtd_broken_xml_and_missing_content() -> None:
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", '<!DOCTYPE x [<!ENTITY a "b">]><x/>')
    missing = io.BytesIO()
    with zipfile.ZipFile(missing, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
    for data in (bad.getvalue(), missing.getvalue()):
        with pytest.raises(ParseError) as caught:
            api.parse(data, filename="a.odt")
        assert caught.value.code is ErrorCode.CORRUPT
        assert "ODF" in caught.value.message


def test_req_eng_040_odf_xml_nesting_limit() -> None:
    deep = "<text:section>" * 400 + "</text:section>" * 400
    with pytest.raises(ParseError) as caught:
        api.parse(_odf("odt", deep), filename="a.odt")
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_044_ods_widths_and_heights_count_from_one_like_xlsx() -> None:
    automatic = (
        '<style:style style:name="co1" style:family="table-column"><style:table-column-properties style:column-width="2.54cm"/></style:style>'
        '<style:style style:name="ro1" style:family="table-row"><style:table-row-properties style:row-height="1in" style:use-optimal-row-height="false"/></style:style>'
    )
    inner = (
        '<table:table table:name="S"><table:table-column/><table:table-column table:style-name="co1"/>'
        "<table:table-row>" + _cell("1", "1") + _cell("2", "2") + "</table:table-row>"
        '<table:table-row table:style-name="ro1">' + _cell("3", "3") + _cell("4", "4") + "</table:table-row>"
        "</table:table>"
    )
    canonical = _parse(_odf("ods", inner, automatic=automatic), "ods")
    sheet = canonical.grids[0]
    # 정본 명세: col_widths의 col과 row_heights의 row는 xlsx 원본처럼 1부터 센다. B열은 2, 2행은 2다.
    assert [(w.col, w.width) for w in sheet.col_widths] == [(2, 13.714)]
    assert [(h.row, h.height) for h in sheet.row_heights] == [(2, 72.0)]
    html = sheet_html(canonical, "S")
    assert re.findall(r"<col[^>]*>", html) == ["<col>", '<col class="de-w0">']
    assert ".de-w0{width:13.714ch}" in flow_css(canonical)
