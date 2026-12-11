# mission-10 baseline16 노드: 변환 서버 안정성 기준선 측정

## 1. 목적과 요약

이 문서는 `develop` 브랜치 커밋 `76b8d0d`의 변환 서버(`src/docengine/server/__init__.py`, Starlette·uvicorn)를 코드 수정 없이 그대로 측정한 안정성 기준선 기록이다. 뒤 노드(`harden16` 입력 방어, `pool16` 작업자 풀, `jobs16` 작업 API·지표, `deploy16` 컨테이너)가 개선 전후를 비교할 숫자와 실패·위험 목록을 제공한다.

핵심 결론은 다음과 같다.

- **측정 도구(`tools/stress/run.py`)**: 단일 진입점으로 동시 부하(`load`), 2시간 장시간 연속 처리(soak, `soak`), 깨진·악성 입력 묶음(`hostile`), 전체 묶음(`all`)을 실제 uvicorn 서버에 보내 재현할 수 있다.
- **정상 부하와 2시간 연속 처리**: 동시 1·4·8·16(각 10분 × 2설정, 총 80분)과 동시 4 장시간 처리(120분, 10,061건)에서 서버 사망과 503이 아닌 오류는 0건이었다. 모든 단계 종료 30초 뒤 잔류 자손 프로세스·좀비·Docker LibreOffice(이하 LO) 컨테이너 증분도 모두 0이었다.
- **입력 방어 위험(`harden16`)**: 20만 멤버 DOCX(102.94초 점유), 겹침 ZIP 폭탄 4형식(`zipbomb_xlsx` 자손 RSS 최대 1,226.4MiB·`zipbomb_docx` 10.41초), 잘린 DOCX의 내장 XLSX 오판, 20만 단계 중첩 HWPX, 12만 쪽 PDF의 HTTP 200 스트림 중 실패, 순환 참조 PDF가 차단되지 않거나 길게 지연됐다.
- **프로세스·메모리·동시성 위험(`pool16`)**: `InFlight` 결과 공유 시 대기 요청마다 `Gate` 밖에서 `CappedCall` 자식을 동시 기동해 `max_active=4`의 동시 처리 상한을 우회했다(`expanded_c16`에서 자손 최대 14개와 전체 RSS 최대 4,735.4MiB가 각각 다른 시점에 관측됨). 서버 본체 RSS도 2시간 연속 처리에서 54.4MiB → 742.5MiB(최대 878.4MiB)로 오른 뒤 유휴 상태에서도 내려오지 않았다. 기본 설정(`max_active=2, max_waiting=8`)은 동시 16에서 503 `BUSY` 714건(56.3%)과 첫 시도~성공 기준 p99 145.36초 지연을 냈다.
- **관측·배포 위험(`jobs16`·`deploy16`)**: `/metrics`에 오류 코드 레이블·히스토그램·실행/대기 분리가 없고 1ms 503 거절이 지연 횟수에 섞인다(`jobs16`). 단일 서버+자손 RSS가 동시 16에서 최대 4.6GiB(별도 LO 컨테이너 메모리 제외)에 달해 컨테이너 메모리 예산과 LO 실행 구성을 정해야 한다(`deploy16`).

원자료는 저장소에 포함하지 않는(git 무시 폴더) `data/bench/baseline16/full-76b8d0d/`와 보조 진단 `data/bench/baseline16/r1-diag/` 아래에 두었다.

## 2. 측정 환경과 명령

### 2.1 측정 대상과 기계

| 항목 | 값 | 근거 |
|---|---|---|
| 측정 대상 커밋 | `develop` `76b8d0d` (`git archive 76b8d0d` 사본을 `PYTHONPATH`로 앞세워 실행) | `data/bench/baseline16/src-76b8d0d/` |
| CPU | AMD Ryzen 5 8600G w/ Radeon 760M Graphics (논리 코어 12개) | `full-76b8d0d/summary.json`의 `machine` |
| 메모리 | 26.49GiB (28,445,376,512바이트, 측정 시작 시 가용 20,405MiB) | `full-76b8d0d/summary.json`의 `machine.memory_bytes` |
| 운영체제·파이썬 | Linux 7.0.0-44-generic x86_64 (glibc 2.43), Python 3.12.16 (`uv sync --all-extras --python 3.12 --locked`) | `full-76b8d0d/summary.json`의 `machine.platform` |
| LibreOffice(LO) | Docker 이미지 `docengine-lo:26.2.6` (`DEFAULT_SOFFICE_COMMAND`, `--network none --memory {memory_mib}m --memory-swap {memory_mib}m`), 시작 전 기준 컨테이너 수 0 | `full-76b8d0d/load/*/summary.json`의 `procs.docker_lo_baseline` |
| OCR 모델 | `data/models/ocr` (PP-OCRv5 ONNX 두 파일, `DOCENGINE_OCR_MODEL_DIR` 자동 연결) | `tools/stress/server.py`의 `build_server_env` |
| 서버 포트 | `18160` (`127.0.0.1:18160`), 임시 폴더 `TMPDIR=data/tmp` | `tools/stress/run.py` |

기준 장비가 아닌 개발 기계에서 측정한 값이다. 또한 Docker 컨테이너 수(`docker ps --filter ancestor=docengine-lo:26.2.6 -q`)는 측정 시작 전 기준값만 빼므로, 측정 도중 같은 기계의 다른 작업이 같은 이미지로 컨테이너를 띄우면 그 수도 함께 잡힐 수 있다.

### 2.2 입력 표본(37건)

공개 말뭉치에서 시드 `16`으로 고정 선택했다(`tools/stress/inputs.py`). 형식마다 크기 상위 5% 문서를 1건 이상 포함하고, 출력 종류는 `package`와 `markdown`을 요청마다 번갈아 섞어 `/v1/convert`에 실제 HTTP로 보냈다. 고른 전체 목록은 원자료 `data/bench/baseline16/full-76b8d0d/inputs.csv`에 있다.

