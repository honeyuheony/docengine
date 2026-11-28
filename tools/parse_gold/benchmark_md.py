"""opendataloader-bench 정답 md(ground-truth/markdown)를 정답 블록으로 바꾼다. 이미지 정답은 이 md를 쓴다.

빈 줄로 나뉜 덩어리가 블록 하나다. 「# 」로 시작하는 한 줄은 제목, <table>…</table>은 표, 나머지는 문단이다.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from parse_gold.blocks import Cell, GoldDocument

_HEADING = re.compile(r"(#{1,6})\s+(.*)")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_EMPHASIS = re.compile(r"\*{1,3}|_{2,3}")


class _TableParser(HTMLParser):
    """<tr>·<td>·<th>와 rowspan·colspan만 본다. 칸 위치는 위 행 병합이 차지한 열을 건너뛰어 정한다."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[tuple[int, int, str]]] = []
        self._cell: list[str] | None = None
        self._spans = (1, 1)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            values = dict(attrs)
            self._spans = (int(values.get("rowspan") or 1), int(values.get("colspan") or 1))
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            if not self.rows:
                self.rows.append([])
            text = " ".join(" ".join(self._cell).split())
            self.rows[-1].append((self._spans[0], self._spans[1], text))
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def cells(self) -> tuple[int, int, list[Cell]]:
        taken: set[tuple[int, int]] = set()
        placed: list[Cell] = []
        for row_index, row in enumerate(self.rows):
            column = 0
            for row_span, col_span, text in row:
                while (row_index, column) in taken:
                    column += 1
                placed.append(Cell(row_index, column, row_span, col_span, text))
                taken.update(
                    (r, c) for r in range(row_index, row_index + row_span) for c in range(column, column + col_span)
                )
                column += col_span
        cols = max((cell.col + cell.col_span for cell in placed), default=0)
        rows = max([len(self.rows), *(cell.row + cell.row_span for cell in placed)])
        return rows, cols, placed


def _clean(text: str) -> str:
    return _EMPHASIS.sub("", _IMAGE.sub("", text))


def read_benchmark_md(markdown: str, format_name: str = "image") -> GoldDocument:
    gold = GoldDocument(format_name)
    lines = markdown.splitlines()
    chunk: list[str] = []
    index = 0

    def flush() -> None:
        text = " ".join(line.strip() for line in chunk if line.strip())
        chunk.clear()
        if not text:
            return
        if (match := _HEADING.fullmatch(text)) is not None:
            gold.heading(len(match.group(1)), _clean(match.group(2)).strip())
        else:
            gold.paragraph(_clean(text))

    while index < len(lines):
        line = lines[index]
        if "<table" in line:
            flush()
            html = []
            while index < len(lines):
                html.append(lines[index])
                if "</table>" in lines[index]:
                    break
                index += 1
            parser = _TableParser()
            parser.feed("\n".join(html))
            rows, cols, cells = parser.cells()
            gold.table(rows, cols, cells)
        elif not line.strip():
            flush()
        elif _HEADING.fullmatch(line.strip()):
            flush()
            chunk.append(line)
            flush()
        else:
            chunk.append(line)
        index += 1
    flush()
    return gold
