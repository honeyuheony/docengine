"""기본 뷰어 흐름 보기(flow.css·그림·gzip·암호화·쪽/흐름 전환·격리 보안) 브라우저 시험(계약 5절)."""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import http.server
import io
import json
import socketserver
import tarfile
import threading
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Self
from xml.sax.saxutils import escape

import numpy as np
import pytest
from PIL import Image as PilImage
from starlette.testclient import TestClient

from docengine import api
from docengine.engines import EngineOptions, run
from docengine.model import Anchor, Element, FontClass, GlyphRun, Kind, Method, Page
from docengine.package import build_package, encrypt_package, is_gzip_entry
from docengine.review import CSP, VIEWER_APP
from docengine.server import ServerConfig, create_app

pytestmark = [pytest.mark.browser]

KEY = bytes(range(32))
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HC = "http://www.hancom.co.kr/hwpml/2011/core"
OPF = "http://www.idpf.org/2007/opf/"
DOCX_NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
)
REL_BASE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
}


def _noisy_png(width: int = 120, height: int = 80, *, seed: int = 11) -> bytes:
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    buf = io.BytesIO()
    PilImage.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _sample_hwpx(png: bytes, *, caption: str = "흐름 그림 설명") -> bytes:
    section = (
        f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}" xmlns:hc="{HC}">'
        "<hp:p><hp:run><hp:t>흐름 보기 본문 문단</hp:t></hp:run></hp:p>"
        f'<hp:p><hp:run><hp:pic id="1"><hc:img binaryItemIDRef="img1"/>'
        f"<hp:caption><hp:subList><hp:p><hp:run><hp:t>{escape(caption)}</hp:t></hp:run></hp:p></hp:subList></hp:caption>"
        "</hp:pic></hp:run></hp:p>"
        "</hs:sec>"
    )
    hpf = (
        f'<opf:package xmlns:opf="{OPF}"><opf:manifest>'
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


def _sample_docx(png: bytes) -> bytes:
    rels = (
        f'<Relationships xmlns="{PKG_RELS}">'
        f'<Relationship Id="rId1" Type="{REL_BASE}/image" Target="media/image1.png"/>'
        "</Relationships>"
    )
    root_rels = (
        f'<Relationships xmlns="{PKG_RELS}">'
        f'<Relationship Id="rId1" Type="{REL_BASE}/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    document = (
        f"<w:document {DOCX_NS}><w:body>"
        "<w:p><w:r><w:t>LibreOffice 없는 DOCX 흐름 본문</w:t></w:r></w:p>"
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" name="Picture 1" descr="도표 그림"/>'
        '<a:graphic><a:graphicData><a:blip r:embed="rId1"/></a:graphicData></a:graphic>'
        "</wp:inline></w:drawing></w:r></w:p>"
        "</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", rels)
        archive.writestr("word/media/image1.png", png)
    return buf.getvalue()


def _sample_three_sheet_xlsx() -> bytes:
    content_types = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet3.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet4.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    root_rels = (
        f'<Relationships xmlns="{PKG_RELS}">'
        f'<Relationship Id="rId1" Type="{REL_BASE}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    wb_rels = (
        f'<Relationships xmlns="{PKG_RELS}">'
        f'<Relationship Id="rId1" Type="{REL_BASE}/worksheet" Target="worksheets/sheet1.xml"/>'
        f'<Relationship Id="rId2" Type="{REL_BASE}/worksheet" Target="worksheets/sheet2.xml"/>'
        f'<Relationship Id="rId3" Type="{REL_BASE}/worksheet" Target="worksheets/sheet3.xml"/>'
        f'<Relationship Id="rId4" Type="{REL_BASE}/worksheet" Target="worksheets/sheet4.xml"/>'
        f'<Relationship Id="rId5" Type="{REL_BASE}/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        '<sheet name="매출 현황" sheetId="1" r:id="rId1"/>'
        '<sheet name="상세 내역" sheetId="2" r:id="rId2"/>'
        '<sheet name="요약" sheetId="3" r:id="rId3"/>'
        '<sheet name="숨김시트" sheetId="4" state="hidden" r:id="rId4"/>'
        "</sheets>"
        '<definedNames><definedName name="_xlnm.Print_Area" localSheetId="0">\'매출 현황\'!$A$1:$B$2</definedName></definedNames>'
        "</workbook>"
    )
    styles = (
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="1"><font><sz val="11"/></font></fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFD9EDF7"/></patternFill></fill>'
        "</fills>"
        '<borders count="1"><border/></borders>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" applyFill="1"/>'
        "</cellXfs>"
        "</styleSheet>"
    )
    sheet1 = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/>'
        "</sheetView></sheetViews>"
        '<cols><col min="1" max="1" width="18" customWidth="1"/></cols>'
        "<sheetData>"
        '<row r="1"><c r="A1" t="inlineStr"><is><t>항목</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>금액</t></is></c></row>'
        '<row r="2"><c r="A2" s="1" t="inlineStr"><is><t>첫 시트 항목</t></is></c>'
        '<c r="B2"><v>12345</v></c></row>'
        "</sheetData></worksheet>"
    )
    sheet2 = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>둘째 시트 본문</t></is></c></row>'
        "</sheetData></worksheet>"
    )
    sheet3 = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>셋째 시트 요약</t></is></c></row>'
        "</sheetData></worksheet>"
    )
    sheet4 = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>보이면 안 됨</t></is></c></row>'
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        archive.writestr("xl/styles.xml", styles)
        archive.writestr("xl/worksheets/sheet1.xml", sheet1)
        archive.writestr("xl/worksheets/sheet2.xml", sheet2)
        archive.writestr("xl/worksheets/sheet3.xml", sheet3)
        archive.writestr("xl/worksheets/sheet4.xml", sheet4)
    return buf.getvalue()


