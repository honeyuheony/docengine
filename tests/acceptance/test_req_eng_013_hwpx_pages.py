"""REQ-ENG-013: hwpx는 hwp5와 같은 조판 모델(쪽)을 만든다.

hwpx를 hwp5 레코드로 옮겨 한글 쪽 조판에 넘긴 결과를, 같은 문서를 hwp5로 저장한 짝 44쌍의 hwp5 출력과 비교한다.
"""

import io
import json
import statistics
import zipfile
from collections import defaultdict
from functools import cache

import pytest
from starlette.testclient import TestClient
from test_req_eng_013_hwpx_pairs import PAIRS, pair_bytes

from docengine import api
from docengine.engines import EngineOptions
from docengine.engines.base import EngineContext
from docengine.engines.detect import Detection
from docengine.engines.hwp import convert
from docengine.engines.hwp.binary import tags
from docengine.engines.hwpx import HwpxEngine
from docengine.engines.limits import DEFAULT_LIMITS, LimitGuard
from docengine.errors import ErrorCode, ParseError, WarningCode
from docengine.model import (
    Canonical,
    EngineRole,
    FormatCode,
    GlyphRun,
    Page,
    iter_all_elements,
    iter_draw_items,
)
from docengine.server import ServerConfig, create_app

#: 지휘자가 승인한 목표(계약 C1-3): 쪽 수 일치 43쌍 이상, 글자 원점 일치 비율 중앙값 0.99 이상·최솟값 0.90 이상.
MIN_SAME_PAGE_COUNT_PAIRS = 43
MIN_MEDIAN_ORIGIN_RATIO = 0.99
MIN_ORIGIN_RATIO = 0.90
#: 쪽 SVG가 바이트까지 같은 쌍의 하한. 다른 두 쌍은 원본이 다르다: charshape는 hwp5의 가운데줄(밑줄 종류 2)이 hwpx에는
#: 취소선으로 적혀 있고, shapecontainer-2는 hwpx 행렬이 소수 여섯 자리라 묶음 개체 크기가 0.001HU쯤 다르다.
MIN_SAME_SVG_PAIRS = 42
#: 같은 글자로 보는 거리(pt).
ORIGIN_TOLERANCE = 1.0

HH = "http://www.hancom.co.kr/hwpml/2011/head"
HC = "http://www.hancom.co.kr/hwpml/2011/core"
HS = "http://www.hancom.co.kr/hwpml/2011/section"
HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
HV = "http://www.hancom.co.kr/hwpml/2011/version"
LANGUAGES = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
PER_LANGUAGE = 'hangul="{0}" latin="{0}" hanja="{0}" japanese="{0}" other="{0}" symbol="{0}" user="{0}"'
MARGIN = (
    '<hh:margin><hc:intent value="0"/><hc:left value="0"/><hc:right value="0"/><hc:prev value="0"/>'
    '<hc:next value="0"/></hh:margin><hh:lineSpacing type="PERCENT" value="160"/>'
)
#: A4 세로, 왼쪽 여백 8504HU(85.04pt)인 구역 정의와 1단 정의.
SECTION_DEFINITION = (
    '<hp:secPr textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" outlineShapeIDRef="0">'
    '<hp:pagePr landscape="WIDELY" width="59528" height="84188" gutterType="LEFT_ONLY">'
    '<hp:margin header="4252" footer="4252" gutter="0" left="8504" right="8504" top="5668" bottom="4252"/>'
    "</hp:pagePr></hp:secPr>"
    '<hp:ctrl><hp:colPr type="NEWSPAPER" layout="LEFT" colCount="1" sameSz="1" sameGap="0"/></hp:ctrl>'
)
OLD_CONVERTER = "10, 0, 0, 5060 WIN32LEWindows_8"
HANGUL_2020 = "11, 0, 0, 8362 WIN32LEWindows_10"


