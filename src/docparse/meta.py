"""docparse.meta. OUTPUT_VERSION의 키(text, view)는 요구사항 정의서 부록 B에 있고 값은 확인하지 못했다."""

from collections.abc import Iterator, Mapping
from typing import NoReturn

from docparse._gap import CONTRACT_SOURCE, CompatGapError

_NEEDED = f"{CONTRACT_SOURCE}의 OUTPUT_VERSION 값과 agent-w가 이 값을 비교하는 곳"


class _UnconfirmedOutputVersion(Mapping[str, object]):
    """키는 확인한 text·view만 있고, 값을 읽으면 CompatGapError를 낸다."""

    _KEYS = ("text", "view")

    def __getitem__(self, key: str) -> NoReturn:
        if key not in self._KEYS:
            raise KeyError(key)
        raise CompatGapError(f"docparse.OUTPUT_VERSION[{key!r}]", "값과 형, docengine 결과 판과 어떻게 이을지", _NEEDED)

    def __contains__(self, key: object) -> bool:
        return key in self._KEYS

    def __iter__(self) -> Iterator[str]:
        return iter(self._KEYS)

    def __len__(self) -> int:
        return len(self._KEYS)

    def __repr__(self) -> str:
        return "OUTPUT_VERSION(text=<미확인>, view=<미확인>)"


OUTPUT_VERSION: Mapping[str, object] = _UnconfirmedOutputVersion()
