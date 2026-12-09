# mission-4 together13 노드: 열세 번째 묶음을 합친 커밋의 시험·재측정

`mission/together13`은 1f8f1d9(feat/001에서 together12 뒤에 plain 청크와 `render_text`의 개조식 제목 깊이를 뺀 7fe9875·fe307bc와 대응표를 고친 커밋)에서 갈라진 브랜치다. 여기에 열세 번째 묶음의 노드 다섯 브랜치를 `git merge --no-ff`로 합쳤다. 이번 묶음은 docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)의 호환 맞추기를 회사 대조 결과가 올 때까지 미루고, docengine 자체의 쪽 보기와 형식별 파싱 출력 품질을 올렸다. 호환 계층을 바꾼 노드는 bid13 하나다.

- docxview13(`docs/mission/docxview13.md`): LibreOffice에 넘기는 docx 사본에서 떠 있는 표의 머리글 행 반복을 빼고, 칸 간격 없는 표의 입체 테두리를 실선으로 바꾼다(쪽 보기만, 문서 모델은 원본).
- xlsxview13(`docs/mission/xlsxview13.md`): 인쇄 영역이 있는 xlsx를 한국어판 Excel의 글꼴·행 높이·용지로 조판하는 사본을 만든다. 채점기 무결 판정(그리기 성공·쪽 수·글자 재현·넘침·그림 누락·겹침을 모두 채운 문서)을 둘 더 세분했다. 정답에도 있는 쪽 밖 넘침과 폭이나 높이가 1pt 미만인 정답 비트맵은 실패로 세지 않는다(`JUDGMENT_CHANGES`).
- pdfhead13(`docs/mission/pdfhead13.md`): PDF 제목 판정 규칙 11개를 고쳤다.
- imgko13(`docs/mission/imgko13.md`): 이미지에서 1화소 회색 선 표와 줄무늬로 나눈 표를 찾고, 단계마다 들여쓴 한국어 개요 번호 줄을 제목으로 내며, 큰 스캔의 메모리 사용을 줄였다.
- bid13(`docs/mission/bid13.md`): 호환 계층이 hwp5 본문의 원본 1×1 상자를 개조식 줄마다 나누고, `render_text`와 plain 청크의 표 행이 칸 앞뒤 공백을 빈칸 하나로 남긴다.

병합 충돌은 README 한 곳이었고 두 노드의 문장을 모두 살렸다. 합친 커밋 뒤에는 이 기록과 README 「지금 수준」을 고친 문서 커밋만 더했다.

측정은 합친 커밋 899083e를 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 호환 계층과 양식은 출발 커밋 1f8f1d9의 사본도 같은 방식으로 쟀다. 엔진 쪽 출발 값은 together12의 3437c6f 출력을 썼다. 3437c6f와 1f8f1d9의 소스 차이는 호환 계층 두 파일(`src/docparse/chunk/merge.py`, `src/docparse/render.py`)뿐이고, 엔진 bench는 이 두 파일을 부르지 않는다. 측정 자료는 저장소에 넣지 않는 `data/bench/together13/`과 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 갈라진 커밋 | 병합 커밋 | 충돌 |
|---|---|---|---|---|
| 1 | `mission/docxview13`(e38b977) | 7fe9875 | 26e54b8 | 없음 |
| 2 | `mission/xlsxview13`(8c05757) | 7fe9875 | 82d74f1 | README 「지금 수준」의 오피스 쪽 보기 문단 |
| 3 | `mission/pdfhead13`(c8b576e) | 7fe9875 | 9222f65 | 없음 |
| 4 | `mission/imgko13`(0253f4b) | 7fe9875 | 4545507 | 없음(README 자동 병합) |
| 5 | `mission/bid13`(4e95a10) | 1f8f1d9 | 899083e | 없음(README 자동 병합) |

README 충돌은 docxview13과 xlsxview13이 같은 문단(LibreOffice 조판 글꼴 바꾸기 문단)의 끝에 각자 문장을 더해서 났다. docxview13은 `DOCENGINE_FONT_DIR` 문장 뒤에 docx 표 사본 문장 셋을 더했고, xlsxview13은 같은 문장 앞에 xlsx 인쇄 사본 문장 셋을 더했다. `DOCENGINE_FONT_DIR` 문장은 앞 문장의 글꼴 바꾸기에 딸린 설명이라 그 자리에 두고, 그 뒤에 docx 문장 셋, xlsx 문장 셋, 원래 마지막 문장(각주 들여쓰기) 차례로 이었다. 두 노드가 더한 문장이 모두 남았는지 문장 단위로 확인했다. 82d74f1의 커밋 메시지에는 git이 넣은 충돌 파일 목록 주석 두 줄이 그대로 남았다. 이력을 고쳐 쓰지 않으므로 그대로 둔다.

다섯 끝 커밋이 모두 HEAD의 조상이다. 노드마다 갈라진 커밋 대비 더한 줄이 합친 파일에 모두 남았는지 줄 단위로 셌다. docxview13 660줄, xlsxview13 799줄, pdfhead13 576줄, imgko13 620줄, bid13 639줄 가운데 빠진 줄은 위 README 한 줄뿐이고, 그 줄은 두 노드의 문장을 합친 줄로 바뀌었다. README 밖의 파일은 한 노드만 바꿨고, 그 파일마다 합친 커밋과 그 노드 끝 커밋의 차이가 0이다.

## 맞물림 확인

### 1. xlsxview13 판정 세분이 다른 형식 점수판에 닿는 범위

판정 세분은 `src/docengine/bench/metrics.py`의 무결 판정(넘침과 그림 누락)과 `reference.py`의 정답 쪽 읽기만 바꾼다. 그래서 무결 판정을 쓰는 H1 548건과 오피스 112건만 영향을 받는다. ODL과 parse-gold는 이 채점기를 쓰지 않는다. 판정 변경 몫과 엔진 변경 몫을 나누려고, 합친 커밋 bench의 결과 파일(H1 548개, 오피스 112개)을 출발 1f8f1d9 채점기와 합친 커밋 채점기로 다시 채점했다. 스크립트는 xlsxview13의 `xv13-rescore.py` 사본이다(`rescore-{h1,office}-{1f8f1d9,899083e}.jsonl`).

