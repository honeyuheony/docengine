"""REQ-ENG-040의 docx 부분: 원본 XML에서 문서 모델을 만든다. 표본은 시험 안에서 합성하고 data/에 기대지 않는다."""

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
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, Element, FormatCode, IdStability, Kind, MarkerType
from docengine.model.serialize import from_json, to_dict
from docengine.model.traverse import invariant_problems, iter_all_elements

REPO = Path(__file__).resolve().parents[2]
CANONICAL_SCHEMA_PATH = REPO / "docs" / "spec" / "canonical.schema.json"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NAMESPACES = (
    f'xmlns:w="{W_NS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
)
RELATIONSHIP_BASE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
)


def _part_xml(root: str, inner: str) -> bytes:
    return f"<w:{root} {NAMESPACES}>{inner}</w:{root}>".encode()


def _rels(entries: list[tuple[str, str, str]]) -> str:
    body = "".join(
        f'<Relationship Id="rId{index}" Type="{kind}" Target="{target}"{mode}/>'
        for index, (kind, target, mode) in enumerate(entries)
    )
    return f'<Relationships xmlns="{PACKAGE_RELS}">{body}</Relationships>'


def _docx(
    body: str, parts: dict[str, bytes] | None = None, media: dict[str, bytes] | None = None, external: str = ""
) -> bytes:
    """parts의 키는 관계 종류 이름이고, word/<이름>.xml로 넣어 본문 관계에 등록한다."""
    entries = [(f"{RELATIONSHIP_BASE}/{kind}", f"{kind}.xml", "") for kind in parts or {}]
    entries += [(f"{RELATIONSHIP_BASE}/image", name, "") for name in media or {}]
    if external:
        entries.append((f"{RELATIONSHIP_BASE}/image", external, ' TargetMode="External"'))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", _rels([(f"{RELATIONSHIP_BASE}/officeDocument", "word/document.xml", "")]))
        archive.writestr("word/document.xml", _part_xml("document", f"<w:body>{body}</w:body>"))
        archive.writestr("word/_rels/document.xml.rels", _rels(entries))
        for kind, content in (parts or {}).items():
            archive.writestr(f"word/{kind}.xml", content)
        for name, content in (media or {}).items():
            archive.writestr(f"word/{name}", content)
    return buffer.getvalue()


def _para(text: str, properties: str = "") -> str:
    return f'<w:p><w:pPr>{properties}</w:pPr><w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def _parse(body: str, parts: dict[str, bytes] | None = None) -> Canonical:
    return api.parse(_docx(body, parts), filename="sample.docx")


def _by_kind(canonical: Canonical, kind: Kind) -> list[Element]:
    return [element for element in iter_all_elements(canonical.document) if element.kind is kind]


def _numbering() -> bytes:
    levels = (
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>'
        '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/><w:lvlText w:val="%1.%2)"/></w:lvl>'
    )
    bullet = '<w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="-"/></w:lvl>'
    return _part_xml(
        "numbering",
        f'<w:abstractNum w:abstractNumId="1">{levels}</w:abstractNum>'
        f'<w:abstractNum w:abstractNumId="2">{bullet}</w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="1"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="2"/></w:num>',
    )


def _list_para(text: str, num_id: int, level: int = 0) -> str:
    return _para(text, f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num_id}"/></w:numPr>')


def test_req_eng_040_docx_engine_registered_without_extras() -> None:
    assert FormatCode.DOCX in REGISTRY.registered_formats()


def test_req_eng_040_canonical_has_flow_shape_and_valid_schema() -> None:
    core = (
        b'<cp:coreProperties xmlns:cp="c" xmlns:dc="d" xmlns:dcterms="t"><dc:title> T </dc:title>'
        b"<dc:creator>Writer</dc:creator><dcterms:created>2026-01-02T03:04:05Z</dcterms:created>"
        b"<dcterms:modified>2026-02-03T04:05:06Z</dcterms:modified></cp:coreProperties>"
    )
    source = io.BytesIO(
        _docx(_para("본문") + "<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc><w:p/></w:tc></w:tr></w:tbl>")
    )
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("docProps/core.xml", core)
    data = source.getvalue()
    canonical = api.parse(data, filename="a.docx")
    schema = json.loads(CANONICAL_SCHEMA_PATH.read_text("utf-8"))
    jsonschema.Draft202012Validator(schema).validate(to_dict(canonical))
    assert canonical.pages == ()
    assert canonical.id_stability is IdStability.SOURCE
    assert canonical.metadata.format is FormatCode.DOCX
    assert canonical.metadata.sha256 == hashlib.sha256(data).hexdigest()
    assert (canonical.metadata.title, canonical.metadata.author) == ("T", "Writer")
    assert (canonical.metadata.created, canonical.metadata.modified) == ("2026-01-02T03:04:05Z", "2026-02-03T04:05:06Z")
    assert canonical.engine_log.engines[0].name == "docengine-docx"
    assert from_json(api.to_json(canonical)) == canonical
    assert invariant_problems(canonical) == []


