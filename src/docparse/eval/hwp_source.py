"""docparse.eval.hwp_source. 시그니처는 계약 JSON 그대로이고, 값을 세는 규칙을 몰라 부르면 오류를 낸다."""

from docparse._gap import CONTRACT_SOURCE, logged_gap
from docparse.eval.grade import GradeSignals
from docparse.eval.tables import TableShape


def read_grade_signals(path) -> GradeSignals:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    raise logged_gap(
        "docparse.eval.hwp_source.read_grade_signals",
        "수식·중첩 표·글상자를 세는 범위(머리말·각주·표 칸 안을 넣는지)",
        f"{CONTRACT_SOURCE}의 read_grade_signals 값과 docparse eval 규칙",
    )


def read_table_shapes(path) -> list[TableShape]:  # type: ignore[no-untyped-def]  # 계약의 path에는 형 주석이 없다
    raise logged_gap(
        "docparse.eval.hwp_source.read_table_shapes",
        "merged_cells를 세는 방법과 readable의 판정 규칙",
        f"{CONTRACT_SOURCE}의 read_table_shapes 값과 docparse eval 규칙",
    )
