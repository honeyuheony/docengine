"""뷰 패키지(REQ-SRV-001~010): 정본에서 쪽 단위로 꺼낼 수 있는 파일 묶음을 만들고, 검증·암호화·검색한다.

파일 차례: head.json → 쪽마다 쪽 파일·처음 쓰인 그림·썸네일 → 글 층 전체 → search.json → canonical.json → complete.json.
한 파일로 옮길 때는 이 차례대로 쌓은 비압축 tar를 쓴다. 파일 배치 설명: docs/spec/package.md
"""

from __future__ import annotations

import dataclasses
import gzip
import hashlib
import io
import json
import os
import re
import tarfile
import unicodedata
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any, BinaryIO

from docengine.errors import ErrorCode, ParseError

# 패키지 목록에 쓰는 판이라 이 모듈에서도 내보낸다. 정의는 model에 있다(needs_reprocess의 기본값).
from docengine.model import VIEW_OUTPUT_VERSION as VIEW_OUTPUT_VERSION
from docengine.model import (
    Box,
    Canonical,
    FormatCode,
    GlyphRun,
    Image,
    Page,
    iter_draw_items,
    to_json,
)
from docengine.model import types as _model_types
from docengine.view.flow import _flow_view_with_refs, _grid_view
from docengine.view.svg import page_svg
from docengine.view.text_layer import _reading_order, _segments
from docengine.view.toc import table_of_contents

PACKAGE_VERSION = "1.0"
#: 쪽 모델이 없는 문서·스프레드시트의 흐름 보기 HTML과 스타일시트(REQ-ENG-047·VIEW-006·SRV-042).
FLOW_FILE = "flow.html"
FLOW_CSS_FILE = "flow.css"
#: (파일 경로, 바이트) 목록. 차례가 곧 패키지 차례다.
PackageFiles = list[tuple[str, bytes]]
#: SVG 문자열과 폭(화소)을 받아 PNG 바이트를 돌려주는 래스터 함수. 썸네일과 raster 방식 쪽 그림을 만든다.
Rasterize = Callable[[str, int], bytes]
THUMB_WIDTHS = (160, 320)
#: raster 방식 쪽 PNG 해상도(REQ-VIEW-001 기본 144dpi).
RASTER_DPI = 144
NONCE_BYTES = 12
PACKAGE_ENCODINGS = frozenset({"identity", "gzip"})
GZIP_COMPRESSLEVEL = 6
_UNCOMPRESSED_ENTRIES = frozenset({"head.json", "complete.json", "error.json"})
_FLOW_WITH_PAGES_FORMATS = frozenset({FormatCode.XLSX, FormatCode.ODS, FormatCode.CSV})
_FLOW_IMG_REF = re.compile(rb'<img src="images/([0-9a-f]{64})\.[a-z0-9]+"')
_EXTENSIONS = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/bmp": "bmp",
    "image/svg+xml": "svg",
    "image/webp": "webp",
}


def is_gzip_entry(name: str, package_encoding: str) -> bool:
    """package_encoding이 gzip일 때 항목별 gzip 압축 대상인지 판정한다(C2-3)."""
    if package_encoding != "gzip":
        return False
    return name not in _UNCOMPRESSED_ENTRIES and not name.startswith("images/")


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _image_name(ref: str, media_type: str) -> str:
    return f"images/{ref}.{_EXTENSIONS.get(media_type, 'bin')}"


def _known_metadata(canonical: Canonical) -> dict[str, Any]:
    return {key: value for key, value in dataclasses.asdict(canonical.metadata).items() if value is not None}


def _page_sizes(canonical: Canonical) -> list[list[float]]:
    return [[page.width, page.height] for page in canonical.pages or ()]