def _sample_two_sheet_ods() -> bytes:
    content = (
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
        "<office:body><office:spreadsheet>"
        '<table:table table:name="첫시트" table:print-ranges="첫시트.A1:첫시트.B2">'
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>구분</text:p></table:table-cell>'
        '<table:table-cell office:value-type="string"><text:p>수량</text:p></table:table-cell>'
        "</table:table-row>"
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>ODS 첫째 시트</text:p></table:table-cell>'
        '<table:table-cell office:value-type="float" office:value="42"><text:p>42</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
        '<table:table table:name="둘째시트">'
        "<table:table-row>"
        '<table:table-cell office:value-type="string"><text:p>ODS 둘째 시트 내용</text:p></table:table-cell>'
        "</table:table-row>"
        "</table:table>"
        "</office:spreadsheet></office:body></office:document-content>"
    )
    manifest = (
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
        '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        "</manifest:manifest>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr("content.xml", content)
        archive.writestr("META-INF/manifest.xml", manifest)
    return buf.getvalue()


def _synthetic_pages(count: int = 2) -> tuple[Page, ...]:
    pages: list[Page] = []
    for number in range(1, count + 1):
        text = f"쪽{number}"
        run_item = GlyphRun(
            id=f"g{number}",
            element=f"p{number}",
            text=text,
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
        )
        pages.append(Page(page=number, width=595.0, height=842.0, items=(run_item,)))
    return tuple(pages)


def _pack_entries(
    files: list[tuple[str, bytes]], *, package_encoding: str = "identity", key: bytes | None = None
) -> dict[str, bytes]:
    packed: list[tuple[str, bytes]] = []
    for name, raw in files:
        payload = gzip.compress(raw, compresslevel=6, mtime=0) if is_gzip_entry(name, package_encoding) else raw
        packed.append((name, payload))
    if key is not None:
        packed = encrypt_package(packed, key)
    return dict(packed)


def _extract_raw_tar(tar_bytes: bytes) -> dict[str, bytes]:
    entries: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as archive:
        for member in archive.getmembers():
            stream = archive.extractfile(member)
            assert stream is not None
            entries[member.name] = stream.read()
    return entries


class _ViewerStaticServer:
    """viewer/dist/app과 메모리 패키지를 엄격한 CSP 헤더로 내주는 시험용 로컬 HTTP 서버."""

    def __init__(
        self,
        packages: dict[str, dict[str, bytes]],
        *,
        extra_routes: dict[str, tuple[bytes, str]] | None = None,
    ) -> None:
        self._packages = packages
        self.beacons: list[str] = []
        beacons = self.beacons
        routes = extra_routes or {}
        app_root = VIEWER_APP

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                path, _, query = self.path.partition("?")
                if path == "/beacon":
                    beacons.append(f"?{query}" if query else "")
                    self._send(200, b"<p>beacon</p>", "text/html; charset=utf-8")
                    return
                if path in routes:
                    body, ctype = routes[path]
                    self._send(200, body, ctype)
                    return
                if path.startswith("/app/"):
                    name = path.removeprefix("/app/")
                    target = app_root / name
                    if name in {"index.html", "app.js", "app.css"} and target.is_file():
                        body = target.read_bytes()
                        ctype = _CONTENT_TYPES.get(target.suffix, "application/octet-stream")
                        self._send(200, body, ctype)
                        return
                for prefix, files in packages.items():
                    if path.startswith(prefix):
                        rel = path.removeprefix(prefix)
                        if rel in files:
                            suffix = Path(rel).suffix.lower()
                            ctype = _CONTENT_TYPES.get(suffix, "application/octet-stream")
                            self._send(200, files[rel], ctype)
                            return
                self._send(404, b"not found", "text/plain")

            def _send(self, code: int, body: bytes, content_type: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                return None

        self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Handler)
        self.origin = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=10)


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    from playwright.sync_api import sync_playwright

    from docengine.bench.chromium import chromium_executable

    assert (VIEWER_APP / "index.html").is_file(), "viewer에서 npm ci && npm run build를 먼저 한다"
    with sync_playwright() as playwright:
        launched = playwright.chromium.launch(executable_path=str(chromium_executable()))
        yield launched
        launched.close()


