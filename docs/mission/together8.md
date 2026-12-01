# mission-12 together8 노드: 여덟 번째 묶음을 합친 커밋의 시험·재측정

`mission/together8`은 1c41354(일곱 번째 묶음까지 합친 커밋에 기록을 더한 커밋)에서 갈라진 브랜치다. 여기에 여덟 번째 묶음의 노드 네 브랜치를 `git merge --no-ff`로 합쳤다. 네 노드는 다음과 같다.

- cleanup8: Python 3.13에서 계약 추출 도구가 `pathlib` 형을 비공개 모듈 이름(`pathlib._local`)으로 적던 문제를 고치고, 도구·시험 기본값에 박힌 옛 기계 경로 21곳을 환경 변수와 저장소 기준 경로로 바꾸고, 값에 따라 조사가 틀리던 오류 문구를 고쳤다. 엔진 출력은 바꾸지 않았다.
- imgcol8: 이미지 엔진이 두 단 쪽의 단을 상자 안 잉크로 가르고, 문장 중간에서 굵기가 바뀌는 줄과 차트 라벨을 제목·표로 읽던 오판과 단 아래 제목·2열 표 퇴보를 고쳤다. 파싱 품질 정답 묶음 parse-gold의 한국어 이미지 정답 `kr_156369049` 1쪽(전화번호 열이 한 칸으로 합쳐짐)을 고치고, hwp-rs 출처 주소를 커밋으로 고정했다.
- weakhead8: hwp5·hwpx 겉모양 제목 판정에 약한 제목 규칙 셋을 더했다. A는 본문 크기로 굵게 쓴 번호 줄, B는 본문이 딸린 □·■ 기호 줄, C는 서식마다 되풀이되는 굵은 괄호 머리(「< 규제 개요 >」)다. docparse 0.4.0 호환 계층(`src/docparse/_okf.py`)은 겉모양으로 고른 엔진 제목 문단의 목록 표지를 남기게 해, 기본값(끔) 출력이 엔진 제목 판정에 기대지 않게 했다.
- headopt8: 호환 계층 환경 변수 `DOCPARSE_ENGINE_HEADINGS`에 0·1 밖의 값이 오면 경고를 남기고 끔으로 동작하게 했다. 켬(`1`)일 때 더하는 엔진 제목의 단계를 주변 docparse 제목에 맞추고, 40자 넘는 본문 문장을 거른다(`src/docparse/_headings.py`, `assemble.py`).

합칠 때 글 충돌은 headopt8을 합칠 때 README.md의 hwp 제목 문단 하나에서 났고 두 쪽 사실을 모두 살렸다. 의미가 맞닿는 곳 다섯 군데를 코드와 측정으로 확인했고 고칠 것은 없었다. 합친 커밋 뒤에는 이 기록과 README만 더했다.

