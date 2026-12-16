"""REQ-VER-001~009: 판 정보, 기준 출력 해시, 스키마 호환, 변경 기록, 배포 간격, 다시 만들기 판단."""

import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from docengine import api
from docengine.model import RESULT_VERSION, SCHEMA_VERSION, Canonical, ResultVersion, from_json
from docengine.model.traverse import iter_all_elements
from docengine.model.versions import Reprocess, needs_reprocess
from docengine.package import VIEW_OUTPUT_VERSION

REPO = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO / "docs" / "spec" / "canonical.schema.json").read_text("utf-8"))
BASELINE = REPO / "tests" / "baseline"
SAMPLES = {
    "a.txt": "첫 문단\n\n둘째 문단\n".encode(),
    "a.csv": "이름,값\n가,1\n나,2\n".encode(),
    "a.html": "<!doctype html><html><body><h1>제목</h1><p>본문 <a href='http://example.invalid'>링크</a></p><ul><li>항목</li></ul></body></html>".encode(),
}


def _unversioned(text: str) -> str:
    """판 번호·엔진 판·시각을 뺀 정본. 기준 출력에는 판 번호와 시각을 넣지 않는다(REQ-VER-004)."""
    document = json.loads(text)
    for key in ("schema_version", "result_version", "engine_log"):
        document.pop(key, None)
    return json.dumps(document, ensure_ascii=False, sort_keys=True)


def _hashes() -> dict[str, str]:
    return {
        name: hashlib.sha256(_unversioned(api.to_json(api.parse(data, filename=name))).encode()).hexdigest()
        for name, data in SAMPLES.items()
    }


def test_req_ver_001_schema_requires_schema_and_result_versions() -> None:
    assert {"schema_version", "result_version"} <= set(SCHEMA["required"])
    assert set(SCHEMA["$defs"]["result_version"]["required"]) >= {"document_model", "page_model"}
    canonical = json.loads(api.to_json(api.parse(SAMPLES["a.txt"], filename="a.txt")))
    assert canonical["schema_version"] == SCHEMA_VERSION
    assert canonical["result_version"] == {
        "document_model": RESULT_VERSION.document_model,
        "page_model": RESULT_VERSION.page_model,
    }


def test_req_ver_002_stored_canonical_reproduces_views_without_engine() -> None:
    canonical = api.parse(SAMPLES["a.txt"], filename="a.txt")
    text = api.to_json(canonical)
    assert api.to_json(_reload(text)) == text


def _reload(text: str) -> Canonical:
    return from_json(text)


def test_req_ver_003_schema_changes_only_add_fields_and_old_canonical_is_read() -> None:
    frozen = json.loads((BASELINE / "schema_v1_required.json").read_text("utf-8"))
    current = {
        name: sorted(definition.get("required", []))
        for name, definition in SCHEMA["$defs"].items()
        if isinstance(definition, dict)
    }
    assert sorted(SCHEMA["required"]) == frozen["top"]
    for name, required in frozen["defs"].items():
        assert name in SCHEMA["$defs"], f"정의 {name}이 없어졌다"
        assert current[name] == required, f"{name}의 필수 키가 바뀌었다"
    old = (BASELINE / "canonical_v1_0_before_fonts.json").read_text("utf-8")
    assert _reload(old) is not None


def test_req_ver_004_baseline_hash_change_requires_result_version_bump() -> None:
    stored = json.loads((BASELINE / "canonical_hashes.json").read_text("utf-8"))
    changed = sorted(name for name, digest in _hashes().items() if stored["hashes"].get(name) != digest)
    version = {"document_model": RESULT_VERSION.document_model, "page_model": RESULT_VERSION.page_model}
    assert not changed or version != stored["result_version"], (
        f"기준 출력 {changed}이 바뀌었는데 결과 판이 그대로다. 판을 올리고 canonical_hashes.json을 고친다"
    )


def test_req_ver_004_baseline_does_not_contain_version_or_time() -> None:
    for name, data in SAMPLES.items():
        text = _unversioned(api.to_json(api.parse(data, filename=name)))
        assert '"schema_version"' not in text and '"result_version"' not in text and '"timings"' not in text


def test_req_ver_005_changelog_has_current_versions() -> None:
    changelog = (REPO / "CHANGELOG.md").read_text("utf-8")
    heading = f"스키마 {SCHEMA_VERSION} / 결과 판 document_model {RESULT_VERSION.document_model}, page_model {RESULT_VERSION.page_model}"
    assert heading in changelog
    section = changelog.split(heading, 1)[1]
    assert "영향 형식" in section and "점수판 차이" in section


