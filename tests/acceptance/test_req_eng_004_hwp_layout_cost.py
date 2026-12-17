"""REQ-ENG-004: 조판이 입력 크기의 제곱으로 도는 hwp5 입력은 조판 전에 LIMIT_EXCEEDED로 끝난다.

hwpx와 같은 상한(engines/limits.py)을 쓴다. 표본은 hwpx 시험의 XML을 hwpx 엔진의 레코드 합성기로 hwp5 레코드로 옮겨 만든다.
"""

import json
import re
import time
from collections.abc import Callable
from dataclasses import replace

import pytest
from external_inputs import corpus_root
from hwp_core.ole_builder import build_ole, deflate, file_header
from starlette.testclient import TestClient
from test_req_eng_013_hwpx_pages import header_xml, hwpx_bytes, section_xml

import docengine.engines.hwpx.hwp_document as hwpx_records
from docengine.engines.hwp import convert
from docengine.engines.hwp.binary import HwpDocument, tags
from docengine.engines.hwp.binary.document import decode_stream
from docengine.engines.hwp.binary.models.controls import CellListHeader
from docengine.engines.hwpx.document import open_hwpx, read_source
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode
from docengine.server import ServerConfig, create_app

#: 서버 기본 시간 상한(300초)의 1/10. 0.0.7에서 30초를 넘던 입력이 이 안에 끝나야 한다(계약 C5-1).
WITHIN_SECONDS = 30.0
#: 여러 상한을 시험에서 다 풀어 둘 값.
UNLIMITED = 1 << 62


def hwp5_bytes(hwpx: bytes, edit_section: Callable[[bytes], bytes] | None = None) -> bytes:
    """hwpx를 레코드로 옮긴 압축 hwp5 파일. 합성기의 비용 상한은 풀고, edit_section으로 구역 레코드를 고칠 수 있다."""
    guard = LimitGuard(replace(DEFAULT_LIMITS[FormatCode.HWPX], max_seconds=UNLIMITED))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(hwpx_records, "HWPX_LAYOUT_MAX_ROW_SPAN_COST", UNLIMITED)
        patch.setattr(hwpx_records, "HWPX_LAYOUT_MAX_CONTROL_COST", UNLIMITED)
        with open_hwpx(hwpx, guard) as archive:
            synthesized = hwpx_records.synthesize(archive, guard, read_source(archive, guard))
    raw = synthesized.document.container.raw_streams
    streams = {name: raw[name] for name in list(raw)}
    if edit_section is not None:
        streams["BodyText/Section0"] = edit_section(streams["BodyText/Section0"])
    version = synthesized.document.header.version
    compressed = {name: deflate(data) for name, data in streams.items() if name != "FileHeader"}
    return build_ole({"FileHeader": file_header(flags=0x01, version=version), **compressed})


def paragraph(inner: str) -> str:
    return f'<hp:p id="1" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0">{inner}</hp:run></hp:p>'


def one_cell_table(row_count: int = 1, row_span: int = 1) -> str:
    empty_rows = "<hp:tr/>" * (row_count - 1)
    return (
        f'<hp:tbl id="1" rowCnt="{row_count}" colCnt="1" cellSpacing="0" borderFillIDRef="1" pageBreak="CELL">'
        '<hp:sz width="42000" height="1000" widthRelTo="ABSOLUTE" heightRelTo="ABSOLUTE"/>'
        '<hp:pos treatAsChar="0" flowWithText="1" vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT"/>'
        f'<hp:tr><hp:tc borderFillIDRef="1"><hp:subList>{paragraph("<hp:t>칸</hp:t>")}</hp:subList>'
        f'<hp:cellAddr colAddr="0" rowAddr="0"/><hp:cellSpan colSpan="1" rowSpan="{row_span}"/>'
        '<hp:cellSz width="42000" height="1000"/><hp:cellMargin left="141" right="141" top="141" bottom="141"/>'
        f"</hp:tc></hp:tr>{empty_rows}</hp:tbl>"
    )


def large_letters(points: int, count: int) -> bytes:
    header = header_xml().replace('height="1000"', f'height="{points * 100}"')
    return hwp5_bytes(hwpx_bytes(section_xml("<hp:t>" + "가" * count + "</hp:t>"), header))


