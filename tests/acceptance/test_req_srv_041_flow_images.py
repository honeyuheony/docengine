"""REQ-SRV-041: 정본 1.2 image_ref, hwpx·docx·pptx·odt·odp 그림 연결, 흐름 보기 img·패키지 그림·flow_images(C2-1~C2-3, A4-1~A4-3)."""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import io
import json
import re
import tarfile
import time
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import numpy as np
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from external_inputs import corpus_root
from PIL import Image as PilImage
from starlette.testclient import TestClient

from docengine import api
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Element,
    FormatCode,
    Image,
    Kind,
    Method,
    Page,
    ResultVersion,
    from_json,
    iter_all_elements,
)
from docengine.model.versions import Reprocess, needs_reprocess
from docengine.package import NONCE_BYTES, build_package, read_package, stream_files, stream_head, tail_files
from docengine.server import ServerConfig, create_app
from docengine.server.outputs import ImageOptions, package_tar_chunks
from docengine.view.flow import flow_html

CORPUS = corpus_root()
HWPX_FIXTURES = "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures"
PICTURE_HWP = "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
REPO = Path(__file__).resolve().parents[2]
SAMPLE_V1_0 = REPO / "tests" / "unit" / "model" / "fixtures" / "sample_canonical.json"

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
PPTX_P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
PPTX_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PPTX_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_BASE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
ODF_NS = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
    'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
    'xmlns:xlink="http://www.w3.org/1999/xlink"'
)
IMG_SRC_RE = re.compile(r'<img src="(images/[^"]+)"')


def _noisy_png(width: int = 800, height: int = 600, *, seed: int = 7) -> bytes:
    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    buf = io.BytesIO()
    PilImage.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _exif_jpg(width: int = 600, height: int = 300, orientation: int = 6) -> bytes:
    rng = np.random.default_rng(19)
    arr = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    img = PilImage.fromarray(arr, mode="RGB")
    exif = img.getexif()
    exif[0x0112] = orientation
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _tiny_checker_png() -> bytes:
    img = PilImage.new("1", (200, 200), 0)
    px = img.load()
    assert px is not None
    for y in range(200):
        for x in range(200):
            px[x, y] = (x + y) & 1
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _gif_bytes() -> bytes:
    buf = io.BytesIO()
    PilImage.new("P", (16, 16), 1).save(buf, format="GIF")
    return buf.getvalue()


def _rels(entries: list[tuple[str, str, str, str]]) -> str:
    body = "".join(
        f'<Relationship Id="{rid}" Type="{kind}" Target="{target}"{mode}/>' for rid, kind, target, mode in entries
    )
    return f'<Relationships xmlns="{PKG_RELS}">{body}</Relationships>'


def _sample_hwpx(png: bytes, *, caption: str = "그림 1 설명") -> bytes:
    caption_xml = (
        f"<hp:caption><hp:subList><hp:p><hp:run><hp:t>{escape(caption)}</hp:t></hp:run></hp:p></hp:subList></hp:caption>"
        if caption
        else ""
    )
    section = (
        f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}" xmlns:hc="{HC}">'
        "<hp:p><hp:run><hp:t>본문 앞</hp:t></hp:run></hp:p>"
        f'<hp:p><hp:run><hp:pic id="1"><hc:img binaryItemIDRef="img1"/>{caption_xml}</hp:pic></hp:run></hp:p>'
        '<hp:p><hp:run><hp:pic id="2"><hc:img binaryItemIDRef="img1"/></hp:pic></hp:run></hp:p>'
        "</hs:sec>"
    )
    hpf = (
        f'<opf:package xmlns:opf="{OPF}"><opf:manifest>'
        '<opf:item id="img1" href="BinData/image1.png" media-type="image/png" isEmbeded="1"/>'
        "</opf:manifest></opf:package>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/hwp+zip")
        zf.writestr("Contents/content.hpf", hpf)
        zf.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
        zf.writestr("Contents/section0.xml", section)
        zf.writestr("BinData/image1.png", png)
    return buf.getvalue()


