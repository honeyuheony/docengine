"""docparse.render_rea. rea 서식 JSON(형식 2)을 확인하지 못해 build_rea_layout은 오류를 내고, 쪽 HTML은 docengine 쪽 보기로 만든다."""

from docengine.api import render_page
from docengine.errors import ParseError
from docparse._gap import CONTRACT_SOURCE, CompatGapError, unconfirmed_function
from docparse.document import OkfDocument
from docparse.extractors.select import translate_parse_error

_NEEDED = f"{CONTRACT_SOURCE}, docparse render_rea.py의 REA_LAYOUT_FORMAT와 출력 예, agent-w에서 이 이름을 부르는 곳"

build_rea_layout = unconfirmed_function(
    "docparse.render_rea.build_rea_layout", "시그니처와 rea 서식 JSON 형식 2의 구조", _NEEDED
)


def render_rea_page_html(layout: OkfDocument, page: int) -> str:
    """layout 자리에 build_document 결과를 받고 page는 1부터 센다. 둘 다 추측이며 저장된 rea 서식 JSON은 읽지 못한다."""
    if not isinstance(layout, OkfDocument):
        raise CompatGapError(
            "docparse.render_rea.render_rea_page_html(저장된 rea 서식 JSON)", "rea 서식 JSON 형식 2의 구조", _NEEDED
        )
    try:
        return render_page(layout.canonical, page, "html")
    except ParseError as error:
        raise translate_parse_error(error) from error
