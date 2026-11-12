"""평가 묶음의 고정 판을 내려받고, 목록의 SHA-256을 저장소 밖 폴더의 실제 파일과 대조한다.

목록 형식과 묶음 설명은 corpus/manifest/README.md에 있다.
"""

import argparse
import csv
import hashlib
import shutil
import subprocess
import sys
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml  # type: ignore[import-untyped]  # dev 의존에 types-PyYAML이 없다

REPO = Path(__file__).resolve().parents[1]
MANIFEST_DIR = REPO / "corpus" / "manifest"
BENCHMARKS_FILE = MANIFEST_DIR / "benchmarks.yaml"
UNCONFIRMED = "확인하지 못함"
FETCH_SCHEMES = ("https://", "file://")


class ManifestError(Exception):
    pass


@dataclass
class VerifyCounts:
    matched: int = 0
    mismatched: int = 0
    missing: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.mismatched == 0 and self.missing == 0


def safe_relative(location: str) -> PurePosixPath:
    rel = PurePosixPath(location)
    if not location or rel.is_absolute() or ".." in rel.parts:
        raise ManifestError(f"목록의 경로가 상대 경로가 아니거나 상위 폴더를 가리킨다: {location!r}")
    return rel


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_manifest(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise ManifestError(f"목록 파일이 없다: {path}. --bundle 이름이나 --manifest 경로를 확인한다")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def files_of(row: dict[str, str]) -> Iterator[tuple[str, str]]:
    yield row["location"], row["sha256"]
    if row.get("truth_location") and not row["truth_location"].startswith("https://"):
        yield row["truth_location"], row.get("truth_sha256", "")


def verify_rows(rows: list[dict[str, str]], root: Path) -> VerifyCounts:
    counts = VerifyCounts()
    for row in rows:
        statuses = []
        for location, expected in files_of(row):
            target = root / safe_relative(location)
            if not target.is_file():
                statuses.append("missing")
                counts.problems.append(f"없음 {row['doc_id']}: {location}")
            elif sha256_of(target) != expected:
                statuses.append("mismatched")
                counts.problems.append(f"불일치 {row['doc_id']}: {location}")
            else:
                statuses.append("matched")
        if "missing" in statuses:
            counts.missing += 1
        elif "mismatched" in statuses:
            counts.mismatched += 1
        else:
            counts.matched += 1
    return counts


def benchmark_command(bench: dict[str, Any], dest: Path) -> list[list[str]]:
    if bench["kind"] == "hf_dataset":
        return [
            [
                "uvx",
                "--from",
                "huggingface_hub",
                "hf",
                "download",
                bench["repo"],
                "--repo-type",
                "dataset",
                "--revision",
                bench["revision"],
                "--local-dir",
                str(dest),
            ],
        ]
    if bench["kind"] == "git":
        return [
            ["git", "clone", "--no-checkout", bench["repo"], str(dest)],
            ["git", "-C", str(dest), "checkout", "--detach", bench["revision"]],
        ]
    raise ManifestError(f"benchmarks.yaml의 kind를 알 수 없다: {bench['id']}={bench['kind']!r}")


def fetch_benchmarks(out: Path, dry_run: bool) -> int:
    benches: list[dict[str, Any]] = yaml.safe_load(BENCHMARKS_FILE.read_text(encoding="utf-8"))["benchmarks"]
    skipped = 0
    for bench in benches:
        if bench["revision"] == UNCONFIRMED:
            print(
                f"{bench['id']}: 건너뜀(고정 revision을 확인하지 못함). benchmarks.yaml에 revision을 채운 뒤 다시 실행한다"
            )
            skipped += 1
            continue
        for command in benchmark_command(bench, out / bench["id"]):
            print(" ".join(command))
            if not dry_run:
                subprocess.run(command, check=True)
    if not dry_run:
        print(f"내려받은 뒤 대조: fetch_corpus.py --verify --bundle p --root {out}")
    return 1 if skipped and not dry_run else 0


def download_url(source: str) -> str:
    if source.startswith("https://github.com/") and "/blob/" in source:
        return source.replace("/blob/", "/raw/", 1)
    return source


def fetch_rows(rows: list[dict[str, str]], out: Path, dry_run: bool) -> int:
    unfetchable = 0
    for row in rows:
        target = out / safe_relative(row["location"])
        if not row["source"].startswith(FETCH_SCHEMES):
            print(f"건너뜀 {row['doc_id']}: 내려받을 수 있는 URL이 아니다({row['source']})")
            unfetchable += 1
            continue
        url = download_url(row["source"])
        print(f"{url} -> {target}")
        if dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url) as response, target.open("wb") as fh:
            shutil.copyfileobj(response, fh)
    if dry_run:
        return 0
    counts = verify_rows([{**r, "truth_location": ""} for r in rows], out)
    print_counts("내려받은 문서", counts)
    return 0 if counts.ok and unfetchable == 0 else 1


def print_counts(label: str, counts: VerifyCounts) -> None:
    for problem in counts.problems:
        print(problem)
    print(f"{label}: 일치={counts.matched} 불일치={counts.mismatched} 없음={counts.missing}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="묶음 이름(corpus/manifest/<이름>.csv)")
    parser.add_argument("--manifest", type=Path, help="묶음 이름 대신 쓸 목록 CSV 경로")
    parser.add_argument("--verify", action="store_true", help="내려받지 않고 --root의 파일 해시만 대조한다")
    parser.add_argument("--root", type=Path, help="--verify 대상 폴더(목록의 location 기준)")
    parser.add_argument("--out", type=Path, help="내려받을 폴더")
    parser.add_argument("--dry-run", action="store_true", help="실행할 명령과 URL만 출력한다")
    args = parser.parse_args(argv)
    if args.verify and args.root is None:
        parser.error("--verify에는 --root가 필요하다")
    if not args.verify and args.out is None:
        parser.error("내려받기에는 --out이 필요하다")
    return args


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    manifest = args.manifest or MANIFEST_DIR / f"{args.bundle}.csv"
    try:
        if args.verify:
            counts = verify_rows(read_manifest(manifest), args.root)
            print_counts(f"bundle={args.bundle}", counts)
            return 0 if counts.ok else 1
        if args.bundle == "p" and args.manifest is None:
            return fetch_benchmarks(args.out, args.dry_run)
        return fetch_rows(read_manifest(manifest), args.out, args.dry_run)
    except ManifestError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
