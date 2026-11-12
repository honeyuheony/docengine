"""REQ-ENG-064: csv는 구분자(쉼표, 세미콜론, 탭)를 판별하고 RFC 4180 따옴표 규칙으로 읽는다."""

import dataclasses
import re
import subprocess
import sys

import pytest

from docengine import api
from docengine.engines import DEFAULT_LIMITS, REGISTRY, EngineOptions
from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode, IdStability, Kind, Method, invariant_problems, iter_all_elements
from docengine.model.address import cell_ref, sheet_cell, sheet_range
from docengine.model.serialize import from_json


def parse_rows(text: str | bytes) -> dict[str, str]:
    data = text.encode() if isinstance(text, str) else text
    canonical = api.parse(data, filename="a.csv")
    assert canonical.grids is not None
    return {cell.ref: cell.display for cell in canonical.grids[0].cells}


@pytest.mark.parametrize(
    ("text", "delimiter"),
    [
        ('"a;b;c",d\n"e;f;g",h\n', ","),
        ('x;"1,2,3"\ny;"4,5,6"\n', ";"),
        ("1,5;2,5\n3,5;4,5\n", ";"),
        ('a;b\n"l1\nl2\nl3";2\n3;4\n', ";"),
        ('a\tb\n"l1,x\nl2,y,z"\t2\n', "\t"),
        ("a\n" * 25 + "b,c\n", ","),
        ("a\nb\n", ","),
        ("a,b,c\n1\n1,2,3,4\n", ","),
        ("a;b;c\n1\n1;2;3;4\n", ";"),
        ("", ","),
    ],
)
def test_req_eng_064_delimiter(text: str, delimiter: str) -> None:
    assert api.detect(text.encode(), "a.csv").delimiter == delimiter


def test_req_eng_064_delimiter_reads_only_a_bounded_sample() -> None:
    long_tail = "a;b\n" * 100 + "x" * (1 << 21)
    assert api.detect(long_tail.encode(), "a.csv").delimiter == ";"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a,b\n1,2", {"A1": "a", "B1": "b", "A2": "1", "B2": "2"}),
        ("a,b\r\n1,2\r\n", {"A1": "a", "B1": "b", "A2": "1", "B2": "2"}),
        ("a,b\r1,2\r", {"A1": "a", "B1": "b", "A2": "1", "B2": "2"}),
        ('a,"b\r\nc"\n', {"A1": "a", "B1": "b\r\nc"}),
        ('a,"b""c"\n"""",d\n', {"A1": "a", "B1": 'b"c', "A2": '"', "B2": "d"}),
        ('a"b,"c"d\n', {"A1": 'a"b', "B1": "cd"}),
        (" a , b \n", {"A1": " a ", "B1": " b "}),
        ("a,b\n\n1,2\n", {"A1": "a", "B1": "b", "A3": "1", "B3": "2"}),
        ("", {}),
    ],
)
def test_req_eng_064_quotes_and_line_ends(text: str, expected: dict[str, str]) -> None:
    assert parse_rows(text) == expected


def test_req_eng_064_values_stay_as_original_text() -> None:
    assert parse_rows("007,1.50,TRUE,=1+1\n") == {"A1": "007", "B1": "1.50", "C1": "TRUE", "D1": "=1+1"}


def test_req_eng_064_field_longer_than_csv_module_default_limit() -> None:
    assert parse_rows("a," + "x" * 200_000 + "\n")["B1"] == "x" * 200_000


@pytest.mark.parametrize("codec", ["cp949", "utf-16", "utf-8-sig"])
def test_req_eng_064_decodes_detected_encoding(codec: str) -> None:
    assert parse_rows("이름;값\n가나;1\n".encode(codec))["A2"] == "가나"


def test_req_eng_064_unterminated_quote_is_corrupt() -> None:
    with pytest.raises(ParseError) as info:
        api.parse(b'a,"b\nc,d\n', filename="a.csv")
    assert info.value.code is ErrorCode.CORRUPT


def test_req_eng_064_ragged_rows_fill_table_grid_with_empty_cells() -> None:
    canonical = api.parse(b"a,b,c\n1\n1,2\n", filename="a.csv")
    assert invariant_problems(canonical) == []
    sheet_element = canonical.document.body[0]
    assert sheet_element.kind is Kind.SHEET
    table = sheet_element.children[0]
    assert table.kind is Kind.TABLE
    assert table.table is not None
    assert (table.table.rows, table.table.cols) == (3, 3)
    assert [cell.text for cell in table.children] == ["a", "b", "c", "1", "", "", "1", "2", ""]


def test_req_eng_064_canonical_fields_and_addresses() -> None:
    data = b"a,b\n1,2\n"
    canonical = api.parse(data, filename="a.csv")
    assert canonical.grids is not None
    sheet = canonical.grids[0]
    assert canonical.pages is None
    assert canonical.breakage == ()
    assert canonical.metadata.format is FormatCode.CSV
    assert canonical.id_stability is IdStability.SOURCE
    assert canonical.engine_log.engines[0].name == REGISTRY.main_engine(FormatCode.CSV).name
    assert from_json(api.to_json(canonical)) == canonical
    for element in iter_all_elements(canonical.document):
        assert element.id == element.source_address
        assert element.method is Method.SOURCE_STRUCTURE
        if element.kind is Kind.TABLE_CELL:
            assert element.grid_anchor is not None
            assert element.id == f"{sheet.name}!{element.grid_anchor.cells}"


def test_req_eng_064_same_bytes_make_same_canonical_regardless_of_filename() -> None:
    first = api.parse(b"a,b\n", filename="one.csv")
    second = api.parse(b"a,b\n", filename="two.csv")
    assert api.to_json(first) == api.to_json(second)


@pytest.mark.parametrize(
    ("row", "col", "ref"), [(0, 0, "A1"), (6, 1, "B7"), (0, 25, "Z1"), (0, 26, "AA1"), (9, 702, "AAA10")]
)
def test_req_eng_064_cell_ref(row: int, col: int, ref: str) -> None:
    assert cell_ref(row, col) == ref


def test_req_eng_064_sheet_addresses() -> None:
    assert sheet_cell("Sheet1", "B7") == "Sheet1!B7"
    assert sheet_range("Sheet1", "A1", "C4") == "Sheet1!A1:C4"


@pytest.mark.parametrize(
    "bomb",
    [
        b"," * 200_000 + b"\n" + b"a\n" * 200_000,
        (b"," * 1_399 + b"\n") * 1_400,
    ],
)
def test_req_eng_064_row_times_column_over_limit_is_limit_exceeded(bomb: bytes) -> None:
    with pytest.raises(ParseError) as info:
        api.parse(bomb, filename="a.csv")
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED
    assert re.search(r"상한 \d+", info.value.message)


def test_req_eng_064_cell_limit_follows_options() -> None:
    limits = dataclasses.replace(DEFAULT_LIMITS[FormatCode.CSV], max_records=3)
    assert len(parse_rows("a,b,c\n")) == 3
    with pytest.raises(ParseError) as info:
        api.parse(b"a,b\nc,d\n", filename="a.csv", options=EngineOptions(limits=limits))
    assert info.value.code is ErrorCode.LIMIT_EXCEEDED


def test_req_eng_064_registered_without_rea_hwp() -> None:
    code = (
        "import sys; sys.modules['rea_hwp'] = None; "
        "from docengine.engines import REGISTRY; from docengine.model import FormatCode as F; "
        "assert F.CSV in REGISTRY.registered_formats() and F.HWP5 not in REGISTRY.registered_formats()"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