측정(H1·오피스·ODL·md 본문 보존·성능·big_file·parse-gold·호환 계층 끔·켬·검토 화면·노드 값)은 합친 커밋 ee367f3을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 전체 pytest도 ee367f3에서 돌렸다. 측정 자료는 저장소에 넣지 않는 `data/bench/together8/`과 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/cleanup8`(bc11567) | 15ea172 | 없음 |
| 2 | `mission/imgcol8`(81b0c77) | 1a90d61 | 없음 |
| 3 | `mission/weakhead8`(344570a) | a8cbbce | 없음 |
| 4 | `mission/headopt8`(ebe3821) | ee367f3 | `README.md`의 hwp 제목 문단 |

네 브랜치의 끝 커밋이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. 두 브랜치 이상이 함께 바꾼 파일은 둘이다. `README.md`는 weakhead8과 headopt8이, `tests/acceptance/test_req_mod_009_look_headings.py`는 cleanup8(말뭉치 기본 경로를 `external_inputs.corpus_root()`로 바꿈)과 weakhead8(규칙 A·B 시험을 더함)이 바꿨고 뒤의 것은 자동 병합됐다. 문서는 노드마다 자기 파일(`docs/mission/<노드>.md`)을 더했다.

## 맞물림 정리

### 1. README hwp 제목 문단(weakhead8, headopt8)

두 노드가 같은 문단을 고쳤다. weakhead8은 약한 제목 규칙 A·B·C와 그 한계(새 번호 절이 상위 절 머리를 못 고르면 뒤 내용을 덮음, H1 경로가 바뀐 청크 1,469개 가운데 나빠짐 136개)를 적고 켬 값을 5,967 / 7,364(81.03%)로 적었다. headopt8은 켬 규칙(주변 docparse 제목에 단계 맞춤, 40자 넘는 줄 처리, 잘못된 값 경고)을 적고 켬 값을 5,936 / 7,360(80.65%)로 적었다. 합친 문단은 weakhead8의 규칙 설명 뒤에 headopt8의 켬 규칙 설명을 잇고, 켬 값은 두 노드가 따로 잰 값임을 밝혀 두었다. 이 기록과 함께 README를 고칠 때 합친 커밋에서 잰 값(아래 「엔진 제목 선택지 H1 545건」)으로 바꿨다.

### 2. 호환 계층 끔 출력(weakhead8의 `_okf.py`)과 켬 규칙(headopt8의 `_headings.py`)

두 노드는 다른 파일을 바꿨지만 켬 출력은 서로에 기댄다. 켬 규칙은 weakhead8이 새로 고른 엔진 제목에도 걸리고, `_okf.py`의 표지 유지는 켬 규칙이 거른 엔진 제목 문단을 지난다. 코드를 읽어 다음을 확인했다.

- 켬 규칙(`_fitted_engine_levels`, `_sibling_level`, `_long_line_raised`)과 docparse 제목 규칙은 목록 표지를 요소의 글에서 다시 읽는다(`_list_marker(text)`). 요소의 `list_marker`·`list_level` 칸을 읽는 곳은 호환 계층 안에 없고, 켬 규칙이 제목으로 바꿀 때 두 칸을 비울 뿐이다. 그래서 weakhead8의 표지 유지는 켬 규칙이 고르는 제목과 단계를 바꾸지 않는다.
- 표지 유지가 켬 출력에 드러나는 곳은 켬 규칙이 올리지 않은 겉모양 출처 엔진 제목 문단(40자 넘는 줄 등)의 표지 칸이다. 합친 코드에서는 이런 문단이 끔과 같이 표지를 갖는다.

측정으로 확인한 결과(`data/bench/together8/h1-on-sets.out`, `h1-on-vs-nodes.out`): H1 545건에서 합친 켬 출력이 together7과 다른 문서는 45건이고, headopt8 측정(30d248a)이 켬을 바꾼 22건과 weakhead8 측정(e460ac9)이 켬을 바꾼 27건의 합집합(겹침 4건)과 정확히 같다. 합친 켬이 headopt8과 다른 27건은 모두 weakhead8이 켬을 바꾼 문서다. 합친 켬이 weakhead8과 다른 26건 가운데 22건은 headopt8이 켬을 바꾼 문서이고, 나머지 4건은 weakhead8이 새로 낸 엔진 제목에 headopt8 규칙이 걸린 맞물림이다(`h1-on-interplay.out`).

| 문서(H1) | weakhead8 켬에만 있는 제목 | 합친 켬 | 원인 |
|---|---|---|---|
| `eq-01` | 「1) 입찰가격을 예정가격의 100분의 80 이상으로 입찰한 자에 대한 평가」 1단계 | 문단 | 40자를 넘는데 headopt8 규칙 5(문장 끝이 없고 빼면 내용이 앞 형제나 더 깊은 제목 아래로 넘어갈 때만 올림)의 조건을 채우지 못함 |
| `issue1921__59043_regulatory_analysis` | 「□ 성인 흡연율은 정체하고 있고, …」 4단계 | 문단 | 같음 |
| `kr_156369118_189358971` | 「1. FAPAS (Food Analysis Performance Assessment Scheme) 개요」 2단계 | 문단 | 같음 |
| `task1718__table_giant_cell_overfill` | 「5.5.3.2 반도체 소자로 …」 2단계, 「5.5.13 무선운전」~「5.5.16 비상통화장치 및 경고신호」 1단계 | 「5.5.3.2」는 문단, 「5.5.13」~「5.5.16」은 2단계 | 「5.5.3.2」(42자)는 위와 같은 40자 규칙, 「5.5.13」~「5.5.16」은 열린 같은 표지 형제의 단계를 따르는 규칙 2로 앞 형제 「5.5.10」~「5.5.12」와 같은 2단계가 됨 |

네 문서의 켬 경로 청크 수는 weakhead8 측정과 같다. 40자 넘는 맞는 제목이라도 빼서 생기는 오귀속이 없으면 올리지 않는 것은 headopt8이 「남은 것」에 적은 한계이고, weakhead8이 4.2절에서 맞음으로 판정한 `eq-01`의 줄도 이 한계에 걸린다. 끔 출력은 545건 모두 together7과 바이트로 같다(아래 표).

### 3. 시험 수집 목록

커밋마다 시험 수집 목록(`pytest --collect-only`)을 뽑아 맞댔다(`data/bench/together8/collect/`). 합친 커밋이 1c41354에 더한 시험 77건은 네 노드가 더한 시험의 합집합과 같고, 이름을 바꾸며 빠진 4건(weakhead8 3건, headopt8 1건)도 같다. 노드 기록의 수로 더하면 2,881건인데 실제는 2,883건이다. weakhead8 기록의 2,828건이 마지막 시험 커밋 222d166(규칙 C의 굵기·표 제목 조건 시험 2건) 앞에서 잰 수이기 때문이다.

### 4. 이미지 엔진(imgcol8)과 다른 형식

imgcol8은 이미지 엔진 파일만 바꿨고, 스캔 PDF 경로는 새 규칙을 부르지 않는다고 기록했다. 합친 사본의 ODL 200건 예측 markdown이 together7과 바이트로 같아(아래 「ODL」) PDF 엔진 출력이 그대로임을 확인했다. imgcol8 기록은 ODL을 다시 재지 않았으므로 이 측정이 처음 확인한 것이다.

### 5. 측정 준비(cleanup8의 기본 경로 정리)

cleanup8이 옛 기계 경로 기본값을 없애, together7과 같은 명령으로는 측정 셋이 처음에 실패했다. 코드 결함이 아니라 측정 준비의 차이이고, 준비를 고친 뒤 다시 돌린 값을 이 기록에 적었다.

| 측정 | 처음 실패 | 고친 준비 |
|---|---|---|
| 뷰어 인수 시험 | 20건 모두 준비 단계에서 실패(`viewer/tests/make_fixture.py`가 「REA_HWP_CORPUS에 rea-hwp 말뭉치 폴더를 준다」로 멈춤) | `REA_HWP_CORPUS`를 줌 |
| ODL 200건 | `tools/measure_m2.py`가 저장소 기준 `data/odl-bench`를 읽어 사본에서 정답을 찾지 못함 | 사본에 `data` 기호 링크를 둠 |
| 호환 계층 끔·켬(H1 545건, 회사 표본 13건) | 문서마다 `ModuleNotFoundError: external_inputs`(시험 도우미 `test_req_cmp_004_table_grid.py`가 `tests/external_inputs.py`를 부름) | `PYTHONPATH`에 사본의 `tests`를 더하고 `REA_HWP_CORPUS`를 줌 |

### 고친 것

없다. 기존 시험의 단언·기대값은 바꾸지 않았다.

## parse-gold 정답 폴더

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않고 목록에 출처와 라이선스만 적는다. 이 worktree의 `data/bench/parse-gold`를 실제 폴더로 만들고, `inputs`만 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다. 원본 폴더는 건드리지 않았다.

명령: `uv run python tools/parse_gold build --root data`(29초). 문서 369건(docx 73, pptx 73, xlsx 24, hwpx 143, 이미지 56)을 썼고 읽지 못한 문서는 0건이다(`data/bench/gold-build.out`). 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았다(`git status`에 변경 없음). `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다(`data/bench/together8/gold-verify.out`).

