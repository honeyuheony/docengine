"""형식별 풀린 크기·기록 수·쪽 수·처리 시간·변환 프로세스 메모리 상한과, 넘으면 LIMIT_EXCEEDED를 올리는 감시기(REQ-ENG-004)."""

import io
import os
import struct
import time
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from docengine.errors import ErrorCode, ParseError
from docengine.model import FormatCode
from docengine.model.grid import GridBudget

_ZIP_CHUNK = 1 << 16
_EOCD_SIG = b"PK\x05\x06"
_EOCD64_SIG = b"PK\x06\x06"
_EOCD64_LOCATOR_SIG = b"PK\x06\x07"
_EOCD_MIN_LEN = 22
_EOCD64_LOCATOR_LEN = 20
_EOCD64_MIN_LEN = 56
_ZIP_MAX_COMMENT = (1 << 16) - 1

#: 측정함(2026-12-12, o-office.csv ZIP 88건·REA_HWP_CORPUS .hwpx 46건 합계 134건, 확장 공개 말뭉치 625건 동일):
#: 멤버 수 최댓값은 1,714(lo-core__fdo76316.docx)이며 상한은 그 약 11.7배다.
DEFAULT_MAX_ZIP_MEMBERS = 20_000
#: 압축비 검사를 적용하는 최소 풀린 크기(1MiB). 작은 XML의 정상 반복 압축을 오탐하지 않기 위한 기준이다.
ZIP_RATIO_MIN_BYTES = 1 << 20
#: 측정함(2026-12-12, 1MiB 이상 멤버 기준): 핵심 134건 최댓값 37.615(poi__bug65649.docx, word/document.xml),
#: 확장 공개 말뭉치 625건 최댓값 41.392(test_emf_docx.docx, word/media/image2.emf),
#: 기존 hwpx 두 상한 채움 시험 입력 276.23(50,326,750/182,192B, data/bench/harden16/hwpx_limit_fixture_ratio.json),
#: 차단 대상 128MiB 단일 멤버 폭탄 약 1,027배. 실제 풀린 바이트는 read_zip_member가 따로 세므로 300배로 상한 안 증폭만 막는다.
#: hwp5는 1MiB 이상으로 풀리는 DocInfo·구역 스트림마다와 그 전체 합에 같은 값을 건다(engines/hwp/layout_cost.py). 측정함(2026-12-17,
#: H1 546건): 스트림 최댓값 9.0배, 전체 합 8.96배(issue2063_huge_cellbreak_table.hwp). 0.0.7에서 342배로 풀리는 52KB 파일(짧은 문단
#: 30만 개)이 129.5초, 구역 16개로 나눠 전체 321.8배인 58KB 파일이 124초 걸렸다(서버).
DEFAULT_MAX_ZIP_RATIO = 300.0
#: 측정함(2026-12-12, 핵심 134건·확장 625건 동일): XML 최대 깊이는 57(govuk__Annex_Examples_-_Resolving_validation_errors_v1_2025-26.docx, word/webSettings.xml)이며
#: 상한은 그 약 6.7배(384)다. 기존 hwpx 깊이 40 중첩 표 시험(XML 깊이 244)을 수용하면서 기존 odf·pptx 깊이 400 중첩 상한 시험과 파이썬 재귀 한도(1,000) 아래에서 막는다.
DEFAULT_MAX_XML_DEPTH = 384


@dataclass(frozen=True)
class Limits:
    max_expanded_bytes: int
    max_records: int
    max_pages: int
    max_seconds: float
    max_zip_members: int = DEFAULT_MAX_ZIP_MEMBERS
    max_zip_ratio: float = DEFAULT_MAX_ZIP_RATIO
    max_xml_depth: int = DEFAULT_MAX_XML_DEPTH
    max_zip_expanded_bytes: int | None = None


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

