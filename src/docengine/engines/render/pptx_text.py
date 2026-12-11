"""LibreOffice에 넘길 pptx에서 글 상자의 첫 줄 기준선을 PowerPoint 위치로 옮긴 사본을 만든다(쪽 보기 전용).

문서 모델은 원본을 읽는다. 원본 바이트에서 bodyPr의 tIns·bIns와 표 칸 tcPr의 marT·marB만 바꾸고 나머지 표기는 그대로 둔다.
"""

import io
import re
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, fields, replace
from xml.parsers import expat

from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard, open_zip_archive
from docengine.engines.ooxml import (
    ROOT_RELATIONSHIPS,
    ZIP_READ_ERRORS,
    read_relationships,
    relationships_part,
    resolve_target,
)
from docengine.engines.xml_tree import Node, as_int, read_tree
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode

_POINT_EMU = 12700
#: ECMA-376 21.1.2.1.1 bodyPr의 tIns·bIns 기본값(0.05인치).
_DEFAULT_INSET = 45720
_FULL_SPACING = 100000
#: PowerPoint 첫 줄 위치를 정답 PDF로 확인한 줄 간격 범위(90%·100%). 이 밖은 근거가 없어 고치지 않는다.
_CHECKED_SPACING = (90000, 100000)
#: LibreOffice 26.2 고정 칸 높이: 첫 줄 위 = 글자 크기, 줄 높이 = 1.2×크기, 100% 미만은 위를 줄 높이×비율×0.8로 줄인다(실측 20pt: 90% 17.30pt, 80% 15.38pt).
_LINE_HEIGHT = 1.2
_PROPORTIONAL_ASCENT = 0.8
#: PowerPoint 줄 높이 1.2×크기를 나누는 글꼴의 usWinAscent·usWinDescent. 측정함: 오피스 정답 PDF에 든 부분 글꼴의 OS/2(굵기·기울임 판도 같은 값).
_WIN_METRICS = {
    "arial": (1854, 434),
    "bookman old style": (1927, 473),
    "calibri": (1950, 550),
    "calibri light": (1950, 550),
    "cambria": (1946, 455),
    "candara light": (1950, 550),
    "consolas": (1884, 514),
    "courier new": (1705, 615),
    "franklin gothic medium": (1877, 445),
    "segoe ui light": (2210, 514),
    "tahoma": (2049, 423),
    "times new roman": (1825, 443),
    "trebuchet ms": (1923, 455),
}
_TITLE_TYPES = frozenset({"title", "ctrTitle"})
_OTHER_TYPES = frozenset({"dt", "ftr", "sldNum", "hdr"})
_SLIDE_PART = re.compile(r"ppt/slides/slide[^/]*\.xml")
#: 동아시아·복합 문자 글꼴(ea·cs)로 그리는 글은 PowerPoint 줄 배치를 확인하지 않았다(굴림 15pt 정답이 이 모형과 0.4pt 다르다).
_NON_LATIN = re.compile(r"[\u0590-\u1dff\u2e80-\U0010ffff]")
_TAG_BODY = re.compile(rb"""(?:[^>"']|"[^"]*"|'[^']*')*>""")
#: 여백을 고치는 요소와 그 위·아래 속성 이름. 표 칸은 bodyPr이 아니라 tcPr의 marT·marB를 쓴다(ECMA-376 21.1.3.17).
_INSET_NAMES = {"bodyPr": ("tIns", "bIns"), "tcPr": ("marT", "marB")}


class _Unrewritable(Exception):
    """바이트 위치로 고칠 수 없는 부품(UTF-8이 아닌 인코딩, DTD가 있는 부품, 트리와 태그 수가 다른 부품)."""


@dataclass(frozen=True)
class _Props:
    """None은 이 층에서 정하지 않았다는 뜻이다. spacing은 spcPct 값(100000이 100%)이다."""

    spacing: int | None = None
    exact_spacing: bool | None = None
    size: int | None = None
    typeface: str | None = None

    def over(self, lower: "_Props") -> "_Props":
        return replace(
            lower, **{f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) is not None}
        )


Levels = dict[int, _Props]


@dataclass(frozen=True)
class _Body:
    top: int | None = None
    bottom: int | None = None
    vert: str | None = None
    autofit: Node | None = None

    def over(self, lower: "_Body") -> "_Body":
        return replace(
            lower, **{f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) is not None}
        )


