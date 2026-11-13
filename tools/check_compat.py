"""호환 계층 계약 검사(REQ-CMP-001·002). 호환 계층은 `docparse`라는 같은 import 경로로 설치된다.

종료 코드: 0 통과, 1 결함(이름 없음·시그니처 다름), 2 검사불가(호환 계층이 없거나 기준 계약을 읽지 못함).
"""

import argparse
import importlib
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

from extract_docparse_contract import CONTRACT_LOGGERS, CONTRACT_NAMES, OMITTED_KEY, describe_name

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
    """비교할 부분만 남긴다: 종류, 상위 클래스, 정의 모듈, 매개변수(이름·kind·has_default·형)와 반환 형, 기본값의 값,
    필드, frozen 여부, 공개 메서드, enum 구성원 이름과 값, 예외의 code 속성. 기준에 없는 부분은 비교하지 않는다."""
    view: dict[str, Any] = {"kind": description["kind"]}
    for part in ("bases", "defined_in", "code", "frozen", "methods"):
        if part in description:
            view[part] = description[part]
    signature = description.get("signature") or {}
    if "parameters" in signature:
        view["parameters"] = [
            {key: parameter[key] for key in ("name", "kind", "has_default", "annotation")}
            for parameter in signature["parameters"]
        ]
        view["return"] = signature["return"]
        view["defaults"] = [
            [parameter["name"], parameter.get("default")]
            for parameter in signature["parameters"]
            if parameter["has_default"]
        ]
    if "fields" in description:
        view["fields"] = description["fields"]
    if "members" in description:
        view["members"] = [member["name"] for member in description["members"]]
        view["member_values"] = [[member["name"], member.get("value")] for member in description["members"]]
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


def _pattern_kind(pattern: str) -> str:
    """str_pattern의 숫자·글자 자리 수를 지워 구분 부호 모양만 남긴다(9:99와 9:999를 같게 본다)."""
    return "str:" + re.sub(r"a+", "a", re.sub(r"9+", "9", pattern))


def shape_kinds(shape: Any, path: str, found: dict[str, set[str]]) -> None:
    """표본 출력 구조를 「위치 → 그 위치에서 본 형 이름들」로 편다. 위치는 데이터 클래스.필드와 컨테이너 안([])이다."""
    kinds = found.setdefault(path, set())
    if shape is None:
        return
    if isinstance(shape, str):
        kinds.add(shape)
        return
    if isinstance(shape, list):
        for item in shape:
            shape_kinds(item, path, found)
        return
    if not isinstance(shape, dict):
        kinds.add(type(shape).__name__)
        return
    if "one_of" in shape:
        for item in shape["one_of"]:
            shape_kinds(item, path, found)
    elif "str_pattern" in shape:
        kinds.add(_pattern_kind(shape["str_pattern"]))
    elif "enum" in shape:
        kinds.add(f"enum:{shape['enum']}")
    elif "dataclass" in shape or "namedtuple" in shape or "object" in shape:
        label = shape.get("dataclass") or shape.get("namedtuple") or shape["object"]
        kinds.add(label)
        inner = shape.get("fields") or shape.get("attributes") or {}
        for name, value in (inner.get("dict") or {}).items():
            shape_kinds(value, f"{label}.{name}", found)
    elif "dict" in shape:
        kinds.add("dict")
        for name, value in shape["dict"].items():
            shape_kinds(value, f"{path}.{name}", found)
        if OMITTED_KEY in shape:
            shape_kinds(shape[OMITTED_KEY].get("value"), f"{path}.{OMITTED_KEY}", found)
    else:
        containers = [key for key in ("list", "tuple", "set", "frozenset") if key in shape]
        if containers:
            kinds.add(containers[0])
            shape_kinds(shape[containers[0]], f"{path}[]", found)
        else:
            for name, value in shape.items():
                shape_kinds(value, f"{path}.{name}", found)


#: 표본 출력 항목 이름 → 그 값을 낸 호출 이름(sample.calls의 열쇠). 나머지는 항목 이름과 같다.
_SHAPE_CALLS = {"write_okf_return": "write_okf", "write_okf_files": "write_okf"}