#: 측정함(2026-11-12, 최소 문단만 있는 합성 hwpx): 문단 하나가 기록 7이고 70만 문단(기록 490만)에서 호출자 최대 RSS 1,618MiB, 엔진 794MiB다.
#: 실제 hwpx 616건(hwpjs 시험 자료, rhwp 표본)의 최대 기록 수는 247,196이다. 측정 기록은 docs/mission/review-fixes.md에 있다.
#: 실제 hwpx 617건의 풀린 XML 바이트(구역·머리말 XML의 합)는 중앙값 106,070, 최댓값 11,495,279라 바이트 상한은 최댓값의 약 4.4배다.
#: 두 상한은 요소 id에 복사되는 긴 구역 번호·칸 주소와 표의 rowCnt·colCnt를 세지 않아, 상한 아래에서 메모리를 3GiB 가까이 쓰는
#: 입력이 있다(측정함, 2026-11-13: 12KB 파일 호출자 2,909MiB). 그런 입력은 아래 변환 프로세스 메모리 상한이 LIMIT_EXCEEDED로 끝낸다.
#: max_zip_expanded_bytes(1GiB)는 읽지 않는 BinData 사진 등을 포함한 ZIP 전체 멤버 선언 크기 합 상한이다.
#: 검증 안 됨: _DEFAULT와 같은 값. 측정함(2026-12-12, REA_HWP_CORPUS .hwpx 46건): 전체 멤버 선언 크기 합 최댓값 825,216바이트(noori.hwpx).
#: XML 부품(Contents/header.xml·Contents/section*.xml) 선언 크기 합은 hwpx.document에서 max_expanded_bytes(48MiB)로 따로 선검사한다.
_HWPX = replace(_DEFAULT, max_expanded_bytes=48 << 20, max_zip_expanded_bytes=1 << 30, max_records=4_900_000)

_OWN_LIMITS = {
    FormatCode.CSV: _CSV, FormatCode.XLSX: _XLSX, FormatCode.HTML: _HTML, FormatCode.DOCX: _DOCX, FormatCode.PPTX: _PPTX,
    FormatCode.ODT: _ODT_ODP, FormatCode.ODP: _ODT_ODP, FormatCode.ODS: _ODS, FormatCode.HWPX: _HWPX,
}  # fmt: skip
#: 형식 코드별 상한. csv·xlsx·html·docx·pptx·ODF는 칸·요소·기록 수가 메모리를 먼저 넘겨 따로 둔다.
DEFAULT_LIMITS: Mapping[FormatCode, Limits] = MappingProxyType(
    _OWN_LIMITS | {fmt: _DEFAULT for fmt in FormatCode if fmt not in _OWN_LIMITS}
)


def limits_for(fmt: FormatCode | None) -> Limits:
    return DEFAULT_LIMITS[fmt] if fmt is not None else _DEFAULT


