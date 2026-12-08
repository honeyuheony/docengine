# mission-3 together12 노드: 열두 번째 묶음을 합친 커밋의 시험·재측정

`mission/together12`는 907be60(together11 기록 뒤 쪽 HTML 글 층 줄의 속성 차례를 고친 커밋)에서 갈라진 브랜치다. 여기에 열두 번째 묶음의 노드 세 브랜치를 `git merge --no-ff`로 합쳤다. 세 노드는 2026-12-08 7차 회사 대조 회신(공개 c7cdf55 기준)이 시범 운영 조건으로 든 줄 앞 공백과 인터넷이 막힌 운영 환경 설치, 그리고 개발 기계에서 고정 판 chromium이 사라진 문제를 맡았다. docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)을 바꾼 노드는 indent12 하나이고, docengine 엔진의 변환 코드는 어느 노드도 바꾸지 않았다.

- indent12(`docs/mission/indent12.md`): hwp 5.0 본문의 개조식 줄 `list_level`을 원문 줄 앞 공백으로 중첩하고, `render_text`와 plain 청크가 개조식 항목을 깊이마다 빈칸 둘씩 들여쓴다(형식을 가리지 않음).
- chromium12(`docs/mission/chromium12.md`): 점수판·시험이 띄우는 chromium 머리 없는 판(headless shell, 화면 없이 도는 chromium)을 `DOCENGINE_CHROMIUM` → 설치된 가장 높은 판 → 없음 차례로 고른다(`src/docengine/bench/chromium.py`). 파이썬 시험과 뷰어 인수 시험이 같은 규칙을 쓴다.
- offline12(`docs/mission/offline12.md`): 인터넷이 되는 기계에서 설치 묶음(wheel, 해시 목록)을 만드는 `tools/build_offline_bundle.py`와 설치한 환경의 호환 출력 해시를 내는 `tools/compat_digest.py`, README 「인터넷 없이 설치」.

세 병합 모두 충돌이 없었다. README는 chromium12(시험 절)와 offline12(설치 절)가 다른 절을 바꿔 자동으로 합쳐졌고, `docs/compat/mapping.md`는 indent12만 바꿨다. 합친 커밋 뒤에는 이 기록과 README 「지금 수준」, `docs/compat/mapping.md` 두 곳(확인 목록 1번, `render_text` 줄 서술)을 고친 문서 커밋만 더했다.

