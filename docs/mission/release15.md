# mission-9 release15 노드: 열다섯 번째 묶음을 합친 커밋의 시험·재측정과 0.0.2 휠

`mission/release15`는 feat/001의 69c14d6(together14 기록과 daemon14 병합 확인을 마친 커밋, 공개 develop 3303b31과 같은 코드)에서 갈라진 브랜치다. 여기에 열다섯 번째 묶음의 노드 네 브랜치를 `git merge --no-ff`로 합치고, 합친 코드로 시험과 재측정을 한 뒤 docengine 0.0.2 휠과 오프라인 묶음을 냈다. 이번 묶음은 회사(agent-w, docparse 0.4.0 자리에 docengine을 넣으려는 사내 모듈)가 요청한 그림 속 글(OCR) 기능 D1~D4다.

- fetch15(`docs/mission/fetch15.md`, D4): 설치한 휠만으로 OCR 모델 두 파일을 받는 `docengine fetch-ocr-models`, 오프라인 묶음의 `--ocr-models`.
- figures15(`docs/mission/figures15.md`, D1): 정본 스키마 1.1의 그림 목록 `Canonical.figures`와 그림마다 OCR 결과·건너뛴 사유.
- piclayout15(`docs/mission/piclayout15.md`, D2): `EngineOptions.picture_layout`(그림 OCR 줄을 제목·문단·표로 나눔)과 `ocr_furniture_pictures`(머리말·꼬리말 그림 OCR 건너뛰기).
- hwpviews15(`docs/mission/hwpviews15.md`, D3): `docparse.assemble.hwp_views`(정본 하나로 OKF 문서·rea 서식·표 격자를 원본 기록 한 번 읽기로 조립), rea 글 층의 그림 OCR 글, hwp_views에서만 켜는 표 칸 안 그림 OCR 규칙.

figures15·piclayout15·hwpviews15는 한 줄로 이어진 브랜치다(piclayout15는 figures15 끝 296d07c에서, hwpviews15는 piclayout15 끝 812653a에서 갈라졌다). fetch15만 69c14d6에서 따로 갈라졌다. 공개 API와 기본 동작 불변 범위, 휠 SHA-256은 릴리스 노트 `docs/release/0.0.2.md`에 있다. 측정 자료는 저장소에 넣지 않는 `data/bench/`와 `data/bench/release15/`에 있다.

## 병합

| 순서 | 브랜치 | 갈라진 커밋 | 병합 커밋 | 충돌 |
|---|---|---|---|---|
| 1 | `mission/fetch15`(86d035e) | 69c14d6 | fe1f020 | 없음 |
| 2 | `mission/figures15`(296d07c) | 69c14d6 | 463abec | README 한 곳(아래) |
| 3 | `mission/piclayout15`(812653a) | 296d07c | 33dd4fb | 없음 |
| 4 | `mission/hwpviews15`(0182fd2) | 812653a | 9ceee08 | 없음 |

### 겹친 곳과 풀이

README 「인터넷 없이 설치」 아래 구성 요소 표의 두 줄이 겹쳤다. fetch15는 「OCR 모델 폴더」 줄 끝에 모델을 들여가는 방법(`docengine fetch-ocr-models`나 묶음의 `--ocr-models`) 한 문장을 더했고, figures15는 「OCR 모델 폴더 또는 `image` extras」 줄에 그림 목록의 사유 `no_model`과 화소 크기 `null` 문장을 더했다. 두 줄을 각각 바꾼 쪽의 문장으로 두어 양쪽을 모두 살렸다. 두 갈래(fetch15와 나머지 체인)가 함께 바꾼 파일은 README와 `docs/api/README.md`다. `docs/api/README.md`는 fetch15(명령 설명)와 piclayout15(선택지 표)가 서로 다른 줄을 바꿔 git이 자동으로 합쳤고, hwpviews15가 바꾼 README 호환 계층 문장도 겹친 줄과 달라 자동으로 합쳐졌다. CHANGELOG 1.1 절은 체인 안에서 차례로 더한 것이고 `docs/pilot.md`는 fetch15만 바꿨다.

