"""REQ-NFR-010·033·035·040~045·060·061·063, REQ-QA-043: 네트워크 차단, 판 범위, 라이선스, 의존 방향, 정적 검사, 입력 강건성."""

import ast
import importlib.metadata
import io
import re
import socket
import subprocess
import sys
import tomllib
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from docengine import api
from docengine.engines import DEFAULT_LIMITS, REGISTRY
from docengine.engines.base import EngineContext, EngineOptions
from docengine.engines.detect import detect
from docengine.engines.limits import LimitGuard
from docengine.engines.ooxml import resolve_target
from docengine.engines.render import OfficeNodeBackend
from docengine.engines.render.backends import SUPPORTED_LIBREOFFICE, require_supported_libreoffice
from docengine.errors import ErrorCode, ParseError

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src" / "docengine"
PYPROJECT = tomllib.loads((REPO / "pyproject.toml").read_text("utf-8"))
ALLOWED_LICENSES = re.compile(r"MIT|BSD|Apache|ISC|PSF|Python|Zlib|Unicode|OFL|0BSD", re.IGNORECASE)
FORBIDDEN_LICENSES = re.compile(r"\b(A?GPL|LGPL)\b", re.IGNORECASE)
#: bench 묶음에만 쓰는 비교 도구(REQ-NFR-045).
BENCH_ONLY_MODULES = frozenset({"pymupdf", "fitz", "marker", "mineru", "onlyoffice"})
#: 정의서 3.1의 의존 방향. 실제 폴더 이름으로 옮겼다(layout은 engines.render, pipeline·api는 api.py).
ALLOWED_IMPORTS = {
    "model": {"model", "errors"},
    "fonts": {"model", "errors", "fonts"},
    "link": {"model", "link"},
    "view": {"model", "fonts", "view", "errors"},
}


KNOWN_ENGINE_VIEW_IMPORTS = frozenset(("engines/hwp/engine.py", "engines/image/convert.py", "engines/pdf/engine.py"))


def _imports(path: Path) -> Iterator[str]:
    """TYPE_CHECKING 밖의 docengine 하위 모듈과 최상위 외부 모듈 이름을 함수 안 import까지 돌려준다."""
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def _python_files(*skip: str) -> Iterator[Path]:
    for path in SRC.rglob("*.py"):
        relative = path.relative_to(SRC).as_posix()
        if not relative.startswith(skip) if skip else True:
            yield path


def _docx_with_external_links() -> bytes:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    body = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="' + rel + '" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:body><w:p><w:r><w:t>글</w:t><w:drawing><a:blip r:embed="rX" r:link="rX"/></w:drawing></w:r></w:p></w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="{rel}/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        archive.writestr("word/document.xml", body)
        archive.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rX" Type="{rel}/image" Target="http://127.0.0.1:9/x.png" TargetMode="External"/></Relationships>',
        )
    return buffer.getvalue()


def _docx_with_target(target: str) -> bytes:
    """외부 표시 없이 패키지 밖을 가리키는 그림 관계를 넣는다."""
    out = io.BytesIO()
    rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rX" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
        f'Target="{target}"/></Relationships>'
    )
    with zipfile.ZipFile(io.BytesIO(_docx_with_external_links())) as source, zipfile.ZipFile(out, "w") as archive:
        for name in source.namelist():
            archive.writestr(name, rels if name == "word/_rels/document.xml.rels" else source.read(name))
    return out.getvalue()


