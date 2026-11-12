"""REQ-ENG-002: 형식은 2절의 파일 서명으로 판별한다.

OLE 복합 파일 작성기 build_cfb와 ZIP 작성기 build_zip은 REQ-ENG-005 시험이 가져다 쓴다.
"""

import io
import os
import random
import struct
import zipfile
from pathlib import Path

import pytest
from test_req_eng_001_engine_interface import PDF_BYTES, FakePdfEngine

from docengine.engines import EngineOptions, EngineRegistry, detect, run
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import FormatCode

ENDOFCHAIN = 0xFFFFFFFE
FREESECT = 0xFFFFFFFF
NOSTREAM = 0xFFFFFFFF
FATSECT = 0xFFFFFFFD

DOCX_SAMPLE_DIR = Path("/home/kwh1019/proj/docengine/data/docx-sample")
PDF_SAMPLE_DIR = Path("/home/kwh1019/proj/docengine/data/odl-bench/pdfs")
#: 말뭉치 manifest.csv의 MIT 표본, 한글 5.0.3.2로 저장한 문서.
HWP_SAMPLE = "oss/rhwp/143E433F503322BD33.hwp"


def _dir_entry(name: str, kind: int, right: int, child: int, start: int, size: int) -> bytes:
    encoded = (name + "\0").encode("utf-16-le") if name else b""
    return struct.pack(
        "<64sHBBIII16sIQQII",
        encoded, len(encoded), kind, 1, NOSTREAM, right, child, b"\0" * 16, 0, 0, 0, start, size,
    ) + b"\0" * 4  # fmt: skip


