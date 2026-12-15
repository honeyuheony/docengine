"""hwpx BinData 그림 추출(C2-2): 정상 추출·media_type 정규화·중복 참조·상한·없는/외부/손상/비래스터 그림 처리."""

from __future__ import annotations

import hashlib
import io
import struct
import zipfile
from pathlib import Path

import pytest
from external_inputs import corpus_root
from PIL import Image as PilImage

from docengine import api
from docengine.engines import EngineOptions, Limits
from docengine.errors import ErrorCode, ParseError
from docengine.model import Kind, iter_all_elements

HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HC = "http://www.hancom.co.kr/hwpml/2011/core"
OPF = "http://www.idpf.org/2007/opf/"
CORPUS = corpus_root()
FIXTURE_DIR = "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures"


def _make_png(width: int = 8, height: int = 6) -> bytes:
    buf = io.BytesIO()
    PilImage.new("RGB", (width, height), (20, 100, 200)).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpg(width: int = 8, height: int = 6) -> bytes:
    buf = io.BytesIO()
    PilImage.new("RGB", (width, height), (200, 80, 40)).save(buf, format="JPEG")
    return buf.getvalue()


def _build_hwpx(
    pic_refs: list[str],
    manifest_items: list[tuple[str, str, str, str | None]],
    binaries: dict[str, bytes],
) -> bytes:
    pics = "".join(
        f'<hp:p><hp:run><hp:pic id="{i}"><hc:img binaryItemIDRef="{ref}"/></hp:pic></hp:run></hp:p>'
        for i, ref in enumerate(pic_refs, 1)
    )
    section = f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}" xmlns:hc="{HC}">{pics}</hs:sec>'
    items_xml = "".join(
        f'<opf:item id="{item_id}" href="{href}" media-type="{media_type}"'
        + (f' isEmbeded="{embedded}"' if embedded is not None else "")
        + "/>"
        for item_id, href, media_type, embedded in manifest_items
    )
    hpf = f'<opf:package xmlns:opf="{OPF}"><opf:manifest>{items_xml}</opf:manifest></opf:package>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/content.hpf", hpf)
        archive.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
        archive.writestr("Contents/section0.xml", section)
        for path, payload in binaries.items():
            archive.writestr(path, payload)
    return buf.getvalue()


def test_hwpx_extracts_raster_bindata_normalizes_jpg_and_reuses_ref() -> None:
    png = _make_png()
    jpg = _make_jpg()
    data = _build_hwpx(
        pic_refs=["img1", "img2", "img1"],
        manifest_items=[
            ("img1", "BinData/image1.png", "image/png", "1"),
            ("img2", "BinData/image2.jpg", "image/jpg", "1"),
        ],
        binaries={"BinData/image1.png": png, "BinData/image2.jpg": jpg},
    )
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(data, filename="pics.hwpx", images=images)

    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert len(pics) == 3
    png_sha = hashlib.sha256(png).hexdigest()
    jpg_sha = hashlib.sha256(jpg).hexdigest()
    assert [p.image_ref for p in pics] == [png_sha, jpg_sha, png_sha]
    assert set(images) == {png_sha, jpg_sha}
    assert images[png_sha] == (png, "image/png")
    assert images[jpg_sha] == (jpg, "image/jpeg")


def test_hwpx_skips_missing_external_corrupt_and_non_raster_without_failing() -> None:
    png = _make_png()
    data = _build_hwpx(
        pic_refs=["missing_id", "missing_file", "ext_url", "ext_flag", "traversal", "corrupt_img", "wmf_img", "ok"],
        manifest_items=[
            ("missing_file", "BinData/nope.png", "image/png", "1"),
            ("ext_url", "http://evil.example/pic.png", "image/png", "1"),
            ("ext_flag", "BinData/linked.png", "image/png", "0"),
            ("traversal", "../secret.png", "image/png", "1"),
            ("corrupt_img", "BinData/broken.png", "image/png", "1"),
            ("wmf_img", "BinData/vector.wmf", "image/wmf", "1"),
            ("ok", "BinData/ok.png", "image/png", "1"),
        ],
        binaries={
            "BinData/linked.png": png,
            "BinData/broken.png": b"not-a-valid-image",
            "BinData/vector.wmf": b"\xd7\xcd\xc6\x9a" + b"\x00" * 32,
            "BinData/ok.png": png,
        },
    )
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(data, filename="edge.hwpx", images=images)

    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert len(pics) == 8
    ok_sha = hashlib.sha256(png).hexdigest()
    assert [p.image_ref for p in pics] == [None, None, None, None, None, None, None, ok_sha]
    assert list(images) == [ok_sha]