def test_req_eng_040_same_bytes_give_same_canonical_with_position_addresses() -> None:
    data = _docx(
        _para("a")
        + "<w:p/>"
        + "<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc>"
        + _para("b")
        + "</w:tc></w:tr></w:tbl>"
    )
    first, second = api.parse(data, filename="a.docx"), api.parse(data, filename="a.docx")
    assert first == second
    assert [element.id for element in iter_all_elements(first.document)] == [
        "b0",
        "b2/tbl0",
        "b2/tbl0/r0c0",
        "b2/tbl0/r0c0/p0",
    ]


def test_req_eng_040_reads_wrapped_text_and_skips_removed_text() -> None:
    body = (
        "<w:p><w:ins><w:r><w:t>INS</w:t></w:r></w:ins><w:del><w:r><w:delText>DEL</w:delText></w:r></w:del>"
        '<w:hyperlink r:id="x"><w:r><w:t>LINK</w:t></w:r></w:hyperlink><w:smartTag><w:r><w:t>TAG</w:t></w:r></w:smartTag>'
        "<w:sdt><w:sdtPr><w:alias w:val='hide'/></w:sdtPr><w:sdtContent><w:r><w:t>SDT</w:t></w:r></w:sdtContent></w:sdt>"
        "<w:fldSimple w:instr='X'><w:r><w:t>FLD</w:t></w:r></w:fldSimple>"
        "<w:r><w:instrText>INSTR</w:instrText></w:r><w:r><w:t>A</w:t><w:br/><w:t>B</w:t><w:tab/><w:t>C</w:t></w:r>"
        "<w:r><mc:AlternateContent><mc:Choice><w:t>CHOICE</w:t></mc:Choice><mc:Fallback><w:t>FALLBACK</w:t></mc:Fallback>"
        "</mc:AlternateContent></w:r></w:p>"
    )
    assert _parse(body).document.body[0].text == "INSLINKTAGSDTFLDA\nB\tCCHOICE"


def test_req_eng_040_strict_namespace_reads_the_same() -> None:
    strict = 'xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main"'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr(
            "_rels/.rels",
            _rels(
                [("http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument", "word/document.xml", "")]
            ),
        )
        archive.writestr(
            "word/document.xml",
            f"<w:document {strict}><w:body><w:p><w:r><w:t>S</w:t></w:r></w:p></w:body></w:document>",
        )
    assert api.parse(buffer.getvalue(), filename="s.docx").document.body[0].text == "S"


def test_req_eng_040_run_format_inherits_through_defaults_styles_and_direct() -> None:
    styles = _part_xml(
        "styles",
        '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Base"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:styleId="P"><w:rPr><w:b/><w:i/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Q"><w:basedOn w:val="P"/><w:rPr><w:color w:val="FF0000"/></w:rPr></w:style>'
        '<w:style w:type="character" w:styleId="C"><w:rPr><w:u w:val="single"/></w:rPr></w:style>',
    )
    body = (
        '<w:p><w:pPr><w:pStyle w:val="Q"/></w:pPr><w:r><w:t>AA</w:t></w:r>'
        '<w:r><w:rPr><w:rStyle w:val="C"/><w:b w:val="0"/><w:strike/><w:vertAlign w:val="superscript"/></w:rPr><w:t>BB</w:t></w:r></w:p>'
    )
    first, second = _parse(body, {"styles": styles}).document.body[0].runs
    assert (first.bold, first.italic, first.color, first.font_name, first.size) == (True, True, "#ff0000", "Base", 11.0)
    assert (second.bold, second.italic, second.underline, second.strike) == (False, True, True, True)
    assert (second.start, second.end, second.script) == (2, 4, "superscript")


def test_req_eng_040_fully_hidden_paragraph_keeps_text_and_is_marked() -> None:
    body = "<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>HID</w:t></w:r></w:p>" + _para("SHOWN")
    hidden, shown = _parse(body).document.body
    assert (hidden.text, hidden.hidden, shown.hidden) == ("HID", True, False)


