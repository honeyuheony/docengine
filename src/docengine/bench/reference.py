"""정답 PDF(원본 프로그램의 인쇄 PDF)를 읽어 쪽마다 글자 원점·글자 상자·비트맵 상자를 돌려준다."""

from __future__ import annotations

import functools
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import pymupdf as _pymupdf

from docengine.bench.canonical_result import symbol_text
from docengine.bench.result import Box, Rect

#: 한글 PDF는 글자를 600dpi 장치 점(0.12pt) 단위로 찍는다(rea-hwp bench/accuracy.py).
DEVICE_PT = 0.12
#: 쪽 맞춤 행렬로 볼 0.12와의 차이 한계(rea-hwp bench/accuracy.py, 실측 0.119869~0.119935).
FIT_WINDOW = 0.0005
#: pymupdf 함수 다수에 형식 표시가 없어(mypy no-untyped-call) Any로 다룬다.
pymupdf: Any = _pymupdf
_FIT_CM = re.compile(rb"([\d.]+) 0(?:\.0+)? 0(?:\.0+)? -([\d.]+) 0(?:\.0+)? [\d.]+ cm")
_REFERENCE = re.compile(r"(\d+) 0 R")
_DRAW = re.compile(rb"/([^\s/\[\]<>()]+)\s+Do\b")
#: 빈 비트맵 판정: 모든 화소의 RGB가 이 값 이상이면 보이지 않는 비트맵이다. 검증 안 됨: 흰색 가까운 값으로 정했다(달 사진 배경 회색 204는 빈 것이 아니다).
BLANK_BRIGHTNESS = 250
#: 이보다 화소가 많은 비트맵은 빈 것인지 보지 않는다(채점 시간 상한). 검증 안 됨: 임의로 정한 값.
BLANK_MAX_PIXELS = 4_000_000
#: 표 선으로 셀 가로·세로 선의 최소 길이(pt). 검증 안 됨: TH-13 선별용 특징을 고르려고 정한 값.
RULE_MIN_PT = 20.0
#: 쪽 하나에 가로선·세로선이 각각 이만큼 넘으면 표가 있는 쪽으로 본다. 검증 안 됨: 위와 같은 용도로 정한 값.
TABLE_RULES = 3


@dataclass(frozen=True)
class ReferenceChar:
    char: str
    x: float
    y: float
    font: str
    box: Box


@dataclass(frozen=True)
class ReferencePage:
    width: float
    height: float
    chars: tuple[ReferenceChar, ...]
    images: tuple[Rect, ...]
    #: images 가운데 보이는 화소가 없는 비트맵의 번호.
    blank_images: frozenset[int] = frozenset()
    #: images 가운데 tiling pattern 칸으로 무늬를 칠한 비트맵의 번호. get_image_info는 이 비트맵을 패턴 원점(쪽 왼쪽 아래)에 둔다.
    pattern_images: frozenset[int] = frozenset()
    #: images 가운데 shading(그라데이션) 채우기의 번호. get_image_info가 화소 자료 없이(size 0) 채운 범위를 그림처럼 알린다.
    shading_images: frozenset[int] = frozenset()
    #: 이 쪽을 읽은 PDF와 쪽 번호(0부터). 쪽 상자에 걸친 글자는 edge_chars가 필요할 때만 다시 읽는다.
    source: tuple[Path, int] | None = None


class Placed(Protocol):
    @property
    def char(self) -> str: ...
    @property
    def x(self) -> float: ...
    @property
    def y(self) -> float: ...


def merge_effect_strikes[T: Placed](chars: Sequence[T]) -> list[T]:
    """외곽선·그림자 효과로 같은 글자를 1pt 안에 여러 번 찍은 것은 먼저 찍은 하나만 남긴다(rea-hwp bench와 같음)."""
    kept: list[T] = []
    kept_by_char: dict[str, list[tuple[float, float]]] = {}
    for char in chars:
        nearby = kept_by_char.setdefault(char.char, [])
        if any(abs(char.x - kx) <= 1.0 and abs(char.y - ky) <= 1.0 for kx, ky in nearby):
            continue
        nearby.append((char.x, char.y))
        kept.append(char)
    return kept


def _fit_scale(page: Any) -> tuple[float, float] | None:
    for match in _FIT_CM.finditer(page.read_contents()):
        sx, sy = float(match.group(1)), float(match.group(2))
        near_device = abs(sx - DEVICE_PT) < FIT_WINDOW and abs(sy - DEVICE_PT) < FIT_WINDOW
        if near_device and (abs(sx - DEVICE_PT) > 1e-5 or abs(sy - DEVICE_PT) > 1e-5):
            return sx, sy
    return None