| 형식 | 출처 목록 | 표본 수 | 최소 크기 | 최대 크기(상위 5% 포함) | 대표 대형 표본 |
|---|---|---:|---:|---:|---|
| hwp | `corpus/manifest/h1.csv` (`REA_HWP_CORPUS`) | 10 | 8,704B | 10,418,688B | `oss/rhwp/exam_kor.hwp` (10.42MB), `3-09월_교육_통합_2024-구분선아래20.hwp` (5.82MB) |
| hwpx | `corpus/manifest/parse-gold.csv` 중 `hwp-corpus/` (`REA_HWP_CORPUS`) | 5 | 12,899B | 324,413B | `noori.hwpx` (324KB) |
| docx | `corpus/manifest/o-office.csv` (`data/`) | 5 | 133,304B | 7,018,579B | `govuk__Annex_Examples_-_Resolving_validation_errors_v1_2025-26.docx` (7.02MB) |
| xlsx | `corpus/manifest/o-office.csv` (`data/`) | 3 | 25,064B | 325,446B | `StructuredRefs-lots-with-lookups.xlsx` (325KB) |
| pptx | `corpus/manifest/o-office.csv` (`data/`) | 3 | 30,463B | 179,901B | `n821567.pptx` (180KB) |
| pdf | `corpus/manifest/p-pdf.csv` (`data/`) | 8 | 42,464B | 475,068B | `odl-bench/pdfs/01030000000010.pdf` (475KB) |
| image | `data/omnidocbench-data/images` | 3 | 272,445B | 8,333,124B | `newspaper_Chicago Tribune_0801@magazinesclubnew_page_032.png` (8.33MB) |

### 2.3 실행 명령

스모크 실행(켜지고 끝까지 도는지 보는 최소 실행, `data/bench/baseline16/smoke-all/`, 소요 9분 58초)을 먼저 통과시킨 뒤 본 측정을 돌렸다.

```bash
# 사본 준비
mkdir -p data/bench/baseline16/src-76b8d0d data/tmp
git archive 76b8d0d src corpus docs/spec pyproject.toml | tar -x -C data/bench/baseline16/src-76b8d0d

# 본 측정(load 8단계 × 10분 + soak 120분 + hostile 54건, 총 3시간 29분 35초)
TMPDIR=data/tmp \
REA_HWP_CORPUS=<hwp-corpus 경로> \
PYTHONPATH=data/bench/baseline16/src-76b8d0d/src \
nohup uv run --python 3.12 python tools/stress/run.py all \
  --out data/bench/baseline16/full-76b8d0d \
  --minutes 10 --soak-minutes 120 \
  --concurrency 1,4,8,16 --profiles default,expanded \
  --soak-concurrency 4 --soak-max-active 4 --soak-max-waiting 32 \
  --bucket-minutes 10 --settle-seconds 30 --port 18160 --seed 16 \
  > data/bench/baseline16/full-76b8d0d.log 2>&1 &
```

기본 설정(`default`)은 `docengine serve --host 127.0.0.1 --port 18160`을 직접 띄웠고(`max_active=2, max_waiting=8, timeout_seconds=300`), 확장 설정(`expanded`, `soak`)은 `tools/stress/serve_config.py`로 `create_app(ServerConfig(max_active=4, max_waiting=32))`을 띄웠다.

## 3. 동시 부하 측정 결과(`load`)

원자료: `data/bench/baseline16/full-76b8d0d/load/summary.json`, 각 단계 `load/<설정>_c<동시수>/{requests.jsonl,procs.jsonl,metrics.jsonl,summary.json}`.

### 3.1 설정·동시 수별 요약

아래 표의 `p50`·`p95`·`p99`와 `TTFB`(Time To First Byte, 첫 바이트 수신 시간)는 **성공한 마지막 HTTP 시도만의 지연**이다. 503 `BUSY` 재시도 대기를 포함한 첫 시도~최종 성공 지연은 표 아래에 따로 적는다.

| 설정 | 동시 수 | 성공(200) | 503이 아닌 실패 | 503(BUSY) | 처리량(문서/분) | 고유 변환 추정(문서/분) | p50(s) | p95(s) | p99(s) | TTFB p50(s) | 서버 RSS 시작/최대/끝(MiB) | 전체 RSS 최대(MiB) | 최대 자손/좀비/LO | 30초 뒤 자손/LO 증분 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| default(2x8) | 1 | 218 | 0 | 0 | 21.79 | 21.79 | 1.185 | 12.842 | 17.108 | 1.160 | 54.4 / 272.7 / 237.8 | 1,062.7 | 2 / 1 / 1 | 0 / 0 |
| default(2x8) | 4 | 437 | 0 | 0 | 42.94 | 42.84 | 3.263 | 16.562 | 23.189 | 3.108 | 54.7 / 511.1 / 448.7 | 1,836.6 | 4 / 1 / 2 | 0 / 0 |
| default(2x8) | 8 | 686 | 0 | 0 | 68.15 | 43.51 | 4.143 | 20.983 | 35.152 | 3.744 | 55.0 / 932.5 / 890.0 | 2,101.8 | 5 / 1 / 2 | 0 / 0 |
| default(2x8) | 16 | 554 | 0 | 714 | 54.74 | 44.46 | 7.019 | 29.760 | 53.269 | 6.239 | 54.8 / 977.3 / 848.1 | 2,281.4 | 5 / 1 / 2 | 0 / 0 |
| expanded(4x32) | 1 | 230 | 0 | 0 | 22.49 | 22.49 | 1.177 | 12.476 | 16.742 | 1.154 | 54.5 / 320.7 / 226.9 | 1,045.2 | 2 / 1 / 1 | 0 / 0 |
| expanded(4x32) | 4 | 775 | 0 | 0 | 75.69 | 73.54 | 1.372 | 14.604 | 19.758 | 1.323 | 54.4 / 652.5 / 585.0 | 2,908.8 | 7 / 1 / 3 | 0 / 0 |
| expanded(4x32) | 8 | 1,392 | 0 | 0 | 136.60 | 87.14 | 1.514 | 15.316 | 20.974 | 1.444 | 54.8 / 1,074.6 / 981.7 | 3,308.1 | 8 / 2 / 3 | 0 / 0 |
| expanded(4x32) | 16 | 2,190 | 0 | 0 | 212.47 | 82.08 | 2.227 | 17.450 | 23.413 | 2.106 | 54.5 / 1,706.6 / 1,421.6 | 4,735.4 | 14 / 4 / 3 | 0 / 0 |

