# mission-10 together16 노드: 열여섯 번째 묶음을 합친 develop의 시험·안정성 재측정·말뭉치 불변·공개 점검

열여섯 번째 묶음(mission-10)은 docengine 변환 서버(`docengine serve`, Starlette·uvicorn)를 사내 공용 파서·렌더러 서버로 쓸 수 있는 안정성으로 끌어올리는 일이었다. 출발 커밋은 develop의 76b8d0d(0.0.2와 같은 코드)이고, 다섯 노드를 차례로 develop에 합쳤다. 이 문서는 합친 develop 끝 커밋 220bec7에서 전체 시험, baseline16 측정 도구 전체 재측정, 출발 커밋과의 A/B 비교, 정상 문서 출력 불변, 공개 저장소 점검을 한 번씩 한 기록이다. 이 노드는 코드와 시험을 고치지 않았다. 찾은 결함 세 건은 지휘자가 해당 노드(jobs16, harden16, pool16)로 되돌렸고, 고친 커밋을 합친 뒤 다시 잰 값은 「고친 커밋 재확인」 절에 적는다.

측정 자료는 저장소에 넣지 않는 worktree의 `data/bench/`와 `data/bench/together16/`에 있다. 아래에서 「근거」로 적은 경로는 모두 그 폴더 기준이다.

## 요약

| 끝선 | 결과 | 근거 절 |
|---|---|---|
| c1 전체 시험 | 220bec7의 (가)는 jobs16 시험 하나가 시간 순서에 기대어 한 번 실패했다(T-1). 그 시험을 고친 56e5fc4에서 (가) 3,581 통과·실패 0이다. 220bec7의 (나)는 2,846 통과·건너뜀 722, 뷰어 인수 시험은 20 통과이고, ruff·format·mypy는 두 커밋 모두 통과 | 「시험(c1)」, 「고친 커밋 재확인」 |
| c2 안정성 재측정 | baseline16 도구 전체(동시 1·4·8·16 × 기본·확장 각 10분, 2시간 연속, 악성 입력 54건, 작업 API 10분)를 220bec7에서 다시 재 기준선과 나란히 적었다. 503 아닌 실패 0, 서버 본체 RSS 최대 273~1,707 → 92~509MiB, 악성 입력 11건이 422로 바뀜. 동시 4·8을 76b8d0d와 번갈아 세 번씩 잰 A/B에서 확장 설정 p95가 8~13% 늘어(T-3) pool16을 고쳤고, 고친 트리에서는 확장 설정 처리량 +11~12%, p95 같거나 −2%, 큰 hwp −3~4%다 | 「안정성 재측정(c2)」, 「고친 커밋 재확인」 |
| c3 말뭉치 불변·공개 점검 | 220bec7에서 parse-gold pptx 3건이 거부됐다(T-2). 고친 56e5fc4에서 H1 548·parse-gold 369가 76b8d0d와 문서마다 같고, 오피스 112는 실행 날짜·시각을 글로 담는 세 건 말고 결과 파일까지 같다. ODL 200·check_compat도 같다. 공개 점검에서 회사 문장·내부 이름·절대 경로·회사 자료 파일은 0이다 | 「말뭉치 불변(c3)」, 「고친 커밋 재확인」, 「공개 저장소 점검」 |

## 병합

다섯 브랜치를 `git merge --no-ff`로 차례로 합쳤다. 병합 커밋마다 두 부모로 `git merge-tree --write-tree`를 다시 돌려 만든 트리가 실제 병합 커밋의 트리와 같았으므로, 다섯 병합 모두 충돌을 손으로 푼 곳이 없다.

| 순서 | 브랜치(끝 커밋) | 갈라진 커밋 | 커밋 수 | 병합 커밋 | 맡은 실패 | 한 일 |
|---|---|---|---|---|---|---|
| 1 | `mission/baseline16`(36dbf2e) | 76b8d0d | 4 | 1cc7838 | - | 측정 도구 `tools/stress`(동시 부하 `load`, 2시간 연속 `soak`, 깨진·악성 입력 `hostile`)와 76b8d0d 기준선, 실패·위험 목록 B-01~B-13 |
| 2 | `mission/harden16`(f01c61e) | 1cc7838 | 14 | aef87a8 | B-01~B-06 | ZIP 멤버 수·중복 이름·선언 풀린 크기·압축비·경계 정합 사전 검사, 모든 XML 읽기의 깊이 상한(384), PDF 쪽 수 선검사와 쪽 트리 순환 검사 |
| 3 | `mission/pool16`(9e069ac) | 1cc7838 | 14 | 154e789 | B-07~B-10 | 서버 전용 엔진 작업자 풀(`max_active`개 상주, 처리 건수·메모리 증가 기준 교체), `/v1/ready`, SIGTERM 정상 종료 |
| 4 | `mission/jobs16`(059223a) | 154e789 | 11 | 3838ab1 | B-11·B-12 | 비동기 작업 API `/v1/jobs`(결과는 메모리에만 보관), 운영 지표 보강, `X-Request-Id` JSON 구조화 로그 |
| 5 | `mission/deploy16`(9fe3cd9) | 3838ab1 | 5 | 220bec7 | B-13 | 오프라인 서버 컨테이너 이미지(LibreOffice 내장, tini, 비루트), 운영 안내 `docs/ops/README.md` |

harden16과 pool16은 둘 다 1cc7838에서 갈라졌고, pool16은 harden16을 합친 aef87a8 위에 합쳤다. 노드마다 바뀐 곳의 시험과 표본만 돌렸으므로, 이 노드의 전체 pytest와 말뭉치 측정이 합친 코드의 첫 전체 실행이다.

### 시험 수

두 커밋 사본에서 같은 환경 변수로 시험 수집 목록(`pytest --collect-only`)을 뽑아 맞댔다(근거 `together16/collect/`). 76b8d0d는 3,389건, 220bec7은 3,568건이다. 더한 시험은 180건이고 빠진 시험은 1건인데, 빠진 1건은 요구사항 수 기대값을 이름에 담은 시험 `test_real_yaml_has_239_unique_requirements_and_54_thresholds`가 `..._245_...`로 이름만 바뀐 것이다(REQ-SRV-031~036을 더함).

| 노드 | 더한 시험 |
|---|---|
| baseline16 | 22(`tests/unit/stress/` 넷, 이 가운데 `test_hostile.py`는 harden16도 고침) |
| harden16 | 46(`tests/unit/engines/test_hostile_hardening.py`) |
| pool16 | 32(작업자 풀·준비 상태·정상 종료 수용 시험 14, `test_pool.py` 12, `test_readiness.py` 6) |
| jobs16 | 25(`/v1/jobs`·지표·로그 수용 시험 21, `test_jobs.py`·`test_observability.py` 4) |
| pool16·jobs16 | 40(`tests/unit/server/test_config.py`, 두 노드가 모두 더함) |
| deploy16 | 14(`test_build_offline_bundle.py` 10, `test_deploy_container_config.py` 4) |
| 이름만 바뀜 | 1(위 요구사항 수 시험) |

## 이 노드가 찾은 결함