def _parse_in_process(data: bytes, filename: str) -> object:
    detection = detect(data, filename)
    guard = LimitGuard(DEFAULT_LIMITS[detection.format])
    return REGISTRY.main_engine(detection.format).parse(
        data, EngineOptions(), EngineContext(detection, guard, lambda _page: None)
    )


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.docx", _docx_with_external_links()),
        (
            "a.html",
            b"<!doctype html><html><head><script src='http://127.0.0.1:9/a.js'></script><link rel='stylesheet' href='http://127.0.0.1:9/a.css'></head><body><img src='http://127.0.0.1:9/a.png'><p>x</p></body></html>",
        ),
        ("a.md", b"![x](http://127.0.0.1:9/a.png)\n"),
    ],
)
def test_req_nfr_010_parse_opens_no_socket(name: str, data: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    if name.endswith(".md"):
        pytest.importorskip("markdown_it")
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    attempts: list[object] = []

    class NoSocket(socket.socket):
        def connect(self, address: object) -> None:
            attempts.append(address)
            raise OSError("이 시험에서는 연결하지 않는다")

    monkeypatch.setattr(socket, "socket", NoSocket)
    _parse_in_process(data, name)
    assert attempts == []


def test_req_nfr_030_python_version_and_platform_declaration() -> None:
    assert PYPROJECT["project"]["requires-python"] == ">=3.12"
    assert sys.version_info >= (3, 12)


@pytest.mark.parametrize("version", ["25.8.1.1", "26.2.6.3", "26.8"])
def test_req_nfr_033_libreoffice_in_range_passes(version: str) -> None:
    require_supported_libreoffice(version)


@pytest.mark.parametrize("version", ["7.4.7.2", "24.2", "27.0.1", "100.1"])
def test_req_nfr_033_libreoffice_out_of_range_is_missing_component(version: str) -> None:
    with pytest.raises(ParseError) as caught:
        require_supported_libreoffice(version)
    assert caught.value.code is ErrorCode.MISSING_COMPONENT
    assert str(SUPPORTED_LIBREOFFICE[0][0]) in caught.value.message


def test_req_nfr_033_unknown_version_does_not_block() -> None:
    require_supported_libreoffice("unknown")


def test_req_nfr_035_office_node_is_optional_and_http_only() -> None:
    assert OfficeNodeBackend("").available() is False
    source = (SRC / "engines" / "render" / "backends.py").read_text("utf-8")
    assert "urllib.request.urlopen" in source
    # 응답 내용 연동은 test_req_eng_041의 모의 노드 시험이 본다. Windows 쪽 배포물은 이 저장소에 없어 확인하지 못한다.


def test_req_nfr_040_license_is_mit_with_file() -> None:
    assert PYPROJECT["project"]["license"] == "MIT"
    assert "MIT License" in (REPO / "LICENSE").read_text("utf-8")


def _runtime_requirements() -> Iterator[str]:
    for group, dependencies in PYPROJECT["project"]["optional-dependencies"].items():
        if group != "bench":
            for dependency in dependencies:
                match = re.match(r"[A-Za-z0-9_.-]+", dependency)
                assert match is not None
                yield match.group()


def _runtime_distributions() -> dict[str, importlib.metadata.Distribution]:
    found: dict[str, importlib.metadata.Distribution] = {}
    pending = list(_runtime_requirements())
    while pending:
        name = pending.pop()
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in found:
            continue
        try:
            distribution = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        found[key] = distribution
        for requirement in distribution.requires or []:
            if "extra ==" not in requirement:
                match = re.match(r"[A-Za-z0-9_.-]+", requirement)
                assert match is not None
                pending.append(match.group())
    return found


def test_req_nfr_041_runtime_dependency_licenses_are_allowed() -> None:
    bad: list[str] = []
    distributions = _runtime_distributions()
    assert distributions, "설치된 실행 의존을 찾지 못했다"
    for name, distribution in distributions.items():
        metadata = distribution.metadata
        classifiers = " ".join(item for item in metadata.get_all("Classifier") or [] if item.startswith("License"))
        text = " ".join(
            [(metadata.get("License-Expression") or ""), (metadata.get("License") or "")[:200], classifiers]
        )
        if FORBIDDEN_LICENSES.search(text) or not ALLOWED_LICENSES.search(text):
            bad.append(f"{name}: {text[:100]}")
    assert bad == []


def test_req_nfr_042_libreoffice_is_called_as_external_program_only() -> None:
    assert not [
        path
        for path in SRC.rglob("*")
        if path.is_file() and re.search(r"soffice|libreoffice|\.oxt$", path.name, re.IGNORECASE)
    ]
    linked = {"uno", "unohelper", "pyuno"}
    assert not [str(path) for path in SRC.rglob("*.py") if linked & {name.split(".")[0] for name in _imports(path)}]
    assert not any(
        "libreoffice" in dependency.lower()
        for group in PYPROJECT["project"]["optional-dependencies"].values()
        for dependency in group
    )


def test_req_nfr_043_every_asset_in_package_is_listed_in_third_party() -> None:
    third_party = (REPO / "THIRD_PARTY.md").read_text("utf-8")
    assets = [
        path
        for path in SRC.rglob("*")
        if path.is_file() and path.suffix not in (".py", ".pyc", ".typed") and "__pycache__" not in path.parts
    ]
    assert assets, "자산 파일이 하나도 없으면 이 시험이 본 것이 없다"
    assert [
        str(path.relative_to(REPO)) for path in assets if path.relative_to(REPO).as_posix() not in third_party
    ] == []


def test_req_nfr_044_notice_has_hancom_statement() -> None:
    notice = (REPO / "NOTICE").read_text("utf-8")
    assert "한글과컴퓨터" in notice and "공개 문서를 참고하여 개발" in notice


def test_req_nfr_045_comparison_tools_stay_in_bench() -> None:
    assert not [
        str(path)
        for path in _python_files("bench/")
        if BENCH_ONLY_MODULES & {name.split(".")[0] for name in _imports(path)}
    ]
    for group, dependencies in PYPROJECT["project"]["optional-dependencies"].items():
        if group != "bench":
            assert not [
                dep for dep in dependencies if re.match(r"(pymupdf|marker|mineru|onlyoffice)", dep, re.IGNORECASE)
            ]
    assert PYPROJECT["project"]["dependencies"] == []


@pytest.mark.parametrize("component", sorted(ALLOWED_IMPORTS))
def test_req_nfr_060_component_imports_follow_section_3_1(component: str) -> None:
    root = SRC / component
    files = list(root.rglob("*.py")) if root.is_dir() else [SRC / f"{component}.py"]
    violations: list[str] = []
    for path in files:
        for name in _imports(path):
            parts = name.split(".")
            if parts[0] == "docengine" and len(parts) > 1 and parts[1] not in ALLOWED_IMPORTS[component]:
                violations.append(f"{path.name}: {name}")
    assert violations == []


def test_req_nfr_060_engines_import_view_only_where_already_known() -> None:
    """정의서 3.1은 engines에서 view로 가는 의존을 두지 않는다. 깨짐 신호 계산을 부르는 기존 파일만 예외로 적고, 늘어나면 실패한다. 예외는 보고서의 QUESTION에 적었다."""
    known = KNOWN_ENGINE_VIEW_IMPORTS
    violations: set[str] = set()
    forbidden = (["docengine", "server"], ["docengine", "package"], ["docengine", "bench"], ["docengine", "api"])
    for path in (SRC / "engines").rglob("*.py"):
        relative = path.relative_to(SRC).as_posix()
        for name in _imports(path):
            parts = name.split(".")
            if parts[:2] in forbidden or (parts[:2] == ["docengine", "view"] and relative not in known):
                violations.add(f"{relative}: {name}")
    assert violations == set()


def test_req_nfr_061_ruff_check_and_mypy_pass_on_engines() -> None:
    ruff = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(SRC)], capture_output=True, text=True, check=False
    )
    assert ruff.returncode == 0, ruff.stdout[-2000:]
    mypy = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            str(SRC / "engines" / "render"),
            str(SRC / "engines" / "pptx"),
            str(SRC / "engines" / "odf"),
            str(SRC / "fonts"),
            str(SRC / "model"),
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=REPO,
    )
    assert mypy.returncode == 0, mypy.stdout[-2000:]