네 브랜치가 앞 커밋 대비 더한 줄(fetch15·figures15는 69c14d6 대비, piclayout15는 296d07c 대비, hwpviews15는 812653a 대비) 4,201줄이 합친 커밋의 같은 파일에 남았는지 줄 단위로 셌다. 빠진 줄은 4줄이고, 모두 figures15가 더한 줄을 체인 뒤의 piclayout15가 일부러 고친 줄이다(`canonical.md`의 `figure_text` 설명과 `furniture_skipped` 사유 설명, `picture_ocr.py`의 두 줄). 합친 커밋과 hwpviews15 끝의 `src`·`tests` 차이는 fetch15가 바꾼 파일 여섯뿐이다.

### 병합 뒤 커밋

| 커밋 | 종류 | 내용 |
|---|---|---|
| eef5a24 | 동작 변경 | `pyproject.toml`과 `uv.lock`의 docengine 버전 0.0.2 |
| 3116073 | 문서 | `docs/pilot.md`의 0.0.1 여섯 곳, `docs/compat/README.md`의 wheel 이름과 rea-hwp 고정 커밋(옛 cb266bb가 남아 있어 `pyproject.toml`의 b81523f로 맞춤) |
| ab89e94 | 문서 | README 「지금 수준」과 「인터넷 없이 설치」. 휠은 이 커밋으로 만들었다 |
| (이 기록을 더한 커밋) | 문서 | 이 기록과 릴리스 노트 |

docengine 버전 값은 `importlib.metadata.version("docengine")`으로 읽고, 쓰는 곳은 서버 `/v1/health`의 `engine_version`과 `docparse.engine_version()`뿐이다(`src`에서 검색). 정본·호환 출력·bench 결과에는 들어가지 않으므로 아래 재측정은 버전 커밋과 상관없다. 기존 시험에는 docengine 버전을 상수로 단언하는 곳이 없었다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive 9ceee08 src corpus docs/spec tools tests`를 `data/bench/release15/src-9ceee08`에 풀고 worktree의 `data`·`viewer`를 기호 링크로 이었다. 모든 측정을 `PYTHONPATH=<사본>/src`(호환 통계는 사본의 `tests/acceptance`·`tests`도 앞세움)와 `uv run --no-sync`·가상환경 파이썬으로 돌렸다 |
| rea-hwp | 0.2.22(고정 커밋 b81523f) |
| chromium | `DOCENGINE_CHROMIUM`을 주지 않았다(단계마다 시작 기록에 0개). 코드가 설치된 가장 높은 판(1248)을 고른다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp` |
| 차례 | 두 대기열을 나란히 돌렸다. 대기열 TB(시험 (가)·(다)·(나) → bench H1·오피스·ODL·parse-gold·H1 모델 있음)와 대기열 M(check_compat → 정본 스캔 → 호환 덤프·통계 → 모델 있음)이다. 단계마다 가용 메모리 6GB 이상을 기다렸고, 시작·끝 시각, 부하, HEAD, 변경 파일 수, 모델·chromium 변수를 `data/bench/<이름>.start`·`.end`에 남겼다 |

부하에 관한 사실: bench 단계가 돈 19:31~21:01에는 1분 부하가 6~10이었다. 대기열 M과 다른 작업자의 몫에 더해, 이 노드가 시험 수집 목록을 비교하려고 띄운 `pytest --collect-only`가 멈춰 돌고 있었다. pyproject.toml 없이 푼 69c14d6 사본에서 돌린 탓에 `testpaths`가 없었고, pytest가 사본 안 `data` 기호 링크(말뭉치·가상환경 전체)를 순회했다. 지휘자가 그 프로세스를 끝냈고(letter-834), 수집 목록 비교는 지휘자 결정대로 하지 않았다. 부하는 시간 값과 시간 상한에 걸리는 문서(아래 UKGT)에만 닿았다.

## 시험(c1)

