"""txt를 공백뿐인 줄로 나눈 문단들로 읽는다(REQ-ENG-063)."""

from docengine.engines.base import Engine, EngineContext, EngineOptions
from docengine.engines.flow_document import decoded_text, flow_canonical, flow_element, flow_format_pages_wanted
from docengine.engines.limits import LimitGuard
from docengine.engines.render import with_rendered_pages
from docengine.model import Canonical, Element, FormatCode, Kind, address

ENGINE_NAME = "docengine-txt"
ENGINE_VERSION = "1"


class TxtEngine(Engine):
    name = ENGINE_NAME
    version = ENGINE_VERSION
    formats = frozenset({FormatCode.TXT})

    def parse(self, data: bytes, options: EngineOptions, ctx: EngineContext) -> Canonical:
        ctx.guard.add_expanded(len(data))
        text = decoded_text(data, ctx)
        canonical = flow_canonical(data, FormatCode.TXT, ENGINE_NAME, ENGINE_VERSION, _paragraphs(text, ctx.guard))
        if not flow_format_pages_wanted(FormatCode.TXT, options):
            return canonical
        return with_rendered_pages(canonical, text.encode("utf-8"), FormatCode.TXT, ctx)


def _paragraphs(text: str, guard: LimitGuard) -> tuple[Element, ...]:
    lines = text.splitlines()
    paragraphs: list[Element] = []
    first_line: int | None = None
    # 맨 뒤의 빈 줄이 마지막 문단을 닫는다.
    for line_number, line in enumerate([*lines, ""], start=1):
        if line.strip():
            first_line = line_number if first_line is None else first_line
        elif first_line is not None:
            guard.add_records()
            paragraph_text = "\n".join(lines[first_line - 1 : line_number - 1])
            block_address = address.line_block(first_line, line_number - 1)
            paragraphs.append(flow_element(block_address, Kind.PARAGRAPH, paragraph_text))
            first_line = None
    return tuple(paragraphs)
