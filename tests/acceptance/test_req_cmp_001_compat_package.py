"""REQ-CMP-001·008: 실제 호환 계층(src/docparse)의 동작.

대응이 분명한 이름은 docengine으로 동작하고, 동작을 확인하지 못한 이름은 로그를 남긴 뒤 CompatGapError로 무엇이 없는지
알린다. docs/compat/mapping.md에는 부록 B 이름과 로거마다 한 줄이 있어야 한다.
"""

import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from external_inputs import corpus_root
from test_req_cmp_001_contract_names import APPENDIX_B, APPENDIX_B_LOGGERS, REPO_ROOT

import docparse
from docparse._gap import CompatGapError
from docparse.document import OkfDocument
from docparse.errors import DocumentParseError, EncryptedDocumentError, VersionMismatchError
from docparse.eval.hwp_source import read_grade_signals, read_table_shapes
from docparse.extractors.hwp import HwpExtractor
from docparse.extractors.select import FormatNotInstalledError, UnknownFormatError, source_kind_of
from docparse.layout import Layout
from docparse.outline import release_orphan_cell_pictures, split_note_line
from docparse.render import render_text
from docparse.render_rea import build_rea_layout, render_rea_page_html

CORPUS = corpus_root()
SAMPLE = CORPUS / "public" / "kr_156489675_196610490.hwp"
ENCRYPTED = CORPUS / "oss" / "rhwp" / "hwp3-sample16-hwp5-2024-password-123456.hwp"
MAPPING = REPO_ROOT / "docs" / "compat" / "mapping.md"
EXTRACTOR = HwpExtractor(image_dir=None, strict=False, visible_tables=True)

UNCONFIRMED_CALLS: dict[str, Callable[[], object]] = {
    "docparse.extractor_for": lambda: docparse.extractor_for("a.hwp"),
    "docparse.read_hwp_view": lambda: docparse.read_hwp_view("a.hwp", "images"),
    "docparse.write_okf": lambda: docparse.write_okf([], "out"),
    "docparse.render_rea.build_rea_layout": lambda: build_rea_layout("a.hwp", Path("images")),
    "docparse.render_rea.render_rea_page_html": lambda: render_rea_page_html({"format": 2}),
    "docparse.outline.split_note_line": lambda: split_note_line("(주: 1) 글)"),
    "docparse.outline.release_orphan_cell_pictures": lambda: release_orphan_cell_pictures([]),
    "docparse.eval.hwp_source.read_grade_signals": lambda: read_grade_signals("a.hwp"),
    "docparse.eval.hwp_source.read_table_shapes": lambda: read_table_shapes("a.hwp"),
    "docparse.layout.Layout": lambda: Layout(),
    "docparse.extractors.hwp.extract.HwpExtractor.extract": lambda: EXTRACTOR.extract("a.hwp"),
    "docparse.extractors.hwp.extract.HwpExtractor.extract_with_layout": lambda: EXTRACTOR.extract_with_layout("a.hwp"),
    "docparse.chunk_document(text_style='html')": lambda: docparse.chunk_document(
        OkfDocument("a.hwp", "hwp"), text_style="html"
    ),
}


@pytest.mark.parametrize("name", sorted(UNCONFIRMED_CALLS))
def test_unconfirmed_name_says_what_is_missing(name: str) -> None:
    with pytest.raises(CompatGapError) as raised:
        UNCONFIRMED_CALLS[name]()

    assert raised.value.contract_name == name
    assert "확인하지 못한 것" in str(raised.value) and "docs/compat/mapping.md" in str(raised.value)


@pytest.mark.parametrize("name", sorted(UNCONFIRMED_CALLS))
def test_unconfirmed_call_leaves_a_warning_on_the_extract_logger(name: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="docparse.extractors.hwp.extract"), pytest.raises(CompatGapError):
        UNCONFIRMED_CALLS[name]()

    warnings = [r for r in caplog.records if r.name == "docparse.extractors.hwp.extract"]
    assert [r.levelno for r in warnings] == [logging.WARNING]
    assert name in warnings[0].getMessage()


def test_output_version_is_the_contract_value() -> None:
    assert docparse.OUTPUT_VERSION == {"text": "0.3.4", "view": "0.3.5"}


def test_error_codes_follow_the_company_report() -> None:
    assert DocumentParseError.code == "parse_error"
    assert EncryptedDocumentError.code == "encrypted"
    assert VersionMismatchError("0.3.0", "0.3.4").found == "0.3.0"


def test_error_hierarchy_follows_the_contract_bases() -> None:
    assert docparse.UnknownFormatError is UnknownFormatError
    assert UnknownFormatError.__mro__[1:4] == (
        docparse.errors.UnsupportedFormatError,
        DocumentParseError,
        ValueError,
    )
    assert issubclass(FormatNotInstalledError, UnknownFormatError)
    assert VersionMismatchError.__mro__[1] is ValueError and not issubclass(VersionMismatchError, DocumentParseError)


def test_unknown_content_raises_unknown_format_error(tmp_path: Path) -> None:
    source = tmp_path / "noise.bin"
    source.write_bytes(b"\x00\x01noise" * 16)

    with pytest.raises(UnknownFormatError):
        docparse.build_document(source)
    with pytest.raises(UnknownFormatError):
        source_kind_of(source)


@pytest.mark.corpus
def test_encrypted_hwp_raises_encrypted_document_error() -> None:
    assert ENCRYPTED.is_file(), f"표본 {ENCRYPTED}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."

    with pytest.raises(EncryptedDocumentError) as raised:
        docparse.build_document(ENCRYPTED)

    assert raised.value.code == "encrypted"


@pytest.fixture(scope="module")
def sample_document() -> OkfDocument:
    assert SAMPLE.is_file(), f"표본 {SAMPLE}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return docparse.build_document(SAMPLE)


@pytest.mark.corpus
def test_build_document_reads_hwp_text(sample_document: OkfDocument) -> None:
    assert "소비자물가" in render_text(sample_document.elements)
    assert sample_document.source_kind == source_kind_of(SAMPLE) == "hwp"


def test_missing_source_path_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        docparse.build_document(tmp_path / "없는 파일.hwp")


def test_mapping_has_one_row_per_contract_name() -> None:
    rows = re.findall(r"^\| `([a-zA-Z_.]+)` \|", MAPPING.read_text(encoding="utf-8"), re.MULTILINE)
    expected = [f"{module}.{name}" for module, names in APPENDIX_B.items() for name in names]

    assert sorted(rows) == sorted([*expected, *APPENDIX_B_LOGGERS])
