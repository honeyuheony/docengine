"""docparse 0.4.0이 설치된 환경에서 부록 B 이름의 시그니처·필드·상수를 JSON 하나로 낸다(표준 라이브러리, Python 3.10 이상).
허용한 모양(형 이름, 제한 문자만의 짧은 이름, 수와 참·거짓)만 내보내고 어떤 객체의 repr·str도 쓰지 않는다. 절차: docs/compat/README.md"""

import argparse
import dataclasses
import enum
import functools
import getpass
import importlib
import importlib.metadata
import inspect
import itertools
import json
import logging
import math
import os
import platform
import re
import socket
import sys
import tempfile
import types
import typing
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

#: tools/check_compat.py가 이 목록을 가져다 쓴다. 회사 기계에는 이 파일 하나만 옮겨도 돌게 여기에 둔다.
CONTRACT_NAMES: dict[str, tuple[str, ...]] = {
    "docparse": (
        "OUTPUT_VERSION",
        "TableGrid",
        "UnknownFormatError",
        "build_document",
        "chunk_document",
        "extractor_for",
        "read_hwp_view",
        "read_table_grid",
        "write_okf",
    ),
    "docparse.document": ("Cell", "Element", "ElementKind", "OkfDocument", "Table"),
    "docparse.outline": ("split_note_line", "release_orphan_cell_pictures", "recompute_section_paths"),
    "docparse.layout": ("CellLook", "TableLook", "cell_look_for"),
    "docparse.render": ("render_text",),
    "docparse.render_rea": ("build_rea_layout", "render_rea_page_html"),
    "docparse.errors": ("DocumentParseError", "VersionMismatchError"),
    "docparse.extractors.select": ("FormatNotInstalledError", "UnknownFormatError", "source_kind_of"),
    "docparse.eval.hwp_source": ("read_grade_signals", "read_table_shapes"),
}
CONTRACT_LOGGERS: tuple[str, ...] = ("docparse.extractors.hwp.extract",)
#: 값을 적는 상수. 부록 B 표 아래 「docparse 문서」 칸이 가리키는 두 개다.
CONSTANTS: tuple[str, ...] = ("docparse.OUTPUT_VERSION", "docparse.render_rea.REA_LAYOUT_FORMAT")
OUTPUT_FORMAT = "docparse-contract-2"
EXIT_OK = 0
EXIT_NO_NAMES = 1
EXIT_NO_SAMPLE = 2
EXIT_UNEXPECTED = 3

OMITTED = "<생략>"
OMITTED_KEY = "<키 생략>"
#: 값 그대로 내보내도 되는 문자열: 32자 이하이고 영문자·숫자·밑줄·점·줄표만 쓴다(지휘자 결정).
_SAFE_TEXT = re.compile(r"^[A-Za-z0-9_.\-]{1,32}$")
#: 형 이름과 모듈 이름: 같은 문자만 쓰되 모듈 경로가 길어 120자까지 둔다.
_SAFE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]{0,119}$")
#: 값의 모양(숫자→9, 글자→a)을 적는 키. REQ-CMP-004의 source_paragraph 형식과 rea 서식 글줄의 paragraph를 맞추는 데 쓴다.
_PATTERN_KEYS = re.compile(r"source[_-]?paragraph|^paragraph$", re.IGNORECASE)
#: 모양(글자→a, 숫자→9)에 남겨 두는 구분 부호. "a9:a9" 같은 형식을 보려는 것이라 경로 구분자는 넣지 않는다.
_SAFE_PATTERN = re.compile(r"[a9:#_.\-]{1,32}")
#: 글 모양(줄의 구조)에 남기는 표지 문자. 글자·숫자·그 밖의 문자는 모두 버린다.
_LAYOUT_MARKS = frozenset("|#*->$\t")
#: 리스트는 앞의 이 수만큼 항목의 모양을 합친다.
MAX_LIST_ITEMS = 20
MAX_DEPTH = 12


def safe_text(text: object) -> str:
    return text if isinstance(text, str) and _SAFE_TEXT.match(text) else OMITTED


def safe_name(text: object) -> str:
    return text if isinstance(text, str) and _SAFE_NAME.match(text) else OMITTED


