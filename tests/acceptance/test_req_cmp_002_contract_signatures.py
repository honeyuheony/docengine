"""REQ-CMP-002: 부록 B의 함수·클래스는 docparse 0.4.0과 같은 시그니처와 반환 형을 갖는다.

기준은 회사 기계에서 tools/extract_docparse_contract.py로 뽑은 JSON이다. check_compat.py signatures는 그 구조
(매개변수 이름·kind·has_default·형, 필드, enum 구성원)를 호환 계층과 비교한다. 기준이 없으면 검사불가(2)다.
추출 JSON은 허용한 모양만 담아야 하므로, 경로·사용자 이름·문서 글을 곳곳에 심은 가짜 docparse로 0건을 확인한다.
"""

import getpass
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from test_req_cmp_001_contract_names import REPO_ROOT, run_check, write_fake_docparse

import docparse
from docengine.model.traverse import iter_all_elements

sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_compat

EXTRACT_SCRIPT = REPO_ROOT / "tools" / "extract_docparse_contract.py"
CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
SAMPLE = CORPUS / "public" / "kr_156489675_196610490.hwp"


def write_module(root: Path, module: str, body: str) -> None:
    root.joinpath(*module.split("."), "__init__.py").write_text(body, encoding="utf-8")


def run_extract(out: Path, *args: str, pythonpath: Path | None = None, exit_code: int = 0) -> dict[str, Any]:
    """pythonpath를 주면 site-packages를 끄고 그 폴더의 docparse만 보게 한다. 없으면 설치된 호환 계층을 본다."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    isolation = ["-I"]
    if pythonpath is not None:
        env["PYTHONPATH"] = str(pythonpath)
        isolation = ["-S"]
    result = subprocess.run(
        [sys.executable, *isolation, str(EXTRACT_SCRIPT), "--out", str(out), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=300,
    )
    assert result.returncode == exit_code, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr
    contract: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))
    return contract


def reference_from(root: Path, out: Path) -> Path:
    run_extract(out, pythonpath=root)
    return out


def test_reference_contract_covers_only_contract_names() -> None:
    contract = {f"{module}.{name}" for module, names in check_compat.CONTRACT_NAMES.items() for name in names}

    assert set(check_compat.REFERENCE_CONTRACT) <= contract


def test_signature_match_passes(tmp_path: Path) -> None:
    body = "def render_text(document: object, *, width: int = 80) -> str:\n    return ''\n"
    reference_root = write_fake_docparse(tmp_path / "reference")
    write_module(reference_root, "docparse.render", body)
    compat_root = write_fake_docparse(tmp_path / "compat")
    write_module(compat_root, "docparse.render", body)

    reference = reference_from(reference_root, tmp_path / "reference.json")
    result = run_check("signatures", "--reference-json", str(reference), pythonpath=compat_root)

    assert result.returncode == check_compat.EXIT_OK, result.stdout + result.stderr
    assert "통과 30, 결함 0, 검사불가 0" in result.stdout


def test_missing_keyword_parameter_fails_and_shows_both(tmp_path: Path) -> None:
    reference_root = write_fake_docparse(tmp_path / "reference")
    write_module(
        reference_root,
        "docparse.render",
        "def render_text(document: object, *, width: int = 80) -> str:\n    return ''\n",
    )
    compat_root = write_fake_docparse(tmp_path / "compat")
    write_module(compat_root, "docparse.render", "def render_text(document: object) -> str:\n    return ''\n")

    reference = reference_from(reference_root, tmp_path / "reference.json")
    result = run_check("signatures", "--reference-json", str(reference), pythonpath=compat_root)

    assert result.returncode == check_compat.EXIT_DEFECT, result.stdout + result.stderr
    line = next(line for line in result.stdout.splitlines() if "docparse.render.render_text parameters" in line)
    assert '"name":"width","kind":"KEYWORD_ONLY","has_default":true' in line.split(" / ")[0]
    assert "width" not in line.split(" / ")[1]


def test_dataclass_fields_are_compared(tmp_path: Path) -> None:
    head = "from dataclasses import dataclass\n@dataclass\nclass Cell:\n    text: str\n    row: int\n"
    reference_root = write_fake_docparse(tmp_path / "reference")
    write_module(reference_root, "docparse.document", head + "    col: int = 0\n")
    compat_root = write_fake_docparse(tmp_path / "compat")
    write_module(compat_root, "docparse.document", head)

    reference = reference_from(reference_root, tmp_path / "reference.json")
    result = run_check("signatures", "--reference-json", str(reference), pythonpath=compat_root)

    assert result.returncode == check_compat.EXIT_DEFECT, result.stdout + result.stderr
    assert "docparse.document.Cell fields" in result.stdout


def test_enum_members_are_compared(tmp_path: Path) -> None:
    head = "import enum\nclass ElementKind(enum.Enum):\n    TABLE = 'table'\n"
    reference_root = write_fake_docparse(tmp_path / "reference")
    write_module(reference_root, "docparse.document", head + "    PARAGRAPH = 'paragraph'\n")
    compat_root = write_fake_docparse(tmp_path / "compat")
    write_module(compat_root, "docparse.document", head)

    reference = reference_from(reference_root, tmp_path / "reference.json")
    result = run_check("signatures", "--reference-json", str(reference), pythonpath=compat_root)

    assert result.returncode == check_compat.EXIT_DEFECT, result.stdout + result.stderr
    assert 'docparse.document.ElementKind members: 기준 ["TABLE","PARAGRAPH"] / 실제 ["TABLE"]' in result.stdout


def test_empty_reference_is_unchecked(tmp_path: Path) -> None:
    root = write_fake_docparse(tmp_path)

    result = run_check("signatures", "--reference-json", '{"names": {}}', pythonpath=root)

    assert result.returncode == check_compat.EXIT_UNCHECKABLE, result.stdout + result.stderr
    assert "검사불가" in result.stdout


def test_without_reference_contract_is_unchecked() -> None:
    # docparse 0.4.0 기준을 회사 기계에서 받아 오기 전까지 REFERENCE_CONTRACT는 비어 있다.
    result = run_check("signatures")

    assert result.returncode == check_compat.EXIT_UNCHECKABLE, result.stdout + result.stderr


def test_extracted_contract_file_is_read_as_reference(tmp_path: Path) -> None:
    # 호환 계층에서 뽑은 계약을 기준으로 주면 자기 자신과 같으므로 모두 통과한다. 형식이 맞물리는지를 본다.
    out = tmp_path / "contract.json"
    contract = run_extract(out)

    result = run_check("signatures", "--reference-json", str(out))

    assert result.returncode == check_compat.EXIT_OK, result.stdout + result.stderr
    assert "통과 30, 결함 0, 검사불가 0" in result.stdout
    contract_names = {f"{module}.{name}" for module, names in check_compat.CONTRACT_NAMES.items() for name in names}
    assert set(contract["names"]) == contract_names
    assert contract["loggers"] == {"docparse.extractors.hwp.extract": True}


def test_extracted_sample_shapes_carry_no_document_text(tmp_path: Path) -> None:
    assert SAMPLE.is_file(), f"표본 {SAMPLE}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    out = tmp_path / "contract.json"

    contract = run_extract(out, "--sample", str(SAMPLE))

    sample = contract["sample"]
    assert sample["calls"]["build_document"]["call"] == "build_document(path)"
    assert "chunk_id" in json.dumps(sample["shapes"]["chunk_document"])
    written = out.read_text(encoding="utf-8")
    document = docparse.build_document(SAMPLE).canonical.document
    texts = {e.text.strip() for e in iter_all_elements(document) if e.text and len(e.text.strip()) >= 6}
    assert len(texts) > 20
    assert [text for text in texts if text in written] == []
    assert str(SAMPLE.parent) not in written


#: 가짜 docparse가 곳곳에 심는 문자열. 허용 모양이 아니므로 추출 JSON에 하나도 나오면 안 된다.
SECRET_TEXT = "사내 문서 본문 글"
SECRET_PATH = "/srv/internal-host/kim/docs"
#: 이 기계의 홈 폴더·사용자 이름·호스트 이름. 허용 문자만으로 된 것은 마지막 방어선이 지운다.
MACHINE_VALUES = (str(Path.home()), getpass.getuser(), socket.gethostname())

LEAKY_DOCPARSE = {
    "docparse/__init__.py": f'''
"""문서 글이 든 독스트링: {SECRET_TEXT} {SECRET_PATH}"""
import dataclasses
import getpass
import socket
from pathlib import Path
from typing import Literal

SECRET = {SECRET_TEXT!r}
SECRET_PATH = {SECRET_PATH!r}
OUTPUT_VERSION = {{"text": {{"deep": [SECRET, SECRET_PATH, str(Path.home())]}}, SECRET: 1, getpass.getuser(): 2}}

class 사내클래스:
    pass

@dataclasses.dataclass
class ParseOptions:
    cache_dir: Path = Path.home() / "cache"
    label: str = SECRET

@dataclasses.dataclass
class TableGrid:
    root: str = SECRET_PATH
    cells: list = dataclasses.field(default_factory=lambda: [SECRET])

def _helper():
    return SECRET

def build_document(
    path: "Literal['사내 주석']",
    note=SECRET,
    root=SECRET_PATH,
    home=Path.home() / "x",
    font_dirs=(Path.home() / "fonts",),
    table={{"k": SECRET, "p": [SECRET_PATH]}},
    options=ParseOptions(),
    hook=lambda x: x,
    helper=_helper,
    odd=사내클래스(),
    who=getpass.getuser(),
    where=socket.gethostname(),
) -> Literal["사내 반환 형"]:
    """{SECRET_TEXT}"""
    return {{SECRET: SECRET_PATH, "title": SECRET, "source_paragraph": SECRET + "/1", getpass.getuser(): str(path)}}

def chunk_document(document: "사내 해석 불가 형", folder: Literal["/srv/a", 3] = 3):
    return [{{"text": SECRET, "file": document[getpass.getuser()]}}]

def write_okf(document, out):
    Path(out).write_text(
        '{{"body": "%s", "path": "%s"}}' % (SECRET, document[getpass.getuser()]), encoding="utf-8"
    )

def read_table_grid(document):
    return [[SECRET, document[getpass.getuser()]], {{SECRET_PATH: Path.home()}}]

def read_hwp_view(path):
    raise ValueError(SECRET + str(path))

class _Extractor:
    def read(self, where=SECRET_PATH, home=Path.home()):
        return SECRET

def extractor_for(path):
    return _Extractor()
''',
    "docparse/document.py": f"""
