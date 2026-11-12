"""형식별 풀린 크기·기록 수·쪽 수·처리 시간 상한과, 넘으면 LIMIT_EXCEEDED를 올리는 감시기(REQ-ENG-004)."""

import time
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode

_ZIP_CHUNK = 1 << 16


@dataclass(frozen=True)
class Limits:
    max_expanded_bytes: int
    max_records: int
    max_pages: int
    max_seconds: float


_DEFAULT = Limits(
    max_expanded_bytes=1 << 30,  # 검증 안 됨: TH-61(문서 하나 RSS 2GiB)의 절반으로 잡은 값
    max_records=10_000_000,  # 검증 안 됨: 정의서에 수치가 없어 정한 값, 말뭉치에서 측정 안 함
    max_pages=100_000,  # 검증 안 됨: 1만 쪽 이상 문서를 받을 여유로 정한 값
    max_seconds=240.0,  # TH-52 상한 300초(TIMEOUT)보다 먼저 LIMIT_EXCEEDED로 끝나도록 둔 값
)

#: 측정함(2026-11-06, 5열 합성 파일): 호출자 프로세스 최대 RSS가 50만 칸 1,485MiB, 60만 칸 1,761MiB, 70만 칸 2,102MiB라
#: TH-61(문서 하나 RSS 2GiB) 안에 드는 60만 칸을 상한으로 둔다. max_records는 csv에서 행×열 칸 수다.
_CSV = replace(_DEFAULT, max_records=600_000)

#: 측정함(2026-11-06, 글·수·날짜 서식을 섞은 5열 합성 파일): 60만 칸 최대 RSS 1,775MiB로 TH-61(문서 하나 RSS 2GiB) 안에 든다. 70만 칸 이상은 측정하지 않았다.
_XLSX = replace(_DEFAULT, max_records=600_000)

#: 측정함(2026-11-06, 합성 문단 80만 개): 호출자 최대 RSS 1,561MiB로 TH-61(문서 하나 RSS 2GiB) 안에 든다. 100만 개는 to_json까지 2,150MiB였다.
#: 검증 안 됨: 256MiB는 원문과 주소 글자를 합친 어림 상한이다. 위키백과 문서는 1MiB 안팎이라 큰 문서로 측정하지 않았다.
_HTML = replace(_DEFAULT, max_expanded_bytes=256 << 20, max_records=800_000)

#: 측정함(2026-11-06, 합성 docx): 기록 490만에서 호출자 최대 RSS 1,693MiB, 엔진 1,118MiB로 TH-61(문서 하나 RSS 2GiB) 안에 든다.
#: 표본 36건 중 가장 큰 govuk__UKGT_1.27.docx가 기록 279만이다. 기록은 XML 노드 수에 요소 수의 4배를 더한 값이다.
_DOCX = replace(_DEFAULT, max_records=5_000_000)

#: 측정함(2026-11-07, tools/measure_office_rss.py, 글자 속성 없는 최소 문단): 문단 하나가 기록 7이고, 57만 문단(기록 399만)의 값은 docs/night7/m3.md에 있다.
_PPTX = replace(_DEFAULT, max_records=4_000_000)

#: 측정함(2026-11-07, tools/measure_office_rss.py): odt·odp 최소 문단 하나가 기록 5이고 50만 문단(기록 250만)에서 호출자 최대 RSS 1,642MiB다.
_ODT_ODP = replace(_DEFAULT, max_records=2_500_000)
#: 측정 값은 docs/night7/m3.md에 있다. 글 칸 하나가 기록 5 안팎이고, xlsx와 달리 부품을 트리로 읽어 메모리를 더 쓴다. 50만 칸은 2,414MiB로 TH-61을 넘었다.
_ODS = replace(_DEFAULT, max_records=1_400_000)

_OWN_LIMITS = {
    FormatCode.CSV: _CSV, FormatCode.XLSX: _XLSX, FormatCode.HTML: _HTML, FormatCode.DOCX: _DOCX, FormatCode.PPTX: _PPTX,
    FormatCode.ODT: _ODT_ODP, FormatCode.ODP: _ODT_ODP, FormatCode.ODS: _ODS,
}  # fmt: skip
#: 형식 코드별 상한. csv·xlsx·html·docx·pptx·ODF는 칸·요소·기록 수가 메모리를 먼저 넘겨 따로 둔다.
DEFAULT_LIMITS: Mapping[FormatCode, Limits] = MappingProxyType(
    _OWN_LIMITS | {fmt: _DEFAULT for fmt in FormatCode if fmt not in _OWN_LIMITS}
)


class LimitGuard:
    def __init__(self, limits: Limits, clock: Callable[[], float] = time.monotonic) -> None:
        self.limits = limits
        self._clock = clock
        self._started = clock()
        self.expanded_bytes = 0
        self.records = 0
        self.pages = 0

    def add_expanded(self, nbytes: int) -> None:
        self.expanded_bytes += nbytes
        if self.expanded_bytes > self.limits.max_expanded_bytes:
            raise ParseError(
                ErrorCode.LIMIT_EXCEEDED, f"풀린 크기가 상한 {self.limits.max_expanded_bytes}바이트를 넘었다"
            )
        self.check_time()

    def add_records(self, count: int = 1) -> None:
        self.records += count
        if self.records > self.limits.max_records:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"기록 수가 상한 {self.limits.max_records}개를 넘었다")
        self.check_time()

    def add_page(self) -> None:
        self.pages += 1
        if self.pages > self.limits.max_pages:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"쪽 수가 상한 {self.limits.max_pages}쪽을 넘었다")
        self.check_time()

    def check_time(self) -> None:
        if self._clock() - self._started > self.limits.max_seconds:
            raise limit_exceeded_by_time(self.limits)

    def remaining_seconds(self) -> float:
        return self.limits.max_seconds - (self._clock() - self._started)

    def read_zip_member(self, archive: zipfile.ZipFile, name: str) -> bytes:
        """ZIP 머리의 크기 선언을 믿지 않고, 실제로 풀리는 바이트를 세며 읽는다."""
        chunks: list[bytes] = []
        with archive.open(name) as member:
            while chunk := member.read(_ZIP_CHUNK):
                self.add_expanded(len(chunk))
                chunks.append(chunk)
        return b"".join(chunks)


def limit_exceeded_by_time(limits: Limits) -> ParseError:
    return ParseError(ErrorCode.LIMIT_EXCEEDED, f"처리 시간이 상한 {limits.max_seconds}초를 넘었다")