시험 환경 변수는 together14와 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`.

| 검사 | 결과 | 출력 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,389 통과, 실패 0, 건너뜀 0(36분 23초, 18:36 시작, 1분 부하 1.07) | `data/bench/pytest-a.out` |
| (나) 전체 pytest(말뭉치 없음, LibreOffice·계약 JSON·KaTeX 변수 없음) | 2,669 통과, 실패 0, 건너뜀 720(말뭉치 705, LibreOffice 12, 계약 JSON 2, KaTeX 1)(18분 17초) | `data/bench/pytest-b.out` |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `data/bench/viewer-acceptance.out` |
| (다) ruff·format·mypy | `ruff check src tests tools` 통과, `ruff format --check` 그대로, `mypy src` 156개 파일 문제 없음 | `data/bench/lint.out` |

- 세 검사 모두 eef5a24(버전 커밋) 작업 폴더에서 시작했다(시작 기록의 HEAD eef5a24, 변경 파일 0). (가)가 도는 동안 시험이 읽지 않는 문서 두 파일(`docs/pilot.md`, `docs/compat/README.md`)을 고쳐 3116073으로 커밋했다. 코드와 시험 파일은 9ceee08과 같다.
- 통과 수 3,389는 hwpviews15 끝의 시험 수(0671269의 3,359에 37f4e63·dfa8c7d가 더한 9건, 3,368)에 fetch15의 새 시험 21건(16건과 1차 검토 반영 5건)을 더한 값과 같다. (나)의 통과와 건너뜀을 더한 수도 3,389다.
- (나)의 건너뜀은 figures15 (나)의 699건보다 21건 많고, 늘어난 것은 모두 말뭉치 사유(684 → 705)다. LibreOffice 12·계약 JSON 2·KaTeX 1은 figures15와 같다. 건너뜀 위치가 기존 `corpus` 표시의 conftest로 찍혀 시험 파일별로는 나누지 못했다. 69c14d6 이후 시험에 새 건너뛰기 표시(`skip`·`xfail`)는 없다(`git diff 69c14d6 HEAD -- tests` 검색).
- 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)은 together14부터 있던 것이다.

## 재측정(c1)

기준은 둘이다. 모델 없음 값은 together14(a8b4eb0 출력, daemon14가 69c14d6까지 출력이 같음을 확인함)와 figures15가 69c14d6 사본에서 낸 출력과 같아야 하고, 정본 JSON은 `figures` 필드와 `schema_version` 말고 같아야 한다. 모델 있음 값은 따로 한 번 측정해 적는다.

### H1 548건 bench

명령: `REA_HWP_CORPUS=<말뭉치> uv run --no-sync docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서> --out data/bench/h1-9ceee08`(19:31~20:00, 시작 부하 9.06).

| 척도 | together14(a8b4eb0) | 모델 없음(9ceee08) | 모델 있음(9ceee08) |
|---|---|---|---|
| 문서 통과(TH-01) | 536/548 | 536/548 | 536/548 |
| TH-10 글자 재현 | 4,909,959/4,942,005 | 같음 | 4,910,164/4,942,005 |
| TH-11 글자 원점 일치 | 5,700,083/5,755,217 | 같음 | 5,699,952/5,755,217 |
| TH-42 | 5,401,268/5,401,309 | 같음 | 6,490,394/6,490,435 |
| TH-44 | 5,252/5,299 | 같음 | 5,022/5,067 |
| TH-13·14·15·16·17·18·82 | together14 보고서의 값 | 같음 | 같음 |

- 모델 없음: 결과 파일 548개와 채점 값이 together14 a8b4eb0 출력과도, figures15가 69c14d6 사본에서 낸 출력과도 모두 같다(`compare_bench14.py`, `release15/h1-compare-t14.out`·`h1-compare-69c14d6.out`: `score_diff 0`, `result_diff 0`). bench 결과 파일은 정본이 아니라 채점용 요약이라 `figures`가 담기지 않는다.
- 모델 있음(`DOCENGINE_OCR_MODEL_DIR`, 20:27~21:01): 그림 OCR 투명 글자가 쪽 모델에 더해져 157문서의 채점 값과 결과 파일이 바뀐다(`h1-compare-model.out`). 무결 판정은 바뀌지 않았다. 0.0.1에서도 모델을 주면 생기던 차이이고, 이번 묶음의 선택지는 기본값이다.
- big_file(16,384쪽)의 그리기 시간은 모델 없음 99.5초, 모델 있음 93.2초였다(결과 파일의 `render_seconds`). together14는 79.7초(시작 부하 1.90)였다. 부하 6~9에서 잰 값이고 처리 시간 상한 240초 안이다.

### 오피스 정답 112건

명령: `REA_HWP_CORPUS=<worktree data> uv run --no-sync docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-9ceee08`(20:00~20:12, 시작 부하 8.72). together14처럼 조판 PDF를 저장하는 `sitecustomize.py`는 쓰지 않았다(이번 묶음은 오피스 엔진을 바꾸지 않았다).

- together14 출력과 채점 값이 다른 문서는 셋이다(`office_cmp.py`, `release15/office-compare-t14.out`).
  - `govuk__UKGT_1.27.docx`(1,867쪽): 부하 속에서 LibreOffice 조판이 시간 상한에 걸려 쪽 모델 없이 끝났다. 부하가 내려간 뒤 이 문서만 든 목록(사본의 `corpus/manifest/o-office-ukgt.csv`)으로 단독 채점했더니(21:05~21:21, 시작 부하 0.98) 시간 값 말고 모든 채점 값이 together14와 같았다(그리기 193.5초, together14 203.4초).
  - `customIndexedColors.xlsx`(글 순서 14 → 18/39)와 `numfmt.pptx`(글자 원점 13 → 6/90 등): together14 「날짜 글 문서」에 적힌, 쪽에 인쇄 날짜·시각이 찍혀 실행마다 값이 바뀌는 문서다.
- 그래서 UKGT를 단독 채점 값으로 보면 형식별 통과 수(docx 26, doc 11, pptx 41, ppt 10, xlsx 3, 합 91/112)와 날짜 글 문서 밖의 채점 값이 together14와 같다.

### ODL 200건(PDF)

명령: `ODL_CODE=<사본> DOCENGINE_OCR_MODEL_DIR=<모델> uv run --no-sync python release15/odl_run.py run --out data/bench/odl-9ceee08`(together14의 `odl_run.py` 사본). 예측 markdown 200개가 together14와 바이트까지 같고(`diff -rq` 빈 출력, `release15/odl-diff-t14.out`), 종합 0.914053, TEDS 0.861877 / TEDS-S 0.868746, NID 0.947568, MHS 0.829728, 제목 F1 0.753117(193 / 208 / 151)로 같다.

### 파싱 품질 parse-gold 369건

정답은 사본 폴더에서 `tools/parse_gold build --root data`로 다시 만들었고(실패 0), `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다. 정답 JSON과 이미지 PNG 파일의 SHA-256이 together14와 경로별로 모두 같다(`release15/gold-release15.sha256`).

