import hashlib
import io
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import build_offline_bundle as bundle
import compat_digest

from docengine.engines.image.models import OCR_MODELS, OcrModelFile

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


def test_hwp_extra_follows_uv_lock_versions_with_pypi_packages_only() -> None:
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked_versions = {package["name"]: package["version"] for package in lock["package"]}

    packages = bundle.packages_for_target(bundle.export_lock(("hwp",)))

    names = {package["name"] for package in packages}
    assert names == {"cffi", "cryptography", "olefile", "pycparser"}
    assert all(package["version"] == locked_versions[package["name"]] for package in packages)
    assert [package["name"] for package in packages if "vcs" in package] == []


def test_every_bundled_extra_resolves_without_vcs_packages() -> None:
    available = bundle.optional_extras(REPO_ROOT / "pyproject.toml")
    extras = bundle.chosen_extras(available, available)

    packages = bundle.packages_for_target(bundle.export_lock(extras))

    assert "hwp" in extras
    assert [package["name"] for package in packages if "vcs" in package] == []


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


def local_model(tmp_path: Path, name: str, content: bytes) -> OcrModelFile:
    source = tmp_path / "served" / name
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(content)
    return OcrModelFile(name, source.as_uri(), hashlib.sha256(content).hexdigest())


def test_ocr_models_option_adds_the_image_extra(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "bundle"
    try:
        code: object = bundle.main(["--out", str(out), "--glibc", "2.17", "--ocr-models"])
    except SystemExit as stopped:
        code = stopped.code
    err = capsys.readouterr().err
    assert code == bundle.EXIT_FAILED
    # hwp만으로는 2.17에 맞는 wheel이 있다. 실패한 패키지가 image extras(numpy·onnxruntime·pillow)여야 한다
    assert err.split(": ", 1)[1].split(" ")[0] in {"numpy", "onnxruntime", "pillow"} and "--glibc" in err
    assert not out.exists()


def test_bundled_ocr_models_go_to_their_folder_and_into_the_hash_list(tmp_path: Path) -> None:
    models = [local_model(tmp_path, "det.onnx", b"abc"), local_model(tmp_path, "rec.onnx", b"")]
    out = tmp_path / "bundle"
    out.mkdir()
    entries = bundle.bundle_ocr_models(models, out)
    assert entries == [
        {"file": "ocr-models/det.onnx", "url": models[0].url, "sha256": SHA256_ABC, "bytes": 3},
        {"file": "ocr-models/rec.onnx", "url": models[1].url, "sha256": SHA256_EMPTY, "bytes": 0},
    ]
    assert bundle.write_hash_list(out).read_text(encoding="utf-8") == (
        f"{SHA256_ABC}  ocr-models/det.onnx\n{SHA256_EMPTY}  ocr-models/rec.onnx\n"
    )


def test_bundled_ocr_model_with_a_different_hash_fails_and_leaves_nothing(tmp_path: Path) -> None:
    served = local_model(tmp_path, "det.onnx", b"abc")
    out = tmp_path / "bundle"
    out.mkdir()
    with pytest.raises(bundle.BundleFailed, match=SHA256_ABC):
        bundle.bundle_ocr_models([OcrModelFile(served.name, served.url, SHA256_EMPTY)], out)
    assert list((out / "ocr-models").iterdir()) == []


def test_bundled_ocr_models_follow_the_ref_commit() -> None:
    commit = bundle.run_checked(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT).strip()
    with tempfile.TemporaryDirectory() as workdir:
        assert bundle.ref_ocr_models(commit, Path(workdir)) == list(OCR_MODELS)


def test_install_guide_with_ocr_models_sets_docengine_ocr_model_dir_to_the_bundled_folder() -> None:
    guide = bundle.install_guide(("hwp", "image"), "2.28", True)
    assert 'export DOCENGINE_OCR_MODEL_DIR="$(pwd)/ocr-models"' in guide


def test_install_guide_without_ocr_models_says_nothing_about_them() -> None:
    assert "OCR" not in bundle.install_guide(("hwp",), "2.28")


def test_skip_libreoffice_without_server_image_is_rejected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "bundle"
    code, err = run_main(capsys, "--out", str(out), "--skip-libreoffice")
    assert code == bundle.EXIT_BAD_INPUT
    assert "--server-image" in err
    assert not out.exists()


def test_libreoffice_tarball_without_server_image_or_with_skip_is_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tarball = tmp_path / "lo.tar.gz"
    tarball.write_bytes(b"abc")
    out1 = tmp_path / "b1"
    code1, err1 = run_main(capsys, "--out", str(out1), "--libreoffice-tarball", str(tarball))
    assert code1 == bundle.EXIT_BAD_INPUT
    assert "--server-image" in err1
    assert not out1.exists()

    out2 = tmp_path / "b2"
    code2, err2 = run_main(
        capsys, "--out", str(out2), "--server-image", "--skip-libreoffice", "--libreoffice-tarball", str(tarball)
    )
    assert code2 == bundle.EXIT_BAD_INPUT
    assert "--skip-libreoffice" in err2
    assert not out2.exists()


def test_server_image_option_adds_server_extras_and_validates_glibc_before_creating_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "bundle"
    code, err = run_main(capsys, "--out", str(out), "--server-image", "--glibc", "2.17")
    assert code == bundle.EXIT_FAILED
    assert err.split(": ", 1)[1].split(" ")[0] in {"numpy", "onnxruntime", "pillow"} and "--glibc" in err
    assert not out.exists()


def lo_tarball(path: Path, members: dict[str, bytes]) -> str:
    with tarfile.open(path, "w:gz") as archive:
        for name, content in members.items():
            info = tarfile.TarInfo(f"LibreOffice_26.2.6.3_Linux_x86-64_deb/{name}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return hashlib.sha256(path.read_bytes()).hexdigest()


#: 원본 tarball과 같은 배치: DEBS/의 .deb와 확장자 없는 readmes/README_en-US
LO_TARBALL_MEMBERS = {
    "readmes/README_en-US": b"readme",
    "DEBS/libreoffice26.2_26.2.6.3-3_amd64.deb": b"abc",
    "DEBS/libobasis26.2-core_26.2.6.3-3_amd64.deb": b"",
}


def test_staged_libreoffice_keeps_only_the_debs_of_the_verified_tarball(tmp_path: Path) -> None:
    source = tmp_path / "lo-src.tar.gz"
    sha256 = lo_tarball(source, LO_TARBALL_MEMBERS)
    out = tmp_path / "bundle"
    out.mkdir()
    info = bundle.stage_libreoffice_debs(out, tmp_path / "work", local_tarball=source, expected_sha256=sha256)
    assert sorted(path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file()) == [
        "libreoffice/DEBS/libobasis26.2-core_26.2.6.3-3_amd64.deb",
        "libreoffice/DEBS/libreoffice26.2_26.2.6.3-3_amd64.deb",
    ]
    assert info["debs"] == [
        {"file": "libreoffice/DEBS/libobasis26.2-core_26.2.6.3-3_amd64.deb", "sha256": SHA256_EMPTY, "bytes": 0},
        {"file": "libreoffice/DEBS/libreoffice26.2_26.2.6.3-3_amd64.deb", "sha256": SHA256_ABC, "bytes": 3},
    ]


def test_staged_libreoffice_records_the_source_tarball_name_and_hash(tmp_path: Path) -> None:
    source = tmp_path / "lo-src.tar.gz"
    sha256 = lo_tarball(source, LO_TARBALL_MEMBERS)
    out = tmp_path / "bundle"
    out.mkdir()
    info = bundle.stage_libreoffice_debs(out, tmp_path / "work", local_tarball=source, expected_sha256=sha256)
    assert info["source_tarball"] == {
        "name": bundle.LIBREOFFICE_TARBALL_NAME,
        "sha256": sha256,
        "bytes": source.stat().st_size,
        "origin": "local lo-src.tar.gz",
    }


def test_staged_libreoffice_debs_go_into_the_hash_list(tmp_path: Path) -> None:
    source = tmp_path / "lo-src.tar.gz"
    sha256 = lo_tarball(source, LO_TARBALL_MEMBERS)
    out = tmp_path / "bundle"
    out.mkdir()
    bundle.stage_libreoffice_debs(out, tmp_path / "work", local_tarball=source, expected_sha256=sha256)
    assert bundle.write_hash_list(out).read_text(encoding="utf-8") == (
        f"{SHA256_EMPTY}  libreoffice/DEBS/libobasis26.2-core_26.2.6.3-3_amd64.deb\n"
        f"{SHA256_ABC}  libreoffice/DEBS/libreoffice26.2_26.2.6.3-3_amd64.deb\n"
    )


def test_staged_libreoffice_with_a_different_tarball_hash_fails_and_leaves_nothing(tmp_path: Path) -> None:
    source = tmp_path / "lo-src.tar.gz"
    sha256 = lo_tarball(source, LO_TARBALL_MEMBERS)
    out = tmp_path / "bundle"
    out.mkdir()
    with pytest.raises(bundle.BundleFailed, match=sha256):
        bundle.stage_libreoffice_debs(out, tmp_path / "work", local_tarball=source, expected_sha256=SHA256_EMPTY)
    assert [path for path in out.rglob("*") if path.is_file()] == []


def test_staged_libreoffice_downloads_the_tarball_and_verifies_its_hash(tmp_path: Path) -> None:
    source = tmp_path / "served.tar.gz"
    sha256 = lo_tarball(source, LO_TARBALL_MEMBERS)
    out = tmp_path / "bundle"
    out.mkdir()
    info = bundle.stage_libreoffice_debs(out, tmp_path / "work", url=source.as_uri(), expected_sha256=sha256)
    assert info["source_tarball"]["origin"] == source.as_uri()
    assert len(info["debs"]) == 2

    out_bad = tmp_path / "bundle-bad"
    out_bad.mkdir()
    with pytest.raises(bundle.BundleFailed, match=sha256):
        bundle.stage_libreoffice_debs(out_bad, tmp_path / "work-bad", url=source.as_uri(), expected_sha256=SHA256_EMPTY)
    assert [path for path in out_bad.rglob("*") if path.is_file()] == []


def test_staged_libreoffice_fails_when_the_tarball_has_no_debs(tmp_path: Path) -> None:
    source = tmp_path / "lo-src.tar.gz"
    sha256 = lo_tarball(source, {"readmes/README_en-US": b"readme"})
    out = tmp_path / "bundle"
    out.mkdir()
    with pytest.raises(bundle.BundleFailed, match="DEBS"):
        bundle.stage_libreoffice_debs(out, tmp_path / "work", local_tarball=source, expected_sha256=sha256)


def test_download_apt_packages_invokes_docker_and_hashes_downloaded_debs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[list[str]] = []

    def fake_run(command: list[str], cwd: Path) -> str:
        recorded.append(list(command))
        mount_arg = command[command.index("-v") + 1]
        host_dir = Path(mount_arg.split(":", 1)[0])
        (host_dir / "tini_0.19.0_amd64.deb").write_bytes(b"abc")
        return ""

    monkeypatch.setattr(bundle, "run_checked", fake_run)
    dest = tmp_path / "apt" / "init"
    entries = bundle.download_apt_packages(("tini",), dest, out_root=tmp_path, base_image="python:3.12-slim")

    assert len(recorded) == 1
    cmd = recorded[0]
    assert cmd[:3] == ["docker", "run", "--rm"]
    assert "python:3.12-slim" in cmd
    assert "--download-only" in cmd[-1] and "--no-install-recommends" in cmd[-1] and "tini" in cmd[-1]
    assert entries == [{"file": "apt/init/tini_0.19.0_amd64.deb", "sha256": SHA256_ABC, "bytes": 3}]


def test_download_apt_packages_fails_when_no_deb_files_are_produced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bundle, "run_checked", lambda command, cwd: "")
    with pytest.raises(bundle.BundleFailed, match="deb"):
        bundle.download_apt_packages(("tini",), tmp_path / "apt" / "init", out_root=tmp_path)


def test_copy_deploy_files_copies_dockerfile_entrypoint_and_healthcheck(tmp_path: Path) -> None:
    out = tmp_path / "bundle"
    out.mkdir()
    copied = bundle.copy_deploy_files(out)
    assert copied == ["Dockerfile", "entrypoint.sh", "healthcheck.py"]
    for name in copied:
        assert (out / name).is_file()


def test_install_guide_for_server_image_documents_offline_docker_build() -> None:
    guide = bundle.install_guide(
        bundle.SERVER_IMAGE_EXTRAS,
        "2.28",
        with_ocr_models=True,
        server_image=True,
        include_libreoffice=True,
    )
    assert "docker build --network none" in guide
    assert "INCLUDE_LIBREOFFICE" in guide
    assert "INCLUDE_OCR_MODELS" in guide
    assert f"sha256sum -c {bundle.HASH_LIST_NAME}" in guide


def fake_apt_download(recorded: list[list[str]], filenames: list[str]) -> Any:
    def fake_run(command: list[str], cwd: Path) -> str:
        recorded.append(list(command))
        host_dir = Path(command[command.index("-v") + 1].split(":", 1)[0])
        for filename in filenames:
            (host_dir / filename).write_bytes(b"abc")
        return ""

    return fake_run


def test_download_apt_packages_asks_apt_to_reinstall_only_when_requested(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[list[str]] = []
    monkeypatch.setattr(bundle, "run_checked", fake_apt_download(recorded, ["tini_0.19.0_amd64.deb"]))
    bundle.download_apt_packages(("tini",), tmp_path / "plain", out_root=tmp_path)
    bundle.download_apt_packages(("perl-base",), tmp_path / "again", out_root=tmp_path, reinstall=True)
    assert "--reinstall" not in recorded[0][-1]
    assert "--download-only --reinstall" in recorded[1][-1] and " perl-base " in recorded[1][-1]


def test_bundled_perl_base_records_its_debian_version_and_file_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[list[str]] = []
    deb_name = "perl-base_5.40.1-6+deb13u1_amd64.deb"
    monkeypatch.setattr(bundle, "run_checked", fake_apt_download(recorded, [deb_name]))
    entry = bundle.bundle_perl_base(tmp_path, base_image="python:3.12-slim")
    assert "python:3.12-slim" in recorded[0] and "--reinstall" in recorded[0][-1]
    assert entry == {
        "package": "perl-base",
        "version": "5.40.1-6+deb13u1",
        "file": f"apt/perl/{deb_name}",
        "sha256": SHA256_ABC,
        "bytes": 3,
    }


def test_bundled_perl_base_version_restores_the_epoch_apt_writes_as_percent_3a(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bundle, "run_checked", fake_apt_download([], ["perl-base_1%3a5.40.1-7_amd64.deb"]))
    assert bundle.bundle_perl_base(tmp_path)["version"] == "1:5.40.1-7"


@pytest.mark.parametrize(
    "filenames",
    [
        ["perl-base_5.40.1-6+deb13u1_amd64.deb", "zlib1g_1.3.1-1_amd64.deb"],
        ["perl_5.40.1-6+deb13u1_amd64.deb"],
    ],
)
def test_bundled_perl_base_fails_unless_apt_gave_exactly_the_perl_base_deb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filenames: list[str]
) -> None:
    monkeypatch.setattr(bundle, "run_checked", fake_apt_download([], filenames))
    with pytest.raises(bundle.BundleFailed, match="perl-base"):
        bundle.bundle_perl_base(tmp_path)


def test_install_guide_for_server_image_shows_how_to_pass_a_perl_free_base_image() -> None:
    guide = bundle.install_guide(bundle.SERVER_IMAGE_EXTRAS, "2.28", server_image=True, include_libreoffice=True)
    assert "--build-arg BASE_IMAGE=" in guide
    assert f"{bundle.PERL_DEB_FOLDER}/" in guide


def test_libreoffice_runtime_packages_leave_out_system_libxml2() -> None:
    assert "libxml2" not in bundle.LIBREOFFICE_APT_PACKAGES


def test_libreoffice_debs_fail_when_apt_pulls_system_libxml2_in_as_a_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    filenames = ["libcairo2_1.18.4-1+b1_amd64.deb", "libxml2_2.12.7+dfsg+really2.9.14-2.1+deb13u3_amd64.deb"]
    monkeypatch.setattr(bundle, "run_checked", fake_apt_download([], filenames))
    with pytest.raises(bundle.BundleFailed, match="libxml2_2.12.7"):
        bundle.download_libreoffice_runtime_debs(tmp_path)


def test_libreoffice_debs_keep_packages_whose_names_only_start_with_libxml2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bundle, "run_checked", fake_apt_download([], ["libxml2-utils_2.9.14_amd64.deb"]))
    entries = bundle.download_libreoffice_runtime_debs(tmp_path)
    assert [entry["file"] for entry in entries] == ["apt/libreoffice/libxml2-utils_2.9.14_amd64.deb"]