def _open_viewer(
    browser: Any,
    origin: str,
    pkg_prefix: str,
    *,
    key_hex: str | None = None,
) -> tuple[Any, list[str], list[str]]:
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    requests: list[str] = []
    errors: list[str] = []
    page.on("request", lambda req: requests.append(req.url))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: errors.append(str(err)))
    query = f"package={pkg_prefix}" + ("&wait=1" if key_hex else "")
    page.goto(f"{origin}/app/index.html?{query}")
    if key_hex:
        page.evaluate("key => window.postMessage({ type: 'config', key }, '*')", key_hex)
    return page, requests, errors


def _iframe_element_center(page: Any, selector: str) -> tuple[float, float]:
    pos: dict[str, float] = page.evaluate(
        """sel => {
            const frame = document.querySelector('iframe.flow');
            const fr = frame.getBoundingClientRect();
            const el = frame.contentDocument.querySelector(sel);
            const r = el.getBoundingClientRect();
            return { x: fr.left + r.left + r.width / 2, y: fr.top + r.top + r.height / 2 };
        }""",
        selector,
    )
    return pos["x"], pos["y"]


@pytest.mark.parametrize(
    ("package_encoding", "encrypted", "image_format"),
    [
        ("identity", False, "original"),
        ("gzip", False, "original"),
        ("identity", True, "original"),
        ("gzip", True, "webp"),
    ],
)
def test_hwpx_flow_view_shows_images_and_applies_flow_css_under_strict_csp(
    browser: Any,
    package_encoding: str,
    encrypted: bool,
    image_format: str,
) -> None:
    png = _noisy_png(120, 80, seed=17)
    hwpx_bytes = _sample_hwpx(png)
    app = create_app(ServerConfig(max_active=1, max_waiting=4))
    with TestClient(app) as client:
        data: dict[str, str] = {
            "outputs": "package",
            "package_encoding": package_encoding,
            "image_format": image_format,
        }
        if encrypted:
            data["key"] = KEY.hex()
        response = client.post(
            "/v1/convert",
            files={"file": ("sample.hwpx", hwpx_bytes, "application/octet-stream")},
            data=data,
        )
        assert response.status_code == 200, response.text
        raw_pkg = _extract_raw_tar(response.content)

    with _ViewerStaticServer({"/pkg/": raw_pkg}) as server:
        page, requests, errors = _open_viewer(browser, server.origin, "/pkg/", key_hex=KEY.hex() if encrypted else None)
        try:
            page.wait_for_selector("body[data-ready=true], #status:not([hidden])", timeout=15_000)
            status = page.evaluate(
                "() => document.getElementById('status').hidden ? '' : document.getElementById('status').textContent"
            )
            assert status == "", f"예상치 못한 뷰어 오류: {status}"
            assert page.get_attribute("body", "data-flow-ready") == "true"
            info = page.evaluate(
                """() => {
                    const frame = document.querySelector('iframe.flow');
                    const doc = frame ? frame.contentDocument : null;
                    if (!doc) return { sandbox: frame?.getAttribute('sandbox') ?? null, docPresent: false };
                    const bodyStyle = getComputedStyle(doc.body);
                    const fig = doc.querySelector('figure');
                    const figStyle = fig ? getComputedStyle(fig) : null;
                    const imgs = Array.from(doc.querySelectorAll('img')).map((img) => ({
                        src: img.getAttribute('src') || '',
                        complete: img.complete,
                        naturalWidth: img.naturalWidth,
                        naturalHeight: img.naturalHeight,
                        display: getComputedStyle(img).display,
                    }));
                    return {
                        sandbox: frame.getAttribute('sandbox'),
                        docPresent: true,
                        switchHidden: document.getElementById('view-switch')?.hidden ?? true,
                        adoptedCount: doc.adoptedStyleSheets.length,
                        bodyMaxWidth: bodyStyle.maxWidth,
                        figTextAlign: figStyle ? figStyle.textAlign : null,
                        text: doc.body.innerText,
                        imgs,
                    };
                }"""
            )
            assert info["docPresent"] is True
            assert info["sandbox"] == "allow-same-origin"
            assert info["switchHidden"] is True
            assert info["adoptedCount"] == 1
            assert info["bodyMaxWidth"] == "820px"
            assert info["figTextAlign"] == "center"
            assert "흐름 보기 본문 문단" in info["text"]
            assert len(info["imgs"]) == 1
            assert info["imgs"][0]["src"].startswith("blob:")
            assert info["imgs"][0]["complete"] is True
            assert info["imgs"][0]["naturalWidth"] == 120
            assert info["imgs"][0]["naturalHeight"] == 80
            assert info["imgs"][0]["display"] == "block"
            outside = [u for u in requests if not u.startswith((f"{server.origin}/", "blob:", "data:"))]
            assert outside == []
            assert errors == []
        finally:
            page.close()


