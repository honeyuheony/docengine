"""hwpx BinData 그림 추출(C2-2): 정상 추출·media_type 정규화·중복 참조·상한·없는/외부/손상/비래스터 그림 처리."""

from __future__ import annotations

import hashlib
import io
import os
import struct
import zipfile
from pathlib import Path

import pytest
from external_inputs import corpus_root
from PIL import Image as PilImage

from docengine import api
from docengine.engines import Limits
from docengine.engines.hwpx import document as hwpx_doc
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode, Kind, iter_all_elements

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


def _patch_zip_declared_size(raw_zip: bytes, member_name: str, fake_size: int) -> bytes:
    """로컬 헤더와 중앙 디렉터리의 uncompressed size(file_size)를 fake_size로 위조한 ZIP을 만든다."""
    patched = bytearray(raw_zip)
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        info = zf.getinfo(member_name)
        local_off = info.header_offset
    # 로컬 파일 헤더 오프셋 +22: uncompressed size (uint32 LE)
    struct.pack_into("<I", patched, local_off + 22, fake_size)
    # 중앙 디렉터리에서 해당 파일명 항목을 찾아 오프셋 +24의 uncompressed size도 위조한다.
    target = member_name.encode("utf-8")
    pos = patched.find(b"PK\x01\x02")
    while pos != -1:
        name_len = struct.unpack_from("<H", patched, pos + 28)[0]
        if patched[pos + 46 : pos + 46 + name_len] == target:
            struct.pack_into("<I", patched, pos + 24, fake_size)
            break
        pos = patched.find(b"PK\x01\x02", pos + 4)
    return bytes(patched)


def test_hwpx_large_pictures_exceeding_xml_48mib_limit_succeed_under_default_limits() -> None:
    # 0.0.4에서 정상 변환되던 60MB(10MB JPEG 6장) 그림 큰 hwpx는 XML 48MiB 상한에 걸리지 않고 그림까지 추출한다.
    size = 10_000_000
    jpegs = {f"BinData/image{i}.jpg": b"\xff\xd8\xff\xe0" + os.urandom(size - 4) for i in range(6)}
    data = _build_hwpx(
        pic_refs=[f"img{i}" for i in range(6)],
        manifest_items=[(f"img{i}", f"BinData/image{i}.jpg", "image/jpg", "1") for i in range(6)],
        binaries=jpegs,
    )
    guard = LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    emitted: dict[str, tuple[bytes, str]] = {}
    tree = hwpx_doc.read_tree(data, guard=guard, emit_image=lambda ref, raw, mt: emitted.__setitem__(ref, (raw, mt)))
    # 그림 바이트는 XML 48MiB 계수기(guard.expanded_bytes)에 더해지지 않는다.
    assert guard.expanded_bytes < (1 << 20)
    assert len(emitted) == 6
    assert tree.body

    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(data, filename="big60mb.hwpx", images=images)
    pics = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.PICTURE]
    assert len(pics) == 6
    assert len(images) == 6
    for idx, pic in enumerate(pics):
        expected_sha = hashlib.sha256(jpegs[f"BinData/image{idx}.jpg"]).hexdigest()
        assert pic.image_ref == expected_sha
        assert expected_sha in images