측정은 합친 커밋 3437c6f를 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 모든 시험과 측정에 `DOCENGINE_CHROMIUM`을 주지 않았다(대기열의 단계마다 시작 기록에 그 변수가 0개임을 남겼다). 출발 값은 together11의 59eacdc 출력을 썼다. 59eacdc와 907be60의 소스 차이는 `src/docparse/render_rea.py`의 글 층 줄 속성 차례 한 줄뿐이고, 이 함수는 `build_document`·`read_table_grid`·`chunk_document`와 엔진 bench가 부르지 않는다. 측정 자료는 저장소에 넣지 않는 `data/bench/together12/`과 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/indent12`(ee45ea3) | 4269b14 | 없음 |
| 2 | `mission/chromium12`(476afed) | 062c4f8 | 없음 |
| 3 | `mission/offline12`(5f55f66) | 3437c6f | 없음(README 자동 병합) |

세 브랜치는 모두 907be60에서 갈라졌고, 세 끝 커밋이 모두 HEAD의 조상이다. 노드마다 907be60 대비 더한 줄이 합친 파일에 모두 남았는지 줄 단위로 셌다. README(chromium12 1줄, offline12 30줄), `docs/compat/mapping.md`(indent12 23줄), `src/docparse` 네 파일(indent12 104줄), `src/docengine/bench` 세 파일(chromium12 75줄), `tools` 두 파일(offline12 329줄), 시험 다섯 파일, 기록 세 개 모두 빠진 줄이 0이다. README 밖의 파일은 한 노드만 바꿨고, 그 파일마다 합친 커밋과 그 노드 끝 커밋의 차이가 0이다.

이번 묶음에서는 노드 사이에 같은 파일을 바꾼 곳이 README 하나뿐이고 그것도 다른 절이다. 겹친 사정이 없으므로 together11의 「맞물림 정리」에 해당하는 내용은 아래 세 가지 확인으로 대신한다.

## 맞물림 확인

### 1. offline12 묶음과 indent12 출력

합친 커밋 3437c6f에서 묶음 셋을 다시 만들고(`uv run python tools/build_offline_bundle.py --out <폴더> [--glibc 2.17 | --extra md --extra pdf --extra image --extra server]`), 네트워크를 끊은 컨테이너(`docker run --network none`)에서 묶음만으로 설치했다. 컨테이너 안 확인 스크립트는 offline12의 `offline_check.sh` 사본에 보조 해시 한 줄을 더한 것이다(`data/bench/offline-t12/`).

표본은 offline12의 공개 hwp 두 건에 공개 말뭉치 d02(rhwp 공개 표본 「2022년 국립국어원 업무계획」)를 더했다. offline12의 두 표본 가운데 보도자료에는 indent12가 바꾸는 개조식 줄이 없기 때문이다. `compat_digest.py`는 `build_document`·`read_table_grid`·`chunk_document`(markdown) 출력만 해시하므로, indent12가 바꾸는 `render_text`와 plain 청크(상한 800·1,177)와 요소 `list_level` 목록의 해시를 내는 보조 스크립트(`extra_digest.py`, 저장소 밖)를 함께 돌렸다.

| 값 | 결과 | 근거 |
|---|---|---|
| 개발 환경 해시, 907be60 → 3437c6f | 21개 가운데 13개가 바뀜. d02와 수출입 현황은 `build_document`·`read_table_grid`·`render_text`·plain 두 가지·`list_level` 목록이 바뀌고 `chunk_document`(markdown)는 그대로, 보도자료는 7개 모두 그대로 | `dev-digest-{907be60,3437c6f}.txt`, `dev-extra-*.txt` |
| python:3.12-slim(glibc 2.41), hwp 묶음 glibc 2.28 | 설치 성공(pip 1.10초), 해시 21/21이 개발 환경 3437c6f와 같음 | `run-slim-hwp228-r2/log.txt`, `out/offline-*.txt` |
| manylinux_2_28 이미지(glibc 2.28), 선택 extras 전체 묶음 | 설치 성공(pip 4.08초), 해시 21/21 같음 | `run-m228-all228/` |
| manylinux2014 이미지(glibc 2.17), hwp 묶음 glibc 2.17 | 설치 성공(pip 1.27초), 해시 21/21 같음 | `run-m2014-hwp217/` |
| 형식별 `docengine md`·`docengine package` 종료 코드 줄 | 세 실행 모두 offline12의 같은 이미지 실행과 11줄이 같음 | 같은 로그 |
| 묶음 구성 | wheel 6·6·23개. offline12 끝 커밋에서 만든 묶음과 비교하면 docengine wheel만 1,361,456 → 1,367,275바이트로 커졌고 나머지 wheel의 SHA-256은 모두 같음. 폴더 크기 7,336,336 / 7,303,169 / 59,991,097바이트 | `bundle-*/bundle.json` |

slim 이미지의 첫 실행(`run-slim-hwp228`)은 이 노드의 확인 스크립트가 묶음 폴더 인자를 잘못 붙여 묶음 없이 돌았다(설치 실패). 인자를 고쳐 새 폴더(`-r2`)로 다시 돌린 값이 위 표다. 엔진·묶음 코드와는 상관없는 측정 쪽 실수다.

### 2. chromium12 규칙과 H1 bench TH-14

H1 548건 bench를 `DOCENGINE_CHROMIUM` 없이 돌렸다. 잉크 채점 TH-14는 통과(0.054711)이고 문서 548건 가운데 검사불가 0이다. 값이 together11(`DOCENGINE_CHROMIUM`에 1248을 줌)과 같으므로(아래 「H1 548건」의 `ink_same True`), 규칙이 고른 실행 파일로 잉크 채점이 그대로 돈다. 이 기계에서 규칙이 고르는 경로는 `chromium_headless_shell-1248`이다(`uv run python -m docengine.bench.chromium`). chromium12 기록의 「확인하지 못한 것」 첫 항목(`DOCENGINE_CHROMIUM` 없는 H1 bench 전체)은 이것으로 확인했다.

### 3. 시험 수집 목록

커밋마다 같은 환경 변수로 시험 수집 목록(`pytest --collect-only`)을 뽑아 907be60 목록(3,042건)과 맞댔다(`data/bench/together12/collect/`). 노드 끝이 더한 시험은 indent12 11건, chromium12 25건, offline12 24건이고 빠진 시험은 0건이다. 합친 커밋이 더한 시험 60건은 세 노드의 합집합과 같고, 빠진 시험은 0건이다. 그래서 합친 커밋의 시험은 3,042 + 60 = 3,102건이다. 기존 시험의 단언·기대값은 세 노드 모두 바꾸지 않았다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive 3437c6f src corpus docs/spec tools tests`를 `data/bench/src-3437c6f`에 풀고, 그 안에 worktree의 `data`와 `viewer`를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록의 `DOCENGINE` 줄로 확인했다 |
| rea-hwp | 0.2.22(공개 저장소 커밋 b81523f, together11과 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| chromium | `DOCENGINE_CHROMIUM`을 주지 않았다. chromium12 규칙이 playwright 브라우저 폴더에서 `chromium_headless_shell-1248`을 고른다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다 |
| 차례 | 시험과 측정을 대기열 스크립트(`data/bench/queue.sh`)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하, `DOCENGINE_CHROMIUM` 변수 수를 `data/bench/<이름>.start`·`.end`에 남겼다. 엔진 측정 시작 때 1분 부하는 1.1~2.1이었다 |

## 시험(c1)

시험 환경 변수는 together11에서 `DOCENGINE_CHROMIUM`을 뺀 것이다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,102 통과, 실패 0, 건너뜀 0(32분 44초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,424 통과, 실패 0, 건너뜀 678(말뭉치 667, LibreOffice 8, 계약 JSON 2, KaTeX 1)(15분 10초) | `REA_HWP_CORPUS=<없는 폴더> TMPDIR=<위와 같음> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 362개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 151개 파일 문제 없음 | `uv run mypy src` |

- 위 결과는 합친 커밋 3437c6f 작업 폴더에서 돌렸다(`git status`에 변경 없음). 그 뒤의 커밋은 문서만 바꿨다.
- 출력은 `data/bench/pytest-a-312.out`, `pytest-b.out`, `viewer-acceptance.out`, `lint.out`이다.
- (가)는 together11에서는 `DOCENGINE_CHROMIUM`을 주어야 건너뜀 0이었다. 이번에는 그 변수 없이 브라우저 표시가 있는 시험까지 모두 돌았다. (나)의 건너뜀 678건은 together11과 사유별 수까지 같다. 그래서 907be60이 더한 시험 1건과 이번 묶음이 더한 60건은 말뭉치 없이도 모두 돌았다(together11 (나) 2,363 통과 + 61 = 2,424).
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together11에도 같은 경고가 있었다.

## 재측정(c2)

이번 묶음은 엔진 변환 코드를 바꾸지 않았으므로(`git diff --stat 907be60 3437c6f -- src`가 `src/docparse` 네 파일과 `src/docengine/bench`의 브라우저 선택 세 파일만 보임) 엔진 쪽 값(H1·오피스·ODL·md 본문 보존·parse-gold)은 together11과 같아야 한다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together12-3437c6f`(19:46~20:07, 21분 20초, 시작 부하 1.12). OCR 모델 변수와 `DOCENGINE_CHROMIUM`은 주지 않았다.

| 척도 | together11(59eacdc) | 이 노드 |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-01·10·11·13·14·15·16·42·44 | together11.md 표의 값 | 같음 |
| TH-18(뷰어 빌드 gzip 크기) | [1135, 5955] 통과(따로 잼) | [1135, 5955] 통과(이 실행 안) |

문서 548건의 채점 값, 결과 파일 548개(그리기 시간과 엔진 표시를 뺌), 잉크 값이 together11과 모두 같다(`data/bench/together12/h1-compare.out`: `score_diff 0`, `result_diff 0`, `ink_same True`). 임계값 판정은 TH-18 하나만 달랐다. together11은 측정 사본에 뷰어 폴더가 없어 「측정하지 않음」으로 남기고 따로 쟀고, 이번에는 사본에 worktree의 `viewer`를 기호 링크로 이어 이 실행 안에서 쟀다. 뷰어 소스(`viewer/src`)는 907be60과 3437c6f 사이에 바뀌지 않았다. big_file(16,384쪽)은 이 실행 안에서 그리기 78.7초였다(together11 79.2초, 결과 파일의 `render_seconds`).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together12-3437c6f`(20:07~20:24, 17분 18초, 시작 부하 2.07). `govuk__UKGT_1.27.docx`(1,867쪽)는 시간 상한에 걸리지 않고 그려졌으므로(204.5초) 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

| 척도 | 몫 | together11(59eacdc) | 이 노드 |
|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 85/112 |
| TH-05 | docx 무결 / 쪽 수 일치, doc 무결 / 쪽 수 일치 | 24/37 / 29/37, 11/12 / 12/12 | 같음 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 |
| TH-12 | docx 글자 원점 일치 / 쪽 나눔 일치 | 1,523,542/5,883,706 / 1,314/3,699 | 같음 |
| TH-12 | pptx 글자 원점 일치 | 128/1,391 | 129/1,391 |
| TH-12 | pptx 쪽 나눔 일치 | 46/61 | 49/61 |
| TH-10 | 글자 재현 | 5,399,277/5,486,854 | 5,399,283 |
| TH-11 | 글줄 재현 | 1,525,007/6,159,627 | 1,525,008 |
| TH-13 / TH-14 / TH-15 | | 96.9533 / 0.0138 / 49/49 | 같음 |
| TH-42 / TH-44 | | 5,399,716/5,419,970 / 618/929 | 5,399,720/5,419,974 / 619/929 |

together11보다 낮은 값은 없다. 척도 값은 `data/bench/together12/office-table.out`에 두 보고서를 나란히 뽑아 두었다.

문서 단위 대조(`office-vs-together11.out`): 채점 값이 다른 문서는 `numfmt.pptx`(쪽 나눔 `page_break`, 글자 대응 `glyph_map` 4/15 → 8/19, 구절 적중, 세부 recall 0.671 → 0.789)와 `56644.xlsx`(세부 기록의 recall 값 0.9723 → 0.9712)이고, 결과 파일이 다른 문서는 이 둘과 `customIndexedColors.xlsx`(쪽 글만 다르고 채점 값은 같음)다. 셋 모두 together11과 together10 기록이 실행마다 흔들리는 문서로 적은 문서다. `numfmt.pptx`는 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라진다. 이번 묶음은 엔진 변환 코드를 바꾸지 않았으므로 코드 차이로 보지 않는다. TH-10·11·12 pptx·42·44의 차이는 이 두 문서에서 왔다.

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together12/odl_run.py run --out data/bench/odl-together12-3437c6f`(변환 53.4초). `odl_run.py`는 together11이 쓴 측정 스크립트의 사본이고 저장소에 없다.

| 척도 | together11 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 0.821198 / 0.830575 |
| NID | 0.946488 | 0.946488 |
| 제목 MHS | 0.810500 | 0.810500 |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together11과 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간(54.8초 → 53.4초) 말고 모두 같다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together12/md_fidelity.py data/bench/together12/md-bad-3437c6f.json data/bench/together12/chunk-paths-3437c6f.jsonl`(20:25~20:34, 8분 17초). together11의 `md_fidelity.py` 사본에서 측정 사본 경로 한 줄만 바꿨다.

비교한 글자 3,877,643, 누락 40, 초과(중복) 448, 불일치 문서 23, 청크(기본 설정) 10,349, 1,200자 초과·스키마 오류·상자 없는 청크 0, 절 경로가 채워진 청크 8,279(80.0%)로 together11과 같다. 문서별 누락·초과 기록 파일과 문서별 청크·절 경로 수 파일이 together11(`md-bad-59eacdc.json`, `chunk-paths-59eacdc.jsonl`)과 바이트까지 같다. 이 측정은 docengine 청크를 쓰므로 호환 계층의 들여쓰기 변경(indent12)이 닿지 않는다.

### 파싱 품질 parse-gold(PQ-01~05)

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않는다. 이 worktree의 `data/bench/parse-gold`를 실제 폴더로 만들고 `inputs`만 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다. `uv run python tools/parse_gold build --root data`(28초)는 읽지 못한 문서 없이 정답을 썼다(`data/bench/gold-build.out`). 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았고(`git status`에 변경 없음), `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다(`data/bench/gold-verify.out`). 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 경로별로 together11과 모두 같다(`gold-together12.sha256`).

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together12-3437c6f`(20:34~20:44, 10분 27초, 시작 부하 1.10).

together11과의 문서 단위 대조(`pq-compare.out`, together11의 `pq_compare.py` 사본): docx·pptx·xlsx·hwpx·이미지 다섯 형식과 이미지 두 묶음(`image:odl`·`image:ko`) 모두 형식별 값이 같고, 문서 369건의 채점 값(처리 시간 제외)이 모두 같다.

### 호환 계층 끔·켬 H1 545건과 회사 표본 13건(`DOCPARSE_ENGINE_HEADINGS`)

명령: `PYTHONPATH=<사본>/src:<사본>/tests/acceptance:<사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together12/measure_t10.py h1 off,on data/bench/together12/h1-3437c6f.jsonl 3`과 같은 스크립트의 `c13`(작업자 2개). H1은 17분 4초, 13건은 2분 44초 걸렸다. `measure_t10.py`는 together11이 쓴 측정 스크립트의 사본이다. 출발 값은 together11의 59eacdc 출력이고, 합계와 바뀐 문서는 `compare_t12.py`(together11 `compare_t11.py`에서 트리 목록만 바꿈, `h1-compare.out`, `c13-compare.out`), 뒤집힘은 `inversions.py` 사본(`inversions-h1-3437c6f.txt`, `inversions-c13-3437c6f.txt`)으로 냈다.

| 값(H1 545건) | 출발(59eacdc) 끔 / 켬 | 합친 커밋(3437c6f) 끔 / 켬 |
|---|---|---|
| 오류 문서 | 0 / 0 | 0 / 0 |
| 제목 | 5,846 / 6,777 | 같음 |
| 제목이 없는 문서 | 415 / 364 | 같음 |
| 요소 / 절 경로가 있는 요소 | 49,569 / 34,055, 49,570 / 38,062 | 같음 |
| markdown 청크(상한 1,200): 경로 청크 / 청크 | 7,923 / 9,839(80.53%), 8,740 / 10,106(86.48%) | 같음 |
| agent-w 모양 청크(plain, 상한 1,177): 경로 청크 / 청크 | 7,894 / 9,858(80.08%), 8,696 / 10,088(86.20%) | 7,898 / 9,865(80.06%), 8,705 / 10,099(86.20%) |
| `read_table_grid`가 WARNING을 남긴 문서 | 0 / 0 | 0 / 0 |
| 표 격자 표 밖 글 가운데 빈칸 두 개가 이어진 요소 | 963 / 963 | 963 / 963 |
| 글자 보존 문서 | 540 / 540 | 540 / 540 |
| 켬에서 더한 엔진 제목 / 더한 제목 바로 다음이 같은 단계 제목 / 40자 넘게 더한 제목 | - / 931 / 145 / 16 | 같음 |
| 단계 뒤집힘, 켬에서 빠진 끔 제목이 있는 문서 | 0, 0 | 0, 0 |

| 값(회사 표본 13건) | 출발 끔 / 켬 | 합친 커밋 끔 / 켬 |
|---|---|---|
| 제목 | 885 / 960 | 같음 |
| markdown 경로 청크 / 청크 | 1,403 / 1,475(95.12%), 1,419 / 1,483(95.68%) | 같음 |
| agent-w 모양 경로 청크 / 청크 | 1,409 / 1,484(94.95%), 1,425 / 1,492(95.51%) | 1,412 / 1,487(94.96%), 1,430 / 1,497(95.52%) |
| `read_table_grid` WARNING 문서 | 0 / 0 | 0 / 0 |
| 글자 보존 문서, 뒤집힘 | 13, - / 0 | 13, - / 0 |

#### 바뀐 필드와 노드별 원인

출발에서 합친 커밋까지 출력 repr 해시가 바뀐 문서다(끔 / 켬).

| 값 | H1 545건 | 13건 |
|---|---|---|
| 문서 출력(`build_document`) | 99 / 89 | 7 / 7 |
| 요소 글·종류·단계, 요소 절 경로, 제목 | 0 / 0 | 0 / 0 |
| 표 격자(`read_table_grid`) / 표 밖 글 | 99 / 89, 0 / 0 | 7 / 7, 0 / 0 |
| markdown 청크 | 0 / 0 | 0 / 0 |
| plain 청크(800)·agent-w 모양 청크(1,177) | 113·113 / 102·102 | 8·8 / 8·8 |

세 노드 가운데 `src/docparse`를 바꾼 것은 indent12뿐이다. chromium12는 `src/docengine/bench`의 브라우저 선택만, offline12는 `tools`와 시험·문서만 바꿨다(`git diff --stat 4269b14 3437c6f -- src`가 `src/docengine/bench` 세 파일만 보임). 그래서 위 변화는 모두 indent12에서 왔다.

필드 단위로는 indent12의 덤프 스크립트 사본(`dump.py`, `compare.py`)으로 합친 커밋을 덤프해, indent12 노드가 907be60 사본에서 만든 덤프와 맞댔다(`dump-compare-{c13,h1,fmt}.out`). 비교 출력이 indent12 기록의 12e106d 비교 출력(`compare-*-12e106d.out`)과 줄 단위로 같다. 곧 합친 커밋의 호환 출력 변화는 indent12 단독 변화와 같고, 세 노드가 서로의 출력을 바꾸지 않는다.

| 값(indent12가 바꾼 필드) | 13건 끔 / 켬 | H1 545건 끔 / 켬 |
|---|---|---|
| `list_level`이 바뀐 요소(모두 1에서 2~5로) | 427 / 423 | 2,851 / 2,757 |
| 표 격자에서 `list_level`이 바뀐 요소 | 427 / 423 | 2,827 / 2,745 |
| `render_text`가 바뀐 문서 / 바뀐 줄(모두 줄 앞 공백만 다름) | 8 / 1,576, 8 / 1,586 | 113 / 5,588, 102 / 5,769 |
| plain 청크(800) 청크 수가 다른 문서 | 2 / 2 | 11 / 12 |
| agent-w 모양 청크 수가 다른 문서 | 2 / 2 | 6 / 8 |
| 요소·표 격자의 그 밖 필드, 표 서식, markdown 청크 | 0 | 0 |

문서 출력 해시가 바뀐 문서(H1 끔 99)가 `render_text`·plain 청크가 바뀐 문서(113)보다 적은 것은, `list_level`이 바뀌지 않은 문서에서도 1단계 항목의 이어지는 줄과 개조식 제목 아래 목록 줄은 들여쓰기 때문이다(indent12 기록의 「규칙과 근거 수준」).

#### hwpx 175건과 오피스 88건의 호환 출력

together11의 `formats_dump.py` 사본(끔·켬 `build_document` 요소 전체, 청크 세 가지, `read_table_grid` 해시)으로 hwpx 175건(공개 말뭉치 46, parse-gold 입력 129)과 o-office의 docx·pptx·xlsx 88건을 합친 커밋에서 읽었다(`formats-3437c6f.jsonl`, `formats-compare.out`).

| 값 | 출발(59eacdc 출력) → 합친 커밋 |
|---|---|
| 요소·표 격자·markdown 청크가 다른 문서 | 0 |
| plain·agent-w 모양 청크가 다른 문서(hwpx / 오피스) | 0 / 13(끔·켬 모두) |
| 읽기 오류 | 암호 걸린 `password-12345.hwpx` 1건(같은 오류) |

오피스 13문서는 indent12 기록이 줄 앞 공백만 다르다고 밝힌 docx 13문서이고, indent12 덤프 비교(`fmt`)도 `render_text`·plain·agent-w 모양 해시가 다른 문서가 끔·켬 모두 13이며 요소·markdown 청크·표 격자는 0이다. hwpx는 indent12 기록과 같이 바뀌지 않았다. 지휘자 결정(letter-158)대로 들여쓰기 규칙은 형식을 가리지 않는다.

### 6차·7차 양식 3종(구조 자료로 다시 만든 입력)

6차 회사 자료의 양식 구조 자료(구역 차례의 문단 원문·스타일·문단 모양과 docparse 0.4.0 요소 전체·표 격자)로 정본을 다시 만들어, 노드들이 쓴 스크립트 사본(form11의 `forms_check.py`·`rebuild_forms.py`, chunk11의 `forms_chunks.py`·`forms_compat_full.py`, indent12의 `forms_display.py`)을 907be60(indent12 노드의 사본)과 합친 커밋 사본에서 돌렸다(`forms-*.out`, `rebuild-*-*.out`, `chunks-*.out`, `compatfull-*.out`, `forms-display-*.out`). 회사 글은 저장소에 옮기지 않는다.

| 값(docparse 대비 같은 수) | 907be60 | 합친 커밋 |
|---|---|---|
| 일반 보고 양식 본문 문단(`reading_order`·`page` 밖 모든 필드) | 13/13 | 13/13 |
| 특수 보고 양식 본문 문단(같은 기준) | 5/5 | 5/5 |
| 입찰 공고 본문 문단(같은 기준) | 17/84 | 38/84 |
| 특수 보고 양식 머리 표 격자 칸 / 편 문단 | 8/8 / 4/4 | 같음 |
| 입찰 공고 첫 표 앞 문맥 길이(docparse `[166,102,17]`) | `[166,102,17]` | 같음 |
| 입찰 공고 청크(docparse 16개) 첫머리 30자가 같은 청크 | 16 | 16 |
| 입찰 공고 호환 요소 추정 문서의 청크 수 | 14 | 14 |
| 7차 단언의 docparse 표시 줄 가운데 짝이 있는 줄과 줄 앞 공백까지 같은 줄(`render_text`): 일반 / 특수 / 입찰 공고 | 9/12 / 4/5 / 12/14 | 12/12 / 5/5 / 14/14 |
| docparse가 들여쓴 줄(짝 없는 줄 포함) 가운데 같은 줄: 일반 / 특수 / 입찰 공고 | 0/6 / 0/1 / 0/2 | 3/6 / 1/1 / 2/2 |
| plain 청크(1,177) 줄 | `render_text`와 같은 값 | `render_text`와 같은 값 |
| docparse 요소로 다시 만든 문서의 plain 청크 글자 수가 docparse 청크와 같은 청크: 입찰 공고 / 일반 / 특수 | 8/16 / 1/1 / 1/1 | 15/16 / 0/1 / 0/1 |

입찰 공고 본문 문단 17 → 38은 기호 줄 21개의 `list_level`이 docparse와 같아진 값이고, 남은 46개는 번호 문단의 표지(41개), 붙임 줄 두 개의 제목 판정과 그 뒤 세 요소의 절 경로다(indent12 기록과 같음). 표시용 본문 줄은 indent12 기록의 「양식 대조」 표와 같은 값이다. 짝이 있는 줄은 재구성에 넣은 본문 문단의 줄이고, 글상자·표 칸 줄은 짝이 없다.

마지막 줄은 이번 노드에서 새로 본 값이다. `forms_chunks.py`는 6차 자료의 docparse `build_document` 요소를 그대로 OKF 문서로 만들어 호환 `chunk_document(plain, 1,177)`를 돌리고, 6차 자료에 든 docparse 청크(일반 보고 양식은 참고 문서 읽기, 특수 보고 양식은 양식 읽기의 청크, 글은 60~80자에서 잘려 있고 글자 수 `chars`만 온전함)와 글자 수를 맞댄다. 입찰 공고는 docparse 청크가 들여쓰기만큼 길던 청크가 같아졌다(16개 가운데 15개, 남은 하나는 2자 차이). 일반·특수 보고 양식은 907be60에서 같던 글자 수(176자, 111자)가 합친 커밋에서 182자, 113자로 길어졌다. 늘어난 6자·2자는 모두 「o」 제목(`heading` 2단계) 아래 「-」 줄 네 개(일반 셋, 특수 하나)에 더한 빈칸 둘씩이다(`forms-chunk-indent.out`). 요소 필드는 두 트리가 같으므로, 이 빈칸은 indent12의 「개조식 제목 깊이」 규칙(추론)에서 나온다.

같은 줄들이 7차 양식 읽기 단언의 docparse 표시 줄에서는 두 칸 들여쓰여 있다. 그래서 두 자료를 함께 읽으면, docparse 0.4.0 `chunk_document`(plain)는 가공하지 않은 `build_document` 요소에 개조식 제목 깊이를 더하지 않고, 두 칸은 agent-w가 문서 유형 처리를 거친 요소로 `render_text`를 부를 때 생긴다고 보는 편이 맞다. 다만 그 처리가 무엇을 바꾸는지는 자료가 없어 확인하지 못했다. 이 관찰은 지휘자에게 알렸고(letter-198), `docs/compat/mapping.md` 「개조식 들여쓰기에서 확인할 것」 1번에 더했다. 코드는 바꾸지 않았다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_*`)은 (가) 전체 pytest 안에서 계약 JSON 변수를 주고 모두 통과했다. check_compat은 측정 사본에서 돌렸다(`data/bench/check-compat.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 together11 출력과 indent12 노드의 12e106d 출력(`shapes-12e106d.out`)과 한 줄도 다르지 않다. 15개는 계약 시험의 허용 목록 안이다 |

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋에서 잰 값 | 근거 |
|---|---|---|---|
| indent12 | `list_level`이 바뀐 요소 13건 427·423, H1 2,851·2,757, `render_text`가 바뀐 문서 13건 8, H1 113·102, hwpx·오피스 요소 그대로·docx 13문서 들여쓰기만, check_compat 결함 0 | 같음(덤프 비교 출력이 줄 단위로 같음) | 위 「바뀐 필드」 |
| indent12 | 양식 표시 줄 일반 9 → 12, 특수 4 → 5, 입찰 12 → 14, 입찰 기호 줄 `list_level` 21개 | 같음. docparse 요소로 다시 만든 일반·특수 보고 양식의 plain 청크는 docparse 청크보다 6자·2자 길다 | 위 「양식 3종」 |
| chromium12 | `DOCENGINE_CHROMIUM` 없이 전체 pytest 3,067·뷰어 인수 시험 20 통과, H1 bench는 돌리지 않음 | 전체 pytest 3,102(건너뜀 0)·뷰어 20 통과, H1 bench TH-14 통과·잉크 값 together11과 같음 | 「시험」, 맞물림 2절 |
| offline12 | network none 컨테이너 세 곳 해시 6/6, hwp 묶음 7.3MB·전체 60.0MB, pip 1.15·3.98초 | 3437c6f 묶음으로 해시 21/21(개발 환경 3437c6f와 같음), 7,336,336·59,991,097바이트, pip 1.10·4.08초 | 맞물림 1절 |
| 세 노드 | 전체 pytest 3,053건(indent12), 3,067건(chromium12), 3,066건(offline12) | 3,102건(합집합) | 맞물림 3절 |

### 노드 검토 권고

세 노드 검토(Gemini)가 실패로 판정한 사실 오류는 지휘자가 노드 브랜치에서 이미 고쳤다(indent12 e542c65·ee45ea3, offline12 5f55f66, chromium12는 2라운드 통과). 검토 편지 원문은 이 pane에서 읽을 수 없었다(`letter_unavailable`). 그래서 미션 기록에 남은 검토 요지와 이 노드의 측정으로 세 노드 기록의 수치를 다시 맞댔고, 사실과 다른 곳을 찾지 못해 노드 기록은 고치지 않았다. 문체만의 권고는 손대지 않았다.

## 공개 저장소 점검

`git diff 907be60`의 추가 줄 전체(이 문서와 README 포함)를 측정용 스크립트로 검사했다(저장소에 넣지 않음). 회사 자료는 회사 대조 자료 폴더 여덟 곳(2026-11-12부터 2026-12-08 회신까지, 하위 폴더 포함)의 파일 27개다. 커밋 메시지는 공개 저장소에 묶음 커밋 하나로 올리므로 판정 대상에서 뺐다.

- `public_check.py`(together11 사본에서 저장소 경로만 바꿈): 공백을 하나로 줄인 글에서 회사 자료와 32자 창이 같은 곳, 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 자료의 16진 커밋 값.
- `public_check12.py`(같은 사본): 회사 자료와 13자 창(한글 6자 이상)이 같은 한국어 구절, 회사 실패 단언의 문자열 값, 회사 시험 이름(`test_…`). 겹친 줄은 `overlap_spans.py`로 실제로 겹친 구간만 다시 뽑았다.
- `internal_names.py`(같은 사본): 회사 자료의 밑줄·점 식별자와 밑줄로 시작하는 비공개 이름 가운데 추가 줄에 있고 907be60 트리에 없던 것.
- `form_quotes.py`(같은 사본): 바뀐 문서·코드 전체의 「…」 인용 가운데 6차 양식 글과 같은 것. 인용 밖 짧은 이름을 보려고, 추가 줄의 한글 네 자 이상 단어 가운데 6차 양식 구조 자료나 7차 단언 출력에 있고 907be60 트리에 없던 것도 셌다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 파일 추가 줄에서 12줄(이 표가 겹친 조각을 인용한 줄 하나 포함), 회사 문장은 0곳이다. 겹친 조각은 표준 라이브러리 호출(`importlib.metadata`로 docparse 판 읽기), 계약 함수 호출(`docparse.build_document`·`read_table_grid`, `chunk_document`의 `text_style` 인자), 시험의 타입 표기 조각, 우리 명령(`uv sync`, `tools/check_compat.py signatures`), 표준 라이브러리 임시 폴더 호출이다. 나머지 한 줄은 offline12 기록이 출처와 함께 적은 공개 말뭉치 d04(rhwp 공개 표본)의 파일 이름이다 |
| 12자 넘게 겹치는 한국어 구절 | 파일 추가 줄에서 18곳(이 표가 겹친 구절을 인용한 줄 하나 포함), 회사 문장은 0곳이다. 공개 표본 이름 둘(d02 제목, d04 파일 이름), 우리 문서가 결과를 적는 일반 구절(「확인하지 못했다」, 「결함 0, 검사불가 0」, 「비교하지 못한 항목 0」, 「절 경로가 채워진 청크」, 「확인하지 못한 것」, 「다음 대조에서 확인」), indent12 코드 주석의 「사용자 정의 영역 글자」(유니코드 PUA를 가리키는 일반 용어)다. README 한 줄과 대응표 세 줄(YAML 머리 서술, 사용자 정의 영역 글자, 표 머리 행 서술)은 907be60에 이미 있던 우리 문장(회사 보고서가 우리 README·대응표를 인용한 것)이 같은 줄을 고치면서 다시 잡힌 것이다 |
| 회사 보고서 문장과 같은 꼴로 고친 곳 | 대응표 `render_text` 줄(indent12)의 들여쓰기 서술이 3차 대조 보고서 부록의 한 문장과 13자 넘게 같았다. 규칙의 뜻은 그대로 두고 문장을 새로 써서 다시 검사했고, 겹침이 없어졌다 |
| 회사 실패 단언의 문자열 값 | 파일 추가 줄에서 걸린 값은 필드 이름(`text`·`rows`·`chunks`·`tables`·`before`·`html`·`READ`), 공개 계약 이름(`docparse_version`, `0.4.0`), view11이 맞춘 글 층 머리, 사전 표기 조각(`: 1, `)이다 |
| 회사 시험 이름 | 0곳 |
| 907be60에 없다가 들어온 회사 자료 식별자 / 밑줄로 시작하는 비공개 이름 | 2(파일 이름 `browser.py`와 실행 파일 이름 `python3.12`, 둘 다 일반 이름) / 0 |
| 6차 양식 글과 같은 「…」 인용, 양식 글에만 있는 새 단어 | 0 / 0 |
| 사내 경로(`backend/`로 시작) | 이 표의 검사 이름 한 줄 말고 0줄 |
| 사내 저장소 커밋 값 | 0줄 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개다 |
| 커밋 명의와 도구 크레딧 | 이번 범위 커밋(노드 커밋과 이 기록의 커밋 포함) 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- README 「지금 수준」의 측정 커밋·날짜와 기록 링크를 이 기록으로 바꾸고, 호환 계층 문단에 indent12의 들여쓰기 규칙 한 문장을 더했다. 표의 엔진 값과 호환 계층 markdown 청크 값은 바뀌지 않았다.
- `docs/compat/mapping.md`는 두 곳을 고쳤다. 「개조식 들여쓰기에서 확인할 것」 1번에 위 양식 청크 관찰을 더했고, 공개 점검에서 회사 보고서 문장과 같은 꼴로 걸린 `render_text` 줄의 서술을 새 문장으로 바꿨다. 규칙과 코드는 그대로다.
- indent12 규칙은 형식을 가리지 않아, 오피스 docx 13문서의 `render_text`와 plain 청크가 목록 단계만큼 들여쓰인다(hwpx는 바뀌지 않음). agent-w는 hwp만 적재하므로 agent-w 동작에는 닿지 않는다.
- 이 기계에서는 `DOCENGINE_CHROMIUM` 없이도 전체 pytest·뷰어 인수 시험·H1 bench가 돈다. 다른 기계에서는 설치된 가장 높은 판이 그 기계의 playwright와 맞지 않으면 브라우저 실행이 실패할 수 있다(chromium12 기록).
- 오프라인 묶음의 docengine wheel은 만든 커밋에 따라 해시가 바뀐다. 이번 묶음은 3437c6f에서 만든 것이고, 운영 기계에 들여갈 묶음은 공개할 커밋에서 다시 만든다.
- 흔들리는 오피스 문서 `numfmt.pptx`·`56644.xlsx`·`customIndexedColors.xlsx`는 이번에도 together11과 다른 값을 냈다. 엔진 변환 코드는 바뀌지 않았다.

## 남은 것

- 회사 agent-w 시험은 이 저장소에서 돌릴 수 없다. 7차 대조에서 줄 앞 공백으로 실패한 8건이 풀렸는지는 회사의 다음 대조에서 확인한다.
- 일반·특수 보고 양식의 plain 청크가 docparse 청크보다 「o」 제목 아래 줄마다 빈칸 둘씩 길다(위 「양식 3종」 마지막 줄). docparse `chunk_document`가 가공하지 않은 요소에 개조식 제목 깊이를 더하지 않는다면, 지금 통과하는 agent-w의 청크 시험이 이 차이로 실패할 수 있다. 개조식 제목 깊이를 `render_text`와 plain 청크 가운데 어디에 둘지는 회사의 다음 대조(`docs/compat/mapping.md` 「개조식 들여쓰기에서 확인할 것」 1번)나 지휘자 결정에 따른다.
- 입찰 공고 본문 문단은 38/84만 docparse와 같다. 번호 문단의 표지 41개와 붙임 줄 두 개의 제목 판정은 indent12·form11 기록의 「남은 것」에 있다.
- 907be60의 글 층 속성 차례 변경(쪽 HTML 보기 경로)은 이번 묶음 노드의 변경이 아니어서 보기 경로 측정(`measure_v11.py`)을 다시 하지 않았다. check_compat shapes 출력은 together11과 같다.
- 회사 운영 기계의 glibc와 운영체제는 확인하지 못했다. glibc 2.41·2.28·2.17 세 컨테이너에서만 설치했다.
- 성능(TH-51·53), big_file 단독 실행, 검토 화면 캡처, Python 3.13 전체 pytest는 이번 범위가 아니어서 다시 재지 않았다.
- 측정 스크립트(together11의 `measure_t10.py`·`compare_t11.py`·`compare_bench.py`·`odl_run.py`·`md_fidelity.py`·`office_table.py`·`pq_compare.py`·`inversions.py`·`formats_dump.py`·`forms_check.py`·`rebuild_forms.py`·`forms_chunks.py`·`forms_compat_full.py`와 공개 점검 스크립트의 사본, indent12의 `dump.py`·`compare.py`·`forms_display.py` 사본, offline12의 `offline_check.sh` 사본, 이 노드가 새로 쓴 `compare_t12.py`·`extra_digest.py`·`forms_chunk_indent.py`)는 저장소에 넣지 않았다.