#: 엔진 프로세스와 출력 생성 프로세스 하나의 주소 공간(RLIMIT_AS) 상한을 형식과 상관없이 바꾸는 환경 변수(MiB 단위 양의 정수).
MEMORY_LIMIT_ENV = "DOCENGINE_MEMORY_LIMIT_MIB"
_MIB = 1 << 20
#: 기본값은 TH-61(문서 하나 RSS 2GiB)이다. 주소 공간이 RSS보다 커서 이 값 아래면 RSS도 2GiB 아래다.
#: 측정함(2026-11-27, 이 기계): 정상 큰 pdf의 엔진 프로세스 VmPeak는 ODL 최대 파일 660MiB, A2 600dpi 스캔 한 쪽(OCR 켬) 1,053MiB다.
#: LibreOffice를 부르는 형식은 docker 클라이언트(Go)도 이 상한을 물려받는다. docker run은 ulimit -v 1,900,000KiB(1,855MiB)에서 3번 중 1번, 2,097,152KiB(2,048MiB)에서 10번 모두 됐다.
#: 컨테이너 안 soffice는 이 상한을 받지 않으므로 LibreOffice 명령 틀의 {memory_mib}로 같은 값을 docker --memory에 넘긴다(render.backends).
#: 측정함(2026-11-27): 그 틀에서 컨테이너 memory.peak는 govuk__UKGT_1.27.docx(1,867쪽) 1,239MiB, docx 폭탄 3,575MiB(상한 3,584MiB)였다.
_MEMORY_MIB_DEFAULT = 2048
#: 측정함(2026-11-27): hwp5 big_file(16,384쪽)의 엔진 프로세스 VmPeak 4,174MiB(정본 JSON·뷰 패키지까지 만든 값)의 약 1.5배다.
_HWP5_MEMORY_MIB = 6144
#: 측정함(2026-11-27): govuk__UKGT_1.27.docx(1,867쪽)의 엔진 프로세스 VmPeak는 정본 JSON까지 2,592MiB, 뷰 패키지까지 3,090MiB다.
#: 여유가 16%뿐이다. 1,050바이트 docx 폭탄(칸 없는 행 1,200개 × gridAfter=1000)은 정본 JSON까지 4,078MiB라 이 값에서 끝난다.
_DOCX_MEMORY_MIB = 3584
#: 측정함(2026-11-27, 12코어, OCR 켬, parse·package 중 큰 값): 그림 엔진 VmPeak(VmHWM)는 A3 600dpi png 1,438(1,152)MiB, A2 600dpi png 2,276(1,900)MiB,
#: 화소 상한(image.decode.MAX_PIXELS)에 닿는 10000×15000 png 2,297(2,001)MiB다. 값은 그 최댓값의 1.34배다.
#: OpenBLAS를 12스레드로 정하면 A2 png가 2,626MiB다(엔진 프로세스 기본은 1스레드). OCR 모델이 없으면 그림은 MISSING_COMPONENT로 끝나고 엔진 VmPeak는 251MiB 이하다.
_IMAGE_MEMORY_MIB = 3072
#: hwpx도 hwp5와 같은 한글 조판(hwp_layout)으로 쪽을 만들어 같은 값을 쓴다. 조판하는 크기는 HWPX_LAYOUT_MAX_CHARS가 묶는다.
#: 측정함(2026-12-17, 이 기계, 지은 hwpx): 엔진 프로세스 최대 RSS는 2,000문단 280만 자 2,124MiB, 72,000문단 202만 자 1,915MiB,
#: 2,400문단 336만 자 2,490MiB다. 2,048MiB에서는 80,000문단 문서가 54초 뒤 LIMIT_EXCEEDED로 끝났다(0.0.6은 흐름 보기로 성공).
_HWPX_MEMORY_MIB = _HWP5_MEMORY_MIB
_MEMORY_MIB: Mapping[FormatCode, int] = MappingProxyType(
    {
        FormatCode.HWP5: _HWP5_MEMORY_MIB,
        FormatCode.HWPX: _HWPX_MEMORY_MIB,
        FormatCode.DOCX: _DOCX_MEMORY_MIB,
        FormatCode.IMAGE: _IMAGE_MEMORY_MIB,
    }
)
#: 문단 하나를 글자 몇 자로 셀지. 측정함(2026-12-17): 조판 메모리는 글자당 약 0.73KB, 문단당 5~13KB(실제 문서를 늘린 것이 13KB)라 18자를 올림했다.
HWPX_LAYOUT_CHARS_PER_PARAGRAPH = 20
#: hwpx를 쪽으로 조판하는 글자 환산 크기(글자 수 + 문단 수 × HWPX_LAYOUT_CHARS_PER_PARAGRAPH) 상한. 넘으면 조판하지 않고 흐름 보기만 낸다.
#: 0.0.6에서 흐름 보기로 성공하던 큰 hwpx가 조판 시간·메모리 상한에 걸려 실패로 바뀌지 않게 둔다.
#: 측정함(2026-12-17, 이 기계, 서버 outputs=package,chunks,markdown): 글자 환산 350만(2,500문단 345만 자, 1,708쪽)은 155.8초라
#: 서버 시간 상한 300초의 절반(150초)을 넘는다. 300만은 2,500문단 295만 자(1,464쪽)가 127.6초·작업자 VmHWM 2,740MiB·VmPeak 3,023MiB,
#: 62,500문단 175만 자(1,525쪽)가 70.5초·VmHWM 1,955MiB다. 메모리는 그 비율로 약 436만에서 4,096MiB라 시간이 먼저 닿는다.
HWPX_LAYOUT_MAX_CHARS = 3_000_000
#: 이 크기(pt)보다 큰 글자는 글자 환산 크기에서 (크기 ÷ 이 값)²자로 센다. 쪽 깨짐 신호(view.breakage)가 글자 상자를 20pt 격자에 올려
#: 넓이만큼 돈다. 측정함(2026-12-17): 4,000자가 500pt면 0.7초, 4,096pt면 20초 안에 끝나지 않았다.
#: hwp5는 셈법이 다르다: 글자 환산 크기 전체가 아니라 이 크기보다 큰 글자의 넓이 초과분 (크기 ÷ 이 값)² - 1의 합에만 HWPX_LAYOUT_MAX_CHARS를
#: 건다. H1의 big_file(글자 환산 472만)이 0.0.7 서버에서 107.7초에 성공하므로 전체 크기에 걸면 실패로 바뀐다. 조판 중에도 쪽에 그린 글자로
#: 같은 값을 다시 센다(머리말·바탕쪽 반복). 측정함(2026-12-17, H1 546건, 공백 제외): 초과분 최댓값은 조판 전 4,344, 쪽에 그린 글자
#: 210,144(둘 다 2025 행정업무운영 편람(최종).hwp). 0.0.7 서버에서 4,096pt 글자 5,389자 hwp5가 84.6초 걸렸다.
HWPX_LAYOUT_LARGE_LETTER_PT = 20.0
#: 표의 행 병합 비용(칸마다 (병합한 행 수 - 1) × 그 표의 행 수, 문서 전체의 합) 상한. 넘으면 조판하지 않고 흐름 보기만 낸다.
#: 측정함(2026-12-17, 이 기계): 칸 하나가 N행을 병합하고 나머지 행이 빈 표의 조판이 N=8,000에서 0.81초, 32,000에서 11.8초로
#: N²에 비례하고 65,535는 20초 안에 끝나지 않았다(ZIP 2KB). 10억은 약 12초다.
#: hwp5에도 같은 값을 건다. 표의 행 수는 조판처럼 max(표 행 수, 칸 행 + 병합 행 수)로 센다. 측정함(2026-12-17): H1 548건 최댓값 1,819,422
#: (task2287__1342000_edu_curriculum_map.hwp), 0.0.7 서버에서 65,535행을 병합한 3.5KB hwp5가 50.3초 걸렸다.
HWPX_LAYOUT_MAX_ROW_SPAN_COST = 1_000_000_000
#: 문단마다 (컨트롤 수)²을 더한 컨트롤 비용의 문서 전체 상한. 넘으면 조판하지 않고 흐름 보기만 낸다.
#: 측정함(2026-12-17, 이 기계): 한 문단에 빈 표 500개면 0.23초, 5,000개면 15.1초로 개수²에 비례한다(떠 있는 개체마다 문단의
#: 컨트롤을 모두 다시 본다). 1,600만(한 문단 4,000개)은 약 10초다.
#: hwp5에도 같은 값을 건다. 측정함(2026-12-17): H1 548건 최댓값 16,388(sample_hwp__big_file.hwp), 0.0.7 서버에서 한 문단에 빈 표
#: 5,000개인 hwp5가 35.9초, 8,000개가 84.1초 걸렸다.
HWPX_LAYOUT_MAX_CONTROL_COST = 16_000_000