def test_hash_list_file_name_carries_a_txt_extension(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_bytes(b"abc")
    assert bundle.write_hash_list(tmp_path).name == "SHA256SUMS.txt"


def fake_server_bundle_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lo_extra_files: list[str]) -> Path:
    """wheel·apt·LibreOffice 받기를 가짜로 바꾼다. lo_extra_files는 LibreOffice를 담을 때 묶음에 더 남길 파일이다."""
    apt_debs = {
        "init": "tini_0.19.0-3+b8_amd64.deb",
        "perl": "perl-base_5.40.1-6+deb13u1_amd64.deb",
        "libreoffice": "libcairo2_1.18.4-1+b1_amd64.deb",
    }

    def fake_docker_apt(command: list[str], cwd: Path) -> str:
        host_dir = Path(command[command.index("-v") + 1].split(":", 1)[0])
        (host_dir / apt_debs[host_dir.name]).write_bytes(b"abc")
        return ""

    def fake_project_wheel(ref: str, workdir: Path, out_dir: Path) -> tuple[Path, str]:
        path = out_dir / "docengine-0.0.6-py3-none-any.whl"
        path.write_bytes(b"abc")
        return path, "0" * 40

    source = tmp_path / "lo-src.tar.gz"
    sha256 = lo_tarball(source, LO_TARBALL_MEMBERS)
    real_stage = bundle.stage_libreoffice_debs

    def stage_with_test_hash(out: Path, workdir: Path, *, local_tarball: Path | None = None) -> dict[str, Any]:
        staged = real_stage(out, workdir, local_tarball=local_tarball, expected_sha256=sha256)
        for name in lo_extra_files:
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(b"readme")
        return staged

    monkeypatch.setattr(bundle, "export_lock", lambda extras: [])
    monkeypatch.setattr(bundle, "build_project_wheel", fake_project_wheel)
    monkeypatch.setattr(bundle, "run_checked", fake_docker_apt)
    monkeypatch.setattr(bundle, "stage_libreoffice_debs", stage_with_test_hash)
    return source


