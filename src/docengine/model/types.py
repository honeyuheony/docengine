"""정본 자료형. JSON 키는 필드 이름과 같고, 기본값이 없는 필드는 스키마의 필수 키다.

스키마 정본: docs/spec/canonical.schema.json
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from docengine.errors import WarningCode

#: 판 번호 초기값은 요구사항에 없어 specs/001-m0-m1-foundation/plan.md에서 1.0으로 정했다. 1.1은 figures를, 1.2는 Element.image_ref를 더했다.
SCHEMA_VERSION = "1.2"
DECORATION = "decoration"


class Kind(StrEnum):
    SECTION = "section"
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST = "list"
    LIST_ITEM = "list_item"
    TABLE = "table"
    TABLE_CELL = "table_cell"
    PICTURE = "picture"
    CAPTION = "caption"
    TEXT_BOX = "text_box"
    FOOTNOTE = "footnote"
    ENDNOTE = "endnote"
    COMMENT = "comment"
    FORMULA = "formula"
    FIELD = "field"
    LINK = "link"
    SLIDE = "slide"
    NOTES = "notes"
    SHEET = "sheet"
    PAGE_BREAK = "page_break"
    HEADER = "header"
    FOOTER = "footer"
    PAGE_NUMBER = "page_number"
    MASTER_PAGE = "master_page"
    CHART = "chart"
    SHAPE = "shape"
    EMBEDDED_OBJECT = "embedded_object"
    CODE_BLOCK = "code_block"
    QUOTE = "quote"


#: 요구사항 정의서 REQ-MOD-004의 나열 순서와 이름.
KIND_LABELS: dict[Kind, str] = {
    Kind.SECTION: "구역",
    Kind.HEADING: "제목",
    Kind.PARAGRAPH: "문단",
    Kind.LIST: "목록",
    Kind.LIST_ITEM: "목록 항목",
    Kind.TABLE: "표",
    Kind.TABLE_CELL: "표 칸",
    Kind.PICTURE: "그림",
    Kind.CAPTION: "캡션",
    Kind.TEXT_BOX: "글상자",
    Kind.FOOTNOTE: "각주",
    Kind.ENDNOTE: "미주",
    Kind.COMMENT: "메모",
    Kind.FORMULA: "수식",
    Kind.FIELD: "필드",
    Kind.LINK: "링크",
    Kind.SLIDE: "슬라이드",
    Kind.NOTES: "노트",
    Kind.SHEET: "시트",
    Kind.PAGE_BREAK: "쪽 나눔",
    Kind.HEADER: "머리말",
    Kind.FOOTER: "꼬리말",
    Kind.PAGE_NUMBER: "쪽 번호",
    Kind.MASTER_PAGE: "바탕쪽",
    Kind.CHART: "차트",
    Kind.SHAPE: "도형",
    Kind.EMBEDDED_OBJECT: "포함 개체",
    Kind.CODE_BLOCK: "코드 블록",
    Kind.QUOTE: "인용",
}

FURNITURE_KINDS = frozenset({Kind.HEADER, Kind.FOOTER, Kind.PAGE_NUMBER, Kind.MASTER_PAGE})
NOTE_KINDS = frozenset({Kind.FOOTNOTE, Kind.ENDNOTE})


#: 글을 담아 읽는 차례·글 층·대응표·구절 찾기가 보는 요소 종류.
TEXT_BLOCK_KINDS = (Kind.PARAGRAPH, Kind.HEADING, Kind.LIST_ITEM, Kind.CAPTION)


class Method(StrEnum):
    SOURCE_STRUCTURE = "source_structure"
    RULE = "rule"
    MODEL = "model"
    OCR = "ocr"
    VLM = "vlm"


CONFIDENCE_METHODS = frozenset({Method.MODEL, Method.OCR, Method.VLM})


class HeadingSource(StrEnum):
    OUTLINE_LEVEL = "outline_level"
    PARAGRAPH_STYLE = "paragraph_style"
    BOOKMARK = "bookmark"
    PRINTED_TOC = "printed_toc"
    FONT_EMPHASIS = "font_emphasis"
    NUMBER_MARKER = "number_marker"
    MODEL = "model"


class MarkerType(StrEnum):
    BULLET = "bullet"
    NUMBER = "number"
    ANNOTATION = "annotation"


class Script(StrEnum):
    SUPERSCRIPT = "superscript"
    SUBSCRIPT = "subscript"


class FontSubstitution(StrEnum):
    ORIGINAL = "original"
    METRIC_COMPATIBLE = "metric_compatible"
    GENERAL = "general"


class IdStability(StrEnum):
    SOURCE = "source"
    LAYOUT = "layout"
    CONVERTED = "converted"


class FormatCode(StrEnum):
    HWP5 = "hwp5"
    HWPX = "hwpx"
    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"
    XLSX = "xlsx"
    IMAGE = "image"
    DOC = "doc"
    PPT = "ppt"
    XLS = "xls"
    HWP3 = "hwp3"
    ODT = "odt"
    ODP = "odp"
    ODS = "ods"
    HTML = "html"
    MD = "md"
    TXT = "txt"
    CSV = "csv"


class FontClass(StrEnum):
    SERIF = "serif"
    SANS_SERIF = "sans-serif"
    MONOSPACE = "monospace"


class PaintStyle(StrEnum):
    SOLID = "solid"
    LINEAR = "linear"
    RADIAL = "radial"


class HatchKind(StrEnum):
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    #: 「\」 방향 빗금.
    BACKSLASH = "backslash"
    #: 「/」 방향 빗금.
    SLASH = "slash"
    CROSS = "cross"
    #: 「\」와 「/」를 겹친 X자.
    DIAGONAL_CROSS = "diagonal_cross"


class EngineRole(StrEnum):
    MAIN = "main"
    FALLBACK = "fallback"
    LAYOUT_BACKEND = "layout_backend"
    OCR = "ocr"
    CONVERTER = "converter"


Box = tuple[float, float, float, float]
Point = tuple[float, float]


@dataclass(frozen=True)
class ResultVersion:
    document_model: int
    page_model: int


#: 지금 판이 만드는 결과 판(문서 모델·쪽 모델). 바뀌면 판 번호를 올린다(REQ-VER-001).
RESULT_VERSION = ResultVersion(document_model=1, page_model=1)
#: 뷰 출력 판(REQ-VER-001). 쪽 SVG·글 층·흐름 보기의 모양이 바뀌면 올린다. 정본이 같아도 다시 만들지 판단하는 값이다.
VIEW_OUTPUT_VERSION = 1
#: 흐름 보기 판(18차 C3-3). 0.0.4 흐름 보기를 1로 보고 flow.css·시트 탭 도입을 2로 둔다.
FLOW_VIEW_VERSION = 2


@dataclass(frozen=True)
class Protection:
    encrypted: bool
    distribution: bool


@dataclass(frozen=True)
class Metadata:
    title: str | None = None
    author: str | None = None
    created: str | None = None
    modified: str | None = None
    format: FormatCode | None = None
    format_version: str | None = None
    page_count: int | None = None
    protection: Protection | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class Anchor:
    page: int
    boxes: tuple[Box, ...]


@dataclass(frozen=True)
class GridAnchor:
    sheet: str
    cells: str


@dataclass(frozen=True)
class FlowAnchor:
    block_id: str
    start: int
    end: int


@dataclass(frozen=True)
class TextRun:
    start: int
    end: int
    bold: bool
    italic: bool
    underline: bool
    strike: bool
    color: str
    font_name: str
    size: float
    script: Script | None = None


@dataclass(frozen=True)
class GlyphMapEntry:
    """요소 글 [start, end)가 글자 조각 run의 offset번째 글자부터 그려진다."""

    start: int
    end: int
    run: str
    offset: int


@dataclass(frozen=True)
class NoteRef:
    offset: int
    note: str


@dataclass(frozen=True)
class HeadingInfo:
    level: int
    source: HeadingSource


@dataclass(frozen=True)
class ListItemInfo:
    marker: str
    depth: int
    marker_type: MarkerType


@dataclass(frozen=True)
class NumberingInfo:
    marker: str
    scheme: str
    depth: int


@dataclass(frozen=True)
class TableInfo:
    rows: int
    cols: int
    layout_table: bool = False


@dataclass(frozen=True)
class Border:
    style: str
    width: float
    color: str


@dataclass(frozen=True)
class Borders:
    top: Border
    right: Border
    bottom: Border
    left: Border


@dataclass(frozen=True)
class CellInfo:
    row: int
    col: int
    row_span: int
    col_span: int
    header: bool
    borders: Borders
    background: str | None = None
    row_headers: tuple[str, ...] = ()
    col_headers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Element:
    id: str
    kind: Kind
    source_address: str
    method: Method
    anchors: tuple[Anchor, ...]
    confidence: float | None = None
    hidden: bool = False
    children: tuple[Element, ...] = ()
    text: str | None = None
    runs: tuple[TextRun, ...] = ()
    glyph_map: tuple[GlyphMapEntry, ...] = ()
    note_refs: tuple[NoteRef, ...] = ()
    heading: HeadingInfo | None = None
    list_item: ListItemInfo | None = None
    numbering: NumberingInfo | None = None
    table: TableInfo | None = None
    cell: CellInfo | None = None
    parent_cell: str | None = None
    latex: str | None = None
    href: str | None = None
    grid_anchor: GridAnchor | None = None
    flow_anchor: FlowAnchor | None = None
    image_ref: str | None = None


@dataclass(frozen=True)
class KeyValue:
    key: str
    value: str
    method: Method
    confidence: float | None = None


@dataclass(frozen=True)
class Document:
    body: tuple[Element, ...]
    furniture: tuple[Element, ...]
    notes: tuple[Element, ...]
    key_values: tuple[KeyValue, ...]
    text_loss_ratio: float


@dataclass(frozen=True)
class GradientStop:
    offset: float
    color: str


@dataclass(frozen=True)
class Paint:
    style: PaintStyle
    color: str | None = None
    stops: tuple[GradientStop, ...] = ()
    angle: float | None = None


@dataclass(frozen=True)
class Hatch:
    """면에 긋는 무늬 선. 무늬 칸 격자는 origin에서 spacing 간격이고, 칸 하나에 kind 방향 선을 하나씩 긋는다."""

    kind: HatchKind
    color: str
    #: 무늬 칸 한 변(pt).
    spacing: float
    #: 무늬 칸 격자 원점(pt).
    origin: Point


@dataclass(frozen=True)
class Stroke:
    width: float
    color: str
    dash: tuple[float, ...] = ()


@dataclass(frozen=True)
class GlyphRun:
    id: str
    element: str
    text: str
    x: tuple[float, ...]
    baseline_y: float
    font_name: str
    font_class: FontClass
    size: float
    bold: bool
    italic: bool
    color: str
    width_ratio: float
    letter_spacing: float
    #: 글자마다 원점을 축으로 돌린 각도(도, 반시계). 세로쓰기 글자 등.
    rotation: float = 0.0
    #: 글자마다 조판이 정한 전진폭(pt). 0은 모름이고, 비었으면 모두 모름이다.
    advances: tuple[float, ...] = ()
    #: 원본에 저장된 글자가 text(그릴 글자)와 다를 때의 원본 글자. 있으면 이 조각은 글리프 하나다.
    source_text: str | None = None
    #: 글 층·연결 조회에만 쓰고 쪽 보기에는 그리지 않는다. 그림 위 OCR 글자(REQ-ENG-026).
    invisible: bool = False


@dataclass(frozen=True)
class Line:
    element: str
    start: Point
    end: Point
    width: float
    color: str
    dash: tuple[float, ...] = ()


@dataclass(frozen=True)
class Fill:
    """paint와 hatch 가운데 하나 이상이 있다. 둘 다 있으면 paint로 칠한 위에 무늬를 긋는다."""

    element: str
    box: Box
    paint: Paint | None = None
    hatch: Hatch | None = None


@dataclass(frozen=True)
class Image:
    element: str
    box: Box
    ref: str
    media_type: str


@dataclass(frozen=True)
class VectorPath:
    element: str
    d: str
    stroke: Stroke | None = None
    fill: str | None = None


@dataclass(frozen=True)
class Clip:
    element: str
    d: str
    items: tuple[DrawItem, ...]


DrawItem = GlyphRun | Line | Fill | Image | VectorPath | Clip

#: JSON의 type 값. 스키마 draw_item의 oneOf 순서와 같다.
DRAW_TYPE_NAMES: dict[type[DrawItem], str] = {
    GlyphRun: "glyph_run",
    Line: "line",
    Fill: "fill",
    Image: "image",
    VectorPath: "path",
    Clip: "clip",
}


@dataclass(frozen=True)
class Page:
    page: int
    width: float
    height: float
    items: tuple[DrawItem, ...]


@dataclass(frozen=True)
class CellFormat:
    number_format: str | None = None
    bold: bool = False
    italic: bool = False
    color: str | None = None
    background: str | None = None
    font_name: str | None = None
    size: float | None = None


@dataclass(frozen=True)
class GridCell:
    ref: str
    value: str | float | bool | None
    display: str
    format: CellFormat | None = None


@dataclass(frozen=True)
class ColumnWidth:
    col: int
    width: float


@dataclass(frozen=True)
class RowHeight:
    row: int
    height: float


@dataclass(frozen=True)
class Sheet:
    name: str
    cells: tuple[GridCell, ...]
    merges: tuple[str, ...] = ()
    col_widths: tuple[ColumnWidth, ...] = ()
    row_heights: tuple[RowHeight, ...] = ()
    frozen_rows: int = 0
    frozen_cols: int = 0


@dataclass(frozen=True)
class WarningRecord:
    code: WarningCode
    message: str
    source_address: str | None = None
    page: int | None = None


@dataclass(frozen=True)
class EngineInfo:
    role: EngineRole
    name: str
    version: str


@dataclass(frozen=True)
class StageTiming:
    stage: str
    ms: float


@dataclass(frozen=True)
class EngineLog:
    engines: tuple[EngineInfo, ...]
    fallback_used: bool
    timings: tuple[StageTiming, ...]
    fallback_reason: str | None = None


@dataclass(frozen=True)
class PageSignals:
    page: int
    text_loss_ratio: float
    overlap_ratio: float
    overflow_count: int
    missing_image_count: int
    failed: bool
    timed_out: bool


@dataclass(frozen=True)
class FontUsage:
    """문서가 지정한 글꼴과 조판에 실제로 쓴 글꼴(REQ-FONT-004)."""

    original: str
    used: str
    substitution: FontSubstitution


class OcrOutcome(StrEnum):
    """그림 하나를 OCR로 읽으려 했을 때의 결과나 읽지 않은 사유."""

    READ = "read"
    EMPTY = "empty"
    SMALL = "small"
    COVERED = "covered"
    FURNITURE_SKIPPED = "furniture_skipped"
    NO_MODEL = "no_model"
    UNDECODABLE = "undecodable"
    DISABLED = "disabled"


@dataclass(frozen=True)
class FigureText:
    outcome: OcrOutcome
    #: OCR 자식 글의 공백 아닌 글자 수 합.
    chars: int = 0
    #: 남긴 OCR 줄 수.
    lines: int = 0
    mean_confidence: float | None = None
    #: 남긴 줄 상자 넓이 합 / 보이는 그림 넓이(pt²), 0~1.
    text_area_ratio: float | None = None
    #: 그림 OCR 줄을 구조화할 때 감지한 표 수.
    tables: int = 0
    #: 그림 OCR 줄을 구조화할 때 만든 제목 요소 수.
    headings: int = 0
    #: 그림 요소에 붙인 OCR 자식 요소 id.
    elements: tuple[str, ...] = ()


@dataclass(frozen=True)
class Figure:
    """문서에 그린 래스터 그림 하나. 같은 element가 여러 쪽에 그려져도 하나다."""

    element: str
    owner_kind: Kind | None
    #: images 키(그림을 푼 바이트의 SHA-256).
    ref: str
    media_type: str
    byte_size: int
    #: 그림 파일 머리의 화소 크기. 머리를 읽지 못하면 None.
    pixel_width: int | None
    pixel_height: int | None
    pages: tuple[int, ...]
    #: 첫 쪽에서 잘라내기를 적용한 뒤 보이는 상자(pt).
    shown_box: Box
    draw_count: int
    #: 같은 ref를 쓰는 서로 다른 element 수.
    ref_count: int
    furniture: bool
    #: 첫 쪽 보이는 상자 안의 조판 글자 수(투명 글자 제외).
    glyphs_over: int
    text: FigureText


@dataclass(frozen=True)
class Canonical:
    schema_version: str
    result_version: ResultVersion
    metadata: Metadata
    document: Document
    warnings: tuple[WarningRecord, ...]
    engine_log: EngineLog
    id_stability: IdStability
    breakage: tuple[PageSignals, ...]
    pages: tuple[Page, ...] | None = None
    grids: tuple[Sheet, ...] | None = None
    fonts: tuple[FontUsage, ...] = ()
    figures: tuple[Figure, ...] = ()


@dataclass(frozen=True)
class DocumentPart:
    schema_version: str
    result_version: ResultVersion
    metadata: Metadata
    document: Document
    warnings: tuple[WarningRecord, ...]
    engine_log: EngineLog
    id_stability: IdStability
    fonts: tuple[FontUsage, ...] = ()
    figures: tuple[Figure, ...] = ()


@dataclass(frozen=True)
class PagePart:
    schema_version: str
    result_version: ResultVersion
    breakage: tuple[PageSignals, ...]
    pages: tuple[Page, ...] | None = None
    grids: tuple[Sheet, ...] | None = None


_LAYOUT_FORMATS = frozenset({FormatCode.PDF, FormatCode.IMAGE})
_CONVERTED_FORMATS = frozenset({FormatCode.DOC, FormatCode.PPT, FormatCode.XLS, FormatCode.HWP3})


def id_stability_for(fmt: FormatCode) -> IdStability:
    if fmt in _LAYOUT_FORMATS:
        return IdStability.LAYOUT
    if fmt in _CONVERTED_FORMATS:
        return IdStability.CONVERTED
    return IdStability.SOURCE