def comparable_shapes(contract: dict[str, Any]) -> dict[str, Any]:
    """호출이 성공한 표본 출력 항목. extractor_for의 methods는 출력이 아니라 시그니처라서 뺀다."""
    sample = contract.get("sample") or {}
    calls = sample.get("calls") or {}
    shapes = {}
    for name, shape in (sample.get("shapes") or {}).items():
        call = calls.get(_SHAPE_CALLS.get(name, name)) or {}
        if call.get("call") is None:
            continue
        shapes[name] = (
            {key: value for key, value in shape.items() if key != "methods"} if name == "extractor_for" else shape
        )
    return shapes


def shape_differences(reference: dict[str, Any], actual: dict[str, Any]) -> tuple[list[str], list[str]]:
    """두 추출 JSON에서 호출이 모두 성공한 표본 출력 구조를 위치마다 비교한다. 실제 쪽에 기준에 없던 형이 나오거나
    한쪽에만 있는 위치를 차이로 낸다. 형은 표본 문서마다 다를 수 있으므로 사람이 읽고 판단한다.
    두 번째 값은 한쪽이라도 호출이 실패해 비교하지 못한 항목이다."""
    expected_shapes, actual_shapes = comparable_shapes(reference), comparable_shapes(actual)
    names = ((reference.get("sample") or {}).get("shapes") or {}).keys() | (
        (actual.get("sample") or {}).get("shapes") or {}
    ).keys()
    both = expected_shapes.keys() & actual_shapes.keys()
    expected_kinds: dict[str, set[str]] = {}
    actual_kinds: dict[str, set[str]] = {}
    for name in both:
        shape_kinds(expected_shapes[name], name, expected_kinds)
        shape_kinds(actual_shapes[name], name, actual_kinds)
    lines = []
    for path in sorted(set(expected_kinds) | set(actual_kinds)):
        expected = expected_kinds.get(path)
        found = actual_kinds.get(path)
        if expected is None:
            lines.append(f"{path}: 기준에 없음 / 실제 {sorted(found or ())}")
        elif found is None:
            lines.append(f"{path}: 기준 {sorted(expected)} / 실제에 없음")
        elif found - expected:
            lines.append(f"{path}: 기준 {sorted(expected)} / 실제 {sorted(found)}")
    return lines, sorted(names - both)


def check_shapes(reference_argument: str, actual_argument: str) -> int:
    try:
        reference, actual = (_load_contract(argument) for argument in (reference_argument, actual_argument))
    except UnreadableReference as error:
        print(f"검사불가: 추출 JSON을 읽지 못했습니다({error}).")
        return EXIT_UNCHECKABLE
    if not (reference.get("sample") and actual.get("sample")):
        print("검사불가: 두 추출 JSON 모두 --sample로 뽑은 sample이 있어야 합니다.")
        return EXIT_UNCHECKABLE
    lines, unchecked = shape_differences(reference, actual)
    print(f"표본 구조 차이 {len(lines)}, 비교하지 못한 항목 {len(unchecked)}")
    for line in lines:
        print(f"  {line}")
    if unchecked:
        print(f"  비교하지 못함(한쪽 호출 실패나 한쪽에만 있는 항목): {', '.join(unchecked)}")
    return EXIT_DEFECT if lines else EXIT_OK


def _load_contract(argument: str) -> dict[str, Any]:
    try:
        text = argument if argument.lstrip().startswith("{") else Path(argument).read_text(encoding="utf-8")
        loaded = json.loads(text)
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise UnreadableReference(type(error).__name__) from error
    if not isinstance(loaded, dict):
        raise UnreadableReference("JSON이 객체가 아님")
    return loaded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("names", "signatures", "shapes"))
    parser.add_argument(
        "--reference-json",
        help="기준 계약: tools/extract_docparse_contract.py가 쓴 파일 경로나 그 JSON 문자열. 주지 않으면 REFERENCE_CONTRACT",
    )
    parser.add_argument("--actual-json", help="shapes: 호환 계층에서 --sample로 뽑은 추출 JSON 파일 경로나 JSON 문자열")
    args = parser.parse_args(argv)
    if args.check == "names":
        return check_names()
    if args.check == "shapes":
        if args.reference_json is None or args.actual_json is None:
            print("검사불가: shapes는 --reference-json과 --actual-json이 모두 있어야 합니다.")
            return EXIT_UNCHECKABLE
        return check_shapes(args.reference_json, args.actual_json)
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
