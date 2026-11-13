"""REQ-CMP-002: 추출 스크립트가 docparse 0.4.0 계약 시그니처대로 표본 호출을 해서 출력 구조(키 이름과 형, 줄 구조)를 남긴다.

가짜 docparse는 계약 시그니처를 갖고, 출력 곳곳에 문서 글과 경로를 심는다. 구조는 남고 심은 글은 하나도 남지 않아야 한다.
"""

import subprocess
from pathlib import Path
from typing import Any

from test_req_cmp_001_contract_names import run_check
from test_req_cmp_002_contract_signatures import (
    MACHINE_VALUES,
    SECRET_PATH,
    SECRET_TEXT,
    leaked,
    run_extract,
    write_package,
)

CONTRACT_SHAPED_DOCPARSE = {
    "docparse/__init__.py": f"""
import dataclasses
from pathlib import Path

SECRET = {SECRET_TEXT!r}
SECRET_PATH = {SECRET_PATH!r}
OUTPUT_VERSION = {{"text": "0.3.4", "view": "0.3.5"}}

@dataclasses.dataclass(frozen=True)
class Element:
    kind: str
    text: str

@dataclasses.dataclass
class Document:
    elements: list

@dataclasses.dataclass
class Chunk:
    text: str

@dataclasses.dataclass
class TableGrid:
    elements: tuple
    tables: dict

def build_document(path, role="body", *, doc_id=None, image_dir=None):
    return Document([Element("paragraph", SECRET)])

def chunk_document(document, *, ceiling=1200, text_style="markdown"):
    if text_style == "plain":
        return [Chunk(SECRET + "\\n| " + SECRET + " | 2 |\\n\\n# " + SECRET), Chunk("\\t" + SECRET)]
    return [Chunk("## " + SECRET)]

def write_okf(chunks, out_dir, *, generated_at=None):
    written = []
    for number, chunk in enumerate(chunks):
        target = Path(out_dir) / (SECRET + str(number) + ".md")
        target.write_text(
            "---\\ntype: Document Section\\ntitle: " + SECRET + "\\nsources: [" + SECRET_PATH + "]\\n---\\n" + chunk.text,
            encoding="utf-8",
        )
        written.append(target)
    return written

def read_table_grid(path):
    return TableGrid((Element("table", SECRET),), {{}})

def read_hwp_view(path, image_dir):
    layout = {{"format": 2, "pages": [{{"lines": [{{"paragraph": "0:12", "text": SECRET}}]}}], "root": SECRET_PATH}}
    return layout, read_table_grid(path)

def extractor_for(path, *, image_dir=None):
    return None
""",
    "docparse/document.py": "",
    "docparse/render.py": f"""
def render_text(blocks):
    return "\\n".join([{SECRET_TEXT!r}, "| " + {SECRET_TEXT!r} + " | x |", "", "# " + {SECRET_TEXT!r}])
""",
    "docparse/render_rea.py": f"""
REA_LAYOUT_FORMAT = 2

def build_rea_layout(source, image_dir, *, password=None):
    return {{"format": 2, "pages": [{{"lines": [{{"paragraph": "0:12", "text": {SECRET_TEXT!r}}}]}}]}}

def render_rea_page_html(layout, *, image_url=None):
    return [
        '<div class="page" data-source-paragraph="0:12">{SECRET_TEXT}</div>',
        '<section><img src="' + image_url({{"path": {SECRET_PATH!r}}}) + '"></section>',
    ]
""",
    "docparse/errors.py": f"""
class DocumentParseError(ValueError):
    code = "parse_error"

class VersionMismatchError(ValueError):
    code = {SECRET_PATH!r}
""",
    "docparse/extractors/__init__.py": "",
    "docparse/extractors/select.py": "def source_kind_of(path):\n    return 'hwp'\n",
    "docparse/eval/__init__.py": "",
    "docparse/eval/hwp_source.py": "",
}


def extract(tmp_path: Path) -> tuple[dict[str, Any], str]:
    root = write_package(tmp_path / "pkg", CONTRACT_SHAPED_DOCPARSE)
    sample = tmp_path / "secret-folder" / "sample.hwp"
    sample.parent.mkdir()
    sample.write_bytes(b"not used")
    out = tmp_path / "contract.json"
    contract = run_extract(out, "--sample", str(sample), pythonpath=root)
    return contract, out.read_text(encoding="utf-8")


def test_planted_text_never_reaches_the_output_structures(tmp_path: Path) -> None:
    _, written = extract(tmp_path)

    planted = (SECRET_TEXT, SECRET_PATH, "사내", "srv", "internal-host", str(tmp_path), *MACHINE_VALUES)
    assert leaked(written, *planted) == []