| 묶음 | 출발 채점기 | 합친 커밋 채점기 | 판정이 바뀐 문서 |
|---|---|---|---|
| H1 548건(hwp5·hwpx) | 무결 536 | 536 | 0. 문서마다 판정·넘침 수·그림 누락 수가 같다 |
| 오피스 112건 | 무결 87 | 89 | Tables.xlsx(넘침 1 → 0), 56644.xlsx(그림 누락 1 → 0) |

출발 채점기로 매긴 87건은 together12의 85건에 docxview13의 docx 2건(엔진 변경)을 더한 수다. 판정 변경으로 바뀐 두 문서는 모두 xlsx다. docx·pptx·doc·ppt와 hwp의 판정은 바뀌지 않았다. 판정은 그대로이고 세부 기록만 바뀐 문서는 다섯 건이다. H1에서는 `2025 행정업무운영 편람(최종)`의 `blank_images`가 13에서 11로, `3-09월_교육_통합` 세 문서의 `overflow_equation`(수식 글자 넘침 수, 무결 판정에 쓰지 않음)이 2에서 0으로 바뀌었다. 오피스에서는 `poi__bug59058.docx`의 `blank_images`가 37에서 32로 바뀌었다. 모두 1pt 미만 정답 비트맵과 정답에도 있는 넘침을 세지 않게 된 몫이다(together12 보고서와 이 노드 보고서의 문서 기록 비교, H1 결과 파일 548개는 바이트까지 같음).

### 2. bid13 호환 변경과 엔진 변경이 겹치는 문서

호환 계층 측정(회사 표본 13건, H1 545건, hwpx 175건, 오피스 88건)을 합친 커밋에서 덤프한 출력이 bid13 노드 끝 출력(22672b6 덤프, 그 뒤 커밋은 독스트링과 문서만 바꿈)과 세 묶음 모두 문서마다 같다(`dump-{c13,fmt,h1}-899083e.jsonl.gz`와 bid13의 `*-22672b6.jsonl.gz`, 다른 문서 0). 곧 다른 네 노드의 엔진 변경은 이 측정의 호환 출력을 하나도 바꾸지 않았다.

- hwp5·hwpx: 네 노드 모두 hwp 엔진을 바꾸지 않았고, H1 bench 결과 파일 548개가 together12와 같다.
- 오피스 88건: 이 덤프는 LibreOffice 명령 없이 돌아 쪽 모델을 만들지 않는다. 그래서 docxview13·xlsxview13의 조판 사본과 pdfhead13의 쌍점 머리말 규칙(쪽 모델의 글자 조각이 가리키는 요소 id를 바꿈)이 닿지 않는다. bid13으로 호환 출력이 바뀐 오피스 4문서(TN184, UKGT, fdo76316, odata part1)는 docxview13이 조판 사본을 바꾼 두 문서(Customs, Non_Preferential)와 겹치지 않는다. UKGT는 docxview13의 사본 함수가 입력을 그대로 돌려주는 문서다(docxview13 기록 5.1절).
- LibreOffice를 준 환경에서는 docx 호환 출력의 쪽 번호가 쪽 모델에서 온다. docxview13 기록 5.3절대로 Non_Preferential은 요소 104개의 쪽 번호가 한 쪽 앞당겨진다. 이 문서는 bid13의 표 행 칸 공백 변경에 걸리지 않는다.

### 3. 시험 수집 목록

커밋마다 같은 환경 변수로 시험 수집 목록(`pytest --collect-only`)을 뽑아 맞댔다(`data/bench/together13/collect/`). 출발 1f8f1d9는 3,102건이다. 7fe9875·fe307bc가 바꾼 시험 두 개는 이름이 바뀌어 together12 목록과 이름 둘이 다르고, 수는 같다.

| 노드 | 갈라진 커밋 대비 더한 시험 / 빠진 시험 |
|---|---|
| docxview13 | 17 / 0 |
| xlsxview13 | 27 / 0 |
| pdfhead13 | 19 / 0 |
| imgko13 | 10 / 0 |
| bid13 | 13 / 1(지휘자 승인 letter-276으로 바꾼 d10 시험의 옛 이름. 새 이름이 더한 13에 든다) |

합친 커밋이 1f8f1d9 대비 더한 시험 86건과 빠진 시험 1건은 다섯 노드의 합집합과 같다. 그래서 합친 커밋의 시험은 3,102 + 86 − 1 = 3,187건이다. 기존 시험의 단언·기대값은 xlsxview13(지휘자 승인 letter-227·230, 시험 매개변수 이동)과 bid13(letter-276, d10)만 바꿨다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive <커밋> src corpus docs/spec tools tests`를 `data/bench/src-<커밋>`에 풀고, 그 안에 worktree의 `data`와 `viewer`를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층·양식 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록의 `DOCENGINE` 줄로 확인했다 |
| rea-hwp | 0.2.22(공개 저장소 커밋 b81523f, together12와 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다. parse-gold 정답 입력은 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| chromium | `DOCENGINE_CHROMIUM`을 주지 않았다(단계마다 시작 기록에 그 변수가 0개). chromium12 규칙이 설치된 가장 높은 판을 고른다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다 |
| 차례 | 시험과 측정을 대기열 스크립트(`data/bench/queue.sh`)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하, `DOCENGINE_CHROMIUM` 변수 수를 `data/bench/<이름>.start`·`.end`에 남겼다. 엔진 측정 시작 때 1분 부하는 1.0~2.7이었다 |

## 시험(c1)

시험 환경 변수는 together12와 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,187 통과, 실패 0, 건너뜀 0(32분 47초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,507 통과, 실패 0, 건너뜀 680(말뭉치 667, LibreOffice 9, 계약 JSON 2, KaTeX 1, LibreOffice 이미지 1)(15분 11초) | `REA_HWP_CORPUS=<없는 폴더> TMPDIR=<위와 같음> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 369개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 153개 파일 문제 없음 | `uv run mypy src` |