def tables_in_one_paragraph(count: int) -> bytes:
    # 첫 문단의 컨트롤 2개(구역 정의, 단 정의)와 둘째 문단의 표 count개: 컨트롤 비용 = 2² + count²
    return hwp5_bytes(hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>", paragraph(one_cell_table() * count))))


def first_paragraph_and_empty_paragraphs(count: int) -> bytes:
    return hwp5_bytes(
        hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>")), lambda section: section + empty_paragraph_records(count)
    )


def empty_paragraph_records(count: int) -> bytes:
    """빈 문단(문단 머리·글자 모양) count개의 레코드. 같은 바이트가 되풀이되어 압축하면 아주 작아진다."""
    header = bytes.fromhex("010000000000000000000000010000000000000000000000")
    shape = bytes(8)

    def record(tag: int, payload: bytes) -> bytes:
        return (tag | len(payload) << 20).to_bytes(4, "little") + payload

    return (record(tags.PARA_HEADER, header) + record(tags.PARA_CHAR_SHAPE, shape)) * count


def server_convert(hwp: bytes) -> tuple[int, dict, float]:
    with TestClient(create_app(ServerConfig(max_active=1))) as client:
        started = time.monotonic()
        response = client.post("/v1/convert", files={"file": ("a.hwp", hwp)}, data={"outputs": "package"})
        seconds = time.monotonic() - started
    body = json.loads(response.content) if response.status_code != 200 else {}
    return response.status_code, body, seconds


# --- 0.0.7에서 30초를 넘던 입력(서버, 작업자 1개) -----------------------------------------------------------


def test_hwp5_table_whose_row_span_cost_is_over_the_limit_ends_with_limit_exceeded_within_a_tenth_of_the_timeout() -> (
    None
):
    # 칸 하나가 32,000행을 병합한다: 행 병합 비용 = 31,999 × 32,000 = 1,023,968,000 > 10억
    status, body, seconds = server_convert(hwp5_bytes(hwpx_bytes(section_xml(one_cell_table(32_000, 32_000)))))

    assert (status, body.get("error")) == (422, "LIMIT_EXCEEDED")
    assert "행 병합 비용(1,023,968,000)" in body["message"]
    assert seconds < WITHIN_SECONDS


def test_hwp5_paragraph_with_thousands_of_controls_ends_with_limit_exceeded_within_a_tenth_of_the_timeout() -> None:
    status, body, seconds = server_convert(tables_in_one_paragraph(4_000))

    assert (status, body.get("error")) == (422, "LIMIT_EXCEEDED")
    assert "컨트롤 수의 제곱 합(16,000,004)" in body["message"]
    assert seconds < WITHIN_SECONDS


def test_hwp5_very_large_letters_end_with_limit_exceeded_within_a_tenth_of_the_timeout() -> None:
    # 4,096pt 글자 400자: 넓이 초과분 = 400 × ((4096 / 20)² - 1) = 16,776,816 > 300만
    status, body, seconds = server_convert(large_letters(4096, 400))

    assert (status, body.get("error")) == (422, "LIMIT_EXCEEDED")
    assert "큰 글자의 넓이 초과분(16,776,816자)" in body["message"]
    assert seconds < WITHIN_SECONDS


def test_hwp5_small_file_that_expands_to_many_records_ends_with_limit_exceeded_within_a_tenth_of_the_timeout() -> None:
    hwp = first_paragraph_and_empty_paragraphs(100_000)

    status, body, seconds = server_convert(hwp)

    assert len(hwp) < 64 << 10
    assert (status, body.get("error")) == (422, "LIMIT_EXCEEDED")
    assert re.search(r"BodyText/Section0 스트림의 압축비\(\d+\.\d배", body["message"])
    assert seconds < WITHIN_SECONDS


# --- 상한 경계(엔진, 이 프로세스) ------------------------------------------------------------------------------


def cost_excess(hwp: bytes) -> str:
    # 0.0.7에 없는 모듈이라 쓰는 시험에서만 불러온다. 서버 시험은 0.0.7에서 import 오류가 아닌 단언으로 실패해야 한다.
    from docengine.engines.hwp.layout_cost import layout_cost_excess

    return layout_cost_excess(HwpDocument.open(hwp))


def converted(hwp: bytes) -> int:
    pages: list[object] = []
    convert(hwp, emit_page=pages.append, ocr_images=False)
    return len(pages)


def limit_exceeded_message(hwp: bytes) -> str:
    with pytest.raises(ParseError) as raised:
        convert(hwp, ocr_images=False)
    assert raised.value.code is ErrorCode.LIMIT_EXCEEDED
    return raised.value.message


def table_with_one_cell_over_four_rows() -> bytes:
    # 칸 하나가 4행을 병합하고 나머지 3행은 비어 있다. 행 병합 비용 = (4 - 1) × 4행 = 12
    return hwp5_bytes(hwpx_bytes(section_xml(one_cell_table(4, 4))))


def test_hwp5_row_spans_at_the_row_span_cost_limit_are_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_ROW_SPAN_COST", 12)

    assert converted(table_with_one_cell_over_four_rows()) == 1


def test_hwp5_row_spans_over_the_row_span_cost_limit_end_with_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_ROW_SPAN_COST", 11)

    message = limit_exceeded_message(table_with_one_cell_over_four_rows())

    assert message == "hwp5 문서를 조판하지 않는다: 표의 행 병합 비용(12)이 상한(11)을 넘는다"


def cell_row_span_set_to(row_span: int) -> Callable[[bytes], bytes]:
    """hwpx 합성기는 병합 수를 격자 안으로 자르므로, 칸 레코드를 다시 써서 hwp5 파일에 격자 밖 병합 수를 적는다."""

    def edit(section: bytes) -> bytes:
        stream = decode_stream("BodyText/Section0", section)
        for node in stream.walk():
            if isinstance(node.model, CellListHeader):
                node.model.values["row_span"] = row_span
        return stream.to_bytes()

    return edit


def test_hwp5_row_span_cost_counts_the_rows_the_layout_grid_grows_to(monkeypatch: pytest.MonkeyPatch) -> None:
    # 표는 1행이라고 적혀 있지만 칸이 5행을 병합해 조판 격자가 5행이 된다: (5 - 1) × 5행 = 20
    hwp = hwp5_bytes(hwpx_bytes(section_xml(one_cell_table())), cell_row_span_set_to(5))
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_ROW_SPAN_COST", 19)

    assert "행 병합 비용(20)" in limit_exceeded_message(hwp)


def test_hwp5_controls_at_the_control_cost_limit_are_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CONTROL_COST", 13)

    assert converted(tables_in_one_paragraph(3)) == 1


def test_hwp5_controls_over_the_control_cost_limit_end_with_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CONTROL_COST", 12)

    message = limit_exceeded_message(tables_in_one_paragraph(3))

    assert message == "hwp5 문서를 조판하지 않는다: 한 문단에 든 컨트롤 수의 제곱 합(13)이 상한(12)을 넘는다"


def test_hwp5_letters_up_to_20pt_add_no_large_letter_area(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 0)

    assert cost_excess(large_letters(20, 1_000)) == ""


def test_hwp5_letters_over_20pt_count_their_area_over_one_letter(monkeypatch: pytest.MonkeyPatch) -> None:
    # 40pt 글자 3자: 넓이 초과분 = 3 × ((40 / 20)² - 1) = 9
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 8)

    message = limit_exceeded_message(large_letters(40, 3))

    assert message == "hwp5 문서를 조판하지 않는다: 20pt보다 큰 글자의 넓이 초과분(9자)이 상한(8자)을 넘는다"