def test_req_eng_040_heading_level_from_style_chain_outline_and_numbering() -> None:
    styles = _part_xml(
        "styles",
        '<w:style w:type="paragraph" w:styleId="H2"><w:name w:val="heading 2"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Sub"><w:name w:val="Custom"/><w:basedOn w:val="H2"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="T"><w:name w:val="Title"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="O"><w:pPr><w:outlineLvl w:val="2"/></w:pPr></w:style>',
    )
    number = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
    body = (
        _para("A", f'<w:pStyle w:val="Sub"/>{number}')
        + _para("B", '<w:pStyle w:val="T"/>')
        + _para("C", '<w:pStyle w:val="O"/>')
        + _para("D", '<w:outlineLvl w:val="4"/>')
    )
    a, b, c, d = _parse(body, {"styles": styles, "numbering": _numbering()}).document.body
    assert [element.kind for element in (a, b, c, d)] == [Kind.HEADING] * 4
    assert [element.heading.level for element in (a, b, c, d) if element.heading] == [2, 1, 3, 5]
    assert a.text == "A"
    assert a.numbering is not None
    assert (a.numbering.marker, a.numbering.scheme, a.numbering.depth) == ("1.", "decimal", 0)


def test_req_eng_040_list_items_nest_with_computed_markers() -> None:
    body = _list_para("one", 1) + _list_para("sub", 1, 1) + _list_para("two", 1) + _para("break") + _list_para("dot", 2)
    canonical = _parse(body, {"numbering": _numbering()})
    first_list, paragraph, second_list = canonical.document.body
    assert (first_list.kind, paragraph.kind, second_list.kind) == (Kind.LIST, Kind.PARAGRAPH, Kind.LIST)
    one, two = first_list.children
    assert (one.list_item.marker, two.list_item.marker) == ("1.", "2.")  # type: ignore[union-attr]
    nested = one.children[0]
    assert nested.kind is Kind.LIST
    sub = nested.children[0]
    assert sub.list_item is not None
    assert (sub.text, sub.list_item.marker, sub.list_item.depth) == ("sub", "1.a)", 1)
    assert second_list.children[0].list_item.marker_type is MarkerType.BULLET  # type: ignore[union-attr]
    assert invariant_problems(canonical) == []


def test_req_eng_040_table_merges_gaps_and_nested_parent_cell() -> None:
    cell = "<w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc>"
    inner = "<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr>" + cell.format("IN") + "</w:tr></w:tbl><w:p/>"
    body = (
        "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>"
        '<w:tr><w:trPr><w:tblHeader/></w:trPr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr>' + _para("A") + "</w:tc>"
        '<w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr>' + _para("B") + "</w:tc></w:tr>"
        '<w:tr><w:trPr><w:gridBefore w:val="1"/></w:trPr><w:tc>'
        + inner
        + "</w:tc><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc></w:tr>"
        "</w:tbl>"
    )
    canonical = _parse(body)
    table = canonical.document.body[0]
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (2, 3)
    cells = {(c.cell.row, c.cell.col): c for c in table.children if c.cell}
    assert (cells[(0, 0)].cell.col_span, cells[(0, 0)].cell.header) == (2, True)  # type: ignore[union-attr]
    assert cells[(0, 2)].cell.row_span == 2  # type: ignore[union-attr]
    assert not cells[(1, 0)].children
    outer_cell = cells[(1, 1)]
    nested = next(child for child in outer_cell.children if child.kind is Kind.TABLE)
    assert nested.parent_cell == outer_cell.id
    assert invariant_problems(canonical) == []


def test_req_eng_040_mismatched_merge_width_does_not_overlap() -> None:
    body = (
        "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>"
        '<w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/><w:vMerge w:val="restart"/></w:tcPr><w:p/></w:tc></w:tr>'
        "<w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p/></w:tc></w:tr></w:tbl>"
    )
    assert invariant_problems(_parse(body)) == []


