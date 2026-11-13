"""REQ-LINK-007: viewer-js 공개 함수의 입력은 요소 id·글자 범위·표 상자뿐이고, 화면 글을 비교해 위치를 어림하는 코드가 없다."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

VIEWER = Path(__file__).parents[2] / "viewer"
SOURCE = VIEWER / "src" / "viewer.ts"
#: TypeScript 타입 검사기로 export 함수의 인자 이름과 형을 뽑는다.
SIGNATURES = """
const ts = require("typescript");
const program = ts.createProgram([process.argv[1]], {strict: true, target: ts.ScriptTarget.ES2022, lib: ["lib.es2022.d.ts", "lib.dom.d.ts"]});
const checker = program.getTypeChecker();
const source = program.getSourceFile(process.argv[1]);
const found = {};
for (const symbol of checker.getExportsOfModule(checker.getSymbolAtLocation(source))) {
  const type = checker.getTypeOfSymbolAtLocation(symbol, source);
  for (const signature of type.getCallSignatures()) {
    found[symbol.name] = signature.parameters.map((p) => [p.name, checker.typeToString(checker.getTypeOfSymbolAtLocation(p, source))]);
  }
}
console.log(JSON.stringify(found));
"""
#: 강조할 대상이 아니라 그릴 곳·표시 방식을 정하는 인자.
PLACE_AND_STYLE = {
    "root": "ParentNode",
    "layer": "HTMLElement",
    "selection": "Selection | null",
    "className": "string",
    "ptScale": "number",
}
TARGETS = {"eid": "string", "start": "number", "end": "number", "boxes": "Box[]"}


@pytest.fixture(scope="module")
def signatures() -> dict[str, list[list[str]]]:
    node = shutil.which("node")
    assert node, "node가 없다. viewer 시험은 node를 쓴다."
    assert (VIEWER / "node_modules" / "typescript").is_dir(), "viewer에서 npm install을 먼저 실행한다."
    done = subprocess.run(
        [node, "-e", SIGNATURES, str(SOURCE)], cwd=VIEWER, capture_output=True, text=True, check=True, timeout=120
    )
    parsed: dict[str, list[list[str]]] = json.loads(done.stdout)
    return parsed


@pytest.mark.viewer_npm
def test_req_link_007_public_functions_are_the_known_set(signatures: dict[str, list[list[str]]]) -> None:
    assert set(signatures) == {"highlight", "paintBoxes", "clearMarks", "selectionRanges"}


@pytest.mark.viewer_npm
def test_req_link_007_inputs_are_element_id_letter_range_and_table_boxes(
    signatures: dict[str, list[list[str]]],
) -> None:
    allowed = PLACE_AND_STYLE | TARGETS
    wrong = [
        (function, name, kind)
        for function, parameters in signatures.items()
        for name, kind in parameters
        if allowed.get(name) != kind
    ]
    assert wrong == []
    assert [name for name, _ in signatures["highlight"]][:4] == ["root", "eid", "start", "end"]


def test_req_link_007_screen_text_is_only_measured_never_compared() -> None:
    code = "\n".join(line.split("//")[0] for line in SOURCE.read_text(encoding="utf-8").splitlines())
    assert re.findall(r"\.(?:indexOf|includes|search|match|localeCompare|startsWith|endsWith)\(", code) == []
    uses = re.findall(r"[^\n]*(?:textContent|innerText|\.data\b|nodeValue)[^\n]*", code)
    assert len(uses) == 1 and '(span.textContent ?? "").length' in uses[0]