@dataclass(frozen=True)
class _Placeholder:
    kind: str
    index: str | None
    body: _Body
    levels: Levels


@dataclass
class _Master:
    styles: dict[str, Levels]
    fonts: dict[str, str]
    placeholders: list[_Placeholder]


def match_powerpoint_text_position(data: bytes, guard: LimitGuard | None = None) -> bytes:
    """고칠 글 상자가 없으면 data를 그대로 돌려준다."""
    active_guard = guard or LimitGuard(DEFAULT_LIMITS[FormatCode.PPTX])
    try:
        archive = open_zip_archive(data, active_guard.limits)
    except ZIP_READ_ERRORS:
        # ZIP을 열지 못하는 패키지는 원본 그대로 넘긴다. 문서 모델은 이미 원본으로 읽었고, LibreOffice가 받던 입력과 같다.
        return data
    try:
        with archive:
            changed = _Package(archive, active_guard).rewritten_parts()
            if not changed:
                return data
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as rewritten:
                for info in archive.infolist():
                    content = (
                        changed[info.filename]
                        if info.filename in changed
                        else active_guard.read_zip_member(archive, info)
                    )
                    rewritten.writestr(info, content)
    except ParseError as error:
        if error.code is ErrorCode.LIMIT_EXCEEDED:
            raise
        return data
    except (*ZIP_READ_ERRORS, expat.ExpatError, _Unrewritable):
        # 고치지 못하는 패키지는 원본 그대로 넘긴다. 문서 모델은 이미 원본으로 읽었고, LibreOffice가 받던 입력과 같다.
        return data
    return output.getvalue()


def _props(paragraph: Node | None) -> _Props:
    """pPr 또는 lvlNpPr 하나와 그 안의 defRPr을 읽는다."""
    if paragraph is None:
        return _Props()
    spacing = paragraph.child("lnSpc")
    percent = spacing.child("spcPct") if spacing is not None else None
    return _Props(
        spacing=as_int(percent.get("val"), _FULL_SPACING) if percent is not None else None,
        exact_spacing=None if spacing is None else spacing.child("spcPts") is not None,
    ).over(_run_props(paragraph.child("defRPr")))


def _run_props(run: Node | None) -> _Props:
    if run is None:
        return _Props()
    size = as_int(run.get("sz"), 0)
    latin = run.child("latin")
    return _Props(size=size if size > 0 else None, typeface=latin.get("typeface") if latin is not None else None)


def _levels(list_style: Node | None) -> Levels:
    if list_style is None:
        return {}
    levels: Levels = {}
    for node in list_style.children:
        if (match := re.fullmatch(r"lvl([1-9])pPr", node.name)) is not None:
            levels[int(match.group(1)) - 1] = _props(node)
    return levels


def _body(properties: Node | None) -> _Body:
    if properties is None:
        return _Body()
    top, bottom = properties.get("tIns"), properties.get("bIns")
    return _Body(
        top=as_int(top, _DEFAULT_INSET) if top is not None else None,
        bottom=as_int(bottom, _DEFAULT_INSET) if bottom is not None else None,
        vert=properties.get("vert"),
        autofit=next(properties.children_named("normAutofit", "spAutoFit", "noAutofit"), None),
    )


def _placeholder_of(shape: Node) -> tuple[str, str | None] | None:
    properties = next((node for node in shape.children if node.name.startswith("nv")), None)
    application = properties.child("nvPr") if properties is not None else None
    placeholder = application.child("ph") if application is not None else None
    if placeholder is None:
        return None
    # ECMA-376 19.7.10: ph의 type 기본값은 obj다.
    return placeholder.get("type") or "obj", placeholder.get("idx")


def _placeholders(tree: Node) -> list[_Placeholder]:
    found = []
    for shape in tree.descendants():
        if shape.name != "sp" or (placeholder := _placeholder_of(shape)) is None:
            continue
        text = shape.child("txBody")
        found.append(
            _Placeholder(
                *placeholder,
                _body(text.child("bodyPr") if text is not None else None),
                _levels(text.child("lstStyle") if text is not None else None),
            )
        )
    return found


