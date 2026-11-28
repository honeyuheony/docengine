"""정답 블록(제목·문단·표)과 XML 이름 도우미. 블록 차례가 정답 읽는 차례다."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

SCHEMA = "parse-gold/1"


def local(tag: str) -> str:
    """이름공간을 뗀 요소 이름. OOXML Transitional·Strict처럼 이름공간이 다른 판을 같은 규칙으로 읽는다."""
    return tag.rsplit("}", 1)[-1]


def attribute(element: ET.Element, name: str) -> str | None:
    """이름공간과 상관없이 local 이름이 name인 속성 값."""
    for key, value in element.attrib.items():
        if local(key) == name:
            return value
    return None


def children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if local(child.tag) == name]


def child(element: ET.Element, name: str) -> ET.Element | None:
    return next((item for item in element if local(item.tag) == name), None)


@dataclass
class Cell:
    row: int
    col: int
    row_span: int
    col_span: int
    text: str

    def as_list(self) -> list[Any]:
        return [self.row, self.col, self.row_span, self.col_span, self.text]


@dataclass
class GoldDocument:
    format: str
    blocks: list[dict[str, Any]] = field(default_factory=list)
    #: 정답에서 뺀 것과 그 수(예: 「글상자 문단 3개를 뺐다」). 문서별 한계 기록이다.
    notes: dict[str, int] = field(default_factory=dict)

    def heading(self, level: int, text: str) -> None:
        if text.strip():
            self.blocks.append({"kind": "heading", "level": level, "text": text})

    def paragraph(self, text: str) -> None:
        if text.strip():
            self.blocks.append({"kind": "paragraph", "text": text})

    def table(self, rows: int, cols: int, cells: list[Cell]) -> None:
        self.blocks.append({"kind": "table", "rows": rows, "cols": cols, "cells": [cell.as_list() for cell in cells]})

    def note(self, name: str, count: int = 1) -> None:
        self.notes[name] = self.notes.get(name, 0) + count

    def as_json(self, source: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "format": self.format,
            "source": source,
            "blocks": self.blocks,
            "notes": dict(sorted(self.notes.items())),
        }