def _head(
    canonical: Canonical,
    raster: bool,
    *,
    parse_signature: str | None = None,
    view_signature: str | None = None,
    package_encoding: str | None = None,
) -> bytes:
    payload: dict[str, Any] = {
        "package_version": PACKAGE_VERSION,
        "schema_version": canonical.schema_version,
        "result_version": dataclasses.asdict(canonical.result_version),
        "view_output": _model_types.VIEW_OUTPUT_VERSION,
        "source_sha256": canonical.metadata.sha256,
        "metadata": _known_metadata(canonical),
        "mode": "raster" if raster else "vector",
        "page_sizes": _page_sizes(canonical),
    }
    if parse_signature is not None:
        payload["parse_signature"] = parse_signature
    if view_signature is not None:
        payload["view_signature"] = view_signature
    if package_encoding is not None:
        payload["package_encoding"] = package_encoding
    return _json(payload)


def includes_flow_view(
    format_code: FormatCode | None,
    *,
    has_pages: bool,
    has_grids: bool = False,
    raster: bool = False,
) -> bool:
    """패키지에 flow.html·flow.css를 담는지 판정한다(쪽 없음 또는 비래스터 xlsx·ods·csv 격자)."""
    if not has_pages:
        return True
    if raster:
        return False
    return format_code in _FLOW_WITH_PAGES_FORMATS and has_grids


def _include_flow_view(canonical: Canonical, *, raster: bool = False) -> bool:
    return includes_flow_view(
        canonical.metadata.format,
        has_pages=bool(canonical.pages),
        has_grids=bool(canonical.grids),
        raster=raster,
    )


def _flow_files_and_refs(
    canonical: Canonical,
    image_media_types: Mapping[str, str] | None = None,
) -> tuple[bytes, bytes, list[str]]:
    if canonical.grids:
        html, css = _grid_view(canonical)
        return html.encode("utf-8"), css.encode("utf-8"), []
    html, css, refs = _flow_view_with_refs(canonical, image_media_types, _image_name)
    return html.encode("utf-8"), css.encode("utf-8"), refs


def _canonical_file(canonical: Canonical) -> bytes:
    """engine_log.timings는 변환마다 달라지므로 비워서 같은 문서가 같은 바이트가 되게 한다."""
    untimed = dataclasses.replace(canonical, engine_log=dataclasses.replace(canonical.engine_log, timings=()))
    return to_json(untimed).encode("utf-8")


def _complete_file(
    canonical: Canonical,
    digests: dict[str, str],
    *,
    flow_images: Sequence[str] | None = None,
) -> bytes:
    payload: dict[str, Any] = {
        "page_count": len(canonical.pages or ()),
        "toc": table_of_contents(canonical),
        "files": digests,
        "page_sizes": _page_sizes(canonical),
        "metadata": _known_metadata(canonical),
    }
    if flow_images is not None:
        payload["flow_images"] = list(flow_images)
    return _json(payload)


def _spans_by_page(canonical: Canonical) -> dict[int, list[dict[str, Any]]]:
    """쪽마다 page_spans를 부르면 문서 전체를 쪽 수만큼 다시 계산해 조립 시간의 대부분을 쓰므로 한 번에 나눈다."""
    runs = {
        item.id: (page.page, item)
        for page in canonical.pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun)
    }
    spans: dict[int, list[dict[str, Any]]] = {}
    for element in _reading_order(canonical):
        for segment in _segments(element, runs):
            spans.setdefault(segment.page, []).append(
                {
                    "eid": element.id,
                    "off": segment.start,
                    "text": (element.text or "")[segment.start : segment.end],
                    "box": [round(value, 3) for value in segment.box],
                }
            )
    return spans


def _text_file(page: Page, spans: list[dict[str, Any]]) -> tuple[str, bytes]:
    return f"text/{page.page:04d}.json", _json({"page": page.page, "spans": spans})


def _relative_href(ref: str, media_type: str) -> str:
    return "../" + _image_name(ref, media_type)


