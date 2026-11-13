"""정본 → DoclingDocument JSON(REQ-MOD-083). docling-core 없이 만들고, 2.90.0이 읽는지는 시험의 스키마로 확인한다."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from docengine.model import Canonical, Element, Kind
from docengine.model.grid import check_table_grids

#: docling-core 2.90.0의 DoclingDocument 스키마 판.
DOCLING_VERSION = "1.10.0"
_TEXT_LABELS = {
    Kind.PARAGRAPH: "text",
    Kind.CAPTION: "caption",
    Kind.HEADING: "section_header",
    Kind.LIST_ITEM: "list_item",
    Kind.FORMULA: "formula",
    Kind.CODE_BLOCK: "code",
}
_FURNITURE_LABELS = {Kind.HEADER: "page_header", Kind.FOOTER: "page_footer", Kind.PAGE_NUMBER: "page_footer"}
_PICTURE_LABELS = {Kind.PICTURE: "picture", Kind.CHART: "chart"}


@dataclass
class _Exported:
    texts: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    pictures: list[dict[str, Any]] = field(default_factory=list)
    body: list[dict[str, str]] = field(default_factory=list)
    furniture: list[dict[str, str]] = field(default_factory=list)

    def add(self, collection: str, item: dict[str, Any], layer: str) -> None:
        items: list[dict[str, Any]] = getattr(self, collection)
        reference = f"#/{collection}/{len(items)}"
        root = "#/furniture" if layer == "furniture" else "#/body"
        items.append({"self_ref": reference, "parent": {"$ref": root}, "children": [], "content_layer": layer, **item})
        (self.furniture if layer == "furniture" else self.body).append({"$ref": reference})


def _provenance(element: Element) -> list[dict[str, Any]]:
    letters = len(element.text or "")
    return [
        {
            "page_no": anchor.page,
            "bbox": {"l": box[0], "t": box[1], "r": box[2], "b": box[3], "coord_origin": "TOPLEFT"},
            "charspan": [0, letters],
        }
        for anchor in element.anchors
        for box in anchor.boxes
    ]


def _descendants(elements: Iterable[Element]) -> Iterator[Element]:
    for element in elements:
        yield element
        yield from _descendants(element.children)


def _table_item(table: Element) -> dict[str, Any]:
    cells = []
    for child in table.children:
        if child.kind is not Kind.TABLE_CELL or child.cell is None:
            continue
        # 칸 안 표의 글도 칸 글에 잇는다. DoclingDocument 표 칸은 글 하나만 담는다. md·csv 칸은 글을 칸 요소에 둔다.
        lines = [e.latex or e.text for e in _descendants((child,)) if e.text]
        cells.append(
            {
                "row_span": child.cell.row_span,
                "col_span": child.cell.col_span,
                "start_row_offset_idx": child.cell.row,
                "end_row_offset_idx": child.cell.row + child.cell.row_span,
                "start_col_offset_idx": child.cell.col,
                "end_col_offset_idx": child.cell.col + child.cell.col_span,
                "text": "\n".join(lines),
                "column_header": child.cell.header,
            }
        )
    rows = table.table.rows if table.table else 0
    cols = table.table.cols if table.table else 0
    return {
        "label": "table",
        "prov": _provenance(table),
        "data": {"table_cells": cells, "num_rows": rows, "num_cols": cols},
    }


def _export(elements: Iterable[Element], exported: _Exported, layer: str, label: str | None = None) -> None:
    for element in elements:
        element_layer = "invisible" if element.hidden else layer
        if element.kind is Kind.TABLE:
            exported.add("tables", _table_item(element), element_layer)
            continue
        if element.kind in _PICTURE_LABELS:
            item = {"label": _PICTURE_LABELS[element.kind], "prov": _provenance(element)}
            exported.add("pictures", item, element_layer)
        elif element.text and element.kind is not Kind.LINK:
            exported.add("texts", _text_item(element, label), element_layer)
        _export(element.children, exported, element_layer, label)


def _text_item(element: Element, label: str | None) -> dict[str, Any]:
    if element.list_item is not None:
        text_label = "list_item"
    elif element.kind is Kind.PARAGRAPH and label:
        text_label = label
    else:
        text_label = _TEXT_LABELS.get(element.kind) or _FURNITURE_LABELS.get(element.kind) or "text"
    text: dict[str, Any] = {
        "label": text_label,
        "prov": _provenance(element),
        "orig": element.text,
        "text": element.latex or element.text,
    }
    if text_label == "section_header":
        text["level"] = min(element.heading.level if element.heading else 1, 100)
    if text_label == "list_item" and element.list_item:
        text["marker"] = element.list_item.marker
    return text


def docling_document(canonical: Canonical) -> dict[str, Any]:
    # num_rows·num_cols를 받은 쪽이 그 크기로 격자를 만든다. 엔진을 거치지 않은 정본도 여기서 막는다.
    check_table_grids(canonical.document)
    exported = _Exported()
    document = canonical.document
    _export(document.body, exported, "body")
    _export(document.notes, exported, "body", "footnote")
    for element in document.furniture:
        # PDF 머리말은 글을 요소 자신에 두고, hwp5 머리말은 자식 문단에 둔다.
        if element.text:
            exported.add("texts", _text_item(element, None), "furniture")
        _export(element.children, exported, "furniture", _FURNITURE_LABELS.get(element.kind))
    return {
        "schema_name": "DoclingDocument",
        "version": DOCLING_VERSION,
        "name": canonical.metadata.title or canonical.metadata.sha256 or "document",
        "furniture": {
            "self_ref": "#/furniture",
            "children": exported.furniture,
            "content_layer": "furniture",
            "name": "_root_",
            "label": "unspecified",
        },
        "body": {
            "self_ref": "#/body",
            "children": exported.body,
            "content_layer": "body",
            "name": "_root_",
            "label": "unspecified",
        },
        "groups": [],
        "texts": exported.texts,
        "pictures": exported.pictures,
        "tables": exported.tables,
        "key_value_items": [],
        "form_items": [],
        "pages": {
            str(page.page): {"size": {"width": page.width, "height": page.height}, "page_no": page.page}
            for page in canonical.pages or ()
        },
    }