def test_docx_without_libreoffice_server_package_shows_images_and_css(
    browser: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "")
    monkeypatch.setenv("PATH", "")
    docx_bytes = _sample_docx(_noisy_png(140, 90, seed=29))
    app = create_app(ServerConfig(max_active=1, max_waiting=4))
    with TestClient(app) as client:
        response = client.post(
            "/v1/convert",
            files={"file": ("flow.docx", docx_bytes, "application/octet-stream")},
            data={
                "outputs": "package",
                "package_encoding": "gzip",
                "image_format": "webp",
                "key": KEY.hex(),
            },
        )
        assert response.status_code == 200, response.text
        raw_pkg = _extract_raw_tar(response.content)
        opened = dict(api.open_package(response.content, key=KEY))
        complete = json.loads(opened["complete.json"])
        assert complete["page_count"] == 0
        assert len(complete["flow_images"]) == 1 and complete["flow_images"][0].endswith(".webp")

    with _ViewerStaticServer({"/pkg/": raw_pkg}) as server:
        page, requests, errors = _open_viewer(browser, server.origin, "/pkg/", key_hex=KEY.hex())
        try:
            page.wait_for_selector("body[data-ready=true], #status:not([hidden])", timeout=15_000)
            status = page.evaluate(
                "() => document.getElementById('status').hidden ? '' : document.getElementById('status').textContent"
            )
            assert status == "", f"예상치 못한 뷰어 오류: {status}"
            assert page.get_attribute("body", "data-flow-ready") == "true"
            info = page.evaluate(
                """() => {
                    const frame = document.querySelector('iframe.flow');
                    const doc = frame.contentDocument;
                    const img = doc.querySelector('img');
                    return {
                        sandbox: frame.getAttribute('sandbox'),
                        maxWidth: getComputedStyle(doc.body).maxWidth,
                        text: doc.body.innerText,
                        img: img ? { src: img.src, complete: img.complete, w: img.naturalWidth, h: img.naturalHeight } : null,
                    };
                }"""
            )
            assert info["sandbox"] == "allow-same-origin"
            assert info["maxWidth"] == "820px"
            assert "LibreOffice 없는 DOCX 흐름 본문" in info["text"]
            assert info["img"] is not None
            assert info["img"]["src"].startswith("blob:")
            assert info["img"]["complete"] is True
            assert info["img"]["w"] == 140 and info["img"]["h"] == 90
            outside = [u for u in requests if not u.startswith((f"{server.origin}/", "blob:", "data:"))]
            assert outside == []
            assert errors == []
        finally:
            page.close()