def type_label(cls: object) -> str:
    module = getattr(cls, "__module__", "")
    qualname = getattr(cls, "__qualname__", "")
    return safe_name(qualname if module == "builtins" else f"{public_stdlib_module(cls, module, qualname)}.{qualname}")


def public_stdlib_module(cls: object, module: str, qualname: str) -> str:
    """표준 라이브러리 형은 판마다 옮겨 다니는 비공개 모듈 대신 같은 객체를 내보내는 공개 모듈로 적는다(3.13 pathlib._local)."""
    parts = module.split(".")
    if parts[0] not in sys.stdlib_module_names:
        return module
    public = list(itertools.takewhile(lambda part: not part.startswith("_"), parts))
    if not public or len(public) == len(parts):
        return module
    exported: object = sys.modules.get(".".join(public))
    for name in qualname.split("."):
        exported = getattr(exported, name, None)
    return ".".join(public) if exported is cls else module


def error_label(error: BaseException) -> str:
    return type_label(type(error))


def scalar_or_type(value: object) -> dict[str, Any]:
    """None·bool·int·유한 float와 허용 문자열만 값으로, 나머지는 형 이름만 적는다."""
    if value is None or isinstance(value, (bool, int)):
        return {"value": value}
    if isinstance(value, float) and math.isfinite(value):
        return {"value": value}
    if isinstance(value, str) and _SAFE_TEXT.match(value):
        return {"value": value}
    return {"type": type_label(type(value))}


def annotation_shape(annotation: object) -> Any:
    if annotation is inspect.Parameter.empty:
        return None
    if annotation is None or annotation is type(None):
        return "None"
    if isinstance(annotation, str):
        return safe_name(annotation)
    origin = typing.get_origin(annotation)
    if origin is not None:
        arguments = typing.get_args(annotation)
        if origin is typing.Literal:
            return {"Literal": [scalar_or_type(argument) for argument in arguments]}
        if origin is typing.Union or origin is types.UnionType:
            origin_name = "Union"
        else:
            origin_name = type_label(origin) if isinstance(origin, type) else safe_name(getattr(origin, "_name", None))
        return {"origin": origin_name, "args": [annotation_shape(argument) for argument in arguments]}
    if isinstance(annotation, type):
        return type_label(annotation)
    if annotation is Ellipsis:
        return "..."
    if isinstance(annotation, typing.TypeVar):
        return {"TypeVar": safe_name(annotation.__name__)}
    return OMITTED


def class_attribute(cls: type, name: str) -> dict[str, Any]:
    """클래스 속성 값을 허용 모양으로 적는다. 없으면 absent다."""
    if not hasattr(cls, name):
        return {"absent": True}
    try:
        return scalar_or_type(getattr(cls, name))
    except Exception as error:  # noqa: BLE001 — 속성을 읽다 난 예외도 형 이름만 적는다.
        return {"error": error_label(error)}


def resolved_signature(target: Any) -> inspect.Signature:
    try:
        return inspect.signature(target, eval_str=True)
    except Exception:  # noqa: BLE001 — 문자열 annotation을 풀지 못하면 풀지 않은 채로 다시 얻는다(여기서 난 오류는 올린다).
        return inspect.signature(target)


def signature_shape(target: Any) -> dict[str, Any]:
    try:
        signature = resolved_signature(target)
    except (TypeError, ValueError) as error:
        return {"error": error_label(error)}
    parameters = []
    for parameter in signature.parameters.values():
        has_default = parameter.default is not inspect.Parameter.empty
        parameters.append(
            {
                "name": safe_name(parameter.name),
                "kind": parameter.kind.name,
                "annotation": annotation_shape(parameter.annotation),
                "has_default": has_default,
                "default": scalar_or_type(parameter.default) if has_default else None,
            }
        )
    return {"parameters": parameters, "return": annotation_shape(signature.return_annotation)}


def resolved_hints(cls: type) -> dict[str, Any]:
    try:
        return typing.get_type_hints(cls)
    except Exception:  # noqa: BLE001 — 풀지 못하면 적힌 annotation(문자열일 수 있음)을 그대로 쓴다.
        return dict(inspect.get_annotations(cls))


