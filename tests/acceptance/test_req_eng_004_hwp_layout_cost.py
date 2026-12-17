"""REQ-ENG-004: 조판이나 쪽 깨짐 신호가 입력 크기의 제곱으로 도는 hwp5 입력은 그 계산 전에 LIMIT_EXCEEDED로 끝난다.

hwpx와 같은 상한(engines/limits.py)을 쓴다. 표본은 hwpx 시험의 XML을 hwpx 엔진의 레코드 합성기로 hwp5 레코드로 옮겨 만든다.
"""

import io
import json
import random
import re
import struct
import tarfile
import time
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from types import SimpleNamespace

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
from docengine.engines.hwp.binary.models.paragraph import ParaText
from docengine.engines.hwp.binary.record import Record, RecordStream, parse_records
from docengine.engines.hwpx.document import open_hwpx, read_source
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard
from docengine.errors import ErrorCode, ParseError
from docengine.model import FontClass, FormatCode, GlyphRun
from docengine.server import ServerConfig, create_app

#: 서버 기본 시간 상한(300초)의 1/10. 0.0.7에서 30초를 넘던 입력이 이 안에 끝나야 한다(계약 C5-1).
WITHIN_SECONDS = 30.0
#: 여러 상한을 시험에서 다 풀어 둘 값.
UNLIMITED = 1 << 62


def hwp5_bytes(
    hwpx: bytes,
    edit_section: Callable[[bytes], bytes] | None = None,
    edit_streams: Callable[[dict[str, bytes]], None] | None = None,
) -> bytes:
    """hwpx를 레코드로 옮긴 압축 hwp5 파일. 합성기의 비용 상한은 풀고, 구역 레코드나 스트림 묶음을 고칠 수 있다."""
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
    if edit_streams is not None:
        edit_streams(streams)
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


def large_letters(points: int, count: int, edit_section: Callable[[bytes], bytes] | None = None) -> bytes:
    header = header_xml().replace('height="1000"', f'height="{points * 100}"')
    return hwp5_bytes(hwpx_bytes(section_xml("<hp:t>" + "가" * count + "</hp:t>"), header), edit_section)


def header_with_a_second_char_shape(points: int) -> str:
    """글자 모양 0(10pt) 뒤에 글자 모양 1(points)을 더한 header.xml."""
    header = header_xml()
    first = header[header.index("<hh:charPr ") : header.index("</hh:charPr>") + len("</hh:charPr>")]
    second = first.replace('id="0"', 'id="1"').replace('height="1000"', f'height="{points * 100}"')
    return header.replace(first, first + second).replace(
        '<hh:charProperties itemCnt="1">', '<hh:charProperties itemCnt="2">'
    )


def edit_records(edit: Callable[[list[Record]], None]) -> Callable[[bytes], bytes]:
    """구역 레코드 목록을 고치는 함수를 구역 바이트를 고치는 함수로 바꾼다."""

    def edit_section(section: bytes) -> bytes:
        records = parse_records(section).records
        edit(records)
        return RecordStream(records).to_bytes()

    return edit_section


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


def test_hwp5_document_whose_stream_and_total_ratios_are_at_the_limit_is_laid_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hwp = first_paragraph_and_empty_paragraphs(100_000)
    largest = max(_document_ratio(hwp), _document_ratio(hwp, ["BodyText/Section0"]))
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.DEFAULT_MAX_ZIP_RATIO", largest)

    assert cost_excess(hwp) == ""


def test_hwp5_document_under_one_mib_is_not_held_to_the_compression_ratio_limit() -> None:
    hwp = first_paragraph_and_empty_paragraphs(20_000)

    assert _document_ratio(hwp) > 300
    assert cost_excess(hwp) == ""


