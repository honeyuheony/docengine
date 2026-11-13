"""회사 리뷰 D5·D6·D8: 공개 재처리 판정과 내부 판정의 방향, 청크 글자 상한, 청크 쪽 범위는 상자가 있는 요소의 쪽만으로 낸다."""

import dataclasses

import pytest
from external_inputs import corpus_root

from docengine import api
from docengine.model import RESULT_VERSION, Anchor, Canonical, Element, Kind, Method, iter_all_elements
from docengine.model.versions import Reprocess, needs_reprocess


@pytest.fixture(scope="module")
def text_canonical() -> Canonical:
    return api.parse("첫 문단\n\n둘째 문단\n".encode(), "a.txt")


def test_d5_newer_result_version_does_not_need_reprocess(text_canonical: Canonical) -> None:
    newer = dataclasses.replace(
        text_canonical,
        result_version=dataclasses.replace(RESULT_VERSION, document_model=RESULT_VERSION.document_model + 1),
    )
    internal = needs_reprocess(newer.schema_version, newer.result_version)
    assert internal.document_model is Reprocess.NONE
    assert api.needs_reprocess(newer) is False


def test_d5_newer_schema_version_does_not_need_reprocess(text_canonical: Canonical) -> None:
    assert api.needs_reprocess(dataclasses.replace(text_canonical, schema_version="99.0")) is False


def test_d5_older_result_version_needs_reprocess(text_canonical: Canonical) -> None:
    older = dataclasses.replace(text_canonical, result_version=dataclasses.replace(RESULT_VERSION, page_model=0))
    assert api.needs_reprocess(older) is True


@pytest.mark.parametrize("space_at", [119, 120, 121])
def test_d6_space_at_the_ceiling_keeps_every_chunk_within_the_ceiling(space_at: int) -> None:
    text = "가" * space_at + " " + "나" * 50
    canonical = api.parse(text.encode(), "a.txt")
    chunks = api.chunk(canonical, ceiling=120, context_header=False)
    assert max(len(str(item["text"])) for item in chunks) <= 120
    assert "".join(str(item["text"]) for item in chunks) == text


def _paragraph(element_id: str, text: str, page: int | None) -> Element:
    anchors = (Anchor(page, ((72.0, 72.0, 200.0, 90.0),)),) if page is not None else ()
    return Element(
        id=element_id, kind=Kind.PARAGRAPH, source_address=element_id, method=Method.SOURCE_STRUCTURE,
        anchors=anchors, text=text,
    )  # fmt: skip


def _with_body(canonical: Canonical, *body: Element) -> Canonical:
    return dataclasses.replace(canonical, document=dataclasses.replace(canonical.document, body=body))


def test_d8_page_range_comes_only_from_elements_with_boxes(text_canonical: Canonical) -> None:
    canonical = _with_body(text_canonical, _paragraph("p1", "첫 쪽 글", None), _paragraph("p2", "둘째 쪽 글", 2))
    (only,) = api.chunk(canonical, context_header=False)
    assert only["element_ids"] == ["p1", "p2"]
    assert (only["page_start"], only["page_end"]) == (2, 2)


def test_d8_element_without_text_or_page_keeps_the_page_range(text_canonical: Canonical) -> None:
    picture = dataclasses.replace(_paragraph("p2", "", None), kind=Kind.PICTURE, text=None)
    canonical = _with_body(text_canonical, _paragraph("p1", "첫 쪽 글", 1), picture, _paragraph("p3", "둘째 쪽 글", 2))
    (only,) = api.chunk(canonical, context_header=False)
    assert only["element_ids"] == ["p1", "p2", "p3"]
    assert (only["page_start"], only["page_end"]) == (1, 2)


@pytest.mark.corpus
@pytest.mark.parametrize(
    "relative",
    ["oss/rhwp/task2287__1342000_edu_curriculum_map.hwp", "oss/rhwp/issue1949_giant_cell_nested_tables_perf.hwp"],
)
def test_d8_real_hwp_chunk_range_is_the_pages_of_its_boxed_elements(relative: str) -> None:
    canonical = api.parse(corpus_root() / relative)
    boxed = {e.id: [a.page for a in e.anchors if a.boxes] for e in iter_all_elements(canonical.document)}
    for item in api.chunk(canonical):
        pages = [page for element_id in item["element_ids"] for page in boxed[element_id]]
        assert (item["page_start"], item["page_end"]) == ((min(pages), max(pages)) if pages else (None, None))


def test_d8_text_of_unknown_page_does_not_take_the_pages_of_its_section(text_canonical: Canonical) -> None:
    formula = dataclasses.replace(_paragraph("s0.p1.c0", "{rm x}", None), kind=Kind.FORMULA)
    section = dataclasses.replace(
        _paragraph("s0", "", None),
        kind=Kind.SECTION,
        text=None,
        anchors=tuple(Anchor(page, ((0.0, 0.0, 595.0, 842.0),)) for page in range(1, 10)),
        children=(_paragraph("s0.p0", "둘째 쪽 글", 2), formula),
    )
    (only,) = api.chunk(_with_body(text_canonical, section), context_header=False)
    assert "s0.p1.c0" in only["element_ids"]
    assert (only["page_start"], only["page_end"]) == (2, 2)