def field_shapes(cls: type) -> list[dict[str, Any]]:
    hints = resolved_hints(cls)
    return [
        {
            "name": safe_name(field.name),
            "type": annotation_shape(hints.get(field.name, field.type)),
            "has_default": field.default is not dataclasses.MISSING or field.default_factory is not dataclasses.MISSING,
        }
        for field in dataclasses.fields(cls)
    ]


def public_methods(cls: type) -> dict[str, Any]:
    methods: dict[str, Any] = {}
    omitted = 0
    for name, member in vars(cls).items():
        if name.startswith("_") or not callable(member):
            continue
        if safe_name(name) == OMITTED:
            omitted += 1
            continue
        methods[name] = signature_shape(member)
    if omitted:
        methods[OMITTED_KEY] = omitted
    return methods


def describe(target: object) -> dict[str, Any]:
    """이름 하나를 허용 모양으로 적는다. tools/check_compat.py도 호환 계층을 같은 함수로 적어 비교한다."""
    if isinstance(target, type) and issubclass(target, enum.Enum):
        return {
            "kind": "enum",
            "bases": [type_label(base) for base in target.__bases__],
            "members": [{"name": safe_name(member.name), "value": scalar_or_type(member.value)} for member in target],
        }
    if isinstance(target, type) and issubclass(target, BaseException):
        return {
            "kind": "exception",
            "bases": [type_label(base) for base in target.__mro__[1:]],
            "signature": signature_shape(target),
            "code": class_attribute(target, "code"),
        }
    if isinstance(target, type):
        description: dict[str, Any] = {
            "kind": "dataclass" if dataclasses.is_dataclass(target) else "class",
            "bases": [type_label(base) for base in target.__bases__],
            "signature": signature_shape(target),
            "methods": public_methods(target),
        }
        if dataclasses.is_dataclass(target):
            description["fields"] = field_shapes(target)
            description["frozen"] = bool(getattr(getattr(target, "__dataclass_params__", None), "frozen", False))
        else:
            hints = resolved_hints(target)
            if hints:
                description["annotations"] = [
                    {"name": safe_name(name), "type": annotation_shape(hint)} for name, hint in hints.items()
                ]
        return description
    if callable(target):
        return {"kind": "function", "signature": signature_shape(target)}
    return {"kind": "constant", "type": type_label(type(target))}


@dataclasses.dataclass(frozen=True)
class Unavailable:
    """가져오지 못한 모듈이나 이름. ImportError 계열이면 missing, 그 밖의 예외면 error다."""

    kind: str
    error: str | None = None

    def record(self) -> dict[str, Any]:
        return {"kind": self.kind} if self.error is None else {"kind": self.kind, "error": self.error}


def unavailable(error: Exception) -> Unavailable:
    return Unavailable("missing" if isinstance(error, ImportError) else "error", error_label(error))


def import_module(module_name: str) -> ModuleType | Unavailable:
    try:
        return importlib.import_module(module_name)
    except Exception as error:  # noqa: BLE001 — 사내 모듈이 import 중 무엇을 내든 형 이름만 적고 다른 이름은 계속 적는다.
        return unavailable(error)


def module_attribute(module: ModuleType, name: str) -> object | Unavailable:
    try:
        return getattr(module, name)
    except AttributeError:
        return Unavailable("missing")
    except Exception as error:  # noqa: BLE001 — 모듈 __getattr__가 늦게 내는 ImportError 등도 형 이름만 적는다.
        return unavailable(error)


def describe_name(module_name: str, name: str) -> dict[str, Any]:
    module = import_module(module_name)
    if isinstance(module, Unavailable):
        return module.record()
    target = module_attribute(module, name)
    if isinstance(target, Unavailable):
        return target.record()
    try:
        description = describe(target)
        description["defined_in"] = safe_name(getattr(target, "__module__", None))
    except Exception as error:  # noqa: BLE001 — 시그니처·필드를 읽다 난 예외도 형 이름만 적는다.
        return {"kind": "error", "error": error_label(error)}
    return description


