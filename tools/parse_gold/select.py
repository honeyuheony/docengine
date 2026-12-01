"""형식별 문서 선정 규칙. 규칙은 파일 이름·크기·해시·정답 내용만 보고 docengine 출력은 보지 않는다."""

from __future__ import annotations

import csv
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from parse_gold.benchmark_md import read_benchmark_md
from parse_gold.blocks import GoldDocument
from parse_gold.docx import read_docx
from parse_gold.hancom_pdf import hangul_count, outline_titles, read_pdf_page
from parse_gold.hwpx import read_hwpx
from parse_gold.pptx import read_pptx
from parse_gold.xlsx import read_xlsx

REPO = Path(__file__).resolve().parents[2]
OFFICE_MANIFEST = REPO / "corpus" / "manifest" / "o-office.csv"
#: 이 노드가 내려받은 공개 자료를 두는 곳(root 기준).
INPUTS = "bench/parse-gold/inputs"
DOCLING_COMMIT = "0fa0918d16de7769d942f9b06ca18cb673cbbc2e"
DOCLING_SOURCE = "https://github.com/docling-project/docling/blob/{commit}/tests/data/{fmt}/{name}"
DOCLING_LICENSE = "MIT (docling 저장소 LICENSE)"
POI_COMMIT = "39edce935ef8ed746b4457062ecfa2670eabe49f"
POI_SOURCE = "https://raw.githubusercontent.com/apache/poi/{commit}/test-data/{folder}/{name}"
POI_LICENSE = "Apache-2.0 (Apache POI 저장소 legal/LICENSE)"
#: o-office의 xlsx 6건에 더할 POI 표본 수. 형식마다 20건 이상이 목표다.
POI_XLSX_EXTRA = 18
#: 값이 있는 셀이 이보다 적은 POI xlsx는 표 척도에 쓸 내용이 거의 없어 뺀다. 검증 안 됨: 고른 값.
POI_XLSX_MIN_CELLS = 20
#: 1MiB를 넘는 POI xlsx는 성능 시험용 큰 파일이라 뺀다. 검증 안 됨: 고른 값.
POI_XLSX_MAX_BYTES = 1 << 20
#: POI 발표 자료에서 고를 수와 글 블록(제목·문단) 하한. o-office pptx는 슬라이드 하나짜리 시험 파일이 대부분이다.
POI_PPTX_EXTRA = 25
POI_PPTX_MIN_TEXT_BLOCKS = 20
HWPJS_COMMIT = "e095e1c53214432c43f5ec84628ec58cc4ba874c"
HWPJS_SOURCE = "https://raw.githubusercontent.com/ohah/hwpjs/{commit}/{path}"
HWPJS_LICENSE = "MIT (hwpjs 저장소 LICENSE)"
RHWP_COMMIT = "981ce66b4183b13c1a3b5907e04a8969c8c42034"
RHWP_SOURCE = "https://raw.githubusercontent.com/edwardkim/rhwp/{commit}/{path}"
RHWP_LICENSE = "MIT (rhwp 저장소 LICENSE). fuzz/README.md가 samples/의 소형 HWPX 실파일이라고 적는다"
HWPXLIB_COMMIT = "5c41a49b6af635cc2e9fa36f3b85f737e69ffb2b"
HWPXLIB_SOURCE = "https://raw.githubusercontent.com/neolord0/hwpxlib/{commit}/{path}"
HWPXLIB_LICENSE = "Apache-2.0 (hwpxlib 저장소 license.txt). 사용자가 오류 보고에 붙인 문서가 섞여 있고 문서 개별 권리는 확인하지 못했다"
ODL_COMMIT = "7af1d8f4d0c09f51ea1a5c6ba5f66e993286d109"
ODL_SOURCE = "https://github.com/opendataloader-project/opendataloader-bench/blob/{commit}/pdfs/{name}.pdf"
ODL_LICENSE = "Apache-2.0 (opendataloader-bench 저장소 LICENSE), 데이터 출처 DP-Bench(MIT)"
#: 이미지 표본: 정답에 표가 있는 문서, 표 없이 제목이 있는 문서, 둘 다 없는 문서를 문서 id 차례로 이만큼씩 고른다.
ODL_QUOTA = {"table": 12, "heading": 12, "plain": 6}
#: 쪽을 그림으로 만드는 해상도. 검증 안 됨: 흔한 스캔 해상도(200dpi)를 골랐다.
IMAGE_DPI = 200
UNKNOWN_RIGHTS = "unknown"
#: 한국어 이미지 표본: rea-hwp 말뭉치의 hwp를 한글 2022로 변환한 정답 PDF와 그 원본 목록(root 기준).
HANCOM_PDFS = "hwp-corpus/ref2022"
HANCOM_MANIFEST = "hwp-corpus/manifest.csv"
HANCOM_SOURCE = "{url}를 한글 2022(Hwp 2022 12.0.0.535)로 변환한 PDF의 {page}쪽을 {dpi}dpi PNG로 그림"
#: 말뭉치 목록이 hwp-rs 주소를 blob/HEAD로 적는다. 2026-11-30 HEAD(e41e7b4, 2022-11-11 뒤로 커밋 없음)에서 받은 파일의
#: SHA-256이 말뭉치 목록 값과 같음을 확인하고 그 커밋으로 고정한다.
HEAD_PINS = {
    "https://github.com/hahnlee/hwp-rs/blob/HEAD/": (
        "https://github.com/hahnlee/hwp-rs/blob/e41e7b427e131bea298c708d8a1c5e71dbf625b7/"
    ),
}
#: 개요 책갈피가 있는 쪽(제목 정답이 있는 쪽), 법령 서식 첫 쪽, 보도자료 첫 쪽 가운데 표가 있는 쪽과 없는 쪽을 경로 차례로 이만큼씩 고른다.
HANCOM_QUOTA = {"outline": 6, "form": 4, "table": 14, "plain": 6}
#: 한글이 이보다 적은 쪽은 한국어 표본으로 치지 않는다. 검증 안 됨: 쪽 글의 3분의 1 남짓을 어림한 값.
HANCOM_MIN_HANGUL = 150
#: 개요 쪽은 책갈피 제목이 이만큼 이상 걸린 쪽만 고른다.
HANCOM_MIN_TITLES = 2