| 번호 | 노드 | 일어난 일 | 근거 | 처리 |
|---|---|---|---|---|
| T-1 | jobs16 | 전체 pytest (가)에서 `tests/acceptance/test_req_srv_034_jobs.py::test_req_srv_034_interactive_convert_preempts_waiting_job_on_same_worker_pool`이 한 번 실패했다. 시험은 작업 j0(CSV 2만 줄)가 작업자를 붙든 동안 작업 j1이 작업자 풀 대기열에 들어간다고 가정한다. 실패한 실행의 구조화 로그에서 j0는 754ms 만에 끝났고 j1은 그 시각부터 같은 작업자에서 바로 돌았다. 곧 j1이 대기열에 들어가기 전에 j0가 작업자를 돌려줘, 대기열 수가 1이 되는 순간이 없었다. 그때 운영자의 다른 작업(파이썬 8프로세스)이 같은 기계에서 돌아 1분 부하가 11 안팎이었다 | `pytest-a.out`. 같은 시험 단독 25회(부하 6~11에서 20회 포함)와 파일 전체 3회는 모두 통과(`together16/flaky/`) | 지휘자가 jobs16을 다시 열어(d1) 배정 순서를 기준으로 판정하게 고쳤다(facb998). 56e5fc4의 (가)에서 통과 |
| T-2 | harden16 | parse-gold의 정상 pptx 3건(Apache POI 시험 자료 `au.asn.aes…Maloney.pptx`, `ca.ubc.cs…HowWeRefactor.pptx`, `bug62513.pptx`)이 `CORRUPT: ZIP 끝 디렉터리(EOCD)가 파일 끝과 맞지 않는다`로 거부된다. 76b8d0d에서는 셋 다 채점됐다. 세 파일 모두 끝 디렉터리(주석 길이 0) 뒤에 1바이트가 더 붙어 있고, 첫 로컬 헤더는 0바이트이며 파이썬 `zipfile`의 `testzip`도 통과한다. `src/docengine/engines/limits.py`의 `check_zip_bounds`가 「파일 길이 − 22 − 주석 길이」 자리에서만 끝 디렉터리 서명을 찾기 때문이다 | `pq-diff-76b8d0d.out`, 이 기계의 공개 ZIP 입력 852개를 같은 함수로 검사한 `together16/zip-bounds-scan.tsv`(거부 4개 = 위 3개 + harden16 기록에 있는 POI 퍼징 시험 xlsx 1개) | 지휘자가 harden16을 다시 열어(d1) 끝 디렉터리를 `zipfile`처럼 찾고 덧붙은 바이트는 허용하되 첫 로컬 헤더 0·중앙 디렉터리 정합 조건은 지키게 고쳤다(56e5fc4). 세 pptx가 다시 채점되고 잘린 docx는 계속 422 |
| T-3 | pool16 | 확장 설정(`max_active=4`) A/B의 p95가 동시 4에서 14.196 → 16.032초, 동시 8에서 19.235 → 20.836초로 세 번의 범위가 겹치지 않게 늘었다. OCR이 도는 큰 hwp 두 건은 동시 1에서도 16~19% 느리다. 작업자를 시작할 때 glibc mmap 문턱을 128KiB로 고정하는 설정(`configure_server_allocator`)을 환경 변수로 건너뛰면 차이가 3~6%로 줄어든다 | `together16/ab-table-final.md`, `single-doc.jsonl`, `diag-bighwp.jsonl` | 지휘자가 pool16을 다시 열어(d1) 작업자 할당자 설정을 서버 본체와 나누고 OCR 아레나 축소를 작업 뒤 한 번으로 바꿨다(254a3c2). develop 병합 커밋 a04245f(트리 47f13c1)에서 해소 |

harden16은 상한값 근거로 o-office의 ZIP 기반 88건, hwpx 46건, 확장 공개 말뭉치 491건을 쟀고 parse-gold의 pptx는 넣지 않았다. T-2는 그 밖의 문서에서 드러났다. T-3은 pool16의 끝선 「p95가 기준선보다 좋거나 같음」이 같은 조건의 A/B에서 지켜지지 않은 것으로, 근거와 원인 가르기는 「A/B 비교」와 「큰 문서 지연」에 있다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, 논리 코어 12개, 메모리 26.49GiB, 리눅스 7.0.0-44, glibc 2.43). 기준 장비가 아니고 다른 작업과 같이 쓴다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16, uvicorn 0.54.0). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive <커밋> src corpus docs/spec tools tests pyproject.toml`을 `data/bench/together16/src-76b8d0d`와 `src-220bec7`에 풀고, 그 안에 worktree의 `data`·`viewer`를 기호 링크로 이었다. bench와 stress는 `PYTHONPATH=<사본>/src`로 돌렸다. ODL 실행 기록의 `DOCENGINE` 줄이 사본의 `docengine`을 가리킨다 |
| stress 도구 | 두 커밋 모두 끝 커밋 사본의 `tools/stress/run.py`를 쓰고, 서버·엔진만 `PYTHONPATH`로 바꿨다. 76b8d0d에는 `tools/stress`가 없고 baseline16도 같은 방식(도구는 작업 폴더, 서버는 76b8d0d 사본)으로 쟀다. 1cc7838 뒤 `tools/stress`에서 바뀐 것은 `jobs` 시나리오를 더한 줄뿐이다(`git diff 1cc7838 HEAD -- tools/stress`에 지운 줄은 import 두 줄의 교체뿐) |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`. stress 서버는 도구 기본값(`DEFAULT_SOFFICE_COMMAND`, `--network none --memory {memory_mib}m`)으로 띄웠다 |
| OCR 모델 | parse-gold·ODL·stress에만 `data/models/ocr`(PP-OCRv5 ONNX)를 주고, H1·오피스에는 주지 않았다 |
| chromium | 시험과 bench에 `DOCENGINE_CHROMIUM`으로 playwright의 `chromium_headless_shell-1248`을 주었다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp` |
| 차례 | 대기열 스크립트(`together16/queue-t.sh` → `queue-e.sh` → `queue-s.sh`) 하나로 시험, bench, stress를 차례로 돌렸다. 단계마다 가용 메모리 6GB 이상을 기다리고, 시작·끝 시각과 부하, HEAD, 변경 파일 수, 환경 변수를 `data/bench/<단계>.start`·`.end`에 남겼다. stress 단계는 1분 부하가 3.0 아래로 내려온 뒤 시작하게 했고, 기다린 시간과 5초마다의 부하·다른 pytest 프로세스 수를 `data/bench/stress-loadavg.txt`에 남겼다 |
| 같은 기계의 다른 작업 | 12-12 20:08부터 운영자의 다른 프로젝트 작업(파이썬 8프로세스, 그 프로젝트의 pytest 포함)이 간헐적으로 돌아 1분 부하가 18까지 올랐고, 12-13 02:40 무렵부터 04:40 무렵까지는 다른 에이전트의 작업이 여러 프로세스로 돌아 20까지 올랐다. 겹친 정도는 표마다 적는다 |
| 서버 포트 | 18166 |

## 시험(c1)

시험 환경 변수는 together14·release15와 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`. 76b8d0d 값은 release15가 9ceee08에서 낸 값이다. 9ceee08과 76b8d0d는 `src`·`tools`·`corpus`·`tests`·`docs/spec`이 같다(`git diff --stat 9ceee08 76b8d0d -- src tools corpus tests docs/spec` 빈 출력).

| 검사 | 76b8d0d(release15) | 220bec7(이 노드) | 명령 |
|---|---|---|---|
| (가) 전체 pytest(모든 시험 변수) | 3,389 통과(36분 23초) | 3,567 통과, **실패 1**(T-1), 건너뜀 0(38분 58초, 19:38 시작, 1분 부하 0.87 → 끝 9.41) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음, LibreOffice·계약 JSON·KaTeX 변수 없음) | 2,669 통과, 건너뜀 720 | 2,846 통과, 실패 0, 건너뜀 722(18분 54초) | `REA_HWP_CORPUS=<없는 폴더> TMPDIR=<위와 같음> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (다) 뷰어 인수 시험 | 20 통과 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance`(타입 검사·빌드·node 시험) |
| (다) `npm test` | - | `viewer/package.json`에 `test` 스크립트가 없어 「Missing script: "test"」로 끝난다. 뷰어 시험은 위 `test:acceptance` 하나다 | `npm --prefix viewer test` |
| ruff | 통과, 385개 파일 그대로 | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 418개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| mypy | 156개 파일 문제 없음 | 162개 파일 문제 없음 | `uv run mypy src` |

- (가)와 (나)의 시험 수는 둘 다 3,568건(3,567 + 1, 2,846 + 722)이고, 수집 목록의 3,389 + 179와 같다.
- (나)의 건너뜀은 release15보다 2건 많다. 사유는 말뭉치 707(release15 705), LibreOffice 명령 11, 계약 JSON 2, KaTeX 1, LibreOffice 이미지 1이다. 늘어난 말뭉치 2건은 jobs16이 더한 `test_req_srv_034_submit_poll_result_matches_convert_and_uses_unpredictable_id`와 `test_req_srv_034_jobs_leave_no_file_in_tmpdir_or_cwd`가 기존 `corpus` 표시를 쓰기 때문이다(그 파일만 말뭉치 없이 돌리면 「2 skipped」). 새 건너뛰기 장치는 없다.
- (가)의 실패 1건(T-1)은 jobs16이 더한 시험이 시간 순서를 가정한 탓이다. 고친 커밋에서 다시 돌린 (가)는 「고친 커밋 재확인」에 적는다.
- 두 pytest 실행의 경고 1건은 release15와 같은 starlette 시험 클라이언트의 `httpx` 사용 예고다.
- 출력: `data/bench/pytest-a.out`, `pytest-b.out`, `viewer-npm-test.out`, `viewer-acceptance.out`, `lint.out`.

## 안정성 재측정(c2)

### 측정 방법

