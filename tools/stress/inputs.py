"""공개 말뭉치에서 형식별 표본을 결정적으로 고르고 inputs.csv로 기록한다."""

from __future__ import annotations

import csv
import math
import os
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from docengine.bench.corpus import MANIFEST_DIR, REPO_ROOT, load_manifest

TOOL_REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_FORMAT_COUNTS: dict[str, int] = {
    "hwp": 10,
    "hwpx": 5,
    "docx": 5,
    "xlsx": 3,
    "pptx": 3,
    "pdf": 8,
    "image": 3,
}
DEFAULT_TOP_FRACTION = 0.05
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})
_PASSWORD_PATTERN = re.compile(r"password-(\d+)")


@dataclass(frozen=True)
class InputSample:
    format: str
    doc_id: str
    root_label: str
    rel_path: str
    path: Path
    size_bytes: int
    is_top5: bool = False
    password: str | None = None


def select_by_format(
    candidates: Sequence[InputSample],
    count: int,
    seed: int,
    top_fraction: float = DEFAULT_TOP_FRACTION,
) -> list[InputSample]:
    """형식 후보 목록에서 상위 top_fraction 크기 문서 1건 이상을 포함해 count건을 결정적으로 고른다."""
    if count <= 0 or not candidates:
        return []
    ordered = sorted(candidates, key=lambda item: (item.size_bytes, item.doc_id, item.rel_path))
    top_count = max(1, math.ceil(len(ordered) * top_fraction))
    top_cutoff = ordered[-top_count].size_bytes
    tagged = [
        InputSample(
            format=item.format,
            doc_id=item.doc_id,
            root_label=item.root_label,
            rel_path=item.rel_path,
            path=item.path,
            size_bytes=item.size_bytes,
            is_top5=item.size_bytes >= top_cutoff,
            password=item.password,
        )
        for item in ordered
    ]
    large_pool = [item for item in tagged if item.is_top5]
    rest_pool = [item for item in tagged if not item.is_top5]
    fmt = ordered[0].format
    rng_large = random.Random(f"{seed}:{fmt}:large")
    chosen_large = rng_large.choice(large_pool)
    selected: list[InputSample] = [chosen_large]
    remaining_needed = min(count, len(ordered)) - 1
    if remaining_needed > 0:
        remainder = rest_pool + [item for item in large_pool if item.doc_id != chosen_large.doc_id]
        rng_rest = random.Random(f"{seed}:{fmt}:rest")
        selected.extend(rng_rest.sample(remainder, min(remaining_needed, len(remainder))))
    return sorted(selected, key=lambda item: (item.format, item.doc_id, item.rel_path))


def interleave_samples(samples: Sequence[InputSample], seed: int) -> list[InputSample]:
    """형식이 고르게 섞이도록 결정적인 순서로 배열한다."""
    grouped: dict[str, list[InputSample]] = {}
    for sample in samples:
        grouped.setdefault(sample.format, []).append(sample)
    rng = random.Random(f"{seed}:order")
    formats = sorted(grouped)
    for fmt in formats:
        rng.shuffle(grouped[fmt])
    interleaved: list[InputSample] = []
    max_len = max((len(items) for items in grouped.values()), default=0)
    for index in range(max_len):
        for fmt in formats:
            items = grouped[fmt]
            if index < len(items):
                interleaved.append(items[index])
    return interleaved


def _from_manifest(
    manifest_name: str,
    root: Path,
    root_label: str,
    target_format: str,
) -> list[InputSample]:
    manifest = MANIFEST_DIR / f"{manifest_name}.csv"
    if not manifest.is_file():
        return []
    samples: list[InputSample] = []
    for doc in load_manifest(manifest, root):
        if doc.format != target_format or not doc.path.is_file():
            continue
        if doc.password is not None:
            continue
        rel = doc.path.relative_to(root).as_posix()
        samples.append(
            InputSample(
                format=target_format,
                doc_id=doc.doc_id,
                root_label=root_label,
                rel_path=rel,
                path=doc.path,
                size_bytes=doc.path.stat().st_size,
                password=doc.password,
            )
        )
    return samples


