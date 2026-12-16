"""REQ-CMP-004: build_document 요소 글의 글자 묶음(공백 제외)은 정본 본문·각주의 글자 묶음과 같다. 같은 글을 두 번 넣지 않는다.

근거: 회사 출력 비교에서 중첩 표가 있는 문서를 포함한 23건은 docparse 글자(공백 제외)가 docengine 정본과 하나까지 같았다.
늘어나도 되는 글자는 근거가 있는 표기뿐이다(회사 1~3차 대조의 docparse 글): 각주·미주의 「(주: 표지 …)」와 본문의
참조 표지, 수식을 감싼 「$…$」, 표·그림·수식 캡션의 자동 번호. 표 밖 문단 하나의 각주는 「(주: 1) 가; 2) 나)」 한 줄로
묶이고, 칸 안 각주는 각주 줄 없이 글만 칸 글에 들어가 본문 참조 표지만 늘어난다. 표지·번호와 각주의 주인 문단은
원본 hwp의 컨트롤 기록에서 직접 센다.
머리말·꼬리말의 표 밖 글은 요소가 아니라 metadata로 가므로 양쪽에서 뺀다. 머리말·꼬리말 안 표는 본문 표 요소로 나오므로
(3차 대조 부록 A 1.5) 그 글은 정본 쪽에 더한다.
"""

from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES

import docparse
from docengine.api import parse
from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp.binary.models.controls import AutoNumberCtrl, CellListHeader, NoteCtrl
from docengine.engines.hwp.binary.structure import RecordView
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


def margin_table_characters(canonical: Canonical) -> Counter[str]:
    margins = [f for f in canonical.document.furniture if f.kind in {Kind.HEADER, Kind.FOOTER} and not f.hidden]
    return characters(e.text for t in tables_of(margins) for e in visible([t]) if e.text)


def tables_of(elements: Iterable[Element]) -> Iterator[Element]:
    """다른 표 안에 있지 않은 숨지 않은 표."""
    for element in elements:
        if element.hidden:
            continue
        if element.kind is Kind.TABLE:
            yield element
        else:
            yield from tables_of(element.children)


def okf_characters(built: OkfDocument) -> Counter[str]:
    texts = [text for element in built.elements for text in (element.text, element.caption or "")]
    texts += [cell.text for element in built.elements if element.table for cell in element.table.cells]
    return characters(texts)


#: hwp 자동 번호 종류 가운데 그림(3)·표(4)·수식(5). docparse는 이 번호를 캡션 글에 채운다(2차 대조 d12 「표 1 자료형」).
CAPTION_NUMBER_KINDS = frozenset({3, 4, 5})


def decorated(prefix: int, number: int, suffix: int) -> str:
    return f"{chr(prefix) if prefix else ''}{number}{chr(suffix) if suffix else ''}"


def parent_index(records: list[RecordView], index: int) -> int | None:
    level = records[index].level
    return next((i for i in range(index - 1, -1, -1) if records[i].level == level - 1), None)


def in_cell(records: list[RecordView], paragraph: int) -> bool:
    """문단이 놓인 문단 목록(같은 수준의 바로 앞 LIST_HEADER)이 표 칸이거나, 그 목록을 가진 컨트롤의 주인 문단이 칸 안이다."""
    level = records[paragraph].level
    for i in range(paragraph - 1, -1, -1):
        if records[i].level < level:
            break
        if records[i].level == level and records[i].tag == tags.LIST_HEADER:
            if isinstance(records[i].model, CellListHeader):
                return True
            break
    control = parent_index(records, paragraph)
    owner = parent_index(records, control) if control is not None else None
    return owner is not None and in_cell(records, owner)


def hwp_marks(path: Path) -> tuple[list[tuple[bool, list[str]]], list[str]]:
    """원본 기록의 (주인 문단마다 (칸 안인지, 각주·미주 컨트롤 표지), 캡션 자동 번호). 표지 예: 「4)」「문1）」."""
    document = HwpDocument.open(path.read_bytes())
    owners: dict[tuple[int, int], tuple[bool, list[str]]] = {}
    numbers: list[str] = []
    for section in document.section_numbers:
        records = document.section_records(section)
        for index, record in enumerate(records):
            control = record.model
            if isinstance(control, NoteCtrl):
                owner = parent_index(records, index)
                assert owner is not None and records[owner].tag == tags.PARA_HEADER
                label = decorated(control.prefix_char, control.number, control.suffix_char)
                owners.setdefault((section, owner), (in_cell(records, owner), []))[1].append(label)
            elif isinstance(control, AutoNumberCtrl) and int(control.kind) in CAPTION_NUMBER_KINDS:
                numbers.append(decorated(control.prefix_char, control.number, control.suffix_char))
    return list(owners.values()), numbers


def allowed_extra(canonical: Canonical, path: Path) -> Counter[str]:
    """표 밖 각주는 표지 두 번(본문 참조, 각주 줄 머리)과 주인 문단마다 「(주:」「)」·「;」 k−1개, 칸 안 각주는 본문 참조 표지 한 번.

    글이 있는 수식마다 「$」 두 개, 캡션 번호도 늘어난다. 칸 안 각주는 각주 줄이 없으므로 「(주:)」가 늘지 않는다.
    """
    document = canonical.document
    notes = [note for note in document.notes if note.kind in {Kind.FOOTNOTE, Kind.ENDNOTE} and not note.hidden]
    owners, numbers = hwp_marks(path)
    assert sum(len(labels) for _, labels in owners) == len(notes), "원본 각주 컨트롤 수와 정본 각주 수가 다르다"
    extra = characters(numbers)
    for cell, labels in owners:
        extra += characters("".join(labels) if cell else "".join(labels) * 2 + "(주:)" + ";" * (len(labels) - 1))
    formulas = sum(1 for e in visible((*document.body, *document.notes)) if e.kind is Kind.FORMULA and e.text)
    extra["$"] += 2 * formulas
    return extra


@pytest.mark.parametrize("sample", sorted(COMPANY_SAMPLES))
def test_okf_elements_hold_each_canonical_character_once(sample: str) -> None:
    path: Path = SAMPLES / COMPANY_SAMPLES[sample]
    assert path.is_file(), f"표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = parse(path)

    found = okf_characters(docparse.build_document(path))

    expected = canonical_characters(canonical) + margin_table_characters(canonical) + allowed_extra(canonical, path)
    assert {c: found[c] - expected[c] for c in found.keys() | expected.keys() if found[c] != expected[c]} == {}
