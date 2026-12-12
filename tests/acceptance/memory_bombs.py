"""작은 파일 하나로 변환 메모리를 2GiB 넘게 쓰게 하던 입력을 만든다(docs/mission/table-guard.md, review-fixes.md).

`python memory_bombs.py <모양> <출력 경로>`로 파일을 쓴다. 저장소에는 큰 파일을 넣지 않고 시험이 그때그때 만든다.
"""

import io
import resource
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ODF_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"'
)
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"


#: 바깥 주소 공간 한도(KiB). 작업 지시의 ulimit -v 6000000과 같다.
OUTER_ADDRESS_SPACE_KIB = 6_000_000


def limit_outer_address_space() -> None:
    """상한이 깨져도 폭탄이 기계를 멈추지 않게, 띄운 프로세스와 그 자식의 주소 공간을 바깥에서 묶는다."""
    resource.setrlimit(resource.RLIMIT_AS, (OUTER_ADDRESS_SPACE_KIB * 1024,) * 2)


def _zip(parts: list[tuple[str, str | bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in parts:
            compression = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            archive.writestr(name, content, compression)
    return buffer.getvalue()


def _rels(entries: list[tuple[str, str, str]]) -> str:
    body = "".join(
        f'<Relationship Id="{rid}" Type="{OFFICE_RELS}/{kind}" Target="{target}"/>' for rid, kind, target in entries
    )
    return f'<Relationships xmlns="{PACKAGE_RELS}">{body}</Relationships>'


def _content_types(overrides: list[tuple[str, str]]) -> str:
    body = "".join(f'<Override PartName="{part}" ContentType="{kind}"/>' for part, kind in overrides)
    return (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{body}</Types>'
    )


def docx_grid_after() -> bytes:
    """칸 없는 행 1,200개가 행마다 gridAfter=1000을 적어 채움 칸 120만 개를 만든다."""
    rows = '<w:tr><w:trPr><w:gridAfter w:val="1000"/></w:trPr></w:tr>' * 1200
    document = f'<w:document xmlns:w="{W_NS}"><w:body><w:tbl><w:tblGrid><w:gridCol/></w:tblGrid>{rows}</w:tbl></w:body></w:document>'
    main = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    return _zip([
        ("[Content_Types].xml", _content_types([("/word/document.xml", main)])),
        ("_rels/.rels", _rels([("rId1", "officeDocument", "word/document.xml")])),
        ("word/document.xml", document),
    ])  # fmt: skip


def docx_long_element_name(name_mib: int) -> bytes:
    """document.xml이 이름이 name_mib MiB인 요소 하나를 둔다. 압축비 상한이 아닌 expat OOM·메모리 상한을 시험하려고 본문은 비압축(ZIP_STORED)으로 둔다."""
    main = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("[Content_Types].xml", _content_types([("/word/document.xml", main)]))
        archive.writestr("_rels/.rels", _rels([("rId1", "officeDocument", "word/document.xml")]))
        document_info = zipfile.ZipInfo("word/document.xml")
        document_info.compress_type = zipfile.ZIP_STORED
        with archive.open(document_info, "w") as member:
            member.write(f'<w:document xmlns:w="{W_NS}"><w:body><w:p><a'.encode())
            block = b"a" * (1 << 20)
            for _ in range(name_mib):
                member.write(block)
            member.write(b"/></w:p></w:body></w:document>")
    return buffer.getvalue()


def odt_covered_cells() -> bytes:
    """600행이 행마다 covered 칸 1,000개를 반복 표기로 적는다."""
    rows = '<table:table-row><table:covered-table-cell table:number-columns-repeated="1000"/></table:table-row>' * 600
    content = (
        f"<office:document-content {ODF_NS}><office:body><office:text>"
        f'<table:table table:name="t"><table:table-column table:number-columns-repeated="1000"/>{rows}</table:table>'
        "</office:text></office:body></office:document-content>"
    )
    return _zip([("mimetype", "application/vnd.oasis.opendocument.text"), ("content.xml", content)])


def pptx_grid_columns() -> bytes:
    """표 하나가 gridCol 1,000개와 칸 없는 행 900개를 적는다."""
    grid = '<a:gridCol w="1"/>' * 1000
    rows = '<a:tr h="1"/>' * 900
    frame = (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="4" name="t"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="0" y="0"/></p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f"<a:tbl><a:tblGrid>{grid}</a:tblGrid>{rows}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )
    slide = f'<p:sld xmlns:p="{P_NS}" xmlns:a="{A_NS}"><p:cSld><p:spTree>{frame}</p:spTree></p:cSld></p:sld>'
    presentation = (
        f'<p:presentation xmlns:p="{P_NS}" xmlns:r="{OFFICE_RELS}"><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst>'
        '<p:sldSz cx="9144000" cy="6858000"/></p:presentation>'
    )
    main = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
    slide_type = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
    return _zip([
        ("[Content_Types].xml", _content_types([("/ppt/presentation.xml", main), ("/ppt/slides/slide1.xml", slide_type)])),
        ("_rels/.rels", _rels([("rId1", "officeDocument", "ppt/presentation.xml")])),
        ("ppt/presentation.xml", presentation),
        ("ppt/_rels/presentation.xml.rels", _rels([("rId1", "slide", "slides/slide1.xml")])),
        ("ppt/slides/slide1.xml", slide),
    ])  # fmt: skip


def ods_frame_table() -> bytes:
    """이름 1,000자 시트의 도형(draw:frame) 안 표가 500행 × covered 칸 680개다."""
    rows = '<table:table-row><table:covered-table-cell table:number-columns-repeated="680"/></table:table-row>' * 500
    content = (
        f"<office:document-content {ODF_NS}><office:body><office:spreadsheet>"
        f'<table:table table:name="{"n" * 1000}"><table:shapes>'
        f'<draw:frame svg:width="1cm" svg:height="1cm"><table:table table:name="inner">{rows}</table:table></draw:frame>'
        "</table:shapes><table:table-row><table:table-cell/></table:table-row></table:table>"
        "</office:spreadsheet></office:body></office:document-content>"
    )
    return _zip([("mimetype", "application/vnd.oasis.opendocument.spreadsheet"), ("content.xml", content)])


def xlsx_long_number_format() -> bytes:
    """숫자 칸 10만 개가 3,000자 숫자 서식 하나를 쓴다."""
    styles = (
        f'<styleSheet xmlns="{S_NS}"><numFmts count="1"><numFmt numFmtId="164" formatCode="{"0" * 3000}"/></numFmts>'
        '<fonts count="1"><font/></fonts><fills count="1"><fill/></fills><borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs></styleSheet>'
    )
    rows = "".join(
        f'<row r="{row}">'
        + "".join(f'<c r="{column}{row}" s="1"><v>{row}</v></c>' for column in "ABCDEFGHIJ")
        + "</row>"
        for row in range(1, 10_001)
    )
    sheet = f'<worksheet xmlns="{S_NS}"><sheetData>{rows}</sheetData></worksheet>'
    workbook = f'<workbook xmlns="{S_NS}" xmlns:r="{OFFICE_RELS}"><sheets><sheet name="s" sheetId="1" r:id="rId1"/></sheets></workbook>'
    main = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    return _zip([
        ("[Content_Types].xml", _content_types([("/xl/workbook.xml", main)])),
        ("_rels/.rels", _rels([("rId1", "officeDocument", "xl/workbook.xml")])),
        ("xl/workbook.xml", workbook),
        ("xl/_rels/workbook.xml.rels", _rels([("rId1", "worksheet", "worksheets/sheet1.xml"), ("rId2", "styles", "styles.xml")])),
        ("xl/styles.xml", styles),
        ("xl/worksheets/sheet1.xml", sheet),
    ])  # fmt: skip


def md_one_column_rows() -> bytes:
    """한 열 표 100만 행이다."""
    return ("| a |\n|---|\n" + "| x |\n" * 1_000_000).encode()


def md_long_header_rows() -> bytes:
    """이모지 머리글 1,180자에 데이터 행 20만 개다. 청크가 행마다 머리글을 되풀이한다."""
    return ("| " + "\U0001f600" * 1180 + " |\n|---|\n" + "| x |\n" * 200_000).encode()


def html_filler_cells() -> bytes:
    """첫 행 colspan=1000에 빈 행 499개로 채움 칸 49.9만 개를 만들고, 이모지 문단 하나를 더한다."""
    rows = "<tr></tr>" * 499
    return (
        f'<html><body><p>\U0001f600</p><table><tr><td colspan="1000">a</td></tr>{rows}</table></body></html>'.encode()
    )


def hwpx_long_section_number() -> bytes:
    """구역 항목 이름의 4,300자리 수가 빈 문단 30만 개의 요소 id마다 복사된다. 압축비 상한이 아닌 메모리 상한을 시험하려고 구역 XML은 비압축(ZIP_STORED)으로 둔다."""
    section = f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">' + "<hp:p/>" * 300_000 + "</hs:sec>"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr("mimetype", "application/hwp+zip", zipfile.ZIP_STORED)
        archive.writestr("Contents/content.hpf", "<opf:package xmlns:opf='http://www.idpf.org/2007/opf/'/>")
        archive.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
        archive.writestr(f"Contents/section{'1' * 4300}.xml", section, zipfile.ZIP_STORED)
    return buffer.getvalue()


#: 모양 이름 → (파일 이름, 만드는 함수).
BOMBS: dict[str, tuple[str, Callable[[], bytes]]] = {
    "docx_grid_after": ("bomb.docx", docx_grid_after),
    "odt_covered_cells": ("bomb.odt", odt_covered_cells),
    "pptx_grid_columns": ("bomb.pptx", pptx_grid_columns),
    "ods_frame_table": ("bomb.ods", ods_frame_table),
    "xlsx_long_number_format": ("bomb.xlsx", xlsx_long_number_format),
    "md_one_column_rows": ("bomb.md", md_one_column_rows),
    "md_long_header_rows": ("bomb.md", md_long_header_rows),
    "html_filler_cells": ("bomb.html", html_filler_cells),
    "hwpx_long_section_number": ("bomb.hwpx", hwpx_long_section_number),
}


if __name__ == "__main__":
    filename, build = BOMBS[sys.argv[1]]
    Path(sys.argv[2]).write_bytes(build())
