"""뷰어 시험용 패키지를 만든다: 평문(plain), 암호화(enc), 쪽 파일 하나를 바꾼 것(bad), 흐름 보기(flow, grid). 말뭉치 문서는 저장소에 넣지 않는다.

사용: uv run python tests/make_fixture.py <출력 폴더>. 표준 출력에 시험이 쓸 값(JSON)을 낸다.
"""

import dataclasses
import gzip
import hashlib
import io
import json
import os
import sys
import zipfile
from pathlib import Path

from PIL import Image as PilImage

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import convert
from docengine.model import Anchor, Element, FontClass, GlyphRun, Kind, Method, Page
from docengine.package import build_package, encrypt_package, is_gzip_entry

DOCUMENT = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
KEY = bytes(range(32))
#: 열 폭을 정한 시트 하나짜리 xlsx. 흐름 보기 표가 칸마다 style 속성(열 폭)을 단다.
XLSX_PARTS = {
    "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>",
    "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>",
    "xl/workbook.xml": '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="표" sheetId="1" r:id="rId1"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
    'Target="worksheets/sheet1.xml"/></Relationships>',
    "xl/worksheets/sheet1.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<cols><col min="1" max="1" width="30" customWidth="1"/></cols><sheetData><row r="1" ht="30" customHeight="1">'
    '<c r="A1" t="inlineStr"><is><t>격자 칸 글</t></is></c></row></sheetData></worksheet>',
}


def sample_png(width: int = 120, height: int = 80) -> bytes:
    buf = io.BytesIO()
    PilImage.new("RGB", (width, height), (36, 98, 174)).save(buf, format="PNG")
    return buf.getvalue()


