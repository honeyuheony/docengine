"""docengine 형식 엔진으로 문서 하나(hwp5·pdf·오피스)를 정본으로 바꾸고 엔진 결과 파일(docengine.bench.result 형식)을 쓴다.

사용: python -m docengine.bench.docengine_runner <문서> <json> [--password P] [--svg-dir DIR] [--doc-id ID]
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Protocol

from docengine import api
from docengine.bench.canonical_result import result_record
from docengine.bench.phrases import phrase_records
from docengine.bench.result import failed_result
from docengine.engines import detect
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, FormatCode
from docengine.view.breakage import document_broken
from docengine.view.html import page_html
from docengine.view.svg import page_svg
from docengine.view.text_layer import model_page_text, text_layer

ENGINE_NAME = "docengine"


class _Conversion(Protocol):
    @property
    def canonical(self) -> Canonical: ...
    @property
    def images(self) -> dict[str, tuple[bytes, str]]: ...


@dataclasses.dataclass(frozen=True)
class _ParsedConversion:
    canonical: Canonical
    images: dict[str, tuple[bytes, str]]


#: 조판 백엔드로 쪽을 만드는 형식. 쪽이 없으면 그리기 실패로 센다.
LAYOUT_FORMATS = frozenset({FormatCode.DOCX, FormatCode.PPTX, FormatCode.XLSX, FormatCode.DOC, FormatCode.PPT})


def _convert(data: bytes, password: str | None, filename: str) -> _Conversion:
    """서명으로 고른 형식 엔진의 convert를 부른다. 없는 설치 묶음의 엔진은 불러오지 않는다."""
    fmt = detect(data, filename).format
    if fmt is FormatCode.PDF:
        from docengine.engines.pdf import convert as convert_pdf

        return convert_pdf(data, password)
    if fmt is FormatCode.HWP5:
        from docengine.engines.hwp import convert as convert_hwp

        return convert_hwp(data, password)
    if fmt in LAYOUT_FORMATS:
        images: dict[str, tuple[bytes, str]] = {}
        canonical = api.parse(data, filename=filename, password=password, images=images)
        if not canonical.pages:
            degraded = [w.message for w in canonical.warnings if w.code is WarningCode.RENDER_DEGRADED]
            raise ParseError(ErrorCode.MISSING_COMPONENT, "쪽 모델이 없다: " + "; ".join(degraded)[:500])
        return _ParsedConversion(canonical, images)
    raise ParseError(ErrorCode.MISSING_COMPONENT, f"{fmt} 형식은 점수판 러너가 그리지 못한다")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("document", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--password")
    parser.add_argument("--svg-dir", type=Path)
    parser.add_argument("--doc-id", default="")
    args = parser.parse_args()
    engine: dict[str, Any] = {"name": ENGINE_NAME, "python": sys.executable}
    started = time.monotonic()
    try:
        conversion = _convert(args.document.read_bytes(), args.password, args.document.name)
    except ParseError as error:
        # 그리기 실패는 결과 파일에 적어 채점이 「그리기 성공」 조건으로 센다.
        record = failed_result(args.doc_id, engine, f"{error.code.value}: {error.message}", None)
        # 실패도 깨짐 신호다(REQ-VIEW-030).
        record["broken"] = True
    else:
        canonical = conversion.canonical
        engine["engines"] = [
            {"name": info.name, "role": info.role.value, "version": info.version}
            for info in canonical.engine_log.engines
        ]
        engine["version"] = canonical.engine_log.engines[0].version
        svg_names: list[str | None] = []
        views: list[dict[str, str]] = []
        for page in canonical.pages or ():
            if args.svg_dir is None:
                svg_names.append(None)
                views.append({})
                continue
            args.svg_dir.mkdir(parents=True, exist_ok=True)
            svg_path = args.svg_dir / f"p{page.page:04d}.svg"
            svg_path.write_text(page_svg(page, conversion.images), encoding="utf-8")
            html_path = args.svg_dir / f"p{page.page:04d}.html"
            layer = text_layer(canonical, page.page)
            html_path.write_text(page_html(page, conversion.images, layer), encoding="utf-8")
            svg_names.append(os.path.relpath(svg_path, args.output.parent))
            views.append(
                {
                    "html": os.path.relpath(html_path, args.output.parent),
                    "model_text": model_page_text(canonical, page.page),
                }
            )
        record = result_record(canonical, args.doc_id, engine, svg_names, 0.0)
        for page_record, view in zip(record["pages"], views, strict=True):
            page_record.update(view)
        record["broken"] = document_broken(canonical.breakage)
        record["breakage"] = [dataclasses.asdict(signals) for signals in canonical.breakage]
        record["phrases"] = phrase_records(canonical, args.doc_id)
    record["render_seconds"] = round(time.monotonic() - started, 3)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