명령: `REA_HWP_CORPUS=<worktree data> DOCENGINE_OCR_MODEL_DIR=<모델> uv run --no-sync docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-9ceee08`(20:15~20:27). 형식·묶음별 값과 문서 369건의 채점 값이 together14와 모두 같다(`pq_diff.py`, `release15/pq-diff-t14.out`). 예측 파일이 다른 것은 하나이고, 위 UKGT docx가 부하로 LibreOffice 조판 시간 상한에 걸려 경고 목록이 `RENDER_DEGRADED`로 바뀐 것이다. together14가 pdftable14 실행에서 적은 것과 같은 현상이고 채점 값은 같다.

### 정본(figures 밖) H1

figures15의 `scan_figures.py`(문서마다 hwp5 `convert` 정본 JSON에서 `figures`·`schema_version`·`engine_log.timings`를 뺀 SHA-256)로 H1을 읽어, figures15가 69c14d6 사본에서 낸 스캔과 맞댔다(`compare_scan.py`).

| 값 | 모델 없음 | 모델 있음 |
|---|---|---|
| figures 밖 정본이 69c14d6과 같은 문서 | 546/546(나머지 2건은 두 커밋 모두 `ENCRYPTED`) | 546/546 |
| 정본 JSON 합계 69c14d6 → 9ceee08 | 795,012,983 → 801,773,959바이트(+0.85%) | 919,787,860 → 929,421,256바이트(+1.05%) |
| 그림 수, 사유 | 18,832개, `no_model` 17,915·`small` 772·`covered` 145 | `read` 17,787·`small` 761·`covered` 145·`empty` 139 |
| `owner_kind` | `picture` 18,558, `table` 222, `text_box` 48, `shape` 4 | 같음 |

