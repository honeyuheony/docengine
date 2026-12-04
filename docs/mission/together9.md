# mission-14 together9 노드: 아홉 번째 묶음을 합친 커밋의 시험·재측정

`mission/together9`는 51650cc(여덟 번째 묶음까지 합친 커밋에 기록과 README 시험 절 한 줄을 더한 커밋)에서 갈라진 브랜치다. 여기에 아홉 번째 묶음의 노드 두 브랜치를 `git merge --no-ff`로 합쳤다. 두 노드는 모두 docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)만 바꿨고, docengine 엔진은 바꾸지 않았다.

- viewpath9: agent-w가 저장해 둔 rea 서식(`build_rea_layout`이 만든 형식 2 dict)을 쪽 HTML로 내는 `render_rea_page_html`을 고쳤다. 쪽 div가 `<div data-page="N"`으로 시작하고, 저장된 서식의 `format` 키가 2가 아니면 `VersionMismatchError`를 낸다. `docparse_version`은 비교하지 않는다.
- compatfix9: `importlib.metadata.version("docparse")`와 rea 서식의 `docparse_version`이 docparse와 같은 `0.4.0`을 내고, docengine 판은 새 함수 `docparse.engine_version()`으로 얻는다. 읽지 못한 `.pdf`·`.pptx`·`.xlsx` 파일은 `FormatNotInstalledError`를 낸다(agent-w는 이를 부품 없음 사유로 옮긴다). 표 칸 줄마다 빈칸·U+00A0·U+3000 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷는다(공백 글자뿐인 문단은 빈 줄로 둔다).

합칠 때 글 충돌은 compatfix9를 합칠 때 `docs/compat/mapping.md`의 「5차 대조 뒤」 확인 목록 자리에서 났다. 두 노드가 같은 자리에 각자 절을 더했고, 두 절을 모두 살렸다. 코드가 맞닿는 곳은 rea 서식의 판 문자열과 format 검사 한 곳이고, 합친 코드에서 기대대로 맞물렸다. 합친 커밋 뒤에는 이 기록과 README를 더했고, 공개 저장소 점검에서 찾은 회사 쪽 내부 이름을 시험 함수 이름·독스트링·문서에서 뺐다(아래 「공개 저장소 점검」). 측정 값은 합친 커밋 0bbf869에서 쟀고, 이름을 뺀 뒤의 코드는 전체 pytest로 다시 확인했다.