def header_xml(text_color: str = "#000000", margin: str = MARGIN) -> str:
    fonts = "".join(
        f'<hh:fontface lang="{language}" fontCnt="1"><hh:font id="0" face="바탕" type="TTF"/></hh:fontface>'
        for language in LANGUAGES
    )
    sides = ("leftBorder", "rightBorder", "topBorder", "bottomBorder", "diagonal")
    border = "".join(f'<hh:{side} type="NONE" width="0.1 mm" color="#000000"/>' for side in sides)
    return (
        f'<hh:head xmlns:hh="{HH}" xmlns:hc="{HC}" xmlns:hp="{HP}" version="1.2" secCnt="1"><hh:refList>'
        f'<hh:fontfaces itemCnt="7">{fonts}</hh:fontfaces>'
        f'<hh:borderFills itemCnt="1"><hh:borderFill id="1">{border}</hh:borderFill></hh:borderFills>'
        f'<hh:charProperties itemCnt="1"><hh:charPr id="0" height="1000" textColor="{text_color}" '
        f'shadeColor="none" borderFillIDRef="1"><hh:fontRef {PER_LANGUAGE.format(0)}/>'
        f"<hh:ratio {PER_LANGUAGE.format(100)}/><hh:spacing {PER_LANGUAGE.format(0)}/>"
        f"<hh:relSz {PER_LANGUAGE.format(100)}/><hh:offset {PER_LANGUAGE.format(0)}/></hh:charPr></hh:charProperties>"
        '<hh:tabProperties itemCnt="1"><hh:tabPr id="0" autoTabLeft="0" autoTabRight="0"/></hh:tabProperties>'
        '<hh:paraProperties itemCnt="1"><hh:paraPr id="0" tabPrIDRef="0">'
        f'<hh:align horizontal="LEFT" vertical="BASELINE"/><hh:heading type="NONE" idRef="0" level="0"/>{margin}'
        '<hh:border borderFillIDRef="1" offsetLeft="0" offsetRight="0" offsetTop="0" offsetBottom="0"/>'
        "</hh:paraPr></hh:paraProperties>"
        '<hh:styles itemCnt="1"><hh:style id="0" type="PARA" name="바탕글" engName="Normal" paraPrIDRef="0" '
        'charPrIDRef="0" nextStyleIDRef="0" langID="1042"/></hh:styles>'
        "</hh:refList></hh:head>"
    )


def section_xml(first_run: str, more_paragraphs: str = "", definition: str = SECTION_DEFINITION) -> str:
    return (
        f'<hs:sec xmlns:hs="{HS}" xmlns:hp="{HP}" xmlns:hc="{HC}"><hp:p id="0" paraPrIDRef="0" styleIDRef="0">'
        f'<hp:run charPrIDRef="0">{definition}{first_run}</hp:run></hp:p>{more_paragraphs}</hs:sec>'
    )


def hwpx_bytes(
    section: str, header: str | None = None, app_version: str | None = None, parts: dict[str, str] | None = None
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/content.hpf", "<opf:package xmlns:opf='http://www.idpf.org/2007/opf/'/>")
        archive.writestr("Contents/header.xml", header or header_xml())
        archive.writestr("Contents/section0.xml", section)
        for name, content in (parts or {}).items():
            archive.writestr(name, content)
        if app_version is not None:
            archive.writestr(
                "version.xml",
                f'<hv:HCFVersion xmlns:hv="{HV}" major="5" minor="1" micro="0" buildNumber="1" '
                f'appVersion="{app_version}"/>',
            )
    return buffer.getvalue()


class Converted:
    """엔진을 이 프로세스에서 돌린 결과: 돌려준 정본, 내보낸 쪽, 내보낸 그림."""

    def __init__(self, data: bytes) -> None:
        self.emitted_pages: list[Page] = []
        self.images: dict[str, tuple[bytes, str]] = {}
        context = EngineContext(
            Detection(FormatCode.HWPX),
            LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX]),
            self.emitted_pages.append,
            lambda ref, image, media_type: self.images.__setitem__(ref, (image, media_type)),
        )
        self.canonical = HwpxEngine().parse(data, EngineOptions(), context)


def glyph_runs(canonical: Canonical) -> list[GlyphRun]:
    return [
        item for page in canonical.pages or () for item in iter_draw_items(page.items) if isinstance(item, GlyphRun)
    ]


def drawn_text(canonical: Canonical) -> str:
    return "".join(run.text for run in glyph_runs(canonical))


def letter_origins(canonical: Canonical) -> list[tuple[int, str, float, float]]:
    """공백이 아닌 글자마다 (쪽 번호, 글자, x, 기준선 y)."""
    origins = []
    for page in canonical.pages or ():
        for item in iter_draw_items(page.items):
            if isinstance(item, GlyphRun) and not item.invisible:
                origins += [
                    (page.page, char, x, item.baseline_y)
                    for char, x in zip(item.text, item.x, strict=False)
                    if char.strip()
                ]
    return origins