def _is_fitted(size: float, fit: tuple[float, float]) -> bool:
    fitted_unit = math.sqrt(fit[0] * fit[1])
    exact = abs(size / DEVICE_PT - round(size / DEVICE_PT))
    fitted = abs(size / fitted_unit - round(size / fitted_unit))
    return fitted < exact


def _page_chars(page: Any) -> list[ReferenceChar]:
    """쪽 맞춤 행렬로 찍힌 글자의 원점은 장치 좌표(0.12pt/점)로 되돌린다(rea-hwp bench/accuracy.py의 pdf_pages)."""
    placed = []
    fit = _fit_scale(page)
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                scale = (1.0, 1.0)
                if fit is not None and _is_fitted(span["size"], fit):
                    scale = (DEVICE_PT / fit[0], DEVICE_PT / fit[1])
                for char in span["chars"]:
                    if not char["c"].strip():
                        continue
                    x, y = char["origin"][0] * scale[0], char["origin"][1] * scale[1]
                    x0, y0, x1, y1 = char["bbox"]
                    placed.append(ReferenceChar(symbol_text(char["c"]), x, y, span["font"], (x0, y0, x1, y1)))
    return merge_effect_strikes(placed)


def _is_blank(document: Any, xref: int) -> bool:
    """밝기 BLANK_BRIGHTNESS 미만 화소가 없거나 소프트 마스크가 모두 투명한 비트맵. 스텐실·큰 비트맵은 빈 것으로 보지 않는다."""
    pixmap = pymupdf.Pixmap(document, xref)
    if pixmap.colorspace is None or pixmap.width * pixmap.height > BLANK_MAX_PIXELS:
        return False
    kind, value = document.xref_get_key(xref, "SMask")
    if kind == "xref" and not any(pymupdf.Pixmap(document, int(value.split()[0])).samples):
        return True
    if pixmap.colorspace.n != 3:
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
    channels = pixmap.n - pixmap.alpha
    samples = pixmap.samples
    return all(min(samples[c :: pixmap.n]) >= BLANK_BRIGHTNESS for c in range(channels))


def _referenced_xrefs(document: Any, xref: int, key: str) -> list[int]:
    kind, value = document.xref_get_key(xref, key)
    if kind == "xref":
        value = document.xref_object(int(value.split()[0]))
    return [int(match.group(1)) for match in _REFERENCE.finditer(value)] if kind in ("dict", "xref") else []


def _tiling_pattern_sizes(document: Any, page: Any) -> set[tuple[int, int]]:
    """쪽 리소스의 tiling pattern(PatternType 1) 안 비트맵의 화소 크기. 이 비트맵은 page.get_images()에 나오지 않는다."""
    sizes = set()
    for pattern in _referenced_xrefs(document, page.xref, "Resources/Pattern"):
        if document.xref_get_key(pattern, "PatternType") != ("int", "1"):
            continue
        for image in _referenced_xrefs(document, pattern, "Resources/XObject"):
            if document.xref_get_key(image, "Subtype") == ("name", "/Image"):
                sizes.add(
                    (int(document.xref_get_key(image, "Width")[1]), int(document.xref_get_key(image, "Height")[1]))
                )
    return sizes


def _drawn_xrefs(page: Any, listed: Sequence[Any], infos: Sequence[dict[str, Any]]) -> list[int] | None:
    """쪽 내용 스트림이 Do로 그린 그림의 xref를 차례대로 돌려준다. infos와 개수나 차례별 화소 크기가 어긋나면 None이다."""
    by_name = {item[7]: item for item in listed if item[9] == 0}
    names = (match.group(1).decode("latin-1") for match in _DRAW.finditer(page.read_contents()))
    drawn = [by_name[name] for name in names if name in by_name]
    if len(drawn) != len(infos):
        return None
    if any((item[2], item[3]) != (info["width"], info["height"]) for item, info in zip(drawn, infos, strict=True)):
        return None
    return [item[0] for item in drawn]


def edge_chars(page: ReferencePage) -> tuple[ReferenceChar, ...]:
    """쪽 상자 밖으로 걸치거나 나간 정답 글자. MuPDF 기본값(TEXT_MEDIABOX_CLIP)이 chars에서 이 글자를 빼므로 그 쪽만 자르기를 끄고 다시 읽는다."""
    return _edge_chars(*page.source) if page.source is not None else ()