def stream_head(
    format_code: FormatCode,
    source_sha256: str,
    first_page: Page | None,
    *,
    parse_signature: str | None = None,
    view_signature: str | None = None,
    package_encoding: str | None = None,
) -> bytes:
    """첫 쪽 시점에 아는 값만 담는다. 전체 쪽 크기와 메타데이터는 complete.json에 있다."""
    payload: dict[str, Any] = {
        "package_version": PACKAGE_VERSION,
        "schema_version": _model_types.SCHEMA_VERSION,
        "result_version": dataclasses.asdict(_model_types.RESULT_VERSION),
        "view_output": _model_types.VIEW_OUTPUT_VERSION,
        "source_sha256": source_sha256,
        "metadata": {"format": format_code, "sha256": source_sha256},
        "mode": "vector",
        "page_sizes": [[first_page.width, first_page.height]] if first_page is not None else [],
    }
    if parse_signature is not None:
        payload["parse_signature"] = parse_signature
    if view_signature is not None:
        payload["view_signature"] = view_signature
    if package_encoding is not None:
        payload["package_encoding"] = package_encoding
    return _json(payload)


def _tail_files_with_flow_refs(
    canonical: Canonical,
    image_media_types: Mapping[str, str] | None = None,
) -> tuple[list[tuple[str, bytes]], list[str] | None]:
    """정본이 필요한 글 층·흐름 보기·색인·정본 파일과 흐름 보기가 참조한 그림 ref 목록(흐름 보기가 없으면 None)."""
    files: list[tuple[str, bytes]] = []
    search_pages = []
    spans_by_page = _spans_by_page(canonical)
    for page in canonical.pages or ():
        spans = spans_by_page.get(page.page, [])
        files.append(_text_file(page, spans))
        search_pages.append({"page": page.page, "spans": spans})
    flow_refs: list[str] | None = None
    if _include_flow_view(canonical):
        flow_bytes, flow_css_bytes, flow_refs = _flow_files_and_refs(canonical, image_media_types)
        files.append((FLOW_FILE, flow_bytes))
        files.append((FLOW_CSS_FILE, flow_css_bytes))
    files.append(("search.json", _json({"pages": search_pages})))
    files.append(("canonical.json", _canonical_file(canonical)))
    return files, flow_refs


def tail_files(
    canonical: Canonical,
    images: Mapping[str, tuple[bytes, str]] | None = None,
) -> list[tuple[str, bytes]]:
    """정본이 필요한 글 층·흐름 보기·색인·정본 파일."""
    media_types = {ref: media_type for ref, (_, media_type) in images.items()} if images else None
    files, _ = _tail_files_with_flow_refs(canonical, media_types)
    return files


def stream_files(
    head: bytes,
    pages: Iterable[Page],
    images: Mapping[str, tuple[bytes, str]],
    finish: Callable[[], Canonical],
    tail: Callable[[Canonical], list[tuple[str, bytes]]] = tail_files,
) -> Iterator[tuple[str, bytes]]:
    """쪽을 받는 대로 쪽 파일과 새 그림을 내고, finish가 돌려준 정본으로 tail이 만든 끝 파일과 완결 목록을 낸다."""
    digests: dict[str, str] = {}

    def recorded(name: str, content: bytes) -> tuple[str, bytes]:
        digests[name] = hashlib.sha256(content).hexdigest()
        return name, content

    yield recorded("head.json", head)
    stored: set[str] = set()
    for page in pages:
        yield recorded(f"pages/{page.page:04d}.svg", page_svg(page, images, _relative_href).encode("utf-8"))
        for item in iter_draw_items(page.items):
            if isinstance(item, Image) and item.ref in images and item.ref not in stored:
                stored.add(item.ref)
                data, media_type = images[item.ref]
                yield recorded(_image_name(item.ref, media_type), data)
    canonical = finish()
    if tail is tail_files:
        # 기본 tail_files일 때만 그림 media_type을 함께 넘겨 흐름 보기 <img>와 flow_images를 연결한다.
        media_types = {ref: media_type for ref, (_, media_type) in images.items()} if images else None
        tail_entries, flow_refs = _tail_files_with_flow_refs(canonical, media_types)
    else:
        tail_entries = tail(canonical)
        flow_content = next((content for name, content in tail_entries if name == FLOW_FILE), None)
        flow_refs = (
            list(dict.fromkeys(match.group(1).decode("ascii") for match in _FLOW_IMG_REF.finditer(flow_content)))
            if flow_content is not None
            else None
        )
    flow_images: list[str] | None = None
    new_flow_images: list[tuple[str, bytes]] = []
    if flow_refs is not None:
        flow_images = []
        for ref in flow_refs:
            if ref in images:
                data, media_type = images[ref]
                image_name = _image_name(ref, media_type)
                flow_images.append(image_name)
                if ref not in stored:
                    stored.add(ref)
                    new_flow_images.append((image_name, data))
    flow_images_emitted = False
    for name, content in tail_entries:
        if name == "search.json" and new_flow_images and not flow_images_emitted:
            flow_images_emitted = True
            for image_name, data in new_flow_images:
                yield recorded(image_name, data)
        yield recorded(name, content)
    if new_flow_images and not flow_images_emitted:
        for image_name, data in new_flow_images:
            yield recorded(image_name, data)
    yield "complete.json", _complete_file(canonical, digests, flow_images=flow_images)


