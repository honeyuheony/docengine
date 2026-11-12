"""합성 오피스 파일로 호출자·엔진 최대 RSS를 측정한다(limits.py의 max_records 근거).

쓰는 법: measure_office_rss.py pptx|odt|odp|ods <문단·칸 수>. 한 번에 한 크기만 측정하므로 크기마다 프로세스를 새로 띄운다.
"""

import io
import resource
import sys
import time
import zipfile

from docengine import api
from docengine.model.serialize import to_json

P_NS = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
DOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ODF_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"'
)
MIMETYPES = {"odt": "text", "odp": "presentation", "ods": "spreadsheet"}


def pptx(count: int) -> bytes:
    paragraphs = "".join(f"<a:p><a:r><a:t>글 {index}</a:t></a:r></a:p>" for index in range(count))
    slide = f'<p:sld {P_NS}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:cNvPr id="2" name="t"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:txBody>{paragraphs}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{RELS}"><Relationship Id="r1" Type="{DOC}/officeDocument" Target="ppt/presentation.xml"/></Relationships>',
        )
        archive.writestr(
            "ppt/presentation.xml",
            f'<p:presentation {P_NS}><p:sldIdLst><p:sldId id="256" r:id="r1"/></p:sldIdLst></p:presentation>',
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            f'<Relationships xmlns="{RELS}"><Relationship Id="r1" Type="{DOC}/slide" Target="slides/slide1.xml"/></Relationships>',
        )
        archive.writestr("ppt/slides/slide1.xml", slide)
    return buffer.getvalue()


def odf(fmt: str, count: int) -> bytes:
    if fmt == "odt":
        body = "<office:text>" + "".join(f"<text:p>글 {index}</text:p>" for index in range(count)) + "</office:text>"
    elif fmt == "odp":
        paragraphs = "".join(f"<text:p>글 {index}</text:p>" for index in range(count))
        body = f'<office:presentation><draw:page draw:name="s"><draw:frame><draw:text-box>{paragraphs}</draw:text-box></draw:frame></draw:page></office:presentation>'
    else:
        rows, cols = count // 5, 5
        row = "".join(
            f'<table:table-cell office:value-type="string"><text:p>글 {col}</text:p></table:table-cell>'
            for col in range(cols)
        )
        body = (
            '<office:spreadsheet><table:table table:name="s">'
            + f"<table:table-row>{row}</table:table-row>" * rows
            + "</table:table></office:spreadsheet>"
        )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", f"application/vnd.oasis.opendocument.{MIMETYPES[fmt]}", zipfile.ZIP_STORED)
        archive.writestr(
            "content.xml",
            f"<office:document-content {ODF_NS}><office:body>{body}</office:body></office:document-content>",
        )
    return buffer.getvalue()


def main() -> None:
    fmt, count = sys.argv[1], int(sys.argv[2])
    data = pptx(count) if fmt == "pptx" else odf(fmt, count)
    del_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    started = time.monotonic()
    canonical = api.parse(data, f"m.{fmt}")
    to_json(canonical)
    seconds = time.monotonic() - started
    caller = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    engine = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
    print(
        f"{fmt} {count}: 파일 {len(data) >> 10}KiB, 만들기 뒤 RSS {del_before}MiB, 호출자 최대 {caller}MiB, 엔진 최대 {engine}MiB, {seconds:.1f}초"
    )


if __name__ == "__main__":
    main()