def _sample_docx(png: bytes, alt: str = "도표 그림") -> bytes:
    body = (
        "<w:p><w:r><w:t>워드 본문</w:t></w:r></w:p>"
        f'<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" name="p1" descr={quoteattr(alt)}/>'
        '<a:graphic><a:graphicData><a:blip r:embed="rId1"/></a:graphicData></a:graphic>'
        "</wp:inline></w:drawing></w:r></w:p>"
    )
    ct = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", _rels([("rId1", f"{REL_BASE}/officeDocument", "word/document.xml", "")]))
        zf.writestr("word/document.xml", f"<w:document {DOCX_NS}><w:body>{body}</w:body></w:document>")
        zf.writestr("word/_rels/document.xml.rels", _rels([("rId1", f"{REL_BASE}/image", "media/image1.png", "")]))
        zf.writestr("word/media/image1.png", png)
    return buf.getvalue()


def _sample_pptx(png: bytes, alt: str = "발표 그림") -> bytes:
    ct = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/ppt/presentation.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/></Types>'
    )
    pres = (
        f'<p:presentation xmlns:p="{PPTX_P_NS}" xmlns:r="{PPTX_R_NS}">'
        '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'
    )
    slide = (
        f'<p:sld xmlns:p="{PPTX_P_NS}" xmlns:a="{PPTX_A_NS}" xmlns:r="{PPTX_R_NS}"><p:cSld><p:spTree>'
        f'<p:pic><p:nvPicPr><p:cNvPr id="10" name="P1" descr={quoteattr(alt)}/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rId1"/></p:blipFill></p:pic>'
        "</p:spTree></p:cSld></p:sld>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", _rels([("rId1", f"{REL_BASE}/officeDocument", "ppt/presentation.xml", "")]))
        zf.writestr("ppt/presentation.xml", pres)
        zf.writestr("ppt/_rels/presentation.xml.rels", _rels([("rId1", f"{REL_BASE}/slide", "slides/slide1.xml", "")]))
        zf.writestr("ppt/slides/slide1.xml", slide)
        zf.writestr(
            "ppt/slides/_rels/slide1.xml.rels", _rels([("rId1", f"{REL_BASE}/image", "../media/image1.png", "")])
        )
        zf.writestr("ppt/media/image1.png", png)
    return buf.getvalue()


def _sample_odf(fmt: str, png: bytes, alt: str = "ODF 그림") -> bytes:
    mime = {"odt": "text", "odp": "presentation"}[fmt]
    if fmt == "odt":
        inner = (
            "<text:p>ODT 본문</text:p>"
            f'<text:p><draw:frame><draw:image xlink:href="Pictures/pic.png"/><svg:title>{escape(alt)}</svg:title></draw:frame></text:p>'
        )
    else:
        inner = f'<draw:page><draw:frame><draw:image xlink:href="Pictures/pic.png"/><svg:title>{escape(alt)}</svg:title></draw:frame></draw:page>'
    content = f"<office:document-content {ODF_NS}><office:body><office:{mime}>{inner}</office:{mime}></office:body></office:document-content>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", f"application/vnd.oasis.opendocument.{mime}", zipfile.ZIP_STORED)
        zf.writestr("content.xml", content)
        zf.writestr("Pictures/pic.png", png)
    return buf.getvalue()


