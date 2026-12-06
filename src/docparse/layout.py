"""docparse.layout. CellLook·TableLook·cell_look_for는 계약 JSON, Layout·Gradient·ImageLook·runs_for의 모양과 frozen 여부는
3차 회사 대조(docparse 0.4.0 설치판)를 따른다. Run·ParagraphStyle은 가운데 필드 순서를 몰라 키워드 전용이다."""

from dataclasses import dataclass, field

from docparse._gap import CONTRACT_SOURCE, logged_gap


@dataclass(frozen=True)
class Border:
    kind: str
    width_pt: float
    color: str


@dataclass(frozen=True, kw_only=True)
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
    #: hwp 글자 모양의 한글 자간(부호 있는 %).
    spacing: int
    #: hwp 글자 모양의 한글 장평(%).
    ratio: int


@dataclass(frozen=True, kw_only=True)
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


@dataclass(frozen=True)
class Gradient:
    kind: str
    angle: int
    center_x: int
    center_y: int
    colors: tuple[str, ...]


@dataclass(frozen=True)
class ImageLook:
    width_pt: float
    height_pt: float


@dataclass
class Layout:
    """extract_with_layout이 돌려주는 형. 열쇠는 표·그림의 source_paragraph로 보인다(추론, 3차 대조는 형만 밝혔다)."""

    tables: dict[str, TableLook] = field(default_factory=dict)
    images: dict[str, ImageLook] = field(default_factory=dict)


def cell_look_for(look: TableLook, row: int, col: int, text: str) -> CellLook | None:
    """서식의 칸 글이 text와 글자 그대로 같지 않으면 None을 돌려준다. 이 비교 규칙은 추론이다(docs/compat/mapping.md)."""
    cell = look.cells.get((row, col))
    return cell if cell is not None and cell.text == text else None


def runs_for(runs, text) -> tuple[Run, ...] | None:  # type: ignore[no-untyped-def]  # 3차 대조가 밝힌 시그니처에 인자 형이 없다
    raise logged_gap(
        "docparse.layout.runs_for",
        "runs·text의 형과 run을 고르는 규칙",
        f"{CONTRACT_SOURCE}의 docparse.layout.runs_for 표본 호출, 또는 docparse 0.4.0 소스의 규칙",
    )


__all__ = [
    "Border",
    "CellLook",
    "Gradient",
    "ImageLook",
    "Layout",
    "ParagraphStyle",
    "Run",
    "TableLook",
    "cell_look_for",
    "runs_for",
]
