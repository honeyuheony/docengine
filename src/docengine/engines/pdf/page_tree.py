"""PDF 쪽 트리(/Kids) 순환 참조 검사(B-06). PDFium이 노출하지 않는 간접 객체 그래프를 직접 확인한다."""

from __future__ import annotations

import re
import zlib

from docengine.engines.limits import LimitGuard
from docengine.errors import ErrorCode, ParseError

_OBJ_HEADER = re.compile(rb"(?:^|[\r\n\s])(\d+)\s+(\d+)\s+obj\b")
_ENDOBJ = re.compile(rb"\bendobj\b")
_STREAM = re.compile(rb"\bstream\r?\n")
_ENDSTREAM = re.compile(rb"\bendstream\b")
_ROOT_REF = re.compile(rb"/Root\s+(\d+)\s+(\d+)\s+R\b")
_CATALOG = re.compile(rb"/Type\s*/Catalog\b")
_PAGES_REF = re.compile(rb"/Pages\s+(\d+)\s+(\d+)\s+R\b")
_LEAF_PAGE = re.compile(rb"/Type\s*/Page(?!s)\b")
_KIDS_INLINE = re.compile(rb"/Kids\s*\[([^\]]*)\]", re.DOTALL)
_KIDS_INDIRECT = re.compile(rb"/Kids\s+(\d+)\s+(\d+)\s+R\b")
_REF = re.compile(rb"(\d+)\s+(\d+)\s+R\b")
_ARRAY = re.compile(rb"\[([^\]]*)\]", re.DOTALL)
_OBJSTM = re.compile(rb"/Type\s*/ObjStm\b")
_FIRST = re.compile(rb"/First\s+(\d+)\b")
_N_COUNT = re.compile(rb"/N\s+(\d+)\b")
_LENGTH = re.compile(rb"/Length\s+(\d+)\b(?!\s+\d+\s+R)")
_FLATE = re.compile(rb"/Filter\s*(?:/FlateDecode|\[\s*/FlateDecode\s*\])")
_DEFAULT_OBJSTM_CAP = 64 << 20
_MAX_INDIRECT_HOPS = 16

ObjId = tuple[int, int]


def _decompress_bounded(raw: bytes, cap: int) -> bytes | None:
    try:
        decompressor = zlib.decompressobj()
        out = decompressor.decompress(raw, cap + 1)
        if len(out) > cap or decompressor.unconsumed_tail:
            return None
        out += decompressor.flush()
        return out if len(out) <= cap else None
    except zlib.error:
        return None


def _extract_objstm(dict_bytes: bytes, raw_stream: bytes, objects: dict[ObjId, bytes], cap: int) -> None:
    if not (_OBJSTM.search(dict_bytes) and _FLATE.search(dict_bytes)):
        return
    first_match = _FIRST.search(dict_bytes)
    count_match = _N_COUNT.search(dict_bytes)
    if first_match is None or count_match is None:
        return
    first = int(first_match.group(1))
    count = int(count_match.group(1))
    if count <= 0 or first <= 0:
        return
    decompressed = _decompress_bounded(raw_stream.strip(), cap)
    if decompressed is None or first > len(decompressed):
        return
    tokens = decompressed[:first].split()
    if len(tokens) < 2 * count:
        return
    try:
        pairs = [(int(tokens[2 * i]), int(tokens[2 * i + 1])) for i in range(count)]
    except ValueError:
        return
    for index, (oid, offset) in enumerate(pairs):
        start = first + offset
        end = first + pairs[index + 1][1] if index + 1 < count else len(decompressed)
        if 0 <= start <= end <= len(decompressed):
            objects[(oid, 0)] = decompressed[start:end]