그림 수와 사유, 정본 크기 증가는 figures15 기록의 cdfe8d0 값과 같다. 출력은 `release15/compare-scan-nomodel.out`·`compare-scan-model.out`이다.

### 호환 계층

| 비교 | 기준 | 결과 | 출력 |
|---|---|---|---|
| 끔·켬 통계 H1 545건(`measure_t10.py h1 off,on`) | together14 a8b4eb0 | 문서마다 모든 값이 같다. 끔 제목 5,846·경로 청크 7,981/9,891, 켬 제목 6,786·경로 청크 8,793/10,155, 사내 모듈 모양 청크 켬 8,747/10,140 | `release15/compare-rows-h1.out`, `compare-t15-h1.out` |
| 같은 통계, 회사 표본과 같은 공개 문서 13건 | together14 | 문서마다 같다. 끔 제목 885·요소 8,740, 켬 960·8,741 | `compare-rows-c13.out` |
| hwpx 175건 + 오피스 docx·pptx·xlsx 88건 호환 출력(`formats_dump.py`) | together14 | 263건 문서마다 같다(암호 걸린 hwpx 1건은 같은 오류) | `compare-rows-formats.out` |
| 요소 전체·청크 셋·표 격자 덤프(`dump.py` c13·fmt·h1) | figures15의 69c14d6 덤프 | 13·263·545건 문서마다 같다 | `compare-dump-*.out` |
| check_compat `names`·`signatures`·`shapes`(표본 `public/law_17649223.hwp`) | figures15의 69c14d6 출력 | 한 줄도 다르지 않다(통과 31, 통과 30·검사불가 0, 표본 구조 차이 15·비교하지 못한 항목 0). 추출 JSON도 바이트로 같다 | `data/bench/check-compat.out` |

모델 있음(새 선택지 기본값)에서는 다음과 같다.

- hwpviews15의 `dump15.py`(덤프에 `read_hwp_view`의 rea 서식 해시를 더한 것)로 13건과 H1 표본 59건을 읽은 출력이 hwpviews15의 812653a(출발)·37f4e63 모델 있음 덤프와 문서마다 같다. 곧 모델이 있어도 `build_document`·`read_table_grid`·`read_hwp_view`가 칸 OCR 규칙 이전과 같다.
- 끔·켬 통계는 그림 OCR 글이 들어가 H1 154문서의 요소가 모델 없음과 다르다. 합계는 끔 요소 52,757·경로 청크 8,092/10,063, 켬 요소 52,758·경로 청크 8,932/10,332이고, 글자 보존 문서는 540에서 512로 준다(OCR 글이 더해진 문서). 13건은 끔 요소 9,097·켬 9,098이다(`compare-t15-*.out`의 `model-9ceee08` 줄). 0.0.1에서도 모델을 주면 생기던 차이다.

## 0.0.2 휠과 오프라인 묶음(c2)

ab89e94를 `git archive`로 풀고 `uv build --wheel`로 두 번 빌드했다. 두 휠의 SHA-256이 같다.

| 항목 | 값 |
|---|---|
| 파일 | `docengine-0.0.2-py3-none-any.whl`, 1,414,968바이트, 파일 205개(`docengine`, `docparse`, `docengine-0.0.2.dist-info`) |
| SHA-256 | `36260c1f4558e95a3737d733477aaf4226e87d6f82fa104b65f27a03bddd4cc3` |
| 메타데이터 | `Version: 0.0.2`, `Requires-Python: >=3.12`, extras bench·hwp·image·md·pdf·server |

