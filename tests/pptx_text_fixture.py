"""글 상자 배치 시험에 쓰는 최소 pptx(마스터 글 스타일, 레이아웃 자리 표시자, 테마 글꼴)를 만든다."""

import io
import zipfile

NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
DRAWING_REL = "http://schemas.microsoft.com/office/2007/relationships/diagramDrawing"
BODY_STYLE = '<a:lvl1pPr><a:lnSpc><a:spcPct val="90000"/></a:lnSpc><a:defRPr sz="2800"><a:latin typeface="+mn-lt"/></a:defRPr></a:lvl1pPr>'
TITLE_STYLE = '<a:lvl1pPr><a:defRPr sz="4400"><a:latin typeface="+mj-lt"/></a:defRPr></a:lvl1pPr>'


def _rels(entries: list[tuple[str, str, str]]) -> str:
    items = "".join(f'<Relationship Id="{rid}" Type="{kind}" Target="{target}"/>' for rid, kind, target in entries)
    return f'<Relationships xmlns="{PACKAGE_RELS}">{items}</Relationships>'


def placeholder(kind: str, body: str = "<a:bodyPr/>", paragraphs: str = "", index: str | None = None) -> str:
    idx = f' idx="{index}"' if index is not None else ""
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="{kind}"/><p:cNvSpPr/><p:nvPr><p:ph type="{kind}"{idx}/></p:nvPr></p:nvSpPr>'
        f"<p:spPr/><p:txBody>{body}<a:lstStyle/>{paragraphs or '<a:p/>'}</p:txBody></p:sp>"
    )


def text_box(paragraphs: str, body: str = "<a:bodyPr/>", top: int = 1270000) -> str:
    """top은 상자 위 EMU다(기본 100pt). 폭 400pt, 높이 200pt."""
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="3" name="box"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="1270000" y="{top}"/><a:ext cx="5080000" cy="2540000"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr><p:txBody>{body}<a:lstStyle/>{paragraphs}</p:txBody></p:sp>'
    )


def run(text: str, size: int | None = 1800, font: str | None = None) -> str:
    attributes = f' sz="{size}"' if size is not None else ""
    latin = f'<a:latin typeface="{font}"/>' if font else ""
    return f'<a:r><a:rPr lang="en-US"{attributes}>{latin}</a:rPr><a:t>{text}</a:t></a:r>'


def paragraph(*runs: str, properties: str = "") -> str:
    return f"<a:p>{properties}{''.join(runs)}</a:p>"


def table_cell(paragraphs: str, margins: str = "") -> str:
    return f"<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{paragraphs}</a:txBody><a:tcPr{margins}/></a:tc>"


def table_frame(cells: list[str]) -> str:
    columns = "".join('<a:gridCol w="1270000"/>' for _ in cells)
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="4" name="table"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
        '<p:xfrm><a:off x="1270000" y="1270000"/><a:ext cx="5080000" cy="508000"/></p:xfrm><a:graphic>'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr/>'
        f'<a:tblGrid>{columns}</a:tblGrid><a:tr h="508000">{"".join(cells)}</a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
    )


def pptx(
    slide: str,
    layout: str = "",
    master: str = "",
    default_style: str = '<a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr>',
    drawing: str | None = None,
) -> bytes:
    """slide·layout·master는 spTree 안쪽 글이다. drawing을 주면 슬라이드가 가리키는 SmartArt 그리기 부품을 더한다."""
    theme = (
        f'<a:theme {NS} name="t"><a:themeElements><a:clrScheme name="c"><a:dk1><a:srgbClr val="000000"/></a:dk1></a:clrScheme>'
        '<a:fontScheme name="f"><a:majorFont><a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
        "</a:themeElements></a:theme>"
    )
    tree = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/></Types>',
        )
        archive.writestr("_rels/.rels", _rels([("r1", f"{REL}/officeDocument", "ppt/presentation.xml")]))
        archive.writestr(
            "ppt/presentation.xml",
            f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="m1"/></p:sldMasterIdLst>'
            '<p:sldIdLst><p:sldId id="256" r:id="s1"/></p:sldIdLst><p:sldSz cx="9144000" cy="6858000"/>'
            f'<p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle>{default_style}</p:defaultTextStyle></p:presentation>',
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels(
                [
                    ("m1", f"{REL}/slideMaster", "slideMasters/slideMaster1.xml"),
                    ("s1", f"{REL}/slide", "slides/slide1.xml"),
                    ("t1", f"{REL}/theme", "theme/theme1.xml"),
                ]
            ),
        )
        archive.writestr("ppt/theme/theme1.xml", theme)
        archive.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            f"<p:sldMaster {NS}><p:cSld><p:spTree>{tree}{master}</p:spTree></p:cSld>"
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
            'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="l1"/></p:sldLayoutIdLst>'
            f"<p:txStyles><p:titleStyle>{TITLE_STYLE}</p:titleStyle><p:bodyStyle>{BODY_STYLE}</p:bodyStyle>"
            f"<p:otherStyle>{default_style}</p:otherStyle></p:txStyles></p:sldMaster>",
        )
        archive.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            _rels(
                [
                    ("l1", f"{REL}/slideLayout", "../slideLayouts/slideLayout1.xml"),
                    ("t1", f"{REL}/theme", "../theme/theme1.xml"),
                ]
            ),
        )
        archive.writestr(
            "ppt/slideLayouts/slideLayout1.xml",
            f"<p:sldLayout {NS}><p:cSld><p:spTree>{tree}{layout}</p:spTree></p:cSld></p:sldLayout>",
        )
        archive.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            _rels([("m1", f"{REL}/slideMaster", "../slideMasters/slideMaster1.xml")]),
        )
        archive.writestr(
            "ppt/slides/slide1.xml", f"<p:sld {NS}><p:cSld><p:spTree>{tree}{slide}</p:spTree></p:cSld></p:sld>"
        )
        slide_rels = [("l1", f"{REL}/slideLayout", "../slideLayouts/slideLayout1.xml")]
        if drawing is not None:
            slide_rels.append(("d1", DRAWING_REL, "../diagrams/drawing1.xml"))
            archive.writestr(
                "ppt/diagrams/drawing1.xml",
                '<dsp:drawing xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/diagram" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><dsp:spTree>'
                f"<dsp:nvGrpSpPr><dsp:cNvPr id='0' name=''/><dsp:cNvGrpSpPr/></dsp:nvGrpSpPr><dsp:grpSpPr/>{drawing}</dsp:spTree></dsp:drawing>",
            )
        archive.writestr("ppt/slides/_rels/slide1.xml.rels", _rels(slide_rels))
    return buffer.getvalue()


def part(package: bytes, name: str = "ppt/slides/slide1.xml") -> str:
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        return archive.read(name).decode("utf-8")
