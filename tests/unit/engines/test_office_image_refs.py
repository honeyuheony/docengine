"""docx·pptx·odt·odp 엔진의 Kind.PICTURE image_ref 연결과 ods·외부 링크 미연결 검증(C2-1·C2-2)."""

from __future__ import annotations

import hashlib
import io
import zipfile

from PIL import Image as PilImage

from docengine import api
from docengine.model import Kind, iter_all_elements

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
    'xmlns:xlink="http://www.w3.org/1999/xlink"'
)


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    PilImage.new("RGB", (12, 8), color).save(buf, format="PNG")
    return buf.getvalue()


def _rels(entries: list[tuple[str, str, str, str]]) -> str:
    body = "".join(
        f'<Relationship Id="{rid}" Type="{kind}" Target="{target}"{mode}/>' for rid, kind, target, mode in entries
    )
    return f'<Relationships xmlns="{PKG_RELS}">{body}</Relationships>'


def _make_docx(png_a: bytes) -> bytes:
    body = (
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="1" name="p1" descr="첫 그림"/>'
        '<a:graphic><a:graphicData><a:blip r:embed="rId1"/></a:graphicData></a:graphic>'
        "</wp:inline></w:drawing></w:r></w:p>"
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="2" name="p2" descr="중복 그림"/>'
        '<a:graphic><a:graphicData><a:blip r:embed="rId1"/></a:graphicData></a:graphic>'
        "</wp:inline></w:drawing></w:r></w:p>"
        '<w:p><w:r><w:drawing><wp:inline><wp:docPr id="3" name="p3" descr="외부 그림"/>'
        '<a:graphic><a:graphicData><a:blip r:link="rId2"/></a:graphicData></a:graphic>'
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
        zf.writestr(
            "word/_rels/document.xml.rels",
            _rels(
                [
                    ("rId1", f"{REL_BASE}/image", "media/image1.png", ""),
                    ("rId2", f"{REL_BASE}/image", "http://evil.example/ext.png", ' TargetMode="External"'),
                ]
            ),
        )
        zf.writestr("word/media/image1.png", png_a)
    return buf.getvalue()


def _make_pptx(png_a: bytes) -> bytes:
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
        '<p:sldIdLst><p:sldId id="256" r:id="rId1"/><p:sldId id="257" r:id="rId2"/></p:sldIdLst></p:presentation>'
    )
    slide1 = (
        f'<p:sld xmlns:p="{PPTX_P_NS}" xmlns:a="{PPTX_A_NS}" xmlns:r="{PPTX_R_NS}"><p:cSld><p:spTree>'
        '<p:pic><p:nvPicPr><p:cNvPr id="10" name="P1" descr="슬라이드1 그림"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rId1"/></p:blipFill></p:pic>'
        '<p:pic><p:nvPicPr><p:cNvPr id="11" name="P2" descr="외부"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rId2"/></p:blipFill></p:pic>'
        "</p:spTree></p:cSld></p:sld>"
    )
    slide2 = (
        f'<p:sld xmlns:p="{PPTX_P_NS}" xmlns:a="{PPTX_A_NS}" xmlns:r="{PPTX_R_NS}"><p:cSld><p:spTree>'
        '<p:pic><p:nvPicPr><p:cNvPr id="20" name="P3" descr="슬라이드2 중복"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="rId1"/></p:blipFill></p:pic>'
        "</p:spTree></p:cSld></p:sld>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", _rels([("rId1", f"{REL_BASE}/officeDocument", "ppt/presentation.xml", "")]))
        zf.writestr("ppt/presentation.xml", pres)
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels(
                [
                    ("rId1", f"{REL_BASE}/slide", "slides/slide1.xml", ""),
                    ("rId2", f"{REL_BASE}/slide", "slides/slide2.xml", ""),
                ]
            ),
        )
        zf.writestr("ppt/slides/slide1.xml", slide1)
        zf.writestr(
            "ppt/slides/_rels/slide1.xml.rels",
            _rels(
                [
                    ("rId1", f"{REL_BASE}/image", "../media/image1.png", ""),
                    ("rId2", f"{REL_BASE}/image", "http://evil.example/ext.png", ' TargetMode="External"'),
                ]
            ),
        )
        zf.writestr("ppt/slides/slide2.xml", slide2)
        zf.writestr(
            "ppt/slides/_rels/slide2.xml.rels",
            _rels([("rId1", f"{REL_BASE}/image", "../media/image1.png", "")]),
        )
        zf.writestr("ppt/media/image1.png", png_a)
    return buf.getvalue()