def test_hwp5_compression_ratio_counts_sections_split_under_one_mib_together() -> None:
    # 구역 셋이 각각 1MiB 아래(빈 문단 15,000개, 약 0.6MB)로 풀리지만 합은 1MiB를 넘는다
    def add_sections(streams: dict[str, bytes]) -> None:
        for number in (1, 2, 3):
            streams[f"BodyText/Section{number}"] = empty_paragraph_records(15_000)

    hwp = hwp5_bytes(hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>")), edit_streams=add_sections)

    assert re.fullmatch(r"DocInfo·구역 스트림의 압축비\(\d+\.\d배, .*\)가 상한 300배를 넘는다", cost_excess(hwp))


def test_hwp5_compression_ratio_of_one_section_is_checked_even_when_other_streams_dilute_the_total() -> None:
    # 구역 0(약 336배)에 압축되지 않는 64KB 구역을 더해 전체 합을 300배 아래로 낮춰도 구역 0만으로 상한을 넘는다
    noise = random.Random(0).randbytes(64 << 10)

    def add_noise(streams: dict[str, bytes]) -> None:
        streams["BodyText/Section1"] = Record(_UNKNOWN_TAG, 0, noise).header_bytes() + noise

    hwp = hwp5_bytes(
        hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>")),
        lambda section: section + empty_paragraph_records(100_000),
        add_noise,
    )

    assert _document_ratio(hwp) < 300
    assert re.fullmatch(r"BodyText/Section0 스트림의 압축비\(\d+\.\d배, .*\)가 상한 300배를 넘는다", cost_excess(hwp))


#: 레코드 모델이 없는 태그. 압축되지 않는 바이트를 담는 데만 쓴다.
_UNKNOWN_TAG = 0x3F0


def _document_ratio(hwp: bytes, only: list[str] | None = None) -> Fraction:
    """풀린 바이트 합 ÷ 저장 바이트 합(only가 없으면 DocInfo·구역 스트림 전체). 상한과 정확히 비교하려고 분수로 둔다."""
    document = HwpDocument.open(hwp)
    names = only or [stream.name for stream in document.record_streams]
    container = document.container
    return Fraction(
        sum(len(container.record_stream(name)) for name in names),
        sum(len(container.raw_streams[name]) for name in names),
    )


# --- 조판이 읽는 대로 센다(검토에서 찾은 우회) -------------------------------------------------------------------

#: 문서에 없는 글자 모양 번호. 비용을 셀 때는 넓이 0이고, 조판까지 가면 색인 오류로 끝난다(비용 계산만 본다).
MISSING_SHAPE = 99


def _insert_after_first(tag: int, record: Record) -> Callable[[list[Record]], None]:
    def edit(records: list[Record]) -> None:
        index = next(i for i, existing in enumerate(records) if existing.tag == tag)
        records.insert(index + 1, replace(record, level=records[index].level))

    return edit


def test_hwp5_letters_follow_the_first_char_shape_record_of_a_paragraph_like_the_layout() -> None:
    # 조판은 문단의 첫 PARA_CHAR_SHAPE만 읽는다. 뒤에 덧붙인 글자 모양 구간은 비용을 줄이지 못한다
    extra = Record(tags.PARA_CHAR_SHAPE, 0, struct.pack("<II", 0, MISSING_SHAPE))
    hwp = large_letters(4096, 400, edit_records(_insert_after_first(tags.PARA_CHAR_SHAPE, extra)))

    assert "넓이 초과분(16,776,816자)" in cost_excess(hwp)


def test_hwp5_letters_follow_the_first_text_record_of_a_paragraph_like_the_layout() -> None:
    hwp = large_letters(4096, 400, edit_records(_insert_after_first(tags.PARA_TEXT, Record(tags.PARA_TEXT, 0, b""))))

    assert "넓이 초과분(16,776,816자)" in cost_excess(hwp)


def test_hwp5_letters_after_characters_outside_the_bmp_take_two_positions_like_the_layout() -> None:
    # 이모지(대리 쌍)는 글자 모양 구간 위치를 두 칸 차지한다. 4,096pt 구간이 「가」 400자부터 시작한다
    text = "😀" * 5_500 + "가" * 400

    def shape_runs_from_first_hangul(records: list[Record]) -> None:
        text_index = next(i for i, record in enumerate(records) if record.tag == tags.PARA_TEXT)
        decoded = decode_stream("BodyText/Section0", RecordStream(records).to_bytes()).model(text_index)
        assert isinstance(decoded, ParaText)
        start = next(position for position, item in decoded.positioned() if item == "가")
        shape_index = next(i for i, record in enumerate(records) if record.tag == tags.PARA_CHAR_SHAPE)
        runs = struct.pack("<IIII", 0, MISSING_SHAPE, start, 0)
        records[shape_index] = replace(records[shape_index], payload=runs)

    header = header_xml().replace('height="1000"', 'height="409600"')
    hwp = hwp5_bytes(
        hwpx_bytes(section_xml(f"<hp:t>{text}</hp:t>"), header), edit_records(shape_runs_from_first_hangul)
    )

    assert "넓이 초과분(16,776,816자)" in cost_excess(hwp)


def test_hwp5_negative_letter_size_adds_no_large_letter_area(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 0)

    assert cost_excess(large_letters(-1000, 3)) == ""


def _truncate_first(stream_name: str, tag: int, size: int) -> Callable[[dict[str, bytes]], None]:
    def edit(streams: dict[str, bytes]) -> None:
        records = parse_records(streams[stream_name]).records
        index = next(i for i, record in enumerate(records) if record.tag == tag)
        records[index] = replace(records[index], payload=records[index].payload[:size])
        streams[stream_name] = RecordStream(records).to_bytes()

    return edit


@pytest.mark.parametrize(
    ("stream_name", "tag", "size"),
    [
        ("DocInfo", tags.CHAR_SHAPE, 10),
        ("BodyText/Section0", tags.TABLE, 4),
        ("BodyText/Section0", tags.LIST_HEADER, 10),
    ],
    ids=["char_shape", "table", "cell"],
)
def test_hwp5_truncated_records_are_left_to_the_layout_without_failing_the_cost_check(
    stream_name: str, tag: int, size: int
) -> None:
    # 잘린 필드는 None이다. 비용 계산은 세지 않고 넘어가고, 그 문서는 0.0.7처럼 조판에서 ENGINE_CRASH로 끝난다
    hwp = hwp5_bytes(hwpx_bytes(section_xml(one_cell_table())), edit_streams=_truncate_first(stream_name, tag, size))

    assert cost_excess(hwp) == ""


# --- 조판 뒤 쪽에 그린 글자 ------------------------------------------------------------------------------------


def header_repeated_over_pages(pages: int) -> bytes:
    # 머리말에 4,096pt 글자 60자(조판 전 넓이 초과분 2,516,516 < 300만)를 두고 쪽 나누기 문단으로 쪽을 늘린다
    header_control = (
        '<hp:ctrl><hp:header id="1" applyPageType="BOTH"><hp:subList id="" textDirection="HORIZONTAL" '
        'lineWrap="BREAK" vertAlign="TOP" linkListIDRef="0" linkListNextIDRef="0" textWidth="42520" textHeight="0">'
        '<hp:p id="0" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="1"><hp:t>'
        + "가" * 60
        + "</hp:t></hp:run></hp:p></hp:subList></hp:header></hp:ctrl>"
    )
    breaks = "".join(
        f'<hp:p id="{number}" paraPrIDRef="0" styleIDRef="0" pageBreak="1"><hp:run charPrIDRef="0">'
        f"<hp:t>쪽 {number}</hp:t></hp:run></hp:p>"
        for number in range(1, pages)
    )
    section = section_xml(header_control + "<hp:t>첫 쪽</hp:t>", breaks)
    return hwp5_bytes(hwpx_bytes(section, header_with_a_second_char_shape(4096)))


def package_error(body: bytes) -> dict:
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:") as archive:
        last = archive.getmembers()[-1]
        assert last.name == "error.json", f"패키지가 오류 없이 끝났다: {last.name}"
        return dict(json.loads(archive.extractfile(last).read()))  # type: ignore[union-attr]


def test_hwp5_large_letters_repeated_in_the_header_end_with_limit_exceeded_before_the_breakage_signals() -> None:
    hwp = header_repeated_over_pages(100)
    assert cost_excess(hwp) == ""

    with TestClient(create_app(ServerConfig(max_active=1))) as client:
        started = time.monotonic()
        response = client.post("/v1/convert", files={"file": ("a.hwp", hwp)}, data={"outputs": "package"})
        seconds = time.monotonic() - started

    error = package_error(response.content)
    assert (response.status_code, error["error"]) == (200, "LIMIT_EXCEEDED")
    assert "쪽에 그린 20pt보다 큰 글자의 넓이 초과분" in error["message"]
    assert seconds < WITHIN_SECONDS


def test_hwp5_drawn_large_letter_area_at_the_limit_is_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwp.engine.layout_cost_excess", lambda document: "")
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 9)

    assert converted(large_letters(40, 3)) == 1


