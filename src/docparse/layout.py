"""docparse.layout. CellLook·TableLook·cell_look_for는 계약 JSON 그대로다. Border 필드 순서는 회사 d01 출력의 repr,
Run·ParagraphStyle은 가운데 필드 순서를 몰라 키워드 전용이다. Layout은 모양을 몰라 만들면 오류가 난다."""

from dataclasses import dataclass

from docparse._gap import CONTRACT_SOURCE, UnconfirmedClass


@dataclass
class Border:
    kind: str
    width_pt: float
    color: str


@dataclass(kw_only=True)
class Run:
    text: str
    font: str
    size_pt: float
    bold: bool
    italic: bool
    underline: bool
    strike: bool
    superscript: bool
    subscript: bool
    color: str
    spacing: int
    ratio: int


@dataclass(kw_only=True)
class ParagraphStyle:
    align: str
    indent_pt: float
    margin_left_pt: float
    margin_right_pt: float
    space_before_pt: float
    space_after_pt: float
    line_spacing_kind: str
    line_spacing: int


@dataclass(frozen=True)
class CellLook:
    text: str
    left: Border | None
    right: Border | None
    top: Border | None
    bottom: Border | None
    fill: str | None
    width_pt: float
    height_pt: float
    vertical_align: str
    runs: tuple[Run, ...] = ()
    style: ParagraphStyle | None = None


@dataclass(frozen=True)
class TableLook:
    #: 열쇠는 칸의 (시작 행, 시작 열)이다(회사 출력 비교의 TableGrid 대응표).
    cells: dict[tuple[int, int], CellLook]


class Layout(UnconfirmedClass):
    """extract_with_layout이 돌려주는 형. 필드를 모른다."""

    _needed = f"{CONTRACT_SOURCE}의 docparse.layout.Layout 필드"


def cell_look_for(look: TableLook, row: int, col: int, text: str) -> CellLook | None:
    """text를 어디에 쓰는지 몰라 쓰지 않는다(docs/compat/mapping.md)."""
    return look.cells.get((row, col))


__all__ = ["Border", "CellLook", "Layout", "ParagraphStyle", "Run", "TableLook", "cell_look_for"]
