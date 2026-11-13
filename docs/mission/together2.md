# mission-1 together2 노드: 두 번째 묶음을 합친 커밋의 시험·재측정

`mission/together2`는 `feat/001-m0-m1-foundation`(6c62584)에서 갈라진 브랜치다. 여기에 변경 노드 세 브랜치를 아래 순서로 `git merge --no-ff`로 합쳤다. 첫 브랜치 `mission/table-guard`는 `mission/review-fixes`(d225a2c), `mission/compat-contract`(670c062), `mission/hwp-headings`의 옛 커밋(2eadec5)을 이미 합친 위에 있으므로 다섯 노드의 변경이 모두 들어온다. 새 기능은 만들지 않았다. 합친 뒤에는 시험 기대값 셋과 문서 둘만 고쳤고, `src`·`viewer`는 마지막 병합 커밋 bd9197d와 같다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/table-guard`(caf9d41): 표 격자 기준 | 23bda51 | 없음 |
| 2 | `mission/hwp-headings`(d6d89ad): 제목 판정 최종 | 3477a60 | `tests/acceptance/test_req_par_002_markdown.py` 1곳 |
| 3 | `mission/server-keys`(c25f033): 결과 공유 키·서명·본문 상한 | bd9197d | `tests/acceptance/test_req_srv_020_server.py` 3곳 |

- 두 충돌 모두 같은 모양이었다. table-guard 쪽(review-fixes에서 옴)은 기존 시험에 말뭉치 표지(`@pytest.mark.corpus`)를 붙였고, 상대 브랜치는 그 시험 바로 앞에 새 시험을 더했다. 새 시험을 두고 기존 시험의 표지를 남겨 양쪽을 모두 살렸다.
- `src/docengine/engines/hwp/document.py`의 표 부분과 `src/docengine/understand/markdown.py`의 격자 부분은 충돌하지 않았다. hwp-headings가 2eadec5 뒤에 바꾼 파일은 `engines/hwp/headings.py`, `understand/chunks.py`, 시험과 문서뿐이다.
- `HANDOFF.md`는 세 브랜치 모두 바꾸지 않았다.
- 다섯 브랜치의 끝 커밋(caf9d41, d225a2c, 670c062, d6d89ad, c25f033)과 2eadec5가 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다.

## 합친 뒤 고친 것

| 커밋 | 파일 | 내용과 이유 |
|---|---|---|
| 3ba5b23 | `tests/acceptance/test_req_cmp_004_okf_elements.py` | 제목 판정으로 회사 표본 d01(143E433F503322BD33.hwp)의 자동 번호 문단 「1. 중산층 이상 연금 줄어」가 heading이 되었다. 회사가 docparse 0.4.0으로 낸 출력도 이 문단을 heading으로 내고 번호 글자를 되살리지 않으므로, 목록 표지 「1.」을 기대한 시험이 옛 동작이었다. d01에는 제목이 되지 않는 자동 번호 문단이 없어, 목록 표지 시험을 `biz_plan.hwp`의 「1) 국가정보보안 기본지침 및 교육부 정보보안 기본지침 준수」(표지 「1)」, 단계 3)로 옮겼다. 표지 생성을 끊으면 이 시험이 `(None, 3)`으로 실패함을 확인했다. 바꾼 글 시험은 d01 첫 문단이 docparse에서 제목인지 근거가 없으므로, 청크 글 앞의 제목 표기(`#`과 공백)를 떼고 바꾼 글로 시작하는지 본다 |
| e4e8d0a | `tests/acceptance/test_req_cmp_002_contract_signatures.py` | 회사 계약 JSON을 줄 때만 도는 표본 구조 시험이 d01에 생긴 제목 때문에 네 위치(`Chunk.heading_text`, `Chunk.section_path[]`, `Element.level`, `Element.section_path[]`)를 모르는 차이로 잡았다. 회사 표본(법령 서식)은 제목이 0개다. 지휘자 결정으로 네 위치를 「표본 문서 차이」로 허용하고, 제목이 0개인 같은 종류의 문서(`public/law_17649223.hwp`)로 뽑은 표본 구조에서는 네 위치가 회사 표본과 같은지 보는 시험을 더했다. 그 문서에서는 차이가 없었고, d01로 돌리면 네 위치 모두 차이로 나온다 |
| d378758 | `docs/compat/mapping.md` | hwp 제목을 번호 체계·문단 스타일 이름 등으로도 판정하고 절 경로가 대부분 채워진다는 사실, d01 제목 등급이 docengine 2·docparse 1로 다른 것, 회사 대조 항목 「docparse의 문서별 제목 수·등급·절 경로와의 비교」 |
| 49dcaeb | 시험 7개 파일 | 말뭉치가 없으면 사유를 밝히고 건너뛰는 체계(`tests/external_inputs.py`와 `corpus` 표지)는 review-fixes가 만들었고, compat-contract·hwp-headings·server-keys는 그 체계 없이 시험을 더했다. 그래서 말뭉치 없는 경로의 전체 pytest가 35 실패·48 오류로 끝났다. 지휘자 승인으로 실패·오류가 난 83건에만 표지를 붙였다(함수 42곳, 전부 실패하는 두 파일은 모듈 단위). 기대값·단언·매개변수는 바꾸지 않았다 |
| 이 문서와 함께 | `README.md` | 「지금 수준」 표를 이 노드의 측정값으로 바꾸고, 절 경로가 채워진 청크 비율과 제목 판정·서버 수정 설명을 더했다. 말뭉치 시험 수를 400여 건으로 고쳤다 |

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 6개, WSL2, 메모리 16GB). 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras`, `viewer`는 `npm ci && npm run build` |
| 자료 | `/home/kwh1019/.herdr/worktrees/docengine/night-2026-11-07/data`의 하위 항목(`requirements-rev135.txt` 포함)을 이 worktree의 `data/`에 기호 링크로 연결했다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(sha256:9a352964fff1) |
| 기계 부하 | 다른 작업자는 돌지 않았다. H1은 측정 스크립트가 1분 부하가 1.5 아래로 2분(10초 간격 12번 연속) 머문 뒤 시작했다(10:13:58 시작 때 1.18, 측정 중 30초마다 기록한 최대 2.92). 전체 pytest 전에는 사용 가능한 메모리 10GB를 확인했다 |

## 시험(c1)

모두 49dcaeb에서 실행했다(전체 pytest 첫 실행은 표지를 붙이기 전인 e4e8d0a 직전 트리).

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest(말뭉치·LibreOffice 있음) | 2,221 통과, 실패 0, 건너뜀 4(모두 계약 JSON 전용 시험), xfail 6(14분 0초). 표지 전에는 2,221 통과·건너뜀 3·xfail 6이었고, 늘어난 건너뜀 1건은 e4e8d0a에서 더한 계약 JSON 전용 시험이다 | `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' uv run pytest -q -rs` |
| 전체 pytest(말뭉치 없음) | 1,818 통과, 실패 0, 오류 0, 건너뜀 411(말뭉치 403, LibreOffice 6, 계약 JSON 2), xfail 2(3분 39초) | `REA_HWP_CORPUS=/home/kwh1019/nonexistent-corpus uv run pytest -q -rs` |
| 계약 기준 시험 | 45 통과, xfail 6(`test_req_cmp_002_contract_signatures.py`와 `test_req_cmp_005_agentw_call_shapes.py`) | `DOCPARSE_CONTRACT_JSON=<회사에서 받은 추출 JSON, 저장소 밖> REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run pytest -q <두 파일>` |
| 호출 모양 시험 | 17 통과, xfail 6 | `uv run pytest -q tests/acceptance/test_req_cmp_005_agentw_call_shapes.py` |
| 계약 signatures | 통과 30, 결함 0, 검사불가 0 | `uv run python tools/check_compat.py signatures --reference-json <같은 JSON>` |
| 뷰어 인수 시험 | 16 통과, 실패 0 | `npm --prefix viewer run test:acceptance` |
| ruff | `ruff check src tests` 통과, `ruff format --check src tests` 285개 파일 그대로 | `uv run ruff check src tests` |
| mypy | 140개 파일 문제 없음 | `uv run mypy src` |