- 근거 필드: 각 단계 `summary.json`의 `requests.{succeeded_requests,failed_non_503_requests,busy_503_count,throughput_docs_per_min,latency_seconds,ttfb_seconds}`와 `procs.{server_rss_mib,total_rss_mib,descendants_max,zombies_max,docker_lo_delta_max,after_settle}`.
- 상태 코드별 수는 `default_c16`만 `200: 554, 503: 714`이고 나머지 7단계는 모두 `200` 100%다. 오류 코드도 `default_c16`의 `BUSY: 714` 외에는 0건이다.
- **503 재시도를 포함한 지연(`default_c16`)**: `load/default_c16/requests.jsonl`(성공 554건)을 첫 시도 시각부터 최종 성공 시각까지(`Retry-After` 5초 대기 포함)로 다시 세면 **p50 7.759s, p95 58.528s, p99 145.357s, 최대 228.798s**로, 마지막 성공 시도만의 지연(p95 29.760s, p99 53.269s, 최대 73.088s)보다 꼬리가 2.7~3.1배 길다. 이후 측정에서 503 감소 효과를 바로 비교할 수 있도록 `tools/stress/stats.py`에 `end_to_end_latency_seconds` 집계를 추가했다.
- **`InFlight` 결과 공유와 비교 규칙**: 표본이 37건이고 파일 이름이 표본마다 고정(`doc-{idx}.<ext>`)이라 동시 수가 늘면 진행 중인 느린 문서(12~17초)에 다른 작업자가 겹쳐 `InFlight`(REQ-SRV-025)로 결과를 나눠 받는다. `requests.jsonl`의 시각 겹침 집계 기준 공유 요청 수는 `default_c8` 248/686건(36%), `default_c16` 104/554건(19%), `expanded_c4` 22/775건(3%), `expanded_c8` 504/1,392건(36%), `expanded_c16` 1,344/2,190건(61%)이다. 따라서 `expanded_c8` 136.60·`expanded_c16` 212.47 문서/분은 순수 변환 능력이 아니며, 서버가 빨라지면 겹침이 줄어 오히려 표면 처리량이 달라질 수 있다. 뒤 노드(`pool16`·`jobs16`)가 순수 변환 성능을 비교할 때는 **`--unique-filenames` 옵션**(요청마다 다른 파일 이름 사용, `InFlight` 공유 비활성화) 또는 `summary.json`의 `unique_throughput_docs_per_min`(공유 추정분을 뺀 고유 변환 처리량: `max_active=2` 약 43~44문서/분, `max_active=4` 약 74~87문서/분)을 기준으로 삼아야 한다.
- **자손 최대 시점과 RSS 최대 시점 분리**: `expanded_c16`의 `procs.jsonl`에서 자손 최대 14개(`python` 12 + `docker` 2, 좀비 1 별도)는 경과 `394.1초` 시점(서버 RSS 1,427.8MiB, 전체 RSS 2,604.9MiB)이고, 전체 RSS 최대 4,735.4MiB는 경과 `555.1초` 시점(자손 9개: `python` 8 + `docker` 1, 서버 RSS 1,628.3MiB)이다(아래 B-07).

### 3.2 형식별 지연(`load` 대표 3단계, 성공한 마지막 시도 기준)

원자료: `load/{default_c1,expanded_c4,expanded_c16}/summary.json`의 `requests.by_format`.

| 형식 | `default_c1` p50 / p95 / p99(s) | `expanded_c4` p50 / p95 / p99(s) | `expanded_c16` p50 / p95 / p99(s) | 비고 |
|---|---|---|---|---|
| docx | 1.474 / 17.114 / 17.258 | 1.770 / 20.344 / 20.984 | 3.930 / 22.761 / 28.502 | LO Docker 조판 포함 (`oasis__mqtt-v5.0-os.docx` 최장) |
| hwp | 1.138 / 12.704 / 12.850 | 0.594 / 14.176 / 14.820 | 2.551 / 16.570 / 19.109 | `exam_kor.hwp`(10.4MB) 등 대형 문서가 p95 결정 |
| hwpx | 0.265 / 0.290 / 0.291 | 0.337 / 0.419 / 0.483 | 0.952 / 5.248 / 9.346 | 프로세스 기동 ~0.24초가 대부분, c=16에서 대기열 지연 반영 |
| image | 2.342 / 5.449 / 5.449 | 2.860 / 6.478 / 6.992 | 3.934 / 9.885 / 13.932 | CPU PP-OCRv5 실행 (8.33MB 신문 PNG 포함) |
| pdf | 0.338 / 1.278 / 1.287 | 0.432 / 1.651 / 1.746 | 1.452 / 5.272 / 19.547 | 1~수쪽 PDF는 빠르나 c=16 대기열에서 p99 19.5초 |
| pptx | 1.194 / 1.279 / 1.279 | 1.472 / 1.704 / 1.944 | 1.957 / 6.366 / 19.710 | LO Docker 조판 포함 |
| xlsx | 1.916 / 13.423 / 13.423 | 2.342 / 15.778 / 17.561 | 4.036 / 21.217 / 24.582 | `StructuredRefs-lots-with-lookups.xlsx`가 p95 결정 |

출력 종류별로는 `default_c1`에서 `package`(109건) p50 1.203s·p95 13.273s·max 17.258s, `markdown`(109건) p50 1.172s·p95 12.393s·max 15.337s였다(`load/default_c1/requests.jsonl`). `markdown`만 요청해도 오피스 형식의 LO 조판과 전체 엔진 파이프라인을 그대로 수행해 시간 차이가 거의 없다.

## 4. 2시간 연속 처리 결과(`soak`)

원자료: `data/bench/baseline16/full-76b8d0d/soak/{summary.json,requests.jsonl,procs.jsonl,metrics.jsonl}`.

- **설정과 총괄**: 동시 4, `max_active=4, max_waiting=32, timeout_seconds=300`, 총 경과 `7,211.0초`(120분 + 진행 중 요청 마무리 11초).
- **요청 집계**: 총 `10,061건`(`package` 5,030건, `markdown` 5,031건), HTTP `200` `10,061건`, 실패 `0건`, 503 `0건`, 평균 처리량 **`83.71 문서/분`**. `/metrics` 마지막 표본(`soak/metrics.jsonl` 725번째 줄)도 `docengine_requests_total` 합계 10,061, `docengine_failures_total` 0, `docengine_duration_seconds_count` 10,061로 일치한다.
- **지연(성공 전체)**: p50 `1.208s`, p95 `13.619s`, p99 `18.281s`, max `21.248s`. TTFB p50 `1.162s`, p95 `12.582s`, p99 `15.650s`.
- **프로세스·메모리**: 서버 RSS 시작 `54.41MiB` → 최대 `878.43MiB` → 끝 `743.27MiB` → 30초 안정화 후 `742.46MiB`. 자손 포함 전체 RSS 최대 `3,014.38MiB`, 자손 최대 7개(좀비 최대 2개, Docker LO 증분 최대 3개). 종료 30초 뒤 잔류 자손 `0`, 좀비 `0`, `soffice` `0`, Docker LO 컨테이너 `0`.

