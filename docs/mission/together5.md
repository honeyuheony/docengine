# mission-5 together5 노드: 다섯 번째 묶음을 합친 커밋의 시험·재측정

`mission/together5`는 `feat/001-m0-m1-foundation`의 18f2f1f(네 번째 묶음까지 합친 커밋)에서 갈라진 브랜치다. 여기에 다섯 번째 묶음의 노드 다섯 브랜치를 `git merge --no-ff`로 합쳤다. 이번 묶음은 회사 대조 없이 이 기계에서 잴 수 있는 항목으로 docengine을 고쳤다. 다섯 노드는 다음과 같다.

- guard5: 엔진 프로세스에 형식별 주소 공간 상한(`RLIMIT_AS`)을 걸고, 명령줄·서버의 출력 생성을 그 프로세스 안으로 옮기고, hwpx 엔진을 다시 등록했다.
- pdf5: PDF 엔진의 표·제목·글줄 규칙을 고쳤다.
- viewer5: 뷰어 글 층의 공백 상자, 흐름 보기의 쪽 맞춤·CSP 오류, PDF 그림의 소프트 마스크(투명도 마스크)를 고쳤다.
- bigfile5: hwp 쪽 옮기기에 문서 단위 캐시(`DocumentCache`)를 두고, 글 층·연결 조회 색인을 정본의 약한 참조로 묶었다.
- reahwp5: rea-hwp 고정을 표 열 격자 수정이 든 b81523f(0.2.22)로 올렸다.