baseline16(76b8d0d 기준선)과 같은 도구·옵션·표본으로 끝 커밋 사본을 한 번 쟀다. 표본은 공개 말뭉치에서 시드 16으로 고른 37건(hwp 10·hwpx 5·docx 5·xlsx 3·pptx 3·pdf 8·이미지 3, 형식마다 크기 상위 5% 포함)이고, 요청마다 출력 종류 `package`와 `markdown`을 번갈아 `/v1/convert`에 보낸다. 기본 설정(`default`)은 `docengine serve`의 기본값(`max_active=2`, `max_waiting=8`, `timeout_seconds=300`)이고, 확장 설정(`expanded`)과 2시간 연속 처리(soak)는 `max_active=4`, `max_waiting=32`다. 이번 묶음은 서버 기본값을 바꾸지 않았다.

```bash
TMPDIR=data/tmp REA_HWP_CORPUS=<말뭉치> PYTHONPATH=data/bench/together16/src-220bec7/src \
  .venv/bin/python data/bench/together16/src-220bec7/tools/stress/run.py all \
  --out data/bench/stress-all-220bec7 --port 18166 --seed 16 --settle-seconds 30 \
  --data-root data --ocr-model-dir data/models/ocr \
  --minutes 10 --soak-minutes 120 --concurrency 1,4,8,16 --profiles default,expanded \
  --soak-concurrency 4 --soak-max-active 4 --soak-max-waiting 32 --bucket-minutes 10
```

12-12 22:45~12-13 02:12에 돌았다(3시간 27분). 76b8d0d 값은 baseline16의 원자료(`full-76b8d0d`)다. 두 실행의 요청 통계는 같은 함수(끝 커밋 `tools/stress/stats.py`의 `summarize_requests`)로 `requests.jsonl`에서 다시 계산했다(`together16/scripts/stress_tables.py`, 76b8d0d 값은 baseline16 기록의 표와 같게 나온다). 76b8d0d 실행은 부하 평균을 기록하지 않았으므로 「실행 중 1분 부하」는 220bec7에만 있다.

같은 커밋도 5분 측정끼리 처리량이 ±20% 흔들린다는 것이 pool16 검증에서 확인됐다. 그래서 한 번씩 잰 아래 표는 기준선과 나란히 놓은 기록이고, 성능 비교의 판단은 「A/B 비교」의 세 번 측정 중앙값으로 한다.

### 동시 부하(load, 단계마다 10분)

열의 뜻: 「처리량」은 성공 문서/분, 「고유 처리량」은 같은 파일 이름의 진행 중 변환을 나눠 받은 요청(InFlight 공유)을 뺀 문서/분이다. p50·p95·p99는 성공한 마지막 시도의 지연(초)이고, 「재시도 포함 p99」는 503 `BUSY`의 `Retry-After` 5초 대기를 포함한 첫 시도~성공 지연이다. RSS는 MiB, 「서버 RSS」는 서버 본체 프로세스, 「전체 RSS」는 서버와 자손 합이다. 「30초 뒤」는 요청이 끝나고 서버가 살아 있는 채로 30초 지난 시점이다.

| 단계 | 판 | 성공 | 503 아닌 실패 | 503 | 처리량 | 고유 처리량 | p50 | p95 | p99 | 재시도 포함 p99 | 서버 RSS 최대 / 30초 뒤 | 전체 RSS 최대 | 최대 자손 | 30초 뒤 자손 / 좀비 / soffice / LO 컨테이너 | 실행 중 1분 부하 평균 / 최대 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|
| default_c1 | 76b8d0d | 218 | 0 | 0 | 21.79 | 21.79 | 1.185 | 12.842 | 17.108 | 17.108 | 272.7 / 237.8 | 1,062.7 | 2 | 0 / 0 / 0 / 0 | - |
| default_c1 | 220bec7 | 207 | 0 | 0 | 20.67 | 20.67 | 0.953 | 15.589 | 20.345 | 20.350 | 107.4 / 60.4 | 1,010.0 | 4 | 2 / 0 / 0 / 0 | 4.22 / 8.41 |
| default_c4 | 76b8d0d | 437 | 0 | 0 | 42.94 | 42.84 | 3.263 | 16.562 | 23.189 | 23.189 | 511.1 / 448.7 | 1,836.6 | 4 | 0 / 0 / 0 / 0 | - |
| default_c4 | 220bec7 | 473 | 0 | 0 | 46.59 | 43.34 | 2.304 | 16.847 | 22.755 | 22.764 | 336.4 / 85.4 | 1,324.0 | 4 | 2 / 0 / 0 / 0 | 3.80 / 8.86 |
| default_c8 | 76b8d0d | 686 | 0 | 0 | 68.15 | 43.51 | 4.143 | 20.983 | 35.152 | 35.152 | 932.5 / 889.7 | 2,101.8 | 5 | 0 / 0 / 0 / 0 | - |
| default_c8 | 220bec7 | 813 | 0 | 0 | 78.73 | 42.12 | 2.836 | 20.277 | 30.362 | 30.367 | 364.1 / 127.6 | 1,402.2 | 4 | 2 / 0 / 0 / 0 | 3.20 / 4.19 |
| default_c16 | 76b8d0d | 554 | 0 | 714 | 54.74 | 44.46 | 7.019 | 29.760 | 53.269 | 145.357 | 977.3 / 847.1 | 2,281.4 | 5 | 0 / 0 / 0 / 0 | - |
| default_c16 | 220bec7 | 579 | 0 | 694 | 56.63 | 44.21 | 6.736 | 34.808 | 55.236 | 144.056 | 349.5 / 110.7 | 1,368.7 | 4 | 2 / 0 / 0 / 0 | 3.21 / 4.78 |
| expanded_c1 | 76b8d0d | 230 | 0 | 0 | 22.49 | 22.49 | 1.177 | 12.476 | 16.742 | 16.742 | 320.6 / 228.6 | 1,045.2 | 2 | 0 / 0 / 0 / 0 | - |
| expanded_c1 | 220bec7 | 233 | 0 | 0 | 23.21 | 23.21 | 0.937 | 14.137 | 16.829 | 16.833 | 92.0 / 60.4 | 1,535.9 | 6 | 4 / 0 / 0 / 0 | 2.37 / 3.17 |
| expanded_c4 | 76b8d0d | 775 | 0 | 0 | 75.69 | 73.54 | 1.371 | 14.604 | 19.758 | 19.758 | 652.5 / 580.0 | 2,908.8 | 7 | 0 / 0 / 0 / 0 | - |
| expanded_c4 | 220bec7 | 799 | 0 | 0 | 78.55 | 68.92 | 1.039 | 16.179 | 20.903 | 20.906 | 345.3 / 109.7 | 1,848.3 | 7 | 4 / 0 / 0 / 0 | 5.71 / 7.70 |
| expanded_c8 | 76b8d0d | 1,392 | 0 | 0 | 136.60 | 87.14 | 1.514 | 15.316 | 20.974 | 20.974 | 1,074.6 / 980.7 | 3,308.1 | 8 | 0 / 0 / 0 / 0 | - |
| expanded_c8 | 220bec7 | 1,313 | 0 | 0 | 129.88 | 89.32 | 1.540 | 16.686 | 20.466 | 20.473 | 425.9 / 151.9 | 1,971.6 | 7 | 4 / 0 / 0 / 0 | 5.32 / 6.24 |
| expanded_c16 | 76b8d0d | 2,190 | 0 | 0 | 212.47 | 82.08 | 2.227 | 17.450 | 23.413 | 23.413 | 1,706.6 / 1,362.1 | 4,735.4 | 14 | 0 / 0 / 0 / 0 | - |
| expanded_c16 | 220bec7 | 2,258 | 0 | 0 | 219.39 | 77.15 | 1.884 | 18.571 | 22.720 | 22.725 | 508.6 / 166.6 | 2,088.5 | 7 | 4 / 0 / 0 / 0 | 5.88 / 6.75 |

근거: `data/bench/stress-all-220bec7/load/<단계>/summary.json`·`requests.jsonl`, 표 `together16/stress-load-table.md`, 부하 `together16/stress-load-steps.tsv`.

