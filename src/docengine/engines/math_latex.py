"""OMML(docx·pptx)과 MathML(ODF) 수식을 LaTeX로 옮긴다(REQ-ENG-040). 트리 노드는 name·attributes·children과 text를 가진 것이면 된다."""

from collections.abc import Iterable
from typing import Any

_SYMBOLS = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\epsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi", "π": r"\pi", "ρ": r"\rho", "σ": r"\sigma",
    "τ": r"\tau", "υ": r"\upsilon", "φ": r"\phi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega", "Γ": r"\Gamma", "Δ": r"\Delta",
    "Θ": r"\Theta", "Λ": r"\Lambda", "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
    "×": r"\times", "÷": r"\div", "±": r"\pm", "∓": r"\mp", "·": r"\cdot", "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx",
    "≡": r"\equiv", "∞": r"\infty", "∂": r"\partial", "∇": r"\nabla", "∈": r"\in", "∉": r"\notin", "⊂": r"\subset", "⊃": r"\supset",
    "∪": r"\cup", "∩": r"\cap", "∀": r"\forall", "∃": r"\exists", "→": r"\rightarrow", "←": r"\leftarrow", "⇒": r"\Rightarrow",
    "⇔": r"\Leftrightarrow", "…": r"\ldots", "⋯": r"\cdots", "°": r"^{\circ}", "′": r"'", "−": "-",
}  # fmt: skip
_ESCAPED = {"%": r"\%", "#": r"\#", "&": r"\&", "$": r"\$", "_": r"\_", "{": r"\{", "}": r"\}"}
_NARY = {
    "⋀": r"\bigwedge",
    "⋁": r"\bigvee",
    "∯": r"\oiint",
    "∰": r"\oiiint",
    "∑": r"\sum",
    "∏": r"\prod",
    "∐": r"\coprod",
    "∫": r"\int",
    "∬": r"\iint",
    "∭": r"\iiint",
    "∮": r"\oint",
    "⋃": r"\bigcup",
    "⋂": r"\bigcap",
}
_ACCENTS = {
    "̂": r"\hat",
    "̃": r"\tilde",
    "̄": r"\bar",
    "⃗": r"\vec",
    "̇": r"\dot",
    "̈": r"\ddot",
    "̌": r"\check",
    "́": r"\acute",
    "̀": r"\grave",
}
_FUNCTIONS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "log",
        "ln",
        "lg",
        "exp",
        "lim",
        "max",
        "min",
        "sinh",
        "cosh",
        "tanh",
        "arcsin",
        "arccos",
        "arctan",
        "det",
        "gcd",
    }
)
_DELIMITERS = {
    "{": r"\{",
    "}": r"\}",
    "|": "|",
    "‖": r"\|",
    "〈": r"\langle",
    "〉": r"\rangle",
    "⌈": r"\lceil",
    "⌉": r"\rceil",
    "⌊": r"\lfloor",
    "⌋": r"\rfloor",
    "": ".",
}


def _children(node: Any) -> list[Any]:
    return list(node.children)


def _text_of(node: Any) -> str:
    """xml_tree.Node의 text는 메서드이고 docx 트리의 text는 값이다."""
    return str(node.text() if callable(node.text) else node.text)


def _child(node: Any, name: str) -> Any:
    return next((item for item in node.children if item.name == name), None)


def _property(node: Any, properties: str, name: str) -> str | None:
    holder = _child(node, properties)
    item = _child(holder, name) if holder is not None else None
    return item.attributes.get("val") if item is not None else None


def _plain(text: str) -> str:
    out: list[str] = []
    for char in text:
        if char in _SYMBOLS:
            symbol = _SYMBOLS[char]
            out.append(symbol + " " if symbol[-1].isalpha() else symbol)
        else:
            out.append(_ESCAPED.get(char, char))
    return "".join(out).strip() if text.strip() else ""


def _inside(node: Any, name: str) -> str:
    part = _child(node, name)
    return _sequence(_children(part)) if part is not None else ""


def _sequence(nodes: Iterable[Any]) -> str:
    return "".join(_omml(node) for node in nodes)


def _delimiter(raw: str | None, default: str) -> str:
    value = default if raw is None else raw
    return _DELIMITERS.get(value, value)


def _rows(node: Any, row_name: str, cell_name: str) -> list[list[str]]:
    return [
        [_sequence(_children(cell)) for cell in _children(row) if cell.name == cell_name]
        for row in _children(node)
        if row.name == row_name
    ]


