"""docparse.outline. agent-w가 import하는 OKF 문서 후처리 함수이며 OKF 문서 구조를 몰라 동작을 정하지 못했다."""

from docparse._gap import CONTRACT_SOURCE, unconfirmed_function

_NEEDED = f"{CONTRACT_SOURCE}, docparse outline.py와 agent-w에서 이 이름을 부르는 곳"

split_note_line = unconfirmed_function(
    "docparse.outline.split_note_line", "시그니처, 반환 형, 주석 줄을 나누는 규칙", _NEEDED
)
release_orphan_cell_pictures = unconfirmed_function(
    "docparse.outline.release_orphan_cell_pictures", "시그니처, 반환 형, 제자리에서 고치는지 여부", _NEEDED
)
recompute_section_paths = unconfirmed_function(
    "docparse.outline.recompute_section_paths", "시그니처, 반환 형, section path의 형식", _NEEDED
)