def memory_limit_bytes(fmt: FormatCode | None) -> int:
    """형식의 변환 프로세스 주소 공간 상한. MEMORY_LIMIT_ENV가 있으면 그 값을 모든 형식에 쓴다."""
    configured = os.environ.get(MEMORY_LIMIT_ENV, "").strip()
    if not configured:
        return (_MEMORY_MIB.get(fmt, _MEMORY_MIB_DEFAULT) if fmt is not None else _MEMORY_MIB_DEFAULT) * _MIB
    if not configured.isdecimal() or int(configured) <= 0:
        raise ValueError(f"{MEMORY_LIMIT_ENV}는 MiB 단위 양의 정수여야 한다: {configured!r}")
    return int(configured) * _MIB


def limit_exceeded_by_memory(limit_bytes: int) -> ParseError:
    return ParseError(
        ErrorCode.LIMIT_EXCEEDED,
        f"변환 프로세스 메모리가 상한 {limit_bytes // _MIB}MiB를 넘었다. 믿을 수 있는 문서면 {MEMORY_LIMIT_ENV}로 상한을 올린다",
    )


#: 표 격자 기준(docengine.model.grid). 파일에 적힌 행·열 수와 병합 크기를 믿지 않고, 격자 자리 수를 실제 칸 수와 비교한다.
#: 표 하나는 「자리 수 ≤ GRID_SLOTS_PER_CELL(16) × 칸 수 + GRID_SLOTS_SLACK(65,536)」, 문서 하나는 「자리 수 합 ≤ MAX_GRID_SLOTS(400만)」를 지킨다.
#: 측정함(2026-11-13, 2606753, 정상 문서 1,314건의 표 8,321개와 시트 828장): 자리 ÷ 칸 최댓값은 hwp5 11.1, docx 11.8이다.
#: 시트는 값 칸 수로 세며 65,536자리를 넘는 시트에 필요한 배수가 최대 6.4(65016.xlsx)라 16배는 2.5배 여유다.
#: 여유 65,536자리(UINT16 상한)는 작은 표·시트를 배수와 상관없이 받는다. 문서 자리 합 최댓값은 379,130(65016.xlsx)이다.
#: 문서 상한 400만은 그 10배다. 400만 자리 근처의 최대 RSS는 칸 요소를 자리마다 만들지 않는 hwp 표와 정본 JSON에서만 측정했다(215MiB 이하).
#: 채움 칸을 자리마다 만드는 엔진(docx·odt·pptx·md)은 이 상한 아래에서도 2GiB를 넘는다(검토 측정, docs/mission/table-guard.md).
#: 자리마다 되풀이해 넣는 글자(병합 칸 글의 flatten 복사, 칸 id의 시트 이름·html 채움 칸의 표 주소, ods 반복 표기 칸의 글과
#: 글꼴 이름, xlsx 공유 문자열, 시트 보기의 고정 칸 style)는 문서마다 MAX_GRID_TEXT(3,200만 자)까지 받는다. 자리 수만 세면 자리 하나에 긴 글이
#: 복제되는 입력(시트 이름 3,000자 × 65,536자리)이 기준을 통과한 뒤 2GiB를 넘었다.
#: 측정함(2026-11-13, 50d69af, 정상 문서 1,411건): 문서별 최댓값은 65016.xlsx 약 770만 자(시트 이름 722만 자)로 상한은 그 4.1배다.
#: 상한 바로 아래 입력의 최대 RSS는 호출자 614MiB(시트 이름 480자 × 65,536자리 ods)였고, 이름이 이모지면 json 1,193MiB였다(검토 측정).
#: 세는 곳은 이 목록뿐이다. xlsx 숫자 서식 글, 채움 칸, 청크 머리글처럼 세지 않는 복제는 docs/mission/table-guard.md에 적었다.
#: 값은 model에 둔다. model·view는 engines를 import하지 않는다(정의서 3.1, test_req_nfr_060).
class LimitGuard:
    def __init__(self, limits: Limits, clock: Callable[[], float] = time.monotonic) -> None:
        self.limits = limits
        self._clock = clock
        self._started = clock()
        self.expanded_bytes = 0
        self.records = 0
        self.pages = 0
        self.grids = GridBudget()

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

    def check_pages(self, count: int) -> None:
        if count > self.limits.max_pages:
            raise ParseError(ErrorCode.LIMIT_EXCEEDED, f"쪽 수가 상한 {self.limits.max_pages}쪽을 넘었다")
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

    def read_zip_member(self, archive: zipfile.ZipFile, name: str | zipfile.ZipInfo) -> bytes:
        """ZIP 머리의 크기 선언을 믿지 않고, 실제로 풀리는 바이트를 세며 읽는다."""
        chunks: list[bytes] = []
        with archive.open(name) as member:
            while chunk := member.read(_ZIP_CHUNK):
                self.add_expanded(len(chunk))
                chunks.append(chunk)
        return b"".join(chunks)


