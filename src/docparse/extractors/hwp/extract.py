"""docparse.extractors.hwp.extract. agent-w가 이 로거로 hwp 추출 경고 수를 센다. 호환 계층은 미완성 호출을 여기에 남긴다.
HwpExtractor는 표본 출력의 필드 이름만 알아 기본값 없이 키워드 전용으로 두었고, 메서드는 출력을 몰라 오류를 낸다."""

import logging
from dataclasses import dataclass

from docparse._gap import CONTRACT_SOURCE, logged_gap
from docparse.document import Element
from docparse.extractors import Extractor
from docparse.layout import Layout

logger = logging.getLogger(__name__)

_NEEDED = f"{CONTRACT_SOURCE}의 extractor_for 메서드 출력"


@dataclass(kw_only=True)
class HwpExtractor(Extractor):
    image_dir: object
    strict: bool
    visible_tables: bool

    def extract(self, path) -> list[Element]:  # type: ignore[no-untyped-def]  # 표본 메서드 모양 그대로다
        raise logged_gap(
            "docparse.extractors.hwp.extract.HwpExtractor.extract", "돌려주는 요소 목록의 정규화 단계", _NEEDED
        )

    def extract_with_layout(self, path, *, document=None) -> tuple[list[Element], Layout]:  # type: ignore[no-untyped-def]
        raise logged_gap("docparse.extractors.hwp.extract.HwpExtractor.extract_with_layout", "Layout의 필드", _NEEDED)

    def header_footer(self, path) -> dict[str, str]:  # type: ignore[no-untyped-def]
        raise logged_gap("docparse.extractors.hwp.extract.HwpExtractor.header_footer", "dict의 키", _NEEDED)

    def signals(self, path) -> dict[int, list[object]]:  # type: ignore[no-untyped-def]
        raise logged_gap("docparse.extractors.hwp.extract.HwpExtractor.signals", "Signal의 필드", _NEEDED)
