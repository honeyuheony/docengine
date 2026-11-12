"""REQ-ENG-016: 한컴 PUA 글자는 변환표로 표준 유니코드에 바꾸고, 표에 없는 글자는 그대로 두며 PUA_UNMAPPED 경고를 남긴다."""

import os
from pathlib import Path

from docengine.engines.hwp import convert
from docengine.errors import WarningCode
from docengine.model import iter_all_elements

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
WITH_PUA = "oss/rhwp/KTX.hwp"
WITHOUT_PUA = "oss/rhwp/143E433F503322BD33.hwp"


def is_pua(char: str) -> bool:
    code = ord(char)
    return 0xE000 <= code <= 0xF8FF or 0xF0000 <= code <= 0x10FFFD


def canonical_of(relative: str):  # type: ignore[no-untyped-def]
    path = CORPUS / relative
    assert path.is_file(), f"H1 표본 {path}이 없다. REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다."
    return convert(path.read_bytes()).canonical


def test_req_eng_016_unmapped_pua_is_kept_and_warned_per_element() -> None:
    canonical = canonical_of(WITH_PUA)
    left = {e.id for e in iter_all_elements(canonical.document) if any(is_pua(c) for c in e.text or "")}

    warned = {w.source_address for w in canonical.warnings if w.code == WarningCode.PUA_UNMAPPED}

    assert left
    assert warned == left


def test_req_eng_016_document_without_unmapped_pua_has_no_warning() -> None:
    canonical = canonical_of(WITHOUT_PUA)

    assert not [w for w in canonical.warnings if w.code == WarningCode.PUA_UNMAPPED]