README가 휠 메타데이터에 들어가므로 휠의 SHA-256은 README가 아니라 릴리스 노트에 적었다. 이 기록과 릴리스 노트 커밋은 휠 내용(`src`, `pyproject.toml`, `README.md`)을 바꾸지 않는다.

`tools/build_offline_bundle.py --ref ab89e94`로 묶음 셋(`--ocr-models`, 옵션 없음, `--glibc 2.17`)을 만들었다. 세 묶음 안 docengine wheel의 SHA-256이 위 값과 같다. 옵션 없이 만든 묶음은 fetch15가 69c14d6으로 만든 묶음과 파일 11개의 목록(버전 이름 말고)과 `INSTALL.md`가 같고, docengine을 뺀 wheel 다섯 개가 바이트까지 같다.

각 묶음을 `docker run --rm --network none`으로 띄운 manylinux 시스템 이미지에 읽기 전용으로 붙이고 확인 스크립트(`data/bench/release15/offline/check.sh`, offline12·fetch15 스크립트를 합쳐 고친 것)를 사용자 권한으로 돌렸다. 결과와 측정값은 릴리스 노트 「오프라인 묶음 확인」과 「측정값」 절에 적었고, 근거 파일은 `offline/run-{on,off,off217}/log.txt`다.

- 세 묶음 모두 네트워크 없음 확인, `sha256sum -c` 전체 일치, `pip install --no-index --require-hashes` 성공, 버전 0.4.0·0.0.2·0.2.22, 공개 hwp 두 건의 `compat_digest.py` 출력 6줄이 개발 환경(`offline/dev-digest-head.txt`)과 같다. 개발 환경 값은 69c14d6 사본의 값(`dev-digest-69c14d6.txt`)과 같다.
- `docengine fetch-ocr-models <빈 폴더>`는 세 묶음 모두 종료 코드 1, 받지 못한 URL과 `HTTPS_PROXY` 안내, 남은 파일 0개다. OCR 묶음에서 묶음 모델 폴더의 사본에 부르면 두 파일 모두 「있음(해시 일치)」, 종료 코드 0이다.
- OCR 묶음에서 모델 폴더를 주면 PNG의 글 두 줄과 공개 보도자료의 그림 셋을 읽는다. 세션 생성은 새 프로세스 세 번에 0.402~0.403초였다(개발 환경 0.26초보다 길다. 컨테이너 안 같은 기계의 값이다).
- hwp 묶음(Pillow 없음)에서 그림 목록의 화소 크기가 모두 `null`이었다(`offline/pillowless.txt`). figures15가 확인하지 못한 경로다.

검증 절차는 먼저 3116073으로 만든 시험 묶음(`offline/try-on`)으로 한 번 돌려 스크립트를 고쳤고, 위 결과는 ab89e94 묶음으로 다시 돌린 것이다.

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋에서 잰 값 |
|---|---|---|
| fetch15 | 끈 묶음 파일 목록이 69c14d6과 같음, 켠 묶음으로 네트워크 없는 설치와 OCR, 전체 pytest 3,279 | 같음(glibc 2.28·2.17 시스템 이미지에서 다시 확인), 시험 21건이 (가)에 들어 있음 |
| figures15 | H1 figures 밖 정본 546건 같음(모델 없음·있음), 정본 +0.85%, 그림 18,832개·사유 분포 | 같음 |
| piclayout15 | 기본값 정본·호환 출력·check_compat이 296d07c와 같음, 세션 0.26초, big_file 83.6초 | 기본값 출력은 위 비교로 같음. 레이아웃 켬 측정은 다시 하지 않았다 |
| hwpviews15 | `build_document`·`read_table_grid`·`read_hwp_view`가 모델 없음·있음 모두 812653a와 같음, hwp_views 0.5배 | 같음(덤프 13·59건 모델 있음), 0.0.2 휠 컨테이너에서도 0.50배 |