def build_package(
    canonical: Canonical,
    images: Mapping[str, tuple[bytes, str]],
    *,
    include_canonical: bool = True,
    rasterize: Rasterize | None = None,
    raster: bool = False,
    parse_signature: str | None = None,
    view_signature: str | None = None,
    package_encoding: str | None = None,
) -> PackageFiles:
    """raster이면 쪽 SVG·글 층·정본 대신 쪽 PNG만 담는다(REQ-SRV-009). 썸네일과 쪽 PNG는 rasterize가 있을 때만 만든다."""
    if raster and rasterize is None:
        raise ParseError(ErrorCode.MISSING_COMPONENT, "raster 방식 패키지에는 쪽을 PNG로 그릴 래스터 함수가 필요하다")
    files: PackageFiles = [
        (
            "head.json",
            _head(
                canonical,
                raster,
                parse_signature=parse_signature,
                view_signature=view_signature,
                package_encoding=package_encoding,
            ),
        )
    ]
    stored: set[str] = set()
    search_pages = []
    text_files: PackageFiles = []
    spans_by_page = _spans_by_page(canonical)

    for page in canonical.pages or ():
        number = f"{page.page:04d}"
        svg = page_svg(page, images, _relative_href)
        spans = spans_by_page.get(page.page, [])
        if raster:
            assert rasterize is not None
            files.append(
                (f"pages/{number}.png", rasterize(page_svg(page, images), round(page.width / 72 * RASTER_DPI)))
            )
            search_pages.append({"page": page.page, "spans": [{k: s[k] for k in ("eid", "off", "box")} for s in spans]})
        else:
            files.append((f"pages/{number}.svg", svg.encode("utf-8")))
            text_files.append(_text_file(page, spans))
            search_pages.append({"page": page.page, "spans": spans})
            for item in iter_draw_items(page.items):
                if isinstance(item, Image) and item.ref in images and item.ref not in stored:
                    stored.add(item.ref)
                    data, media_type = images[item.ref]
                    files.append((_image_name(item.ref, media_type), data))
        if rasterize is not None:
            preview = page_svg(page, images)
            files.extend((f"thumbs/{number}-{width}.png", rasterize(preview, width)) for width in THUMB_WIDTHS)
    files.extend(text_files)
    flow_images: list[str] | None = None
    if _include_flow_view(canonical, raster=raster):
        media_types = {ref: media_type for ref, (_, media_type) in images.items()} if images else None
        flow_bytes, flow_css_bytes, flow_refs = _flow_files_and_refs(canonical, media_types)
        files.append((FLOW_FILE, flow_bytes))
        files.append((FLOW_CSS_FILE, flow_css_bytes))
        flow_images = []
        for ref in flow_refs:
            if ref in images:
                data, media_type = images[ref]
                image_name = _image_name(ref, media_type)
                flow_images.append(image_name)
                if ref not in stored:
                    stored.add(ref)
                    files.append((image_name, data))
    files.append(("search.json", _json({"pages": search_pages})))
    if include_canonical and not raster:
        files.append(("canonical.json", _canonical_file(canonical)))
    digests = {name: hashlib.sha256(data).hexdigest() for name, data in files}
    files.append(("complete.json", _complete_file(canonical, digests, flow_images=flow_images)))
    return files


