"""docparse.render_rea. 시그니처와 REA_LAYOUT_FORMAT은 계약 JSON 그대로다. 형식 2 dict의 키와 형은 계약 표본 출력을 따르고,
값은 docengine 쪽 모델(쪽 SVG·글 층·글자 조각)에서 채운다. 키마다의 근거와 비운 값: docs/compat/mapping.md"""

import hashlib
import html
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape, quoteattr

from docengine.api import parse
from docengine.errors import ParseError
from docengine.model import Canonical, FormatCode, GlyphRun, Page, iter_all_elements, iter_draw_items
from docengine.view.svg import number, page_svg
from docparse._distribution import compat_version
from docparse._gap import logged_gap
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
#: 글 층 띠의 위 끝은 기준선 위 글자 크기 × 이 값이다. rea-hwp 0.2.13 render/common.py의 TAC_ASCENT 값이다.
_BAND_ASCENT = 0.85
#: 글 층 svg를 쪽 위에 투명하게 겹친다. 추론: 3차 대조는 docparse 값을 style="…"로만 적었다.
_LAYER_STYLE = "position:absolute;left:0;top:0;width:100%;height:100%;fill:transparent"
#: docparse 모양 글 층의 머리. 예전 호환 판은 text_layer에 빈 값이나 docengine 뷰어 조각(<div class="tl">)을 저장했다.
_LAYER_HEAD = '<svg class="text-layer"'


def build_rea_layout(source: Path | str | bytes, image_dir: Path, *, password: str | None = None) -> dict:  # type: ignore[type-arg]
    name = None if isinstance(source, bytes) else Path(source).name
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    images: dict[str, tuple[bytes, str]] = {}
    try:
        canonical = parse(data, name, password=password, images=images)
    except ParseError as error:
        raise translate_parse_error(error, name) from error
    return rea_layout(data, canonical, images, Path(image_dir))


def rea_layout(
    data: bytes,
    canonical: Canonical,
    images: Mapping[str, tuple[bytes, str]],
    image_dir: Path,
    *,
    located: Mapping[str, str] | None = None,
) -> dict:  # type: ignore[type-arg]
    """그림은 image_dir에 파일로 쓰고 쪽 SVG는 그 이름을 가리킨다. located(요소 id → 원본 기록 위치)를 주면 hwp_source를 다시 부르지 않는다."""
    if canonical.metadata.format is not FormatCode.HWP5:
        raise logged_gap(
            "docparse.render_rea.build_rea_layout",
            f"hwp 밖 형식({canonical.metadata.format})의 rea 서식",
            "docparse가 hwp 밖 형식에 이 함수를 부르는지와 그때의 결과",
        )
    return _located_layout(canonical, images, image_dir, hwp_source(data).paragraphs if located is None else located)


def _located_layout(
    canonical: Canonical, images: Mapping[str, tuple[bytes, str]], image_dir: Path, located: Mapping[str, str]
) -> dict:  # type: ignore[type-arg]
    """located는 정본 요소 id → 원본 기록 위치다. 이 대응에 든 요소의 글자 조각만 글 층과 text_lines에 넣는다."""
    texts, spans, placed = _glyph_spans(canonical)
    files = _write_images(images, image_dir)
    lines = {page.page: _page_lines(page, located, spans) for page in canonical.pages or ()}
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
                "text_layer": _page_text_layer(page, lines[page.page], texts, placed),
                "text_lines": [line.record(texts) for line in lines[page.page]],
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
    runs: list[GlyphRun] = field(default_factory=list)

    def extend(self, run: GlyphRun, span: tuple[int, int] | None) -> None:
        self.right = run.x[-1] + _last_advance(run)
        self.glyphs += run.text
        self.runs.append(run)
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


def _page_lines(page: Page, located: Mapping[str, str], spans: Mapping[str, tuple[int, int]]) -> list[_Line]:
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
    return lines


def _glyph_spans(
    canonical: Canonical,
) -> tuple[dict[str, str], dict[str, tuple[int, int]], dict[str, dict[int, tuple[str, int]]]]:
    """요소 id → 글, 글자 조각 id → 그 조각이 그린 요소 글 범위, 요소 id → 글자 번호 → (글자 조각 id, 조각 안 글자 번호)."""
    texts: dict[str, str] = {}
    spans: dict[str, tuple[int, int]] = {}
    placed: dict[str, dict[int, tuple[str, int]]] = {}
    for element in iter_all_elements(canonical.document):
        texts[element.id] = element.text or ""
        for entry in element.glyph_map:
            low, high = spans.get(entry.run, (entry.start, entry.end))
            spans[entry.run] = (min(low, entry.start), max(high, entry.end))
            glyphs = placed.setdefault(element.id, {})
            for index in range(entry.start, entry.end):
                glyphs[index] = (entry.run, entry.offset + index - entry.start)
    return texts, spans, placed


