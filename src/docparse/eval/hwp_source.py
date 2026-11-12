"""docparse.eval.hwp_source. agent-w가 import하는 hwp 원본 평가 함수이며 대응하는 docengine 기능을 정하지 못했다."""

from docparse._gap import CONTRACT_SOURCE, unconfirmed_function

_NEEDED = f"{CONTRACT_SOURCE}, docparse eval/hwp_source.py와 agent-w에서 이 이름을 부르는 곳"

read_grade_signals = unconfirmed_function(
    "docparse.eval.hwp_source.read_grade_signals", "시그니처, 반환 형, 「grade signal」의 정의", _NEEDED
)
read_table_shapes = unconfirmed_function(
    "docparse.eval.hwp_source.read_table_shapes", "시그니처, 반환 형, 표 모양 값의 구성", _NEEDED
)