6c0abcc의 1,930건보다 291건 많은 것은 다섯 노드가 더한 시험이다.

## 재측정(c2)

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline /home/kwh1019/proj/docengine/data/bench/h1-rea-hwp-0.2.13/report.json --out data/bench/h1-together2-d378758`(10:13~10:40). d378758의 `src`는 bd9197d·49dcaeb와 같다.

| 척도 | 6c0abcc(r2) | 이 노드 | 분자/분모 |
|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | 4,909,959/4,942,005 |
| TH-11 | 99.041% | 99.041% | 5,700,026/5,755,217 |
| TH-13 | 97.2495 | 97.2495127412256(검사불가 0) | - |
| TH-42 | 99.99924%, 미달 | 99.99924%, 미달 | 5,401,268/5,401,309 |
| TH-44 | 99.113% | 99.113% | 5,252/5,299 |

문서 548건의 채점 값을 처리 시간 필드를 빼고 비교하니 다른 문서가 0건이다. 제목 판정은 요소 종류(paragraph → heading)만 바꾸고 쪽 조판은 바꾸지 않으므로 쪽 그림 채점 값이 같다. 16,384쪽 문서(big_file)는 처리 시간 상한에 걸리지 않고 통과했다(채점 포함 423초, 6c0abcc 422초).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=/home/kwh1019/proj/docengine-mission/together2/data uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together2-d378758`(1,168초)

