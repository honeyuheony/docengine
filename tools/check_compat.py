"""호환 계층 계약 검사(REQ-CMP-001·002). 호환 계층은 `docparse`라는 같은 import 경로로 설치된다.

종료 코드: 0 통과, 1 결함(이름 없음·시그니처 다름), 2 검사불가(호환 계층이 없거나 기준 계약을 읽지 못함).
"""

import argparse
import importlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

from extract_docparse_contract import CONTRACT_LOGGERS, CONTRACT_NAMES, describe_name

EXIT_OK = 0
EXIT_DEFECT = 1
EXIT_UNCHECKABLE = 2

#: "모듈.이름" → docparse 0.4.0의 계약(extract_docparse_contract.describe 모양). 회사 기계에서 받기 전이라 비어 있다.
REFERENCE_CONTRACT: dict[str, Any] = {}

COMPAT_ROOT = "docparse"
#: 추출 스크립트가 기준 docparse에서 읽지 못한 이름의 kind. 비교하지 않고 검사불가로 센다.
UNREAD_KINDS = ("missing", "error")


class UnreadableReference(Exception):
    """--reference-json으로 받은 기준 계약을 읽지 못했다. 문구는 이유 한 마디다."""


def load_reference(argument: str) -> dict[str, Any]:
    """추출 JSON 파일 경로나 JSON 문자열을 받아 그 안의 names를 돌려준다."""
    try:
        text = argument if argument.lstrip().startswith("{") else Path(argument).read_text(encoding="utf-8")
        loaded = json.loads(text)
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise UnreadableReference(type(error).__name__) from error
    names = loaded.get("names") if isinstance(loaded, dict) else None
    if not isinstance(names, dict) or not all(isinstance(entry, dict) and "kind" in entry for entry in names.values()):
        raise UnreadableReference("names가 이름별 설명 dict가 아님")
    return names


def compat_layer_missing() -> bool:
    try:
        importlib.import_module(COMPAT_ROOT)
    except ModuleNotFoundError as error:
        if error.name != COMPAT_ROOT:
            raise
        return True
    return False


def missing_names() -> list[str]:
    missing: list[str] = []
    for module_name, names in CONTRACT_NAMES.items():
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            missing.extend(f"{module_name}.{name}" for name in names)
            continue
        missing.extend(f"{module_name}.{name}" for name in names if not hasattr(module, name))
    for logger_name in CONTRACT_LOGGERS:
        try:
            importlib.import_module(logger_name)
        except ImportError:
            missing.append(logger_name)
            continue
        if logger_name not in logging.Logger.manager.loggerDict:
            missing.append(logger_name)
    return missing


def check_names() -> int:
    if compat_layer_missing():
        print(f"검사불가: 호환 계층 `{COMPAT_ROOT}`가 설치되어 있지 않습니다.")
        return EXIT_UNCHECKABLE
    missing = missing_names()
    total = sum(len(names) for names in CONTRACT_NAMES.values()) + len(CONTRACT_LOGGERS)
    print(f"통과 {total - len(missing)}, 결함 {len(missing)}")
    for name in missing:
        print(f"  없음: {name}")
    return EXIT_DEFECT if missing else EXIT_OK


def comparable(description: dict[str, Any]) -> dict[str, Any]:
    """비교할 부분만 남긴다: 종류, 매개변수(이름·kind·has_default·형)와 반환 형, 필드, enum 구성원 이름."""
    view: dict[str, Any] = {"kind": description["kind"]}
    signature = description.get("signature") or {}
    if "parameters" in signature:
        view["parameters"] = [
            {key: parameter[key] for key in ("name", "kind", "has_default", "annotation")}
            for parameter in signature["parameters"]
        ]
        view["return"] = signature["return"]
    if "fields" in description:
        view["fields"] = description["fields"]
    if "members" in description:
        view["members"] = [member["name"] for member in description["members"]]
    return view


def differences(expected: dict[str, Any], actual: dict[str, Any]) -> list[tuple[str, Any, Any]]:
    """기준에 있는 부분마다 실제와 비교한다. 기준이 시그니처를 얻지 못한 이름은 시그니처를 비교하지 않는다."""
    expected_view, actual_view = comparable(expected), comparable(actual)
    return [
        (part, expected_view[part], actual_view.get(part))
        for part in expected_view
        if expected_view[part] != actual_view.get(part)
    ]


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def check_signatures(reference: dict[str, Any]) -> int:
    if not reference:
        print("검사불가: docparse 0.4.0 기준 계약이 없습니다. --reference-json에 추출 JSON을 주십시오.")
        return EXIT_UNCHECKABLE
    if compat_layer_missing():
        print(f"검사불가: 호환 계층 `{COMPAT_ROOT}`가 설치되어 있지 않습니다.")
        return EXIT_UNCHECKABLE
    unchecked = sorted(name for name, description in reference.items() if description["kind"] in UNREAD_KINDS)
    mismatches: list[tuple[str, list[tuple[str, Any, Any]]]] = []
    for qualified_name, expected in sorted(reference.items()):
        if expected["kind"] in UNREAD_KINDS:
            continue
        module_name, _, attribute = qualified_name.rpartition(".")
        found = differences(expected, describe_name(module_name, attribute))
        if found:
            mismatches.append((qualified_name, found))
    checked = len(reference) - len(unchecked)
    print(f"통과 {checked - len(mismatches)}, 결함 {len(mismatches)}, 검사불가 {len(unchecked)}")
    for qualified_name, found in mismatches:
        for part, expected_part, actual_part in found:
            print(f"  {qualified_name} {part}: 기준 {compact(expected_part)} / 실제 {compact(actual_part)}")
    for qualified_name in unchecked:
        print(f"  기준에 없음: {qualified_name}")
    return EXIT_DEFECT if mismatches else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("names", "signatures"))
    parser.add_argument(
        "--reference-json",
        help="기준 계약: tools/extract_docparse_contract.py가 쓴 파일 경로나 그 JSON 문자열. 주지 않으면 REFERENCE_CONTRACT",
    )
    args = parser.parse_args(argv)
    if args.check == "names":
        return check_names()
    if args.reference_json is None:
        return check_signatures(REFERENCE_CONTRACT)
    try:
        reference = load_reference(args.reference_json)
    except UnreadableReference as error:
        print(
            f"검사불가: 기준 계약을 읽지 못했습니다({error}). "
            "--reference-json에 tools/extract_docparse_contract.py가 쓴 파일 경로나 그 JSON 문자열을 주십시오."
        )
        return EXIT_UNCHECKABLE
    return check_signatures(reference)


if __name__ == "__main__":
    sys.exit(main())