정답 JSON과 이미지 PNG 425개 파일의 SHA-256을 맞댔다(`data/bench/together8/gold-*.sha256`).

| 형식 | 파일 | imgcol8과 같음 | together7과 같음 |
|---|---:|---:|---:|
| docx·pptx·xlsx 정답 | 170 | 170 | 170 |
| hwpx 정답 | 143 | 143 | 143 |
| 이미지 PNG와 정답 | 112 | 112 | 111(다른 하나는 imgcol8이 고친 `kr_156369049` 1쪽 정답) |

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | 3.12: `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). 3.13: `.venv`를 건드리지 않게 `UV_PROJECT_ENVIRONMENT`로 따로 둔 환경에서 `uv run --all-extras --locked --python 3.13`(Python 3.13.18). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive ee367f3 src corpus docs/spec tools tests`를 `data/bench/src-ee367f3`에 풀고 `viewer`는 작업 폴더의 빌드를, `data`는 이 worktree의 `data`를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록(`DOCENGINE` 줄)과 이미지 러너 기록(`docengine from` 줄)으로 확인했다 |
| rea-hwp | 0.2.22(공개 저장소 커밋 b81523f, together7과 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| 차례 | 시험과 측정을 대기열 스크립트 셋(`data/bench/queue.sh`, `queue2.sh`, `queue3.sh`)으로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하를 `data/bench/<이름>.start`·`.end`에 남겼다. 측정 시작 때 1분 부하는 0.6~1.5였다 |

## 시험(c1)

시험 환경 변수는 together7과 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js>`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,883 통과, 실패 0, 건너뜀 0(32분 2초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (가) 전체 pytest, Python 3.13(같은 변수) | 2,883 통과, 실패 0, 건너뜀 0(32분 13초). 출력 첫 줄이 `Using CPython 3.13.18`이다 | `UV_PROJECT_ENVIRONMENT=<따로 둔 환경> <위 변수> uv run --all-extras --locked --python 3.13 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,229 통과, 실패 0, 건너뜀 654(말뭉치 643, LibreOffice 8, 계약 JSON 2, KaTeX 1)(15분 1초) | `REA_HWP_CORPUS=<없는 폴더> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance`(변수가 필요해진 까닭은 맞물림 5절) |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 352개 파일 그대로(3.12·3.13 모두) | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 150개 파일 문제 없음(3.12·3.13 모두) | `uv run mypy src` |

- 시험 수는 맞물림 3절대로 네 노드의 시험을 모두 담는다.
- (나)의 말뭉치 건너뜀은 together7의 635건에서 643건으로 8건 늘었다. 이번 묶음이 더한 시험 가운데 말뭉치 문서를 읽는 시험이다. LibreOffice 8건, 계약 JSON 2건, KaTeX 1건은 together7과 같다.
- 세 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together7에도 같은 경고가 있었다.
- 출력은 `data/bench/pytest-a-312.out`, `pytest-a-313.out`, `pytest-b.out`, `data/bench/together8/viewer-acceptance-ee367f3-2.out`, `lint-ee367f3.out`, `lint-ee367f3-py3.13.out`에 있다. 변수 없이 돌린 첫 뷰어 실행은 `viewer-acceptance-ee367f3.out`이다.

## 재측정(c2)

이번 묶음에서 값이 바뀔 것으로 예상한 곳은 넷이다. parse-gold 이미지는 imgcol8 최종 측정과, parse-gold hwpx는 weakhead8 최종 측정과 같아야 한다. md 본문 보존의 청크 수와 호환 계층 켬은 weakhead8의 약한 제목 규칙으로 바뀔 수 있다. 호환 계층 끔과 나머지 값은 together7과 같아야 한다. 아래 표에서 굵게 쓴 값이 together7보다 낮은 값이다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together8-ee367f3`(17:38~18:00, 21분 54초, 시작 부하 0.81). OCR 모델 변수는 주지 않았다(together7과 같음).

| 척도 | together7(23cefda) | 이 노드 | 분자/분모 |
|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | - |
| TH-11 | 99.042% | 99.042% | - |
| TH-13 | 97.2495131 | 97.2495131 | - |
| TH-14 | 0.054711 | 0.054711 | 목표 1.0 이하 |
| TH-15 | 65/65 | 65/65 | - |
| TH-18(gzip, viewer.js / 뷰어 화면) | 1,135 / 5,955바이트 | 1,135 / 5,955 | 상한 30KB / 300KB |
| TH-42 | 99.99924%, 미달 | 같음 | 5,401,268/5,401,309 |
| TH-44 | 99.113% | 99.113% | 5,252/5,299 |

문서 548건의 채점 값(`documents`에서 처리 시간·결과 파일 이름을 뺌), 결과 파일 548개(`results/*.json`에서 그리기 시간과 엔진 표시를 뺌), 임계값 판정 전체(`thresholds`), 잉크 값(`ink`)이 together7과 모두 같다(`data/bench/together8/h1-compare.out`: `score_diff 0`, `result_diff 0`, `ink_same True`, together7의 비교 스크립트 `compare_bench.py` 사본). H1 결과 파일에는 제목이 담기지 않으므로 weakhead8의 제목 변화는 이 값에 드러나지 않는다. weakhead8 기록의 「H1 채점 불변」이 합친 커밋에서도 그대로다. big_file은 이 실행 안에서 그리기 78.5초였다.

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together8-ee367f3`(18:00~18:17, 17분 11초, 시작 부하 2.76). `govuk__UKGT_1.27.docx`(1,867쪽)가 시간 상한에 걸리지 않고 그려졌으므로(201.1초) 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

| 척도 | 몫 | together7(23cefda) | 이 노드 | 기준 |
|---|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 85/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 24/37 / 29/37 | 24/37 / 29/37 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 통과 294, 실패 0, 검사불가 0 | 통과 294, 실패 0, 검사불가 0 | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,523,542/5,883,706 | 1,523,542 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 130/1,391 | **129/1,391** | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,314/3,699 | 1,314/3,699 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 47/61 | 47/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,399,285/5,486,854 | 5,399,286 | - |
| TH-11 | 글줄 재현 | 1,525,009/6,159,627 | **1,525,008** | - |
| TH-13 | 잉크 F1 | 96.9533 | 96.9533 | - |
| TH-14 | 쪽 SVG와 쪽 HTML 잉크 F1 차 | 0.0138 | 0.0138 | ≤ 1.0 |
| TH-15 | 복사 글이 맞은 쪽 | 49/49 | 49/49 | - |
| TH-42 | | 5,399,719/5,419,989 | 5,399,720/5,419,974 | - |
| TH-44 | | 618/929 | 619/929 | - |

격자 보기 몫은 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(`data/bench/together8/check_xlsx-ee367f3.out`). 척도 값은 `data/bench/together8/office-table.out`에 두 보고서를 나란히 뽑아 두었다.

문서 단위 대조(`data/bench/together8/office-vs-together7.out`): together7과 채점 값이 다른 문서는 셋이고, 모두 지난 기록에서 흔들리는 문서로 표시한 문서다. 이번 묶음의 오피스 쪽 코드 변경은 cleanup8의 오류 문구 둘과 `pages.py` 주석 한 줄뿐이다(`git diff`로 확인).

| 문서 | 다른 값 | 판단 |
|---|---|---|
| `numfmt.pptx` | `origin` 18 → 17/90, `order_recall` 52 → 51/76, `glyph_map` 7/34 → 8/19 | **흔들리는 문서로 따로 표시한다.** 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라진다(together5.md). 같은 시간대에 합친 사본과 together7 사본(23cefda)을 번갈아 두 번씩 채점하니 `origin`이 합친 사본 15·15, together7 사본 16·15였다(`data/bench/together8/numfmt-alternate.out`). 두 코드의 값 범위가 겹치므로 코드 차이로 보지 않는다. TH-12 pptx와 TH-11의 1글자 차이가 이 문서에서 왔다 |
| `customIndexedColors.xlsx` | `order_recall` 14 → 16/39 | 흔들리는 문서(viewer5.md, together5.md). 값이 오른 쪽이다 |
| `56644.xlsx` | 글자 재현 0.9712 → 0.9723 | 머리글의 오늘 날짜가 측정 날짜마다 바뀐다(docxview6.md 5.1절). 값이 오른 쪽이다 |

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together8/odl_run.py run --out data/bench/odl-together8-ee367f3-2`(18:53~18:54, 변환 52.8초). `odl_run.py`는 together7이 쓴 측정 스크립트의 사본이고 저장소에 없다. 처음 실행(`odl-together8-ee367f3`)은 맞물림 5절의 까닭으로 실패했다.

| 척도 | together7 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 0.821198 / 0.830575 |
| NID | 0.946488 | 0.946488 |
| 제목 MHS | 0.810500 | 0.810500 |
| 제목 F1 | 0.692683(찾음 217 / 맞음 142 / 정답 193) | 0.692683(217 / 142 / 193) |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together7과 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간 말고 모두 같다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together8/md_fidelity.py data/bench/together8/md-bad-ee367f3.json data/bench/together8/chunk-paths-ee367f3.jsonl`(18:18~18:27, 8분 10초). together7의 `md_fidelity.py` 사본에서 측정 사본 경로 한 줄만 바꿨다.

| 척도 | together7 | 이 노드 |
|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 |
| 누락 | 40 | 40 |
| 초과(중복) | 448 | 448 |
| 불일치 문서 | 23 | 23 |
| 청크(기본 설정) / 1,200자 초과 / 스키마 오류 / 상자 없는 청크 | 10,249 / 0 / 0 / 0 | 10,349 / 0 / 0 / 0 |
| 절 경로가 채워진 청크(기본 설정) | 8,100(79.0%) | 8,279(80.0%) |

문서별 누락·초과 기록 파일이 together7(`md-bad-23cefda.json`)과 바이트까지 같다. 글자 보존은 바뀌지 않았다.

문서별 청크·절 경로 수 547줄 가운데 39줄이 다르다(`data/bench/together8/chunk-paths-diff.out`, 셈 스크립트 `chunk_paths_diff.py`). 청크가 는 문서 31건·준 문서 6건, 경로 청크가 는 문서 34건·준 문서 5건이다. 39건은 모두 weakhead8이 제목 목록을 바꾼 H1 문서 목록(weakhead8 worktree의 `h1-heading-diff.txt`) 안에 있다. 다른 세 노드는 docengine의 hwp 엔진을 바꾸지 않았으므로, 이 변화는 weakhead8의 약한 제목 규칙이 제목을 더해 청크를 제목마다 다시 나눈 것이다. 경로 청크가 준 5건(`2022년 국립국어원 업무계획` 56 → 51, 2분기 해외직접투자 보도자료의 hwpx 변환본, `issue6132`, `kr_156369057`, `kr_156489681`)은 모두 청크 수가 같은 만큼 줄어든 문서이고, 경로가 없는 청크 수는 그대로다. 청크가 준 나머지 한 건 `sample_hwp__distribution`은 경로 청크가 0에서 2로 늘었다. 경로가 맞는지는 weakhead8 4.4절의 판정(경로가 바뀐 청크 1,469개 가운데 맞음 1,228, 1c41354에서 맞던 것이 틀린 조상을 받음 136)을 따르고 이 노드에서 다시 판정하지 않았다. 80.0%는 경로가 채워진 비율이고 맞는 비율이 아니다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together8-ee367f3`(같은 명령으로 `-r2`, `-r3`도 측정, 18:27~18:31, 시작 부하 1.0~1.5)

| 척도 | 기준 | together7 1·2·3회 | 이 노드 1·2·3회 |
|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.118 · 0.116 · 0.117초 | 0.118 · 0.120 · 0.119초 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.125 · 0.133 · 0.133초 | 0.142 · 0.134 · 0.118초 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.0480 · 0.0530 · 0.0471초 | 0.0564 · 0.0527 · 0.0532초 |

세 값 모두 기준 안이고 together7과 범위가 겹친다. 값은 각 `perf.json`의 `TH-51.value`, `TH-53.move_p95`, `TH-53.render_p95`다. 이번 묶음은 뷰어와 쪽 보기 생성 코드를 바꾸지 않았다.

### big_file 그리기 시간

명령: H1 목록에서 big_file 한 줄만 둔 목록 `big.csv`를 측정 사본의 `corpus/manifest`에 두고(저장소에는 넣지 않음) `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus big --engine docengine --jobs 1 --out data/bench/big-together8-ee367f3-1`(같은 명령으로 `-2`).

| 실행 | 시작 부하 | 그리기 시간(`render_seconds`) |
|---|---|---|
| together7 단독 1·2회 | 1.02 · 1.00 | 78.3 · 78.5초 |
| together7 H1 실행 안 | - | 77.9초 |
| 이 노드 단독 1·2회 | 1.03 · 1.00 | 78.5 · 78.2초 |
| 이 노드 H1 실행 안 | - | 78.5초 |

채점 값은 H1 실행과 같다(두 실행 모두 통과 1). 처리 시간 상한(240초)까지 여유는 160초 안팎이다.

### 파싱 품질 parse-gold(PQ-01~05)

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together8-ee367f3`(18:39~18:49, 10분 18초, 시작 부하 1.00). 정답은 위 「parse-gold 정답 폴더」에서 다시 만든 369건이다.

| 형식·묶음 | 문서(엔진 실패) | PQ-01 제목 F1(글) | PQ-02 제목 F1(글·단계) | PQ-03 표 칸 일치 | PQ-03s | PQ-04 글자 재현 | PQ-05 읽는 차례 |
|---|---:|---|---|---|---|---|---|
| docx | 73(0) | 0.9948 | 0.9948 | 1.0000 | 1.0000 | 0.999994 | 1.0000 |
| pptx | 73(1) | 0.9515 | 0.9515 | 1.0000 | 1.0000 | 0.9419 | 0.9962 |
| xlsx | 24(0) | 값 없음(정답 제목 0) | 값 없음 | 0.9709 | 0.9793 | 1.0000 | 1.0000 |
| hwpx | 143(0) | 0.8778 | 0.8281 | 0.9977 | 0.9977 | 0.999886 | 1.0000 |
| 이미지 영어(`image:odl`) | 30(0) | 0.7368 | 0.6842 | 0.7169 | 0.8019 | 0.9665 | 0.9718 |
| 이미지 한국어(`image:ko`) | 26(0) | 0.3478 | 0.0870 | 0.3042 | 0.3868 | 0.9722 | 0.9935 |
| 이미지 전체 | 56(0) | 0.4444 | 0.2353 | 0.4259 | 0.5093 | 0.9680 | 0.9855 |

근거는 `data/bench/pq-together8-ee367f3/report.json`의 `formats`와 `groups`다(`data/bench/together8/pq-table.out`).

노드 측정과의 문서 단위 대조(`data/bench/together8/pq-compare.out`, together7의 `pq_compare.py` 사본): 이미지 56건(영어 30, 한국어 26)은 imgcol8 최종 실행(`pq-imgcol8-8caa0bd`)과, hwpx 143건은 weakhead8 최종 실행(`pq-e460ac9`)과, docx·pptx·xlsx 170건은 together7(`pq-together7-23cefda`)과 형식별 값과 문서 채점 값(처리 시간 제외)이 모두 같다. 검사불가는 형식마다 0건이다. pptx 엔진 실패 1건은 together7과 같은 매크로 포함 pptx(`keyframes.pptx`)의 형식 판별 거부다.

together7과의 비교:

| 형식·묶음 | together7 | 이 노드 | 판단 |
|---|---|---|---|
| docx·pptx·xlsx | 위 표와 같음 | 같음 | 문서 170건의 채점 값도 같다 |
| hwpx PQ-01 / PQ-02 | 0.6878 / 0.6825 | 0.8778 / 0.8281 | weakhead8 규칙 A·B의 값이다. PQ-03·04·05는 같다 |
| 이미지 영어 30건 PQ-01 / PQ-03 / PQ-04 / PQ-05 | 0.7027 / 0.6791 / 0.9084 / 0.9548 | 0.7368 / 0.7169 / 0.9665 / 0.9718 | imgcol8이 보고한 변화다. 낮아진 값은 없다 |
| 이미지 한국어 26건 PQ-01 / PQ-03 / PQ-04 / PQ-05 | 0.3333 / 0.2937 / 0.9674 / 0.9935 | 0.3478 / 0.3042 / 0.9722 / 0.9935 | imgcol8의 엔진 변화와 정답 수정(`kr_156369049`)이 섞인 값이다(imgcol8.md 4.2절) |

참고 목표(TH-23 제목 F1 docx·hwpx ≥ 0.90 등)는 parse-gold가 대리 측정이라 판정하지 않는다(parsegold6.md 4.2절).

### 엔진 제목 선택지 H1 545건(`DOCPARSE_ENGINE_HEADINGS`)

명령: `PYTHONPATH=<측정 사본>/src:<측정 사본>/tests/acceptance:<측정 사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together8/measure8.py h1 off,on data/bench/together8/h1-ee367f3-2.jsonl 3`(18:59~19:16, 작업자 3개, 16분 49초)과 같은 스크립트의 `c13`(회사 표본 13건, 18:55~18:59). `measure8.py`는 headopt8의 측정 스크립트 사본이고, 문서마다 끔과 켬으로 `build_document`·`read_table_grid`·`chunk_document`를 돌려 제목·절 경로·글자 보존을 세고 각 출력 repr의 sha256 네 가지(문서, 청크, plain 청크, 표 격자)를 적는다. 합계는 headopt8의 `summary8.py` 사본(`data/bench/together8/h1-summary-vs-together7.txt`, `c13-summary-vs-together7.txt`), 뒤집힘은 headopt8의 `inversions.py` 사본(`inversions-h1-ee367f3.txt`, `inversions-c13-ee367f3.txt`)으로 냈다. 기준은 together7(`h1-23cefda.jsonl`), headopt8(`h1-30d248a.jsonl`), weakhead8(`h1compat-e460ac9.jsonl`)의 측정이다.

| 값(H1 545건 합계) | together7 끔 / 켬 | headopt8 켬(30d248a) | weakhead8 켬(e460ac9) | 이 노드 끔 / 켬 |
|---|---|---|---|---|
| 끔 해시 네 가지가 together7과 같은 문서 | - | 545/545 | 545/545 | 545/545 |
| 제목 | 5,775 / 6,332 | 6,301 | 6,596 | 5,775 / 6,561 |
| 더한 제목 / 더한 문서 | - / 557 / 126 | 526 / 124 | - | - / 786 / 133 |
| 절 경로가 있는 청크 / 청크 | 5,032 / 7,284(69.08%) / 5,938 / 7,362(80.66%) | 5,936 / 7,360(80.65%) | 5,967 / 7,364(81.03%) | 5,032 / 7,284(69.08%) / 5,965 / 7,362(81.02%) |
| 절 경로가 있는 요소 / 요소 | 32,003 / 49,573(64.56%) / 37,672 / 49,574 | 37,651 / 49,574 | - | 32,003 / 49,573(64.56%) / 37,983 / 49,574(76.62%) |
| 단계 뒤집힘(더한 제목 바로 다음 요소가 더 얕은 docparse 제목) | - / 60 | 0 | - | - / 0 |
| 글자 보존 문서 | 543 / 543 | 543 | 543 | 543 / 543 |
| 켬에서 빠진 끔 제목이 있는 문서 | 0 | 0 | 0 | 0 |

- 끔: 545건 모두 해시 네 가지가 together7과 같다. weakhead8의 `_okf.py` 고침 뒤에도 끔 출력은 together7과 바이트로 같다.
- 켬: 더한 제목의 단계는 1단계 205, 2단계 377, 3단계 128, 4단계 66, 5단계 3, 6단계 7개다. 뒤집힘은 0건이고, 더한 제목 바로 다음 요소가 같은 단계 docparse 제목인 경우는 64건(headopt8 62건)이다. 40자 넘게 더한 제목은 `inversions.py`의 셈(앞 공백 포함)으로 18개(headopt8 15개)다.
- 켬 제목이 headopt8 측정보다 260개 많고 weakhead8 측정보다 35개 적다. 차이는 맞물림 2절대로 두 노드가 바꾼 문서의 합집합(45건)에서만 났다. 켬의 경로 청크 비율 81.02%는 두 노드 값 사이에 있다.
- 회사 표본 13건: 끔 해시가 13건 모두 together7과 같다. 켬은 제목 889 → 959, 경로 청크 987/1,051, 글자 보존 13건이고, headopt8 측정(30d248a)과 같은 값이다. 뒤집힘은 0건이다.
- 처음 실행(`h1-ee367f3.jsonl`, `c13-ee367f3.jsonl`)은 맞물림 5절의 까닭으로 모든 문서가 오류였고 쓰지 않았다.

검토 화면의 OKF 탭도 같은 값을 따른다. 검토 서버가 파일마다 부르는 `docengine.review.convert_file`의 OKF JSON에서 제목 요소를 뽑아 `build_document`의 제목 목록과 맞댔다(`data/bench/together8/okf_tab-ee367f3.out`, together7의 `okf_tab.py` 사본).

| 문서(H1 말뭉치) | 끔: `build_document` / OKF 탭 | 켬: `build_document` / OKF 탭 | 두 목록이 같음 |
|---|---:|---:|---|
| `basicsReport.hwp` | 0 / 0 | 1 / 1 | 끔·켬 모두 같음 |
| `oss/rhwp/kps-ai.hwp` | 61 / 61 | 97 / 97 | 끔·켬 모두 같음 |
| `public/kr_156369128_189359172.hwp` | 0 / 0 | 1 / 1 | 끔·켬 모두 같음 |
| `oss/rhwp/KTX.hwp` | 30 / 30 | 39 / 39 | 끔·켬 모두 같음 |

끔 값은 together7과 같다. 켬의 kps-ai 98 → 97은 headopt8 규칙이 바꾼 문서(H1 켬 22건)에, KTX 36 → 39는 weakhead8 규칙 A가 제목 셋을 더한 문서(weakhead8.md 4.3절)에 든다.

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋(ee367f3) | 근거 |
|---|---|---|---|
| cleanup8 | Python 3.13에서 계약 시험 결함 0 | (가) 3.13 전체 pytest 실패 0(계약 시험 두 파일 포함). `tools/check_compat.py names`는 3.12·3.13 모두 통과 31·결함 0, `signatures --reference-json <계약 JSON>`은 3.12·3.13 모두 통과 30·결함 0·검사불가 0 | `data/bench/pytest-a-313.out`, `data/bench/together8/check-compat-py312.out`·`check-compat-py313.out` |
| imgcol8 | parse-gold 이미지 영어 PQ-01 0.737·PQ-03 0.717, 한국어 0.348·0.304 | 0.736842, 0.71685, 0.347826, 0.304155. 문서 56건 채점 값 모두 같음 | `pq-together8-ee367f3/report.json`의 `groups.image:odl`·`groups.image:ko` |
| imgcol8 | 정답 해시(이미지 PNG·정답 112개), 목록 369행 | 112개 모두 같음, `fetch_corpus --verify` 일치 369 | 위 「parse-gold 정답 폴더」 |
| imgcol8(선택) | 세 번째 표본 밖 세트 45장의 출력 | 저장한 OCR 줄로 이미지 엔진을 돌린 출력과 분류 결과가 imgcol8 최종(8caa0bd)과 바이트로 같음. 판정 값(본문 줄 제목·가짜 표)은 imgcol8.md 4.1절 그대로다 | `data/bench/together8/third-ee367f3.json`·`.cls`(imgcol8의 `run_engine.py`·`classify.py`, 자료는 imgcol8 worktree에서 읽기만 함) |
| weakhead8 | hwpx PQ-01 0.878 | 0.877828. 문서 143건 채점 값 모두 같음 | 같은 보고서의 `formats.hwpx` |
| weakhead8 | H1 엔진 채점 불변 | 문서 548건의 채점 값·결과 파일·임계값·잉크 값이 together7과 같음 | 위 「H1 548건」 |
| headopt8 | 끔 출력이 together7과 바이트로 같음, 켬 뒤집힘 0 | 끔 545/545·회사 표본 13/13 같음, 켬 뒤집힘 0 | 위 「엔진 제목 선택지 H1 545건」 |
| 검토 화면 | 7형식과 깨진 파일에서 열리고 외부 요청·콘솔 오류 0 | 아래 표와 같이 모두 열림. 요청 145건 가운데 바깥 요청 0건, 콘솔 오류 0건 | `data/bench/together8/review-ee367f3/summary.json`(`files`·`requests`·`outside_requests`·`console_errors`) |

검토 화면은 together7의 캡처 스크립트 사본(`capture.py`)으로 `docengine review <폴더> --port 8737`을 띄우고 headless chromium(1680×1000)으로 파일을 차례로 골라 찍었다. 표본은 together7과 같은 파일이다. 오피스 쪽 보기는 `DOCENGINE_SOFFICE_COMMAND`에 점수판 기본 Docker 명령을, 이미지 OCR은 `DOCENGINE_OCR_MODEL_DIR`에 OCR 모델 폴더를 주었다(18:55, `data/bench/review-ee367f3.out`).

| 파일 | 형식 | 쪽 | 변환 시간(초) | 결과 | 캡처 |
|---|---|---:|---:|---|---|
| `hwp/kr_156369128_189359172.hwp` | hwp5 | 3 | 0.808 | 쪽 보기 | 탭 넷(`hwp-markdown.png` 등) |
| `hwp/kps-ai.hwp` | hwp5 | 77 | 5.254 | 쪽 보기, OKF 탭 | `kps-ai-okf.png` |
| `hwp/multicolumns.hwpx` | hwpx | 0 | 0.242 | 흐름 보기 | `hwpx-okf.png` |
| `office/govuk__TN184.docx` | docx | 2 | 1.231 | 쪽 보기(LibreOffice), 청크 탭 | `docx-chunks.png` |
| `office/tdf134862.pptx` | pptx | 1 | 1.102 | 쪽 보기(LibreOffice) | `pptx-okf.png` |
| `office/FormatKM.xlsx` | xlsx | 0 | 0.253 | 시트 흐름 보기 | `xlsx-markdown.png` |
| `other/tac-case-002.pdf` | pdf | 1 | 0.246 | 쪽 보기 | `pdf-okf.png` |
| `other/hankom2.png` | image | 1 | 0.445 | 쪽 보기(OCR) | `png-markdown.png` |
| `other/ko-kr_156369128-p1.png`(parse-gold 한국어 이미지) | image | 1 | 1.676 | 쪽 보기(OCR), OKF 탭에 1·2단계 제목 | `png-ko-okf.png` |
| `other/odl-01030000000001.png`(parse-gold 영어 이미지) | image | 1 | 1.875 | 쪽 보기(OCR), OKF 탭 | `png-en-okf.png` |
| `other/broken.docx` | - | - | 0.0 | `CORRUPT` | `error-markdown.png` |

## 공개 저장소 점검

`git diff 1c41354..HEAD`의 추가 줄 전체(이 문서와 README 포함)와 `git log 1c41354..HEAD`의 커밋 메시지를 측정용 스크립트(together7의 `public_check.py` 사본, 저장소에 넣지 않음)로 검사했다. 회사 자료는 회사 대조 자료 폴더 세 곳의 파일 여덟 개이고, 공백을 하나로 줄인 글에서 32자 창마다 같은 문자열을 찾았다. 기록 커밋(773702f)을 넣은 뒤 HEAD 기준으로 돌린 결과(추가 줄 3,120줄, 커밋 메시지 363줄)를 적는다(`data/bench/together8/public-check-head.json`). 아래 표를 넣은 커밋(20e9252) 뒤 같은 검사를 다시 돌렸을 때 새로 걸린 줄은 표 자신의 행 셋(겹친 조각을 나열한 행, 사내 경로·절대 경로 검사 항목의 이름을 적은 행)뿐이었다(`public-check-head2.json`).

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 겹친 줄 13줄, 회사 문장은 0곳이다. 겹친 조각은 1c41354에도 있던 이 저장소의 명령·이름이다: 설치 명령 `uv sync --all-extras --python 3.12`(cleanup8.md, weakhead8.md, 이 문서), 계약 추출 도구 `tools/extract_docparse_contract.py`와 계약 시험 파일 이름 `test_req_cmp_002_contract_signatures.py`·`test_req_cmp_001_compat_package.py`(cleanup8.md, headopt8.md), 시험 경로 앞부분 `tests/acceptance/test_req_mod_00`(이 문서), 형 표기 조각 `(elements: list[Element]) -> list[`(imgcol8 시험), H1 목록의 공개 문서 파일 이름(weakhead8.md), 호환 계층 로거 이름 `docparse.extractors.hwp.extract`(headopt8 커밋 메시지) |
| 사내 경로(`backend/`로 시작) | 0줄 |
| 사내 저장소 커밋 값 | 0줄. 회사 자료에 나오는 16진 값과 같은 값이 추가 줄과 커밋 메시지에 없다 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | 0줄. `/home/`이 든 줄은 4줄인데, 셋은 검사 항목 이름(「`/home/`으로 시작」)을 적은 줄(cleanup8.md 둘, weakhead8.md 하나)이고 하나는 LibreOffice 컨테이너 안의 프로필 경로 `file:///home/lo/...`를 설명한 줄(cleanup8.md)이다 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개이고(`git diff --numstat`), `.py`·`.md`가 아닌 바뀐 파일은 `corpus/manifest/parse-gold.csv`(목록, imgcol8의 정답 해시 한 행과 hwp-rs 출처 두 행)와 `tools/m0/run_cpu_models.sh`(cleanup8의 경로 기본값)뿐이다. 목록 369행은 모두 `source`(받은 주소)와 `license_or_terms`가 채워져 있다 |

## 범위 밖 영향

- 뷰어 인수 시험(`npm --prefix viewer run test:acceptance`)은 cleanup8 뒤로 `REA_HWP_CORPUS`가 없으면 20건 모두 준비 단계에서 실패한다. 전체 pytest와 달리 사유를 밝히고 건너뛰지 않는다. README 「시험」 절은 이 변수를 뷰어 시험의 조건으로 적지 않는다. 이 노드의 범위(README 「지금 수준」)가 아니라서 고치지 않았다.
- 지난 노드의 측정 스크립트를 그대로 쓰려면 측정 사본에 `data` 링크를 두고, 시험 도우미를 부르는 스크립트는 사본의 `tests`를 `PYTHONPATH`에 넣고 `REA_HWP_CORPUS`를 줘야 한다(맞물림 5절).
- 호환 계층 켬에서 headopt8의 40자 규칙이 weakhead8의 새 엔진 제목 가운데 40자 넘는 맞는 제목(`eq-01` 등)을 올리지 않는다(맞물림 2절). 켬은 기본값이 아니고, 끔 출력은 바뀌지 않는다.

## 남은 것

- 흔들리는 오피스 문서 셋(`numfmt.pptx`, `customIndexedColors.xlsx`, `56644.xlsx`) 가운데 `numfmt.pptx`만 together7 사본과 번갈아 다시 채점했다. 나머지 둘은 값이 오른 쪽이라 다시 채점하지 않았다.
- md 본문 보존 측정에서 경로가 바뀐 청크의 맞고 틀림은 이 노드에서 다시 판정하지 않았다. weakhead8 4.4절의 판정(1,469개 가운데 나빠짐 136)이 그대로라고 보는 근거는 weakhead8 뒤로 hwp 엔진을 바꾼 노드가 없다는 것뿐이다.
- 측정 스크립트(`compare_bench.py`, `odl_run.py`, `md_fidelity.py`, `measure8.py`, `summary8.py`, `inversions.py`, `office_table.py`, `pq_compare.py`, `okf_tab.py`, `capture.py`, `public_check.py`, 이 노드가 새로 쓴 `chunk_paths_diff.py`·`on_compare.py`·`on_sets.py`)는 저장소에 넣지 않았다. 지난 노드의 스크립트는 노드 worktree에서 찾아 경로만 바꿔 썼다.
- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. 엔진 제목 선택지는 기본값이 꺼짐이고 끈 출력이 together7과 같으므로, 회사 쪽 확인 항목은 headopt8.md와 `docs/compat/mapping.md`에 적힌 대로 남아 있다.