@functools.lru_cache(maxsize=64)
def _edge_chars(path: Path, number: int) -> tuple[ReferenceChar, ...]:
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_MEDIABOX_CLIP
    with pymupdf.open(path) as document:
        page = document[number]
        rect = page.rect
        found = []
        for block in page.get_text("rawdict", flags=flags)["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    for char in span["chars"]:
                        x0, y0, x1, y1 = char["bbox"]
                        if char["c"].strip() and (x0 < rect.x0 or y0 < rect.y0 or x1 > rect.x1 or y1 > rect.y1):
                            x, y = char["origin"]
                            found.append(ReferenceChar(symbol_text(char["c"]), x, y, span["font"], (x0, y0, x1, y1)))
    return tuple(found)


def read_reference(path: Path) -> list[ReferencePage]:
    pages = []
    blank_by_xref: dict[int, bool] = {}
    with pymupdf.open(path) as document:
        for number, page in enumerate(document):
            # get_image_info(xrefs=True)는 그림마다 디코딩해 해시를 구해 느리다(16,384쪽 PDF에서 1,400초). xref는 내용 스트림의 Do 차례로 찾는다.
            infos = page.get_image_info()
            listed = page.get_images(full=True)
            images = tuple((x0, y0, x1 - x0, y1 - y0) for x0, y0, x1, y1 in (info["bbox"] for info in infos))
            listed_sizes = {(item[2], item[3]) for item in listed}
            pattern_sizes = _tiling_pattern_sizes(document, page) - listed_sizes
            pattern = {number for number, info in enumerate(infos) if (info["width"], info["height"]) in pattern_sizes}
            # 측정함: 오피스 정답 112건의 size 0 항목 38개는 모두 shading 자원이 있는 쪽에 있었고, H1 정답 548건에는 없었다.
            shading = {number for number, info in enumerate(infos) if info["size"] == 0} - pattern
            pictures = [number for number in range(len(infos)) if number not in pattern | shading]
            drawn = _drawn_xrefs(page, listed, [infos[number] for number in pictures])
            blank = set()
            for order, number in enumerate(pictures):
                info = infos[number]
                # 그린 차례로 짝짓지 못한 쪽(Form XObject·인라인 그림 등)은 화소 크기가 같은 그림을 모두 후보로 본다.
                xrefs = (
                    [drawn[order]]
                    if drawn is not None
                    else [item[0] for item in listed if (item[2], item[3]) == (info["width"], info["height"])]
                )
                for xref in xrefs:
                    if xref not in blank_by_xref:
                        blank_by_xref[xref] = _is_blank(document, xref)
                if xrefs and all(blank_by_xref[xref] for xref in xrefs):
                    blank.add(number)
            pages.append(
                ReferencePage(
                    page.rect.width,
                    page.rect.height,
                    tuple(_page_chars(page)),
                    images,
                    frozenset(blank),
                    frozenset(pattern),
                    frozenset(shading),
                    (path, number),
                )
            )
    return pages


def count_table_pages(path: Path, max_pages: int) -> int:
    """앞 max_pages쪽 가운데 길이 RULE_MIN_PT 넘는 가로선과 세로선이 각각 TABLE_RULES개 넘는 쪽의 수."""
    found = 0
    with pymupdf.open(path) as document:
        for page in document.pages(0, min(max_pages, document.page_count)):
            horizontal = vertical = 0
            for drawing in page.get_drawings():
                for item in drawing["items"]:
                    if item[0] == "l":
                        (ax, ay), (bx, by) = item[1], item[2]
                        horizontal += abs(ay - by) < 0.5 and abs(ax - bx) > RULE_MIN_PT
                        vertical += abs(ax - bx) < 0.5 and abs(ay - by) > RULE_MIN_PT
                    elif item[0] == "re":
                        rect = item[1]
                        horizontal += rect.height < 2.0 and rect.width > RULE_MIN_PT
                        vertical += rect.width < 2.0 and rect.height > RULE_MIN_PT
            found += horizontal > TABLE_RULES and vertical > TABLE_RULES
    return found


def reference_page_count(path: Path) -> int:
    """정답 PDF의 쪽 수. 글자를 읽기 전에 세어, 그리기나 채점이 실패한 문서에도 남긴다."""
    with pymupdf.open(path) as document:
        return int(document.page_count)