def build_cfb(streams: dict[str, bytes]) -> bytes:
    """512바이트 섹터의 판 3 복합 파일. 모든 흐름을 4096바이트 미만으로 받아 미니 흐름에 둔다."""
    mini = bytearray()
    minifat: list[int] = []
    entries: list[tuple[str, int, int]] = []
    for name, payload in streams.items():
        assert len(payload) < 4096
        count = -(-len(payload) // 64)
        start = len(minifat) if count else ENDOFCHAIN
        minifat += [len(minifat) + i + 1 for i in range(count - 1)] + ([ENDOFCHAIN] if count else [])
        mini += payload.ljust(count * 64, b"\0")
        entries.append((name, start, len(payload)))

    def sectors(nbytes: int) -> int:
        return -(-nbytes // 512)

    dir_count = sectors((len(entries) + 1) * 128)
    minifat_count = sectors(len(minifat) * 4)
    container_count = sectors(len(mini))
    first_dir, first_minifat = 1, 1 + dir_count
    first_container = first_minifat + minifat_count
    fat = [FATSECT]
    for first, count in ((first_dir, dir_count), (first_minifat, minifat_count), (first_container, container_count)):
        fat += [first + i + 1 for i in range(count - 1)] + ([ENDOFCHAIN] if count else [])
    assert len(fat) <= 128
    fat_sector = struct.pack("<128I", *(fat + [FREESECT] * (128 - len(fat))))

    directory = _dir_entry(
        "Root Entry", 5, NOSTREAM, 1 if entries else NOSTREAM,
        first_container if container_count else ENDOFCHAIN, len(mini),
    )  # fmt: skip
    for index, (name, start, size) in enumerate(entries):
        right = index + 2 if index + 1 < len(entries) else NOSTREAM
        directory += _dir_entry(name, 2, right, NOSTREAM, start, size)
    directory = directory.ljust(dir_count * 512, b"\0")
    minifat_bytes = struct.pack(f"<{len(minifat)}I", *minifat).ljust(minifat_count * 512, b"\xff")

    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16
    header += struct.pack("<HHHHH6sIIIIIIIII", 0x3E, 3, 0xFFFE, 9, 6, b"\0" * 6, 0, 1, first_dir, 0, 4096,
                          first_minifat if minifat_count else ENDOFCHAIN, minifat_count, ENDOFCHAIN, 0)  # fmt: skip
    header += struct.pack("<109I", 0, *([FREESECT] * 108))
    assert len(header) == 512
    return header + fat_sector + directory + minifat_bytes + bytes(mini).ljust(container_count * 512, b"\0")


def hwp5_file_header(major: int = 5, flags: int = 0) -> bytes:
    version = struct.pack("<I", (major << 24) | (0 << 16) | (3 << 8) | 2)
    return b"HWP Document File".ljust(32, b"\0") + version + struct.pack("<I", flags) + b"\0" * 216


def build_zip(members: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members:
            method = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
            archive.writestr(zipfile.ZipInfo(name), payload, compress_type=method)
    return buffer.getvalue()


def content_types(main: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/main.xml" ContentType="application/vnd.openxmlformats-officedocument.{main}+xml"/>'
        "</Types>"
    ).encode()


HAND_MADE: list[tuple[str, bytes, FormatCode]] = [
    ("a.hwp", build_cfb({"FileHeader": hwp5_file_header(), "DocInfo": b"\0" * 10}), FormatCode.HWP5),
    ("a.hwpx", build_zip([("mimetype", b"application/hwp+zip"), ("Contents/content.hpf", b"<x/>")]), FormatCode.HWPX),
    ("a.pdf", b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", FormatCode.PDF),
    ("a.docx", build_zip([("[Content_Types].xml", content_types("wordprocessingml.document.main"))]), FormatCode.DOCX),
    (
        "a.pptx",
        build_zip([("[Content_Types].xml", content_types("presentationml.presentation.main"))]),
        FormatCode.PPTX,
    ),
    ("a.xlsx", build_zip([("[Content_Types].xml", content_types("spreadsheetml.sheet.main"))]), FormatCode.XLSX),
    ("a.png", b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", FormatCode.IMAGE),
    ("a.jpg", b"\xff\xd8\xff\xe0\0\x10JFIF\0", FormatCode.IMAGE),
    ("a.tif", b"II*\0\x08\0\0\0", FormatCode.IMAGE),
    ("a.tiff", b"MM\0*\0\0\0\x08", FormatCode.IMAGE),
    ("a.bmp", b"BM\x36\0\0\0\0\0\0\0\x36\0\0\0", FormatCode.IMAGE),
    ("a.gif", b"GIF89a\x01\0\x01\0", FormatCode.IMAGE),
    ("b.gif", b"GIF87a\x01\0\x01\0", FormatCode.IMAGE),
    ("a.webp", b"RIFF\x24\0\0\0WEBPVP8 ", FormatCode.IMAGE),
    ("a.doc", build_cfb({"WordDocument": b"\xec\xa5" + b"\0" * 30, "1Table": b"\0" * 8}), FormatCode.DOC),
    ("a.ppt", build_cfb({"PowerPoint Document": b"\0" * 40, "Current User": b"\0" * 8}), FormatCode.PPT),
    ("a.xls", build_cfb({"Workbook": b"\x09\x08" + b"\0" * 14}), FormatCode.XLS),
    ("b.xls", build_cfb({"Book": b"\x09\x08" + b"\0" * 14}), FormatCode.XLS),
    ("a.hwp", b"HWP Document File V3.00 \x1a\x01\x02\x03\x04\x05" + b"\0" * 100, FormatCode.HWP3),
    ("a.odt", build_zip([("mimetype", b"application/vnd.oasis.opendocument.text")]), FormatCode.ODT),
    ("a.odp", build_zip([("mimetype", b"application/vnd.oasis.opendocument.presentation")]), FormatCode.ODP),
    ("a.ods", build_zip([("mimetype", b"application/vnd.oasis.opendocument.spreadsheet")]), FormatCode.ODS),
    ("a.html", b"<!DOCTYPE html>\n<html><body>x</body></html>", FormatCode.HTML),
    ("a.htm", b"  \n<HTML><body>x</body></HTML>", FormatCode.HTML),
    ("a.md", "# 제목\n\n본문".encode(), FormatCode.MD),
    ("a.txt", "평문 글".encode(), FormatCode.TXT),
    ("a.csv", "이름,값\n가,1\n나,2\n".encode(), FormatCode.CSV),
]


def real_samples() -> list[tuple[str, bytes, FormatCode]]:
    corpus = os.environ.get("REA_HWP_CORPUS")
    hwp_path = Path(corpus, HWP_SAMPLE) if corpus else None
    pdfs = sorted(PDF_SAMPLE_DIR.glob("*.pdf")) if PDF_SAMPLE_DIR.is_dir() else []
    docxs = sorted(DOCX_SAMPLE_DIR.rglob("*.docx")) if DOCX_SAMPLE_DIR.is_dir() else []
    # 표본 폴더가 없는 기계에서는 같은 서명을 가진 손으로 만든 바이트로 대신한다.
    return [
        ("real.hwp", hwp_path.read_bytes() if hwp_path and hwp_path.is_file() else HAND_MADE[0][1], FormatCode.HWP5),
        ("real.pdf", pdfs[0].read_bytes() if pdfs else HAND_MADE[2][1], FormatCode.PDF),
        ("real.docx", docxs[0].read_bytes() if docxs else HAND_MADE[3][1], FormatCode.DOCX),
    ]


@pytest.mark.parametrize(("name", "payload", "expected"), HAND_MADE, ids=[f"{e.value}-{n}" for n, _, e in HAND_MADE])
def test_req_eng_002_hand_made_signature(name: str, payload: bytes, expected: FormatCode) -> None:
    detection = detect(payload, name)
    assert detection.format is expected
    assert detection.extension_mismatch is False


def test_req_eng_002_hand_made_samples_cover_all_format_codes() -> None:
    assert {expected for _, _, expected in HAND_MADE} == set(FormatCode)


def test_req_eng_002_real_samples() -> None:
    for name, payload, expected in real_samples():
        assert detect(payload, name).format is expected, name


def test_req_eng_002_real_hwp_reports_version() -> None:
    name, payload, _ = real_samples()[0]
    assert detect(payload, name).format_version == "5.0.3.2"


@pytest.mark.parametrize(("name", "payload", "expected"), HAND_MADE, ids=[f"{e.value}-{n}" for n, _, e in HAND_MADE])
def test_req_eng_002_renamed_binary_follows_signature(name: str, payload: bytes, expected: FormatCode) -> None:
    if expected in {FormatCode.MD, FormatCode.TXT, FormatCode.CSV}:
        return
    detection = detect(payload, "renamed.dat")
    assert detection.format is expected
    assert detection.extension_mismatch is True


def test_req_eng_002_renamed_real_samples_follow_signature() -> None:
    for name, payload, expected in real_samples():
        wrong = {FormatCode.HWP5: "x.pdf", FormatCode.PDF: "x.docx", FormatCode.DOCX: "x.hwp"}[expected]
        detection = detect(payload, wrong)
        assert detection.format is expected, name
        assert detection.extension_mismatch is True, name


def test_req_eng_002_renamed_file_leaves_extension_mismatch_warning() -> None:
    registry = EngineRegistry()
    registry.register(FakePdfEngine(page_count=1))
    renamed = run(PDF_BYTES, "report.hwp", EngineOptions(), registry=registry).result()
    assert [w.code for w in renamed.warnings] == [WarningCode.EXTENSION_MISMATCH]
    assert renamed.metadata.format is FormatCode.PDF
    assert run(PDF_BYTES, "report.pdf", EngineOptions(), registry=registry).result().warnings == ()


def test_req_eng_002_no_filename_has_no_mismatch() -> None:
    detection = detect(HAND_MADE[2][1], None)
    assert detection.format is FormatCode.PDF
    assert detection.extension_mismatch is False


@pytest.mark.parametrize("name", [None, "a.bin", "a.docx", "a.txt", "a.hwp"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_req_eng_002_random_bytes_are_unsupported(name: str | None, seed: int) -> None:
    payload = random.Random(seed).randbytes(4096)
    with pytest.raises(ParseError) as info:
        detect(payload, name)
    assert info.value.code is ErrorCode.UNSUPPORTED_FORMAT


def test_req_eng_002_unknown_ole_is_unsupported() -> None:
    with pytest.raises(ParseError) as info:
        detect(build_cfb({"Something": b"\0" * 10}), "a.doc")
    assert info.value.code is ErrorCode.UNSUPPORTED_FORMAT


def test_req_eng_002_unknown_zip_is_unsupported() -> None:
    with pytest.raises(ParseError) as info:
        detect(build_zip([("readme.txt", b"hello")]), "a.zip")
    assert info.value.code is ErrorCode.UNSUPPORTED_FORMAT


def test_req_eng_002_truncated_container_is_corrupt() -> None:
    for name, payload in (("a.hwp", HAND_MADE[0][1][:700]), ("a.docx", HAND_MADE[3][1][:30])):
        with pytest.raises(ParseError) as info:
            detect(payload, name)
        assert info.value.code is ErrorCode.CORRUPT, name


def test_req_eng_002_hwp_outside_version_5_is_missing_component() -> None:
    with pytest.raises(ParseError) as info:
        detect(build_cfb({"FileHeader": hwp5_file_header(major=4)}), "a.hwp")
    assert info.value.code is ErrorCode.MISSING_COMPONENT


def test_req_eng_002_unknown_text_extension_is_unsupported() -> None:
    with pytest.raises(ParseError) as info:
        detect(b"plain words", "a.log")
    assert info.value.code is ErrorCode.UNSUPPORTED_FORMAT


def test_req_eng_002_text_without_filename_is_txt() -> None:
    assert detect("이름 없는 평문".encode(), None).format is FormatCode.TXT


@pytest.mark.parametrize(("text", "delimiter"), [("a,b\n1,2\n", ","), ("a\tb\n1\t2\n", "\t"), ("a;b\n1;2\n", ";")])
def test_req_eng_002_csv_delimiter(text: str, delimiter: str) -> None:
    assert detect(text.encode(), "a.csv").delimiter == delimiter
