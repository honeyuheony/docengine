"""변환 서버의 출력 형식 검증과 tar·JSON·markdown 응답 본문 생성 도우미.

/v1/convert와 /v1/jobs가 같은 입력 검증과 출력 직렬화 규칙을 공유하도록 분리한다.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import tarfile
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

from starlette.responses import JSONResponse

from docengine.engines import EngineOptions
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, EngineRole, FormatCode, Image, Page, iter_draw_items, to_json
from docengine.model.versions import view_signature
from docengine.package import (
    FLOW_FILE,
    GZIP_COMPRESSLEVEL,
    PACKAGE_ENCODINGS,
    _image_name,
    _json,
    _known_metadata,
    _page_sizes,
    _relative_href,
    _tail_files_with_flow_refs,
    includes_flow_view,
    is_gzip_entry,
)
from docengine.understand.chunks import CHUNK_SCHEMA_VERSION, DEFAULT_CEILING, TableFormat, chunk
from docengine.understand.markdown import to_markdown
from docengine.view.svg import page_svg
from docengine.view.toc import table_of_contents

UNDERSTANDING_OUTPUTS = frozenset({"markdown", "chunks"})
KNOWN_OUTPUTS = frozenset({"package", "canonical"}) | UNDERSTANDING_OUTPUTS
TAR_END = b"\0" * 1024
CHUNK_CEILING_MIN = 80
CHUNK_CEILING_MAX = 10_000
VALID_CHUNK_TABLE_FORMATS: frozenset[str] = frozenset({"md", "key_value"})
VALID_IMAGE_FORMATS: frozenset[str] = frozenset({"original", "webp"})
#: 요청자 실측값, 이 저장소에서 다시 재지 않음(긴 변 2000·품질 85·6,000만 화소).
DEFAULT_IMAGE_MAX_SIDE = 2000
IMAGE_MAX_SIDE_MIN = 256
IMAGE_MAX_SIDE_MAX = 8192
DEFAULT_IMAGE_QUALITY = 85
IMAGE_QUALITY_MIN = 1
IMAGE_QUALITY_MAX = 100
#: 요청자 실측값, 이 저장소에서 다시 재지 않음. 디코딩 메모리 보호 상한(6,000만 화소).
IMAGE_MAX_PIXELS = 60_000_000
#: 한 장 최대 약 830MB(검토 측정) × 상한이 주 프로세스 추가 메모리 상한이다.
WEBP_MAX_CONCURRENT = 2
# 프로세스 전역 잠금이라 앱 인스턴스·요청 우선순위를 나누지 못한다; 앱별 격리나 우선 배정이 필요해지면 인스턴스별 큐로 바꾼다.
_WEBP_SEMAPHORE = threading.BoundedSemaphore(WEBP_MAX_CONCURRENT)
_WEBP_WAIT_POLL_SECONDS = 0.05
WEBP_TARGET_MEDIA_TYPES: frozenset[str] = frozenset({"image/png", "image/jpeg", "image/bmp", "image/tiff"})
#: 부호 없는 ASCII 10진수만 허용한다(앞자리 0은 /v1/render의 page와 같은 규칙으로 허용).
_INT_PATTERN = re.compile(r"[0-9]+")


class BadField(Exception):
    """폼 필드 값의 형식이 틀렸다. 400(BAD_REQUEST)으로 알린다."""


def parse_outputs(raw: str | None) -> set[str]:
    """outputs 폼 필드를 파싱하고 알 수 없는 출력만 거절한다."""
    outputs = {item.strip() for item in str(raw or "package").split(",") if item.strip()}
    unknown = outputs - KNOWN_OUTPUTS
    if unknown:
        raise ParseError(ErrorCode.UNSUPPORTED_FORMAT, f"모르는 출력 {sorted(unknown)}")
    return outputs


def parse_package_key(form: Any) -> bytes | None:
    text = str(form.get("key") or "")
    if not text:
        return None
    try:
        key = bytes.fromhex(text)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise BadField("key는 64자리 16진 문자열(AES-256 키)이어야 한다")
    return key


def parse_bool_field(form: Any, name: str, *, default: bool) -> bool:
    raw = form.get(name)
    if raw is None:
        return default
    if isinstance(raw, str):
        if raw in ("true", "1"):
            return True
        if raw in ("false", "0"):
            return False
    raise BadField(f'{name}는 "true", "false", "1", "0" 가운데 하나여야 한다')


def parse_int_field(form: Any, name: str, *, default: int, minimum: int, maximum: int) -> int:
    raw = form.get(name)
    if raw is None:
        return default
    if isinstance(raw, str) and _INT_PATTERN.fullmatch(raw):
        try:
            value = int(raw)
        except ValueError:
            pass
        else:
            if minimum <= value <= maximum:
                return value
    raise BadField(f"{name}는 {minimum}~{maximum} 사이 정수여야 한다")


def parse_enum_field(form: Any, name: str, *, default: str, allowed: frozenset[str]) -> str:
    raw = form.get(name)
    if raw is None:
        return default
    if isinstance(raw, str) and raw in allowed:
        return raw
    choices = ", ".join(sorted(allowed))
    raise BadField(f"{name}는 {choices} 가운데 하나여야 한다")


@dataclass(frozen=True)
class ChunkOptions:
    ceiling: int = DEFAULT_CEILING
    context_header: bool = True
    table_format: TableFormat = "md"


DEFAULT_CHUNK_OPTIONS = ChunkOptions()


PackageEncoding = Literal["identity", "gzip"]
ImageFormat = Literal["original", "webp"]


@dataclass(frozen=True)
class ImageOptions:
    format: ImageFormat = "original"
    max_side: int = DEFAULT_IMAGE_MAX_SIDE
    quality: int = DEFAULT_IMAGE_QUALITY


DEFAULT_IMAGE_OPTIONS = ImageOptions()


def _require_pillow_webp() -> None:
    """image_format=webp 요청 시 변환 시작 전에 Pillow와 WebP 인코더 지원 여부를 확인한다(C2-4)."""
    try:
        from PIL import Image as _pil_image  # noqa: F401
        from PIL import ImageOps as _pil_image_ops  # noqa: F401
        from PIL import features as pil_features
    except ImportError as error:
        raise ParseError(
            ErrorCode.MISSING_COMPONENT,
            "image_format=webp에는 Pillow(image extras)가 필요하다",
        ) from error
    if not pil_features.check("webp"):
        raise ParseError(ErrorCode.MISSING_COMPONENT, "설치된 Pillow가 WebP 인코딩을 지원하지 않는다")


def transcode_image_to_webp(
    data: bytes,
    media_type: str,
    *,
    max_side: int = DEFAULT_IMAGE_MAX_SIDE,
    quality: int = DEFAULT_IMAGE_QUALITY,
    check_stop: Callable[[], None] | None = None,
) -> tuple[bytes, str]:
    """대상 래스터 그림을 C2-4 6단계 순서로 WebP 축소한다. 실패하거나 커지면 원본을 그대로 돌려준다."""
    if check_stop is not None:
        check_stop()
    if media_type not in WEBP_TARGET_MEDIA_TYPES:
        return data, media_type
    from PIL import Image as PilImage
    from PIL import ImageOps

    while not _WEBP_SEMAPHORE.acquire(timeout=_WEBP_WAIT_POLL_SECONDS):
        if check_stop is not None:
            check_stop()
    try:
        if check_stop is not None:
            check_stop()
        try:
            # (1) Pillow로 연다(픽셀은 아직 풀지 않는다).
            with PilImage.open(io.BytesIO(data)) as opened:
                # (2) 가로×세로가 6,000만 화소를 넘으면 디코딩 전에 원본을 유지한다.
                width, height = opened.size
                if width * height > IMAGE_MAX_PIXELS:
                    return data, media_type
                # (3) EXIF 회전을 먼저 반영한다.
                img = ImageOps.exif_transpose(opened)
                try:
                    # (4) 긴 변이 image_max_side보다 크면 비율을 지켜 LANCZOS로 줄인다.
                    w, h = img.size
                    long_side = max(w, h)
                    if long_side > max_side:
                        scale = max_side / long_side
                        resized = img.resize(
                            (max(1, round(w * scale)), max(1, round(h * scale))), PilImage.Resampling.LANCZOS
                        )
                        if img is not opened:
                            img.close()
                        img = resized
                    # (5) 알파가 있으면 RGBA, 없으면 RGB로 바꿔 품질 image_quality의 WebP로 인코딩한다.
                    target_mode = "RGBA" if img.has_transparency_data else "RGB"
                    if img.mode != target_mode:
                        converted = img.convert(target_mode)
                        if img is not opened:
                            img.close()
                        img = converted
                    out = io.BytesIO()
                    img.save(out, format="WEBP", quality=quality)
                    encoded = out.getvalue()
                finally:
                    if img is not opened:
                        img.close()
        except Exception:  # noqa: BLE001 - 계약 C2-4: 열기·풀기·인코딩 실패 시 원본을 유지한다
            return data, media_type
    finally:
        _WEBP_SEMAPHORE.release()
    # (6) 결과가 원본 이상의 바이트면 원본을 둔다.
    if len(encoded) >= len(data):
        return data, media_type
    return encoded, "image/webp"


@dataclass(frozen=True)
class ConvertForm:
    data: bytes
    filename: str
    outputs: set[str]
    password: str | None
    package_key: bytes | None
    ocr_images: bool = True
    ocr_furniture_pictures: bool = True
    picture_layout: bool = False
    chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS
    package_encoding: PackageEncoding = "identity"
    include_index: bool = False
    image_options: ImageOptions = DEFAULT_IMAGE_OPTIONS

    def engine_options(self) -> EngineOptions:
        return EngineOptions(
            password=self.password,
            ocr_images=self.ocr_images,
            ocr_furniture_pictures=self.ocr_furniture_pictures,
            picture_layout=self.picture_layout,
        )


async def parse_convert_form(form: Any) -> ConvertForm:
    outputs = parse_outputs(str(form.get("outputs") or "package"))
    upload = form.get("file")
    if upload is None or isinstance(upload, str):
        raise ParseError(ErrorCode.CORRUPT, "file 필드에 문서가 없다")
    data: bytes = await upload.read()
    filename = str(upload.filename or "")
    password = str(form["password"]) if form.get("password") else None
    package_key = parse_package_key(form)
    ocr_images = parse_bool_field(form, "ocr_images", default=True)
    ocr_furniture_pictures = parse_bool_field(form, "ocr_furniture_pictures", default=True)
    picture_layout = parse_bool_field(form, "picture_layout", default=False)
    if "package" in outputs:
        package_encoding = cast(
            PackageEncoding,
            parse_enum_field(form, "package_encoding", default="identity", allowed=PACKAGE_ENCODINGS),
        )
        include_index = parse_bool_field(form, "include_index", default=False)
        image_options = ImageOptions(
            format=cast(
                ImageFormat,
                parse_enum_field(form, "image_format", default="original", allowed=VALID_IMAGE_FORMATS),
            ),
            max_side=parse_int_field(
                form,
                "image_max_side",
                default=DEFAULT_IMAGE_MAX_SIDE,
                minimum=IMAGE_MAX_SIDE_MIN,
                maximum=IMAGE_MAX_SIDE_MAX,
            ),
            quality=parse_int_field(
                form,
                "image_quality",
                default=DEFAULT_IMAGE_QUALITY,
                minimum=IMAGE_QUALITY_MIN,
                maximum=IMAGE_QUALITY_MAX,
            ),
        )
        if image_options.format == "webp":
            _require_pillow_webp()
    else:
        package_encoding = "identity"
        include_index = False
        image_options = DEFAULT_IMAGE_OPTIONS
    if "chunks" in outputs:
        chunk_options = ChunkOptions(
            ceiling=parse_int_field(
                form, "chunk_ceiling", default=DEFAULT_CEILING, minimum=CHUNK_CEILING_MIN, maximum=CHUNK_CEILING_MAX
            ),
            context_header=parse_bool_field(form, "chunk_context_header", default=True),
            table_format=cast(
                Literal["md", "key_value"],
                parse_enum_field(form, "chunk_table_format", default="md", allowed=VALID_CHUNK_TABLE_FORMATS),
            ),
        )
    else:
        chunk_options = DEFAULT_CHUNK_OPTIONS
    return ConvertForm(
        data=data,
        filename=filename,
        outputs=outputs,
        password=password,
        package_key=package_key,
        ocr_images=ocr_images,
        ocr_furniture_pictures=ocr_furniture_pictures,
        picture_layout=picture_layout,
        chunk_options=chunk_options,
        package_encoding=package_encoding,
        include_index=include_index,
        image_options=image_options,
    )


def _tar_parts(name: str, content: bytes) -> tuple[bytes, bytes]:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(content), 0, 0o644
    header = info.tobuf(format=tarfile.USTAR_FORMAT)
    padding = b"\0" * ((512 - len(content) % 512) % 512)
    return header, header + content + padding


def tar_entry(name: str, content: bytes) -> bytes:
    _, entry = _tar_parts(name, content)
    return entry


def no_output(canonical: Canonical) -> None:
    return None


def canonical_libreoffice_version(canonical: Canonical) -> str | None:
    """정본의 쪽을 LibreOffice 조판으로 실제로 만들었을 때 그 판을 돌려준다."""
    if not canonical.pages:
        return None
    for info in canonical.engine_log.engines:
        if info.role is EngineRole.LAYOUT_BACKEND and info.name == "libreoffice":
            return info.version
    return None


def document_view_signature(
    format_code: FormatCode | None,
    *,
    has_pages: bool,
    has_grids: bool = False,
    layout_backend: tuple[str, str] | None = None,
) -> str:
    """흐름 보기 수록 여부와 실제 LibreOffice 조판 판으로 문서별 head.json view_signature를 만든다."""
    has_flow = includes_flow_view(format_code, has_pages=has_pages, has_grids=has_grids)
    lo_version = (
        layout_backend[1] if has_pages and layout_backend is not None and layout_backend[0] == "libreoffice" else None
    )
    return view_signature(has_flow=has_flow, libreoffice_version=lo_version)


def canonical_view_signature(canonical: Canonical) -> str:
    """보관·공유된 정본으로 문서별 head.json view_signature를 만든다."""
    has_pages = bool(canonical.pages)
    has_flow = includes_flow_view(canonical.metadata.format, has_pages=has_pages, has_grids=bool(canonical.grids))
    return view_signature(has_flow=has_flow, libreoffice_version=canonical_libreoffice_version(canonical))


PackageTailResult = tuple[list[tuple[str, bytes]], dict[str, Any], list[str] | None]


def output_of(task: Callable[..., Any], arguments: tuple[Any, ...], canonical: Canonical, images: Any) -> Any:
    return task(canonical, *arguments)


def package_output_of(
    task: Callable[..., Any],
    arguments: tuple[Any, ...],
    canonical: Canonical,
    images: Mapping[str, tuple[bytes, str]],
) -> Any:
    media_types = {ref: media_type for ref, (_, media_type) in images.items()}
    return task(canonical, *arguments, media_types)


def _package_tail_with_flow_refs(
    canonical: Canonical,
    outputs: set[str] | frozenset[str] = frozenset({"package"}),
    filename: str = "",
    chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS,
    image_media_types: Mapping[str, str] | None = None,
) -> tuple[list[tuple[str, bytes]], list[str] | None]:
    """패키지 끝 파일(글 층 → [flow.html → flow.css] → search.json → canonical.json → [chunks.json] → [markdown.md])과 흐름 보기 그림 ref 목록."""
    files, flow_refs = _tail_files_with_flow_refs(canonical, image_media_types)
    if "chunks" in outputs:
        items = chunk(
            canonical,
            ceiling=chunk_options.ceiling,
            context_header=chunk_options.context_header,
            table_format=chunk_options.table_format,
            source_name=filename,
        )
        files.append(("chunks.json", _json({"schema_version": CHUNK_SCHEMA_VERSION, "chunks": items})))
    if "markdown" in outputs:
        files.append(("markdown.md", to_markdown(canonical).encode("utf-8")))
    return files, flow_refs


def package_tail_files(
    canonical: Canonical,
    outputs: set[str] | frozenset[str] = frozenset({"package"}),
    filename: str = "",
    chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS,
    image_media_types: Mapping[str, str] | None = None,
) -> list[tuple[str, bytes]]:
    """패키지 끝 파일(search.json → canonical.json → [chunks.json] → [markdown.md])."""
    files, _ = _package_tail_with_flow_refs(canonical, outputs, filename, chunk_options, image_media_types)
    return files


def complete_metadata_of(canonical: Canonical) -> dict[str, Any]:
    return {
        "page_count": len(canonical.pages or ()),
        "toc": table_of_contents(canonical),
        "page_sizes": _page_sizes(canonical),
        "metadata": _known_metadata(canonical),
    }


def package_tail_and_meta(
    canonical: Canonical,
    outputs: set[str] | frozenset[str] = frozenset({"package"}),
    filename: str = "",
    chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS,
    image_media_types: Mapping[str, str] | None = None,
) -> PackageTailResult:
    """패키지 끝 파일, complete.json 조립용 메타, 흐름 보기 그림 ref 목록을 작업자 안에서 함께 만든다."""
    files, flow_refs = _package_tail_with_flow_refs(canonical, outputs, filename, chunk_options, image_media_types)
    return files, complete_metadata_of(canonical), flow_refs


def stream_pooled_package_files(
    head: bytes,
    pages: Iterator[Page],
    images: Mapping[str, tuple[bytes, str]],
    finish_tail: Callable[[], PackageTailResult],
    *,
    include_index: bool = False,
    entries_index: Mapping[str, dict[str, Any]] | None = None,
    image_options: ImageOptions = DEFAULT_IMAGE_OPTIONS,
    check_stop: Callable[[], None] | None = None,
) -> Iterator[tuple[str, bytes]]:
    """정본 객체를 서버 힙에 올리지 않고 docengine.package 규칙과 바이트까지 같은 패키지 흐름을 만든다."""
    digests: dict[str, str] = {}
    page_images: dict[str, list[str]] = {}
    use_webp = image_options.format == "webp"
    prepared: dict[str, tuple[bytes, str]] = {}

    def recorded(name: str, content: bytes) -> tuple[str, bytes]:
        digests[name] = hashlib.sha256(content).hexdigest()
        return name, content

    yield recorded("head.json", head)
    stored: set[str] = set()
    for page in pages:
        if check_stop is not None:
            check_stop()
        refs_on_page: list[str] = []
        seen_on_page: set[str] = set()
        new_images: list[tuple[str, bytes]] = []
        page_image_view: Mapping[str, tuple[bytes, str]] = prepared if use_webp else images
        for item in iter_draw_items(page.items):
            if isinstance(item, Image) and item.ref in images:
                if use_webp:
                    if item.ref not in prepared:
                        if check_stop is not None:
                            check_stop()
                        raw_img, raw_mt = images[item.ref]
                        prepared[item.ref] = transcode_image_to_webp(
                            raw_img,
                            raw_mt,
                            max_side=image_options.max_side,
                            quality=image_options.quality,
                            check_stop=check_stop,
                        )
                    data, media_type = prepared[item.ref]
                else:
                    data, media_type = images[item.ref]
                image_name = _image_name(item.ref, media_type)
                if image_name not in seen_on_page:
                    seen_on_page.add(image_name)
                    refs_on_page.append(image_name)
                if item.ref not in stored:
                    stored.add(item.ref)
                    new_images.append((image_name, data))
        page_images[str(page.page)] = refs_on_page
        if check_stop is not None:
            check_stop()
        yield recorded(f"pages/{page.page:04d}.svg", page_svg(page, page_image_view, _relative_href).encode("utf-8"))
        for image_name, data in new_images:
            yield recorded(image_name, data)
    tail, complete_meta, flow_refs = finish_tail()
    flow_images: list[str] | None = None
    new_flow_images: list[tuple[str, bytes]] = []
    renamed_srcs: dict[bytes, bytes] = {}
    if flow_refs is not None:
        flow_images = []
        for ref in flow_refs:
            if ref not in images:
                continue
            raw_img, raw_mt = images[ref]
            orig_name = _image_name(ref, raw_mt)
            if use_webp:
                if ref not in prepared:
                    if check_stop is not None:
                        check_stop()
                    prepared[ref] = transcode_image_to_webp(
                        raw_img,
                        raw_mt,
                        max_side=image_options.max_side,
                        quality=image_options.quality,
                        check_stop=check_stop,
                    )
                data, media_type = prepared[ref]
            else:
                data, media_type = raw_img, raw_mt
            final_name = _image_name(ref, media_type)
            flow_images.append(final_name)
            if final_name != orig_name:
                renamed_srcs[f'<img src="{orig_name}"'.encode("ascii")] = f'<img src="{final_name}"'.encode("ascii")
            if ref not in stored:
                stored.add(ref)
                new_flow_images.append((final_name, data))
    flow_images_emitted = False
    for name, content in tail:
        if name == FLOW_FILE and renamed_srcs:
            for old_src, new_src in renamed_srcs.items():
                content = content.replace(old_src, new_src)
        if name == "search.json" and new_flow_images and not flow_images_emitted:
            flow_images_emitted = True
            for image_name, data in new_flow_images:
                yield recorded(image_name, data)
        yield recorded(name, content)
    if new_flow_images and not flow_images_emitted:
        for image_name, data in new_flow_images:
            yield recorded(image_name, data)
    complete_payload: dict[str, Any] = {**complete_meta, "files": digests}
    if flow_images is not None:
        complete_payload["flow_images"] = flow_images
    if include_index:
        complete_payload["entries"] = dict(entries_index or {})
        complete_payload["page_images"] = page_images
    yield "complete.json", _json(complete_payload)


def outputs_body(
    canonical: Canonical,
    outputs: set[str],
    filename: str,
    chunk_options: ChunkOptions = DEFAULT_CHUNK_OPTIONS,
) -> tuple[bytes, str]:
    """(응답 본문, media type). 출력 하나는 그 형식 그대로, 여럿은 출력 이름을 키로 둔 JSON이다."""
    if outputs == {"canonical"}:
        return to_json(canonical).encode("utf-8"), "application/json"
    if outputs == {"markdown"}:
        return to_markdown(canonical).encode("utf-8"), "text/markdown; charset=utf-8"
    found: dict[str, Any] = {}
    if "canonical" in outputs:
        found["canonical"] = json.loads(to_json(canonical))
    if "markdown" in outputs:
        found["markdown"] = to_markdown(canonical)
    if "chunks" in outputs:
        found["chunks"] = chunk(
            canonical,
            ceiling=chunk_options.ceiling,
            context_header=chunk_options.context_header,
            table_format=chunk_options.table_format,
            source_name=filename,
        )
    return bytes(JSONResponse(found["chunks"] if outputs == {"chunks"} else found).body), "application/json"


def encode_tar_chunks(
    files: Iterable[tuple[str, bytes]],
    *,
    package_encoding: str = "identity",
    seal: Callable[[str, bytes], bytes] | None = None,
    entries_out: dict[str, dict[str, Any]] | None = None,
) -> Iterator[bytes]:
    """패키지 항목 목록을 C2-3 순서(원본 → gzip → 암호화 → USTAR)로 인코딩하고 실제 tar 오프셋을 기록한다."""
    cursor = 0
    for name, raw in files:
        compressed = is_gzip_entry(name, package_encoding)
        payload = gzip.compress(raw, compresslevel=GZIP_COMPRESSLEVEL, mtime=0) if compressed else raw
        if seal is not None:
            payload = seal(name, payload)
        header, entry_bytes = _tar_parts(name, payload)
        if entries_out is not None and name != "complete.json":
            entries_out[name] = {
                "offset": cursor + len(header),
                "size": len(payload),
                "raw_size": len(raw),
                "encoding": "gzip" if compressed else "identity",
                "encrypted": seal is not None,
            }
        cursor += len(entry_bytes)
        yield entry_bytes
    yield TAR_END


def package_tar_chunks(
    head: bytes,
    pages: Iterator[Page],
    images: Mapping[str, tuple[bytes, str]],
    finish_tail: Callable[[], PackageTailResult],
    *,
    package_encoding: str = "identity",
    include_index: bool = False,
    image_options: ImageOptions = DEFAULT_IMAGE_OPTIONS,
    seal: Callable[[str, bytes], bytes] | None = None,
    guard: Callable[[Iterator[tuple[str, bytes]]], Iterator[tuple[str, bytes]]] | None = None,
    check_stop: Callable[[], None] | None = None,
) -> Iterator[bytes]:
    """스트리밍 변환과 비동기 작업 API가 같은 tar 바이트를 내도록 패키지 흐름·압축·암호화·색인을 한 곳에서 조립한다."""
    entries_index: dict[str, dict[str, Any]] | None = {} if include_index else None
    files = stream_pooled_package_files(
        head,
        pages,
        images,
        finish_tail,
        include_index=include_index,
        entries_index=entries_index,
        image_options=image_options,
        check_stop=check_stop,
    )
    if guard is not None:
        files = guard(files)
    return encode_tar_chunks(
        files,
        package_encoding=package_encoding,
        seal=seal,
        entries_out=entries_index,
    )


def tar_chunks_with_error(
    chunks: Iterator[bytes],
    seal: Callable[[str, bytes], bytes] | None,
    on_failure: Callable[[ParseError], None],
) -> Iterator[bytes]:
    """첫 쪽 뒤에는 상태 코드를 바꿀 수 없으므로 실패를 압축하지 않은 끝 항목 error.json으로 알린다(REQ-SRV-023·C2-3)."""
    try:
        yield from chunks
    except ParseError as error:
        on_failure(error)
        report = json.dumps({"error": error.code.value, "message": error.message}, ensure_ascii=False).encode("utf-8")
        yield tar_entry("error.json", seal("error.json", report) if seal else report)
        yield TAR_END