- 위 결과는 합친 커밋 899083e 작업 폴더에서 돌렸다(`git status`에 변경 없음). 그 뒤의 커밋은 문서만 바꿨다.
- 출력은 `data/bench/pytest-a-312.out`, `pytest-b.out`, `viewer-acceptance.out`, `lint.out`이다.
- (나)의 건너뜀은 together12의 678건보다 LibreOffice 사유가 2건 많다. docxview13이 더한 실제 LibreOffice 시험 2건(`tests/acceptance/test_req_eng_041_render_backend.py`)이 기존 `needs_real_libreoffice` 표시를 그대로 쓰기 때문이다. 새 건너뛰기 표시는 없다. 나머지 사유별 수는 together12와 같다.
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together12에도 같은 경고가 있었다.

## 재측정(c2)

지휘자 정정(letter-308)에 따라 기준을 셋으로 나눴다. hwp 엔진은 어느 노드도 바꾸지 않았으므로 H1은 together12와 같아야 한다. ODL·오피스·parse-gold는 그 형식을 바꾼 노드의 기록 값과 같아야 하고, 다르면 원인을 찾는다. 오피스는 판정 변경 몫과 엔진 변경 몫을 표에서 나눈다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together13-899083e`(15:17~15:39, 21분 18초, 시작 부하 1.82). OCR 모델 변수와 `DOCENGINE_CHROMIUM`은 주지 않았다.

| 척도 | together12(3437c6f) | 이 노드 |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-01·10·11·13·14·15·16·18·42·44 | together12.md 표의 값 | 같음(TH-18은 [1135, 5955] 통과) |

결과 파일 548개(그리기 시간과 엔진 표시를 뺌)와 잉크 값이 together12와 모두 같다(`data/bench/together13/h1-compare.out`: `result_diff 0`, `ink_same True`). 채점 값이 다른 문서는 4건(`score_diff 4`)이고, 넷 모두 판정은 같고 세부 기록만 판정 세분으로 바뀌었다(맞물림 1절). big_file(16,384쪽)은 이 실행 안에서 그리기 79.9초였다(together12 78.7초, 결과 파일의 `render_seconds`).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together13-899083e`(15:39~15:56, 17분 11초, 시작 부하 2.73). `govuk__UKGT_1.27.docx`(1,867쪽)는 시간 상한에 걸리지 않고 그려졌고(202.2초) 채점까지 끝났으므로 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

노드 값은 docxview13 수정 측정(822c381, UKGT 기록을 together12 기록으로 바꾼 `report-ukgt.json`)과 xlsxview13 최종 측정(37c8ace)이다. 엔진 변경 몫은 합친 커밋 결과를 출발 채점기로 매긴 값과 together12의 차이이고, 판정 변경 몫은 같은 결과를 두 채점기로 매긴 값의 차이다(맞물림 1절).

| 척도 | 몫 | together12 | docxview13 | xlsxview13 | 합친 커밋 | 엔진 변경 몫 | 판정 변경 몫 |
|---|---|---|---|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 87/112 | 87/112 | **89/112** | +2(docx 둘) | +2(xlsx 둘) |
| TH-05 | docx 무결 / 쪽 수 일치 | 24/37 / 29/37 | 26/37 / 31/37 | 24/37 / 29/37 | **26/37 / 31/37** | +2 / +2 | 0 |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | 같음 | 11/12 / 12/12 | 0 | 0 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | 같음 | 39/45 / 10/12 | 0 | 0 |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | 3/6 | **3/6** | 0 | +2 |
| TH-12 | docx 글자 원점 일치 | 1,523,542/5,883,706 | 1,541,197 | 1,494,744(UKGT 그리기 실패) | **1,541,197** | +17,655 | 0 |
| TH-12 | docx 쪽 나눔 일치 | 1,314/3,699 | 1,331/3,698 | 1,023/3,671(같은 까닭) | **1,331/3,698** | +17 | 0 |
| TH-12 | pptx 글자 원점 / 쪽 나눔 | 129/1,391 / 49/61 | 120 / 49 | 121 / 46 | 119/1,391 / 46/61 | −10 / −3(numfmt.pptx) | 0 |
| TH-10 | 글자 재현 | 5,399,283/5,486,854 | 5,403,648 | (UKGT 빠짐) | 5,407,756 | +8,473 | 0 |
| TH-11 | 글자 원점 일치 | 1,525,008/6,159,627 | 1,542,654 | 1,500,788 | 1,547,239 | +22,231 | 0 |
| TH-13 / TH-14 / TH-15 | | 96.9533 / 0.013826 / 49/49 | 같음 | 96.9531 / 0.012999 / 49/49 | 96.9531 / 0.012999 / 49/49 | −0.0002 / −0.000827(나아짐) / 0 | 0 |
| TH-17 | 깨짐 판정 재현율 | 0.185(5/27) | 0.160 | 0.200 | 0.130(3/23) | 아래 설명 | 아래 설명 |
| TH-42 / TH-44 | | 5,399,720/5,419,974 / 619/929 | 5,402,154/5,421,286 / 627/929 | (UKGT 빠짐) | 5,402,154/5,421,286 / 627/929 | +2,434 / +8 | 0 |

문서 단위 대조(`office-attrib.out`, 합친 커밋의 문서마다 그 형식을 바꾼 노드의 보고서와 together12 보고서를 맞댐):

- docx·doc 49건은 docxview13 보고서와 채점 값이 모두 같다. 예외는 `poi__bug59058.docx`의 세부 기록 `blank_images` 37 → 32 하나이고, 판정 세분 몫이다. together12와 다른 docx는 Customs(실패 → 무결, 쪽 33 → 35)와 Non_Preferential(실패 → 무결, 쪽 79 → 78) 둘이며 docxview13 기록 5.1절의 값과 같다. UKGT는 together12와 채점 값이 같다.
- xlsx 6건은 xlsxview13 보고서와 채점 값이 같다. 예외는 `customIndexedColors.xlsx`의 글 순서 재현 16 → 15/39 하나다. 이 문서는 together11·12 기록이 실행마다 흔들린다고 적은 문서이고, 합친 커밋 값 15는 together12(16)보다 하나 낮다. together12와 다른 xlsx 다섯 건(56644, StructuredRefs, Tables, dataValidationTableRange, customIndexedColors)은 xlsxview13 기록 5.3절의 문서와 같다.
- pptx·ppt 57건 가운데 together12와 다른 문서는 `numfmt.pptx` 하나다. 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라지는 문서로 together11·12와 두 노드 기록에 적혀 있다. 글자 원점 17 → 7/90, 쪽 나눔 4 → 1/9, 글자 번호 대응표 8 → 2/19, 구절 적중 1 → 0, 글 순서 49 → 42/76이 이 문서에서 왔다. pptx 엔진은 이번 묶음에서 바뀌지 않았다.

