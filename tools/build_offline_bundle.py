"""인터넷 없는 리눅스 x86_64·CPython 3.12 기계에 docengine을 설치할 묶음(wheel·해시 목록·설치 안내)을 만든다.

버전과 해시는 uv.lock을 따른다. 종료 코드: 0 성공, 1 받기·빌드·대조 실패, 2 잘못된 입력.
"""

import argparse
import hashlib
import io
import json
import os
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from packaging.markers import Marker
from packaging.tags import Tag, compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

from docengine.engines.image.fetch_models import FetchFailed, fetch_models
from docengine.engines.image.models import MODEL_DIR_ENV, OcrModelFile

REPO_ROOT = Path(__file__).resolve().parents[1]
DIGEST_SCRIPT = REPO_ROOT / "tools" / "compat_digest.py"
PROJECT_NAME = "docengine"
TARGET_PYTHON = (3, 12)
#: 호환 계층(docparse)이 hwp를 읽는 데 필요한 extras. 늘 넣는다.
REQUIRED_EXTRAS = ("hwp",)
#: 배포물에 넣지 않는 extras와 그 이유
REFUSED_EXTRAS = {"bench": "점수판 전용(pymupdf AGPL·playwright)이라 배포물에 넣지 않는다(REQ-NFR-045)"}
#: manylinux_2_28은 RHEL 8·Debian 10 이후의 glibc다. image extras의 onnxruntime이 이보다 낮은 wheel을 내지 않는다(uv.lock 1.31.1)
DEFAULT_GLIBC = "2.28"
#: PEP 600 이전 이름은 같은 glibc의 새 이름과 같은 플랫폼이다
LEGACY_MANYLINUX = {17: "manylinux2014", 12: "manylinux2010", 5: "manylinux1"}
HASH_LIST_NAME = "SHA256SUMS.txt"
#: 반입 검사 정책은 확장자 없는 파일을 막는다. 빌드 파일 Dockerfile(묶음 최상위)만 예외다
EXTENSIONLESS_ALLOWED = ("Dockerfile",)
#: --ocr-models로 받은 모델을 두는 묶음 안 폴더
OCR_MODEL_FOLDER = "ocr-models"
#: OCR을 돌리는 onnxruntime·numpy·pillow가 든 extras. --ocr-models를 주면 함께 넣는다
OCR_EXTRA = "image"
#: --ref 커밋에서 OCR 모델의 URL·SHA-256을 읽을 파일
OCR_MODELS_SOURCE = Path("src/docengine/engines/image/models.py")
#: 검증 안 됨: 응답이 멈췄을 때 끝내려는 값이다. 느린 망에서 잰 적은 없다
DOWNLOAD_TIMEOUT_SECONDS = 120
#: --server-image 묶음에 늘 넣는 extras(점수판 전용 bench 제외)
SERVER_IMAGE_EXTRAS = ("hwp", "md", "pdf", "image", "server")
#: 오프라인 컨테이너 이미지의 기본 기반 이미지(Debian 13, glibc 2.41)
DEFAULT_BASE_IMAGE = "python:3.12-slim"
#: PID 1 init 패키지(신호 전달·좀비 회수)
INIT_APT_PACKAGES = ("tini",)
#: perl을 뺀 기반 이미지에서 .deb 설치 스크립트(debconf)가 부르는 perl을 빌드 중에만 되살릴 패키지
PERL_BASE_PACKAGE = "perl-base"
PERL_DEB_FOLDER = "apt/perl"
#: TDF 공식 LibreOffice 26.2.6.3 deb tarball(tools/m0/libreoffice/Dockerfile과 같은 출처·판)
LIBREOFFICE_VERSION = "26.2.6.3"
LIBREOFFICE_TARBALL_NAME = f"LibreOffice_{LIBREOFFICE_VERSION}_Linux_x86-64_deb.tar.gz"
LIBREOFFICE_URL = (
    f"https://downloadarchive.documentfoundation.org/libreoffice/old/"
    f"{LIBREOFFICE_VERSION}/deb/x86_64/{LIBREOFFICE_TARBALL_NAME}"
)
LIBREOFFICE_SHA256 = "fd0e8f8f2408dd2e5b90286e60f3f97cf566ba441cd48cfc5bcc68067303e0bc"
#: tarball 안 <최상위>/DEBS/*.deb만 풀어 두는 묶음 안 폴더. 나머지(readmes/ 등)는 담지 않는다
LIBREOFFICE_DEB_FOLDER = "libreoffice/DEBS"
#: Debian 13(python:3.12-slim)에서 LibreOffice 26.2.6.3 실행에 필요한 공유 라이브러리
LIBREOFFICE_APT_PACKAGES = (
    "fontconfig",
    "libxinerama1",
    "libdbus-1-3",
    "libcairo2",
    "libcups2t64",
    "libsm6",
    "libice6",
    "libxrender1",
    "libxext6",
    "libx11-xcb1",
    "libnss3",
    "libglib2.0-0t64",
)
#: 반입 검사 정책이 막는 Debian 13 시스템 libxml2. LibreOffice 26.2.6.3은 program/libxml2.so.16을 내장한다
REFUSED_APT_PACKAGES = ("libxml2",)
#: tools/m0/libreoffice/Dockerfile과 같은 글꼴 패키지 목록
FONT_APT_PACKAGES = (
    "fonts-noto-cjk",
    "fonts-nanum",
    "fonts-liberation2",
    "fonts-crosextra-carlito",
    "fonts-crosextra-caladea",
    "fonts-dejavu-core",
)
DEPLOY_DIR = REPO_ROOT / "deploy"
DEPLOY_BUILD_FILES = ("Dockerfile", "entrypoint.sh", "healthcheck.py")
LIBREOFFICE_DOWNLOAD_RETRIES = 4

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BAD_INPUT = 2