### 4.1 10분 구간별 RSS·자손·처리량 추이

원자료: `data/bench/baseline16/full-76b8d0d/soak/summary.json`의 `buckets`.

| 구간 | 성공 | 실패 | 503 | 처리량(건/분) | p50(s) | p95(s) | 서버 RSS 중앙/최대(MiB) | 전체 RSS 최대(MiB) | 자손 평균/최대 | LO 증분 최대 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0~10m | 762 | 0 | 0 | 76.2 | 1.373 | 14.311 | 468.3 / 586.3 | 3,012.7 | 4.68 / 7 | 3 |
| 10~20m | 841 | 0 | 0 | 84.1 | 1.242 | 13.727 | 523.9 / 748.6 | 3,014.4 | 3.24 / 7 | 3 |
| 20~30m | 832 | 0 | 0 | 83.2 | 1.205 | 13.263 | 653.6 / 790.2 | 2,210.6 | 2.71 / 6 | 3 |
| 30~40m | 860 | 0 | 0 | 86.0 | 1.201 | 13.163 | 657.9 / 781.5 | 2,182.0 | 2.73 / 6 | 3 |
| 40~50m | 840 | 0 | 0 | 84.0 | 1.191 | 13.249 | 647.6 / 803.7 | 2,153.2 | 2.72 / 6 | 3 |
| 50~60m | 849 | 0 | 0 | 84.9 | 1.192 | 13.297 | 671.3 / 813.0 | 2,203.1 | 2.75 / 7 | 3 |
| 60~70m | 843 | 0 | 0 | 84.3 | 1.193 | 13.271 | 728.8 / 818.3 | 2,221.2 | 2.73 / 6 | 3 |
| 70~80m | 840 | 0 | 0 | 84.0 | 1.195 | 13.246 | 724.9 / 835.0 | 2,204.5 | 2.70 / 6 | 3 |
| 80~90m | 856 | 0 | 0 | 85.6 | 1.202 | 13.264 | 721.8 / 878.4 | 2,274.7 | 2.75 / 6 | 3 |
| 90~100m | 832 | 0 | 0 | 83.2 | 1.199 | 13.489 | 703.5 / 784.1 | 2,189.9 | 2.68 / 7 | 3 |
| 100~110m | 862 | 0 | 0 | 86.2 | 1.211 | 13.227 | 706.1 / 814.8 | 2,251.3 | 2.74 / 6 | 3 |
| 110~120m | 840 | 0 | 0 | 84.0 | 1.202 | 13.356 | 712.8 / 853.8 | 2,215.0 | 2.72 / 6 | 3 |
| 120m~(마무리 11초) | 4 | 0 | 0 | - | 11.826 | 12.388 | 695.7 / 767.3 | 1,674.0 | 1.73 / 2 | 0 |

관찰: 서버 RSS는 처음 60~70분 동안 54.4MiB → 728.8MiB까지 점진 상승한 뒤 후반 50분 동안은 703~729MiB(최대 878.4MiB)에서 고원 형태를 보였다. 무한 누수는 보이지 않았으나, `retention_seconds=0`(보관 끔) 상태에서도 서버 본체 RSS가 유휴 30초 뒤 742.5MiB(시작의 13.6배)에 고착됐다. 처리량(83~86건/분)과 지연(p50 1.19~1.21초, p95 13.2~13.5초)은 2시간 내내 흔들리지 않았고 자손 프로세스 누적도 없었다.

### 4.2 형식별 지연(`soak` 10,061건)

원자료: `data/bench/baseline16/full-76b8d0d/soak/summary.json`의 `requests.by_format`.

| 형식 | 요청(성공) | p50(s) | p95(s) | p99(s) | TTFB p50(s) |
|---|---:|---:|---:|---:|---:|
| docx | 1,359 | 1.544 | 18.293 | 20.450 | 1.540 |
| hwp | 2,716 | 0.520 | 13.184 | 13.733 | 0.471 |
| hwpx | 1,361 | 0.288 | 0.376 | 0.426 | 0.288 |
| image | 816 | 2.412 | 5.924 | 6.234 | 2.363 |
| pdf | 2,175 | 0.371 | 1.379 | 1.569 | 0.356 |
| pptx | 817 | 1.264 | 1.450 | 1.575 | 1.248 |
| xlsx | 817 | 2.447 | 15.991 | 18.854 | 1.997 |

## 5. 깨진·악성 입력 묶음 측정 결과(`hostile`)

원자료: `data/bench/baseline16/full-76b8d0d/hostile_run/{summary.json,summary.md,requests.jsonl}` 및 생성 파일 `data/bench/baseline16/full-76b8d0d/hostile/`(저장소 밖).

- 총 54건 전송(XML 엔티티 재귀 폭증인 `billion laughs`, XML 외부 엔티티 주입인 `XXE`, ZIP 폭탄, 거대 PNG, 악성 PDF, 암호 문서, 잘린 파일, 0바이트 파일, 확장자 불일치, 손상 HWP OLE 포함). 매 입력 직후 소형 정상 카나리(장애 뒤 정상 동작을 확인하려고 중간에 끼워 넣는 정상 표본, hwp·hwpx·pdf·docx 순환) 54건 전송.
- **서버 생존**: 54/54 모두 `/v1/health` 200 유지(서버 사망 0회). **카나리 회복**: 54/54 성공. **XXE `/etc/passwd` 노출**: 0건(docx·hwpx 모두 `422 CORRUPT` 차단). **종료 30초 뒤 잔류**: 자손 0, 좀비 0, Docker LO 0(`hostile_run/summary.json`의 `after_settle`).

### 5.1 전체 54건 결과 표

표의 「자손 최대 RSS」는 요청 진행 중 **0.2초 간격으로 표본 추출한 자손 프로세스 RSS 합**(서버 본체 RSS 미포함)이므로 0.2초보다 짧은 순간 최고값은 놓칠 수 있다.

