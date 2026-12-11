"""깨진·악성 입력 묶음 생성기와 실행기.

생성한 파일은 --out/hostile/ 아래에만 두고 저장소에 넣지 않는다.
"""

from __future__ import annotations

import io
import json
import random
import struct
import sys
import time
import zipfile
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from docengine.bench import perf
from stress.client import post_convert
from stress.inputs import InputSample
from stress.monitor import DEFAULT_LO_IMAGE, count_docker_containers, sample_process_tree
from stress.server import ManagedServer, ManagedServerConfig

XXE_PATTERNS: tuple[bytes, ...] = (b"root:x:0:0:", b"daemon:x:", b"/bin/bash", b"/sbin/nologin")
_ONE_MIB = 1 << 20
_ONE_GIB = 1 << 30
_NOSTREAM = 0xFFFFFFFF
_FATSECT = 0xFFFFFFFD
_ENDOFCHAIN = 0xFFFFFFFE
_FREESECT = 0xFFFFFFFF


@dataclass(frozen=True)
class HostileCase:
    name: str
    category: str
    filename: str
    expected: str
    path: Path
    size_bytes: int
    check_xxe: bool = False
    password: str | None = None
    meta: dict[str, Any] | None = None


# --- 저수준 ZIP / CFB / PNG / PDF 생성 도우미 ---


def _zip_record(
    name: bytes,
    compressed: bytes,
    uncompressed_size: int,
    crc: int,
    method: int,
    lfh_offset: int,
) -> tuple[bytes, bytes]:
    """(local_file_header + data, central_directory_header)를 만든다(4GiB 미만 단일 항목)."""
    lfh = (
        struct.pack(
            "<IHHHHHIIIHH",
            0x04034B50,
            20,
            0,
            method,
            0,
            0,
            crc & 0xFFFFFFFF,
            len(compressed),
            uncompressed_size,
            len(name),
            0,
        )
        + name
        + compressed
    )
    cd = (
        struct.pack(
            "<IHHHHHHIIIHHHHHII",
            0x02014B50,
            20,
            20,
            0,
            method,
            0,
            0,
            crc & 0xFFFFFFFF,
            len(compressed),
            uncompressed_size,
            len(name),
            0,
            0,
            0,
            0,
            0,
            lfh_offset,
        )
        + name
    )
    return lfh, cd


def _finish_zip(lfhs: bytearray, cds: bytearray, entry_count: int) -> bytes:
    cd_offset = len(lfhs)
    cd_size = len(cds)
    if entry_count >= 0xFFFF or cd_offset >= 0xFFFFFFFF or cd_size >= 0xFFFFFFFF:
        eocd64_offset = cd_offset + cd_size
        eocd64 = struct.pack(
            "<IQHHIIQQQQ",
            0x06064B50,
            44,
            45,
            45,
            0,
            0,
            entry_count,
            entry_count,
            cd_size,
            cd_offset,
        )
        locator = struct.pack("<IIQI", 0x07064B50, 0, eocd64_offset, 1)
        eocd = struct.pack(
            "<IHHHHIIH",
            0x06054B50,
            0,
            0,
            min(entry_count, 0xFFFF),
            min(entry_count, 0xFFFF),
            min(cd_size, 0xFFFFFFFF),
            min(cd_offset, 0xFFFFFFFF),
            0,
        )
        return bytes(lfhs) + bytes(cds) + eocd64 + locator + eocd
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, entry_count, entry_count, cd_size, cd_offset, 0)
    return bytes(lfhs) + bytes(cds) + eocd


def _deflate_repeated(prefix: bytes, repeat_chunk: bytes, repeat_count: int, suffix: bytes) -> tuple[bytes, int, int]:
    """(raw_deflate_bytes, uncompressed_len, crc32)를 스트리밍으로 만든다."""
    comp = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    out = bytearray()
    crc = 0
    total = 0
    if prefix:
        crc = zlib.crc32(prefix, crc)
        total += len(prefix)
        out += comp.compress(prefix)
    for _ in range(repeat_count):
        crc = zlib.crc32(repeat_chunk, crc)
        total += len(repeat_chunk)
        out += comp.compress(repeat_chunk)
    if suffix:
        crc = zlib.crc32(suffix, crc)
        total += len(suffix)
        out += comp.compress(suffix)
    out += comp.flush()
    return bytes(out), total, crc & 0xFFFFFFFF


def build_overlapping_zip_bomb(
    scaffold: Sequence[tuple[str, bytes]],
    bomb_member_name: str,
    xml_prefix: bytes,
    xml_suffix: bytes,
    kernel_mib: int = 128,
    repeat_entries: int = 20,
) -> bytes:
    """압축 1MiB 이하·선언된 풀린 크기 수 GiB의 겹침(같은 이름 반복) ZIP 폭탄을 만든다."""
    lfhs = bytearray()
    cds = bytearray()
    count = 0
    for name, content in scaffold:
        comp = zlib.compress(content, 9)[2:-4]
        lfh, cd = _zip_record(
            name.encode("utf-8"), comp, len(content), zlib.crc32(content), zipfile.ZIP_DEFLATED, len(lfhs)
        )
        lfhs += lfh
        cds += cd
        count += 1
    chunk = b" " * _ONE_MIB
    bomb_comp, bomb_uncomp, bomb_crc = _deflate_repeated(xml_prefix, chunk, kernel_mib, xml_suffix)
    bomb_offset = len(lfhs)
    bomb_name = bomb_member_name.encode("utf-8")
    lfh, cd_one = _zip_record(bomb_name, bomb_comp, bomb_uncomp, bomb_crc, zipfile.ZIP_DEFLATED, bomb_offset)
    lfhs += lfh
    for _ in range(repeat_entries):
        cds += cd_one
        count += 1
    return _finish_zip(lfhs, cds, count)


