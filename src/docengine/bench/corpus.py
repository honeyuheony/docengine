"""평가 묶음 목록(corpus/manifest/<이름>.csv)을 읽어 문서와 정답 PDF의 실제 경로를 만든다."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_DIR = REPO_ROOT / "corpus" / "manifest"
#: rea-hwp 말뭉치는 암호 문서의 암호를 파일 이름 「password-<숫자>」에 둔다(rea-hwp bench/corpus.py).
_PASSWORD = re.compile(r"password-(\d+)")


@dataclass(frozen=True)
class CorpusDocument:
    doc_id: str
    path: Path
    reference: Path
    sha256: str
    password: str | None
    #: 목록의 format 열(hwp·pdf 등). 묶음이 어떤 TH를 측정하는지 정한다.
    format: str = ""


def manifest_path(corpus: str) -> Path:
    return MANIFEST_DIR / f"{corpus}.csv"


def load_manifest(manifest: Path, root: Path) -> list[CorpusDocument]:
    with manifest.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    documents = []
    for row in rows:
        path = root / row["location"]
        password = _PASSWORD.search(path.name)
        documents.append(
            CorpusDocument(
                doc_id=row["doc_id"],
                path=path,
                reference=root / row["truth_location"],
                sha256=row["sha256"],
                password=password.group(1) if password else None,
                format=row["format"],
            )
        )
    return documents