def _master_kind(kind: str) -> str:
    if kind in _TITLE_TYPES:
        return "title"
    return kind if kind in _OTHER_TYPES else "body"


def _layout_match(placeholders: list[_Placeholder], kind: str, index: str | None) -> _Placeholder | None:
    """PowerPoint처럼 idx가 같은 자리 표시자를 먼저, 없으면 종류가 같은 것을 찾는다."""
    if index is not None and (same := next((p for p in placeholders if p.index == index), None)) is not None:
        return same
    return next((p for p in placeholders if p.kind == kind), None) or next(
        (p for p in placeholders if _master_kind(p.kind) == _master_kind(kind)), None
    )


def _merged(chain: list[Levels], level: int) -> _Props:
    """chain은 아래층부터 위층 순서다."""
    merged = _Props()
    for layer in chain:
        if level in layer:
            merged = layer[level].over(merged)
    return merged


class _Package:
    def __init__(self, archive: zipfile.ZipFile, guard: LimitGuard | None = None) -> None:
        self.archive = archive
        self.guard = guard or LimitGuard(DEFAULT_LIMITS[FormatCode.PPTX])
        self.names = frozenset(archive.namelist())
        self._masters: dict[str, _Master] = {}
        self._layouts: dict[str, tuple[list[_Placeholder], _Master]] = {}
        main = self._related(ROOT_RELATIONSHIPS, "", "officeDocument")
        presentation = self.tree(main[0]) if main else None
        self.default_style = _levels(presentation.child("defaultTextStyle") if presentation is not None else None)

    def tree(self, part: str) -> Node:
        return read_tree(self.archive, part, self.guard)

    def _related(self, rels_part: str, base: str, kind: str) -> list[str]:
        if rels_part not in self.names:
            return []
        targets = (
            resolve_target(base, relationship.target)
            for relationship in read_relationships(self.archive, rels_part, self.guard).values()
            if relationship.kind.rpartition("/")[2] == kind and not relationship.external
        )
        return [target for target in targets if target in self.names]

    def related(self, part: str, kind: str) -> list[str]:
        return self._related(relationships_part(part), part, kind)

    def master(self, part: str) -> _Master:
        if part not in self._masters:
            tree = self.tree(part)
            styles = tree.child("txStyles")
            themes = self.related(part, "theme")
            self._masters[part] = _Master(
                {
                    name: _levels(styles.child(name) if styles is not None else None)
                    for name in ("titleStyle", "bodyStyle", "otherStyle")
                },
                _theme_fonts(self.tree(themes[0])) if themes else {},
                _placeholders(tree),
            )
        return self._masters[part]

    def layout(self, slide: str) -> tuple[list[_Placeholder], _Master] | None:
        layouts = self.related(slide, "slideLayout")
        if not layouts:
            return None
        if layouts[0] not in self._layouts:
            masters = self.related(layouts[0], "slideMaster")
            if not masters:
                return None
            self._layouts[layouts[0]] = (_placeholders(self.tree(layouts[0])), self.master(masters[0]))
        return self._layouts[layouts[0]]

    def rewritten_parts(self) -> dict[str, bytes]:
        """슬라이드와 슬라이드가 가리키는 SmartArt 그리기 부품(LibreOffice가 SmartArt 대신 그리는 도형)을 고친다."""
        changed: dict[str, bytes] = {}
        for slide in sorted(self.names):
            if _SLIDE_PART.fullmatch(slide) is None or (layout := self.layout(slide)) is None:
                continue
            for part in [slide, *self.related(slide, "diagramDrawing")]:
                if part in changed:
                    continue
                raw = self.guard.read_zip_member(self.archive, part)
                rewritten_part = self._rewrite(part, raw, layout[0] if part == slide else None, layout[1])
                if rewritten_part != raw:
                    changed[part] = rewritten_part
        return changed

    def _rewrite(self, part: str, raw: bytes, layout: list[_Placeholder] | None, master: _Master) -> bytes:
        """layout이 None인 부품(SmartArt 그리기)에는 자리 표시자가 없다."""
        tree = self.tree(part)
        ordinals = {id(node): n for name in _INSET_NAMES for n, node in enumerate(_named(tree, name))}
        counts = {name: sum(1 for _ in _named(tree, name)) for name in _INSET_NAMES}
        insets: dict[tuple[str, int], tuple[int, int]] = {}
        for shape in _named(tree, "sp"):
            text = shape.child("txBody")
            properties = text.child("bodyPr") if text is not None else None
            if text is None or properties is None:
                continue
            chain, body, title = self._shape_style(shape, layout, master)
            if (moved := _moved_insets(text, chain, body, title, master.fonts)) is not None:
                insets["bodyPr", ordinals[id(properties)]] = moved
        for cell in _named(tree, "tc"):
            text, properties = cell.child("txBody"), cell.child("tcPr")
            if text is None or properties is None:
                continue
            body = _Body(
                as_int(properties.get("marT"), _DEFAULT_INSET),
                as_int(properties.get("marB"), _DEFAULT_INSET),
                properties.get("vert"),
            )
            if (moved := _moved_insets(text, [self.default_style], body, False, master.fonts)) is not None:
                insets["tcPr", ordinals[id(properties)]] = moved
        return _set_insets(raw, counts, insets, self.guard.limits.max_xml_depth) if insets else raw

    def _shape_style(
        self, shape: Node, layout: list[_Placeholder] | None, master: _Master
    ) -> tuple[list[Levels], _Body, bool]:
        """(아래층부터 쌓은 목록 스타일, 상속을 합친 본문 속성, 제목 자리 표시자 여부)."""
        text = shape.child("txBody")
        body = _body(text.child("bodyPr") if text is not None else None)
        placeholder = _placeholder_of(shape) if layout is not None else None
        if placeholder is None:
            return [self.default_style], body, False
        kind, index = placeholder
        master_kind = _master_kind(kind)
        chain = [master.styles[{"title": "titleStyle", "body": "bodyStyle"}.get(master_kind, "otherStyle")]]
        from_master = next((p for p in master.placeholders if _master_kind(p.kind) == master_kind), None)
        from_layout = _layout_match(layout or [], kind, index)
        for inherited in (from_layout, from_master):
            if inherited is not None:
                body = body.over(inherited.body)
        chain += [inherited.levels for inherited in (from_master, from_layout) if inherited is not None]
        return chain, body, master_kind == "title"


