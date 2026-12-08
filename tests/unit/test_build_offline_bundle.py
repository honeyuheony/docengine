import hashlib
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import build_offline_bundle as bundle
import compat_digest

SHA256_ABC = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
SHA256_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
#: uv.lock의 cryptography 50.0.2 wheel 가운데 리눅스 x86_64용과 다른 운영체제 것 몇 개
CRYPTOGRAPHY_WHEELS = [
    "cryptography-50.0.2-cp311-abi3-macosx_11_0_arm64.whl",
    "cryptography-50.0.2-cp311-abi3-win_amd64.whl",
    "cryptography-50.0.2-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
    "cryptography-50.0.2-cp311-abi3-manylinux_2_28_x86_64.whl",
    "cryptography-50.0.2-cp311-abi3-manylinux_2_34_x86_64.whl",
    "cryptography-50.0.2-cp311-abi3-musllinux_1_2_x86_64.whl",
    "cryptography-50.0.2-cp314-cp314t-manylinux_2_28_x86_64.whl",
    "cryptography-50.0.2-cp315-abi3.abi3t-manylinux_2_28_x86_64.whl",
    "cryptography-50.0.2-cp39-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl",
    "cryptography-50.0.2-cp39-abi3-manylinux_2_28_x86_64.whl",
]
#: uv.lock의 onnxruntime 1.31.1은 리눅스 x86_64 wheel을 manylinux_2_28로만 낸다
ONNXRUNTIME_WHEELS = [
    "onnxruntime-1.31.1-cp312-cp312-manylinux_2_28_x86_64.whl",
    "onnxruntime-1.31.1-cp313-cp313-manylinux_2_28_x86_64.whl",
    "onnxruntime-1.31.1-cp312-cp312-win_amd64.whl",
]


def lock_package(name: str, version: str, filenames: list[str]) -> dict[str, Any]:
    wheels = [
        {"url": f"https://files.example/{filename}", "hashes": {"sha256": SHA256_EMPTY}} for filename in filenames
    ]
    return {"name": name, "version": version, "wheels": wheels}


def run_main(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = bundle.main(list(args))
    return code, capsys.readouterr().err


def test_unknown_extra_stops_before_creating_the_bundle(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "bundle"
    code, err = run_main(capsys, "--out", str(out), "--extra", "nonexistent")
    assert code == bundle.EXIT_BAD_INPUT
    assert "nonexistent" in err and "md" in err and "image" in err
    assert not out.exists()


def test_bench_extra_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "bundle"
    code, err = run_main(capsys, "--out", str(out), "--extra", "bench")
    assert code == bundle.EXIT_BAD_INPUT
    assert "bench" in err and "배포물에 넣지 않는다" in err
    assert not out.exists()


def test_non_empty_out_folder_stops_and_keeps_its_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "keep.txt").write_text("남길 파일", encoding="utf-8")
    code, err = run_main(capsys, "--out", str(tmp_path))
    assert code == bundle.EXIT_BAD_INPUT
    assert "빈 폴더" in err
    assert sorted(path.name for path in tmp_path.iterdir()) == ["keep.txt"]


@pytest.mark.parametrize("glibc", ["2.4", "3.1", "2", "2.28.1", "latest"])
def test_malformed_glibc_stops_before_creating_the_bundle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], glibc: str
) -> None:
    out = tmp_path / "bundle"
    code, err = run_main(capsys, "--out", str(out), "--glibc", glibc)
    assert code == bundle.EXIT_BAD_INPUT
    assert "--glibc" in err
    assert not out.exists()


def test_hwp_extra_follows_uv_lock_versions_and_pins_rea_hwp_to_the_pyproject_commit() -> None:
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked_versions = {package["name"]: package["version"] for package in lock["package"]}
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pinned_rev = pyproject["tool"]["uv"]["sources"]["rea-hwp"]["rev"]

    packages = bundle.packages_for_target(bundle.export_lock(("hwp",)))

    names = {package["name"] for package in packages}
    assert names == {"cffi", "cryptography", "olefile", "pycparser", "rea-hwp"}
    assert all(package["version"] == locked_versions[package["name"]] for package in packages)
    rea_hwp = next(package for package in packages if package["name"] == "rea-hwp")
    assert rea_hwp["vcs"]["commit-id"] == pinned_rev


def test_packages_whose_marker_excludes_linux_cpython_312_are_dropped() -> None:
    packages = [
        {"name": "colorama", "marker": "sys_platform == 'win32'"},
        {"name": "cffi", "marker": "platform_python_implementation != 'PyPy'"},
        {"name": "tomli", "marker": "python_full_version < '3.11'"},
        {"name": "typing-extensions", "marker": "python_full_version < '3.15'"},
        {"name": "olefile"},
    ]
    kept = [package["name"] for package in bundle.packages_for_target(packages)]
    assert kept == ["cffi", "typing-extensions", "olefile"]


