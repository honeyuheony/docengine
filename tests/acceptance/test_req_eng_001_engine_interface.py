"""REQ-ENG-001: 모든 형식 엔진은 파일 바이트와 옵션을 받아 정본을 돌려주는 같은 인터페이스를 구현하고, 지원 형식 코드를 선언한다.

가짜 엔진과 정본 생성 도우미는 REQ-ENG-004·006·007 시험이 이 모듈에서 가져다 쓴다.
"""

import pytest

from docengine.engines import REGISTRY, Engine, EngineContext, EngineOptions, EngineRegistry, interface_problems, run
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    Document,
    EngineInfo,
    EngineLog,
    EngineRole,
    FormatCode,
    IdStability,
    Metadata,
    Page,
    ResultVersion,
)

#: 요구사항 정의서 2절 표의 형식 코드 18개.
SECTION2_FORMATS = {
    "hwp5", "hwpx", "pdf", "docx", "pptx", "xlsx", "image", "doc", "ppt", "xls",
    "hwp3", "odt", "odp", "ods", "html", "md", "txt", "csv",
}  # fmt: skip

PDF_BYTES = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"


def canonical_of(name: str, fmt: FormatCode, pages: tuple[Page, ...] | None = None) -> Canonical:
    return Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=ResultVersion(document_model=1, page_model=1),
        metadata=Metadata(format=fmt, page_count=len(pages) if pages is not None else None),
        document=Document(body=(), furniture=(), notes=(), key_values=(), text_loss_ratio=0.0),
        warnings=(),
        engine_log=EngineLog(engines=(EngineInfo(EngineRole.MAIN, name, "0"),), fallback_used=False, timings=()),
        id_stability=IdStability.SOURCE,
        breakage=(),
        pages=pages,
    )


def blank_page(number: int) -> Page:
    return Page(page=number, width=595.0, height=842.0, items=())


class FakePdfEngine(Engine):
    name = "fake-pdf"
    version = "0"
    formats = frozenset({FormatCode.PDF})

    def __init__(self, page_count: int = 2) -> None:
        self.page_count = page_count

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        if not data.startswith(b"%PDF-"):
            raise ParseError(ErrorCode.CORRUPT, "PDF 앞머리가 아니다")
        for number in range(1, self.page_count + 1):
            ctx.emit_page(blank_page(number))
        return canonical_of(self.name, ctx.detection.format)


class NoFormatEngine(Engine):
    name = "no-format"
    version = "0"
    formats = frozenset()

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        return canonical_of(self.name, FormatCode.PDF)


class StringFormatEngine(Engine):
    name = "string-format"
    version = "0"
    formats = frozenset({"pdf"})  # type: ignore[arg-type]

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        return canonical_of(self.name, FormatCode.PDF)


def test_req_eng_001_format_codes_match_section2() -> None:
    assert {f.value for f in FormatCode} == SECTION2_FORMATS


def test_req_eng_001_registered_engines_pass_interface_check() -> None:
    for engine in REGISTRY.engines():
        assert interface_problems(engine) == [], engine


def test_req_eng_001_engine_declares_formats() -> None:
    assert interface_problems(FakePdfEngine()) == []
    assert interface_problems(NoFormatEngine()) != []
    assert interface_problems(StringFormatEngine()) != []


def test_req_eng_001_registry_rejects_engine_failing_interface() -> None:
    registry = EngineRegistry()
    with pytest.raises(ValueError):
        registry.register(NoFormatEngine())
    with pytest.raises(ValueError):
        registry.register(StringFormatEngine())
    assert registry.engines() == ()


def test_req_eng_001_every_format_has_main_engine_or_missing_component() -> None:
    registry = EngineRegistry()
    engine = FakePdfEngine()
    registry.register(engine)
    assert registry.main_engine(FormatCode.PDF) is engine
    assert registry.missing_formats() == frozenset(FormatCode) - {FormatCode.PDF}
    for fmt in registry.missing_formats():
        with pytest.raises(ParseError) as info:
            registry.main_engine(fmt)
        assert info.value.code is ErrorCode.MISSING_COMPONENT


def test_req_eng_001_default_registry_reports_missing_formats() -> None:
    missing = REGISTRY.missing_formats()
    assert missing == frozenset(f for f in FormatCode if f not in REGISTRY.registered_formats())
    for fmt in missing:
        with pytest.raises(ParseError) as info:
            REGISTRY.main_engine(fmt)
        assert info.value.code is ErrorCode.MISSING_COMPONENT


def test_req_eng_001_run_returns_canonical_from_bytes_and_options() -> None:
    registry = EngineRegistry()
    registry.register(FakePdfEngine(page_count=3))
    result = run(PDF_BYTES, "a.pdf", EngineOptions(), registry=registry).result()
    assert isinstance(result, Canonical)
    assert result.metadata.format is FormatCode.PDF
    assert result.pages is not None
    assert [p.page for p in result.pages] == [1, 2, 3]


def test_req_eng_001_run_without_main_engine_is_missing_component() -> None:
    with pytest.raises(ParseError) as info:
        run(PDF_BYTES, "a.pdf", EngineOptions(), registry=EngineRegistry())
    assert info.value.code is ErrorCode.MISSING_COMPONENT


def test_req_eng_001_main_and_fallback_roles_are_separate() -> None:
    registry = EngineRegistry()
    main, fallback = FakePdfEngine(), FakePdfEngine()
    registry.register(fallback, role=EngineRole.FALLBACK)
    assert registry.missing_formats() >= {FormatCode.PDF}
    registry.register(main)
    assert registry.main_engine(FormatCode.PDF) is main
    assert registry.fallback_engines(FormatCode.PDF) == (fallback,)