def _moved_insets(
    text: Node, chain: list[Levels], body: _Body, title: bool, fonts: dict[str, str]
) -> tuple[int, int] | None:
    """첫 줄을 PowerPoint 위치로 옮긴 (위, 아래) 여백 EMU. 위·아래를 같은 거리만큼 옮겨 글 영역 높이는 그대로다."""
    if body.vert not in (None, "horz") or not _plain_autofit(body.autofit):
        return None
    first = text.child("p")
    line = _first_line(first, [*chain, _levels(text.child("lstStyle"))]) if first is not None else None
    if line is None or line.size is None or line.exact_spacing:
        return None
    spacing = line.spacing if line.spacing is not None else _FULL_SPACING
    typeface = line.typeface or ("+mj-lt" if title else "+mn-lt")
    metrics = _WIN_METRICS.get(fonts.get(typeface, typeface).lower())
    if metrics is None or not _CHECKED_SPACING[0] <= spacing <= _CHECKED_SPACING[1]:
        return None
    shift = round(_shift_points(line.size / 100, spacing / _FULL_SPACING, metrics[0] / sum(metrics)) * _POINT_EMU)
    if shift == 0:
        return None
    top = body.top if body.top is not None else _DEFAULT_INSET
    bottom = body.bottom if body.bottom is not None else _DEFAULT_INSET
    return top - shift, bottom + shift


def _named(tree: Node, name: str) -> Iterator[Node]:
    return (node for node in tree.descendants() if node.name == name)


def _theme_fonts(theme: Node) -> dict[str, str]:
    fonts: dict[str, str] = {}
    scheme = next(_named(theme, "fontScheme"), None)
    for prefix, group_name in (("+mj-lt", "majorFont"), ("+mn-lt", "minorFont")):
        group = scheme.child(group_name) if scheme is not None else None
        latin = group.child("latin") if group is not None else None
        if latin is not None and (typeface := latin.get("typeface")):
            fonts[prefix] = typeface
    return fonts