합친 결과 텍스트 충돌은 없었고, 합친 뒤 고쳐야 할 맞물림 문제도 찾지 못했다. 시험과 측정은 합친 커밋 f486088에서 했다. 그 뒤 커밋은 `pyproject.toml`의 주석 한 줄과 문서(이 문서, README)만 바꾼다. big_file 두 번째 단독 실행부터의 측정(정본을 버린 뒤 RSS, 엔진 프로세스 메모리, 형식별 화면, 청크 절 경로)은 그 주석을 고친 작업 트리에서 했고, `src`와 설치된 rea-hwp는 f486088과 같다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/guard5`(ccdcc34) | ced3553 | 없음 |
| 2 | `mission/pdf5`(ae242d1) | 723be1c | 없음 |
| 3 | `mission/viewer5`(cd3ce0e) | e99a321 | 없음 |
| 4 | `mission/bigfile5`(8fe967b) | 7d13e6c | 없음(`src/docengine/view/text_layer.py`는 자동 병합) |
| 5 | `mission/reahwp5`(c51860d) | f486088 | 없음 |

다섯 브랜치의 끝 커밋이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. 두 브랜치 이상이 함께 바꾼 파일은 `src/docengine/view/text_layer.py` 하나다. 문서는 노드마다 자기 파일(`docs/mission/<노드>.md`)만 더했고, README는 guard5만 바꿨다.

## 맞물림 정리

파일이 겹치지 않아도 의미가 겹치는 곳 세 군데를 코드와 측정으로 확인했다. 세 곳 모두 고칠 것이 없었다.

### 1. 글 층의 공백 상자(viewer5)와 쪽별 구간 표(bigfile5)

viewer5는 `_segment`가 대응표 없는 구간(대부분 공백)을 앞 글자 끝부터 뒤 글자 앞까지 두게 했다(`_between_glyphs`). bigfile5는 `_page_segments`가 쪽마다 모든 요소를 다시 나누지 않고, 정본마다 한 번 나눈 쪽 → (요소, 구간) 표(`_segments_by_page`)를 쓰게 했다. 합친 파일에서 두 경로는 같은 `_segments(element, runs)`를 부르고, `runs`의 모양(글자 조각 id → (쪽, `GlyphRun`))도 같다. 그래서 viewer5의 규칙은 bigfile5의 표에도 그대로 들어간다.

- bigfile5의 `tests/unit/view/test_text_layer_split.py`는 표에서 꺼낸 구간과 예전 방식(`_selected_segments`)으로 나눈 구간이 같은지 본다. 합친 코드에서 이 시험이 통과하므로, viewer5 규칙이 든 구간도 두 방식에서 같다.
- viewer5의 형식별 화면 측정을 합친 코드로 다시 했다(아래 「노드 값 재확인」). 글 층 상자 값이 viewer5 끝 측정과 소수 둘째 자리까지 같다.

### 2. PDF 엔진(viewer5의 그림, pdf5의 표·제목·글줄)

viewer5는 `engines/pdf/engine.py`·`images.py`·`objects.py`(그림 객체 읽기)를, pdf5는 `structure.py`·`tables.py`·`text.py`(글줄·표·제목 판정)를 바꿨다. 두 쪽은 `page_objects`의 인자 하나(문서 핸들)만 맞닿고, 글줄·표 판정은 그림 바이트를 쓰지 않는다.

- ODL 200건의 예측 markdown 200개가 pdf5의 마지막 측정(`odl-r9`, pdf5 worktree)과 바이트까지 같다. 그래서 viewer5의 그림 변경은 ODL 점수에 닿지 않는다.
- 오피스 112건의 엔진 결과 파일이 viewer5 끝 측정과 다른 문서는 흔들리는 두 문서와 pdf5가 보고한 `56644.xlsx`(쪽 모델 글자 조각 나눔만 바뀜)뿐이다(아래 「오피스 정답 112건」).

### 3. 엔진 실행 경로(guard5)와 hwp 문서 캐시(bigfile5)

guard5는 엔진 프로세스에 hwp5 6,144MiB 상한을 걸었다. 근거는 big_file(16,384쪽)의 엔진 프로세스 VmPeak 4,174MiB(정본 JSON·뷰 패키지까지)였다. bigfile5의 `DocumentCache`는 같은 엔진 프로세스 안에서 문서 한 건 동안 그림 바이트·해시와 그릴 글을 들고 있다. 합친 코드에서 `docengine package <big_file>`을 돌리며 자손 프로세스의 `/proc/<pid>/status`를 50ms마다 읽었다(guard5의 측정 스크립트 사본, 저장소에 넣지 않음).

| 프로세스 | VmPeak(MiB) | VmHWM(MiB) |
|---|---:|---:|
| 엔진 프로세스 | 3,664 | 3,257 |
| 명령줄 프로세스 | 756 | 721 |

엔진 프로세스는 상한 아래 2,480MiB의 여유가 있고, 명령은 91.5초에 종료 코드 0으로 끝났다(`data/bench/peak-together5-f486088/big-package.json`). guard5가 상한을 정할 때 잰 VmPeak(4,174MiB)보다 낮고, 시간도 guard5가 잰 같은 문서의 명령줄 parse(211~217초)보다 짧다. bigfile5가 쪽마다 같은 그림을 다시 풀던 일을 없앤 효과로 추론한다.

### 고친 것

| 커밋 | 내용 |
|---|---|
| 41a514c | `pyproject.toml`의 rea-hwp 고정 주석이 「cb266bb는 … 0.2.21」로 남아 있어, 고정 값 b81523f(0.2.22)를 설명하게 고쳤다. reahwp5가 `rev`만 바꾸고 주석은 그대로 두었다. 주석이므로 `uv lock --check`가 그대로 통과한다 |

기존 시험의 단언·기대값은 바꾸지 않았다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| rea-hwp | 0.2.22. `site-packages/rea_hwp`에 git 설치되었고 `direct_url.json`의 `commit_id`가 b81523f다. 빈 uv 캐시로 `--reinstall-package rea-hwp`를 돌려 공개 저장소에서 git fetch로 받아 빌드하는 것을 확인했다. 공개 저장소의 `feat/docengine-table-grid` 브랜치에 b81523f가 있다 |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 연결했다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(sha256:2acc0dd9e294) |
| 기계 부하 | 1분 부하가 측정 내내 대체로 1~4였다. 무거운 실행은 한 번에 하나만 돌렸고, 시작 전 `free -m`으로 가용 메모리를 확인했다 |

브라우저(chromium)로 그리는 척도(TH-14·TH-51·TH-53)는 기계의 글꼴과 성능을 따르므로 together4가 아니라 이 기계에서 18f2f1f로 잰 값과 비교했다. 18f2f1f의 H1·오피스 값은 viewer5가 이 기계에서 같은 명령으로 잰 보고서(viewer5 worktree의 `data/bench/viewer5/h1-base-18f2f1f/report.json`, `data/bench/viewer5/ukgt-solo-base/report-solo.json`)를 썼다. 성능은 18f2f1f 기록이 없어 이 노드가 다시 쟀다.

## 시험(c1)

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,546 통과, 실패 0, 건너뜀 0(31분 14초) | `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> uv run pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,030 통과, 실패 0, 건너뜀 516(말뭉치 507, LibreOffice 6, 계약 JSON 2, KaTeX 1)(15분 29초) | `REA_HWP_CORPUS=<없는 폴더> uv run pytest -q -rs -p no:cacheprovider` |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0 | `npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests` 통과, `ruff format --check src tests` 306개 파일 그대로 | `uv run ruff check src tests`, `uv run ruff format --check src tests` |
| (다) mypy | 143개 파일 문제 없음 | `uv run mypy src` |