| 척도 | 몫 | 6c0abcc | 이 노드 | 기준 |
|---|---|---|---|---|
| 문서 통과 | 전체 | 83/112 | 83/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 22/37 / 27/37 | 22/37 / 27/37 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 11/12 / 12/12 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 39/45 / 10/12 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 통과 294, 실패 0 | 통과 294, 실패 0, 검사불가 0 | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,435,802/5,883,706 | 1,435,802/5,883,706 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 129/1,391 | 136/1,391 | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,205/3,717 | 1,205/3,717 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 50/61 | 48/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,386,312/5,486,854 | 5,386,312/5,486,854 | - |
| TH-11 | 글줄 재현 | 1,437,268/6,159,627 | 1,437,275/6,159,627 | - |

격자 보기 몫은 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(`data/bench/check_xlsx-d378758.out`).

문서 단위 대조: 112건 가운데 값이 하나라도 바뀐 문서는 세 건이다.

| 문서 | 바뀐 값 | 판단 |
|---|---|---|
| `numfmt.pptx` | 글자 원점 17 → 24/90, 쪽 나눔 5 → 3/9, 글 순서 58 → 57/76, 글자 재현 0.908 → 0.868, 글자 번호 대응 8/24 → 0/0 | 실행마다 흔들리는 문서(together.md). TH-12 pptx 두 몫의 차이는 모두 이 문서에서 왔다 |
| `customIndexedColors.xlsx` | 글 순서 14 → 15/39 | 실행마다 흔들리는 문서(together.md) |
| `56644.xlsx` | 글자 재현 0.97230 → 0.97175(1,841글자 중 1글자) | 측정 조건 차이. 한 건 채점으로 지금 코드와 6c0abcc 코드(`git archive` 사본에서 import한 것을 확인함)를 네 번씩 채점하니 여덟 번 모두 0.97175였다. 오늘 환경에서는 병합 전 코드도 같은 값을 내므로 병합 회귀가 아니다. 6c0abcc 측정 때와 달라진 원인은 확인하지 못했다 |

한 건 채점은 together.md와 같은 방식(`pipeline.run_bench`에 한 줄짜리 목록을 넘기는 측정용 스크립트, 저장소에 넣지 않음)으로 했다.

### ODL 200건(PDF)

