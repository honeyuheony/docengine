"""REQ-ENG-017: 한글 수식 스크립트를 LaTeX로 바꾸고, KaTeX가 오류 없이 그린다. 쪽 보기 수식은 한컴 수식 글꼴을 쓰지 않는다."""

import json
import os
import re
import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine.engines.hwp import convert
from docengine.model import Canonical, Element, GlyphRun, Kind, iter_all_elements, iter_draw_items
from docengine.view.svg import page_svg

CORPUS = corpus_root()
#: viewer 의존성에 KaTeX가 없어(새 의존성 금지) 같은 기계의 배포본을 쓴다. 다른 기계는 DOCENGINE_KATEX를 준다.
KATEX = Path(os.environ.get("DOCENGINE_KATEX", Path.home() / ".bun/install/cache/katex@0.16.47@@@1/dist/katex.min.js"))
SAMPLE = "oss/rhwp/3-09월_교육_통합_2022.hwp"
CHECK = """
const katex = require(process.argv[1]);
const items = JSON.parse(require("fs").readFileSync(0, "utf8"));
const bad = [];
for (const item of items) {
  try { katex.renderToString(item, {throwOnError: true, displayMode: true, strict: "ignore"}); }
  catch (error) { bad.push([item, String(error.message)]); }
}
console.log(JSON.stringify(bad));
"""


@cache
def canonical() -> Canonical:
    return convert((CORPUS / SAMPLE).read_bytes()).canonical


def formulas() -> list[Element]:
    return [e for e in iter_all_elements(canonical().document) if e.kind is Kind.FORMULA]


def katex_failures(items: list[str]) -> list[list[str]]:
    node = shutil.which("node")
    if not node:
        pytest.skip("node가 없다.")
    if not KATEX.is_file():
        pytest.skip(f"KaTeX 배포본 {KATEX}이 없다. DOCENGINE_KATEX에 katex.min.js 경로를 준다.")
    done = subprocess.run(
        [node, "-e", CHECK, str(KATEX)],
        input=json.dumps(items),
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    failures: list[list[str]] = json.loads(done.stdout)
    return failures


@pytest.mark.corpus
def test_req_eng_017_every_formula_has_latex_beside_its_script() -> None:
    found = formulas()
    assert found
    assert [e.id for e in found if not e.latex or not e.text] == []


@pytest.mark.corpus
def test_req_eng_017_katex_draws_every_formula_without_error() -> None:
    assert katex_failures(sorted({e.latex or "" for e in formulas()})) == []


def test_req_eng_017_check_catches_latex_katex_cannot_draw() -> None:
    assert len(katex_failures([r"\frac{1}{2}", r"\begin{cases}"])) == 1


@pytest.mark.corpus
def test_req_eng_017_page_view_draws_formula_with_public_math_fonts_only() -> None:
    page = next(p for p in canonical().pages or () if any(isinstance(i, GlyphRun) for i in iter_draw_items(p.items)))
    ids = {e.id for e in formulas()}
    runs = [i for i in iter_draw_items(page.items) if isinstance(i, GlyphRun) and i.element in ids]
    hancom = {run.font_name for run in runs} & {"HYhwpEQ", "HyhwpEQ", "HancomEQN"}
    assert hancom
    faces = re.findall(r"@font-face\{font-family:'([^']+)';src:([^}]+)\}", page_svg(page, {}))
    for family, sources in faces:
        if family in hancom:
            assert "local('STIX Two Math')" in sources
            assert family not in sources
    assert hancom <= {family for family, _ in faces}


@pytest.mark.corpus
def test_req_eng_017_formula_glyphs_are_unicode_not_hancom_private_use() -> None:
    ids = {e.id for e in formulas()}
    private = {
        char
        for page in canonical().pages or ()
        for item in iter_draw_items(page.items)
        if isinstance(item, GlyphRun) and item.element in ids
        for char in item.text
        if 0xE000 <= ord(char) <= 0xF8FF
    }
    assert private == set()
