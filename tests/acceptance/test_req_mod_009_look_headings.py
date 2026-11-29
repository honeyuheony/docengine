"""REQ-MOD-009: 개요 수준을 쓰지 않은 hwp5 문서는 문단 스타일 이름·글자 크기·굵기로 제목을 정하고 출처를 남긴다."""

import io
import os
import zipfile
from pathlib import Path

import pytest

from docengine import api
from docengine.engines.hwp import convert
from docengine.engines.hwpx import read_tree
from docengine.model import HeadingSource, Kind, iter_all_elements
from docengine.understand.markdown import blocks_of

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
#: 개요 문단이 없는 짧은 기사. 글상자의 기사 제목과 「소제목」 스타일 소제목 둘이 제목이다(문서를 읽고 정함).
ARTICLE = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"


def article_bytes() -> bytes:
    assert ARTICLE.is_file(), f"H1 표본 {ARTICLE}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return ARTICLE.read_bytes()


@pytest.mark.corpus
def test_article_without_outline_gets_title_and_subtitles_as_headings() -> None:
    document = convert(article_bytes(), ocr_images=False).canonical.document

    headings = [(e.id, e.heading.source, e.text) for e in iter_all_elements(document) if e.heading is not None]

    assert headings == [
        ("s0.p0.c3/p0", HeadingSource.FONT_EMPHASIS, "국민연금법 당정 합의안 시행되면"),
        ("s0.p3", HeadingSource.PARAGRAPH_STYLE, "중산층 이상 연금 줄어"),
        ("s0.p11", HeadingSource.PARAGRAPH_STYLE, "재정 고갈(Running Low) 해결 안 돼"),
    ]


@pytest.mark.corpus
def test_article_title_ranks_above_subtitles() -> None:
    document = convert(article_bytes(), ocr_images=False).canonical.document

    levels = {e.text: e.heading.level for e in iter_all_elements(document) if e.heading is not None}

    assert levels["국민연금법 당정 합의안 시행되면"] < levels["중산층 이상 연금 줄어"]
    assert levels["중산층 이상 연금 줄어"] == levels["재정 고갈(Running Low) 해결 안 돼"]


@pytest.mark.corpus
def test_article_chunks_carry_section_path_and_markdown_has_heading_lines() -> None:
    canonical = convert(article_bytes(), ocr_images=False).canonical

    chunks = api.chunk(canonical)
    heading_lines = [line for line in api.to_markdown(canonical).splitlines() if line.startswith("#")]

    # 본문 뒤에 모아 낸 각주 정의는 어느 절에도 속하지 않으므로 절 경로 없는 note 청크다.
    assert [(chunk["role"], chunk["section_path"]) for chunk in chunks] == [
        ("body", ["국민연금법 당정 합의안 시행되면"]),
        ("body", ["국민연금법 당정 합의안 시행되면", "중산층 이상 연금 줄어"]),
        ("note", []),
    ]
    assert heading_lines == [
        "# 국민연금법 당정 합의안 시행되면",
        "## 1\\. 중산층 이상 연금 줄어",
        "## 2\\. 재정 고갈(Running Low) 해결 안 돼",
    ]


@pytest.mark.corpus
def test_promoted_heading_keeps_paragraph_text_and_glyph_map() -> None:
    document = convert(article_bytes(), ocr_images=False).canonical.document

    heading = next(e for e in iter_all_elements(document) if e.id == "s0.p3")

    assert heading.kind is Kind.HEADING
    assert heading.text == "중산층 이상 연금 줄어"
    mapped = {index for entry in heading.glyph_map for index in range(entry.start, entry.end)}
    assert mapped == {index for index, char in enumerate(heading.text) if not char.isspace()}


HH = "http://www.hancom.co.kr/hwpml/2011/head"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HEADER = (
    f'<hh:head xmlns:hh="{HH}"><hh:paraPr id="0"/><hh:paraPr id="1"><hh:heading type="OUTLINE" level="0"/></hh:paraPr>'
    '<hh:charPr id="0" height="1000"/><hh:charPr id="1" height="1400"/>'
    '<hh:style id="0" type="PARA" name="바탕글"/></hh:head>'
)
BODY_TEXT = "본문 문장은 이렇게 길게 이어지고 마침표로 끝난다."


