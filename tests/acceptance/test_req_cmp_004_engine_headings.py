"""REQ-CMP-004: docparse 호환 계층의 엔진 제목 선택지(환경 변수 DOCPARSE_ENGINE_HEADINGS). 끄면 docparse 0.4.0 규칙 그대로이고,
켜면 docparse 규칙이 끝난 뒤 남은 문단 가운데 엔진이 제목으로 본 것을 엔진 단계의 제목으로 바꾼다. 규칙과 측정: docs/mission/headopt7.md
"""

import functools
import logging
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
from docparse._gap import GAP_LOGGER
from docparse._headings import MAX_TITLE_CHARS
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
#: 회사 표본 d07(제안요청서). docparse 묶음 「❍」 바로 앞의 「➊」과 docparse 1단계 「2. 제안서 효력」 뒤의 「3. …」이 엔진 3단계다.
D07 = SAMPLES / COMPANY_SAMPLES["d07"]
#: 회사 표본 d10(간장 기증자 중간진도보고서). 「제3절 의학적 고찰」 아래 엔진 3단계 「2.」「3.」「4.」 사이를 docparse 3단계 「(나)」가 닫는다.
D10 = SAMPLES / COMPANY_SAMPLES["d10"]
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


def test_roman_numeral_engine_heading_takes_the_level_of_its_open_roman_sibling_when_on() -> None:
    # 로마 숫자 장 줄은 묶음 승격의 표지가 아니지만, 켬 출력에서 엔진 제목끼리는 열린 형제의 단계를 따른다.
    canonical = hwp(
        engine_heading("p0", "Ⅰ. 지난해 성과", 1, 20.0),
        body_text("p1"),
        engine_heading("p2", "가. 자료 확대 구축", 2, 18.0),
        body_text("p3"),
        engine_heading("p4", "Ⅱ. 올해 방향", 2, 20.0),
        body_text("p5"),
    )

    assert headings(elements_of(canonical, on=True)) == [
        ("Ⅰ. 지난해 성과", 1),
        ("가. 자료 확대 구축", 2),
        ("Ⅱ. 올해 방향", 1),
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


def test_engine_heading_right_before_a_shallower_heading_takes_its_level_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "사업 개요", 20.0),
        engine_heading("p1", "추진 과제", 3, 18.0),
        paragraph("p2", "세부 과제", 16.0),
        body_text("p3"),
    )
    elements = elements_of(canonical, {"p0": "개요 1", "p2": "개요 2"}, on=True)

    assert headings(elements) == [("사업 개요", 1), ("추진 과제", 2), ("세부 과제", 2)]
    assert elements[1].section_path == ("사업 개요",)


def test_engine_heading_with_text_under_it_keeps_its_engine_level_before_a_shallower_heading_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "사업 개요", 20.0),
        engine_heading("p1", "추진 과제", 3, 18.0),
        body_text("p2"),
        paragraph("p3", "세부 과제", 16.0),
        body_text("p4"),
    )

    assert headings(elements_of(canonical, {"p0": "개요 1", "p3": "개요 2"}, on=True)) == [
        ("사업 개요", 1),
        ("추진 과제", 3),
        ("세부 과제", 2),
    ]


def test_engine_heading_numbered_like_an_open_heading_takes_its_level_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "2. 제안서 효력", 20.0),
        body_text("p1"),
        engine_heading("p2", "3. 제안서 작성지침", 3, 18.0),
        body_text("p3"),
    )
    elements = elements_of(canonical, {"p0": "개요 1"}, on=True)

    assert headings(elements) == [("2. 제안서 효력", 1), ("3. 제안서 작성지침", 1)]
    assert elements[-1].section_path == ("3. 제안서 작성지침",)


def test_engine_heading_restarting_at_number_one_keeps_its_engine_level_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "2. 제안서 효력", 20.0),
        body_text("p1"),
        engine_heading("p2", "1. 입찰참가자격", 3, 18.0),
        body_text("p3"),
    )

    assert headings(elements_of(canonical, {"p0": "개요 1"}, on=True)) == [
        ("2. 제안서 효력", 1),
        ("1. 입찰참가자격", 3),
    ]


def test_engine_heading_does_not_take_an_older_level_past_its_closed_sibling_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "11. 한국", 20.0),
        body_text("p1"),
        paragraph("p2", "제3절 의학적 고찰", 20.0),
        engine_heading("p3", "1. 생존 기증자", 3, 18.0),
        body_text("p4"),
        engine_heading("p5", "2. 이식 대상자", 3, 18.0),
        body_text("p6"),
        paragraph("p7", "(나) 응급도 판별기준", 16.0),
        body_text("p8"),
        engine_heading("p9", "4. 기증자 수술 후 사후관리 방안", 3, 18.0),
        body_text("p10"),
    )
    elements = elements_of(canonical, {"p0": "개요 1", "p2": "개요 2", "p7": "개요 3"}, on=True)

    assert headings(elements)[-1] == ("4. 기증자 수술 후 사후관리 방안", 3)
    assert elements[-1].section_path == ("11. 한국", "제3절 의학적 고찰", "4. 기증자 수술 후 사후관리 방안")