척도 증감을 문서로 나누면 이렇다. TH-10 +8,473은 docx 두 문서 +4,368(Customs +4,274, Non_Preferential +94), xlsx 네 문서 +4,112(StructuredRefs +3,718, dataValidationTableRange +349, 56644 +46, customIndexedColors −1), numfmt.pptx −7의 합이다. TH-11 +22,231은 docx +17,655(Customs +4,185, Non_Preferential +13,470), xlsx +4,586, numfmt.pptx −10의 합이다. TH-42는 Customs +2,447(분모 +1,312), Non_Preferential −7, numfmt.pptx −6이고, TH-44 +8은 Customs +5, Non_Preferential +4, numfmt.pptx −1이다. TH-13 −0.0002와 TH-14 나아짐은 49156.xlsx 한 문서에서 왔다. 용지가 Letter에서 A4로 바뀌어 정답과의 화소 겹침이 조금 달라졌다(xlsxview13 기록 5.3절).

TH-17(엔진이 스스로 낸 깨짐 신호가 무결이 아닌 문서를 얼마나 잡는지 보는 재현율, 참 양성 ÷ 실패 문서)이 0.185에서 0.130으로 내려간 것은 검출이 나빠져서가 아니라 깨짐 신호가 맞았던 문서 둘이 실패 문서 집합에서 빠졌기 때문이다. Customs는 docxview13으로 무결이 되어 참 양성에서 참 음성이 되었다. Tables는 판정 세분으로 무결이 되었지만 엔진 쪽 모델이 같은 가장자리 글자를 남겨 깨짐 신호를 그대로 내므로, 참 양성에서 거짓 양성이 되었다(xlsxview13 기록 5.3절). Non_Preferential과 56644는 거짓 음성에서 참 음성이 되었다. 그래서 참 양성은 5에서 3으로, 실패 문서는 27에서 23으로 줄었다.

together12보다 낮은 값은 TH-12 pptx 두 값과 TH-17이다. 앞의 둘은 흔들리는 `numfmt.pptx` 한 문서에서, TH-17은 위 두 문서가 무결이 된 데서 왔다. 척도 값은 `data/bench/together13/office-table.out`에 네 보고서를 나란히 뽑아 두었다.

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together13/odl_run.py run --out data/bench/odl-together13-899083e`(변환 52.9초). `odl_run.py`는 together12가 쓴 측정 스크립트의 사본이고 저장소에 없다.

| 척도 | together12 | pdfhead13(0a068a6) | 이 노드 |
|---|---|---|---|
| 종합 | 0.904385 | 0.909546 | 0.909546 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 같음 | 0.821198 / 0.830575 |
| 읽는 차례 NID / NID-S | 0.946488 / 0.946762 | 0.946549 / 0.946827 | 0.946549 / 0.946827 |
| 제목 MHS | 0.810500 | 0.829622 | 0.829622 |
| 제목 F1(정답 / 찾음 / 맞음) | 0.692683(193 / 217 / 142) | 0.753117(193 / 208 / 151) | 0.753117(193 / 208 / 151) |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 pdfhead13 끝 코드(0a068a6) 측정과 바이트까지 같다(`diff -rq` 빈 출력). together12와 다른 예측은 11개이고 pdfhead13 기록이 든 11건과 같다. imgko13은 ODL 예측을 바꾸지 않았다(imgko13 기록 4.4절과 같음). 이 노드에서 내려간 ODL 값은 없고, pdfhead13 기록의 NID가 내려간 두 문서(103, 163)는 제목 표시 `#` 글자 수 때문이다(pdfhead13 기록 「ODL 200건」).

### md 본문 보존(REQ-PAR-033)

명령: `MD_SRC=<측정 사본> REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together13/md_fidelity.py data/bench/together13/md-bad-899083e.json data/bench/together13/chunk-paths-899083e.jsonl`(15:57~16:05, 8분 13초). together12의 `md_fidelity.py` 사본에서 측정 사본 경로를 환경 변수로 받게 한 줄만 바꿨다.

비교한 글자 3,877,643, 누락 40, 초과(중복) 448, 불일치 문서 23, 청크(기본 설정) 10,349, 1,200자 초과·스키마 오류·상자 없는 청크 0, 절 경로가 채워진 청크 8,279(80.0%)로 together12와 같다. 문서별 누락·초과 기록 파일과 문서별 청크·절 경로 수 파일이 together12와 바이트까지 같다.

### 파싱 품질 parse-gold(PQ-01~05)

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않는다. `uv run python tools/parse_gold build --root data`(28초)는 읽지 못한 문서 없이 정답을 썼고, 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았다(`git status`에 변경 없음). `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다. 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 경로별로 together12와 모두 같다(`gold-together13.sha256`).

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together13-899083e`(16:06~16:16, 10분 24초, 시작 부하 1.02).

| 묶음 | 척도(PQ-01 제목 F1 / PQ-03 표 칸 일치 / PQ-04 글자 재현 / PQ-05 읽는 차례) | together12 | 이 노드 |
|---|---|---|---|
| docx 73·pptx 73·xlsx 24·hwpx 143 | 네 척도 | together12.md 값 | 같음 |
| 이미지 영어 30 | PQ-01 / PQ-03 / PQ-04 / PQ-05 | 0.737 / 0.717 / 0.966 / 0.972 | 0.737 / **0.793** / 0.967 / 0.972 |
| 이미지 한국어 26 | 같음 | 0.348 / 0.304 / 0.972 / 0.993 | **0.515** / **0.439** / 0.971 / 0.993 |

문서 단위 대조(`pq-compare-imgko13.out`, `pq-compare-t12.out`, together12의 `pq_compare.py` 사본): 합친 커밋은 imgko13 끝 코드 측정(1089f6d, 그 뒤 커밋은 주석·문서만 바꿈)과 다섯 형식·두 이미지 묶음의 값, 문서 369건의 채점 값(처리 시간 제외)이 모두 같다. together12와 다른 문서는 이미지 9건이고 imgko13 기록 4.2절의 문서와 같다. 이미지 한국어 글자 재현이 0.972198에서 0.971472로 내려간 10글자는 imgko13 기록 4.2절이 문서별로 나눈 값(회색 선 일부만 찾은 두 쪽 −4·−14, 다른 두 쪽 +5·+3)이다. 나머지 형식에서 다른 문서는 0이다.

