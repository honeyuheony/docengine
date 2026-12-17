"""흐름 보기가 본래 보기인 형식(md·txt·html)의 정본 공통 부분(REQ-ENG-063). 조판 백엔드가 있으면 쪽 보기도 더한다."""

import hashlib
from dataclasses import replace
from typing import Any

from docengine.engines.base import EngineContext, EngineOptions
from docengine.engines.detect import decode_text
from docengine.engines.render import layout_backend_available
from docengine.errors import ErrorCode, ParseError
from docengine.model import (
    RESULT_VERSION,
    SCHEMA_VERSION,
    Canonical,
    Document,
    Element,
    EngineInfo,
    EngineLog,
    EngineRole,
    FlowAnchor,
    FormatCode,
    IdStability,
    Kind,
    Metadata,
    Method,
    address,
)


def decoded_text(data: bytes, ctx: EngineContext) -> str:
    encoding = ctx.detection.encoding
    text = decode_text(data, encoding) if encoding is not None else None
    if text is None:
        raise ParseError(ErrorCode.CORRUPT, f"{ctx.detection.format}를 판별한 문자 부호화 {encoding}로 풀 수 없다")
    return text


def flow_format_pages_wanted(fmt: FormatCode, options: EngineOptions) -> bool:
    """흐름 보기가 본래 보기인 형식은 시도할 조판 백엔드가 없으면 RENDER_DEGRADED 없이 흐름 보기만 낸다."""
    return options.flow_format_pages and layout_backend_available(fmt)


def flow_element(address: str, kind: Kind, text: str | None = None, **fields: Any) -> Element:
    """글이 있으면 흐름 앵커를 자기 글 전체로 둔다(REQ-MOD-023)."""
    return Element(
        id=address,
        kind=kind,
        source_address=address,
        method=Method.SOURCE_STRUCTURE,
        anchors=(),
        text=text,
        flow_anchor=FlowAnchor(address, 0, len(text)) if text else None,
        **fields,
    )


def group_lists(elements: list[Element]) -> list[Element]:
    """이어진 목록 항목을 깊이대로 Kind.LIST 트리로 묶는다. 묶음 주소는 첫 항목 주소와 깊이로 정한다."""
    grouped: list[Element] = []
    open_lists: list[tuple[int, list[Element], str]] = []

    def close_deeper_than(depth: int) -> None:
        while open_lists and open_lists[-1][0] > depth:
            _, items, list_address = open_lists.pop()
            finished = flow_element(list_address, Kind.LIST, children=tuple(items))
            if open_lists and open_lists[-1][1]:
                parent_items = open_lists[-1][1]
                parent_items[-1] = replace(parent_items[-1], children=(*parent_items[-1].children, finished))
            else:
                grouped.append(finished)

    for element in elements:
        if element.kind is Kind.LIST_ITEM and element.list_item is not None:
            depth = element.list_item.depth
            close_deeper_than(depth)
            if not open_lists or open_lists[-1][0] < depth:
                open_lists.append((depth, [], address.docx_child(element.id, "lst", depth)))
            open_lists[-1][1].append(element)
        else:
            close_deeper_than(-1)
            grouped.append(element)
    close_deeper_than(-1)
    return grouped


def flow_canonical(
    data: bytes, fmt: FormatCode, engine_name: str, engine_version: str, body: tuple[Element, ...]
) -> Canonical:
    """pages=()는 정본 스키마의 anyOf(pages 또는 grids 필수)를 지키면서 쪽이 없음을 나타낸다."""
    return Canonical(
        schema_version=SCHEMA_VERSION,
        result_version=RESULT_VERSION,
        metadata=Metadata(format=fmt, sha256=hashlib.sha256(data).hexdigest()),
        document=Document(body=body, furniture=(), notes=(), key_values=(), text_loss_ratio=0.0),
        warnings=(),
        # 처리 시간을 넣으면 같은 바이트의 정본이 실행마다 달라져 비워 둔다.
        engine_log=EngineLog(
            engines=(EngineInfo(EngineRole.MAIN, engine_name, engine_version),), fallback_used=False, timings=()
        ),
        id_stability=IdStability.SOURCE,
        breakage=(),
        pages=(),
    )
