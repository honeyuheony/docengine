"""뷰어 시험용 패키지를 만든다: 평문(plain), 암호화(enc), 쪽 파일 하나를 바꾼 것(bad). 말뭉치 문서는 저장소에 넣지 않는다.

사용: uv run python tests/make_fixture.py <출력 폴더>. 표준 출력에 시험이 쓸 값(JSON)을 낸다.
"""

import json
import os
import sys
from pathlib import Path

from docengine.engines import EngineOptions, run
from docengine.engines.hwp import convert
from docengine.package import build_package, encrypt_package

CORPUS = Path(os.environ.get("REA_HWP_CORPUS", "/home/kwh1019/tools/hwp-corpus"))
DOCUMENT = "oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp"
KEY = bytes(range(32))


def write(folder: Path, files: list[tuple[str, bytes]]) -> None:
    for name, data in files:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main() -> int:
    out = Path(sys.argv[1])
    conversion = convert((CORPUS / DOCUMENT).read_bytes())
    files = build_package(conversion.canonical, conversion.images)
    write(out / "plain", files)
    write(out / "enc", encrypt_package(files, KEY))
    write(out / "bad", [(n, d.replace(b"#ffffff", b"#fffffe", 1) if n == "pages/0001.svg" else d) for n, d in files])
    flow = run("# 흐름 제목\n\n흐름 본문 글\n".encode(), "a.md", EngineOptions()).result()
    write(out / "flow", build_package(flow, {}))
    spans = json.loads(dict(files)["text/0001.json"])["spans"]
    target = next(s for s in spans if len(s["text"].strip()) >= 4)
    page_count = len(conversion.canonical.pages or ())
    print(json.dumps({"eid": target["eid"], "off": target["off"], "term": target["text"].strip()[:4], "key": KEY.hex(), "pages": page_count}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