def test_number_one_restart_after_an_engine_heading_of_equal_engine_level_takes_its_level_when_on() -> None:
    canonical = hwp(
        paragraph("p0", "2. 제안서 효력", 20.0),
        body_text("p1"),
        engine_heading("p2", "10. 제안서 세부작성지침", 3, 18.0),
        body_text("p3"),
        engine_heading("p4", "1. 입찰참가자격", 3, 18.0),
        body_text("p5"),
    )
    elements = elements_of(canonical, {"p0": "개요 1"}, on=True)

    assert headings(elements) == [("2. 제안서 효력", 1), ("10. 제안서 세부작성지침", 1), ("1. 입찰참가자격", 1)]
    assert elements[-1].section_path == ("1. 입찰참가자격",)


def test_engine_heading_longer_than_forty_characters_stays_a_paragraph_when_on() -> None:
    sentence = "웹한글기안기 동작에 필요한 WAS는 별도로 제공하지 않으며 상용WAS 지원"
    canonical = hwp(engine_heading("p0", sentence, 2, 20.0), body_text("p1"))

    assert len(sentence) == MAX_TITLE_CHARS + 1
    assert headings(elements_of(canonical, on=True)) == []


def test_unpunctuated_long_line_after_a_heading_of_its_level_becomes_a_heading_when_on() -> None:
    """빼면 그 뒤 내용이 앞 형제 아래로 넘어간다. H1에서 이렇게 올린 40자 초과 줄 13개 가운데 틀린 제목은 1개다."""
    sentence = "웹한글기안기 동작에 필요한 WAS는 별도로 제공하지 않으며 상용WAS 지원"
    canonical = hwp(
        engine_heading("p0", "웹한글기안기 설치 환경", 2, 20.0),
        body_text("p1"),
        engine_heading("p2", sentence, 2, 20.0),
        body_text("p3"),
    )
    elements = elements_of(canonical, on=True)

    assert headings(elements) == [("웹한글기안기 설치 환경", 2), (sentence, 2)]
    assert elements[-1].section_path == (sentence,)


def test_long_sentence_after_a_heading_of_its_level_stays_a_paragraph_when_on() -> None:
    sentence = "웹컨트롤 서버 : 사용자 또는 연동 시스템으로부터 데이터 입력 또는 API 호출을 처리한다."
    canonical = hwp(
        engine_heading("p0", "서버 구성", 5, 20.0),
        body_text("p1"),
        engine_heading("p2", sentence, 5, 20.0),
        body_text("p3"),
    )
    elements = elements_of(canonical, on=True)

    assert len(sentence) > MAX_TITLE_CHARS
    assert headings(elements) == [("서버 구성", 5)]


def test_long_line_under_a_shallower_heading_stays_a_paragraph_when_on() -> None:
    line = "가. 전 직원이 생성형 AI 활용을 극대화할 수 있는 AI 서비스 기반 구축"
    canonical = hwp(
        paragraph("p0", "2. 추진배경 및 필요성", 20.0),
        engine_heading("p1", line, 4, 18.0),
        body_text("p2"),
    )
    elements = elements_of(canonical, {"p0": "개요 1"}, on=True)

    assert len(line) > MAX_TITLE_CHARS
    assert headings(elements) == [("2. 추진배경 및 필요성", 1)]
    assert elements[-1].section_path == ("2. 추진배경 및 필요성",)


def test_numbering_and_dates_in_a_long_title_are_not_sentence_ends_when_on() -> None:
    first = "나. 『범교과 학습의 체계화 방안 연구』 (이미숙 외, 2011)"
    second = "다. 「범교과 학습 주제 개선 연구」 공청회 결과 보고 (2026. 12. 1.)"
    canonical = hwp(
        engine_heading("p0", first, 4, 18.0),
        body_text("p1"),
        engine_heading("p2", second, 4, 18.0),
        body_text("p3"),
    )

    assert len(second) > MAX_TITLE_CHARS
    assert headings(elements_of(canonical, on=True)) == [(first, 4), (second, 4)]


def test_footnote_line_does_not_count_toward_the_forty_character_limit_when_on() -> None:
    text = "국민연금법 당정 합의안 시행되면"
    noted_title = replace(engine_heading("tb/p0", text, 1, 20.0), note_refs=(NoteRef(len(text), "n1"),))
    note = "보건복지부 자료 제공, 2023년 국민연금 재정계산 결과를 바탕으로 다시 계산함"
    canonical = hwp(text_box("tb", noted_title), body_text("p0"), notes=(footnote("n1", note),))

    assert headings(elements_of(canonical, on=True)) == [(f"{text}1)", 1)]