- 서버가 죽거나 503이 아닌 오류를 낸 요청은 두 커밋 모두 0건이다. 503은 기본 설정 동시 16에서만 나고(76b8d0d 714건, 220bec7 694건), 기본값(`max_active=2`, `max_waiting=8`)을 바꾸지 않았으므로 대기 자리 10개를 넘는 요청이 거절되는 것은 같다(B-10의 기본값은 그대로다).
- 서버 본체 RSS(B-08): 최대가 272.7~1,706.6MiB에서 92.0~508.6MiB로, 30초 뒤가 228.6~1,362.1MiB에서 60.4~166.6MiB로 내려갔다. 변환 결과를 서버 프로세스가 들고 있지 않고 작업자 풀에서 만들기 때문이다(pool16).
- 프로세스 수(B-07): 76b8d0d `expanded_c16`의 자손 최대 14개(동시 처리 상한 4를 넘음)와 전체 RSS 최대 4,735.4MiB가 220bec7에서는 7개와 2,088.5MiB다. 자손 7개는 풀 작업자 4개와 그 작업자가 부른 `docker` LibreOffice 클라이언트 3개다(`procs.jsonl`의 `descendant_names`). 30초 뒤 자손 2·4는 기본·확장 설정의 유휴 풀 작업자 수(`max_active`)와 같고, 좀비·`soffice`·LO 컨테이너 증분은 모든 단계에서 0이다.
- 지연: 모든 단계에서 p50이 줄었다(예: `default_c4` 3.263 → 2.304초, `expanded_c4` 1.371 → 1.039초). 문서마다 엔진 프로세스를 새로 띄우던 비용(약 0.24초, B-09)이 사라졌기 때문이다. p95는 8단계 가운데 `default_c8`만 줄고(−3.4%) 나머지는 늘었다(+1.7~+21.4%, 가장 큰 것은 `default_c1`과 `default_c16`). 이 측정 중 1분 부하가 2.4~5.9였고 일부 단계에는 운영자의 다른 프로젝트 pytest가 겹쳤다(`expanded_c4`는 5초 표본 120개 가운데 104개, `expanded_c16`은 122개 가운데 79개). 같은 조건에서 번갈아 잰 결과는 「A/B 비교」에 있다.
- 고유 처리량은 기본 설정에서 42.12~44.21(76b8d0d 42.84~44.46), 확장 설정 동시 4·8·16에서 68.92·89.32·77.15(76b8d0d 73.54·87.14·82.08)다.

### 2시간 연속 처리(soak, 동시 4, `max_active=4`, `max_waiting=32`)

| 값 | 76b8d0d | 220bec7 |
|---|---|---|
| 경과 / 요청 / HTTP 200 / 실패 / 503 | 7,211.0초 / 10,061 / 10,061 / 0 / 0 | 7,208.2초 / 9,959 / 9,959 / 0 / 0 |
| 처리량 / 고유 처리량(문서/분) | 83.71 / 58.34 | 82.90 / 61.11 |
| 지연 p50 / p95 / p99(초) | 1.208 / 13.619 / 18.281 | 0.977 / 15.735 / 19.727 |
| 서버 RSS 시작 / 최대 / 30초 뒤(MiB) | 54.4 / 878.4 / 742.5 | 55.4 / 442.6 / 163.3 |
| 전체 RSS 최대(MiB) / 최대 자손 / 최대 좀비 / LO 증분 최대 | 3,014.4 / 7 / 2 / 3 | 2,167.6 / 7 / 1 / 3 |
| 30초 뒤 자손 / 좀비 / soffice / LO 컨테이너 | 0 / 0 / 0 / 0 | 4(유휴 풀 작업자) / 0 / 0 / 0 |
| 실행 중 1분 부하 평균 / 최대 | 기록 없음 | 4.48 / 11.27(5초 표본 1,428개 가운데 264개에 다른 pytest가 돎) |

10분 구간별 추이(`soak/summary.json`의 `buckets`)에서 220bec7의 서버 RSS 중앙값은 90.2 → 125.7 → 171.7MiB(처음 30분)로 오른 뒤 30~40분 구간부터 120분까지 184.8~207.4MiB에 머물렀다. 76b8d0d는 같은 구간에서 468.3MiB로 시작해 60~70분에 728.8MiB까지 오른 뒤 703~729MiB에 머물렀다. 처리량은 구간마다 82.0~87.0건/분이고, 90~100분 구간만 71.2건/분·p95 19.81초다. 그 구간(01:40~01:50)에 1분 부하가 6~7까지 올랐다. 자손 평균은 4.41~4.79(풀 작업자 4개와 LibreOffice 클라이언트)이고 늘어나는 추세는 없다.

형식별로 보면 작은 문서는 빨라지고 큰 문서는 느려졌다. p50은 hwpx 0.288 → 0.040초, pdf 0.371 → 0.126초, hwp 0.520 → 0.185초로 줄었다. 반면 문서별 지연 중앙값은 큰 hwp 두 건(`exam_kor` 13.15 → 15.14초 +15%, `3-09월_교육_통합_2024-구분선아래20` 12.38 → 14.95초 +21%)과 큰 docx 두 건(+6%, +8%)에서 늘었다. 이 차이가 실행 중 부하 때문인지는 아래 A/B와 단일 문서 측정으로 가린다.

### 깨진·악성 입력(hostile, 54건)

| 값 | 76b8d0d | 220bec7 |
|---|---|---|
| 서버 생존 / 직후 정상 문서(카나리) 성공 / XXE `/etc/passwd` 노출 | 54/54 / 54/54 / 0 | 54/54 / 54/54 / 0 |
| 54건 처리 시간 합 / 가장 긴 처리 | 145.10초 / 102.94초(`zipbomb_many_members_docx`) | 8.35초 / 3.53초(`xlsx_millions_cells`) |
| 30초 뒤 자손 / 좀비 / soffice / LO 증분 | 0 / 0 / 0 / 0 | 2(유휴 풀 작업자) / 0 / 0 / 0 |

상태 코드나 오류 코드가 바뀐 입력은 11건이고, 모두 B-01~B-06이 막으려던 입력이다. 나머지 43건은 같은 상태·오류 코드다.

| 입력 | 76b8d0d | 220bec7 | 220bec7에서 막은 검사 |
|---|---|---|---|
| `trunc10_docx`, `trunc50_docx`(앞 10%·50%만 남긴 docx) | 200 OK(내장 xlsx로 오판) | 422 `CORRUPT`, 0.001초 | 끝 디렉터리가 파일 끝과 맞지 않음(T-2에서 고치는 검사) |
| `zipbomb_docx`·`_xlsx`·`_pptx`·`_odt`(2.5GiB 선언 겹침 폭탄) | 200 OK, 최대 10.41초·자손 RSS 1,226.4MiB | 422 `CORRUPT`, 0.001초 | 같은 이름의 멤버 중복 |
| `zipbomb_hwpx` | 422 `LIMIT_EXCEEDED`, 0.40초 | 422 `CORRUPT`, 0.001초 | 같은 이름의 멤버 중복 |
| `zipbomb_many_members_docx`(멤버 20만 개) | 200 OK, 102.94초 | 422 `LIMIT_EXCEEDED`, 0.62초 | 멤버 수 상한 20,000 |
| `xml_deep_nested_hwpx`(20만 단계 중첩) | 200 OK | 422 `LIMIT_EXCEEDED`, 0.001초 | 압축비 상한 300(773.6배) |
| `pdf_many_pages`(12만 쪽) | 200 스트림 끝의 `LIMIT_EXCEEDED`, 7.89초 | 422 `LIMIT_EXCEEDED`, 0.015초 | 쪽 수 선검사 |
| `pdf_cyclic_refs` | 200 OK | 422 `CORRUPT`, 0.019초 | 쪽 트리 순환 검사 |

220bec7의 「자손 최대 RSS」 열(원자료)은 요청마다 27.9~616.9MiB인데, 유휴 풀 작업자의 RSS가 함께 잡힌 값이라 76b8d0d(요청마다 새로 띄운 엔진 프로세스만 잡힘)와 비교할 수 없다.

### 작업 API 병행(jobs, 10분)

jobs16이 더한 시나리오다. 크기 상위 5% 문서 8건을 `/v1/jobs`(동시 4)로 제출해 결과를 받아 지우고, 작은 hwpx·pdf 11건을 `/v1/convert`(동시 4)로 동시에 보낸다(`max_active=4`, `max_waiting=32`). 76b8d0d에는 `/v1/jobs`가 없으므로 jobs16의 5c03068 측정과 나란히 둔다.

