"""docparse.document. OkfDocument는 docengine 정본을 감싸고, 필드를 확인하지 못한 나머지 형은 쓰면 CompatGapError를 낸다."""

from enum import Enum
from typing import NoReturn

from docengine.model import Canonical
from docparse._gap import (
    CONTRACT_SOURCE,
    CompatGapAttributeError,
    CompatGapError,
    UnconfirmedClass,
    UnconfirmedEnumType,
)

_NEEDED = f"{CONTRACT_SOURCE}, docparse document.py와 docs/data-format.md, agent-w에서 이 형을 쓰는 곳"


class OkfDocument:
    """build_document가 돌려준다. docparse 필드는 하나도 확인하지 못해, canonical 밖의 속성을 읽으면 CompatGapAttributeError."""

    _canonical: Canonical

    def __init__(self, *args: object, **kwargs: object) -> None:
        raise CompatGapError("docparse.document.OkfDocument()", "생성자 인자와 필드 이름·형", _NEEDED)

    @classmethod
    def _from_canonical(cls, canonical: Canonical) -> "OkfDocument":
        document = cls.__new__(cls)
        document._canonical = canonical
        return document

    @property
    def canonical(self) -> Canonical:
        """docengine 정본. docparse에는 없는 호환 계층 전용 속성이다."""
        return self._canonical

    def __getattr__(self, name: str) -> NoReturn:
        if name.startswith("_"):
            raise AttributeError(name)
        raise CompatGapAttributeError(f"docparse.document.OkfDocument.{name}", "OkfDocument의 필드 이름과 형", _NEEDED)


class Element(UnconfirmedClass):
    """대응 후보: docengine.model.Element."""

    _needed = _NEEDED


class Table(UnconfirmedClass):
    """대응 후보: kind가 table인 docengine Element와 그 TableInfo."""

    _needed = _NEEDED


class Cell(UnconfirmedClass):
    """대응 후보: kind가 table_cell인 docengine Element와 그 CellInfo."""

    _needed = _NEEDED


class _ElementKindType(UnconfirmedEnumType):
    _needed = _NEEDED


class ElementKind(Enum, metaclass=_ElementKindType):
    """대응 후보: docengine.model.Kind. 구성원 이름과 값을 확인하지 못해 구성원이 없다."""
