"""엔진 결과 파일: 비교 대상 엔진이 문서 하나를 그린 결과(쪽 크기, 글자, 그림 상자, 쪽 SVG)를 담는 JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RESULT_FORMAT = "docengine.bench.result/1"
GLYPH_FIELDS = ("char", "x", "y", "size", "x0", "y0", "x1", "y1", "line", "font")

Box = tuple[float, float, float, float]
"""(x0, y0, x1, y1) pt."""
Rect = tuple[float, float, float, float]
"""(x, y, 폭, 높이) pt."""


@dataclass(frozen=True)
class EngineGlyph:
    char: str
    x: float
    y: float
    size: float
    #: 글자 상자. 회전한 글자처럼 엔진이 상자를 정하지 않은 글자는 None이다.
    box: Box | None
    #: 같은 쪽 안 줄 번호. 줄에 속하지 않은 글자는 None이다.
    line: int | None
    font: str


@dataclass(frozen=True)
class EnginePage:
    width: float
    height: float
    glyphs: tuple[EngineGlyph, ...]
    images: tuple[Rect, ...]
    svg: Path | None
    #: 쪽 HTML(글 층 포함)과 문서 모델 쪽 글. 정본을 내는 엔진만 있다.
    html: Path | None = None
    model_text: str | None = None


@dataclass(frozen=True)
class EngineResult:
    doc_id: str
    status: str
    error: str | None
    engine: dict[str, Any]
    pages: tuple[EnginePage, ...]
    render_seconds: float | None
    #: 엔진 깨짐 신호로 판정한 문서 깨짐(TH-16). 신호를 내지 않는 엔진은 None.
    broken: bool | None = None
    #: (대응표가 있는 글자 수, 배치된 문단 글자 수). 정본을 내지 않는 엔진은 None.
    glyph_map: tuple[int, int] | None = None
    #: 조판 백엔드를 쓴 문서에만 있다. 판정에는 쓰지 않고 보고서 집계에만 쓴다.
    layout_backend: str | None = None
    layout_format: str | None = None
    font_substitution: str | None = None
    #: 원래 글꼴과 다른 글꼴로 조판한 글꼴 [원래 이름, 쓴 이름, 대체 종류]. 조판 백엔드를 쓴 문서에만 있다.
    substituted_fonts: tuple[tuple[str, str, str], ...] | None = None
    #: 연결 조회로 찾은 구절과 쪽별 상자(TH-44, docengine.bench.phrases). 정본을 내지 않는 엔진은 None.
    phrases: tuple[dict[str, Any], ...] | None = None

    @property
    def rendered(self) -> bool:
        return self.status == "ok"


def failed_result(doc_id: str, engine: dict[str, Any], error: str, seconds: float | None) -> dict[str, Any]:
    return {
        "format": RESULT_FORMAT,
        "doc_id": doc_id,
        "engine": engine,
        "glyph_fields": list(GLYPH_FIELDS),
        "status": "render_failed",
        "error": error,
        "pages": [],
        "render_seconds": seconds,
    }


def _glyph(row: list[Any], fonts: list[str]) -> EngineGlyph:
    char, x, y, size, x0, y0, x1, y1, line, font = row
    box = None if x0 is None else (float(x0), float(y0), float(x1), float(y1))
    return EngineGlyph(str(char), float(x), float(y), float(size), box, line, fonts[font])


def read_engine_result(path: Path) -> EngineResult:
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("format") != RESULT_FORMAT or tuple(record.get("glyph_fields", ())) != GLYPH_FIELDS:
        raise ValueError(f"{path}: 엔진 결과 형식이 {RESULT_FORMAT}(글자 필드 {GLYPH_FIELDS})가 아니다")
    pages = tuple(
        EnginePage(
            width=float(page["width"]),
            height=float(page["height"]),
            glyphs=tuple(_glyph(row, page["fonts"]) for row in page["glyphs"]),
            images=tuple((float(x), float(y), float(w), float(h)) for x, y, w, h in page["images"]),
            svg=path.parent / page["svg"] if page.get("svg") else None,
            html=path.parent / page["html"] if page.get("html") else None,
            model_text=page.get("model_text"),
        )
        for page in record["pages"]
    )
    return EngineResult(
        doc_id=record["doc_id"],
        status=record["status"],
        error=record.get("error"),
        engine=record["engine"],
        pages=pages,
        render_seconds=record.get("render_seconds"),
        broken=record.get("broken"),
        glyph_map=tuple(record["glyph_map"]) if "glyph_map" in record else None,
        layout_backend=record.get("layout_backend"),
        layout_format=record.get("layout_format"),
        font_substitution=record.get("font_substitution"),
        substituted_fonts=tuple(tuple(f) for f in record["substituted_fonts"])
        if "substituted_fonts" in record
        else None,
        phrases=tuple(record["phrases"]) if "phrases" in record else None,
    )