| 값 | jobs16(5c03068) | 220bec7 |
|---|---|---|
| 작은 hwpx `/v1/convert`: 성공 / p50 / p95 / p99 / 최대(초) | 1,406 / 0.213 / 1.468 / 1.888 / 2.862 | 1,341 / 0.217 / 1.545 / 2.120 / 3.202 |
| 작은 pdf `/v1/convert`: 성공 / p50 / p95 / p99 / 최대(초) | 2,454 / 0.543 / 1.888 / 2.424 / 3.519 | 2,345 / 0.546 / 1.926 / 2.496 / 3.380 |
| 큰 문서 `/v1/jobs`: 제출 / 성공 / 실패 / 503 | 183 / 183 / 0 / 0 | 183 / 183 / 0 / 0 |
| 작업 처리량(문서/분) / 제출~완료 p50 / p95 / 최대(초) | 18.13 / 14.93 / 28.00 / 33.39 | 17.62 / 15.56 / 25.34 / 36.12 |
| 서버 RSS 최대 / 30초 뒤(MiB), 전체 RSS 최대 | 166.5 / 86.4, 2,173.6 | 192.5 / 83.6, 2,273.4 |
| 30초 뒤 자손 / 좀비 / soffice / LO 증분 | 4 / 0 / 0 / 0 | 4 / 0 / 0 / 0 |
| 실행 중 1분 부하 평균 / 최대 | 기록 없음 | 6.12 / 7.87 |

기준선 `expanded_c16`(76b8d0d)에서 작은 hwpx·pdf의 최대 지연은 29.14초·32.09초였다. 같은 `max_active=4`에서 큰 문서를 작업 API로 돌리면 작은 문서의 최대 지연이 3.2·3.4초에 머문다(B-11). 근거: `data/bench/stress-jobs-220bec7/summary.json`.

### 서버를 끈 뒤 남은 프로세스

도구는 서버가 살아 있는 30초 뒤 상태만 보므로, 서버를 끈 뒤 남은 프로세스는 따로 셌다. stress 대기열이 띄운 프로세스는 모두 환경에 이 worktree의 `TMPDIR`를 가진다. 그런 프로세스 가운데 대기열 bash의 자손이 아닌 것(서버가 끝난 뒤 init 아래로 옮겨진 고아)을 `together16/scripts/orphans.py`로 찾았다. stress 전체와 jobs가 끝난 뒤(02:25) 0개였다.

### A/B 비교(동시 4·8, 5분 × 세 번)

방법: 동시 4·8 × 기본·확장 설정의 네 조합을 76b8d0d 사본과 220bec7 사본으로 번갈아(76b8d0d, 220bec7 순서로 한 짝) 5분씩 쟀다. 한 바퀴는 네 조합의 짝 네 개이고 세 바퀴를 돌렸다(12-13 02:29~04:56, 24회). 요청마다 다른 파일 이름을 쓰는 `--unique-filenames`로 InFlight 공유를 껐으므로 처리량과 고유 처리량이 같다. 실행마다 5초 간격 1분 부하를 `stress-loadavg.txt`에 남겼고, 실행 앞에서 1분 부하가 3.0 아래로 내려오기를 기다렸다(가장 길게 기다린 것은 04:25~04:33, 운영자의 다른 에이전트 작업으로 1분 부하가 20까지 오른 때).

다시 잰 기준: 첫 바퀴 6회를 본 뒤 나머지를 보기 전에 「같은 바퀴·조합의 짝끼리 실행 중 1분 부하 평균 차이가 1.5 이상이면 그 짝을 표시하고 24회가 끝난 뒤 짝째로 다시 잰다」로 정했다(`together16/ab-remeasure-rule.txt`). 걸린 짝은 셋이다. 1바퀴 기본 동시 8(3.83 / 6.11), 1바퀴 확장 동시 8(5.04 / 10.42), 3바퀴 기본 동시 8(4.17 / 14.48). 04:56~05:27에 다시 잰 세 짝(이름의 바퀴 뒤에 b)은 차이가 0.90·0.14·0.39로 기준 안이라 원래 짝 대신 썼다.

| 조합 | 커밋 | 쓴 실행 | 처리량 중앙값(세 번의 범위, 문서/분) | p50 중앙값(초) | p95 중앙값(세 번의 범위, 초) | 실행 중 1분 부하 평균 |
|---|---|---|---|---:|---|---|
| 기본 동시 4 | 76b8d0d | r1, r2, r3 | 41.05(40.76~42.70) | 3.225 | 16.393(15.891~16.455) | 2.53~2.83 |
| 기본 동시 4 | 220bec7 | r1, r2, r3 | 41.73(40.84~42.45) | 2.695 | 17.283(16.171~18.022) | 2.77~3.23 |
| 기본 동시 8 | 76b8d0d | r1b, r2, r3b | 41.32(41.24~41.70) | 7.000 | 35.075(31.743~38.043) | 3.10~3.68 |
| 기본 동시 8 | 220bec7 | r1b, r2, r3b | 43.29(43.24~45.06) | 4.627 | 36.447(34.532~38.645) | 2.71~3.45 |
| 확장 동시 4 | 76b8d0d | r1, r2, r3 | 75.28(74.39~75.44) | 1.380 | **14.196(14.171~14.348)** | 4.49~4.82 |
| 확장 동시 4 | 220bec7 | r1, r2, r3 | 77.49(75.07~77.70) | 1.083 | **16.032(15.993~16.595)** | 4.78~5.03 |
| 확장 동시 8 | 76b8d0d | r1b, r2, r3 | 76.02(74.40~76.39) | 3.816 | **19.235(18.680~19.398)** | 4.78~5.17 |
| 확장 동시 8 | 220bec7 | r1b, r2, r3 | 73.62(72.47~76.27) | 3.119 | **20.836(20.425~21.602)** | 5.31~6.12 |

근거: `data/bench/ab/<실행>/<조합>/summary.json`·`requests.jsonl`, 실행별 표와 중앙값 `together16/ab-table-final.md`(재측정 전 24회는 `ab-table-24.md`). 처음 24회와 다시 잰 6회를 합친 30회 모두 503 아닌 실패가 0이고, 30초 뒤 좀비·`soffice`·LO 컨테이너가 0이다(자손은 220bec7의 유휴 풀 작업자 2·4).

판단(문턱은 결과를 보기 전에 정하지 않았으므로 세 번의 범위가 겹치는지로 본다):

- 처리량: 네 조합 모두 두 커밋의 범위가 겹친다. 이 측정으로는 처리량 차이를 결론 내지 못한다.
- p50: 네 조합 모두 220bec7이 낮고 범위도 겹치지 않는다(기본 동시 8 6.155~7.213 → 4.156~4.949초, 확장 동시 4 1.379~1.382 → 1.059~1.092초).
- p95: 기본 설정 두 조합은 범위가 겹쳐 결론 내지 못한다. 확장 설정 두 조합은 220bec7이 13%·8% 높고 범위가 겹치지 않는다. 2시간 연속 처리(같은 확장 설정 동시 4)의 p95 13.619 → 15.735초와 같은 방향이다. 아래 「큰 문서 지연」에서 원인을 가렸다.

### 큰 문서 지연(OCR이 도는 큰 hwp)

soak과 A/B에서 늘어난 p95는 큰 문서의 지연이다. 표본 가운데 가장 큰 hwp 두 건(`oss/rhwp/exam_kor.hwp` 10.4MB, `oss/rhwp/3-09월_교육_통합_2024-구분선아래20.hwp` 5.8MB)을 기본 설정 서버(동시 1)에 커밋마다 한 번에 각 출력 종류로 세 번씩, 두 커밋을 번갈아 세 바퀴 보냈다(`together16/single_doc.sh`, 05:33~05:48, 1분 부하 1.8~1.9).

| 문서 · 출력 | 76b8d0d 중앙값(범위, 초) | 220bec7 중앙값(범위, 초) | 차이 |
|---|---|---|---|
| exam_kor · markdown | 12.009(11.989~12.151) | 13.971(13.792~14.411) | +16% |
| exam_kor · package | 12.482(12.424~12.568) | 14.458(13.703~14.493) | +16% |
| 3-09월 교육 · markdown | 11.579(11.547~11.725) | 13.686(13.570~13.753) | +18% |
| 3-09월 교육 · package | 11.980(11.941~12.037) | 14.226(14.160~14.265) | +19% |

원인을 가르려고 조건을 하나씩 바꿔 같은 두 문서를 다시 보냈다(`together16/diag_bighwp.sh`, 결과 `together16/diag-bighwp.jsonl`, 1분 부하 1.0~1.9).