@pytest.mark.parametrize(
    ("last", "today", "hotfix", "code"),
    [
        ("2026-11-01", "2026-11-15", None, 0),
        ("2026-11-02", "2026-11-15", None, 1),
        ("2026-11-14", "2026-11-15", "보안 결함 수정", 0),
        ("2026-11-14", "2026-11-15", "  ", 1),
        ("어제", "2026-11-15", None, 2),
    ],
)
def test_req_ver_006_release_gate(last: str, today: str, hotfix: str | None, code: int) -> None:
    command = [sys.executable, str(REPO / "tools" / "release_gate.py"), "--last-release", last, "--today", today]
    if hotfix is not None:
        command += ["--hotfix", hotfix]
    assert subprocess.run(command, capture_output=True, check=False).returncode == code


def test_req_ver_007_format_engine_packages_use_version_range_and_log_records_versions() -> None:
    extras = tomllib.loads((REPO / "pyproject.toml").read_text("utf-8"))["project"]["optional-dependencies"]
    assert sorted(extras["hwp"]) == ["cryptography>=50.0", "olefile>=0.47"]
    assert all(re.fullmatch(r"[a-z-]+\s*>=[0-9.]+(,\s*<[0-9.]+)?", dep) for dep in extras["hwp"])
    required = SCHEMA["$defs"]["engine_info"]["required"]
    assert {"role", "name", "version"} <= set(required)
    assert "layout_backend" in SCHEMA["$defs"]["engine_info"]["properties"]["role"]["enum"]


def test_req_ver_008_same_source_address_gets_same_id_in_new_processes() -> None:
    """한계: 직전 배포가 없어 판을 넘는 비교는 측정하지 못한다. 새 프로세스 사이의 같음과 id가 원본 주소 그대로임만 본다."""
    first, second = (api.parse(SAMPLES["a.html"], filename="a.html") for _ in range(2))
    first_ids = [element.id for element in iter_all_elements(first.document)]
    assert first_ids == [element.id for element in iter_all_elements(second.document)]
    assert all(element.id == element.source_address for element in iter_all_elements(first.document))


def test_req_ver_009_result_and_view_advice() -> None:
    stored = ResultVersion(1, 1)
    advice = needs_reprocess(
        "1.0", stored, view_output=1, current_schema="1.0", current_result=ResultVersion(2, 1), current_view_output=2
    )
    assert (advice.schema, advice.document_model, advice.page_model, advice.view_output) == (
        Reprocess.NONE,
        Reprocess.RECOMMENDED,
        Reprocess.NONE,
        Reprocess.RECOMMENDED,
    )


def test_req_ver_009_schema_major_two_behind_is_required_one_behind_is_recommended() -> None:
    stored = ResultVersion(1, 1)
    assert needs_reprocess("1.0", stored, current_schema="3.0", current_result=stored).schema is Reprocess.REQUIRED
    assert needs_reprocess("2.0", stored, current_schema="3.0", current_result=stored).schema is Reprocess.RECOMMENDED
    assert needs_reprocess("3.0", stored, current_schema="3.1", current_result=stored).schema is Reprocess.RECOMMENDED
    assert needs_reprocess("4.0", stored, current_schema="3.0", current_result=stored).schema is Reprocess.NONE


def test_req_ver_009_view_output_is_compared_with_the_current_view_output_by_default() -> None:
    stored = ResultVersion(1, 1)
    advice = needs_reprocess("1.0", stored, view_output=VIEW_OUTPUT_VERSION - 1, current_result=stored)
    assert advice.view_output is Reprocess.RECOMMENDED
    assert needs_reprocess("1.0", stored, view_output=VIEW_OUTPUT_VERSION, current_result=stored).view_output is (
        Reprocess.NONE
    )


@pytest.mark.parametrize(
    ("stored", "current", "expected"),
    [("1", "1.0", Reprocess.NONE), ("1", "1.1", Reprocess.RECOMMENDED), ("1.1", "1", Reprocess.NONE)],
)
def test_req_ver_009_schema_version_without_minor_counts_as_minor_zero(
    stored: str, current: str, expected: Reprocess
) -> None:
    result = ResultVersion(1, 1)
    assert needs_reprocess(stored, result, current_schema=current, current_result=result).schema is expected
