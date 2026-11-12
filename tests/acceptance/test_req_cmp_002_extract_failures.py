"""REQ-CMP-002: 사내 docparse가 import·속성 조회·설명 중 어떤 예외를 내도 추출 스크립트는 형 이름만 적고 JSON을 남긴다.

traceback에는 사내 경로가 찍히므로, 예상하지 못한 최상위 예외도 화면에는 형 이름만 알린다.
"""

import os
import subprocess
import sys
from pathlib import Path

from test_req_cmp_001_contract_names import run_check
from test_req_cmp_002_contract_signatures import (
    EXTRACT_SCRIPT,
    LEAKY_DOCPARSE,
    SECRET_PATH,
    SECRET_TEXT,
    check_compat,
    leaked,
    run_extract,
    write_package,
)

RAISE_ON_IMPORT = f"raise RuntimeError({SECRET_PATH!r})\n"
LOGGER_MODULE = "docparse/extractors/hwp/extract.py"


def extract_with(tmp_path: Path, overrides: dict[str, str]) -> tuple[dict[str, object], str]:
    root = write_package(tmp_path / "pkg", {**LEAKY_DOCPARSE, **overrides})
    sample = tmp_path / "sample.hwp"
    sample.write_bytes(b"not used")
    out = tmp_path / "contract.json"
    contract = run_extract(out, "--sample", str(sample), pythonpath=root)
    written = out.read_text(encoding="utf-8")
    assert leaked(written, SECRET_TEXT, SECRET_PATH, "srv", str(tmp_path)) == []
    return contract, written


def names_of(contract: dict[str, object], module: str) -> dict[str, object]:
    names = contract["names"]
    assert isinstance(names, dict)
    return {key: value for key, value in names.items() if key.rpartition(".")[0] == module}


def test_module_that_raises_on_import_is_recorded_as_error(tmp_path: Path) -> None:
    contract, _ = extract_with(
        tmp_path,
        {
            "docparse/outline.py": RAISE_ON_IMPORT,
            "docparse/render_rea.py": RAISE_ON_IMPORT,
            LOGGER_MODULE: RAISE_ON_IMPORT,
        },
    )

    error = {"kind": "error", "error": "RuntimeError"}
    assert names_of(contract, "docparse.outline") == {
        f"docparse.outline.{name}": error
        for name in ("split_note_line", "release_orphan_cell_pictures", "recompute_section_paths")
    }
    assert names_of(contract, "docparse.render_rea") == {
        "docparse.render_rea.build_rea_layout": error,
        "docparse.render_rea.render_rea_page_html": error,
    }
    assert contract["constants"]["docparse.render_rea.REA_LAYOUT_FORMAT"] == {"error": "RuntimeError"}  # type: ignore[index]
    assert contract["sample"]["missing_modules"] == {"docparse.render_rea": "RuntimeError"}  # type: ignore[index]
    assert contract["loggers"] == {"docparse.extractors.hwp.extract": False}


def test_lazy_import_error_from_module_getattr_is_recorded_as_missing(tmp_path: Path) -> None:
    lazy = f"def __getattr__(name):\n    raise ImportError({SECRET_PATH!r})\n"

    contract, _ = extract_with(tmp_path, {"docparse/layout.py": lazy})

    assert names_of(contract, "docparse.layout") == {
        f"docparse.layout.{name}": {"kind": "missing", "error": "ImportError"}
        for name in ("CellLook", "TableLook", "cell_look_for")
    }


def test_other_error_from_module_getattr_is_recorded_as_error(tmp_path: Path) -> None:
    failing = f"def __getattr__(name):\n    raise RuntimeError({SECRET_PATH!r})\n"

    contract, _ = extract_with(tmp_path, {"docparse/errors.py": failing, "docparse/render.py": failing})

    assert names_of(contract, "docparse.errors") == {
        f"docparse.errors.{name}": {"kind": "error", "error": "RuntimeError"}
        for name in ("DocumentParseError", "VersionMismatchError")
    }
    assert contract["sample"]["calls"]["render_text"] == {  # type: ignore[index]
        "call": None,
        "skipped": "docparse.render.render_text",
        "error": "RuntimeError",
    }


def test_error_while_describing_a_name_is_recorded_as_error(tmp_path: Path) -> None:
    document = (
        LEAKY_DOCPARSE["docparse/document.py"]
        + f"""
class _Meta(type):
    @property
    def __signature__(cls):
        raise RuntimeError({SECRET_PATH!r})

class Cell(metaclass=_Meta):
    pass
"""
    )

    contract, _ = extract_with(tmp_path, {"docparse/document.py": document})

    assert contract["names"]["docparse.document.Cell"] == {"kind": "error", "error": "RuntimeError"}  # type: ignore[index]


def test_reference_name_recorded_as_error_is_unchecked(tmp_path: Path) -> None:
    contract, _ = extract_with(tmp_path, {"docparse/outline.py": RAISE_ON_IMPORT})

    result = run_check("signatures", "--reference-json", str(tmp_path / "contract.json"))

    # 가짜 docparse에는 layout·errors 같은 모듈이 없어 missing도 함께 검사불가로 센다.
    names = contract["names"]
    assert isinstance(names, dict)
    unread = [name for name, description in names.items() if description["kind"] in ("missing", "error")]
    assert result.returncode == check_compat.EXIT_DEFECT, result.stdout + result.stderr
    assert names["docparse.outline.split_note_line"]["kind"] == "error"
    assert f"검사불가 {len(unread)}\n" in result.stdout
    assert "기준에 없음: docparse.outline.split_note_line" in result.stdout


def test_unexpected_failure_prints_only_the_error_type(tmp_path: Path) -> None:
    out = tmp_path / "secret-folder-not-made" / "contract.json"
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}

    result = subprocess.run(
        [sys.executable, "-I", str(EXTRACT_SCRIPT), "--out", str(out)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=300,
    )

    assert result.returncode == 3, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    assert "FileNotFoundError" in result.stderr
    assert leaked(result.stdout + result.stderr, str(tmp_path)) == []