def origin_match_ratio(reference: Canonical, candidate: Canonical) -> float:
    """같은 쪽·같은 글자가 x·y 모두 1pt 이내인 글자 수 / max(두 쪽의 글자 수). 글자가 없으면 1.0이다."""
    expected, found = letter_origins(reference), letter_origins(candidate)
    if not expected and not found:
        return 1.0
    cells: dict[tuple[int, str, int, int], list[list[float | bool]]] = defaultdict(list)
    for page, char, x, y in found:
        cells[page, char, int(x // ORIGIN_TOLERANCE), int(y // ORIGIN_TOLERANCE)].append([x, y, False])
    matched = 0
    for page, char, x, y in expected:
        column, row = int(x // ORIGIN_TOLERANCE), int(y // ORIGIN_TOLERANCE)
        near = [
            entry
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for entry in cells.get((page, char, column + dx, row + dy), ())
            if not entry[2] and abs(entry[0] - x) <= ORIGIN_TOLERANCE and abs(entry[1] - y) <= ORIGIN_TOLERANCE
        ]
        if near:
            min(near, key=lambda entry: max(abs(entry[0] - x), abs(entry[1] - y)))[2] = True
            matched += 1
    return matched / max(len(expected), len(found))


def page_svgs(canonical: Canonical, images: dict[str, tuple[bytes, str]]) -> list[bytes]:
    entries = dict(api.build_package(canonical, images))
    return [entries[name] for name in sorted(entries) if name.startswith("pages/")]


@cache
def pair(name: str) -> tuple[Canonical, dict[str, tuple[bytes, str]], Converted]:
    """(hwp5 정본, hwp5 그림, hwpx 변환 결과)."""
    hwp5 = convert(pair_bytes(name, "hwp"))
    return hwp5.canonical, hwp5.images, Converted(pair_bytes(name, "hwpx"))


@pytest.mark.corpus
def test_hwpx_pairs_page_counts_match_hwp5_in_43_or_more_pairs() -> None:
    different = [name for name in PAIRS if len(pair(name)[2].canonical.pages) != len(pair(name)[0].pages)]

    assert len(PAIRS) == 44
    assert len(PAIRS) - len(different) >= MIN_SAME_PAGE_COUNT_PAIRS, different


@pytest.mark.corpus
def test_hwpx_pairs_glyph_origin_match_ratio_median_and_minimum() -> None:
    ratios = {name: origin_match_ratio(pair(name)[0], pair(name)[2].canonical) for name in PAIRS}

    assert statistics.median(ratios.values()) >= MIN_MEDIAN_ORIGIN_RATIO
    assert min(ratios.values()) >= MIN_ORIGIN_RATIO, min(ratios.items(), key=lambda item: item[1])


@pytest.mark.corpus
def test_hwpx_pairs_page_svg_is_byte_identical_in_42_or_more_pairs() -> None:
    different = []
    for name in PAIRS:
        hwp5, hwp5_images, hwpx = pair(name)
        if page_svgs(hwp5, hwp5_images) != page_svgs(hwpx.canonical, hwpx.images):
            different.append(name)

    assert len(PAIRS) - len(different) >= MIN_SAME_SVG_PAIRS, different


@pytest.mark.corpus
def test_hwpx_pair_elements_have_the_same_page_anchors_as_hwp5() -> None:
    different = []
    placed_pairs = 0
    for name in PAIRS:
        hwp5, _, hwpx = pair(name)
        expected = {element.id: element.anchors for element in iter_all_elements(hwp5.document)}
        if {element.id: element.anchors for element in iter_all_elements(hwpx.canonical.document)} != expected:
            different.append(name)
        placed_pairs += any(expected.values())

    assert different == []
    # 글도 개체도 없는 두 쌍(charstyle, hwpSummaryInformation)은 위치가 붙을 요소가 없다.
    assert placed_pairs == 42


@pytest.mark.parametrize("name", ["noori", "table-bug", "footnote-endnote", "multicolumns"])
@pytest.mark.corpus
def test_hwpx_glyph_map_points_at_the_drawn_letters_of_the_element(name: str) -> None:
    canonical = pair(name)[2].canonical
    runs = {run.id: run for run in glyph_runs(canonical)}
    mapped = 0
    for element in iter_all_elements(canonical.document):
        for entry in element.glyph_map:
            run = runs[entry.run]
            assert run.element == element.id
            for index in range(entry.start, entry.end):
                letter = element.text[index]
                drawn = (run.source_text or run.text)[entry.offset + index - entry.start]
                # 기호 글꼴 글자는 쪽에 유니코드로 바꿔 그려 요소 글과 글자가 다를 수 있다.
                assert drawn == letter or not letter.isalnum(), (element.id, index, letter, drawn)
                mapped += 1

    assert mapped >= 30


@pytest.mark.corpus
def test_hwpx_emits_every_page_and_records_the_layout_backend() -> None:
    hwpx = pair("noori")[2]

    assert [page.page for page in hwpx.emitted_pages] == [1, 2, 3]
    assert hwpx.canonical.pages == tuple(hwpx.emitted_pages)
    assert hwpx.canonical.metadata.page_count == 3
    assert [(info.role, info.name) for info in hwpx.canonical.engine_log.engines] == [
        (EngineRole.MAIN, "docengine-hwpx"),
        (EngineRole.LAYOUT_BACKEND, "rea-hwp"),
    ]
    assert hwpx.canonical.warnings == ()


@pytest.mark.corpus
def test_hwpx_package_has_page_svg_text_layer_search_and_no_flow_view() -> None:
    app = create_app(ServerConfig(max_active=1, ready_interval_seconds=3600.0))
    with TestClient(app) as client:
        response = client.post(
            "/v1/convert",
            files={"file": ("headerfooter.hwpx", pair_bytes("headerfooter", "hwpx"))},
            data={"outputs": "package"},
        )
    assert response.status_code == 200, response.text
    opened = dict(api.open_package(response.content))

    assert {"pages/0001.svg", "text/0001.json", "search.json"} <= set(opened)
    assert "flow.html" not in opened and "flow.css" not in opened
    assert json.loads(opened["head.json"])["view_signature"] == "pm1:vo1"
    assert "flow_images" not in json.loads(opened["complete.json"])
    first_span = json.loads(opened["search.json"])["pages"][0]["spans"][0]
    assert (first_span["eid"], first_span["text"]) == ("s0.p0", "첫")
    assert "첫" in opened["pages/0001.svg"].decode("utf-8")


@pytest.mark.parametrize(
    "name", ["table", "footnote-endnote", "headerfooter", "table-bug", "shapecontainer-2", "latex"]
)
@pytest.mark.corpus
def test_synthesized_section_records_follow_the_hwp5_record_order(name: str) -> None:
    from docengine.engines.hwp.binary import HwpDocument
    from docengine.engines.hwpx.document import open_hwpx, read_source
    from docengine.engines.hwpx.hwp_document import synthesize

    #: 조판이 읽지 않아 옮기지 않는 레코드.
    skipped = {tags.CTRL_DATA, tags.PARA_RANGE_TAG}
    guard = LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    with open_hwpx(pair_bytes(name, "hwpx"), guard) as archive:
        document = synthesize(archive, guard, read_source(archive, guard)).document
        synthesized = [(record.tag, record.level) for record in document.sections[0].stream.records]
        raw = document.raw_records()
    hwp5 = HwpDocument.open(pair_bytes(name, "hwp")).sections[0].stream.records

    assert synthesized == [(record.tag, record.level) for record in hwp5 if record.tag not in skipped]
    assert raw == []


def test_hwpx_without_linesegs_is_laid_out_on_a_page() -> None:
    second = (
        '<hp:p id="1" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:t>둘째 문단</hp:t></hp:run></hp:p>'
    )

    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>쪽에 그릴 글</hp:t>", second)))

    assert len(hwpx.emitted_pages) == 1
    assert drawn_text(hwpx.canonical) == "쪽에그릴글둘째문단"
    first, below = glyph_runs(hwpx.canonical)
    # 왼쪽 여백 8504HU에서 시작하고(글자 위치는 600dpi 격자 12HU에 맞춘다) 둘째 문단은 그 아래 줄이다.
    assert first.x[0] == pytest.approx(85.04, abs=0.12)
    assert below.baseline_y > first.baseline_y
    paragraph = next(e for e in iter_all_elements(hwpx.canonical.document) if e.id == "s0.p0")
    assert [anchor.page for anchor in paragraph.anchors] == [1]
    assert paragraph.glyph_map[0].run == first.id


def test_hwpx_without_page_definition_keeps_the_flow_view_and_says_why() -> None:
    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>쪽 정의 없음</hp:t>", definition="")))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert "hp:pagePr" in hwpx.canonical.warnings[0].message
    texts = [element.text for element in iter_all_elements(hwpx.canonical.document) if element.text]
    assert texts == ["쪽 정의 없음"]
    assert "flow.html" in dict(api.build_package(hwpx.canonical, hwpx.images))


def three_paragraphs(last_text: str, header: str | None = None) -> bytes:
    more = "".join(
        f'<hp:p id="{index}" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:t>{text}</hp:t></hp:run></hp:p>'
        for index, text in enumerate(("나" * 10, last_text), 1)
    )
    return hwpx_bytes(section_xml(f"<hp:t>{'가' * 10}</hp:t>", more), header)


def synthesis_is_forbidden(*_arguments: object) -> None:
    raise MemoryError("기준을 넘은 문서를 hwp5 레코드로 옮기면 안 된다")


def test_hwpx_whose_size_equals_the_layout_limit_is_laid_out_on_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    # 글자 환산 크기 = 글자 30자 + 문단 3개 × 20 = 90
    monkeypatch.setattr("docengine.engines.hwpx.engine.HWPX_LAYOUT_MAX_CHARS", 90, raising=False)

    hwpx = Converted(three_paragraphs("다" * 10))

    assert len(hwpx.emitted_pages) == 1 and hwpx.canonical.warnings == ()
    assert drawn_text(hwpx.canonical) == "가" * 10 + "나" * 10 + "다" * 10


def test_hwpx_one_character_over_the_layout_limit_keeps_the_flow_view_and_says_the_sizes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("docengine.engines.hwpx.engine.HWPX_LAYOUT_MAX_CHARS", 90, raising=False)
    monkeypatch.setattr("docengine.engines.hwpx.engine.synthesize", synthesis_is_forbidden, raising=False)

    hwpx = Converted(three_paragraphs("다" * 11))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    message = hwpx.canonical.warnings[0].message
    assert "문단 3개" in message and "글자 31자" in message and "크기 91" in message and "기준 90" in message
    texts = [element.text for element in iter_all_elements(hwpx.canonical.document) if element.text]
    assert texts == ["가" * 10, "나" * 10, "다" * 11]
    assert "flow.html" in dict(api.build_package(hwpx.canonical, hwpx.images))


def test_empty_paragraphs_count_toward_the_layout_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwpx.engine.HWPX_LAYOUT_MAX_CHARS", 90, raising=False)
    monkeypatch.setattr("docengine.engines.hwpx.engine.synthesize", synthesis_is_forbidden, raising=False)
    empty = '<hp:p id="{0}" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"/></hp:p>'

    hwpx = Converted(hwpx_bytes(section_xml("", "".join(empty.format(index) for index in range(1, 5)))))

    assert hwpx.emitted_pages == []
    assert "문단 5개" in hwpx.canonical.warnings[0].message and "글자 0자" in hwpx.canonical.warnings[0].message


def test_letters_larger_than_20pt_count_by_their_area_toward_the_layout_size(monkeypatch: pytest.MonkeyPatch) -> None:
    # 40pt 글자는 (40 ÷ 20)² = 4배로 센다: 글자 30자 × 4 + 문단 3개 × 20 = 180
    monkeypatch.setattr("docengine.engines.hwpx.engine.HWPX_LAYOUT_MAX_CHARS", 179, raising=False)
    monkeypatch.setattr("docengine.engines.hwpx.engine.synthesize", synthesis_is_forbidden, raising=False)

    hwpx = Converted(three_paragraphs("다" * 10, header_xml().replace('height="1000"', 'height="4000"')))

    assert hwpx.emitted_pages == []
    assert "글자 30자" in hwpx.canonical.warnings[0].message and "크기 180" in hwpx.canonical.warnings[0].message


def synthesized_records(data: bytes) -> list:
    from docengine.engines.hwpx.document import open_hwpx, read_source
    from docengine.engines.hwpx.hwp_document import synthesize

    guard = LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    with open_hwpx(data, guard) as archive:
        document = synthesize(archive, guard, read_source(archive, guard)).document
        return list(document.sections[0].stream.records)


def master_page(page_id: str, inner: str) -> str:
    return (
        f'<hp:masterPage xmlns:hp="{HP}" id="{page_id}" type="BOTH"><hp:subList>'
        f'<hp:p id="0" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0">{inner}</hp:run></hp:p>'
        "</hp:subList></hp:masterPage>"
    )


def definition_with_master(page_id: str) -> str:
    return SECTION_DEFINITION.replace(
        "</hp:pagePr></hp:secPr>", f'</hp:pagePr><hp:masterPage idRef="{page_id}"/></hp:secPr>'
    )


def test_section_definition_inside_a_master_page_does_not_expand_master_pages_again() -> None:
    nested = '<hp:secPr><hp:masterPage idRef="m{0}"/></hp:secPr>' * 2
    parts = {
        f"Contents/masterpage{depth}.xml": master_page(f"m{depth}", nested.format(depth + 1)) for depth in range(3)
    }
    parts["Contents/masterpage3.xml"] = master_page("m3", "<hp:t>leaf</hp:t>")

    records = synthesized_records(
        hwpx_bytes(section_xml("<hp:t>본문</hp:t>", definition=definition_with_master("m0")), parts=parts)
    )

    definitions = [
        record
        for record in records
        if record.tag == tags.CTRL_HEADER and int.from_bytes(record.payload[:4], "little") == tags.SECTION_DEF_CTRL
    ]
    # 본문의 구역 정의 하나와 바탕쪽 m0 안에 적힌 구역 정의 둘. m0 안의 구역 정의는 바탕쪽을 다시 펼치지 않는다.
    assert len(definitions) == 3


def test_only_the_first_section_definition_of_a_section_expands_its_master_page() -> None:
    again = (
        f'<hp:p id="1" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0">{definition_with_master("m0")}'
        "<hp:t>둘째</hp:t></hp:run></hp:p>"
    )
    parts = {"Contents/masterpage0.xml": master_page("m0", "<hp:t>leaf</hp:t>")}

    records = synthesized_records(
        hwpx_bytes(section_xml("<hp:t>첫째</hp:t>", again, definition=definition_with_master("m0")), parts=parts)
    )

    leaf = "leaf".encode("utf-16-le")
    assert sum(1 for record in records if record.tag == tags.PARA_TEXT and leaf in record.payload) == 1


def test_record_budget_counts_the_records_of_every_writer_that_shares_it() -> None:
    from docengine.engines.hwpx.record_writer import RecordBudget, RecordWriter, SynthesisTooLarge

    budget = RecordBudget(
        LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX]), 3, 1 << 20, max_row_span_cost=0, max_control_cost=0
    )
    doc_info, section = RecordWriter(budget), RecordWriter(budget)
    doc_info.add(tags.PARA_TEXT, 0, b"")
    doc_info.add(tags.PARA_TEXT, 0, b"")
    section.add(tags.PARA_TEXT, 0, b"")

    with pytest.raises(SynthesisTooLarge, match="레코드 4개"):
        section.add(tags.PARA_TEXT, 0, b"")


def test_record_budget_counts_the_bytes_of_every_writer_that_shares_it() -> None:
    from docengine.engines.hwpx.record_writer import RecordBudget, RecordWriter, SynthesisTooLarge

    budget = RecordBudget(
        LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX]), 100, 100, max_row_span_cost=0, max_control_cost=0
    )
    doc_info, section = RecordWriter(budget), RecordWriter(budget)
    doc_info.add(tags.PARA_TEXT, 0, bytes(60))

    with pytest.raises(SynthesisTooLarge, match="바이트"):
        section.add(tags.PARA_TEXT, 0, bytes(60))


