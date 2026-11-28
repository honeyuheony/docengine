"""xlsx 시트 XML을 직접 읽어 시트마다 표 블록 하나를 만든다. 값은 셀에 저장된 원래 값이고 표시 형식을 입히지 않는다.

표 범위는 값이 있는 셀과 병합 범위를 모두 담는 가장 작은 사각형이다. 칸은 값이 있는 셀과 병합 범위의 왼쪽 위 셀이다.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from parse_gold.blocks import Cell, GoldDocument, attribute, child, children, local
from parse_gold.ooxml import main_part, related_part, relationships

_REFERENCE = re.compile(r"([A-Z]+)([0-9]+)")


def _position(reference: str) -> tuple[int, int]:
    """「B3」 → (행 2, 열 1). 0부터 센다."""
    match = _REFERENCE.fullmatch(reference.replace("$", "").upper())
    if match is None:
        raise ValueError(f"셀 주소가 아니다: {reference}")
    column = 0
    for letter in match.group(1):
        column = column * 26 + ord(letter) - ord("A") + 1
    return int(match.group(2)) - 1, column - 1


def _string_item(item: ET.Element) -> str:
    """공유 문자열 si: t 하나이거나 서식 조각 r/t의 이어 붙임. 발음 표기(rPh)는 뺀다."""
    parts: list[str] = []
    for element in item:
        name = local(element.tag)
        if name == "t":
            parts.append(element.text or "")
        elif name == "r":
            text = child(element, "t")
            parts.append(text.text or "" if text is not None else "")
    return "".join(parts)


def _shared_strings(archive: zipfile.ZipFile, workbook: str) -> list[str]:
    part = related_part(archive, workbook, "sharedStrings")
    if part is None or part not in archive.namelist():
        return []
    return [_string_item(item) for item in children(ET.fromstring(archive.read(part)), "si")]


def _cell_text(cell: ET.Element, shared: list[str]) -> str:
    kind = attribute(cell, "t") or "n"
    if kind == "inlineStr":
        inline = child(cell, "is")
        return _string_item(inline) if inline is not None else ""
    value = child(cell, "v")
    raw = value.text or "" if value is not None else ""
    if kind == "s" and raw:
        return shared[int(raw)]
    if kind == "b":
        return "TRUE" if raw == "1" else "FALSE"
    return raw


def _sheet_table(gold: GoldDocument, root: ET.Element, shared: list[str]) -> None:
    values: dict[tuple[int, int], str] = {}
    data = child(root, "sheetData")
    for row in children(data, "row") if data is not None else []:
        for cell in children(row, "c"):
            reference = attribute(cell, "r")
            if reference is None:
                gold.note("주소(r)가 없는 셀을 뺌")
                continue
            text = _cell_text(cell, shared)
            if text.strip():
                values[_position(reference)] = text
    merges: list[tuple[int, int, int, int]] = []
    merge_list = child(root, "mergeCells")
    for merge in children(merge_list, "mergeCell") if merge_list is not None else []:
        first, _, last = (attribute(merge, "ref") or "").partition(":")
        top, left = _position(first)
        bottom, right = _position(last or first)
        merges.append((top, left, bottom, right))
    if not values and not merges:
        gold.note("값이 없는 시트")
        return
    rows = [r for r, _ in values] + [m[0] for m in merges] + [m[2] for m in merges]
    cols = [c for _, c in values] + [m[1] for m in merges] + [m[3] for m in merges]
    top, left = min(rows), min(cols)
    spans = {(m[0], m[1]): (m[2] - m[0] + 1, m[3] - m[1] + 1) for m in merges}
    covered = {(r, c) for m in merges for r in range(m[0], m[2] + 1) for c in range(m[1], m[3] + 1)} - set(spans)
    cells = []
    for position in sorted(set(values) | set(spans)):
        if position in covered:
            gold.note("병합 범위 안쪽 셀의 값을 뺌")
            continue
        row_span, col_span = spans.get(position, (1, 1))
        cells.append(Cell(position[0] - top, position[1] - left, row_span, col_span, values.get(position, "")))
    gold.table(max(rows) - top + 1, max(cols) - left + 1, cells)


def read_xlsx(path: Path) -> GoldDocument:
    gold = GoldDocument("xlsx")
    with zipfile.ZipFile(path) as archive:
        workbook = main_part(archive)
        shared = _shared_strings(archive, workbook)
        targets = {rid: (kind, target) for rid, kind, target in relationships(archive, workbook)}
        root = ET.fromstring(archive.read(workbook))
        sheets = child(root, "sheets")
        for sheet in children(sheets, "sheet") if sheets is not None else []:
            rid = next((v for k, v in sheet.attrib.items() if k.startswith("{") and local(k) == "id"), "")
            kind, target = targets.get(rid, ("", ""))
            if kind != "worksheet" or target not in archive.namelist():
                gold.note("워크시트가 아닌 시트(차트 시트 등)를 뺌")
                continue
            state = attribute(sheet, "state")
            if state == "veryHidden":
                # 프로그램 내부용 시트다. Excel 화면에서 다시 보이게 할 수도 없다.
                gold.note("veryHidden 시트를 뺌")
                continue
            if state == "hidden":
                gold.note("숨긴 시트(정답에 넣음)")
            _sheet_table(gold, ET.fromstring(archive.read(target)), shared)
    return gold