## 공개 저장소 점검

`git diff 69c14d6`의 추가 줄 전체(네 노드의 변경, 병합 뒤 커밋, 이 기록과 릴리스 노트)와 `69c14d6..HEAD` 커밋 메시지를 together14 「공개 점검」과 같은 스크립트 넷의 사본(저장소 경로만 이 worktree로 바꿈)으로 이 절을 쓴 뒤 검사했다. 회사 자료는 회사 대조 자료 폴더 열 곳(2026-11-12부터 2026-12-11 요청서까지, 하위 폴더 포함)의 파일 34개다. 결과 파일은 `data/bench/release15/pubcheck/`의 `public-check-final.json`, `public12-final.json`, `internal-names-final.out`, `form-quotes-final.out`이다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 파일 추가 줄과 커밋 메시지에서 59곳(이 표가 겹친 조각을 인용한 줄 하나 포함)이고 회사 문장은 0곳이다. 겹친 조각은 회사 요청서가 적은 공개 시그니처의 인자 줄과 필드 선언(`ocr_block_prefix: str | None = None,`, `mean_confidence: float | None = None` 등, 릴리스 노트 15곳과 `src` 21곳), 이미 있던 로거 이름(`docparse.extractors.hwp.extract`)과 호출 모양(`docparse.read_table_grid(path)`), 저장소의 경로와 명령(`tools/check_compat.py signatures --reference-json`, `uv sync --all-extras --python 3.12`, `importlib.metadata.version("docparse")`, 시험 파일 이름), 시험의 흔한 코드 조각(`with tempfile.TemporaryDirectory() as`), 그리고 fetch15 커밋 메시지의 「tools/fetch_ocr_models.py는 휠에 없」(이 저장소 도구 파일에 관한 사실, fetch15 기록에 적은 대로 이력을 고치지 않음)이다 |
| 12자 넘게 겹치는 한국어 구절 | 파일 추가 줄과 커밋 메시지에서 44곳(이 표가 겹친 구절을 인용한 줄 하나 포함)이고 회사 문장은 0곳이다. 공개 표본 이름(「2025 행정업무운영 편람(최종).hwp」, 「2022년 국립국어원 업무계획.hwp」, 「정책연구용역사업 중간진도보고서(」), 이미 있던 절 이름(「회사에서 확인할 것」), 결과를 적는 일반 구절(「다시 돌리지 않았다」, 「결함 0, 검사불가 0」, 「비교하지 못한 항목 0」), 합의한 용어(「조판 글자 4개 이상」, 「머리말·꼬리말·바탕쪽」)와 공개 필드 정의의 조각이다. 필드 정의 조각은 figures15가 만든 `types.py`·`canonical.md`·스키마의 설명(「OCR 자식 글의 공백 아닌 글자 수 합」, 「보이는 그림 넓이(pt²)」, 「그림을 푼 바이트의 SHA-256」 등)이 회사 요청서의 같은 필드 주석과 13자 창으로 겹친 것이다. 합의한 공개 API의 뜻을 적은 짧은 정의이고 `src`를 고치면 휠 SHA-256이 바뀌므로 이번에는 고치지 않았다 |
| 회사 실패 단언의 문자열 값 / 회사 시험 이름 | 걸린 값은 필드·함수 이름(`text`·`rows`·`tables` 등 together14와 같은 종류)과 이번 공개 API 이름이다 / 0곳 |
| 69c14d6에 없다가 들어온 회사 자료 식별자 | 31개다. 하나는 이 표가 적은 우리 파일 이름 `types.py`이고, 나머지 30개는 모두 합의한 공개 API·필드 이름(`hwp_views`, `HwpViews` 필드, `Figure`·`FigureText` 필드, `OcrOutcome` 값, `EngineOptions` 새 필드)과 기존 자료형 필드(`Anchor.boxes`, `GlyphRun.element` 등)다 |
| 밑줄로 시작하는 비공개 이름 | 1개이고 hwpviews15 커밋 22ee499의 메시지에만 있다. hwpviews15가 파일에서는 `_located_layout`으로 바꿨고, 이력을 고쳐 쓰지 않는다는 지시에 따라 메시지는 그대로 두었다(공개 저장소에는 묶음 커밋 하나로 올라가 이 메시지가 들어가지 않는다) |
| 6차 양식 글과 같은 「…」 인용 | 일반 단어 하나가 `docs/pilot.md` 앞머리(69c14d6에 이미 있던 줄)에 있다. 검사한 문서 13개에서 그 밖의 인용은 0곳이다 |
| 회사 자료의 16진 값과 같은 값 | `b81523f`(rea-hwp 공개 저장소 커밋, 69c14d6의 `pyproject.toml`·README에 이미 있음)와 `3303b31`(이 저장소의 공개 develop 커밋)뿐이다. 회사 요청서가 우리 공개 커밋을 인용한 것이다 |
| 사내 경로(`backend/`로 시작) / docparse 소스 경로·줄 번호 / 이 기계 절대 경로 | 이 표의 검사 이름 줄 말고 0줄 / 0줄 / 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 바이너리로 더한 파일은 0개다(`git diff --numstat 69c14d6`) |
| 커밋 명의와 도구 크레딧 | 노드 커밋, 병합 커밋, 이 노드의 커밋 모두 사용자 명의, 크레딧 줄 0 |

점검 중에 고친 것: 릴리스 노트의 필드 주석 다섯 줄과 기본 동작 불변 문장, 칸 안 그림 OCR 문장, 그리고 hwpviews15 기록 첫머리의 칸 OCR 문장이 회사 요청서 문장과 12자 넘게 겹쳐 다른 말로 고쳐 썼다.

## 범위 밖 영향

- 정본 `schema_version`이 1.1이 되어 저장해 둔 1.0 정본과 뷰 패키지에 `api.needs_reprocess`가 참(다시 만들기 권고)이다. 서버 health와 패키지 머리의 값도 1.1이다(figures15 기록).
- `docengine.__version__`처럼 버전을 상수로 둔 곳은 없고, 버전 값은 설치 메타데이터에서 읽는다. 0.0.1로 설치된 환경을 그대로 두면 `docparse.engine_version()`은 0.0.1을 낸다.
- `docs/compat/README.md`의 rea-hwp 고정 커밋을 cb266bb에서 b81523f로 고쳤다. 그 절을 따라 설치한 환경은 0.2.22를 쓴다.
- 오피스 UKGT docx는 부하가 높으면 LibreOffice 조판 시간 상한에 걸린다. 이번 묶음이 만든 문제가 아니고 together14·pdftable14에도 있던 현상이다.

## 확인하지 못한 것

- 노드 끝 커밋별 시험 수집 목록 비교는 하지 않았다(지휘자 결정, 위 「측정 환경」). 시험 수는 통과 수의 합으로 맞췄다.
- 레이아웃 켬(`picture_layout=True`)의 H1 전체 집계와 눈 판정은 piclayout15 값을 그대로 썼고 합친 커밋에서 다시 하지 않았다.
- big_file 단독 실행, 성능 기준(TH-51·53), 양식 3종, md 본문 보존 측정은 이번 범위가 아니어서 다시 하지 않았다. 모델 없음 출력이 together14와 같으므로 값도 같다고 본다.
- 회사 운영 기계·내부망 설치, 회사 표본 3건 대조, 회사 모듈 시험, 회사 환경의 ONNX 세션 시간은 이 저장소에서 할 수 없다. 회사가 0.0.2 휠로 측정한다.
- macOS·Windows, Python 3.13 전체 pytest는 돌리지 않았다.
- 측정 스크립트(together14·figures15·hwpviews15·piclayout15 스크립트 사본, 이 노드가 쓴 `compare_rows.py`·`compare_t15.py`·`offline/check.sh`·`samples/figures.py`·`samples/views_time.py`, 대기열 `queue-m.sh`·`queue-tb.sh`·`queue-ukgt.sh`)는 저장소에 넣지 않았다.
