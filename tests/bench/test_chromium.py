import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from docengine.bench.chromium import chromium_executable, playwright_browsers_root

LINUX_EXECUTABLE = Path("chrome-headless-shell-linux64", "chrome-headless-shell")


REPO = Path(__file__).resolve().parents[2]


def install(root: Path, version: str, executable: Path | None = LINUX_EXECUTABLE, mode: int = 0o755) -> Path:
    folder = root / f"chromium_headless_shell-{version}"
    folder.mkdir(parents=True)
    if executable is None:
        return folder
    path = folder / executable
    path.parent.mkdir(parents=True)
    path.write_bytes(b"")
    path.chmod(mode)
    return path


@pytest.fixture
def browsers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "ms-playwright"
    root.mkdir()
    monkeypatch.delenv("DOCENGINE_CHROMIUM", raising=False)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(root))
    return root


def test_environment_variable_wins_over_installed_versions(browsers: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    install(browsers, "1248")
    monkeypatch.setenv("DOCENGINE_CHROMIUM", str(browsers / "given-chrome"))
    assert chromium_executable() == browsers / "given-chrome"


def test_empty_environment_variable_falls_back_to_installed_version(
    browsers: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = install(browsers, "1248")
    monkeypatch.setenv("DOCENGINE_CHROMIUM", "")
    assert chromium_executable() == expected


def test_highest_version_with_executable_is_chosen(browsers: Path) -> None:
    install(browsers, "999")
    expected = install(browsers, "1248")
    install(browsers, "1243")
    install(browsers, "1300", executable=None)
    install(browsers, "beta")
    (browsers / "chromium-1400" / "chrome-linux64").mkdir(parents=True)
    (browsers / "chromium-1400" / "chrome-linux64" / "chrome").write_bytes(b"")
    assert chromium_executable() == expected


# playwright-core 1.64.1 registry의 chromium-headless-shell 플랫폼 표를 한 줄씩 옮겼다.
@pytest.mark.parametrize(
    "layout",
    [
        Path("chrome-headless-shell-linux64", "chrome-headless-shell"),
        Path("chrome-headless-shell-linux-arm64", "chrome-headless-shell"),
        Path("chrome-headless-shell-mac-x64", "chrome-headless-shell"),
        Path("chrome-headless-shell-mac-arm64", "chrome-headless-shell"),
        Path("chrome-headless-shell-win64", "chrome-headless-shell.exe"),
    ],
    ids=["linux-x64", "linux-arm64", "mac-x64", "mac-arm64", "win-x64"],
)
def test_executable_layout_of_every_playwright_platform_is_found(browsers: Path, layout: Path) -> None:
    expected = install(browsers, "1248", executable=layout)
    assert chromium_executable() == expected


def test_higher_version_without_execute_permission_is_skipped(browsers: Path) -> None:
    expected = install(browsers, "1248")
    install(browsers, "1250", mode=0o644)
    assert chromium_executable() == expected


def test_windows_executable_needs_no_permission_bit(browsers: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    expected = install(
        browsers, "1248", executable=Path("chrome-headless-shell-win64", "chrome-headless-shell.exe"), mode=0o644
    )
    assert chromium_executable() == expected


@pytest.mark.parametrize("number", ["\u00b2", "\u0661\u0663\u0660\u0660"], ids=["superscript-two", "arabic-indic-1300"])
def test_non_ascii_digit_folder_is_not_a_version(browsers: Path, number: str) -> None:
    expected = install(browsers, "1248")
    install(browsers, number)
    assert chromium_executable() == expected


def test_nothing_installed_gives_missing_path_naming_the_searched_folder(browsers: Path) -> None:
    install(browsers, "1243", executable=None)
    executable = chromium_executable()
    assert not executable.is_file()
    assert executable == browsers / "chromium_headless_shell-*" / LINUX_EXECUTABLE


def test_missing_browsers_folder_gives_missing_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOCENGINE_CHROMIUM", raising=False)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "absent"))
    assert chromium_executable() == tmp_path / "absent" / "chromium_headless_shell-*" / LINUX_EXECUTABLE


def test_browsers_inside_playwright_package_are_not_searched(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DOCENGINE_CHROMIUM", raising=False)
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "0")
    assert playwright_browsers_root() is None
    assert not chromium_executable().is_file()


@pytest.mark.parametrize(
    ("platform", "variable", "expected"),
    [
        ("linux", "XDG_CACHE_HOME", Path("cache-home", "ms-playwright")),
        ("win32", "LOCALAPPDATA", Path("local-app-data", "ms-playwright")),
    ],
)
def test_default_browsers_folder_follows_platform_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, variable: str, expected: Path
) -> None:
    monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH", raising=False)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv(variable, str(tmp_path / expected.parts[0]))
    assert playwright_browsers_root() == tmp_path / expected


@pytest.mark.parametrize(
    ("platform", "expected"),
    [
        ("linux", Path(".cache", "ms-playwright")),
        ("darwin", Path("Library", "Caches", "ms-playwright")),
        ("win32", Path("AppData", "Local", "ms-playwright")),
    ],
)
def test_default_browsers_folder_under_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, expected: Path
) -> None:
    for name in ("PLAYWRIGHT_BROWSERS_PATH", "XDG_CACHE_HOME", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert playwright_browsers_root() == tmp_path / expected


def test_module_command_prints_the_same_path_for_the_viewer_test(browsers: Path) -> None:
    expected = install(browsers, "1248")
    printed = subprocess.run(
        [sys.executable, "-m", "docengine.bench.chromium"], capture_output=True, text=True, check=True
    ).stdout
    assert printed.strip() == str(expected)


def run_node(code_or_args: list[str], environment: dict[str, str], tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """uv가 없는 PATH(node만 있는 폴더)로 node를 돌린다."""
    node = shutil.which("node")
    assert node is not None
    only_node = tmp_path / "only-node"
    only_node.mkdir()
    (only_node / "node").symlink_to(node)
    environment = {key: value for key, value in os.environ.items() if key != "DOCENGINE_CHROMIUM"} | environment
    environment["PATH"] = str(only_node)
    return subprocess.run(
        [node, *code_or_args], capture_output=True, text=True, timeout=120, cwd=REPO, env=environment, check=False
    )


@pytest.mark.viewer_npm
def test_viewer_test_module_loads_without_uv(tmp_path: Path) -> None:
    completed = run_node(
        ["--test", "--test-name-pattern=^no test has this name$", "viewer/tests/viewer.test.mjs"], {}, tmp_path
    )
    assert completed.returncode == 0, completed.stdout[-2000:] + completed.stderr[-2000:]


def viewer_chromium(environment: dict[str, str], tmp_path: Path) -> str:
    completed = run_node(
        [
            "--input-type=module",
            "-e",
            'console.log((await import("./viewer/tests/chromium.mjs")).chromiumExecutable())',
        ],
        environment,
        tmp_path,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    return completed.stdout.strip()


@pytest.mark.viewer_npm
def test_viewer_uses_environment_variable_without_calling_uv(tmp_path: Path) -> None:
    assert viewer_chromium({"DOCENGINE_CHROMIUM": "/given/chrome"}, tmp_path) == "/given/chrome"


@pytest.mark.viewer_npm
def test_viewer_without_uv_gets_a_missing_path(tmp_path: Path) -> None:
    printed = viewer_chromium({}, tmp_path)
    assert printed.startswith("chromium-not-found")
    assert not Path(printed).exists()


@pytest.mark.viewer_npm
def test_viewer_asks_the_python_rule_through_uv(browsers: Path) -> None:
    expected = install(browsers, "1248")
    printed = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            'console.log((await import("./viewer/tests/chromium.mjs")).chromiumExecutable())',
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=REPO,
        check=True,
    ).stdout
    assert printed.strip() == str(expected)
