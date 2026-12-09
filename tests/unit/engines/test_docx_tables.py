import io
import zipfile

import pytest
from docx_table_fixture import FLOATING, SECTION, W_NS, document_part, table, table_docx, table_row

from docengine.engines.render.docx_tables import match_word_table_layout


def test_floating_table_header_row_is_not_repeated() -> None:
    # Word는 떠 있는 표의 머리글 행을 반복하지 않았다(govuk Customs 정답 PDF 26~35쪽).
    floating = table([table_row("head", header=True), table_row("body")], FLOATING)
    inline = table([table_row("head", header=True), table_row("body")])
    document = document_part(match_word_table_layout(table_docx(floating + "<w:p/>" + inline)))
    floating_part, _, inline_part = document.partition("<w:p/>")
    assert "tblHeader" not in floating_part
    assert inline_part.count("<w:tblHeader/>") == 1


def test_nested_table_in_floating_table_keeps_its_header_row() -> None:
    nested = table([table_row("nested head", header=True), table_row("nested body")])
    cell = f'<w:tc><w:tcPr><w:tcW w:w="9000" w:type="dxa"/></w:tcPr>{nested}<w:p/></w:tc>'
    floating = table([table_row("head", header=True), f"<w:tr>{cell}</w:tr>"], FLOATING)
    document = document_part(match_word_table_layout(table_docx(floating)))
    assert document.count("<w:tblHeader/>") == 1
    assert document.index("<w:tblHeader/>") < document.index("nested head") < document.index("nested body")
    assert document.index("<w:tblHeader/>") > document.index("<w:tbl>", document.index("<w:tbl>") + 1)


def test_three_d_cell_borders_count_once_without_cell_spacing() -> None:
    # Word는 칸 간격이 없는 표의 outset 테두리를 한 줄 굵기로 셌다(govuk Non_Preferential 정답의 행 간격).
    package = match_word_table_layout(table_docx(table([table_row("a", "outset"), table_row("b", "inset")])))
    document = document_part(package)
    assert 'w:val="outset"' not in document
    assert 'w:val="inset"' not in document
    assert document.count('w:val="single"') == 8


def test_table_style_without_cell_spacing_still_counts_borders_once() -> None:
    styles = '<w:style w:type="table" w:styleId="Plain"><w:tblPr/></w:style>'
    source = table_docx(table([table_row("a", "outset")], '<w:tblStyle w:val="Plain"/>'), styles)
    assert 'w:val="outset"' not in document_part(match_word_table_layout(source))


@pytest.mark.parametrize(
    ("properties", "styles"),
    [
        ('<w:tblCellSpacing w:w="0" w:type="dxa"/>', ""),
        (
            '<w:tblStyle w:val="Web"/>',
            (
                '<w:style w:type="paragraph" w:styleId="Body"/>'
                '<w:style w:type="table" w:styleId="Base"><w:tblPr><w:tblCellSpacing w:w="20" w:type="dxa"/></w:tblPr></w:style>'
                '<w:style w:type="table" w:styleId="Web"><w:basedOn w:val="Base"/></w:style>'
            ),
        ),
        (
            "",
            '<w:style w:type="table" w:default="1" w:styleId="Grid"><w:tblPr><w:tblCellSpacing w:w="20" w:type="dxa"/></w:tblPr></w:style>',
        ),
    ],
    ids=["direct", "inherited-style", "default-style"],
)
def test_three_d_borders_stay_in_tables_with_cell_spacing(properties: str, styles: str) -> None:
    # 칸 간격(값 0 포함)을 적은 poi bug59058 표는 Word 행 간격이 LibreOffice outset 행 간격과 같았다.
    source = table_docx(table([table_row("a", "outset"), table_row("b", "outset")], properties), styles)
    assert match_word_table_layout(source) is source


def test_row_level_cell_spacing_keeps_three_d_borders() -> None:
    spacing = '<w:trPr><w:tblCellSpacing w:w="0" w:type="dxa"/></w:trPr>'
    row = table_row("a", "outset").replace("<w:tr>", f"<w:tr>{spacing}")
    source = table_docx(table([row]))
    assert match_word_table_layout(source) is source


def test_paragraph_three_d_border_is_left_alone() -> None:
    paragraph = '<w:p><w:pPr><w:pBdr><w:top w:val="outset" w:sz="6" w:space="1" w:color="auto"/></w:pBdr></w:pPr></w:p>'
    source = table_docx(paragraph)
    assert match_word_table_layout(source) is source


def test_rewrite_changes_only_the_fixed_tags() -> None:
    body = table([table_row("a", "outset", header=True)], FLOATING)
    document = (
        f'<w:document {W_NS} xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" mc:Ignorable="w14">'
        f"<w:body>{body}{SECTION}</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/media/a.bin", b"\x00\x01")
    expected = document.replace("<w:tblHeader/>", "").replace('w:val="outset"', 'w:val="single"')
    rewritten = match_word_table_layout(buffer.getvalue())
    assert document_part(rewritten) == expected
    with zipfile.ZipFile(io.BytesIO(rewritten)) as archive:
        assert archive.read("word/media/a.bin") == b"\x00\x01"


def test_header_row_written_with_end_tag_is_removed() -> None:
    row = table_row("a", header=True).replace("<w:tblHeader/>", '<w:tblHeader w:val="1"></w:tblHeader>')
    document = document_part(match_word_table_layout(table_docx(table([row, table_row("b")], FLOATING))))
    assert "tblHeader" not in document
    assert "<w:trPr></w:trPr>" in document


@pytest.mark.parametrize("source", [b"x", b"PK\x03\x04broken"], ids=["not-zip", "broken-zip"])
def test_unreadable_package_is_returned_unchanged(source: bytes) -> None:
    assert match_word_table_layout(source) is source


def test_part_with_doctype_is_returned_unchanged() -> None:
    body = table([table_row("a", "outset")])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", f"<!DOCTYPE x><w:document {W_NS}><w:body>{body}</w:body></w:document>")
    source = buffer.getvalue()
    assert match_word_table_layout(source) is source
