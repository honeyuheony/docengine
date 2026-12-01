"""docx 수식 판정: docling 공개 정답의 LaTeX와 엔진의 latex를 공백과 표기 차이를 빼고 비교한다. TH 판정이 아니다.

쓰는 법: check_formula_truth.py [--show]. 정답은 docling의 회귀 시험 기대값이다.
"""

import json
import re
import sys
from pathlib import Path

from docengine import api
from docengine.model import Kind
from docengine.model.traverse import iter_all_elements

BASE = Path(__file__).resolve().parents[1] / "data" / "docx-judge" / "docling"


def key(latex: str | None) -> str:
    """공백, \\left·\\right, 묶음 괄호를 뺀 비교 키. 렌더 결과가 같은 표기 차이를 흡수한다."""
    text = re.sub(r"\\left|\\right|\s|_\{\}|\^\{\}", "", latex or "")
    return text.replace("{", "").replace("}", "")


def main() -> int:
    show = "--show" in sys.argv
    hit = total = extra = 0
    for path in sorted((BASE / "groundtruth").glob("*.json")):
        truth = json.loads(path.read_text("utf-8"))
        wanted = [t["text"] for t in truth["texts"] if t["label"] == "formula"]
        if not wanted:
            continue
        source = BASE / "sources" / path.name.removesuffix(".json")
        canonical = api.parse(source.read_bytes(), source.name)
        got = [e.latex for e in iter_all_elements(canonical.document) if e.kind is Kind.FORMULA]
        got_keys = [key(item) for item in got]
        for item in wanted:
            total += 1
            if key(item) in got_keys:
                got_keys.remove(key(item))
                hit += 1
            elif show:
                print(f"{source.name}: 정답 {item!r}")
        extra += len(got_keys)
        if show and got_keys:
            print(f"{source.name}: 정답에 없는 수식 {got_keys[:6]}")
    print(f"수식 {total}개 중 일치 {hit} = {hit / max(total, 1):.4f}, 정답에 없는 수식 {extra}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