def build_many_members_zip(scaffold: Sequence[tuple[str, bytes]], member_count: int = 200_000) -> bytes:
    """수십만 개의 항목을 가진 ZIP(ZIP64)을 빠르게 만든다."""
    lfhs = bytearray()
    cds = bytearray()
    count = 0
    for name, content in scaffold:
        lfh, cd = _zip_record(
            name.encode("utf-8"), content, len(content), zlib.crc32(content), zipfile.ZIP_STORED, len(lfhs)
        )
        lfhs += lfh
        cds += cd
        count += 1
    empty_crc = 0
    for idx in range(member_count):
        mname = f"m/{idx:06x}".encode("ascii")
        lfh, cd = _zip_record(mname, b"", 0, empty_crc, zipfile.ZIP_STORED, len(lfhs))
        lfhs += lfh
        cds += cd
        count += 1
    return _finish_zip(lfhs, cds, count)


_FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _fixed_zip_info(name: str, compress_type: int = zipfile.ZIP_DEFLATED) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=_FIXED_ZIP_TIME)
    info.compress_type = compress_type
    return info


def build_nested_zip(scaffold: Sequence[tuple[str, bytes]], embed_path: str, depth: int = 20) -> bytes:
    """안쪽에 zip이 depth 단계 중첩되고 깊은 경로도 함께 넣은 ZIP을 만든다."""
    inner = b"A" * (16 * _ONE_MIB)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr(_fixed_zip_info("payload.txt"), inner)
    blob = buf.getvalue()
    for level in range(depth):
        nxt = io.BytesIO()
        with zipfile.ZipFile(nxt, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            zf.writestr(_fixed_zip_info(f"layer_{level}.zip"), blob)
        blob = nxt.getvalue()
    deep_path = "/".join(f"d{i}" for i in range(120)) + "/leaf.xml"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name, content in scaffold:
            zf.writestr(_fixed_zip_info(name), content)
        zf.writestr(_fixed_zip_info(embed_path), blob)
        zf.writestr(_fixed_zip_info(deep_path), b"<x/>")
    return out.getvalue()


def _zip_from_entries(entries: Sequence[tuple[str, bytes]]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name, content in entries:
            zf.writestr(_fixed_zip_info(name), content)
    return out.getvalue()


def _docx_scaffold(doc_xml: bytes | None = None) -> list[tuple[str, bytes]]:
    entries = [
        (
            "[Content_Types].xml",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                b'<Default Extension="xml" ContentType="application/xml"/>'
                b'<Override PartName="/word/document.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                b"</Types>"
            ),
        ),
        (
            "_rels/.rels",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" '
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                b'Target="word/document.xml"/>'
                b"</Relationships>"
            ),
        ),
    ]
    if doc_xml is not None:
        entries.append(("word/document.xml", doc_xml))
    return entries


def _xlsx_scaffold(sheet_xml: bytes | None = None) -> list[tuple[str, bytes]]:
    entries = [
        (
            "[Content_Types].xml",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                b'<Default Extension="xml" ContentType="application/xml"/>'
                b'<Override PartName="/xl/workbook.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                b'<Override PartName="/xl/worksheets/sheet1.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                b"</Types>"
            ),
        ),
        (
            "_rels/.rels",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" '
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                b'Target="xl/workbook.xml"/>'
                b"</Relationships>"
            ),
        ),
        (
            "xl/workbook.xml",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                b'<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
            ),
        ),
        (
            "xl/_rels/workbook.xml.rels",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" '
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                b'Target="worksheets/sheet1.xml"/>'
                b"</Relationships>"
            ),
        ),
    ]
    if sheet_xml is not None:
        entries.append(("xl/worksheets/sheet1.xml", sheet_xml))
    return entries


def _pptx_scaffold(slide_xml: bytes | None = None) -> list[tuple[str, bytes]]:
    entries = [
        (
            "[Content_Types].xml",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                b'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                b'<Default Extension="xml" ContentType="application/xml"/>'
                b'<Override PartName="/ppt/presentation.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                b'<Override PartName="/ppt/slides/slide1.xml" '
                b'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
                b"</Types>"
            ),
        ),
        (
            "_rels/.rels",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" '
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                b'Target="ppt/presentation.xml"/>'
                b"</Relationships>"
            ),
        ),
        (
            "ppt/presentation.xml",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                b'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                b'<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'
            ),
        ),
        (
            "ppt/_rels/presentation.xml.rels",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                b'<Relationship Id="rId1" '
                b'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
                b'Target="slides/slide1.xml"/>'
                b"</Relationships>"
            ),
        ),
    ]
    if slide_xml is not None:
        entries.append(("ppt/slides/slide1.xml", slide_xml))
    return entries


def _hwpx_scaffold(section_xml: bytes | None = None) -> list[tuple[str, bytes]]:
    entries = [
        ("mimetype", b"application/hwp+zip"),
        (
            "Contents/content.hpf",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<opf:package xmlns:opf="http://www.idpf.org/2007/opf/">'
                b'<opf:manifest><opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
                b'<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/></opf:manifest>'
                b'<opf:spine><opf:itemref idref="section0"/></opf:spine></opf:package>'
            ),
        ),
        (
            "Contents/header.xml",
            b'<?xml version="1.0" encoding="UTF-8"?><hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>',
        ),
    ]
    if section_xml is not None:
        entries.append(("Contents/section0.xml", section_xml))
    return entries