@pytest.mark.parametrize(("package_encoding", "encrypted"), [("identity", False), ("gzip", True)])
def test_dual_mode_xlsx_switches_between_pages_and_css_sheet_tabs(
    browser: Any,
    package_encoding: str,
    encrypted: bool,
) -> None:
    parsed = run(_sample_three_sheet_xlsx(), "sheets.xlsx", EngineOptions()).result()
    dual = dataclasses.replace(parsed, pages=_synthetic_pages(2))
    files = build_package(dual, {}, package_encoding=package_encoding)
    raw_pkg = _pack_entries(files, package_encoding=package_encoding, key=KEY if encrypted else None)

    with _ViewerStaticServer({"/pkg/": raw_pkg}) as server:
        page, requests, errors = _open_viewer(browser, server.origin, "/pkg/", key_hex=KEY.hex() if encrypted else None)
        try:
            page.wait_for_selector("body[data-ready=true], #status:not([hidden])", timeout=15_000)
            status = page.evaluate(
                "() => document.getElementById('status').hidden ? '' : document.getElementById('status').textContent"
            )
            assert status == "", f"예상치 못한 뷰어 오류: {status}"
            assert page.get_attribute("body", "data-view") == "pages"
            initial = page.evaluate(
                """() => ({
                    switchPresent: Boolean(document.getElementById('view-switch')),
                    switchHidden: document.getElementById('view-switch')?.hidden ?? true,
                    pagesPressed: document.getElementById('view-pages')?.getAttribute('aria-pressed') ?? null,
                    flowPressed: document.getElementById('view-flow')?.getAttribute('aria-pressed') ?? null,
                    pageCount: document.querySelectorAll('.page').length,
                    firstImgWidth: document.querySelector('.page[data-page="1"] img.art')?.naturalWidth ?? 0,
                })"""
            )
            assert initial["switchPresent"] is True
            assert initial["switchHidden"] is False
            assert initial["pagesPressed"] == "true"
            assert initial["flowPressed"] == "false"
            assert initial["pageCount"] == 2
            assert initial["firstImgWidth"] > 0

            page.click("#view-flow")
            page.wait_for_selector("body[data-view=flow][data-flow-ready=true]", timeout=15_000)
            flow_state = page.evaluate(
                """() => {
                    const frame = document.querySelector('iframe.flow');
                    const doc = frame.contentDocument;
                    const labels = Array.from(doc.querySelectorAll('.de-tab-label')).map((el) => el.textContent);
                    const panels = [0, 1, 2].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
                    const hdrBg = getComputedStyle(doc.querySelector('.de-tp-0 tr.de-hdr td')).backgroundColor;
                    const hdrWeight = getComputedStyle(doc.querySelector('.de-tp-0 tr.de-hdr td')).fontWeight;
                    const numAlign = getComputedStyle(doc.querySelector('.de-tp-0 td.de-num')).textAlign;
                    const frozenPos = getComputedStyle(doc.querySelector('.de-tp-0 td.frozen')).position;
                    return {
                        sandbox: frame.getAttribute('sandbox'),
                        pagesPressed: document.getElementById('view-pages').getAttribute('aria-pressed'),
                        flowPressed: document.getElementById('view-flow').getAttribute('aria-pressed'),
                        pageDisplay: getComputedStyle(document.querySelector('.page')).display,
                        labels,
                        panels,
                        hdrBg,
                        hdrWeight,
                        numAlign,
                        frozenPos,
                    };
                }"""
            )
            assert flow_state["sandbox"] == "allow-same-origin"
            assert flow_state["pagesPressed"] == "false"
            assert flow_state["flowPressed"] == "true"
            assert flow_state["pageDisplay"] == "none"
            assert flow_state["labels"] == ["매출 현황", "상세 내역", "요약"]
            assert flow_state["panels"] == ["flex", "none", "none"]
            assert flow_state["hdrBg"] == "rgb(243, 245, 248)"
            assert flow_state["hdrWeight"] == "600"
            assert flow_state["numAlign"] == "right"
            assert flow_state["frozenPos"] == "sticky"

            x1, y1 = _iframe_element_center(page, 'label[for="de-tab-1"]')
            page.mouse.click(x1, y1)
            panels_after_1 = page.evaluate(
                """() => {
                    const doc = document.querySelector('iframe.flow').contentDocument;
                    return [0, 1, 2].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
                }"""
            )
            assert panels_after_1 == ["none", "flex", "none"]

            x2, y2 = _iframe_element_center(page, 'label[for="de-tab-2"]')
            page.mouse.click(x2, y2)
            panels_after_2 = page.evaluate(
                """() => {
                    const doc = document.querySelector('iframe.flow').contentDocument;
                    return [0, 1, 2].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
                }"""
            )
            assert panels_after_2 == ["none", "none", "flex"]

            page.click("#view-pages")
            page.wait_for_selector("body[data-view=pages]", timeout=10_000)
            assert page.evaluate("() => getComputedStyle(document.querySelector('.page')).display") != "none"
            assert page.evaluate("() => getComputedStyle(document.querySelector('iframe.flow')).display") == "none"

            page.click("#view-flow")
            page.wait_for_selector("body[data-view=flow]", timeout=10_000)
            panels_preserved = page.evaluate(
                """() => {
                    const doc = document.querySelector('iframe.flow').contentDocument;
                    return [0, 1, 2].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
                }"""
            )
            assert panels_preserved == ["none", "none", "flex"]

            outside = [u for u in requests if not u.startswith((f"{server.origin}/", "blob:", "data:"))]
            assert outside == []
            assert errors == []
        finally:
            page.close()


