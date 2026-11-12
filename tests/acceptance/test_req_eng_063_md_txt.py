"""REQ-ENG-063: md는 CommonMark와 GFM 표로, txt는 공백뿐인 줄을 문단 경계로 읽는다. 표본은 시험 안에 둔다."""

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

from docengine import api, engines
from docengine.errors import ErrorCode, ParseError
from docengine.model import Element, FormatCode, IdStability, Kind, Method, address
from docengine.model.serialize import from_json, to_dict
from docengine.model.traverse import invariant_problems, iter_all_elements

REPO = Path(__file__).resolve().parents[2]
CANONICAL_SCHEMA_PATH = REPO / "docs" / "spec" / "canonical.schema.json"

_SAMPLE = """# 제목 *강조*

첫 문단 `코드`
이어진 줄

- 항목 [링크](https://example.com/a)
  - 안쪽 **굵게**

> 인용

| 머리 | 둘 |
|---|---|
| 칸 |

![대체 글](https://example.com/never-fetched.png)

---

<div>원문</div>

```py
print(1)
```
"""


def _by_kind(body: tuple[Element, ...], kind: Kind) -> list[Element]:
    found: list[Element] = []
    for element in body:
        if element.kind is kind:
            found.append(element)
        found.extend(_by_kind(element.children, kind))
    return found


def test_req_eng_063_md_blocks_and_fields() -> None:
    data = _SAMPLE.encode("utf-8")
    canonical = api.parse(data, filename="sample.md")
    body = canonical.document.body

    assert [element.source_address for element in body] == [
        "L1-L1", "L3-L4", "L6-L8", "L9-L9", "L11-L13", "L15-L15", "L19-L19", "L21-L23",
    ]  # fmt: skip
    assert [element.kind for element in body] == [
        Kind.HEADING, Kind.PARAGRAPH, Kind.LIST, Kind.QUOTE, Kind.TABLE, Kind.PARAGRAPH, Kind.EMBEDDED_OBJECT,
        Kind.CODE_BLOCK,
    ]  # fmt: skip
    assert canonical.pages == () and canonical.grids is None and canonical.breakage == ()
    assert canonical.metadata.format is FormatCode.MD
    assert canonical.metadata.sha256 == hashlib.sha256(data).hexdigest()
    assert canonical.id_stability is IdStability.SOURCE
    assert canonical.engine_log.engines[0].name == "docengine-md" and canonical.engine_log.timings == ()
    assert invariant_problems(canonical) == []
    for element in iter_all_elements(canonical.document):
        assert element.id == element.source_address
        assert element.method is Method.SOURCE_STRUCTURE
        if element.text:
            assert element.flow_anchor is not None
            assert element.flow_anchor.block_id == element.id
            assert (element.flow_anchor.start, element.flow_anchor.end) == (0, len(element.text))


def test_req_eng_063_md_inline_text_keeps_line_breaks_and_marks_runs() -> None:
    body = api.parse(_SAMPLE.encode("utf-8"), filename="sample.md").document.body
    heading, paragraph, *_ = body
    assert heading.heading is not None and heading.heading.level == 1
    assert heading.text == "제목 강조"
    assert [(run.start, run.end, run.italic) for run in heading.runs] == [(3, 5, True)]
    assert paragraph.text == "첫 문단 코드\n이어진 줄"
    assert [paragraph.text[run.start : run.end] for run in paragraph.runs if run.font_name == "monospace"] == ["코드"]
    assert body[5].text == "대체 글"


def test_req_eng_063_md_nested_blocks_have_unique_structural_addresses() -> None:
    body = api.parse(_SAMPLE.encode("utf-8"), filename="sample.md").document.body
    items = _by_kind(body, Kind.LIST_ITEM)
    assert [item.source_address for item in items] == ["L6-L8/0", "L7-L8/0/1/0"]
    assert [item.list_item.depth for item in items if item.list_item is not None] == [0, 1]
    links = _by_kind(body, Kind.LINK)
    assert [(link.text, link.href) for link in links] == [("링크", "https://example.com/a")]
    assert links[0].source_address == "L6-L6/0/0/l0"


def test_req_eng_063_md_table_fills_short_rows() -> None:
    body = api.parse(_SAMPLE.encode("utf-8"), filename="sample.md").document.body
    table = _by_kind(body, Kind.TABLE)[0]
    assert table.table is not None and (table.table.rows, table.table.cols) == (2, 2)
    assert [child.source_address for child in table.children] == [
        "L11-L13/r0c0", "L11-L13/r0c1", "L11-L13/r1c0", "L11-L13/r1c1",
    ]  # fmt: skip
    assert [child.text for child in table.children] == ["머리", "둘", "칸", ""]
    assert [child.cell.header for child in table.children if child.cell is not None] == [True, True, False, False]