### 호환 계층 끔·켬 H1 545건과 회사 표본 13건(`DOCPARSE_ENGINE_HEADINGS`)

명령: `PYTHONPATH=<사본>/src:<사본>/tests/acceptance:<사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together13/measure_t10.py h1 off,on data/bench/together13/h1-<커밋>.jsonl 3`과 같은 스크립트의 `c13`(작업자 2개)을 1f8f1d9와 899083e 사본에서 돌렸다. H1은 17분, 13건은 2분 40초쯤 걸렸다. 합계와 바뀐 문서는 `compare_t13.py`(together12 `compare_t12.py`에서 트리 목록만 바꿈, `h1-compare.out`, `c13-compare.out`), 뒤집힘은 `inversions.py` 사본(`inversions-*-899083e.txt`)으로 냈다.

| 값(H1 545건) | together12(3437c6f) 끔 / 켬 | 합친 커밋(899083e) 끔 / 켬 |
|---|---|---|
| 오류 문서 | 0 / 0 | 0 / 0 |
| 제목 | 5,846 / 6,777 | 같음 |
| 제목이 없는 문서 | 415 / 364 | 같음 |
| 요소 / 절 경로가 있는 요소 | 49,569 / 34,055, 49,570 / 38,062 | 51,050 / 35,128, 51,051 / 39,344 |
| markdown 청크(상한 1,200): 경로 청크 / 청크 | 7,923 / 9,839(80.53%), 8,740 / 10,106(86.48%) | 7,981 / 9,891(80.69%), 8,787 / 10,150(86.57%) |
| agent-w 모양 청크(plain, 상한 1,177): 경로 청크 / 청크 | 7,898 / 9,865(80.06%), 8,705 / 10,099(86.20%) | 7,946 / 9,909(80.19%), 8,741 / 10,135(86.25%) |
| `read_table_grid`가 WARNING을 남긴 문서 | 0 / 0 | 0 / 0 |
| 표 격자 표 밖 글 가운데 빈칸 두 개가 이어진 요소 | 963 / 963 | 963 / 963 |
| 글자 보존 문서 | 540 / 540 | 540 / 540 |
| 켬에서 더한 엔진 제목 / 더한 제목 바로 다음이 같은 단계 제목 / 40자 넘게 더한 제목 | - / 931 / 145 / 16 | 같음 |
| 단계 뒤집힘, 켬에서 빠진 끔 제목이 있는 문서 | 0, 0 | 0, 0(문서마다 제목 글·단계가 together12와 같음) |

| 값(회사 표본 13건) | together12 끔 / 켬 | 합친 커밋 끔 / 켬 |
|---|---|---|
| 제목 | 885 / 960 | 같음 |
| 요소 | 8,401 / 8,402 | 8,740 / 8,741 |
| markdown 경로 청크 / 청크 | 1,403 / 1,475(95.12%), 1,419 / 1,483(95.68%) | 1,415 / 1,486(95.22%), 1,424 / 1,488(95.70%) |
| agent-w 모양 경로 청크 / 청크 | 1,412 / 1,487(94.96%), 1,430 / 1,497(95.52%) | 1,419 / 1,493(95.04%), 1,429 / 1,496(95.52%) |
| `read_table_grid` WARNING 문서 | 0 / 0 | 0 / 0 |
| 글자 보존 문서, 뒤집힘 | 13, - / 0 | 13, - / 0 |

#### 바뀐 필드와 노드별 원인

together12에서 합친 커밋까지 바뀐 것을 두 구간으로 나눴다. 3437c6f → 1f8f1d9는 feat/001의 7fe9875·fe307bc(이번 묶음 노드가 아님)이고, 1f8f1d9 → 899083e는 bid13이다(맞물림 2절대로 다른 네 노드는 호환 출력을 바꾸지 않았다). 필드 단위로는 bid13의 `dump.py`·`compare_bid.py` 사본으로 비교했다. 3437c6f 덤프는 together12의 것, 1f8f1d9 덤프는 bid13 노드의 것, 899083e 덤프는 이 노드의 것이다(`fields-*-t12-start.out`, `fields-*-start-merged.out`). 1f8f1d9 → 899083e 비교 출력 셋(13건, H1, hwpx·오피스)은 bid13 노드의 비교 출력(`compare-*-all-22672b6.out`)과 바이트까지 같다.

| 값(끔 출력) | 3437c6f → 1f8f1d9(7fe9875·fe307bc), 13건 / H1 545건 | 1f8f1d9 → 899083e(bid13), 13건 / H1 545건 |
|---|---|---|
| 요소 수 | 그대로 / 그대로 | 8,401 → 8,740 / 49,569 → 51,050(나뉜 상자 38·234개) |
| 제목 수, 표 격자, 표 밖 글 | 그대로 | 그대로 |
| 나뉘지 않은 요소 가운데 목록 필드만 바뀐 요소 | 0 / 0 | 3 / 35(한 줄짜리 상자 문단에 표지가 붙음) |
| 이어 붙인 뒤 목록 필드 밖 필드가 다른 요소 | 0 / 0 | 0 / 0 |
| `render_text` 바뀐 문서 / 줄 앞 공백만 바뀐 줄 / 표 행 칸 공백만 바뀐 줄 | 5 / 1,336 / 0, 33 / 3,052 / 0 | 7 / 242 / 66, 107 / 938 / 540 |
| plain 청크(800) 전체 청크 수 | 1,937 → 1,936 / 13,170 → 13,166 | 1,936 → 1,943 / 13,166 → 13,217 |
| agent-w 모양 청크(1,177) 전체 청크 수 | 1,487 → 1,485 / 9,865 → 9,863 | 1,485 → 1,493 / 9,863 → 9,909 |
| markdown 청크(1,200) 전체 청크 수 / 글이 바뀐 문서 | 그대로 / 0 | 1,475 → 1,486 / 7, 9,839 → 9,891 / 64 |