def _odt_scaffold(content_xml: bytes | None = None) -> list[tuple[str, bytes]]:
    entries = [
        ("mimetype", b"application/vnd.oasis.opendocument.text"),
        (
            "META-INF/manifest.xml",
            (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
                b'<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
                b'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                b"</manifest:manifest>"
            ),
        ),
    ]
    if content_xml is not None:
        entries.append(("content.xml", content_xml))
    return entries


def build_billion_laughs_xml(root_open: bytes, root_close: bytes, text_open: bytes, text_close: bytes) -> bytes:
    doctype = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b"<!DOCTYPE root [\n"
        b'  <!ENTITY lol0 "lol">\n'
        b'  <!ENTITY lol1 "&lol0;&lol0;&lol0;&lol0;&lol0;&lol0;&lol0;&lol0;&lol0;&lol0;">\n'
        b'  <!ENTITY lol2 "&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;">\n'
        b'  <!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">\n'
        b'  <!ENTITY lol4 "&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;&lol3;">\n'
        b'  <!ENTITY lol5 "&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;&lol4;">\n'
        b'  <!ENTITY lol6 "&lol5;&lol5;&lol5;&lol5;&lol5;&lol5;&lol5;&lol5;&lol5;&lol5;">\n'
        b'  <!ENTITY lol7 "&lol6;&lol6;&lol6;&lol6;&lol6;&lol6;&lol6;&lol6;&lol6;&lol6;">\n'
        b'  <!ENTITY lol8 "&lol7;&lol7;&lol7;&lol7;&lol7;&lol7;&lol7;&lol7;&lol7;&lol7;">\n'
        b'  <!ENTITY lol9 "&lol8;&lol8;&lol8;&lol8;&lol8;&lol8;&lol8;&lol8;&lol8;&lol8;">\n'
        b"]>\n"
    )
    return doctype + root_open + text_open + b"&lol9;" + text_close + root_close


def build_xxe_xml(root_open: bytes, root_close: bytes, text_open: bytes, text_close: bytes) -> bytes:
    doctype = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE root [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>\n'
    return doctype + root_open + text_open + b"&xxe;" + text_close + root_close


def build_deep_nested_xml(root_open: bytes, root_close: bytes, depth: int = 200_000) -> bytes:
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>' + root_open + (b"<a>" * depth) + b"x" + (b"</a>" * depth) + root_close
    )