def collect_names() -> tuple[dict[str, Any], dict[str, Any]]:
    names: dict[str, Any] = {}
    module_all: dict[str, Any] = {}
    for module_name, contract in CONTRACT_NAMES.items():
        for name in contract:
            names[f"{module_name}.{name}"] = describe_name(module_name, name)
        module = import_module(module_name)
        if isinstance(module, Unavailable):
            continue
        exported = module_attribute(module, "__all__")
        if not isinstance(exported, Unavailable) and exported is not None:
            listed = sorted(name for name in exported if safe_name(name) != OMITTED)
            module_all[module_name] = {"names": listed, "omitted": len(exported) - len(listed)}
    return names, module_all


def value_shape(value: object, depth: int = 0) -> Any:
    """상수의 dict·list 안으로 들어가되 잎은 scalar_or_type으로만 적는다."""
    if depth > MAX_DEPTH:
        return OMITTED
    if isinstance(value, dict):
        kept = {key: value_shape(item, depth + 1) for key, item in value.items() if safe_text(key) != OMITTED}
        omitted = len(value) - len(kept)
        return {"dict": kept, "omitted_keys": omitted} if omitted else {"dict": kept}
    if isinstance(value, (list, tuple)):
        return {safe_name(type(value).__name__): [value_shape(item, depth + 1) for item in value[:MAX_LIST_ITEMS]]}
    return scalar_or_type(value)


def collect_constants() -> dict[str, Any]:
    constants: dict[str, Any] = {}
    for qualified in CONSTANTS:
        module_name, _, attribute = qualified.rpartition(".")
        module = import_module(module_name)
        value = module if isinstance(module, Unavailable) else module_attribute(module, attribute)
        if isinstance(value, Unavailable):
            constants[qualified] = {value.kind: value.error or "이름 없음"}
            continue
        try:
            constants[qualified] = value_shape(value)
        except Exception as error:  # noqa: BLE001 — 값 안을 돌다 난 예외도 형 이름만 적는다.
            constants[qualified] = {"error": error_label(error)}
    return constants


def collect_loggers() -> dict[str, bool]:
    found: dict[str, bool] = {}
    for logger_name in CONTRACT_LOGGERS:
        imported = not isinstance(import_module(logger_name), Unavailable)
        found[logger_name] = imported and logger_name in logging.Logger.manager.loggerDict
    return found


def value_pattern(text: str) -> str:
    pattern = re.sub(r"[^\W\d_]", "a", re.sub(r"\d", "9", text))
    return pattern if _SAFE_PATTERN.fullmatch(pattern) else OMITTED


def merge_shapes(shapes: list[Any]) -> Any:
    distinct: list[Any] = []
    for shape in shapes:
        if shape not in distinct:
            distinct.append(shape)
    return distinct[0] if len(distinct) == 1 else {"one_of": distinct}


def shape_of(value: object, key: str = "", depth: int = 0) -> Any:
    """반환값을 키 이름과 형만 남긴 구조로 바꾼다. 문자열은 형만 적고, source_paragraph 계열 키만 모양을 적는다."""
    if depth > MAX_DEPTH:
        return OMITTED
    # enum을 수보다 먼저 본다. IntEnum 구성원은 int이기도 하다.
    if isinstance(value, enum.Enum):
        return {"enum": type_label(type(value)), "member": safe_name(value.name)}
    if value is None or isinstance(value, (bool, int, float)):
        return safe_name(type(value).__name__)
    if isinstance(value, str):
        return {"str_pattern": value_pattern(value)} if _PATTERN_KEYS.search(key) else "str"
    if isinstance(value, (bytes, bytearray)):
        return "bytes"
    if isinstance(value, dict):
        kept = {k: v for k, v in value.items() if safe_text(k) != OMITTED}
        omitted = [v for k, v in value.items() if safe_text(k) == OMITTED]
        shape: dict[str, Any] = {"dict": {k: shape_of(v, k, depth + 1) for k, v in kept.items()}}
        if omitted:
            shape[OMITTED_KEY] = {
                "count": len(omitted),
                "value": merge_shapes([shape_of(v, "", depth + 1) for v in omitted[:MAX_LIST_ITEMS]]),
            }
        return shape
    if isinstance(value, tuple) and isinstance(getattr(type(value), "_fields", None), tuple):
        fields = dict(zip(type(value)._fields, value, strict=False))
        return {"namedtuple": type_label(type(value)), "fields": shape_of(fields, key, depth + 1)}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [shape_of(item, key, depth + 1) for item in list(value)[:MAX_LIST_ITEMS]]
        return {safe_name(type(value).__name__): merge_shapes(items) if items else None}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
        return {"dataclass": type_label(type(value)), "fields": shape_of(fields, key, depth + 1)}
    attributes = {k: v for k, v in getattr(value, "__dict__", {}).items() if not k.startswith("_")}
    if attributes:
        return {"object": type_label(type(value)), "attributes": shape_of(attributes, key, depth + 1)}
    return {"object": type_label(type(value))}