def sample_hwpx(png: bytes) -> bytes:
    section = (
        '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
        'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
        'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core">'
        "<hp:p><hp:run><hp:t>흐름 그림 본문</hp:t></hp:run></hp:p>"
        '<hp:p><hp:run><hp:pic id="1"><hc:img binaryItemIDRef="img1"/></hp:pic></hp:run></hp:p>'
        "</hs:sec>"
    )
    hpf = (
        '<opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>'
        '<opf:item id="img1" href="BinData/image1.png" media-type="image/png" isEmbeded="1"/>'
        "</opf:manifest></opf:package>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("version.xml", "<hv:HCFVersion xmlns:hv='http://www.hancom.co.kr/hwpml/2011/version'/>")
        archive.writestr("Contents/content.hpf", hpf)
        archive.writestr("Contents/header.xml", "<hh:head xmlns:hh='http://www.hancom.co.kr/hwpml/2011/head'/>")
        archive.writestr("Contents/section0.xml", section)
        archive.writestr("BinData/image1.png", png)
    return buf.getvalue()


def sample_dual_xlsx() -> bytes:
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>",
        "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/workbook.xml": '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        '<sheet name="첫시트" sheetId="1" r:id="rId1"/>'
        '<sheet name="둘째시트" sheetId="2" r:id="rId2"/>'
        '<sheet name="셋째시트" sheetId="3" r:id="rId3"/>'
        "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>'
        "</Relationships>",
        "xl/worksheets/sheet1.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>항목</t></is></c><c r="B1" t="inlineStr"><is><t>값</t></is></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>첫 시트</t></is></c><c r="B2"><v>42</v></c></row>'
        "</sheetData></worksheet>",
        "xl/worksheets/sheet2.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>둘째 시트</t></is></c></row></sheetData></worksheet>',
        "xl/worksheets/sheet3.xml": '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>셋째 시트</t></is></c></row></sheetData></worksheet>',
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return buf.getvalue()


def synthetic_pages(count: int = 2) -> tuple[Page, ...]:
    return tuple(
        Page(
            page=number,
            width=595.0,
            height=842.0,
            items=(
                GlyphRun(
                    id=f"g{number}",
                    element=f"p{number}",
                    text=f"쪽{number}",
                    x=(40.0, 52.0),
                    baseline_y=60.0,
                    font_name="sans-serif",
                    font_class=FontClass.SANS_SERIF,
                    size=12.0,
                    bold=False,
                    italic=False,
                    width_ratio=1.0,
                    letter_spacing=0.0,
                    advances=(12.0, 12.0),
                    color="#111111",
                ),
            ),
        )
        for number in range(1, count + 1)
    )


def _raw_flow_package(html: bytes, css: bytes) -> list[tuple[str, bytes]]:
    head = json.dumps({"mode": "vector", "package_version": "1.0", "page_sizes": []}).encode("utf-8")
    search = b'{"pages":[]}'
    entries = [("head.json", head), ("flow.html", html), ("flow.css", css), ("search.json", search)]
    digests = {name: hashlib.sha256(content).hexdigest() for name, content in entries}
    complete = json.dumps({"page_count": 0, "page_sizes": [], "toc": [], "files": digests, "flow_images": []}).encode(
        "utf-8"
    )
    return [*entries, ("complete.json", complete)]


def hostile_flow_package() -> list[tuple[str, bytes]]:
    html = (
        b'<!DOCTYPE html><html><head><meta charset="utf-8"><link rel="stylesheet" href="flow.css"></head><body>'
        b'<script>window.parent.document.title="pwned-script";document.body.dataset.ran="1";</script>'
        b'<script src="/evil.js"></script>'
        b'<img id="badimg" src="data:image/png;base64,invalid" onerror="window.parent.document.title=\'pwned-onerror\'">'
        b'<a id="jslink" href="javascript:window.parent.document.title=\'pwned-js\'">js</a>'
        b'<a id="toplink" target="_top" href="/app/index.html?escaped=1">top</a>'
        b'<a id="popuplink" target="_blank" href="/beacon?popup">popup</a>'
        b'<button id="openbtn" type="button">open</button>'
        b'<form id="evilform" action="/beacon" method="get">'
        b'<input type="hidden" name="src" value="form">'
        b'<button id="formbtn" type="submit">submit</button>'
        b"</form>"
        b"</body></html>"
    )
    return _raw_flow_package(html, b"a,button{display:inline-block;padding:8px;margin:4px}")


def hostile_meta_refresh_package() -> list[tuple[str, bytes]]:
    html = (
        b'<!DOCTYPE html><html><head><meta charset="utf-8">'
        b'<meta http-equiv="refresh" content="0;url=/beacon?meta-refresh">'
        b'<link rel="stylesheet" href="flow.css"></head><body><p>meta</p></body></html>'
    )
    return _raw_flow_package(html, b"body{padding:8px}")


def gzip_encrypt(files: list[tuple[str, bytes]], key: bytes) -> list[tuple[str, bytes]]:
    compressed = [
        (name, gzip.compress(data, compresslevel=6, mtime=0) if is_gzip_entry(name, "gzip") else data)
        for name, data in files
    ]
    return encrypt_package(compressed, key)


def write(folder: Path, files: list[tuple[str, bytes]]) -> None:
    for name, data in files:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main() -> int:
    out = Path(sys.argv[1])
    corpus = os.environ.get("REA_HWP_CORPUS")
    if not corpus:
        raise SystemExit("REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다")
    conversion = convert((Path(corpus) / DOCUMENT).read_bytes())
    files = build_package(conversion.canonical, conversion.images)
    write(out / "plain", files)
    write(out / "enc", encrypt_package(files, KEY))
    write(out / "bad", [(n, d.replace(b"#ffffff", b"#fffffe", 1) if n == "pages/0001.svg" else d) for n, d in files])
    flow = run("# 흐름 제목\n\n흐름 본문 글\n".encode(), "a.md", EngineOptions()).result()
    write(out / "flow", build_package(flow, {}))
    workbook = io.BytesIO()
    with zipfile.ZipFile(workbook, "w") as archive:
        for name, text in XLSX_PARTS.items():
            archive.writestr(name, text)
    # 조판 백엔드가 있는 기계에서도 쪽 없는 흐름 보기가 되게 쪽 모델을 뺀다.
    grid = dataclasses.replace(run(workbook.getvalue(), "a.xlsx", EngineOptions()).result(), pages=None)
    write(out / "grid", build_package(grid, {}))
    hwpx_images: dict[str, tuple[bytes, str]] = {}
    hwpx_stream = run(sample_hwpx(sample_png(120, 80)), "pic.hwpx", EngineOptions())
    hwpx_canonical = hwpx_stream.result()
    hwpx_images.update(hwpx_stream.images)
    hwpx_files = build_package(hwpx_canonical, hwpx_images, package_encoding="gzip")
    write(out / "flowpic", gzip_encrypt(hwpx_files, KEY))
    dual_parsed = run(sample_dual_xlsx(), "dual.xlsx", EngineOptions()).result()
    dual_anchored = (
        Element(
            id="dual-p1",
            kind=Kind.PARAGRAPH,
            source_address="p1",
            method=Method.SOURCE_STRUCTURE,
            text="첫쪽검색어",
            anchors=(Anchor(page=1, boxes=((40.0, 48.0, 140.0, 64.0),)),),
        ),
        Element(
            id="dual-p2",
            kind=Kind.PARAGRAPH,
            source_address="p2",
            method=Method.SOURCE_STRUCTURE,
            text="둘째쪽검색어",
            anchors=(Anchor(page=2, boxes=((40.0, 48.0, 150.0, 64.0),)),),
        ),
    )
    dual = dataclasses.replace(
        dual_parsed,
        document=dataclasses.replace(dual_parsed.document, body=(*dual_parsed.document.body, *dual_anchored)),
        pages=synthetic_pages(2),
    )
    write(out / "dual", build_package(dual, {}))
    write(out / "hostile", hostile_flow_package())
    write(out / "hostile-meta", hostile_meta_refresh_package())
    spans = json.loads(dict(files)["text/0001.json"])["spans"]
    target = next(s for s in spans if len(s["text"].strip()) >= 4)
    page_count = len(conversion.canonical.pages or ())
    print(
        json.dumps(
            {
                "eid": target["eid"],
                "off": target["off"],
                "term": target["text"].strip()[:4],
                "key": KEY.hex(),
                "pages": page_count,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
