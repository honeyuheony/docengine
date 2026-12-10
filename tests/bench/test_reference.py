from pathlib import Path

import pymupdf
import pytest
from external_inputs import corpus_root

from docengine.bench.reference import edge_chars, read_reference


def reference_pdf(relative: str) -> Path:
    return corpus_root() / "ref2022" / relative


def _add_image(document: pymupdf.Document, width: int, height: int, rgb: bytes) -> int:
    xref = document.get_new_xref()
    document.update_object(
        xref, f"<</Type/XObject/Subtype/Image/Width {width}/Height {height}/ColorSpace/DeviceRGB/BitsPerComponent 8>>"
    )
    document.update_stream(xref, rgb * (width * height))
    return xref


def _write_page(document: pymupdf.Document, resources: str, stream: bytes) -> None:
    page = document.new_page(width=200, height=300)
    document.xref_set_key(page.xref, "Resources", resources)
    contents = document.get_new_xref()
    document.update_object(contents, "<<>>")
    document.update_stream(contents, stream)
    document.xref_set_key(page.xref, "Contents", f"{contents} 0 R")


def _add_transparent_image(document: pymupdf.Document, width: int, height: int) -> int:
    """소프트 마스크가 모두 투명한(보이지 않는) 검은 그림."""
    mask = document.get_new_xref()
    document.update_object(
        mask, f"<</Type/XObject/Subtype/Image/Width {width}/Height {height}/ColorSpace/DeviceGray/BitsPerComponent 8>>"
    )
    document.update_stream(mask, bytes(width * height))
    xref = _add_image(document, width, height, bytes([0, 0, 0]))
    document.xref_set_key(xref, "SMask", f"{mask} 0 R")
    return xref


def same_size_blank_pdf(path: Path, in_form: bool = False) -> Path:
    """화소 크기가 같은 빈 그림과 보이는 그림을 차례로 그린 쪽. in_form이면 빈 그림을 Form XObject 안에서 그린다."""
    document = pymupdf.open()
    blank = _add_transparent_image(document, 12, 10)
    visible = _add_image(document, 12, 10, bytes([255, 0, 0]))
    if in_form:
        form = document.get_new_xref()
        document.update_object(
            form, f"<</Type/XObject/Subtype/Form/BBox[0 0 1 1]/Resources<</XObject<</Image1 {blank} 0 R>>>>>>"
        )
        document.update_stream(form, b"/Image1 Do")
        xobjects, first = f"/Fm1 {form} 0 R", b"/Fm1"
    else:
        xobjects, first = f"/Image1 {blank} 0 R", b"/Image1"
    _write_page(
        document,
        f"<</XObject<<{xobjects}/Image2 {visible} 0 R>>>>",
        b"q 20 0 0 20 10 10 cm " + first + b" Do Q q 20 0 0 20 50 50 cm /Image2 Do Q",
    )
    document.save(path)
    return path


def pattern_pdf(path: Path, page_image: bool = False) -> Path:
    """한글 인쇄 PDF처럼 8x8 그림 하나를 담은 tiling pattern으로 사각형을 칠한 한 쪽짜리 PDF."""
    document = pymupdf.open()
    page = document.new_page(width=200, height=300)
    tile = _add_image(document, 8, 8, bytes([0, 0, 255]))
    pattern = document.get_new_xref()
    document.update_object(
        pattern,
        "<</Type/Pattern/PatternType 1/PaintType 1/TilingType 2/BBox[0 0 8 8]/XStep 4/YStep 4"
        f"/Matrix[1 0 0 1 0 0]/Resources<</XObject<</Im1 {tile} 0 R>>>>>>",
    )
    document.update_stream(pattern, b"q 8 0 0 8 0 0 cm /Im1 Do Q")
    resources = f"<</Pattern<</Pa1 {pattern} 0 R>>"
    stream = b"/Pattern cs /Pa1 scn 50 50 100 100 re f"
    if page_image:
        resources += f"/XObject<</Image1 {_add_image(document, 10, 10, bytes([255, 0, 0]))} 0 R>>"
        stream += b" q 40 0 0 40 20 200 cm /Image1 Do Q"
    document.xref_set_key(page.xref, "Resources", resources + ">>")
    contents = document.get_new_xref()
    document.update_object(contents, "<<>>")
    document.update_stream(contents, stream)
    document.xref_set_key(page.xref, "Contents", f"{contents} 0 R")
    document.save(path)
    return path


@pytest.mark.corpus
def test_read_reference_marks_invisible_bitmap_in_table_cell_as_blank() -> None:
    pages = read_reference(reference_pdf("public/kr_156369107_189358975.pdf"))
    first = pages[0]
    blank = [first.images[n] for n in first.blank_images]
    assert any(abs(x - 246) < 1 and abs(y - 470) < 1 and w < 4 for x, y, w, _ in blank)


@pytest.mark.corpus
def test_read_reference_keeps_visible_vertical_text_bitmaps_not_blank() -> None:
    pages = read_reference(reference_pdf("oss/rhwp/table-004.pdf"))
    assert len(pages[0].images) == 6
    assert pages[0].blank_images == frozenset()


@pytest.mark.corpus
def test_read_reference_keeps_light_gray_photo_not_blank() -> None:
    pages = read_reference(reference_pdf("oss/hwp-rs/crates__hwp__tests__integration__project__files__image_fill.pdf"))
    assert len(pages[0].images) == 1
    assert pages[0].blank_images == frozenset()