def test_contract_signature_candidates_are_called_first(tmp_path: Path) -> None:
    contract, _ = extract(tmp_path)

    calls = contract["sample"]["calls"]
    assert calls["read_hwp_view"] == {"call": "read_hwp_view(path, image_dir)", "failed_before": []}
    assert calls["render_text"] == {"call": "render_text(document.elements)", "failed_before": []}
    assert calls["build_rea_layout"] == {"call": "build_rea_layout(path, image_dir)", "failed_before": []}
    assert calls["render_rea_page_html"] == {"call": "render_rea_page_html(layout, image_url=…)", "failed_before": []}
    assert calls["write_okf"] == {"call": "write_okf(chunks, out_dir)", "failed_before": []}
    assert calls["chunk_document_plain"] == {
        "call": "chunk_document(document, text_style='plain')",
        "failed_before": [],
    }


def test_hwp_view_layout_keys_and_line_paragraph_pattern_are_kept(tmp_path: Path) -> None:
    contract, _ = extract(tmp_path)

    layout = contract["sample"]["shapes"]["read_hwp_view"]["tuple"]["one_of"][0]["dict"]
    assert layout["format"] == "int"
    assert layout["pages"]["list"]["dict"]["lines"]["list"]["dict"] == {
        "paragraph": {"str_pattern": "9:99"},
        "text": "str",
    }


def test_plain_chunk_text_leaves_only_line_marks(tmp_path: Path) -> None:
    contract, _ = extract(tmp_path)

    assert contract["sample"]["shapes"]["chunk_document_plain"] == {
        "texts": 2,
        "lines": 5,
        "blank_lines": 1,
        "line_marks": [
            {"marks": "", "count": 1},
            {"marks": "|||", "count": 1},
            {"marks": "#", "count": 1},
            {"marks": "\t", "count": 1},
        ],
    }


def test_render_text_layout_and_page_html_of_every_page_are_kept(tmp_path: Path) -> None:
    contract, _ = extract(tmp_path)
    shapes = contract["sample"]["shapes"]

    assert shapes["render_text"]["layout"]["line_marks"] == [
        {"marks": "", "count": 1},
        {"marks": "|||", "count": 1},
        {"marks": "#", "count": 1},
    ]
    assert shapes["render_rea_page_html"]["pages"] == 2
    assert shapes["render_rea_page_html"]["tags"] == ["div", "img", "section"]
    assert shapes["render_rea_page_html"]["data_source_paragraph_patterns"] == ["9:99"]


def test_okf_files_keep_count_suffix_and_front_matter_keys(tmp_path: Path) -> None:
    contract, _ = extract(tmp_path)

    assert contract["sample"]["shapes"]["write_okf_files"] == {
        "files": 1,
        "suffixes": [".md"],
        "front_matter_keys": ["sources", "title", "type"],
        # write_okf는 markdown 청크 "## …" 하나를 받고, 본문은 머리말을 닫는 줄 뒤의 줄바꿈부터다.
        "body": {"texts": 1, "lines": 2, "blank_lines": 1, "line_marks": [{"marks": "##", "count": 1}]},
    }


def test_exception_code_is_kept_only_in_the_allowed_shape(tmp_path: Path) -> None:
    contract, _ = extract(tmp_path)

    names = contract["names"]
    assert names["docparse.errors.DocumentParseError"]["code"] == {"value": "parse_error"}
    assert names["docparse.errors.VersionMismatchError"]["code"] == {"type": "str"}


def with_title(title_value: str) -> dict[str, str]:
    """Document에 title 칸을 더한 가짜 docparse. build_document가 title에 title_value(파이썬 식)를 넣는다."""
    init = CONTRACT_SHAPED_DOCPARSE["docparse/__init__.py"]
    init = init.replace(
        "class Document:\n    elements: list\n", "class Document:\n    elements: list\n    title: object\n"
    )
    init = init.replace(
        'return Document([Element("paragraph", SECRET)])',
        f'return Document([Element("paragraph", SECRET)], {title_value})',
    )
    return {**CONTRACT_SHAPED_DOCPARSE, "docparse/__init__.py": init}


def shapes_check(tmp_path: Path, reference_title: str, actual_title: str) -> subprocess.CompletedProcess[str]:
    sample = tmp_path / "sample.hwp"
    sample.write_bytes(b"not used")
    reference = tmp_path / "reference.json"
    actual = tmp_path / "actual.json"
    run_extract(
        reference, "--sample", str(sample), pythonpath=write_package(tmp_path / "a", with_title(reference_title))
    )
    run_extract(actual, "--sample", str(sample), pythonpath=write_package(tmp_path / "b", with_title(actual_title)))
    return run_check("shapes", "--reference-json", str(reference), "--actual-json", str(actual))


def test_sample_shapes_with_the_same_types_have_no_difference(tmp_path: Path) -> None:
    result = shapes_check(tmp_path, "None", "None")

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("표본 구조 차이 0, 비교하지 못한 항목 0")


def test_sample_shape_field_with_a_new_type_is_reported(tmp_path: Path) -> None:
    result = shapes_check(tmp_path, "None", "SECRET")

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[:2] == [
        "표본 구조 차이 1, 비교하지 못한 항목 0",
        "  docparse.Document.title: 기준 ['NoneType'] / 실제 ['str']",
    ]