def test_documents_other_than_hwp_are_the_same_on_and_off() -> None:
    heading = paragraph("p0", "개요", BODY, kind=Kind.HEADING, heading=HeadingInfo(2, HeadingSource.PARAGRAPH_STYLE))
    canonical = hwp(heading, body_text("p1"), fmt=FormatCode.DOCX)

    assert elements_of(canonical, on=True) == elements_of(canonical, on=False)
    assert headings(elements_of(canonical, on=True)) == [("개요", 2)]


def gap_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == GAP_LOGGER.name and r.levelno == logging.WARNING]


def test_unknown_env_value_warns_once_and_turns_the_option_off(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    canonical = hwp(engine_heading("p0", "추진 배경", 1, 20.0), body_text("p1"), fmt=FormatCode.DOCX)
    off = document_from_canonical(b"", canonical, {}, "a.hwp", engine_headings=False)
    monkeypatch.setenv(ENGINE_HEADINGS_ENV, "yes")
    caplog.clear()

    document = document_from_canonical(b"", canonical, {}, "a.hwp")

    assert [m for m in gap_warnings(caplog) if ENGINE_HEADINGS_ENV in m and "'yes'" in m] == gap_warnings(caplog)
    assert len(gap_warnings(caplog)) == 1
    assert repr(document) == repr(off)


@pytest.mark.parametrize("env_value", [None, "0", "1"])
def test_valid_env_values_add_no_warning(
    env_value: str | None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    canonical = hwp(engine_heading("p0", "추진 배경", 1, 20.0), body_text("p1"), fmt=FormatCode.DOCX)
    if env_value is None:
        monkeypatch.delenv(ENGINE_HEADINGS_ENV, raising=False)
    else:
        monkeypatch.setenv(ENGINE_HEADINGS_ENV, env_value)
    caplog.clear()

    document_from_canonical(b"", canonical, {}, "a.hwp")

    assert gap_warnings(caplog) == []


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
def test_unknown_env_value_gives_the_same_output_as_no_env() -> None:
    assert repr(press_release("yes")) == repr(press_release(None))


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
def test_rfp_engine_headings_fit_the_docparse_headings_around_them_when_on() -> None:
    document, _ = built(D07, "1")
    by_text = {e.text.strip(): e for e in document.elements if e.kind == ElementKind.HEADING}
    service = by_text["➊ (언어모델 도입) 텍스트와 이미지 표현 가능한 AI 시스템 구축"]
    guide = by_text["3. 제안서 작성지침 및 유의사항"]

    assert (service.level, service.section_path) == (2, ("2. 구축 서비스 목표",))
    assert (guide.level, guide.section_path) == (by_text["2. 제안서 효력"].level, ())


@pytest.mark.corpus
def test_rfp_engine_headings_of_the_next_chapter_take_the_level_of_its_numbered_siblings_when_on() -> None:
    document, _ = built(D07, "1")
    by_text = {e.text.strip(): e for e in document.elements if e.kind == ElementKind.HEADING}
    chapter = [
        "1. 입찰참가자격",
        "2. 입찰 및 낙찰 방식",
        "3. 기술제안서 평가방법",
        "4. 기술제안서 세부평가기준",
        "5. 기타사항",
        "6. 입찰서류 및 제안서 제출안내",
    ]
    level = by_text["2. 제안서 효력"].level

    assert [(by_text[text].level, by_text[text].section_path) for text in chapter] == [(level, ())] * len(chapter)


@pytest.mark.corpus
def test_report_engine_heading_after_a_closed_numbered_sibling_stays_under_its_section_when_on() -> None:
    document, _ = built(D10, "1")
    by_text = {e.text.strip(): e for e in document.elements if e.kind == ElementKind.HEADING}
    aftercare = by_text["4. 기증자 수술 후 사후관리 방안"]

    assert aftercare.level == by_text["2. 이식 대상자"].level == 3
    assert aftercare.section_path == ("11. 한국193)", "제3절 의학적 고찰209)")


@pytest.mark.corpus
def test_rfp_long_service_title_after_its_sibling_is_a_heading_and_a_long_goal_line_is_not_when_on() -> None:
    document, _ = built(D07, "1")
    by_text = {e.text.strip(): e for e in document.elements}
    infra = by_text["➋ (AI용 IT인프라 도입) 외부 접속이 차단된 폐쇄망에서 IT 인프라 환경 마련"]
    goal = by_text["가. 전 직원이 생성형 AI 활용을 극대화할 수 있는 AI 서비스 기반 구축"]

    assert (infra.kind, infra.level, infra.section_path) == (ElementKind.HEADING, 2, ("2. 구축 서비스 목표",))
    assert (goal.kind, goal.section_path) == (ElementKind.PARAGRAPH, ("2. 추진배경 및 필요성",))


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
