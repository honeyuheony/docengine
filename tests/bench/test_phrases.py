from functools import cache

import pytest
from external_inputs import corpus_root

from docengine.bench.phrases import PHRASES_PER_DOCUMENT, phrase_hits, phrase_records, sample_phrases
from docengine.bench.reference import ReferenceChar, ReferencePage, read_reference
from docengine.engines.hwp import Conversion, convert
from docengine.link import find_text

CORPUS = corpus_root()
TEXT = "oss/rhwp/143E433F503322BD33"


@cache
def converted() -> Conversion:
    path = CORPUS / f"{TEXT}.hwp"
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes())


def reference_page(text: str, x0: float = 100.0, y0: float = 200.0) -> ReferencePage:
    chars = tuple(
        ReferenceChar(char, x0 + 10 * i, y0 + 8, "Batang", (x0 + 10 * i, y0, x0 + 10 * (i + 1), y0 + 10))
        for i, char in enumerate(text)
    )
    return ReferencePage(595.0, 842.0, chars, ())


@pytest.mark.corpus
def test_sampled_phrases_are_deterministic_and_unique_in_document() -> None:
    canonical = converted().canonical

    phrases = sample_phrases(canonical, "doc-a")

    assert phrases == sample_phrases(canonical, "doc-a")
    assert len(phrases) == PHRASES_PER_DOCUMENT
    assert len(set(phrases)) == len(phrases)
    for phrase in phrases:
        spans = find_text(canonical, phrase)
        letters = sum(end - start for _, start, end in spans)
        assert letters <= len(phrase), phrase


@pytest.mark.corpus
def test_phrase_records_have_located_boxes_per_page() -> None:
    records = phrase_records(converted().canonical, "doc-a")

    assert [record["text"] for record in records] == sample_phrases(converted().canonical, "doc-a")
    assert all(record["boxes"] for record in records)
    for record in records:
        for page, x0, y0, x1, y1 in record["boxes"]:
            assert page >= 0 and x0 < x1 and y0 < y1


def test_phrase_covering_reference_box_is_hit() -> None:
    reference = [reference_page("가나다 라마바사")]
    phrases = [{"text": "다라마", "boxes": [[0, 121.0, 199.0, 161.0, 211.0]]}]

    assert phrase_hits(phrases, reference) == (1, 1, 0)


def test_phrase_box_with_low_iou_is_miss() -> None:
    reference = [reference_page("가나다 라마바사")]
    phrases = [{"text": "다라마", "boxes": [[0, 150.0, 199.0, 190.0, 211.0]]}]

    assert phrase_hits(phrases, reference) == (0, 1, 0)


def test_phrase_on_other_page_is_miss() -> None:
    reference = [reference_page("가나다 라마바사"), reference_page("아자차")]
    phrases = [{"text": "다라마", "boxes": [[1, 121.0, 199.0, 161.0, 211.0]]}]

    assert phrase_hits(phrases, reference) == (0, 1, 0)


def test_phrase_absent_or_repeated_in_reference_is_unchecked() -> None:
    reference = [reference_page("가나다 가나다")]
    phrases = [{"text": "가나", "boxes": [[0, 100.0, 200.0, 120.0, 210.0]]}, {"text": "없는말", "boxes": []}]

    assert phrase_hits(phrases, reference) == (0, 0, 2)


@pytest.mark.corpus
def test_real_document_phrases_are_checked_against_answer_pdf() -> None:
    reference = read_reference(CORPUS / f"{TEXT}.pdf")

    hit, checked, unchecked = phrase_hits(phrase_records(converted().canonical, "doc-a"), reference)

    assert checked + unchecked == PHRASES_PER_DOCUMENT
    assert checked >= PHRASES_PER_DOCUMENT // 2
    assert hit >= checked * 0.9