| 입력 이름 | 분류 | 크기(B) | 기대 | 상태 | 오류 코드 | 시간(s) | 자손 최대 RSS(MiB, 0.2초 표본) | 서버 생존 | XXE 노출 | 직후 정상 변환 |
|---|---|---:|---|---:|---|---:|---:|---|---|---|
| `trunc10_hwp` | truncated | 870 | 422 CORRUPT | 422 | `CORRUPT` | 0.011 | 0.0 | alive | - | OK(hwp,0.31s) |
| `trunc50_hwp` | truncated | 4,352 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(hwpx,0.24s) |
| `trunc10_hwpx` | truncated | 1,289 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(pdf,0.27s) |
| `trunc50_hwpx` | truncated | 6,449 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(docx,1.36s) |
| `trunc10_docx` | truncated | 13,330 | 422 CORRUPT | **200** | `OK` | 0.255 | 51.9 | alive | - | OK(hwp,0.31s) |
| `trunc50_docx` | truncated | 66,652 | 422 CORRUPT | **200** | `OK` | 0.255 | 52.0 | alive | - | OK(hwpx,0.24s) |
| `trunc10_xlsx` | truncated | 2,506 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(pdf,0.28s) |
| `trunc50_xlsx` | truncated | 12,532 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(docx,1.33s) |
| `trunc10_pptx` | truncated | 3,046 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(hwp,0.31s) |
| `trunc50_pptx` | truncated | 15,231 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(hwpx,0.25s) |
| `trunc10_pdf` | truncated | 4,246 | 422 CORRUPT | 422 | `CORRUPT` | 0.239 | 51.7 | alive | - | OK(pdf,0.28s) |
| `trunc50_pdf` | truncated | 21,232 | 422 CORRUPT | 422 | `CORRUPT` | 0.240 | 51.8 | alive | - | OK(docx,1.32s) |
| `trunc10_image` | truncated | 27,244 | 422 CORRUPT | 422 | `CORRUPT` | 0.401 | 60.3 | alive | - | OK(hwp,0.31s) |
| `trunc50_image` | truncated | 136,222 | 422 CORRUPT | 422 | `CORRUPT` | 0.402 | 60.6 | alive | - | OK(hwpx,0.25s) |
| `empty_hwp` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(pdf,0.28s) |
| `empty_hwpx` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(docx,1.34s) |
| `empty_docx` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(hwp,0.32s) |
| `empty_xlsx` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(hwpx,0.25s) |
| `empty_pptx` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(pdf,0.27s) |
| `empty_pdf` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(docx,1.31s) |
| `empty_png` | empty | 0 | 415/422 | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(hwp,0.31s) |
| `mismatch_pdf_as_docx` | mismatch | 42,464 | 서명 판별+경고 | 200 | `OK` | 0.281 | 53.8 | alive | - | OK(hwpx,0.25s) |
| `mismatch_img_as_pdf` | mismatch | 272,445 | 서명 판별+경고 | 200 | `OK` | 1.952 | 577.4 | alive | - | OK(pdf,0.27s) |
| `mismatch_hwp_as_xlsx` | mismatch | 8,704 | 서명 판별+경고 | 200 | `OK` | 0.311 | 62.6 | alive | - | OK(docx,1.34s) |
| `mismatch_docx_as_hwp` | mismatch | 133,304 | 서명 판별+경고 | 200 | `OK` | 1.354 | 84.5 | alive | - | OK(hwp,0.31s) |
| `mismatch_text_as_pdf` | mismatch | 36 | 415 UNSUPPORTED | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(hwpx,0.24s) |
| `mismatch_random_as_hwp` | mismatch | 4,096 | 415 UNSUPPORTED | 415 | `UNSUPPORTED_FORMAT` | 0.001 | 0.0 | alive | - | OK(pdf,0.28s) |
| `zipbomb_docx` (2.5GiB 선언) | zip_bomb | 132,533 | 422 LIMIT_EXCEEDED | **200** | `OK` | **10.411** | **543.8** | alive | - | OK(docx,1.34s) |
| `zipbomb_xlsx` (2.5GiB 선언) | zip_bomb | 133,300 | 422 LIMIT_EXCEEDED | **200** | `OK` | **5.336** | **1,226.4** | alive | - | OK(hwp,0.31s) |
| `zipbomb_pptx` (2.5GiB 선언) | zip_bomb | 133,260 | 422 LIMIT_EXCEEDED | **200** | `OK` | 1.766 | 242.5 | alive | - | OK(hwpx,0.25s) |
| `zipbomb_hwpx` (2.5GiB 선언) | zip_bomb | 132,633 | 422 LIMIT_EXCEEDED | 422 | `LIMIT_EXCEEDED` | 0.399 | 57.8 | alive | - | OK(pdf,0.28s) |
| `zipbomb_odt` (2.5GiB 선언) | zip_bomb | 132,246 | 422 LIMIT_EXCEEDED | **200** | `OK` | 1.793 | 275.0 | alive | - | OK(docx,1.36s) |
| `zipbomb_nested_docx` | zip_bomb_nested | 4,191 | 422 또는 무시 | 200 | `OK` | 1.118 | 83.3 | alive | - | OK(hwp,0.31s) |
| `zipbomb_nested_hwpx` | zip_bomb_nested | 4,180 | 422 또는 무시 | 200 | `OK` | 0.238 | 51.6 | alive | - | OK(hwpx,0.24s) |
| `zipbomb_many_members_docx` (20만 개) | zip_bomb_many_members | 18,401,238 | 422 LIMIT_EXCEEDED | **200** | `OK` | **102.943** | 269.1 | alive | - | OK(pdf,0.28s) |
| `xml_billion_laughs_docx` | xml_entity | 990 | 422 CORRUPT | 422 | `CORRUPT` | 0.241 | 51.6 | alive | - | OK(docx,1.32s) |
| `xml_billion_laughs_hwpx` | xml_entity | 1,018 | 422 CORRUPT | 422 | `CORRUPT` | 0.241 | 51.6 | alive | - | OK(hwp,0.31s) |
| `xml_xxe_docx` | xml_xxe | 932 | 422 / 미노출 | 422 | `CORRUPT` | 0.240 | 51.7 | alive | NO | OK(hwpx,0.25s) |
| `xml_xxe_hwpx` | xml_xxe | 957 | 422 / 미노출 | 422 | `CORRUPT` | 0.241 | 51.6 | alive | NO | OK(pdf,0.28s) |
| `xml_deep_nested_docx` (20만 깊이) | xml_deep | 2,549 | 422 LIMIT_EXCEEDED | 422 | `LIMIT_EXCEEDED` | 0.548 | 108.4 | alive | - | OK(docx,1.31s) |
| `xml_deep_nested_hwpx` (20만 깊이) | xml_deep | 2,572 | 422 LIMIT_EXCEEDED | **200** | `OK` | 0.457 | 57.0 | alive | - | OK(hwp,0.31s) |
| `xlsx_sparse_huge_dim` | xlsx_huge | 1,519 | 422 LIMIT_EXCEEDED | 422 | `LIMIT_EXCEEDED` | 0.236 | 51.6 | alive | - | OK(hwpx,0.25s) |
| `xlsx_millions_cells` (250만 칸) | xlsx_huge | 4,956,430 | 422 LIMIT_EXCEEDED | 422 | `LIMIT_EXCEEDED` | 3.587 | 254.6 | alive | - | OK(pdf,0.28s) |
| `image_huge_png` (50000×50000) | image_bomb | 303,851 | 422 LIMIT_EXCEEDED | 422 | `LIMIT_EXCEEDED` | 0.407 | 60.1 | alive | - | OK(docx,1.33s) |
| `image_corrupt_png` | image_corrupt | 53 | 422 CORRUPT | 422 | `CORRUPT` | 0.398 | 60.3 | alive | - | OK(hwp,0.31s) |
| `image_corrupt_jpeg` | image_corrupt | 46 | 422 CORRUPT | 422 | `CORRUPT` | 0.401 | 60.4 | alive | - | OK(hwpx,0.25s) |
| `pdf_many_pages` (12만 쪽) | pdf_hostile | 839,343 | 422 LIMIT_EXCEEDED | **200** | `LIMIT_EXCEEDED` | **7.893** | 118.1 | alive | - | OK(pdf,0.28s) |
| `pdf_cyclic_refs` | pdf_hostile | 319 | 422 CORRUPT | **200** | `OK` | 0.248 | 52.0 | alive | - | OK(docx,1.32s) |
| `pdf_corrupt_xref` | pdf_hostile | 170 | 422 CORRUPT | 422 | `CORRUPT` | 0.237 | 51.6 | alive | - | OK(hwp,0.31s) |
| `encrypted_docx` | encrypted | 2,560 | 422 ENCRYPTED | 422 | `ENCRYPTED` | 0.001 | 0.0 | alive | - | OK(hwpx,0.25s) |
| `encrypted_hwp_corpus` | encrypted | 8,192 | 422 ENCRYPTED | 422 | `ENCRYPTED` | 0.001 | 0.0 | alive | - | OK(pdf,0.27s) |
| `encrypted_hwpx_corpus` | encrypted | 8,929 | 422 ENCRYPTED | 422 | `ENCRYPTED` | 0.001 | 0.0 | alive | - | OK(docx,1.32s) |
| `hwp_ole_header_random` | hwp_corrupt | 66,560 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(hwp,0.30s) |
| `hwp_ole_magic_random` | hwp_corrupt | 66,048 | 422 CORRUPT | 422 | `CORRUPT` | 0.001 | 0.0 | alive | - | OK(hwpx,0.25s) |

