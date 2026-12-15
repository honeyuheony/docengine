"""요구사항 목록(docs/spec/requirements.yaml)과 tests/acceptance 시험의 추적 검사(REQ-QA-001·002).

종료 코드: 0 결함 없음, 1 결함 있음(ID 집합 불일치·시험 없는 ID), 2 검사할 수 없음.
"""

import argparse
import ast
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml  # type: ignore[import-untyped]  # dev 의존에 types-PyYAML이 없다

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REQUIREMENTS = REPO_ROOT / "docs" / "spec" / "requirements.yaml"
DEFAULT_ACCEPTANCE_DIR = REPO_ROOT / "tests" / "acceptance"
# 요구사항 정의서 rev135(239건) + 이후 추가된 요구사항(REQ-SRV-031~043, REQ-VER-010, 14건)
EXPECTED_REQUIREMENT_COUNT = 253
POST_REV135_REQUIREMENTS = frozenset(
    {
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
)
MILESTONES = ("m0", "m1", "m2", "m3", "m4")
REQ_ID = re.compile(r"REQ-([A-Z]+)-(\d{3})")
SOURCE_ID_LINE = re.compile(r"^REQ-[A-Z]+-\d{3}$", re.MULTILINE)
TEST_NAME = re.compile(r"^test_req_([a-z]+)_(\d{3})_\w+")

EXIT_OK = 0
EXIT_DEFECT = 1
EXIT_UNCHECKABLE = 2


class UncheckableError(Exception):
    pass


@dataclass(frozen=True)
class Requirement:
    req_id: str
    milestone: str
    needs_acceptance_test: bool
    deferred: bool


def load_requirements(path: Path) -> list[Requirement]:
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise UncheckableError(f"{path}를 읽지 못했습니다: {exc}") from exc
    if not isinstance(loaded, dict) or not isinstance(loaded.get("requirements"), list):
        raise UncheckableError(f"{path}에 requirements 목록이 없습니다.")
    requirements = []
    for index, item in enumerate(loaded["requirements"]):
        label = item.get("id", f"{index}번째 항목") if isinstance(item, dict) else f"{index}번째 항목"
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not REQ_ID.fullmatch(item["id"]):
            raise UncheckableError(f"{label}: id가 REQ-<영역>-<세 자리> 형식이 아닙니다.")
        if item.get("milestone") not in MILESTONES:
            raise UncheckableError(f"{label}: milestone이 {', '.join(MILESTONES)} 가운데 하나가 아닙니다.")
        acceptance = item.get("acceptance")
        if not isinstance(acceptance, list) or not acceptance or not set(acceptance) <= {"AT", "TH"}:
            raise UncheckableError(f"{label}: acceptance가 AT·TH로 이루어진 비어 있지 않은 목록이 아닙니다.")
        deferred = item.get("deferred")
        if deferred is not None and (not isinstance(deferred, str) or not deferred.strip()):
            raise UncheckableError(f"{label}: deferred가 미룬 사유 문자열이 아닙니다.")
        requirements.append(Requirement(item["id"], item["milestone"], "AT" in acceptance, deferred is not None))
    return requirements


def load_source_ids(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise UncheckableError(f"정의서 평문 {path}를 읽지 못했습니다: {exc}") from exc
    source_ids = set(SOURCE_ID_LINE.findall(text))
    if not source_ids:
        raise UncheckableError(f"정의서 평문 {path}에서 요구사항 ID를 하나도 찾지 못했습니다.")
    return source_ids


def acceptance_key(name: str) -> str | None:
    match = TEST_NAME.match(name)
    return f"REQ-{match.group(1).upper()}-{match.group(2)}" if match else None


def collect_tested_ids(acceptance_dir: Path) -> set[str]:
    if not acceptance_dir.exists():
        return set()
    if not acceptance_dir.is_dir():
        raise UncheckableError(f"{acceptance_dir}가 폴더가 아닙니다.")
    tested: set[str] = set()
    for test_file in sorted(acceptance_dir.rglob("test_*.py")):
        if (file_key := acceptance_key(test_file.stem)) is not None:
            tested.add(file_key)
        try:
            tree = ast.parse(test_file.read_text(encoding="utf-8"), filename=str(test_file))
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            raise UncheckableError(f"{test_file}를 구문 분석하지 못했습니다: {exc}") from exc
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if (function_key := acceptance_key(node.name)) is not None:
                tested.add(function_key)
    return tested


def parse_scope(raw_scope: str) -> set[str]:
    scope = {part.strip() for part in raw_scope.split(",") if part.strip()}
    unknown = scope - set(MILESTONES)
    if not scope or unknown:
        raise UncheckableError(
            f"--scope 값 {raw_scope!r}에 알 수 없는 마일스톤이 있습니다. {', '.join(MILESTONES)}만 씁니다."
        )
    return scope


def id_sort_key(req_id: str) -> tuple[str, str]:
    match = REQ_ID.fullmatch(req_id)
    return (match.group(1), match.group(2)) if match else (req_id, "")


def print_id_list(title: str, ids: list[str]) -> None:
    print(f"{title} {len(ids)}건")
    for req_id in sorted(ids, key=id_sort_key):
        print(f"  {req_id}")


def run_check(
    requirements_path: Path, acceptance_dir: Path, raw_scope: str, source_path: Path | None, include_deferred: bool
) -> int:
    scope = parse_scope(raw_scope)
    requirements = load_requirements(requirements_path)
    source_ids = load_source_ids(source_path) if source_path is not None else None
    defect_found = False

    yaml_ids = [requirement.req_id for requirement in requirements]
    duplicates = [req_id for req_id, count in Counter(yaml_ids).items() if count > 1]
    print(f"requirements.yaml 요구사항 {len(yaml_ids)}개, 서로 다른 ID {len(set(yaml_ids))}개")
    if len(set(yaml_ids)) != EXPECTED_REQUIREMENT_COUNT:
        print(f"서로 다른 ID 수가 {EXPECTED_REQUIREMENT_COUNT}개가 아닙니다.")
        defect_found = True
    if duplicates:
        print_id_list("중복 ID", duplicates)
        defect_found = True

    if source_ids is not None:
        only_in_source = sorted(source_ids - set(yaml_ids))
        only_in_yaml = sorted(set(yaml_ids) - source_ids - POST_REV135_REQUIREMENTS)
        if only_in_source or only_in_yaml:
            print("정의서 ID 집합과 다릅니다.")
            print_id_list("정의서에만 있는 ID", only_in_source)
            print_id_list("requirements.yaml에만 있는 ID", only_in_yaml)
            defect_found = True
        else:
            extra = sorted((set(yaml_ids) - source_ids) & POST_REV135_REQUIREMENTS)
            if extra:
                print(f"정의서 ID 집합({len(source_ids)}개)을 모두 포함하고 이후 추가 항목 {len(extra)}개가 있습니다.")
            else:
                print(f"정의서 ID 집합과 같습니다({len(source_ids)}개).")

    if not acceptance_dir.exists():
        print(f"{acceptance_dir} 폴더가 없어 적합성 시험을 0개로 셉니다.")
    tested_ids = collect_tested_ids(acceptance_dir)
    scoped = [r for r in requirements if r.milestone in scope and r.needs_acceptance_test]
    excluded_deferred = [] if include_deferred else [r.req_id for r in scoped if r.deferred]
    scoped_at = sorted({r.req_id for r in scoped} - set(excluded_deferred), key=id_sort_key)
    if excluded_deferred:
        print_id_list("시험 요구에서 deferred로 뺀 ID", excluded_deferred)
    untested = [req_id for req_id in scoped_at if req_id not in tested_ids]
    print(
        f"범위 {','.join(sorted(scope))}의 AT 요구사항 {len(scoped_at)}건, 시험 있음 {len(scoped_at) - len(untested)}건"
    )
    print_id_list("시험 없는 ID", untested)
    if untested:
        defect_found = True

    print("결과: 결함 있음" if defect_found else "결과: 결함 없음")
    return EXIT_DEFECT if defect_found else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="요구사항 목록과 적합성 시험의 추적 검사")
    parser.add_argument("--check", action="store_true", required=True, help="검사를 실행한다")
    parser.add_argument("--scope", default=",".join(MILESTONES), help="검사할 마일스톤 목록(쉼표 구분), 기본은 전부")
    parser.add_argument("--include-deferred", action="store_true", help="deferred 항목도 시험을 요구한다")
    parser.add_argument("--source", type=Path, help="ID 집합을 대조할 요구사항 정의서 평문")
    parser.add_argument("--requirements", type=Path, default=DEFAULT_REQUIREMENTS)
    parser.add_argument("--acceptance-dir", type=Path, default=DEFAULT_ACCEPTANCE_DIR)
    args = parser.parse_args(argv)
    try:
        return run_check(args.requirements, args.acceptance_dir, args.scope, args.source, args.include_deferred)
    except UncheckableError as exc:
        print(f"검사할 수 없습니다: {exc}")
        return EXIT_UNCHECKABLE


if __name__ == "__main__":
    sys.exit(main())