def test_req_nfr_063_repository_has_no_document_sample_outside_manifest() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    suffixes = (".hwp", ".hwpx", ".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls", ".odt", ".odp", ".ods")
    assert [name for name in tracked if name.lower().endswith(suffixes)] == []


def _zip_bomb(suffix: str) -> bytes:
    """같은 글자로 채운 부품이 크게 부푸는 작은 ZIP."""
    main = {
        "odt": "content.xml",
        "ods": "content.xml",
        "odp": "content.xml",
        "docx": "word/document.xml",
        "pptx": "ppt/presentation.xml",
        "xlsx": "xl/workbook.xml",
    }[suffix]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        if suffix in ("odt", "ods", "odp"):
            kind = {"odt": "text", "ods": "spreadsheet", "odp": "presentation"}[suffix]
            archive.writestr("mimetype", f"application/vnd.oasis.opendocument.{kind}", zipfile.ZIP_STORED)
        else:
            family = {
                "docx": ("wordprocessingml.document", "word/document.xml"),
                "pptx": ("presentationml.presentation", "ppt/presentation.xml"),
                "xlsx": ("spreadsheetml.sheet", "xl/workbook.xml"),
            }[suffix]
            archive.writestr(
                "[Content_Types].xml",
                f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/{family[1]}" ContentType="application/vnd.openxmlformats-officedocument.{family[0]}.main+xml"/></Types>',
            )
        with archive.open(main, "w", force_zip64=True) as member:
            member.write(b"<a>")
            chunk = b" " * (1 << 20)
            for _ in range(1100):
                member.write(chunk)
            member.write(b"</a>")
    return buffer.getvalue()