def hwpx_bytes(paragraphs: list[tuple[str, str, str]]) -> bytes:
    """(paraPrIDRef, charPrIDRef, 글) 문단으로 hwpx 패키지를 만든다."""
    body = "".join(
        f'<hp:p paraPrIDRef="{para}" styleIDRef="0"><hp:run charPrIDRef="{char}"><hp:t>{text}</hp:t></hp:run></hp:p>'
        for para, char, text in paragraphs
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/header.xml", HEADER)
        archive.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">{body}</hs:sec>')
    return buffer.getvalue()


def hwpx_headings(paragraphs: list[tuple[str, str, str]]) -> list[tuple[str, int | None]]:
    tree = read_tree(hwpx_bytes(paragraphs))
    return [(n.text or "", n.heading_level) for s in tree.body for n in s.children if n.kind is Kind.HEADING]


@pytest.mark.corpus
def test_symbol_lines_are_headings_only_when_weak_headings_are_turned_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # 3분기 해외직접투자 보도자료: 붙임 표 제목 「□ 업종별 동향」 등은 기호 줄(약한 제목)이다. 기본값(끔)은 강한 제목만 쓴다.
    data = (CORPUS / "oss/rhwp/hwp-multi-001.hwp").read_bytes()

    def symbol_headings() -> list[str]:
        document = convert(data, ocr_images=False).canonical.document
        return [
            e.text or ""
            for e in iter_all_elements(document)
            if e.heading is not None and (e.text or "").startswith("□")
        ]

    default = symbol_headings()
    monkeypatch.setattr("docengine.engines.hwp.headings.WEAK_HEADINGS", True)

    assert default == []
    assert len(symbol_headings()) > 0


def test_hwpx_without_outline_promotes_large_text() -> None:
    found = hwpx_headings([("0", "1", "추진 배경")] + [("0", "0", BODY_TEXT)] * 3)

    assert found == [("추진 배경", 1)]


def test_hwpx_with_outline_keeps_only_outline_headings() -> None:
    found = hwpx_headings([("1", "0", "개요 제목")] + [("0", "0", BODY_TEXT)] * 3 + [("0", "1", "추진 배경")])

    assert found == [("개요 제목", 1)]


def hwpx_heading_sources(paragraphs: list[tuple[str, str, str]]) -> list[tuple[str, HeadingSource]]:
    document = api.parse(hwpx_bytes(paragraphs), "a.hwpx").document
    return [(e.text or "", e.heading.source) for e in iter_all_elements(document) if e.heading is not None]


def test_hwpx_heading_chosen_by_large_text_records_font_emphasis_source() -> None:
    found = hwpx_heading_sources([("0", "1", "추진 배경")] + [("0", "0", BODY_TEXT)] * 3)

    assert found == [("추진 배경", HeadingSource.FONT_EMPHASIS)]


def test_hwpx_outline_heading_records_outline_level_source() -> None:
    found = hwpx_heading_sources([("1", "0", "개요 제목")] + [("0", "0", BODY_TEXT)] * 3)

    assert found == [("개요 제목", HeadingSource.OUTLINE_LEVEL)]


def test_hwpx_outline_paragraph_only_inside_a_table_cell_still_lets_body_text_be_promoted() -> None:
    cell = (
        '<hp:tc><hp:cellAddr colAddr="0" rowAddr="0"/><hp:subList><hp:p paraPrIDRef="1" styleIDRef="0">'
        '<hp:run charPrIDRef="0"><hp:t>서식 칸 개요</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
    )
    form = f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:tbl rowCnt="1" colCnt="1"><hp:tr>{cell}'
    form += "</hp:tr></hp:tbl></hp:run></hp:p>"
    body = (
        '<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="1"><hp:t>추진 배경</hp:t></hp:run></hp:p>'
        + f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:t>{BODY_TEXT}</hp:t></hp:run></hp:p>' * 3
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/header.xml", HEADER)
        archive.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">{body}{form}</hs:sec>')
    document = api.parse(buffer.getvalue(), "a.hwpx").document

    found = [(e.text, e.heading.source) for e in iter_all_elements(document) if e.heading is not None]

    assert found == [("추진 배경", HeadingSource.FONT_EMPHASIS), ("서식 칸 개요", HeadingSource.OUTLINE_LEVEL)]


#: 표지 글상자·차례가 있는 보고서 서식. 개요 문단은 본문 표 칸 안에 하나뿐이다(문서를 읽고 정함).
REPORT_TEMPLATE = CORPUS / "oss/hwp.js/packages__parser__src____tests____data__basicsReport.hwp"


@pytest.mark.corpus
def test_hwp5_outline_paragraph_only_inside_a_table_cell_still_lets_look_headings_be_chosen() -> None:
    assert REPORT_TEMPLATE.is_file(), f"H1 표본 {REPORT_TEMPLATE}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    document = convert(REPORT_TEMPLATE.read_bytes(), ocr_images=False).canonical.document

    sources = {e.heading.source for e in iter_all_elements(document) if e.heading is not None}

    assert sources == {HeadingSource.OUTLINE_LEVEL, HeadingSource.FONT_EMPHASIS}


def hwpx_title_box_bytes() -> bytes:
    """「1 | 추진 배경」 1×2 제목 상자 뒤에 본문 문단 셋."""
    cells = "".join(
        f'<hp:tc><hp:cellAddr colAddr="{col}" rowAddr="0"/><hp:subList><hp:p paraPrIDRef="0" styleIDRef="0">'
        f'<hp:run charPrIDRef="1"><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
        for col, text in enumerate(["1", "추진 배경"])
    )
    box = f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:tbl rowCnt="1" colCnt="2"><hp:tr>{cells}'
    box += "</hp:tr></hp:tbl></hp:run></hp:p>"
    body = f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:t>{BODY_TEXT}</hp:t></hp:run></hp:p>' * 3
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/header.xml", HEADER)
        archive.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">{box}{body}</hs:sec>')
    return buffer.getvalue()


def test_hwpx_heading_in_title_box_is_a_markdown_heading_block() -> None:
    canonical = api.parse(hwpx_title_box_bytes(), "a.hwpx")

    heading_ids = [e.id for e in iter_all_elements(canonical.document) if e.kind is Kind.HEADING]
    heading_blocks = [b for b in blocks_of(canonical) if b.heading_level is not None]

    assert heading_ids == ["s0.p0.c0/r0c1/p0"]
    assert len(heading_blocks) == 1
    assert heading_ids[0] in heading_blocks[0].element_ids


#: 제목 상자(칸 2~3개 표)가 많은 공개 표본. 정본 제목마다 md 제목 블록이 하나씩 있어야 청크 절 경로가 맞는다.
BOX_HEAVY = [
    CORPUS / "public/kr_156489570_196686770.hwp",
    CORPUS / "public/kr_156489756_197320690.hwp",
    CORPUS / "oss/rhwp/synam-001.hwp",
    CORPUS / "oss/rhwp/tac-img-02.hwp",
    CORPUS / "oss/rhwp/KTX.hwp",
]


@pytest.mark.corpus
@pytest.mark.parametrize("path", BOX_HEAVY, ids=lambda path: path.stem)
def test_every_promoted_heading_is_a_markdown_heading_block(path: Path) -> None:
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    canonical = convert(path.read_bytes(), ocr_images=False).canonical

    heading_ids = [e.id for e in iter_all_elements(canonical.document) if e.kind is Kind.HEADING]
    block_ids = [i for b in blocks_of(canonical) if b.heading_level is not None for i in b.element_ids]

    assert heading_ids
    assert [i for i in heading_ids if i not in block_ids] == []
    assert sum(b.heading_level is not None for b in blocks_of(canonical)) == len(heading_ids)


def corpus_chunk_paths(relative: str) -> list[list[str]]:
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return [chunk["section_path"] for chunk in api.chunk(convert(path.read_bytes(), ocr_images=False).canonical)]


@pytest.mark.corpus
def test_signature_line_between_press_release_and_attachment_is_not_document_title() -> None:
    # 보도자료 본문(15pt) 뒤 서명 줄 「기획재정부 대변인」, 그 뒤 붙임 「1차관 모두발언」(16pt 연설문)이 온다(문서를 읽고 정함).
    paths = corpus_chunk_paths("public/kr_156489671_196610436.hwp")

    assert all("기획재정부 대변인" not in path for path in paths)
    assert ["기획재정부 1차관 모두발언"] in paths


@pytest.mark.corpus
def test_speaker_line_of_new_year_address_is_not_document_title() -> None:
    # 신년사 첫머리의 연설자 줄 「법 무 부 장 관」은 제목이 아니고, 이 문서에는 다른 제목이 없다(문서를 읽고 정함).
    paths = corpus_chunk_paths("public/kr_156489742_196611610.hwp")

    assert paths
    assert all(path == [] for path in paths)


@pytest.mark.corpus
def test_attachment_box_title_becomes_section_of_its_contents() -> None:
    canonical = convert(BOX_HEAVY[0].read_bytes(), ocr_images=False).canonical

    paths = {tuple(c["section_path"]) for c in api.chunk(canonical) if "시도별 1‧2차접종 현황" in str(c["text"])}

    assert paths == {("60세 이상 12월 집중접종으로 74.7% 3차접종", "코로나19 예방접종 현황")}