class _LayerChar(NamedTuple):
    text: str
    #: None이면 자기 글자 자리가 없는 글자(그리지 않은 공백, 앞 글자와 한 글리프로 그린 글자)라 앞 글자에 이어 흐른다.
    x: float | None
    y: float
    font: tuple[str, float, bool, bool]


def _page_text_layer(
    page: Page, lines: list[_Line], texts: Mapping[str, str], placed: Mapping[str, Mapping[int, tuple[str, int]]]
) -> str:
    """rea-hwp 0.2.13 render/html.text_layer 모양의 투명 글 층에 docparse가 붙이는 style·data-source-paragraph를 더한다."""
    return _layer_svg(page.width, page.height, "".join(_layer_line(line, texts, placed) for line in lines))


def _layer_svg(width: float, height: float, body: str) -> str:
    return f'{_LAYER_HEAD} style="{_LAYER_STYLE}" viewBox="0 0 {number(width)} {number(height)}">{body}</svg>'


def _band(x: float, right: float, baselines_and_sizes: Iterable[tuple[float, float]]) -> str:
    """줄 끝 x와 글자 상자(기준선 위 크기 × 0.85, 아래 나머지)의 위 끝·높이. 폭 0 줄은 rea-hwp처럼 넣지 않는다."""
    if right <= x:
        return ""
    placed = list(baselines_and_sizes)
    top = min(baseline - size * _BAND_ASCENT for baseline, size in placed)
    bottom = max(baseline + size * (1 - _BAND_ASCENT) for baseline, size in placed)
    return f' data-end="{number(right)}" data-band="{number(top)} {number(bottom - top)}"'


def _layer_line(line: _Line, texts: Mapping[str, str], placed: Mapping[str, Mapping[int, tuple[str, int]]]) -> str:
    """글자마다 그린 자리에 tspan x·y를 둔다. 회전 글자가 든 줄은 rea-hwp처럼 줄 폭에 맞춘 줄(ln fit)로 덮는다."""
    fit = any(run.rotation for run in line.runs)
    attrs = (
        f'class="ln{" fit" if fit else ""}" data-source-paragraph={quoteattr(line.paragraph)} style="white-space:pre"'
    )
    band = _band(line.x, line.right, ((run.baseline_y, run.size) for run in line.runs))
    if fit:
        text = line.record(texts)["text"]
        width = number(line.right - line.x)
        return (
            f'<text {attrs} x="{number(line.x)}" y="{number(line.baseline)}" font-size="{number(line.size)}" '
            f'textLength="{width}" lengthAdjust="spacingAndGlyphs"{band}>{_layer_text(str(text))}</text>'
        )
    return f"<text {attrs}{band}>{''.join(_tspans(_layer_chars(line, texts, placed)))}</text>"


def _layer_chars(
    line: _Line, texts: Mapping[str, str], placed: Mapping[str, Mapping[int, tuple[str, int]]]
) -> list[_LayerChar]:
    """줄 글은 요소 글에서 자른다(글자 조각에는 공백이 없다). 자리가 없는 줄 머리 글자는 줄 시작에 둔다."""
    if line.span is None:
        return [_LayerChar(c, x, run.baseline_y, _font(run)) for run in line.runs for c, x in zip(run.text, run.x)]
    runs = {run.id: run for run in line.runs}
    glyphs = placed.get(line.element, {})
    font = _font(line.runs[0])
    chars: list[_LayerChar] = []
    previous: tuple[str, int] | None = None
    for index in range(*line.span):
        where = glyphs.get(index)
        run = runs.get(where[0]) if where is not None else None
        char = texts[line.element][index]
        if run is None or where is None or where == previous:
            chars.append(_LayerChar(char, None if chars else line.x, line.baseline, font))
        else:
            font = _font(run)
            chars.append(_LayerChar(char, run.x[min(where[1], len(run.x) - 1)], run.baseline_y, font))
        previous = where
    return chars


def _font(run: GlyphRun) -> tuple[str, float, bool, bool]:
    return (run.font_name, run.size, run.bold, run.italic)


