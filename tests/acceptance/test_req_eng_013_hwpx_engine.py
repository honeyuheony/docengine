"""회사 리뷰 D3·D16: hwpx 엔진은 기본 등록부에 있고, 폭탄은 변환 프로세스 메모리 상한이 LIMIT_EXCEEDED로 끝낸다.
엔진 단위 시험은 시험 전용 등록부로 읽어 문서 모델과 풀린 크기·기록 수 상한을 지킨다."""

import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from external_inputs import corpus_root
from memory_bombs import hwpx_long_section_number, limit_outer_address_space

from docengine import api
from docengine.engines import REGISTRY, EngineOptions, EngineRegistry, Limits, run
from docengine.engines.hwpx import HwpxEngine
from docengine.engines.limits import DEFAULT_LIMITS
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import Canonical, FormatCode, Kind, iter_all_elements

HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
PAIR_DIR = "_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures"


SECTION = (
    f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}"><hp:p><hp:run><hp:t>머리 문단</hp:t>'
    '<hp:tbl rowCnt="2" colCnt="2"><hp:tr>'
    '<hp:tc header="1"><hp:cellAddr colAddr="0" rowAddr="0"/><hp:cellSpan colSpan="2" rowSpan="1"/>'
    "<hp:subList><hp:p><hp:run><hp:t>합친 머리</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr><hp:tr>"
    '<hp:tc><hp:cellAddr colAddr="0" rowAddr="1"/><hp:subList><hp:p><hp:run><hp:t>가</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
    '<hp:tc><hp:cellAddr colAddr="1" rowAddr="1"/><hp:subList><hp:p><hp:run><hp:t>나</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
    "</hp:tr></hp:tbl></hp:run></hp:p></hs:sec>"
)  # fmt: skip


