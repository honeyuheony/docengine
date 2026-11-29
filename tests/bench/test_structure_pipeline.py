import json
import sys
import zipfile
from pathlib import Path

import pytest

from docengine.bench.corpus import CorpusDocument
from docengine.bench.structure import Block
from docengine.bench.structure_pipeline import _causes as causes_of
from docengine.bench.structure_pipeline import score_blocks, score_document, summarize, summarize_groups
from docengine.bench.structure_runner import body_blocks
from docengine.model import Border, Borders, CellInfo, Element, HeadingInfo, HeadingSource, Kind, Method, TableInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from parse_gold.blocks import SCHEMA
from parse_gold.docx import read_docx

LINE = Border("single", 0.5, "000000")
BORDERS = Borders(LINE, LINE, LINE, LINE)


def element(kind: Kind, text: str | None = None, *children: Element, **extra: object) -> Element:
    return Element(
        id=f"e{id(text)}",
        kind=kind,
        source_address="",
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        text=text,
        children=children,
        **extra,  # type: ignore[arg-type]
    )


def cell(row: int, col: int, *children: Element, rows: int = 1, cols: int = 1) -> Element:
    info = CellInfo(row, col, rows, cols, False, BORDERS)
    return element(Kind.TABLE_CELL, None, *children, cell=info)


def test_body_blocks_reads_headings_text_and_tables_and_skips_comments_and_pictures() -> None:
    inner = element(Kind.TABLE, None, cell(0, 0, element(Kind.PARAGRAPH, "안")), table=TableInfo(1, 1))
    table = element(
        Kind.TABLE,
        None,
        cell(0, 0, element(Kind.PARAGRAPH, "가"), cols=2),
        cell(1, 0, element(Kind.HEADING, "칸 제목", heading=HeadingInfo(3, HeadingSource.PARAGRAPH_STYLE)), inner),
        table=TableInfo(2, 2),
    )
    body = (
        element(Kind.HEADING, "제목", heading=HeadingInfo(2, HeadingSource.OUTLINE_LEVEL)),
        element(
            Kind.PARAGRAPH,
            "본문",
            element(Kind.COMMENT, None, element(Kind.PARAGRAPH, "메모 글")),
            element(Kind.PICTURE, None, element(Kind.PARAGRAPH, "그림 속 글")),
        ),
        element(Kind.LIST, None, element(Kind.LIST_ITEM, "항목")),
        table,
    )

    assert body_blocks(body, image_format=False) == [
        {"kind": "heading", "level": 2, "text": "제목", "source": "outline_level"},
        {"kind": "paragraph", "text": "본문"},
        {"kind": "paragraph", "text": "항목"},
        {"kind": "table", "rows": 2, "cols": 2, "cells": [[0, 0, 1, 2, "가"], [1, 0, 1, 1, "칸 제목"]]},
        {"kind": "table", "rows": 1, "cols": 1, "cells": [[0, 0, 1, 1, "안"]]},
    ]


def test_body_blocks_keeps_picture_text_of_image_documents() -> None:
    body = (element(Kind.PICTURE, None, element(Kind.PARAGRAPH, "쪽 글")),)

    assert body_blocks(body, image_format=True) == [{"kind": "paragraph", "text": "쪽 글"}]


def test_causes_tell_headings_emitted_as_paragraphs_from_missing_ones() -> None:
    gold = [Block("heading", "A", 1), Block("heading", "C", 1), Block("paragraph", "B")]
    found = [Block("paragraph", "A"), Block("heading", "B", 1), Block("heading", "D", 1)]

    causes = causes_of(gold, found, score_blocks(gold, found))

    assert causes["heading_as_paragraph"] == 1
    assert causes["heading_missing"] == 1
    assert causes["paragraph_as_heading"] == 1
    assert causes["heading_extra"] == 1


def row(fmt: str, status: str, text_hit: int, gold: int, found: int, letters: tuple[int, int]) -> dict[str, object]:
    return {
        "format": fmt,
        "status": status,
        "heading": {"gold": gold, "found": found, "text_hit": text_hit, "level_hit": text_hit},
        "table": {"gold": 1, "found": 1, "slots": 1, "content_sum": 0.5, "structure_sum": 1.0},
        "letters": {"hit": letters[0], "total": letters[1]},
        "order": {"eligible": 2, "located": 2, "in_order": 1},
        "causes": {"letters_lost": letters[1] - letters[0]},
    }