3437c6f → 1f8f1d9는 개조식 제목 깊이를 `render_text`와 plain 청크에서 뺀 변경이라 줄 앞 공백만 줄었고, 그만큼 짧아진 청크가 상한 안에 들어가 청크 수가 조금 줄었다. 켬 출력도 같은 꼴이다(H1 `render_text` 36문서 3,372줄). 1f8f1d9 → 899083e의 markdown 청크 변화는 나뉜 상자 줄이 문단이 되어 문단 사이 빈 줄로 나뉜 것이다(bid13 기록 「출력 비교」).

#### hwpx 175건과 오피스 88건의 호환 출력

together12의 `formats_dump.py` 사본(끔·켬 `build_document` 요소 전체, 청크 세 가지, `read_table_grid` 해시)으로 hwpx 175건(공개 말뭉치 46, parse-gold 입력 129)과 o-office의 docx·pptx·xlsx 88건을 1f8f1d9와 합친 커밋에서 읽었다(`formats-*.jsonl`, `formats-compare.out`).

| 값 | together12 → 1f8f1d9 | 1f8f1d9 → 합친 커밋 |
|---|---|---|
| 요소·표 격자·markdown 청크가 다른 문서 | 0 | 0 |
| plain·agent-w 모양 청크가 다른 문서(hwpx / 오피스) | 0 / 0 | 24 / 4(끔·켬 모두) |
| 읽기 오류 | 암호 걸린 `password-12345.hwpx` 1건(같은 오류) | 같음 |

1f8f1d9 → 합친 커밋의 28문서는 bid13 기록이 표 행 칸 공백만 다르다고 밝힌 문서다. bid13 덤프 비교(`fmt`)에서도 `render_text` 해시가 다른 문서가 29, plain·agent-w 모양 해시가 다른 문서가 28이고, 요소·제목·markdown 청크·표 격자는 0이다. 청크 경로 수(markdown·agent-w 모양, hwpx·오피스, 끔·켬)는 세 트리에서 모두 같다.

### 양식 3종(구조 자료로 다시 만든 입력)

양식 원본 hwp는 회사에만 있으므로, 6차 회사 자료의 양식 구조 자료(구역 차례의 문단 원문·스타일·문단 모양과 docparse 0.4.0 요소 전체·표 격자)로 정본을 다시 만들어 1f8f1d9와 합친 커밋 사본에서 돌렸다. 스크립트는 bid13의 `rebuild_bid.py`(본문 문단, 1×1 상자 안 문단, 1×1이 아닌 표의 docparse 칸 글로 정본을 만듦)를 세 양식에 쓴 `forms3.py`와, 앞 노드들의 `forms_display.py`·`forms_chunks.py`·`forms_check.py`·`rebuild_forms.py`·`elements_bid.py` 사본이다(`forms3-*.out`, `forms-display-*.out`, `forms-chunks-*.out`, `forms-check-*.out`, `rebuild-*-*.out`, `bid-elements-*.out`). 회사 글은 저장소에 옮기지 않는다.

| 값(docparse 대비 같은 수) | 1f8f1d9 | 합친 커밋 |
|---|---|---|
| 재구성 입찰 공고의 `render_text`가 8차 docparse 전문(119줄)과 차례대로 같은 줄(NORMAL·SPECIAL 같음) | 111 | **119** |
| 재구성 일반 보고 양식의 `render_text`(13줄)를 8차 docparse 전문(14줄)과 정렬해 같은 줄: NORMAL / SPECIAL | 10 / 13 | 같음 |
| 재구성 특수 보고 양식의 `render_text`(10줄)를 8차 docparse 전문(11줄)과 정렬해 같은 줄: NORMAL / SPECIAL | 5 / 4 | 같음 |
| 재구성 문서의 plain 청크(1,177)가 6차 docparse 청크와 글자 수·앞머리가 같은 청크: 입찰 공고 / 일반 / 특수 | 11/16(청크 14개) / 0/1 / 0/1 | **16/16** / 0/1 / 0/1 |
| 6차 docparse 요소로 만든 문서의 plain 청크 글자 수가 docparse 청크와 같은 청크: 입찰 공고 / 일반 / 특수 | 15/16 / 1/1 / 1/1 | **16/16** / 1/1 / 1/1 |
| 재구성 입찰 공고 요소 가운데 6차 docparse 요소와 모든 필드가 같은 요소(docparse 112개) | 39(호환 88개) | **65**(호환 111개) |
| 7차 단언의 docparse 표시 줄 가운데 짝이 있는 줄과 줄 앞 공백까지 같은 줄(`render_text`·plain 같음): 일반 / 특수 / 입찰 공고 | 9/12 / 4/5 / 14/14 | 같음 |
| 특수 보고 양식 머리 표 격자 칸 / 편 문단, 입찰 공고 첫 표 앞 문맥 길이 | 8/8 / 4/4, `[166,102,17]` | 같음 |