def test_dual_mode_ods_switches_between_pages_and_css_sheet_tabs(browser: Any) -> None:
    parsed = run(_sample_two_sheet_ods(), "sheets.ods", EngineOptions()).result()
    dual = dataclasses.replace(parsed, pages=_synthetic_pages(1))
    raw_pkg = dict(build_package(dual, {}))

    with _ViewerStaticServer({"/pkg/": raw_pkg}) as server:
        page, requests, errors = _open_viewer(browser, server.origin, "/pkg/")
        try:
            page.wait_for_selector("body[data-ready=true], #status:not([hidden])", timeout=15_000)
            assert page.get_attribute("body", "data-view") == "pages"
            assert page.evaluate("() => document.getElementById('view-switch')?.hidden ?? true") is False
            page.click("#view-flow")
            page.wait_for_selector("body[data-view=flow][data-flow-ready=true]", timeout=15_000)
            labels = page.evaluate(
                "() => Array.from(document.querySelector('iframe.flow').contentDocument.querySelectorAll('.de-tab-label')).map((el) => el.textContent)"
            )
            assert labels == ["첫시트", "둘째시트"]
            x1, y1 = _iframe_element_center(page, 'label[for="de-tab-1"]')
            page.mouse.click(x1, y1)
            panels = page.evaluate(
                """() => {
                    const doc = document.querySelector('iframe.flow').contentDocument;
                    return [0, 1].map((i) => getComputedStyle(doc.querySelector(`.de-tp-${i}`)).display);
                }"""
            )
            assert panels == ["none", "flex"]
            outside = [u for u in requests if not u.startswith((f"{server.origin}/", "blob:", "data:"))]
            assert outside == []
            assert errors == []
        finally:
            page.close()


