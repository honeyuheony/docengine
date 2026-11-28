# mission-9 together6 노드: 여섯 번째 묶음을 합친 커밋의 시험·재측정

`mission/together6`은 `feat/001-m0-m1-foundation`의 4c3e531(다섯 번째 묶음까지 합친 커밋)에서 갈라진 브랜치다. 여기에 여섯 번째 묶음의 노드 네 브랜치를 `git merge --no-ff`로 합쳤다. 네 노드는 다음과 같다.

- review6: 폴더 안 문서마다 쪽 보기와 파싱 출력(markdown, docparse 청크, OKF 요소, 정본 JSON)을 나란히 보는 검토 화면 `docengine review <폴더>`를 더했다. OKF는 docparse 0.4.0 호환 계층이 내는 문서 요소 형식이다.
- parsegold6: 오피스·hwpx·이미지 파싱 품질 정답 묶음 `parse-gold`(343건)와 척도 PQ-01~05를 더했다(`docengine bench --corpus parse-gold`). 정답 입력 자료는 저장소에 넣지 않고 목록(`corpus/manifest/parse-gold.csv`)에 출처와 라이선스만 적었다.
- docxview6: LibreOffice로 조판할 때 OFL 파생 글꼴 두 가지(Docengine Tall Sans, Docengine Narrow Mono)를 임시 프로필에 넣어 docx 쪽 보기의 무결 문서를 22건에서 24건으로 늘렸다.
- hwphead6: 호환 계층의 hwp 제목 판정 규칙(`src/docparse/_headings.py`)을 고쳐 회사 표본 6건의 제목 수 오차 합을 44에서 42로 줄였다.

합친 뒤 텍스트 충돌은 `THIRD_PARTY.md` 한 곳에서 났고 두 쪽 행을 모두 남겼다. 의미가 맞닿는 곳 네 군데를 코드와 측정으로 확인했고 고칠 것은 없었다. 합친 뒤 검토가 남긴 작은 정리 넷(문구, 시험 공백, 기록)을 따로 커밋했다.