import enum
class ElementKind(enum.Enum):
    TABLE = {SECRET_TEXT!r}
    PATH = {SECRET_PATH!r}
""",
    "docparse/render.py": f"def render_text(document):\n    return {SECRET_TEXT!r}\n",
    "docparse/render_rea.py": f"""
REA_LAYOUT_FORMAT = {{"format": 2, "root": {SECRET_PATH!r}}}
def build_rea_layout(document):
    return {{"pages": [{{"html": {SECRET_TEXT!r}, "path": {SECRET_PATH!r}}}]}}
def render_rea_page_html(layout, page):
    return '<div class="p" data-source-paragraph="{SECRET_PATH}">{SECRET_TEXT} Price=100 {SECRET_PATH}</div>'
""",
    "docparse/extractors/__init__.py": "",
    "docparse/extractors/select.py": "def source_kind_of(path):\n    return {'kind': 'hwp', 'path': str(path)}\n",
    "docparse/eval/__init__.py": "",
    "docparse/eval/hwp_source.py": f"""
def read_grade_signals(path):
    return {{{SECRET_TEXT!r}: str(path)}}
def read_table_shapes(path):
    raise RuntimeError({SECRET_PATH!r})
""",
}


def write_package(root: Path, files: dict[str, str]) -> Path:
    for relative, body in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return root


def leaked(contract_text: str, *secrets: str) -> list[str]:
    return [secret for secret in secrets if secret in contract_text]


def test_planted_text_paths_and_machine_values_never_reach_the_contract(tmp_path: Path) -> None:
    root = write_package(tmp_path / "pkg", LEAKY_DOCPARSE)
    sample = tmp_path / "secret-folder" / "sample.hwp"
    sample.parent.mkdir()
    sample.write_bytes(b"not used")

    contract = run_extract(tmp_path / "contract.json", "--sample", str(sample), pythonpath=root)

    written = (tmp_path / "contract.json").read_text(encoding="utf-8")
    planted = (SECRET_TEXT, SECRET_PATH, "사내", "srv", "internal-host", str(tmp_path), *MACHINE_VALUES)
    assert leaked(written, *planted) == []
    calls = contract["sample"]["calls"]
    assert all(calls[name]["call"] for name in ("source_kind_of", "build_document", "render_rea_page_html"))
    assert calls["read_hwp_view"]["failed_before"] == [{"call": "read_hwp_view(path)", "error": "ValueError"}]
    parameters = {p["name"]: p for p in contract["names"]["docparse.build_document"]["signature"]["parameters"]}
    assert parameters["note"]["default"] == {"type": "str"}
    assert parameters["font_dirs"]["default"] == {"type": "tuple"}
    assert parameters["options"]["default"] == {"type": "docparse.ParseOptions"}
    assert contract["sample"]["shapes"]["render_rea_page_html"]["attributes"] == ["class", "data-source-paragraph"]


def test_import_failure_records_only_the_error_type(tmp_path: Path) -> None:
    # 모듈은 있는데 이름을 못 가져오면 파이썬 문구에 그 모듈 파일의 절대 경로가 들어간다.
    files = {**LEAKY_DOCPARSE, "docparse/document.py": "from docparse.render import nope\n"}
    root = write_package(tmp_path / "pkg", files)

    contract = run_extract(tmp_path / "contract.json", pythonpath=root)

    document_names = {k: v for k, v in contract["names"].items() if k.startswith("docparse.document.")}
    assert {v["error"] for v in document_names.values()} == {"ImportError"}
    assert leaked((tmp_path / "contract.json").read_text(encoding="utf-8"), str(tmp_path)) == []


def test_sample_with_a_missing_submodule_still_writes_the_contract(tmp_path: Path) -> None:
    files = {k: v for k, v in LEAKY_DOCPARSE.items() if not k.startswith("docparse/eval/")}
    root = write_package(tmp_path / "pkg", files)
    sample = tmp_path / "sample.hwp"
    sample.write_bytes(b"not used")

    contract = run_extract(tmp_path / "contract.json", "--sample", str(sample), pythonpath=root)

    assert contract["sample"]["missing_modules"] == {"docparse.eval.hwp_source": "ModuleNotFoundError"}
    assert contract["sample"]["calls"]["read_table_shapes"]["call"] is None
    assert contract["sample"]["calls"]["build_document"]["call"] == "build_document(path)"
    assert contract["names"]["docparse.eval.hwp_source.read_table_shapes"] == {
        "kind": "missing",
        "error": "ModuleNotFoundError",
    }


def test_no_docparse_at_all_writes_the_contract_and_fails(tmp_path: Path) -> None:
    sample = tmp_path / "sample.hwp"
    sample.write_bytes(b"not used")

    contract = run_extract(
        tmp_path / "contract.json", "--sample", str(sample), pythonpath=tmp_path / "empty", exit_code=1
    )

    assert {v["kind"] for v in contract["names"].values()} == {"missing"}
    assert len(contract["sample"]["missing_modules"]) == 5


def assert_unreadable_reference(result: subprocess.CompletedProcess[str], reason: str) -> None:
    assert result.returncode == check_compat.EXIT_UNCHECKABLE, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr
    assert result.stdout.startswith("검사불가: 기준 계약을 읽지 못했습니다"), result.stdout
    assert reason in result.stdout


def test_missing_reference_file_is_unchecked(tmp_path: Path) -> None:
    result = run_check("signatures", "--reference-json", str(tmp_path / "없는 파일.json"))

    assert_unreadable_reference(result, "FileNotFoundError")


def test_broken_reference_file_is_unchecked(tmp_path: Path) -> None:
    broken = tmp_path / "contract.json"
    broken.write_text('{"names": {', encoding="utf-8")

    result = run_check("signatures", "--reference-json", str(broken))

    assert_unreadable_reference(result, "JSONDecodeError")


def test_broken_reference_string_is_unchecked() -> None:
    result = run_check("signatures", "--reference-json", '{"names": ')

    assert_unreadable_reference(result, "JSONDecodeError")


def test_reference_without_names_is_unchecked() -> None:
    result = run_check("signatures", "--reference-json", '{"format": "docparse-contract-2", "names": []}')

    assert_unreadable_reference(result, "names")
