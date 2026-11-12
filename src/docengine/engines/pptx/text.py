"""DrawingML txBody의 문단을 문서 모델 요소로 옮긴다. 글상자·표 칸·노트·메모·SmartArt가 함께 쓴다."""

from collections.abc import Iterable
from dataclasses import dataclass, field

from docengine.engines.flow_document import flow_element, group_lists
from docengine.engines.math_latex import omml_to_latex
from docengine.engines.pptx.styles import (
    DEFAULT_SIZE,
    LevelStyles,
    TextStyle,
    ThemeColors,
    merged_level,
    number_marker,
    paragraph_style,
    run_style,
)
from docengine.engines.xml_tree import Node, as_int
from docengine.errors import WarningCode
from docengine.model import (
    Element,
    HeadingInfo,
    HeadingSource,
    Kind,
    ListItemInfo,
    MarkerType,
    TextRun,
    WarningRecord,
    address,
)

_MATH_NODES = frozenset({"oMath", "oMathPara", "m"})
_MAX_LEVEL = 8


def choice_of(alternate: Node) -> Iterable[Node]:
    """mc:AlternateContent는 Choice를 읽고, Choice가 없을 때만 Fallback을 읽는다."""
    chosen = alternate.child("Choice") or alternate.child("Fallback")
    return chosen.children if chosen is not None else ()


@dataclass
class _Inline:
    pieces: list[str] = field(default_factory=list)
    length: int = 0
    runs: list[TextRun] = field(default_factory=list)
    formulas: list[Node] = field(default_factory=list)

    def add(self, text: str, style: TextStyle) -> None:
        if not text:
            return
        start = self.length
        self.pieces.append(text)
        self.length += len(text)
        self.runs.append(
            TextRun(
                start, self.length, bool(style.bold), bool(style.italic), bool(style.underline), bool(style.strike),
                style.color or "#000000", style.font or "", style.size or DEFAULT_SIZE, style.script,
            )
        )  # fmt: skip


class _Numbers:
    """글머리 번호(buAutoNum)를 수준별로 센다. 번호가 아닌 문단이나 더 얕은 문단이 오면 그 아래를 다시 센다."""

    def __init__(self) -> None:
        self._counts: dict[int, tuple[str, int]] = {}

    def next(self, level: int, scheme: str, start: int) -> int:
        self.reset_deeper(level)
        last = self._counts.get(level)
        number = last[1] + 1 if last is not None and last[0] == scheme else start
        self._counts[level] = (scheme, number)
        return number

    def reset_deeper(self, level: int) -> None:
        self._counts = {key: value for key, value in self._counts.items() if key <= level}

    def reset_from(self, level: int) -> None:
        self._counts = {key: value for key, value in self._counts.items() if key < level}


class TextReader:
    def __init__(self, colors: ThemeColors, warnings: list[WarningRecord]) -> None:
        self._colors = colors
        self._warnings = warnings

    def paragraphs(
        self,
        text_body: Node,
        owner: str,
        chain: tuple[LevelStyles, ...] = (),
        heading_level: int | None = None,
    ) -> tuple[Element, ...]:
        """owner/p{n}의 n은 txBody 안 문단의 XML 위치다. 글이 없는 문단은 요소를 만들지 않아도 번호를 차지한다."""
        return tuple(group_lists(self.paragraph_list(text_body.children_named("p"), owner, chain, heading_level)))

    def paragraph_list(
        self, nodes: Iterable[Node], owner: str, chain: tuple[LevelStyles, ...], heading_level: int | None = None
    ) -> list[Element]:
        elements: list[Element] = []
        numbers = _Numbers()
        for index, node in enumerate(nodes):
            element = self._paragraph(node, address.docx_child(owner, "p", index), chain, heading_level, numbers)
            if element is not None:
                elements.append(element)
        return elements

    def _paragraph(
        self,
        node: Node,
        paragraph_address: str,
        chain: tuple[LevelStyles, ...],
        heading_level: int | None,
        numbers: _Numbers,
    ) -> Element | None:
        properties = node.child("pPr")
        level = min(max(as_int(properties.get("lvl") if properties is not None else None, 0), 0), _MAX_LEVEL)
        style = paragraph_style(properties, self._colors).over(merged_level(chain, level))
        content = _Inline()
        self._collect(node, style, content)
        text = "".join(content.pieces)
        children = self._formula_children(content.formulas, paragraph_address)
        if not text.strip() and not children:
            # 빈 문단은 번호를 소비하지 않는다. PowerPoint도 글 없는 문단의 표지를 그리지 않는다.
            return None
        runs = tuple(content.runs)
        if heading_level is not None:
            info = HeadingInfo(heading_level, HeadingSource.PARAGRAPH_STYLE)
            return flow_element(paragraph_address, Kind.HEADING, text, heading=info, runs=runs, children=children)
        if style.bullet is None or style.no_bullet:
            numbers.reset_from(level)
            if not text.strip() and len(children) == 1:
                return children[0]
            return flow_element(paragraph_address, Kind.PARAGRAPH, text or None, runs=runs, children=children)
        bullet = style.bullet
        if bullet.marker_type is MarkerType.NUMBER:
            marker = number_marker(bullet.value, numbers.next(level, bullet.value, bullet.start))
        else:
            numbers.reset_from(level)
            marker = bullet.value
        item = ListItemInfo(marker, level, bullet.marker_type)
        return flow_element(
            paragraph_address, Kind.LIST_ITEM, text or None, list_item=item, runs=runs, children=children
        )

    def _collect(self, node: Node, base: TextStyle, content: _Inline) -> None:
        for child in node.children:
            if child.name in ("r", "fld"):
                style = run_style(child.child("rPr"), self._colors).over(base)
                body = child.child("t")
                content.add(body.text() if body is not None else "", style)
            elif child.name == "br":
                content.add("\n", run_style(child.child("rPr"), self._colors).over(base))
            elif child.name in _MATH_NODES:
                content.formulas.append(child)
            elif child.name == "AlternateContent":
                for chosen in choice_of(child):
                    if chosen.name in _MATH_NODES:
                        content.formulas.append(chosen)
                    elif chosen.name in ("r", "fld", "br"):
                        wrapper = Node("p", {})
                        wrapper.content.append(chosen)
                        self._collect(wrapper, base, content)

    def _formula_children(self, formulas: list[Node], owner: str) -> tuple[Element, ...]:
        children: list[Element] = []
        for index, formula in enumerate(formulas):
            formula_address = address.docx_child(owner, "m", index)
            latex = omml_to_latex(
                next((node for node in (formula, *formula.children) if node.name in ("oMath", "oMathPara")), formula)
            )
            if latex is None:
                self._warnings.append(
                    WarningRecord(
                        WarningCode.UNSUPPORTED_CONTROL, "수식을 LaTeX로 옮기지 못해 latex를 비웠다", formula_address
                    )
                )
            text = "".join(node.text() for node in formula.descendants() if node.name == "t")
            children.append(flow_element(formula_address, Kind.FORMULA, text or None, latex=latex))
        return tuple(children)