def test_read_reference_marks_tiling_pattern_bitmap_as_pattern_fill(tmp_path: Path) -> None:
    pages = read_reference(pattern_pdf(tmp_path / "pattern.pdf"))
    assert len(pages[0].images) == 1
    assert pages[0].pattern_images == frozenset({0})


def test_read_reference_keeps_page_bitmap_beside_pattern_as_picture(tmp_path: Path) -> None:
    pages = read_reference(pattern_pdf(tmp_path / "pattern.pdf", page_image=True))
    pattern = [pages[0].images[n] for n in pages[0].pattern_images]
    assert len(pages[0].images) == 2
    assert pattern == [image for image in pages[0].images if image[2] < 10]


@pytest.mark.corpus
def test_read_reference_marks_hancom_tiling_pattern_bitmap_as_pattern_fill() -> None:
    pages = read_reference(reference_pdf("oss/pyhwp/tests__hwp5_tests__fixtures__shaperect.pdf"))
    assert pages[0].pattern_images == frozenset({0})


def test_read_reference_marks_blank_bitmap_sharing_size_with_visible_one(tmp_path: Path) -> None:
    pages = read_reference(same_size_blank_pdf(tmp_path / "same.pdf"))
    assert len(pages[0].images) == 2
    assert pages[0].blank_images == frozenset({0})


def test_read_reference_falls_back_to_size_lookup_when_draw_count_differs(tmp_path: Path) -> None:
    pages = read_reference(same_size_blank_pdf(tmp_path / "form.pdf", in_form=True))
    assert len(pages[0].images) == 2
    assert pages[0].blank_images == frozenset()


@pytest.mark.corpus
def test_read_reference_marks_blank_circle_bitmaps_in_market_survey_by_drawn_xref() -> None:
    pages = read_reference(
        reference_pdf("oss/rhwp/task2070__1130000-201900011_D0150004-1-002_2017년기준 시장구조조사.pdf")
    )
    page = pages[103]
    assert len(page.images) == 82
    assert len(page.blank_images) == 22


def _pdf_with_glyph_crossing_left_edge(folder: Path) -> Path:
    """Excel·LibreOffice처럼 앞 가로 쪽에서 넘친 칸 글을 쪽 왼쪽 가장자리 밖에서 시작해 찍고, 칸 자르기 경로(x 10부터)로 가린다."""
    document = pymupdf.open()
    font = document.get_new_xref()
    document.update_object(font, "<</Type/Font/Subtype/Type1/BaseFont/Times-Roman>>")
    _write_page(
        document, f"<</Font<</F1 {font} 0 R>>>>", b"q 10 0 190 300 re W n BT /F1 14 Tf -5.2 250 Td (ouple) Tj ET Q"
    )
    path = folder / "edge.pdf"
    document.save(path)
    return path


def test_read_reference_leaves_glyph_crossing_page_edge_out_of_chars(tmp_path: Path) -> None:
    [page] = read_reference(_pdf_with_glyph_crossing_left_edge(tmp_path))
    assert [char.char for char in page.chars] == ["p", "l", "e"]


def test_edge_chars_reads_glyph_crossing_page_edge_again(tmp_path: Path) -> None:
    [page] = read_reference(_pdf_with_glyph_crossing_left_edge(tmp_path))
    [char] = edge_chars(page)
    assert char.char == "o" and char.box[0] < 0 < char.box[2]


def _shading_pdf(path: Path) -> Path:
    """PowerPoint 슬라이드 배경처럼 축 방향 shading 패턴으로 쪽 전체를 칠한 PDF."""
    document = pymupdf.open()
    function = document.get_new_xref()
    document.update_object(function, "<</FunctionType 2/Domain[0 1]/C0[1 0 0]/C1[0 0.69 0.31]/N 1>>")
    pattern = document.get_new_xref()
    document.update_object(
        pattern,
        f"<</PatternType 2/Shading<</ShadingType 2/ColorSpace/DeviceRGB/Coords[0 0 200 300]/Function {function} 0 R>>>>",
    )
    _write_page(document, f"<</Pattern<</P1 {pattern} 0 R>>>>", b"q /Pattern cs /P1 scn 0 0 200 300 re f Q")
    document.save(path)
    return path


def test_read_reference_marks_shading_fill_as_shading_not_picture(tmp_path: Path) -> None:
    [page] = read_reference(_shading_pdf(tmp_path / "shading.pdf"))
    assert page.images == ((0.0, 0.0, 200.0, 300.0),)
    assert page.shading_images == frozenset({0})
    assert page.blank_images == frozenset()


def symbol_pdf(path: Path) -> Path:
    """Office 정답처럼 Symbol 글꼴 글자 「=」를 사설 영역 U+F03D로 적은(ToUnicode) 「=1」 한 줄."""
    document = pymupdf.open()
    page = document.new_page(width=200, height=300)
    page.insert_text((50, 100), "=1", fontname="helv", fontsize=12)
    font = document.get_page_fonts(0)[0][0]
    cmap = document.get_new_xref()
    document.update_object(cmap, "<<>>")
    document.update_stream(
        cmap,
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /S def 1 begincodespacerange <00> <FF>"
        b" endcodespacerange 1 beginbfchar <3D> <F03D> endbfchar endcmap CMapName currentdict /CMap defineresource pop end end",
    )
    document.xref_set_key(font, "ToUnicode", f"{cmap} 0 R")
    document.save(path)
    return path


def test_read_reference_reads_symbol_private_use_char_like_engine_output(tmp_path: Path) -> None:
    [page] = read_reference(symbol_pdf(tmp_path / "symbol.pdf"))
    assert [char.char for char in page.chars] == ["=", "1"]
