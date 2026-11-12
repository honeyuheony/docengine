"""docling 기본 설정(DocumentConverter())으로 이미지·PDF를 마크다운으로 바꿔 예측 폴더에 쓴다. M0 측정용.

사용: python docling_md.py --out <폴더> [--skip-existing] <입력 파일...>
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args()

    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    args.out.mkdir(parents=True, exist_ok=True)
    timings = {}
    for path in args.inputs:
        target = args.out / f"{path.stem}.md"
        if args.skip_existing and target.exists():
            continue
        started = time.monotonic()
        try:
            markdown = converter.convert(str(path)).document.export_to_markdown()
            target.write_text(markdown, encoding="utf-8")
            timings[path.name] = {"seconds": round(time.monotonic() - started, 2)}
        except Exception as error:  # noqa: BLE001 - 실패 문서는 결과에서 빼지 않고 기록한다
            timings[path.name] = {"error": f"{type(error).__name__}: {error}"}
        print(json.dumps({path.name: timings[path.name]}, ensure_ascii=False), flush=True)
    with open(args.out / f"timings-{os.getpid()}.json", "w", encoding="utf-8") as handle:
        json.dump(timings, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
