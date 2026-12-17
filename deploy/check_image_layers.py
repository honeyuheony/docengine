"""`docker save` 출력의 모든 층 tar에 perl-base 패키지 파일이 없는지 본다(위 층이 가린 아래 층 파일도 본다).
사용법: docker save <이미지> | python3 check_image_layers.py --deb <perl-base .deb>. 종료 코드: 0 없음, 1 있음, 2 검사하지 못함.
"""

import argparse
import io
import json
import re
import sys
import tarfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any

EXIT_CLEAN = 0
EXIT_FOUND = 1
EXIT_UNCHECKED = 2
#: .deb에는 없지만 설치하면 생기는 dpkg 기록과 계약 C3-3이 이름으로 정한 경로
FIXED_PATTERN = re.compile(r"usr/bin/perl|usr/share/doc/perl-base(/.*)?|var/lib/dpkg/info/perl-base\..+")
AR_MAGIC = b"!<arch>\n"
AR_HEADER_SIZE = 60


class Unchecked(Exception):
    """종료 코드 2로 끝나는, 검사할 수 없는 입력."""


def normalized(name: str) -> str:
    return name.removeprefix("./").lstrip("/").rstrip("/")


def ar_members(raw: bytes, label: str) -> Iterator[tuple[str, bytes]]:
    if not raw.startswith(AR_MAGIC):
        raise Unchecked(f"{label}은 ar 아카이브(.deb)가 아니다")
    offset = len(AR_MAGIC)
    while offset + AR_HEADER_SIZE <= len(raw):
        header = raw[offset : offset + AR_HEADER_SIZE]
        try:
            name = header[:16].decode("ascii").strip().rstrip("/")
            size = int(header[48:58].decode("ascii").strip())
        except (UnicodeDecodeError, ValueError) as error:
            raise Unchecked(f"{label}의 ar 항목 머리(위치 {offset})를 읽지 못했다: {error}") from error
        start = offset + AR_HEADER_SIZE
        yield name, raw[start : start + size]
        offset = start + size + size % 2


def deb_file_paths(deb: Path) -> set[str]:
    try:
        raw = deb.read_bytes()
    except OSError as error:
        raise Unchecked(f"{deb}를 읽지 못했다: {error}") from error
    for name, payload in ar_members(raw, deb.name):
        if name.startswith("data.tar"):
            try:
                with tarfile.open(fileobj=io.BytesIO(payload), mode="r:*") as data:
                    return {normalized(item.name) for item in data if not item.isdir()}
            except tarfile.ReadError as error:
                raise Unchecked(f"{deb.name}의 {name}을 읽지 못했다(파이썬 tarfile이 모르는 압축): {error}") from error
    raise Unchecked(f"{deb.name}에 data.tar가 없다")


def perl_paths_in_layer(layer: IO[bytes], deb_paths: set[str]) -> list[str]:
    with tarfile.open(fileobj=layer, mode="r|*") as archive:
        names = (normalized(item.name) for item in archive)
        return [name for name in names if name in deb_paths or FIXED_PATTERN.fullmatch(name)]


def scan_saved_image(stream: IO[bytes], deb_paths: set[str]) -> tuple[list[str], dict[str, list[str]]]:
    """manifest.json이 적은 층 이름 목록과, tar로 읽힌 항목마다 찾은 perl 경로를 돌려준다."""
    manifest: Any = None
    found: dict[str, list[str]] = {}
    try:
        with tarfile.open(fileobj=stream, mode="r|") as saved:
            for member in saved:
                payload = saved.extractfile(member) if member.isfile() else None
                if payload is None:
                    continue
                if member.name == "manifest.json":
                    manifest = parsed_manifest(payload.read())
                    continue
                try:
                    found[member.name] = perl_paths_in_layer(payload, deb_paths)
                except tarfile.ReadError:
                    continue  # 층이 아닌 설정·색인 JSON이다. 빠진 층은 아래 manifest 대조가 잡는다.
    except (tarfile.TarError, EOFError) as error:
        raise Unchecked(f"docker save 출력을 tar로 읽지 못했다: {error}") from error
    if manifest is None:
        raise Unchecked("docker save 출력에 manifest.json이 없다")
    try:
        layers = [str(layer) for image in manifest for layer in image["Layers"]]
    except (TypeError, KeyError) as error:
        raise Unchecked(f"manifest.json에 이미지별 Layers 목록이 없다: {error!r}") from error
    if not layers:
        raise Unchecked("manifest.json에 층이 없다")
    return layers, found


def parsed_manifest(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Unchecked(f"manifest.json을 JSON으로 읽지 못했다: {error}") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deb", type=Path, required=True, help="묶음의 perl-base .deb(이 파일의 data.tar 목록과 대조한다)"
    )
    args = parser.parse_args(argv)
    try:
        deb_paths = deb_file_paths(args.deb)
        layers, found = scan_saved_image(sys.stdin.buffer, deb_paths)
        unread = [layer for layer in layers if layer not in found]
        if unread:
            raise Unchecked(f"manifest.json의 층을 읽지 못했다: {', '.join(unread)}")
    except Unchecked as error:
        print(f"층 검사를 하지 못했다: {error}", file=sys.stderr)
        return EXIT_UNCHECKED
    hits = [f"{layer}: {path}" for layer in layers for path in found[layer]]
    print(f"층 {len(layers)}/{len(layers)}개를 perl-base 경로 {len(deb_paths)}개와 dpkg 기록 경로에 대조했다")
    if hits:
        print("perl-base 파일이 든 층이 있다:")
        print("\n".join(f"  {hit}" for hit in hits))
        return EXIT_FOUND
    print("perl-base 파일이 든 층이 없다")
    return EXIT_CLEAN


if __name__ == "__main__":
    sys.exit(main())