def write_tar(files: Sequence[tuple[str, bytes]], stream: BinaryIO) -> None:
    """패키지 차례대로 쌓은 비압축 tar. 시각·소유자를 고정해 같은 패키지는 같은 바이트가 된다."""
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in files:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mtime = 0
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _verify_entries(
    entries: Any,
    contents: Mapping[str, bytes],
    tar_layout: Mapping[str, tuple[int, int]],
    *,
    tar_len: int,
    package_encoding: str,
    encrypted: bool,
) -> None:
    if not isinstance(entries, dict):
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "complete.json의 entries가 객체가 아니다")
    expected_names = set(contents) - {"complete.json"}
    if set(entries) != expected_names:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "complete.json의 entries 목록이 패키지 파일과 다르다")
    for name, meta in entries.items():
        if not isinstance(meta, dict):
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"entries[{name}]가 객체가 아니다")
        actual_offset, actual_size = tar_layout[name]
        offset = meta.get("offset")
        size = meta.get("size")
        raw_size = meta.get("raw_size")
        if not (_is_strict_int(offset) and _is_strict_int(size) and _is_strict_int(raw_size)):
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"entries[{name}]의 오프셋·크기가 정수가 아니다")
        if offset != actual_offset or size != actual_size or offset < 0 or offset + size > tar_len:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"entries[{name}]의 tar 위치·크기가 실제 tar와 다르다")
        if raw_size != len(contents[name]):
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"entries[{name}]의 raw_size가 원본 길이와 다르다")
        expected_encoding = "gzip" if is_gzip_entry(name, package_encoding) else "identity"
        if meta.get("encoding") != expected_encoding:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"entries[{name}]의 encoding이 실제 인코딩과 다르다")
        if meta.get("encrypted") is not encrypted:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"entries[{name}]의 encrypted 표시가 실제 암호화와 다르다")


def read_package(data: bytes, *, key: bytes | None = None) -> PackageFiles:
    """tar를 읽고(키가 있으면 복호화) gzip 해제 뒤 complete.json 해시·색인을 검증한다. 어긋나면 PACKAGE_CORRUPT."""
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            raw_entries: list[tuple[str, bytes, int, int]] = []
            seen: set[str] = set()
            for member in archive.getmembers():
                if member.name in seen:
                    raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"패키지에 같은 이름의 항목 {member.name}이 겹친다")
                seen.add(member.name)
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"패키지에 파일이 아닌 항목 {member.name}이 있다")
                raw_entries.append((member.name, extracted.read(), member.offset_data, member.size))
    except tarfile.TarError as error:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"패키지 tar를 읽지 못했다: {error}") from error

    tar_layout = {name: (offset_data, size) for name, _, offset_data, size in raw_entries}
    extracted_files: PackageFiles = [(name, payload) for name, payload, _, _ in raw_entries]
    if key is not None:
        extracted_files = decrypt_package(extracted_files, key)

    extracted_map = dict(extracted_files)
    package_encoding = "identity"
    if "head.json" in extracted_map:
        try:
            head_obj = json.loads(extracted_map["head.json"])
        except (ValueError, UnicodeDecodeError) as error:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"head.json을 읽지 못했다: {error}") from error
        if not isinstance(head_obj, dict):
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, "head.json이 JSON 객체가 아니다")
        raw_encoding = head_obj.get("package_encoding", "identity")
        if not isinstance(raw_encoding, str) or raw_encoding not in PACKAGE_ENCODINGS:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"알 수 없는 package_encoding: {raw_encoding!r}")
        package_encoding = raw_encoding

    files: PackageFiles = []
    for name, payload in extracted_files:
        if is_gzip_entry(name, package_encoding):
            try:
                payload = gzip.decompress(payload)
            except (OSError, EOFError, zlib.error) as error:
                raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"{name}의 gzip 압축을 풀지 못했다: {error}") from error
        files.append((name, payload))

    verify_package(files)
    contents = dict(files)
    complete = json.loads(contents["complete.json"])
    if "entries" in complete:
        _verify_entries(
            complete["entries"],
            contents,
            tar_layout,
            tar_len=len(data),
            package_encoding=package_encoding,
            encrypted=key is not None,
        )
    return files


