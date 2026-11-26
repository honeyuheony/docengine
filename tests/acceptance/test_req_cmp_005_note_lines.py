"""REQ-CMP-005: split_note_line이 각주 줄이 붙은 문단 글을 (본문, 각주 줄)로 나눈다.

규칙은 3차 회사 대조가 docparse 0.4.0 소스에서 읽어 준 것이다. 글의 마지막 줄 하나만 보고, 그 줄이 「(주: 」로 시작해
「)」로 끝나며 앞에 줄바꿈이 있을 때만 나눈다(docs/compat/mapping.md).
"""

import os
from pathlib import Path

import pytest

import docparse
from docparse.outline import NOTE_OPEN, split_note_line

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
D01 = CORPUS / "oss" / "rhwp" / "143E433F503322BD33.hwp"


def test_note_lines_after_the_body_are_split_off() -> None:
    text = "연금 수급자가 늘었다.\n(주: 1) 보건복지부 자료)\n(주: 2) 통계청 자료)"

    assert split_note_line(text) == ("연금 수급자가 늘었다.\n(주: 1) 보건복지부 자료)", "(주: 2) 통계청 자료)")


def test_text_without_a_note_line_is_all_body() -> None:
    text = "본문 첫 줄\n본문 둘째 줄(주석 아님)"

    assert split_note_line(text) == (text, "")


def test_a_lone_note_line_stays_whole_as_the_body() -> None:
    assert split_note_line("(주: 1) 보건복지부 자료)") == ("(주: 1) 보건복지부 자료)", "")


@pytest.mark.corpus
def test_note_paragraphs_of_a_built_document_stay_whole_as_the_body() -> None:
    notes = [e.text for e in docparse.build_document(D01).elements if e.text.startswith(NOTE_OPEN)]

    assert notes
    assert all(split_note_line(text) == (text, "") for text in notes)