def html_shape(html: str) -> dict[str, Any]:
    """태그 안의 태그·속성 이름만 모으고, data-source-paragraph 값은 모양만 적는다."""
    opened = re.findall(r"<([a-zA-Z][a-zA-Z0-9-]*)((?:\"[^\"]*\"|'[^']*'|[^'\">])*)>", html)
    attributes: set[str] = set()
    for _, inside in opened:
        without_values = re.sub(r"\"[^\"]*\"|'[^']*'", '""', inside)
        attributes.update(re.findall(r"(?:^|\s)([a-zA-Z_:][a-zA-Z0-9_:.-]*)\s*=", without_values))
    source_values = re.findall(r'data-source-paragraph="([^"]*)"', html)
    return {
        "type": "str(html)",
        "tags": sorted({safe_text(tag) for tag, _ in opened}),
        "attributes": sorted({safe_text(name) for name in attributes}),
        "data_source_paragraph_patterns": sorted({value_pattern(v) for v in source_values})[:MAX_LIST_ITEMS],
    }


def pages_html_shape(pages: list[Any]) -> dict[str, Any]:
    """쪽마다의 HTML 모양을 합친다. 쪽 수와 태그·속성 이름, data-source-paragraph 값 모양만 남는다."""
    shapes = [html_shape(page) for page in pages if isinstance(page, str)]
    merged: dict[str, Any] = {"type": "list[str(html)]", "pages": len(pages), "html_pages": len(shapes)}
    for key in ("tags", "attributes", "data_source_paragraph_patterns"):
        merged[key] = sorted({value for shape in shapes for value in shape[key]})[: MAX_LIST_ITEMS * 4]
    return merged


def line_marks(line: str) -> str:
    """줄에서 표지 문자(| # * - > $ 탭)만 남긴다. 글 내용은 남지 않는다."""
    return "".join(character for character in line if character in _LAYOUT_MARKS)[:32]


def text_layout(texts: list[str]) -> dict[str, Any]:
    """글 여러 개의 줄 구조: 줄 수, 빈 줄 수, 줄마다 남긴 표지 문자열의 빈도(많은 차례)."""
    lines = [line for text in texts for line in text.split("\n")]
    marks = Counter(line_marks(line) for line in lines if line.strip())
    return {
        "texts": len(texts),
        "lines": len(lines),
        "blank_lines": sum(not line.strip() for line in lines),
        "line_marks": [{"marks": mark, "count": count} for mark, count in marks.most_common(MAX_LIST_ITEMS)],
    }


def okf_files_shape(folder: Path) -> dict[str, Any]:
    """write_okf가 쓴 파일: 수, 확장자, 머리말(--- 사이) 키 이름, 본문 줄 구조. 파일 이름과 글은 적지 않는다."""
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    keys: set[str] = set()
    bodies: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if text.startswith("---\n") and (end := text.find("\n---", 4)) != -1:
            keys.update(re.findall(r"^([A-Za-z_][A-Za-z0-9_]*):", text[4:end], re.MULTILINE))
            text = text[end + 4 :]
        bodies.append(text)
    return {
        "files": len(files),
        "suffixes": sorted({safe_text(path.suffix) for path in files}),
        "front_matter_keys": sorted({safe_text(key) for key in keys}),
        "body": text_layout(bodies),
    }


