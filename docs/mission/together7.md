# mission-11 together7 노드: 일곱 번째 묶음을 합친 커밋의 시험·재측정

`mission/together7`은 3eac41b(여섯 번째 묶음까지 합친 커밋에 기록을 더한 커밋)에서 갈라진 브랜치다. 여기에 일곱 번째 묶음의 노드 네 브랜치를 `git merge --no-ff`로 합쳤다. 네 노드는 다음과 같다.

- imgstruct7: 이미지 엔진이 OCR 줄의 잉크(글줄 상자 안 화소로 잰 글자 굵기·크기)로 제목을 고르고, 열 사이 빈 띠로 선 없는 표를 복원한다. PDF 엔진 제목 규칙의 후보 뒤 처리를 공개 함수로 떼어 이미지 엔진과 같이 쓴다. 파싱 품질 정답 묶음 parse-gold에 한국어 이미지 26쪽(한글 2022로 변환한 PDF 한 쪽을 그린 그림과 그 PDF에서 만든 정답)을 더했고, 보고서가 이미지 영어 묶음(`image:odl`)과 한국어 묶음(`image:ko`)의 값을 따로 낸다.
- hwpxhead7: hwpx 제목의 등급 출처를 바르게 적고, 제목 상자 표를 배치용 표로 표시하고, 서식 표 칸 안에만 개요 문단이 있는 한글 문서도 본문 제목을 겉모양(글자 크기·굵기)으로 고른다. 마지막 규칙은 hwp5 `TreeBuilder`도 바꾼다. parse-gold hwpx 정답에 사람이 화면에서 표시한 겉모양 제목(`tools/parse_gold/hwpx_headings.csv`)을 더하고 개요 단계 상한을 9로 맞췄다.
- tocchunk7: 오피스 형식의 쪽 글과 문서 글을 잇는 규칙(`src/docengine/engines/render/pages.py`) 셋과 목차 점선 리더 처리를 고쳐, `oasis__taxii-v2.1-os.docx` 목차 청크의 쪽 범위가 4~53쪽에서 4~5쪽으로 돌아왔다.
- headopt7: docparse 0.4.0 호환 계층(`src/docparse`)에 환경 변수 `DOCPARSE_ENGINE_HEADINGS`를 더했다. 기본값은 꺼짐이고, `1`이면 docparse 규칙으로 정한 제목은 그대로 두고 docengine 엔진이 제목으로 본 hwp 줄을 제목으로 더한다.

합친 뒤 텍스트 충돌은 hwpxhead7을 합칠 때 두 파일(`tools/parse_gold/__main__.py`, `tests/bench/test_parse_gold.py`)에서 났고 두 쪽 줄을 모두 살렸다. 의미가 맞닿는 곳 여섯 군데를 코드와 측정으로 확인했고 고칠 것은 없었다. 합친 커밋 뒤에는 이 기록과 README만 더했다.