class BadInput(Exception):
    """종료 코드 2로 끝나는 잘못된 입력."""


class BundleFailed(Exception):
    """종료 코드 1로 끝나는 받기·빌드·대조 실패."""


@dataclass(frozen=True)
class BundledWheel:
    name: str
    version: str
    path: Path
    sha256: str
    #: "uv.lock" 또는 빌드한 원본("git <커밋>")
    origin: str


def optional_extras(pyproject: Path) -> tuple[str, ...]:
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["optional-dependencies"]
    return tuple(name for name in declared if name not in REQUIRED_EXTRAS and name not in REFUSED_EXTRAS)


def chosen_extras(requested: Iterable[str], available: Sequence[str]) -> tuple[str, ...]:
    extras = list(REQUIRED_EXTRAS)
    for name in requested:
        if name in REFUSED_EXTRAS:
            raise BadInput(f"extras {name}은 넣을 수 없다: {REFUSED_EXTRAS[name]}")
        if name not in available and name not in REQUIRED_EXTRAS:
            raise BadInput(f"모르는 extras {name}이다. 고를 수 있는 것: {', '.join(available)}")
        if name not in extras:
            extras.append(name)
    return tuple(extras)


def glibc_minor(text: str) -> int:
    match = re.fullmatch(r"2\.(\d+)", text)
    if match is None or int(match.group(1)) < 5:
        raise BadInput(f"--glibc는 2.5 이상의 '2.<숫자>' 꼴이어야 한다: {text!r}")
    return int(match.group(1))


def target_platforms(max_glibc_minor: int) -> list[str]:
    platforms = []
    for minor in range(max_glibc_minor, 4, -1):
        platforms.append(f"manylinux_2_{minor}_x86_64")
        if minor in LEGACY_MANYLINUX:
            platforms.append(f"{LEGACY_MANYLINUX[minor]}_x86_64")
    return platforms


def target_tags(max_glibc_minor: int) -> list[Tag]:
    """앞일수록 먼저 고른다. 버전이 높은 CPython 태그가 먼저이고, 같은 태그 안에서는 glibc가 높은 쪽이 먼저다."""
    platforms = target_platforms(max_glibc_minor)
    interpreter = f"cp{TARGET_PYTHON[0]}{TARGET_PYTHON[1]}"
    return [
        *cpython_tags(TARGET_PYTHON, abis=[interpreter], platforms=platforms),
        *compatible_tags(TARGET_PYTHON, interpreter, platforms),
    ]


def target_environment() -> dict[str, str]:
    # 패치 버전은 모르므로 3.12.0으로 둔다. python_full_version으로 패치 버전을 가르는 표식은 가장 낮은 버전으로 판정한다.
    version = f"{TARGET_PYTHON[0]}.{TARGET_PYTHON[1]}"
    return {
        "implementation_name": "cpython",
        "implementation_version": f"{version}.0",
        "os_name": "posix",
        "platform_machine": "x86_64",
        "platform_python_implementation": "CPython",
        "platform_release": "",
        "platform_system": "Linux",
        "platform_version": "",
        "python_full_version": f"{version}.0",
        "python_version": version,
        "sys_platform": "linux",
    }


