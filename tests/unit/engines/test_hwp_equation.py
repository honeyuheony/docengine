"""한글 수식 스크립트 → LaTeX 규칙. 기대값은 한글 수식 편집기 문법으로 손으로 적었다."""

import pytest

from docengine.engines.hwp.equation import to_latex


@pytest.mark.parametrize(
    ("script", "latex"),
    [
        ("{a} over {b}", r"\frac{{a}}{{b}}"),
        ("x+1 over 2", r"x + \frac{1}{2}"),
        ("sqrt {2}", r"\sqrt{{2}}"),
        ("root 3 of x", r"\sqrt[3]{x}"),
        ("x^{2} +1", "x^{{2}} + 1"),
        ("a_1_2", "{a_{1}}_{2}"),
        ("LEFT ( x RIGHT )", r"\left( x \right)"),
        ("left { a right .", r"\left\{ a \right."),
        ("sum from {k=1} to n a", r"\sum_{{k = 1}}^{n} a"),
        ("int _{0} ^{1} x dx", r"\int_{{0}}^{{1}} x dx"),
        ("lim _{x rarrow INF}", r"\lim_{{x \rightarrow \infty}}"),
        ("alpha + ALPHA + GAMMA + gamma", r"\alpha + A + \Gamma + \gamma"),
        ("a TIMES b LEQ c", r"a \times b \leq c"),
        ("a times b leq c", r"a \times b \leq c"),
        ("bar AB", r"\overline{AB}"),
        ("vec a", r"\vec{a}"),
        ("rm ABC", r"\mathrm{ABC}"),
        ("rmABC", r"\mathrm{ABC}"),
        ("rm A it b", r"\mathrm{A} b"),
        ("sin x + COS y", r"\sin x + \cos y"),
        ("sinx", r"\sin x"),
        ("f'' ( x )", "f '' ( x )"),
        ("a`b~c", r"a \, b \; c"),
        ("cases{a#b}", r"\begin{cases}a \\ b\end{cases}"),
        ("matrix{a&b#c&d}", r"\begin{matrix}a & b \\ c & d\end{matrix}"),
        ("a=b#c=d", r"\begin{aligned}a = b \\ c = d\end{aligned}"),
        ("eqalign{a&=b}", r"\begin{aligned}a & = b\end{aligned}"),
        ("20 %", r"20 \%"),
        ("가격", r"\text{가격}"),
        ("3 CENTIGRADE", r"3 {}^{\circ}\mathrm{C}"),
        ("rm P (0 LEQ Z)", r"\mathrm{P} ( 0 \leq \mathrm{Z} )"),
        ("A \ue04d B", "A | B"),
        ("a <= b", r"a \leq b"),
        ("a != b", r"a \neq b"),
        ("x +- 1", r"x \pm 1"),
        ("a -> b", r"a \rightarrow b"),
        ("a <-> b", r"a \leftrightarrow b"),
        ('"if x" y', r"\text{if x} y"),
        ("rm{ABC}", r"{\mathrm{ABC}}"),
        ("LEFT lbrace a RIGHT rbrace", r"\left\{ a \right\}"),
        ("①", r"\text{①}"),
        ("A \uf8fe B", "A B"),
    ],
)
def test_script_to_latex(script: str, latex: str) -> None:
    assert to_latex(script) == latex


@pytest.mark.parametrize(
    "script", ["}", "RIGHT )", "over", "a over", "{", "_", "^", "#", "&", "LEFT", "sqrt", "x from to", "}}{{", "cases"]
)
def test_broken_script_ends_without_error(script: str) -> None:
    assert isinstance(to_latex(script), str)


@pytest.mark.parametrize("script", ["{" * 5000, "sin" * 2000, "sqrt " * 5000])
def test_too_deep_script_gives_none_without_error(script: str) -> None:
    assert to_latex(script) is None


def test_empty_script_gives_empty_latex() -> None:
    assert to_latex("") == ""
    assert to_latex("   ") == ""