def test_dual_mode_search_from_flow_view_switches_to_pages_and_shows_results(browser: Any) -> None:
    parsed = run(_sample_three_sheet_xlsx(), "sheets.xlsx", EngineOptions()).result()
    anchored = (
        Element(
            id="search-p1",
            kind=Kind.PARAGRAPH,
            source_address="p1",
            method=Method.SOURCE_STRUCTURE,
            text="첫쪽검색어",
            anchors=(Anchor(page=1, boxes=((40.0, 48.0, 140.0, 64.0),)),),
        ),
        Element(
            id="search-p2",
            kind=Kind.PARAGRAPH,
            source_address="p2",
            method=Method.SOURCE_STRUCTURE,
            text="둘째쪽검색어",
            anchors=(Anchor(page=2, boxes=((40.0, 48.0, 150.0, 64.0),)),),
        ),
    )
    dual = dataclasses.replace(
        parsed,
        document=dataclasses.replace(parsed.document, body=(*parsed.document.body, *anchored)),
        pages=_synthetic_pages(2),
    )
    raw_pkg = dict(build_package(dual, {}))

    with _ViewerStaticServer({"/pkg/": raw_pkg}) as server:
        page, requests, errors = _open_viewer(browser, server.origin, "/pkg/")
        try:
            page.wait_for_selector("body[data-ready=true][data-view=pages]", timeout=15_000)
            page.click("#view-flow")
            page.wait_for_selector("body[data-view=flow][data-flow-ready=true]", timeout=15_000)

            page.fill("#query", "존재하지않는검색어")
            page.click("#search button[type=submit]")
            page.wait_for_function("() => document.getElementById('count')?.textContent === '0건'", timeout=5_000)
            assert page.get_attribute("body", "data-view") == "flow"

            page.fill("#query", "둘째쪽검색어")
            page.click("#search button[type=submit]")
            page.wait_for_function("() => document.getElementById('count')?.textContent === '1건'", timeout=5_000)
            page.wait_for_timeout(300)

            state = page.evaluate(
                """() => {
                    const results = document.getElementById('results');
                    const found = document.querySelectorAll('.page[data-page="2"] .de-found');
                    const flow = document.querySelector('iframe.flow');
                    return {
                        view: document.body.dataset.view,
                        pagesPressed: document.getElementById('view-pages')?.getAttribute('aria-pressed'),
                        flowPressed: document.getElementById('view-flow')?.getAttribute('aria-pressed'),
                        currentPage: document.getElementById('page')?.value,
                        count: document.getElementById('count')?.textContent,
                        resultsVisible: Boolean(results && results.getClientRects().length > 0),
                        resultsText: results ? results.innerText.trim() : '',
                        foundOnPage2: found.length,
                        foundVisible: Array.from(found).some((el) => el.getClientRects().length > 0),
                        flowDisplay: flow ? getComputedStyle(flow).display : null,
                    };
                }"""
            )
            assert state["view"] == "pages"
            assert state["pagesPressed"] == "true"
            assert state["flowPressed"] == "false"
            assert state["currentPage"] == "2"
            assert state["count"] == "1건"
            assert state["resultsVisible"] is True
            assert "2쪽" in state["resultsText"]
            assert state["foundOnPage2"] >= 1
            assert state["foundVisible"] is True
            assert state["flowDisplay"] == "none"

            outside = [u for u in requests if not u.startswith((f"{server.origin}/", "blob:", "data:"))]
            assert outside == []
            assert errors == []
        finally:
            page.close()


def _build_hostile_pkg(flow_html: bytes, flow_css: bytes) -> dict[str, bytes]:
    head_bytes = json.dumps({"mode": "vector", "package_version": "1.0", "page_sizes": []}).encode("utf-8")
    search_bytes = b'{"pages":[]}'
    files_map = {
        "head.json": head_bytes,
        "flow.html": flow_html,
        "flow.css": flow_css,
        "search.json": search_bytes,
    }
    digests = {name: hashlib.sha256(content).hexdigest() for name, content in files_map.items()}
    files_map["complete.json"] = json.dumps(
        {"page_count": 0, "page_sizes": [], "toc": [], "files": digests, "flow_images": []}
    ).encode("utf-8")
    return files_map