def hwpx_bytes(section_xml: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/content.hpf", "<opf:package xmlns:opf='http://www.idpf.org/2007/opf/'/>")
        archive.writestr("Contents/section0.xml", section_xml)
        archive.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
    return buffer.getvalue()


def read_unregistered(data: bytes, options: EngineOptions | None = None) -> Canonical:
    registry = EngineRegistry()
    registry.register(HwpxEngine())
    return run(data, "a.hwpx", options, registry).result()


def test_d3_hwpx_is_registered_so_parse_reads_it(tmp_path: Path) -> None:
    assert FormatCode.HWPX in REGISTRY.registered_formats()
    canonical = api.parse(hwpx_bytes(SECTION), "a.hwpx")
    assert canonical.metadata.format is FormatCode.HWPX
    assert next(e.text for e in iter_all_elements(canonical.document) if e.text) == "머리 문단"
    bomb = tmp_path / "bomb.hwpx"
    bomb.write_bytes(hwpx_long_section_number())
    done = subprocess.run(
        [sys.executable, "-m", "docengine.cli", "parse", str(bomb), "-o", str(tmp_path / "bomb.json")],
        check=False, capture_output=True, text=True, timeout=600, preexec_fn=limit_outer_address_space,
    )  # fmt: skip
    assert done.returncode == 3
    assert json.loads(done.stderr.strip().splitlines()[-1])["code"] == "LIMIT_EXCEEDED"


def test_d3_unregistered_engine_returns_flow_document_model_with_no_page_warning() -> None:
    canonical = read_unregistered(hwpx_bytes(SECTION))
    assert canonical.metadata.format is FormatCode.HWPX
    assert canonical.pages == ()
    assert [warning.code for warning in canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    texts = [(e.id, e.kind, e.text) for e in iter_all_elements(canonical.document) if e.text]
    assert texts == [
        ("s0.p0", Kind.PARAGRAPH, "머리 문단"),
        ("s0.p0.c0/r0c0/p0", Kind.PARAGRAPH, "합친 머리"),
        ("s0.p0.c0/r1c0/p0", Kind.PARAGRAPH, "가"),
        ("s0.p0.c0/r1c1/p0", Kind.PARAGRAPH, "나"),
    ]


def test_d3_unregistered_engine_keeps_table_spans_and_header_in_markdown() -> None:
    markdown = api.to_markdown(read_unregistered(hwpx_bytes(SECTION)))
    assert '<th colspan="2">합친 머리</th>' in markdown
    assert "<td>가</td><td>나</td>" in markdown


@pytest.mark.corpus
def test_d3_unregistered_engine_reads_real_hwpx_like_its_hwp5_pair() -> None:
    pair = corpus_root() / PAIR_DIR
    hwpx = read_unregistered((pair / "table.hwpx").read_bytes())
    hwp5 = api.parse(pair / "table.hwp")
    assert [(e.id, e.kind, e.text) for e in iter_all_elements(hwpx.document)] == [
        (e.id, e.kind, e.text) for e in iter_all_elements(hwp5.document)
    ]


def test_d16_section_expanding_past_the_limit_is_limit_exceeded() -> None:
    padded = SECTION.replace("<hp:p>", "<hp:p>" + " " * (2 << 20), 1)
    data = hwpx_bytes(padded)
    assert len(data) < (1 << 20)
    limits = Limits(max_expanded_bytes=1 << 20, max_records=10_000_000, max_pages=100, max_seconds=60.0)
    with pytest.raises(ParseError) as info:
        read_unregistered(data, EngineOptions(limits=limits))
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


#: 등록하지 않은 HwpxEngine을 별도 프로세스의 시험 전용 등록부로 부른다.
UNREGISTERED_ENGINE = """
from docengine.engines import EngineRegistry, run
from docengine.engines.hwpx import HwpxEngine
registry = EngineRegistry()
registry.register(HwpxEngine())
"""
#: 별도 프로세스에서 폭탄을 읽어 결과 코드와 호출자·엔진 최대 RSS(MiB)를 JSON으로 낸다. pytest 프로세스의 다른 엔진 RSS가 섞이지 않게 한다.
BOMB_SCRIPT = """
import io, json, resource, sys, zipfile
from docengine.errors import ParseError
section = sys.argv[1] + "<hp:p><hp:run><hp:t>x</hp:t></hp:run></hp:p>" * 1_500_000 + "</hs:sec>"
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("mimetype", "application/hwp+zip")
    archive.writestr("Contents/content.hpf", "<opf:package xmlns:opf='http://www.idpf.org/2007/opf/'/>")
    archive.writestr("Contents/section0.xml", section)
    archive.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
data = buffer.getvalue()
try:
    run(data, "bomb.hwpx", registry=registry).result()
    code = "OK"
except ParseError as error:
    code = error.code.value
print(json.dumps({"code": code, "size": len(data), "caller": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
                  "engine": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024}))
"""
SECTION_START = f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}">'
#: TH-61: 문서 하나를 처리하는 프로세스의 최대 RSS 2GiB.
TH61_MIB = 2048
#: 상한이 깨져도 폭탄이 같은 기계의 다른 작업을 밀어내지 않게 하위 프로세스(엔진 프로세스에 물려줌)의 주소 공간을 약 3.3GiB로 묶는다.
#: 측정함(2026-11-13): 두 상한을 함께 채운 정상 입력도 이 상한 아래에서 OK로 읽힌다(호출자 최대 RSS 1,691MiB).
ADDRESS_SPACE_LIMIT = "import resource; resource.setrlimit(resource.RLIMIT_AS, (3_500_000 * 1024,) * 2)\n"


def test_d16_paragraph_bomb_is_limit_exceeded_within_th61_memory() -> None:
    done = subprocess.run(
        [sys.executable, "-c", ADDRESS_SPACE_LIMIT + UNREGISTERED_ENGINE + BOMB_SCRIPT, SECTION_START],
        capture_output=True, text=True, timeout=600, check=True,
    )  # fmt: skip
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["size"] < 300_000
    assert result["code"] == "LIMIT_EXCEEDED"
    assert result["engine"] < TH61_MIB
    assert result["caller"] < TH61_MIB


#: 모양별 폭탄을 조각으로 써서 만들고 별도 프로세스에서 읽어, 결과 코드·파일 크기·풀린 XML 바이트·호출자·엔진 최대 RSS(MiB)를 낸다.
SHAPE_BOMB_SCRIPT = """
import io, itertools, json, resource, sys, zipfile
from docengine.engines.limits import DEFAULT_LIMITS
from docengine.errors import ParseError
from docengine.model import FormatCode

LIMITS = DEFAULT_LIMITS[FormatCode.HWPX]
PARAGRAPH = ("<hp:p><hp:run><hp:t>" + "x" * 1000 + "</hp:t></hp:run></hp:p>").encode()
ASTRAL_PARAGRAPH = ("<hp:p><hp:run><hp:t>\\U0001F600" + "x" * 1000 + "</hp:t></hp:run></hp:p>").encode()


def nested_table(depth):
    xml = "<hp:p><hp:run><hp:t>x</hp:t></hp:run></hp:p>"
    for _ in range(depth):
        xml = ('<hp:p><hp:run><hp:tbl rowCnt="1" colCnt="1"><hp:tr><hp:tc><hp:cellAddr colAddr="0" rowAddr="0"/>'
               f"<hp:subList>{xml}</hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>")
    return xml.encode()


def pieces(shape):
    if shape == "attributes_30000x2000":
        element = ("<hp:x " + " ".join(f'a{i}="1"' for i in range(2000)) + "/>").encode()
        yield from (element for _ in range(30_000))
    elif shape == "attributes_10m_on_one_element":
        yield b"<hp:x"
        for start in range(0, 10_000_000, 100_000):
            yield "".join(f' a{i}="1"' for i in range(start, start + 100_000)).encode()
        yield b"/>"
    elif shape == "text_1000mib":
        yield b"<hp:p><hp:run><hp:t>"
        yield from (b"x" * (1 << 20) for _ in range(1000))
        yield b"</hp:t></hp:run></hp:p>"
    elif shape == "paragraphs_690k_x1000":
        yield from (PARAGRAPH for _ in range(690_000))
    elif shape == "nested_tables_and_text_under_both_limits":
        # 깊이 40 표 하나가 기록 767(층마다 XML 7 + 문서 모델 3×4, 맨 안 문단 7)이다. 남은 바이트는 이모지 섞인 문단으로 채운다.
        table = nested_table(40)
        tables = (LIMITS.max_records - 100_000) // 767
        yield from (table for _ in range(tables))
        paragraphs = (LIMITS.max_expanded_bytes - 4096 - tables * len(table)) // len(ASTRAL_PARAGRAPH)
        yield from (ASTRAL_PARAGRAPH for _ in range(paragraphs))


buffer = io.BytesIO()
expanded = 0
with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("mimetype", "application/hwp+zip")
    archive.writestr("Contents/header.xml", '<hh:head xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head"/>')
    with archive.open("Contents/section0.xml", "w", force_zip64=True) as section:
        for piece in itertools.chain([sys.argv[2].encode()], pieces(sys.argv[1]), [b"</hs:sec>"]):
            section.write(piece)
            expanded += len(piece)
data = buffer.getvalue()
del buffer
try:
    run(data, "bomb.hwpx", registry=registry).result()
    code = "OK"
except ParseError as error:
    code = error.code.value
print(json.dumps({"code": code, "size": len(data), "expanded": expanded,
                  "caller": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
                  "engine": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024}))
"""


def shape_bomb(shape: str) -> dict[str, int | str]:
    done = subprocess.run(
        [sys.executable, "-c", ADDRESS_SPACE_LIMIT + UNREGISTERED_ENGINE + SHAPE_BOMB_SCRIPT, shape, SECTION_START],
        capture_output=True, text=True, timeout=600, check=True,
    )  # fmt: skip
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize(
    ("shape", "max_file_bytes"),
    [
        ("attributes_30000x2000", 12_000_000),
        ("attributes_10m_on_one_element", 25_000_000),
        ("text_1000mib", 1_100_000),
        ("paragraphs_690k_x1000", 2_000_000),
    ],
)
def test_d16_attribute_and_text_bombs_are_limit_exceeded_within_th61_memory(shape: str, max_file_bytes: int) -> None:
    result = shape_bomb(shape)
    assert result["size"] < max_file_bytes
    assert result["code"] == "LIMIT_EXCEEDED"
    assert result["engine"] < TH61_MIB
    assert result["caller"] < TH61_MIB


def test_d16_input_filling_both_limits_is_read_within_th61_memory() -> None:
    result = shape_bomb("nested_tables_and_text_under_both_limits")
    assert result["expanded"] > DEFAULT_LIMITS[FormatCode.HWPX].max_expanded_bytes - 8192
    assert result["code"] == "OK"
    assert result["engine"] < TH61_MIB
    assert result["caller"] < TH61_MIB