- 입찰 공고 값은 bid13 기록 「양식 대조」의 값과 같다. 남은 요소 차이 46개는 bid13 기록이 밝힌 번호 문단 표지·붙임 줄 제목과 그 뒤 절 경로다.
- 일반·특수 보고 양식의 재구성 출력은 두 커밋에서 같다. 8차 docparse 전문과 다른 줄은 일반 양식에서 docparse에만 있는 17자 한 줄과 NORMAL 전문의 줄 앞 빈칸 둘(3줄)이고, 특수 양식에서 첫 다섯 줄의 글과 docparse에만 있는 한 줄이다. 8차 전문은 agent-w 양식 처리(문서 유형별 처리)를 거친 요소로 낸 것이고 재구성은 처리 전 `build_document` 요소라서 생기는 차이로 본다(추론, 양식 처리가 무엇을 바꾸는지는 자료가 없어 확인하지 못했다). 재구성 문서의 청크 글자 수가 다른 것(일반 158 대 176, 특수 133 대 111)도 같은 줄들 때문이다. docparse 요소를 그대로 쓰면 일반·특수 양식 청크 글자 수가 docparse와 같다(위 표 다섯째 줄).
- 7차 단언 표시 줄의 일반·특수 양식 값(9/12, 4/5)은 together12(12/12, 5/5)보다 낮다. fe307bc가 개조식 제목 깊이를 뺐기 때문이다. 7차 단언의 들여쓴 줄은 agent-w 양식 처리를 거친 출력이고, 8차 대조는 docparse `render_text`가 개조식 제목 깊이를 더하지 않음을 보였다(`docs/compat/mapping.md` 「개조식 들여쓰기에서 확인할 것」 1번). 이번 묶음 노드의 변경이 아니고, 1f8f1d9와 합친 커밋에서 같다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_*`)은 (가) 전체 pytest 안에서 계약 JSON 변수를 주고 모두 통과했다. check_compat은 측정 사본에서 돌렸다(`data/bench/check-compat.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 together12 출력과 bid13 노드의 22672b6 출력(`shapes-22672b6.out`)과 한 줄도 다르지 않다. 15개는 계약 시험의 허용 목록 안이다 |

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋에서 잰 값 | 근거 |
|---|---|---|---|
| docxview13 | 오피스 무결 85 → 87, docx 무결 24 → 26·쪽 수 29 → 31, docx 글자 원점 1,541,197, 쪽 나눔 1,331/3,698, H1·parse-gold together12와 같음 | 같음. docx 문서 49건의 채점 값이 노드 보고서와 같고(판정 세분의 세부 기록 1건 제외), UKGT도 이번 실행에서 채점되어 together12와 같음 | 「오피스」, 「H1」, 「parse-gold」 |
| xlsxview13 | TH-07 1/6 → 3/6(56644 엔진+판정, Tables 판정), 판정 변경으로 H1 판정 차이 0, together12 오피스 결과 85 → 86 | 같음. 합친 커밋 결과를 두 채점기로 매기면 H1 536·536, 오피스 87 → 89(Tables·56644) | 맞물림 1절 |
| pdfhead13 | ODL 종합 0.909546, MHS 0.829622, 제목 F1 0.753117, 예측 md 11건 바뀜, parse-gold·hwp 그대로 | 같음. 예측 md 200개가 0a068a6과 바이트까지 같음 | 「ODL」 |
| imgko13 | 이미지 한국어 제목 F1 0.348 → 0.515·표 0.304 → 0.439, 영어 표 0.717 → 0.793, 다른 형식·H1·ODL 그대로 | 같음. parse-gold 369건 채점 값이 1089f6d와 같음 | 「parse-gold」 |
| bid13 | 입찰 공고 `render_text` 111 → 119/119, 청크 11 → 16/16, 요소 일치 39 → 65, 13건·H1 요소 8,740·51,050, 제목 그대로, hwpx·오피스 28문서 칸 공백만, check_compat 결함 0 | 같음. 세 덤프가 22672b6 덤프와 문서마다 같음 | 「호환 계층」, 「양식 3종」 |
| 다섯 노드 | 전체 pytest 3,119(docxview13), 3,129(xlsxview13), 3,121(pdfhead13), 3,112(imgko13), 3,114(bid13) | 3,187건(합집합) | 맞물림 3절 |

### 노드 검토 권고

다섯 노드 검토(Gemini)가 실패로 판정한 사실 오류는 지휘자가 노드 브랜치에서 이미 고쳤다(docxview13 bafe1f3·e38b977, xlsxview13 5e497d6·7b427ad·8c05757, pdfhead13 8971ebe·0a068a6·c8b576e, imgko13 364cdc8·0253f4b, bid13 22672b6·a9c2628·f4027ac·4e95a10). 검토 편지 원문은 이 pane에서 읽을 수 없었다(`letter_unavailable`). 그래서 미션 자료 폴더에 남은 검토 원문 파일의 「고칠 곳」 표를 합친 커밋과 맞댔다. 사실에 닿는 항목(수치, 시험 수, 참조, 코드와 다른 주석)은 모두 반영되어 있었다. 반영하지 않은 것은 xlsxview13 기록이 이유를 밝힌 맞춤법 지적 하나(「만들므로」가 표준 표기)와 imgko13 절 제목 풀이 같은 문체 권고뿐이다. bid13 기록의 시험 수(`test_req_cmp_004_box_lines.py` 9건)는 검토 때 8건이었다가 22672b6이 하나를 더해 지금 코드와 맞는다. 그래서 노드 기록은 고치지 않았다.

## 공개 저장소 점검

`git diff 1f8f1d9`의 추가 줄 전체(이 문서와 README 포함)를 측정용 스크립트로 검사했다(저장소에 넣지 않음). 회사 자료는 회사 대조 자료 폴더 아홉 곳(2026-11-12부터 2026-12-09 8차 대조까지, 하위 폴더 포함)의 파일 33개다. 커밋 메시지는 공개 저장소에 묶음 커밋 하나로 올리므로 판정 대상에서 뺐다.

- `public_check.py`(together12 사본에서 저장소 경로만 바꿈): 공백을 하나로 줄인 글에서 회사 자료와 32자 창이 같은 곳, 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 자료의 16진 커밋 값.
- `public_check12.py`(같은 사본): 회사 자료와 13자 창(한글 6자 이상)이 같은 한국어 구절, 회사 실패 단언의 문자열 값, 회사 시험 이름(`test_…`).
- `internal_names.py`(같은 사본): 회사 자료의 밑줄·점 식별자와 밑줄로 시작하는 비공개 이름 가운데 추가 줄에 있고 1f8f1d9 트리에 없던 것.
- `form_quotes.py`(같은 사본): 바뀐 문서·코드의 「…」 인용 가운데 6차 양식 글과 같은 것.