def test_hwp5_large_letter_area_at_the_limit_is_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 9)

    assert converted(large_letters(40, 3)) == 1


def test_hwp5_stream_at_the_compression_ratio_limit_is_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    hwp = first_paragraph_and_empty_paragraphs(100_000)
    ratio = _section_ratio(hwp)
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.DEFAULT_MAX_ZIP_RATIO", ratio)

    assert cost_excess(hwp) == ""


def test_hwp5_stream_under_one_mib_is_not_held_to_the_compression_ratio_limit() -> None:
    hwp = first_paragraph_and_empty_paragraphs(20_000)

    assert _section_ratio(hwp) > 300
    assert cost_excess(hwp) == ""


def _section_ratio(hwp: bytes) -> float:
    container = HwpDocument.open(hwp).container
    name = "BodyText/Section0"
    return len(container.record_stream(name)) / len(container.raw_streams[name])


# --- 실제 문서 ------------------------------------------------------------------------------------------------

#: H1 548건에서 행 병합 비용(task2287, 1,819,422), 컨트롤 비용(3-09월 교육 통합 2022, 13,342), 압축비(issue2063, 9.0배)가
#: 가장 큰 문서. 측정 기록은 docs/mission/hwpcap21.md에 있다.
LARGEST_COST_DOCUMENTS = (
    "oss/rhwp/task2287__1342000_edu_curriculum_map.hwp",
    "oss/rhwp/issue2063_huge_cellbreak_table.hwp",
)


@pytest.mark.corpus
@pytest.mark.parametrize("location", LARGEST_COST_DOCUMENTS)
def test_real_hwp5_documents_with_the_largest_costs_are_under_every_limit(location: str) -> None:
    assert cost_excess((corpus_root() / location).read_bytes()) == ""
