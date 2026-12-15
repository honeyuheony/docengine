"""REQ-MOD-002: 쪽 보기·뷰 패키지·md·청크는 정본만 받고, 연결 조회는 정본·패키지만 받는다(구문 트리 검사)."""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[2] / "src" / "docengine"
MODULES = [
    *sorted((SOURCE / "view").glob("*.py")),
    SOURCE / "understand" / "markdown.py",
    SOURCE / "understand" / "chunks.py",
    SOURCE / "package" / "__init__.py",
    SOURCE / "link" / "__init__.py",
]
#: 정본 자료형과 그 안의 값, 옵션에 쓰는 기본형, 그림 바이트 표.
ALLOWED = {
    "Canonical", "Page", "PageSignals", "GlyphRun", "DrawItem", "Hatch", "Box", "FormatCode", "ImageHref", "Rasterize",
    "Element", "Options", "TableStyle", "TableFormat", "DescribePicture",
    "int", "float", "bool", "None", "Iterable", "Sequence", "Mapping", "Callable", "tuple", "list",
}  # fmt: skip
#: 글·바이트를 받아도 되는 인자. 다른 출력이 아니라 이 값이 무엇인지 적는다.
RAW_INPUTS = {
    ("page_html", "images"): "정본 그림 ref가 가리키는 그림 바이트",
    ("page_html", "text_layer"): "text_layer(정본, 쪽)가 만든 조각을 끼워 넣기만 한다",
    ("draw_items", "images"): "정본 그림 바이트",
    ("page_svg", "images"): "정본 그림 바이트",
    ("css_font_name", "name"): "GlyphRun의 글꼴 이름",
    ("page_view_from_json", "text"): "정본 JSON 글",
    ("sheet_html", "name"): "시트 이름",
    ("flow_html", "images"): "정본 그림 바이트",
    ("escape_inline", "text"): "정본 요소 글",
    ("to_markdown", "forms"): "옵션 이름",
    ("chunk", "source_name"): "호출자가 준 파일 이름",
    ("stream_head", "source_sha256"): "원본 해시",
    ("stream_head", "parse_signature"): "head.json에 싣는 파싱 서명(REQ-VER-010)",
    ("stream_head", "view_signature"): "head.json에 싣는 뷰 서명(REQ-VER-010)",
    ("stream_head", "package_encoding"): "head.json에 싣는 패키지 인코딩 방식(C2-3)",
    ("stream_files", "head"): "stream_head가 만든 머리 파일",
    ("stream_files", "images"): "정본 그림 바이트",
    ("stream_files", "tail"): "정본으로 끝 파일을 만드는 함수(서버는 메모리 상한을 건 자식에서 돌린다)",
    ("tail_files", "images"): "정본 그림 바이트",
    ("build_package", "images"): "정본 그림 바이트",
    ("build_package", "parse_signature"): "head.json에 싣는 파싱 서명(REQ-VER-010)",
    ("build_package", "view_signature"): "head.json에 싣는 뷰 서명(REQ-VER-010)",
    ("build_package", "package_encoding"): "head.json에 싣는 패키지 인코딩 방식(C2-3)",
    ("is_gzip_entry", "name"): "패키지 안 파일 경로",
    ("is_gzip_entry", "package_encoding"): "패키지 인코딩 방식(identity·gzip)",
    ("write_tar", "files"): "패키지 자체",
    ("write_tar", "stream"): "내보낼 곳",
    ("read_package", "data"): "패키지 자체",
    ("read_package", "key"): "암호 키",
    ("verify_package", "files"): "패키지 자체",
    ("file_sealer", "key"): "암호 키",
    ("encrypt_package", "files"): "패키지 자체",
    ("encrypt_package", "key"): "암호 키",
    ("decrypt_package", "files"): "패키지 자체",
    ("decrypt_package", "key"): "암호 키",
    ("search_package", "files"): "패키지 자체",
    ("search_package", "phrase"): "찾을 구절",
    ("locate", "element_id"): "요소 id",
    ("find_text", "phrase"): "찾을 구절",
    ("locate_cell", "table_id"): "요소 id",
}
#: 다른 출력(HTML·SVG·md)을 다시 읽을 때 쓰는 파서.
OUTPUT_PARSERS = re.compile(r"^(html\.parser|xml\.etree|xml\.dom|xml\.sax$|lxml|bs4|markdown|mistune)")


def violations(source: str) -> Iterator[str]:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
            yield from (f"import {name}" for name in names if OUTPUT_PARSERS.match(name))
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
            if argument.annotation is None:
                yield f"{node.name}({argument.arg}): 형 표기가 없다"
                continue
            types = {n.id for n in ast.walk(argument.annotation) if isinstance(n, ast.Name)}
            types |= {str(n.value) for n in ast.walk(argument.annotation) if isinstance(n, ast.Constant)}
            if types - ALLOWED and (node.name, argument.arg) not in RAW_INPUTS:
                yield f"{node.name}({argument.arg}): {ast.unparse(argument.annotation)}"


def public_functions(path: Path) -> dict[str, ast.FunctionDef]:
    body = ast.parse(path.read_text(encoding="utf-8")).body
    return {n.name: n for n in body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}


def first_argument_type(function: ast.FunctionDef) -> str:
    annotation = function.args.args[0].annotation
    assert annotation is not None
    return ast.unparse(annotation)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_req_mod_002_public_function_inputs_are_canonical_types(path: Path) -> None:
    assert list(violations(path.read_text(encoding="utf-8"))) == []


def test_req_mod_002_check_catches_another_output_as_input() -> None:
    source = "import html.parser\ndef page_from_markdown(markdown: str, page: int) -> str: ..."
    assert list(violations(source)) == ["import html.parser", "page_from_markdown(markdown): str"]


def test_req_mod_002_raw_input_exceptions_all_exist() -> None:
    functions = {name: f for path in MODULES for name, f in public_functions(path).items()}
    stale = [
        pair
        for pair in RAW_INPUTS
        if pair[0] not in functions
        or pair[1] not in {a.arg for a in (*functions[pair[0]].args.args, *functions[pair[0]].args.kwonlyargs)}
    ]
    assert stale == []


@pytest.mark.parametrize("name", ["to_markdown", "chunk", "export_docling", "render_page", "build_package", "locate"])
def test_req_mod_002_api_outputs_take_canonical(name: str) -> None:
    assert first_argument_type(public_functions(SOURCE / "api.py")[name]) == "Canonical"


@pytest.mark.parametrize("name", ["locate", "hit_test", "find_text", "locate_cell"])
def test_req_mod_002_link_queries_take_canonical(name: str) -> None:
    assert first_argument_type(public_functions(SOURCE / "link" / "__init__.py")[name]) == "Canonical"
