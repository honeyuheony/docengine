"""REQ-ENG-010: hwp 엔진의 읽기(binary)·조판(hwp_layout) 패키지와 그것을 쓰는 패키지는 어느 모듈부터 import해도 순환 없이 읽힌다.

모듈마다 새 인터프리터에서 그 모듈을 처음으로 import하고, 외부 rea_hwp 패키지를 끌어들이지 않는지도 본다.
"""

import ast
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
PACKAGES = ("docengine.engines.hwp", "docengine.engines.hwp_layout", "docengine.engines.hwpx", "docparse")
BINARY_DIR = SRC / "docengine" / "engines" / "hwp" / "binary"
PROBE = "import sys, {name}\nif sys.modules.get('rea_hwp') is not None:\n    sys.exit('외부 rea_hwp를 import했다')"


def module_names() -> list[str]:
    """패키지 폴더의 *.py에서 모듈 이름을 만든다. 순환이 있어도 목록은 나오도록 import하지 않는다."""
    names = []
    for package in PACKAGES:
        for path in sorted((SRC / package.replace(".", "/")).rglob("*.py")):
            parts = path.relative_to(SRC).with_suffix("").parts
            names.append(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    return names


def first_import_error(name: str, cwd: Path) -> str | None:
    completed = subprocess.run(
        [sys.executable, "-c", PROBE.format(name=name)], cwd=cwd, capture_output=True, text=True, check=False
    )
    if completed.returncode == 0:
        return None
    return (completed.stderr.strip().splitlines() or [f"종료 코드 {completed.returncode}"])[-1]


def test_req_eng_010_every_hwp_module_imports_first_in_a_new_interpreter(tmp_path: Path) -> None:
    names = module_names()
    with ThreadPoolExecutor(max_workers=4) as pool:
        errors = dict(zip(names, pool.map(lambda name: first_import_error(name, tmp_path), names), strict=True))
    assert {"docengine.engines.hwp.binary.models.controls", "docengine.engines.hwp_layout.equation.unicode"} <= set(
        names
    )
    assert {name: error for name, error in errors.items() if error is not None} == {}


def load_time_imports(path: Path) -> list[str]:
    """모듈 최상위에서 실행되는 import 대상(from 꼴은 가져온 이름을 붙인 경로도). if 블록과 함수 안 import는 뺀다."""
    package = path.relative_to(SRC).parent.parts
    modules = []
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            source = ".".join([*base, *(node.module.split(".") if node.module else [])])
            modules += [source, *(f"{source}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
    return modules


def test_req_eng_010_binary_does_not_import_hwp_layout_at_load_time() -> None:
    found = [
        (str(path.relative_to(BINARY_DIR)), module)
        for path in sorted(BINARY_DIR.rglob("*.py"))
        for module in load_time_imports(path)
        if module.startswith("docengine.engines.hwp_layout")
    ]
    assert found == []