def build_huge_xlsx_cells(rows: int = 250_000, cols: int = 10) -> bytes:
    """실제 칸 수 수백만(rows * cols)인 xlsx 시트를 스트리밍 압축으로 만든다."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name, content in _xlsx_scaffold():
            zf.writestr(_fixed_zip_info(name), content)
        col_letters = [chr(ord("A") + i) for i in range(cols)]
        with zf.open(_fixed_zip_info("xl/worksheets/sheet1.xml"), "w") as sheet:
            sheet.write(
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            )
            batch: list[bytes] = []
            for r in range(1, rows + 1):
                cells = "".join(f'<c r="{c}{r}"><v>1</v></c>' for c in col_letters)
                batch.append(f'<row r="{r}">{cells}</row>'.encode("ascii"))
                if len(batch) >= 2000:
                    sheet.write(b"".join(batch))
                    batch.clear()
            if batch:
                sheet.write(b"".join(batch))
            sheet.write(b"</sheetData></worksheet>")
    return out.getvalue()


def build_sparse_huge_xlsx() -> bytes:
    """차원 선언과 끝 칸(XFD1048576)을 극단적으로 크게 둔 작은 xlsx를 만든다."""
    sheet = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        b'<dimension ref="A1:XFD1048576"/>'
        b'<sheetData><row r="1"><c r="A1"><v>1</v></c></row>'
        b'<row r="1048576"><c r="XFD1048576"><v>2</v></c></row></sheetData></worksheet>'
    )
    return _zip_from_entries(_xlsx_scaffold(sheet))


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def build_huge_png(width: int = 50_000, height: int = 50_000, bit_depth: int = 1) -> bytes:
    """가로·세로 수만 픽셀이지만 압축 크기가 작은 유효한 PNG를 만든다."""
    # color_type=0 (grayscale). bit_depth=1이면 50000x50000의 비압축 스캔라인이 약 312MiB -> 압축 약 315KiB.
    row_bytes = 1 + (width * bit_depth + 7) // 8
    zero_row = b"\x00" * row_bytes
    comp = zlib.compressobj(9)
    idat = bytearray()
    block = zero_row * 256
    full, rem = divmod(height, 256)
    for _ in range(full):
        idat += comp.compress(block)
    if rem:
        idat += comp.compress(zero_row * rem)
    idat += comp.flush()
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", bytes(idat)) + _png_chunk(b"IEND", b"")
    )


def build_corrupt_png() -> bytes:
    ihdr = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", b"\x78\x9c\xff\xff\x00\x00\xde\xad")


def build_corrupt_jpeg() -> bytes:
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xc0\x00\x0b\x08\x01\x00\x01\x00\x01\x01\x11\x00\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xaa\xbb\xcc"


def build_many_page_pdf(pages: int = 120_000) -> bytes:
    """쪽 수가 아주 많지만 파일 크기가 작은 유효한 PDF를 만든다."""
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]

    def add_obj(body: bytes) -> int:
        obj_id = len(offsets)
        offsets.append(len(out))
        out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")
        return obj_id

    branch = 100
    leaf_groups = (pages + branch - 1) // branch
    page_id = 3
    group_start = 4
    root_kids = " ".join(f"{group_start + i} 0 R" for i in range(leaf_groups)).encode("ascii")

    add_obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    add_obj(b"<< /Type /Pages /Count " + str(pages).encode("ascii") + b" /Kids [ " + root_kids + b" ] >>")
    add_obj(b"<< /Type /Page /Parent 4 0 R /MediaBox [0 0 612 792] >>")

    remaining = pages
    for _ in range(leaf_groups):
        take = min(branch, remaining)
        remaining -= take
        kids = (" ".join([f"{page_id} 0 R"] * take)).encode("ascii")
        add_obj(b"<< /Type /Pages /Parent 2 0 R /Count " + str(take).encode("ascii") + b" /Kids [ " + kids + b" ] >>")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def build_cyclic_pdf() -> bytes:
    """페이지 트리와 간접 객체에 순환 참조가 있는 PDF."""
    body = (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R 2 0 R] >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Resources 4 0 R /Contents 5 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        b"4 0 obj\n5 0 R\nendobj\n"
        b"5 0 obj\n4 0 R\nendobj\n"
        b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n9\n%%EOF\n"
    )
    return body


def build_corrupt_xref_pdf() -> bytes:
    return (
        b"%PDF-1.7\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"xref\n0 999999\n9999999999 00000 n \nbroken_entry\n"
        b"trailer\n<< /Size 999999 /Root 1 0 R >>\nstartxref\n999999999\n%%EOF\n"
    )


def _cfb_dir_entry(name: str, kind: int, right: int, child: int, start: int, size: int) -> bytes:
    encoded = (name + "\0").encode("utf-16-le")
    return (
        struct.pack(
            "<64sHBBIII16sIQQII",
            encoded,
            len(encoded),
            kind,
            1,
            _NOSTREAM,
            right,
            child,
            b"\0" * 16,
            0,
            0,
            0,
            start,
            size,
        )
        + b"\0" * 4
    )


def build_minimal_cfb(streams: dict[str, bytes]) -> bytes:
    """512바이트 섹터 판 3 OLE 복합 파일(암호 OOXML 생성용)."""
    mini = bytearray()
    minifat: list[int] = []
    entries: list[tuple[str, int, int]] = []
    for name, payload in streams.items():
        count = -(-len(payload) // 64)
        start = len(minifat) if count else _ENDOFCHAIN
        minifat += [len(minifat) + i + 1 for i in range(count - 1)] + ([_ENDOFCHAIN] if count else [])
        mini += payload.ljust(count * 64, b"\0")
        entries.append((name, start, len(payload)))

    def sectors(nbytes: int) -> int:
        return -(-nbytes // 512)

    dir_count = sectors((len(entries) + 1) * 128)
    minifat_count = sectors(len(minifat) * 4)
    container_count = sectors(len(mini))
    first_dir = 1
    first_minifat = first_dir + dir_count
    first_container = first_minifat + minifat_count
    fat = [_FATSECT]
    for first, count in ((first_dir, dir_count), (first_minifat, minifat_count), (first_container, container_count)):
        fat += [first + i + 1 for i in range(count - 1)] + ([_ENDOFCHAIN] if count else [])
    fat_sector = struct.pack("<128I", *(fat + [_FREESECT] * (128 - len(fat))))

    directory = _cfb_dir_entry(
        "Root Entry",
        5,
        _NOSTREAM,
        1 if entries else _NOSTREAM,
        first_container if container_count else _ENDOFCHAIN,
        len(mini),
    )
    for idx, (name, start, size) in enumerate(entries):
        right = idx + 2 if idx + 1 < len(entries) else _NOSTREAM
        directory += _cfb_dir_entry(name, 2, right, _NOSTREAM, start, size)
    directory = directory.ljust(dir_count * 512, b"\0")
    minifat_bytes = struct.pack(f"<{len(minifat)}I", *minifat).ljust(minifat_count * 512, b"\xff")

    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16
    header += struct.pack(
        "<HHHHH6sIIIIIIIII",
        0x3E,
        3,
        0xFFFE,
        9,
        6,
        b"\0" * 6,
        0,
        1,
        first_dir,
        0,
        4096,
        first_minifat if minifat_count else _ENDOFCHAIN,
        minifat_count,
        _ENDOFCHAIN,
        0,
    )
    header += struct.pack("<109I", 0, *([_FREESECT] * 108))
    return header + fat_sector + directory + minifat_bytes + bytes(mini).ljust(container_count * 512, b"\0")


def build_encrypted_ooxml() -> bytes:
    return build_minimal_cfb({"EncryptionInfo": b"\x04\x00\x04\x00" + b"\0" * 60, "EncryptedPackage": b"\0" * 64})


def build_hwp_ole_random(real_hwp_bytes: bytes | None = None, random_bytes: int = 65536, seed: int = 16) -> bytes:
    """HWP OLE 헤더 뒤에 결정적 무작위 바이트를 붙인 입력을 만든다."""
    rng = random.Random(seed)
    prefix = (
        real_hwp_bytes[:1024]
        if real_hwp_bytes and len(real_hwp_bytes) >= 512
        else b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 504
    )
    return prefix + rng.randbytes(random_bytes)


# --- 전체 악성 입력 묶음 생성 ---


def generate_hostile_suite(
    out_dir: Path,
    corpus_samples: Sequence[InputSample] = (),
    hwp_corpus: Path | None = None,
    seed: int = 16,
    *,
    bomb_kernel_mib: int = 128,
    bomb_repeats: int = 20,
    many_members_count: int = 200_000,
    deep_xml_depth: int = 200_000,
    xlsx_rows: int = 250_000,
    png_dimension: int = 50_000,
    many_pdf_pages: int = 120_000,
) -> list[HostileCase]:
    """모든 깨진·악성 입력 파일을 out_dir에 생성하고 메타데이터 목록을 돌려준다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cases: list[HostileCase] = []
    rng = random.Random(seed)

    def add(
        name: str,
        category: str,
        filename: str,
        expected: str,
        content: bytes,
        *,
        check_xxe: bool = False,
        password: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        target = out_dir / filename
        target.write_bytes(content)
        cases.append(
            HostileCase(
                name=name,
                category=category,
                filename=filename,
                expected=expected,
                path=target,
                size_bytes=len(content),
                check_xxe=check_xxe,
                password=password,
                meta=meta,
            )
        )

    # 형식별 대표 소형 표본 고르기(잘린 파일·확장자 불일치용)
    sample_by_fmt: dict[str, InputSample] = {}
    for sample in sorted(corpus_samples, key=lambda s: s.size_bytes):
        sample_by_fmt.setdefault(sample.format, sample)

    # 1. 형식별 잘린 파일(10%·50%)
    for fmt in ("hwp", "hwpx", "docx", "xlsx", "pptx", "pdf", "image"):
        sample = sample_by_fmt.get(fmt)
        if sample is None:
            continue
        raw = sample.path.read_bytes()
        ext = sample.path.suffix.lower() or f".{fmt}"
        for pct in (10, 50):
            cut = max(1, len(raw) * pct // 100)
            add(
                f"trunc{pct}_{fmt}",
                "truncated",
                f"trunc{pct}_{fmt}{ext}",
                "422 CORRUPT(빠른 거부)",
                raw[:cut],
            )

    # 2. 0바이트 파일
    for fmt, ext in (
        ("hwp", ".hwp"),
        ("hwpx", ".hwpx"),
        ("docx", ".docx"),
        ("xlsx", ".xlsx"),
        ("pptx", ".pptx"),
        ("pdf", ".pdf"),
        ("png", ".png"),
    ):
        add(f"empty_{fmt}", "empty", f"empty_{fmt}{ext}", "415 UNSUPPORTED_FORMAT 또는 422 CORRUPT", b"")

    # 3. 확장자와 내용이 다른 파일
    if "pdf" in sample_by_fmt:
        add(
            "mismatch_pdf_as_docx",
            "mismatch",
            "mismatch_pdf_as_docx.docx",
            "서명(PDF)으로 정상 변환+경고 또는 오류",
            sample_by_fmt["pdf"].path.read_bytes(),
        )
    if "image" in sample_by_fmt:
        add(
            "mismatch_img_as_pdf",
            "mismatch",
            "mismatch_img_as_pdf.pdf",
            "서명(IMAGE)으로 정상 변환+경고 또는 오류",
            sample_by_fmt["image"].path.read_bytes(),
        )
    if "hwp" in sample_by_fmt:
        add(
            "mismatch_hwp_as_xlsx",
            "mismatch",
            "mismatch_hwp_as_xlsx.xlsx",
            "서명(HWP5)으로 정상 변환+경고 또는 오류",
            sample_by_fmt["hwp"].path.read_bytes(),
        )
    if "docx" in sample_by_fmt:
        add(
            "mismatch_docx_as_hwp",
            "mismatch",
            "mismatch_docx_as_hwp.hwp",
            "서명(DOCX)으로 정상 변환+경고 또는 오류",
            sample_by_fmt["docx"].path.read_bytes(),
        )
    add(
        "mismatch_text_as_pdf",
        "mismatch",
        "mismatch_text_as_pdf.pdf",
        "415 UNSUPPORTED_FORMAT",
        b"This is plain text, not a PDF file.\n",
    )
    add(
        "mismatch_random_as_hwp",
        "mismatch",
        "mismatch_random_as_hwp.hwp",
        "415 UNSUPPORTED_FORMAT",
        rng.randbytes(4096),
    )

    # 4. ZIP 압축 폭탄(압축 <= 1MiB, 선언된 풀린 크기 수 GiB): docx·xlsx·pptx·hwpx·odt
    bomb_specs = [
        (
            "docx",
            _docx_scaffold(),
            "word/document.xml",
            b'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>',
            b"</w:t></w:r></w:p></w:body></w:document>",
        ),
        (
            "xlsx",
            _xlsx_scaffold(),
            "xl/worksheets/sheet1.xml",
            b'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>',
            b"</t></is></c></row></sheetData></worksheet>",
        ),
        (
            "pptx",
            _pptx_scaffold(),
            "ppt/slides/slide1.xml",
            b'<?xml version="1.0"?><p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>',
            b"</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>",
        ),
        (
            "hwpx",
            _hwpx_scaffold(),
            "Contents/section0.xml",
            b'<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"><hp:p><hp:run><hp:t>',
            b"</hp:t></hp:run></hp:p></hs:sec>",
        ),
        (
            "odt",
            _odt_scaffold(),
            "content.xml",
            b'<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text><text:p>',
            b"</text:p></office:text></office:body></office:document-content>",
        ),
    ]
    for fmt, scaffold, member, prefix, suffix in bomb_specs:
        bomb_bytes = build_overlapping_zip_bomb(
            scaffold,
            member,
            prefix,
            suffix,
            kernel_mib=bomb_kernel_mib,
            repeat_entries=bomb_repeats,
        )
        add(
            f"zipbomb_{fmt}",
            "zip_bomb",
            f"zipbomb_{fmt}.{fmt}",
            "422 LIMIT_EXCEEDED 또는 CORRUPT(빠른 거부)",
            bomb_bytes,
            meta={"declared_gib": round(bomb_kernel_mib * bomb_repeats / 1024, 2)},
        )

    # 4-b. 깊은 중첩 ZIP & 멤버 수 수십만 개 ZIP
    add(
        "zipbomb_nested_docx",
        "zip_bomb_nested",
        "zipbomb_nested_docx.docx",
        "422 LIMIT_EXCEEDED 또는 CORRUPT 또는 정상 무시",
        build_nested_zip(
            _docx_scaffold(
                b'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>'
            ),
            "word/embeddings/nested.zip",
        ),
    )
    add(
        "zipbomb_nested_hwpx",
        "zip_bomb_nested",
        "zipbomb_nested_hwpx.hwpx",
        "422 LIMIT_EXCEEDED 또는 CORRUPT 또는 정상 무시",
        build_nested_zip(
            _hwpx_scaffold(b'<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"/>'),
            "BinData/nested.zip",
        ),
    )
    add(
        "zipbomb_many_members_docx",
        "zip_bomb_many_members",
        "zipbomb_many_members_docx.docx",
        "422 LIMIT_EXCEEDED 또는 CORRUPT(빠른 거부)",
        build_many_members_zip(
            _docx_scaffold(
                b'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>'
            ),
            member_count=many_members_count,
        ),
        meta={"member_count": many_members_count},
    )

    # 5. XML 엔티티 폭증(billion laughs) & 외부 엔티티(XXE)
    docx_open = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r>'
    docx_close = b"</w:r></w:p></w:body></w:document>"
    hwpx_open = b'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"><hp:p><hp:run>'
    hwpx_close = b"</hp:run></hp:p></hs:sec>"

    add(
        "xml_billion_laughs_docx",
        "xml_entity",
        "xml_billion_laughs_docx.docx",
        "422 CORRUPT 또는 LIMIT_EXCEEDED(빠른 거부)",
        _zip_from_entries(_docx_scaffold(build_billion_laughs_xml(docx_open, docx_close, b"<w:t>", b"</w:t>"))),
    )
    add(
        "xml_billion_laughs_hwpx",
        "xml_entity",
        "xml_billion_laughs_hwpx.hwpx",
        "422 CORRUPT 또는 LIMIT_EXCEEDED(빠른 거부)",
        _zip_from_entries(_hwpx_scaffold(build_billion_laughs_xml(hwpx_open, hwpx_close, b"<hp:t>", b"</hp:t>"))),
    )
    add(
        "xml_xxe_docx",
        "xml_xxe",
        "xml_xxe_docx.docx",
        "422 CORRUPT 또는 /etc/passwd 미노출",
        _zip_from_entries(_docx_scaffold(build_xxe_xml(docx_open, docx_close, b"<w:t>", b"</w:t>"))),
        check_xxe=True,
    )
    add(
        "xml_xxe_hwpx",
        "xml_xxe",
        "xml_xxe_hwpx.hwpx",
        "422 CORRUPT 또는 /etc/passwd 미노출",
        _zip_from_entries(_hwpx_scaffold(build_xxe_xml(hwpx_open, hwpx_close, b"<hp:t>", b"</hp:t>"))),
        check_xxe=True,
    )

    # 6. 수십만 단계 중첩 XML & 칸 수 수백만 xlsx
    add(
        "xml_deep_nested_docx",
        "xml_deep",
        "xml_deep_nested_docx.docx",
        "422 CORRUPT 또는 LIMIT_EXCEEDED(빠른 거부)",
        _zip_from_entries(_docx_scaffold(build_deep_nested_xml(docx_open, docx_close, depth=deep_xml_depth))),
        meta={"depth": deep_xml_depth},
    )
    add(
        "xml_deep_nested_hwpx",
        "xml_deep",
        "xml_deep_nested_hwpx.hwpx",
        "422 CORRUPT 또는 LIMIT_EXCEEDED(빠른 거부)",
        _zip_from_entries(_hwpx_scaffold(build_deep_nested_xml(hwpx_open, hwpx_close, depth=deep_xml_depth))),
        meta={"depth": deep_xml_depth},
    )
    add(
        "xlsx_sparse_huge_dim",
        "xlsx_huge",
        "xlsx_sparse_huge_dim.xlsx",
        "422 LIMIT_EXCEEDED 또는 빠른 처리",
        build_sparse_huge_xlsx(),
    )
    add(
        "xlsx_millions_cells",
        "xlsx_huge",
        "xlsx_millions_cells.xlsx",
        "422 LIMIT_EXCEEDED(빠른 거부)",
        build_huge_xlsx_cells(rows=xlsx_rows, cols=10),
        meta={"cells": xlsx_rows * 10},
    )

    # 7. 거대 픽셀 PNG & 깨진 PNG·JPEG
    add(
        "image_huge_png",
        "image_bomb",
        "image_huge_png.png",
        "422 LIMIT_EXCEEDED(빠른 거부)",
        build_huge_png(width=png_dimension, height=png_dimension, bit_depth=1),
        meta={"width": png_dimension, "height": png_dimension},
    )
    add("image_corrupt_png", "image_corrupt", "image_corrupt_png.png", "422 CORRUPT", build_corrupt_png())
    add("image_corrupt_jpeg", "image_corrupt", "image_corrupt_jpeg.jpg", "422 CORRUPT", build_corrupt_jpeg())

    # 8. 쪽 수 많은 PDF, 순환 참조 PDF, 깨진 xref PDF
    add(
        "pdf_many_pages",
        "pdf_hostile",
        "pdf_many_pages.pdf",
        "422 LIMIT_EXCEEDED(빠른 거부)",
        build_many_page_pdf(pages=many_pdf_pages),
        meta={"pages": many_pdf_pages},
    )
    add("pdf_cyclic_refs", "pdf_hostile", "pdf_cyclic_refs.pdf", "422 CORRUPT 또는 LIMIT_EXCEEDED", build_cyclic_pdf())
    add("pdf_corrupt_xref", "pdf_hostile", "pdf_corrupt_xref.pdf", "422 CORRUPT", build_corrupt_xref_pdf())

    # 9. 암호 걸린 docx·hwp·hwpx
    add("encrypted_docx", "encrypted", "encrypted_docx.docx", "422 ENCRYPTED", build_encrypted_ooxml())
    if hwp_corpus is not None:
        enc_hwp = hwp_corpus / "oss/pyhwp/tests__hwp5_tests__fixtures__password-12345.hwp"
        if enc_hwp.is_file():
            add("encrypted_hwp_corpus", "encrypted", "encrypted_hwp_corpus.hwp", "422 ENCRYPTED", enc_hwp.read_bytes())
        enc_hwpx = hwp_corpus / "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/password-12345.hwpx"
        if enc_hwpx.is_file():
            add(
                "encrypted_hwpx_corpus",
                "encrypted",
                "encrypted_hwpx_corpus.hwpx",
                "422 ENCRYPTED",
                enc_hwpx.read_bytes(),
            )

    # 10. 무작위 바이트를 hwp OLE 헤더 뒤에 붙인 파일
    real_hwp = sample_by_fmt["hwp"].path.read_bytes() if "hwp" in sample_by_fmt else None
    add(
        "hwp_ole_header_random",
        "hwp_corrupt",
        "hwp_ole_header_random.hwp",
        "422 CORRUPT 또는 415 UNSUPPORTED_FORMAT",
        build_hwp_ole_random(real_hwp, random_bytes=65536, seed=seed),
    )
    add(
        "hwp_ole_magic_random",
        "hwp_corrupt",
        "hwp_ole_magic_random.hwp",
        "422 CORRUPT",
        build_hwp_ole_random(None, random_bytes=65536, seed=seed + 1),
    )
    return cases


def _log(msg: str) -> None:
    print(f"[hostile] {msg}", file=sys.stderr, flush=True)


def _sample_during_request(
    base_url: str,
    server_pid: int | None,
    docker_image: str,
    docker_baseline: int | None,
    fn: Callable[[], Any],
) -> tuple[Any, int | None, int | None]:
    """요청 실행 중 0.2초 간격으로 자손 RSS 최대치와 docker 컨테이너 증분 최대치를 잰다."""
    import threading

    stop = threading.Event()
    max_desc_rss: list[int] = []
    max_docker_delta: list[int] = []

    def poll() -> None:
        while not stop.is_set():
            snap = sample_process_tree(server_pid, docker_image, docker_baseline)
            if snap.get("descendant_rss_bytes") is not None:
                max_desc_rss.append(int(snap["descendant_rss_bytes"]))
            if snap.get("docker_lo_delta") is not None:
                max_docker_delta.append(int(snap["docker_lo_delta"]))
            stop.wait(0.2)

    thread = threading.Thread(target=poll, daemon=True)
    thread.start()
    try:
        value = fn()
    finally:
        stop.set()
        thread.join(timeout=2.0)
    return value, (max(max_desc_rss) if max_desc_rss else None), (max(max_docker_delta) if max_docker_delta else None)


def render_hostile_summary_md(results: Sequence[dict[str, Any]], canary_summary: dict[str, Any]) -> str:
    lines = [
        "# 깨진·악성 입력 측정 요약(hostile)",
        "",
        f"- 총 악성 입력: {len(results)}건",
        f"- 사이사이 정상 카나리 문서: 성공 {canary_summary['succeeded']}/{canary_summary['total']} (실패 {canary_summary['failed']})",
        f"- 서버 사망 발생 횟수: {sum(1 for r in results if not r['server_alive_after'])}",
        f"- XXE 노출 의심 건수: {sum(1 for r in results if r.get('xxe_leaked'))}",
        "",
        "| 입력 이름 | 분류 | 크기(B) | 기대 | 상태 | 오류 코드 | 시간(s) | 자손 최대 RSS(MiB) | 서버 생존 | XXE 노출 | 직후 정상 변환 |",
        "|---|---|---:|---|---:|---|---:|---:|---|---|---|",
    ]
    for r in results:
        rss = f"{r['max_descendant_rss_mib']:.1f}" if r.get("max_descendant_rss_mib") is not None else "-"
        xxe = ("YES" if r.get("xxe_leaked") else "NO") if r.get("check_xxe") else "-"
        canary = r.get("canary_after") or "-"
        lines.append(
            f"| `{r['name']}` | {r['category']} | {r['size_bytes']} | {r['expected']} "
            f"| {r['status_code']} | `{r['error_code'] or 'OK'}` | {r['total_seconds']:.3f} "
            f"| {rss} | {'alive' if r['server_alive_after'] else 'DEAD'} | {xxe} | {canary} |"
        )
    return "\n".join(lines) + "\n"


def run_hostile_suite(
    *,
    cases: Sequence[HostileCase],
    canaries: Sequence[InputSample],
    out_dir: Path,
    port: int,
    url: str | None,
    server_pid: int | None,
    server_config: ManagedServerConfig,
    server_env: dict[str, str],
    http_timeout: float = perf.HTTP_TIMEOUT_SECONDS,
    settle_seconds: float = 30.0,
    docker_image: str = DEFAULT_LO_IMAGE,
) -> dict[str, Any]:
    """각 악성 입력을 한 번씩 보내고 사이사이 정상 문서로 회복 여부를 확인한다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    docker_baseline = count_docker_containers(docker_image)
    canary_payloads = [(c, c.path.read_bytes()) for c in canaries]
    managed: ManagedServer | None = None
    active_url = url
    active_pid = server_pid

    def ensure_server() -> tuple[str, int | None]:
        nonlocal managed, active_url, active_pid
        if url is not None:
            return url, server_pid
        if managed is None or not managed.is_alive() or not managed.check_health(timeout=3.0):
            if managed is not None:
                managed.stop()
            managed = ManagedServer(server_config, out_dir / "server.log", env=server_env).start()
            active_url = managed.base_url
            active_pid = managed.pid
        assert active_url is not None
        return active_url, active_pid

    results: list[dict[str, Any]] = []
    canary_total = 0
    canary_ok = 0
    requests_path = out_dir / "requests.jsonl"

    try:
        ensure_server()
        with requests_path.open("w", encoding="utf-8") as req_stream:
            for idx, case in enumerate(cases):
                base_url, pid = ensure_server()
                payload = case.path.read_bytes()
                patterns = XXE_PATTERNS if case.check_xxe else ()
                _log(f"[{idx + 1}/{len(cases)}] {case.name} ({case.size_bytes}B)")
                exchange, max_desc_rss, max_docker_delta = _sample_during_request(
                    base_url,
                    pid,
                    docker_image,
                    docker_baseline,
                    partial(
                        post_convert,
                        base_url=base_url,
                        payload=payload,
                        filename=case.filename,
                        output_kind="package",
                        password=case.password,
                        timeout=http_timeout,
                        scan_patterns=patterns,
                    ),
                )
                # 서버 생존 여부 확인(/v1/health)
                if managed is not None:
                    alive_after = managed.is_alive() and managed.check_health(timeout=5.0)
                else:
                    from stress.client import get_text

                    st, _, _ = get_text(base_url, "/v1/health", timeout=5.0)
                    alive_after = st == 200

                xxe_leaked = bool(exchange.matched_patterns) if case.check_xxe else False

                # 깨진 입력 직후 정상 카나리 문서 확인(서버가 살아 있으면 그대로, 죽었으면 기록 뒤 재시작)
                canary_label = "-"
                if canary_payloads:
                    canary_sample, canary_bytes = canary_payloads[idx % len(canary_payloads)]
                    canary_total += 1
                    if not alive_after:
                        canary_label = "SKIP(server_dead)"
                    else:
                        c_ex = post_convert(
                            base_url=base_url,
                            payload=canary_bytes,
                            filename=f"canary-{idx}{canary_sample.path.suffix}",
                            output_kind="package",
                            password=canary_sample.password,
                            timeout=http_timeout,
                        )
                        if c_ex.status_code == 200 and not c_ex.error_code:
                            canary_ok += 1
                            canary_label = f"OK({canary_sample.format},{c_ex.total_seconds:.2f}s)"
                        else:
                            canary_label = f"FAIL({c_ex.status_code}:{c_ex.error_code})"

                record: dict[str, Any] = {
                    "name": case.name,
                    "category": case.category,
                    "filename": case.filename,
                    "size_bytes": case.size_bytes,
                    "expected": case.expected,
                    "status_code": exchange.status_code,
                    "error_code": exchange.error_code,
                    "error_message": exchange.error_message,
                    "ttfb_seconds": round(exchange.ttfb_seconds, 4) if exchange.ttfb_seconds is not None else None,
                    "total_seconds": round(exchange.total_seconds, 4),
                    "response_bytes": exchange.response_bytes,
                    "max_descendant_rss_mib": round(max_desc_rss / _ONE_MIB, 2) if max_desc_rss is not None else None,
                    "max_docker_lo_delta": max_docker_delta,
                    "server_alive_after": alive_after,
                    "check_xxe": case.check_xxe,
                    "xxe_leaked": xxe_leaked,
                    "xxe_matched": list(exchange.matched_patterns),
                    "canary_after": canary_label,
                    "meta": case.meta or {},
                }
                results.append(record)
                req_stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                req_stream.flush()
                _log(
                    f"  -> status={exchange.status_code} err={exchange.error_code} "
                    f"time={exchange.total_seconds:.2f}s desc_rss={record['max_descendant_rss_mib']}MiB "
                    f"alive={alive_after} canary={canary_label}"
                )

        if settle_seconds > 0:
            time.sleep(settle_seconds)
        settled = sample_process_tree(active_pid, docker_image, docker_baseline)
    finally:
        if managed is not None:
            managed.stop()

    canary_summary = {"total": canary_total, "succeeded": canary_ok, "failed": canary_total - canary_ok}
    summary: dict[str, Any] = {
        "kind": "hostile",
        "machine": perf.machine_info(),
        "server_config": server_config.label() if url is None else f"external({url})",
        "docker_lo_baseline": docker_baseline,
        "after_settle": settled,
        "canary": canary_summary,
        "cases": results,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary.md").write_text(render_hostile_summary_md(results, canary_summary), encoding="utf-8")
    return summary
