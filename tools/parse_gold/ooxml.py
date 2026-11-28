"""OOXML 패키지의 관계 파일(_rels)로 부품 경로를 찾는다(ECMA-376 Part 2)."""

from __future__ import annotations

import posixpath
import xml.etree.ElementTree as ET
import zipfile

from parse_gold.blocks import attribute, local


def _rels_path(part: str) -> str:
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", f"{name}.rels")


def relationships(archive: zipfile.ZipFile, part: str) -> list[tuple[str, str, str]]:
    """(관계 id, 관계 종류 끝 이름, 대상 부품 경로). part가 ""이면 패키지 관계(_rels/.rels)다."""
    rels = "_rels/.rels" if not part else _rels_path(part)
    if rels not in archive.namelist():
        return []
    root = ET.fromstring(archive.read(rels))
    found = []
    base = posixpath.dirname(part)
    for item in root:
        if local(item.tag) != "Relationship" or attribute(item, "TargetMode") == "External":
            continue
        target = attribute(item, "Target") or ""
        path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(base, target))
        kind = (attribute(item, "Type") or "").rsplit("/", 1)[-1]
        found.append((attribute(item, "Id") or "", kind, path))
    return found


def main_part(archive: zipfile.ZipFile) -> str:
    for _, kind, path in relationships(archive, ""):
        if kind == "officeDocument":
            return path
    raise ValueError("패키지 관계에 officeDocument가 없다")


def related_part(archive: zipfile.ZipFile, part: str, kind: str) -> str | None:
    return next((path for _, name, path in relationships(archive, part) if name == kind), None)
