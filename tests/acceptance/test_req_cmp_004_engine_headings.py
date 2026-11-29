"""REQ-CMP-004: docparse 호환 계층의 엔진 제목 선택지(환경 변수 DOCPARSE_ENGINE_HEADINGS). 끄면 docparse 0.4.0 규칙 그대로이고,
켜면 docparse 규칙이 끝난 뒤 남은 문단 가운데 엔진이 제목으로 본 것을 엔진 단계의 제목으로 바꾼다. 규칙과 측정: docs/mission/headopt7.md
"""

import functools
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from external_inputs import corpus_root
from test_req_cmp_004_okf_headings import (
    BODY,
    body_text,
    engine_heading,
    footnote,
    hwp,
    paragraph,
    text_box,
)
from test_req_cmp_004_table_grid import COMPANY_SAMPLES, SAMPLES
from test_req_cmp_004_text_once import okf_characters

import docparse
from docengine import api
from docengine.model import Canonical, Element, FormatCode, HeadingInfo, HeadingSource, Kind, Method, NoteRef
from docparse._okf import HwpSource, okf_elements
from docparse.assemble import ENGINE_HEADINGS_ENV, document_from_canonical
from docparse.document import Element as OkfElement
from docparse.document import ElementKind, OkfDocument

CORPUS = corpus_root()
#: 문화재청 보도자료. 스타일은 바탕글·기본GEN뿐이고, 1쪽 큰 상자(선 없는 1칸 표) 안 줄만 엔진 제목(글씨 크기, 1단계)이다.
PRESS_RELEASE = CORPUS / "public/kr_156369128_189359172.hwp"
PRESS_TITLE = "문화재보호법 시행령 일부개정 공포‧시행"
#: 회사 표본 d01. 글상자 안 기사 제목 줄은 엔진 제목이고 스타일은 제목이 아니다.
D01 = SAMPLES / COMPANY_SAMPLES["d01"]
CONTRACT_SAMPLES = [SAMPLES / name for name in COMPANY_SAMPLES.values()] + [CORPUS / "public/law_17649223.hwp"]


def elements_of(canonical: Canonical, styles: dict[str, str] | None = None, *, on: bool) -> list[OkfElement]:
    return okf_elements(canonical, HwpSource(styles=styles or {}), engine_headings=on)


def headings(elements: list[OkfElement]) -> list[tuple[str, int | None]]:
    return [(e.text, e.level) for e in elements if e.kind == ElementKind.HEADING]


def test_engine_heading_without_a_heading_style_stays_a_paragraph_when_off() -> None:
    canonical = hwp(engine_heading("p0", "추진 배경", 2, 20.0), body_text("p1"))

    assert headings(elements_of(canonical, on=False)) == []


def test_engine_heading_without_a_heading_style_becomes_a_heading_of_its_engine_level_when_on() -> None:
    canonical = hwp(engine_heading("p0", "추진 배경", 2, 20.0), body_text("p1"))
    elements = elements_of(canonical, on=True)

    assert headings(elements) == [("추진 배경", 2)]
    assert [e.section_path for e in elements] == [(), ("추진 배경",)]


def test_style_heading_keeps_its_style_level_when_on() -> None:
    canonical = hwp(engine_heading("p0", "추진 배경", 3, 20.0), body_text("p1"))

    assert headings(elements_of(canonical, {"p0": "개요 1"}, on=True)) == [("추진 배경", 1)]


def test_list_group_raised_by_docparse_keeps_its_group_level_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "사업 개요", 20.0),
        engine_heading("p1", "가. 세부 내용", 5, 16.0),
        body_text("p2"),
        engine_heading("p3", "나. 추가 내용", 5, 16.0),
        body_text("p4"),
    )
    styles = {"p0": "개요 1"}

    assert headings(elements_of(canonical, styles, on=False)) == [
        ("사업 개요", 1),
        ("가. 세부 내용", 2),
        ("나. 추가 내용", 2),
    ]
    assert headings(elements_of(canonical, styles, on=True)) == [
        ("사업 개요", 1),
        ("가. 세부 내용", 2),
        ("나. 추가 내용", 2),
    ]


def test_engine_heading_in_a_table_cell_stays_cell_text_when_on() -> None:
    title = engine_heading("t/c0/p0", "추진 배경", 1, 20.0)
    cell = Element("t/c0", Kind.TABLE_CELL, "t/c0", Method.SOURCE_STRUCTURE, (), children=(title,))
    canonical = hwp(Element("t", Kind.TABLE, "t", Method.SOURCE_STRUCTURE, (), children=(cell,)), body_text("p0"))
    elements = elements_of(canonical, on=True)

    assert headings(elements) == []
    assert [e.kind for e in elements] == [ElementKind.TABLE, ElementKind.PARAGRAPH]


