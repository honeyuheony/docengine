"""REQ-CMP-002: 추출 JSON의 형 이름도 허용 문자만 남고, 반환값 모양은 형식 확인에 필요한 만큼 남는다.

한글 이름 클래스(list·tuple·int·IntEnum 하위 클래스, namedtuple 필드)를 상수와 반환값에 심어 이름이 새지 않는지 본다.
"""

from pathlib import Path
from typing import Any

from test_req_cmp_002_contract_signatures import LEAKY_DOCPARSE, leaked, run_extract, write_package

OMITTED = "<생략>"

KOREAN_CLASSES = """
import collections
import enum

class 사내목록(list):
    pass

class 사내튜플(tuple):
    pass

class 사내정수(int):
    pass

class 사내실수(float):
    pass

class 사내등급(enum.IntEnum):
    HIGH = 1

Grid = collections.namedtuple("Grid", ["rows", "cells", "사내칸"])
"""

RENDER_REA = (
    KOREAN_CLASSES
    + """
REA_LAYOUT_FORMAT = {"format": 사내정수(2), "pages": 사내목록([1]), "pair": 사내튜플((1, 2))}

def build_rea_layout(document):
    return {
        "grade": 사내등급.HIGH,
        "count": 사내정수(3),
        "scale": 사내실수(1.5),
        "pages": 사내목록([1]),
        "pair": 사내튜플(("a",)),
        "grid": Grid(2, ["x"], "사내 글"),
        "source_paragraph": ["p3:12", "s1#p2", "ab-1_2.3", "x/1", "a 1"],
    }

def render_rea_page_html(layout, page):
    return '<div data-source-paragraph="p3:12"></div><div data-source-paragraph="d/1"></div>'
"""
)


def extract_shapes(tmp_path: Path) -> tuple[dict[str, Any], str]:
    root = write_package(tmp_path / "pkg", {**LEAKY_DOCPARSE, "docparse/render_rea.py": RENDER_REA})
    sample = tmp_path / "sample.hwp"
    sample.write_bytes(b"not used")
    out = tmp_path / "contract.json"
    contract = run_extract(out, "--sample", str(sample), pythonpath=root)
    return contract, out.read_text(encoding="utf-8")


def test_korean_class_names_never_reach_the_contract(tmp_path: Path) -> None:
    _, written = extract_shapes(tmp_path)

    assert leaked(written, "사내") == []


def test_constant_container_and_number_subclass_names_are_omitted(tmp_path: Path) -> None:
    contract, _ = extract_shapes(tmp_path)

    assert contract["constants"]["docparse.render_rea.REA_LAYOUT_FORMAT"] == {
        "dict": {
            "format": {"value": 2},
            "pages": {OMITTED: [{"value": 1}]},
            "pair": {OMITTED: [{"value": 1}, {"value": 2}]},
        }
    }


def test_returned_number_and_container_subclass_names_are_omitted(tmp_path: Path) -> None:
    contract, _ = extract_shapes(tmp_path)

    layout = contract["sample"]["shapes"]["build_rea_layout"]["dict"]
    assert (layout["count"], layout["scale"]) == (OMITTED, OMITTED)
    assert (layout["pages"], layout["pair"]) == ({OMITTED: "int"}, {OMITTED: "str"})


def test_returned_int_enum_keeps_its_member_name(tmp_path: Path) -> None:
    contract, _ = extract_shapes(tmp_path)

    assert contract["sample"]["shapes"]["build_rea_layout"]["dict"]["grade"] == {"enum": OMITTED, "member": "HIGH"}


def test_source_paragraph_pattern_keeps_format_separators_but_not_paths(tmp_path: Path) -> None:
    contract, _ = extract_shapes(tmp_path)

    patterns = contract["sample"]["shapes"]["build_rea_layout"]["dict"]["source_paragraph"]["list"]["one_of"]
    assert patterns == [
        {"str_pattern": "a9:99"},
        {"str_pattern": "a9#a9"},
        {"str_pattern": "aa-9_9.9"},
        {"str_pattern": OMITTED},
    ]


def test_page_html_source_paragraph_pattern_keeps_format_separators(tmp_path: Path) -> None:
    contract, _ = extract_shapes(tmp_path)

    html = contract["sample"]["shapes"]["render_rea_page_html"]
    assert html["data_source_paragraph_patterns"] == [OMITTED, "a9:99"]


def test_returned_namedtuple_records_safe_field_names_and_shapes(tmp_path: Path) -> None:
    contract, _ = extract_shapes(tmp_path)

    assert contract["sample"]["shapes"]["build_rea_layout"]["dict"]["grid"] == {
        "namedtuple": "docparse.render_rea.Grid",
        "fields": {
            "dict": {"rows": "int", "cells": {"list": "str"}},
            "<키 생략>": {"count": 1, "value": "str"},
        },
    }


#: 판마다 표준 라이브러리 비공개 모듈로 옮겨 가는 형(3.13의 pathlib._local.Path)을 3.12에서도 흉내 낸다.
MOVED_TYPES = """
import pathlib

import docparse

def moved(module, name):
    cls = type(name, (), {})
    cls.__module__ = module
    return cls

Exported = moved("pathlib._moved", "Exported")
pathlib.Exported = Exported
Unexported = moved("pathlib._moved", "Unexported")
Hidden = moved("docparse._hidden", "Hidden")
docparse.Hidden = Hidden

def render_text(document: Exported, layout: Unexported, page: Hidden) -> Exported:
    return document
"""


def moved_type_labels(tmp_path: Path) -> dict[str, Any]:
    root = write_package(tmp_path / "pkg", {**LEAKY_DOCPARSE, "docparse/render.py": MOVED_TYPES})
    contract = run_extract(tmp_path / "contract.json", pythonpath=root)
    signature = contract["names"]["docparse.render.render_text"]["signature"]
    labels = {parameter["name"]: parameter["annotation"] for parameter in signature["parameters"]}
    return labels | {"return": signature["return"]}


def test_stdlib_type_in_private_module_is_named_by_the_public_module_that_exports_it(tmp_path: Path) -> None:
    labels = moved_type_labels(tmp_path)

    assert (labels["document"], labels["return"]) == ("pathlib.Exported", "pathlib.Exported")


def test_stdlib_type_the_public_module_does_not_export_keeps_its_private_module(tmp_path: Path) -> None:
    assert moved_type_labels(tmp_path)["layout"] == "pathlib._moved.Unexported"


def test_docparse_type_in_private_module_keeps_its_private_module(tmp_path: Path) -> None:
    assert moved_type_labels(tmp_path)["page"] == "docparse._hidden.Hidden"