측정(H1·오피스·ODL·md 본문 보존·성능·big_file·parse-gold·엔진 제목 선택지·검토 화면·노드 값)은 합친 커밋 23cefda를 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 전체 pytest도 23cefda에서 돌렸다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/imgstruct7`(f4f16c8) | 58fffff | 없음 |
| 2 | `mission/hwpxhead7`(17c8edf) | c4f43a7 | `tools/parse_gold/__main__.py`, `tests/bench/test_parse_gold.py`(`corpus/manifest/parse-gold.csv`·`docs/spec/parse-quality.md`는 자동 병합) |
| 3 | `mission/tocchunk7`(78b4be4) | dc8c674 | 없음 |
| 4 | `mission/headopt7`(279318a) | 23cefda | 없음 |

네 브랜치의 끝 커밋이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. 두 브랜치 이상이 함께 바꾼 파일은 넷이고 모두 imgstruct7과 hwpxhead7이 함께 바꿨다: `tools/parse_gold/__main__.py`, `tests/bench/test_parse_gold.py`, `corpus/manifest/parse-gold.csv`, `docs/spec/parse-quality.md`. tocchunk7과 headopt7은 다른 노드와 겹치는 파일이 없다. 문서는 노드마다 자기 파일(`docs/mission/<노드>.md`)을 더했고, README는 headopt7만 바꿨다.

## 맞물림 정리

### 1. 정답 생성기(imgstruct7의 한국어 이미지 경로, hwpxhead7의 사람 표시 제목)

두 충돌은 같은 함수 `build`와 시험 파일의 import 줄에서 났다.

- `tools/parse_gold/__main__.py`의 목록 행: imgstruct7은 `truth_method`를 `METHODS[item.method or item.format]`으로 바꿔 한국어 이미지 행에 한컴 PDF 정답 방법(`image-hancom`)을 적게 했다. hwpxhead7은 `truth_reviewer`를 함수 `_reviewer(item.doc_id, looked)`로 바꿔 사람이 겉모양 제목을 표시한 hwpx 행을 따로 적게 했다. 합친 코드는 두 줄을 모두 새 쪽으로 둔다. `looked`는 hwpxhead7이 같은 반복 안에서 이미지 행에도 계산하므로(이미지 문서는 표시 목록에 없어 거짓) 한국어 이미지 행에서도 정의되어 있다.
- `tests/bench/test_parse_gold.py`: imgstruct7의 `from parse_gold.hancom_pdf import read_pdf_page`와 hwpxhead7의 `from parse_gold.hwpx import apply_look_headings, look_heading_marks, read_hwpx, text_digest`를 함께 둔다. 두 노드의 시험이 모두 합친 코드에서 통과했다(아래 「시험」).

합친 생성기로 정답을 처음부터 다시 만들어 두 노드의 정답과 맞댔다(아래 「parse-gold 정답 폴더」). 다시 쓴 `corpus/manifest/parse-gold.csv`는 자동 병합 결과와 바이트까지 같았다(`git status`에 변경 없음).

### 2. 척도 정의 문서(`docs/spec/parse-quality.md`)

자동 병합 결과를 읽었다. imgstruct7은 첫 문단에 이미지 영어·한국어 묶음과 보고서 `groups`를, 정답 표에 「이미지(한국어, `ko-`)」 행을 더했다. hwpxhead7은 hwpx 행의 제목 정의에 상한 9와 사람 표시 제목을 적고 「hwpx 겉모양 제목 표시」 절을 더했다. 두 변경은 다른 행과 절에 있고 서로 어긋나는 문장이 없다.

### 3. 엔진 제목 선택지(headopt7)와 hwp5 엔진 제목(hwpxhead7)

hwpxhead7의 938d750은 hwp5 `TreeBuilder`도 바꿔, H1에서 `basicsReport.hwp`의 표지 글상자 둘째 줄 「두 줄로 작성」을 1단계 제목으로 새로 올린다. hwpxhead7 기록대로 호환 계층의 기본 출력은 제목을 스타일 이름으로 정하므로 이 변화를 따라가지 않는다. headopt7의 선택지를 켜면 호환 계층이 엔진 제목을 더하므로 합친 코드에서만 이 제목이 들어와야 한다. 두 사본으로 같은 문서를 읽어 확인했다(`data/bench/together7/basics-heads.out`, 측정 스크립트 `basics_heads.py`는 저장소에 넣지 않음).

| 사본 | 호환 계층 끔 제목 | 호환 계층 켬 제목 |
|---|---|---|
| headopt7 끝 커밋(12f6b82, 엔진은 3eac41b와 같음) | 없음 | 없음 |
| 합친 커밋(23cefda) | 없음 | `[1, "두 줄로 작성    "]` 하나 |

H1 545건 측정(아래 「엔진 제목 선택지 H1 545건」)에서도 켬 출력이 headopt7 측정과 다른 문서는 이 한 건뿐이었다. 두 변경은 함께 동작하고, 기본값(끔)의 출력은 바뀌지 않는다.

검토 화면의 OKF 탭도 같은 값을 따른다. 검토 서버가 파일마다 부르는 `docengine.review.convert_file`의 OKF JSON에서 제목 요소를 뽑아 `build_document`의 제목 목록과 맞댔다(`data/bench/together7/okf_tab-23cefda.out`, together6의 `okf_tab.py` 사본).

| 문서(H1 말뭉치) | 끔: `build_document` / OKF 탭 | 켬: `build_document` / OKF 탭 | 두 목록이 같음 |
|---|---:|---:|---|
| `basicsReport.hwp` | 0 / 0 | 1 / 1 | 끔·켬 모두 같음 |
| `oss/rhwp/kps-ai.hwp` | 61 / 61 | 98 / 98 | 끔·켬 모두 같음 |
| `public/kr_156369128_189359172.hwp` | 0 / 0 | 1 / 1 | 끔·켬 모두 같음 |
| `oss/rhwp/KTX.hwp` | 30 / 30 | 36 / 36 | 끔·켬 모두 같음 |

끔 값 61(kps-ai)과 30(KTX)은 together6의 OKF 탭 확인 값과 같다.

### 4. PDF 제목 규칙 분리(imgstruct7)

imgstruct7은 `src/docengine/engines/pdf/structure.py`의 후보 뒤 처리를 공개 함수로 떼어 냈다(구조 변경 b3b205c). hwpxhead7은 hwp·hwpx 엔진만 바꿨으므로 같은 파일을 건드리지 않았다. 합친 사본으로 ODL 200건을 다시 측정하니 예측 markdown 200개가 together6와 바이트까지 같았다(아래 「ODL」). PDF 엔진 출력이 그대로라는 뜻이다.

### 5. 쪽 글 잇기(tocchunk7)

tocchunk7만 `src/docengine/engines/render/pages.py`를 바꿨다. 오피스 112건의 채점 값이 tocchunk7 최종 측정과 같고(흔들리는 문서 하나 제외), taxii 목차 청크와 점선 네 꼴의 글자 대응도 tocchunk7 값과 같다(아래 「오피스」, 「노드 값 재확인」).

### 6. parse-gold 보고(imgstruct7의 이미지 묶음 분리)와 hwpx 정답(hwpxhead7)

imgstruct7은 `src/docengine/bench/structure_pipeline.py`에 이미지 묶음 값(`groups`)을 더했고, hwpxhead7은 hwpx 정답만 바꿨다. 합친 사본의 parse-gold 실행에서 이미지 형식과 두 묶음의 값·문서 채점 값은 imgstruct7 최종 실행과, hwpx는 hwpxhead7 최종 실행과, docx·pptx·xlsx는 together6·두 노드 실행 셋 모두와 같았다(아래 「파싱 품질 parse-gold」).

### 고친 것

없다. 기존 시험의 단언·기대값은 바꾸지 않았다.

## parse-gold 정답 폴더

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않고 목록에 출처와 라이선스만 적는다. 이 worktree의 `data/bench/parse-gold`를 실제 폴더로 만들고, `inputs`만 parsegold6 worktree의 정답 입력 폴더를 기호 링크로 이었다(imgstruct7과 같은 방식이다. hwpxhead7은 같은 폴더를 복사해 썼다). 한국어 이미지의 원본 PDF는 `data/hwp-corpus/ref2022`에서, 영어 이미지의 원본 PDF는 `data/odl-bench`에서 읽는다. 원본 폴더 두 곳은 건드리지 않았다.

명령: `uv run python tools/parse_gold build --root data`(29초). 문서 369건(docx 73, pptx 73, xlsx 24, hwpx 143, 이미지 56)을 썼고 읽지 못한 문서는 0건이다(`data/bench/gold-build.out`). 이어서 `tools/fetch_corpus.py --verify --bundle parse-gold --root data`가 일치 369, 불일치 0, 없음 0이었다(`data/bench/together7/gold-verify.out`).

다시 만든 정답 JSON과 이미지 PNG의 SHA-256을 두 노드 worktree의 같은 파일과 맞댔다(`data/bench/together7/gold-*.sha256`).

| 형식 | 파일 | imgstruct7과 같음 | hwpxhead7과 같음 |
|---|---:|---|---|
| docx·pptx·xlsx 정답 | 170 | 170 | 170 |
| hwpx 정답 | 143 | 121(다른 22개는 hwpxhead7이 바꾼 상한 9의 `outline.hwpx` 하나와 사람 표시 21개) | 143 |
| 이미지 PNG와 정답 | 112 | 112 | 60(나머지 52개는 hwpxhead7에 없는 한국어 26쪽) |

목록의 행도 형식별로 맞댔다. 이미지 56행은 imgstruct7 목록과, hwpx 143행은 hwpxhead7 목록과, docx·pptx·xlsx 170행은 두 목록 모두와 열 전체가 같다(`data/bench/together7/gold-manifest-compare.out`).

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive 23cefda src corpus docs/spec tools tests`를 `data/bench/src-23cefda`에 풀고 `viewer`는 작업 폴더의 빌드를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(엔진 제목 선택지 측정은 사본의 `tests/acceptance`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록(`DOCENGINE` 줄)과 bench 보고서의 `context.manifest`로 확인했다 |
| rea-hwp | 0.2.22. `direct_url.json`의 `commit_id`가 b81523f다(together6과 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| 차례 | 시험과 측정을 한 대기열 스크립트(`data/bench/queue.sh`)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하를 `data/bench/<이름>.start`·`.end`에 남겼다. 측정 시작 때 1분 부하는 1.0~2.0이었다 |

## 시험(c1)

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,810 통과, 실패 0, 건너뜀 0(31분 12초) | `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> uv run pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,164 통과, 실패 0, 건너뜀 646(말뭉치 635, LibreOffice 8, 계약 JSON 2, KaTeX 1)(14분 55초) | `REA_HWP_CORPUS=<없는 폴더> uv run pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0 | `npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests` 통과, `ruff format --check src tests` 319개 파일 그대로 | `uv run ruff check src tests`, `uv run ruff format --check src tests` |
| (다) mypy | 149개 파일 문제 없음 | `uv run mypy src` |

- 시험 수: together6의 2,654건에 imgstruct7 21건, hwpxhead7 98건, tocchunk7 11건, headopt7 26건을 더하면 2,810건이고 (가)의 수와 같다. 노드 수는 각 노드 기록의 마지막 전체 pytest(imgstruct7 2,675, hwpxhead7 2,752, tocchunk7 2,665, headopt7 2,680)에서 2,654를 뺀 값이다.
- (나)의 말뭉치 건너뜀은 together6의 526건에서 635건으로 109건 늘었다. 이번 묶음이 더한 시험 156건 가운데 말뭉치 문서를 읽는 시험이다. LibreOffice 8건, 계약 JSON 2건, KaTeX 1건은 together6과 같다.
- 두 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together6에도 같은 경고가 있었다.
- 병합 직후 겹친 영역 시험 일곱 파일(`test_parse_gold.py`, `test_structure_pipeline.py`, `test_req_cmp_004_engine_headings.py`, `test_req_mod_009_look_headings.py`, `test_req_eng_013_hwpx_pairs.py`, `test_req_eng_023_image_structure.py`, `test_req_eng_041_render_backend.py`)을 먼저 돌려 273건이 통과했다.
- 출력은 `data/bench/pytest-a.out`, `pytest-b.out`, `data/bench/together7/viewer-acceptance-23cefda.out`, `lint-23cefda.out`에 있다.

## 재측정(c2)

이번 묶음에서 값이 바뀔 것으로 예상한 곳은 셋이다. 오피스 TH-42는 tocchunk7 최종 측정과, parse-gold 이미지는 imgstruct7 최종 측정과, parse-gold hwpx는 hwpxhead7 최종 측정과 같아야 한다. hwpxhead7의 hwp5 제목 변화는 docengine 청크(`basicsReport` 한 문서)에만 드러나야 하고, 나머지 값은 together6과 같아야 한다. 아래 표에서 굵게 쓴 값이 together6보다 낮은 값이다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together7-23cefda`(05:08~05:29, 20분 59초, 시작 부하 1.02). OCR 모델 변수(`DOCENGINE_OCR_MODEL_DIR`)는 주지 않았다(together6과 같음).

| 척도 | together6(eee4365) | 이 노드 | 분자/분모 |
|---|---|---|---|
| 문서 통과 | 536/548 | 536/548 | 실패 12, 검사불가 0 |
| TH-01 | 97.810% | 97.810% | 536/548 |
| TH-10 | 99.352% | 99.352% | - |
| TH-11 | 99.042% | 99.042% | - |
| TH-13 | 97.2495131 | 97.2495131 | - |
| TH-14 | 0.054711 | 0.054711 | 목표 1.0 이하 |
| TH-15 | 65/65 | 65/65 | - |
| TH-18(gzip, viewer.js / 뷰어 화면) | 1,135 / 5,955바이트 | 1,135 / 5,955 | 상한 30KB / 300KB |
| TH-42 | 99.99924%, 미달 | 같음 | - |
| TH-44 | 99.113% | 99.113% | - |

문서 548건의 채점 값(`documents`에서 처리 시간·결과 파일 이름을 뺌), 결과 파일 548개(`results/*.json`에서 그리기 시간과 엔진 표시를 뺌), 임계값 판정 전체(`thresholds`), 잉크 값(`ink`)이 together6과 모두 같다(`data/bench/together7/h1-compare.out`, together6의 비교 스크립트 `compare_bench.py` 사본). H1 결과 파일에는 제목이 담기지 않으므로 hwpxhead7이 바꾼 `basicsReport`의 제목은 이 값에 드러나지 않는다. big_file은 이 실행 안에서 그리기 77.9초였다.

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together7-23cefda`(05:29~05:46, 17분 2초, 시작 부하 1.99). `govuk__UKGT_1.27.docx`(1,867쪽)가 시간 상한에 걸리지 않고 그려졌으므로(200.6초) 단독 채점 없이 이 실행의 보고서를 그대로 썼다. tocchunk7 열은 tocchunk7 worktree의 `data/bench/office-tocchunk7-1e69f3d/report.json`이다.

| 척도 | 몫 | together6(eee4365) | tocchunk7(1e69f3d) | 이 노드 | 기준 |
|---|---|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 85/112 | 85/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 24/37 / 29/37 | 같음 | 24/37 / 29/37 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | 같음 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | 같음 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | 1/6 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 통과 294, 실패 0, 검사불가 0 | - | 통과 294, 실패 0, 검사불가 0 | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,523,542/5,883,706 | 1,523,542 | 1,523,542 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 131/1,391 | 130/1,391 | **130/1,391** | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,314/3,699 | 1,314/3,699 | 1,314/3,699 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 47/61 | 47/61 | 47/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,399,281/5,486,854 | 5,399,286 | 5,399,285 | - |
| TH-11 | 글줄 재현 | 1,525,010/6,159,627 | 1,525,009 | **1,525,009** | - |
| TH-13 | 잉크 F1 | 96.9533 | 96.9533 | 96.9533 | - |
| TH-14 | 쪽 SVG와 쪽 HTML 잉크 F1 차 | 0.0138 | 0.0138 | 0.0138 | ≤ 1.0 |
| TH-15 | 복사 글이 맞은 쪽 | 49/49 | 49/49 | 49/49 | - |
| TH-42 | | 5,359,665/5,405,542 | 5,399,719/5,419,989 | 5,399,719/5,419,989 | - |
| TH-44 | | 618/929 | 618/929 | 618/929 | - |

격자 보기 몫은 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(`data/bench/together7/check_xlsx-23cefda.out`). 척도 값은 `data/bench/together7/office-table.out`에 세 보고서를 나란히 뽑아 두었다.

문서 단위 대조: tocchunk7 최종 보고서와 채점 값이 다른 문서는 흔들리는 `customIndexedColors.xlsx` 하나다(`order_recall` 15 → 14, `data/bench/together7/office-vs-1e69f3d.out`). 결과 파일까지 비교하면 이 문서와 `numfmt.pptx`의 쪽 모델만 다르다. TH-18은 tocchunk7 측정 사본에 `viewer/dist`가 없어 그쪽이 「측정 안 됨」이었을 뿐이다. together6과 비교하면(`office-vs-together6.out`) 채점 값이 다른 문서는 17건이고, 그중 16건은 tocchunk7이 바꾼 글자 대응(`glyph_map`, TH-42 분자)이며 나머지 하나는 `numfmt.pptx`다.

together6보다 낮은 굵은 값의 원인은 다음과 같다.

| 값 | 원인 | 판단 |
|---|---|---|
| TH-12 pptx 글자 원점 131 → 130 | `numfmt.pptx` 한 문서다(`origin` 19 → 18/90). tocchunk7 최종 측정도 130이다 | **흔들리는 문서로 따로 표시한다.** 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 4·7쪽의 글이 달라진다(together5.md). 이 노드의 글 순서는 52/76(together6 48)이고, TH-10이 together6보다 4글자 많은 것도 이 문서에서 왔다 |
| TH-11 글줄 재현 1,525,010 → 1,525,009 | TH-11은 문서별 `origin` 합이다. 위 `numfmt.pptx`의 1이 전부다 | **흔들리는 문서로 따로 표시한다** |
| `customIndexedColors.xlsx` | 이 노드의 채점 값은 together6과 같고, tocchunk7 최종 측정과는 `order_recall`이 15 → 14로 다르다. 변환마다 한 글자씩 달라진다(viewer5.md, together5.md) | **흔들리는 문서로 따로 표시한다** |
| `56644.xlsx` | 머리글의 오늘 날짜가 측정 날짜마다 바뀐다(docxview6.md 5.1절). 이번 측정은 together6과 채점 값이 같고 쪽 모델만 다르다 | **날짜에 따라 달라지는 문서로 따로 표시한다** |

TH-42가 together6보다 40,054글자 늘어난 것은 tocchunk7이 보고한 변화이고 값이 tocchunk7 최종과 같다.

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together7/odl_run.py run --out data/bench/odl-together7-23cefda`(05:46~05:47, 변환 53.2초). `odl_run.py`는 together6이 쓴 측정 스크립트의 사본이고 저장소에 없다. opendataloader-bench 평가기의 파이썬 환경은 together6이 만든 것을 그대로 썼다.

| 척도 | together6 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 0.821198 / 0.830575 |
| NID | 0.946488 | 0.946488 |
| 제목 MHS | 0.810500 | 0.810500 |
| 제목 F1 | 0.692683(217 / 142 / 193) | 0.692683(찾음 217 / 맞음 142 / 정답 193) |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together6과 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간 말고 모두 같다. 그래서 문서별로 내린 것이 없다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together7/md_fidelity.py data/bench/together7/md-bad-23cefda.json data/bench/together7/chunk-paths-23cefda.jsonl`(05:47~05:55, 8분 15초). together6의 `md_fidelity.py` 사본에서 시험 도우미와 목록을 읽는 저장소 경로 한 줄만 측정 사본으로 바꿨다.

| 척도 | together6 | 이 노드 |
|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 |
| 누락 | 40 | 40 |
| 초과(중복) | 448 | 448 |
| 불일치 문서 | 23 | 23 |
| 청크(기본 설정) / 1,200자 초과 / 스키마 오류 / 상자 없는 청크 | 10,248 / 0 / 0 / 0 | 10,249 / 0 / 0 / 0 |
| 절 경로가 채워진 청크(기본 설정) | 8,098(79.0%) | 8,100(79.0%) |

문서별 누락·초과 기록 파일이 together6(`md-bad-eee4365.json`)과 바이트까지 같다. 문서별 청크·절 경로 수 547줄 가운데 다른 줄은 `basicsReport` 하나다(청크 3 → 4, 절 경로 청크 1 → 3, `data/bench/together7/chunk-paths-diff.out`). hwpxhead7이 이 문서의 표지 둘째 줄 「두 줄로 작성」을 1단계 제목으로 올렸기 때문이고, hwpxhead7 기록의 「청크 3 → 4」와 맞는다. 값이 늘어난 쪽이다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together7-23cefda`(같은 명령으로 `-r2`, `-r3`도 측정, 05:55~05:59, 시작 부하 1.0~1.4)

| 척도 | 기준 | together6 1·2·3회 | 이 노드 1·2·3회 |
|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.117 · 0.116 · 0.115초 | 0.118 · 0.116 · 0.117초 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.145 · 0.136 · 0.141초 | 0.125 · 0.133 · 0.133초 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.0539 · 0.0487 · 0.0479초 | 0.0480 · 0.0530 · 0.0471초 |

세 값 모두 기준 안이고 together6과 범위가 겹친다. 값은 각 `perf.json`의 `TH-51.value`, `TH-53.move_p95`, `TH-53.render_p95`다. 이번 묶음은 뷰어와 쪽 보기 생성 코드를 바꾸지 않았다.

### big_file 그리기 시간

명령: H1 목록에서 big_file 한 줄만 둔 목록 `big.csv`를 측정 사본의 `corpus/manifest`에 두고(저장소에는 넣지 않음) `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus big --engine docengine --jobs 1 --out data/bench/big-together7-23cefda-1`(같은 명령으로 `-2`).

| 실행 | 시작 부하 | 그리기 시간(`render_seconds`) |
|---|---|---|
| together6 단독 1·2회 | 1.12 · 1.02 | 78.9 · 79.3초 |
| together6 H1 실행 안 | - | 79.6초 |
| 이 노드 단독 1·2회 | 1.02 · 1.00 | 78.3 · 78.5초 |
| 이 노드 H1 실행 안 | - | 77.9초 |

채점 값은 H1 실행과 같다. 처리 시간 상한(240초)까지 여유는 160초 안팎이다.

### 파싱 품질 parse-gold(PQ-01~05)

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together7-23cefda`(06:07~06:18, 617.5초, 시작 부하 1.00). 정답은 위 「parse-gold 정답 폴더」에서 다시 만든 369건이다. 오피스 형식은 다른 점수판과 같은 Docker LibreOffice 명령으로 조판했다.

| 형식·묶음 | 문서(엔진 실패) | PQ-01 제목 F1(글) | PQ-02 제목 F1(글·단계) | PQ-03 표 칸 일치 | PQ-03s | PQ-04 글자 재현 | PQ-05 읽는 차례 |
|---|---:|---|---|---|---|---|---|
| docx | 73(0) | 0.9948 | 0.9948 | 1.0000 | 1.0000 | 0.999994 | 1.0000 |
| pptx | 73(1) | 0.9515 | 0.9515 | 1.0000 | 1.0000 | 0.9419 | 0.9962 |
| xlsx | 24(0) | 값 없음(정답 제목 0) | 값 없음 | 0.9709 | 0.9793 | 1.0000 | 1.0000 |
| hwpx | 143(0) | 0.6878 | 0.6825 | 0.9977 | 0.9977 | 0.999886 | 1.0000 |
| 이미지 영어(`image:odl`) | 30(0) | 0.7027 | 0.6486 | 0.6791 | 0.7948 | 0.9084 | 0.9548 |
| 이미지 한국어(`image:ko`) | 26(0) | 0.3333 | 0.0833 | 0.2937 | 0.3744 | 0.9674 | 0.9935 |
| 이미지 전체 | 56(0) | 0.4204 | 0.2166 | 0.4099 | 0.5012 | 0.9237 | 0.9793 |

근거는 `data/bench/pq-together7-23cefda/report.json`의 `formats`와 `groups`다.

together6과의 비교(`pq-together6-eee4365`):

| 형식·묶음 | together6 | 이 노드 | 판단 |
|---|---|---|---|
| docx·pptx·xlsx | 위 표와 같음 | 같음 | 문서 170건의 채점 값도 같다 |
| hwpx PQ-01 / PQ-02 | 0.6735 / 0.6633 | 0.6878 / 0.6825 | hwpxhead7이 정답을 넓히고(사람 표시 제목) 엔진을 고친 값이다. PQ-03·04·05는 같다 |
| 이미지 영어 30건 PQ-01 / PQ-03 / PQ-04 / PQ-05 | 0.0 / 0.1764 / 0.9039 / 0.9548 | 0.7027 / 0.6791 / 0.9084 / 0.9548 | imgstruct7이 보고한 변화다. 낮아진 값은 없다 |
| 이미지 한국어 26건 | 없음(정답이 없었음) | 위 표 | imgstruct7이 더한 묶음이다 |

노드 보고와의 문서 단위 대조(`data/bench/together7/pq-compare.out`, 측정 스크립트 `pq_compare.py`는 저장소에 넣지 않음): 이미지 56건(영어 30, 한국어 26)은 imgstruct7 최종 실행(`pq-4cf117d`)과, hwpx 143건은 hwpxhead7 최종 실행(`pq-newgold-938d750`)과, docx·pptx·xlsx 170건은 together6·imgstruct7·hwpxhead7 세 실행 모두와 형식별 값과 문서 채점 값(처리 시간 제외)이 같다. 검사불가는 형식마다 0건이다. pptx 엔진 실패 1건은 parsegold6이 보고한 매크로 포함 pptx(`keyframes.pptx`)의 형식 판별 거부다.

참고 목표(TH-23 제목 F1 docx·hwpx ≥ 0.90 등)는 parse-gold가 대리 측정이라 판정하지 않는다(parsegold6.md 4.2절).

### 엔진 제목 선택지 H1 545건(`DOCPARSE_ENGINE_HEADINGS`)

명령: `PYTHONPATH=<측정 사본>/src:<측정 사본>/tests/acceptance uv run python data/bench/together7/measure7.py h1 off,on data/bench/together7/h1-23cefda.jsonl 3`(06:22~06:39, 작업자 3개, 16분 45초)과 같은 스크립트의 `c13`(회사 표본 13건). `measure7.py`는 headopt7의 측정 스크립트 사본이고, 문서마다 끔과 켬으로 `build_document`·`read_table_grid`·`chunk_document`를 돌려 제목·절 경로·글자 보존을 세고 각 출력 repr의 sha256을 적는다. 합계는 headopt7의 `summary7.py` 사본으로 냈다(`data/bench/together7/h1-summary-vs-base.txt`, `c13-summary-vs-base.txt`). 기준은 headopt7이 잰 3eac41b 값(headopt7 worktree의 `h1-base-3eac41b.jsonl`)이다.

| 값 | 3eac41b(끔만 있음) | headopt7 끔 / 켬 | 이 노드 끔 / 켬 |
|---|---|---|---|
| 끔 출력 해시 네 가지가 3eac41b와 같은 문서 | - | 545/545 | 545/545 |
| 제목 | 5,775 | 5,775 / 6,331 | 5,775 / 6,332 |
| 절 경로가 있는 청크 / 청크 | 5,032 / 7,284(69.08%) | 5,032 / 7,284(69.08%) / 5,935 / 7,361(80.63%) | 5,032 / 7,284(69.08%) / 5,938 / 7,362(80.66%) |
| 글자 보존 문서 | 543 | 543 / 543 | 543 / 543 |
| 켬에서 빠진 끔 제목이 있는 문서 | - | 0 | 0 |

켬 값이 headopt7 보고보다 제목 1개, 청크 1개, 경로 청크 3개 많다. 545건을 문서마다 맞대니 headopt7 측정(`h1-12f6b82.jsonl`)과 다른 문서는 켬의 `basicsReport` 하나다(`data/bench/together7/h1-on-vs-12f6b82.out`). 맞물림 3절의 「두 줄로 작성」 제목이 들어와 청크가 3 → 4, 경로 청크가 0 → 3이 됐다. 끔 출력은 545건 모두 headopt7 측정과도 같다. 회사 표본 13건도 끔 해시가 13건 모두 3eac41b와 같고, 켬 제목 889 → 960, 경로 청크 970/1,042 → 987/1,051이다.

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋(23cefda) | 근거 |
|---|---|---|---|
| imgstruct7 | 이미지 영어 PQ-01 0.703, PQ-03 0.679, 한국어 PQ-01 0.333, PQ-03 0.294 | 0.702703, 0.679121, 0.333333, 0.293674. 문서 56건 채점 값 모두 같음 | `pq-together7-23cefda/report.json`의 `groups.image:odl`·`groups.image:ko` |
| hwpxhead7 | hwpx PQ-01 0.6878(새 정답) | 0.687831. 문서 143건 채점 값 모두 같음 | 같은 보고서의 `formats.hwpx` |
| hwpxhead7 | 정답 해시(hwpx 143개) | 143개 모두 같음 | 위 「parse-gold 정답 폴더」 |
| imgstruct7 | 정답 해시(이미지 PNG·정답 112개), 목록 369행 | 112개 모두 같음, `fetch_corpus --verify` 일치 369 | 위 「parse-gold 정답 폴더」 |
| tocchunk7 | taxii 목차 청크 4~5쪽, TH-42 5,399,719 | b53 4~5쪽, b98 6쪽. 청크 165개의 쪽 범위, 먼 anchor 2개, 글자 대응 112,128/112,192가 tocchunk7 측정과 같음. 오피스 TH-42 5,399,719/5,419,989 | `data/bench/together7/taxii-23cefda-2.jsonl`(tocchunk7의 `anchors.py` 사본, 기준은 tocchunk7의 `office-fix-1cd00c9.jsonl` taxii 줄), `office-together7-23cefda/report.json`의 `thresholds.TH-42` |
| tocchunk7 | 점선 네 꼴의 글자 대응(기입란·말줄임·손 목차) | 11개 요소 모두 글자 대응 전부(예: 「Name of applicant …」 39/39, 「Introduction ........ 3」 21/21). 출력이 tocchunk7 최종(1e69f3d)과 같음 | `data/bench/together7/form-probe-23cefda.out`(검토의 재현 스크립트 `form_probe.py` 사본) |
| headopt7 | 끔 출력이 3eac41b와 바이트로 같음, 켬 H1 545건 경로 청크 80.63% | 끔 545/545 같음, 켬 80.66%(차이는 `basicsReport` 하나) | 위 「엔진 제목 선택지 H1 545건」 |
| 검토 화면 | 7형식과 깨진 파일에서 열리고 외부 요청·콘솔 오류 0 | 아래 표와 같이 모두 열림. 요청 145건이 모두 `http://127.0.0.1:8737/`·`blob:`·`data:` 가운데 하나이고, 콘솔 오류와 pageerror 0건 | `data/bench/together7/review-23cefda/summary.json`(`files`·`requests`·`outside_requests`·`console_errors`) |

taxii는 처음에 LibreOffice 명령 변수(`DOCENGINE_SOFFICE_COMMAND`)를 주지 않고 돌려 쪽이 0으로 나왔다(`taxii-23cefda.jsonl`, 쓰지 않음). bench 기본값과 같은 Docker 명령을 주고 다시 측정한 값을 위에 적었다.

검토 화면은 together6의 캡처 스크립트 사본(`capture.py`, 캡처 대상에 이미지 영어·한국어 한 장씩을 더함)으로 `docengine review <폴더> --port 8737`을 띄우고 headless chromium(1680×1000)으로 파일을 차례로 골라 찍었다. 표본은 together6과 같은 파일에 parse-gold 이미지 두 장을 더했다. 오피스 쪽 보기는 `DOCENGINE_SOFFICE_COMMAND`에 점수판 기본 Docker 명령을, 이미지 OCR은 `DOCENGINE_OCR_MODEL_DIR`에 OCR 모델 폴더를 주었다.

| 파일 | 형식 | 쪽 | 변환 시간(초) | 결과 | 캡처 |
|---|---|---:|---:|---|---|
| `hwp/kr_156369128_189359172.hwp` | hwp5 | 3 | 0.842 | 쪽 보기 | 탭 넷(`hwp-markdown.png` 등) |
| `hwp/kps-ai.hwp` | hwp5 | 77 | 5.365 | 쪽 보기, OKF 탭 | `kps-ai-okf.png` |
| `hwp/multicolumns.hwpx` | hwpx | 0 | 0.245 | 흐름 보기 | `hwpx-okf.png` |
| `office/govuk__TN184.docx` | docx | 2 | 1.268 | 쪽 보기(LibreOffice) | `docx-chunks.png` |
| `office/tdf134862.pptx` | pptx | 1 | 1.082 | 쪽 보기(LibreOffice) | `pptx-okf.png` |
| `office/FormatKM.xlsx` | xlsx | 0 | 0.284 | 시트 흐름 보기 | `xlsx-markdown.png` |
| `other/tac-case-002.pdf` | pdf | 1 | 0.252 | 쪽 보기 | `pdf-okf.png` |
| `other/hankom2.png` | image | 1 | 0.448 | 쪽 보기(OCR) | `png-markdown.png` |
| `other/ko-kr_156369128-p1.png`(parse-gold 한국어 이미지) | image | 1 | 1.7 | 쪽 보기(OCR), OKF 탭에 잉크로 고른 1·2단계 제목 | `png-ko-okf.png` |
| `other/odl-01030000000001.png`(parse-gold 영어 이미지) | image | 1 | 1.898 | 쪽 보기(OCR), OKF 탭 | `png-en-okf.png` |
| `other/broken.docx` | - | - | 0.0 | `CORRUPT` | `error-markdown.png` |

## 공개 저장소 점검

`git diff 3eac41b..HEAD`의 추가 줄 전체(이 문서와 README 포함)와 `git log 3eac41b..HEAD`의 커밋 메시지를 측정용 스크립트(together6의 `public_check.py` 사본, 저장소에 넣지 않음)로 검사했다. 회사 자료는 회사 대조 자료 폴더 세 곳의 파일 여덟 개이고, 공백을 하나로 줄인 글에서 32자 창마다 같은 문자열을 찾았다. 기록 커밋(bd4912c)을 넣은 뒤 HEAD 기준으로 돌린 결과(추가 줄 3,416줄, 커밋 메시지 254줄)를 적는다(`data/bench/together7/public-check-head.json`). 병합 커밋 23cefda 기준 결과(`public-check-pre.json`)와 비교하면 새로 걸린 줄은 이 문서의 설치 명령 한 줄뿐이다. 아래 표를 넣은 커밋(e9ed545) 뒤 같은 검사를 다시 돌렸을 때 새로 걸린 줄은 표 자신의 행 셋(겹친 조각을 나열한 행, 사내 경로·절대 경로 검사 항목의 이름을 적은 행)뿐이었다(`public-check-head2.json`).

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 겹친 줄 7줄, 회사 문장은 0곳이다. 겹친 조각은 이 저장소의 명령·파일 이름이다: 설치 명령 `uv sync --all-extras --python 3.12`(tocchunk7.md, 이 문서), 계약 점검 명령 `tools/check_compat.py signatures`와 계약 시험 파일 이름 `test_req_cmp_002_contract_signatures.py`(`docs/compat/mapping.md`, headopt7.md), 형 표기 조각 `(elements: list[Element]) -> list[`(imgstruct7 시험), 커밋 메시지의 시험 경로 앞부분 `tests/acceptance/test_req_eng_0` |
| 사내 경로(`backend/`로 시작) | 0줄 |
| 사내 저장소 커밋 값 | 0줄. 회사 자료에 나오는 16진 값과 같은 값이 추가 줄과 커밋 메시지에 없다 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로(`/home/`) | 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개이고(`git diff --numstat`), `.py`·`.md`가 아닌 파일은 `corpus/manifest/parse-gold.csv`(목록)와 `tools/parse_gold/hwpx_headings.csv`(제목 글 대신 글 해시 앞 16자와 근거 줄을 적은 표시 목록 213행)뿐이다. 목록 369행은 모두 `source`(받은 주소)와 `license_or_terms`가 채워져 있다. 한국어 이미지의 원본 hwp·PDF와 그린 PNG는 넣지 않았다 |

## 남은 것

- 흔들리는 문서 셋(`numfmt.pptx`, `customIndexedColors.xlsx`, `56644.xlsx`의 머리글 날짜)은 같은 시간대에 노드 코드와 번갈아 다시 채점하지 않았다. 값의 차이가 지난 기록의 흔들림 범위와 같은 문서에서만 났으므로 코드 차이로 보지 않았다.
- hwpxhead7 기록 3.1절의 두 문단 제목 한계(첫 줄 「리포트의 제목」은 제목이 되지 않음)는 합친 코드에서도 그대로다. 엔진 제목 선택지를 켜도 `basicsReport`에는 둘째 줄만 제목으로 들어온다.
- 측정 스크립트(`compare_bench.py`, `okf_tab.py`, `basics_heads.py`, `odl_run.py`, `md_fidelity.py`, `measure7.py`, `summary7.py`, `anchors.py`, `form_probe.py`, `capture.py`, `office_table.py`, `pq_compare.py`, `public_check.py`)는 저장소에 넣지 않았다. 지난 노드들의 스크립트는 노드 worktree와 검토 자료 폴더에서 찾아 경로만 바꿔 썼다.
- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. headopt7의 선택지는 기본값이 꺼짐이고 끈 출력이 3eac41b와 같으므로 회사 쪽 확인 항목은 headopt7.md와 `docs/compat/mapping.md`에 적힌 대로 남아 있다.