def test_flow_view_blocks_scripts_inline_events_javascript_urls_and_top_navigation(browser: Any) -> None:
    evil_js = (
        b'document.body.dataset.sameOriginScript = "1";\n'
        b'try { window.parent.document.title = "pwned-same-origin-script"; } catch (e) {}\n'
        b'fetch("/beacon?same-origin-script").catch(() => {});\n'
        b'try { window.open("/beacon?window-open", "_blank"); } catch (e) {}\n'
        b'const btn = document.getElementById("openbtn");\n'
        b'if (btn) btn.addEventListener("click", () => { try { window.open("/beacon?window-open-click", "_blank"); } catch (e) {} });\n'
    )
    hostile_html = (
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
    meta_refresh_html = (
        b'<!DOCTYPE html><html><head><meta charset="utf-8">'
        b'<meta http-equiv="refresh" content="0;url=/beacon?meta-refresh">'
        b'<link rel="stylesheet" href="flow.css"></head><body><p>meta</p></body></html>'
    )
    flow_css = b"a,button{display:inline-block;padding:8px;margin:4px}"
    combo_pkg = _build_hostile_pkg(hostile_html, flow_css)
    meta_pkg = _build_hostile_pkg(meta_refresh_html, flow_css)

    with _ViewerStaticServer(
        {"/pkg/": combo_pkg, "/meta/": meta_pkg},
        extra_routes={"/evil.js": (evil_js, "text/javascript; charset=utf-8")},
    ) as server:
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        popups: list[str] = []
        context.on("page", lambda p: popups.append(p.url))
        page = context.new_page()
        popups.clear()
        try:
            page.goto(f"{server.origin}/app/index.html?package=/pkg/")
            page.wait_for_selector("body[data-ready=true], #status:not([hidden])", timeout=15_000)
            assert page.get_attribute("body", "data-flow-ready") == "true"
            before_url = page.url
            sandbox_tokens = page.evaluate(
                "() => (document.querySelector('iframe.flow').getAttribute('sandbox') || '').trim().split(/\\s+/)"
            )
            assert sandbox_tokens == ["allow-same-origin"]

            for selector in ("#jslink", "#toplink", "#popuplink", "#openbtn", "#formbtn"):
                cx, cy = _iframe_element_center(page, selector)
                page.mouse.click(cx, cy)
                page.wait_for_timeout(120)
            page.wait_for_timeout(300)

            assert page.title() == "문서 보기"
            assert page.url == before_url
            frame_state = page.evaluate(
                """() => {
                    const doc = document.querySelector('iframe.flow').contentDocument;
                    return {
                        url: doc ? doc.URL : null,
                        ran: doc?.body?.dataset?.ran ?? null,
                        sameOriginScript: doc?.body?.dataset?.sameOriginScript ?? null,
                    };
                }"""
            )
            assert frame_state["url"] == "about:srcdoc"
            assert frame_state["ran"] is None
            assert frame_state["sameOriginScript"] is None
            assert popups == []
            assert server.beacons == []

            # CSP가 허용하는 <meta http-equiv="refresh"> 자동 이동도 sandbox(allow-scripts 부재)가 차단한다.
            page.goto(f"{server.origin}/app/index.html?package=/meta/")
            page.wait_for_selector("body[data-ready=true][data-flow-ready=true]", timeout=15_000)
            page.wait_for_timeout(600)
            assert (
                page.evaluate("() => document.querySelector('iframe.flow').contentDocument?.URL ?? null")
                == "about:srcdoc"
            )
            assert server.beacons == []
        finally:
            context.close()


def test_tampered_flow_css_and_corrupt_gzip_show_package_corrupt(browser: Any) -> None:
    parsed = run("# 제목\n\n본문\n".encode(), "a.md", EngineOptions()).result()
    base_files = build_package(parsed, {}, package_encoding="gzip")
    tampered_css = _pack_entries(
        [(n, b"body{color:red}" if n == "flow.css" else d) for n, d in base_files],
        package_encoding="gzip",
    )
    corrupt_gzip = _pack_entries(base_files, package_encoding="gzip")
    corrupt_gzip["flow.html"] = b"not-a-valid-gzip-stream"

    with _ViewerStaticServer({"/badcss/": tampered_css, "/badgz/": corrupt_gzip}) as server:
        for prefix in ("/badcss/", "/badgz/"):
            page, _, _ = _open_viewer(browser, server.origin, prefix)
            try:
                page.wait_for_selector("body[data-ready=true], #status:not([hidden])", timeout=15_000)
                status = page.evaluate(
                    "() => document.getElementById('status').hidden ? '' : document.getElementById('status').textContent"
                )
                assert "PACKAGE_CORRUPT" in status
            finally:
                page.close()