def _tspans(chars: list[_LayerChar]) -> list[str]:
    """글꼴이 바뀌거나 자리 없는 글자 뒤에 자리 있는 글자가 오면 tspan을 나눈다(rea-hwp _transformed_text와 같다)."""
    groups: list[list[_LayerChar]] = []
    for char in chars:
        last = groups[-1] if groups else None
        if last is None or char.font != last[0].font or (char.x is not None and last[-1].x is None):
            groups.append([char])
        else:
            last.append(char)
    spans = []
    for group in groups:
        at = [char for char in group if char.x is not None]
        position = (
            f'x="{" ".join(number(c.x) for c in at if c.x is not None)}" y="{" ".join(number(c.y) for c in at)}" '
            if at
            else ""
        )
        name, size, bold, italic = group[0].font
        style = ' font-weight="bold"' * bold + ' font-style="italic"' * italic
        text = _layer_text("".join(char.text for char in group))
        spans.append(f'<tspan {position}font-family={quoteattr(name)} font-size="{number(size)}"{style}>{text}</tspan>')
    return spans


def _layer_text(text: str) -> str:
    """HTML 파서는 글 속 CR을 LF로 바꾸므로 문자 참조로 넣는다(rea-hwp _markup_text와 같다)."""
    return escape(text).replace("\r", "&#13;")


def _last_advance(run: GlyphRun) -> float:
    """조판 전진폭을 모르면 글자 크기의 반에 장평을 곱한다(docengine 글 층의 글자 상자와 같은 추정)."""
    return (run.advances[-1] if run.advances else 0.0) or run.size * run.width_ratio / 100 * 0.5


def render_rea_page_html(
    layout: dict,  # type: ignore[type-arg]
    *,
    image_url: Callable[[str], str] | None = None,
) -> list[str]:
    """쪽마다 쪽 SVG 뒤에 저장된 글 층(text_layer)을 그대로 둔다. image_url은 그림 파일 이름을 받아 그림 href에 넣을 값을 돌려준다(3차 대조)."""
    # 추론: 비교 방식(!=), minimum 값, format 키가 없는 서식을 받아들이는 것(docs/mission/viewpath9.md)
    if "format" in layout and layout["format"] != REA_LAYOUT_FORMAT:
        raise VersionMismatchError(layout["format"], str(REA_LAYOUT_FORMAT))
    return [_page_html(page_number, page, image_url) for page_number, page in enumerate(layout["pages"], 1)]


def _with_image_urls(svg: str, image_url: Callable[[str], str]) -> str:
    return _IMAGE_HREF.sub(
        lambda found: found[1] + escape(image_url(html.unescape(found[2])), {'"': "&quot;"}) + found[3], svg
    )


def _page_html(page_number: int, page: dict, image_url: Callable[[str], str] | None) -> str:  # type: ignore[type-arg]
    """추론: text_lines에는 글자별 자리가 없는데 docparse 쪽 HTML에 tspan이 있어, 저장된 text_layer를 그대로 둔다고 보았다."""
    width, height = number(page["width_pt"]), number(page["height_pt"])
    stored = page["text_layer"]
    layer = stored if stored.startswith(_LAYER_HEAD) else _layer_from_text_lines(page)
    return (
        f'<div data-page="{page_number}" class="page" style="position:relative;width:{width}pt;height:{height}pt">'
        f"{page['svg'] if image_url is None else _with_image_urls(page['svg'], image_url)}"
        f"{layer}"
        "</div>"
    )


def _layer_from_text_lines(page: dict) -> str:  # type: ignore[type-arg]
    """docparse 모양 글 층이 없는 예전 호환 서식은 text_lines를 줄 폭에 맞춘 줄(ln fit)로 그린다. 글자별 자리는 없다."""
    lines = []
    for line in page["text_lines"]:
        x, baseline, size, width = line["x_pt"], line["baseline_pt"], line["size_pt"], line["width_pt"]
        length = f' textLength="{number(width)}" lengthAdjust="spacingAndGlyphs"' if width > 0 else ""
        lines.append(
            f'<text style="white-space:pre" class="ln fit" x="{number(x)}" y="{number(baseline)}" '
            f'font-size="{number(size)}"{length}{_band(x, x + width, [(baseline, size)])} '
            f"data-source-paragraph={quoteattr(line['paragraph'])}>{_layer_text(line['text'])}</text>"
        )
    return _layer_svg(page["width_pt"], page["height_pt"], "".join(lines))