def test_summarize_counts_engine_errors_as_zero_and_leaves_out_unchecked_documents() -> None:
    rows = [
        row("docx", "scored", 2, 2, 2, (9, 10)),
        row("docx", "error", 0, 2, 0, (0, 10)),
        {"format": "docx", "status": "unchecked", "reason": "정답 없음"},
    ]

    values = summarize(rows)["docx"]

    assert (values["documents"], values["scored"], values["error"], values["unchecked"]) == (3, 1, 1, 1)
    # 제목: 맞음 2, 정답 4, 예측 2 → 2·2/6. 글자: 9/20. 표: 내용 1.0/2칸. 읽는 차례: 2/4.
    assert values["PQ-01"]["value"] == pytest.approx(4 / 6, abs=1e-6)
    assert values["PQ-04"]["value"] == pytest.approx(0.45)
    assert values["PQ-03"]["value"] == pytest.approx(0.5)
    assert values["PQ-03s"]["value"] == pytest.approx(1.0)
    assert values["PQ-05"]["value"] == pytest.approx(0.5)
    assert values["causes"] == {"letters_lost": 11}


def test_summarize_groups_splits_english_and_korean_image_pages() -> None:
    rows = [
        row("image", "scored", 1, 1, 1, (9, 10)) | {"doc_id": "parse-gold:image/odl-1.png"},
        row("image", "scored", 0, 2, 0, (5, 10)) | {"doc_id": "parse-gold:image/ko-public__a-p1.png"},
        row("docx", "scored", 1, 1, 1, (1, 1)) | {"doc_id": "parse-gold:docx/a.docx"},
    ]

    groups = summarize_groups(rows)

    assert sorted(groups) == ["image:ko", "image:odl"]
    assert groups["image:odl"]["PQ-04"]["value"] == pytest.approx(0.9)
    assert groups["image:ko"]["PQ-04"]["value"] == pytest.approx(0.5)
    assert groups["image:ko"]["PQ-01"]["value"] == pytest.approx(0.0)


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'


def tiny_docx(path: Path) -> Path:
    styles = (
        f'<w:styles {W}><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style></w:styles>'
    )
    body = (
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Overview of the plan</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>The first paragraph explains the scope.</w:t></w:r></w:p>"
        "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>"
        "<w:tr><w:tc><w:p><w:r><w:t>Name</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Value</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>alpha</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>42</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl><w:p><w:r><w:t>The closing paragraph follows the table.</w:t></w:r></w:p>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            f'<Relationships {PKG}><Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        archive.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships {PKG}><Relationship Id="rId1" Type="{REL}/styles" Target="styles.xml"/></Relationships>',
        )
        archive.writestr("word/document.xml", f"<w:document {W}><w:body>{body}<w:sectPr/></w:body></w:document>")
        archive.writestr("word/styles.xml", styles)
    return path


def corpus_document(tmp_path: Path, sha: str | None = None) -> CorpusDocument:
    import hashlib

    document = tiny_docx(tmp_path / "tiny.docx")
    digest = hashlib.sha256(document.read_bytes()).hexdigest()
    truth = tmp_path / "tiny.json"
    gold = read_docx(document).as_json({"doc_id": "t:tiny", "location": "tiny.docx", "sha256": digest})
    truth.write_text(json.dumps(gold, ensure_ascii=False), encoding="utf-8")
    return CorpusDocument("t:tiny", document, truth, sha or digest, None, "docx")


def test_score_document_scores_a_docx_against_its_independent_gold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 조판 백엔드 없이 문서 트리만 만든다(흐름 보기로 내려가도 제목·표·문단은 같다).
    monkeypatch.setenv("DOCENGINE_SOFFICE_COMMAND", str(tmp_path / "no-soffice"))
    document = corpus_document(tmp_path)

    summary = score_document(document, tmp_path / "out")

    assert json.loads(document.reference.read_text(encoding="utf-8"))["schema"] == SCHEMA
    assert summary["status"] == "scored"
    assert summary["heading"] == {"gold": 1, "found": 1, "text_hit": 1, "level_hit": 1}
    assert summary["table"]["slots"] == 1 and summary["table"]["content_sum"] == pytest.approx(1.0)
    assert summary["letters"]["hit"] == summary["letters"]["total"] > 0
    assert summary["order"]["in_order"] == summary["order"]["located"] == 4
    assert summary["causes"] == {}
    assert (tmp_path / "out" / "documents" / f"{summary['key']}.json").is_file()


def test_score_document_leaves_a_document_unchecked_when_the_gold_was_made_from_another_file(
    tmp_path: Path,
) -> None:
    document = corpus_document(tmp_path, sha="0" * 64)

    summary = score_document(document, tmp_path / "out")

    assert summary["status"] == "unchecked"
    assert "SHA-256" in summary["reason"]