측정(H1·오피스·ODL·md 본문 보존·성능·big_file·parse-gold·검토 화면·노드 값)은 합친 커밋 eee4365를 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더에서 정리 커밋을 만들어도 결과에 섞이지 않게 하려는 것이다. 정리 커밋은 검토 화면 문구, 시험 파일, 문서만 바꾸므로 측정 값에 닿지 않는다. 전체 pytest는 정리 커밋까지 든 82cde29에서 돌렸다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/review6`(353731d) | 813b8da | 없음 |
| 2 | `mission/parsegold6`(23cf16d) | 2e34bde | 없음(`src/docengine/cli.py`는 자동 병합) |
| 3 | `mission/docxview6`(e03a7e4) | 3d0370e | `THIRD_PARTY.md` |
| 4 | `mission/hwphead6`(7991706) | eee4365 | 없음 |

네 브랜치의 끝 커밋이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. 두 브랜치 이상이 함께 바꾼 파일은 `THIRD_PARTY.md`(review6, docxview6)와 `src/docengine/cli.py`(review6, parsegold6) 둘이다. 문서는 노드마다 자기 파일(`docs/mission/<노드>.md`)을 더했고, README는 review6만 바꿨다.

## 맞물림 정리

### 1. THIRD_PARTY.md(review6의 검토 화면 자산, docxview6의 파생 글꼴)

두 노드가 모두 `substitution.json` 행 바로 아래에 행을 더해 충돌했다. review6은 검토 화면 자산 행 셋(`index.html`·`review.js`·`review.css`)을, docxview6은 파생 글꼴 두 묶음과 `OFL.txt`·`FONTLOG.txt` 행 셋을 더했다. 두 쪽 행을 모두 남겨 `substitution.json` → 검토 화면 자산 셋 → 파생 글꼴 셋 차례로 두었다(3d0370e).

- 패키지 안의 `.py`가 아닌 파일을 모두 `THIRD_PARTY.md`에 적었는지 보는 REQ-NFR-043 시험(`test_req_nfr_043_every_asset_in_package_is_listed_in_third_party`)과 REQ-FONT 시험 세 파일(`test_req_font_001_layout_replacements.py`·`test_req_font_001_substitution.py`·`test_req_font_005_scoreboard.py`, 실제 LibreOffice 시험 포함 45건)이 합친 코드에서 통과했다. 전체 pytest (가)에서도 통과했다.

### 2. 검토 화면의 OKF 탭(review6)과 hwp 제목 규칙(hwphead6)

review6은 OKF 요소를 엔진 프로세스 한 번으로 얻으려고 `docparse.assemble.build_document`의 본문을 `document_from_canonical`로 떼어 냈고, 검토 화면은 이 함수를 부른다. hwphead6은 `src/docparse/_headings.py`만 바꿨다. 합친 코드에서 두 경로는 모두 `OkfDocument` 조립 → `docparse._okf` → `_headings.raise_list_headings`·`compat_heading_levels`를 지나므로, 검토 화면의 OKF 탭도 hwphead6 규칙을 따른다.

실제 출력으로도 확인했다. 검토 서버가 파일마다 부르는 `docengine.review.convert_file`의 OKF JSON에서 제목 요소를 뽑아 `build_document`의 제목 목록과 비교했다(`data/bench/together6/okf_tab.out`, 측정 스크립트 `okf_tab.py`는 저장소에 넣지 않음).

| 문서(H1 말뭉치) | 4c3e531 `build_document` | 합친 코드 `build_document` | 합친 코드 검토 화면 OKF 탭 | 두 목록이 같음 |
|---|---:|---:|---:|---|
| `oss/rhwp/kps-ai.hwp`(hwphead6의 d07) | 14 | 61 | 61 | 같음 |
| `oss/rhwp/KTX.hwp`(규칙과 무관한 대조 문서) | 30 | 30 | 30 | 같음 |

검토 화면 캡처(아래 「노드 값 재확인」)에도 kps-ai를 넣어 OKF 탭이 열리는 것을 확인했다(`data/bench/together6/review-eee4365/kps-ai-okf.png`).

### 3. 명령줄(review6의 `review`, parsegold6의 `bench --corpus parse-gold`)

`src/docengine/cli.py`의 자동 병합 결과를 읽었다. review6은 `_review` 함수, `REVIEW_HOST` 상수, `review` 하위 명령 정의, 처리기 표 한 줄을 더했다. parsegold6은 `_bench` 앞머리에 파싱 품질 목록이면 `_structure_bench`로 가는 분기와 그 함수를 더했다. 두 변경은 서로 다른 함수와 정의에 있어 맞닿지 않는다. 두 노드의 명령 시험(`tests/unit/test_review_server.py`, parse-gold 채점 시험)이 합친 코드의 전체 pytest에서 통과했다.

### 4. 파생 글꼴(docxview6)과 파싱 품질 척도(parsegold6)

parsegold6은 4c3e531 엔진으로 PQ를 측정했다. docxview6은 LibreOffice 조판 경로를 바꿨고, docx·pptx·xlsx 엔진은 조판한 쪽을 정본 요소에 잇는다(`with_rendered_pages`). 그래서 파생 글꼴이 PQ 값을 바꿀 수 있는지 봤다. 합친 사본으로 parse-gold를 다시 측정하니 문서 343건의 채점 값(`report.json`의 `documents`, 처리 시간 제외)이 parsegold6 최종 실행과 모두 같았다(아래 「파싱 품질 parse-gold」). PQ는 정본의 제목·표·글 차례로 측정하므로 쪽 배치가 바뀌어도 값이 그대로다.

### 고친 것

| 커밋 | 내용 |
|---|---|
| b9ddb6d | review6 Gemini 2라운드 검토가 남긴 한국어 문구. `cli.py`의 검토 폴더 문구와 `review/__init__.py`의 오류 문구 일곱 곳은 「{name}은」처럼 값의 받침에 따라 틀리는 조사를 붙이고 있어, 조사가 값에 기대지 않는 꼴(「{name} 값은」, 「{file_id} 파일을」, 「{name}: …」, 「…: {path}」)로 바꿨다. 독스트링 어미 하나, `review.js` 주석과 `review6.md`의 button을 버튼으로, `review6.md`의 「화면 왼쪽」을 실제 위치인 가운데 열로 고쳤다. 응답 코드·오류 코드·화면 동작은 그대로다 |
| fc63a65 | README 검토 화면 절에서 checkout·OKF·CSP를 처음 쓸 때 뜻을 풀었다. 이 커밋에 README 「지금 수준」의 파생 글꼴 적용 범위 문단(82cde29 항목)도 함께 들어갔다 |
| 8c55323 | docxview6 검토가 남긴 시험 공백. 원본 글꼴 폴더를 주면 프로필 `user/fonts`가 비는지(`test_req_font_001_font_folder_keeps_layout_fonts_out_of_libreoffice_profile`), `DOCENGINE_FONT_DIR`이 `render_first_working`을 거쳐 fontconfig 설정에 닿고 바꾸기 쌍과 파생 글꼴이 빠지는지(`test_req_font_001_font_dir_variable_reaches_libreoffice_instead_of_layout_fonts`) 본다. `LibreOfficeBackend.render`의 분기 조건을 거짓으로 바꾸면 두 시험이, 환경 변수 읽기를 `None`으로 바꾸면 두 번째 시험이 단언 실패했고, 되돌리면 통과했다 |
| 82cde29 | docxview6 검토가 남긴 기록 공백. 파생 글꼴 복사와 바꾸기 쌍이 형식을 가리지 않고 `LibreOfficeBackend.render`를 거치는 모든 조판(pptx, 인쇄 영역이 있는 xlsx, odt·odp·ods, OOXML로 바꾼 doc·ppt·xls)에 들어간다는 사실을 `docxview6.md` 4.1절과 README에 적었다. 문서 속 대체 이름(`altName`)으로 더하는 쌍만 docx에 한정되고, doc·ppt·xls를 OOXML로 바꾸는 단계(`convert_binary`)에는 넣지 않는다 |

기존 시험의 단언·기대값은 바꾸지 않았다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive eee4365 src corpus docs/spec tools`를 `data/bench/src-eee4365`에 풀고 `viewer`는 작업 폴더의 빌드를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다. 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록(`DOCENGINE` 줄)과 parse-gold 목록 경로(`context.manifest`)로 확인했다 |
| rea-hwp | 0.2.22. `direct_url.json`의 `commit_id`가 b81523f다 |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. parse-gold 정답 입력 자료는 parsegold6 worktree의 `data/bench/parse-gold`를 기호 링크로 이었고, `tools/fetch_corpus.py --verify --bundle parse-gold`가 일치 343, 불일치 0, 없음 0이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6`(sha256:2acc0dd9e294) |
| 기계 부하 | 측정을 시작할 때 1분 부하가 0.4~1.7이었다. 무거운 실행은 한 번에 하나만 돌렸고, 시작 전 `free -m`으로 가용 메모리(20GB 안팎)를 확인했다 |

## 시험(c1)

전체 pytest는 정리 커밋까지 든 82cde29에서 돌렸다.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,654 통과, 실패 0, 건너뜀 0(30분 8초) | `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> uv run pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,117 통과, 실패 0, 건너뜀 537(말뭉치 526, LibreOffice 8, 계약 JSON 2, KaTeX 1)(15분 3초) | `REA_HWP_CORPUS=<없는 폴더> uv run pytest -q -rs -p no:cacheprovider` |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0 | `npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests` 통과, `ruff format --check src tests` 315개 파일 그대로 | `uv run ruff check src tests`, `uv run ruff format --check src tests` |
| (다) mypy | 147개 파일 문제 없음 | `uv run mypy src` |