명령: `DOCENGINE_OCR_MODEL_DIR=/home/kwh1019/proj/docengine/data/models/ocr uv run python tools/measure_m2.py odl --out data/bench/odl-together2-49dcaeb`(변환 61.0초)

| 척도 | 6c0abcc | 이 노드 |
|---|---|---|
| 종합 | 0.8956 | 0.8956(0.895645) |
| 표 TEDS | 0.7521 | 0.7521(0.752117), 표 정답 42건 |
| 표 TEDS-S | 0.7631 | 0.7631 |
| NID | 0.9452 | 0.9452 |
| 제목 MHS | 0.7992 | 0.7992 |
| 제목 F1 | 0.6762 | 0.6762(정밀 0.6256, 재현 0.7358, 찾음 227, 맞음 142, 정답 193) |

문서 200건, 읽지 못함 0.

### md 본문 보존(REQ-PAR-033)

명령: `cd /home/kwh1019/proj/docengine-mission/together2 && PYTHONPATH=tests REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run python <scratchpad>/md/understand_all.py`(629초). `understand_all.py`는 기준선부터 써 온 측정 스크립트를 고치지 않고 복사한 사본이다(sha256 앞 16자리 a4394de0bd9ff38e). review-fixes 뒤로 판정 도우미가 든 시험 파일이 `tests/external_inputs.py`를 import하므로 `PYTHONPATH=tests`를 더했다.

| 척도 | 6c0abcc | 이 노드 |
|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 |
| 누락 | 0 | 0 |
| 초과(중복) | 448 | 448 |
| 불일치 문서 | 23 | 23 |
| 청크 / 1,200자 상한 초과 / 스키마 오류 / 상자 없는 청크 | 9,645 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 |

