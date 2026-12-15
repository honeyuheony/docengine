import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACE_SCRIPT = REPO_ROOT / "tools" / "trace_requirements.py"
REQUIREMENTS_YAML = REPO_ROOT / "docs" / "spec" / "requirements.yaml"
SOURCE_TEXT = REPO_ROOT / "data" / "requirements-rev135.txt"
REQ_ID_LINE = re.compile(r"^REQ-[A-Z]+-\d{3}$", re.MULTILINE)
TH_ID_LINE = re.compile(r"^TH-\d{2}$", re.MULTILINE)


def fake_ids(count: int) -> list[str]:
    return [f"REQ-MOD-{n:03d}" for n in range(1, count + 1)]


def write_yaml(path: Path, entries: list[dict[str, object]]) -> Path:
    path.write_text(yaml.safe_dump({"requirements": entries}, allow_unicode=True), encoding="utf-8")
    return path


def entry(req_id: str, milestone: str = "m0", acceptance: tuple[str, ...] = ("AT",)) -> dict[str, object]:
    return {
        "id": req_id,
        "section": "4.1",
        "summary": "가짜 요구사항",
        "acceptance": list(acceptance),
        "th": [],
        "milestone": milestone,
    }


def run_trace(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TRACE_SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def full_yaml(tmp_path: Path) -> Path:
    entries = [entry(req_id, acceptance=("TH",)) for req_id in fake_ids(253)]
    entries[3] = entry("REQ-MOD-004")
    entries[4] = entry("REQ-MOD-005", milestone="m1", acceptance=("AT", "TH"))
    entries[5] = entry("REQ-MOD-006", milestone="m2")
    return write_yaml(tmp_path / "requirements.yaml", entries)


@pytest.fixture
def acceptance_dir(tmp_path: Path) -> Path:
    path = tmp_path / "acceptance"
    path.mkdir()
    return path


def test_exit_0_when_every_scoped_at_requirement_has_a_test(full_yaml: Path, acceptance_dir: Path) -> None:
    (acceptance_dir / "test_req_mod_004_schema.py").write_text("def test_x() -> None:\n    pass\n")
    (acceptance_dir / "test_misc.py").write_text("def test_req_mod_005_bodies() -> None:\n    pass\n")

    completed = run_trace(
        "--check", "--scope", "m0,m1", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "시험 없는 ID 0건" in completed.stdout


def test_exit_1_lists_requirements_without_tests(full_yaml: Path, acceptance_dir: Path) -> None:
    (acceptance_dir / "test_req_mod_004_schema.py").write_text("def test_x() -> None:\n    pass\n")

    completed = run_trace(
        "--check", "--scope", "m0,m1", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir
    )

    assert completed.returncode == 1
    assert "시험 없는 ID 1건" in completed.stdout
    assert "REQ-MOD-005" in completed.stdout
    assert "REQ-MOD-006" not in completed.stdout


def test_out_of_scope_requirement_is_not_required(full_yaml: Path, acceptance_dir: Path) -> None:
    completed = run_trace("--check", "--scope", "m2", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 1
    assert "시험 없는 ID 1건" in completed.stdout
    assert "REQ-MOD-006" in completed.stdout


def test_name_without_suffix_after_number_does_not_count(full_yaml: Path, acceptance_dir: Path) -> None:
    (acceptance_dir / "test_req_mod_0041_x.py").write_text("def test_req_mod_00_y() -> None:\n    pass\n")

    completed = run_trace("--check", "--scope", "m0", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 1
    assert "REQ-MOD-004" in completed.stdout


def test_missing_acceptance_dir_counts_as_no_tests(full_yaml: Path, tmp_path: Path) -> None:
    completed = run_trace(
        "--check", "--scope", "m0", "--requirements", full_yaml, "--acceptance-dir", tmp_path / "absent"
    )

    assert completed.returncode == 1
    assert "시험 없는 ID 1건" in completed.stdout


def test_exit_1_when_id_count_or_duplicates_are_wrong(tmp_path: Path, acceptance_dir: Path) -> None:
    entries = [entry(req_id, acceptance=("TH",)) for req_id in fake_ids(250)]
    entries.append(entry("REQ-MOD-001", acceptance=("TH",)))
    yaml_path = write_yaml(tmp_path / "requirements.yaml", entries)

    completed = run_trace("--check", "--requirements", yaml_path, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 1
    assert "중복 ID 1건" in completed.stdout
    assert "REQ-MOD-001" in completed.stdout
    assert "250개" in completed.stdout


def test_exit_1_when_id_set_differs_from_source(full_yaml: Path, acceptance_dir: Path, tmp_path: Path) -> None:
    source_ids = fake_ids(250) + ["REQ-UI-001"]
    source = tmp_path / "source.txt"
    source.write_text("".join(f"{req_id}\n | 요구사항\n | AT\n | \n" for req_id in source_ids), encoding="utf-8")
    (acceptance_dir / "test_req_mod_004_a.py").write_text("")
    (acceptance_dir / "test_req_mod_005_a.py").write_text("")

    completed = run_trace(
        "--check",
        "--scope",
        "m0,m1",
        "--requirements",
        full_yaml,
        "--acceptance-dir",
        acceptance_dir,
        "--source",
        source,
    )

    assert completed.returncode == 1
    assert "REQ-UI-001" in completed.stdout
    assert "REQ-MOD-253" in completed.stdout


def test_exit_2_when_yaml_cannot_be_read(tmp_path: Path, acceptance_dir: Path) -> None:
    broken = tmp_path / "requirements.yaml"
    broken.write_text("requirements: [\n", encoding="utf-8")

    completed = run_trace("--check", "--requirements", broken, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 2
    assert "검사할 수 없습니다" in completed.stdout


def test_exit_2_when_yaml_file_is_missing(tmp_path: Path, acceptance_dir: Path) -> None:
    completed = run_trace("--check", "--requirements", tmp_path / "none.yaml", "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 2
    assert "검사할 수 없습니다" in completed.stdout


def test_exit_2_when_entry_has_no_milestone(tmp_path: Path, acceptance_dir: Path) -> None:
    entries = [entry(req_id) for req_id in fake_ids(253)]
    del entries[0]["milestone"]
    yaml_path = write_yaml(tmp_path / "requirements.yaml", entries)

    completed = run_trace("--check", "--requirements", yaml_path, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 2
    assert "REQ-MOD-001" in completed.stdout


def test_exit_2_when_acceptance_file_has_syntax_error(full_yaml: Path, acceptance_dir: Path) -> None:
    (acceptance_dir / "test_broken.py").write_text("def test_req_mod_004_x(:\n")

    completed = run_trace("--check", "--scope", "m0", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 2
    assert "test_broken.py" in completed.stdout


def test_exit_2_when_source_has_no_ids(full_yaml: Path, acceptance_dir: Path, tmp_path: Path) -> None:
    source = tmp_path / "empty.txt"
    source.write_text("요구사항 없음\n", encoding="utf-8")

    completed = run_trace(
        "--check", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir, "--source", source
    )

    assert completed.returncode == 2


def test_exit_2_on_unknown_scope(full_yaml: Path, acceptance_dir: Path) -> None:
    completed = run_trace("--check", "--scope", "m9", "--requirements", full_yaml, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 2


@pytest.fixture
def yaml_with_deferred(tmp_path: Path) -> Path:
    entries = [entry(req_id, acceptance=("TH",)) for req_id in fake_ids(253)]
    entries[3] = entry("REQ-MOD-004")
    entries[4] = {**entry("REQ-MOD-005"), "deferred": "구현은 별도 계획"}
    return write_yaml(tmp_path / "requirements.yaml", entries)


def test_deferred_requirement_is_excluded_and_listed_by_default(yaml_with_deferred: Path, acceptance_dir: Path) -> None:
    (acceptance_dir / "test_req_mod_004_schema.py").write_text("")

    completed = run_trace(
        "--check", "--scope", "m0", "--requirements", yaml_with_deferred, "--acceptance-dir", acceptance_dir
    )

    assert completed.returncode == 0, completed.stdout
    assert "시험 없는 ID 0건" in completed.stdout
    assert "deferred로 뺀 ID 1건" in completed.stdout
    assert "REQ-MOD-005" in completed.stdout


def test_include_deferred_requires_tests_for_deferred(yaml_with_deferred: Path, acceptance_dir: Path) -> None:
    (acceptance_dir / "test_req_mod_004_schema.py").write_text("")

    completed = run_trace(
        "--check",
        "--scope",
        "m0",
        "--include-deferred",
        "--requirements",
        yaml_with_deferred,
        "--acceptance-dir",
        acceptance_dir,
    )

    assert completed.returncode == 1
    assert "시험 없는 ID 1건" in completed.stdout
    assert "deferred로 뺀 ID" not in completed.stdout


def test_exit_2_when_deferred_is_not_a_reason_string(tmp_path: Path, acceptance_dir: Path) -> None:
    entries = [entry(req_id) for req_id in fake_ids(253)]
    entries[0]["deferred"] = True
    yaml_path = write_yaml(tmp_path / "requirements.yaml", entries)

    completed = run_trace("--check", "--requirements", yaml_path, "--acceptance-dir", acceptance_dir)

    assert completed.returncode == 2
    assert "REQ-MOD-001" in completed.stdout


def load_real_yaml() -> dict[str, list[dict[str, object]]]:
    loaded = yaml.safe_load(REQUIREMENTS_YAML.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_real_yaml_has_253_unique_requirements_and_54_thresholds() -> None:
    loaded = load_real_yaml()
    req_ids = [item["id"] for item in loaded["requirements"]]
    th_ids = [item["id"] for item in loaded["thresholds"]]

    assert len(req_ids) == len(set(req_ids)) == 253
    assert len(th_ids) == len(set(th_ids)) == 54


def test_real_yaml_entries_are_well_formed() -> None:
    loaded = load_real_yaml()
    th_ids = {item["id"] for item in loaded["thresholds"]}

    for item in loaded["requirements"]:
        assert item["milestone"] in {"m0", "m1", "m2", "m3", "m4"}, item["id"]
        assert item["acceptance"] and set(item["acceptance"]) <= {"AT", "TH"}, item["id"]
        assert isinstance(item["summary"], str) and item["summary"], item["id"]
        assert set(item["th"]) <= th_ids, item["id"]
        if "TH" in item["acceptance"]:
            assert item["th"], item["id"]


def test_real_yaml_deferred_entries_follow_plan_out_of_scope() -> None:
    loaded = load_real_yaml()
    deferred = {item["id"]: item["deferred"] for item in loaded["requirements"] if "deferred" in item}

    assert set(deferred) == {f"REQ-CMP-{n:03d}" for n in range(3, 9)} | {"REQ-QA-047"}
    assert all(isinstance(reason, str) and reason for reason in deferred.values())


def test_real_yaml_milestones_follow_section_18_2() -> None:
    by_id = {item["id"]: item for item in load_real_yaml()["requirements"]}

    for req_id, item in by_id.items():
        if req_id.startswith("REQ-QA-"):
            assert item["milestone"] == "m0", req_id
        elif req_id.startswith("REQ-CMP-"):
            assert item["milestone"] == "m1", req_id
    assert by_id["REQ-MOD-041"]["milestone"] == "m0"
    assert by_id["REQ-MOD-007"]["milestone"] == "m1"
    assert by_id["REQ-ENG-008"]["milestone"] == "m2"


def test_real_yaml_matches_source_text() -> None:
    if not SOURCE_TEXT.is_file():
        pytest.skip(f"정의서 평문이 없어 ID 집합을 대조하지 않습니다: {SOURCE_TEXT}")
    source = SOURCE_TEXT.read_text(encoding="utf-8")
    loaded = load_real_yaml()

    post_rev135 = {
        "REQ-SRV-031",
        "REQ-SRV-032",
        "REQ-SRV-033",
        "REQ-SRV-034",
        "REQ-SRV-035",
        "REQ-SRV-036",
        "REQ-SRV-037",
        "REQ-SRV-038",
        "REQ-SRV-039",
        "REQ-SRV-040",
        "REQ-SRV-041",
        "REQ-SRV-042",
        "REQ-SRV-043",
        "REQ-VER-010",
    }
    assert {item["id"] for item in loaded["requirements"]} == set(REQ_ID_LINE.findall(source)) | post_rev135
    assert {item["id"] for item in loaded["thresholds"]} == set(TH_ID_LINE.findall(source))


def test_real_check_against_source_reports_id_sets_equal() -> None:
    if not SOURCE_TEXT.is_file():
        pytest.skip(f"정의서 평문이 없어 추적 검사를 정의서와 대조하지 않습니다: {SOURCE_TEXT}")

    completed = run_trace("--check", "--scope", "m0,m1", "--source", SOURCE_TEXT)

    assert completed.returncode in (0, 1), completed.stdout + completed.stderr
    assert "정의서 ID 집합(239개)을 모두 포함하고 이후 추가 항목 14개가 있습니다" in completed.stdout