- 시험 수: together5의 2,546건에 review6 54건, parsegold6 41건, docxview6 5건, hwphead6 6건, 이 노드 2건을 더하면 2,654건이다. 노드 수는 각 노드 기록의 마지막 전체 pytest(review6 2,600, parsegold6 2,587, docxview6 2,551, hwphead6 2,552)에서 together5의 2,546을 뺀 값이다.
- (나)의 LibreOffice 건너뜀 8건은 together5의 6건에 docxview6이 더한 실제 LibreOffice 시험 2건(Humnst777 Lt BT 줄 간격, Consolas 글자 폭)이다. KaTeX 1건은 `DOCENGINE_KATEX`를 주지 않아 기본 경로에 배포본이 없어서 건너뛴 것이다.
- 두 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together5에도 같은 경고가 있었다.
- 출력은 `data/bench/together6/pytest-a-82cde29.out`, `pytest-b-82cde29.out`, `viewer-acceptance-82cde29.out`, `lint-82cde29.out`에 있다.

## 재측정(c2)

이번 묶음에서 점수가 바뀔 것으로 예상한 곳은 docxview6이 바꾼 오피스 조판뿐이다. 그 값은 together5가 아니라 docxview6의 최종 측정과 같아야 하고, 나머지 값은 together5·노드 보고와 같아야 한다. 아래 표에서 굵게 쓴 값이 together5보다 낮은 값이다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together6-eee4365`(05:14~05:36, 21분 22초, 시작 부하 0.45)

| 척도 | together5(f486088) | 이 노드 | 분자/분모 |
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

문서 548건의 채점 값(`documents`에서 처리 시간·결과 파일 이름을 뺌), 결과 파일 548개(`results/*.json`에서 그리기 시간과 엔진 표시를 뺌), 임계값 판정 전체(`thresholds`), 잉크 값(`ink`)이 together5와 모두 같다(`data/bench/together6/h1-compare.out`, 비교 스크립트 `compare_bench.py`는 저장소에 넣지 않음). 이번 묶음은 hwp 엔진과 뷰어를 바꾸지 않았으므로 예상과 맞는다. big_file은 이 실행 안에서 그리기 79.6초였다.

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together6-eee4365`(05:36~05:54, 17분 26초, 시작 부하 1.68)

이번에는 `govuk__UKGT_1.27.docx`(1,867쪽)가 시간 상한에 걸리지 않고 그려졌다(206.8초). 그래서 단독 채점 없이 이 실행의 보고서를 그대로 썼다. docxview6 열은 docxview6이 UKGT만 단독 채점해 바꾼 최종 보고서(docxview6 worktree의 `data/bench/office-fffece7/report-solo.json`)다.

| 척도 | 몫 | together5 | docxview6(fffece7) | 이 노드 | 기준 |
|---|---|---|---|---|---|
| 문서 통과 | 전체 | 83/112 | 85/112 | 85/112 | - |
| TH-05 | docx 무결 / 쪽 수 일치 | 22/37 / 27/37 | 24/37 / 29/37 | 24/37 / 29/37 | ≥ 95% |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | 같음 | ≥ 90%(B등급) |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 | 같음 | ≥ 95% / ≥ 90% |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 | 1/6 | ≥ 95% |
| TH-07 | xlsx 격자 보기 표시 문자열 | 통과 294, 실패 0, 검사불가 0 | - | 통과 294, 실패 0, 검사불가 0 | ≥ 99.9% |
| TH-12 | docx 글자 원점 일치 | 1,435,802/5,883,706 | 1,523,542 | 1,523,542 | ≥ 70% |
| TH-12 | pptx 글자 원점 일치 | 134/1,391 | 129/1,391 | **131/1,391** | ≥ 70% |
| TH-12 | docx 쪽 나눔 일치 | 1,205/3,717 | 1,314/3,699 | 1,314/3,699 | ≥ 90% |
| TH-12 | pptx 쪽 나눔 일치 | 47/61 | 47/61 | 47/61 | ≥ 90% |
| TH-10 | 글자 재현 | 5,386,309/5,486,854 | 5,399,285 | 5,399,281 | - |
| TH-11 | 글줄 재현 | 1,437,273/6,159,627 | 1,525,008 | 1,525,010 | - |
| TH-13 | 잉크 F1 | 96.8678 | 96.9533 | 96.9533 | - |
| TH-14 | 쪽 SVG와 쪽 HTML 잉크 F1 차 | 0.0028 | 0.0138 | **0.0138** | ≤ 1.0 |
| TH-15 | 복사 글이 맞은 쪽 | 47/47 | 49/49 | 49/49 | - |
| TH-42 | | 5,359,945/5,405,540 | 5,359,665/5,405,542 | **5,359,665/5,405,542** | - |
| TH-44 | | 607/929 | 618/929 | 618/929 | - |

격자 보기 몫은 `uv run python docs/specs/night-d04/check_xlsx.py`로 측정했다(`data/bench/together6/check_xlsx-eee4365.out`).

문서 단위 대조: docxview6 최종 보고서와 채점 값이 다른 문서는 흔들리는 두 문서뿐이다(`data/bench/together6/office-vs-fffece7-solo.out`). 결과 파일까지 비교하면(UKGT는 docxview6 전체 실행에서 시간 상한에 걸렸으므로 이 비교에서 뺀다) 다른 것은 두 문서의 쪽 모델뿐이다(`office-vs-fffece7.out`). together5보다 낮은 굵은 값은 모두 아래 원인으로 설명된다.

| 값 | 원인 | 판단 |
|---|---|---|
| TH-12 pptx 글자 원점 134 → 131 | `numfmt.pptx` 한 문서다(원점 22 → 19/90). docxview6 측정에서는 17, 이 노드에서는 19다 | **흔들리는 문서로 따로 표시한다.** 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 4·7쪽의 글이 달라진다(together5.md). 이 노드의 글자 재현은 0.750(together5와 같음), 글 순서는 48/76(together5 53, docxview6 51)이다. TH-10이 docxview6보다 4글자 적은 것도 이 문서와 아래 customIndexedColors에서 왔다 |
| `customIndexedColors.xlsx` 글자 재현 0.487 → 0.462 | 변환마다 한 글자씩 달라진다(viewer5.md, together5.md) | **흔들리는 문서로 따로 표시한다** |
| `56644.xlsx` 글자 재현 0.9723 → 0.9712 | 머리글의 오늘 날짜가 측정 날짜마다 바뀐다(docxview6.md 5.1절). docxview6 최종 값과 같다 | **날짜에 따라 달라지는 문서로 따로 표시한다** |
| TH-14 0.0028 → 0.0138 | docxview6에서 `govuk__financial_close_data_form.docx`가 무결이 되어 잉크 선별 10건에 들어왔다(TH-15 분모 47 → 49). docxview6.md 5.1절과 같은 값이다 | docxview6이 보고한 변화다. 기준(1.0 이하) 안이다 |
| TH-42 280글자 감소 | docxview6에서 `oasis__taxii-v2.1-os.docx` 254자, Annex 18자, stix 20자가 줄고 financial_close 12자가 늘었다. 글꼴 바꾸기로 쪽 배치가 바뀐 뒤 목차 쪽 번호와 쪽 경계에서 쪽 글과 문서 글을 잇는 범위 맞추기가 일부 구간을 놓친다(docxview6.md 5.1절) | docxview6이 보고한 변화다. 고치지 않았고 「남은 것」에 적었다 |

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together6/odl_run.py run --out data/bench/odl-together6-eee4365`(변환 53.1초). `odl_run.py`는 pdf5 노드가 만든 측정 스크립트의 사본이고 저장소에 없다. pdf5 worktree가 이 기계에서 정리되어 평가기 가상환경이 없었으므로, opendataloader-bench 평가기가 쓰는 파이썬 패키지 다섯 개를 그 저장소 `uv.lock`의 판(apted 1.0.3, beautifulsoup4 4.14.3, lxml 6.1.0, rapidfuzz 3.14.3, soupsieve 2.8.3)으로 `data/bench/odl-venv`에 다시 만들었다.

| 척도 | together5 | 이 노드 |
|---|---|---|
| 종합 | 0.9044(0.904385) | 0.904385 |
| 표 TEDS / TEDS-S | 0.8212 / 0.8306 | 0.821198 / 0.830575 |
| NID | 0.9465 | 0.946488 |
| 제목 MHS | 0.8105 | 0.810500 |
| 제목 F1 | 0.6927(찾음 217 / 맞음 142 / 정답 193) | 0.692683(217 / 142 / 193) |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together5와 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간 말고 모두 같다. 그래서 문서별로 내린 것이 없다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together6/md_fidelity.py data/bench/together6/md-bad-eee4365.json data/bench/together6/chunk-paths-eee4365.jsonl`(8분 16초)

guard5가 다시 만든 `md_fidelity.py`의 사본(저장소 경로 한 줄을 이 worktree로 바꾸고, together5가 따로 센 기본 설정 청크의 절 경로 수를 같은 반복 안에서 세게 함)을 썼다.

| 척도 | together5 | 이 노드 |
|---|---|---|
| 비교한 글자 | 3,877,643 | 3,877,643 |
| 누락 | 40 | 40 |
| 초과(중복) | 448 | 448 |
| 불일치 문서 | 23 | 23 |
| 청크(기본 설정) / 1,200자 초과 / 스키마 오류 / 상자 없는 청크 | 10,248 / 0 / 0 / 0 | 10,248 / 0 / 0 / 0 |
| 절 경로가 채워진 청크(기본 설정) | 8,098(79.0%) | 8,098(79.0%) |

문서별 누락·초과 기록 파일이 together5(`md-bad-f486088.json`)와 바이트까지 같고, 문서별 청크·절 경로 수 547줄도 together5(`chunk-paths-f486088.jsonl`)와 같다. 이 측정은 docengine 자체 청크(`api.chunk`)를 대상으로 하므로 hwphead6의 호환 계층 제목 규칙은 닿지 않는다. 호환 계층 쪽 값은 아래 「노드 값 재확인」에서 측정했다.

### 성능 TH-51·53

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine perf --corpus h1 --samples 30 --repeats 5 --seed 0 --only TH-51,TH-53 --out data/bench/perf-together6-eee4365`(같은 명령으로 `-r2`, `-r3`도 측정, 06:04~06:08, 시작 부하 0.9~1.7)

| 척도 | 기준 | together5 1·2·3회 | 이 노드 1·2·3회 |
|---|---|---|---|
| TH-51 첫 쪽 표시 p95 | ≤ 1.0초 | 0.118 · 0.123 · 0.122초 | 0.117 · 0.116 · 0.115초 |
| TH-53 쪽 이동 p95 | ≤ 0.3초 | 0.135 · 0.156 · 0.140초 | 0.145 · 0.136 · 0.141초 |
| TH-53 쪽 보기 생성 p95 | ≤ 0.3초 | 0.0548 · 0.0490 · 0.0526초 | 0.0539 · 0.0487 · 0.0479초 |

세 값 모두 기준 안이고 together5와 범위가 겹친다. 이번 묶음은 뷰어와 쪽 보기 생성 코드를 바꾸지 않았다.

### big_file 그리기 시간

명령: H1 목록에서 big_file 한 줄만 둔 목록 `big.csv`를 측정 사본의 `corpus/manifest`에 두고(저장소에는 넣지 않음) `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus big --engine docengine --jobs 1 --out data/bench/big-together6-eee4365-1`(같은 명령으로 `-2`).

| 실행 | 시작 부하 | 그리기 시간(`render_seconds`) |
|---|---|---|
| together5 단독 1·2회 | 1.66 · 1.65 | 85.2 · 79.6초 |
| together5 H1 실행 안 | - | 81.8초 |
| 이 노드 단독 1·2회 | 1.12 · 1.02 | 78.9 · 79.3초 |
| 이 노드 H1 실행 안 | - | 79.6초 |

채점 값은 H1 실행과 같다. 처리 시간 상한(240초)까지 여유는 160초 안팎이다.

### 파싱 품질 parse-gold(PQ-01~05)

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together6-eee4365`(06:17~06:28, 621.6초, 시작 부하 1.08). 오피스 형식은 다른 점수판과 같은 Docker LibreOffice 명령으로 조판했다.

| 형식 | 문서(엔진 실패) | PQ-01 제목 F1(글) | PQ-02 제목 F1(글·단계) | PQ-03 표 칸 일치 | PQ-03s | PQ-04 글자 재현 | PQ-05 읽는 차례 |
|---|---:|---|---|---|---|---|---|
| docx | 73(0) | 0.9948 | 0.9948 | 1.0000 | 1.0000 | 0.999994 | 1.0000 |
| pptx | 73(1) | 0.9515 | 0.9515 | 1.0000 | 1.0000 | 0.9419 | 0.9962 |
| xlsx | 24(0) | 값 없음(정답 제목 0) | 값 없음 | 0.9709 | 0.9793 | 1.0000 | 1.0000 |
| hwpx | 143(0) | 0.6735 | 0.6633 | 0.9977 | 0.9977 | 0.999886 | 1.0000 |
| 이미지 | 30(0) | 0.0 | 0.0 | 0.1764 | 0.2312 | 0.9039 | 0.9548 |

- 형식별 값 30개가 parsegold6의 최종 값(parsegold6.md 4.2절, parsegold6 worktree의 `data/bench/parsegold6/pq-c5fe1b5/report.json`)과 모두 같고, 문서 343건의 채점 값(`documents`)과 `documents.csv`도 처리 시간 말고 같다. 검사불가는 형식마다 0건이다. pptx 엔진 실패 1건은 parsegold6이 보고한 매크로 포함 pptx(`keyframes.pptx`)의 형식 판별 거부다.
- 보고서의 `context.source.commit`은 82cde29로 적혀 있다. 이 값은 bench가 작업 폴더의 git HEAD를 읽어 적은 것이고, 실제로 불린 코드는 eee4365 사본이다(`context.manifest`가 사본의 목록을 가리킨다). eee4365와 82cde29의 `src` 차이는 검토 화면 문구뿐이다.
- 참고 목표(TH-23 제목 F1 docx·hwpx ≥ 0.90 등)는 parse-gold가 대리 측정이라 판정하지 않는다(parsegold6.md 4.2절).

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋(eee4365) | 근거 |
|---|---|---|---|
| docxview6 | docx 무결 24/37, 쪽 수 일치 29/37, 오피스 문서 통과 85/112 | 같음 | `data/bench/office-together6-eee4365/report.json`의 `thresholds.TH-05.parts` |
| parsegold6 | PQ 형식별 값(parsegold6.md 4.2절) | 형식별 값 30개, 문서 343건 모두 같음 | `data/bench/pq-together6-eee4365/report.json`의 `formats`·`documents` |
| hwphead6 | 13건 제목 합 889, 6건 제목 수 오차 합 42, d07 61 | 13건 모두 제목 목록(단계·글)이 hwphead6 최종(`c13-69eca40.jsonl`)과 같음. 합 889, d07 61, d10 138, d11 311. 제목 수가 같으므로 docparse 값과의 오차 합도 42다. 청크·절 경로 청크·요소 수·글자 보존도 13건 모두 같다 | `data/bench/together6/c13-eee4365.jsonl`. hwphead6의 측정 스크립트 `measure6.py` 사본을 측정 사본으로 돌림 |
| review6 | 검토 화면이 7형식(hwp·hwpx·docx·pptx·xlsx·pdf·이미지)과 깨진 파일에서 열리고, 외부 요청·콘솔 오류 0 | 아래 표와 같이 모두 열림. 요청 121건이 모두 `http://127.0.0.1:8736/`·`blob:`·`data:` 가운데 하나이고, 콘솔 오류와 pageerror 0건 | `data/bench/together6/review-eee4365/summary.json`(`files`·`requests`·`outside_requests`·`console_errors`) |

검토 화면은 review6의 캡처 스크립트 사본(`capture.py`, 캡처 대상에 kps-ai 한 줄을 더함)으로 `docengine review <폴더> --port 8736`을 띄우고 headless chromium(1680×1000)으로 파일을 차례로 골라 찍었다. 표본은 review6과 같은 파일을 복사했고 kps-ai를 더했다. 오피스 쪽 보기는 `DOCENGINE_SOFFICE_COMMAND`에 점수판 기본 Docker 명령을, 이미지 OCR은 `DOCENGINE_OCR_MODEL_DIR`에 OCR 모델 폴더를 주었다.

| 파일 | 형식 | 쪽 | 변환 시간(초) | 결과 | 캡처 |
|---|---|---:|---:|---|---|
| `hwp/kr_156369128_189359172.hwp` | hwp5 | 3 | 0.824 | 쪽 보기 | 탭 넷(`hwp-markdown.png` 등) |
| `hwp/kps-ai.hwp` | hwp5 | 77 | 5.369 | 쪽 보기, OKF 탭 | `kps-ai-okf.png` |
| `hwp/multicolumns.hwpx` | hwpx | 0 | 0.246 | 흐름 보기 | `hwpx-okf.png` |
| `office/govuk__TN184.docx` | docx | 2 | 1.247 | 쪽 보기(LibreOffice, 파생 글꼴 경로) | `docx-chunks.png` |
| `office/tdf134862.pptx` | pptx | 1 | 1.109 | 쪽 보기(LibreOffice) | `pptx-okf.png` |
| `office/FormatKM.xlsx` | xlsx | 0 | 0.253 | 시트 흐름 보기 | `xlsx-markdown.png` |
| `other/tac-case-002.pdf` | pdf | 1 | 0.247 | 쪽 보기 | `pdf-okf.png` |
| `other/hankom2.png` | image | 1 | 0.44 | 쪽 보기(OCR) | `png-markdown.png` |
| `other/broken.docx` | - | - | 0.0 | `CORRUPT` | `error-markdown.png` |

## 공개 저장소 점검

`git diff 4c3e531`의 추가 줄 전체(이 문서와 README 포함, 6,758줄)와 `git log 4c3e531..HEAD`의 커밋 메시지(400줄)를 측정용 스크립트(`public_check.py`, 저장소에 넣지 않음)로 검사했다. 회사 자료는 회사 대조 자료 폴더 세 곳의 파일 여덟 개이고, 공백을 하나로 줄인 글에서 32자 창마다 같은 문자열을 찾았다. 이 문서를 넣은 커밋 뒤 같은 검사를 HEAD 기준으로 다시 돌렸다. 새로 걸린 줄은 아래 표 자신의 행(같은 설치 명령 조각과 「`backend/`」·「`/home/`」 검사 문구) 셋뿐이었다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 겹친 줄 4줄, 회사 문장은 0곳이다. 겹친 조각은 설치 명령 `uv sync --all-extras --python 3.12`(docxview6.md, 이 문서), 이 저장소의 계약 시험 파일 이름 `test_req_cmp_002_contract_signatures.py`(hwphead6.md), 이 저장소의 함수 경로 `docparse.extractors.select.source_kind_of`(review6.md)다 |
| agent-w 내부 경로(`backend/`로 시작) | 0줄. 걸린 1줄은 docxview6.md의 점검 결과 문구(「`backend/`로 시작」)이고 경로가 아니다 |
| 사내 저장소 커밋 값 | 0줄. 회사 자료에 나오는 16진 값과 같은 값이 추가 줄과 커밋 메시지에 없다 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로(`/home/`) | 0줄. 걸린 1줄은 docxview6.md의 점검 결과 문구(「`/home/`」)이고 경로가 아니다 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| parse-gold 정답 입력 자료 | 저장소에 넣지 않았다. 더한 파일 가운데 `.py`·`.md`가 아닌 것은 `corpus/manifest/parse-gold.csv`(목록), 파생 글꼴 여덟 개와 `OFL.txt`·`FONTLOG.txt`, `substitution.json`, 검토 화면 자산 셋뿐이다. 목록 343행은 모두 `source`(받은 주소)와 `license_or_terms`가 채워져 있다. 글꼴 파일은 승인된 예외다(docxview6.md 4.3절) |

## 남은 것

- docxview6 검토가 남긴 (다): `oasis__taxii-v2.1-os.docx`에서 목차 줄 하나가 53쪽 글에 잘못 이어져, 목차 청크의 쪽 범위가 4~53쪽이 된다. 쪽 글과 문서 글을 잇는 범위 맞추기 규칙의 약점이며 TH-42가 together5보다 280글자 적은 원인과 같은 곳이다. 이번 노드에서는 고치지 않았다.
- 흔들리는 문서 셋(`numfmt.pptx`, `customIndexedColors.xlsx`, `56644.xlsx`의 머리글 날짜)은 같은 시간대에 docxview6 코드와 번갈아 다시 채점하지 않았다. 값의 차이가 지난 기록의 흔들림 범위와 같은 문서에서만 났으므로 코드 차이로 보지 않았다.
- review6 Gemini 2라운드 목록 밖에도 같은 꼴의 조사 문구가 남아 있다. `cli.py`의 평가 묶음 목록 문구 두 곳(「{manifest}이 없다」, 4c3e531부터 있던 문구)과 검토 서버의 Host 거절 문구(「Host {host!r}를」)다. 이번에는 목록에 적힌 곳만 고쳤다.
- 측정 스크립트(`compare_bench.py`, `okf_tab.py`, `odl_run.py`, `md_fidelity.py`, `measure6.py`, `capture.py`, `public_check.py`)는 저장소에 넣지 않았다. 지난 노드들의 스크립트는 이 기계의 지난 세션 보관 폴더와 노드 worktree에서 찾아 경로만 바꿔 썼다.
- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. hwphead6이 `src/docparse`를 바꿨으므로, 회사 쪽 확인 항목은 hwphead6.md 「확인하지 못한 것」과 `docs/compat/mapping.md`에 적힌 대로 남아 있다.