def attempt(label: str, calls: list[tuple[str, Callable[[], Any]]], record: dict[str, Any]) -> Any:
    """후보 호출을 차례로 해 보고 처음 성공한 것을 적는다. 실패는 예외 형만 적는다."""
    failures: list[dict[str, str]] = []
    for call_text, call in calls:
        try:
            value = call()
        except Exception as error:  # noqa: BLE001 — 후보 호출은 틀릴 수 있어 받고, 실패한 형을 기록에 남긴다.
            failures.append({"call": call_text, "error": error_label(error)})
            continue
        record[label] = {"call": call_text, "failed_before": failures}
        return value
    record[label] = {"call": None, "failed_before": failures}
    return None


#: --sample에서 부르는 함수가 사는 모듈. 하나라도 없으면 그 모듈의 호출만 건너뛴다.
SAMPLE_MODULES = (
    "docparse",
    "docparse.render",
    "docparse.render_rea",
    "docparse.eval.hwp_source",
    "docparse.extractors.select",
)


def import_sample_modules() -> tuple[dict[str, ModuleType], dict[str, str]]:
    modules: dict[str, ModuleType] = {}
    missing: dict[str, str] = {}
    for module_name in SAMPLE_MODULES:
        module = import_module(module_name)
        if isinstance(module, Unavailable):
            missing[module_name] = module.error or module.kind
        else:
            modules[module_name] = module
    return modules, missing


def _image_url(*args: Any, **kwargs: Any) -> str:
    return "image"


