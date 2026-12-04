"""importlib.metadata.version("docparse")가 답하도록 docparse import 때 배포물 메타데이터를 등록한다(임시 수단).
제대로 된 해법은 docparse라는 별도 배포물이며 docs/compat/mapping.md의 남은 일에 있다."""

import importlib.metadata
import sys
from collections.abc import Iterable
from email.message import Message
from pathlib import Path
from typing import Any

NAME = "docparse"


#: docparse 0.4.0 계약 JSON의 docparse_version. agent-w는 이 판을 「docparse {판}」으로 기록만 하고 판 비교는 하지 않는다(5차 대조).
DOCPARSE_VERSION = "0.4.0"


def compat_version() -> str:
    """importlib.metadata.version("docparse")와 rea 서식 docparse_version이 내는 판. docengine 판은 engine_version()이다."""
    return DOCPARSE_VERSION


def engine_version() -> str:
    """호환 계층 아래에서 도는 docengine 배포물의 판."""
    return importlib.metadata.version("docengine")


class _CompatDistribution(importlib.metadata.Distribution):
    def read_text(self, filename: str) -> str | None:
        if filename != "METADATA":
            return None
        metadata = Message()
        metadata["Metadata-Version"] = "2.1"
        metadata["Name"] = NAME
        metadata["Version"] = compat_version()
        metadata["Summary"] = "docengine에 잇는 docparse 0.4.0 호환 계층"
        metadata["Requires-Dist"] = "docengine"
        return metadata.as_string()

    def locate_file(self, path: str | Any) -> Path:
        return Path(__file__).parent / str(path)


class _CompatDistributionFinder:
    """meta_path 찾기 객체. 모듈은 찾지 않고 배포물 메타데이터만 답한다."""

    def find_spec(self, *args: object) -> None:
        return None

    def find_distributions(
        self, context: importlib.metadata.DistributionFinder.Context | None = None
    ) -> Iterable[importlib.metadata.Distribution]:
        name = context.name if context is not None else None
        if name is None or _normalized(name) == NAME:
            yield _CompatDistribution()


def _normalized(name: str) -> str:
    return name.lower().replace("-", "_").replace(".", "_")


def register() -> None:
    """진짜 docparse 배포물이 설치되어 있으면 등록하지 않는다(그쪽 판을 가리지 않게 한다)."""
    if any(isinstance(finder, _CompatDistributionFinder) for finder in sys.meta_path):
        return
    try:
        importlib.metadata.distribution(NAME)
    except importlib.metadata.PackageNotFoundError:
        sys.meta_path.append(_CompatDistributionFinder())
