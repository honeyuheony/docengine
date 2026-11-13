# mission-1 together 노드: 합친 커밋의 시험·재측정·형식별 뷰어 확인

`mission/together`는 `feat/001-m0-m1-foundation`(47aee59)에서 갈라진 브랜치다. 여기에 변경 노드 네 브랜치를 아래 순서로 `git merge --no-ff`로 합쳤고, 합친 커밋 6c0abcc에서 전체 시험을 돌리고 성능·품질 값을 다시 측정했다. 네 브랜치는 모두 통합 브랜치 `mission/integrate`(f748ddd)를 이미 포함한다. 새 기능은 만들지 않았고, 합치면서 고친 코드도 없다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/md-fidelity`(9c5f7e4): md·청크 결함 수정 | 4e55b19 | 없음 |
| 2 | `mission/compat-skeleton`(2e970f1): `src/docparse` 호환 패키지, 추출 스크립트 | 7b3b0f8 | `HANDOFF.md` 1곳 |
| 3 | `mission/pdf-structure`(82baac7): PDF 제목·표 규칙 | 6fca52a | `HANDOFF.md` 2곳 |
| 4 | `mission/office`(79cd837): 글꼴 바꾸기 규칙 | 6c0abcc | 없음 |

- 충돌은 모두 `HANDOFF.md`에서 rea-hwp를 공개 저장소 커밋 cb266bb로 고정한다는 같은 사실을 양쪽이 다른 문장으로 적은 곳이었다. 기존 줄을 그대로 두고 상대 브랜치가 덧붙인 문장이나 하위 항목을 뒤에 남겨 양쪽 글을 모두 살렸다.
- `pyproject.toml`은 자동으로 병합되었다. rea-hwp git 고정(`rev = "cb266bb02cbb…"`)과 compat-skeleton의 `module-name = ["docengine", "docparse"]`가 함께 남아 있고, `uv.lock`도 cb266bb git 출처를 가리킨다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 6개, WSL2, 메모리 16GB). 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras`, `viewer`는 `npm ci && npm run build` |
| 자료 | `/home/kwh1019/.herdr/worktrees/docengine/night-2026-11-07/data`의 하위 항목(`requirements-rev135.txt` 포함)을 이 worktree의 `data/`에 기호 링크로 연결했다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(sha256:9a352964fff1) |
| 기계 부하 | 측정 스크립트가 시작 전에 1분 부하가 1.5 아래로 2분 머무는지 10초 간격으로 확인했다(07:44 시작 때 0.55). 측정 중 30초마다 121번 기록한 결과 다른 worktree의 pytest·bench는 한 번도 잡히지 않았다. 1분 부하 최대는 H1 4.10, 오피스 5.39(`--jobs 3`), md 2.40, perf 2.39였다 |

## 시험(c1)

| 검사 | 결과 | 명령 |
|---|---|---|
| 전체 pytest | 1,930 통과, 실패 0, 건너뜀 0(7분 0초), 경고 1건(starlette의 httpx 사용 안내) | `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' uv run pytest -q` |
| 뷰어 인수 시험 | 16건 통과, 실패 0 | `npm --prefix viewer run test:acceptance` |
| ruff | 통과, `ruff format --check src tests` 259개 파일 그대로 | `uv run ruff check src` |
| mypy | 128개 파일 문제 없음 | `uv run mypy src` |

기준선(b69d795)의 1,831건보다 99건 많은 것은 네 브랜치가 더한 시험이다.

