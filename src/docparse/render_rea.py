"""docparse.render_rea. 시그니처와 REA_LAYOUT_FORMAT은 계약 JSON 그대로다. 형식 2 dict의 키와 형은 계약 표본 출력을 따르고,
값은 docengine 쪽 모델(쪽 SVG·글 층·글자 조각)에서 채운다. 키마다의 근거와 비운 값: docs/compat/mapping.md"""

import hashlib
import html
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from docengine.api import parse
from docengine.errors import ParseError
from docengine.model import Canonical, FormatCode, GlyphRun, Page, iter_all_elements, iter_draw_items
from docengine.view.svg import SVG_NS, number, page_svg
from docengine.view.text_layer import text_layer
from docparse._distribution import compat_version
from docparse._gap import log_empty_fields, logged_gap
from docparse._okf import hwp_source
from docparse.errors import VersionMismatchError
from docparse.extractors.select import translate_parse_error

REA_LAYOUT_FORMAT = 2
#: 그림 파일 확장자(3차 대조의 docparse 규칙). docparse는 BMP를 PNG로 바꿀 수 있으면 .png로 쓰지만 호환 계층은 바꾸지 않는다.
_IMAGE_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
    "image/bmp": ".bmp",
}
_UNKNOWN_EXTENSION = ".bin"
#: 쪽 SVG의 그림 참조. href 값은 image_dir 안 파일 이름을 HTML 이스케이프한 것이다.
_IMAGE_HREF = re.compile(r'(<image\b[^>]*?\bhref=")([^"]*)(")')
#: 정본 엔진 기록에서 rea-hwp 판을 찾는 엔진 이름(docengine hwp 엔진의 ENGINE_NAME).
_REA_HWP_ENGINE = "rea-hwp"


def build_rea_layout(source: Path | str | bytes, image_dir: Path, *, password: str | None = None) -> dict:  # type: ignore[type-arg]
    name = None if isinstance(source, bytes) else Path(source).name
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    images: dict[str, tuple[bytes, str]] = {}
    try:
        canonical = parse(data, name, password=password, images=images)
    except ParseError as error:
        raise translate_parse_error(error, name) from error
    return rea_layout(data, canonical, images, Path(image_dir))


def rea_layout(data: bytes, canonical: Canonical, images: Mapping[str, tuple[bytes, str]], image_dir: Path) -> dict:  # type: ignore[type-arg]
    """그림은 image_dir에 파일로 쓰고, 쪽 SVG는 그 파일 이름을 상대 경로로 가리킨다."""
    if canonical.metadata.format is not FormatCode.HWP5:
        raise logged_gap(
            "docparse.render_rea.build_rea_layout",
            f"hwp 밖 형식({canonical.metadata.format})의 rea 서식",
            "docparse가 hwp 밖 형식에 이 함수를 부르는지와 그때의 결과",
        )
    located = hwp_source(data).paragraphs
    texts, spans = _glyph_spans(canonical)
    files = _write_images(images, image_dir)
    return {
        "format": REA_LAYOUT_FORMAT,
        "docparse_version": compat_version(),
        "rea_hwp_version": next(
            (engine.version for engine in canonical.engine_log.engines if engine.name == _REA_HWP_ENGINE), ""
        ),
        "pages": [
            {
                "width_pt": page.width,
                "height_pt": page.height,
                "svg": page_svg(page, images, lambda ref, media_type: files[ref]),
                "text_layer": text_layer(canonical, page.page),
                "text_lines": _text_lines(page, located, texts, spans),
            }
            for page in canonical.pages or ()
        ],
    }


def _write_images(images: Mapping[str, tuple[bytes, str]], image_dir: Path) -> dict[str, str]:
    """그림 참조 → image_dir 안 파일 이름(그림 바이트 SHA-256 앞 16자 + 확장자, 3차 대조의 docparse 규칙). 같은 그림은 파일 하나다."""
    image_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    for ref, (content, media_type) in images.items():
        name = hashlib.sha256(content).hexdigest()[:16] + _IMAGE_EXTENSIONS.get(media_type, _UNKNOWN_EXTENSION)
        (image_dir / name).write_bytes(content)
        files[ref] = name
    return files