@pytest.mark.parametrize(
    ("glibc", "expected"),
    [
        ("2.17", "cryptography-50.0.2-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"),
        ("2.28", "cryptography-50.0.2-cp311-abi3-manylinux_2_28_x86_64.whl"),
        ("2.41", "cryptography-50.0.2-cp311-abi3-manylinux_2_34_x86_64.whl"),
    ],
)
def test_wheel_choice_takes_the_newest_glibc_within_the_limit(glibc: str, expected: str) -> None:
    package = lock_package("cryptography", "50.0.2", CRYPTOGRAPHY_WHEELS)
    chosen = bundle.select_wheel(package, bundle.target_tags(bundle.glibc_minor(glibc)))
    assert bundle.wheel_filename(chosen) == expected


def test_wheel_choice_takes_the_cpython_312_build_over_other_interpreters() -> None:
    package = lock_package("onnxruntime", "1.31.1", ONNXRUNTIME_WHEELS)
    chosen = bundle.select_wheel(package, bundle.target_tags(28))
    assert bundle.wheel_filename(chosen) == "onnxruntime-1.31.1-cp312-cp312-manylinux_2_28_x86_64.whl"


def test_package_without_a_wheel_for_the_glibc_limit_fails_with_its_name() -> None:
    package = lock_package("onnxruntime", "1.31.1", ONNXRUNTIME_WHEELS)
    with pytest.raises(bundle.BundleFailed, match=r"onnxruntime 1\.31\.1.*--glibc"):
        bundle.select_wheel(package, bundle.target_tags(17))


def test_image_extra_below_its_glibc_floor_stops_before_creating_the_bundle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "bundle"
    code, err = run_main(capsys, "--out", str(out), "--glibc", "2.17", "--extra", "image")
    assert code == bundle.EXIT_FAILED
    assert "--glibc" in err
    assert not out.exists()


def test_fetched_wheel_with_the_locked_hash_is_kept(tmp_path: Path) -> None:
    source = tmp_path / "source.whl"
    source.write_bytes(b"abc")
    target_dir = tmp_path / "wheelhouse"
    target_dir.mkdir()
    fetched = bundle.fetch_wheel(source.as_uri(), SHA256_ABC, target_dir / "a-1-py3-none-any.whl")
    assert fetched.read_bytes() == b"abc"
    assert [path.name for path in target_dir.iterdir()] == ["a-1-py3-none-any.whl"]


def test_fetched_wheel_with_a_different_hash_fails_and_leaves_nothing(tmp_path: Path) -> None:
    source = tmp_path / "source.whl"
    source.write_bytes(b"abc")
    target_dir = tmp_path / "wheelhouse"
    target_dir.mkdir()
    with pytest.raises(bundle.BundleFailed, match=SHA256_ABC):
        bundle.fetch_wheel(source.as_uri(), SHA256_EMPTY, target_dir / "a-1-py3-none-any.whl")
    assert list(target_dir.iterdir()) == []


def test_hash_list_covers_every_bundle_file_in_sha256sum_format(tmp_path: Path) -> None:
    (tmp_path / "wheelhouse").mkdir()
    (tmp_path / "wheelhouse" / "a-1-py3-none-any.whl").write_bytes(b"abc")
    (tmp_path / "requirements.txt").write_bytes(b"")
    hash_list = bundle.write_hash_list(tmp_path)
    assert hash_list.read_text(encoding="utf-8") == (
        f"{SHA256_EMPTY}  requirements.txt\n{SHA256_ABC}  wheelhouse/a-1-py3-none-any.whl\n"
    )


def test_rewriting_the_hash_list_leaves_the_old_list_out(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_bytes(b"abc")
    first = bundle.write_hash_list(tmp_path).read_text(encoding="utf-8")
    second = bundle.write_hash_list(tmp_path).read_text(encoding="utf-8")
    assert first == second == f"{SHA256_ABC}  requirements.txt\n"


def test_requirements_pin_each_wheel_with_its_file_hash(tmp_path: Path) -> None:
    project = bundle.BundledWheel("docengine", "0.0.1", tmp_path / "p.whl", SHA256_ABC, "git abc")
    dependency = bundle.BundledWheel("olefile", "0.47", tmp_path / "o.whl", SHA256_EMPTY, "uv.lock")
    text = bundle.requirements_text(project, ("hwp", "pdf"), [dependency])
    assert text == (
        f"docengine[hwp,pdf]==0.0.1 --hash=sha256:{SHA256_ABC}\nolefile==0.47 --hash=sha256:{SHA256_EMPTY}\n"
    )


def test_bundled_install_guide_matches_the_hash_list_name() -> None:
    guide = bundle.install_guide(("hwp",), "2.28")
    assert f"sha256sum -c {bundle.HASH_LIST_NAME}" in guide
    assert "--no-index --find-links wheelhouse --require-hashes -r requirements.txt" in guide


def test_compat_digest_refuses_a_missing_document(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = compat_digest.main([str(tmp_path / "missing.hwp")])
    assert code == compat_digest.EXIT_BAD_INPUT
    assert "missing.hwp" in capsys.readouterr().err


def test_sha256_of_matches_hashlib_for_a_multi_block_file(tmp_path: Path) -> None:
    content = bytes(range(256)) * 9000
    path = tmp_path / "big.bin"
    path.write_bytes(content)
    assert bundle.sha256_of(path) == hashlib.sha256(content).hexdigest()
