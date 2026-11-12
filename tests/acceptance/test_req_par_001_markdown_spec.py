"""REQ-PAR-001: 규격 문서에 요소 종류별 절이 모두 있고, 절마다 입력·출력 예를 실행한다."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from docengine.model import (
    SCHEMA_VERSION,
    Canonical,
    Document,
    Element,
    EngineLog,
    IdStability,
    Kind,
    Metadata,
    ResultVersion,
)
from docengine.model.serialize import _decode_dataclass
from docengine.understand.markdown import Options, blocks_of

SPEC = Path(__file__).parents[2] / "docs" / "spec" / "markdown.md"
SECTION = re.compile(r"^### `(\w+)`\n(.*?)(?=^### `|\Z)", re.MULTILINE | re.DOTALL)
EXAMPLE = re.compile(r"입력:\n\n```json\n(.*?)\n```\n\n출력:\n\n(`{3,})text\n(.*?)\n\2\n", re.DOTALL)


def _filled(raw: dict[str, Any], address: str) -> dict[str, Any]:
    element_id = raw.get("id", address)
    children = [_filled(child, f"{element_id}/{n}") for n, child in enumerate(raw.get("children", ()))]
    return {
        "source_address": element_id,
        "method": "source_structure",
        "anchors": [],
        **raw,
        "id": element_id,
        "children": children,
    }


def _elements(raws: list[dict[str, Any]], tree: str) -> tuple[Element, ...]:
    return tuple(_decode_dataclass(Element, _filled(raw, f"{tree}{n}"), "$") for n, raw in enumerate(raws))


def rendered_example(example: dict[str, Any]) -> str:
    document = Document(
        _elements(example.get("body", []), "b"),
        _elements(example.get("furniture", []), "f"),
        _elements(example.get("notes", []), "n"),
        (),
        0.0,
    )
    canonical = Canonical(
        SCHEMA_VERSION,
        ResultVersion(1, 1),
        Metadata(),
        document,
        (),
        EngineLog((), False, (), None),
        IdStability.SOURCE,
        (),
        pages=(),
    )
    return "\n\n".join(block.text for block in blocks_of(canonical, Options(**example.get("options", {}))))


def sections() -> dict[str, str]:
    return {m.group(1): m.group(2) for m in SECTION.finditer(SPEC.read_text(encoding="utf-8"))}


def test_req_par_001_every_element_kind_has_a_section() -> None:
    assert set(sections()) == {kind.value for kind in Kind}


@pytest.mark.parametrize("kind", sorted(kind.value for kind in Kind))
def test_req_par_001_section_example_runs(kind: str) -> None:
    found = EXAMPLE.search(sections()[kind])
    assert found, f"{kind} 절에 입력·출력 예가 없다"
    example: dict[str, Any] = json.loads(found.group(1))
    assert rendered_example(example) == found.group(3)
