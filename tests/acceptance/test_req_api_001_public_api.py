"""REQ-API-001~004, REQ-NFR-020: 공개 함수 17개, parse의 입력과 오류, 타입 힌트, 예제가 돌아가는 API 문서, 결정성."""

import inspect
import re
import typing
from pathlib import Path

import pytest
from external_inputs import corpus_root

from docengine import api
from docengine.errors import ErrorCode, ParseError
from docengine.model import Canonical, FormatCode

CORPUS = corpus_root()
TEXT = CORPUS / "oss/rhwp/143E433F503322BD33.hwp"
REPO = Path(__file__).resolve().parents[2]
PUBLIC = [
    "detect", "parse", "load", "to_json", "to_markdown", "chunk", "render_page", "render_sheet", "render_thumbnail",
    "build_package", "open_package", "locate", "hit_test", "find_text", "locate_cell", "export_docling",
    "needs_reprocess",
]  # fmt: skip


def without_timings(text: str) -> str:
    """엔진 기록 처리 시간(ms)은 실행마다 다르다(결정성과의 충돌은 HANDOFF.md 「사용자 확인 필요」)."""
    return re.sub(r'"ms":[0-9.]+', '"ms":0', text)


def test_req_api_001_seventeen_public_functions() -> None:
    assert sorted(api.__all__) == sorted(PUBLIC)
    assert all(callable(getattr(api, name)) for name in PUBLIC)


@pytest.mark.corpus
def test_req_api_002_parse_takes_path_or_bytes_and_returns_canonical() -> None:
    assert TEXT.is_file(), f"H1 표본 {TEXT}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    from_path = api.parse(TEXT)
    from_bytes = api.parse(TEXT.read_bytes(), filename="a.hwp")
    assert isinstance(from_path, Canonical) and from_path.metadata.format is FormatCode.HWP5
    assert without_timings(api.to_json(from_path)) == without_timings(api.to_json(from_bytes))


def test_req_api_002_parse_failure_is_parse_error_with_code() -> None:
    with pytest.raises(ParseError) as info:
        api.parse(b"\x00\x01not a document", filename="x.bin")
    assert info.value.code is ErrorCode.UNSUPPORTED_FORMAT


@pytest.mark.corpus
def test_req_api_002_parse_fills_picture_bytes_for_package() -> None:
    images: dict[str, tuple[bytes, str]] = {}
    picture = CORPUS / "oss/hwpjs/legacy__rust__crates__hwp-core__tests__fixtures__latex.hwp"
    canonical = api.parse(picture, images=images)
    names = [name for name, _ in api.build_package(canonical, images)]
    assert any(name.startswith("images/") for name in names)


def test_req_api_003_every_public_function_is_fully_annotated_and_package_is_typed() -> None:
    for name in PUBLIC:
        signature = inspect.signature(getattr(api, name))
        hints = typing.get_type_hints(getattr(api, name))
        assert "return" in hints, name
        assert all(parameter in hints for parameter in signature.parameters), name
    assert (REPO / "src" / "docengine" / "py.typed").is_file()


@pytest.mark.corpus
def test_req_api_004_examples_in_api_docs_run() -> None:
    text = (REPO / "docs" / "api" / "README.md").read_text(encoding="utf-8")
    examples = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    assert len(examples) >= 3
    namespace: dict[str, object] = {"CORPUS": CORPUS}
    for example in examples:
        exec(compile(example, "docs/api/README.md", "exec"), namespace)  # noqa: S102 - 저장소 문서의 예제를 실행해 확인한다


@pytest.mark.corpus
def test_req_api_001_unbuilt_outputs_say_missing_component() -> None:
    canonical = api.parse(TEXT)
    with pytest.raises(ParseError) as info:
        api.render_thumbnail(canonical, 1)
    assert info.value.code is ErrorCode.MISSING_COMPONENT


@pytest.mark.corpus
def test_req_api_001_needs_reprocess_compares_versions() -> None:
    canonical = api.parse(TEXT)
    assert api.needs_reprocess(canonical) is False
    import dataclasses

    old = dataclasses.replace(canonical, schema_version="0.9")
    assert api.needs_reprocess(old) is True


@pytest.mark.corpus
def test_req_nfr_020_same_input_gives_identical_canonical_and_package_bytes() -> None:
    import io

    first, second = api.parse(TEXT), api.parse(TEXT)
    # 엔진 기록의 처리 시간(REQ-MOD-062)은 실행마다 다르다. 결정성과의 충돌은 HANDOFF.md 「사용자 확인 필요」에 남겼다.
    assert without_timings(api.to_json(first)) == without_timings(api.to_json(second))
    tar_a, tar_b = io.BytesIO(), io.BytesIO()
    from docengine.package import write_tar

    # 패키지 안 정본 JSON에도 처리 시간이 들어가 정본을 뺀 패키지로 비교한다(위와 같은 충돌).
    write_tar(api.build_package(first, {}, include_canonical=False), tar_a)
    write_tar(api.build_package(second, {}, include_canonical=False), tar_b)
    assert tar_a.getvalue() == tar_b.getvalue()
    assert api.render_page(first, 1, "html") == api.render_page(second, 1, "html")