| 조건 | 76b8d0d(exam_kor / 3-09월, markdown 중앙값) | 220bec7 | 읽은 것 |
|---|---|---|---|
| 서버 없이 `docengine md`(OCR 모델 있음, 문서마다 새 엔진 프로세스), 세 번씩 | 12.066 / 11.478초 | 12.093 / 11.460초 | 엔진 코드의 처리 시간은 같다 |
| OCR 모델 없이 띄운 서버, 두 바퀴 × 세 번 | 3.663 / 3.148초 | 3.924 / 3.128초 | OCR을 빼면 큰 차이가 없다(exam_kor만 +7%). 두 문서 시간의 대부분은 hwp 그림 OCR이다 |
| 220bec7 서버에 `MALLOC_MMAP_THRESHOLD_=33554432`, 두 바퀴 × 세 번 | - | 12.394 / 12.269초(package 12.658 / 12.984초) | 작업자의 mmap 문턱 고정을 건너뛰면 76b8d0d와의 차이가 3~6%로 줄어든다 |

pool16은 작업자를 시작할 때 `src/docengine/engines/worker.py`의 `configure_server_allocator`로 glibc 할당자의 아레나 수를 2, mmap 문턱을 128KiB로 고정한다. 작업자가 큰 문서를 처리한 뒤 힙에 남는 메모리를 줄이려는 설정이다(B-08, 작업자 주소 공간 증가로 인한 교체). 환경 변수 `MALLOC_MMAP_THRESHOLD_`가 있으면 이 고정을 건너뛴다. 위 결과로 보면 큰 버퍼를 자주 잡았다 놓는 OCR(ONNX 추론)이 128KiB 문턱 아래에서 매번 mmap·munmap을 하게 되어 느려진 것이 주 원인으로 보인다. 남은 3~6%와 OCR 없는 exam_kor의 7%가 무엇 때문인지(작업자 OCR 세션의 아레나 축소 옵션, 아레나 수 2 등)는 이 진단으로 가리지 못했다. 지휘자는 이것을 pool16의 결함(T-3)으로 받아 노드를 다시 열었고, 작업자 설정을 고친 뒤의 값은 「고친 커밋 재확인」의 「pool16 수정 뒤」에 있다(OCR 세션의 아레나 축소도 작업이 끝난 뒤 한 번으로 바뀌었다).

## 말뭉치 불변(c3)

이번 묶음은 엔진 출력을 바꾸지 않는 것이 원칙이었다. 그래서 정상 문서 출력을 76b8d0d 사본과 220bec7 사본으로 같은 날 같은 환경에서 재고 문서마다 맞댔다. 76b8d0d 값은 release15의 9ceee08 측정과도 맞대어 이 노드의 측정 환경이 앞선 기록과 같은지 확인했다. 비교 스크립트는 together14·release15의 사본(`compare_bench14.py`, `pq_diff.py`)이고, 결과 파일은 처리 시간과 엔진 표시를 빼고 맞댔다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run --no-sync docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서> --out data/bench/h1-<커밋>`(OCR 모델 변수 없음). 220bec7은 20:37~21:07(외부 부하로 1분 부하가 18까지 오름), 76b8d0d는 21:35~21:58에 돌았다.

| 값 | 76b8d0d | 220bec7 |
|---|---|---|
| 문서 통과 | 536/548(실패 12, 검사불가 0) | 536/548(실패 12, 검사불가 0) |
| TH-01 / TH-10 / TH-11 / TH-13 | 0.97810 / 0.99352 / 0.99042 / 97.2495 | 같음 |
| 문서별 채점 값·결과 파일이 다른 문서 | - | 0(`together16/h1-compare-76b8d0d.out`: `score_diff 0`, `result_diff 0`) |

220bec7은 release15 9ceee08 측정과도 `score_diff 0`, `result_diff 0`이다(`together16/h1-compare-release15.out`).

### 파싱 품질 parse-gold 369건(PQ-01~05)

`tools/parse_gold build --root data`(사본에서 실행)는 읽지 못한 문서 없이 정답을 썼고, `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다. 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 release15와 경로별로 모두 같다(`together16/gold-diff.out` 빈 파일).

명령: `REA_HWP_CORPUS=<worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델> uv run --no-sync docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-<커밋>`.

| 형식(문서 수) | 76b8d0d PQ-01 / PQ-03 / PQ-04 / PQ-05 | 220bec7 | 오류 문서 |
|---|---|---|---|
| docx(73) | 0.994819 / 1.0 / 0.999994 / 1.0 | 같음 | 0 / 0 |
| pptx(73) | 0.951515 / 1.0 / 0.941898 / 0.996234 | **0.843911 / 0.6 / 0.733961 / 0.996313** | 1 / **4** |
| xlsx(24) | 정답 제목 없음 / 0.970877 / 1.0 / 1.0 | 같음 | 0 / 0 |
| hwpx(143) | 0.937901 / 0.997674 / 0.999886 / 1.0 | 같음 | 0 / 0 |
| 이미지 영어(30) | 0.736842 / 0.792773 / 0.967227 / 0.971751 | 같음 | 0 / 0 |
| 이미지 한국어(26) | 0.514706 / 0.438503 / 0.971472 / 0.993485 | 같음 | 0 / 0 |

- 문서 단위(`together16/pq-diff-76b8d0d.out`): 채점 값과 예측 파일이 다른 문서는 T-2의 pptx 3건뿐이다. 76b8d0d와 220bec7에 함께 있는 오류 1건은 매크로가 든 `keyframes.pptx`의 거부(`UNSUPPORTED_FORMAT`)다.
- 76b8d0d는 release15 9ceee08 측정과 채점 값이 369건 모두 같고, 예측 파일은 `govuk__UKGT_1.27.docx` 하나만 다르다. release15 실행에서 LibreOffice 조판이 시간 상한에 걸려 붙었던 경고 `RENDER_DEGRADED`가 이번 실행에는 없고 조판 백엔드 표시가 더해진 차이다.

### 오피스 정답 112건(o-office, TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<worktree의 data> uv run --no-sync docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-<커밋>`. o-office 목록은 ZIP 기반 88건(docx 37·pptx 45·xlsx 6)과 OOXML로 바꿔 읽는 doc 12·ppt 12를 합친 112건이다.

| 값 | 76b8d0d | 220bec7 |
|---|---|---|
| 문서 통과 | 91/112 | 91/112 |
| 채점 값이 다른 문서 | - | 3(`together16/office-compare-76b8d0d.out`) |

| 문서 | 다른 값 | 원인 |
|---|---|---|
| `customIndexedColors.xlsx` | 글 순서 재현 16 → 15/39 | 쪽 글에 인쇄 시각이 찍히는 문서다. 두 실행의 시각이 다르다(together14 「날짜 글 문서」에 적힌 문서) |
| `numfmt.pptx` | 글자 원점 13 → 8/90, 쪽 나눔 2 → 4/9, 글 순서 48 → 49/76 | 아홉 쪽마다 날짜·시각 필드 하나뿐인 문서다(같은 절에 적힌 문서) |
| `govuk__UKGT_1.27.docx`(1,867쪽) | 220bec7 실행에서 LibreOffice가 시간 상한(종료 코드 124)에 걸려 쪽 모델 없이 흐름 보기만 냈다 | 그 실행(21:20~21:34)에는 외부 부하로 1분 부하가 8~11이었다. 22:29에 1분 부하 2.4에서 220bec7로 이 문서만 단독 측정(`--corpus o-office-ukgt`, 사본 목록에 한 줄짜리 목록을 만듦)하니 76b8d0d 실행과 채점 값·결과 파일이 같았다 |

날짜·시각 글 문서 두 건은 실행할 때마다 값이 바뀐다. 이 두 건과 UKGT를 빼면 110건이 문서마다 같고, UKGT 단독 측정을 넣으면 111건이 같다. release15 9ceee08 측정과도 같은 세 문서와 `56644.xlsx`(쪽 머리글의 인쇄 날짜 필드, 같은 까닭)만 다르다(`together16/office-compare-release15.out`).

### ODL 200건(PDF)

명령: `ODL_CODE=<사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델> uv run --no-sync python together16/scripts/odl_run.py run --out data/bench/odl-<커밋>`(together14·release15의 `odl_run.py` 사본, 평가기 가상환경 경로만 바꿈).

| 척도(`odl.json`) | 76b8d0d | 220bec7 |
|---|---|---|
| 종합 / NID / TEDS / TEDS-S / MHS | 0.914053 / 0.947568 / 0.861877 / 0.868746 / 0.829728 | 같음 |
| 제목 F1(정답 / 찾음 / 맞음) | 0.753117(193 / 208 / 151) | 같음 |
| 문서 / 읽지 못함 | 200 / 0 | 200 / 0 |

예측 markdown 200개가 두 커밋 사이에 바이트까지 같다(`diff -rq odl-76b8d0d odl-220bec7`에서 다른 파일은 처리 시간이 든 `odl.json` 하나이고, 그 파일도 `convert_seconds`만 다르다). release15 측정과도 같다.