def _find_eocd_offset(data: bytes) -> int:
    size = len(data)
    if size < _EOCD_MIN_LEN:
        raise ParseError(ErrorCode.CORRUPT, "ZIP 끝 디렉터리(EOCD)를 찾을 수 없다")
    tail_pos = size - _EOCD_MIN_LEN
    if data[tail_pos : tail_pos + 4] == _EOCD_SIG and data[size - 2 :] == b"\x00\x00":
        return tail_pos
    search_start = max(size - _ZIP_MAX_COMMENT - _EOCD_MIN_LEN, 0)
    eocd_pos = data.rfind(_EOCD_SIG, search_start)
    if eocd_pos < 0 or eocd_pos + _EOCD_MIN_LEN > size:
        raise ParseError(ErrorCode.CORRUPT, "ZIP 끝 디렉터리(EOCD)를 찾을 수 없다")
    return eocd_pos


def check_zip_bounds(data: bytes, archive: zipfile.ZipFile) -> None:
    """zipfile과 같은 방식으로 EOCD를 찾아 첫 로컬 헤더 0바이트와 중앙 디렉터리 경계·개수 정합을 검사한다."""
    eocd_pos = _find_eocd_offset(data)
    declared_comment_len = struct.unpack_from("<H", data, eocd_pos + 20)[0]
    if eocd_pos + _EOCD_MIN_LEN + declared_comment_len > len(data) or declared_comment_len != len(archive.comment):
        raise ParseError(ErrorCode.CORRUPT, "ZIP 끝 디렉터리 주석 길이가 파일 범위와 맞지 않는다")
    locator_pos = eocd_pos - _EOCD64_LOCATOR_LEN
    if locator_pos >= 0 and data[locator_pos : locator_pos + 4] == _EOCD64_LOCATOR_SIG:
        eocd64_offset = struct.unpack_from("<Q", data, locator_pos + 8)[0]
        if eocd64_offset + _EOCD64_MIN_LEN > locator_pos or data[eocd64_offset : eocd64_offset + 4] != _EOCD64_SIG:
            raise ParseError(ErrorCode.CORRUPT, "ZIP64 끝 디렉터리 위치가 어긋났다")
        eocd64_size = struct.unpack_from("<Q", data, eocd64_offset + 4)[0]
        if eocd64_offset + 12 + eocd64_size != locator_pos:
            raise ParseError(ErrorCode.CORRUPT, "ZIP64 끝 디렉터리 크기가 어긋났다")
        entries_disk, entries_total, cd_size, cd_offset = struct.unpack_from("<QQQQ", data, eocd64_offset + 24)
        cd_end_expected = eocd64_offset
    else:
        entries_disk, entries_total, cd_size, cd_offset = struct.unpack_from("<HHII", data, eocd_pos + 8)
        cd_end_expected = eocd_pos
    if cd_offset + cd_size != cd_end_expected:
        raise ParseError(ErrorCode.CORRUPT, "ZIP 중앙 디렉터리 끝이 끝 디렉터리 위치와 맞지 않는다")
    infolist = archive.infolist()
    if entries_disk != len(infolist) or entries_total != len(infolist):
        raise ParseError(ErrorCode.CORRUPT, "ZIP 끝 디렉터리 항목 수가 중앙 디렉터리와 맞지 않는다")
    first_offset = min((info.header_offset for info in infolist), default=cd_offset)
    if first_offset != 0:
        raise ParseError(ErrorCode.CORRUPT, f"ZIP 첫 로컬 헤더 위치({first_offset})가 파일 시작(0)이 아니다")


