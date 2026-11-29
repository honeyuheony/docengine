"""정답 세트를 만든다: uv run python tools/parse_gold build --root data

root 아래 bench/parse-gold에 정답 JSON과 이미지 표본을 쓰고, corpus/manifest/parse-gold.csv를 다시 쓴다.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from parse_gold.hwpx import apply_look_headings, look_heading_marks
from parse_gold.select import IMAGE_DPI, REPO, Selected, select_all, sha256

MANIFEST = REPO / "corpus" / "manifest" / "parse-gold.csv"
GOLD_DIR = "bench/parse-gold/gold"
FIELDS = (
    "doc_id",
    "bundle",
    "format",
    "location",
    "sha256",
    "bytes",
    "source",
    "license_or_terms",
    "truth_kind",
    "truth_location",
    "truth_sha256",
    "truth_method",
    "truth_reviewer",
    "redistributable",
    "notes",
)
METHODS = {
    "docx": "tools/parse_gold docx: word/document.xml·styles.xml 직접 읽기(개요 수준·스타일 이름 제목, w:tbl 칸·병합, 본문 차례)",
    "pptx": "tools/parse_gold pptx: 슬라이드 XML 직접 읽기(제목 자리 표시자, a:tbl 칸·병합, sldIdLst·spTree 차례)",
    "xlsx": "tools/parse_gold xlsx: 시트 XML·공유 문자열 직접 읽기(저장된 값, mergeCell 범위, 시트 차례)",
    "hwpx": "tools/parse_gold hwpx: section·header XML 직접 읽기(개요 문단 머리, hp:tbl 칸·병합, 구역 차례)",
    "image": f"tools/parse_gold image: opendataloader-bench 정답 md를 블록으로 옮김, 입력은 그 PDF 1쪽을 pymupdf로 {IMAGE_DPI}dpi 그림",
    "image-hancom": (
        "tools/parse_gold image(한컴 PDF): 정답 PDF 한 쪽의 글 층(글), pymupdf find_tables(그은 선 표), "
        f"개요 책갈피(제목)를 블록으로 옮김, 입력은 그 쪽을 pymupdf로 {IMAGE_DPI}dpi 그림"
    ),
}
#: 손으로 정답을 대조한 문서. 결과는 docs/mission/parsegold6.md 「손 대조」.
REVIEWED = frozenset(
    {
        "parse-gold:docx/govuk__02_Industrial_5G_Testbeds_and_Trials_-_Manufacturing_and_Logistics_-_Application_Form.docx",
        "parse-gold:docx/word_tables.docx",
        "parse-gold:docx/docx_sdt_table_cells.docx",
        "parse-gold:pptx/tdf135843_export.pptx",
        "parse-gold:pptx/aptia.pptx",
        "parse-gold:pptx/powerpoint_sample.pptx",
        "parse-gold:xlsx/Tables.xlsx",
        "parse-gold:xlsx/WithVariousData.xlsx",
        "parse-gold:xlsx/customIndexedColors.xlsx",
        "parse-gold:hwpx/testFile/tool/textextractor/ParaHead.hwpx",
        "parse-gold:hwpx/legacy/rust/documents/docs/public/demo/noori.hwpx",
        "parse-gold:hwpx/fuzz/corpus/parse_hwpx/19439117_gokseong_voucher_form.hwpx",
        "parse-gold:image/odl-01030000000008.png",
        "parse-gold:image/odl-01030000000021.png",
        "parse-gold:image/odl-01030000000045.png",
    }
)


def _file_name(doc_id: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣._-]+", "_", doc_id.split(":", 1)[1]) + ".json"


def _render_image(root: Path, item: Selected) -> None:
    import pymupdf  # type: ignore[import-untyped]  # 점수판 묶음(bench)에만 있다

    assert item.image_from is not None
    target = root / item.location
    target.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(root / item.image_from[0]) as pdf:
        pdf[item.image_page].get_pixmap(dpi=IMAGE_DPI).save(target)


def _reviewer(doc_id: str, looked: bool) -> str:
    if looked:
        return "사람이 화면에서 겉모양 제목을 표시함(tools/parse_gold/hwpx_headings.csv, docs/mission/hwpxhead7.md)"
    if doc_id in REVIEWED:
        return "손 대조(docs/mission/parsegold6.md)"
    return "기록 없음(생성기 출력, 사람 검수 없음)"


def build(root: Path) -> int:
    rows = []
    failed = []
    names: set[str] = set()
    marks = look_heading_marks()
    for item in select_all(root):
        if item.image_from is not None:
            _render_image(root, item)
            gold = item.read(root / item.image_from[1])
        else:
            try:
                gold = item.read(root / item.location)
            except Exception as error:  # noqa: BLE001 - 읽지 못한 문서는 목록에서 빼고 이름과 이유를 출력한다.
                failed.append((item.doc_id, f"{type(error).__name__}: {error}"))
                continue
        looked = item.doc_id in marks
        if looked:
            apply_look_headings(gold, marks.pop(item.doc_id))
        document = root / item.location
        name = _file_name(item.doc_id)
        if name in names:
            raise ValueError(f"정답 파일 이름이 겹친다: {name}")
        names.add(name)
        truth = root / GOLD_DIR / item.format / name
        truth.parent.mkdir(parents=True, exist_ok=True)
        source = {"doc_id": item.doc_id, "location": item.location, "sha256": sha256(document)}
        truth.write_text(json.dumps(gold.as_json(source), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        notes = "; ".join(f"{key} {count}" for key, count in sorted(gold.notes.items()))
        rows.append(
            {
                "doc_id": item.doc_id,
                "bundle": "parse-gold",
                "format": item.format,
                "location": item.location,
                "sha256": source["sha256"],
                "bytes": document.stat().st_size,
                "source": item.source,
                "license_or_terms": item.license,
                "truth_kind": "structure_gold",
                "truth_location": f"{GOLD_DIR}/{item.format}/{name}",
                "truth_sha256": sha256(truth),
                "truth_method": METHODS[item.method or item.format],
                "truth_reviewer": _reviewer(item.doc_id, looked),
                "redistributable": item.redistributable,
                "notes": f"정답에서 뺀 것: {notes}" if notes else "",
            }
        )
    if marks:
        raise ValueError(f"겉모양 제목 목록의 문서가 정답 세트에 없다: {sorted(marks)}")
    with MANIFEST.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["format"]] = counts.get(row["format"], 0) + 1
    print(json.dumps({"written": counts, "failed": failed}, ensure_ascii=False, indent=1))
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="parse_gold")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("build", help="정답 JSON·이미지 표본·목록 파일을 쓴다")
    command.add_argument(
        "--root", type=Path, required=True, help="평가 묶음 문서가 있는 폴더(REA_HWP_CORPUS로 줄 폴더)"
    )
    args = parser.parse_args()
    return build(args.root)


if __name__ == "__main__":
    sys.exit(main())
