"""REQ-CMP-001: 호환 계층은 부록 B의 모든 모듈·이름을 같은 import 경로로 제공한다.

검사는 tools/check_compat.py가 한다. 호환 계층(`docparse` 패키지)이 없으면 종료 코드 2(검사불가)로
집계하고, 있으면 이름이 모두 있을 때 0, 하나라도 없으면 1이다. 판정 로직은 site-packages를 끄고(-S)
가짜 `docparse` 패키지만 PYTHONPATH로 얹어 확인하고, 실제 호환 계층(src/docparse)은 그대로 검사해 통과를 본다.
"""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECK_SCRIPT = REPO_ROOT / "tools" / "check_compat.py"
sys.path.insert(0, str(REPO_ROOT / "tools"))

import check_compat

#: 요구사항 정의서 rev 146 부록 B 표를 그대로 옮긴 것. docparse develop 80c5683의 __all__과
#: agent-w develop bb014da4 backend의 import를 모은 목록이다.
APPENDIX_B: dict[str, tuple[str, ...]] = {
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
APPENDIX_B_LOGGERS = ("docparse.extractors.hwp.extract",)


def run_check(*args: str, pythonpath: Path | None = None) -> subprocess.CompletedProcess[str]:
    """pythonpath를 주면 설치된 실제 docparse가 보이지 않게 site-packages를 끄고 그 폴더만 얹는다."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    isolation: list[str] = []
    if pythonpath is not None:
        env["PYTHONPATH"] = str(pythonpath)
        isolation = ["-S"]
    return subprocess.run(
        [sys.executable, *isolation, str(CHECK_SCRIPT), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=60,
    )


def write_fake_docparse(root: Path, *, omit: tuple[str, str] | None = None, logger: bool = True) -> Path:
    """부록 B 이름을 모두 가진 가짜 docparse 패키지. omit=(모듈, 이름)이면 그 이름 하나를 뺀다."""
    for module, names in APPENDIX_B.items():
        parts = module.split(".")
        package_dir = root.joinpath(*parts)
        package_dir.mkdir(parents=True, exist_ok=True)
        lines = [f"{name} = object()" for name in names if (module, name) != omit]
        (package_dir / "__init__.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for parent in ("docparse/extractors", "docparse/eval"):
        root.joinpath(parent, "__init__.py").touch()
    hwp_dir = root / "docparse" / "extractors" / "hwp"
    hwp_dir.mkdir(parents=True, exist_ok=True)
    (hwp_dir / "__init__.py").touch()
    body = "import logging\n_log = logging.getLogger(__name__)\n" if logger else ""
    (hwp_dir / "extract.py").write_text(body, encoding="utf-8")
    return root


def test_contract_list_is_appendix_b() -> None:
    assert check_compat.CONTRACT_NAMES == APPENDIX_B
    assert check_compat.CONTRACT_LOGGERS == APPENDIX_B_LOGGERS


def test_missing_compat_layer_is_unchecked(tmp_path: Path) -> None:
    result = run_check("names", pythonpath=tmp_path)

    assert result.returncode == check_compat.EXIT_UNCHECKABLE, result.stdout + result.stderr
    assert "검사불가" in result.stdout


def test_all_names_present_passes(tmp_path: Path) -> None:
    result = run_check("names", pythonpath=write_fake_docparse(tmp_path))

    assert result.returncode == check_compat.EXIT_OK, result.stdout + result.stderr
    assert "통과 31" in result.stdout


def test_missing_name_fails_and_is_named(tmp_path: Path) -> None:
    result = run_check("names", pythonpath=write_fake_docparse(tmp_path, omit=("docparse.layout", "cell_look_for")))

    assert result.returncode == check_compat.EXIT_DEFECT, result.stdout + result.stderr
    assert "docparse.layout.cell_look_for" in result.stdout


def test_missing_logger_fails(tmp_path: Path) -> None:
    result = run_check("names", pythonpath=write_fake_docparse(tmp_path, logger=False))

    assert result.returncode == check_compat.EXIT_DEFECT, result.stdout + result.stderr
    assert "docparse.extractors.hwp.extract" in result.stdout


def test_installed_compat_layer_provides_every_name() -> None:
    result = run_check("names")

    assert result.returncode == check_compat.EXIT_OK, result.stdout + result.stderr
    assert "통과 31, 결함 0" in result.stdout
