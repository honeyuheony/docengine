"""docparse 호환 계층 출력(build_document·read_table_grid·chunk_document)의 repr SHA-256을 문서마다 낸다.

개발 환경과 설치한 환경의 값을 비교하는 데 쓴다. 종료 코드: 0 성공, 2 잘못된 입력."""

import hashlib
import os
import sys
from collections.abc import Sequence
from pathlib import Path

import docparse  # type: ignore[import-untyped]  # docparse 패키지에 py.typed가 없다
from docengine.engines.hwp.binary import HWP_CORE_VERSION

EXIT_OK = 0
EXIT_BAD_INPUT = 2


def output_digests(path: Path) -> dict[str, tuple[str, int]]:
    # 출력에 원본 경로 문자열이 들어가므로 파일 이름만 넘겨 환경마다 다른 폴더가 해시에 섞이지 않게 한다.
    previous = Path.cwd()
    os.chdir(path.parent)
    try:
        document = docparse.build_document(path.name)
        grid = docparse.read_table_grid(path.name)
    finally:
        os.chdir(previous)
    chunks = docparse.chunk_document(document)
    outputs = {"build_document": document, "read_table_grid": grid, "chunk_document": chunks}
    encoded = {name: repr(value).encode("utf-8") for name, value in outputs.items()}
    return {name: (hashlib.sha256(text).hexdigest(), len(text)) for name, text in encoded.items()}


def main(argv: Sequence[str] | None = None) -> int:
    paths = [Path(arg).resolve() for arg in (sys.argv[1:] if argv is None else argv)]
    missing = [str(path) for path in paths if not path.is_file()]
    if not paths or missing:
        print(f"사용법: compat_digest.py <문서>... (없는 파일: {', '.join(missing) or '없음'})", file=sys.stderr)
        return EXIT_BAD_INPUT
    print(f"docengine {docparse.engine_version()} rea-hwp {HWP_CORE_VERSION}")
    for path in paths:
        for name, (digest, size) in output_digests(path).items():
            print(f"{path.name}\t{name}\t{digest}\t{size}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