@dataclass(frozen=True)
class Selected:
    doc_id: str
    format: str
    location: str
    source: str
    license: str
    redistributable: str
    #: 문서 경로(이미지 표본은 정답 md 경로) → 정답 블록.
    read: Callable[[Path], GoldDocument]
    #: 이미지 표본만: (그림으로 만들 PDF, 정답 원본). root 기준 경로다.
    image_from: tuple[str, str] | None = None
    #: 이미지 표본만: 그림으로 만들 쪽(0부터).
    image_page: int = 0
    #: 목록의 truth_method를 고르는 이름. 비우면 형식 이름이다.
    method: str = ""


READERS: dict[str, Callable[[Path], GoldDocument]] = {
    "docx": read_docx,
    "pptx": read_pptx,
    "xlsx": read_xlsx,
    "hwpx": read_hwpx,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _office(fmt: str) -> list[Selected]:
    with OFFICE_MANIFEST.open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row["format"] == fmt]
    return [
        Selected(
            doc_id=f"parse-gold:{fmt}/{Path(row['location']).name}",
            format=fmt,
            location=row["location"],
            source=row["source"],
            license=row["license_or_terms"],
            redistributable=row["redistributable"],
            read=READERS[fmt],
        )
        for row in rows
    ]


def _readable(path: Path, fmt: str) -> GoldDocument | None:
    """정답 생성기가 읽지 못하는 파일(암호 문서, 깨진 ZIP·XML)은 고르지 않는다(선정 규칙의 일부)."""
    try:
        return READERS[fmt](path)
    except Exception:  # noqa: BLE001 - 고르지 않은 이유는 선정 규칙으로 기록에 적는다.
        return None