def _tar_entries(raw: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        return [(m.name, archive.extractfile(m).read()) for m in archive.getmembers()]  # type: ignore[union-attr]


def _wait_job(client: TestClient, status_url: str, timeout: float = 30.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot: dict[str, Any] = client.get(status_url).json()
        if snapshot["status"] in ("succeeded", "failed", "cancelled"):
            return snapshot
        time.sleep(0.05)
    raise AssertionError("작업이 제한 시간 안에 끝나지 않았다")


def test_req_srv_041_c2_1_schema_1_2_compat_and_reprocess() -> None:
    assert SCHEMA_VERSION == "1.2"
    assert RESULT_VERSION == ResultVersion(1, 1)
    assert "image_ref" in {f.name for f in dataclasses.fields(Element)}

    text_1_0 = SAMPLE_V1_0.read_text("utf-8")
    loaded_1_0 = from_json(text_1_0)
    assert loaded_1_0.schema_version == "1.0"
    assert all(getattr(e, "image_ref", "MISSING") is None for e in iter_all_elements(loaded_1_0.document))

    raw_1_1 = json.loads(text_1_0)
    raw_1_1["schema_version"] = "1.1"
    loaded_1_1 = from_json(json.dumps(raw_1_1))
    assert loaded_1_1.schema_version == "1.1"
    assert all(getattr(e, "image_ref", "MISSING") is None for e in iter_all_elements(loaded_1_1.document))

    assert needs_reprocess("1.0", RESULT_VERSION).schema is Reprocess.RECOMMENDED
    assert needs_reprocess("1.1", RESULT_VERSION).schema is Reprocess.RECOMMENDED
    assert needs_reprocess("1.2", RESULT_VERSION).schema is Reprocess.NONE


def test_req_srv_041_c2_2_all_five_formats_fill_image_ref_matching_images(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "docengine-nonexistent-soffice")
    png = _noisy_png(64, 48, seed=1)
    sha = hashlib.sha256(png).hexdigest()
    cases = [
        ("sample.hwpx", _sample_hwpx(png)),
        ("sample.docx", _sample_docx(png)),
        ("sample.pptx", _sample_pptx(png)),
        ("sample.odt", _sample_odf("odt", png)),
        ("sample.odp", _sample_odf("odp", png)),
    ]
    for filename, payload in cases:
        images: dict[str, tuple[bytes, str]] = {}
        canonical = api.parse(payload, filename=filename, images=images)
        pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
        assert pics, filename
        for pic in pics:
            ref = getattr(pic, "image_ref", None)
            assert ref == sha, (filename, pic.id, ref)
            assert ref in images, (filename, ref)
            assert hashlib.sha256(images[ref][0]).hexdigest() == ref


@pytest.mark.corpus
@pytest.mark.parametrize("name", ["latex", "noori", "sample-5017", "sample-5017-pics", "shapepict-scaled"])
def test_req_srv_041_c2_2_corpus_hwpx_pictures_match_images(name: str) -> None:
    path = Path(CORPUS) / HWPX_FIXTURES / f"{name}.hwpx"
    assert path.is_file(), f"hwpx 표본 {path}이 없다"
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(path, images=images)
    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert pics
    for pic in pics:
        ref = getattr(pic, "image_ref", None)
        assert ref is not None and ref in images
        assert hashlib.sha256(images[ref][0]).hexdigest() == ref


def test_req_srv_041_c2_3_flow_html_figure_caption_escaping_and_fallback() -> None:
    png = _noisy_png(32, 24, seed=2)
    sha = hashlib.sha256(png).hexdigest()
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(_sample_hwpx(png, caption='캡션 "따옴표" <tag>'), filename="cap.hwpx", images=images)

    # 패키지 빌드 경로와 flow_html 직접 호출이 같은 그림 마크업을 낸다.
    pkg = dict(build_package(canonical, images))
    html = pkg["flow.html"].decode("utf-8")
    assert '<link rel="stylesheet" href="flow.css">' in html
    assert "<style" not in html and "flow.css" in pkg
    assert "[그림]" not in html
    assert (
        f'<figure data-eid="s0.p1.c0"><img src="images/{sha}.png" alt=""><figcaption><span data-eid="s0.p1.c0/p0" data-off="0">캡션 "따옴표" &lt;tag&gt;</span></figcaption></figure>'
        in html
    )
    assert html.count("캡션") == 1
    assert f'<figure data-eid="s0.p2.c0"><img src="images/{sha}.png" alt=""></figure>' in html
    assert pkg[f"images/{sha}.png"] == png
    complete = json.loads(pkg["complete.json"])
    assert complete["flow_images"] == [f"images/{sha}.png"]

    # stream_files(기본·사용자 지정 tail 모두)도 build_package와 같은 flow.html·images·flow_images를 낸다.
    head = stream_head(FormatCode.HWPX, canonical.metadata.sha256 or "", None)
    for custom_tail in (tail_files, lambda c: tail_files(c, images)):
        streamed = dict(stream_files(head, (), images, lambda: canonical, tail=custom_tail))
        assert streamed["flow.html"] == pkg["flow.html"]
        assert streamed[f"images/{sha}.png"] == png
        assert json.loads(streamed["complete.json"])["flow_images"] == [f"images/{sha}.png"]

    # images가 없거나 image_ref가 악성 문자열이면 [그림] 문단으로 물러난다(C0-4).
    assert "[그림]" in flow_html(canonical) and "<img" not in flow_html(canonical)
    bad_pic = Element(
        "s0.p9.c0",
        Kind.PICTURE,
        "s0.p9.c0",
        Method.SOURCE_STRUCTURE,
        (),
        text='<script>alert(1)</script>"alt"',
        image_ref="http://evil.example/x.png",
    )
    bad_canonical = dataclasses.replace(canonical, document=dataclasses.replace(canonical.document, body=(bad_pic,)))
    bad_html = dict(build_package(bad_canonical, {"http://evil.example/x.png": (png, "image/png")}))[
        "flow.html"
    ].decode("utf-8")
    assert "<img" not in bad_html and "[그림]" in bad_html and "<script>" not in bad_html


@pytest.mark.parametrize("fmt", ["hwpx", "docx", "pptx", "odt", "odp"])
def test_req_srv_041_a4_1_a4_2_server_flow_packages_webp_gzip_index_key_and_chunks(
    fmt: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "docengine-nonexistent-soffice")
    png = _noisy_png(800, 600, seed=11)
    sha = hashlib.sha256(png).hexdigest()
    samples = {
        "hwpx": ("doc.hwpx", _sample_hwpx(png)),
        "docx": ("doc.docx", _sample_docx(png, alt='차트 "A" <1>')),
        "pptx": ("doc.pptx", _sample_pptx(png, alt="슬라이드 그림")),
        "odt": ("doc.odt", _sample_odf("odt", png, alt="ODT 그림")),
        "odp": ("doc.odp", _sample_odf("odp", png, alt="ODP 그림")),
    }
    filename, payload = samples[fmt]
    key = bytes(range(32))

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        # 1) 기본 outputs=package,chunks
        orig_resp = client.post("/v1/convert", files={"file": (filename, payload)}, data={"outputs": "package,chunks"})
        assert orig_resp.status_code == 200, orig_resp.text
        orig_files = dict(api.open_package(orig_resp.content))
        orig_html = orig_files["flow.html"].decode("utf-8")
        assert f'<img src="images/{sha}.png"' in orig_html
        if fmt == "docx":
            assert 'alt="차트 &quot;A&quot; &lt;1&gt;"' in orig_html
        assert "[그림]" not in orig_html
        assert orig_files[f"images/{sha}.png"] == png
        assert "chunks.json" in orig_files
        orig_complete = json.loads(orig_files["complete.json"])
        assert orig_complete["flow_images"] == [f"images/{sha}.png"]

        # 2) A4-1·A4-2 조합: outputs=package,chunks + webp + include_index + gzip + key
        combo_fields = {
            "outputs": "package,chunks",
            "image_format": "webp",
            "image_max_side": "400",
            "image_quality": "80",
            "include_index": "true",
            "package_encoding": "gzip",
        }
        plain_webp_resp = client.post("/v1/convert", files={"file": (filename, payload)}, data=combo_fields)
        assert plain_webp_resp.status_code == 200, plain_webp_resp.text

        # /v1/jobs도 /v1/convert와 바이트가 같다.
        submitted = client.post("/v1/jobs", files={"file": (filename, payload)}, data=combo_fields)
        assert submitted.status_code == 202, submitted.text
        urls = submitted.json()
        assert _wait_job(client, urls["status_url"])["status"] == "succeeded"
        job_tar = client.get(urls["result_url"]).content
        assert plain_webp_resp.content == job_tar

        enc_resp = client.post(
            "/v1/convert",
            files={"file": (filename, payload)},
            data={**combo_fields, "key": key.hex()},
        )
        assert enc_resp.status_code == 200, enc_resp.text
        tar_bytes = enc_resp.content
        raw_entries = _tar_entries(tar_bytes)
        assert raw_entries[-1][0] == "complete.json"
        cipher = AESGCM(key)
        complete = json.loads(
            cipher.decrypt(raw_entries[-1][1][:NONCE_BYTES], raw_entries[-1][1][NONCE_BYTES:], b"complete.json")
        )
        webp_name = f"images/{sha}.webp"
        assert complete["flow_images"] == [webp_name]
        assert webp_name in complete["files"]
        assert webp_name in complete["entries"]
        assert complete["entries"][webp_name]["encoding"] == "identity"
        assert complete["entries"]["flow.html"]["encoding"] == "gzip"
        assert complete["entries"][webp_name]["encrypted"] is True

        for name, meta in complete["entries"].items():
            sliced = tar_bytes[meta["offset"] : meta["offset"] + meta["size"]]
            decrypted = cipher.decrypt(sliced[:NONCE_BYTES], sliced[NONCE_BYTES:], name.encode("utf-8"))
            restored = gzip.decompress(decrypted) if meta["encoding"] == "gzip" else decrypted
            assert len(restored) == meta["raw_size"]
            assert hashlib.sha256(restored).hexdigest() == complete["files"][name], name

        opened = dict(api.open_package(tar_bytes, key=key))
        assert dict(read_package(tar_bytes, key=key)) == opened
        webp_html = opened["flow.html"].decode("utf-8")
        assert f'<img src="{webp_name}"' in webp_html
        assert f"images/{sha}.png" not in webp_html
        with PilImage.open(io.BytesIO(opened[webp_name])) as im:
            assert im.format == "WEBP"
            assert im.size == (400, 300)
        assert len(opened[webp_name]) < len(png)
        # 정본의 image_ref는 원본 바이트 SHA-256 그대로 유지한다.
        canonical_obj = json.loads(opened["canonical.json"])
        assert sha in json.dumps(canonical_obj)


def test_req_srv_041_retained_cache_serves_original_and_webp_independently() -> None:
    png = _noisy_png(800, 600, seed=31)
    sha = hashlib.sha256(png).hexdigest()
    hwpx = _sample_hwpx(png)
    app = create_app(ServerConfig(max_active=1, retention_seconds=60.0, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        r_orig = client.post("/v1/convert", files={"file": ("r.hwpx", hwpx)}, data={"outputs": "package"})
        r_webp = client.post(
            "/v1/convert",
            files={"file": ("r.hwpx", hwpx)},
            data={"outputs": "package", "image_format": "webp", "image_max_side": "400"},
        )
        r_orig2 = client.post("/v1/convert", files={"file": ("r.hwpx", hwpx)}, data={"outputs": "package"})
        assert r_orig.status_code == r_webp.status_code == r_orig2.status_code == 200
        assert r_orig.content == r_orig2.content
        orig_files = dict(api.open_package(r_orig.content))
        webp_files = dict(api.open_package(r_webp.content))
        assert f"images/{sha}.png" in orig_files
        assert f"images/{sha}.webp" in webp_files
        assert f'<img src="images/{sha}.webp"' in webp_files["flow.html"].decode("utf-8")
        assert json.loads(webp_files["complete.json"])["flow_images"] == [f"images/{sha}.webp"]


def test_req_srv_041_webp_edge_cases_apply_to_flow_images() -> None:
    exif_jpg = _exif_jpg(600, 300, orientation=6)
    tiny_png = _tiny_checker_png()
    gif = _gif_bytes()
    huge_buf = io.BytesIO()
    PilImage.new("1", (10_000, 6_001), 0).save(huge_buf, format="PNG")
    huge_png = huge_buf.getvalue()

    pics = "".join(
        f'<hp:p><hp:run><hp:pic id="{i}"><hc:img binaryItemIDRef="img{i}"/></hp:pic></hp:run></hp:p>'
        for i in range(1, 5)
    )
    section = f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}" xmlns:hc="{HC}">{pics}</hs:sec>'
    hpf = (
        f'<opf:package xmlns:opf="{OPF}"><opf:manifest>'
        '<opf:item id="img1" href="BinData/exif.jpg" media-type="image/jpg" isEmbeded="1"/>'
        '<opf:item id="img2" href="BinData/tiny.png" media-type="image/png" isEmbeded="1"/>'
        '<opf:item id="img3" href="BinData/anim.gif" media-type="image/gif" isEmbeded="1"/>'
        '<opf:item id="img4" href="BinData/huge.png" media-type="image/png" isEmbeded="1"/>'
        "</opf:manifest></opf:package>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/hwp+zip")
        zf.writestr("Contents/content.hpf", hpf)
        zf.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
        zf.writestr("Contents/section0.xml", section)
        zf.writestr("BinData/exif.jpg", exif_jpg)
        zf.writestr("BinData/tiny.png", tiny_png)
        zf.writestr("BinData/anim.gif", gif)
        zf.writestr("BinData/huge.png", huge_png)

    exif_sha = hashlib.sha256(exif_jpg).hexdigest()
    tiny_sha = hashlib.sha256(tiny_png).hexdigest()
    gif_sha = hashlib.sha256(gif).hexdigest()
    huge_sha = hashlib.sha256(huge_png).hexdigest()

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        resp = client.post(
            "/v1/convert",
            files={"file": ("edges.hwpx", buf.getvalue())},
            data={"outputs": "package", "image_format": "webp", "image_max_side": "300", "image_quality": "80"},
        )
        assert resp.status_code == 200, resp.text
        opened = dict(api.open_package(resp.content))
        complete = json.loads(opened["complete.json"])

        expected_flow = [
            f"images/{exif_sha}.webp",
            f"images/{tiny_sha}.png",
            f"images/{gif_sha}.gif",
            f"images/{huge_sha}.png",
        ]
        assert complete["flow_images"] == expected_flow
        assert IMG_SRC_RE.findall(opened["flow.html"].decode("utf-8")) == expected_flow
        with PilImage.open(io.BytesIO(opened[f"images/{exif_sha}.webp"])) as im:
            assert im.format == "WEBP"
            assert im.size == (150, 300)
        assert opened[f"images/{tiny_sha}.png"] == tiny_png
        assert opened[f"images/{gif_sha}.gif"] == gif
        assert opened[f"images/{huge_sha}.png"] == huge_png


def test_req_srv_041_a4_2_empty_flow_images_and_paged_package_omits_key() -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        for name, content in [
            ("plain.txt", b"hello\n"),
            ("note.md", b"# title\n\nbody\n"),
            ("grid.csv", b"a,b\n1,2\n"),
        ]:
            resp = client.post("/v1/convert", files={"file": (name, content)}, data={"outputs": "package"})
            assert resp.status_code == 200
            opened = dict(api.open_package(resp.content))
            complete = json.loads(opened["complete.json"])
            assert complete["flow_images"] == [], name

        # 쪽만 있는 PDF 패키지에는 flow_images 키가 없고 view_signature가 pm1:vo1이다.
        pdf = (
            b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
            b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
            b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\n"
            b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n0000000054 00000 n \n0000000103 00000 n \n"
            b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n170\n%%EOF\n"
        )
        pdf_resp = client.post(
            "/v1/convert", files={"file": ("one.pdf", pdf)}, data={"outputs": "package", "include_index": "true"}
        )
        assert pdf_resp.status_code == 200
        pdf_opened = dict(api.open_package(pdf_resp.content))
        pdf_complete = json.loads(pdf_opened["complete.json"])
        pdf_head = json.loads(pdf_opened["head.json"])
        assert "flow.html" not in pdf_opened
        assert "flow_images" not in pdf_complete
        assert pdf_head["view_signature"] == "pm1:vo1"

    # api.build_package와 stream_files 경로에서도 쪽 전용 패키지는 flow_images를 생략하고, 흐름 전용 빈 패키지는 []를 넣는다.
    pdf_images: dict[str, tuple[bytes, str]] = {}
    pdf_canonical = api.parse(pdf, filename="one.pdf", images=pdf_images)
    pdf_built = dict(api.build_package(pdf_canonical, pdf_images))
    assert "flow.html" not in pdf_built
    assert "flow_images" not in json.loads(pdf_built["complete.json"])
    pdf_head_bytes = stream_head(
        FormatCode.PDF, pdf_canonical.metadata.sha256 or "", (pdf_canonical.pages or (None,))[0]
    )
    pdf_streamed = dict(stream_files(pdf_head_bytes, pdf_canonical.pages or (), pdf_images, lambda: pdf_canonical))
    assert "flow.html" not in pdf_streamed
    assert "flow_images" not in json.loads(pdf_streamed["complete.json"])

    txt_canonical = api.parse(b"hello\n", filename="plain.txt")
    txt_built = dict(api.build_package(txt_canonical, {}))
    assert json.loads(txt_built["complete.json"])["flow_images"] == []


def test_req_srv_041_shared_image_between_page_and_flow_is_stored_once() -> None:
    img_a = _noisy_png(600, 400, seed=41)
    img_b = _noisy_png(600, 400, seed=42)
    ref_a = hashlib.sha256(img_a).hexdigest()
    ref_b = hashlib.sha256(img_b).hexdigest()
    images = {ref_a: (img_a, "image/png"), ref_b: (img_b, "image/png")}

    page = Page(1, 200.0, 200.0, (Image("p0", (0.0, 0.0, 100.0, 100.0), ref_a, "image/png"),))
    flow_bytes = (
        '<!DOCTYPE html><html><head><meta charset="utf-8"><link rel="stylesheet" href="flow.css"></head><body>'
        f'<figure data-eid="f0"><img src="images/{ref_a}.png" alt=""></figure>'
        f'<figure data-eid="f1"><img src="images/{ref_b}.png" alt=""></figure>'
        "</body></html>"
    ).encode()
    head = stream_head(FormatCode.DOCX, "0" * 64, page)

    for image_opts, ext in (
        (ImageOptions(format="original"), "png"),
        (ImageOptions(format="webp", max_side=300, quality=80), "webp"),
    ):

        def finish_tail() -> tuple[list[tuple[str, bytes]], dict[str, Any], list[str] | None]:
            return (
                [("flow.html", flow_bytes), ("search.json", b'{"pages":[]}')],
                {"page_count": 1, "toc": [], "page_sizes": [[200.0, 200.0]], "metadata": {}},
                [ref_a, ref_b],
            )

        tar_bytes = b"".join(
            package_tar_chunks(
                head,
                iter([page]),
                images,
                finish_tail,
                include_index=True,
                image_options=image_opts,
            )
        )
        names = [name for name, _ in _tar_entries(tar_bytes)]
        assert names.count(f"images/{ref_a}.{ext}") == 1
        assert names.count(f"images/{ref_b}.{ext}") == 1

        opened = dict(read_package(tar_bytes))
        complete = json.loads(opened["complete.json"])
        assert complete["page_images"]["1"] == [f"images/{ref_a}.{ext}"]
        assert complete["flow_images"] == [f"images/{ref_a}.{ext}", f"images/{ref_b}.{ext}"]
        assert f"images/{ref_a}.{ext}" in complete["entries"]
        assert f"images/{ref_b}.{ext}" in complete["entries"]
        assert IMG_SRC_RE.findall(opened["flow.html"].decode("utf-8")) == [
            f"images/{ref_a}.{ext}",
            f"images/{ref_b}.{ext}",
        ]


@pytest.mark.corpus
def test_req_srv_041_corpus_noori_hwpx_and_hwp5_paged_package() -> None:
    noori = Path(CORPUS) / HWPX_FIXTURES / "noori.hwpx"
    hwp5 = Path(CORPUS) / PICTURE_HWP
    assert noori.is_file() and hwp5.is_file()

    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        raw_noori = noori.read_bytes()
        fields = {
            "outputs": "package,chunks",
            "image_format": "webp",
            "include_index": "true",
            "package_encoding": "gzip",
        }
        conv = client.post("/v1/convert", files={"file": ("noori.hwpx", raw_noori)}, data=fields)
        assert conv.status_code == 200, conv.text
        submitted = client.post("/v1/jobs", files={"file": ("noori.hwpx", raw_noori)}, data=fields)
        assert submitted.status_code == 202
        urls = submitted.json()
        assert _wait_job(client, urls["status_url"])["status"] == "succeeded"
        assert conv.content == client.get(urls["result_url"]).content

        opened = dict(api.open_package(conv.content))
        complete = json.loads(opened["complete.json"])
        # hwpx는 쪽 보기를 내므로 hwp5처럼 흐름 보기와 flow_images가 없다(REQ-ENG-013).
        assert "flow.html" not in opened and "flow_images" not in complete
        assert complete["page_count"] == 3 and {"pages/0001.svg", "pages/0003.svg"} <= set(opened)
        assert json.loads(opened["head.json"])["view_signature"] == "pm1:vo1"
        # noori.hwpx의 그림 4장(BMP 2장은 조판이 PNG로 바꿔 쪽에 싣는다)이 모두 WebP로 축소된다.
        page_images = [name for name in opened if name.startswith("images/")]
        assert len(page_images) == 4 and all(name.endswith(".webp") for name in page_images)
        for name in page_images:
            assert name in complete["files"] and name in complete["entries"]

        hwp_resp = client.post(
            "/v1/convert", files={"file": (hwp5.name, hwp5.read_bytes())}, data={"outputs": "package"}
        )
        assert hwp_resp.status_code == 200
        hwp_opened = dict(api.open_package(hwp_resp.content))
        assert "flow.html" not in hwp_opened
        assert "flow_images" not in json.loads(hwp_opened["complete.json"])
        assert json.loads(hwp_opened["head.json"])["view_signature"] == "pm1:vo1"

    # hwp5의 build_package 경로에서도 flow_images 키가 없음을 확인한다.
    hwp_images: dict[str, tuple[bytes, str]] = {}
    hwp_canonical = api.parse(hwp5, images=hwp_images)
    hwp_built = dict(api.build_package(hwp_canonical, hwp_images))
    assert "flow.html" not in hwp_built
    assert "flow_images" not in json.loads(hwp_built["complete.json"])