def test_req_eng_040_notes_furniture_and_comments() -> None:
    footnotes = _part_xml(
        "footnotes",
        '<w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote><w:footnote w:id="2">'
        + _para("FN")
        + "</w:footnote>",
    )
    endnotes = _part_xml("endnotes", '<w:endnote w:id="3">' + _para("EN") + "</w:endnote>")
    comments = _part_xml(
        "comments",
        '<w:comment w:id="7">' + _para("USED") + '</w:comment><w:comment w:id="8">' + _para("ORPHAN") + "</w:comment>",
    )
    body = (
        '<w:p><w:r><w:t>AB</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r><w:r><w:t>CD</w:t></w:r>'
        '<w:r><w:endnoteReference w:id="3"/></w:r><w:r><w:footnoteReference w:id="99"/></w:r>'
        '<w:r><w:commentReference w:id="7"/></w:r></w:p>'
    )
    canonical = _parse(
        body,
        {
            "footnotes": footnotes, "endnotes": endnotes, "comments": comments,
            "header": _part_xml("hdr", _para("HEAD")), "footer": _part_xml("ftr", _para("FOOT")),
        },
    )  # fmt: skip
    document = canonical.document
    paragraph = document.body[0]
    assert [(ref.offset, ref.note) for ref in paragraph.note_refs] == [(2, "fn1"), (4, "en0")]
    assert [note.kind for note in document.notes] == [Kind.FOOTNOTE, Kind.ENDNOTE]
    assert document.notes[0].children[0].text == "FN"
    assert [(item.kind, item.id, item.children[0].text) for item in document.furniture] == [
        (Kind.HEADER, "hdr0", "HEAD"),
        (Kind.FOOTER, "ftr0", "FOOT"),
    ]
    assert [child.children[0].text for child in paragraph.children if child.kind is Kind.COMMENT] == ["USED"]
    assert [item.children[0].text for item in document.body[1:]] == ["ORPHAN"]
    assert invariant_problems(canonical) == []