def export_lock(extras: Sequence[str]) -> list[dict[str, Any]]:
    """uv.lock이 pyproject.toml과 어긋나면 uv가 거절한다(--locked)."""
    command = ["uv", "export", "--locked", "--no-dev", "--no-emit-project", "--format", "pylock.toml"]
    for name in extras:
        command += ["--extra", name]
    completed = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise BundleFailed(f"uv export가 종료 코드 {completed.returncode}로 끝났다: {completed.stderr.strip()}")
    packages: list[dict[str, Any]] = tomllib.loads(completed.stdout)["packages"]
    return packages


def packages_for_target(packages: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    environment = target_environment()
    return [
        package for package in packages if "marker" not in package or Marker(package["marker"]).evaluate(environment)
    ]


def wheel_filename(wheel: dict[str, Any]) -> str:
    url: str = wheel["url"]
    return url.rsplit("/", 1)[-1]


def select_wheel(package: dict[str, Any], tags: Sequence[Tag]) -> dict[str, Any]:
    rank = {tag: index for index, tag in enumerate(tags)}
    best: tuple[int, dict[str, Any]] | None = None
    for wheel in package.get("wheels", []):
        wheel_tags = parse_wheel_filename(wheel_filename(wheel))[3]
        ranks = [rank[tag] for tag in wheel_tags if tag in rank]
        if ranks and (best is None or min(ranks) < best[0]):
            best = (min(ranks), wheel)
    if best is None:
        raise BundleFailed(
            f"{package['name']} {package['version']}에 대상(CPython 3.12, 리눅스 x86_64, glibc 상한)에 맞는 wheel이 "
            "uv.lock에 없다. --glibc를 올리거나 그 extras를 빼야 한다"
        )
    return best[1]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_wheel(url: str, expected_sha256: str, destination: Path) -> Path:
    """받은 바이트의 SHA-256이 uv.lock과 다르면 파일을 남기지 않고 실패한다."""
    partial = destination.with_name(destination.name + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response, partial.open("wb") as stream:
        for block in iter(lambda: response.read(1 << 20), b""):
            digest.update(block)
            stream.write(block)
    if digest.hexdigest() != expected_sha256:
        partial.unlink()
        raise BundleFailed(f"{url}의 SHA-256 {digest.hexdigest()}이 uv.lock의 {expected_sha256}과 다르다")
    partial.replace(destination)
    return destination


def run_checked(command: Sequence[str], cwd: Path) -> str:
    completed = subprocess.run(list(command), cwd=cwd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise BundleFailed(
            f"{' '.join(command)}가 종료 코드 {completed.returncode}로 끝났다: {completed.stderr.strip()}"
        )
    return completed.stdout


def build_wheel(source: Path, out_dir: Path, name: str, version: str) -> Path:
    # uv build는 출력 폴더에 .gitignore를 함께 쓰므로 원본 옆 폴더에 빌드하고 wheel만 옮긴다.
    build_dir = source.with_name(source.name + "-dist")
    run_checked(["uv", "build", "--wheel", "--out-dir", str(build_dir), str(source)], cwd=source)
    built = sorted(build_dir.glob("*.whl"))
    if len(built) != 1:
        raise BundleFailed(f"{source}에서 wheel이 하나 나와야 하는데 {len(built)}개 나왔다")
    built_name, built_version, _, _ = parse_wheel_filename(built[0].name)
    if built_name != canonicalize_name(name) or str(built_version) != version:
        raise BundleFailed(f"{built[0].name}은 기대한 {name} {version}이 아니다")
    return built[0].replace(out_dir / built[0].name)


def build_project_wheel(ref: str, workdir: Path, out_dir: Path) -> tuple[Path, str]:
    """작업 트리의 커밋하지 않은 변경이 섞이지 않게 커밋을 git archive로 풀어 빌드한다."""
    commit = run_checked(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=REPO_ROOT).strip()
    archive = subprocess.run(
        ["git", "archive", "--format=tar", commit], cwd=REPO_ROOT, capture_output=True, check=False
    )
    if archive.returncode != 0:
        raise BundleFailed(f"git archive {commit}가 실패했다: {archive.stderr.decode(errors='replace').strip()}")
    source = workdir / f"{PROJECT_NAME}-{commit[:12]}"
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(source, filter="data")
    version = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    return build_wheel(source, out_dir, PROJECT_NAME, version), commit


def build_git_wheel(package: dict[str, Any], workdir: Path, out_dir: Path) -> Path:
    vcs = package["vcs"]
    commit = vcs["commit-id"]
    source = workdir / f"{package['name']}-{commit[:12]}"
    source.mkdir()
    run_checked(["git", "init", "--quiet"], cwd=source)
    run_checked(["git", "fetch", "--quiet", "--depth", "1", vcs["url"], commit], cwd=source)
    run_checked(["git", "checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=source)
    fetched = run_checked(["git", "rev-parse", "HEAD"], cwd=source).strip()
    if fetched != commit:
        raise BundleFailed(f"{vcs['url']}에서 받은 커밋 {fetched}이 uv.lock의 {commit}과 다르다")
    return build_wheel(source, out_dir, package["name"], package["version"])


def ref_ocr_models(commit: str, workdir: Path) -> list[OcrModelFile]:
    """묶음의 docengine wheel은 자기 models.py의 SHA-256으로 모델을 대조하므로 checkout이 아니라 --ref 커밋의 값을 쓴다."""
    source = workdir / f"ocr-models-{commit[:12]}.py"
    source.write_text(
        run_checked(["git", "show", f"{commit}:{OCR_MODELS_SOURCE.as_posix()}"], cwd=REPO_ROOT), encoding="utf-8"
    )
    declared = runpy.run_path(str(source))
    return [OcrModelFile(model.name, model.url, model.sha256) for model in declared["OCR_MODELS"]]


def bundle_ocr_models(models: Sequence[OcrModelFile], out: Path) -> list[dict[str, Any]]:
    try:
        fetched = fetch_models(out / OCR_MODEL_FOLDER, models)
    except FetchFailed as error:
        raise BundleFailed(str(error)) from error
    return [
        {
            "file": item.path.relative_to(out).as_posix(),
            "url": model.url,
            "sha256": model.sha256,
            "bytes": item.path.stat().st_size,
        }
        for model, item in zip(models, fetched, strict=True)
    ]


def fetch_libreoffice_tarball(
    destination: Path,
    *,
    local_tarball: Path | None = None,
    url: str = LIBREOFFICE_URL,
    expected_sha256: str = LIBREOFFICE_SHA256,
) -> str:
    """LibreOffice deb tarball을 destination에 두고 고정 SHA-256과 대조한다. 다르면 파일을 남기지 않는다. 출처를 돌려준다."""
    if local_tarball is not None:
        partial = destination.with_name(destination.name + ".part")
        shutil.copyfile(local_tarball, partial)
        actual = sha256_of(partial)
        if actual != expected_sha256:
            partial.unlink()
            raise BundleFailed(
                f"{local_tarball}의 SHA-256 {actual}이 고정된 LibreOffice 해시 {expected_sha256}과 다르다"
            )
        partial.replace(destination)
        return f"local {local_tarball.name}"
    last_error: Exception | None = None
    for attempt in range(1, LIBREOFFICE_DOWNLOAD_RETRIES + 1):
        try:
            fetch_wheel(url, expected_sha256, destination)
            return url
        except (urllib.error.URLError, OSError) as error:
            last_error = error
            partial = destination.with_name(destination.name + ".part")
            if partial.exists():
                partial.unlink()
            if attempt < LIBREOFFICE_DOWNLOAD_RETRIES:
                time.sleep(min(5 * attempt, 15))
    raise BundleFailed(f"{url} 받기가 {LIBREOFFICE_DOWNLOAD_RETRIES}회 실패했다: {last_error}") from last_error


def unpack_libreoffice_debs(tarball: Path, out: Path) -> list[dict[str, Any]]:
    destination = out / LIBREOFFICE_DEB_FOLDER
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, mode="r:gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if member.isfile() and len(parts) == 3 and parts[1] == "DEBS" and parts[2].endswith(".deb"):
                source = archive.extractfile(member)
                if source is None:
                    raise BundleFailed(f"{tarball.name}의 {member.name}을 읽지 못했다")
                with source, (destination / parts[2]).open("wb") as target:
                    shutil.copyfileobj(source, target)
    debs = sorted(destination.glob("*.deb"))
    if not debs:
        raise BundleFailed(f"{tarball.name}에 <최상위>/DEBS/*.deb가 없다")
    return [
        {"file": path.relative_to(out).as_posix(), "sha256": sha256_of(path), "bytes": path.stat().st_size}
        for path in debs
    ]


def stage_libreoffice_debs(
    out: Path,
    workdir: Path,
    *,
    local_tarball: Path | None = None,
    url: str = LIBREOFFICE_URL,
    expected_sha256: str = LIBREOFFICE_SHA256,
) -> dict[str, Any]:
    """LibreOffice 26.2.6.3 tarball을 workdir에 받아 고정 SHA-256과 대조하고 그 안의 .deb만 묶음에 담는다."""
    workdir.mkdir(parents=True, exist_ok=True)
    tarball = workdir / LIBREOFFICE_TARBALL_NAME
    origin = fetch_libreoffice_tarball(tarball, local_tarball=local_tarball, url=url, expected_sha256=expected_sha256)
    return {
        "source_tarball": {
            "name": LIBREOFFICE_TARBALL_NAME,
            "sha256": expected_sha256,
            "bytes": tarball.stat().st_size,
            "origin": origin,
        },
        "debs": unpack_libreoffice_debs(tarball, out),
    }


def download_apt_packages(
    packages: Sequence[str],
    destination: Path,
    *,
    out_root: Path,
    base_image: str = DEFAULT_BASE_IMAGE,
    reinstall: bool = False,
) -> list[dict[str, Any]]:
    """기반 이미지(python:3.12-slim)와 같은 Debian 판의 .deb와 전이 의존을 받는다. 기반에 이미 깔린 패키지는 reinstall로 받는다."""
    destination.mkdir(parents=True, exist_ok=True)
    pkg_args = " ".join(shlex.quote(pkg) for pkg in packages)
    chown_clause = f" && chown -R {os.getuid()}:{os.getgid()} /out" if hasattr(os, "getuid") else ""
    reinstall_flag = " --reinstall" if reinstall else ""
    script = (
        "set -eu; apt-get update -qq "
        f"&& apt-get install -y --download-only{reinstall_flag} --no-install-recommends "
        f"-o Dir::Cache::archives=/out {pkg_args} "
        f"&& rm -rf /out/partial /out/lock{chown_clause}"
    )
    run_checked(
        ["docker", "run", "--rm", "-v", f"{destination.resolve()}:/out", base_image, "sh", "-c", script],
        cwd=REPO_ROOT,
    )
    debs = sorted(destination.glob("*.deb"))
    if not debs:
        raise BundleFailed(f"{base_image}에서 {packages}용 .deb 파일을 받지 못했다")
    return [
        {
            "file": path.relative_to(out_root).as_posix(),
            "sha256": sha256_of(path),
            "bytes": path.stat().st_size,
        }
        for path in debs
    ]


def download_libreoffice_runtime_debs(out: Path, base_image: str = DEFAULT_BASE_IMAGE) -> list[dict[str, Any]]:
    """LibreOffice 런타임·글꼴 .deb를 받는다. 전이 의존으로 반입 금지 패키지가 끌려오면 실패한다."""
    debs = download_apt_packages(
        (*LIBREOFFICE_APT_PACKAGES, *FONT_APT_PACKAGES),
        out / "apt" / "libreoffice",
        out_root=out,
        base_image=base_image,
    )
    refused = [entry["file"] for entry in debs if Path(entry["file"]).name.split("_")[0] in REFUSED_APT_PACKAGES]
    if refused:
        raise BundleFailed(
            f"{base_image}의 apt가 반입 금지 패키지를 의존으로 끌어왔다: {', '.join(refused)}. 그 패키지를 부른 항목을 목록에서 빼야 한다"
        )
    return debs


def bundle_perl_base(out: Path, base_image: str = DEFAULT_BASE_IMAGE) -> dict[str, Any]:
    """기반 이미지의 apt 저장소가 지금 내는 perl-base 버전을 받아 그 버전과 SHA-256을 묶음에 고정한다."""
    debs = download_apt_packages(
        (PERL_BASE_PACKAGE,), out / PERL_DEB_FOLDER, out_root=out, base_image=base_image, reinstall=True
    )
    if len(debs) != 1 or not Path(debs[0]["file"]).name.startswith(f"{PERL_BASE_PACKAGE}_"):
        raise BundleFailed(f"{base_image}에서 {PERL_BASE_PACKAGE} .deb 하나만 받아야 하는데 {debs}를 받았다")
    # apt는 받은 파일 이름을 <이름>_<버전>_<아키텍처>.deb로 짓고 버전의 epoch 콜론을 %3a로 적는다.
    version = urllib.parse.unquote(Path(debs[0]["file"]).name.split("_")[1])
    return {"package": PERL_BASE_PACKAGE, "version": version, **debs[0]}


def copy_deploy_files(out: Path, deploy_dir: Path = DEPLOY_DIR) -> list[str]:
    copied: list[str] = []
    for name in DEPLOY_BUILD_FILES:
        source = deploy_dir / name
        if not source.is_file():
            raise BundleFailed(f"배포 빌드 파일이 없다: {source}")
        target = out / name
        shutil.copyfile(source, target)
        shutil.copymode(source, target)
        copied.append(name)
    return copied


def requirements_text(project: BundledWheel, extras: Sequence[str], dependencies: Sequence[BundledWheel]) -> str:
    lines = [f"{project.name}[{','.join(extras)}]=={project.version} --hash=sha256:{project.sha256}"]
    lines += [f"{wheel.name}=={wheel.version} --hash=sha256:{wheel.sha256}" for wheel in dependencies]
    return "\n".join(lines) + "\n"


def write_hash_list(bundle: Path) -> Path:
    """sha256sum -c로 대조할 수 있는 꼴로 묶음 안 모든 파일(목록 자신 제외)을 적는다."""
    hash_list = bundle / HASH_LIST_NAME
    files = sorted(path for path in bundle.rglob("*") if path.is_file() and path != hash_list)
    hash_list.write_text(
        "".join(f"{sha256_of(path)}  {path.relative_to(bundle).as_posix()}\n" for path in files), encoding="utf-8"
    )
    return hash_list


def files_without_extension(bundle: Path) -> list[str]:
    """묶음 폴더 파일 가운데 이름에 확장자가 없는 것(최상위 Dockerfile 제외). .whl·.deb 같은 압축 파일 내부는 보지 않는다."""
    names = sorted(path.relative_to(bundle).as_posix() for path in bundle.rglob("*") if path.is_file())
    return [name for name in names if PurePosixPath(name).suffix == "" and name not in EXTENSIONLESS_ALLOWED]


def install_guide(
    extras: Sequence[str],
    glibc: str,
    with_ocr_models: bool = False,
    *,
    server_image: bool = False,
    include_libreoffice: bool = False,
) -> str:
    return f"""# docengine 오프라인 설치 묶음

대상: CPython 3.12, 리눅스 x86_64, glibc {glibc} 이상. 넣은 extras: {", ".join(extras)}.

1. 묶음이 온전한지 대조한다: `sha256sum -c {HASH_LIST_NAME}`
2. 새 가상환경에 묶음 안의 wheel로만 설치한다.

   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install --no-index --find-links wheelhouse --require-hashes -r requirements.txt
   ```

3. 호환 계층을 확인한다: `.venv/bin/python compat_digest.py <hwp 파일>`
   build_document·read_table_grid·chunk_document 출력의 SHA-256을 낸다. 같은 문서를 개발 환경에서 돌린 값과 같아야 한다.
{ocr_guide() if with_ocr_models else ""}{server_image_guide(with_ocr_models, include_libreoffice) if server_image else ""}
버전·해시와 만든 커밋은 bundle.json에 있다.
"""


def ocr_guide() -> str:
    return f"""
4. 그림·이미지 속 글을 읽는 OCR 모델 파일(검출·인식 모델과 문자 사전)은 `{OCR_MODEL_FOLDER}/`에 있고, 1단계에서 해시를 함께 대조했다.
   docengine을 실행하는 환경에 이 폴더의 절대 경로를 준다. 아래는 묶음 폴더 안에서 실행할 때의 모양이고, 폴더를 옮겼으면 옮긴 경로를 준다.

   ```bash
   export {MODEL_DIR_ENV}="$(pwd)/{OCR_MODEL_FOLDER}"
   ```

   이 변수를 주면 그림이 든 hwp의 출력이 변수 없이 낸 비교 기준과 달라질 수 있으므로, 3단계의 비교는 변수 없이 한다.
"""


def server_image_guide(with_ocr_models: bool, include_libreoffice: bool) -> str:
    lo_arg = "1" if include_libreoffice else "0"
    ocr_arg = "1" if with_ocr_models else "0"
    return f"""
## 오프라인 컨테이너 이미지 빌드

기반 이미지(`{DEFAULT_BASE_IMAGE}`)가 적재된 인터넷 없는 기계에서 이 폴더만으로 빌드한다.
perl을 뺀 Debian 13 기반 이미지를 쓰려면 `--build-arg BASE_IMAGE=<이미지>`를 더한다. 그 기반에서는 `{PERL_DEB_FOLDER}/`의 perl-base를
`.deb` 설치 동안만 깔았다가 같은 빌드 단계에서 지운다.

```bash
sha256sum -c {HASH_LIST_NAME}
docker build --network none \\
  --build-arg INCLUDE_LIBREOFFICE={lo_arg} \\
  --build-arg INCLUDE_OCR_MODELS={ocr_arg} \\
  -t docengine-server:local .
```

- `INCLUDE_LIBREOFFICE=0`으로 빌드하면 LibreOffice와 글꼴 층을 빼고(오피스 쪽 보기는 `RENDER_DEGRADED`), `INCLUDE_OCR_MODELS=0`으로 빌드하면 OCR 모델 층을 뺀다.
"""


def build_bundle(
    out: Path,
    extras: Sequence[str],
    glibc: str,
    ref: str,
    with_ocr_models: bool,
    *,
    server_image: bool = False,
    skip_libreoffice: bool = False,
    base_image: str = DEFAULT_BASE_IMAGE,
    libreoffice_tarball: Path | None = None,
) -> dict[str, Any]:
    tags = target_tags(glibc_minor(glibc))
    packages = packages_for_target(export_lock(extras))
    # 맞는 wheel이 없는 패키지는 아무것도 받기 전에 알린다. 출력 폴더에 반쯤 받은 묶음이 남지 않는다.
    chosen = {package["name"]: select_wheel(package, tags) for package in packages if "vcs" not in package}
    wheelhouse = out / "wheelhouse"
    wheelhouse.mkdir(parents=True)
    dependencies: list[BundledWheel] = []
    with tempfile.TemporaryDirectory(prefix="docengine-bundle-") as name:
        workdir = Path(name)
        for package in packages:
            if "vcs" in package:
                path = build_git_wheel(package, workdir, wheelhouse)
                origin = f"git {package['vcs']['url']} {package['vcs']['commit-id']}"
            else:
                wheel = chosen[package["name"]]
                path = fetch_wheel(wheel["url"], wheel["hashes"]["sha256"], wheelhouse / wheel_filename(wheel))
                origin = "uv.lock"
            dependencies.append(BundledWheel(package["name"], package["version"], path, sha256_of(path), origin))
        project_path, commit = build_project_wheel(ref, workdir, wheelhouse)
        ocr_models = bundle_ocr_models(ref_ocr_models(commit, workdir), out) if with_ocr_models else []
    project_version = str(parse_wheel_filename(project_path.name)[1])
    project = BundledWheel(PROJECT_NAME, project_version, project_path, sha256_of(project_path), f"git {commit}")
    (out / "requirements.txt").write_text(requirements_text(project, extras, dependencies), encoding="utf-8")
    shutil.copyfile(DIGEST_SCRIPT, out / DIGEST_SCRIPT.name)
    include_libreoffice = server_image and not skip_libreoffice
    server_manifest: dict[str, Any] | None = None
    if server_image:
        init_debs = download_apt_packages(INIT_APT_PACKAGES, out / "apt" / "init", out_root=out, base_image=base_image)
        perl_base = bundle_perl_base(out, base_image=base_image)
        lo_info: dict[str, Any]
        if include_libreoffice:
            lo_debs = download_libreoffice_runtime_debs(out, base_image=base_image)
            with tempfile.TemporaryDirectory(prefix="docengine-libreoffice-") as lo_workdir:
                staged = stage_libreoffice_debs(out, Path(lo_workdir), local_tarball=libreoffice_tarball)
            lo_info = {
                "included": True,
                "version": LIBREOFFICE_VERSION,
                "source_tarball": staged["source_tarball"],
                "libreoffice_debs": staged["debs"],
                "debs": lo_debs,
                "fonts": list(FONT_APT_PACKAGES),
            }
        else:
            lo_info = {"included": False}
        deploy_files = copy_deploy_files(out)
        server_manifest = {
            "base_image": base_image,
            "init_packages": list(INIT_APT_PACKAGES),
            "init_debs": init_debs,
            "perl_base": perl_base,
            "libreoffice": lo_info,
            "deploy_files": deploy_files,
        }
    (out / "INSTALL.md").write_text(
        install_guide(
            extras,
            glibc,
            with_ocr_models,
            server_image=server_image,
            include_libreoffice=include_libreoffice,
        ),
        encoding="utf-8",
    )
    manifest: dict[str, Any] = {
        "target": {"python": "3.12", "platform": "linux x86_64", "glibc_max": glibc},
        "extras": list(extras),
        "uv_lock_sha256": sha256_of(REPO_ROOT / "uv.lock"),
        "wheels": [
            {
                "name": w.name,
                "version": w.version,
                "file": w.path.name,
                "sha256": w.sha256,
                "bytes": w.path.stat().st_size,
                "origin": w.origin,
            }
            for w in [project, *dependencies]
        ],
    }
    if with_ocr_models:
        manifest["ocr_models"] = {"folder": OCR_MODEL_FOLDER, "env": MODEL_DIR_ENV, "files": ocr_models}
    if server_manifest is not None:
        manifest["server_image"] = server_manifest
    (out / "bundle.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_hash_list(out)
    extensionless = files_without_extension(out)
    if extensionless:
        raise BundleFailed(f"묶음에 확장자 없는 파일이 있어 반입 검사에 막힌다: {', '.join(extensionless)}")
    return manifest


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="묶음을 만들 폴더. 없거나 비어 있어야 한다")
    parser.add_argument("--extra", action="append", default=[], help="hwp 말고 더 넣을 extras(여러 번 줄 수 있다)")
    parser.add_argument("--glibc", default=DEFAULT_GLIBC, help=f"설치할 기계의 glibc 버전(기본 {DEFAULT_GLIBC})")
    parser.add_argument("--ref", default="HEAD", help="docengine wheel을 빌드할 커밋(기본 HEAD)")
    parser.add_argument(
        "--ocr-models",
        action="store_true",
        help=f"OCR 모델 파일(검출·인식 모델과 문자 사전)을 받아 {OCR_MODEL_FOLDER}/에 넣고 {OCR_EXTRA} extras를 함께 넣는다(기본은 넣지 않는다)",
    )
    parser.add_argument(
        "--server-image",
        action="store_true",
        help="오프라인 서버 컨테이너 빌드 묶음(서버 extras·tini·perl-base·LibreOffice 26.2.6.3·글꼴 deb·Dockerfile)을 함께 만든다",
    )
    parser.add_argument(
        "--skip-libreoffice",
        action="store_true",
        help="--server-image에서 LibreOffice deb와 런타임·글꼴 deb를 뺀다",
    )
    parser.add_argument(
        "--base-image",
        default=DEFAULT_BASE_IMAGE,
        help=f"--server-image의 Debian .deb를 받을 기반 이미지(기본 {DEFAULT_BASE_IMAGE})",
    )
    parser.add_argument(
        "--libreoffice-tarball",
        type=Path,
        default=None,
        help="--server-image에서 이미 받아 둔 LibreOffice 26.2.6.3 deb tarball 경로(SHA-256 대조 뒤 DEBS/*.deb만 담는다)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.skip_libreoffice and not args.server_image:
            raise BadInput("--skip-libreoffice는 --server-image와 함께 써야 한다")
        if args.libreoffice_tarball is not None and not args.server_image:
            raise BadInput("--libreoffice-tarball은 --server-image와 함께 써야 한다")
        if args.libreoffice_tarball is not None and args.skip_libreoffice:
            raise BadInput("--libreoffice-tarball은 --skip-libreoffice와 함께 쓸 수 없다")
        if args.libreoffice_tarball is not None and not args.libreoffice_tarball.is_file():
            raise BadInput(f"--libreoffice-tarball 파일이 없다: {args.libreoffice_tarball}")
        requested = list(args.extra)
        if args.server_image:
            requested.extend(SERVER_IMAGE_EXTRAS)
        if args.ocr_models:
            requested.append(OCR_EXTRA)
        extras = chosen_extras(requested, optional_extras(REPO_ROOT / "pyproject.toml"))
        glibc_minor(args.glibc)
        out: Path = args.out.resolve()
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise BadInput(f"--out {out}은 없거나 빈 폴더여야 한다")
    except BadInput as error:
        print(f"잘못된 입력: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    try:
        manifest = build_bundle(
            out,
            extras,
            args.glibc,
            args.ref,
            args.ocr_models,
            server_image=args.server_image,
            skip_libreoffice=args.skip_libreoffice,
            base_image=args.base_image,
            libreoffice_tarball=args.libreoffice_tarball,
        )
    except BundleFailed as error:
        print(f"묶음을 만들지 못했다: {error}", file=sys.stderr)
        return EXIT_FAILED
    total = sum(wheel["bytes"] for wheel in manifest["wheels"])
    models = manifest.get("ocr_models", {}).get("files", [])
    models_note = f", OCR 모델 {len(models)}개 {sum(model['bytes'] for model in models)} 바이트" if models else ""
    server_note = ""
    if "server_image" in manifest:
        lo_state = f"LO {LIBREOFFICE_VERSION}" if manifest["server_image"]["libreoffice"]["included"] else "LO 제외"
        server_note = f", 서버 이미지({lo_state})"
    print(
        f"{out}: wheel {len(manifest['wheels'])}개, {total} 바이트, extras {','.join(extras)}{models_note}{server_note}"
    )
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
