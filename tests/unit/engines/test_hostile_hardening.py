import io
import os
import struct
import sys
import time
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

from stress.hostile import (
    _docx_scaffold,
    _hwpx_scaffold,
    _odt_scaffold,
    _pptx_scaffold,
    _xlsx_scaffold,
    build_cyclic_pdf,
    build_deep_nested_xml,
    build_many_members_zip,
    build_many_page_pdf,
    build_overlapping_zip_bomb,
)

from docengine.engines import run as run_engine
from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.detect import Detection, detect
from docengine.engines.docx import DocxEngine
from docengine.engines.hwpx import HwpxEngine
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, Limits, check_zip_archive, open_zip_archive
from docengine.engines.odf import OdfEngine
from docengine.engines.pdf import PdfEngine
from docengine.engines.pdf import convert as convert_pdf
from docengine.engines.pptx import PptxEngine
from docengine.engines.render.backends import LibreOfficeBackend, render_first_working
from docengine.engines.render.docx_tables import match_word_table_layout
from docengine.engines.render.pages import with_rendered_pages
from docengine.engines.render.pptx_text import match_powerpoint_text_position
from docengine.engines.xlsx import XlsxEngine
from docengine.engines.xlsx.korean_print import korean_print_copy
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Canonical,
    Document,
    EngineLog,
    FormatCode,
    IdStability,
    Metadata,
)

_W_NS = b"http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_S_NS = b"http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_P_NS = b"http://schemas.openxmlformats.org/presentationml/2006/main"
_A_NS = b"http://schemas.openxmlformats.org/drawingml/2006/main"
_HS_NS = b"http://www.hancom.co.kr/hwpml/2011/section"
_HP_NS = b"http://www.hancom.co.kr/hwpml/2011/paragraph"
_ODT_NS = (
    b'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    b'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
)

_MINIMAL_DOCX_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="'
    + _W_NS
    + b'"><w:body><w:p><w:r><w:t>ok</w:t></w:r></w:p></w:body></w:document>'
)
_MINIMAL_XLSX_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="'
    + _S_NS
    + b'"><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>'
)
_MINIMAL_PPTX_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<p:sld xmlns:p="' + _P_NS + b'" xmlns:a="' + _A_NS + b'"><p:cSld><p:spTree/></p:cSld></p:sld>'
)
_MINIMAL_ODT_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b"<office:document-content "
    + _ODT_NS
    + b"><office:body><office:text><text:p>ok</text:p></office:text></office:body></office:document-content>"
)
_MINIMAL_HWPX_XML = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<hs:sec xmlns:hs="'
    + _HS_NS
    + b'" xmlns:hp="'
    + _HP_NS
    + b'"><hp:p><hp:run><hp:t>ok</hp:t></hp:run></hp:p></hs:sec>'
)


def _zip_format_specs() -> list[tuple[FormatCode, str, Engine, list[tuple[str, bytes]], str, bytes, bytes]]:
    return [
        (
            FormatCode.DOCX,
            "a.docx",
            DocxEngine(),
            _docx_scaffold(_MINIMAL_DOCX_XML),
            "word/document.xml",
            b'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="' + _W_NS + b'"><w:body><w:p><w:r><w:t>',
            b"</w:t></w:r></w:p></w:body></w:document>",
        ),
        (
            FormatCode.XLSX,
            "a.xlsx",
            XlsxEngine(),
            _xlsx_scaffold(_MINIMAL_XLSX_XML),
            "xl/worksheets/sheet1.xml",
            b'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="'
            + _S_NS
            + b'"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>',
            b"</t></is></c></row></sheetData></worksheet>",
        ),
        (
            FormatCode.PPTX,
            "a.pptx",
            PptxEngine(),
            _pptx_scaffold(_MINIMAL_PPTX_XML),
            "ppt/slides/slide1.xml",
            b'<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="'
            + _P_NS
            + b'" xmlns:a="'
            + _A_NS
            + b'"><p:cSld><p:spTree><p:sp><p:txBody><a:bodyPr/><a:p><a:r><a:t>',
            b"</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>",
        ),
        (
            FormatCode.ODT,
            "a.odt",
            OdfEngine(),
            _odt_scaffold(_MINIMAL_ODT_XML),
            "content.xml",
            b'<?xml version="1.0" encoding="UTF-8"?><office:document-content '
            + _ODT_NS
            + b"><office:body><office:text><text:p>",
            b"</text:p></office:text></office:body></office:document-content>",
        ),
        (
            FormatCode.HWPX,
            "a.hwpx",
            HwpxEngine(),
            _hwpx_scaffold(_MINIMAL_HWPX_XML),
            "Contents/section0.xml",
            b'<?xml version="1.0" encoding="UTF-8"?><hs:sec xmlns:hs="'
            + _HS_NS
            + b'" xmlns:hp="'
            + _HP_NS
            + b'"><hp:p><hp:run><hp:t>',
            b"</hp:t></hp:run></hp:p></hs:sec>",
        ),
    ]


def _scaffold_without_main(fmt: FormatCode) -> list[tuple[str, bytes]]:
    if fmt is FormatCode.DOCX:
        return _docx_scaffold()
    if fmt is FormatCode.XLSX:
        return _xlsx_scaffold()
    if fmt is FormatCode.PPTX:
        return _pptx_scaffold()
    if fmt is FormatCode.ODT:
        return _odt_scaffold()
    return _hwpx_scaffold()


def _ctx(fmt: FormatCode, limits: Limits | None = None, emitted: list[int] | None = None) -> EngineContext:
    guard = LimitGuard(limits or DEFAULT_LIMITS[fmt])
    send_page = (lambda page: emitted.append(page.page)) if emitted is not None else (lambda _page: None)
    return EngineContext(Detection(fmt), guard, send_page)


def _zip_bytes(entries: list[tuple[str, bytes]], compress: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compress, compresslevel=9) as zf:
        for name, content in entries:
            method = zipfile.ZIP_STORED if name == "mimetype" else compress
            zf.writestr(name, content, compress_type=method)
    return buf.getvalue()


# --- B-01: ZIP 멤버 수 상한 ---


@pytest.mark.parametrize("spec", _zip_format_specs(), ids=lambda s: s[0].value)
def test_b01_detect_and_engines_reject_zip_with_too_many_members(
    spec: tuple[FormatCode, str, Engine, list[tuple[str, bytes]], str, bytes, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    fmt, filename, engine, entries, _, _, _ = spec
    payload = build_many_members_zip(entries, member_count=25_000)

    with pytest.raises(ParseError) as det_err:
        detect(payload, filename)
    assert det_err.value.code is ErrorCode.LIMIT_EXCEEDED

    with pytest.raises(ParseError) as eng_err:
        engine.parse(payload, EngineOptions(), _ctx(fmt))
    assert eng_err.value.code is ErrorCode.LIMIT_EXCEEDED


# --- B-02: ZIP 중복 이름·선언 풀린 크기 합·압축비 + render 경로 상한 ---


@pytest.mark.parametrize("spec", _zip_format_specs(), ids=lambda s: s[0].value)
def test_b02_detect_and_engines_reject_duplicate_zip_member_names(
    spec: tuple[FormatCode, str, Engine, list[tuple[str, bytes]], str, bytes, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    fmt, filename, engine, _, main_part, prefix, suffix = spec
    payload = build_overlapping_zip_bomb(
        _scaffold_without_main(fmt),
        main_part,
        prefix,
        suffix,
        kernel_mib=0,
        repeat_entries=2,
    )

    with pytest.raises(ParseError) as det_err:
        detect(payload, filename)
    assert det_err.value.code is ErrorCode.CORRUPT

    with pytest.raises(ParseError) as eng_err:
        engine.parse(payload, EngineOptions(), _ctx(fmt))
    assert eng_err.value.code is ErrorCode.CORRUPT


@pytest.mark.parametrize("spec", _zip_format_specs(), ids=lambda s: s[0].value)
def test_b02_engines_reject_declared_expanded_size_sum_over_limit_before_reading(
    spec: tuple[FormatCode, str, Engine, list[tuple[str, bytes]], str, bytes, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    fmt, _, engine, entries, _, _, _ = spec
    payload = _zip_bytes([*entries, ("media/unread_padding.bin", b"A" * 4096)], compress=zipfile.ZIP_STORED)
    tiny = Limits(max_expanded_bytes=2048, max_records=100_000, max_pages=100, max_seconds=30.0)

    with pytest.raises(ParseError) as eng_err:
        engine.parse(payload, EngineOptions(limits=tiny), _ctx(fmt, tiny))
    assert eng_err.value.code is ErrorCode.LIMIT_EXCEEDED


@pytest.mark.parametrize("spec", _zip_format_specs(), ids=lambda s: s[0].value)
def test_b02_single_member_high_ratio_bomb_without_duplicates_rejected(
    spec: tuple[FormatCode, str, Engine, list[tuple[str, bytes]], str, bytes, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    fmt, filename, engine, _, main_part, prefix, suffix = spec
    # 중복 없이 단일 2MiB 멤버(압축비 ~1,000배)로 모든 형식에서 압축비 상한이 걸리는지 확인한다.
    payload = build_overlapping_zip_bomb(
        _scaffold_without_main(fmt),
        main_part,
        prefix,
        suffix,
        kernel_mib=2,
        repeat_entries=1,
    )

    with pytest.raises(ParseError) as det_err:
        detect(payload, filename)
    assert det_err.value.code is ErrorCode.LIMIT_EXCEEDED

    with pytest.raises(ParseError) as eng_err:
        engine.parse(payload, EngineOptions(), _ctx(fmt))
    assert eng_err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b02_single_128mib_member_without_duplicates_rejected_in_xlsx(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    payload = build_overlapping_zip_bomb(
        _xlsx_scaffold(),
        "xl/worksheets/sheet1.xml",
        b'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="'
        + _S_NS
        + b'"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>',
        b"</t></is></c></row></sheetData></worksheet>",
        kernel_mib=128,
        repeat_entries=1,
    )

    with pytest.raises(ParseError) as det_err:
        detect(payload, "single128.xlsx")
    assert det_err.value.code is ErrorCode.LIMIT_EXCEEDED

    with pytest.raises(ParseError) as eng_err:
        XlsxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.XLSX))
    assert eng_err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b02_render_paths_reject_duplicate_and_high_ratio_zips() -> None:
    docx_dup = build_overlapping_zip_bomb(
        _docx_scaffold(),
        "word/document.xml",
        b'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="' + _W_NS + b'"><w:body><w:p><w:r><w:t>',
        b"</w:t></w:r></w:p></w:body></w:document>",
        kernel_mib=0,
        repeat_entries=2,
    )
    with pytest.raises(ParseError) as err:
        match_word_table_layout(docx_dup)
    assert err.value.code is ErrorCode.CORRUPT

    docx_ratio = build_overlapping_zip_bomb(
        _docx_scaffold(),
        "word/document.xml",
        b'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="' + _W_NS + b'"><w:body><w:p><w:r><w:t>',
        b"</w:t></w:r></w:p></w:body></w:document>",
        kernel_mib=2,
        repeat_entries=1,
    )
    with pytest.raises(ParseError) as err:
        match_word_table_layout(docx_ratio)
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED

    pptx_dup = build_overlapping_zip_bomb(
        _pptx_scaffold(),
        "ppt/slides/slide1.xml",
        b'<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="'
        + _P_NS
        + b'" xmlns:a="'
        + _A_NS
        + b'"><p:cSld><p:spTree/></p:cSld></p:sld><!--',
        b"-->",
        kernel_mib=0,
        repeat_entries=2,
    )
    with pytest.raises(ParseError) as err:
        match_powerpoint_text_position(pptx_dup)
    assert err.value.code is ErrorCode.CORRUPT

    pptx_ratio = build_overlapping_zip_bomb(
        _pptx_scaffold(),
        "ppt/slides/slide1.xml",
        b'<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="'
        + _P_NS
        + b'" xmlns:a="'
        + _A_NS
        + b'"><p:cSld><p:spTree/></p:cSld></p:sld><!--',
        b"-->",
        kernel_mib=2,
        repeat_entries=1,
    )
    with pytest.raises(ParseError) as err:
        match_powerpoint_text_position(pptx_ratio)
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b01_b02_check_zip_archive_respects_custom_small_limits() -> None:
    many_small = build_many_members_zip(_docx_scaffold(_MINIMAL_DOCX_XML), member_count=20)
    low_members = Limits(
        max_expanded_bytes=1 << 20, max_records=10_000, max_pages=100, max_seconds=30.0, max_zip_members=10
    )
    with zipfile.ZipFile(io.BytesIO(many_small)) as archive, pytest.raises(ParseError) as err:
        check_zip_archive(archive, low_members, data=many_small)
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED

    ratio_small = _zip_bytes([*_docx_scaffold(), ("word/document.xml", b"<a/>" + b" " * (1 << 20))])
    low_ratio = Limits(
        max_expanded_bytes=10 << 20, max_records=10_000, max_pages=100, max_seconds=30.0, max_zip_ratio=5.0
    )
    with zipfile.ZipFile(io.BytesIO(ratio_small)) as archive, pytest.raises(ParseError) as err:
        check_zip_archive(archive, low_ratio, data=ratio_small)
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b02_render_paths_count_actual_expanded_bytes_through_limit_guard() -> None:
    docx_data = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML))
    limits = Limits(max_expanded_bytes=10_000, max_records=100_000, max_pages=100, max_seconds=30.0)
    docx_guard = LimitGuard(limits)
    docx_guard.add_expanded(9_950)
    with pytest.raises(ParseError) as docx_err:
        match_word_table_layout(docx_data, guard=docx_guard)
    assert docx_err.value.code is ErrorCode.LIMIT_EXCEEDED

    pptx_data = _zip_bytes(_pptx_scaffold(_MINIMAL_PPTX_XML))
    pptx_guard = LimitGuard(limits)
    pptx_guard.add_expanded(9_950)
    with pytest.raises(ParseError) as pptx_err:
        match_powerpoint_text_position(pptx_data, guard=pptx_guard)
    assert pptx_err.value.code is ErrorCode.LIMIT_EXCEEDED


# --- B-03: 잘린 ZIP의 내장 ZIP 오판 ---


def test_b03_detect_rejects_truncated_docx_with_embedded_xlsx_as_corrupt() -> None:
    inner_xlsx = _zip_bytes(_xlsx_scaffold(_MINIMAL_XLSX_XML))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as outer:
        for name, content in _docx_scaffold(_MINIMAL_DOCX_XML):
            outer.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
        outer.writestr("word/embeddings/chart1.xlsx", inner_xlsx, compress_type=zipfile.ZIP_STORED)
        outer.writestr("word/media/tail.bin", b"\x55" * 1024, compress_type=zipfile.ZIP_STORED)
    full = buf.getvalue()
    # 바깥 ZIP 끝 디렉터리가 잘려 나가고 내장 XLSX 끝 디렉터리만 남은 상태(trunc10_docx·trunc50_docx 재현).
    inner_end = full.index(inner_xlsx) + len(inner_xlsx)
    for cut in (inner_end, inner_end + 128):
        with pytest.raises(ParseError) as err:
            detect(full[:cut], "trunc.docx")
        assert err.value.code is ErrorCode.CORRUPT


def test_b03_detect_rejects_zip_with_leading_garbage() -> None:
    valid_docx = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML))

    with pytest.raises(ParseError) as leading_err:
        detect(b"PK\x03\x04" + b"\x00" * 32 + valid_docx, "leading.docx")
    assert leading_err.value.code is ErrorCode.CORRUPT


@pytest.mark.parametrize("trailing", [b"\n", b"\x00" * 4096], ids=["1B", "4KB"])
def test_b03_detect_and_engines_accept_valid_zip_with_trailing_bytes(
    trailing: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    docx_payload = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML)) + trailing
    assert detect(docx_payload, "trailing.docx") == Detection(FormatCode.DOCX)
    docx_doc = DocxEngine().parse(docx_payload, EngineOptions(), _ctx(FormatCode.DOCX))
    assert any(elem.text == "ok" for elem in docx_doc.document.body)

    pptx_slide = (
        b'<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="'
        + _P_NS
        + b'" xmlns:a="'
        + _A_NS
        + b'"><p:cSld><p:spTree><p:sp><p:txBody><a:bodyPr/><a:p><a:r><a:t>ok</a:t></a:r></a:p></p:txBody></p:sp>'
        b"</p:spTree></p:cSld></p:sld>"
    )
    pptx_payload = _zip_bytes(_pptx_scaffold(pptx_slide)) + trailing
    assert detect(pptx_payload, "trailing.pptx") == Detection(FormatCode.PPTX)
    pptx_doc = PptxEngine().parse(pptx_payload, EngineOptions(), _ctx(FormatCode.PPTX))
    assert any(
        para.text == "ok" for slide in pptx_doc.document.body for shape in slide.children for para in shape.children
    )


def test_b03_detect_accepts_valid_zip_with_comment_and_trailing_bytes() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name, content in _docx_scaffold(_MINIMAL_DOCX_XML):
            zf.writestr(name, content)
        zf.comment = b"archive-comment"
    payload = buf.getvalue() + b"\n" * 64
    assert detect(payload, "comment-trailing.docx") == Detection(FormatCode.DOCX)


@pytest.mark.parametrize("trailing", [b"\n", b"\x00" * 4096], ids=["1B", "4KB"])
def test_b03_detect_rejects_truncated_outer_zip_with_inner_zip_and_trailing_bytes(trailing: bytes) -> None:
    inner_xlsx = _zip_bytes(_xlsx_scaffold(_MINIMAL_XLSX_XML))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as outer:
        for name, content in _docx_scaffold(_MINIMAL_DOCX_XML):
            outer.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
        outer.writestr("word/embeddings/chart1.xlsx", inner_xlsx, compress_type=zipfile.ZIP_STORED)
        outer.writestr("word/media/tail.bin", b"\x55" * 1024, compress_type=zipfile.ZIP_STORED)
    full = buf.getvalue()
    inner_end = full.index(inner_xlsx) + len(inner_xlsx)
    truncated_with_trailing = full[:inner_end] + trailing
    with pytest.raises(ParseError) as err:
        detect(truncated_with_trailing, "trunc-trailing.docx")
    assert err.value.code is ErrorCode.CORRUPT


def _shift_central_directory_offsets(
    raw: bytearray,
    cd_offset: int,
    cd_size: int,
    delta: int,
    *,
    only_first: bool = False,
) -> None:
    pos = cd_offset
    end = cd_offset + cd_size
    while pos < end:
        assert raw[pos : pos + 4] == b"PK\x01\x02"
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", raw, pos + 28)
        cur_offset = struct.unpack_from("<I", raw, pos + 42)[0]
        struct.pack_into("<I", raw, pos + 42, cur_offset + delta)
        if only_first:
            return
        pos += 46 + name_len + extra_len + comment_len


@pytest.mark.parametrize("mode", ["leading-bytes-absolute-offsets", "nonzero-first-entry-offset-no-prefix"])
def test_b03_rejects_zip_when_first_local_header_offset_is_nonzero_only(
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    if mode == "leading-bytes-absolute-offsets":
        valid = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML))
        eocd_pos = valid.rfind(b"PK\x05\x06")
        cd_size, cd_offset = struct.unpack_from("<II", valid, eocd_pos + 12)
        prefix = b"PK\x03\x04" + b"\x00" * 32
        raw = bytearray(prefix + valid)
        _shift_central_directory_offsets(raw, cd_offset + len(prefix), cd_size, len(prefix))
        struct.pack_into("<I", raw, eocd_pos + len(prefix) + 16, cd_offset + len(prefix))
    else:
        valid = _zip_bytes([("word/unused.txt", b"pad"), *_docx_scaffold(_MINIMAL_DOCX_XML)])
        eocd_pos = valid.rfind(b"PK\x05\x06")
        cd_size, cd_offset = struct.unpack_from("<II", valid, eocd_pos + 12)
        raw = bytearray(valid)
        _shift_central_directory_offsets(raw, cd_offset, cd_size, 16, only_first=True)
    payload = bytes(raw)

    with pytest.raises(ParseError) as det_err:
        detect(payload, "nonzero-first-offset.docx")
    assert det_err.value.code is ErrorCode.CORRUPT

    with pytest.raises(ParseError) as eng_err:
        DocxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.DOCX))
    assert eng_err.value.code is ErrorCode.CORRUPT


def test_b03_rejects_zip_when_central_directory_end_exceeds_eocd_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    valid = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML))
    eocd_pos = valid.rfind(b"PK\x05\x06")
    cd_size, cd_offset = struct.unpack_from("<II", valid, eocd_pos + 12)
    # zipfile이 concat=-16으로 보정해 첫 로컬 헤더는 0, 항목 수는 일치한 채 중앙 디렉터리 끝만 어긋나게 만든다.
    raw = bytearray(valid)
    _shift_central_directory_offsets(raw, cd_offset, cd_size, 16)
    struct.pack_into("<I", raw, eocd_pos + 16, cd_offset + 16)
    payload = bytes(raw)

    with pytest.raises(ParseError) as det_err:
        detect(payload, "cd-end-mismatch.docx")
    assert det_err.value.code is ErrorCode.CORRUPT

    with pytest.raises(ParseError) as eng_err:
        DocxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.DOCX))
    assert eng_err.value.code is ErrorCode.CORRUPT


def test_b03_rejects_zip_with_gap_between_central_directory_and_eocd_only() -> None:
    # 빈 ZIP(cd_offset=0, cd_size=0, entries=0)에서 중앙 디렉터리 끝(0)과 EOCD(16) 사이에 16바이트를 끼운다.
    payload = b"PK\x03\x04" + b"\x00" * 12 + b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, 0, 0, 0, 0, 0)

    with pytest.raises(ParseError) as open_err:
        open_zip_archive(payload)
    assert open_err.value.code is ErrorCode.CORRUPT

    with pytest.raises(ParseError) as det_err:
        detect(payload, "cd-gap.docx")
    assert det_err.value.code is ErrorCode.CORRUPT


@pytest.mark.parametrize(
    ("disk_delta", "total_delta"),
    [(1, 1), (-1, -1), (1, 0), (0, -1)],
    ids=["larger", "smaller", "disk-only-mismatch", "total-only-mismatch"],
)
def test_b03_rejects_zip_when_eocd_entry_count_mismatches_central_directory_only(
    disk_delta: int,
    total_delta: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    valid = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML))
    eocd_pos = valid.rfind(b"PK\x05\x06")
    entries_disk, entries_total = struct.unpack_from("<HH", valid, eocd_pos + 8)
    raw = bytearray(valid)
    struct.pack_into("<HH", raw, eocd_pos + 8, entries_disk + disk_delta, entries_total + total_delta)
    payload = bytes(raw)

    with pytest.raises(ParseError) as det_err:
        detect(payload, "bad-entries.docx")
    assert det_err.value.code is ErrorCode.CORRUPT

    with pytest.raises(ParseError) as eng_err:
        DocxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.DOCX))
    assert eng_err.value.code is ErrorCode.CORRUPT


# --- B-04: XML 깊이 상한 ---


def test_b04_hwpx_rejects_deep_nested_unknown_xml_tags() -> None:
    deep = build_deep_nested_xml(
        b'<hs:sec xmlns:hs="' + _HS_NS + b'" xmlns:hp="' + _HP_NS + b'">',
        b"</hs:sec>",
        depth=1_000,
    )
    payload = _zip_bytes(_hwpx_scaffold(deep))
    with pytest.raises(ParseError) as err:
        HwpxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.HWPX))
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


@pytest.mark.parametrize(
    ("wrapper_open", "wrapper_close"),
    [
        (b"<w:body>", b"</w:body>"),
        (b"<w:body><w:del>", b"</w:del></w:body>"),
    ],
    ids=["body", "dropped-subtree"],
)
def test_b04_docx_rejects_deep_nested_xml(
    wrapper_open: bytes, wrapper_close: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    deep = build_deep_nested_xml(
        b'<w:document xmlns:w="' + _W_NS + b'">' + wrapper_open,
        wrapper_close + b"</w:document>",
        depth=1_000,
    )
    payload = _zip_bytes(_docx_scaffold(deep))
    with pytest.raises(ParseError) as err:
        DocxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.DOCX))
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b04_ooxml_sax_xlsx_rejects_deep_nested_xml() -> None:
    deep = build_deep_nested_xml(
        b'<worksheet xmlns="' + _S_NS + b'"><sheetData>',
        b"</sheetData></worksheet>",
        depth=1_000,
    )
    payload = _zip_bytes(_xlsx_scaffold(deep))
    with pytest.raises(ParseError) as err:
        XlsxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.XLSX))
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b04_xml_tree_pptx_and_odt_reject_deep_nested_xml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    deep_pptx = build_deep_nested_xml(
        b'<p:sld xmlns:p="' + _P_NS + b'" xmlns:a="' + _A_NS + b'"><p:cSld><p:spTree>',
        b"</p:spTree></p:cSld></p:sld>",
        depth=1_000,
    )
    with pytest.raises(ParseError) as pptx_err:
        PptxEngine().parse(_zip_bytes(_pptx_scaffold(deep_pptx)), EngineOptions(), _ctx(FormatCode.PPTX))
    assert pptx_err.value.code is ErrorCode.LIMIT_EXCEEDED

    deep_odt = build_deep_nested_xml(
        b"<office:document-content " + _ODT_NS + b"><office:body><office:text>",
        b"</office:text></office:body></office:document-content>",
        depth=1_000,
    )
    with pytest.raises(ParseError) as odt_err:
        OdfEngine().parse(_zip_bytes(_odt_scaffold(deep_odt)), EngineOptions(), _ctx(FormatCode.ODT))
    assert odt_err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b04_render_docx_tables_rejects_deep_nested_xml() -> None:
    deep = build_deep_nested_xml(
        b'<w:document xmlns:w="' + _W_NS + b'"><w:body><w:p><!-- outset -->',
        b"</w:p></w:body></w:document>",
        depth=1_000,
    )
    payload = _zip_bytes(_docx_scaffold(deep))
    with pytest.raises(ParseError) as err:
        match_word_table_layout(payload)
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


# --- B-05: PDF 쪽 수 선검사 ---


def test_b05_pdf_many_pages_rejected_before_emitting_any_page() -> None:
    pdf_bytes = build_many_page_pdf(pages=50)
    small = Limits(max_expanded_bytes=1 << 30, max_records=10_000_000, max_pages=10, max_seconds=30.0)

    emitted_direct: list[int] = []
    with pytest.raises(ParseError) as direct_err:
        convert_pdf(pdf_bytes, guard=LimitGuard(small), emit_page=lambda page: emitted_direct.append(page.page))
    assert direct_err.value.code is ErrorCode.LIMIT_EXCEEDED
    assert emitted_direct == []

    emitted_engine: list[int] = []
    with pytest.raises(ParseError) as eng_err:
        PdfEngine().parse(pdf_bytes, EngineOptions(limits=small), _ctx(FormatCode.PDF, small, emitted=emitted_engine))
    assert eng_err.value.code is ErrorCode.LIMIT_EXCEEDED
    assert emitted_engine == []


def test_b05_pdf_120k_pages_rejected_within_one_second_without_emitting() -> None:
    pdf_bytes = build_many_page_pdf(pages=120_000)
    emitted: list[int] = []
    started = time.monotonic()
    with pytest.raises(ParseError) as err:
        PdfEngine().parse(pdf_bytes, EngineOptions(), _ctx(FormatCode.PDF, emitted=emitted))
    elapsed = time.monotonic() - started
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED
    assert emitted == []
    assert elapsed < 1.0


# --- B-06: PDF 쪽 트리 순환 ---


def _build_two_node_cycle_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R 4 0 R] >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        b"4 0 obj\n<< /Type /Pages /Parent 2 0 R /Count 0 /Kids [2 0 R] >>\nendobj\n"
        b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n9\n%%EOF\n"
    )


def _build_indirect_kids_cycle_pdf() -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids 5 0 R >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        b"4 0 obj\n<< /Type /Pages /Parent 2 0 R /Count 0 /Kids [2 0 R] >>\nendobj\n"
        b"5 0 obj\n[3 0 R 4 0 R]\nendobj\n"
        b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n9\n%%EOF\n"
    )


def _build_non_page_tree_cycle_pdf() -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]

    def add_obj(body: bytes) -> None:
        oid = len(offsets)
        offsets.append(len(out))
        out.extend(f"{oid} 0 obj\n".encode("ascii") + body + b"\nendobj\n")

    add_obj(b"<< /Type /Catalog /Pages 2 0 R >>")
    add_obj(b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>")
    add_obj(b"<< /Type /Page /Parent 2 0 R /Resources 4 0 R /Contents 5 0 R /MediaBox [0 0 612 792] >>")
    add_obj(b"5 0 R")
    add_obj(b"4 0 R")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


@pytest.mark.parametrize(
    "pdf_bytes",
    [build_cyclic_pdf(), _build_two_node_cycle_pdf(), _build_indirect_kids_cycle_pdf()],
    ids=["self-loop", "two-node-cycle", "indirect-kids-cycle"],
)
def test_b06_pdf_cyclic_page_tree_rejected_as_corrupt(pdf_bytes: bytes) -> None:
    with pytest.raises(ParseError) as err:
        PdfEngine().parse(pdf_bytes, EngineOptions(), _ctx(FormatCode.PDF))
    assert err.value.code is ErrorCode.CORRUPT


def test_b06_pdf_non_page_tree_cycle_parses_normal_page() -> None:
    canonical = PdfEngine().parse(_build_non_page_tree_cycle_pdf(), EngineOptions(), _ctx(FormatCode.PDF))
    assert len(canonical.pages) == 1


def test_b04_xml_depth_boundary_passes_at_limit_and_fails_above_limit() -> None:
    limits = Limits(max_expanded_bytes=1 << 20, max_records=100_000, max_pages=100, max_seconds=30.0, max_xml_depth=8)
    # 루트(1) + <a> 7단계 = 총 깊이 8은 통과, 8단계(총 깊이 9)는 LIMIT_EXCEEDED.
    at_limit = build_deep_nested_xml(
        b'<hs:sec xmlns:hs="' + _HS_NS + b'" xmlns:hp="' + _HP_NS + b'">',
        b"</hs:sec>",
        depth=7,
    )
    HwpxEngine().parse(
        _zip_bytes(_hwpx_scaffold(at_limit)), EngineOptions(limits=limits), _ctx(FormatCode.HWPX, limits)
    )

    over_limit = build_deep_nested_xml(
        b'<hs:sec xmlns:hs="' + _HS_NS + b'" xmlns:hp="' + _HP_NS + b'">',
        b"</hs:sec>",
        depth=8,
    )
    with pytest.raises(ParseError) as err:
        HwpxEngine().parse(
            _zip_bytes(_hwpx_scaffold(over_limit)), EngineOptions(limits=limits), _ctx(FormatCode.HWPX, limits)
        )
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_b01_to_b06_engine_worker_process_stops_with_expected_error_codes() -> None:
    # 별도 엔진 프로세스(engines.run) 경로에서도 B-04·B-05·B-06이 상한 안에서 지정 오류 코드로 끝나는지 확인한다.
    deep_hwpx = _zip_bytes(
        _hwpx_scaffold(
            build_deep_nested_xml(
                b'<hs:sec xmlns:hs="' + _HS_NS + b'" xmlns:hp="' + _HP_NS + b'">',
                b"</hs:sec>",
                depth=1_000,
            )
        )
    )
    with pytest.raises(ParseError) as hwpx_err:
        run_engine(deep_hwpx, "deep.hwpx").result()
    assert hwpx_err.value.code is ErrorCode.LIMIT_EXCEEDED

    many_pdf = build_many_page_pdf(pages=120_000)
    with pytest.raises(ParseError) as pdf_pages_err:
        run_engine(many_pdf, "many.pdf").result()
    assert pdf_pages_err.value.code is ErrorCode.LIMIT_EXCEEDED

    cyclic_pdf = build_cyclic_pdf()
    with pytest.raises(ParseError) as pdf_cycle_err:
        run_engine(cyclic_pdf, "cyclic.pdf").result()
    assert pdf_cycle_err.value.code is ErrorCode.CORRUPT


# --- 1라운드 검토 수정: O1(조판 전처리 guard 전달)·S1(사진 포함 hwpx) ---


def _minimal_canonical(fmt: FormatCode) -> Canonical:
    return Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=RESULT_VERSION,
        metadata=Metadata(format=fmt, sha256="0" * 64),
        document=Document(body=(), furniture=(), notes=(), key_values=(), text_loss_ratio=0.0),
        warnings=(),
        engine_log=EngineLog(engines=(), fallback_used=False, timings=()),
        id_stability=IdStability.SOURCE,
        breakage=(),
    )


def test_o1_render_backends_forward_limit_guard_to_docx_and_pptx_preprocessing() -> None:
    backend = LibreOfficeBackend("/nonexistent/soffice")
    docx_data = _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML))
    pptx_data = _zip_bytes(_pptx_scaffold(_MINIMAL_PPTX_XML))
    tight_limits = Limits(max_expanded_bytes=10_000, max_records=100_000, max_pages=100, max_seconds=30.0)

    docx_guard = LimitGuard(tight_limits)
    docx_guard.add_expanded(9_950)
    with pytest.raises(ParseError) as docx_err:
        backend.render(docx_data, ".docx", None, 10.0, guard=docx_guard)
    assert docx_err.value.code is ErrorCode.LIMIT_EXCEEDED

    pptx_guard = LimitGuard(tight_limits)
    pptx_guard.add_expanded(9_950)
    with pytest.raises(ParseError) as pptx_err:
        render_first_working([backend], pptx_data, ".pptx", 10.0, guard=pptx_guard)
    assert pptx_err.value.code is ErrorCode.LIMIT_EXCEEDED

    low_members = Limits(
        max_expanded_bytes=1 << 20, max_records=100_000, max_pages=100, max_seconds=30.0, max_zip_members=1
    )
    with pytest.raises(ParseError) as member_err:
        backend.render(docx_data, ".docx", None, 10.0, guard=LimitGuard(low_members))
    assert member_err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_o1_with_rendered_pages_passes_ctx_guard_to_render_preprocessing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    tight_limits = Limits(max_expanded_bytes=10_000, max_records=100_000, max_pages=100, max_seconds=30.0)

    docx_ctx = _ctx(FormatCode.DOCX, tight_limits)
    docx_ctx.guard.add_expanded(9_950)
    with pytest.raises(ParseError) as docx_err:
        with_rendered_pages(
            _minimal_canonical(FormatCode.DOCX),
            _zip_bytes(_docx_scaffold(_MINIMAL_DOCX_XML)),
            FormatCode.DOCX,
            docx_ctx,
        )
    assert docx_err.value.code is ErrorCode.LIMIT_EXCEEDED

    pptx_ctx = _ctx(FormatCode.PPTX, tight_limits)
    pptx_ctx.guard.add_expanded(9_950)
    with pytest.raises(ParseError) as pptx_err:
        with_rendered_pages(
            _minimal_canonical(FormatCode.PPTX),
            _zip_bytes(_pptx_scaffold(_MINIMAL_PPTX_XML)),
            FormatCode.PPTX,
            pptx_ctx,
        )
    assert pptx_err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_s1_hwpx_with_large_incompressible_bindata_passes_detect_and_parse() -> None:
    # 52MiB 비압축 사진이 든 정상 hwpx(XML은 수백 바이트): _HWPX XML 상한(48MiB)을 넘더라도 ZIP 전체 상한(1GiB) 안이므로 통과해야 한다.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, content in _hwpx_scaffold(_MINIMAL_HWPX_XML):
            archive.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("BinData/photo.jpg", os.urandom(52 << 20), compress_type=zipfile.ZIP_STORED)
    payload = buf.getvalue()

    assert detect(payload, "photo.hwpx") == Detection(FormatCode.HWPX)
    canonical = HwpxEngine().parse(payload, EngineOptions(), _ctx(FormatCode.HWPX))
    assert any(child.text == "ok" for section in canonical.document.body for child in section.children)


def test_s1_hwpx_xml_declared_size_precheck_rejects_before_decompression() -> None:
    # XML 부품 선언 합(Contents/header.xml + Contents/section*.xml)이 max_expanded_bytes를 넘으면 풀기 전에 막는다.
    # BinData용 ZIP 전체 상한(max_zip_expanded_bytes) 안이더라도 XML 선검사가 먼저 LIMIT_EXCEEDED를 올린다.
    big_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<hs:sec xmlns:hs="'
        + _HS_NS
        + b'" xmlns:hp="'
        + _HP_NS
        + b'"><hp:p><hp:run><hp:t>'
        + b"a" * 30_000
        + b"</hp:t></hp:run></hp:p></hs:sec>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, content in _hwpx_scaffold(big_xml):
            archive.writestr(name, content, compress_type=zipfile.ZIP_STORED)
    payload = buf.getvalue()

    limits = Limits(
        max_expanded_bytes=20_000,
        max_records=100_000,
        max_pages=100,
        max_seconds=30.0,
        max_zip_expanded_bytes=1 << 20,
    )
    ctx = _ctx(FormatCode.HWPX, limits)
    with pytest.raises(ParseError) as err:
        HwpxEngine().parse(payload, EngineOptions(limits=limits), ctx)
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED
    assert ctx.guard.expanded_bytes == 0


def test_s1_hwpx_rejects_bindata_exceeding_max_zip_expanded_bytes() -> None:
    # 1GiB를 실제로 만들지 않고 max_zip_expanded_bytes를 낮춰 같은 경로(BinData 전체 합 초과)를 검증한다.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name, content in _hwpx_scaffold(_MINIMAL_HWPX_XML):
            archive.writestr(name, content, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("BinData/photo.jpg", os.urandom(256_000), compress_type=zipfile.ZIP_STORED)
    payload = buf.getvalue()

    limits = Limits(
        max_expanded_bytes=100_000,
        max_records=100_000,
        max_pages=100,
        max_seconds=30.0,
        max_zip_expanded_bytes=200_000,
    )
    with pytest.raises(ParseError) as err:
        HwpxEngine().parse(payload, EngineOptions(limits=limits), _ctx(FormatCode.HWPX, limits))
    assert err.value.code is ErrorCode.LIMIT_EXCEEDED


def test_m8_xlsx_korean_print_does_not_double_count_sheet_bytes_on_caller_guard() -> None:
    padded_sheet = _MINIMAL_XLSX_XML.replace(b"<v>1</v>", b"<v>1</v>" + b" " * 40_000)
    payload = _zip_bytes(_xlsx_scaffold(padded_sheet))
    limits = Limits(max_expanded_bytes=60_000, max_records=100_000, max_pages=100, max_seconds=30.0)
    guard = LimitGuard(limits)
    # XlsxEngine._read_sheets가 이미 시트(약 40KB)를 센 상황을 모사한다.
    guard.add_expanded(42_000)
    copied = korean_print_copy(payload, guard)
    assert copied != payload
    assert guard.expanded_bytes < limits.max_expanded_bytes