### 호환 계층(check_compat)

두 커밋 사본에서 같은 명령을 돌렸다(`data/bench/check-compat-<커밋>.out`).

| 검사 | 76b8d0d | 220bec7 |
|---|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 | 같음 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 | 같음 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`의 추출 JSON) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1, 계약 시험의 허용 목록 안) | 같음 |

두 출력 파일이 한 줄도 다르지 않고(`diff` 빈 출력), 추출 JSON도 같다. release15 출력과도 같다.

## 고친 커밋 재확인

지휘자가 세 노드를 다시 열어 고쳤다. jobs16(T-1)과 harden16(T-2)의 수정이 먼저 develop에 들어왔고(facb998, 56e5fc4), 이 브랜치를 56e5fc4로 fast-forward(병합 커밋 없이 끝 커밋만 옮김)한 뒤 다시 쟀다. pool16(T-3)은 아래 「pool16 수정 뒤」에 적는다.

### jobs16·harden16 수정 뒤(56e5fc4)

- jobs16 d1(5ace434, 155a0bc): 시험 `test_req_srv_034_interactive_convert_preempts_waiting_job_on_same_worker_pool`이 시간과 입력 크기 대신 작업자 배정 순서로 판정하게 바뀌었다. 시험 수는 그대로다.
- harden16 d1(792977f 등): `check_zip_bounds`가 끝 디렉터리를 `zipfile`처럼 파일 끝에서 거꾸로 찾고 그 뒤에 덧붙은 바이트를 허용하되, 첫 로컬 헤더 0바이트와 중앙 디렉터리 끝·끝 디렉터리 위치 정합은 그대로 검사한다. 덧붙은 바이트를 거부한다고 단언하던 시험 하나(`test_b03_detect_rejects_zip_with_trailing_or_leading_garbage`)가 빠지고 경계 조건 시험 14개가 더해졌다.

| 검사 | 220bec7 | 56e5fc4 | 근거 |
|---|---|---|---|
| (가) 전체 pytest(모든 시험 변수) | 3,567 통과, 실패 1(T-1) | **3,581 통과, 실패 0**, 건너뜀 0(35분 59초, 15:03 시작, 1분 부하 0.92). 작업 폴더에는 이 기록과 README의 커밋하지 않은 변경만 있었다 | `data/bench/pytest-a-56e5fc4.out` |
| 시험 수집 목록 | 3,568 | 3,581(+14, −1, 모두 `test_hostile_hardening.py`) | `together16/collect/56e5fc4.txt` |
| ruff·format·mypy | 통과 | 통과(418개 파일 그대로, 162개 파일 문제 없음) | `lint-56e5fc4.out` |
| parse-gold 369건 | pptx 3건 오류(T-2) | 76b8d0d와 형식별 값·문서별 채점 값·예측 파일이 모두 같다 | `together16/pq-diff-56e5fc4.out` |
| H1 548건 | 76b8d0d와 같음 | 76b8d0d와 같음(`score_diff 0`, `result_diff 0`) | `together16/h1-compare-56e5fc4.out` |
| 오피스 112건 | 날짜·시각 글 2건 + UKGT(부하) 다름 | 76b8d0d와 채점 값이 다른 문서는 `numfmt.pptx` 하나, 결과 파일이 다른 문서는 날짜·시각 글을 담는 세 건(`56644.xlsx`, `customIndexedColors.xlsx`, `numfmt.pptx`)이다. UKGT를 포함한 나머지 109건은 결과 파일까지 같다 | `together16/office-compare-56e5fc4.out` |
| hostile 54건 | 생존 54, 카나리 54, 422로 바뀐 것 11 | 같음. 잘린 docx 2건은 「ZIP 중앙 디렉터리 끝이 끝 디렉터리 위치와 맞지 않는다」로 422 `CORRUPT`(전에는 끝 디렉터리 위치 검사), 가장 긴 처리 3.43초, 30초 뒤 좀비·soffice·LO 0 | `hostile-56e5fc4/summary.json` |
| 공개 ZIP 852개의 `check_zip_bounds` | 거부 4 | 거부 1(POI 퍼징 시험 xlsx). harden16 브랜치 끝 8075bb2 사본으로 쟀고, 56e5fc4와 `src`가 같다 | `together16/zip-bounds-scan-h16-8075bb2.tsv` |

### pool16 수정 뒤

pool16 d1(5cfdac3, de14e70)은 작업자용 할당자 설정 `configure_worker_allocator`를 서버 본체용과 나눴다. 작업자는 아레나 수 2만 고정하고 mmap 문턱은 glibc의 동적 문턱에 맡기며(환경 변수가 있으면 그 값을 따름), 작업자의 OCR 세션은 추론마다가 아니라 작업이 끝난 뒤 한 번 아레나를 줄인다. 서버 본체의 설정(128KiB·아레나 2)은 그대로다.

develop에 합쳐지기를 기다리는 동안, 56e5fc4와 pool16 끝 254a3c2를 `git merge-tree --write-tree`로 합친 트리 47f13c1(충돌 없음)을 사본으로 풀어 A/B 확장 동시 4·8과 단일 문서를 쟀다(12-13 19:21~20:43). 방법은 「A/B 비교」·「큰 문서 지연」과 같다.

| 조합 | 76b8d0d 처리량 중앙값(범위) | 47f13c1 처리량 중앙값(범위) | 76b8d0d p95 중앙값(범위, 초) | 47f13c1 p95 중앙값(범위, 초) |
|---|---|---|---|---|
| 확장 동시 4 | 73.90(73.79~75.76) | 83.06(83.01~83.26) | 14.100(14.080~14.120) | 13.838(13.730~13.932) |
| 확장 동시 8 | 75.48(74.39~77.40) | 83.89(83.47~84.74) | 18.383(18.186~18.623) | 18.369(18.048~18.688) |

- 12회 모두 503 아닌 실패가 0이고, 짝끼리 실행 중 1분 부하 평균 차이는 최대 0.54(4.38~5.02)라 다시 잰 짝은 없다(`together16/abp-table.md`).
- 처리량은 두 조합 모두 범위가 겹치지 않게 늘었다(+12%, +11%). p95는 동시 4에서 범위가 겹치지 않게 줄었고(−1.9%), 동시 8에서는 범위가 겹쳐 같다고 본다. 220bec7에서 늘었던 확장 설정 p95(T-3)는 사라졌다.

| 문서 · 출력(동시 1, 세 바퀴 × 3회) | 76b8d0d 중앙값(범위, 초) | 47f13c1 중앙값(범위, 초) | 차이 |
|---|---|---|---|
| exam_kor · markdown | 11.978(11.926~12.116) | 11.510(11.417~11.845) | −4% |
| exam_kor · package | 12.429(12.397~12.471) | 11.906(11.842~11.971) | −4% |
| 3-09월 교육 · markdown | 11.559(11.517~11.670) | 11.233(11.192~11.302) | −3% |
| 3-09월 교육 · package | 11.978(11.915~11.999) | 11.584(11.553~11.625) | −3% |

근거: `together16/single-doc-pm47f13c1.jsonl`, 요약 `single-doc-pm47f13c1-summary.txt`. 측정이 끝난 뒤 이 worktree의 `TMPDIR`를 가진 프로세스, LO 컨테이너, `soffice`는 모두 0개였다.

같은 트리 사본에서 서버 시험 묶음(`tests/unit/server`, `tests/acceptance/test_req_srv_03*.py`)과 공통 확인 넷(`test_req_srv_020`·`023`·`025`, `test_req_eng_004`)을 돌리니 186 통과, 실패 1이었다(`data/bench/srvtests-pm47f13c1.out`, 12분 12초). 실패 1건은 `test_req_srv_036_openapi_and_api_docs_match_jobs_metrics_and_log_contract`가 `docs/api/README.md`를 찾지 못한 것으로, 이 노드가 사본에 `docs/api`를 풀지 않아 생겼다. 사본에 넣고 그 파일을 다시 돌리니 5건 모두 통과했다(`srvtests-pm47f13c1-036.out`).

그 뒤 지휘자가 pool16 d1을 develop에 합친 병합 커밋 a04245f의 트리가 47f13c1과 같다(`git rev-parse a04245f^{tree}`). 그래서 위 A/B·단일 문서·서버 시험 값이 a04245f의 값이다. 이 브랜치에 develop을 합친 09e7f2e(a04245f와는 이 기록과 README만 다름) 작업 폴더에서 같은 서버 시험 묶음과 공통 확인을 다시 돌리니 187 통과, 실패 0, 건너뜀 0이었고(12분 15초, `data/bench/srvtests-09e7f2e.out`), ruff·format·mypy도 통과했다(`lint-09e7f2e.out`). pool16 d1은 서버 작업자 코드(`src/docengine/server/pool.py`)와 시험·문서만 바꿨으므로, 서버를 거치지 않는 bench(H1·parse-gold·오피스·ODL)와 56e5fc4의 전체 pytest 결과는 그대로 쓴다.

## 공개 저장소 점검

`git diff 76b8d0d`의 추가 줄 전체(다섯 노드의 변경, 이 기록과 README 포함)와 `git log 76b8d0d..HEAD`의 커밋 메시지 전체를 검사했다. 커밋 메시지도 develop을 올리면 그대로 공개되므로 판정 대상에 넣었다. 회사 자료는 회사 대조 자료 폴더 열두 곳(2026-11-12부터 2026-12-11까지, 하위 폴더 포함)의 파일 34개다. 검사 스크립트는 release15의 사본이고 저장소에 넣지 않는다(`together16/scripts/`).

- `public_check.py`: 공백을 하나로 줄인 글에서 회사 자료와 32자 창이 같은 곳, 사내 경로, 이 기계 절대 경로(`/home/`), 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 자료의 16진 커밋 값.
- `public_check12.py`: 회사 자료와 13자 창(한글 6자 이상)이 같은 한국어 구절, 회사 실패 단언의 문자열 값, 회사 시험 이름.
- `internal_names.py`: 회사 자료의 밑줄·점 식별자(8자 이상)와 밑줄로 시작하는 비공개 이름 가운데 추가 줄에 있고 76b8d0d 트리에 없던 것.
- `form_quotes.py`: 바뀐 md 문서의 「…」 인용 가운데 6차 대조 양식 글과 같은 것.

결과는 이 기록과 README를 다 쓰고 pool16 d1을 합친 develop을 이 브랜치에 합친 뒤(23f921f) 다시 센 값이다(`together16/pubcheck/public-check-final2.json`, `public12-final2.json`). 추가 줄 18,003줄, 커밋 메시지 611줄(73커밋)이다. pool16 d1 네 커밋(220bec7..254a3c2)은 합쳐지기 전에도 따로 셌다(`public-check-pool16d1.json`).

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 32곳(이 표가 겹친 조각을 인용한 줄 하나 포함)이고 회사 문장은 0곳이다. 모두 우리 저장소의 경로(`src/docengine/server/__init__.py`, 시험 파일 이름 앞머리, `tools/build_offline_bundle.py`), 환경 명령(`uv sync --all-extras --python 3.12`), `check_compat.py` 명령, 흔한 파이썬 타입 표기 조각이다. 회사 보고서가 우리 저장소의 경로·명령을 인용해 겹친다. pool16 d1 범위는 같은 종류 2곳 |
| 12자 넘게 겹치는 한국어 구절 | 11곳(이 표가 겹친 구절을 인용한 줄 하나 포함)이고 회사 문장은 0곳이다. 결과를 적는 일반 구절(「확인하지 못했다」, 「다시 돌리지 않았다」, 「종료 코드 0으로 끝났다」, 「결함 0, 검사불가 0」, 「비교하지 못한 항목 0」, 「확인하지 못한 것과」)과 「가운데 하나라도 해당하면」, README의 「비밀번호와 파일 이름을」이다 |
| 회사 실패 단언의 문자열 값 | 걸린 값은 필드 이름(`text`·`after`·`reason`·`before`·`counts`·`rows`·`tables`·`chunks`·`title`·`cells`·`cols`·`broken`), `html`, `README` 등의 `READ` 글자, 숫자 조각뿐이다 |
| 회사 시험 이름 | 0곳 |
| 76b8d0d에 없다가 들어온 회사 자료 식별자 / 밑줄로 시작하는 비공개 이름 | 2 / 0. 식별자 둘은 hwp 5.0 공개 형식의 문단 모양 레코드 이름 `para_shape`(pool16의 `readiness.py`가 준비 상태 점검용 hwp를 만들며 쓴 변수, 공개 hwp 형식 문서의 용어)와 우리 시험 파일 이름 `test_perf.py`(pool16 기록)다. 회사 자료가 같은 공개 이름을 쓴다 |
| 6차 양식 글과 같은 「…」 인용 | 0곳(바뀐 md 문서 전체) |
| 사내 경로(`backend/`로 시작) / docparse 소스 경로·줄 번호 / 회사 자료의 16진 커밋 값 | 이 표의 검사 이름 줄 말고 0 / 0 / 0 |
| 이 기계 절대 경로(`/home/`) | 경로 0줄. 걸린 6줄은 모두 검사 항목 이름으로 적은 「`/home/`」 글자다(이 기록 2줄, 노드 커밋 메시지의 검증 줄 4줄) |
| 깊은 상대 경로 | 0 |
| 받은 공개 자료·악성 입력 파일 | 저장소에 들어가지 않았다. 범위 안에서 바이너리로 더한 파일은 0개다(`git diff --numstat 76b8d0d`, pool16 d1 범위도 0). 악성 입력은 `tools/stress/hostile.py`와 시험 코드가 실행 때 만든다 |
| 커밋 명의와 도구 크레딧 | 73커밋 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- 작업자 풀의 할당자 설정(mmap 문턱 128KiB 고정)은 서버(`docengine serve`)의 작업자에만 걸린다. 파이썬 API와 명령줄 변환은 문서마다 새 엔진 프로세스를 띄우는 76b8d0d의 경로 그대로이고, 위 진단에서 처리 시간도 같았다.
- harden16의 ZIP 사전 검사는 서버만이 아니라 파이썬 API·명령줄·bench가 모두 거치는 엔진 경로(`detect.py`와 ZIP 기반 엔진)에 들어 있다. 그래서 T-2의 pptx 3건은 서버 밖에서도 거부된다(parse-gold bench가 드러낸 경로가 그것이다).
- jobs16의 시험 T-1은 시험만의 문제이고 서버 동작과는 관계없다. 실패한 실행의 로그에 남은 두 작업과 긴 대화형 요청도 모두 200으로 끝났다.

## 남은 것

- 기본 설정(`max_active=2`, `max_waiting=8`)은 그대로라, 동시 16에서는 503 `BUSY`가 76b8d0d와 비슷하게 난다(694건, 첫 시도~성공 p99 144초). 기본값을 올릴지는 컨테이너 메모리 예산과 함께 정할 일이고 이번 묶음의 범위가 아니었다. 운영 안내 `docs/ops/README.md`는 환경 변수 `DOCENGINE_SERVER_MAX_ACTIVE`(기본 2)와 8 vCPU·16GiB에서 `max_active=4`로 띄우는 예를 적는다.
- 220bec7에서 처리량 차이는 A/B 세 번의 범위가 겹쳐 결론 내지 못했다(pool16 수정 뒤 트리에서는 확장 설정 처리량이 범위가 겹치지 않게 늘었다).
- 220bec7의 큰 문서 지연 가운데 mmap 문턱으로 설명되지 않은 3~6%의 원인은 따로 가리지 않았다. pool16 수정 뒤 트리에서는 76b8d0d보다 3~4% 빠르다.

## 확인하지 못한 것

- 최종 develop(a04245f)에서는 전체 pytest를 다시 돌리지 않았다. 그 앞 56e5fc4의 전체 pytest(3,581 통과)와, a04245f에서 바뀐 서버 작업자 코드를 덮는 서버 시험 묶음(187 통과)에 기댄다. 이 범위는 지휘자가 정했다.
- 76b8d0d 기준선 실행(baseline16)은 부하 평균을 기록하지 않았으므로, 한 번씩 잰 load·soak 표의 두 커밋이 같은 부하 조건이었는지는 확인하지 못했다. 같은 조건의 비교는 A/B와 단일 문서 측정뿐이다.
- 이 노드의 stress 측정 가운데 일부는 운영자의 다른 프로젝트 작업과 겹쳤다(load 단계 일부, soak 90~100분 구간, jobs). 겹친 정도는 표마다 적었지만 그 몫을 빼지는 못했다.
- 컨테이너 이미지(deploy16)로 띄운 서버는 이 노드에서 다시 재지 않았다. deploy16 기록의 측정(bc83c1c·8443a7c)에 기댄다.
- macOS·Windows 실행, 여러 서버 인스턴스를 부하 분산기 뒤에 둔 구성은 확인하지 못했다(각 노드 기록의 「확인하지 못한 것」과 같다).
- 회사 사내 모듈 시험은 이 저장소에서 돌릴 수 없다.