def collect_sample(sample: Path) -> dict[str, Any]:
    """반환값은 모두 shape_of·html_shape·text_layout으로만 적는다. 후보 호출은 계약 시그니처를 먼저, 옛 후보를 뒤에 둔다."""
    modules, missing_modules = import_sample_modules()
    calls: dict[str, Any] = {}
    shapes: dict[str, Any] = {}
    path = str(sample)

    def function(module_name: str, name: str) -> Callable[..., Any] | None:
        module = modules.get(module_name)
        found = Unavailable("missing") if module is None else module_attribute(module, name)
        if isinstance(found, Unavailable) or found is None:
            skipped: dict[str, Any] = {"call": None, "skipped": f"{module_name}.{name}"}
            if isinstance(found, Unavailable) and found.error is not None:
                skipped["error"] = found.error
            calls[name] = skipped
            return None
        return found  # type: ignore[return-value]

    with tempfile.TemporaryDirectory() as scratch:
        image_dir = Path(scratch) / "images"
        image_dir.mkdir()
        if (source_kind_of := function("docparse.extractors.select", "source_kind_of")) is not None:
            kind = attempt("source_kind_of", [("source_kind_of(path)", lambda: source_kind_of(path))], calls)
            shapes["source_kind_of"] = shape_of(kind)
        document = None
        if (build_document := function("docparse", "build_document")) is not None:
            document = attempt(
                "build_document",
                [
                    ("build_document(path)", lambda: build_document(path)),
                    ("build_document(Path(path))", lambda: build_document(sample)),
                    ("build_document(bytes)", lambda: build_document(sample.read_bytes())),
                ],
                calls,
            )
            shapes["build_document"] = shape_of(document)
        if document is not None:
            chunks = None
            if (chunk_document := function("docparse", "chunk_document")) is not None:
                chunks = attempt(
                    "chunk_document", [("chunk_document(document)", lambda: chunk_document(document))], calls
                )
                shapes["chunk_document"] = shape_of(chunks)
                plain = attempt(
                    "chunk_document_plain",
                    [
                        (
                            "chunk_document(document, text_style='plain')",
                            lambda: chunk_document(document, text_style="plain"),
                        )
                    ],
                    calls,
                )
                if isinstance(plain, list):
                    texts = [getattr(chunk, "text", None) for chunk in plain]
                    shapes["chunk_document_plain"] = text_layout([text for text in texts if isinstance(text, str)])
            if (write_okf := function("docparse", "write_okf")) is not None:
                okf_dir = Path(scratch) / "okf"
                okf_dir.mkdir()
                okf_path = okf_dir / "document.okf.json"
                written = attempt(
                    "write_okf",
                    [
                        ("write_okf(chunks, out_dir)", lambda: write_okf(chunks, okf_dir)),
                        ("write_okf(document, path)", lambda: write_okf(document, okf_path)),
                        ("write_okf(document, str(path))", lambda: write_okf(document, str(okf_path))),
                    ],
                    calls,
                )
                shapes["write_okf_return"] = shape_of(written)
                shapes["write_okf_files"] = okf_files_shape(okf_dir)
            if (render_text := function("docparse.render", "render_text")) is not None:
                text = attempt(
                    "render_text",
                    [
                        ("render_text(document.elements)", lambda: render_text(document.elements)),
                        ("render_text(document)", lambda: render_text(document)),
                    ],
                    calls,
                )
                shapes["render_text"] = {
                    "shape": shape_of(text),
                    "length": len(text) if isinstance(text, str) else None,
                    "layout": text_layout([text]) if isinstance(text, str) else None,
                }
            if (read_table_grid := function("docparse", "read_table_grid")) is not None:
                grids = attempt(
                    "read_table_grid",
                    [
                        ("read_table_grid(path)", lambda: read_table_grid(path)),
                        ("read_table_grid(document)", lambda: read_table_grid(document)),
                    ],
                    calls,
                )
                shapes["read_table_grid"] = shape_of(grids)
        if (build_rea_layout := function("docparse.render_rea", "build_rea_layout")) is not None:
            layout = attempt(
                "build_rea_layout",
                [
                    ("build_rea_layout(path, image_dir)", lambda: build_rea_layout(path, image_dir)),
                    ("build_rea_layout(document)", lambda: build_rea_layout(document)),
                    ("build_rea_layout(path)", lambda: build_rea_layout(path)),
                ],
                calls,
            )
            shapes["build_rea_layout"] = shape_of(layout)
            render_page = function("docparse.render_rea", "render_rea_page_html")
            if layout is not None and render_page is not None:
                html = attempt(
                    "render_rea_page_html",
                    [
                        (
                            "render_rea_page_html(layout, image_url=…)",
                            lambda: render_page(layout, image_url=_image_url),
                        ),
                        ("render_rea_page_html(layout, 0)", lambda: render_page(layout, 0)),
                        ("render_rea_page_html(layout, 1)", lambda: render_page(layout, 1)),
                    ],
                    calls,
                )
                if isinstance(html, list):
                    shapes["render_rea_page_html"] = pages_html_shape(html)
                else:
                    shapes["render_rea_page_html"] = html_shape(html) if isinstance(html, str) else shape_of(html)
        if (read_hwp_view := function("docparse", "read_hwp_view")) is not None:
            view = attempt(
                "read_hwp_view",
                [
                    ("read_hwp_view(path, image_dir)", lambda: read_hwp_view(path, image_dir)),
                    ("read_hwp_view(path)", lambda: read_hwp_view(path)),
                ],
                calls,
            )
            shapes["read_hwp_view"] = shape_of(view)
        if (extractor_for := function("docparse", "extractor_for")) is not None:
            extractor = attempt("extractor_for", [("extractor_for(path)", lambda: extractor_for(path))], calls)
            shapes["extractor_for"] = {"shape": shape_of(extractor)}
            if extractor is not None:
                shapes["extractor_for"]["methods"] = public_methods(type(extractor))
        for name in ("read_grade_signals", "read_table_shapes"):
            if (evaluate := function("docparse.eval.hwp_source", name)) is not None:
                shapes[name] = shape_of(attempt(name, [(f"{name}(path)", functools.partial(evaluate, path))], calls))
    return {"missing_modules": missing_modules, "calls": calls, "shapes": shapes}


def machine_identifiers() -> list[str]:
    """마지막 방어선이 찾는 값: 홈 폴더, 사용자 이름, 호스트 이름과 그 첫 마디."""
    lookups: tuple[Callable[[], str], ...] = (
        lambda: os.path.expanduser("~"),
        getpass.getuser,
        socket.gethostname,
        socket.getfqdn,
    )
    found: set[str] = set()
    for lookup in lookups:
        try:
            value = lookup()
        except Exception:  # noqa: BLE001, S112 — 얻지 못한 값은 찾지 않는다. 경로 구분자 검사는 그대로 남는다.
            continue
        if value:
            found.update({value, value.split(".")[0]})
    return sorted(found)


