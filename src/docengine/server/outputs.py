"""변환 서버의 출력 형식 검증과 tar·JSON·markdown 응답 본문 생성 도우미.

/v1/convert와 /v1/jobs가 같은 입력 검증과 출력 직렬화 규칙을 공유하도록 분리한다.
"""

from __future__ import annotations

import hashlib
import json
import tarfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from starlette.responses import JSONResponse

from docengine.engines import EngineOptions
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, Image, Page, iter_draw_items, to_json
from docengine.package import (
    _image_name,
    _json,
    _known_metadata,
    _page_sizes,
    _relative_href,
    tail_files,
)
from docengine.understand.chunks import chunk
from docengine.understand.markdown import to_markdown
from docengine.view.svg import page_svg
from docengine.view.toc import table_of_contents

UNDERSTANDING_OUTPUTS = frozenset({"markdown", "chunks"})
KNOWN_OUTPUTS = frozenset({"package", "canonical"}) | UNDERSTANDING_OUTPUTS
TAR_END = b"\0" * 1024


class BadField(Exception):
    """폼 필드 값의 형식이 틀렸다. 400(BAD_REQUEST)으로 알린다."""


def parse_outputs(raw: str | None) -> set[str]:
    """outputs 폼 필드를 파싱하고 조합 가능 여부를 검증한다."""
    outputs = {item.strip() for item in str(raw or "package").split(",") if item.strip()}
    unknown = outputs - KNOWN_OUTPUTS
    if unknown:
        raise ParseError(ErrorCode.UNSUPPORTED_FORMAT, f"모르는 출력 {sorted(unknown)}")
    if "package" in outputs and outputs & UNDERSTANDING_OUTPUTS:
        # 패키지는 쪽을 받는 대로 흘려보내므로 md·청크를 함께 담는 형식을 아직 정하지 않았다.
        missing = sorted(outputs & UNDERSTANDING_OUTPUTS)
        raise ParseError(ErrorCode.MISSING_COMPONENT, f"package와 {missing}을 한 응답에 담지 않는다")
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
    return ConvertForm(
        data=data,
        filename=filename,
        outputs=outputs,
        password=password,
        package_key=package_key,
        ocr_images=ocr_images,
        ocr_furniture_pictures=ocr_furniture_pictures,
        picture_layout=picture_layout,
    )


def tar_entry(name: str, content: bytes) -> bytes:
    info = tarfile.TarInfo(name)
    info.size, info.mtime, info.mode = len(content), 0, 0o644
    padding = b"\0" * ((512 - len(content) % 512) % 512)
    return info.tobuf(format=tarfile.USTAR_FORMAT) + content + padding


def no_output(canonical: Canonical) -> None:
    return None


def output_of(task: Callable[..., Any], arguments: tuple[Any, ...], canonical: Canonical, images: Any) -> Any:
    return task(canonical, *arguments)


def package_tail_and_meta(canonical: Canonical) -> tuple[list[tuple[str, bytes]], dict[str, Any]]:
    """패키지 끝 파일과 complete.json 조립용 메타를 작업자 안에서 함께 만든다."""
    meta = {
        "page_count": len(canonical.pages or ()),
        "toc": table_of_contents(canonical),
        "page_sizes": _page_sizes(canonical),
        "metadata": _known_metadata(canonical),
    }
    return tail_files(canonical), meta


def stream_pooled_package_files(
    head: bytes,
    pages: Iterator[Page],
    images: Mapping[str, tuple[bytes, str]],
    finish_tail: Callable[[], tuple[list[tuple[str, bytes]], dict[str, Any]]],
) -> Iterator[tuple[str, bytes]]:
    """정본 객체를 서버 힙에 올리지 않고 docengine.package 규칙과 바이트까지 같은 패키지 흐름을 만든다."""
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
    tail, complete_meta = finish_tail()
    for name, content in tail:
        yield recorded(name, content)
    yield "complete.json", _json({**complete_meta, "files": digests})


def outputs_body(canonical: Canonical, outputs: set[str], filename: str) -> tuple[bytes, str]:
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
        found["chunks"] = chunk(canonical, source_name=filename)
    return bytes(JSONResponse(found["chunks"] if outputs == {"chunks"} else found).body), "application/json"


def encode_tar_chunks(
    files: Iterable[tuple[str, bytes]],
    *,
    seal: Callable[[str, bytes], bytes] | None = None,
) -> Iterator[bytes]:
    """패키지 항목 목록을 받아 (선택 암호화한) USTAR 항목 바이트와 끝 블록을 차례로 낸다."""
    for name, content in files:
        yield tar_entry(name, seal(name, content) if seal else content)
    yield TAR_END


def tar_chunks(
    files: Iterable[tuple[str, bytes]],
    seal: Callable[[str, bytes], bytes] | None,
    on_failure: Callable[[ParseError], None],
) -> Iterator[bytes]:
    """첫 쪽 뒤에는 상태 코드를 바꿀 수 없으므로 실패를 끝 항목 error.json으로 알린다(REQ-SRV-023)."""
    try:
        yield from encode_tar_chunks(files, seal=seal)
    except ParseError as error:
        on_failure(error)
        report = json.dumps({"error": error.code.value, "message": error.message}, ensure_ascii=False).encode("utf-8")
        yield tar_entry("error.json", seal("error.json", report) if seal else report)
        yield TAR_END
