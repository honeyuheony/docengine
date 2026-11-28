import ast
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOLS = REPO_ROOT / "tools"
sys.path.insert(0, str(TOOLS))

from parse_gold.benchmark_md import read_benchmark_md
from parse_gold.docx import read_docx
from parse_gold.hwpx import read_hwpx
from parse_gold.pptx import read_pptx
from parse_gold.xlsx import read_xlsx

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
WPS = 'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
HWPX = (
    'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"'
)


def rels(*items: tuple[str, str, str]) -> str:
    body = "".join(f'<Relationship Id="{i}" Type="{REL}/{kind}" Target="{target}"/>' for i, kind, target in items)
    return f"<Relationships {PKG}>{body}</Relationships>"


def write_zip(path: Path, parts: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return path


def run(text: str) -> str:
    return f"<w:r><w:t xml:space='preserve'>{text}</w:t></w:r>"


def para(content: str, style: str | None = None, outline: int | None = None) -> str:
    props = ""
    if style is not None:
        props += f'<w:pStyle w:val="{style}"/>'
    if outline is not None:
        props += f'<w:outlineLvl w:val="{outline}"/>'
    return f"<w:p><w:pPr>{props}</w:pPr>{content}</w:p>"


def cell(content: str, props: str = "") -> str:
    return f"<w:tc><w:tcPr>{props}</w:tcPr>{content}</w:tc>"


DOCX_STYLES = f"""<w:styles {W}>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="MyHead"><w:name w:val="My Head"/><w:basedOn w:val="Heading1"/></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="Heading 3"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>
<w:style w:type="paragraph" w:styleId="BodyOutline"><w:name w:val="Body"/><w:pPr><w:outlineLvl w:val="9"/></w:pPr></w:style>
</w:styles>"""


def docx_document(body: str) -> str:
    return f"<w:document {W} {MC} {WPS}><w:body>{body}<w:sectPr/></w:body></w:document>"


def make_docx(path: Path, body: str) -> Path:
    return write_zip(
        path,
        {
            "_rels/.rels": rels(("rId1", "officeDocument", "word/document.xml")),
            "word/_rels/document.xml.rels": rels(("rId1", "styles", "styles.xml")),
            "word/document.xml": docx_document(body),
            "word/styles.xml": DOCX_STYLES,
        },
    )


def test_docx_headings_come_from_outline_levels_and_heading_style_names(tmp_path: Path) -> None:
    body = "".join(
        [
            para(run("문서 제목"), "Title"),
            para(run("하나"), "Heading1"),
            para(run("상속"), "MyHead"),
            para(run("이름만"), "Heading3"),
            para(run("직접 2단계"), outline=1),
            para(run("본문 수준"), "BodyOutline"),
            para(run("그냥 문단")),
        ]
    )

    gold = read_docx(make_docx(tmp_path / "a.docx", body))

    assert gold.blocks == [
        {"kind": "heading", "level": 1, "text": "문서 제목"},
        {"kind": "heading", "level": 1, "text": "하나"},
        {"kind": "heading", "level": 1, "text": "상속"},
        {"kind": "heading", "level": 3, "text": "이름만"},
        {"kind": "heading", "level": 2, "text": "직접 2단계"},
        {"kind": "paragraph", "text": "본문 수준"},
        {"kind": "paragraph", "text": "그냥 문단"},
    ]


def test_docx_paragraph_text_keeps_field_results_and_drops_codes_and_deletions(tmp_path: Path) -> None:
    field = (
        "<w:r><w:fldChar w:fldCharType='begin'/></w:r><w:r><w:instrText>PAGE</w:instrText></w:r>"
        "<w:r><w:fldChar w:fldCharType='separate'/></w:r>" + run("7") + "<w:r><w:fldChar w:fldCharType='end'/></w:r>"
    )
    deleted = "<w:del><w:r><w:delText>지운 글</w:delText></w:r></w:del>"
    hidden = "<w:r><w:rPr><w:vanish/></w:rPr><w:t>숨김</w:t></w:r>"
    body = para(run("쪽 ") + field + deleted + hidden + run(" 끝"))

    gold = read_docx(make_docx(tmp_path / "b.docx", body))

    assert gold.blocks == [{"kind": "paragraph", "text": "쪽 7 끝"}]


def test_docx_text_box_text_follows_its_paragraph_once(tmp_path: Path) -> None:
    box = (
        "<w:r><mc:AlternateContent><mc:Choice Requires='wps'><w:drawing><wps:txbx><w:txbxContent>"
        + para(run("글상자"))
        + "</w:txbxContent></wps:txbx></w:drawing></mc:Choice><mc:Fallback><w:pict><w:txbxContent>"
        + para(run("글상자"))
        + "</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent></w:r>"
    )
    body = para(run("앞") + box) + para(run("뒤"))

    gold = read_docx(make_docx(tmp_path / "c.docx", body))

    assert [block["text"] for block in gold.blocks] == ["앞", "글상자", "뒤"]


def test_docx_table_reads_grid_span_vertical_merge_and_nested_tables(tmp_path: Path) -> None:
    inner = f"<w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr>{cell(para(run('안')))}</w:tr></w:tbl>"
    table = (
        "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/><w:gridCol/></w:tblGrid>"
        f"<w:tr>{cell(para(run('가')), '<w:gridSpan w:val="2"/>')}{cell(para(run('나')), '<w:vMerge w:val="restart"/>')}</w:tr>"
        f"<w:tr>{cell(para(run('다')))}{cell(para(run('라')) + inner)}{cell(para(''), '<w:vMerge/>')}</w:tr>"
        "</w:tbl>"
    )

    gold = read_docx(make_docx(tmp_path / "d.docx", table))

    assert gold.blocks == [
        {
            "kind": "table",
            "rows": 2,
            "cols": 3,
            "cells": [[0, 0, 1, 2, "가"], [0, 2, 2, 1, "나"], [1, 0, 1, 1, "다"], [1, 1, 1, 1, "라"]],
        },
        {"kind": "table", "rows": 1, "cols": 1, "cells": [[0, 0, 1, 1, "안"]]},
    ]


def pptx_slide(shapes: str) -> str:
    return f"<p:sld {P} {A} {R}><p:cSld><p:spTree>{shapes}</p:spTree></p:cSld></p:sld>"


def shape(
    paragraphs: list[str], placeholder: str | None = None, at: tuple[int, int] | None = None, idx: str | None = None
) -> str:
    ph = ""
    if placeholder or idx:
        ph = "<p:ph" + (f' type="{placeholder}"' if placeholder else "") + (f' idx="{idx}"' if idx else "") + "/>"
    position = f'<p:spPr><a:xfrm><a:off x="{at[0]}" y="{at[1]}"/></a:xfrm></p:spPr>' if at else "<p:spPr/>"
    body = "".join(f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>" for text in paragraphs)
    return (
        f"<p:sp><p:nvSpPr><p:cNvPr id='1' name='s'/><p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>{position}"
        f"<p:txBody>{body}</p:txBody></p:sp>"
    )


def pptx_cell(text: str, attrs: str = "") -> str:
    return f"<a:tc {attrs}><a:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></a:txBody></a:tc>"


def test_pptx_follows_slide_list_order_puts_titles_first_and_reads_text_and_tables(tmp_path: Path) -> None:
    table = (
        "<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tblGrid><a:gridCol/><a:gridCol/></a:tblGrid>"
        f"<a:tr>{pptx_cell('머리', 'gridSpan="2"')}{pptx_cell('', 'hMerge="1"')}</a:tr>"
        f"<a:tr>{pptx_cell('왼', 'rowSpan="2"')}{pptx_cell('오1')}</a:tr>"
        f"<a:tr>{pptx_cell('', 'vMerge="1"')}{pptx_cell('오2')}</a:tr>"
        "</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )
    path = write_zip(
        tmp_path / "a.pptx",
        {
            "_rels/.rels": rels(("rId1", "officeDocument", "ppt/presentation.xml")),
            "ppt/_rels/presentation.xml.rels": rels(
                ("rId7", "slide", "slides/slide1.xml"), ("rId8", "slide", "slides/slide2.xml")
            ),
            "ppt/presentation.xml": f'<p:presentation {P} {R}><p:sldIdLst><p:sldId id="257" r:id="rId8"/><p:sldId id="256" r:id="rId7"/></p:sldIdLst></p:presentation>',
            "ppt/slides/slide1.xml": pptx_slide(table + shape(["둘째 제목"], "title")),
            "ppt/slides/slide2.xml": pptx_slide(
                shape(["첫 제목", "두 줄"], "ctrTitle") + shape(["본문 하나", "", "본문 둘"]) + shape(["7"], "sldNum")
            ),
        },
    )

    gold = read_pptx(path)

    assert gold.blocks == [
        {"kind": "heading", "level": 1, "text": "첫 제목\n두 줄"},
        {"kind": "paragraph", "text": "본문 하나"},
        {"kind": "paragraph", "text": "본문 둘"},
        {"kind": "heading", "level": 1, "text": "둘째 제목"},
        {
            "kind": "table",
            "rows": 3,
            "cols": 2,
            "cells": [[0, 0, 1, 2, "머리"], [1, 0, 2, 1, "왼"], [1, 1, 1, 1, "오1"], [2, 1, 1, 1, "오2"]],
        },
    ]


def test_pptx_orders_shapes_on_a_slide_by_position_with_placeholder_positions_from_the_layout(tmp_path: Path) -> None:
    group = (
        '<p:grpSp><p:nvGrpSpPr/><p:grpSpPr><a:xfrm><a:off x="0" y="50"/></a:xfrm></p:grpSpPr>'
        + shape(["묶음 둘"], at=(0, 900))
        + shape(["묶음 하나"], at=(0, 10))
        + "</p:grpSp>"
    )
    slide = pptx_slide(
        shape(["맨 아래"], at=(0, 500))
        + shape(["위치 없음"])
        + shape(["오른쪽 위"], at=(900, 100))
        + shape(["왼쪽 위"], at=(10, 100))
        + shape(["레이아웃 자리"], idx="1")
        + group
    )
    layout = (
        f"<p:sldLayout {P} {A}><p:cSld><p:spTree>"
        + shape([], "body", at=(0, 300), idx="1")
        + "</p:spTree></p:cSld></p:sldLayout>"
    )
    path = write_zip(
        tmp_path / "b.pptx",
        {
            "_rels/.rels": rels(("rId1", "officeDocument", "ppt/presentation.xml")),
            "ppt/_rels/presentation.xml.rels": rels(("rId2", "slide", "slides/slide1.xml")),
            "ppt/presentation.xml": f'<p:presentation {P} {R}><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst></p:presentation>',
            "ppt/slides/slide1.xml": slide,
            "ppt/slides/_rels/slide1.xml.rels": rels(("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")),
            "ppt/slideLayouts/slideLayout1.xml": layout,
        },
    )

    gold = read_pptx(path)

    # 묶음은 묶음 위치(y 50)로 한 덩어리로 놓고 안쪽은 spTree 차례를 지킨다. 위치를 모르는 도형은 맨 뒤다.
    assert [block["text"] for block in gold.blocks] == [
        "묶음 둘",
        "묶음 하나",
        "왼쪽 위",
        "오른쪽 위",
        "레이아웃 자리",
        "맨 아래",
        "위치 없음",
    ]
    assert gold.notes["위치를 모르는 도형을 슬라이드 끝에 둠"] == 1


def test_xlsx_sheet_table_spans_values_and_merges_with_stored_values(tmp_path: Path) -> None:
    sheet1 = (
        f"<worksheet {S}><sheetData>"
        '<row r="2"><c r="B2" t="s"><v>0</v></c><c r="C2" t="s"><v>1</v></c></row>'
        '<row r="3"><c r="B3"><v>0.125</v></c><c r="C3" t="b"><v>1</v></c><c r="D3" t="inlineStr"><is><t>인라인</t></is></c></row>'
        '<row r="4"><c r="B4" t="s"><v>2</v></c><c r="C4" t="s"><v>0</v></c></row>'
        '</sheetData><mergeCells count="1"><mergeCell ref="B4:C5"/></mergeCells></worksheet>'
    )
    path = write_zip(
        tmp_path / "a.xlsx",
        {
            "_rels/.rels": rels(("rId1", "officeDocument", "xl/workbook.xml")),
            "xl/_rels/workbook.xml.rels": rels(
                ("rId1", "worksheet", "worksheets/sheet1.xml"),
                ("rId2", "worksheet", "worksheets/sheet2.xml"),
                ("rId3", "sharedStrings", "sharedStrings.xml"),
                ("rId4", "worksheet", "worksheets/sheet3.xml"),
            ),
            "xl/workbook.xml": f'<workbook {S} {R}><sheets><sheet name="빈" sheetId="2" r:id="rId2"/><sheet name="값" sheetId="1" r:id="rId1"/><sheet name="내부" sheetId="3" state="veryHidden" r:id="rId4"/></sheets></workbook>',
            "xl/sharedStrings.xml": f"<sst {S}><si><t>이름</t></si><si><r><t>값</t></r><r><t>들</t></r></si><si><t>병합</t></si></sst>",
            "xl/worksheets/sheet1.xml": sheet1,
            "xl/worksheets/sheet2.xml": f"<worksheet {S}><sheetData/></worksheet>",
            "xl/worksheets/sheet3.xml": f'<worksheet {S}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row></sheetData></worksheet>',
        },
    )

    gold = read_xlsx(path)

    assert gold.blocks == [
        {
            "kind": "table",
            "rows": 4,
            "cols": 3,
            "cells": [
                [0, 0, 1, 1, "이름"],
                [0, 1, 1, 1, "값들"],
                [1, 0, 1, 1, "0.125"],
                [1, 1, 1, 1, "TRUE"],
                [1, 2, 1, 1, "인라인"],
                [2, 0, 2, 2, "병합"],
            ],
        }
    ]
    assert gold.notes == {"값이 없는 시트": 1, "병합 범위 안쪽 셀의 값을 뺌": 1, "veryHidden 시트를 뺌": 1}


HWPX_HEADER = f"""<hh:head {HWPX}><hh:refList><hh:paraProperties>
<hh:paraPr id="0"><hh:heading type="NONE" idRef="0" level="0"/></hh:paraPr>
<hh:paraPr id="1"><hh:heading type="OUTLINE" idRef="0" level="0"/></hh:paraPr>
<hh:paraPr id="2"><hh:heading type="OUTLINE" idRef="0" level="2"/></hh:paraPr>
<hh:paraPr id="3"><hh:heading type="NUMBER" idRef="1" level="0"/></hh:paraPr>
</hh:paraProperties></hh:refList></hh:head>"""


def hp(text: str, para_pr: int = 0, extra: str = "") -> str:
    return f'<hp:p paraPrIDRef="{para_pr}"><hp:run><hp:t>{text}</hp:t>{extra}</hp:run></hp:p>'


def hcell(row: int, col: int, text: str, rows: int = 1, cols: int = 1) -> str:
    return (
        f"<hp:tc><hp:subList>{hp(text)}</hp:subList><hp:cellAddr colAddr='{col}' rowAddr='{row}'/>"
        f"<hp:cellSpan colSpan='{cols}' rowSpan='{rows}'/></hp:tc>"
    )


def test_hwpx_reads_outline_headings_tables_text_boxes_and_drops_footnotes(tmp_path: Path) -> None:
    table = (
        "<hp:tbl rowCnt='2' colCnt='2'>"
        f"<hp:tr>{hcell(0, 0, '머리', cols=2)}</hp:tr><hp:tr>{hcell(1, 0, '가')}{hcell(1, 1, '나')}</hp:tr>"
        f"<hp:caption><hp:subList>{hp('표 1. 캡션')}</hp:subList></hp:caption></hp:tbl>"
    )
    box = f"<hp:rect><hp:drawText><hp:subList>{hp('글상자 글')}</hp:subList></hp:drawText></hp:rect>"
    footnote = f"<hp:ctrl><hp:footNote><hp:subList>{hp('각주 글')}</hp:subList></hp:footNote></hp:ctrl>"
    section = (
        f"<hs:sec {HWPX}>"
        + hp("1. 개요", 1)
        + hp("가. 세부", 2)
        + hp("번호 문단", 3)
        + hp("본문<hp:tab/>탭 뒤", 0, box)
        + f'<hp:p paraPrIDRef="0"><hp:run><hp:t>표 앞</hp:t>{table}{footnote}</hp:run></hp:p>'
        + "</hs:sec>"
    )
    path = write_zip(
        tmp_path / "a.hwpx",
        {"Contents/header.xml": HWPX_HEADER, "Contents/section0.xml": section},
    )

    gold = read_hwpx(path)

    assert gold.blocks == [
        {"kind": "heading", "level": 1, "text": "1. 개요"},
        {"kind": "heading", "level": 3, "text": "가. 세부"},
        {"kind": "paragraph", "text": "번호 문단"},
        {"kind": "paragraph", "text": "본문\t탭 뒤"},
        {"kind": "paragraph", "text": "글상자 글"},
        {"kind": "paragraph", "text": "표 앞"},
        {
            "kind": "table",
            "rows": 2,
            "cols": 2,
            "cells": [[0, 0, 1, 2, "머리"], [1, 0, 1, 1, "가"], [1, 1, 1, 1, "나"]],
        },
        {"kind": "paragraph", "text": "표 1. 캡션"},
    ]
    assert gold.notes["각주를 뺌"] == 1


def test_benchmark_md_splits_headings_paragraphs_and_html_tables() -> None:
    markdown = (
        "# **Title**\n\nfirst line\nsecond line\n\n"
        "<table>\n <tr><td rowspan='2'>a</td><td>b</td></tr>\n <tr><td>c</td></tr>\n"
        ' <tr><td colspan="2">d<br>e</td></tr>\n</table>\n'
        "## Next\nafter\n"
    )

    gold = read_benchmark_md(markdown)

    assert gold.blocks == [
        {"kind": "heading", "level": 1, "text": "Title"},
        {"kind": "paragraph", "text": "first line second line"},
        {
            "kind": "table",
            "rows": 3,
            "cols": 2,
            "cells": [[0, 0, 2, 1, "a"], [0, 1, 1, 1, "b"], [1, 1, 1, 1, "c"], [2, 0, 1, 2, "d e"]],
        },
        {"kind": "heading", "level": 2, "text": "Next"},
        {"kind": "paragraph", "text": "after"},
    ]


def test_parse_gold_sources_do_not_import_docengine() -> None:
    imported = set()
    for path in (TOOLS / "parse_gold").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                imported.add(node.module)
    roots = {name.split(".")[0] for name in imported}

    assert "parse_gold" in roots
    assert not roots & {"docengine", "docparse"}


def test_parse_gold_build_runs_without_loading_docengine(tmp_path: Path) -> None:
    document = make_docx(tmp_path / "x.docx", para(run("제목"), "Heading1") + para(run("본문")))
    script = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(TOOLS)!r})\n"
        "import parse_gold.__main__, parse_gold.select\n"
        "from parse_gold.docx import read_docx\n"
        "from parse_gold.hwpx import read_hwpx\n"
        "from parse_gold.pptx import read_pptx\n"
        "from parse_gold.xlsx import read_xlsx\n"
        "from parse_gold.benchmark_md import read_benchmark_md\n"
        f"blocks = read_docx(__import__('pathlib').Path({str(document)!r})).blocks\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in ('docengine', 'docparse'))\n"
        "print(json.dumps({'blocks': blocks, 'loaded': loaded}, ensure_ascii=False))\n"
    )
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}

    completed = subprocess.run(
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, check=True, env=env, timeout=120
    )
    output = json.loads(completed.stdout)

    assert output["loaded"] == []
    assert output["blocks"] == [{"kind": "heading", "level": 1, "text": "제목"}, {"kind": "paragraph", "text": "본문"}]


@pytest.mark.corpus
def test_hwpx_gold_of_a_real_press_release_matches_its_xml() -> None:
    corpus = Path(os.environ["REA_HWP_CORPUS"])
    gold = read_hwpx(corpus / "_clones/hwpjs/legacy/rust/documents/docs/public/demo/noori.hwpx")

    tables = [block for block in gold.blocks if block["kind"] == "table"]
    # section0.xml의 첫 hp:tbl: rowCnt 3, colCnt 4, 첫 칸 「보도일시」, 둘째 칸 colSpan 3(마지막 hp:t는 공백 두 칸).
    assert (tables[0]["rows"], tables[0]["cols"]) == (3, 4)
    assert tables[0]["cells"][:2] == [
        [0, 0, 1, 1, "보도일시"],
        [0, 1, 1, 3, "2018. 9. 4.(화) 조간(온라인 9. 3. 12:00)부터 보도해 주시기 바랍니다.  "],
    ]
