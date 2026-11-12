"""docparse.layout. agent-w가 import하는 표·칸 모양이며 필드를 몰라 동작을 정하지 못했다."""

from docparse._gap import CONTRACT_SOURCE, UnconfirmedClass, unconfirmed_function

_NEEDED = f"{CONTRACT_SOURCE}, docparse layout.py와 agent-w에서 이 이름을 부르는 곳"


class CellLook(UnconfirmedClass):
    """대응 후보: docengine CellInfo의 borders·background."""

    _needed = _NEEDED


class TableLook(UnconfirmedClass):
    """대응 후보: docengine TableInfo와 표 칸들의 CellInfo."""

    _needed = _NEEDED


cell_look_for = unconfirmed_function("docparse.layout.cell_look_for", "시그니처와 입력(칸·표·쪽 중 무엇인지)", _NEEDED)