def redact_machine_values(contract: Any, identifiers: list[str]) -> tuple[Any, int]:
    """경로 구분자나 기계 고유 값이 든 문자열(키 포함)을 <생략>으로 바꾸고 바꾼 수를 돌려준다."""
    replaced = 0
    # 3자 미만은 다른 이름에 흔히 섞여 있어 통째로 같을 때만 본다.
    lowered = [identifier.lower() for identifier in identifiers]

    def risky(text: str) -> bool:
        if "/" in text or "\\" in text:
            return True
        lower = text.lower()
        return any(lower == item or (len(item) >= 3 and item in lower) for item in lowered)

    def walk(node: Any) -> Any:
        nonlocal replaced
        if isinstance(node, str):
            if risky(node):
                replaced += 1
                return OMITTED
            return node
        if isinstance(node, list):
            return [walk(item) for item in node]
        if isinstance(node, dict):
            cleaned: dict[str, Any] = {}
            for key, item in node.items():
                if risky(key):
                    replaced += 1
                    key = f"{OMITTED_KEY} {replaced}"
                cleaned[key] = walk(item)
            return cleaned
        return node

    return walk(contract), replaced


def extract(sample: Path | None) -> dict[str, Any]:
    names, module_all = collect_names()
    try:
        version: str | None = safe_text(importlib.metadata.version("docparse"))
    except importlib.metadata.PackageNotFoundError:
        version = None
    contract: dict[str, Any] = {
        "format": OUTPUT_FORMAT,
        "docparse_version": version,
        "python": platform.python_version(),
        "names": names,
        "constants": collect_constants(),
        "loggers": collect_loggers(),
        "module_all": module_all,
    }
    if sample is not None:
        try:
            contract["sample"] = collect_sample(sample)
        except Exception as error:  # noqa: BLE001 — 표본 호출 결과를 적다 난 예외 때문에 이름 계약까지 잃지 않게 형 이름만 남긴다.
            contract["sample"] = {"error": error_label(error)}
    return contract


def write_contract(out: Path, sample: Path | None) -> int:
    contract, replaced = redact_machine_values(extract(sample), machine_identifiers())
    out.write_text(json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if replaced:
        print(f"경로·사용자 이름·호스트 이름이 든 값 {replaced}개를 <생략>으로 바꿨습니다.", file=sys.stderr)
    labels = {"missing": "없음", "error": "오류"}
    unusable = {name: d for name, d in contract["names"].items() if d["kind"] in labels}
    errors = sum(d["kind"] == "error" for d in unusable.values())
    print(f"이름 {len(contract['names'])}개, 없음 {len(unusable) - errors}개, 오류 {errors}개")
    for name, description in unusable.items():
        error = f" ({description['error']})" if "error" in description else ""
        print(f"  {labels[description['kind']]}: {name}{error}")
    if len(unusable) == len(contract["names"]):
        print(
            "이름을 하나도 읽지 못했습니다. docparse 0.4.0이 설치된 파이썬으로 실행했는지 확인하십시오.",
            file=sys.stderr,
        )
        return EXIT_NO_NAMES
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="쓸 JSON 파일 경로")
    parser.add_argument("--sample", type=Path, help="출력 구조를 함께 적을 hwp 표본 경로(선택)")
    args = parser.parse_args(argv)
    if args.sample is not None and not args.sample.is_file():
        print("--sample로 준 표본 파일이 없습니다.", file=sys.stderr)
        return EXIT_NO_SAMPLE
    try:
        return write_contract(args.out, args.sample)
    except Exception as error:  # noqa: BLE001 — traceback에는 사내 경로가 찍히므로 형 이름만 알린다.
        print(
            f"추출이 예상하지 못한 오류 {error_label(error)}로 끝났습니다. 화면 출력은 옮기지 말고 이 형 이름만 적어 오십시오.",
            file=sys.stderr,
        )
        return EXIT_UNEXPECTED


if __name__ == "__main__":
    sys.exit(main())
