"""회사 리뷰 D15: 설치 묶음이 끌어오는 의존 라이브러리가 모두 THIRD_PARTY.md의 의존 표에 있다."""

import re
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

THIRD_PARTY = Path(__file__).resolve().parents[2] / "THIRD_PARTY.md"


def _normalized(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def installed_extra_dependencies() -> set[str]:
    """docengine 설치 묶음 전부의 요구와 그 전이 의존 가운데 이 환경에 설치된 것."""
    pending = [Requirement(text).name for text in metadata.requires("docengine") or []]
    found: set[str] = set()
    while pending:
        name = pending.pop()
        if _normalized(name) in found:
            continue
        try:
            distribution = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            # 설치하지 않은 설치 묶음의 라이브러리는 이 환경에서 판을 알 수 없어 대조하지 않는다.
            continue
        found.add(_normalized(name))
        for text in distribution.requires or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return found


def listed_dependencies() -> set[str]:
    text = THIRD_PARTY.read_text(encoding="utf-8")
    section = text.partition("## 의존 라이브러리")[2].split("\n## ", 1)[0]
    return {_normalized(row.split("|")[1].strip()) for row in section.splitlines() if re.match(r"\| [A-Za-z]", row)}


def test_d15_every_installed_extra_dependency_is_listed_in_third_party() -> None:
    installed = installed_extra_dependencies()
    assert installed, "docengine 설치 묶음이 하나도 설치되지 않았다"
    assert sorted(installed - listed_dependencies()) == []
