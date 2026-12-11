"""정본 JSON 직렬화. 키를 정렬하고 기본값과 같은 필드는 빼서, 같은 정본은 항상 같은 바이트가 된다."""

from __future__ import annotations

import dataclasses
import json
import types
from enum import Enum
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

from docengine.model.types import (
    DRAW_TYPE_NAMES,
    Canonical,
    DocumentPart,
    Page,
    PagePart,
)

_DRAW_CLASSES_BY_NAME = {name: cls for cls, name in DRAW_TYPE_NAMES.items()}
_HINTS: dict[type[Any], dict[str, Any]] = {}

Serializable = Canonical | DocumentPart | PagePart


class CanonicalDecodeError(ValueError):
    """정본 JSON의 모양이 자료형과 맞지 않는다."""


def _hints(cls: type[Any]) -> dict[str, Any]:
    if cls not in _HINTS:
        _HINTS[cls] = get_type_hints(cls)
    return _HINTS[cls]


def _is_union(tp: Any) -> bool:
    return get_origin(tp) in (Union, types.UnionType)


def _encode(tp: Any, value: Any) -> Any:
    if value is None:
        return None
    if _is_union(tp):
        options = [a for a in get_args(tp) if a is not type(None)]
        if dataclasses.is_dataclass(value):
            return _encode_dataclass(value)
        if len(options) == 1:
            return _encode(options[0], value)
        return value
    if get_origin(tp) is tuple:
        args = get_args(tp)
        if len(args) == 2 and args[1] is Ellipsis:
            return [_encode(args[0], item) for item in value]
        return [_encode(arg, item) for arg, item in zip(args, value, strict=True)]
    if isinstance(tp, type) and issubclass(tp, Enum):
        return tp(value).value
    if tp is float:
        return float(value)
    if dataclasses.is_dataclass(value):
        return _encode_dataclass(value)
    return value


def _encode_dataclass(obj: Any) -> dict[str, Any]:
    hints = _hints(type(obj))
    encoded: dict[str, Any] = {}
    draw_type = DRAW_TYPE_NAMES.get(type(obj))
    if draw_type is not None:
        encoded["type"] = draw_type
    for field in dataclasses.fields(obj):
        value = getattr(obj, field.name)
        if field.default is not dataclasses.MISSING and value == field.default:
            continue
        encoded[field.name] = _encode(hints[field.name], value)
    return encoded


def _decode(tp: Any, value: Any, where: str) -> Any:
    if _is_union(tp):
        options = [a for a in get_args(tp) if a is not type(None)]
        if value is None:
            if len(options) < len(get_args(tp)):
                return None
            raise CanonicalDecodeError(f"{where}: null을 받을 수 없다")
        if set(options) <= set(DRAW_TYPE_NAMES):
            return _decode_draw_item(value, where)
        if len(options) == 1:
            return _decode(options[0], value, where)
        if not isinstance(value, (str, int, float, bool)):
            raise CanonicalDecodeError(f"{where}: 글·수·참거짓 가운데 하나여야 한다")
        return value
    if get_origin(tp) is tuple:
        if not isinstance(value, list):
            raise CanonicalDecodeError(f"{where}: 배열이어야 한다")
        args = get_args(tp)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_decode(args[0], item, f"{where}[{i}]") for i, item in enumerate(value))
        if len(value) != len(args):
            raise CanonicalDecodeError(f"{where}: 원소 {len(args)}개여야 한다")
        return tuple(_decode(arg, item, f"{where}[{i}]") for i, (arg, item) in enumerate(zip(args, value, strict=True)))
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return _decode_dataclass(tp, value, where)
    if isinstance(tp, type) and issubclass(tp, Enum):
        return tp(value)
    if tp is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise CanonicalDecodeError(f"{where}: 수여야 한다")
        return float(value)
    if tp is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise CanonicalDecodeError(f"{where}: 정수여야 한다")
        return value
    if not isinstance(value, tp):
        raise CanonicalDecodeError(f"{where}: {tp.__name__}여야 한다")
    return value


def _decode_draw_item(value: Any, where: str) -> Any:
    if not isinstance(value, dict):
        raise CanonicalDecodeError(f"{where}: 객체여야 한다")
    body = dict(value)
    type_name = body.pop("type", None)
    cls = _DRAW_CLASSES_BY_NAME.get(type_name) if isinstance(type_name, str) else None
    if cls is None:
        raise CanonicalDecodeError(f"{where}: 알 수 없는 그릴 대상 종류 {type_name}")
    return _decode_dataclass(cls, body, where)