def _make_odf(fmt: str, inner: str, extra: dict[str, bytes]) -> bytes:
    mime = {"odt": "text", "odp": "presentation", "ods": "spreadsheet"}[fmt]
    content = f"<office:document-content {ODF_NS}><office:body><office:{mime}>{inner}</office:{mime}></office:body></office:document-content>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", f"application/vnd.oasis.opendocument.{mime}", zipfile.ZIP_STORED)
        zf.writestr("content.xml", content)
        for path, payload in extra.items():
            zf.writestr(path, payload)
    return buf.getvalue()


def test_docx_sets_image_ref_on_embedded_and_reused_pictures_and_none_on_external() -> None:
    png = _png_bytes((10, 20, 30))
    sha = hashlib.sha256(png).hexdigest()
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(_make_docx(png), filename="a.docx", images=images)

    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert [p.image_ref for p in pics] == [sha, sha, None]
    assert list(images) == [sha]


def test_pptx_sets_image_ref_across_slides_and_none_on_external() -> None:
    png = _png_bytes((40, 50, 60))
    sha = hashlib.sha256(png).hexdigest()
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(_make_pptx(png), filename="a.pptx", images=images)

    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert [p.image_ref for p in pics] == [sha, None, sha]
    assert list(images) == [sha]


def test_odt_and_odp_set_image_ref_and_skip_external_while_ods_omits_image_ref() -> None:
    png = _png_bytes((70, 80, 90))
    sha = hashlib.sha256(png).hexdigest()

    odt_inner = (
        '<text:p><draw:frame><draw:image xlink:href="Pictures/pic.png"/><svg:title xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0">첫째</svg:title></draw:frame></text:p>'
        '<text:p><draw:frame><draw:image xlink:href="Pictures/pic.png"/></draw:frame></text:p>'
        '<text:p><draw:frame><draw:image xlink:href="http://evil.example/a.png"/></draw:frame></text:p>'
    )
    odt_images: dict[str, tuple[bytes, str]] = {}
    odt = api.parse(_make_odf("odt", odt_inner, {"Pictures/pic.png": png}), filename="a.odt", images=odt_images)
    odt_pics = [e for e in iter_all_elements(odt.document) if e.kind is Kind.PICTURE]
    assert [p.image_ref for p in odt_pics] == [sha, sha, None]
    assert list(odt_images) == [sha]

    odp_inner = (
        '<draw:page><draw:frame><draw:image xlink:href="Pictures/pic.png"/></draw:frame></draw:page>'
        '<draw:page><draw:frame><draw:image xlink:href="Pictures/pic.png"/></draw:frame></draw:page>'
    )
    odp_images: dict[str, tuple[bytes, str]] = {}
    odp = api.parse(_make_odf("odp", odp_inner, {"Pictures/pic.png": png}), filename="a.odp", images=odp_images)
    odp_pics = [e for e in iter_all_elements(odp.document) if e.kind is Kind.PICTURE]
    assert [p.image_ref for p in odp_pics] == [sha, sha]
    assert list(odp_images) == [sha]

    ods_inner = (
        '<table:table table:name="Sheet1"><table:table-row><table:table-cell office:value-type="string">'
        '<text:p>셀</text:p><draw:frame><draw:image xlink:href="Pictures/pic.png"/></draw:frame>'
        "</table:table-cell></table:table-row></table:table>"
    )
    ods_images: dict[str, tuple[bytes, str]] = {}
    ods = api.parse(_make_odf("ods", ods_inner, {"Pictures/pic.png": png}), filename="a.ods", images=ods_images)
    ods_pics = [e for e in iter_all_elements(ods.document) if e.kind is Kind.PICTURE]
    assert len(ods_pics) == 1
    assert ods_pics[0].image_ref is None