def _plain_autofit(autofit: Node | None) -> bool:
    """글을 줄인 자동 맞춤(fontScale·lnSpcReduction)은 LibreOffice가 따로 계산하므로 고치지 않는다."""
    if autofit is None or autofit.name != "normAutofit":
        return True
    return as_int(autofit.get("fontScale"), _FULL_SPACING) == _FULL_SPACING and not as_int(
        autofit.get("lnSpcReduction"), 0
    )


def _first_line(paragraph: Node, chain: list[Levels]) -> _Props | None:
    """첫 문단의 글자가 모두 같은 크기·글꼴일 때 그 속성을 돌려준다. 섞였거나 라틴 문자가 아닌 글이 있으면 None이다."""
    properties = paragraph.child("pPr")
    level = as_int(properties.get("lvl"), 0) if properties is not None else 0
    paragraph_props = _props(properties).over(_merged(chain, level))
    runs = [run for run in paragraph.children if run.name in ("r", "fld")]
    text = "".join(piece.text() for run in runs if (piece := run.child("t")) is not None)
    if not text.strip() or _NON_LATIN.search(text):
        return None
    line = {_run_props(run.child("rPr")).over(paragraph_props) for run in runs}
    return line.pop() if len(line) == 1 else None


def _shift_points(size: float, spacing: float, ascent_ratio: float) -> float:
    """LibreOffice 첫 줄 위 − PowerPoint 첫 줄 위(pt). PowerPoint 위는 1.2×크기×(위 비율 + 줄 간격 − 1)이다."""
    # 근거: tdf104786·tdf113198(Calibri 18pt 100%) 첫 기준선 차 1.13~1.15pt, tdf149314(Calibri 28pt 90%) 1.34pt, tdf131554(Arial 34pt) 0.83pt.
    if spacing >= 1:
        office_ascent = size
    else:
        office_ascent = min(size, size * _LINE_HEIGHT * spacing * _PROPORTIONAL_ASCENT)
    return office_ascent - size * _LINE_HEIGHT * (ascent_ratio + spacing - 1)


def _set_insets(
    raw: bytes, counts: dict[str, int], insets: dict[tuple[str, int], tuple[int, int]], max_depth: int
) -> bytes:
    """insets는 (요소 이름, 부품 안 차례) → (위, 아래) 여백이다. 시작 태그의 두 속성만 바꾸거나 더한다."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or re.match(
        rb"<\?xml[^>]*encoding=[\"'](?!utf-8)", raw, re.IGNORECASE
    ):
        raise _Unrewritable("UTF-8이 아닌 부품")
    parser = expat.ParserCreate(namespace_separator="}")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def refuse_doctype(*_declaration: object) -> None:
        raise _Unrewritable("DTD")

    starts: dict[str, list[int]] = {name: [] for name in _INSET_NAMES}
    depth = 0

    def start(qualified: str, _attributes: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > max_depth:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"XML 중첩이 상한 {max_depth}단계를 넘었다")
        if (local := qualified.rpartition("}")[2]) in starts:
            starts[local].append(parser.CurrentByteIndex)

    def end(_qualified: str) -> None:
        nonlocal depth
        depth -= 1

    parser.StartDoctypeDeclHandler = refuse_doctype
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.Parse(raw, True)
    if {name: len(found) for name, found in starts.items()} != counts:
        raise _Unrewritable("트리와 바이트에서 센 요소 수가 다르다")
    out = bytearray(raw)
    for name, number in sorted(insets, key=lambda key: starts[key[0]][key[1]], reverse=True):
        begin = starts[name][number]
        match = _TAG_BODY.match(raw, begin + 1)
        if match is None:
            raise _Unrewritable("시작 태그 끝을 찾지 못했다")
        out[begin : match.end()] = _with_attributes(
            raw[begin : match.end()], zip(_INSET_NAMES[name], insets[name, number])
        )
    return bytes(out)


def _with_attributes(tag: bytes, values: Iterable[tuple[str, int]]) -> bytes:
    for name, value in values:
        pattern = re.compile(rb"""(\s%s\s*=\s*(["']))[^"']*\2""" % name.encode())
        replaced, count = pattern.subn(rb"\g<1>%d\g<2>" % value, tag, count=1)
        if count:
            tag = replaced
        else:
            closing = len(tag) - (2 if tag.endswith(b"/>") else 1)
            tag = tag[:closing].rstrip() + b' %s="%d"' % (name.encode(), value) + tag[closing:]
    return tag