결과는 이 기록을 쓴 뒤 다시 센 값이다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 파일 추가 줄에서 10줄이고, 회사 문장은 0곳이다. 겹친 조각은 표준 라이브러리로 docparse 판을 읽는 호출(README, 1f8f1d9에 있던 문장), 시험의 `docparse.render` 불러오기와 타입 표기 조각, 우리 명령(환경 동기화 명령, `check_compat.py`의 시그니처 검사 명령)이다. 이 기록의 두 줄도 같은 우리 명령이다 |
| 12자 넘게 겹치는 한국어 구절 | 파일 추가 줄에서 16곳(이 표가 겹친 구절을 인용한 줄 하나 포함)이고, 회사 문장은 0곳이다. 공개 표본 이름 하나(rhwp 공개 표본 「2025 행정업무운영 편람(최종)」), 우리 문서가 결과를 적는 일반 구절(「확인하지 못했다」, 「결함 0, 검사불가 0」, 「비교하지 못한 항목 0」, 「절 경로가 채워진 청크」, 「확인하지 못한 것」, 「에는 드러나지 않았다」, 「다음 대조에서 확인」), bid13 기록의 규칙 서술 「공백 묶음을 빈칸 하나로 접」(회사 보고서가 docparse 규칙을 설명한 문장과 단어 차례가 같은 짧은 구절)이다. README 두 줄과 대응표 한 줄은 1f8f1d9에 이미 있던 우리 문장(회사 보고서가 우리 README·대응표를 인용한 것)이 같은 줄을 고치면서 다시 잡힌 것이다 |
| 회사 실패 단언의 문자열 값 | 파일 추가 줄에서 걸린 값은 필드 이름(`text`·`rows`·`cols`·`cells`·`tables`·`chunks`·`counts`·`before`·`after`·`title`·`reason`·`broken`), 공개 계약 이름(`docparse_version`, `0.4.0`), view11이 맞춘 글 층 머리, `README` 등의 `READ` 글자다 |
| 회사 시험 이름 | 0곳 |
| 1f8f1d9에 없다가 들어온 회사 자료 식별자 / 밑줄로 시작하는 비공개 이름 | 1(파일 이름 `report.py`, 일반 이름) / 0 |
| 6차 양식 글과 같은 「…」 인용 | 2곳(이 표가 같은 두 글을 다시 인용한 줄 제외). pdfhead13 기록의 「전화번호」와 imgko13 기록의 「자 선정」이고, 둘 다 공개 표본(law_17649223, law_18453497)의 짧은 칸 글이다 |
| 사내 경로(`backend/`로 시작) | docxview13 기록이 검사 이름을 적은 줄과 이 표의 검사 이름 줄 말고 0줄 |
| 사내 저장소 커밋 값 | 0줄 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | docxview13 기록이 검사 이름(`/home/`)을 적은 줄과 이 표의 이 줄 말고 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개다 |
| 커밋 명의와 도구 크레딧 | 이번 범위 커밋(노드 커밋과 이 기록의 커밋 포함) 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- README 「지금 수준」의 측정 커밋·날짜·기록 링크와 표의 pdf·docx·xlsx 값을 합친 커밋 값으로 바꿨다. 호환 계층 문단에서 개조식 제목 깊이를 더한다는 추론 문장은 fe307bc 뒤로 사실과 달라, 8차 대조로 확인한 규칙(깊이는 `list_level` − 1뿐)으로 바꿨다.
- 오피스 쪽 보기에서 docx는 Customs·Non_Preferential 두 문서의 쪽 모델이 바뀌었고, xlsx는 인쇄 영역이 있는 문서의 조판 사본이 바뀌어 쪽 수와 글자 위치가 달라졌다(xlsxview13 기록 5.2·5.3절). LibreOffice를 준 환경의 docx 호환 출력은 Non_Preferential의 쪽 번호 104개가 한 쪽 앞당겨진다(docxview13 기록 5.3절). agent-w는 hwp만 적재하므로 agent-w 동작에는 닿지 않는다.
- 판정 세분으로 오피스 무결이 둘 늘고 TH-17 재현율이 내려갔다. 판정 변경은 `JUDGMENT_CHANGES`에 날짜와 노드 이름으로 적혀 있다.
- pdfhead13의 쌍점 머리말 규칙은 오피스 쪽 모델의 글자 조각이 가리키는 요소 id를 세 문서 네 쪽에서 바꾼다(pdfhead13 기록 「오피스 112건」). 그리는 내용은 같다.
- bid13 규칙은 형식을 가리지 않아 hwpx 24문서·오피스 4문서의 `render_text`와 plain 청크 표 행 칸 공백이 바뀐다(요소·markdown 청크는 그대로).
- 흔들리는 오피스 문서 두 건이 이번에도 앞 측정과 다른 값을 냈다. `numfmt.pptx`는 pptx 엔진이 바뀌지 않았는데 현재 날짜·시각 필드 때문에 together12와 값이 다르고, `customIndexedColors.xlsx`는 xlsxview13 측정과 글 순서 재현 하나가 다르다. 두 문서 모두 together11부터 실행마다 흔들린다고 적힌 문서다.

## 남은 것

- 회사 agent-w 시험은 이 저장소에서 돌릴 수 없다. bid13이 맞춘 입찰 공고 양식 읽기 3건이 풀렸는지는 회사의 다음 대조에서 확인한다.
- 일반·특수 보고 양식의 재구성 출력과 8차 docparse 전문의 차이(위 「양식 3종」 둘째 항목)는 agent-w 양식 처리를 거친 출력과 처리 전 요소의 차이로 보고 있으나 확인하지 못했다.
- docx 무결이 아닌 11건, xlsx 인쇄 보기 3건(StructuredRefs, dataValidationTableRange의 쪽 수, customIndexedColors의 글자 재현)과 이미지 한국어의 서식 표·점선 표는 각 노드 기록의 「남은 것」에 있다.
- pdfhead13의 163 표지 제목 부수 효과(「SEAGRASS」가 빠짐)는 고치지 않았다(pdfhead13 기록).
- 성능(TH-51·53), big_file 단독 실행, 검토 화면 캡처, Python 3.13 전체 pytest, 오프라인 묶음 재생성은 이번 범위가 아니어서 다시 재지 않았다.
- 측정 스크립트(together12의 `measure_t10.py`·`compare_bench.py`·`odl_run.py`·`md_fidelity.py`·`office_table.py`·`pq_compare.py`·`inversions.py`·`formats_dump.py`·`forms_check.py`·`rebuild_forms.py`·`forms_chunks.py`와 공개 점검 스크립트의 사본, indent12의 `forms_display.py` 사본, xlsxview13의 `xv13-rescore.py` 사본, bid13의 `dump.py`·`compare_bid.py`·`rebuild_bid.py`·`elements_bid.py` 사본, 이 노드가 새로 쓴 `compare_t13.py`·`formats_compare13.py`·`office_attrib.py`·`forms3.py`)는 저장소에 넣지 않았다.