def test_req_eng_063_ordered_list_marker() -> None:
    body = api.parse(b"3. a\n4. b\n", filename="n.md").document.body
    items = _by_kind(body, Kind.LIST_ITEM)
    assert [item.list_item.marker for item in items if item.list_item is not None] == ["3.", "4."]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("가\n나\n \t\n다\n".encode(), [("L1-L2", "가\n나"), ("L4-L4", "다")]),
        ("가\r\n나\r\n\r\n다".encode(), [("L1-L2", "가\n나"), ("L4-L4", "다")]),
        ("가\n\n나\n".encode("utf-16"), [("L1-L1", "가"), ("L3-L3", "나")]),
        ("한글\n\n문단\n".encode("cp949"), [("L1-L1", "한글"), ("L3-L3", "문단")]),
        (b"\n \n", []),
    ],
)
def test_req_eng_063_txt_paragraphs(data: bytes, expected: list[tuple[str, str]]) -> None:
    canonical = api.parse(data, filename="note.txt")
    assert [(element.source_address, element.text) for element in canonical.document.body] == expected
    assert all(element.kind is Kind.PARAGRAPH for element in canonical.document.body)
    assert canonical.pages == ()
    assert canonical.engine_log.engines[0].name == "docengine-txt"


@pytest.mark.parametrize(("data", "name"), [(_SAMPLE.encode("utf-8"), "a.md"), ("가\n\n나\n".encode(), "a.txt")])
def test_req_eng_063_passes_schema_round_trip_and_repeats_identically(data: bytes, name: str) -> None:
    canonical = api.parse(data, filename=name)
    schema = json.loads(CANONICAL_SCHEMA_PATH.read_text(encoding="utf-8"))
    assert list(jsonschema.Draft202012Validator(schema).iter_errors(to_dict(canonical))) == []
    assert from_json(api.to_json(canonical)) == canonical
    assert api.to_json(api.parse(data, filename=name)) == api.to_json(canonical)


def test_req_eng_063_worker_keeps_empty_pages_apart_from_none() -> None:
    assert api.parse(b"a\n", filename="a.txt").pages == ()
    assert api.parse(b"a,b\n1,2\n", filename="a.csv").pages is None


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (b">" * 100_000 + b" x\n", "quote.md"),
        (b"- " * 10_000 + b"x\n", "list.md"),
        (b"![" * 20_000 + b"x" + b"](u)" * 20_000 + b"\n", "image.md"),
        (b"[" * 50_000 + b"\n", "link.md"),
    ],
)
def test_req_eng_063_deep_nesting_ends_in_canonical_or_limit(data: bytes, name: str) -> None:
    try:
        canonical = api.parse(data, filename=name)
    except ParseError as error:
        assert error.code is ErrorCode.LIMIT_EXCEEDED
    else:
        assert from_json(api.to_json(canonical)) == canonical


def test_req_eng_063_nesting_at_the_limit_keeps_the_innermost_text() -> None:
    canonical = api.parse(b"- " * 30 + b"x\n", filename="deep.md")
    assert "x" in [element.text for element in iter_all_elements(canonical.document)]
    assert from_json(api.to_json(canonical)) == canonical


def test_req_eng_063_nesting_beyond_the_limit_is_refused_not_dropped() -> None:
    with pytest.raises(ParseError) as caught:
        api.parse(b"- " * 40 + b"x\n", filename="deep.md")
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_063_md_extra_absent_when_module_cannot_be_found(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert engines._md_extra_installed() is False


_WITHOUT_MARKDOWN_IT = """
import sys
sys.modules["markdown_it"] = None
from docengine import api
from docengine.errors import ErrorCode, ParseError
if __name__ == "__main__":
    assert [e.text for e in api.parse(b"a\\n", filename="a.txt").document.body] == ["a"]
    assert api.parse(b"a,b\\n1,2\\n", filename="a.csv").grids is not None
    try:
        api.parse(b"# a\\n", filename="a.md")
    except ParseError as error:
        assert error.code is ErrorCode.MISSING_COMPONENT, error.code
    else:
        raise AssertionError("md가 MISSING_COMPONENT로 끝나지 않았다")
"""


def test_req_eng_063_without_markdown_it_only_md_is_missing() -> None:
    done = subprocess.run([sys.executable, "-c", _WITHOUT_MARKDOWN_IT], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


def test_req_eng_063_line_block_address() -> None:
    assert address.line_block(12, 15) == "L12-L15"
    assert address.line_block(3, 3, ("0", "r0c1")) == "L3-L3/0/r0c1"
    with pytest.raises(ValueError, match="줄 범위"):
        address.line_block(0, 1)