- 시험 수: 출발 커밋 18f2f1f의 2,457건에 guard5 38건, pdf5 29건, viewer5 12건, bigfile5 10건을 더하면 2,546건이다. 노드마다 worktree에서 `pytest --co -q`로 센 수(guard5 2,495, pdf5 2,486, viewer5 2,469, bigfile5 2,467, reahwp5 2,457)와 맞는다.
- (나)의 KaTeX 1건은 `DOCENGINE_KATEX`를 주지 않아 기본 경로에 배포본이 없어서 건너뛴 것이다. together4의 말뭉치 없는 경로(511건)보다 말뭉치 건너뜀이 4건 많은 것은 노드들이 더한 말뭉치 시험이다.
- 두 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있다. guard5 끝 실행에도 같은 경고가 있었다.
- 출력은 `data/bench/together5/pytest-a-f486088.out`과 `pytest-b-f486088.out`에 있다.

## 재측정(c2)

이번 묶음에서 점수가 바뀔 것으로 예상한 곳은 셋이다. H1은 reahwp5의 표 열 격자 수정, ODL은 pdf5의 규칙, 오피스 잉크는 viewer5의 소프트 마스크다. 나머지 값은 같아야 한다. 아래 표에서 굵게 쓴 값이 together4보다 낮은 값이다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together5-f486088`(22:18~22:41, 23분 13초, 시작 부하 1.89)

| 척도 | together4(27f075d) | 이 기계 18f2f1f | 이 노드 | 분자/분모 |
|---|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | 99.352% | 4,909,959/4,942,005 |
| TH-11 | 99.041% | 99.041% | 99.042% | 5,700,070/5,755,217(전 5,700,026) |
| TH-13 | 97.2495127 | 97.2495127 | 97.2495131 | - |
| TH-14(쪽 SVG·쪽 HTML 잉크 F1 차) | 0.095069 | 0.049518 | 0.054711 | 목표 1.0 이하 |
| TH-15 | 65/65 | 65/65 | 65/65 | - |
| TH-18(gzip, viewer.js / 뷰어 화면) | 1,135 / 5,827바이트 | 1,135 / 5,827 | 1,135 / 5,955 | 상한 30KB / 300KB |
| TH-42 | 99.99924%, 미달 | 같음 | 같음 | 5,401,268/5,401,309 |
| TH-44 | 99.113% | 99.113% | 99.113% | 5,252/5,299 |

- 문서 548건의 채점 값(`documents`에서 처리 시간·결과 파일 이름을 뺌)과 엔진 결과 파일(`results/*.json`에서 그리기 시간과 엔진 버전·가상환경 표시를 뺌)이 reahwp5의 H1 실행(rea-hwp 40803ce 편집 설치, reahwp5 worktree의 `data/bench/h1-reahwp5-40803ce`)과 548건 모두 같다. 고정한 b81523f는 40803ce와 출력이 같다는 reahwp5 기록과 맞는다.
- 18f2f1f(이 기계)와 비교하면 채점 값이 다른 문서는 5건이고 모두 글자 원점 일치가 늘었다. 결과 파일만 다른(쪽 좌표만 바뀐) 문서가 3건 더 있다. 8건 모두 reahwp5.md 5절의 표와 같은 문서·같은 값이다.

| 문서 | 바뀐 값(18f2f1f → 이 노드) |
|---|---|
| oss/rhwp/2025 행정업무운영 편람(최종) | 글자 원점 일치 202,996 → 203,005 |
| oss/rhwp/k-water-rfp | 14,698 → 14,709 |
| oss/rhwp/k-water-rfp-2024 | 14,698 → 14,709 |
| oss/rhwp/task2070 시장구조조사 | 295,898 → 295,906 |
| public/law_17337787 | 390 → 395 |
| oss/rhwp/86712_regulatory_analysis, oss/rhwp/table-complex, public/kr_156369238_189360878 | 결과 파일의 쪽 좌표만 바뀜. 점수에 드는 값은 같음 |

- 잉크 선별 10건에서 이 기계 18f2f1f와 다른 문서는 `oss/rhwp/exam_kor` 하나다. chromium 쪽 SVG 잉크 F1(`browser_svg_f1`)이 97.63704 → 97.62731로 낮아졌고, pymupdf 잉크 F1은 98.378867455 → 98.378867709로 올랐다. **reahwp5의 끝선 예외로 받은 하락이다**(reahwp5.md 「끝선 c2 예외: exam_kor」, 18쪽 표 오른쪽 선이 0.03pt 옮겨 가 chromium 화소 열 하나가 잉크 문턱을 넘음). TH-14가 0.049518에서 0.054711로 늘어난 것도 이 한 쪽에서 왔다.
- together4와 잉크 값이 다른 문서는 10건인데, exam_kor를 빼면 모두 chromium으로 그린 값(`browser_svg_f1`·`html_f1`)이다. 이 기계 18f2f1f와는 같으므로 글꼴 차이다.
- TH-18의 뷰어 화면 128바이트 증가는 viewer5의 `app.ts` 변경(글 층 폭 맞춤, 흐름 보기 정리)이다. viewer5.md의 값(5,955바이트)과 같다.
- big_file은 이 실행 안에서 그리기 81.8초였다(18f2f1f 230.6초, bigfile5 H1 실행 91.7초).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together5-f486088`(22:42~23:00, 17분 41초, 시작 부하 3.48)

이번에는 `govuk__UKGT_1.27.docx`(1,867쪽)가 LibreOffice 시간 상한에 걸리지 않고 그려졌다(213.3초). 그래서 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

| 척도 | 몫 | together4 | 이 기계 18f2f1f | 이 노드 | 기준 |
|---|---|---|---|---|---|
| 문서 통과 | 전체 | 83/112 | 83/112 | 83/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 22/37 / 27/37 | 같음 | 같음 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | 같음 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | 같음 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | 1/6 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 통과 294, 실패 0, 검사불가 0 | - | 통과 294, 실패 0, 검사불가 0 | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,435,802/5,883,706 | 같음 | 같음 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 151/1,391 | 135/1,391 | **134/1,391** | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,205/3,717 | 같음 | 같음 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 48/61 | 48/61 | **47/61** | ≥ 90% |
| TH-10 | 글자 재현 | 5,386,307/5,486,854 | 5,386,312 | 5,386,309 | - |
| TH-11 | 글줄 재현 | 1,437,290/6,159,627 | 1,437,274 | **1,437,273** | - |
| TH-13 | 잉크 F1 | 96.8538 | 96.8538 | 96.8678 | - |
| TH-14 | 쪽 SVG / 쪽 HTML 잉크 F1 | 96.8416 / 96.8390 | 96.7643 / 96.7615 | 96.7780 / 96.7752 | 차 ≤ 1.0 |
| TH-15 | 복사 글이 맞은 쪽 | 47/47 | 47/47 | 47/47 | - |
| TH-42 | | 5,359,945/5,405,540 | 같음 | 같음 | - |
| TH-44 | | 607/929 | 607/929 | 607/929 | - |

격자 보기 몫은 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(`data/bench/check_xlsx-f486088.out`).

문서 단위 대조: together4와 채점 값이 다른 문서는 `numfmt.pptx` 하나다. 굵게 쓴 세 값의 하락은 모두 이 문서에서 왔다(글자 원점 39 → 22로 TH-11과 pptx 원점이 17씩, 쪽 나눔 3 → 2로 pptx 쪽 나눔이 1 줄었다).

| 문서 | 바뀐 값(together4 → 이 노드) | 판단 |
|---|---|---|
| `numfmt.pptx` | 글자 재현 0.816 → 0.750, 글 순서 51 → 53/76, 글자 원점 39 → 22/90, 쪽 나눔 3 → 2 | **흔들리는 문서로 따로 표시한다.** 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 4·7쪽의 글이 달라진다. 이 노드에서 같은 pptx를 세 번 변환하니 PDF 해시가 세 번 다 달랐고, 쪽 모델에서 4·7쪽만 달랐다. 한 번 받은 PDF를 18f2f1f와 합친 코드의 PDF 엔진으로 각각 변환하니 9쪽의 쪽 모델과 markdown이 모두 같았다. 그래서 차이는 코드가 아니라 변환에서 온다. 재현율 0.750은 지난 기록의 범위(0.789~0.842)보다 낮지만, 같은 코드라도 시각 문자열의 글자 수와 줄 바꿈에 따라 값이 움직인다 |
| `customIndexedColors.xlsx` | together4와 같음(0.487). 이 기계 18f2f1f·viewer5 끝 측정(0.513)과는 다름 | **흔들리는 문서로 따로 표시한다.** 변환마다 한 글자씩 달라진다(viewer5.md) |

- together4와 잉크 값이 다른 문서는 6건이고, 이 기계 18f2f1f와 다른 문서는 `govuk__TN184.docx` 하나다. 그 문서의 잉크 F1이 80.80 → 82.91로 올라 TH-13이 올랐다. viewer5가 보고한 값(소프트 마스크 그림의 투명 부분이 검게 칠해지지 않음)과 같다.
- 엔진 결과 파일이 viewer5 끝 측정(viewer5 worktree의 `data/bench/viewer5/office-after-1c09fd9`)과 다른 문서는 넷이다. 두 흔들리는 문서, viewer5 실행에서 시간 상한에 걸렸던 UKGT, pdf5가 보고한 `56644.xlsx`(쪽 모델의 글자 조각 나눔만 바뀜, pdf5.md 「오피스 쪽 모델」)다.

### ODL 200건(PDF)

명령: `DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python <pdf5 worktree>/data/bench/odl_run.py run --out data/bench/odl-together5-f486088`(변환 53.8초). `odl_run.py`는 pdf5 노드가 만든 측정 스크립트이고 저장소에 없다. `tools/measure_m2.py`의 `convert`·`markdown`·`heading_f1`을 그대로 쓰고, 점수는 opendataloader-bench 평가기(커밋 7af1d8f)를 pdf5가 그 저장소 `uv.lock`의 버전으로 만든 가상환경에서 돌려 얻는다. docengine은 이 worktree의 가상환경에서 불렀다.

| 척도 | together4 | 이 노드 |
|---|---|---|
| 종합 | 0.8956 | 0.9044(0.904385) |
| 표 TEDS | 0.7521 | 0.8212(0.821198), 표 정답 42건 |
| 표 TEDS-S | 0.7631 | 0.8306 |
| NID | 0.9452 | 0.9465 |
| 제목 MHS | 0.7992 | 0.8105 |
| 제목 F1 | 0.6762 | 0.6927(찾음 217 / 맞음 142 / 정답 193) |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 pdf5의 `odl-r9`와 바이트까지 같고, `odl.json`의 값도 변환 시간 말고 모두 같다. pdf5가 18f2f1f 대비 어느 척도에서도 내린 문서가 없다고 확인했으므로 이 노드도 문서별로 내린 것이 없다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python <scratchpad>/md_fidelity.py data/bench/md-bad-f486088.json`(8분 38초)

together4가 쓴 `understand_all.py`는 예전 기계의 임시 폴더에 있어 이 기계에 없다. guard5가 기록의 설명대로 다시 만든 `md_fidelity.py`(저장소 경로 한 줄만 이 worktree로 바꾼 사본)를 썼다. H1 547건(big_file 제외)을 `api.chunk(context_header=False)`로 나누고, `tests/acceptance/test_req_par_030_chunks.py`의 도우미로 청크 글자와 본문 글자를 비교한다.

| 척도 | together4 | 18f2f1f(같은 스크립트, guard5 측정) | 이 노드 |
|---|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 | 3,877,643 |
| 누락 | 0 | 40 | 40 |
| 초과(중복) | 448 | 448 | 448 |
| 불일치 문서 | 23 | 23 | 23 |
| 청크(기본 설정) / 1,200자 초과 / 스키마 오류 / 상자 없는 청크 | 10,248 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 |

- 청크(기본 설정) 수와 절 경로가 채워진 청크 수는 따로 센 스크립트로 확인했다. 547건에서 10,248 / 8,098(79.0%)로 together3이 잰 값과 같다(`data/bench/chunk-paths-f486088.jsonl`).
- 문서별 누락·초과 기록 파일(`data/bench/md-bad-f486088.json`)이 guard5가 같은 스크립트로 잰 18f2f1f의 파일과 바이트까지 같다.
- together4와 다른 것은 `oss/rhwp/aift` 한 건의 누락 40글자다. 나눈 표에서 되풀이한 머리글 행 글자이고, 스크립트가 청크를 나누는 설정의 차이에서 온다(guard5.md 「md 본문 보존」). 원래 스크립트가 기본 설정 청크(10,248건)를 썼는지 보려고 `api.chunk(정본)`으로 바꿔 돌려 보니, 머리 문맥 글이 더해져 중복이 265,680글자가 되어 together4와도 맞지 않았다. 원래 설정은 찾지 못했으므로, 판정은 같은 스크립트로 잰 18f2f1f와의 비교로 한다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together5-f486088`(같은 명령으로 `-r2`, `-r3`도 측정). 18f2f1f는 `git archive 18f2f1f`로 푼 사본에서 그 버전의 뷰어를 빌드하고 `PYTHONPATH`로 앞세워 같은 명령으로 세 번 쟀다(`data/bench/perf-base-18f2f1f*`).

| 척도 | 기준 | together4 1·2·3회 | 이 기계 18f2f1f 1·2·3회 | 이 노드 1·2·3회 |
|---|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.197 · 0.200 · 0.196초 | 0.114 · 0.115 · 0.115초 | 0.118 · 0.123 · 0.122초 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.163 · 0.178 · 0.185초 | 0.123 · 0.121 · 0.125초 | 0.135 · 0.156 · 0.140초 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.0603 · 0.0596 · 0.0626초 | 0.0516 · 0.0482 · 0.0490초 | 0.0548 · 0.0490 · 0.0526초 |

세 값 모두 기준 안이고 together4보다 빠르다. 다만 이 기계 18f2f1f보다 첫 쪽 표시가 4~9ms, 쪽 이동이 10~35ms 느리고 범위가 겹치지 않는다. 원인을 가르려고 합친 src에 18f2f1f 뷰어 빌드를 붙인 사본을 만들어 번갈아 다시 쟀다(`data/bench/perf-x*`).

| 조합 | TH-51 p95 | 쪽 이동 p95 |
|---|---|---|
| 18f2f1f src + 18f2f1f 뷰어 | 0.113 · 0.112초 | 0.124 · 0.116초 |
| 합친 src + 18f2f1f 뷰어 | 0.114 · 0.118초 | 0.134 · 0.121초 |
| 합친 src + 합친 뷰어 | 0.118 · 0.122 · 0.119 · 0.120초 | 0.149 · 0.141 · 0.131 · 0.147초 |

뷰어를 바꾸면 쪽 이동이 가장 크게 늘었다. viewer5가 글 층 span을 붙인 뒤 폭을 읽어 `scaleX`로 맞추는 단계가 쪽을 그릴 때마다 레이아웃 계산을 한 번 더 하게 만든 것이 주된 원인으로 추론한다(실행마다 흔들림이 10~20ms라 몫을 정확히 나누지는 못했다). 기준까지 여유는 첫 쪽 표시 8배, 쪽 이동 2배다.

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋(f486088) | 근거 |
|---|---|---|---|
| pdf5 | ODL 종합 0.904385, 표 TEDS 0.821198, 제목 F1 0.692683 | 같음(예측 md 200개 바이트까지 같음) | `data/bench/odl-together5-f486088/odl.json` |
| bigfile5 | big_file 단독 그리기 92.3·92.9·99.8초(시작 부하 2.4~3.0), 고친 뒤 88.3초 | 85.2초(시작 부하 1.66), 79.6초(시작 부하 1.65). 채점 값은 H1 실행과 같음 | `data/bench/big-together5-f486088-1`·`-2`(`report.json`의 `render_seconds`) |
| bigfile5 | 정본을 버린 뒤 RSS: 글 층 2,195.5 → 292.6MB, 글 층과 연결 조회 2,194.4 → 290.1MB, 남은 `Element`·`_Segment` 0 | 글 층 2,193.8 → 291.6MB, 글 층과 연결 조회 2,193.7 → 288.5MB, 남은 `Element`·`_Segment` 0, 세 칸 모두 비어 있음 | `data/bench/leak-together5-f486088/text.json`·`link.json` |
| guard5 | 폭탄 9가지가 명령줄·서버에서 상한 안에서 `LIMIT_EXCEEDED` | 같음. (가) 실행에서 명령줄 9건(`test_cli_bomb_ends_with_limit_exceeded_within_the_memory_limit`)과 서버 11건(`test_server_bomb_ends_with_limit_exceeded_and_server_takes_the_next_request`)이 모두 통과 | `data/bench/together5/pytest-a-f486088.out` |
| reahwp5 | kr_156489671 1쪽 첫 표 오른쪽 끝 527.27pt, 로고 잘리지 않음 | 표 `s0.p0.c3`의 오른쪽 끝 527.27pt. 로고 `Image`가 1쪽 `items[126]`에 상자 (448.04, 71.85, 527.26, 100.35)로 `Clip` 밖에 있음(폭 79.22pt) | `data/bench/together5/kr_edge-f486088.out` |
| reahwp5 | H1 채점 값이 다른 문서 8건(나빠진 문서 0, exam_kor 예외) | 같은 8건, 같은 값. exam_kor `browser_svg_f1` 97.62731 | 위 「H1 548건」 |
| viewer5 | 형식별 화면: 콘솔 오류 5형식 0, 끌어 고른 글 4형식 일치, 글 층 오른쪽 끝 차이 최대 hwp 0.26·docx 0.01·pptx 0.01·pdf 0.31px, 글자를 덮는 공백 span 0, pptx 그림 RGBA, 쪽 맞춤 배율 83·88·100·82·83% | 모두 같음 | `data/bench/viewer-together5-f486088/shots/viewer.json`. viewer5의 표본 다섯 개로 viewer5의 측정 스크립트 사본(경로만 바꿈)을 돌림 |
| viewer5 | 오피스 TH-13 96.8678(TN184 80.80 → 82.91) | 같음 | 위 「오피스 정답 112건」 |

- big_file이 bigfile5 값보다 빠른 것은 시작 부하가 낮았고(1.65 대 2.4~3.0), reahwp5가 rea-hwp 조판의 `states.index` 반복을 없앤 몫(조판만 4초 안팎)이 더해졌기 때문으로 추론한다.
- hwp 화면은 reahwp5 덕분에 로고가 잘리지 않는다. viewer5는 이 결함을 범위 밖으로 두었으므로, 합친 커밋에서 처음 함께 확인했다(`data/bench/viewer-together5-f486088/shots/hwp.png`).

## 공개 저장소 점검

`git diff 18f2f1f..HEAD`의 추가 줄 전체와 커밋 메시지(이 문서를 넣은 커밋 기준)를 측정용 스크립트로 검사했다. 회사 자료는 회사 대조 자료 폴더 세 곳의 파일 여덟 개이고, 공백을 하나로 줄인 글에서 32자 창마다 같은 문자열을 찾았다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 겹친 줄은 있으나 회사 문장은 0곳이다. 겹친 조각은 이 저장소의 파일 경로(`src/docengine/engines/hwp/document.py`, `src/docengine/engines/worker.py`, `src/docengine/engines/__init__.py`, `tests/acceptance/test_req_eng_00…`, 계약 시험 파일 이름 둘), 공개 말뭉치 파일 이름 하나(`156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp`), 설치 명령 `uv sync --all-extras --python 3.12`다 |
| 회사 대조 자료 폴더 경로 | 0줄 |
| agent-w 내부 경로(`backend/`로 시작) | 0줄 |
| 사내 저장소 커밋 값 | 0줄. 회사 자료에 나오는 16진 값과 같은 값은 cb266bb뿐이고, 이것은 공개 rea-hwp 저장소의 커밋이다(docengine이 고정했던 버전) |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로(`/home/`) | 새로 더한 파일·코드 줄 0줄. 커밋 메시지 4줄에 「/home/ 0줄」처럼 검사 결과를 적은 문구가 있고 경로는 아니다. 이미 있던 줄을 옮긴 것은 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |

## 측정하지 못한 것

- together4의 md 본문 보존 스크립트는 이 기계에 없어 같은 스크립트로 비교하지 못했다. 다시 만든 스크립트로 18f2f1f와 비교했다.
- 18f2f1f의 오피스·H1 값은 viewer5가 같은 기계에서 잰 보고서를 썼다. 오피스는 viewer5가 UKGT만 단독 채점해 바꾼 보고서(`report-solo.json`)다. 이 노드에서 18f2f1f를 다시 재지는 않았다.
- `numfmt.pptx`와 `customIndexedColors.xlsx`를 같은 시간대에 18f2f1f와 번갈아 다시 채점하지는 않았다. numfmt는 같은 PDF로 두 코드를 맞대어 코드 차이가 없음을 확인했다.
- 성능의 쪽 이동 증가를 뷰어와 src 몫으로 정확히 나누지 못했다(위 「성능 TH-51·53」).
- reahwp5 검토가 남긴 사소한 기록 문제(reahwp5.md 4절의 rea-hwp 가상환경 시험 수 756/757 표기)는 rea-hwp 가상환경이 이 노드에 없어 다시 세지 못했다.
- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. 이번 묶음은 `src/docparse`를 바꾸지 않았고, 계약 JSON 시험은 (가)에서 통과했다.
