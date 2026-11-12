"""오피스 정답 PDF 묶음을 만들고(build), Windows PC에서 돌아온 PDF를 받아(accept) 평가 묶음 목록으로 옮긴다(manifest).

정답 PDF를 만드는 쪽은 export_pdf.ps1이다. 절차는 같은 폴더의 README.md.
"""

import argparse
import csv
import hashlib
import json
import shutil
import sys
import zipfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"
OUT = DATA / "office-truth"
MANIFEST_NAME = "samples.csv"
FIELDS = ("relative_path", "format", "sha256", "bytes", "origin")
# 표본 폴더: data 아래 상대 경로와 고를 확장자. 인쇄 영역이 있는 xlsx는 아래 함수가 따로 고른다.
SAMPLE_DIRS = (
    ("docx-sample/lo-timing-20261101", (".docx",)),
    ("pptx-sample/lo-core", (".pptx",)),
    ("binary-sample/lo-core", (".doc", ".ppt")),
)
XLSX_DIR = "xlsx-judge/poi/test-data/spreadsheet"
# 퍼징이 만든 깨진 파일은 Office를 멈추게 할 수 있어 뺀다.
SKIP_NAME_PART = "clusterfuzz"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def has_print_area(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return "_xlnm.Print_Area" in archive.read("xl/workbook.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError):
        return False


def choose_samples() -> list[Path]:
    chosen: list[Path] = []
    for folder, suffixes in SAMPLE_DIRS:
        chosen += sorted(p for p in (DATA / folder).rglob("*") if p.is_file() and p.suffix.lower() in suffixes)
    chosen += sorted(p for p in (DATA / XLSX_DIR).glob("*.xlsx") if has_print_area(p))
    return [p for p in chosen if SKIP_NAME_PART not in p.name]


def build(_: argparse.Namespace) -> int:
    samples = choose_samples()
    if not samples:
        print(f"표본이 없다: {DATA} 아래 표본 폴더를 확인한다.", file=sys.stderr)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    bundle = OUT / "office-truth-bundle.zip"
    rows = []
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in samples:
            relative = path.relative_to(DATA).as_posix()
            archive.write(path, f"samples/{relative}")
            rows.append(
                {
                    "relative_path": relative,
                    "format": path.suffix.lower().lstrip("."),
                    "sha256": sha256(path),
                    "bytes": path.stat().st_size,
                    "origin": str(path.parent.relative_to(DATA)),
                }
            )
        for name in ("export_pdf.ps1", "README.md"):
            archive.write(Path(__file__).with_name(name), name)
        listing = OUT / MANIFEST_NAME
        with listing.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        archive.write(listing, MANIFEST_NAME)
    counts = Counter(path.suffix.lower().lstrip(".") for path in samples)
    print(f"{bundle} ({bundle.stat().st_size:,}B) 표본 {len(rows)}건 {counts}")
    return 0


def accept(arguments: argparse.Namespace) -> int:
    returned = Path(arguments.returned)
    listing = OUT / MANIFEST_NAME
    rows = list(csv.DictReader(listing.open(encoding="utf-8")))
    log = {
        r["relative_path"].replace("\\", "/"): r
        for r in csv.DictReader((returned / "export-log.csv").open(encoding="utf-8-sig"))
    }
    environment = json.loads((returned / "environment.json").read_text(encoding="utf-8-sig"))
    truth_root = OUT / "pdf"
    accepted = 0
    failed: list[str] = []
    missing: list[str] = []
    for row in rows:
        relative = row["relative_path"]
        pdf = returned / (relative + ".pdf")
        status = log.get(relative, {}).get("status")
        if status != "ok" or not pdf.is_file():
            (failed if status == "failed" else missing).append(relative)
            continue
        target = truth_root / (relative + ".pdf")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, target)
        row["truth_location"] = target.relative_to(DATA).as_posix()
        row["truth_sha256"] = sha256(target)
        accepted += 1
    office = ", ".join(f"{k} {v}" for k, v in sorted(environment.get("office", {}).items()))
    with (OUT / "accepted.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, (*FIELDS, "truth_location", "truth_sha256", "truth_method"))
        writer.writeheader()
        for row in rows:
            if "truth_location" in row:
                writer.writerow({**row, "truth_method": f"Office ExportAsFixedFormat ({office})"})
    print(
        f"정답 PDF 받음 {accepted}, Office 실패 {len(failed)}, 없음 {len(missing)}. Office 판: {office or '기록 없음'}"
    )
    for relative in failed + missing:
        print(f"  받지 못함: {relative}")
    return 0 if accepted else 1


CORPUS_MANIFEST = REPO / "corpus" / "manifest" / "o-office.csv"
CORPUS_FIELDS = (
    "doc_id", "bundle", "format", "location", "sha256", "bytes", "source", "license_or_terms", "truth_kind",
    "truth_location", "truth_sha256", "truth_method", "truth_reviewer", "redistributable", "notes",
)  # fmt: skip
DOCX_SEED = REPO / "corpus" / "manifest" / "o-docx-seed.csv"
# 출처 기록: lo-core 표본은 docs/night7/m3.md(커밋 기록 없음), POI xlsx는 docs/specs/night-d04/log.md의 커밋이다.
LO_CORE_SOURCE = {
    "pptx": "https://github.com/LibreOffice/core/tree/master/sd/qa/unit/data/pptx/{name} (시드 1107로 고른 표본, 고른 커밋 기록 없음)",
    "doc": "https://github.com/LibreOffice/core 시험 자료의 {name} (고른 커밋·경로 기록 없음)",
    "ppt": "https://github.com/LibreOffice/core 시험 자료의 {name} (고른 커밋·경로 기록 없음)",
}
LO_CORE_LICENSE = "MPL-2.0 (LibreOffice core 저장소 COPYING.MPL)"
POI_SOURCE = (
    "https://raw.githubusercontent.com/apache/poi/39edce935ef8ed746b4457062ecfa2670eabe49f/test-data/spreadsheet/{name}"
)
POI_LICENSE = "Apache-2.0 (Apache POI 저장소 legal/LICENSE)"
PER_FILE_RIGHTS = "라이선스 열은 표본을 담은 저장소의 라이선스이며 표본 문서 개별 권리는 확인하지 못했다"


def _source_and_license(row: dict[str, str], seed: dict[str, dict[str, str]]) -> tuple[str, str]:
    name = Path(row["relative_path"]).name
    if row["format"] == "docx":
        original = seed[row["sha256"]]
        return original["source"], original["license_or_terms"]
    if row["origin"] == XLSX_DIR:
        return POI_SOURCE.format(name=name), POI_LICENSE
    return LO_CORE_SOURCE[row["format"]].format(name=name), LO_CORE_LICENSE


def manifest(_: argparse.Namespace) -> int:
    """accepted.csv를 평가 묶음 목록 o-office.csv로 옮긴다. 출처·라이선스는 표본의 원래 기록에서 가져온다."""
    seed = {row["sha256"]: row for row in csv.DictReader(DOCX_SEED.open(encoding="utf-8"))}
    accepted = list(csv.DictReader((OUT / "accepted.csv").open(encoding="utf-8")))
    rows = []
    for row in accepted:
        source, license_or_terms = _source_and_license(row, seed)
        rows.append(
            {
                "doc_id": f"o-office:{Path(row['relative_path']).name}",
                "bundle": "o-office",
                "format": row["format"],
                "location": row["relative_path"],
                "sha256": row["sha256"],
                "bytes": row["bytes"],
                "source": source,
                "license_or_terms": license_or_terms,
                "truth_kind": "reference_pdf",
                "truth_location": row["truth_location"],
                "truth_sha256": row["truth_sha256"],
                "truth_method": row["truth_method"],
                "truth_reviewer": "기록 없음(사람 검수를 거치지 않은 원본 프로그램 출력)",
                "redistributable": "unknown",
                "notes": PER_FILE_RIGHTS,
            }
        )
    with CORPUS_MANIFEST.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, CORPUS_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{CORPUS_MANIFEST} {len(rows)}건 {Counter(row['format'] for row in rows)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    commands.add_parser("build", help="표본 zip과 samples.csv를 data/office-truth에 만든다").set_defaults(run=build)
    commands.add_parser(
        "manifest", help="accepted.csv를 평가 묶음 목록 corpus/manifest/o-office.csv로 옮긴다"
    ).set_defaults(run=manifest)
    receive = commands.add_parser(
        "accept", help="돌아온 pdf 폴더를 검사해 data/office-truth/pdf와 accepted.csv로 받는다"
    )
    receive.add_argument("returned", help="Windows에서 돌아온 pdf 폴더")
    receive.set_defaults(run=accept)
    arguments = parser.parse_args()
    return int(arguments.run(arguments))


if __name__ == "__main__":
    sys.exit(main())