def _decode_dataclass(cls: type[Any], value: Any, where: str) -> Any:
    if not isinstance(value, dict):
        raise CanonicalDecodeError(f"{where}: 객체여야 한다")
    hints = _hints(cls)
    fields = {f.name: f for f in dataclasses.fields(cls)}
    unknown = sorted(set(value) - set(fields))
    if unknown:
        raise CanonicalDecodeError(f"{where}: 모르는 키 {', '.join(unknown)}")
    kwargs: dict[str, Any] = {}
    for name, field in fields.items():
        if name in value:
            kwargs[name] = _decode(hints[name], value[name], f"{where}.{name}")
        elif field.default is dataclasses.MISSING:
            raise CanonicalDecodeError(f"{where}: 필수 키 {name}가 없다")
    return cls(**kwargs)


def to_dict(obj: Serializable) -> dict[str, Any]:
    return _encode_dataclass(obj)


def to_json(obj: Serializable, *, indent: int | None = None) -> str:
    separators = (",", ":") if indent is None else (",", ": ")
    return json.dumps(
        to_dict(obj), ensure_ascii=False, sort_keys=True, separators=separators, indent=indent, allow_nan=False
    )


def from_json(text: str) -> Canonical:
    decoded: Canonical = _decode_dataclass(Canonical, json.loads(text), "$")
    return decoded


def document_part_from_json(text: str) -> DocumentPart:
    decoded: DocumentPart = _decode_dataclass(DocumentPart, json.loads(text), "$")
    return decoded


def page_part_from_json(text: str) -> PagePart:
    decoded: PagePart = _decode_dataclass(PagePart, json.loads(text), "$")
    return decoded


def page_from_json(text: str, number: int) -> Page | None:
    """정본 JSON 글에서 number쪽만 복원한다. 쪽이 없으면 None을 돌려준다.

    쪽 하나를 그리려고 문서 전체를 자료형으로 복원하면 복원이 요청 시간의 대부분을 차지한다.
    맨 위 모양과 pages 배열만 확인하고, 다른 쪽과 문서 모델은 검사하지 않는다.
    """
    root = json.loads(text)
    if not isinstance(root, dict):
        raise CanonicalDecodeError("$: 객체여야 한다")
    pages = root.get("pages")
    if pages is None:
        return None
    if not isinstance(pages, list):
        raise CanonicalDecodeError("$.pages: 배열이어야 한다")
    for index, raw in enumerate(pages):
        if isinstance(raw, dict) and raw.get("page") == number:
            decoded: Page = _decode_dataclass(Page, raw, f"$.pages[{index}]")
            return decoded
    return None


def split(canonical: Canonical) -> tuple[DocumentPart, PagePart]:
    document_part = DocumentPart(
        schema_version=canonical.schema_version,
        result_version=canonical.result_version,
        metadata=canonical.metadata,
        document=canonical.document,
        warnings=canonical.warnings,
        engine_log=canonical.engine_log,
        id_stability=canonical.id_stability,
        fonts=canonical.fonts,
        figures=canonical.figures,
    )
    page_part = PagePart(
        schema_version=canonical.schema_version,
        result_version=canonical.result_version,
        breakage=canonical.breakage,
        pages=canonical.pages,
        grids=canonical.grids,
    )
    return document_part, page_part


def merge(document_part: DocumentPart, page_part: PagePart) -> Canonical:
    if document_part.schema_version != page_part.schema_version:
        raise ValueError(
            f"schema_version이 다르다: 문서 모델 {document_part.schema_version}, 쪽 모델 {page_part.schema_version}"
        )
    if document_part.result_version != page_part.result_version:
        raise ValueError(
            f"result_version이 다르다: 문서 모델 {document_part.result_version}, 쪽 모델 {page_part.result_version}. "
            "같은 변환에서 나온 두 파일인지 확인한다"
        )
    return Canonical(
        schema_version=document_part.schema_version,
        result_version=document_part.result_version,
        metadata=document_part.metadata,
        document=document_part.document,
        warnings=document_part.warnings,
        engine_log=document_part.engine_log,
        id_stability=document_part.id_stability,
        fonts=document_part.fonts,
        figures=document_part.figures,
        breakage=page_part.breakage,
        pages=page_part.pages,
        grids=page_part.grids,
    )


def split_json(canonical: Canonical) -> tuple[str, str]:
    document_part, page_part = split(canonical)
    return to_json(document_part), to_json(page_part)


def merge_json(document_text: str, page_text: str) -> Canonical:
    return merge(document_part_from_json(document_text), page_part_from_json(page_text))


def save(canonical: Canonical, path: Path) -> None:
    path.write_text(to_json(canonical), encoding="utf-8")


def load(path: Path) -> Canonical:
    return from_json(path.read_text(encoding="utf-8"))


def save_split(canonical: Canonical, document_path: Path, page_path: Path) -> None:
    document_text, page_text = split_json(canonical)
    document_path.write_text(document_text, encoding="utf-8")
    page_path.write_text(page_text, encoding="utf-8")


def load_split(document_path: Path, page_path: Path) -> Canonical:
    return merge_json(document_path.read_text(encoding="utf-8"), page_path.read_text(encoding="utf-8"))