불일치 문서 23건의 문서별 누락·초과 값이 6c0abcc와 모두 같다(`data/bench/md-bad-49dcaeb.json`). 청크가 603개 늘어난 것은 제목 판정으로 절이 나뉜 결과다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together2-49dcaeb`(같은 명령으로 `-r2`, `-r3`도 측정)

| 척도 | 기준 | 6c0abcc | 이 노드 1·2·3회 |
|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.204초 | 0.200 · 0.201 · 0.203초, 기준 안 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.171초 | 0.195 · 0.163 · 0.164초, 기준 안 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.0587초 | 0.0595 · 0.0603 · 0.0616초, 기준 안 |

쪽 이동은 6c0abcc 값이 이 노드의 세 값 사이에 있어 흔들림으로 본다. 쪽 보기 생성(정본을 `/v1/render`로 보내 svg 한 쪽을 받기까지)은 세 번 모두 6c0abcc보다 높아, 같은 시각에 커밋별 코드 사본(`git archive`)을 번갈아 측정했다.

| 코드 | 쪽 보기 생성 p95 |
|---|---|
| 6c0abcc | 0.0588 · 0.0586초 |
| caf9d41(table-guard 끝) | 0.0591 · 0.0592초 |
| c25f033(server-keys 끝) | 0.0597 · 0.0608초 |
| 49dcaeb(합친 코드) | 0.0595 · 0.0606초(위 세 값과 합쳐 다섯 번 0.0595~0.0616초) |

server-keys가 들어간 코드의 값이 모두 그 전 코드보다 높고 두 무리가 겹치지 않는다. 쪽 보기 생성이 1~2ms(2~4%) 느려진 것은 server-keys 병합에서 왔다(측정함). server-keys는 `/v1/render`에도 서명 검사와 요청 크기 상한을 더했으므로 그 비용으로 추론한다(코드 단위로 나눠 재지는 않았다). 값은 기준 0.3초 안이다.

## 합친 커밋의 결함·호환·제목 확인(c3)

### 변환 서버(D1·D20·D21·D22·D2)

`mission/server-keys`의 `data/bench/server-keys/live_check.py`와 `serve.py`를 scratchpad에 복사해(고치지 않음) 49dcaeb 코드로 실제 uvicorn 서버 다섯 개(127.0.0.1:18640~18644)를 띄워 확인했다. 실행은 `ulimit -v 3500000`을 건 하위 셸에서 했다. 끝난 뒤 다섯 포트가 모두 닫혔다. 결과: `data/bench/server-live-49dcaeb/live-49dcaeb.json`.

| 결함 | 확인 | server-keys 보고(c25f033) | 이 노드 |
|---|---|---|---|
| D1 | 맞는 비밀번호 요청이 변환 중일 때 틀린 비밀번호 요청(3회), 보관을 켠 서버의 틀림·맞음 교차 | 틀린 요청 422, 맞는 결과를 받지 않음 | 같음(3회 모두 422, 받은 본문이 다름) |
| D20 | 틀린 요청을 먼저 보내고 맞는 요청(3회) | 맞는 요청 200 | 같음 |
| D21 | 보관을 켠 서버에 같은 바이트를 a.csv·a.txt·a.csv로 | csv·txt·csv | csv·txt·csv |
| D22 | 서명 비밀값을 준 서버의 서명 없는 convert·render·locate, 상한 1024바이트 서버의 서명한 render·locate | 401·401·401, 413·413 | 같음 |
| D2 | 상한 1024바이트 서버에 길이를 알리지 않은(chunked) 본문 128MiB를 보냄 | 413, 서버 RSS 그대로 | 413(VmHWM 59,384 → 59,512KiB), 서명 없음 401, 틀린 서명 413 |
| D4·D18 | 형식이 틀린 key, Starlette 전역 spool 상한 | 400·400·200, 1,048,576 그대로 | 같음 |

### 표 격자 재현 입력

`mission/table-guard`의 재현 입력 두 개(scratchpad 사본, sha256 앞 16자리 01046fb8f7377f97·da517aafa562d881)를 경로마다 따로, `ulimit -v 3500000`을 건 하위 셸에서 하나씩 읽었다. 결과: `data/bench/table-guard-recheck-49dcaeb.jsonl`.

| 입력 | parse | md | flatten | chunk | 최대 RSS(호출자·엔진) | 메시지 |
|---|---|---|---|---|---|---|
| hwp 64,000B, 표 10000×10000 | LIMIT_EXCEEDED | LIMIT_EXCEEDED | LIMIT_EXCEEDED | LIMIT_EXCEEDED | 52 · 80MiB | 격자 자리 1억 개가 칸 40개로 허용하는 66,176개를 넘었다 |
| ods 756B, 10000×100, 값 칸 2 | LIMIT_EXCEEDED | LIMIT_EXCEEDED | LIMIT_EXCEEDED | LIMIT_EXCEEDED | 51 · 51MiB | 격자 자리 100만 개가 칸 2개로 허용하는 65,568개를 넘었다 |

md·flatten·chunk는 `api.parse`를 거치므로 엔진 검사에서 멈춘다. 정본을 직접 주는 길의 뒤쪽 검사는 table-guard 시험(`test_req_eng_004_table_grids.py`, 전체 pytest에 포함)이 본다.

### 호환 계층

| 검사 | 노드 보고 | 이 노드 |
|---|---|---|
| 호출 모양 시험 | 17 통과 · 6 xfail | 17 통과 · 6 xfail |
| 계약 기준 signatures | 통과 30 · 결함 0 | 통과 30 · 결함 0 · 검사불가 0 |

### 제목

측정용 스크립트(저장소에 넣지 않음)로 문서마다 `api.parse` → 정본 제목 수, `api.to_markdown`을 CommonMark로 읽은 제목 블록 수, `api.chunk`(기본 상한 1,200글자)의 청크 수와 `section_path`가 채워진 청크 수를 기록했다. 결과: `data/bench/titles-h1-49dcaeb.jsonl`, `data/bench/titles-company13-49dcaeb.jsonl`.

| 묶음 | hwp-headings 보고 | 이 노드 |
|---|---|---|
| H1 548건 제목(암호 문서는 암호를 넘김) | 3,509 | 3,509 |
| H1 암호 문서 2건 제외 제목 | 3,438 | 3,438 |
| H1 청크 / 경로 채움(암호 포함, big_file 포함) | 13,098 / 8,098 | 13,098 / 8,098 |
| H1 청크 / 경로 채움(암호 2건·big_file 제외 545건) | 10,138 / 7,990(78.8%) | 10,138 / 7,990(78.8%) |
| H1 547건(big_file만 제외) 청크 / 경로 채움 | - | 10,248 / 8,098(79.0%) |
| 회사 표본 13건 제목 / 제목 0개 문서 | 428 / 2건(d09, d27) | 428 / 2건(d09, d27) |
| 회사 표본 13건 청크 / 경로 채움 | 1,309 / 1,184(90.5%) | 1,309 / 1,184(90.5%) |

- 정본 제목 수와 md 제목 블록 수: md 첫머리의 YAML 앞머리는 닫는 `---` 때문에 CommonMark가 제목 블록 하나로 읽으므로 모든 문서에서 1을 뺐다. 그러면 547건은 두 수가 같다. 남은 1건(hwpjs `outline` 시험 파일)은 정본 제목 15개 가운데 7~9단계 5개를 md 규격대로 굵은 문단으로 내므로 6단계 이하 제목 10개와 md 제목 블록 10개가 같다. 548건 모두 「6단계 이하 정본 제목 수 = md 제목 블록 수」다.
- 회사 표본 13건의 문서별 제목·청크·경로 값도 hwp-headings 기록의 「끔(기본)」 열과 모두 같다.
- 경로가 채워진 비율이지 맞는 비율이 아니다. 맞는 비율은 hwp-headings 노드가 조정용 표본에서만 쟀다.

### hwpx

`api.parse("/home/kwh1019/tools/hwp-corpus/_clones/hwpjs/legacy/rust/documents/docs/public/demo/noori.hwpx")` → `MISSING_COMPONENT: hwpx 형식의 주 엔진이 설치되지 않았다`.

## together.md 대비 요약

| 묶음 | 비교 대상 | 낮아진 값 | 보고서(`/home/kwh1019/proj/docengine-mission/together2/data/bench` 아래) |
|---|---|---|---|
| 시험 | 6c0abcc | 없음(2,221 통과, 실패 0). 말뭉치 없는 경로도 실패 0 | - |
| H1 548건 | 6c0abcc r2 | 없음(문서 548건 값이 모두 같음) | `h1-together2-d378758/report.json` |
| 오피스 112건 | 6c0abcc | 척도 몫은 TH-12 pptx 쪽 나눔 50 → 48뿐이고 흔들리는 문서 `numfmt.pptx`에서 왔다. 문서 단위로는 `56644.xlsx` 글자 재현 1글자가 낮고, 병합 전 코드도 오늘 같은 값을 낸다 | `office-together2-d378758/report.json` |
| ODL 200건 | 6c0abcc | 없음 | `odl-together2-49dcaeb/odl.json` |
| md 본문 보존 | 6c0abcc | 없음(문서별 값까지 같음) | `md-understand_all-49dcaeb.out`, `md-bad-49dcaeb.json` |
| 성능 TH-51·53 | 6c0abcc | TH-53 쪽 보기 생성 p95 0.0587 → 0.0595~0.0616초. server-keys 병합에서 왔고 기준(0.3초) 안이다 | `perf-together2-49dcaeb*/perf.json` |
| 서버·표 격자·호환·제목·hwpx | 노드 보고 | 없음(모두 같음) | `server-live-49dcaeb/`, `table-guard-recheck-49dcaeb.jsonl`, `titles-*-49dcaeb.jsonl` |

## 측정하지 못한 것

- 형식별 뷰어 확인(together.md c3의 화면 찍기)은 이번 끝선에 없어 다시 하지 않았다.
- `56644.xlsx`가 6c0abcc 측정 때 0.97230을 냈다가 오늘은 병합 전 코드도 0.97175를 내는 원인은 확인하지 못했다.
- 쪽 보기 생성이 느려진 1~2ms를 server-keys의 어느 검사가 쓰는지는 나눠 재지 않았다.