def build_server_bundle(out: Path, source: Path) -> dict[str, Any]:
    return bundle.build_bundle(
        out, bundle.SERVER_IMAGE_EXTRAS, "2.28", "HEAD", False, server_image=True, libreoffice_tarball=source
    )


def test_finished_server_bundle_has_no_file_without_an_extension_but_the_dockerfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = fake_server_bundle_sources(tmp_path, monkeypatch, [])
    out = tmp_path / "bundle"
    build_server_bundle(out, source)
    files = sorted(path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file())
    assert [name for name in files if Path(name).suffix == ""] == ["Dockerfile"]
    assert "SHA256SUMS.txt" in files and "libreoffice/DEBS/libreoffice26.2_26.2.6.3-3_amd64.deb" in files


def test_server_bundle_fails_when_a_file_without_an_extension_is_left_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = fake_server_bundle_sources(tmp_path, monkeypatch, ["libreoffice/readmes/README_en-US"])
    with pytest.raises(bundle.BundleFailed, match="libreoffice/readmes/README_en-US"):
        build_server_bundle(tmp_path / "bundle", source)


def test_files_without_an_extension_allow_only_the_top_level_dockerfile(tmp_path: Path) -> None:
    for name in (
        "Dockerfile",
        "apt/Dockerfile",
        ".hidden",
        "SHA256SUMS",
        "SHA256SUMS.txt",
        "apt/init/tini_0.19_amd64.deb",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"")
    assert bundle.files_without_extension(tmp_path) == [".hidden", "SHA256SUMS", "apt/Dockerfile"]