def _parse_objects(data: bytes, objstm_cap: int) -> tuple[dict[ObjId, bytes], ObjId | None]:
    """간접 객체 본문과 마지막 trailer/xref의 /Root 참조를 모은다. 스트림 본문은 건너뛴다."""
    objects: dict[ObjId, bytes] = {}
    root: ObjId | None = None
    pos = 0
    total = len(data)
    while pos < total:
        match = _OBJ_HEADER.search(data, pos)
        gap_end = match.start() if match is not None else total
        for root_match in _ROOT_REF.finditer(data, pos, gap_end):
            root = (int(root_match.group(1)), int(root_match.group(2)))
        if match is None:
            break
        obj_id: ObjId = (int(match.group(1)), int(match.group(2)))
        body_start = match.end()
        end_match = _ENDOBJ.search(data, body_start)
        if end_match is None:
            break
        stream_match = _STREAM.search(data, body_start, end_match.start())
        if stream_match is not None:
            dict_bytes = data[body_start : stream_match.start()]
            stream_start = stream_match.end()
            length_match = _LENGTH.search(dict_bytes)
            search_from = min(stream_start + int(length_match.group(1)), total) if length_match else stream_start
            endstream_match = _ENDSTREAM.search(data, search_from)
            if endstream_match is None:
                pos = end_match.end()
                continue
            raw_stream = data[stream_start : endstream_match.start()]
            after_stream = _ENDOBJ.search(data, endstream_match.end())
            pos = after_stream.end() if after_stream is not None else endstream_match.end()
            objects[obj_id] = dict_bytes
            _extract_objstm(dict_bytes, raw_stream, objects, objstm_cap)
            for root_match in _ROOT_REF.finditer(dict_bytes):
                root = (int(root_match.group(1)), int(root_match.group(2)))
        else:
            objects[obj_id] = data[body_start : end_match.start()]
            pos = end_match.end()
    return objects, root


def _pages_root(objects: dict[ObjId, bytes], root: ObjId | None) -> ObjId | None:
    if root is not None and root in objects:
        pages_match = _PAGES_REF.search(objects[root])
        if pages_match is not None:
            return (int(pages_match.group(1)), int(pages_match.group(2)))
    found: ObjId | None = None
    for body in objects.values():
        if _CATALOG.search(body):
            pages_match = _PAGES_REF.search(body)
            if pages_match is not None:
                found = (int(pages_match.group(1)), int(pages_match.group(2)))
    return found


def _kids_of(oid: ObjId, objects: dict[ObjId, bytes]) -> list[ObjId]:
    body = objects.get(oid)
    if body is None or _LEAF_PAGE.search(body):
        return []
    inline = _KIDS_INLINE.search(body)
    if inline is not None:
        return [(int(a), int(b)) for a, b in _REF.findall(inline.group(1))]
    indirect = _KIDS_INDIRECT.search(body)
    if indirect is None:
        return []
    target: ObjId = (int(indirect.group(1)), int(indirect.group(2)))
    seen: set[ObjId] = set()
    for _ in range(_MAX_INDIRECT_HOPS):
        if target in seen:
            raise ParseError(ErrorCode.CORRUPT, "PDF 쪽 트리(/Kids) 간접 참조에 순환이 있다")
        seen.add(target)
        ref_body = objects.get(target)
        if ref_body is None:
            return []
        array_match = _ARRAY.search(ref_body)
        if array_match is not None:
            return [(int(a), int(b)) for a, b in _REF.findall(array_match.group(1))]
        next_ref = _REF.fullmatch(ref_body.strip())
        if next_ref is None:
            return []
        target = (int(next_ref.group(1)), int(next_ref.group(2)))
    raise ParseError(ErrorCode.CORRUPT, "PDF 쪽 트리(/Kids) 간접 참조 사슬이 너무 길다")


def check_page_tree_cycles(data: bytes, guard: LimitGuard | None = None) -> None:
    """/Catalog의 /Pages에서 /Kids를 따라가며 순환이 있으면 CORRUPT를 올린다."""
    objstm_cap = min(guard.limits.max_expanded_bytes, _DEFAULT_OBJSTM_CAP) if guard is not None else _DEFAULT_OBJSTM_CAP
    objects, root = _parse_objects(data, objstm_cap)
    pages_root = _pages_root(objects, root)
    if pages_root is None:
        return
    visited: set[ObjId] = set()
    visiting: set[ObjId] = {pages_root}
    stack: list[tuple[ObjId, int, list[ObjId]]] = [(pages_root, 0, _kids_of(pages_root, objects))]
    while stack:
        oid, index, kids = stack[-1]
        if index < len(kids):
            stack[-1] = (oid, index + 1, kids)
            child = kids[index]
            if child in visiting:
                raise ParseError(ErrorCode.CORRUPT, "PDF 쪽 트리(/Kids)에 순환 참조가 있다")
            if child not in visited:
                visiting.add(child)
                stack.append((child, 0, _kids_of(child, objects)))
        else:
            stack.pop()
            visiting.remove(oid)
            visited.add(oid)