def test_hwpx_picture_budget_skips_oversized_declared_and_spoofed_without_failing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    budget = 500 << 10
    monkeypatch.setattr(hwpx_doc, "_MAX_PICTURE_BYTES", budget)

    # 1) 누적 그림 예산(500KiB): 첫 300KiB 그림은 통과하고, 남은 200KiB를 넘는 둘째 300KiB 그림은 선언 선검사로 생략하며,
    #    남은 예산에 들어오는 셋째 작은 그림과 본문은 정상 추출한다.
    each_size = 300 << 10
    bmp1 = b"BM" + struct.pack("<I", each_size) + bytes((i * 37) & 0xFF for i in range(each_size - 6))
    bmp2 = b"BM" + struct.pack("<I", each_size) + bytes((i * 53 + 1) & 0xFF for i in range(each_size - 6))
    small_png = _make_png()
    declared_hwpx = _build_hwpx(
        pic_refs=["first", "over", "small"],
        manifest_items=[
            ("first", "BinData/first.bmp", "image/bmp", "1"),
            ("over", "BinData/over.bmp", "image/bmp", "1"),
            ("small", "BinData/small.png", "image/png", "1"),
        ],
        binaries={"BinData/first.bmp": bmp1, "BinData/over.bmp": bmp2, "BinData/small.png": small_png},
    )
    limits = Limits(
        max_expanded_bytes=512 << 10,
        max_zip_expanded_bytes=16 << 20,
        max_records=10_000_000,
        max_pages=100,
        max_seconds=60.0,
    )
    emitted: dict[str, tuple[bytes, str]] = {}
    guard = LimitGuard(limits)
    tree = hwpx_doc.read_tree(
        declared_hwpx, guard=guard, emit_image=lambda ref, raw, mt: emitted.__setitem__(ref, (raw, mt))
    )
    pics = [node for sec in tree.body for node in sec.children if node.kind is Kind.PICTURE]
    bmp1_sha = hashlib.sha256(bmp1).hexdigest()
    small_sha = hashlib.sha256(small_png).hexdigest()
    assert [p.image_ref for p in pics] == [bmp1_sha, None, small_sha]
    assert set(emitted) == {bmp1_sha, small_sha}
    assert guard.expanded_bytes < (64 << 10)

    # 2) 실제 ZIP에서 선언 크기를 100B로 위조한 600KiB 그림도 문서 전체를 실패시키지 않고 그림만 생략한다.
    big_size = 600 << 10
    big_bmp = b"BM" + struct.pack("<I", big_size) + bytes((i * 37) & 0xFF for i in range(big_size - 6))
    spoofed_base = _build_hwpx(
        pic_refs=["spoofed", "small"],
        manifest_items=[
            ("spoofed", "BinData/spoofed.bmp", "image/bmp", "1"),
            ("small", "BinData/small.png", "image/png", "1"),
        ],
        binaries={"BinData/spoofed.bmp": big_bmp, "BinData/small.png": small_png},
    )
    spoofed_hwpx = _patch_zip_declared_size(spoofed_base, "BinData/spoofed.bmp", 100)
    spoofed_emitted: dict[str, tuple[bytes, str]] = {}
    spoofed_tree = hwpx_doc.read_tree(
        spoofed_hwpx,
        guard=LimitGuard(limits),
        emit_image=lambda ref, raw, mt: spoofed_emitted.__setitem__(ref, (raw, mt)),
    )
    spoofed_pics = [node for sec in spoofed_tree.body for node in sec.children if node.kind is Kind.PICTURE]
    assert [p.image_ref for p in spoofed_pics] == [None, small_sha]

    # 3) ZIP 구현이 선언 크기에서 자르지 않고 실제 600KiB를 그대로 흘려보내는 경우에도
    #    _PictureStore._read_member의 스트리밍 예산 초과 분기가 즉시 멈추고 None을 돌려준다.
    class _OversizedStreamArchive:
        def getinfo(self, name: str) -> zipfile.ZipInfo:
            info = zipfile.ZipInfo(name)
            info.file_size = 100
            return info

        def open(self, info: zipfile.ZipInfo) -> io.BytesIO:
            return io.BytesIO(big_bmp)

    store = hwpx_doc._PictureStore(
        _OversizedStreamArchive(),  # type: ignore[arg-type]
        frozenset({"BinData/spoofed.bmp"}),
        LimitGuard(limits),
        {"spoofed": hwpx_doc._ManifestItem("BinData/spoofed.bmp", False)},
        None,
    )
    assert store.resolve("spoofed") is None
    # 스트리밍 예산 초과 분기를 실제로 탔다면 누적 읽은 바이트가 예산을 넘는다(선언 선검사·ZIP_READ_ERRORS면 0).
    assert store._image_bytes > budget

    # 4) XML 자체는 여전히 max_expanded_bytes(512KiB) 초과 시 LIMIT_EXCEEDED로 차단된다.
    big_text = "가" * (200 << 10)
    big_xml = _build_hwpx(pic_refs=[], manifest_items=[], binaries={})
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(big_xml), "r") as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            if name == "Contents/section0.xml":
                dst.writestr(
                    name,
                    f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p><hp:run><hp:t>{big_text}</hp:t></hp:run></hp:p></hs:sec>',
                )
            else:
                dst.writestr(name, src.read(name))
    with pytest.raises(ParseError) as caught:
        hwpx_doc.read_tree(buf.getvalue(), guard=LimitGuard(limits))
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
    # images에는 image_ref가 가리키는 원본과 쪽이 쓰는 그림이 함께 있다(BMP 원본은 조판이 PNG로 바꿔 쪽에 싣는다).
    assert len({p.image_ref for p in pics}) == expected_unique_images
    hwp5_images: dict[str, tuple[bytes, str]] = {}
    hwp5 = api.parse(path.with_suffix(".hwp"), images=hwp5_images)
    package_images = sorted(name for name, _ in api.build_package(canonical, images) if name.startswith("images/"))
    assert package_images == sorted(
        name for name, _ in api.build_package(hwp5, hwp5_images) if name.startswith("images/")
    )
    assert len(package_images) == expected_unique_images
    for ref, (raw, media_type) in images.items():
        assert hashlib.sha256(raw).hexdigest() == ref
        assert media_type in {"image/png", "image/jpeg", "image/bmp", "image/gif", "image/tiff", "image/webp"}
