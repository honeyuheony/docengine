"""REQ-MOD-083: 정본을 DoclingDocument JSON으로 내보낸다. 실제 docling-core 2.90.0이 만든 스키마로 판정한다."""

import dataclasses
import json
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from external_inputs import corpus_root
from jsonschema import Draft202012Validator

from docengine import api
from docengine.engines.hwp import convert
from docengine.model import Canonical, Element, Kind, Method, iter_all_elements

CORPUS = corpus_root()
#: DoclingDocument.model_json_schema()를 docling-core 2.90.0에서 저장한 파일.
SCHEMA = Path(__file__).parent / "fixtures" / "docling_core_2.90.0_schema.json"
TEXT = "oss/rhwp/143E433F503322BD33.hwp"
TABLES = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
EXPORTED_TEXT_KINDS = {Kind.PARAGRAPH, Kind.HEADING, Kind.CAPTION, Kind.LIST_ITEM, Kind.FORMULA, Kind.CODE_BLOCK}


@cache
def canonical_of(relative: str) -> Canonical:
    return convert((CORPUS / relative).read_bytes()).canonical


def schema_errors(exported: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    return [f"{list(e.absolute_path)}: {e.message[:200]}" for e in validator.iter_errors(exported)]


@pytest.mark.parametrize("relative", [TEXT, TABLES])
@pytest.mark.corpus
def test_req_mod_083_hwp5_export_passes_the_pinned_schema(relative: str) -> None:
    assert schema_errors(api.export_docling(canonical_of(relative))) == []


@pytest.mark.parametrize(("name", "content"), [("a.csv", b"a,b\n1,2\n"), ("a.md", "# 제목\n\n본문\n".encode())])
def test_req_mod_083_formats_without_pages_pass_the_pinned_schema(name: str, content: bytes) -> None:
    exported = api.export_docling(api.parse(content, filename=name))
    assert schema_errors(exported) == []
    assert exported["pages"] == {}


@pytest.mark.corpus
def test_req_mod_083_check_rejects_a_broken_export() -> None:
    exported = api.export_docling(canonical_of(TEXT))
    exported["texts"][0]["level"] = "수가 아니다"
    del exported["texts"][1]["text"]
    assert schema_errors(exported)


def texts_outside_tables(elements: tuple[Element, ...]) -> Iterator[str]:
    for element in elements:
        if element.kind is Kind.TABLE:
            continue
        if element.kind in EXPORTED_TEXT_KINDS and element.text:
            yield element.text
        yield from texts_outside_tables(element.children)


@pytest.mark.parametrize("relative", [TEXT, TABLES])
@pytest.mark.corpus
def test_req_mod_083_body_holds_exactly_the_texts_outside_tables(relative: str) -> None:
    document = canonical_of(relative).document
    exported = api.export_docling(canonical_of(relative))
    body = [t["text"] for t in exported["texts"] if t["content_layer"] == "body"]
    assert body
    assert sorted(body) == sorted([*texts_outside_tables(document.body), *texts_outside_tables(document.notes)])


@pytest.mark.corpus
def test_req_mod_083_tables_keep_grid_and_cell_text() -> None:
    canonical = canonical_of(TABLES)
    exported = api.export_docling(canonical)
    tables = [e for e in iter_all_elements(canonical.document) if e.kind is Kind.TABLE]
    assert len(exported["tables"]) >= 1
    first = next(t for t in tables if t.table)
    data = exported["tables"][0]["data"]
    assert (data["num_rows"], data["num_cols"]) == (first.table.rows, first.table.cols)
    assert sum(c["row_span"] * c["col_span"] for c in data["table_cells"]) == data["num_rows"] * data["num_cols"]
    assert any(c["text"] for c in data["table_cells"])


@pytest.mark.parametrize(
    ("name", "content", "cells"),
    [
        ("a.md", b"| a | b |\n| --- | --- |\n| 1 | 2 |\n", ["a", "b", "1", "2"]),
        ("a.csv", b"a,b\n1,2\n", ["a", "b", "1", "2"]),
    ],
)
def test_req_mod_083_flow_table_cells_keep_their_own_text(name: str, content: bytes, cells: list[str]) -> None:
    exported = api.export_docling(api.parse(content, filename=name))
    assert [c["text"] for c in exported["tables"][0]["data"]["table_cells"]] == cells


@pytest.mark.corpus
def test_req_mod_083_furniture_text_on_the_element_is_kept_and_hidden_children_stay_hidden() -> None:
    canonical = canonical_of(TEXT)
    header = Element("h", Kind.HEADER, "h", Method.RULE, (), text="머리글")
    inner = Element("c", Kind.PARAGRAPH, "c", Method.RULE, (), text="숨김 안쪽")
    hidden = Element("s", Kind.SHEET, "s", Method.RULE, (), hidden=True, children=(inner,))
    document = dataclasses.replace(canonical.document, furniture=(header,), body=(hidden,), notes=())
    exported = api.export_docling(dataclasses.replace(canonical, document=document))
    layers = {t["text"]: (t["content_layer"], t["label"]) for t in exported["texts"]}
    assert layers == {"머리글": ("furniture", "page_header"), "숨김 안쪽": ("invisible", "text")}
    assert schema_errors(exported) == []


@pytest.mark.corpus
def test_req_mod_083_provenance_uses_anchor_boxes_and_top_left_origin() -> None:
    canonical = canonical_of(TEXT)
    exported = api.export_docling(canonical)
    anchored = next(t for t in exported["texts"] if t["prov"])
    element = next(e for e in iter_all_elements(canonical.document) if e.text == anchored["text"] and e.anchors)
    anchor = element.anchors[0]
    first = anchored["prov"][0]
    assert first["page_no"] == anchor.page
    assert first["bbox"] == {
        "l": anchor.boxes[0][0],
        "t": anchor.boxes[0][1],
        "r": anchor.boxes[0][2],
        "b": anchor.boxes[0][3],
        "coord_origin": "TOPLEFT",
    }
    assert first["charspan"] == [0, len(anchored["text"])]
    assert set(exported["pages"]) == {str(p.page) for p in canonical.pages or ()}