def _picture(relationship: str, alt: str, attribute: str = "embed") -> str:
    return (
        f'<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" descr="{alt}"/><a:graphic><a:graphicData>'
        f'<a:blip r:{attribute}="{relationship}"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    )


def test_req_eng_040_picture_keeps_alt_and_bytes_follow_images_argument() -> None:
    image = b"\x89PNG not really"
    body = _picture("rId0", "duck&#10;&#10;Description automatically generated") + _picture("rId1", "far", "link")
    data = _docx(body, media={"media/i.png": image}, external="http://10.255.255.1/x.png")
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(data, filename="p.docx", images=images)
    pictures = _by_kind(canonical, Kind.PICTURE)
    assert [picture.text for picture in pictures] == ["duck", "far"]
    assert images == {hashlib.sha256(image).hexdigest(): (image, "image/png")}


def test_req_eng_040_text_boxes_keep_blocks_and_vml_shape_is_read() -> None:
    box = "<w:txbxContent>" + _para("BOX") + "</w:txbxContent>"
    body = (
        f"<w:p><w:r><w:t>T</w:t></w:r><w:r><w:drawing><a:g>{box}</a:g></w:drawing></w:r></w:p>"
        f'<w:p><w:r><w:pict><v:shape alt="vml"><v:imagedata r:id="none"/><v:textbox>{box}</v:textbox></v:shape></w:pict></w:r></w:p>'
    )
    canonical = _parse(body)
    boxes = _by_kind(canonical, Kind.TEXT_BOX)
    assert [box_element.id for box_element in boxes] == ["b0/txbx0", "b1/txbx0"]
    assert [box_element.children[0].text for box_element in boxes] == ["BOX", "BOX"]
    assert [picture.text for picture in _by_kind(canonical, Kind.PICTURE)] == ["vml"]


def test_req_eng_040_formula_becomes_latex() -> None:
    math = "<m:oMath><m:r><m:t>x+1</m:t></m:r></m:oMath>"
    body = f"<w:p>{math}</w:p><w:p><w:r><w:t>Text</w:t></w:r>{math}</w:p>"
    canonical = _parse(body)
    alone, inline = canonical.document.body
    assert (alone.kind, alone.id, alone.text, alone.latex) == (Kind.FORMULA, "b0", "x+1", "x+1")
    assert inline.text == "Text"
    assert (inline.children[0].kind, inline.children[0].latex) == (Kind.FORMULA, "x+1")
    assert WarningCode.UNSUPPORTED_CONTROL not in [w.code for w in canonical.warnings]


def test_req_eng_040_empty_formula_warns_and_keeps_empty_latex() -> None:
    canonical = _parse("<w:p><m:oMath></m:oMath></w:p>")
    assert [(w.code, w.source_address) for w in canonical.warnings if w.code is WarningCode.UNSUPPORTED_CONTROL] == [
        (WarningCode.UNSUPPORTED_CONTROL, "b0")
    ]


@pytest.mark.parametrize(
    ("inner", "expected"),
    [
        ("<m:f><m:num><m:r><m:t>a</m:t></m:r></m:num><m:den><m:r><m:t>b</m:t></m:r></m:den></m:f>", r"\frac{a}{b}"),
        ("<m:sSup><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup>", "x^{2}"),
        ("<m:sSub><m:e><m:r><m:t>x</m:t></m:r></m:e><m:sub><m:r><m:t>i</m:t></m:r></m:sub></m:sSub>", "x_{i}"),
        ("<m:rad><m:deg/><m:e><m:r><m:t>x</m:t></m:r></m:e></m:rad>", r"\sqrt{x}"),
        (
            '<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub><m:r><m:t>i</m:t></m:r></m:sub><m:sup/><m:e><m:r><m:t>a</m:t></m:r></m:e></m:nary>',
            r"\sum_{i}{a}",
        ),
        ("<m:d><m:e><m:r><m:t>x</m:t></m:r></m:e></m:d>", r"\left( x \right)"),
        (
            "<m:m><m:mr><m:e><m:r><m:t>a</m:t></m:r></m:e><m:e><m:r><m:t>b</m:t></m:r></m:e></m:mr></m:m>",
            r"\begin{matrix} a & b \end{matrix}",
        ),
        ("<m:r><m:t>α≤π</m:t></m:r>", r"\alpha \leq \pi"),
        ("<m:r><m:rPr><m:nor/></m:rPr><m:t>글자</m:t></m:r>", r"\text{글자}"),
    ],
)
def test_req_eng_040_omml_structures_become_latex(inner: str, expected: str) -> None:
    canonical = _parse(f"<w:p><m:oMath>{inner}</m:oMath></w:p>")
    assert canonical.document.body[0].latex == expected


@pytest.mark.parametrize(
    "document_xml",
    [
        pytest.param(b'<!DOCTYPE w:document [<!ENTITY a "x">]><w:document/>', id="dtd"),
        pytest.param(f'<w:document xmlns:w="{W_NS}"><w:body><w:p>'.encode(), id="broken-xml"),
        pytest.param(f'<w:document xmlns:w="{W_NS}"/>'.encode(), id="no-body"),
    ],
)
def test_req_eng_040_bad_document_part_is_corrupt(document_xml: bytes) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", _rels([(f"{RELATIONSHIP_BASE}/officeDocument", "word/document.xml", "")]))
        archive.writestr("word/document.xml", document_xml)
    with pytest.raises(ParseError) as caught:
        api.parse(buffer.getvalue(), filename="bad.docx")
    assert caught.value.code is ErrorCode.CORRUPT


def test_req_eng_040_non_integer_structural_value_is_corrupt() -> None:
    body = '<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="two"/></w:tcPr><w:p/></w:tc></w:tr></w:tbl>'
    with pytest.raises(ParseError) as caught:
        _parse(body)
    assert caught.value.code is ErrorCode.CORRUPT


def test_req_eng_040_huge_grid_span_hits_limit_before_allocation() -> None:
    body = '<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="999999999"/></w:tcPr><w:p/></w:tc></w:tr><w:tr/></w:tbl>'
    with pytest.raises(ParseError) as caught:
        _parse(body)
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


@pytest.mark.parametrize("levels", [31, 300])
def test_req_eng_040_nesting_ends_in_result_or_limit_not_crash(levels: int) -> None:
    body = "<w:tbl><w:tr><w:tc>" * levels + "<w:p/>" + "</w:tc></w:tr></w:tbl>" * levels
    if levels == 31:
        assert _parse(body).document.body[0].kind is Kind.TABLE
        return
    with pytest.raises(ParseError) as caught:
        _parse(body)
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_040_record_limit_ends_with_limit_exceeded() -> None:
    limits = Limits(DEFAULT_LIMITS[FormatCode.DOCX].max_expanded_bytes, 50, 1, 60.0)
    with pytest.raises(ParseError) as caught:
        api.parse(_docx(_para("x") * 100), filename="many.docx", options=EngineOptions(limits=limits))
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_040_expanded_size_limit_ends_with_limit_exceeded() -> None:
    limits = Limits(1000, 1000, 1, 60.0)
    filler = " " * 5000
    with pytest.raises(ParseError) as caught:
        api.parse(_docx(filler + _para("x")), filename="big.docx", options=EngineOptions(limits=limits))
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED
