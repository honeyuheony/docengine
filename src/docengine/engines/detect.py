"""파일 서명으로 형식 코드를 판별하고 텍스트 형식의 문자 부호화를 판별한다(REQ-ENG-002·003·005).

서명 표는 요구사항 정의서 2절을 따른다. OLE 복합 파일은 [MS-CFB] 구조를 직접 읽는다.
"""

import codecs
import re
import struct
import zipfile
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import PurePath
from types import MappingProxyType

from docengine.engines.csv_records import CsvRecord, iter_csv_records
from docengine.engines.limits import check_zip_archive, limits_for, open_zip_archive
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode


class TextEncoding(StrEnum):
    UTF8 = "utf-8"
    UTF16 = "utf-16"
    CP949 = "cp949"


@dataclass(frozen=True)
class Detection:
    format: FormatCode
    encoding: TextEncoding | None = None
    delimiter: str | None = None
    format_version: str | None = None
    encrypted: bool = False
    distribution: bool = False
    extension_mismatch: bool = False


EXTENSIONS: Mapping[FormatCode, frozenset[str]] = MappingProxyType({
    FormatCode.HWP5: frozenset({".hwp"}),
    FormatCode.HWPX: frozenset({".hwpx"}),
    FormatCode.PDF: frozenset({".pdf"}),
    FormatCode.DOCX: frozenset({".docx"}),
    FormatCode.PPTX: frozenset({".pptx"}),
    FormatCode.XLSX: frozenset({".xlsx"}),
    FormatCode.IMAGE: frozenset({".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}),
    FormatCode.DOC: frozenset({".doc"}),
    FormatCode.PPT: frozenset({".ppt"}),
    FormatCode.XLS: frozenset({".xls"}),
    FormatCode.HWP3: frozenset({".hwp"}),
    FormatCode.ODT: frozenset({".odt"}),
    FormatCode.ODP: frozenset({".odp"}),
    FormatCode.ODS: frozenset({".ods"}),
    FormatCode.HTML: frozenset({".html", ".htm"}),
    FormatCode.MD: frozenset({".md"}),
    FormatCode.TXT: frozenset({".txt"}),
    FormatCode.CSV: frozenset({".csv"}),
})  # fmt: skip

#: .html·.htm은 앞머리로 가리지 않는다. 글 조각, 주석이나 XML 선언으로 시작하는 문서도 html이다.
_TEXT_BY_EXTENSION = {
    ".md": FormatCode.MD,
    ".txt": FormatCode.TXT,
    ".csv": FormatCode.CSV,
    ".html": FormatCode.HTML,
    ".htm": FormatCode.HTML,
}
_OOXML_BY_EXTENSION = {".docx": FormatCode.DOCX, ".pptx": FormatCode.PPTX, ".xlsx": FormatCode.XLSX}
_OOXML_BY_KIND = {b"wordprocessingml": FormatCode.DOCX, b"presentationml": FormatCode.PPTX,
                  b"spreadsheetml": FormatCode.XLSX}  # fmt: skip
_ZIP_MIMETYPES = {
    b"application/hwp+zip": FormatCode.HWPX,
    b"application/vnd.oasis.opendocument.text": FormatCode.ODT,
    b"application/vnd.oasis.opendocument.presentation": FormatCode.ODP,
    b"application/vnd.oasis.opendocument.spreadsheet": FormatCode.ODS,
}
_OOXML_MAIN = re.compile(
    rb'ContentType="application/vnd\.openxmlformats-officedocument\.'
    rb'(wordprocessingml|presentationml|spreadsheetml)\.[A-Za-z]+\.main\+xml"'
)
_IMAGE_PREFIXES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"II*\x00", b"MM\x00*", b"BM", b"GIF87a", b"GIF89a")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0e-\x1f]")
#: 앞에 있을수록 먼저 고른다. 드문 문자가 레코드마다 같은 횟수로 나오면 값보다 구분자일 가능성이 커서 쉼표가 마지막이다.
_CSV_DELIMITERS = ("\t", ";", "|", ",")
#: 판별은 부모 프로세스에서 돌아 글 크기와 무관하게 끝나야 한다.
#: 검증 안 됨: 말뭉치에서 측정하지 않은 값. 첫 레코드가 이보다 길면 구분자를 잘못 고를 수 있다.
_CSV_DELIMITER_SAMPLE_CHARS = 1 << 20
_ZIP_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError, OSError)
#: 판별 단계에서 읽는 ZIP 항목 하나의 상한. 판별만 하므로 작게 둔다.
_ZIP_PROBE_CAP = 8 << 20

_CFB_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_HWP5_SIGNATURE = b"HWP Document File"
_HWP3_SIGNATURE = b"HWP Document File V3.00"
_HWP_FLAG_ENCRYPTED = 0x02
_HWP_FLAG_DISTRIBUTION = 0x04
_MAXREGSECT = 0xFFFFFFFA
_ENDOFCHAIN = 0xFFFFFFFE
_NOSTREAM = 0xFFFFFFFF


def detect(data: bytes, filename: str | None = None) -> Detection:
    extension = PurePath(filename).suffix.lower() if filename is not None else None
    detection = _detect_binary(data, extension) or _detect_text(data, extension)
    if detection is None:
        raise ParseError(ErrorCode.UNSUPPORTED_FORMAT, "2절의 어느 형식 서명과도 맞지 않는다")
    mismatch = extension is not None and extension not in EXTENSIONS[detection.format]
    return replace(detection, extension_mismatch=mismatch)


def detect_encoding(data: bytes) -> TextEncoding | None:
    encoding: TextEncoding
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = TextEncoding.UTF16
    elif _decodes(data, "utf-8"):
        encoding = TextEncoding.UTF8
    elif _decodes(data, "cp949"):
        encoding = TextEncoding.CP949
    else:
        return None
    text = decode_text(data, encoding)
    if text is None or _CONTROL_CHARS.search(text):
        return None
    return encoding


def decode_text(data: bytes, encoding: TextEncoding) -> str | None:
    codec = "utf-8-sig" if encoding is TextEncoding.UTF8 else encoding.value
    try:
        return data.decode(codec)
    except UnicodeDecodeError:
        return None


def require_password(detection: Detection, password: str | None) -> None:
    if detection.encrypted and password is None:
        raise ParseError(ErrorCode.ENCRYPTED, f"{detection.format} 문서에 암호가 걸려 있다. 암호를 함께 보내야 한다")


def _decodes(data: bytes, codec: str) -> bool:
    try:
        data.decode(codec)
    except UnicodeDecodeError:
        return False
    return True


def _detect_binary(data: bytes, extension: str | None) -> Detection | None:
    if data.startswith(b"%PDF-"):
        return Detection(FormatCode.PDF, encrypted=b"/Encrypt" in data)
    if data.startswith(_CFB_MAGIC):
        return _detect_ole(data, extension)
    if data.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return _detect_zip(data)
    if data.startswith(_HWP3_SIGNATURE):
        return Detection(FormatCode.HWP3, format_version="3.00")
    if data.startswith(_IMAGE_PREFIXES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return Detection(FormatCode.IMAGE)
    return None


def _detect_text(data: bytes, extension: str | None) -> Detection | None:
    encoding = detect_encoding(data)
    if encoding is None:
        return None
    text = decode_text(data, encoding) or ""
    head = text.lstrip()[:15].lower()
    if head.startswith(("<html", "<!doctype html")):
        return Detection(FormatCode.HTML, encoding=encoding)
    fmt = FormatCode.TXT if extension is None else _TEXT_BY_EXTENSION.get(extension)
    if fmt is None:
        return None
    delimiter = _csv_delimiter(text) if fmt is FormatCode.CSV else None
    return Detection(fmt, encoding=encoding, delimiter=delimiter)


def _csv_delimiter(text: str) -> str:
    """따옴표 규칙대로 레코드를 나눠 필드 수가 레코드마다 같고 따옴표가 어긋나지 않는 구분자를 고른다."""
    sample = text[:_CSV_DELIMITER_SAMPLE_CHARS]
    sample_is_cut = len(text) > len(sample)
    profiles = {delimiter: _csv_sample_records(sample, delimiter, sample_is_cut) for delimiter in _CSV_DELIMITERS}
    for delimiter, records in profiles.items():
        if _splits_evenly(records):
            return delimiter

    def multi_field_records(delimiter: str) -> tuple[bool, int]:
        records = profiles[delimiter]
        count = sum(1 for record in records if len(record.fields) > 1)
        return count > 0 and _quotes_are_clean(records), count

    # 열이 하나뿐이면 구분자가 보이지 않아 모두 비기고, 이때는 RFC 4180의 쉼표를 고른다.
    return max((",", *_CSV_DELIMITERS), key=multi_field_records)


def _csv_sample_records(sample: str, delimiter: str, sample_is_cut: bool) -> list[CsvRecord]:
    records = [record for record in iter_csv_records(sample, delimiter) if record.fields != [""]]
    if sample_is_cut and len(records) > 1:
        records.pop()  # 표본 끝에서 잘린 레코드는 필드 수가 다를 수 있다
    return records


def _splits_evenly(records: list[CsvRecord]) -> bool:
    field_counts = {len(record.fields) for record in records}
    return len(field_counts) == 1 and field_counts != {1} and _quotes_are_clean(records)


def _quotes_are_clean(records: list[CsvRecord]) -> bool:
    return not any(record.has_stray_quote or record.unterminated for record in records)


def _detect_zip(data: bytes) -> Detection:
    try:
        with open_zip_archive(data, limits_for(None)) as archive:
            names = set(archive.namelist())
            if "mimetype" in names:
                fmt = _ZIP_MIMETYPES.get(_read_member(archive, "mimetype").strip())
                if fmt is not None:
                    check_zip_archive(archive, limits_for(fmt))
                    manifest = "META-INF/manifest.xml"
                    encrypted = manifest in names and b"encryption-data" in _read_member(archive, manifest)
                    return Detection(fmt, encrypted=encrypted)
            if "[Content_Types].xml" in names:
                match = _OOXML_MAIN.search(_read_member(archive, "[Content_Types].xml"))
                if match is not None:
                    fmt = _OOXML_BY_KIND[match.group(1)]
                    check_zip_archive(archive, limits_for(fmt))
                    return Detection(fmt)
    except _ZIP_ERRORS as error:
        raise ParseError(ErrorCode.CORRUPT, f"ZIP 서명은 맞지만 구조를 읽을 수 없다: {error}") from error
    raise ParseError(ErrorCode.UNSUPPORTED_FORMAT, "ZIP 안에 hwpx·OOXML·ODF 주 문서 표시가 없다")


def _read_member(archive: zipfile.ZipFile, name: str) -> bytes:
    with archive.open(name) as member:
        content = member.read(_ZIP_PROBE_CAP + 1)
    if len(content) > _ZIP_PROBE_CAP:
        raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"ZIP 항목 {name}이 판별 상한 {_ZIP_PROBE_CAP}바이트를 넘는다")
    return content


def _detect_ole(data: bytes, extension: str | None) -> Detection:
    cfb = _CompoundFile(data)
    names = cfb.root_stream_names()
    if "FileHeader" in names:
        return _detect_hwp5(cfb.read("FileHeader"))
    if {"EncryptionInfo", "EncryptedPackage"} <= names:
        fmt = _OOXML_BY_EXTENSION.get(extension or "")
        if fmt is None:
            raise ParseError(
                ErrorCode.ENCRYPTED, "암호가 걸린 OOXML은 확장자(.docx·.pptx·.xlsx)가 있어야 형식을 정한다"
            )
        return Detection(fmt, encrypted=True)
    if "WordDocument" in names:
        return Detection(FormatCode.DOC)
    if "PowerPoint Document" in names:
        return Detection(FormatCode.PPT)
    if names & {"Workbook", "Book"}:
        return Detection(FormatCode.XLS)
    raise ParseError(ErrorCode.UNSUPPORTED_FORMAT, "OLE 복합 파일이지만 hwp·doc·ppt·xls 흐름이 없다")


def _detect_hwp5(header: bytes) -> Detection:
    if len(header) < 40 or not header.startswith(_HWP5_SIGNATURE):
        raise ParseError(ErrorCode.CORRUPT, "FileHeader 흐름에 HWP Document File 서명이 없다")
    version, flags = struct.unpack_from("<II", header, 32)
    major, minor, build, revision = version >> 24, (version >> 16) & 0xFF, (version >> 8) & 0xFF, version & 0xFF
    format_version = f"{major}.{minor}.{build}.{revision}"
    if major != 5:
        raise ParseError(ErrorCode.MISSING_COMPONENT, f"hwp 판 {format_version}은 지원 판(5.x) 범위 밖이다")
    return Detection(
        FormatCode.HWP5,
        format_version=format_version,
        encrypted=bool(flags & _HWP_FLAG_ENCRYPTED),
        distribution=bool(flags & _HWP_FLAG_DISTRIBUTION),
    )


@dataclass(frozen=True)
class _DirEntry:
    name: str
    kind: int
    left: int
    right: int
    child: int
    start: int
    size: int


class _CompoundFile:
    """판별에 필요한 만큼만 읽는 OLE 복합 파일 읽기. 망가진 구조는 CORRUPT로 알린다."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        if len(data) < 512:
            raise _corrupt("머리 512바이트보다 짧다")
        major, byte_order, sector_shift, mini_shift = struct.unpack_from("<HHHH", data, 26)
        if byte_order != 0xFFFE or sector_shift not in (9, 12) or mini_shift != 6:
            raise _corrupt("머리의 바이트 순서나 섹터 크기가 규격과 다르다")
        self._sector_size = 1 << sector_shift
        (fat_count, first_dir, _, self._cutoff, first_minifat, minifat_count, first_difat, difat_count) = (
            struct.unpack_from("<8I", data, 44)
        )
        if fat_count > len(data) // self._sector_size + 1:
            raise _corrupt("FAT 섹터 수가 파일 크기보다 크다")
        fat_sectors = self._fat_sector_ids(first_difat, difat_count, fat_count)
        per_sector = self._sector_size // 4
        self._fat: list[int] = []
        for sid in fat_sectors:
            self._fat += struct.unpack(f"<{per_sector}I", self._sector(sid))
        directory = self._chain_bytes(first_dir, self._fat, self._sector, self._sector_size)
        self._entries = [self._entry(directory[i : i + 128], major) for i in range(0, len(directory) - 127, 128)]
        if not self._entries or self._entries[0].kind != 5:
            raise _corrupt("첫 디렉터리 항목이 Root Entry가 아니다")
        root = self._entries[0]
        self._minifat: list[int] = []
        if minifat_count and first_minifat != _ENDOFCHAIN:
            raw = self._chain_bytes(first_minifat, self._fat, self._sector, self._sector_size)
            self._minifat = list(struct.unpack(f"<{len(raw) // 4}I", raw))
        self._mini_stream = b""
        if root.start != _ENDOFCHAIN and root.size:
            self._mini_stream = self._chain_bytes(root.start, self._fat, self._sector, self._sector_size)[: root.size]

    def root_stream_names(self) -> set[str]:
        return {self._entries[sid].name for sid in self._root_children() if self._entries[sid].kind == 2}

    def read(self, name: str) -> bytes:
        for sid in self._root_children():
            entry = self._entries[sid]
            if entry.name == name and entry.kind == 2:
                if entry.size < self._cutoff:
                    content = self._chain_bytes(entry.start, self._minifat, self._mini_sector, 64)
                else:
                    content = self._chain_bytes(entry.start, self._fat, self._sector, self._sector_size)
                if len(content) < entry.size:
                    raise _corrupt(f"흐름 {name}이 선언한 크기보다 짧다")
                return content[: entry.size]
        raise _corrupt(f"흐름 {name}이 없다")

    def _fat_sector_ids(self, first_difat: int, difat_count: int, fat_count: int) -> list[int]:
        ids = list(struct.unpack_from("<109I", self._data, 76))
        sid, seen = first_difat, set()
        for _ in range(difat_count):
            if sid > _MAXREGSECT or sid in seen:
                break
            seen.add(sid)
            entries = struct.unpack(f"<{self._sector_size // 4}I", self._sector(sid))
            ids += entries[:-1]
            sid = entries[-1]
        return [s for s in ids if s <= _MAXREGSECT][:fat_count]

    def _sector(self, sid: int) -> bytes:
        offset = (sid + 1) * self._sector_size
        chunk = self._data[offset : offset + self._sector_size]
        if not chunk:
            raise _corrupt(f"섹터 {sid}이 파일 끝을 넘는다")
        return chunk.ljust(self._sector_size, b"\0")  # 마지막 섹터를 덜 채워 저장하는 작성기가 있다

    def _mini_sector(self, sid: int) -> bytes:
        chunk = self._mini_stream[sid * 64 : sid * 64 + 64]
        if len(chunk) < 64:
            raise _corrupt(f"미니 섹터 {sid}이 미니 흐름 끝을 넘는다")
        return chunk

    @staticmethod
    def _chain_bytes(start: int, table: list[int], read_sector: Callable[[int], bytes], unit: int) -> bytes:
        parts: list[bytes] = []
        sid, seen = start, set()
        while sid != _ENDOFCHAIN:
            if sid >= len(table) or sid in seen:
                raise _corrupt("섹터 사슬이 표 밖을 가리키거나 되돌아온다")
            seen.add(sid)
            parts.append(read_sector(sid))
            sid = table[sid]
        return b"".join(parts)

    @staticmethod
    def _entry(raw: bytes, major: int) -> _DirEntry:
        name_length, kind = struct.unpack_from("<HB", raw, 64)
        left, right, child = struct.unpack_from("<III", raw, 68)
        start, size = struct.unpack_from("<IQ", raw, 116)
        if major == 3:
            size &= 0xFFFFFFFF  # 판 3은 크기의 위 32비트를 쓰지 않고 쓰레기 값을 둘 수 있다
        name = raw[: max(0, min(name_length, 64) - 2)].decode("utf-16-le", errors="replace")
        return _DirEntry(name, kind, left, right, child, start, size)

    def _root_children(self) -> list[int]:
        found: list[int] = []
        stack, seen = [self._entries[0].child], set()
        while stack:
            sid = stack.pop()
            if sid == _NOSTREAM:
                continue
            if sid >= len(self._entries) or sid in seen:
                raise _corrupt("디렉터리 나무가 항목 밖을 가리키거나 되돌아온다")
            seen.add(sid)
            found.append(sid)
            stack += [self._entries[sid].left, self._entries[sid].right]
        return found


def _corrupt(reason: str) -> ParseError:
    return ParseError(ErrorCode.CORRUPT, f"OLE 복합 파일 서명은 맞지만 구조가 손상됐다: {reason}")