def test_hwp5_drawn_large_letters_over_the_limit_end_with_limit_exceeded(monkeypatch: pytest.MonkeyPatch) -> None:
    # 조판 전 검사가 놓친 큰 글자도 쪽에 그린 크기로 다시 센다: 40pt 글자 3자 = 9
    monkeypatch.setattr("docengine.engines.hwp.engine.layout_cost_excess", lambda document: "")
    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 8)

    message = limit_exceeded_message(large_letters(40, 3))

    assert message == (
        "hwp5 문서의 쪽 깨짐 신호를 계산하지 않는다: 쪽에 그린 20pt보다 큰 글자의 넓이 초과분(9자)이 상한(8자)을 넘는다"
    )


def glyph_run(text: str, size: float, rotation: float = 0.0, invisible: bool = False) -> GlyphRun:
    return GlyphRun(
        id="g", element="e", text=text, x=tuple(float(i) for i in range(len(text))), baseline_y=100.0,
        font_name="바탕", font_class=FontClass.SERIF, size=size, bold=False, italic=False, color="#000000",
        width_ratio=100.0, letter_spacing=0.0, rotation=rotation, invisible=invisible,
    )  # fmt: skip


def test_hwp5_drawn_letters_skip_spaces_rotated_and_invisible_letters_like_the_breakage_signals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # hwp5 조판은 공백을 그리지 않지만, 쪽 깨짐 신호처럼 공백·돌린 글자·그리지 않는 OCR 글자를 빼고 센다: 40pt 「가가」 = 2 × 3
    from docengine.engines.hwp.layout_cost import DrawnLetterArea

    monkeypatch.setattr("docengine.engines.hwp.layout_cost.HWPX_LAYOUT_MAX_CHARS", 5)
    runs = (glyph_run("가 가", 40.0), glyph_run("가가", 40.0, rotation=90.0), glyph_run("가가", 40.0, invisible=True))
    drawn = DrawnLetterArea()

    message = drawn.add(SimpleNamespace(items=runs))  # type: ignore[arg-type]

    assert message == "쪽에 그린 20pt보다 큰 글자의 넓이 초과분(6자)이 상한(5자)을 넘는다"


# --- 실제 문서 ------------------------------------------------------------------------------------------------

#: H1 548건에서 행 병합 비용(task2287), 문서 압축비(issue2063), 큰 글자 넓이 초과분(2025 행정업무운영 편람)이 가장 큰 문서.
#: 컨트롤 비용이 가장 큰 sample_hwp__big_file은 여는 데만 수 초가 걸려 넣지 않았다. 측정 기록은 docs/mission/hwpcap21.md에 있다.
LARGEST_COST_DOCUMENTS = (
    "oss/rhwp/task2287__1342000_edu_curriculum_map.hwp",
    "oss/rhwp/issue2063_huge_cellbreak_table.hwp",
    "oss/rhwp/2025 행정업무운영 편람(최종).hwp",
)


@pytest.mark.corpus
@pytest.mark.parametrize("location", LARGEST_COST_DOCUMENTS)
def test_real_hwp5_documents_with_the_largest_costs_are_under_every_limit(location: str) -> None:
    assert cost_excess((corpus_root() / location).read_bytes()) == ""
