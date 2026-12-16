import re
from types import SimpleNamespace

import pytest
from corpus_paths import CORPUS_ROOT

from docengine.engines.hwp.binary import tags
from docengine.engines.hwp.binary.document import HwpDocument
from docengine.engines.hwp.binary.models.paragraph import LineSeg
from docengine.engines.hwp_layout.borders import hatch_segments
from docengine.engines.hwp_layout.layout import layout_document
from docengine.engines.hwp_layout.scene import Image, Rect
from docengine.engines.hwp_layout.svg import page_glyph_table, page_to_svg
from docengine.engines.hwp_layout.table_flow import CellLine, TableFlowMixin, _restored_baseline, assign_fragments
from docengine.engines.hwp_layout.tables import (
    LINE_FIRST_SEGMENT,
    Cell,
    TableGrid,
    _solve_boundaries,
    _widen_short_spans,
    cell_height,
    cell_margins,
    stored_pieces,
    table_grid,
)

CORPUS = CORPUS_ROOT / "oss"
FULL_LINE = LINE_FIRST_SEGMENT | 1 << 18


def _segment(top: int, height: int = 1000, baseline: int = 850, spacing: int = 600, flags: int = FULL_LINE) -> LineSeg:
    return LineSeg(0, top, height, height, baseline, spacing, 0, 10000, flags)


def _glyph_line(page, text: str) -> tuple[float, float]:
    glyphs = page_glyph_table(page)
    start = "".join(char for char, _, _ in glyphs).index(text)
    return glyphs[start][1], glyphs[start][2]


def test_same_span_constraints_take_longest_length():
    # 한 행에 높이 2854와 4082인 셀이 있으면 행 높이는 4082다.
    assert _solve_boundaries(2, [(0, 1, 2854), (0, 1, 4082), (1, 1, 1000)]) == [0.0, 4082.0, 5082.0]


def test_repeated_zero_vertical_pos_in_one_paragraph_is_a_page_piece():
    _, heights = stored_pieces([[_segment(0), _segment(0)]])
    assert heights == [1000, 1000]


def test_repeated_zero_vertical_pos_is_not_a_piece_in_columns_or_across_paragraphs():
    _, columns = stored_pieces([[_segment(0), _segment(0)]], columns=True)
    _, paragraphs = stored_pieces([[_segment(0)], [_segment(0)], [_segment(652)]])
    assert columns == [1000]
    assert paragraphs == [1652]


def test_rewind_in_multi_column_cell_moves_to_next_column_until_columns_run_out():
    lines = [[_segment(0), _segment(1600), _segment(3200)], [_segment(0), _segment(1600)], [_segment(0)]]
    pieces, heights = stored_pieces(lines, columns=True, column_count=2)
    assert pieces == [[0, 0, 0], [0, 0], [1]]
    assert heights == [4200, 1000]


def test_multi_column_table_cell_stays_on_its_page_in_second_column():
    path = CORPUS / "pyhwp" / "tests__hwp5_tests__fixtures__multicolumns-layout.hwp"
    pages = layout_document(HwpDocument.open(path))
    cell_glyphs = [(x, y) for char, x, y in page_glyph_table(pages[3]) if char == "표"]
    assert len(pages) == 4
    assert any(abs(x - 428) < 1 for x, _ in cell_glyphs)


def test_half_line_baseline_is_restored_to_ascent():
    restored = _restored_baseline(_segment(0, height=1200, baseline=600, spacing=0))
    kept = _restored_baseline(_segment(0, height=1200, baseline=1020, spacing=0))
    assert restored.baseline_gap == 1020
    assert kept.baseline_gap == 1020


def _cell(row: int, col: int, height: int, lines: list[list]) -> Cell:
    header = SimpleNamespace(row=row, col=col, row_span=1, col_span=1, height=height, attr=0, margins=[0] * 4)
    return Cell(header, [], lines)


def test_split_row_ignores_stored_height_of_its_cells():
    table = SimpleNamespace(margins=[0, 0, 283, 283])
    plain = _cell(9, 1, 3166, [[_segment(0)]])
    other_row = _cell(10, 1, 3166, [[_segment(0)]])
    offsets = {(9, 8): [0.0, 1566.0]}
    assert cell_height(table, plain, offsets) == 1566
    assert cell_height(table, other_row, offsets) == 3166


def _fragments(page_break: int, top: float, rows: list[float]) -> list[tuple[float, float]]:
    geometry = SimpleNamespace(body_top=0, body_height=10000)
    state = SimpleNamespace(geometry=geometry)
    table = SimpleNamespace(page_break=page_break, repeat_header=False)
    grid = TableGrid(table, [], [0.0], rows, {})
    return TableFlowMixin.table_fragments(None, state, grid, top, (0, 0), [])