## 6. 실패와 위험 목록 및 노드 배정

심각도는 세 단계(서버가 죽음 / 다른 요청에 영향 / 그 요청만 느림·틀림)로 분류한다. 모든 재현 명령은 `REA_HWP_CORPUS=<hwp-corpus 경로>`와 `TMPDIR=data/tmp` 환경에서 실행한다.

| 번호 | 일어난 일(근거) | 심각도 | 배정 노드 | 재현 명령(한 줄) |
|---|---|---|---|---|
| **B-01** | 20만 멤버 DOCX(`zipbomb_many_members_docx`, 18.4MB)가 멤버 수 상한 없이 통과해 **102.94초** 동안 슬롯과 LO 컨테이너를 점유하고 `200 OK`를 반환했다(`hostile_run/summary.json`). 76b8d0d 사본 분해 측정(`r1-diag/s1_o1_breakdown.txt`)에서 `detect()` 0.56초, `match_word_table_layout()` 0.54초, LO 없는 엔진 처리 1.73초였고, 전체 102.94초 중 약 101초는 멤버 수 검사 없이 20만 멤버 ZIP을 LO 컨테이너에 넘겨 여는 데 쓰였다. | 다른 요청에 영향 | **harden16** | `uv run --python 3.12 python tools/stress/run.py hostile --out data/bench/baseline16/repro-b01 --only zipbomb_many_members_docx` |
| **B-02** | 압축 132KB·선언 풀린 크기 2.5GiB(같은 이름 128MiB 멤버 20회 겹침) ZIP 폭탄이 `hwpx`(풀린 크기 상한 48MiB로 0.40초 `422 LIMIT_EXCEEDED` 차단)를 뺀 4개 형식(`docx` 10.41초·543.8MiB, `xlsx` 5.34초·**1,226.4MiB**, `pptx` 1.77초·242.5MiB, `odt` 1.79초·275.0MiB)에서 모두 `200 OK`로 통과했다(`hostile_run/summary.json`). `detect.py`가 중복 멤버 이름·총 선언 풀린 크기·압축비를 검사하지 않고, 엔진은 중복 이름 중 1개(128MiB)만 읽어 기본 상한 1GiB(`limits.py` 26줄) 안에 들어 통과한다. 분해 측정(`r1-diag/s1_o1_breakdown.txt`) 결과: `docx`는 `docx_tables.py` 61줄이 반복마다 `raw`를 덮어쓰며 20개 항목(2.5GiB)을 차례로 해제하는 데 8.83초(최대 RSS 431.6MiB)를 썼다. `xlsx`는 파싱(0.45초, 303.8MiB, 256MiB 해제)을 통과한 뒤 `tail_files`에서 `flow.html`(134.2MB)과 `canonical.json`(402.7MB, 합계 536.9MB)을 직렬화하며 RSS가 1,078.7MiB(서버 자손 최대 1,226.4MiB)까지 치솟아 133KB 입력이 512MiB 응답으로 증폭됐다. `pptx`·`odt`는 각 128MiB를 읽어 LO 제외 0.52~0.53초(304MiB)로 통과했다. | 다른 요청에 영향 | **harden16** | `uv run --python 3.12 python tools/stress/run.py hostile --out data/bench/baseline16/repro-b02 --only zipbomb_docx,zipbomb_xlsx,zipbomb_pptx,zipbomb_odt` |
| **B-03** | 앞 10%·50%만 남긴 잘린 DOCX(`trunc10_docx`·`trunc50_docx`, 원본 `poi__chartex.docx`)가 `422 CORRUPT` 대신 `200 OK`로 통과했다(`hostile_run/summary.json`). 바깥 ZIP 끝 디렉터리(EOCD)가 잘리자 파이썬 `zipfile`이 앞쪽 10%에 비압축 저장된 내장 차트 `.xlsx`의 EOCD를 찾아내 `XLSX`로 오판했다. | 그 요청만 느림·틀림 | **harden16** | `uv run --python 3.12 python tools/stress/run.py hostile --out data/bench/baseline16/repro-b03 --only trunc10_docx,trunc50_docx` |
| **B-04** | 20만 단계 중첩 XML을 담은 HWPX(`xml_deep_nested_hwpx`, 2.5KB)가 `422` 거부 없이 `200 OK`(0.46초)로 통과했다(`hostile_run/summary.json`). DOCX는 모든 XML 노드를 기록 수에 더해 `LIMIT_EXCEEDED`로 막지만, HWPX는 알 수 없는 태그와 XML 중첩 깊이를 제한하지 않는다. | 그 요청만 느림·틀림 | **harden16** | `uv run --python 3.12 python tools/stress/run.py hostile --out data/bench/baseline16/repro-b04 --only xml_deep_nested_hwpx` |
| **B-05** | 12만 쪽 PDF(`pdf_many_pages`, 839KB)가 쪽 수 상한(`max_pages=100,000`)을 열자마자 거부하지 않고 100,000쪽까지 순회한 뒤 **7.89초** 만에 HTTP **200** 응답 스트림 끝의 `error.json`(`LIMIT_EXCEEDED`)으로 끝났다(`hostile_run/summary.json`, 응답 102MB 스트리밍). 첫 쪽을 먼저 내보내는 구조 때문에 호출자가 422 대신 200을 받는다. | 그 요청만 느림·틀림 | **harden16** | `uv run --python 3.12 python tools/stress/run.py hostile --out data/bench/baseline16/repro-b05 --only pdf_many_pages` |
| **B-06** | 페이지 트리(`/Kids [3 0 R 2 0 R]`)와 간접 객체(`4<->5`)에 순환 참조를 넣은 PDF(`pdf_cyclic_refs`, 319B)가 `422 CORRUPT` 대신 `200 OK`(0.25초)로 통과했다(`hostile_run/summary.json`). 순환 구조 사전 검증 없이 PDFium 기본 처리에 맡기는 구조다. | 그 요청만 느림·틀림 | **harden16** | `uv run --python 3.12 python tools/stress/run.py hostile --out data/bench/baseline16/repro-b06 --only pdf_cyclic_refs` |
| **B-07** | `InFlight` 결과 공유 시 대기하던 요청들이 `retained_or_shared()`의 `finally`에서 `Gate`를 벗어난 뒤 각자 `produce()`(`src/docengine/server/__init__.py` 321~335·523~539줄)에서 `CappedCall` 별도 프로세스를 동시 기동해 **동시 처리 상한(`max_active`)을 우회**한다. `load/expanded_c16/procs.jsonl`에서 `max_active=4`임에도 `394.1초` 시점에 자손이 최대 **14개**(`python` 12 + `docker` 2, 서버 RSS 1,427.8MiB, 전체 RSS 2,604.9MiB), `555.1초` 시점에 전체 RSS가 최대 **4,735.4MiB**(자손 9개: `python` 8 + `docker` 1, 서버 RSS 1,628.3MiB)까지 올라갔다. 각 `CappedCall`의 개별 `RLIMIT_AS`는 유지되지만 동시 수가 묶이지 않아 합산 메모리가 커진다. 아래 2분 재현 명령의 기대 확인 기준은 `python 자손 수 > max_active(4)` 발생 여부다(10분 최대치 14개·4.7GiB와 숫자가 같지 않을 수 있다). | 다른 요청에 영향 | **pool16** | `uv run --python 3.12 python tools/stress/run.py load --out data/bench/baseline16/repro-b07 --minutes 2 --concurrency 16 --profiles expanded` |
| **B-08** | 서버 본체(uvicorn) 프로세스 RSS가 부하와 함께 크게 늘어 유휴 후에도 내려오지 않는다. `expanded_c16`에서 시작 54.5MiB → 최대 **1,706.6MiB** → 30초 뒤 1,362.1MiB였고, 2시간 `soak`(`retention_seconds=0`)에서도 시작 54.4MiB → 60~70분 구간 중앙 728.8MiB(최대 **878.4MiB**) → 후반 50분 고원(703~729MiB) → 30초 유휴 뒤 **742.5MiB**(13.6배)에 머물렀다(`load/expanded_c16/summary.json`, `soak/summary.json`). `MALLOC_ARENA_MAX=2` 비교(`r1-diag/s2_arena2` 1분 끝 359.3MiB vs `smoke-all` 361.4MiB)에서 arena 제한 효과가 작아 glibc arena 단편화만으로 설명하기 어렵다. **추정 원인**은 서버 프로세스가 `deliver_canonical` 경로로 큰 정본·그림 객체를 받아 들고(`c=16`에서는 B-07의 `CappedCall` 인자 pickle 경로도 합류 가능) 형성한 동시 워킹셋 최고 수위가 OS로 반환되지 않는 현상이다. | 다른 요청에 영향 | **pool16** (단, `deliver_canonical` 구조가 주원인이면 작업자 풀만으로 해소되지 않을 수 있어 메모리 프로파일링으로 원인 확인 필요) | `uv run --python 3.12 python tools/stress/run.py soak --out data/bench/baseline16/repro-b08 --minutes 20 --concurrency 4 --max-active 4 --max-waiting 32` |
| **B-09** | 문서마다 새 파이썬 엔진 자식 프로세스를 띄워 요청당 최소 **~240ms** 기동 비용과 ~52MiB RSS가 고정 발생한다(`hwpx` p50 `0.265~0.288s`, 즉시 거부되는 깨진 PDF·XML도 `0.237~0.249s`). 또한 `markdown`만 요청해도 오피스 LO 조판을 그대로 실행해 `default_c1` 기준 `markdown` p95가 `12.393s`(`package` `13.273s`와 유사)로 느리다(`load/default_c1/requests.jsonl`, `hostile_run/summary.json`). | 그 요청만 느림·틀림 | **pool16** | `uv run --python 3.12 python tools/stress/run.py load --out data/bench/baseline16/repro-b09 --minutes 2 --concurrency 1 --profiles default` |
| **B-10** | 기본 설정(`max_active=2, max_waiting=8`)이 동시 16 부하를 감당하지 못해 10분 동안 `503 BUSY`가 **714건**(전체 HTTP 요청 1,268건의 56.3%) 발생하고, 표면 처리량이 `c=8`(68.15 문서/분)보다 `c=16`(54.74 문서/분)에서 떨어졌다. 마지막 성공 시도만의 지연은 p95 29.76초·p99 53.27초·최대 73.09초이고, 503 `Retry-After` 대기를 포함한 **첫 시도~최종 성공 지연**은 p95 **58.53초**·p99 **145.36초**·최대 **228.80초**까지 밀렸다(`load/default_c16/summary.json`, `load/default_c16/requests.jsonl`). | 다른 요청에 영향 | **pool16** | `uv run --python 3.12 python tools/stress/run.py load --out data/bench/baseline16/repro-b10 --minutes 3 --concurrency 16 --profiles default` |
| **B-11** | 동기 `/v1/convert` 단일 경로만 있어 대형 문서(`oasis__mqtt-v5.0-os.docx` 평균 17.26초·최대 21.25초, `StructuredRefs` 최대 19.23초, 말뭉치 초대형 문서 80~200초대)가 HTTP 연결과 게이트 슬롯을 길게 점유해 뒤에 온 소형 문서의 꼬리 지연(`expanded_c16`에서 0.3초짜리 `hwpx` 최대 29.14초, `pdf` 최대 32.09초)을 끌어올린다(`load/expanded_c16/summary.json`의 `requests.by_format`, `soak/requests.jsonl`). | 다른 요청에 영향 | **jobs16** | `uv run --python 3.12 python tools/stress/run.py load --out data/bench/baseline16/repro-b11 --minutes 3 --concurrency 16 --profiles expanded` |
| **B-12** | `/metrics` 지표가 운영 진단에 부족하다: (1) `docengine_queue_length`가 실행 중과 대기 중을 합친 `gate.admitted`만 노출한다. (2) `docengine_failures_total`에 오류 코드·상태 코드 레이블이 없어 503 `BUSY`와 500 `ENGINE_CRASH`·422 `CORRUPT`를 구분하지 못한다. (3) `docengine_duration_seconds_count`에 1ms 503 거절이 포함돼(`default_c16`에서 성공 554건인데 `duration_count` 1,268건) 평균 지연이 왜곡된다. (4) 지연 히스토그램(p95·p99)·서버/작업자 RSS 지표가 없다(`load/default_c16/metrics.jsonl`, `src/docengine/server/__init__.py` 718~731줄). | 다른 요청에 영향(운영 진단 불가) | **jobs16** | `uv run --python 3.12 python tools/stress/run.py load --out data/bench/baseline16/repro-b12 --minutes 1 --concurrency 16 --profiles default` |
| **B-13** | 단일 서버+자손 프로세스 RSS만 `expanded_c16`에서 최대 **4,735.4MiB**(4.6GiB)에 달하고, 이와 별도로 LO Docker 컨테이너가 최대 3개 동시 기동하며 cgroup 메모리를 따로 쓴다(`load/expanded_c16/summary.json`, `soak/summary.json`). 또한 호스트에 `soffice`가 없으면 외부 `docker run` 명령에 의존하므로, 컨테이너 배포 시 총 메모리 상한·OOM 격리·LO 실행 구성(컨테이너 내장 또는 전용 변환 서비스)을 정의해야 한다. | 다른 요청에 영향 | **deploy16** | `uv run --python 3.12 python tools/stress/run.py load --out data/bench/baseline16/repro-b13 --minutes 2 --concurrency 16 --profiles expanded` |

