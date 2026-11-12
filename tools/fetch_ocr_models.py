"""해시를 고정한 OCR 모델 파일을 내려받는다. 엔진은 실행 중에 내려받지 않고 DOCENGINE_OCR_MODEL_DIR에서만 읽는다."""

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

from docengine.engines.image.models import DETECTION_MODEL, MODEL_DIR_ENV, RECOGNITION_MODEL


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for model in (DETECTION_MODEL, RECOGNITION_MODEL):
        target = folder / model.name
        if target.exists() and _sha256(target) == model.sha256:
            print(f"있음: {target}")
            continue
        partial = target.with_suffix(".partial")
        urllib.request.urlretrieve(model.url, partial)
        actual = _sha256(partial)
        if actual != model.sha256:
            partial.unlink()
            raise SystemExit(f"{model.name}의 SHA-256이 다르다: 받은 값 {actual}, 고정한 값 {model.sha256}")
        partial.replace(target)
        print(f"받음: {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help=f"모델을 둘 폴더. {MODEL_DIR_ENV}에 같은 값을 준다")
    fetch(parser.parse_args().folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