def test_unsplittable_table_moves_whole_or_overflows_a_fresh_page():
    assert _fragments(0, 5000, [0.0, 3000.0, 6000.0]) == [(0.0, 0.0), (0.0, 6000.0)]
    assert _fragments(0, 100, [0.0, 6000.0, 10050.0]) == [(0.0, 10050.0)]


def test_split_leaves_reserve_above_page_bottom():
    # 셀 안에서도 나누는 표는 바닥에서 ROW_RESERVE(80) 위까지 들어가는 행을 이 쪽에 둔다.
    assert _fragments(2, 0, [0.0, 4950.0, 9900.0, 12000.0]) == [(0.0, 9900.0), (9900.0, 12000.0)]
    assert _fragments(2, 0, [0.0, 4950.0, 9950.0, 12000.0]) == [(0.0, 4950.0), (4950.0, 12000.0)]
    assert _fragments(2, 0, [0.0, 4950.0, 9850.0]) == [(0.0, 9850.0)]


def test_captions_sit_beside_their_tables():
    # 정답 PDF(한글 2022) 기준선: 위 캡션 136.08, 아래 캡션 245.40, 왼쪽 캡션 313.56(x 113.40), 오른쪽 캡션 x 331.68.
    page = layout_document(HwpDocument.open(CORPUS / "pyhwp/tests__hwp5_tests__fixtures__table-caption.hwp"))[0]
    _, top_y = _glyph_line(page, "표1위캡션")
    _, bottom_y = _glyph_line(page, "표2아래캡션")
    left_x, left_y = _glyph_line(page, "표3왼쪽")
    right_x, _ = _glyph_line(page, "표4오른쪽")
    assert abs(top_y - 136.08) < 0.5
    assert abs(bottom_y - 245.40) < 0.5
    assert abs(left_x - 113.40) < 0.5 and abs(left_y - 313.56) < 0.5
    assert abs(right_x - 331.68) < 0.5


def test_object_after_text_in_first_line_anchors_at_paragraph_start():
    # 문단 21의 표는 공백 뒤에 있어 첫 줄이 표 아래로 밀렸다. 정답 PDF 1쪽 표 위 선은 707.95pt다.
    page = layout_document(HwpDocument.open(CORPUS / "rhwp/hwpx__hancom-hwp__hwpx-h-01.hwp"))[0]
    tops = sorted(item.y1 / 100 for item in page.items if type(item).__name__ == "Line" and item.y1 == item.y2)
    assert any(abs(top - 707.95) < 1.0 for top in tops)


def test_table_zone_image_fill_spans_zone_cells():
    # 정답 PDF 6쪽: 1행 2열 제목 표의 영역 그림 채우기(BorderFill 18, 크기에 맞추어)가 두 칸을 합친 그림 하나로 찍힌다.
    page = layout_document(HwpDocument.open(CORPUS / "rhwp/tac-img-02.hwp"))[5]
    boxes = [
        (item.x / 100, item.y / 100, item.width / 100, item.height / 100)
        for item in page.items
        if type(item).__name__ == "Image" and not item.href.startswith("data:image/svg")
    ]
    assert any(box == pytest.approx((56.5, 131.5, 484.8, 25.4), abs=0.6) for box in boxes)


def test_hatch_segments_follow_pixel_rows_of_pattern_cell():
    # 세로줄(1): 4pt 칸의 0열 화소 가운데. 굵기는 96dpi 화소 하나(75HU) 아래로 내리지 않는다.
    segments, width = hatch_segments(1, (0, 0, 1000, 300), 400, (0, 0))
    assert segments == [(25, 0, 25, 300), (425, 0, 425, 300), (825, 0, 825, 300)] and width == 75
    # "\"(2): x − y = 600k인 선을 상자로 자른다. 대각선 굵기는 화소 폭/√2다.
    segments, width = hatch_segments(2, (0, 0, 1200, 600), 600, (0, 0))
    assert segments == [(0, 0, 600, 600), (600, 0, 1200, 600)]
    assert width == pytest.approx(75 / 2**0.5)
    # 무늬 없음(-1)은 긋지 않는다.
    assert hatch_segments(-1, (0, 0, 100, 100), 400, (0, 0))[0] == []


