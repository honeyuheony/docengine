"""docparse.document. 필드 이름·순서·기본값 유무는 docparse 0.4.0 계약 JSON 그대로다.
frozen 여부는 계약 JSON에 없어 기본 dataclass로 두었다(docs/compat/mapping.md)."""

from dataclasses import dataclass, field
from enum import StrEnum


class Role(StrEnum):
    BODY = "body"
    #: 근거: 회사 출력 비교의 청크 대응표(role 값 body·attachment). 구성원 이름은 추론이다.
    ATTACHMENT = "attachment"


class ElementKind(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    TABLE = "table"
    IMAGE = "image"


@dataclass
class Cell:
    text: str
    start_row: int
    start_col: int
    row_span: int = 1
    col_span: int = 1
    emphasized: bool = False


@dataclass
class Table:
    num_rows: int
    num_cols: int
    cells: list[Cell] = field(default_factory=list)
    ruled: bool | None = None


@dataclass
class Element:
    kind: ElementKind
    reading_order: int
    section_path: tuple[str, ...] = ()
    text: str = ""
    level: int | None = None
    table: Table | None = None
    page: int | None = None
    caption: str | None = None
    image_path: str | None = None
    list_marker: str | None = None
    list_level: int | None = None
    table_cell: tuple[int, int] | None = None
    image_error: str | None = None
    unplaced: bool = False
    source_paragraph: str | None = None
    in_metadata: bool = False


@dataclass
class OkfDocument:
    source: str
    source_kind: str
    role: Role | None = None
    doc_id: str | None = None
    elements: list[Element] = field(default_factory=list)
    title: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)