def check_zip_archive(archive: zipfile.ZipFile, limits: Limits, data: bytes | None = None) -> None:
    """멤버를 풀기 전에 경계 정합·멤버 수·중복 이름·선언 풀린 크기 합·압축비를 차례로 검사한다."""
    if data is not None:
        check_zip_bounds(data, archive)
    infolist = archive.infolist()
    if len(infolist) > limits.max_zip_members:
        raise ParseError(
            ErrorCode.LIMIT_EXCEEDED,
            f"ZIP 멤버 수({len(infolist)}개)가 상한 {limits.max_zip_members}개를 넘었다",
        )
    seen: set[str] = set()
    for info in infolist:
        if info.filename in seen:
            raise ParseError(ErrorCode.CORRUPT, f"ZIP에 같은 이름의 멤버가 중복된다: {info.filename}")
        seen.add(info.filename)
    zip_expanded_limit = (
        limits.max_zip_expanded_bytes if limits.max_zip_expanded_bytes is not None else limits.max_expanded_bytes
    )
    total_expanded = sum(info.file_size for info in infolist)
    if total_expanded > zip_expanded_limit:
        raise ParseError(
            ErrorCode.LIMIT_EXCEEDED,
            f"ZIP 선언 풀린 크기 합({total_expanded}바이트)이 상한 {zip_expanded_limit}바이트를 넘었다",
        )
    for info in infolist:
        if info.file_size < ZIP_RATIO_MIN_BYTES:
            continue
        if info.compress_size <= 0:
            raise ParseError(
                ErrorCode.LIMIT_EXCEEDED,
                f"ZIP 항목 {info.filename}의 풀린 크기 대비 압축비가 상한 {limits.max_zip_ratio:g}배를 넘었다",
            )
        ratio = info.file_size / info.compress_size
        if ratio > limits.max_zip_ratio:
            raise ParseError(
                ErrorCode.LIMIT_EXCEEDED,
                f"ZIP 항목 {info.filename}의 풀린 크기 대비 압축비({ratio:.1f}배)가 상한 {limits.max_zip_ratio:g}배를 넘었다",
            )


def open_zip_archive(data: bytes, limits: Limits | None = None) -> zipfile.ZipFile:
    """ZIP 바이트를 열고 경계 정합과 사전 상한을 검사한다."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    try:
        if limits is not None:
            check_zip_archive(archive, limits, data=data)
        else:
            check_zip_bounds(data, archive)
    except BaseException:
        archive.close()
        raise
    return archive


def limit_exceeded_by_time(limits: Limits) -> ParseError:
    return ParseError(ErrorCode.LIMIT_EXCEEDED, f"처리 시간이 상한 {limits.max_seconds}초를 넘었다")