def test_hwpx_whose_synthesized_records_pass_the_container_limit_keeps_the_flow_view(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from docengine.engines.hwp.binary.container import Limits

    monkeypatch.setattr("docengine.engines.hwpx.hwp_document.SYNTHESIS_LIMITS", Limits(max_records=60), raising=False)
    more = "".join(
        f'<hp:p id="{index}" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0"><hp:t>문단</hp:t></hp:run></hp:p>'
        for index in range(1, 40)
    )

    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>", more)))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert "레코드 61개" in hwpx.canonical.warnings[0].message and "60" in hwpx.canonical.warnings[0].message
    assert len([element for element in iter_all_elements(hwpx.canonical.document) if element.text]) == 40


def one_cell_table(row_count: str = "1", col_count: str = "1", col_span: str = "1", row_span: str = "1") -> str:
    return (
        f'<hp:tbl id="1" rowCnt="{row_count}" colCnt="{col_count}" cellSpacing="0" borderFillIDRef="1" pageBreak="CELL">'
        '<hp:sz width="42000" height="1000" widthRelTo="ABSOLUTE" heightRelTo="ABSOLUTE"/>'
        '<hp:pos treatAsChar="0" flowWithText="1" vertRelTo="PARA" horzRelTo="COLUMN" vertAlign="TOP" horzAlign="LEFT"/>'
        '<hp:tr><hp:tc borderFillIDRef="1"><hp:subList><hp:p id="0" paraPrIDRef="0" styleIDRef="0">'
        '<hp:run charPrIDRef="0"><hp:t>칸</hp:t></hp:run></hp:p></hp:subList>'
        f'<hp:cellAddr colAddr="0" rowAddr="0"/><hp:cellSpan colSpan="{col_span}" rowSpan="{row_span}"/>'
        '<hp:cellSz width="42000" height="1000"/><hp:cellMargin left="141" right="141" top="141" bottom="141"/>'
        "</hp:tc></hp:tr></hp:tbl>"
    )


def table_and_cell(records: list) -> tuple:
    from docengine.engines.hwp.binary.models import controls as models

    table = models.Table.decode(next(record.payload for record in records if record.tag == tags.TABLE))
    cell = models.CellListHeader.decode(next(record.payload for record in records if record.tag == tags.LIST_HEADER))
    return table, cell


def test_table_rows_are_the_rows_present_not_the_row_count_attribute() -> None:
    table, _ = table_and_cell(synthesized_records(hwpx_bytes(section_xml(one_cell_table(row_count="65535")))))

    assert (table.rows, list(table.row_cell_counts)) == (1, [1])


def test_negative_table_columns_and_cell_spans_become_one() -> None:
    hostile = one_cell_table(col_count="-1", col_span="-1", row_span="-1")

    table, cell = table_and_cell(synthesized_records(hwpx_bytes(section_xml(hostile))))

    assert (table.rows, table.cols) == (1, 1)
    assert (cell.col, cell.row, cell.col_span, cell.row_span) == (0, 0, 1, 1)


def test_cell_span_larger_than_the_grid_is_cut_at_the_grid_edge() -> None:
    hostile = one_cell_table(col_count="2", col_span="60000", row_span="60000")

    table, cell = table_and_cell(synthesized_records(hwpx_bytes(section_xml(hostile))))

    assert (table.rows, table.cols) == (1, 2)
    assert (cell.col_span, cell.row_span) == (2, 1)


def table_with_one_cell_over_four_rows() -> str:
    # 칸 하나가 4행을 병합하고 나머지 3행은 비어 있다. 행 병합 비용 = (4 - 1) × 4행 = 12
    return one_cell_table(row_count="4", row_span="4").replace(
        "</hp:tr></hp:tbl>", "</hp:tr><hp:tr/><hp:tr/><hp:tr/></hp:tbl>"
    )


def test_row_spans_at_the_row_span_cost_limit_are_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwpx.hwp_document.HWPX_LAYOUT_MAX_ROW_SPAN_COST", 12, raising=False)

    hwpx = Converted(hwpx_bytes(section_xml(table_with_one_cell_over_four_rows())))

    assert len(hwpx.emitted_pages) == 1 and hwpx.canonical.warnings == ()


def test_row_spans_over_the_row_span_cost_limit_keep_the_flow_view(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwpx.hwp_document.HWPX_LAYOUT_MAX_ROW_SPAN_COST", 11, raising=False)

    hwpx = Converted(hwpx_bytes(section_xml(table_with_one_cell_over_four_rows())))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert "행 병합" in hwpx.canonical.warnings[0].message and "12" in hwpx.canonical.warnings[0].message
    assert [e.text for e in iter_all_elements(hwpx.canonical.document) if e.text and not e.children] == ["칸"]


def paragraph_with_three_tables() -> str:
    # 첫 문단의 컨트롤 2개(구역 정의, 단 정의)와 둘째 문단의 표 3개: 컨트롤 비용 = 2² + 3² = 13
    tables = one_cell_table() * 3
    return f'<hp:p id="1" paraPrIDRef="0" styleIDRef="0"><hp:run charPrIDRef="0">{tables}</hp:run></hp:p>'


def test_controls_of_a_paragraph_at_the_control_cost_limit_are_laid_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docengine.engines.hwpx.hwp_document.HWPX_LAYOUT_MAX_CONTROL_COST", 13, raising=False)

    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>", paragraph_with_three_tables())))

    assert len(hwpx.emitted_pages) == 1 and hwpx.canonical.warnings == ()


def test_controls_of_a_paragraph_over_the_control_cost_limit_keep_the_flow_view(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("docengine.engines.hwpx.hwp_document.HWPX_LAYOUT_MAX_CONTROL_COST", 12, raising=False)

    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>첫 문단</hp:t>", paragraph_with_three_tables())))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert "컨트롤" in hwpx.canonical.warnings[0].message and "13" in hwpx.canonical.warnings[0].message


def test_negative_outline_level_is_laid_out_as_the_first_level() -> None:
    header = header_xml().replace(
        '<hh:heading type="NONE" idRef="0" level="0"/>', '<hh:heading type="OUTLINE" idRef="0" level="-3"/>'
    )

    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>개요 문단</hp:t>"), header))

    assert len(hwpx.emitted_pages) == 1
    assert [warning.code for warning in hwpx.canonical.warnings if warning.code is WarningCode.RENDER_DEGRADED] == []


@pytest.mark.parametrize("part", ["version.xml", "Contents/masterpage0.xml"])
def test_broken_optional_part_keeps_the_flow_view_instead_of_failing_the_document(part: str) -> None:
    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>본문은 읽힌다</hp:t>"), parts={part: "<broken><xml"}))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert part in hwpx.canonical.warnings[0].message
    assert [e.text for e in iter_all_elements(hwpx.canonical.document) if e.text] == ["본문은 읽힌다"]


def test_layout_failure_after_the_first_page_keeps_the_flow_view_and_emits_no_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from docengine.engines.hwp_layout import render_pages

    def fail_after_first_page(document, *, options, on_page):
        render_pages(document, options=options, on_page=on_page)
        raise RuntimeError("둘째 쪽에서 멈춤")

    monkeypatch.setattr("docengine.engines.hwpx.engine.render_pages", fail_after_first_page, raising=False)

    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>그리다 실패</hp:t>")))

    assert hwpx.emitted_pages == [] and hwpx.canonical.pages == ()
    assert [warning.code for warning in hwpx.canonical.warnings] == [WarningCode.RENDER_DEGRADED]
    assert "RuntimeError: 둘째 쪽에서 멈춤" in hwpx.canonical.warnings[0].message
    assert [e.text for e in iter_all_elements(hwpx.canonical.document) if e.text] == ["그리다 실패"]


@pytest.mark.parametrize(
    "error",
    [
        ParseError(ErrorCode.LIMIT_EXCEEDED, "쪽 수 상한"),
        ParseError(ErrorCode.TIMEOUT, "시간 상한"),
        MemoryError("메모리"),
    ],
)
def test_limit_and_memory_errors_during_layout_are_not_turned_into_a_flow_view(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail(document, *, options, on_page):
        raise error

    monkeypatch.setattr("docengine.engines.hwpx.engine.render_pages", fail, raising=False)

    with pytest.raises(type(error)) as raised:
        Converted(hwpx_bytes(section_xml("<hp:t>상한</hp:t>")))

    assert raised.value is error


@pytest.mark.parametrize(
    ("app_version", "expected"),
    # 짝 표본을 만든 변환기(10.0.0.5060)는 색을 #BBGGRR로 적고, 그 밖의 한글은 #RRGGBB로 적는다.
    [(OLD_CONVERTER, "#0000ff"), (HANGUL_2020, "#ff0000"), (None, "#ff0000")],
)
def test_color_text_is_read_as_bgr_only_for_app_version_10_0_0_5060(app_version: str | None, expected: str) -> None:
    hwpx = Converted(hwpx_bytes(section_xml("<hp:t>색</hp:t>"), header_xml(text_color="#FF0000"), app_version))

    assert [run.color for run in glyph_runs(hwpx.canonical)] == [expected]


def test_paragraph_margin_written_twice_uses_the_doubled_default_value() -> None:
    # hp:case는 새 단위(1500HU), hp:default는 hwp5가 저장하는 2배 값(3000)이다. 조판은 저장값을 반으로 읽는다.
    doubled = (
        '<hp:switch><hp:case hp:required-namespace="http://www.hancom.co.kr/hwpml/2016/HwpUnitChar">'
        + MARGIN.replace('<hc:left value="0"/>', '<hc:left value="1500"/>')
        + "</hp:case><hp:default>"
        + MARGIN.replace('<hc:left value="0"/>', '<hc:left value="3000"/>')
        + "</hp:default></hp:switch>"
    )

    plain = Converted(hwpx_bytes(section_xml("<hp:t>여백</hp:t>")))
    indented = Converted(hwpx_bytes(section_xml("<hp:t>여백</hp:t>"), header_xml(margin=doubled)))

    starts = [run.x[0] for hwpx in (plain, indented) for run in glyph_runs(hwpx.canonical)]
    assert len(starts) == 2
    assert starts[1] - starts[0] == pytest.approx(15.0, abs=0.12)


def test_highlight_marks_take_no_character_position_in_the_paragraph_text() -> None:
    from docengine.engines.hwpx.document import open_hwpx, read_source
    from docengine.engines.hwpx.hwp_document import synthesize

    marked = '<hp:markpenBegin color="#FFFF00"/><hp:t>형광</hp:t><hp:markpenEnd/><hp:t>펜</hp:t>'
    guard = LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    with open_hwpx(hwpx_bytes(section_xml(marked)), guard) as archive:
        document = synthesize(archive, guard, read_source(archive, guard)).document
        paragraph = document.paragraph(0, 0)

    # 구역 정의·단 정의 컨트롤(8자리씩) 뒤에 글 세 글자와 문단 끝이 온다. 형광펜 표식은 자리를 차지하지 않는다.
    assert [position for position, item in paragraph.items if isinstance(item, str)] == [16, 17, 18, 19]
    assert paragraph.text == "형광펜\r"


def test_note_number_comes_from_the_auto_number_inside_the_note() -> None:
    from docengine.engines.hwp.binary.models.controls import NoteCtrl
    from docengine.engines.hwpx.document import open_hwpx, read_source
    from docengine.engines.hwpx.hwp_document import synthesize

    note = (
        '<hp:t>본문</hp:t><hp:ctrl><hp:footNote><hp:subList><hp:p id="0" paraPrIDRef="0" styleIDRef="0">'
        '<hp:run charPrIDRef="0"><hp:ctrl><hp:autoNum num="7" numType="FOOTNOTE">'
        '<hp:autoNumFormat type="LATIN_SMALL" userChar="" prefixChar="(" suffixChar=")" supscript="0"/>'
        "</hp:autoNum></hp:ctrl><hp:t> 각주 글</hp:t></hp:run></hp:p></hp:subList></hp:footNote></hp:ctrl>"
    )
    guard = LimitGuard(DEFAULT_LIMITS[FormatCode.HWPX])
    with open_hwpx(hwpx_bytes(section_xml(note)), guard) as archive:
        document = synthesize(archive, guard, read_source(archive, guard)).document
        notes = [node.model for node in document.sections[0].walk() if isinstance(node.model, NoteCtrl)]

    assert [(n.number, chr(n.prefix_char), chr(n.suffix_char), n.number_shape) for n in notes] == [(7, "(", ")", 5)]


def test_object_without_matching_records_keeps_its_place_and_is_reported() -> None:
    art = (
        '<hp:textart id="1" zOrder="0" numberingType="PICTURE" textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" '
        'text="글맵시"><hp:sz width="6000" widthRelTo="ABSOLUTE" height="1000" heightRelTo="ABSOLUTE" protect="0"/>'
        '<hp:pos treatAsChar="1" vertRelTo="PARA" horzRelTo="PARA" vertAlign="TOP" horzAlign="LEFT" '
        'vertOffset="0" horzOffset="0"/><hp:outMargin left="0" right="0" top="0" bottom="0"/></hp:textart>'
    )

    plain = Converted(hwpx_bytes(section_xml("<hp:t>뒤</hp:t>")))
    after_object = Converted(hwpx_bytes(section_xml(art + "<hp:t>뒤</hp:t>")))

    warnings = [(warning.code, warning.message) for warning in after_object.canonical.warnings]
    assert warnings == [(WarningCode.UNSUPPORTED_CONTROL, "쪽에 그리지 못한 개체 textart 1개")]
    # 글자처럼 취급하는 개체의 폭 6000HU(60pt)만큼 뒤 글자가 밀린다.
    starts = [run.x[0] for hwpx in (plain, after_object) for run in glyph_runs(hwpx.canonical)]
    assert starts[1] - starts[0] == pytest.approx(60.0, abs=0.12)