def _omml(node: Any) -> str:
    name = node.name
    if name == "r":
        pieces = "".join(_text_of(item) for item in _children(node) if item.name == "t")
        properties = _child(node, "rPr")
        if properties is not None and _child(properties, "nor") is not None:
            return rf"\text{{{pieces}}}" if pieces else ""
        return _plain(pieces)
    if name == "f":
        if _property(node, "fPr", "type") == "noBar":
            return rf"\genfrac{{}}{{}}{{0pt}}{{}}{{{_inside(node, 'num')}}}{{{_inside(node, 'den')}}}"
        return rf"\frac{{{_inside(node, 'num')}}}{{{_inside(node, 'den')}}}"
    if name == "sSup":
        base = _inside(node, "e")
        return (
            f"{{{base}}}^{{{_inside(node, 'sup')}}}"
            if len(base) > 1 and not base.isalnum()
            else f"{base}^{{{_inside(node, 'sup')}}}"
        )
    if name == "sSub":
        return f"{_inside(node, 'e')}_{{{_inside(node, 'sub')}}}"
    if name == "sSubSup":
        return f"{_inside(node, 'e')}_{{{_inside(node, 'sub')}}}^{{{_inside(node, 'sup')}}}"
    if name == "sPre":
        return f"{{}}_{{{_inside(node, 'sub')}}}^{{{_inside(node, 'sup')}}}{_inside(node, 'e')}"
    if name == "rad":
        degree = _inside(node, "deg")
        return rf"\sqrt[{degree}]{{{_inside(node, 'e')}}}" if degree else rf"\sqrt{{{_inside(node, 'e')}}}"
    if name == "nary":
        operator = _NARY.get(_property(node, "naryPr", "chr") or "∫", r"\int")
        lower, upper = _inside(node, "sub"), _inside(node, "sup")
        limits = (f"_{{{lower}}}" if lower else "") + (f"^{{{upper}}}" if upper else "")
        return f"{operator}{limits}{{{_inside(node, 'e')}}}"
    if name == "d":
        opening = _delimiter(_property(node, "dPr", "begChr"), "(")
        closing = _delimiter(_property(node, "dPr", "endChr"), ")")
        separator = _property(node, "dPr", "sepChr") or "|"
        inner = separator.join(_sequence(_children(item)) for item in _children(node) if item.name == "e")
        return rf"\left{opening} {inner} \right{closing}"
    if name == "m":
        rows = _rows(node, "mr", "e")
        body = r" \\ ".join(" & ".join(row) for row in rows)
        return rf"\begin{{matrix}} {body} \end{{matrix}}"
    if name == "eqArr":
        lines = [_sequence(_children(item)) for item in _children(node) if item.name == "e"]
        if len(lines) == 1:
            return lines[0]
        body = r" \\ ".join(lines)
        return rf"\begin{{array}}{{l}} {body} \end{{array}}"
    if name == "func":
        function = _inside(node, "fName").strip()
        function = rf"\{function}" if function in _FUNCTIONS else function
        return f"{function}({_inside(node, 'e')})"
    if name == "limLow":
        base = _inside(node, "e").strip()
        base = rf"\{base}" if base in _FUNCTIONS else base
        return f"{base}_{{{_inside(node, 'lim')}}}"
    if name == "limUpp":
        return f"{_inside(node, 'e')}^{{{_inside(node, 'lim')}}}"
    if name == "acc":
        command = _ACCENTS.get(_property(node, "accPr", "chr") or "̂", r"\hat")
        return f"{command}{{{_inside(node, 'e')}}}"
    if name == "bar":
        command = r"\underline" if _property(node, "barPr", "pos") == "bot" else r"\overline"
        return f"{command}{{{_inside(node, 'e')}}}"
    if name == "groupChr":
        command = r"\overbrace" if _property(node, "groupChrPr", "pos") == "top" else r"\underbrace"
        return f"{command}{{{_inside(node, 'e')}}}"
    if name.endswith("Pr"):
        return ""
    return _sequence(_children(node))


def omml_to_latex(node: Any) -> str | None:
    """oMath·oMathPara를 LaTeX로 옮긴다. 옮길 글이 없으면 None이다."""
    if node.name == "oMathPara":
        parts = [omml_to_latex(item) for item in _children(node) if item.name == "oMath"]
        return r" \\ ".join(part for part in parts if part) or None
    return _omml(node).strip() or None


def _mathml(node: Any) -> str:
    items = _children(node)
    name = node.name
    if name in ("mi", "mn", "mo", "mtext"):
        return _plain(_text_of(node))
    if name == "msup" and len(items) == 2:
        return f"{_mathml(items[0])}^{{{_mathml(items[1])}}}"
    if name == "msub" and len(items) == 2:
        return f"{_mathml(items[0])}_{{{_mathml(items[1])}}}"
    if name in ("msubsup", "munderover") and len(items) == 3:
        return f"{_mathml(items[0])}_{{{_mathml(items[1])}}}^{{{_mathml(items[2])}}}"
    if name == "munder" and len(items) == 2:
        return f"{_mathml(items[0])}_{{{_mathml(items[1])}}}"
    if name == "mover" and len(items) == 2:
        return f"{_mathml(items[0])}^{{{_mathml(items[1])}}}"
    if name == "mfrac" and len(items) == 2:
        return rf"\frac{{{_mathml(items[0])}}}{{{_mathml(items[1])}}}"
    if name == "msqrt":
        return rf"\sqrt{{{''.join(_mathml(item) for item in items)}}}"
    if name == "mroot" and len(items) == 2:
        return rf"\sqrt[{_mathml(items[1])}]{{{_mathml(items[0])}}}"
    if name == "mtable":
        rows = [" & ".join(_mathml(cell) for cell in _children(row)) for row in items]
        body = r" \\ ".join(rows)
        return rf"\begin{{matrix}} {body} \end{{matrix}}"
    if name == "annotation":
        return ""
    return "".join(_mathml(item) for item in items)


def mathml_to_latex(node: Any) -> str | None:
    return _mathml(node).strip() or None
