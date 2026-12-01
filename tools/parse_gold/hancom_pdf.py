"""한컴 정답 PDF 한 쪽을 정답 블록으로 옮긴다. 글은 PDF 글 층, 표는 그은 선(pymupdf find_tables), 제목은 개요 책갈피에서 읽는다.

pymupdf는 점수판 묶음(bench)에만 있어 함수 안에서 불러온다.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from parse_gold.blocks import Cell, GoldDocument

#: 한컴 PDF 책갈피 맨 위 두 단계는 문서 이름(output…)과 묶음 이름(「개요」·「책갈피」)이다. 개요 문단은 「개요」 아래 셋째 단계부터다.
OUTLINE_GROUP = "개요"
OUTLINE_FIRST_LEVEL = 3
#: 줄 잇기: 같은 글자 크기로 보는 차이(pt)와 줄 사이 빈 높이의 상한(글자 크기 배수). 한컴 PDF는 줄마다 글 블록이 따로다.
SAME_SIZE_PT = 0.5
#: 측정함: kr_156369052 1쪽에서 문단 안 줄 사이는 0.32~0.4배, 문단 사이는 1.54배 이상이었다. 다른 쪽은 손 대조로만 봤다.
LINE_GAP_RATIO = 0.6
#: 점선 조각: 이보다 짧은 선은 점선의 한 조각으로 보고, 같은 축 위에서 틈이 DOT_GAP_PT 이하인 조각을 한 선으로 잇는다.
#: 측정함: hwpctl_ParameterSetID_Item 1쪽의 점선 세로선은 0.5pt 조각과 0.7pt 틈이다. pymupdf는 3pt보다 짧은 경로를 버려 칸 경계를 놓쳤다.
DOT_MAX_PT = 3.0
DOT_GAP_PT = 1.5
#: 이어 붙인 점선이 이보다 짧으면 선으로 넘기지 않는다. 검증 안 됨: 글자 밑줄 점선을 거르려고 어림한 값.
DOTTED_MIN_PT = 5.0
#: 이보다 얇은 칠하기 사각형만 선으로 본다. 측정함: kr_156369052 1쪽의 노란 강조 배경, law_17337787 1쪽의 흰 칸 배경이 표로 잡혔다.
THIN_FILL_PT = 2.0
#: 두 변이 모두 이 길이(pt) 이하이고 얇지 않은 칠한 도형은 벡터로 그린 글자 모양이라 표 안에서는 선 후보에서 뺀다. 보도자료 kr_156369049 1쪽에서
#: 「전」「화」를 그린 도형(10×11pt)의 변이 find_tables의 좌표 묶기(3pt)로 이웃 세로선(417.9pt)을 411.0pt로 끌어가 전화번호 여덟 칸이 한 칸이 됐다.
GLYPH_SHAPE_MAX_PT = 15.0
#: 칸 경계 좌표를 같은 값으로 묶는 폭(pt). find_tables가 이웃 칸 경계를 소수점 아래에서 다르게 낼 때가 있다.
GRID_SNAP_PT = 1.0


@dataclass
class _Line:
    box: tuple[float, float, float, float]
    size: float
    text: str
    #: 이 줄로 시작한 문단의 마지막 줄(문단을 이을지 볼 때 쓴다).
    last: _Line | None = None


@dataclass
class _Table:
    box: tuple[float, float, float, float]
    xs: list[float]
    ys: list[float]
    cells: list[tuple[float, float, float, float]]
    texts: dict[int, list[str]] = field(default_factory=dict)


def outline_titles(document: Any, page_number: int) -> list[tuple[int, str]]:
    """page_number(1부터) 쪽에 걸린 개요 책갈피의 (단계, 제목). 「책갈피」 묶음 아래 사용자 책갈피는 제목이 아니다."""
    found = []
    group = None
    for level, title, page, *_ in document.get_toc():
        if level == OUTLINE_FIRST_LEVEL - 1:
            group = title.strip()
        elif level >= OUTLINE_FIRST_LEVEL and group == OUTLINE_GROUP and page == page_number:
            found.append((level - OUTLINE_FIRST_LEVEL + 1, title.strip()))
    return found


def hangul_count(page: Any) -> int:
    return sum("가" <= char <= "힣" for char in page.get_text())


def _key(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split()).lower()


def _snap(values: list[float]) -> list[float]:
    snapped: list[float] = []
    for value in sorted(values):
        if not snapped or value - snapped[-1] > GRID_SNAP_PT:
            snapped.append(value)
    return snapped


def _index(edges: list[float], value: float) -> int:
    return min(range(len(edges)), key=lambda i: abs(edges[i] - value))


def _dotted_lines(page: Any) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """짧은 조각으로 그린 가로·세로 점선을 이어 붙인 선. find_tables의 add_lines로 넘긴다."""
    pieces: dict[tuple[str, float], list[tuple[float, float]]] = {}
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            start, end = item[1], item[2]
            if abs(start.x - end.x) < 0.2 and abs(start.y - end.y) < DOT_MAX_PT:
                pieces.setdefault(("v", round(start.x, 1)), []).append((min(start.y, end.y), max(start.y, end.y)))
            elif abs(start.y - end.y) < 0.2 and abs(start.x - end.x) < DOT_MAX_PT:
                pieces.setdefault(("h", round(start.y, 1)), []).append((min(start.x, end.x), max(start.x, end.x)))
    lines = []
    for (axis, position), parts in pieces.items():
        joined: list[list[float]] = []
        for low, high in sorted(parts):
            if joined and low - joined[-1][1] <= DOT_GAP_PT:
                joined[-1][1] = max(joined[-1][1], high)
            else:
                joined.append([low, high])
        for low, high in joined:
            if high - low >= DOTTED_MIN_PT:
                lines.append(
                    ((position, low), (position, high)) if axis == "v" else ((low, position), (high, position))
                )
    return lines


def _wide_fill(drawing: dict[str, Any]) -> bool:
    return bool(drawing["type"] == "f" and min(drawing["rect"].width, drawing["rect"].height) > THIN_FILL_PT)


def _glyph_shape(drawing: dict[str, Any]) -> bool:
    rect = drawing["rect"]
    return (
        "f" in drawing["type"]
        and max(rect.width, rect.height) <= GLYPH_SHAPE_MAX_PT
        and min(rect.width, rect.height) > THIN_FILL_PT
    )


def _tables(page: Any) -> list[_Table]:
    """그은 선으로 둘러싼 표. pymupdf는 열이 하나뿐인 표를 표로 내지 않아 그 글은 문단이 된다."""
    import pymupdf  # type: ignore[import-untyped]  # 점수판 묶음(bench)에만 있다

    tables = []
    # use_layout=False: pymupdf 2.0 기본값은 쪽 배치 분석으로 표를 잘라 마지막 행이 빈 표를 엉뚱한 격자로 읽는다(합성 표로 확인).
    # 넓게 칠한 사각형(강조 배경·흰 칸 배경)의 변은 그은 선이 아니라 뺀다. 얇게 칠한 사각형은 선 대신 쓰여 남긴다.
    paths = [d for d in page.get_drawings() if not _wide_fill(d)]
    dotted = _dotted_lines(page)
    for found in page.find_tables(use_layout=False, paths=paths, add_lines=dotted).tables:
        box = pymupdf.Rect(found.bbox)
        lines_only = [d for d in paths if not (_glyph_shape(d) and box.contains(d["rect"]))]
        # 표 안에 글자 모양 도형이 있을 때만 그것을 빼고 같은 자리에서 다시 찾는다. 쪽 전체에서 빼면 차트 축·점선이 표로 잡혔다(kr_156369027).
        if len(lines_only) < len(paths):
            clip = pymupdf.Rect(box.x0 - 1, box.y0 - 1, box.x1 + 1, box.y1 + 1)
            again = page.find_tables(clip=clip, use_layout=False, paths=lines_only, add_lines=dotted).tables
            found = again[0] if len(again) == 1 else found
        cells = [tuple(cell) for cell in found.cells if cell is not None]
        xs = _snap([value for cell in cells for value in (cell[0], cell[2])])
        ys = _snap([value for cell in cells for value in (cell[1], cell[3])])
        tables.append(_Table(tuple(found.bbox), xs, ys, cells))
    return tables


def _inside(box: tuple[float, float, float, float], x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _groups(chars: list[dict[str, Any]]) -> list[tuple[float, float, str]]:
    """공백 두 칸 이상으로 떨어진 글자 묶음의 (가운데 x, 가운데 y, 글). 앞뒤 공백 하나는 묶음에 붙인다."""
    groups: list[list[dict[str, Any]]] = [[]]
    blanks = 0
    for char in chars:
        blanks = blanks + 1 if not char["c"].strip() else 0
        if blanks == 2 and groups[-1]:
            groups.append([])
        if blanks < 2:
            groups[-1].append(char)
    found = []
    for group in groups:
        text = "".join(char["c"] for char in group)
        if text.strip():
            boxes = [char["bbox"] for char in group if char["c"].strip()]
            x = (min(box[0] for box in boxes) + max(box[2] for box in boxes)) / 2
            y = (min(box[1] for box in boxes) + max(box[3] for box in boxes)) / 2
            found.append((x, y, text))
    return found


def _lines(page: Any) -> list[tuple[_Line, list[tuple[float, float, str]]]]:
    """글 층 줄을 내용 흐름 차례로. 줄마다 글 묶음의 (가운데 x, 가운데 y, 글)도 돌려준다.

    칸은 묶음마다 정한다. 한컴 PDF는 서식 표의 이름 칸과 값 칸 글을 공백 여러 칸으로 이은 한 조각으로 쓰기도 한다(law_17337787 1쪽).
    """
    lines = []
    for block in page.get_text("rawdict", sort=False)["blocks"]:
        for line in block.get("lines", ()):
            spans = [(span, "".join(char["c"] for char in span["chars"])) for span in line["spans"]]
            if not any(text.strip() for _, text in spans):
                continue
            pieces = [piece for span, _ in spans for piece in _groups(span["chars"])]
            size = max(spans, key=lambda item: len(item[1].strip()))[0]["size"]
            text = "".join(text for _, text in spans).strip()
            lines.append((_Line(tuple(line["bbox"]), size, text), pieces))
    return lines


def _continues(previous: _Line | None, line: _Line) -> bool:
    if previous is None or abs(previous.size - line.size) > SAME_SIZE_PT:
        return False
    gap = line.box[1] - previous.box[3]
    return line.box[1] > previous.box[1] + line.size / 2 and gap <= line.size * LINE_GAP_RATIO


def _blocks_of_lines(
    lines: list[_Line], titles: list[tuple[int, str]], gold: GoldDocument
) -> list[tuple[_Line, dict[str, Any]]]:
    """표 밖 줄을 문단과 개요 제목으로 묶는다. 제목은 이어지는 줄을 붙여 책갈피 제목과 글이 같아지면 정한다."""
    blocks: list[tuple[_Line, dict[str, Any]]] = []
    waiting = list(titles)
    index = 0
    while index < len(lines):
        heading = None
        for title in waiting:
            joined = ""
            for end in range(index, len(lines)):
                joined += _key(lines[end].text)
                if not _key(title[1]).startswith(joined):
                    break
                if joined == _key(title[1]):
                    heading = (title, end)
                    break
            if heading is not None:
                break
        if heading is not None:
            (level, _), end = heading
            waiting.remove(heading[0])
            text = " ".join(line.text for line in lines[index : end + 1])
            blocks.append((lines[index], {"kind": "heading", "level": level, "text": text}))
            index = end + 1
            continue
        if blocks and blocks[-1][1]["kind"] == "paragraph" and _continues(blocks[-1][0].last, lines[index]):
            blocks[-1][1]["text"] += " " + lines[index].text
            blocks[-1][0].last = lines[index]
        else:
            blocks.append((lines[index], {"kind": "paragraph", "text": lines[index].text}))
            lines[index].last = lines[index]
        index += 1
    if waiting:
        gold.note("글 층에서 찾지 못한 개요 책갈피", len(waiting))
    return blocks


def read_pdf_page(path: Path, page_index: int) -> GoldDocument:
    import pymupdf  # type: ignore[import-untyped]  # 점수판 묶음(bench)에만 있다

    gold = GoldDocument("image")
    with pymupdf.open(path) as document:
        page = document[page_index]
        titles = outline_titles(document, page_index + 1)
        tables = _tables(page)
        outside_lines: list[_Line] = []
        for line, pieces in _lines(page):
            outside: list[str] = []
            in_cells: dict[tuple[int, int], list[str]] = {}
            for x, y, piece in pieces:
                table = next((number for number, t in enumerate(tables) if _inside(t.box, x, y)), None)
                if table is None:
                    outside.append(piece)
                    continue
                cell = next((i for i, c in enumerate(tables[table].cells) if _inside(c, x, y)), None)
                if cell is None:
                    gold.note("표 안 칸 밖 글 묶음을 뺌")
                    continue
                in_cells.setdefault((table, cell), []).append(piece)
            for (table, cell), parts in in_cells.items():
                tables[table].texts.setdefault(cell, []).append("".join(parts).strip())
            if "".join(outside).strip():
                line.text = "".join(outside).strip()
                outside_lines.append(line)
        # 한컴 PDF는 떠 있는 표·글상자를 본문 뒤에 그리므로 블록은 쪽 위치(윗변, 왼쪽) 차례로 둔다. 다단 쪽에서는 틀린다.
        placed = [((line.box[1], line.box[0]), block) for line, block in _blocks_of_lines(outside_lines, titles, gold)]
        for table in tables:
            if not table.texts:
                gold.note("글 없는 표를 뺌")
                continue
            cells = []
            for index, box in enumerate(table.cells):
                row, col = _index(table.ys, box[1]), _index(table.xs, box[0])
                rows, cols = _index(table.ys, box[3]) - row, _index(table.xs, box[2]) - col
                cells.append(Cell(row, col, max(1, rows), max(1, cols), "\n".join(table.texts.get(index, []))))
            cells.sort(key=lambda cell: (cell.row, cell.col))
            block = {
                "kind": "table",
                "rows": len(table.ys) - 1,
                "cols": len(table.xs) - 1,
                "cells": [cell.as_list() for cell in cells],
            }
            placed.append(((table.box[1], table.box[0]), block))
    gold.blocks = [block for _, block in sorted(placed, key=lambda item: item[0])]
    return gold