@pytest.mark.parametrize("suffix", ["odt", "odp", "ods", "docx", "pptx", "xlsx"])
def test_req_eng_004_zip_bomb_stops_with_limit_exceeded_without_crash(suffix: str) -> None:
    data = _zip_bomb(suffix)
    assert len(data) < 3 << 20
    with pytest.raises(ParseError) as caught:
        api.parse(data, filename=f"a.{suffix}")
    assert caught.value.code is ErrorCode.LIMIT_EXCEEDED


@pytest.mark.parametrize("target", ["../../../etc/passwd", "/etc/passwd", "..\\..\\etc\\passwd"])
def test_req_eng_040_path_escape_in_relationship_reads_nothing_outside_package(
    target: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """관계 대상은 ZIP 안 이름으로만 찾는다. 패키지 밖을 가리키면 그림 바이트를 내지 않는다."""
    resolved = resolve_target("word/document.xml", target)
    with zipfile.ZipFile(io.BytesIO(_docx_with_target(target))) as archive:
        assert resolved not in archive.namelist()
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    outside = Path("/etc/passwd").read_bytes()[:64] if target.startswith("/") and Path("/etc/passwd").exists() else b""
    images: dict[str, tuple[bytes, str]] = {}
    api.parse(_docx_with_target(target), filename="a.docx", images=images)
    assert all(outside not in content or not outside for content, _ in images.values())
    assert images == {}


@pytest.mark.parametrize("compression", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_req_qa_043_broken_compressed_member_is_corrupt_not_crash(compression: int) -> None:
    """퍼징이 찾은 결함의 재현이다. bzip2·LZMA로 표시한 항목이 깨지면 OSError·LZMAError가 올라왔다."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_docx_with_external_links())) as source, zipfile.ZipFile(buffer, "w") as target:
        for name in source.namelist():
            target.writestr(
                name,
                source.read(name),
                compress_type=compression if name == "word/document.xml" else zipfile.ZIP_STORED,
            )
    data = bytearray(buffer.getvalue())
    with zipfile.ZipFile(io.BytesIO(bytes(data))) as archive:
        info = archive.getinfo("word/document.xml")
    start = info.header_offset + 30 + len(info.filename.encode())
    data[start + 8 : start + 48] = b"\xa5" * 40
    with pytest.raises(ParseError) as caught:
        _parse_in_process(bytes(data), "a.docx")
    assert caught.value.code is ErrorCode.CORRUPT


def test_req_qa_043_broken_xml_encoding_name_is_corrupt_not_crash() -> None:
    """퍼징이 찾은 결함의 재현이다. XML 선언의 알 수 없는 부호화 이름이 LookupError로 올라왔다."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_docx_with_external_links())) as source, zipfile.ZipFile(buffer, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            target.writestr(
                name, b'<?xml version="1.0" encoding="WTF-8"?>' + content if name == "word/document.xml" else content
            )
    with pytest.raises(ParseError) as caught:
        _parse_in_process(buffer.getvalue(), "a.docx")
    assert caught.value.code is ErrorCode.CORRUPT


def test_req_qa_043_short_fuzz_run_has_no_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """야간 퍼징의 축소판이다. 입력 수를 줄여 전체 시험에서 돈다. TH-62 누적은 tools/fuzz_formats.py가 측정한다."""
    tools = str(REPO / "tools")
    monkeypatch.syspath_prepend(tools)
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", "/nonexistent/soffice")
    import fuzz_formats

    done, _outcomes, defects = fuzz_formats.fuzz_format("docx", [_docx_with_external_links()], 200, 0, 60.0, None)
    assert done == 200
    assert defects == []
    done, _outcomes, defects = fuzz_formats.fuzz_format(
        "html",
        [b"<!doctype html><html><body><table><tr><td rowspan=2>a</td></tr></table></body></html>"],
        200,
        0,
        60.0,
        None,
    )
    assert done == 200
    assert defects == []