측정은 합친 커밋 0bbf869를 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 호환 계층의 필드별 비교에는 출발 커밋 51650cc의 사본도 같은 방법으로 풀어 썼다. 51650cc와 together8이 잰 ee367f3은 `src`가 같다. 전체 pytest는 0bbf869 작업 폴더에서 돌렸다. 측정 자료는 저장소에 넣지 않는 `data/bench/together9/`과 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/viewpath9`(7ebfe0e) | 7e9ed54 | 없음 |
| 2 | `mission/compatfix9`(4d26b1d) | 0bbf869 | `docs/compat/mapping.md`의 「5차 대조 뒤」 확인 목록 절 |

두 브랜치의 끝 커밋이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. 두 브랜치가 함께 바꾼 파일은 `docs/compat/mapping.md` 하나다.

## 맞물림 정리

### 1. mapping.md 확인 목록(viewpath9, compatfix9)

viewpath9는 「5차 대조 뒤 서식 보기 경로」(비교 방식, 오류 인자 값, 쪽 div 속성 구성, 시험이 만드는 다른 형식 서식의 값) 네 항목을, compatfix9는 「5차 대조 뒤 남은 항목」(칸 줄 공백, 열린 변 값, 문맥 수, 추출기 바꿔 끼우기, 참고 문서 사유, `parser_version`) 여섯 항목을 같은 자리에 더했다. 합친 문서는 viewpath9 절 다음에 compatfix9 절을 잇는다. viewpath9 절 첫 문단은 「3차 대조 뒤 남은 항목」 7번과 10번 가운데 서식 보기에 관한 것을 이 절로 옮긴다고 적고, compatfix9는 같은 10번의 글을 `parser_version` 결정으로 고쳤다. 두 고침은 10번의 다른 부분(서식 보기 쪽 판 비교, `parser_version` 값)을 말하므로 서로 어긋나지 않는다.

### 2. rea 서식 판 문자열과 format 검사(viewpath9의 `render_rea.py`, compatfix9의 `_distribution.py`)

viewpath9는 예전 docparse가 만든 서식도 agent-w가 그대로 내야 한다는 회사 대조 기록을 근거로 `docparse_version`을 비교하지 않고 `format` 키만 본다. compatfix9로 `build_rea_layout`이 적는 `docparse_version`이 `1.0.0.dev0+docengine.<판>`에서 `0.4.0`으로 바뀌었다. 두 변경이 만나는 경우를 합친 측정 사본에서 말뭉치 d01(`143E433F503322BD33.hwp`)로 만든 서식으로 확인했다(`data/bench/together9/interplay.py`, 출력 `interplay-0bbf869.out`).

| 경우 | 결과 |
|---|---|
| 새로 만든 서식 | `format` 2, `docparse_version` `0.4.0`. 쪽 HTML 표지 `<div data-page="1"`이 쪽 수(1)만큼 있다 |
| 같은 판(`0.4.0`)이고 `format`이 1·3 | `VersionMismatchError(found=1 또는 3, minimum="2")` |
| 같은 판이고 `format`이 문자열 `"2"` | `VersionMismatchError(found="2")`. 비교가 `!=`라 형까지 본다. JSON으로 저장했다 읽은 서식은 정수 2이므로 agent-w 경로에는 걸리지 않는다(추론) |
| `docparse_version`이 compatfix9 전 값(`1.0.0.dev0+docengine.0.1.0`)이나 `0.3.0`이고 `format` 2 | 쪽 HTML을 내고, 지금 서식으로 낸 HTML과 같다 |
| `format` 키가 없음 | 쪽 HTML을 낸다(viewpath9가 기존 시험 때문에 남긴 동작) |

viewpath9가 `tests/acceptance/test_req_cmp_005_rea_page_html.py`에 더한 시험 가운데 옛 판 서식 시험은 판 `0.3.0`, 다른 형식 거절 시험은 판 `0.4.0`(시험 도우미의 기본값)으로 이 두 경우를 이미 덮고, 합친 커밋에서 통과했다. 고칠 것은 없었다.

### 3. 시험 수집 목록

커밋마다 시험 수집 목록(`pytest --collect-only`)을 뽑아 together8의 ee367f3 목록(2,883건, 51650cc와 시험이 같음)과 맞댔다(`data/bench/together9/collect/`). 합친 커밋이 더한 시험 21건은 viewpath9가 더한 5건과 compatfix9가 더한 16건의 합집합과 같고, 빠진 시험은 세 커밋 모두 0건이다. 그래서 합친 커밋의 시험은 2,904건이다.

### 고친 것

합친 동작은 고친 것이 없다. 공개 저장소 점검 뒤 지휘자 승인을 받아 시험 함수 이름 셋과 독스트링 하나, 문서의 이름을 바꿨다(아래 「공개 저장소 점검」). 기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive 0bbf869 src corpus docs/spec tools tests`를 `data/bench/src-0bbf869`에, 같은 방법으로 51650cc를 `data/bench/src-51650cc`에 풀고, `viewer`는 작업 폴더의 빌드를, `data`는 이 worktree의 `data`를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록의 `DOCENGINE` 줄로 확인했다 |
| rea-hwp | 0.2.22(공개 저장소 커밋 b81523f, together8과 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| 차례 | 시험과 측정을 대기열 스크립트 둘(`data/bench/queue.sh`, `queue2.sh`)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하를 `data/bench/<이름>.start`·`.end`에 남겼다. 측정 시작 때 1분 부하는 1.0~1.7이었다 |

## 시험(c1)

시험 환경 변수는 together8과 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js>`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,904 통과, 실패 0, 건너뜀 0(32분 21초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,246 통과, 실패 0, 건너뜀 658(말뭉치 647, LibreOffice 8, 계약 JSON 2, KaTeX 1)(15분 3초) | `REA_HWP_CORPUS=<없는 폴더> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 353개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 150개 파일 문제 없음 | `uv run mypy src` |

- 시험 수는 맞물림 3절대로 두 노드의 시험을 모두 담는다.
- (나)의 말뭉치 건너뜀은 together8의 643건에서 647건으로 4건 늘었다. 이번 묶음이 더한 시험 21건 가운데 말뭉치 문서를 읽는 시험이다. LibreOffice 8건(명령 변수 7, 이미지 변수 1), 계약 JSON 2건, KaTeX 1건은 together8과 같다.
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together8에도 같은 경고가 있었다.
- 출력은 `data/bench/pytest-a-312.out`, `pytest-b.out`, `viewer-acceptance.out`, `lint.out`에 있다.
- 공개 저장소 점검으로 시험 함수 이름과 독스트링을 바꾼 뒤 7a28e8b에서 (가)를 다시 돌려 2,904 통과, 실패 0, 건너뜀 0이었다(32분 18초, `data/bench/pytest-a-312-7a28e8b.out`). 이름을 바꾼 두 시험 파일은 커밋 전에 따로 돌려 5건과 26건 모두 통과했다.

## 재측정(c2)

이번 묶음은 엔진을 바꾸지 않았으므로 엔진 쪽 값(H1·오피스·ODL·md 본문 보존·parse-gold)은 together8과 같아야 한다. 호환 계층에서 바뀔 것으로 예상한 필드는 쪽 HTML 표지(viewpath9), rea 서식 판 문자열(compatfix9), 칸 글 공백과 그 글에서 파생하는 값(선 없는 행을 편 문단 글, 그 문단이 제목일 때의 제목 글과 뒤 요소의 `section_path`, 청크 글·경계·글자 수와 청크 `section_path`)이다(compatfix9).

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together9-0bbf869`(09:26~09:47, 21분 12초, 시작 부하 1.71). OCR 모델 변수는 주지 않았다(together8과 같음).

| 척도 | together8(ee367f3) | 이 노드 | 분자/분모 |
|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | 4,909,959/4,942,005 |
| TH-11 | 99.042% | 99.042% | 5,700,070/5,755,217 |
| TH-13 | 97.2495131 | 97.2495131 | - |
| TH-14 | 0.054711 | 0.054711 | 목표 1.0 이하 |
| TH-15 | 65/65 | 65/65 | - |
| TH-18(gzip, viewer.js / 뷰어 화면) | 1,135 / 5,955바이트 | 1,135 / 5,955 | 상한 30KB / 300KB |
| TH-42 | 99.99924%, 미달 | 같음 | 5,401,268/5,401,309 |
| TH-44 | 99.113% | 99.113% | 5,252/5,299 |

문서 548건의 채점 값(`documents`에서 처리 시간·결과 파일 이름을 뺌), 결과 파일 548개(`results/*.json`에서 그리기 시간과 엔진 표시를 뺌), 임계값 판정 전체(`thresholds`), 잉크 값(`ink`)이 together8과 모두 같다(`data/bench/together9/h1-compare.out`: `score_diff 0`, `result_diff 0`, `ink_same True`, together8의 비교 스크립트 `compare_bench.py` 사본, 임계값은 `report.json`의 `thresholds`를 따로 맞댐). big_file(16,384쪽)은 이 실행 안에서 그리기 78.6초였다(together8 78.5초, 결과 파일의 `render_seconds`).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together9-0bbf869`(09:47~10:04, 17분 14초, 시작 부하 1.27). `govuk__UKGT_1.27.docx`(1,867쪽)가 시간 상한에 걸리지 않고 그려졌으므로(201.6초) 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

| 척도 | 몫 | together8(ee367f3) | 이 노드 | 기준 |
|---|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 85/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 24/37 / 29/37 | 24/37 / 29/37 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | ≥ 95% |
| TH-12 | docx 글자 원점 일치 | 1,523,542/5,883,706 | 1,523,542 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 129/1,391 | **119/1,391** | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,314/3,699 | 1,314/3,699 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 47/61 | 48/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,399,286/5,486,854 | **5,399,278** | - |
| TH-11 | 글줄 재현 | 1,525,008/6,159,627 | **1,524,998** | - |
| TH-13 | 잉크 F1 | 96.9533 | 96.9533 | - |
| TH-14 | 쪽 SVG와 쪽 HTML 잉크 F1 차 | 0.0138 | 0.0138 | ≤ 1.0 |
| TH-15 | 복사 글이 맞은 쪽 | 49/49 | 49/49 | - |
| TH-42 | | 5,399,720/5,419,974 | 5,399,712/5,419,955 | - |
| TH-44 | | 619/929 | **618/929** | - |

굵게 쓴 값은 together8보다 낮은 값이다. xlsx 격자 보기 몫(TH-07 표시 문자열)은 이번에 다시 재지 않았다. 척도 값은 `data/bench/together9/office-table.out`에 두 보고서를 나란히 뽑아 두었다.

문서 단위 대조(`data/bench/together9/office-vs-together8.out`): together8과 채점 값이 다른 문서는 둘이고, 결과 파일이 다른 문서는 이 둘과 `56644.xlsx`(쪽 글만 다르고 채점 값은 같음)다. 셋 모두 지난 기록에서 흔들리는 문서로 표시한 문서다. 이번 묶음은 오피스 쪽 코드를 바꾸지 않았다(`git diff --stat 51650cc 0bbf869 -- src`가 `src/docparse` 여섯 파일만 보임).

| 문서 | 다른 값(together8 → 이 노드) | 판단 |
|---|---|---|
| `numfmt.pptx` | `origin` 17 → 7/90, `order_recall` 51 → 44/76, `glyph_map` 8/19 → 0/0, 구절 적중 1 → 0/1, 쪽 나눔 2 → 3/9 | **흔들리는 문서로 따로 표시한다.** 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라진다(together5.md, together8.md). 같은 시간대에 합친 사본과 51650cc 사본(엔진 소스가 together8과 같음)을 번갈아 두 번씩 채점하니 `origin`이 합친 사본 5·6, 51650cc 사본 5·5였고 `glyph_map`은 네 번 모두 0/0이었다(`data/bench/together9/flaky-alternate.out`). 같은 소스도 오늘은 together8 날의 값을 내지 않으므로 코드 차이로 보지 않는다. TH-12 pptx·TH-10·TH-11·TH-42·TH-44의 차이가 이 문서와 아래 문서에서 왔다 |
| `customIndexedColors.xlsx` | `order_recall` 16 → 15/39 | 흔들리는 문서(viewer5.md, together5.md, together8.md). 같은 교차 채점에서 합친 사본 15·15, 51650cc 사본 15·16이었다 |

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together9/odl_run.py run --out data/bench/odl-together9-0bbf869`(10:04~10:05, 변환 52.9초). `odl_run.py`는 together8이 쓴 측정 스크립트의 사본이고 저장소에 없다.

| 척도 | together8 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 0.821198 / 0.830575 |
| NID | 0.946488 | 0.946488 |
| 제목 MHS | 0.810500 | 0.810500 |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together8과 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간(52.8초 → 52.9초) 말고 모두 같다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together9/md_fidelity.py data/bench/together9/md-bad-0bbf869.json data/bench/together9/chunk-paths-0bbf869.jsonl`(10:05~10:13, 8분 14초). together8의 `md_fidelity.py` 사본에서 측정 사본 경로 한 줄만 바꿨다.

| 척도 | together8 | 이 노드 |
|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 |
| 누락 | 40 | 40 |
| 초과(중복) | 448 | 448 |
| 불일치 문서 | 23 | 23 |
| 청크(기본 설정) / 1,200자 초과 / 스키마 오류 / 상자 없는 청크 | 10,349 / 0 / 0 / 0 | 10,349 / 0 / 0 / 0 |
| 절 경로가 채워진 청크(기본 설정) | 8,279(80.0%) | 8,279(80.0%) |

문서별 누락·초과 기록 파일과 문서별 청크·절 경로 수 파일이 together8(`md-bad-ee367f3.json`, `chunk-paths-ee367f3.jsonl`)과 바이트까지 같다. 이 측정은 docengine 청크를 쓰므로 호환 계층의 칸 공백 변경이 닿지 않는다.

### 파싱 품질 parse-gold(PQ-01~05)

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않는다. 이 worktree의 `data/bench/parse-gold`를 실제 폴더로 만들고 `inputs`만 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다. `uv run python tools/parse_gold build --root data`(28초)는 문서 369건(docx 73, pptx 73, xlsx 24, hwpx 143, 이미지 56)을 썼고 읽지 못한 문서는 0건이다(`data/bench/gold-build.out`). 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았고(`git status`에 변경 없음), `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다(`data/bench/together9/gold-verify.out`). 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 together8과 모두 같다(`data/bench/together9/gold-together9.sha256`).

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together9-0bbf869`(10:14~10:24, 10분 23초, 시작 부하 1.06).

| 형식·묶음 | 문서(엔진 실패) | PQ-01 제목 F1(글) | PQ-02 제목 F1(글·단계) | PQ-03 표 칸 일치 | PQ-03s | PQ-04 글자 재현 | PQ-05 읽는 차례 |
|---|---:|---|---|---|---|---|---|
| docx | 73(0) | 0.9948 | 0.9948 | 1.0000 | 1.0000 | 0.999994 | 1.0000 |
| pptx | 73(1) | 0.9515 | 0.9515 | 1.0000 | 1.0000 | 0.9419 | 0.9962 |
| xlsx | 24(0) | 값 없음(정답 제목 0) | 값 없음 | 0.9709 | 0.9793 | 1.0000 | 1.0000 |
| hwpx | 143(0) | 0.8778 | 0.8281 | 0.9977 | 0.9977 | 0.999886 | 1.0000 |
| 이미지 영어(`image:odl`) | 30(0) | 0.7368 | 0.6842 | 0.7169 | 0.8019 | 0.9665 | 0.9718 |
| 이미지 한국어(`image:ko`) | 26(0) | 0.3478 | 0.0870 | 0.3042 | 0.3868 | 0.9722 | 0.9935 |

together8과의 문서 단위 대조(`data/bench/together9/pq-compare.out`, together8의 `pq_compare.py` 사본): 여섯 형식·묶음 모두 형식별 값이 같고, 문서 369건의 채점 값(처리 시간 제외)이 모두 같다. pptx 엔진 실패 1건은 together8과 같은 매크로 포함 pptx(`keyframes.pptx`)의 형식 판별 거부다.

### 호환 계층 끔·켬 H1 545건과 회사 표본 13건(`DOCPARSE_ENGINE_HEADINGS`)

명령: `PYTHONPATH=<측정 사본>/src:<측정 사본>/tests/acceptance:<측정 사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together9/measure8.py h1 off,on data/bench/together9/h1-0bbf869.jsonl 3`(10:29~10:46, 작업자 3개)과 같은 스크립트의 `c13`(회사 표본 13건, 10:24~10:29). `measure8.py`는 together8이 쓴 headopt8 측정 스크립트 사본이고, 문서마다 끔과 켬으로 `build_document`·`read_table_grid`·`chunk_document`를 돌려 제목·절 경로·글자 보존을 세고 출력 repr의 SHA-256 네 가지(문서, 청크, plain 청크, 표 격자)를 적는다. 합계는 `summary8.py` 사본(`h1-summary-vs-together8.txt`, `c13-summary-vs-together8.txt`), 뒤집힘은 `inversions.py` 사본(`inversions-h1-0bbf869.txt`, `inversions-c13-0bbf869.txt`), 필드별로 다른 문서는 이 노드의 `onoff_sets.py`(`h1-onoff-vs-together8.out`, `c13-onoff-vs-together8.out`)로 냈다. 기준은 together8의 측정(`h1-ee367f3-2.jsonl`, `c13-ee367f3-2.jsonl`)이다.

| 값(H1 545건 합계) | together8 끔 / 켬 | 이 노드 끔 / 켬 |
|---|---|---|
| 해시 네 가지가 together8과 같은 문서 | - | 343 / 343 |
| 제목 | 5,775 / 6,561 | 5,775 / 6,561 |
| 더한 제목 / 더한 문서 | - / 786 / 133 | - / 786 / 133 |
| 절 경로가 있는 청크 / 청크 | 5,032 / 7,284(69.08%) / 5,965 / 7,362(81.02%) | 5,031 / 7,282(69.09%) / 5,961 / 7,358(81.01%) |
| 절 경로가 있는 요소 / 요소 | 32,003 / 49,573 / 37,983 / 49,574 | 같음 |
| 단계 뒤집힘(더한 제목 바로 다음 요소가 더 얕은 docparse 제목) | - / 0 | - / 0 |
| 40자 넘게 더한 제목 / 더한 제목 바로 다음이 같은 단계 docparse 제목 | - / 18 / 64 | - / 18 / 64 |
| 글자 보존 문서 | 543 / 543 | 543 / 543 |
| 켬에서 빠진 끔 제목이 있는 문서 | 0 | 0 |

회사 표본 13건은 끔에서 해시가 다른 문서 12건, 제목 889개 그대로, 청크 1,042 → 1,041과 경로 청크 970 → 969이고, 켬에서 제목 959개 그대로, 경로 청크 987/1,051 → 986/1,050, 글자 보존 13건, 뒤집힘 0건이다.

#### 바뀐 필드

해시가 다른 문서는 끔·켬 모두 같은 202건(H1)과 12건(13건)이고, 켬에서만 다른 문서는 0건이다. 이 문서들에서 무엇이 바뀌었는지 필드별로 셌다. 기준 사본 51650cc로 같은 스크립트를 돌려 나온 해시가 together8 측정과 545/545건·13/13건 같음을 먼저 확인했다(`baseline-vs-together8.out`).

| 필드(H1 545건) | 항목 | together8 대비 바뀜 | 그 가운데 빈칸·U+00A0·U+3000 밖이 다름 / 탭이 다름 / 줄 수가 다름 |
|---|---:|---:|---|
| `read_table_grid` 칸 글 | 280,458 | 47,128 | 0 / 0 / 0 |
| 표 서식 `CellLook.text` | 280,458 | 47,128 | 0 / 0 / 0 |
| `build_document` 기본 출력 표 칸 글 | 270,021 | 45,724 | 0 / 0 / 0 |
| 표 밖 요소 글(선 없는 행을 편 문단) | 45,385 | 210 | 0 / 0 / 0 |
| 요소 `section_path` | 49,573 | 33 | 0 / 0 / 0 |

명령은 compatfix9의 `h1_cell_dump.py`·`h1_cell_compare.py` 사본이고, 기준은 compatfix9가 dff43a0(hwp 출력이 together8과 같은 커밋) 사본으로 뽑은 덤프다(`h1-cells-compare.out`). 합친 커밋의 덤프 545줄은 compatfix9 마지막 코드(d2595a0, 4d26b1d와 `src`가 같음)의 덤프와 바이트로 같다. 바뀐 값은 compatfix9 기록의 값(47,128 / 45,724 / 210 / 33)과 같다.

- 문서 출력과 표 격자: 글에서 공백 글자를 모두 걷은 구조의 해시(compatfix9의 `measure_c2.py` 사본)가 51650cc 사본과 끔·켬 모두 545/545건·13/13건 같다(`nows-compare.out`). 공백 밖 글자, 요소 수·종류, 제목 출처, 다른 필드는 바뀌지 않았다.
- 제목: 수와 출처 문단(`heading_sources`)은 끔·켬 모두 545건 같다. 제목 글이 다른 문서는 `issue4514__sample1-repro` 하나이고, 선 없는 행을 편 제목 「Ⅰ 개  요」가 「Ⅰ 개 요」가 된 것이다. 이 문서의 요소 `section_path` 33개가 같은 까닭으로 빈칸만 바뀌었다.
- 청크: 청크 해시가 다른 문서는 H1 54건·13건 가운데 7건이다. 하위 프로세스로 두 사본의 청크를 뽑아 비교했다(compatfix9의 `chunk_diff.py` 사본, `chunk-diff-*.jsonl`, 합계 `chunk-diff-summary.out`). 끔·켬, markdown·plain 모두 청크를 이은 글은 공백을 빼면 같다. 끔 markdown에서 54건 가운데 45건은 청크 수와 청크마다 공백을 뺀 글·절 경로·쪽이 같고, `issue4514__sample1-repro`는 절 경로의 제목 글 빈칸만 다르며, 나머지 8건은 칸 글이 짧아져 청크 경계가 옮겨졌다. 청크 수는 3,406 → 3,404(`2025 행정업무운영 편람(최종)`, `exam_eng` 두 문서), 경로 청크는 2,949 → 2,948이다. 54건 파일은 compatfix9의 `chunk-diff-h1.jsonl`과 문서마다 같다. 켬 markdown은 같은 54건에서 3,442 → 3,438, 경로 청크 3,291 → 3,287이고, 청크 수가 바뀐 문서는 끔의 둘에 `pr-1674`, `task2287__1342000_edu_curriculum_map`을 더한 넷이다. 켬은 엔진 제목을 더해 청크 경계가 끔과 달라서, 같은 칸 글 변화가 다른 문서에서 청크 수를 바꾼다.
- 회사 표본 13건의 청크: 끔 markdown 7건 가운데 d07(`kps-ai`)·d10·d11(편람)의 경계가 옮겨졌고 d11 청크가 하나 줄었다. compatfix9 기록과 같다.

#### rea 서식과 쪽 HTML

`build_rea_layout`과 `render_rea_page_html`(그림 주소를 바꾸는 `image_url` 포함)을 hwp5 문서 557건(13건과 H1의 hwp5)에 돌려 필드별 해시를 51650cc 사본과 맞댔다(이 노드의 `rea_dump.py`·`rea_compare.py`, `rea-compare.out`).

| 필드 | 결과(557건, 쪽 6,937) |
|---|---|
| `docparse_version` | 557건 모두 `1.0.0.dev0+docengine.0.0.1` → `0.4.0` |
| `format`·`rea_hwp_version`, 쪽마다의 `svg`·`text_layer`·`text_lines`·쪽 크기, 그림 파일 이름 | 557건 모두 같다 |
| 쪽 HTML | 557건 모두 다르다. 쪽 div 속성 차례를 `class` 먼저로 되돌리면 557건 모두 같다 |
| 쪽 div 표지 | 51650cc는 `<div class="page" data-page=` 6,937개, 합친 커밋은 `<div data-page="N" class="page"` 6,937개로 쪽 수와 같다 |

오류는 두 사본 모두 0건이다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_002_contract_signatures.py`·`test_req_cmp_001_compat_package.py` 등 `test_req_cmp_*`)은 (가) 전체 pytest 안에서 계약 JSON 변수를 주고 모두 통과했다. check_compat은 측정 사본에서 돌렸다(`data/bench/check-compat.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 51650cc 사본(viewpath9의 `shapes-51650cc.out`)과 compatfix9의 d3e358d 사본 출력과 한 글자도 다르지 않다. 15개는 together4가 같은 표본에서 기록한 수이고 계약 시험의 허용 목록 안이다. 쪽 HTML 속성·태그 집합 차이도 그대로다 |

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋(0bbf869) | 근거 |
|---|---|---|---|
| viewpath9 | 쪽 HTML이 `<div data-page="N"`으로 시작하고, 다른 `format` 서식은 `VersionMismatchError` | hwp5 557건의 쪽 6,937개 모두 표지가 있고 쪽 수와 같음. `format` 1·3은 거절, 옛 판 서식은 그대로 냄 | 위 「rea 서식과 쪽 HTML」, 맞물림 2절 |
| viewpath9 | 끔 기본 출력이 together8과 바이트로 같음 | 합친 커밋에서는 compatfix9의 칸 공백 다듬기로 202건이 다르고, 그 차이는 위 「바뀐 필드」대로 공백뿐이다. viewpath9 자신의 변경은 `render_rea_page_html`에만 닿는다 | 위 「바뀐 필드」 |
| compatfix9 | H1 545건(끔) 칸 47,128·기본 출력 칸 45,724·표 밖 글 210·`section_path` 33이 바뀌고 공백 밖 차이 0 | 같은 값, 덤프가 d2595a0과 바이트로 같음 | `h1-cells-compare.out` |
| compatfix9 | 해시가 다른 문서 H1 문서 195·표 격자 202·청크 54, 13건 12·12·7 | 같은 값(끔·켬) | `nows-compare.out`, `h1-onoff-vs-together8.out` |
| compatfix9 | `parser_version`·rea 서식 판 `0.4.0`, `engine_version()` | `0.4.0`, `0.0.1`(docengine 판) | `interplay-0bbf869.out` |
| 두 노드 | 전체 pytest 2,888건(viewpath9), 2,899건(compatfix9) | 2,904건(합집합) | 맞물림 3절 |

## 공개 저장소 점검

`git diff 51650cc..HEAD`의 추가 줄 전체(이 문서와 README 포함)와 `git log 51650cc..HEAD`의 커밋 메시지를 측정용 스크립트 둘로 검사했다(저장소에 넣지 않음). `public_check.py`는 together8 사본에 5차 대조 결과와 그 뒤 받은 자료 폴더를 더하고, html 파일은 태그를 걷은 글도 비교하게 고쳤다. 회사 자료는 회사 대조 자료 폴더 다섯 곳의 파일 15개이고, 공백을 하나로 줄인 글에서 32자 창마다 같은 문자열을 찾았다. `internal_names.py`는 회사 자료에 나오는 밑줄·점 식별자(8자 이상) 가운데 추가 줄과 커밋 메시지에 있고 51650cc 트리에는 없던 것을 찾는다.

첫 검사에서 이번 묶음이 처음 넣은 회사 쪽 내부 이름이 나왔다. 지휘자 승인을 받아 다음과 같이 고쳤다.

| 찾은 것 | 있던 곳 | 고친 커밋 |
|---|---|---|
| agent-w 내부 시험 이름과 앞부분 45자 안팎이 같은 시험 함수 이름 둘 | viewpath9 시험 파일, viewpath9.md, 이 문서 | 616fd8b(시험 이름을 우리 동작으로 바꿈, 단언 그대로), 7a28e8b |
| agent-w 시험 이름 둘(표 칸 시험, 표 격자 입력 시험)과 agent-w 사유 값 둘(부품 없음, 깨진 문서) | mapping.md, compatfix9.md, 이 문서 | 7a28e8b(서술로 바꿈. 우리 예외 이름과 `code` 값은 그대로) |
| docparse 비공개 함수 이름(칸 줄 다듬기) | 호환 계층 독스트링, 시험 함수 이름, mapping.md, compatfix9.md | 09dc2a4(독스트링·시험 이름), 7a28e8b(문서) |
| agent-w 쪽 표 칸 열린 변 값 이름 | mapping.md, compatfix9.md, 이 문서 | 7a28e8b |

고친 뒤 HEAD(7a28e8b) 기준으로 다시 돌린 결과다(`data/bench/together9/public-check-head2.json`, `internal-names-head2.out`).

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 겹친 줄 23줄, 회사 문장은 0곳이다. 겹친 조각은 이 저장소의 이름·명령·출력이다: 표준 라이브러리 호출 `importlib.metadata.version("docparse")`, 계약 JSON에 있는 `build_document` 시그니처, 계약 시험 파일 이름, 설치 명령과 `tools/check_compat.py signatures --reference-json`, 호환 계층의 쪽 div·SVG 출력 조각과 import 줄, compatfix9가 적은 자기 시험의 단언 실패 값(`'1.0.0.dev0+docengine.0.0.1' == '0.4.0'`, 회사 쪽 시험 출력에도 같은 값이 나온다) |
| 51650cc에 없다가 들어온 회사 자료 식별자 | 파일 안 0건. 커밋 메시지에만 셋(compatfix9 커밋 5c5651a·046e1d3·dff43a0)이 남았다. 이력을 고치지 않으며, 공개 저장소에는 묶음 단위 새 커밋으로 올리므로 이 메시지는 나가지 않는다(지휘자 결정) |
| 사내 경로(`backend/`로 시작) | 0줄 |
| 사내 저장소 커밋 값 | 0줄. 회사 자료의 16진 값과 같은 값은 efa5ba2 하나이고, 회사가 대조한 이 저장소의 공개 커밋이다 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 5차 대조 결과 문서의 문장 | 옮겨진 문장 0곳(위 겹침 검사에 태그를 걷은 글로 포함) |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개다 |
| 커밋 명의와 도구 크레딧 | 이번 범위 커밋 17개 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- 호환 계층 끔 출력은 together8까지 「변수를 더하기 전 커밋(3eac41b)과 545건 모두 같다」고 README에 적어 왔다. compatfix9의 칸 공백 다듬기로 이 문장이 더는 맞지 않아, 이 노드에서 README 「지금 수준」을 고쳤다. 끔 청크 수(7,284 → 7,282)와 켬 경로 청크(5,965 / 7,362 → 5,961 / 7,358)도 바뀐 값으로 고쳤다.
- `render_rea_page_html`은 `format`을 `!=`로 비교하므로, 저장된 서식의 `format`이 문자열 `"2"`이면 거절한다. 저장소 안에서 그런 서식을 만드는 곳은 없다.
- 흔들리는 오피스 문서 `numfmt.pptx`는 이번 측정에서 `glyph_map`이 0/0이 되어 TH-42 분모가 19 줄었다. 같은 날 엔진 소스가 together8과 같은 사본도 같은 값을 냈다.

## 남은 것

- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. 서식 보기 경로 7건과 compatfix9의 6건이 회사 시험에서 풀렸는지, 칸 공백 다듬기가 31건 칸 글 완전 일치를 나쁘게 하지 않았는지는 확인하지 못했다. 확인할 항목은 `docs/compat/mapping.md` 「5차 대조 뒤 서식 보기 경로」와 「5차 대조 뒤 남은 항목」에 있다.
- 성능(TH-51·53), big_file 단독 실행, 검토 화면 캡처, Python 3.13 전체 pytest는 이번 범위가 아니어서 다시 재지 않았다. 이번 묶음은 엔진·뷰어·검토 화면 코드를 바꾸지 않았다.
- xlsx 격자 보기 표시 문자열(`docs/specs/night-d04/check_xlsx.py`)은 다시 재지 않았다.
- 측정 스크립트(`compare_bench.py`, `odl_run.py`, `md_fidelity.py`, `measure8.py`, `summary8.py`, `inversions.py`, `office_table.py`, `pq_compare.py`, `public_check.py`, compatfix9의 `measure_c2.py`·`hash_compare.py`·`chunk_diff.py`·`h1_cell_dump.py`·`h1_cell_compare.py`, 이 노드가 새로 쓴 `interplay.py`·`onoff_sets.py`·`rea_dump.py`·`rea_compare.py`)는 저장소에 넣지 않았다.
