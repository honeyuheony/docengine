"""문서 하나를 docengine으로 정본으로 바꿔 파싱 품질 채점용 예측 블록(parse-gold/1의 blocks)을 쓴다.

사용: python -m docengine.bench.structure_runner <문서> <json>
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from docengine import api
from docengine.errors import ParseError
from docengine.model import Canonical, Element, FormatCode, Kind

#: 정답이 읽지 않는 본문 밖·개체 내용. 그 아래 요소를 모두 뺀다.
SKIPPED_KINDS = frozenset(
    {
        Kind.COMMENT,
        Kind.NOTES,
        Kind.FOOTNOTE,
        Kind.ENDNOTE,
        Kind.HEADER,
        Kind.FOOTER,
        Kind.PAGE_NUMBER,
        Kind.MASTER_PAGE,
        Kind.CHART,
        Kind.EMBEDDED_OBJECT,
    }
)
#: 자기 글을 가진 블록. 이 밖의 요소(구역·슬라이드·시트·글상자·도형·목록)는 자식만 읽는다.
TEXT_KINDS = frozenset(
    {Kind.PARAGRAPH, Kind.LIST_ITEM, Kind.CAPTION, Kind.CODE_BLOCK, Kind.QUOTE, Kind.FORMULA, Kind.HEADING}
)


class _Collector:
    def __init__(self, image_format: bool) -> None:
        #: 이미지 형식은 쪽 전체가 그림이라 그림 요소 아래 글도 본문이다. 다른 형식의 그림 속 글(OCR)은 정답에 없다.
        self.image_format = image_format
        self.blocks: list[dict[str, Any]] = []

    def skipped(self, element: Element) -> bool:
        return element.kind in SKIPPED_KINDS or (element.kind is Kind.PICTURE and not self.image_format)

    def walk(self, elements: Sequence[Element]) -> None:
        for element in elements:
            if self.skipped(element):
                continue
            if element.kind is Kind.TABLE:
                self.table(element)
                continue
            text = element.text or ""
            if element.kind is Kind.HEADING and text.strip():
                heading = element.heading
                level = heading.level if heading is not None else 0
                # source(등급 출처)는 채점에 쓰지 않고 틀린 원인을 나눌 때 본다.
                source = heading.source.value if heading is not None else None
                self.blocks.append({"kind": "heading", "level": level, "text": text, "source": source})
            elif element.kind in TEXT_KINDS and text.strip():
                self.blocks.append({"kind": "paragraph", "text": text})
            self.walk(element.children)

    def table(self, table: Element) -> None:
        nested: list[Element] = []
        cells = []
        for cell in table.children:
            if cell.kind is not Kind.TABLE_CELL or cell.cell is None:
                continue
            lines = self.cell_lines(cell, nested)
            info = cell.cell
            text = "\n".join(line for line in lines if line.strip())
            cells.append([info.row, info.col, info.row_span, info.col_span, text])
        rows = table.table.rows if table.table is not None else 0
        cols = table.table.cols if table.table is not None else 0
        self.blocks.append({"kind": "table", "rows": rows, "cols": cols, "cells": cells})
        for inner in nested:
            self.table(inner)

    def cell_lines(self, element: Element, nested: list[Element]) -> list[str]:
        """칸 아래 글(제목·문단 구분 없이). 칸 안의 표는 nested에 모아 칸 글에서 뺀다."""
        lines = [element.text] if element.text else []
        for item in element.children:
            if self.skipped(item):
                continue
            if item.kind is Kind.TABLE:
                nested.append(item)
                continue
            lines.extend(self.cell_lines(item, nested))
        return lines


def body_blocks(body: Sequence[Element], image_format: bool) -> list[dict[str, Any]]:
    collector = _Collector(image_format)
    collector.walk(body)
    return collector.blocks


def predicted_blocks(canonical: Canonical) -> list[dict[str, Any]]:
    return body_blocks(canonical.document.body, canonical.metadata.format is FormatCode.IMAGE)


def prediction_record(document: Path) -> dict[str, Any]:
    started = time.monotonic()
    try:
        canonical = api.parse(document)
    except ParseError as error:
        return {"status": "error", "error": f"{error.code.value}: {error.message}", "seconds": _since(started)}
    return {
        "status": "ok",
        "format": str(canonical.metadata.format),
        "engines": [
            {"name": info.name, "role": info.role.value, "version": info.version}
            for info in canonical.engine_log.engines
        ],
        "warnings": sorted({warning.code.value for warning in canonical.warnings}),
        "blocks": predicted_blocks(canonical),
        "seconds": _since(started),
    }


def _since(started: float) -> float:
    return round(time.monotonic() - started, 3)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("document", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    record = prediction_record(args.document)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    temporary.replace(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
