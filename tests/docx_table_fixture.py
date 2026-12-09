"""표 배치 시험에 쓰는 최소 docx(본문 표, 떠 있는 표, 칸 테두리 종류)를 만든다."""

import io
import zipfile

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
FLOATING = (
    '<w:tblpPr w:leftFromText="180" w:rightFromText="180" w:vertAnchor="text" w:tblpY="1"/>'
    '<w:tblOverlap w:val="never"/>'
)
SECTION = (
    '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"'
    ' w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
)


def table_docx(body: str, styles: str = "") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="r1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        archive.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships xmlns="{PACKAGE_RELS}"><Relationship Id="s1" Type="{REL}/styles" Target="styles.xml"/></Relationships>',
        )
        archive.writestr("word/styles.xml", f"<w:styles {W_NS}>{styles}</w:styles>")
        archive.writestr("word/document.xml", f"<w:document {W_NS}><w:body>{body}{SECTION}</w:body></w:document>")
    return buffer.getvalue()


def table_row(text: str, border: str = "single", header: bool = False) -> str:
    row_properties = "<w:trPr><w:tblHeader/></w:trPr>" if header else ""
    sides = "".join(
        f'<w:{side} w:val="{border}" w:sz="6" w:space="0" w:color="000000"/>'
        for side in ("top", "left", "bottom", "right")
    )
    cell = f'<w:tcPr><w:tcW w:w="9000" w:type="dxa"/><w:tcBorders>{sides}</w:tcBorders></w:tcPr>'
    return f"<w:tr>{row_properties}<w:tc>{cell}<w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc></w:tr>"


def table(rows: list[str], properties: str = "") -> str:
    return (
        f'<w:tbl><w:tblPr>{properties}<w:tblW w:w="9000" w:type="dxa"/></w:tblPr>'
        f'<w:tblGrid><w:gridCol w:w="9000"/></w:tblGrid>{"".join(rows)}</w:tbl>'
    )


def document_part(package: bytes, name: str = "word/document.xml") -> str:
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        return archive.read(name).decode("utf-8")