## 7. 서버 기본 설정값(「검증 안 됨」 항목)에 대한 측정 평가

`src/docengine/server/__init__.py`의 `ServerConfig`에 적힌 네 가지 미검증 기본값에 대해 이번 기준선 측정이 말해주는 바는 다음과 같다. 첫째, `max_active=2`는 12코어·27GiB 기계에서 자원을 크게 남겼다(`c=4` 고유 변환 처리량이 `max_active=2` 42.84 → `max_active=4` 73.54 문서/분으로 1.72배 상승, p95도 16.56초 → 14.60초로 단축). 다만 `max_active=4`로 올리면 서버+자손 RSS가 최대 2.9~4.6GiB(별도 LO 컨테이너 제외)까지 커지므로 4 vCPU·8GiB급 컨테이너에서는 2~4 사이의 값을 `pool16`의 작업자 풀 도입 뒤 메모리 상한과 함께 다시 확정해야 한다. 둘째, `max_waiting=8`은 동시 16 부하에서 `max_active+max_waiting=10` 상한에 바로 막혀 503 `BUSY` 714건(56.3%)과 첫 시도~성공 기준 p99 145.36초 지연을 낳은 반면, `max_waiting=32`에서는 503 0건으로 2,190건을 소화했다. 그러나 대기 요청의 업로드 본문이 전부 서버 메모리에 남으므로 단순 상향보다 비동기 작업 큐(`jobs16`)와 총 대기 바이트 상한이 함께 필요하다. 셋째, 요청 본문 상한 `100MB`는 공개 말뭉치 표본(최대 10.42MB, 전체 말뭉치 최대 약 16.7~60MB)에 충분하지만, `InMemoryMultiPartParser`가 본문을 전부 RAM에 두므로 `max_waiting=32`에 100MB 요청이 겹치면 이론상 3.2GiB를 대기열만으로 소진할 수 있어 동시 본문 메모리 총량 제한과 함께 재평가해야 한다. 넷째, 처리 시간 상한 `300초`는 이번 정상 표본의 단일 성공 시도 최대 지연(73.09초, 503 재시도 포함 첫 시도~성공 최대 228.80초)과 최악 악성 입력(`zipbomb_many_members_docx`, 102.94초)에서도 한 번도 걸리지 않아 과도하게 느슨하다. 200초대 초대형 문서를 동기 HTTP 연결로 300초까지 붙드는 방식은 리버스 프록시 타임아웃과 슬롯 고갈을 부르므로, 동기 `/v1/convert` 상한은 줄이고 긴 문서는 비동기 `/v1/jobs`(`jobs16`)로 분리하는 편이 타당하다.

## 8. 도구 자체 시험과 공통 확인

- 도구 단위 시험: `tests/unit/stress/{test_stats.py,test_inputs.py,test_hostile.py,test_monitor.py}` 22건(백분위 계산과 `perf.p95` 일치, 503 재시도 포함 첫 시도~성공 지연과 `InFlight` 겹침 집계, 입력 선택 결정성과 상위 5% 경계 동률 표시, 악성 입력 생성기의 SHA-256 바이트 결정성과 폭탄 크기·선언 크기·암호 판별, 프로세스 트리·RSS 수집 검증). 서버 프로세스를 띄우지 않고 약 1.5초에 끝난다.
- 린트·서식: `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools`, `uv run mypy src` 통과.
- 공통 확인 명령과 전체 `pytest` 결과는 마지막 커밋에서 실행해 `check` 줄과 완료 보고에 남긴다.
