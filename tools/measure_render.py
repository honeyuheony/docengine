"""조판 백엔드 측정: 폴더의 docx·pptx를 차례로 읽어 쪽 수, 첫 쪽 시간, 전체 시간, 깨짐 신호(TH-16), 연결 비율(TH-43)을 낸다.

쓰는 법: DOCENGINE_SOFFICE_COMMAND=... measure_render.py <폴더> --format docx [--limit N] [--out 파일.jsonl]
Office로 만든 정답 PDF가 없어 쪽 수 일치·쪽 나눔 일치·글자 원점 일치(TH-05·06·12의 정답 대조 몫)는 측정하지 않는다.
"""

import argparse
import collections
import json
import math
import sys
import time
from pathlib import Path

from docengine.engines import run
from docengine.errors import ParseError
from docengine.model import GlyphRun, Kind

_NOT_DRAWN = frozenset({Kind.COMMENT, Kind.NOTES, Kind.CHART})
TEXT_LOSS_LIMIT, OVERLAP_LIMIT = 0.02, 0.005


def linkable_ids(elements, hidden: bool = False) -> set[str]:
    """쪽에 그리는 글 요소와 그림의 id. 메모·노트·차트 표·숨은 요소는 빼고 센다."""
    found: set[str] = set()
    for element in elements:
        if hidden or element.hidden or element.kind in _NOT_DRAWN:
            continue
        if element.kind is Kind.PICTURE or (element.text and element.text.strip()):
            found.add(element.id)
        found |= linkable_ids(element.children)
    return found


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(math.ceil(share * len(ordered)) - 1, len(ordered) - 1)] if ordered else 0.0


def measure(path: Path) -> dict:
    data = path.read_bytes()
    started = time.monotonic()
    record: dict = {"name": path.name, "bytes": len(data)}
    stream = None
    try:
        stream = run(data, path.name)
        first = None
        for _page in stream:
            if first is None:
                first = time.monotonic() - started
        canonical = stream.result()
    except ParseError as error:
        record.update(error=error.code.value, message=error.message[:200], seconds=round(time.monotonic() - started, 2))
        return record
    finally:
        if stream is not None:
            stream.close()
    document = canonical.document
    linkable = linkable_ids((*document.body, *document.furniture, *document.notes))
    unresolved = {w.source_address for w in canonical.warnings if w.code.value == "LINK_UNRESOLVED"}
    signals = canonical.breakage or ()
    pages = canonical.pages or ()
    runs = sum(isinstance(item, GlyphRun) for page in pages for item in page.items)
    record.update(
        pages=len(pages),
        runs=runs,
        first_page_seconds=round(first, 2) if first is not None else None,
        seconds=round(time.monotonic() - started, 2),
        linkable=len(linkable),
        unresolved=len(unresolved & linkable),
        unresolved_ids=sorted(unresolved & linkable)[:10],
        text_loss=max((s.text_loss_ratio for s in signals), default=0.0),
        overlap=max((s.overlap_ratio for s in signals), default=0.0),
        overflow=sum(s.overflow_count for s in signals),
        missing_images=sum(s.missing_image_count for s in signals),
        warnings=dict(collections.Counter(w.code.value for w in canonical.warnings)),
        backend=[e.name + " " + e.version for e in canonical.engine_log.engines if e.role.value == "layout_backend"],
    )
    record["clean"] = (
        bool(pages)
        and record["text_loss"] <= TEXT_LOSS_LIMIT
        and record["overlap"] <= OVERLAP_LIMIT
        and record["overflow"] == 0
        and record["missing_images"] == 0
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--format", required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out")
    args = parser.parse_args()
    paths = sorted(p for p in Path(args.folder).rglob(f"*.{args.format}") if p.is_file())[: args.limit]
    if not paths:
        print("검사불가: 표본 없음")
        return 2
    records = []
    sink = open(args.out, "w", encoding="utf-8") if args.out else None  # noqa: SIM115
    for path in paths:
        record = measure(path)
        records.append(record)
        if sink:
            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
            sink.flush()
    if sink:
        sink.close()
    done = [r for r in records if "error" not in r and r["pages"]]
    unrendered = [r for r in records if "error" in r or not r["pages"]]
    clean = sum(r["clean"] for r in done)
    linkable = sum(r["linkable"] for r in done)
    unresolved = sum(r["unresolved"] for r in done)
    small = [r for r in done if r["pages"] <= 10]
    print(
        f"문서 {len(records)}건: 쪽 모델 있음 {len(done)}, 없음 {len(unrendered)}, 오류 {collections.Counter(r.get('error') for r in unrendered if 'error' in r)}"
    )
    print(
        f"깨짐 신호 무결(글 손실 ≤2%, 겹침 ≤0.5%, 넘침 0, 그림 누락 0, 정답 대조 아님): {clean}/{len(done)} = {clean / max(len(done), 1):.4f}"
    )
    print(
        f"LINK_UNRESOLVED 없는 요소 비율: {1 - unresolved / max(linkable, 1):.4f} (요소 {linkable}, 못 이음 {unresolved})"
    )
    print(
        f"10쪽 이하 {len(small)}건 첫 쪽 p95 {percentile([r['first_page_seconds'] for r in small], 0.95):.2f}초, 전체 p95 {percentile([r['seconds'] for r in small], 0.95):.2f}초; 전체 {len(done)}건 최대 {max((r['seconds'] for r in done), default=0):.2f}초"
    )
    for record in sorted(done, key=lambda r: r["unresolved"] / max(r["linkable"], 1), reverse=True)[:8]:
        print(
            f"  {record['name'][:40]} 못 이음 {record['unresolved']}/{record['linkable']} 예 {record['unresolved_ids'][:3]} 쪽 {record['pages']} 손실 {record['text_loss']} 겹침 {record['overlap']} 넘침 {record['overflow']}"
        )
    for record in [r for r in done if not r["clean"]][:8]:
        print(
            f"  깨짐 {record['name'][:40]} 쪽 {record['pages']} 손실 {record['text_loss']} 겹침 {record['overlap']} 넘침 {record['overflow']}"
        )
    for record in unrendered[:8]:
        print(
            f"  없음 {record['name'][:40]} {record.get('error')} {record.get('message', '')[:120]} {record.get('warnings', '')}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
