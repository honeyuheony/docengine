#!/usr/bin/env bash
# OmniDocBench 공식 평가 이미지로 예측 폴더를 채점하고 종합 점수를 계산한다.
# 사용: omnidocbench_eval.sh <정답 JSON> <예측 폴더> <결과 폴더>
set -euo pipefail
gt=$(realpath "$1"); pred=$(realpath "$2"); out=$(realpath -m "$3")
mkdir -p "$out"
docker run --rm --cpus 3 --entrypoint bash \
  -v "$gt:/workspace/gt/gt.json:ro" -v "$pred:/workspace/data_md/predictions:ro" -v "$out:/workspace/result" \
  ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204 -c 'cat > configs/custom.yaml <<"YAML"
end2end_eval:
  metrics:
    text_block:
      metric: [Edit_dist]
    display_formula:
      metric: [Edit_dist, CDM]
      cdm_workers: 2
    table:
      metric: [TEDS, Edit_dist]
      teds_workers: 2
    reading_order:
      metric: [Edit_dist]
  dataset:
    dataset_name: end2end_dataset
    ground_truth:
      data_path: ./gt/gt.json
    prediction:
      data_path: ./data_md/predictions
    match_method: quick_match
    match_workers: 2
    quick_match_truncated_timeout_sec: 300
    timeout_fallback_max_chunk_span: 10
    timeout_fallback_order_penalty: 0.10
YAML
python pdf_validation.py --config configs/custom.yaml'
# 리더보드 식: ((1 - 텍스트 편집 거리) * 100 + 표 TEDS + 수식 CDM) / 3, TEDS·CDM은 0~1 값이면 100을 곱한다
python3 -I - "$out" <<'PY'
import glob, json, sys
path = glob.glob(f"{sys.argv[1]}/*_metric_result.json")[0]
m = json.load(open(path))
# 공식 결과표 노트북(tools/generate_result_tables.ipynb)과 같은 키를 쓴다
text = m["text_block"]["all"]["Edit_dist"]["ALL_page_avg"]
def pct(v):
    return v["all"] * 100
teds = pct(m["table"]["all"]["TEDS"])
cdm = pct(m["display_formula"]["all"]["CDM"])
overall = ((1 - text) * 100 + teds + cdm) / 3
print(json.dumps({"text_edit": text, "table_teds": teds, "formula_cdm": cdm, "overall": round(overall, 2), "source": path}, ensure_ascii=False))
PY