def verify_package(files: Sequence[tuple[str, bytes]]) -> None:
    contents = dict(files)
    if "complete.json" not in contents:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "complete.json이 없는 패키지다")
    try:
        complete = json.loads(contents["complete.json"])
        listed = complete["files"]
    except (ValueError, UnicodeDecodeError, KeyError, TypeError) as error:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"complete.json을 읽지 못했다: {error}") from error
    if not isinstance(listed, dict):
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "complete.json의 files가 객체가 아니다")
    if set(listed) != set(contents) - {"complete.json"}:
        raise ParseError(ErrorCode.PACKAGE_CORRUPT, "complete.json의 파일 목록과 패키지 파일이 다르다")
    for name, digest in listed.items():
        if hashlib.sha256(contents[name]).hexdigest() != digest:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"{name}의 해시가 complete.json과 다르다")


def _cipher(key: bytes) -> Any:
    if len(key) != 32:
        raise ValueError(f"AES-256-GCM 키는 32바이트여야 한다: {len(key)}바이트")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM(key)


def file_sealer(key: bytes) -> Callable[[str, bytes], bytes]:
    """파일마다 AES-256-GCM(무작위 96비트 nonce, 추가 인증 데이터는 경로). 결과 바이트는 nonce + 암호문이다."""
    cipher = _cipher(key)

    def seal(name: str, data: bytes) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        sealed: bytes = nonce + cipher.encrypt(nonce, data, name.encode("utf-8"))
        return sealed

    return seal


def encrypt_package(files: Sequence[tuple[str, bytes]], key: bytes) -> PackageFiles:
    seal = file_sealer(key)
    return [(name, seal(name, data)) for name, data in files]


def decrypt_package(files: Sequence[tuple[str, bytes]], key: bytes) -> PackageFiles:
    from cryptography.exceptions import InvalidTag

    cipher = _cipher(key)
    opened = []
    for name, data in files:
        if len(data) < NONCE_BYTES:
            raise ParseError(ErrorCode.PACKAGE_CORRUPT, f"{name}이 nonce 길이보다 짧다")
        try:
            opened.append((name, cipher.decrypt(data[:NONCE_BYTES], data[NONCE_BYTES:], name.encode("utf-8"))))
        except InvalidTag as error:
            raise ParseError(
                ErrorCode.PACKAGE_CORRUPT, f"{name}을 풀지 못했다(키가 다르거나 파일이 바뀌었다)"
            ) from error
    return opened


def _normalized(text: str) -> list[tuple[str, int]]:
    """공백을 빼고 전각·반각을 맞춘 (글자, 원래 글자 번호) 목록."""
    return [
        (folded, index)
        for index, char in enumerate(text)
        for folded in unicodedata.normalize("NFKC", char)
        if not folded.isspace()
    ]


def search_package(files: Mapping[str, bytes], phrase: str) -> list[tuple[int, Box]]:
    """search.json에서 구절을 찾아 (쪽 번호, 글 층 구간 상자)를 돌려준다. 공백·줄바꿈·전각 반각 차이를 무시한다."""
    wanted = "".join(char for char, _ in _normalized(phrase))
    if not wanted:
        return []
    hits: list[tuple[int, Box]] = []
    for page in json.loads(files["search.json"])["pages"]:
        letters: list[tuple[str, int]] = []
        for number, span in enumerate(page["spans"]):
            letters.extend((char, number) for char, _ in _normalized(span.get("text", "")))
        joined = "".join(char for char, _ in letters)
        position = joined.find(wanted)
        while position >= 0:
            for number in sorted({letters[i][1] for i in range(position, position + len(wanted))}):
                box = tuple(page["spans"][number]["box"])
                if (page["page"], box) not in hits:
                    hits.append((page["page"], box))
            position = joined.find(wanted, position + 1)
    return hits
