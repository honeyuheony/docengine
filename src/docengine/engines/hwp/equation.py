"""한글 수식 스크립트 → LaTeX(REQ-ENG-017). KaTeX가 그릴 수 있는 명령만 쓴다.

정답 표본이 없어 규칙은 H1 수식 어휘와 한글 수식 편집기 문법으로 정했다. 깨진 괄호는 오류 대신 가까운 구조로 닫는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from docengine.engines.hwp_layout.equation.unicode import to_unicode

#: 대소문자를 구별하는 그리스 문자. 대문자 이름은 대문자 그리스 문자다.
_GREEK = {
    name: f"\\{name}"
    for name in [
        "alpha",
        "beta",
        "gamma",
        "delta",
        "epsilon",
        "zeta",
        "eta",
        "theta",
        "iota",
        "kappa",
        "lambda",
        "mu",
        "nu",
        "xi",
        "pi",
        "rho",
        "sigma",
        "tau",
        "upsilon",
        "phi",
        "chi",
        "psi",
        "omega",
    ]
}
_GREEK |= {
    "varepsilon": "\\varepsilon",
    "vartheta": "\\vartheta",
    "varpi": "\\varpi",
    "varsigma": "\\varsigma",
    "varphi": "\\varphi",
}
_GREEK |= {
    name.upper(): f"\\{name.capitalize()}"
    for name in ["gamma", "delta", "theta", "lambda", "xi", "pi", "sigma", "upsilon", "phi", "psi", "omega"]
}
_GREEK |= {
    name.upper(): latin
    for name, latin in {
        "alpha": "A",
        "beta": "B",
        "epsilon": "E",
        "zeta": "Z",
        "eta": "H",
        "iota": "I",
        "kappa": "K",
        "mu": "M",
        "nu": "N",
        "omicron": "O",
        "rho": "P",
        "tau": "T",
        "chi": "X",
    }.items()
}
#: 대소문자를 구별하지 않는 기호 이름(소문자로 찾는다).
_SYMBOLS = {
    "times": "\\times",
    "divide": "\\div",
    "div": "\\div",
    "leq": "\\leq",
    "le": "\\leq",
    "geq": "\\geq",
    "ge": "\\geq",
    "neq": "\\neq",
    "ne": "\\neq",
    "approx": "\\approx",
    "sim": "\\sim",
    "simeq": "\\simeq",
    "cong": "\\cong",
    "equiv": "\\equiv",
    "cdot": "\\cdot",
    "cdots": "\\cdots",
    "ldots": "\\ldots",
    "vdots": "\\vdots",
    "ddots": "\\ddots",
    "inf": "\\infty",
    "infinity": "\\infty",
    "angle": "\\angle",
    "therefore": "\\therefore",
    "because": "\\because",
    "rarrow": "\\rightarrow",
    "larrow": "\\leftarrow",
    "lrarrow": "\\leftrightarrow",
    "uparrow": "\\uparrow",
    "downarrow": "\\downarrow",
    "rightarrow": "\\rightarrow",
    "leftarrow": "\\leftarrow",
    "in": "\\in",
    "notin": "\\notin",
    "subset": "\\subset",
    "subseteq": "\\subseteq",
    "supset": "\\supset",
    "superset": "\\supset",
    "supseteq": "\\supseteq",
    "cup": "\\cup",
    "cap": "\\cap",
    "smallinter": "\\cap",
    "smallunion": "\\cup",
    "emptyset": "\\emptyset",
    "forall": "\\forall",
    "exist": "\\exists",
    "exists": "\\exists",
    "parallel": "\\parallel",
    "perp": "\\perp",
    "bot": "\\bot",
    "top": "\\top",
    "triangle": "\\triangle",
    "box": "\\square",
    "square": "\\square",
    "diamond": "\\diamond",
    "star": "\\star",
    "circ": "\\circ",
    "bullet": "\\bullet",
    "partial": "\\partial",
    "nabla": "\\nabla",
    "plusminus": "\\pm",
    "pm": "\\pm",
    "minusplus": "\\mp",
    "mp": "\\mp",
    "prop": "\\propto",
    "ll": "\\ll",
    "gg": "\\gg",
    "centigrade": "{}^{\\circ}\\mathrm{C}",
    "fahrenheit": "{}^{\\circ}\\mathrm{F}",
    "deg": "{}^{\\circ}",
    "vert": "\\vert",
    "hbar": "\\hbar",
    "ell": "\\ell",
    "lbrace": "\\{",
    "rbrace": "\\}",
}
_FUNCTIONS = frozenset(
    [
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "arcsin",
        "arccos",
        "arctan",
        "sinh",
        "cosh",
        "tanh",
        "coth",
        "log",
        "ln",
        "lg",
        "exp",
        "det",
        "gcd",
        "mod",
        "min",
        "max",
    ]
)
_LIMITS = {"lim": "\\lim", "sum": "\\sum", "prod": "\\prod", "coprod": "\\coprod", "int": "\\int", "oint": "\\oint"}
_LIMITS |= {"dint": "\\iint", "tint": "\\iiint", "bigcup": "\\bigcup", "bigcap": "\\bigcap", "inter": "\\bigcap"}
_LIMITS |= {"union": "\\bigcup"}
_ACCENTS = {
    "bar": "\\overline",
    "overline": "\\overline",
    "under": "\\underline",
    "underline": "\\underline",
    "vec": "\\vec",
    "hat": "\\hat",
    "tilde": "\\tilde",
    "dot": "\\dot",
    "ddot": "\\ddot",
    "acute": "\\acute",
    "grave": "\\grave",
    "check": "\\check",
    "arch": "\\overset{\\frown}",
    "dyad": "\\overleftrightarrow",
}
_FONTS = {"rm": "\\mathrm", "bold": "\\mathbf", "bf": "\\mathbf"}
_ENVIRONMENTS = {
    "cases": ("\\begin{cases}", "\\end{cases}"),
    "matrix": ("\\begin{matrix}", "\\end{matrix}"),
    "pmatrix": ("\\begin{pmatrix}", "\\end{pmatrix}"),
    "bmatrix": ("\\begin{bmatrix}", "\\end{bmatrix}"),
    "dmatrix": ("\\begin{vmatrix}", "\\end{vmatrix}"),
    "vmatrix": ("\\begin{vmatrix}", "\\end{vmatrix}"),
    "pile": ("\\begin{matrix}", "\\end{matrix}"),
    "lpile": ("\\begin{array}{l}", "\\end{array}"),
    "rpile": ("\\begin{array}{r}", "\\end{array}"),
    "cpile": ("\\begin{matrix}", "\\end{matrix}"),
    "eqalign": ("\\begin{aligned}", "\\end{aligned}"),
}
#: 단어 앞에 붙여 쓴 글꼴·함수 이름(rmABC, sinx). 단어 전체가 이름이 아닐 때만 뗀다.
_GLUED_PREFIXES = ("rm", "it", "bold", *sorted(_FUNCTIONS, key=len, reverse=True), "sim", "cdots")
_TOKEN = re.compile(r'\s+|<->|<=|>=|!=|==|\+-|-\+|->|<-|<<|>>|"[^"]*"|[A-Za-z]+|\d+(?:\.\d+)?|[가-힣]+|.', re.DOTALL)
#: 한글 수식 편집기의 두 글자 이상 연산자. rea-hwp render/equation/tables.py의 명령 표와 같은 뜻이다.
_OPERATORS = {
    "<=": "\\leq",
    ">=": "\\geq",
    "!=": "\\neq",
    "==": "\\equiv",
    "+-": "\\pm",
    "-+": "\\mp",
    "->": "\\rightarrow",
    "<-": "\\leftarrow",
    "<->": "\\leftrightarrow",
    "<<": "\\ll",
    ">>": "\\gg",
}
#: 수식 글꼴 대응표에 없는 사용자 정의 글자. 뜻을 알 수 없고 KaTeX가 거부하므로 뺀다.
_UNMAPPED_PRIVATE_USE = re.compile("[\ue000-\uf8ff]")
_ESCAPED = {
    "%": "\\%",
    "$": "\\$",
    "\\": "\\backslash ",
    "{": "\\{",
    "}": "\\}",
    "_": "\\_",
    "^": "\\wedge ",
    "#": "\\#",
    "&": "\\&",
}
_TEXT_ESCAPES = {
    "{": "\\{",
    "}": "\\}",
    "\\": "\\backslash ",
    "%": "\\%",
    "$": "\\$",
    "#": "\\#",
    "&": "\\&",
    "_": "\\_",
    "^": "\\^{}",
    "~": "\\~{}",
}
_ALSO_SYMBOLS = {"․": "\\cdot", "·": "\\cdot", "°": "{}^{\\circ}", "△": "\\triangle", "×": "\\times"}
_DELIMITERS = {
    "lbrace": "\\{",
    "rbrace": "\\}",
    "lbrack": "[",
    "rbrack": "]",
    "lfloor": "\\lfloor",
    "rfloor": "\\rfloor",
    "lceil": "\\lceil",
    "rceil": "\\rceil",
    "langle": "\\langle",
    "rangle": "\\rangle",
    "{": "\\{",
    "}": "\\}",
    "|": "|",
    "(": "(",
    ")": ")",
    "[": "[",
    "]": "]",
    ".": ".",
    "<": "<",
    ">": ">",
}


def _lexed(script: str) -> list[str]:
    tokens: list[str] = []
    for token in _TOKEN.findall(script):
        if token.isspace():
            continue
        if token.isascii() and token.isalpha() and not _is_name(token):
            prefix = next((p for p in _GLUED_PREFIXES if token.startswith(p) and len(token) > len(p)), None)
            if prefix is not None:
                tokens.extend(_lexed(prefix) + _lexed(token[len(prefix) :]))
                continue
        tokens.append(token)
    return tokens


def _is_name(word: str) -> bool:
    lower = word.lower()
    return (
        word in _GREEK
        or lower in _SYMBOLS
        or lower in _FUNCTIONS
        or lower in _LIMITS
        or lower in _ACCENTS
        or lower in _ENVIRONMENTS
        or lower in _FONTS
        or lower in {"it", "left", "right", "over", "atop", "sqrt", "root", "of", "from", "to", "not"}
    )


@dataclass
class _Parser:
    tokens: list[str]
    at: int = 0

    def peek(self) -> str | None:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def take(self) -> str:
        token = self.tokens[self.at]
        self.at += 1
        return token

    def peek_name(self) -> str:
        token = self.peek()
        return token.lower() if token is not None else ""

    def sequence(
        self, stop: frozenset[str] = frozenset({"}"}), inside_environment: bool = False, initial_font: str | None = None
    ) -> str:
        """stop 단어이나 끝까지 읽는다. 환경 밖의 줄 나눔·맞춤은 aligned로 감싼다."""
        atoms: list[str] = []
        font = initial_font
        has_rows = False
        while (token := self.peek()) is not None and token.lower() not in stop:
            name = token.lower()
            if name in _FONTS:
                self.take()
                font = _FONTS[name]
            elif name == "it":
                self.take()
                font = None
            elif name in {"over", "atop"}:
                self.take()
                numerator = atoms.pop() if atoms else ""
                denominator = self.atom_with_scripts(font)
                if name == "over":
                    atoms.append(f"\\frac{{{numerator}}}{{{denominator}}}")
                else:
                    atoms.append(f"{{{numerator} \\atop {denominator}}}")
            elif token == "#":
                self.take()
                atoms.append("\\\\")
                has_rows = True
            elif token == "&":
                self.take()
                atoms.append("&")
                has_rows = True
            elif token == "}" or name == "right":
                # 짝이 없는 닫는 괄호와 RIGHT는 건너뛴다. RIGHT 뒤의 구분 기호는 평범한 글자로 남는다.
                self.take()
            else:
                atoms.append(self.atom_with_scripts(font))
        text = " ".join(atoms)
        if has_rows and not inside_environment:
            return f"\\begin{{aligned}}{text}\\end{{aligned}}"
        return text

    def atom_with_scripts(self, font: str | None) -> str:
        base = self.atom(font)
        lower = upper = None
        while (token := self.peek()) in {"_", "^"} or self.peek_name() in {"from", "to"}:
            below = token == "_" or self.peek_name() == "from"
            if (lower if below else upper) is not None:
                # 같은 쪽 첨자가 또 오면 KaTeX가 오류를 내므로 앞을 묶는다.
                base, lower, upper = _scripted(base, lower, upper), None, None
            self.take()
            argument = "" if self.peek_name() in {"from", "to", ""} else self.atom(font)
            if below:
                lower = argument
            else:
                upper = argument
        return _scripted(base, lower, upper)

    def atom(self, font: str | None) -> str:
        token = self.peek()
        if token is None or token.lower() in {"}", "#", "&", "right", "over", "atop"} or token in {"_", "^"}:
            return "{}"
        self.take()
        name = token.lower()
        if token == "{":
            text = self.sequence(initial_font=font)
            if self.peek() == "}":
                self.take()
            return f"{{{text}}}"
        if token == "'" or name == "prime":
            # 프라임을 공백으로 떼면 KaTeX가 위 첨자 중복으로 본다.
            count = 1
            while self.peek() == "'" or self.peek_name() == "prime":
                self.take()
                count += 1
            return "'" * count
        if token in _OPERATORS:
            return _OPERATORS[token]
        if len(token) >= 2 and token[0] == token[-1] == '"':
            quoted = "".join(_TEXT_ESCAPES.get(char, char) for char in token[1:-1])
            return f"\\text{{{quoted}}}"
        if token in {"~", "`"}:
            return r"\;" if token == "~" else "\\,"
        if token in _GREEK:
            return _GREEK[token]
        if name == "left":
            return self.fenced(font)
        if name == "sqrt" or name == "root":
            return self.root(font)
        if name in _ACCENTS:
            argument = self.atom(font)
            return f"{_ACCENTS[name]}{{{argument}}}"
        if name in _ENVIRONMENTS:
            return self.environment(name)
        if name in _FONTS or name == "it":
            return "{}"
        if name == "not":
            return "\\not" + self.atom(font) if self.peek() is not None else ""
        if name in _FUNCTIONS:
            return f"\\operatorname{{{name}}}" if name in {"lg", "mod"} else f"\\{name}"
        if name in _LIMITS:
            return _LIMITS[name]
        if name in _SYMBOLS:
            return _SYMBOLS[name]
        if name in {"of", "from", "to"} or (token.isascii() and token.isalpha()):
            return f"{font}{{{token}}}" if font else token
        if token[0].isascii() and token[0].isdigit():
            return token
        if token in _ALSO_SYMBOLS:
            return _ALSO_SYMBOLS[token]
        if token in _ESCAPED:
            return _ESCAPED[token]
        return token if token.isascii() else f"\\text{{{token}}}"

    def fenced(self, font: str | None) -> str:
        opening = _delimiter(self.take()) if self.peek() is not None else "."
        inner = self.sequence(frozenset({"right", "}"}))
        closing = "."
        if self.peek_name() == "right":
            self.take()
            closing = _delimiter(self.take()) if self.peek() is not None else "."
        return f"\\left{opening} {inner} \\right{closing}"

    def root(self, font: str | None) -> str:
        first = self.atom(font)
        if self.peek_name() == "of":
            self.take()
            return f"\\sqrt[{first}]{{{self.atom(font)}}}"
        return f"\\sqrt{{{first}}}"

    def environment(self, name: str) -> str:
        opening, closing = _ENVIRONMENTS[name]
        if self.peek() != "{":
            return f"{opening}{self.atom(None)}{closing}"
        self.take()
        text = self.sequence(inside_environment=True)
        if self.peek() == "}":
            self.take()
        return f"{opening}{text}{closing}"


def _delimiter(token: str) -> str:
    return _DELIMITERS.get(token) or _DELIMITERS.get(token.lower(), ".")


def _scripted(base: str, lower: str | None, upper: str | None) -> str:
    if lower is None and upper is None:
        return base
    # 첨자가 달린 것에 다시 첨자를 달 수 있도록 묶는다.
    below = f"_{{{lower}}}" if lower is not None else ""
    above = f"^{{{upper}}}" if upper is not None else ""
    return f"{{{base}}}{below}{above}" if "_" in base or "^" in base or "'" in base else f"{base}{below}{above}"


def to_latex(script: str) -> str | None:
    """깨진 스크립트도 가능한 만큼 옮긴다. 파서 재귀 한도를 넘게 깊으면 None(원본 스크립트는 글에 그대로 남는다)."""
    try:
        parser = _Parser(_lexed(_UNMAPPED_PRIVATE_USE.sub("", to_unicode(script))))
        parts = []
        while parser.peek() is not None:
            parts.append(parser.sequence(frozenset()))
    except RecursionError:
        return None
    return " ".join(part for part in parts if part)