## 재측정(c2)

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline /home/kwh1019/proj/docengine/data/bench/h1-rea-hwp-0.2.13/report.json --out data/bench/h1-together-6c0abcc`

| 척도 | d749e80·b69d795 | 6c0abcc 1회째 | 6c0abcc 2회째(r2) | 분자/분모(6c0abcc) |
|---|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | 99.352% | 4,909,959/4,942,005 |
| TH-11 | 99.041% | 99.041% | 99.041% | 5,700,026/5,755,217 |
| TH-13 | 97.2495 | 95.8770(선별 10건 중 1건 검사불가) | 97.2495(검사불가 0) | - |
| TH-42 | 99.99924%, 미달 | 99.99924%, 미달 | 99.99924%, 미달 | 5,401,268/5,401,309 |
| TH-44 | 99.113% | 99.113% | 99.113% | 5,252/5,299 |

보고서: `data/bench/h1-together-6c0abcc/report.json`(07:44~08:10, 1,556초), `data/bench/h1-together-6c0abcc-r2/report.json`(09:05~09:31, 1,566초. 시작 전 1분 부하 0.41, 측정 중 최대 3.23). 1회째의 문서 548건 값은 d749e80과 문서마다 모두 같았다(나빠진 문서 0, 나아진 문서 0).

1회째 TH-13이 낮은 까닭은 측정 도구의 일시적 실패다. 잉크 F1(쪽을 그림으로 그려 정답 PDF와 잉크 픽셀이 겹치는 정도를 F1로 낸 값)은 선별 10건을 합산한다. 그중 `h1:oss/rhwp/exam_kor` 한 건에서 headless chromium이 `Page.captureScreenshot: Unable to capture screenshot`을 내어 그 문서가 검사불가로 빠지고, 남은 9건만 합산되었다. 다음 세 가지로 회귀가 아님을 확인했다.

- 6c0abcc에서 exam_kor 한 건을 같은 함수(`pipeline._ink_document`)로 두 번 다시 측정하니 두 번 모두 F1 98.37886745456854(브라우저 SVG 97.5835, HTML 97.7123)로 d749e80과 소수점 끝자리까지 같았다.
- 선별 10건 전체를 같은 함수로 다시 합산한 TH-13은 97.2495127412256으로 d749e80과 같았다.
- `mission/integrate`와 6c0abcc 사이에 바뀐 `src/docengine` 파일은 docx·pdf 엔진, 조판 백엔드, 글꼴, 청크·md뿐이고, hwp 엔진과 쪽 보기 코드는 바뀌지 않았다.

깨끗한 보고서를 얻으려고 같은 명령으로 H1 전체를 한 번 더 측정했다(r2, `--out data/bench/h1-together-6c0abcc-r2`). r2에서는 여섯 척도가 모두 d749e80과 소수점 끝자리까지 같고, TH-13도 검사불가 0건으로 97.2495127412256이다. 문서 548건의 채점 값도 모두 같다(다른 필드는 d749e80 보고서에 없던 `truth_pages`·`format` 두 필드뿐이다). c2의 H1 값은 r2 보고서를 근거로 삼는다.

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=/home/kwh1019/proj/docengine-mission/together/data uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together-6c0abcc`(08:10~08:29, 1,158초)

기대값은 `mission/office`의 `/home/kwh1019/proj/docengine-mission/office/data/bench/office-mission-f40588e/report.json`이다.

| 척도 | 몫 | f40588e(기대값) | 6c0abcc | 기준 |
|---|---|---|---|---|
| 문서 통과 | 전체 | 83/112 | 83/112 | - |
| TH-05 | docx 무결 | 22/37 | 22/37 | ≥ 95% |
| TH-05 | docx 쪽 수 일치 | 27/37 | 27/37 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 11/12 / 12/12 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 39/45 / 10/12 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 6,382/6,388 = 99.9061%(b69d795 기준선, f40588e 보고서에는 이 몫이 없음) | 6,382/6,388 = 99.9061% | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,435,802/5,883,706 | 1,435,802/5,883,706 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 132/1,391 | 129/1,391 | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,205/3,717 | 1,205/3,717 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 48/61 | 50/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,386,306/5,486,854 | 5,386,312/5,486,854 | - |
| TH-11 | 글줄 재현 | 1,437,271/6,159,627 | 1,437,268/6,159,627 | - |

격자 보기 몫은 점수판이 재지 않으므로 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(통과 294, 실패 0, 검사불가 0).

문서 단위 대조: 112건 가운데 값이 하나라도 바뀐 문서는 두 건이고, 두 건 모두 나빠진 값이 있다. 나머지 110건은 보고서의 모든 값(처리 시간 제외)이 기대값과 같다.

| 문서 | 바뀐 값 | 판단 |
|---|---|---|
| `numfmt.pptx` | 글자 원점 20 → 17/90, 쪽 나눔 3 → 5/9, 글 순서 52 → 58/76, 글자 재현 0.868 → 0.908 | 실행마다 흔들리는 문서(아래) |
| `customIndexedColors.xlsx` | 글자 재현 0.5128 → 0.4872(39글자 중 20 → 19) | 실행마다 흔들리는 문서(아래) |

- `numfmt.pptx`의 글자 원점은 슬라이드의 시각 필드 때문에 실행마다 흔들린다(기준선 문서에서 같은 커밋 한 건 채점 15~18/90을 확인했다). 이번 전체 채점 값 17/90은 그 범위 안이다. TH-12 pptx 원점의 3글자 차이는 모두 이 문서에서 왔다.
- `customIndexedColors.xlsx`는 같은 코드에서도 값이 흔들린다. 한 건만 채점하는 스크립트(`pipeline.run_bench`에 이 문서 한 줄짜리 목록을 넘김)로 6c0abcc 코드에서 네 번 채점하니 0.5128, 0.5128, 0.4872, 0.4872였고, `mission/office`(79cd837, `git archive`로 푼 사본) 코드에서 네 번 채점하니 0.5128, 0.5385, 0.5128, 0.4872였다. 병합 전 코드에서도 같은 폭으로 흔들리므로 병합 회귀가 아니다. 흔들림의 출처는 확인하지 못했다.
- TH-10이 6글자 높고 TH-11이 3글줄 낮은 것도 이 두 문서의 차이에서 왔다.

