import base64
import re
import struct

import pytest
from corpus_paths import CORPUS_ROOT

from docengine.engines.hwp.binary.document import HwpDocument
from docengine.engines.hwp.binary.models.docinfo import ImageFill
from docengine.engines.hwp.binary.models.shapes import ShapeLine
from docengine.engines.hwp_layout.layout import layout_document
from docengine.engines.hwp_layout.objects import _curved_route, _shape_hatch, _shape_image_fill
from docengine.engines.hwp_layout.scene import Glyph, Image

RHWP = CORPUS_ROOT / "oss" / "rhwp"
VERTICAL_DOC = RHWP / "hwpx__hancom-hwp__tbox-v-flow-01.hwp"
MANUAL_DOC = RHWP / "2025 행정업무운영 편람(최종).hwp"
GROUP_DOC = RHWP / "group-drawing-02.hwp"


def _svg_images(page) -> list[str]:
    prefix = "data:image/svg+xml;base64,"
    return [
        base64.b64decode(item.href[len(prefix) :]).decode()
        for item in page.items
        if isinstance(item, Image) and item.href.startswith(prefix)
    ]


def _origin(page, char: str) -> tuple[float, float]:
    glyph = next(item for item in page.items if isinstance(item, Glyph) and item.char == char)
    return glyph.x / 100, glyph.y / 100


@pytest.mark.skipif(not VERTICAL_DOC.exists(), reason="corpus not available")
def test_vertical_text_box_writes_columns_right_to_left():
    page = layout_document(HwpDocument.open(VERTICAL_DOC))[0]
    # 한글 2022 PDF: 첫 열 「죽」 (258.12, 114.00), 둘째 열 「한」 (242.16, 114.00), 「,」는 「、」 (246.96, 214.08).
    assert _origin(page, "죽") == pytest.approx((258.12, 114.00), abs=0.5)
    assert _origin(page, "한") == pytest.approx((242.16, 114.00), abs=0.5)
    assert _origin(page, "、") == pytest.approx((246.96, 214.08), abs=0.5)


@pytest.mark.skipif(not VERTICAL_DOC.exists(), reason="corpus not available")
def test_vertical_text_box_records_one_text_line_per_column():
    page = layout_document(HwpDocument.open(VERTICAL_DOC))[0]
    lines = [line for line in page.text_lines if line.vertical]
    assert len(lines) == len(page.text_lines) == 9
    first, second = lines[0], lines[1]
    assert first.text == "죽는 날까지 하늘을 우러러"
    assert first.paragraph is not None and first.end == "paragraph"
    # 열 상자: 첫 열 오른쪽 끝에서 줄 높이 10pt만큼 왼쪽, 위 끝은 첫 글자 칸 위.
    assert first.width == 1000 and first.top < first.bottom
    assert first.x <= first.glyphs[0].x < first.x + first.width
    # 글은 원래 「,」이고 글자 자리에는 바꿔 그린 「、」 Glyph가 온다.
    assert second.text.endswith(",")
    comma = second.glyphs[-1]
    assert comma is not None and comma.char == "、"
    drawn = {id(item) for item in page.items}
    for line in lines:
        assert len(line.glyphs) == len(line.char_x) == len(line.text)
        for char, glyph in zip(line.text, line.glyphs, strict=True):
            assert (glyph is None) == (char == " ")
            if glyph is not None:
                assert id(glyph) in drawn
    # 세운 한글은 열을 따라 1em(10pt)씩 내려간다.
    assert first.glyphs[0].advance == 1000


@pytest.mark.skipif(not VERTICAL_DOC.exists(), reason="corpus not available")
def test_rectangle_outline_is_drawn():
    page = layout_document(HwpDocument.open(VERTICAL_DOC))[0]
    # 글상자 사각형: 선 종류 1(실선), 굵기 33HU, 검정.
    assert any('stroke="#000000" stroke-width="33"' in svg for svg in _svg_images(page))


@pytest.mark.skipif(not MANUAL_DOC.exists(), reason="corpus not available")
def test_rectangle_solid_fill_is_drawn():
    page = layout_document(HwpDocument.open(MANUAL_DOC))[84]
    # 바탕쪽 「제1절」 상자: 채우기 종류 1(단색) 0x646464, 선 종류 0(없음).
    assert any('fill="#646464" stroke="none"' in svg for svg in _svg_images(page))


@pytest.mark.skipif(not GROUP_DOC.exists(), reason="corpus not available")
def test_line_start_arrow_is_filled_triangle_of_engine_size():
    page = layout_document(HwpDocument.open(GROUP_DOC))[0]
    # 직선 attr 0xd1000401: 시작 모양 1, 시작 크기 4(길이 4단위·폭 4단위), 굵기 32 < 단위 283HU.
    triangles = [
        [tuple(map(float, pair.split())) for pair in re.findall(r"[ML]([-\d.]+ [-\d.]+)", match)]
        for svg in _svg_images(page)
        for match in re.findall(r'<path d="(M[^"]*Z)" fill="#000000"/>', svg)
    ]
    assert len(triangles) == 4
    for tip, wing, other in triangles:
        assert abs(wing[0] - tip[0]) == pytest.approx(4 * 283, abs=1)
        assert abs(wing[1] - other[1]) == pytest.approx(4 * 283, abs=1)


@pytest.mark.skipif(not GROUP_DOC.exists(), reason="corpus not available")
def test_text_box_line_below_inner_height_is_not_drawn():
    page = layout_document(HwpDocument.open(GROUP_DOC))[0]
    # 「item id」 상자 일곱 개(안쪽 높이 1000)의 둘째 줄 「id」(세로 위치 1600)는 정답 PDF에 없다. 「d」는 3개뿐이다.
    assert sum(1 for item in page.items if isinstance(item, Glyph) and item.char == "d") == 3


