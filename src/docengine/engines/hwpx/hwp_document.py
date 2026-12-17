"""hwpx 부품에서 hwp5 스트림 묶음(FileHeader·DocInfo·BodyText·BinData)을 조립해 HwpDocument로 읽는다.

한글 쪽 조판(hwp_layout)이 hwp5 레코드를 읽으므로, hwpx를 같은 레코드로 옮겨 적어 조판 코드를 그대로 쓴다.
"""

from __future__ import annotations

import re
import struct
import zipfile
from collections import Counter
from dataclasses import dataclass
from xml.etree.ElementTree import Element

from docengine.engines.hwp.binary import HwpDocument, LimitExceededError, record_id
from docengine.engines.hwp.binary.container import SIGNATURE, HwpContainer, Limits
from docengine.engines.hwp.binary.models import load_all
from docengine.engines.limits import HWPX_LAYOUT_MAX_CONTROL_COST, HWPX_LAYOUT_MAX_ROW_SPAN_COST, LimitGuard

from .docinfo_records import DocInfoRecords, extension_of
from .document import HwpxSource, _parsed_part, picture_budget_bytes, read_member_within
from .owpml_values import BGR_APP_VERSION, Colors, integer
from .record_writer import RecordBudget
from .section_records import SectionRecords

_VERSION_PART = "version.xml"
_MASTER_PAGE_PART = re.compile(r"Contents/masterpage\d+\.xml")
#: version.xml이 없거나 값이 이상할 때 쓰는 파일 버전. 짝 표본의 hwpx가 적는 값이다.
_DEFAULT_VERSION = (5, 1, 0, 1)
#: hwp5 OLE BinData는 복합 파일 앞에 그 길이(u32)를 둔다(hwp_layout/ole.py). hwpx 부품은 복합 파일 그대로다.
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@dataclass
class SynthesizedDocument:
    document: HwpDocument
    #: 원본 위치("구역:index") → 그 레코드가 나타내는 XML 요소(문단, 표, 요소를 만드는 컨트롤, 그림을 담은 개체).
    located: dict[str, Element]
    #: 표 칸 첫 문단의 원본 위치 → 칸 요소(tc).
    cell_firsts: dict[str, Element]
    #: 대응 레코드가 없어 그리지 않은 개체의 요소 이름별 수.
    unsupported: Counter[str]
    #: 모든 구역에 쪽 정의(hp:pagePr)가 있는가. 없는 구역은 쪽 크기를 알 수 없어 조판할 수 없다.
    has_page_definition: bool


class _Streams(dict[str, bytes]):
    """hwp5 스트림 이름 → 바이트. BinData는 조판이 처음 꺼낼 때 ZIP에서 풀고, 부품마다 그림 예산에 한 번만 센다."""

    def __init__(self, archive: zipfile.ZipFile, guard: LimitGuard, parts: dict[str, str]) -> None:
        super().__init__()
        self._archive = archive
        self._guard = guard
        #: BinData 스트림 이름 → ZIP 부품 경로.
        self._parts = parts
        #: 문서 그림 예산(바이트). HwpContainer의 BinData 상한도 이 값으로 맞춘다.
        self.budget = picture_budget_bytes(guard)
        self._sizes: dict[str, int] = {}
        for name in parts:
            super().__setitem__(name, b"")

    def __getitem__(self, name: str) -> bytes:
        part = self._parts.get(name)
        if part is None:
            return super().__getitem__(name)
        others = sum(size for other, size in self._sizes.items() if other != name)
        data, spent = read_member_within(self._archive, self._guard, part, self.budget - others)
        if data is None:
            self._sizes[name] = spent
            raise LimitExceededError(f"그림 부품 {part}이 문서 그림 예산 {self.budget}바이트를 넘는다")
        self._sizes[name] = len(data)
        if data.startswith(_OLE_MAGIC):
            return struct.pack("<I", len(data)) + data
        return data


