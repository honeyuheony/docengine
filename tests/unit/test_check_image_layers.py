import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECKER = REPO_ROOT / "deploy" / "check_image_layers.py"

#: perl-base 5.40.1-6+deb13u1 data.tar의 실제 항목 가운데 몇 개(디렉터리 포함)
PERL_BASE_DATA = [
    "./usr/",
    "./usr/bin/",
    "./usr/bin/perl",
    "./usr/lib/x86_64-linux-gnu/perl-base/",
    "./usr/lib/x86_64-linux-gnu/perl-base/strict.pm",
    "./usr/share/lintian/overrides/perl-base",
]


def tar_bytes(names: list[str], compression: str = "") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode=f"w:{compression}") as archive:
        for name in names:
            info = tarfile.TarInfo(name.rstrip("/"))
            if name.endswith("/"):
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            else:
                info.size = 1
                archive.addfile(info, io.BytesIO(b"x"))
    return buffer.getvalue()


def ar_member(name: str, payload: bytes) -> bytes:
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(payload):<10}`\n".encode("ascii")
    return header + payload + (b"\n" if len(payload) % 2 else b"")


def write_deb(path: Path, data_names: list[str]) -> Path:
    path.write_bytes(
        b"!<arch>\n"
        + ar_member("debian-binary", b"2.0\n")
        + ar_member("control.tar.xz", tar_bytes(["./control"], "xz"))
        + ar_member("data.tar.xz", tar_bytes(data_names, "xz"))
    )
    return path


def docker_save_stream(layers: list[bytes], *, listed_extra: int = 0) -> bytes:
    members: dict[str, bytes] = {"blobs/sha256/config": b'{"architecture": "amd64"}'}
    layer_names = []
    for index, layer in enumerate(layers):
        name = f"blobs/sha256/layer{index}"
        members[name] = layer
        layer_names.append(name)
    layer_names += [f"blobs/sha256/absent{index}" for index in range(listed_extra)]
    members["manifest.json"] = json.dumps([{"Config": "blobs/sha256/config", "Layers": layer_names}]).encode()
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, payload in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def run_checker(stream: bytes, deb: Path) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        [sys.executable, "-I", str(CHECKER), "--deb", str(deb)], input=stream, capture_output=True, check=False
    )
    return subprocess.CompletedProcess(
        completed.args, completed.returncode, completed.stdout.decode(), completed.stderr.decode()
    )


def test_layer_holding_a_file_listed_in_the_perl_base_deb_fails_with_its_path(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    stream = docker_save_stream(
        [
            tar_bytes(["usr/", "usr/bin/", "usr/bin/python3"]),
            tar_bytes(["usr/lib/x86_64-linux-gnu/perl-base/strict.pm"]),
        ]
    )
    checked = run_checker(stream, deb)
    assert checked.returncode == 1
    assert "blobs/sha256/layer1: usr/lib/x86_64-linux-gnu/perl-base/strict.pm" in checked.stdout


def test_layer_holding_perl_base_dpkg_records_fails_even_though_the_deb_does_not_ship_them(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    checked = run_checker(docker_save_stream([tar_bytes(["./var/lib/dpkg/info/perl-base.list"])]), deb)
    assert checked.returncode == 1
    assert "blobs/sha256/layer0: var/lib/dpkg/info/perl-base.list" in checked.stdout


def test_compressed_layer_is_read_like_a_plain_one(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    checked = run_checker(docker_save_stream([tar_bytes(["usr/bin/perl"], "gz")]), deb)
    assert checked.returncode == 1
    assert "blobs/sha256/layer0: usr/bin/perl" in checked.stdout


def test_image_whose_layers_share_only_directories_with_perl_base_passes(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    stream = docker_save_stream([tar_bytes(["usr/", "usr/bin/", "usr/bin/python3", "usr/share/doc/perl/"])])
    checked = run_checker(stream, deb)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert "1/1" in checked.stdout


def test_manifest_layer_missing_from_the_stream_stops_with_exit_code_2(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    checked = run_checker(docker_save_stream([tar_bytes(["usr/bin/python3"])], listed_extra=1), deb)
    assert checked.returncode == 2
    assert "blobs/sha256/absent0" in checked.stderr


def test_manifest_without_layers_stops_with_exit_code_2(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    checked = run_checker(docker_save_stream([]), deb)
    assert checked.returncode == 2
    assert "층이 없다" in checked.stderr


def test_missing_deb_stops_with_exit_code_2(tmp_path: Path) -> None:
    checked = run_checker(docker_save_stream([tar_bytes(["usr/bin/python3"])]), tmp_path / "absent.deb")
    assert checked.returncode == 2
    assert "absent.deb" in checked.stderr


def test_stream_that_is_not_a_tar_stops_with_exit_code_2(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    checked = run_checker(b"not a docker save stream", deb)
    assert checked.returncode == 2
    assert "docker save" in checked.stderr


def test_manifest_that_is_not_json_stops_with_exit_code_2(tmp_path: Path) -> None:
    deb = write_deb(tmp_path / "perl-base.deb", PERL_BASE_DATA)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        info = tarfile.TarInfo("manifest.json")
        info.size = 5
        archive.addfile(info, io.BytesIO(b"[{,}]"))
    checked = run_checker(buffer.getvalue(), deb)
    assert checked.returncode == 2
    assert "manifest.json" in checked.stderr


def test_deb_with_a_broken_ar_header_stops_with_exit_code_2(tmp_path: Path) -> None:
    deb = tmp_path / "perl-base.deb"
    deb.write_bytes(b"!<arch>\n" + b"data.tar.xz     " + b"x" * 44)
    checked = run_checker(docker_save_stream([tar_bytes(["usr/bin/python3"])]), deb)
    assert checked.returncode == 2
    assert "perl-base.deb" in checked.stderr