def test_footnote_of_an_engine_heading_follows_the_heading_when_on() -> None:
    text = "국민연금법 당정 합의안 시행되면"
    title = engine_heading("tb/p0", text, 1, 20.0)
    noted_title = replace(title, note_refs=(NoteRef(len(text), "n1"),))
    canonical = hwp(text_box("tb", noted_title), body_text("p0"), notes=(footnote("n1", "보건복지부 자료 제공"),))
    elements = elements_of(canonical, on=True)

    assert [(e.kind, e.text) for e in elements[:2]] == [
        (ElementKind.HEADING, f"{text}1)"),
        (ElementKind.PARAGRAPH, "(주: 1) 보건복지부 자료 제공)"),
    ]
    assert elements[1].section_path == (f"{text}1)",)


def test_documents_other_than_hwp_are_the_same_on_and_off() -> None:
    heading = paragraph("p0", "개요", BODY, kind=Kind.HEADING, heading=HeadingInfo(2, HeadingSource.PARAGRAPH_STYLE))
    canonical = hwp(heading, body_text("p1"), fmt=FormatCode.DOCX)

    assert elements_of(canonical, on=True) == elements_of(canonical, on=False)
    assert headings(elements_of(canonical, on=True)) == [("개요", 2)]


def test_unknown_env_value_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENGINE_HEADINGS_ENV, "yes")
    canonical = hwp(engine_heading("p0", "추진 배경", 1, 20.0), body_text("p1"))

    with pytest.raises(ValueError, match=ENGINE_HEADINGS_ENV):
        document_from_canonical(b"", canonical, {}, "a.hwp")


@functools.cache
def built(path: Path, env_value: str | None) -> tuple[OkfDocument, docparse.TableGrid]:
    with pytest.MonkeyPatch.context() as patch:
        if env_value is None:
            patch.delenv(ENGINE_HEADINGS_ENV, raising=False)
        else:
            patch.setenv(ENGINE_HEADINGS_ENV, env_value)
        return docparse.build_document(path), docparse.read_table_grid(path)


def press_release(env_value: str | None) -> tuple[OkfDocument, docparse.TableGrid]:
    return built(PRESS_RELEASE, env_value)


@pytest.mark.corpus
def test_press_release_without_heading_styles_has_no_headings_or_section_paths_when_off() -> None:
    document, _ = press_release(None)
    chunks = docparse.chunk_document(document)

    assert headings(document.elements) == []
    assert [c.section_path for c in chunks] == [(), ()]


@pytest.mark.corpus
def test_zero_env_value_gives_the_same_output_as_no_env() -> None:
    assert repr(press_release("0")) == repr(press_release(None))


@pytest.mark.corpus
def test_press_release_box_title_becomes_the_heading_of_the_text_after_it_when_on() -> None:
    document, _ = press_release("1")
    at = [e.text for e in document.elements].index(PRESS_TITLE)
    chunks = docparse.chunk_document(document)

    assert headings(document.elements) == [(PRESS_TITLE, 1)]
    assert document.elements[at].source_paragraph is None
    assert all(e.section_path == (PRESS_TITLE,) for e in document.elements[at + 1 :])
    assert [c.section_path for c in chunks][-2:] == [(PRESS_TITLE,), (PRESS_TITLE,)]


@pytest.mark.corpus
def test_read_table_grid_raises_the_engine_heading_in_a_text_box_when_on() -> None:
    off, on = (headings(list(built(D01, value)[1].elements)) for value in (None, "1"))

    assert on == [("국민연금법 당정 합의안 시행되면", 1), *off]


@pytest.mark.corpus
def test_read_table_grid_keeps_the_box_title_as_cell_text_when_on() -> None:
    assert repr(press_release("1")[1]) == repr(press_release(None)[1])


@pytest.mark.corpus
@pytest.mark.parametrize("path", CONTRACT_SAMPLES, ids=lambda path: Path(path).stem[:20])
def test_contract_samples_keep_docparse_headings_and_every_character_when_on(path: Path) -> None:
    data = path.read_bytes()
    images: dict[str, tuple[bytes, str]] = {}
    canonical = api.parse(data, path.name, images=images)
    off = document_from_canonical(data, canonical, images, str(path), engine_headings=False)
    on = document_from_canonical(data, canonical, images, str(path), engine_headings=True)
    on_headings = {(e.source_paragraph, e.text, e.level) for e in on.elements if e.kind == ElementKind.HEADING}

    assert {(e.source_paragraph, e.text, e.level) for e in off.elements if e.kind == ElementKind.HEADING} <= on_headings
    assert okf_characters(on) == okf_characters(off)
    assert Counter(e.kind for e in on.elements if e.kind != ElementKind.HEADING) <= Counter(
        e.kind for e in off.elements if e.kind != ElementKind.HEADING
    )
