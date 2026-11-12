"""PP-StructureV3(CPU)로 PDF·이미지를 마크다운으로 바꿔 벤치마크 예측 폴더에 쓴다. M0 측정용.

사용: python ppstructure_md.py --out <폴더> [--threads N] [--limit N] <입력 파일...>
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
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument(
        "--no-mkldnn",
        action="store_true",
        help="paddlepaddle 3.3.1 oneDNN이 수식 모델에서 NotImplementedError를 내면 끈다",
    )
    parser.add_argument("--no-formula", action="store_true", help="수식을 채점하지 않는 벤치마크에서 메모리를 줄인다")
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args()

    from paddleocr import PPStructureV3

    pipeline = PPStructureV3(
        device="cpu",
        cpu_threads=args.threads,
        enable_mkldnn=not args.no_mkldnn,
        use_formula_recognition=not args.no_formula,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    inputs = args.inputs[: args.limit] if args.limit else args.inputs
    timings = {}
    for path in inputs:
        target = args.out / f"{path.stem}.md"
        if args.skip_existing and target.exists():
            continue
        started = time.monotonic()
        try:
            pages = list(pipeline.predict(str(path)))
            markdown = pipeline.concatenate_markdown_pages([page.markdown for page in pages])
            text = markdown["markdown_texts"] if isinstance(markdown, dict) else markdown
            target.write_text(text, encoding="utf-8")
            timings[path.name] = {"seconds": round(time.monotonic() - started, 2), "pages": len(pages)}
        except Exception as error:  # noqa: BLE001 - 실패 문서는 결과에서 빼지 않고 기록한다
            timings[path.name] = {"error": f"{type(error).__name__}: {error}"}
        print(json.dumps({path.name: timings[path.name]}, ensure_ascii=False), flush=True)
    with open(args.out / f"timings-{os.getpid()}.json", "w", encoding="utf-8") as handle:
        json.dump(timings, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
