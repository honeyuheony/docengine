"""OmniDocBench 정답 JSON에서 data_source별 비율을 지킨 층화 표본을 뽑아 부분 정답 JSON과 이미지 목록을 쓴다.

사용: python omnidocbench_sample.py <OmniDocBench.json> <출력 폴더> [--ratio 0.1] [--seed 20261101]
"""

import argparse
import collections
import json
import math
import random
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("ground_truth", type=Path)
parser.add_argument("out", type=Path)
parser.add_argument("--ratio", type=float, default=0.1)
parser.add_argument("--seed", type=int, default=20261101)
args = parser.parse_args()

pages = json.loads(args.ground_truth.read_text(encoding="utf-8"))
by_source = collections.defaultdict(list)
for page in pages:
    by_source[page["page_info"]["page_attribute"].get("data_source")].append(page)
rng = random.Random(args.seed)
chosen = []
for source in sorted(by_source, key=str):
    group = sorted(by_source[source], key=lambda p: p["page_info"]["image_path"])
    chosen.extend(rng.sample(group, max(1, math.ceil(len(group) * args.ratio))))
args.out.mkdir(parents=True, exist_ok=True)
(args.out / "OmniDocBench-sample.json").write_text(json.dumps(chosen, ensure_ascii=False), encoding="utf-8")
(args.out / "images.txt").write_text("\n".join(p["page_info"]["image_path"] for p in chosen) + "\n", encoding="utf-8")
counts = collections.Counter(p["page_info"]["page_attribute"].get("data_source") for p in chosen)
print(
    json.dumps(
        {"pages": len(chosen), "by_source": dict(sorted(counts.items(), key=lambda kv: str(kv[0])))}, ensure_ascii=False
    )
)