def _folder(
    root: Path,
    folder: str,
    fmt: str,
    source: Callable[[str], str],
    license_text: str,
    keep: Callable[[Path, GoldDocument], bool] = lambda path, gold: bool(gold.blocks),
    limit: int | None = None,
) -> list[Selected]:
    """folder 아래 fmt 파일 가운데 keep을 채우는 것. limit이 있으면 SHA-256 차례로 앞에서 그 수만큼 고른다."""
    base = root / folder
    candidates = []
    for path in sorted(base.rglob(f"*.{fmt}")):
        gold = _readable(path, fmt)
        if gold is not None and keep(path, gold):
            candidates.append((sha256(path) if limit is not None else "", path.relative_to(base).as_posix()))
    chosen = sorted(candidates)[:limit] if limit is not None else candidates
    return [
        Selected(
            doc_id=f"parse-gold:{fmt}/{relative}",
            format=fmt,
            location=f"{folder}/{relative}",
            source=source(relative),
            license=license_text,
            redistributable=UNKNOWN_RIGHTS,
            read=READERS[fmt],
        )
        for _, relative in chosen
    ]


def _table_cells(gold: GoldDocument) -> int:
    return sum(1 for block in gold.blocks if block["kind"] == "table" for cell in block["cells"] if cell[4].strip())


def _text_blocks(gold: GoldDocument) -> int:
    return sum(block["kind"] in ("heading", "paragraph") for block in gold.blocks)


def _odl_group(markdown: str) -> str:
    if "<table" in markdown:
        return "table"
    if re.search(r"^#{1,6}\s", markdown, re.MULTILINE):
        return "heading"
    return "plain"


def _odl_images(root: Path) -> list[Selected]:
    quota = dict(ODL_QUOTA)
    chosen = []
    for truth in sorted((root / "odl-bench" / "ground-truth" / "markdown").glob("*.md")):
        group = _odl_group(truth.read_text(encoding="utf-8"))
        if quota[group] == 0:
            continue
        quota[group] -= 1
        name = truth.stem
        chosen.append(
            Selected(
                doc_id=f"parse-gold:image/odl-{name}.png",
                format="image",
                location=f"bench/parse-gold/image/odl-{name}.png",
                source=ODL_SOURCE.format(commit=ODL_COMMIT, name=name) + f"의 1쪽을 {IMAGE_DPI}dpi PNG로 그림",
                license=ODL_LICENSE,
                redistributable=UNKNOWN_RIGHTS,
                read=lambda path: read_benchmark_md(path.read_text(encoding="utf-8")),
                image_from=(f"odl-bench/pdfs/{name}.pdf", f"odl-bench/ground-truth/markdown/{name}.md"),
            )
        )
    return chosen


def _pinned(url: str) -> str:
    for head, commit in HEAD_PINS.items():
        if url.startswith(head):
            return commit + url.removeprefix(head)
    return url


def _hancom_rows(root: Path) -> dict[str, dict[str, str]]:
    """확장자를 뗀 말뭉치 경로 → 원본 목록 행."""
    with (root / HANCOM_MANIFEST).open(encoding="utf-8", newline="") as stream:
        return {row["path"].rsplit(".", 1)[0]: row for row in csv.DictReader(stream)}


def _outline_page(pdf: Path) -> tuple[int, int] | None:
    """(쪽 번호 0부터, 책갈피 제목 수). 제목이 가장 많은 쪽, 같으면 앞쪽이다."""
    import pymupdf  # type: ignore[import-untyped]  # 점수판 묶음(bench)에만 있다

    with pymupdf.open(pdf) as document:
        counts = [(len(outline_titles(document, number)), -number) for number in range(1, document.page_count + 1)]
        titles, page = max(counts, default=(0, 0))
        if titles < HANCOM_MIN_TITLES or hangul_count(document[-page - 1]) < HANCOM_MIN_HANGUL:
            return None
        return -page - 1, titles


def _first_page_hangul(pdf: Path) -> int:
    import pymupdf  # type: ignore[import-untyped]  # 점수판 묶음(bench)에만 있다

    with pymupdf.open(pdf) as document:
        return hangul_count(document[0])


def _hancom_item(root: Path, pdf: Path, page: int, rows: dict[str, dict[str, str]]) -> Selected:
    relative = pdf.relative_to(root / HANCOM_PDFS).with_suffix("").as_posix()
    row = rows[relative]
    name = re.sub(r"[^0-9A-Za-z가-힣._-]+", "_", relative.replace("/", "__"))
    location = pdf.relative_to(root).as_posix()
    return Selected(
        doc_id=f"parse-gold:image/ko-{name}-p{page + 1}.png",
        format="image",
        location=f"bench/parse-gold/image/ko-{name}-p{page + 1}.png",
        source=HANCOM_SOURCE.format(url=_pinned(row["source_url"]), page=page + 1, dpi=IMAGE_DPI),
        license=row["license_or_terms"],
        redistributable=UNKNOWN_RIGHTS,
        read=lambda path, page=page: read_pdf_page(path, page),
        image_from=(location, location),
        image_page=page,
        method="image-hancom",
    )