### ODL 200건(PDF)

명령: `DOCENGINE_OCR_MODEL_DIR=/home/kwh1019/proj/docengine/data/models/ocr uv run python tools/measure_m2.py odl --out data/bench/odl-together-6c0abcc`(변환 57.9초)

| 척도 | b69d795(기준선) | 기대값(pdf-structure) | 6c0abcc |
|---|---|---|---|
| 종합 | 0.8778 | 0.8956 | 0.8956(0.895645) |
| 표 TEDS | 0.7084 | 0.7521 | 0.7521(0.752117), 표 정답 42건 |
| 표 TEDS-S | 0.7216 | - | 0.7631 |
| NID | 0.9389 | - | 0.9452 |
| 제목 MHS | 0.7573 | - | 0.7992 |
| 제목 F1 | 0.6222 | 0.6762 | 0.6762(정밀 0.6256, 재현 0.7358, 찾음 227, 맞음 142, 정답 193) |

문서 200건, 읽지 못함 0.

### md 본문 보존(REQ-PAR-033)

명령: `cd /home/kwh1019/proj/docengine-mission/together && uv run python <scratchpad>/md/understand_all.py`. `understand_all.py`는 기준선과 md-fidelity 노드가 쓴 m1 lane의 측정 스크립트를 고치지 않고 복사한 사본이다(sha256 앞 16자리 a4394de0bd9ff38e로 원본과 같음). H1 547건(16,384쪽 문서 제외)을 청크로 나누고, 청크 글을 markdown-it으로 다시 읽어 센 글자 수를 문서 모델 본문 글자 수와 비교한다(08:30~08:40, 625초).

| 척도 | b69d795(기준선) | 기대값(md-fidelity 9e7e3b8) | 6c0abcc |
|---|---|---|---|
| 비교한 글자 | 3,877,603 | 3,877,643 | 3,877,643 |
| 누락 | 46 | 0 | 0 |
| 초과(중복) | 516 | 448 | 448 |
| 불일치 문서 | 30 | 23 | 23 |
| 청크 / 1,200자 상한 초과 / 스키마 오류 / 상자 없는 청크 | 9,643 / 0 / 0 / 0 | 9,645 / 0 / 0 / 0 | 9,645 / 0 / 0 / 0 |