PUBLIC = CORPUS_ROOT / "public"


@pytest.mark.skipif(not (PUBLIC / "kr_156369052_189351321.hwp").exists(), reason="corpus not available")
def test_picture_draws_only_its_cropped_part():
    page = layout_document(HwpDocument.open(PUBLIC / "kr_156369052_189351321.hwp"))[1]
    arrow = next(item for item in page.items if isinstance(item, Image) and abs(item.x / 100 - 284.5) < 1)
    # 한글 2022 PDF 2쪽: 1229×513 그림 가운데 잘라 쓰기(43931, 13136)~(49350, 20021) = 픽셀 × 75 영역만 보인다.
    assert arrow.crop == pytest.approx((43931 / 92175, 13136 / 38475, 49350 / 92175, 20021 / 38475))


def test_curved_connector_bends_quarter_ellipses_through_segment_midpoints():
    points = [(0, 7143), (2729, 7143), (2729, 0), (657, 0)]
    first, second = _curved_route(points)
    # 한글 2022 PDF(kr_156489775 10쪽 파란 연결선): 첫 곡선은 꺾인 세로 구간 가운데 (2729, 3571.5)에서 끝나고
    # 제어점은 (1511, 7143)·(2729, 5546) 근처, 둘째 곡선은 끝점 (657, 0)에서 끝난다.
    assert first[2] == (2729, 3571.5)
    assert first[0] == pytest.approx((1511, 7143), abs=10)
    assert first[1] == pytest.approx((2729, 5546), abs=10)
    assert second[2] == (657, 0)


def test_connector_points_follow_subject_ids_in_line_tail():
    tail = (
        struct.pack("<IIIII", 0, 0, 0x2EB6AFF6, 1, 2)
        + struct.pack("<iiH", 0, 7143, 3)
        + struct.pack("<iiH", 657, 0, 26)
    )
    line = ShapeLine(values={"start_x": 0, "start_y": 7143, "end_x": 657, "end_y": 0, "attr": 7}, tail=tail)
    assert line.connector_points == [(0, 7143), (657, 0)]


IMAGE_FILL_DOC = CORPUS_ROOT / "oss" / "hwp-rs" / "crates__hwp__tests__integration__project__files__image_fill.hwp"


@pytest.mark.skipif(not IMAGE_FILL_DOC.exists(), reason="corpus not available")
def test_rectangle_image_fill_is_drawn_as_picture_in_object_box():
    page = layout_document(HwpDocument.open(IMAGE_FILL_DOC))[0]
    pictures = [item for item in page.items if isinstance(item, Image) and item.href.startswith("data:image/jpeg")]
    # 한글 2022 PDF 1쪽: 선 굵기 0인 사각형(채우기 종류 2, 크기에 맞추어)의 그림이 (84.8, 99.1)에 133.6×133.5pt.
    assert len(pictures) == 1
    box = pictures[0]
    assert (box.x / 100, box.y / 100, box.width / 100, box.height / 100) == pytest.approx(
        (84.8, 99.1, 133.6, 133.5), abs=0.3
    )


def test_shape_image_fill_follows_solid_and_gradient_parts():
    # 채우기 종류 7: 단색 12바이트, 색 셋이라 위치가 먼저 오는 그러데이션, 그 뒤 그림 6바이트.
    solid = struct.pack("<IIi", 0xFFFFFF, 0, -1)
    gradient = struct.pack("<BiiiiI3i3I", 1, 90, 50, 50, 0, 3, 0, 50, 100, 1, 2, 3)
    tail = struct.pack("<I", 0x7) + solid + gradient + struct.pack("<BbbBH", 15, -5, 7, 1, 4)
    assert _shape_image_fill(tail) == ImageFill(15, -5, 7, 1, 4)
    assert _shape_image_fill(struct.pack("<I", 0x1) + solid) is None


SHAPERECT_DOC = CORPUS_ROOT / "oss" / "pyhwp" / "tests__hwp5_tests__fixtures__shaperect.hwp"


def test_shape_hatch_reads_pattern_of_solid_fill():
    # shaperect 1쪽 사각형 tail: 단색, 배경 흰색, 무늬 색 검정, 무늬 5(X자).
    assert _shape_hatch(bytes.fromhex("01000000ffffff000000000005000000")) == (5, "#000000", False)
    # 무늬 없음(-1)과 단색이 아닌 채우기는 None.
    assert _shape_hatch(bytes.fromhex("0100000066ccff0000000000ffffffff")) is None
    assert _shape_hatch(bytes.fromhex("02000000ffffff000000000005000000")) is None


@pytest.mark.skipif(not SHAPERECT_DOC.exists(), reason="corpus not available")
def test_rectangle_pattern_fill_draws_both_diagonals_over_its_fill():
    page = layout_document(HwpDocument.open(SHAPERECT_DOC))[0]
    # 한글 2022 PDF 1쪽: 흰 사각형(117.2×61.1pt)에 검은 X자 무늬(4pt 타일). 두 대각선이 각각 약 (117+61)/4개다.
    svg = next(svg for svg in _svg_images(page) if 'fill="#ffffff" stroke="none"' in svg)
    lines = re.search(r'<path d="([^"]*)" fill="none" stroke="#000000" stroke-width="53\.0[0-9]*"/>', svg)
    assert lines is not None
    assert 80 <= lines.group(1).count("M") <= 95