def _file_header(version: tuple[int, int, int, int]) -> bytes:
    """압축·암호가 없는 hwp5 FileHeader 256바이트: 서명 32바이트, 버전(u32), 속성(u32)."""
    header = bytearray(256)
    header[: len(SIGNATURE)] = SIGNATURE
    major, minor, micro, build = version
    struct.pack_into("<II", header, 32, major << 24 | minor << 16 | micro << 8 | build, 0)
    return bytes(header)


def _version(
    archive: zipfile.ZipFile, names: frozenset[str], guard: LimitGuard
) -> tuple[tuple[int, int, int, int], str]:
    """(파일 버전, 저장한 프로그램의 appVersion). 조판은 파일 버전이 5.1.0.0 미만인지를 본다."""
    if _VERSION_PART not in names:
        return _DEFAULT_VERSION, ""
    root = _parsed_part(archive, _VERSION_PART, guard)
    numbers = (
        integer(root, "major", 5),
        integer(root, "minor", 1),
        integer(root, "micro"),
        integer(root, "buildNumber", 1),
    )
    if numbers[0] != 5 or not all(0 <= number <= 0xFF for number in numbers):
        return _DEFAULT_VERSION, root.get("appVersion", "")
    return numbers, root.get("appVersion", "")


#: 옮긴 레코드에 거는 상한. hwp5 파일을 읽을 때와 같은 값(레코드 100만 개, 스트림 100MB)이다.
SYNTHESIS_LIMITS = Limits()


def synthesize(archive: zipfile.ZipFile, guard: LimitGuard, source: HwpxSource) -> SynthesizedDocument:
    """source의 header·구역 XML을 레코드 스트림으로 옮겨 HwpDocument를 만든다. BinData는 archive에서 필요할 때 읽는다."""
    load_all()
    names = frozenset(archive.namelist())
    version, app_version = _version(archive, names, guard)
    budget = RecordBudget(
        guard,
        SYNTHESIS_LIMITS.max_records,
        SYNTHESIS_LIMITS.max_stream_bytes,
        HWPX_LAYOUT_MAX_ROW_SPAN_COST,
        HWPX_LAYOUT_MAX_CONTROL_COST,
    )
    info = DocInfoRecords(source.header, source.bin_parts, Colors(bgr=app_version.startswith(BGR_APP_VERSION)), budget)
    master_pages: dict[str, Element] = {}
    for name in sorted(names):
        if _MASTER_PAGE_PART.fullmatch(name):
            root = _parsed_part(archive, name, guard)
            master_pages.setdefault(root.get("id", ""), root)
    bin_streams = {
        f"BinData/BIN{index:04X}.{extension_of(part)}": part for index, (_, part) in enumerate(source.bin_parts, 1)
    }
    streams = _Streams(archive, guard, bin_streams)
    streams["FileHeader"] = _file_header(version)
    streams["DocInfo"] = info.build()
    located: dict[str, Element] = {}
    cell_firsts: dict[str, Element] = {}
    unsupported: Counter[str] = Counter()
    has_page_definition = bool(source.sections)
    for number, root in source.sections:
        section = SectionRecords(info, master_pages, budget)
        streams[f"BodyText/Section{number}"] = section.build(root)
        located.update((record_id(number, index), element) for index, element in section.located.items())
        cell_firsts.update((record_id(number, index), element) for index, element in section.cell_firsts.items())
        unsupported.update(section.unsupported)
        has_page_definition = has_page_definition and next(root.iter("pagePr"), None) is not None
    # BinData 크기는 위 스트림 묶음이 hwpx 그림 예산으로 막으므로 hwp5 기본 상한(항목 64MiB) 대신 같은 예산을 준다.
    limits = Limits(max_bin_data_bytes=streams.budget, max_total_bin_data_bytes=streams.budget)
    document = HwpDocument(HwpContainer(streams, limits=limits))
    return SynthesizedDocument(document, located, cell_firsts, unsupported, has_page_definition)