남은 초과 448글자는 md-fidelity 노드가 측정 방법 쪽 원인(각주 계속 줄을 각주 확장 없는 파서가 코드 블록으로 읽음, 그림 대체 글)으로 분류한 값이다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=/home/kwh1019/tools/hwp-corpus uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together-6c0abcc`(100초). 표본 30건·반복 5회·seed 0은 d749e80 측정(`/home/kwh1019/proj/docengine/data/bench/perf-d749e80-full/perf.json`)과 같다. 기준 장비가 아니므로 기준 안인지와 d749e80 대비를 함께 적는다.

| 척도 | 기준 | d749e80 | 6c0abcc | 표본 |
|---|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.218초 | 0.204초(0.2035), 기준 안 | 150 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.188초 | 0.171초, 기준 안 | 85 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.072초 | 0.059초, 기준 안 | 150 |

## 형식별 뷰어 확인(c3)

이 worktree에서 변환 서버(`docengine serve --host 127.0.0.1 --port 18761`, 조판 백엔드는 위 Docker LibreOffice, OCR 모델 `DOCENGINE_OCR_MODEL_DIR` 켬)와 기본 뷰어 화면(`viewer/dist/app` 사본을 `python3 -m http.server 18762`로 제공)을 운영자의 앱과 다른 프로세스로 띄웠다. 형식마다 표본 한 건을 `/v1/convert`(package)로 변환해 뷰어로 열고, headless chromium(1280×1000)으로 첫 쪽을 찍었다. 글 선택은 첫 쪽 글 층에서 글자가 가장 많은 줄(한국어 줄 우선)을 마우스로 끌어 선택하고, 선택된 문자열이 같은 서버의 정본 JSON(`outputs=canonical`) 요소 글과 같은지 비교했다. 확인을 마친 뒤 두 서버를 내렸고, 두 포트가 닫히고 연결이 거부되는 것(curl 종료 코드 7)을 확인했다.

결과 쪽: `data/bench/together-6c0abcc/index.html`(사진과 `viewer.json`이 같은 폴더에 있다).

| 형식 | 파일 | 쪽 수 | 글 선택(줄 안쪽에서 끌기) | 보인 문제 |
|---|---|---|---|---|
| hwp | `kr_156489671_196610436.hwp`(기획재정부 보도자료) | 9 | 정본 글과 같음 | 오른쪽 위 로고가 잘림(정답 PDF는 온전함), 표 글꼴이 명조 계열 대신 고딕 계열 |
| docx | `poi__bug59058.docx` | 52 | 정본 글과 같음(첫 글자 N 하나는 끌기 시작점에 걸려 빠짐) | Times New Roman이 다른 글꼴로 대체됨, 쪽 맞춤(88%)에서 줄을 끌면 마지막 단어만 선택됨 |
| xlsx | `style-alternate-content.xlsx`(한국어 신청서) | 0(흐름 보기) | 정본 글과 같음 | 인쇄 보기가 아니라 격자 내용을 흐름 보기 HTML 표로 보여 줌, 칸 선 없음, 쪽 칸 「1 / 0」, 「쪽 맞춤」을 누르면 스크립트 오류 |
| pptx | `tdf158512.pptx` | 2 | 정본 글과 같음(첫 단어 Slide는 선택되지 않음) | 그림의 투명 배경이 검게 나옴, 둘째 슬라이드에서 그림이 정답보다 커서 글을 가림 |
| pdf | `kr_156369027_189350831.pdf`(행정안전부 보도자료, 한글 프로그램이 인쇄한 PDF) | 7 | 정본 글과 같음(줄 끝에서 끌어도 같음) | 눈에 띄는 문제 없음 |
| 이미지 | `kr_156369105_189357831` 1쪽을 150dpi로 그린 PNG(보건복지부 보도자료) | 1 | 정본 글과 같음 | 줄 왼쪽 끝에서 끌면 아무것도 선택되지 않음 |

- 오피스 말뭉치에는 한국어 pptx·docx가 없어 pptx는 오피스 정답 채점을 통과한 영어 표본을, docx는 쪽 수가 맞춰진 `poi__bug59058.docx`를 골랐다. 데이터 폴더에 한국어 PDF와 한국어 글 이미지가 없어, PDF는 H1 말뭉치의 정답 PDF(한글 프로그램이 인쇄한 공공 문서)를, 이미지는 다른 공공 문서 정답 PDF의 첫 쪽을 150dpi PNG로 그린 것을 썼다.
- xlsx는 쪽 그림이 없는 흐름 보기만 나오므로, 흐름 보기 iframe 안의 표 칸 글을 끌어 선택했다. 이 iframe은 스크립트를 막아 두어 Playwright 마우스 입력이 끌기 도중 멈추므로, 여섯 형식 모두 CDP(브라우저 개발자 프로토콜) 마우스 입력을 직접 보내 끌었다.
- 줄 첫머리 선택 문제: pdf를 뺀 다섯 형식에서 줄 왼쪽 끝부터 끌면 줄 앞부분이 빠지거나(hwp 「김명규」, docx 줄 대부분), 다른 줄 글이 잡히거나(pptx), 아무것도 선택되지 않았다(이미지). 글 층의 공백 span이 앞 글자 옆이 아니라 줄 전체나 다른 위치의 상자를 받아 줄 첫머리 글자를 덮기 때문이다(첫 쪽 공백 span 가운데 앞 글자 오른쪽에 붙지 않은 것: 이미지 30/30, docx 23/23, pptx 19/19, hwp 106/111, pdf 6/6. pdf는 공백이 적어 선택에 영향이 없었다). 글 층 코드(`src/docengine/view`)는 `mission/integrate`와 6c0abcc 사이에 바뀌지 않았으므로 병합 전부터 있던 동작이다(코드 비교로 추론함, 병합 전 커밋에서 직접 찍지는 않았다).

## 기준선 대비 요약

| 묶음 | 비교 대상 | 낮아진 값 | 보고서 |
|---|---|---|---|
| 시험 | b69d795 | 없음(1,930 통과, 실패 0) | - |
| H1 548건 | d749e80·b69d795 | 없음(r2). 1회째 TH-13은 화면 캡처 실패로 1건 검사불가였고 다시 잰 값은 같다 | `data/bench/h1-together-6c0abcc-r2/report.json` |
| 오피스 112건 | f40588e | 척도 값은 TH-12 pptx 원점 132 → 129뿐이다. 문서 단위로는 2건이 나빠졌고 둘 다 같은 코드에서 흔들리는 문서다 | `data/bench/office-together-6c0abcc/report.json` |
| ODL 200건 | pdf-structure 기대값 | 없음 | `data/bench/odl-together-6c0abcc/odl.json` |
| md 본문 보존 | md-fidelity 기대값 | 없음 | `data/bench/together-6c0abcc/md-understand_all.out` |
| 성능 TH-51·53 | d749e80 | 없음(세 값 모두 빨라졌고 기준 안) | `data/bench/perf-together-6c0abcc/perf.json` |

모든 경로는 `/home/kwh1019/proj/docengine-mission/together` 기준이다.