def test_cell_pattern_fill_draws_hatch_lines_in_pattern_color():
    # 정답 PDF 1쪽 「B10」 칸: 배경 #99ccff에 #0099ff 세로줄 무늬(4pt 타일, 격자는 PDF 원점 기준이라 x = 4k + 0.25pt).
    page = layout_document(HwpDocument.open(CORPUS / "pyhwp/tests__hwp5_tests__fixtures__sample-5017.hwp"))[0]
    hatched = [item for item in page.items if isinstance(item, Rect) and item.hatch is not None]
    assert len(hatched) == 1
    rect = hatched[0]
    assert (rect.hatch.kind, rect.hatch.color, rect.hatch.transparent) == (1, "#0099ff", False)
    svg = page_to_svg(page)
    lines = re.search(r'<path d="(M308\.25 [^"]*)" fill="none" stroke="#0099ff" stroke-width="0\.75"/>', svg)
    assert lines is not None and lines.group(1).count("M") == 50


def test_top_and_bottom_tables_do_not_overlap():
    # 표 7은 같은 문단의 표 8과 앞 문단의 표 6 아래에 쌓인다. 정답 PDF 캡션 기준선은 611.52pt다.
    page = layout_document(HwpDocument.open(CORPUS / "pyhwp/tests__hwp5_tests__fixtures__table-caption.hwp"))[0]
    _, caption_y = _glyph_line(page, "표7여백까지확대")
    assert abs(caption_y - 611.52) < 0.5


def test_later_piece_is_centered_in_visible_part_of_cell():
    # 셀(0~9000)의 둘째 조각(높이 2000)이 쪽 조각 4000~9000에 보이는 부분 안 가운데에 놓인다.
    line = CellLine(0, 100, None, 0, 0.0, 100.0, 0.0, 1, 0.0, 141.0, 9000.0, 141.0, 1, 2000.0)
    assigned = assign_fragments([line], [(0.0, 4000.0), (4000.0, 9000.0)])
    assert assigned[1][0][1] == 141.0 + (5000 - 282 - 2000) / 2


def test_negative_cell_margin_counts_as_zero():
    table = SimpleNamespace(margins=[510, 510, 141, 141])
    header = SimpleNamespace(attr=1 << 16, margins=[0, 283, 65535, 65535])
    assert cell_margins(table, SimpleNamespace(header=header)) == [0, 283, 0, 0]


def test_page_crossing_nested_table_splits_with_its_host_table():
    # 바깥 1×1 표 안의 1×1 표 안 55행 표가 한글 2022 PDF에서 3쪽에 걸친다.
    pages = layout_document(HwpDocument.open(CORPUS / "rhwp/issue4889__18098267_nested_fragment_origin.hwp"))
    assert len(pages) == 3
    # 정답 PDF 3쪽 「3. 국제입찰 대상 공사」 기준선은 576.72pt다(쪽을 넘은 중첩 표 뒤 문단).
    assert abs(_glyph_line(pages[2], "3.국제입찰대상공사")[1] - 576.72) < 1.0
    assert all(page_glyph_table(page) for page in pages)


def test_trailing_ideographic_space_is_left_out_of_right_alignment():
    page = layout_document(HwpDocument.open(CORPUS.parent / "public" / "kr_156369107_189358975.hwp"))[0]
    glyphs = page_glyph_table(page)
    chars = "".join(char for char, _, _ in glyphs)
    plain = glyphs[chars.index("101.27")][1]
    padded = glyphs[chars.index("101.73")][1]
    # 정답 1쪽(비트맵 칸): 폭 3128인 이웃 칸의 「101.27」과 전각 공백으로 끝나는 「101.73」이 같은 오른쪽 끝에 맞는다.
    assert padded - plain == pytest.approx(31.28, abs=0.2)


def _nth_table(document: HwpDocument, number: int):
    """문서 차례로 number번째(1부터) 표 CTRL_HEADER 노드."""
    pending = [node for stream in document.sections for node in stream.nodes]
    found = 0
    while pending:
        node = pending.pop(0)
        if node.tag == tags.CTRL_HEADER and any(child.tag == tags.TABLE for child in node.children):
            found += 1
            if found == number:
                return node
        pending[:0] = node.children
    raise LookupError(number)


