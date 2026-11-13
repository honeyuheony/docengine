"""REQ-CMP-004: build_document 요소 글의 글자 묶음(공백 제외)은 정본 본문·각주의 글자 묶음과 같다. 같은 글을 두 번 넣지 않는다.

근거: 회사 출력 비교에서 중첩 표가 있는 문서를 포함한 23건은 docparse 글자(공백 제외)가 docengine 정본과 하나까지 같았다.
늘어나도 되는 글자는 근거가 있는 표기뿐이다: 각주·미주 줄의 「(주: 번호) …)」와 수식을 감싼 「$…$」(회사 출력 비교의 docparse 글).
머리말·꼬리말은 요소가 아니라 metadata로 가므로 양쪽에서 뺀다.
"""

from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docengine.api import parse
from docengine.model import Canonical, Element, Kind
from docparse.document import OkfDocument

#: 모든 시험이 말뭉치의 공개 rhwp 표본을 읽는다.
pytestmark = pytest.mark.corpus


def visible(elements: Iterable[Element]) -> Iterator[Element]:
    for element in elements:
        if element.hidden:
            continue
        yield element
        yield from visible(element.children)


def characters(texts: Iterable[str]) -> Counter[str]:
    return Counter(character for text in texts for character in text if not character.isspace())


def canonical_characters(canonical: Canonical) -> Counter[str]:
    document = canonical.document
    return characters(e.text for e in visible((*document.body, *document.notes)) if e.text)


def okf_characters(built: OkfDocument) -> Counter[str]:
    texts = [text for element in built.elements for text in (element.text, element.caption or "")]
    texts += [cell.text for element in built.elements if element.table for cell in element.table.cells]
    return characters(texts)


def allowed_extra(canonical: Canonical) -> Counter[str]:
    """각주·미주 하나마다 「(주:」, 번호, 「)」 두 개, 글이 있는 수식 하나마다 「$」 두 개."""
    document = canonical.document
    notes = [note for note in document.notes if note.kind in {Kind.FOOTNOTE, Kind.ENDNOTE} and not note.hidden]
    extra = characters(f"(주:{number}))" for number in range(1, len(notes) + 1))
    formulas = sum(1 for e in visible((*document.body, *document.notes)) if e.kind is Kind.FORMULA and e.text)
    extra["$"] += 2 * formulas
    return extra


@pytest.mark.parametrize("sample", sorted(COMPANY_SAMPLES))
def test_okf_elements_hold_each_canonical_character_once(sample: str) -> None:
    path: Path = SAMPLES / COMPANY_SAMPLES[sample]
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = parse(path)

    found = okf_characters(docparse.build_document(path))

    expected = canonical_characters(canonical) + allowed_extra(canonical)
    assert {c: found[c] - expected[c] for c in found.keys() | expected.keys() if found[c] != expected[c]} == {}