def test_hwpx_skips_corrupt_zip_crc_on_bindata_without_failing() -> None:
    png = _make_png()
    jpg = _make_jpg()
    raw_zip = bytearray(
        _build_hwpx(
            pic_refs=["badcrc", "ok"],
            manifest_items=[
                ("badcrc", "BinData/bad.png", "image/png", "1"),
                ("ok", "BinData/ok.jpg", "image/jpg", "1"),
            ],
            binaries={"BinData/bad.png": png, "BinData/ok.jpg": jpg},
        )
    )
    # BinData/bad.png의 압축 페이로드 바이트를 변조해 압축 해제·CRC 오류를 만든다.
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        info = zf.getinfo("BinData/bad.png")
        name_len, extra_len = struct.unpack_from("<HH", raw_zip, info.header_offset + 26)
        payload_offset = info.header_offset + 30 + name_len + extra_len
    raw_zip[payload_offset] ^= 0xFF
    raw_zip[payload_offset + 1] ^= 0xFF

    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(bytes(raw_zip), filename="badcrc.hwpx", images=images)
    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert len(pics) == 2
    ok_sha = hashlib.sha256(jpg).hexdigest()
    assert [p.image_ref for p in pics] == [None, ok_sha]
    assert list(images) == [ok_sha]


def test_hwpx_bindata_respects_expanded_bytes_limit() -> None:
    # HWPX 기본 상한처럼 max_zip_expanded_bytes > 그림 크기 > max_expanded_bytes일 때 read_zip_member가 막아야 한다.
    size = 1 << 20
    big_bmp = b"BM" + struct.pack("<I", size) + bytes((i * 37) & 0xFF for i in range(size - 6))
    data = _build_hwpx(
        pic_refs=["big"],
        manifest_items=[("big", "BinData/big.bmp", "image/bmp", "1")],
        binaries={"BinData/big.bmp": big_bmp},
    )
    limits = Limits(
        max_expanded_bytes=512 << 10,
        max_zip_expanded_bytes=16 << 20,
        max_records=10_000_000,
        max_pages=100,
        max_seconds=60.0,
    )
    with pytest.raises(ParseError) as caught:
        api.parse(data, filename="big.hwpx", options=EngineOptions(limits=limits))
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


@pytest.mark.corpus
@pytest.mark.parametrize(
    ("name", "expected_pics", "expected_unique_images"),
    [
        ("latex", 1, 1),
        ("noori", 4, 4),
        ("sample-5017", 2, 2),
        ("sample-5017-pics", 11, 1),
        ("shapepict-scaled", 2, 1),
    ],
)
def test_hwpx_corpus_picture_samples_populate_image_ref_matching_images(
    name: str, expected_pics: int, expected_unique_images: int
) -> None:
    path = Path(CORPUS) / FIXTURE_DIR / f"{name}.hwpx"
    assert path.is_file(), f"hwpx 표본 {path}이 없다"
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(path, images=images)

    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert len(pics) == expected_pics
    assert all(p.image_ref is not None and p.image_ref in images for p in pics)
    assert len(images) == expected_unique_images
    for ref, (raw, media_type) in images.items():
        assert hashlib.sha256(raw).hexdigest() == ref
        assert media_type in {"image/png", "image/jpeg", "image/bmp", "image/gif", "image/tiff", "image/webp"}
