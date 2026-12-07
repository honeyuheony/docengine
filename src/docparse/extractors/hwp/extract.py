"""docparse.extractors.hwp.extract. agent-w가 이 로거로 hwp 추출 경고 수를 센다. 호환 계층은 미완성 호출을 여기에 남긴다.
HwpExtractor 필드는 표본 출력의 이름만 알아 기본값 없는 키워드 전용이고, 메서드는 파일 격자 extract_with_layout 말고는 오류를 낸다."""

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
        """visible_tables=False일 때 파일 격자를 낸다. document는 read_hwp_view가 읽은 파일만 받는다(docs/compat/mapping.md)."""
        from docparse.assemble import ReadFile, read_file_grid  # assemble이 이 모듈을 가져오므로 부를 때 가져온다

        if self.visible_tables or not (document is None or isinstance(document, ReadFile)):
            raise logged_gap(
                "docparse.extractors.hwp.extract.HwpExtractor.extract_with_layout",
                "visible_tables=True의 요소와 Layout, 호환 계층 밖에서 만든 document 인자의 형",
                _NEEDED,
            )
        grid = read_file_grid(path, document)
        return list(grid.elements), Layout(tables=grid.tables)

    def header_footer(self, path) -> dict[str, str]:  # type: ignore[no-untyped-def]
        raise logged_gap("docparse.extractors.hwp.extract.HwpExtractor.header_footer", "dict의 키", _NEEDED)

    def signals(self, path) -> dict[int, list[object]]:  # type: ignore[no-untyped-def]
        raise logged_gap("docparse.extractors.hwp.extract.HwpExtractor.signals", "Signal의 필드", _NEEDED)
