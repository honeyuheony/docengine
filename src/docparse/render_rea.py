"""docparse.render_rea. 시그니처와 REA_LAYOUT_FORMAT은 계약 JSON 그대로다. rea 서식 JSON 형식 2의 구조를 몰라
build_rea_layout과 render_rea_page_html은 부르면 로그를 남기고 오류를 낸다(docs/compat/mapping.md)."""

from collections.abc import Callable
from pathlib import Path

from docparse._gap import CONTRACT_SOURCE, logged_gap

REA_LAYOUT_FORMAT = 2

_NEEDED = f"{CONTRACT_SOURCE}의 build_rea_layout·render_rea_page_html 항목"


def build_rea_layout(source: Path | str | bytes, image_dir: Path, *, password: str | None = None) -> dict:  # type: ignore[type-arg]
    raise logged_gap("docparse.render_rea.build_rea_layout", "rea 서식 JSON 형식 2의 키와 값 구조", _NEEDED)


def render_rea_page_html(
    layout: dict,  # type: ignore[type-arg]
    *,
    image_url: Callable[[dict[str, object]], str] | None = None,
) -> list[str]:
    raise logged_gap(
        "docparse.render_rea.render_rea_page_html",
        "형식 2 dict를 읽는 방법과 쪽 HTML 구조, image_url이 받는 값",
        _NEEDED,
    )