@dataclass
class _Line:
    element: str
    paragraph: str
    x: float
    baseline: float
    size: float
    right: float
    glyphs: str
    #: 요소 글에서 이 줄이 덮는 [시작, 끝). 글자 대응표가 없으면 None이고 그때는 조각 글을 그대로 쓴다.
    span: tuple[int, int] | None

    def extend(self, run: GlyphRun, span: tuple[int, int] | None) -> None:
        self.right = run.x[-1] + _last_advance(run)
        self.glyphs += run.text
        if span is not None:
            self.span = span if self.span is None else (min(self.span[0], span[0]), max(self.span[1], span[1]))

    def record(self, texts: Mapping[str, str]) -> dict[str, object]:
        text = texts[self.element][self.span[0] : self.span[1]] if self.span is not None else self.glyphs
        return {
            "text": text,
            "x_pt": self.x,
            "baseline_pt": self.baseline,
            "size_pt": self.size,
            "width_pt": round(self.right - self.x, 3),
            "paragraph": self.paragraph,
        }


def _text_lines(
    page: Page, located: Mapping[str, str], texts: Mapping[str, str], spans: Mapping[str, tuple[int, int]]
) -> list[dict[str, object]]:
    """같은 요소·같은 기준선에 이어 그린 글자 조각을 한 글줄로 묶는다. 글은 요소 글에서 잘라 띄어쓰기를 살린다.
    문단에 속하지 않은 장식 글자(요소가 decoration인 조각)는 넣지 않는다."""
    lines: list[_Line] = []
    for run in iter_draw_items(page.items):
        if not isinstance(run, GlyphRun) or not run.text or run.element not in located:
            continue
        last = lines[-1] if lines else None
        if last is None or last.element != run.element or last.baseline != run.baseline_y:
            last = _Line(run.element, located[run.element], run.x[0], run.baseline_y, run.size, run.x[0], "", None)
            lines.append(last)
        last.extend(run, spans.get(run.id))
    return [line.record(texts) for line in lines]


def _glyph_spans(canonical: Canonical) -> tuple[dict[str, str], dict[str, tuple[int, int]]]:
    """요소 id → 글, 글자 조각 id → 그 조각이 그린 요소 글 범위."""
    texts: dict[str, str] = {}
    spans: dict[str, tuple[int, int]] = {}
    for element in iter_all_elements(canonical.document):
        texts[element.id] = element.text or ""
        for entry in element.glyph_map:
            low, high = spans.get(entry.run, (entry.start, entry.end))
            spans[entry.run] = (min(low, entry.start), max(high, entry.end))
    return texts, spans


def _last_advance(run: GlyphRun) -> float:
    """조판 전진폭을 모르면 글자 크기의 반에 장평을 곱한다(docengine 글 층의 글자 상자와 같은 추정)."""
    return (run.advances[-1] if run.advances else 0.0) or run.size * run.width_ratio / 100 * 0.5


def render_rea_page_html(
    layout: dict,  # type: ignore[type-arg]
    *,
    image_url: Callable[[str], str] | None = None,
) -> list[str]:
    """쪽마다 쪽 SVG 위에 투명 글줄 층을 얹는다. image_url은 그림 파일 이름을 받아 그림 href에 넣을 값을 돌려준다(3차 대조)."""
    # 추론: 비교 방식(!=), minimum 값, format 키가 없는 서식을 받아들이는 것(docs/mission/viewpath9.md)
    if "format" in layout and layout["format"] != REA_LAYOUT_FORMAT:
        raise VersionMismatchError(layout["format"], str(REA_LAYOUT_FORMAT))
    log_empty_fields("docparse.render_rea.render_rea_page_html", "data-band·data-end 속성")
    return [_page_html(page_number, page, image_url) for page_number, page in enumerate(layout["pages"], 1)]


def _with_image_urls(svg: str, image_url: Callable[[str], str]) -> str:
    return _IMAGE_HREF.sub(
        lambda found: found[1] + escape(image_url(html.unescape(found[2])), {'"': "&quot;"}) + found[3], svg
    )


def _page_html(page_number: int, page: dict, image_url: Callable[[str], str] | None) -> str:  # type: ignore[type-arg]
    width, height = number(page["width_pt"]), number(page["height_pt"])
    lines = "".join(
        f'<text x="{number(line["x_pt"])}" y="{number(line["baseline_pt"])}" font-size="{number(line["size_pt"])}" '
        f"data-source-paragraph={quoteattr(line['paragraph'])}>{escape(line['text'])}</text>"
        for line in page["text_lines"]
    )
    return (
        f'<div data-page="{page_number}" class="page" style="position:relative;width:{width}pt;height:{height}pt">'
        f"{page['svg'] if image_url is None else _with_image_urls(page['svg'], image_url)}"
        f'<svg class="text-lines" xmlns="{SVG_NS}" width="{width}pt" height="{height}pt" viewBox="0 0 {width} {height}" '
        f'fill="transparent" style="position:absolute;left:0;top:0">{lines}</svg>'
        "</div>"
    )