def _hancom_images(root: Path) -> list[Selected]:
    rows = _hancom_rows(root)
    quota = dict(HANCOM_QUOTA)
    chosen = []
    for pdf in sorted((root / HANCOM_PDFS).rglob("*.pdf")):
        if quota["outline"] == 0:
            break
        found = _outline_page(pdf)
        if found is not None:
            quota["outline"] -= 1
            chosen.append(_hancom_item(root, pdf, found[0], rows))
    taken = {item.image_from for item in chosen}
    for pdf in sorted((root / HANCOM_PDFS / "public").glob("*.pdf")):
        item = _hancom_item(root, pdf, 0, rows)
        if item.image_from in taken or _first_page_hangul(pdf) < HANCOM_MIN_HANGUL:
            continue
        if pdf.name.startswith("law_"):
            group = "form"
        else:
            group = "table" if any(block["kind"] == "table" for block in item.read(pdf).blocks) else "plain"
        if quota[group] > 0:
            quota[group] -= 1
            chosen.append(item)
    return chosen


def select_all(root: Path) -> list[Selected]:
    office_xlsx = _office("xlsx")
    taken = {item.location for item in office_xlsx}
    poi_xlsx = _folder(
        root,
        "xlsx-judge/poi/test-data/spreadsheet",
        "xlsx",
        lambda name: POI_SOURCE.format(commit=POI_COMMIT, folder="spreadsheet", name=name),
        POI_LICENSE,
        keep=lambda path, gold: (
            f"xlsx-judge/poi/test-data/spreadsheet/{path.name}" not in taken
            and "clusterfuzz" not in path.name
            and path.stat().st_size <= POI_XLSX_MAX_BYTES
            and _table_cells(gold) >= POI_XLSX_MIN_CELLS
        ),
        limit=POI_XLSX_EXTRA,
    )
    docling = {
        fmt: _folder(
            root,
            f"{fmt}-judge/docling/sources",
            fmt,
            lambda name, fmt=fmt: DOCLING_SOURCE.format(commit=DOCLING_COMMIT, fmt=fmt, name=name),
            DOCLING_LICENSE,
        )
        for fmt in ("docx", "pptx")
    }
    poi_pptx = _folder(
        root,
        f"{INPUTS}/poi/test-data/slideshow",
        "pptx",
        lambda name: POI_SOURCE.format(commit=POI_COMMIT, folder="slideshow", name=name),
        POI_LICENSE + ". 웹에서 모은 발표 자료가 섞여 있고 문서 개별 권리는 확인하지 못했다",
        keep=lambda path, gold: _text_blocks(gold) >= POI_PPTX_MIN_TEXT_BLOCKS,
        limit=POI_PPTX_EXTRA,
    )
    hwpjs = _folder(
        root,
        "hwp-corpus/_clones/hwpjs",
        "hwpx",
        lambda path: HWPJS_SOURCE.format(commit=HWPJS_COMMIT, path=path),
        HWPJS_LICENSE,
    )
    rhwp = _folder(
        root,
        f"{INPUTS}/rhwp",
        "hwpx",
        lambda path: RHWP_SOURCE.format(commit=RHWP_COMMIT, path=path),
        RHWP_LICENSE,
    )
    hwpxlib = _folder(
        root,
        f"{INPUTS}/hwpxlib",
        "hwpx",
        lambda path: HWPXLIB_SOURCE.format(commit=HWPXLIB_COMMIT, path=path),
        HWPXLIB_LICENSE,
    )
    return [
        *_office("docx"),
        *docling["docx"],
        *_office("pptx"),
        *docling["pptx"],
        *poi_pptx,
        *office_xlsx,
        *poi_xlsx,
        *hwpjs,
        *rhwp,
        *hwpxlib,
        *_odl_images(root),
        *_hancom_images(root),
    ]