def _collect_hwpx(hwp_corpus: Path) -> list[InputSample]:
    """parse-gold.csv의 hwp-corpus hwpx를 우선 읽고, 없으면 REA_HWP_CORPUS를 순회한다."""
    manifest = MANIFEST_DIR / "parse-gold.csv"
    seen_sha: set[str] = set()
    samples: list[InputSample] = []
    if manifest.is_file():
        with manifest.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if row.get("format") != "hwpx":
                    continue
                location = row.get("location", "")
                if not location.startswith("hwp-corpus/"):
                    continue
                rel = location[len("hwp-corpus/") :]
                path = hwp_corpus / rel
                if not path.is_file() or _PASSWORD_PATTERN.search(path.name):
                    continue
                sha = row.get("sha256", "")
                if sha and sha in seen_sha:
                    continue
                if sha:
                    seen_sha.add(sha)
                samples.append(
                    InputSample(
                        format="hwpx",
                        doc_id=row["doc_id"],
                        root_label="REA_HWP_CORPUS",
                        rel_path=rel,
                        path=path,
                        size_bytes=path.stat().st_size,
                    )
                )
    if samples:
        return samples
    for path in sorted(hwp_corpus.rglob("*.hwpx")):
        if not path.is_file() or _PASSWORD_PATTERN.search(path.name):
            continue
        rel = path.relative_to(hwp_corpus).as_posix()
        samples.append(
            InputSample(
                format="hwpx",
                doc_id=f"hwpx:{rel}",
                root_label="REA_HWP_CORPUS",
                rel_path=rel,
                path=path,
                size_bytes=path.stat().st_size,
            )
        )
    return samples


def _collect_images(data_root: Path) -> list[InputSample]:
    """omnidocbench-data/images를 우선 사용하고 없으면 odl-bench 그림을 찾는다."""
    candidates_dirs = [data_root / "omnidocbench-data" / "images", data_root / "odl-bench" / "charts"]
    samples: list[InputSample] = []
    for folder in candidates_dirs:
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            rel = path.relative_to(data_root).as_posix()
            samples.append(
                InputSample(
                    format="image",
                    doc_id=f"image:{rel}",
                    root_label="data",
                    rel_path=rel,
                    path=path,
                    size_bytes=path.stat().st_size,
                )
            )
        if samples:
            break
    return samples


def collect_corpus_samples(
    hwp_corpus: Path | None = None,
    data_root: Path | None = None,
    counts: Mapping[str, int] = DEFAULT_FORMAT_COUNTS,
    seed: int = 16,
    top_fraction: float = DEFAULT_TOP_FRACTION,
) -> list[InputSample]:
    """공개 말뭉치에서 형식별 표본을 모아 고정 규칙으로 선택한다."""
    resolved_hwp = hwp_corpus or Path(os.environ.get("REA_HWP_CORPUS", ""))
    default_data = TOOL_REPO_ROOT / "data"
    if not default_data.is_dir():
        default_data = REPO_ROOT / "data"
    resolved_data = data_root or default_data
    pools: dict[str, list[InputSample]] = {
        "hwp": _from_manifest("h1", resolved_hwp, "REA_HWP_CORPUS", "hwp") if resolved_hwp.is_dir() else [],
        "hwpx": _collect_hwpx(resolved_hwp) if resolved_hwp.is_dir() else [],
        "docx": _from_manifest("o-office", resolved_data, "data", "docx"),
        "xlsx": _from_manifest("o-office", resolved_data, "data", "xlsx"),
        "pptx": _from_manifest("o-office", resolved_data, "data", "pptx"),
        "doc": _from_manifest("o-office", resolved_data, "data", "doc"),
        "ppt": _from_manifest("o-office", resolved_data, "data", "ppt"),
        "pdf": _from_manifest("p-pdf", resolved_data, "data", "pdf"),
        "image": _collect_images(resolved_data),
    }
    selected: list[InputSample] = []
    missing: list[str] = []
    for fmt, needed in counts.items():
        if needed <= 0:
            continue
        pool = pools.get(fmt, [])
        if len(pool) < needed:
            missing.append(f"{fmt}({len(pool)}/{needed})")
        selected.extend(select_by_format(pool, needed, seed=seed, top_fraction=top_fraction))
    if missing:
        raise FileNotFoundError(
            f"표본이 모자라는 형식: {', '.join(missing)}. REA_HWP_CORPUS({resolved_hwp})와 data({resolved_data})를 확인한다."
        )
    return interleave_samples(selected, seed=seed)


def write_inputs_csv(samples: Sequence[InputSample], destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["format", "doc_id", "root", "path", "bytes", "is_top5"])
        for sample in samples:
            writer.writerow(
                [sample.format, sample.doc_id, sample.root_label, sample.rel_path, sample.size_bytes, sample.is_top5]
            )