def test_column_narrower_than_its_cell_pushes_later_boundaries():
    # 표 열 경계가 셀 폭보다 좁게 풀리면 그 경계를 끝나는 셀들의 시작 + 폭 가운데 최댓값으로 늘린다.
    # 2행 세 칸 셀(31209)이 오른쪽 끝을 45075로 먼저 정해도 4~9행 마지막 열 셀(19344)은 줄지 않는다.
    bounds = [0.0, 5322.0, 13866.0, 21261.0, 26297.0, 45075.0]
    spans = [(0, 5, 45075), (0, 2, 13866), (2, 3, 31209), (0, 1, 5322), (1, 2, 15939), (3, 1, 5036), (4, 1, 19344)]
    assert _widen_short_spans(bounds, spans) == [0.0, 5322.0, 13866.0, 21261.0, 26297.0, 45641.0]
    # 안쪽 경계도 늘린다: 두 칸 셀(250)이 경계 1~3 사이(200)보다 넓으면 경계 3이 50 밀리고 앞 경계는 그대로다.
    assert _widen_short_spans([0.0, 100.0, 200.0, 300.0], [(1, 2, 250), (2, 1, 100)]) == [0.0, 100.0, 200.0, 350.0]
    # 늘린 경계 뒤에서도 여유가 있던 경계는 밀지 않는다
    # (law_17337787 표 1: 뒤를 모두 밀면 오른쪽 끝이 48333, 정답 48105).
    assert _widen_short_spans([0.0, 100.0, 200.0], [(0, 1, 150), (1, 1, 50), (0, 2, 200)]) == [0.0, 150.0, 200.0]
    # 모자라지 않으면 그대로 둔다.
    assert _widen_short_spans([0.0, 100.0, 300.0], [(0, 1, 100), (0, 2, 250)]) == [0.0, 100.0, 300.0]


def test_boundary_without_ending_cell_keeps_distance_from_previous():
    # 경계 2에서 끝나는 셀이 없다. 경계 1이 100에서 150으로 늘면 경계 2도 앞 경계와의 거리(20)를 지켜 170이 된다.
    # 저장값 120을 그대로 두면 경계 2가 경계 1보다 왼쪽에 와서 열 폭이 음수가 된다.
    assert _widen_short_spans([0.0, 100.0, 120.0, 300.0], [(0, 1, 150), (1, 2, 200)]) == [0.0, 150.0, 170.0, 350.0]


def test_short_rows_widen_to_table_width_and_logo_is_not_clipped():
    # kr_156489671 1쪽 첫 표: 표 머리 폭 45641, 4~9행 셀 폭 합 45641, 0~3행 45075(마지막 열 18778).
    # 정답 PDF는 모든 행의 오른쪽 선을 527.0pt에 긋고(왼쪽 70.88pt, 표 폭이 PDF에서 0.06% 줄어 456.12pt),
    # 1행 로고(폭 79.22pt)를 447.84~527.0pt에 자르지 않고 그린다.
    path = CORPUS.parent / "public" / "kr_156489671_196610436.hwp"
    document = HwpDocument.open(path)
    grid = table_grid(_nth_table(document, 1))
    assert grid is not None and grid.col_x[-1] == 45641.0
    page = layout_document(document)[0]
    boxes = [box for _, box in page.cell_boxes if box[1] < 32000]
    rights = {round(x + width) for x, _, width, _ in boxes}
    assert rights == {7086 + 5322, 7086 + 13866, 7086 + 21261, 7086 + 26297, 7086 + 45641}
    assert max(rights) / 100 == pytest.approx(527.0, abs=0.3)
    logo = [item for item in page.items if isinstance(item, Image) and item.y < 10000]
    assert len(logo) == 1
    assert (logo[0].width, logo[0].crop) == (7922.0, None)
    assert logo[0].x + logo[0].width <= 7086 + 45641
    svg = page_to_svg(page)
    assert re.search(r'<image x="448\.04" y="71\.85" width="79\.22" height="28\.5"', svg)


def test_inner_column_boundary_follows_wider_two_column_cell():
    # law_18453497 표 2: 오른쪽 끝(46981)에서 거꾸로 풀면 9~10열 두 칸 셀(12043)이 11862로 줄어든다.
    # 정답 PDF는 11열 경계를 503.97pt(44621)에, 오른쪽 선을 529.4pt(47162, 표 머리 폭)에 긋는다.
    document = HwpDocument.open(CORPUS.parent / "public" / "law_18453497.hwp")
    grid = table_grid(_nth_table(document, 2))
    assert grid is not None
    assert grid.col_x[9:] == [32580.0, 38601.0, 44623.0, 47162.0]


def test_widened_column_does_not_push_boundaries_that_had_room():
    # law_17337787 표 1: 행별 셀 폭 합은 18행 48086, 19·20행 48105, 21행 48031이고 나머지 행(0~17·22행)은
    # 47803이다(18·19행은 각 행이 25열에 걸친 셀 하나). 정답 PDF는 오른쪽 선을
    # 538.87pt(표 머리 폭 48105)에, 20행 경계를 457.67·478.9pt(39987·42110)에, 21행 경계를 460.43·473.51·531.79pt
    # (40267·41570·47400)에 긋는다.
    document = HwpDocument.open(CORPUS.parent / "public" / "law_17337787.hwp")
    grid = table_grid(_nth_table(document, 1))
    assert grid is not None
    assert grid.col_x[20:] == [39987.0, 40267.0, 41570.0, 42110.0, 47400.0, 48105.0]
