# mission-5 together14 노드: 열네 번째 묶음을 합친 커밋의 시험·재측정

`mission/together14`는 feat/001의 f606b80(together13 기록 커밋)에서 갈라진 브랜치다. 여기에 열네 번째 묶음의 노드 다섯 브랜치를 `git merge --no-ff`로 합쳤다. 다섯 브랜치는 모두 f606b80에서 갈라졌다. 이번 묶음도 docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈이 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)은 고치지 않고, docengine 자체의 쪽 보기와 형식별 파싱 출력, 엔진 프로세스, 시범 운영 안내를 다뤘다.

- engproc14(`docs/mission/engproc14.md`): 엔진 자식 프로세스에 엔진·문서 바이트·실행 설정을 시작 뒤 따로 보내, 64KiB가 넘는 입력에서 자식이 시작하지 못하거나 입력을 받다 죽을 때 부모가 멈추던 문제를 고쳤다(f55fc3a). 그 뒤 지휘자가 자식이 결과를 쓰다 죽을 때 `ENGINE_CRASH` 대신 `OSError`가 올라가던 문제를 고친 커밋(42416d0, 새 시험 `tests/unit/engines/test_worker_channel.py`)을 더했다. 42416d0은 노드에서 전체 pytest를 돌리지 않았고, 이 노드의 전체 pytest가 그 첫 실행이다.
- pilotdoc14(`docs/mission/pilotdoc14.md`): 문서만 바꾼다. docparse 0.4.0 자리에 docengine을 넣고 되돌리는 시범 운영 안내 `docs/pilot.md`를 더했다.
- pdftable14(`docs/mission/pdftable14.md`): PDF 엔진의 표 찾기 규칙(`src/docengine/engines/pdf/tables.py`) 다섯 가지를 고쳤다.
- hwpxhead14(`docs/mission/hwpxhead14.md`): hwp5·hwpx가 같이 쓰는 제목 판정 `look_headings` 규칙 넷을 고쳤다(부 제목 규칙 6ac45a5와 그것에 기대던 2a28fbd·f5e5181은 노드 안에서 되돌림).
- pptxview14(`docs/mission/pptxview14.md`): LibreOffice에 넘기는 pptx 사본에서 첫 줄 기준선을 PowerPoint 위치로 옮기고, Calibri Light를 너비가 가장 가까운 Carlito로 바꿔 그린다(엔진 변경). 채점기의 무결 판정에서 정답의 shading 채우기를 그림 누락에서 빼고, 정답의 기호 글꼴 사설 영역 글자를 출력과 같은 규칙으로 읽는다(판정 변경, `JUDGMENT_CHANGES`).

병합 충돌은 없었다. README 「지금 수준」과 그 아래 문단은 네 노드가 고쳤지만 서로 다른 줄이라 git이 자동으로 합쳤다. 합친 커밋 뒤에는 이 기록, README 「지금 수준」, 병합 뒤 사실과 달라진 문장 두 곳(`docs/pilot.md` 2.5절, `docs/mission/engproc14.md` 「재현」의 파이프 이름)을 고친 문서 커밋만 더했다.

측정은 합친 커밋 a8b4eb0을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 출발 값은 together13이 899083e에서 낸 출력을 썼다. f606b80은 899083e 뒤에 문서만 더한 커밋이라 두 커밋의 `src`·`tools`·`corpus`·`tests`·`docs/spec`이 같다(`git diff --stat 899083e f606b80 -- src tools corpus tests docs/spec` 빈 출력). 노드별 값은 각 노드 worktree에 남은 끝 코드 측정 출력과 맞댔다. 측정 자료는 저장소에 넣지 않는 `data/bench/together14/`와 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 갈라진 커밋 | 병합 커밋 | 충돌 |
|---|---|---|---|---|
| 1 | `mission/engproc14`(42416d0) | f606b80 | 1a27cc0 | 없음 |
| 2 | `mission/pilotdoc14`(39aafe8) | f606b80 | 652f5db | 없음(README 자동 병합) |
| 3 | `mission/pdftable14`(7c7696d) | f606b80 | a52d324 | 없음 |
| 4 | `mission/hwpxhead14`(958f079) | f606b80 | b071f4a | 없음(README 자동 병합) |
| 5 | `mission/pptxview14`(8996939) | f606b80 | a8b4eb0 | 없음(README 자동 병합) |

다섯 끝 커밋이 모두 HEAD의 조상이다. 노드마다 f606b80 대비 더한 줄이 합친 커밋의 같은 파일에 모두 남았는지 줄 단위로 셌다. engproc14 370줄, pilotdoc14 514줄, pdftable14 538줄, hwpxhead14 407줄, pptxview14 1,143줄 가운데 빠진 줄은 0이다. 두 노드 이상이 바꾼 파일은 README 하나이고, 나머지 파일은 한 노드만 바꿨으며 그 파일마다 합친 커밋과 그 노드 끝 커밋의 차이가 0이다. README에서 engproc14는 메모리 상한 절 뒤에 spawn 보호 문단을, pilotdoc14는 오프라인 묶음 문단 끝에 `docs/pilot.md`로 가는 문장을, pptxview14는 오피스 쪽 보기 문단과 판정 문단을, hwpxhead14는 hwp 제목 문단을 고쳤다. 네 곳 모두 서로 다른 줄이다.

### 병합 뒤 고친 문장

- `docs/pilot.md` 2.5절은 보호 없는 스크립트에서 큰 문서(269,824바이트 hwp)가 예외 없이 멈춰 끝나지 않았다고 적었다. pilotdoc14가 f606b80에서 잰 사실이고, engproc14를 합친 뒤에는 사실과 다르다. 합친 커밋 사본에서 같은 크기의 공개 hwp(`public/kr_156369128_189359172.hwp`)로 `docparse.build_document`를 바로 부르는 스크립트를 돌렸더니, 파일로 저장한 보호 없는 스크립트는 0.50초, 표준 입력으로 넘긴 스크립트(`python -`)는 0.27초에 「엔진 프로세스가 시작하지 못하고 종료 코드 1로 끝났다」로 시작하는 `DocumentParseError`(`ENGINE_CRASH`)로 끝났다(`data/bench/together14/noguard/file.log`·`stdin.log`). 이 동작으로 그 문단을 고쳤다. engproc14 기록 「안내」가 pilotdoc14를 합칠 때 together14가 이 동작에 맞춰 옮기라고 적은 곳이다. 이 동작과 문단은 a8b4eb0의 것이다. daemon14를 합친 0c84bb1에서는 같은 두 스크립트가 끝까지 돌고, 2.5절도 daemon14가 고친 서술이다(아래 「daemon14 병합 확인」).
- `docs/mission/engproc14.md` 「재현」은 CPython 3.12의 `_launch`가 준비 자료를 「자식의 표준 입력 파이프」에 쓴다고 적었다. 실제로는 부모가 쓰기 끝 `parent_w`에 쓰고, 자식은 명령줄의 `pipe_handle`로 받은 읽기 끝 `child_r`에서 읽는다(`multiprocessing/popen_spawn_posix.py` 50~72줄). 노드 검토(Gemini, 통과)가 「파이프 명칭 오기 1곳」으로 지적한 곳이고, 그 문장만 고쳤다.

## 맞물림 확인

### 1. pptxview14 판정 변경이 다른 형식 점수판에 닿는 범위

판정 변경은 `src/docengine/bench/reference.py`의 정답 쪽 읽기(shading 항목을 `shading_images`로 따로 둠, 정답 글자를 `symbol_text`로 읽음)와 `metrics.py`의 그림 누락 판정만 바꾼다. 그래서 무결 판정과 글자 짝짓기를 쓰는 H1 548건과 오피스 112건만 영향을 받는다. ODL과 parse-gold는 이 채점기를 쓰지 않는다. 판정 변경 몫과 엔진 변경 몫을 나누려고, 합친 커밋 bench의 결과 파일(H1 548개, 오피스 112개)을 출발 f606b80 채점기와 합친 커밋 채점기로 다시 채점했다(xlsxview13의 재채점 스크립트 사본, `rescore-{h1,office}-{f606b80,a8b4eb0}.jsonl`).

| 묶음 | 출발 채점기 | 합친 커밋 채점기 | 판정이 바뀐 문서 |
|---|---|---|---|
| H1 548건(hwp5·hwpx) | 무결 536 | 536 | 0. 문서마다 판정·넘침 수·그림 누락 수가 같다 |
| 오피스 112건 | 무결 89 | 91 | tdf105739.pptx(그림 누락 1 → 0), tdf169088.pptx(겹침 1 → 0) |

- 엔진 변경 몫: 합친 커밋 결과를 출발 채점기로 매긴 판정은 together13 결과를 같은 채점기로 매긴 판정(`rescore-{h1,office}-899083e.jsonl`, together13)과 548건·112건 모두 같다. 곧 이번 묶음의 엔진 변경(pptx 사본, Calibri Light 대체, PDF 표 규칙, hwp 제목 규칙, 엔진 프로세스)으로 무결 판정이 바뀐 문서는 0건이다.
- 판정 변경 몫: 판정이 바뀐 문서는 pptx 둘이고 pptxview14 기록 5.2절의 두 문서와 같다. docx·doc·xlsx·ppt와 hwp의 판정은 바뀌지 않았다.
- 판정은 같고 채점 값만 바뀐 문서: H1에서 hwpjs `distribution`(글자 원점 3,897 → 3,898/4,037)과 rhwp `2017년기준 시장구조조사`(295,906 → 295,918/301,617)다. 두 정답 PDF의 사설 영역 글자를 짝짓게 된 판정 변경 몫이고 pptxview14 기록 6.1절과 같다. 오피스에서는 판정 변경으로 WordWithAttachments.docx의 그림 누락이 24 → 1(판정은 실패 그대로), n862510_4.pptx의 글 비트맵이 1 → 0, tdf106638.pptx·tdf49856.ppt의 글자 짝이 하나씩 늘었다(pptxview14 기록 5.3절).

### 2. pdftable14 표 규칙이 오피스 쪽 모델과 pptxview14 결과에 닿는 범위

오피스 형식의 쪽 모델은 LibreOffice가 조판한 PDF를 이 PDF 엔진으로 읽어 만든다. pdftable14는 pdfhead13이 저장한 조판 PDF로 이를 확인했으므로, 합친 뒤에는 pptxview14가 바꾼 pptx 조판 PDF에서도 같은지 봐야 한다. 조판 PDF 두 묶음을 출발(f606b80)과 합친 커밋의 PDF 엔진으로 각각 읽어 쪽마다 표현 문자열 해시와 요소 id를 지운 표현의 해시를 비교했다(pdftable14의 `office_pages.py` 사본, `pages-{pptx14pdf,mergedpdf}-{f606b80,a8b4eb0}.jsonl`).

| 조판 PDF | 문서 / 쪽 | 표현이 다른 문서(쪽) | 요소 id를 지워도 다른 쪽 |
|---|---|---|---|
| pptxview14 끝(bbbde64) 오피스 실행이 저장한 PDF(UKGT 제외) | 112 / 2,383 | docx 3건(82쪽) | 러시아어 견적서 docx `f98d2bfcca5d091c`의 4쪽(28·46·65·76쪽) |
| 이 노드의 합친 커밋 오피스 실행이 저장한 PDF | 113 / 4,250 | docx 4건(94쪽) | 같은 4쪽 |

pptx·ppt·xlsx 조판 PDF에서는 표현이 다른 쪽이 하나도 없다. 곧 pdftable14의 표 규칙은 pptxview14가 바꾼 pptx 쪽 모델을 바꾸지 않는다. 요소 id를 지워도 다른 4쪽은 pdftable14 기록 「오피스 쪽 모델」의 쪽과 같고, 새로 찾은 표의 칸 경계에서 글자 조각 하나가 둘로 나뉜 것이다. 이 문서의 오피스 채점 값과 결과 파일은 pptxview14 끝 측정과 같다(오피스 절).

### 3. hwpxhead14와 다른 노드

hwpxhead14가 바꾼 `look_headings`는 hwp5·hwpx 엔진만 부른다. H1 bench 결과 파일 548개는 together13과 모두 같다(H1 절). 호환 계층 끔 출력은 together13과 같고, 켬 출력과 hwpx 호환 출력은 hwpxhead14 끝(b046210) 측정과 문서마다 같다(호환 계층 절). 다른 노드는 hwp 엔진과 호환 계층을 바꾸지 않았다. pdftable14의 `tables.py`는 hwp5·hwpx 엔진이 부르지 않는다(pdftable14 기록 「hwp(H1) 경로」).

### 4. engproc14와 출력

engproc14는 엔진 자식에게 입력을 넘기는 방법만 바꾸고 출력을 바꾸지 않아야 한다. 아래 측정에서 H1·ODL·parse-gold·호환 계층·양식 출력은 그 형식을 바꾼 노드의 끝 측정과 같고, 오피스는 실행 시각을 글로 담는 문서 셋만 다르다(오피스 절). 엔진 프로세스로 도는 측정에서 오류는 together13에도 있던 두 건(parse-gold pptx의 매크로 포함 파일 거부, 암호 걸린 hwpx)뿐이고, 멈춘 측정은 없다.

### 5. 시험 수집 목록

커밋마다 같은 환경 변수로 시험 수집 목록(`pytest --collect-only`)을 뽑아 맞댔다(`data/bench/together14/collect/`). 출발 f606b80은 3,187건이다.

| 노드(끝 커밋) | f606b80 대비 더한 시험 / 빠진 시험 |
|---|---|
| engproc14(42416d0) | 6 / 0(수용 시험 5건, `test_worker_channel.py` 1건) |
| pilotdoc14(39aafe8) | 0 / 0 |
| pdftable14(7c7696d) | 9 / 0 |
| hwpxhead14(958f079) | 10 / 0 |
| pptxview14(8996939) | 27 / 0 |

합친 커밋이 f606b80 대비 더한 시험 52건은 다섯 노드가 더한 시험의 합집합과 같고, 빠진 시험은 0건이다. 그래서 합친 커밋의 시험은 3,187 + 52 = 3,239건이다. 기존 시험의 단언·기대값은 pdftable14(지휘자 승인 letter-397, 표 격자 상한 시험 두 개)와 pptxview14(letter-339, 글꼴 시험 목록에서 Calibri Light를 뺌)만 바꿨다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive a8b4eb0 src corpus docs/spec tools tests`를 `data/bench/src-a8b4eb0`에 풀고, 그 안에 worktree의 `data`와 `viewer`를 기호 링크로 이었다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층·양식 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록의 `DOCENGINE` 줄로 확인했다 |
| rea-hwp | 0.2.22(together13과 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다. parse-gold 정답 입력은 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| chromium | `DOCENGINE_CHROMIUM`을 주지 않았다(단계마다 시작 기록에 그 변수가 0개) |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다 |
| 차례 | 시험과 측정을 대기열 스크립트(`data/bench/queue.sh`, together13 대기열 사본)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하, 작업 폴더 HEAD와 변경 파일 수, `DOCENGINE_CHROMIUM` 변수 수를 `data/bench/<이름>.start`·`.end`에 남겼다. 엔진 측정 시작 때 1분 부하는 1.0~4.0이었다 |
| 오피스 조판 PDF | 맞물림 2절의 비교를 위해 docxview13의 측정 전용 `sitecustomize.py`(조판 PDF를 저장만 하고 값은 바꾸지 않음)를 `PYTHONPATH` 뒤에 두어 `data/bench/lo-pdf-office-together14-a8b4eb0`에 저장했다 |

## 시험(c1)

시험 환경 변수는 together13과 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,239 통과, 실패 0, 건너뜀 0(33분 29초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,556 통과, 실패 0, 건너뜀 683(말뭉치 668, LibreOffice 11, 계약 JSON 2, KaTeX 1, LibreOffice 이미지 1)(16분 33초) | `REA_HWP_CORPUS=<없는 폴더> TMPDIR=<위와 같음> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 373개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 154개 파일 문제 없음 | `uv run mypy src` |

- (가)·(다)는 합친 커밋 a8b4eb0 작업 폴더에서 돌렸다(시작 때 `git status`에 변경 없음). (나)는 같은 커밋에 병합 뒤 고친 문서 두 파일(`docs/pilot.md`, `docs/mission/engproc14.md`)의 커밋하지 않은 변경이 있는 작업 폴더에서 돌렸고, 도는 동안 이 기록 파일을 새로 썼다. 코드와 시험 파일은 a8b4eb0과 같다.
- 출력은 `data/bench/pytest-a-312.out`, `pytest-b.out`, `viewer-acceptance.out`, `lint.out`이다.
- (가)는 engproc14의 42416d0(결과를 쓰다 죽는 자식의 `OSError`를 `ENGINE_CRASH`로 바꿈)을 넣은 코드의 첫 전체 pytest다. 시험이 멈추지 않았고, 엔진 프로세스 시험(`test_req_eng_006_process_crash.py`, `test_worker_channel.py`)을 포함해 모두 통과했다.
- (나)의 건너뜀은 together13의 680건보다 3건 많다. LibreOffice 사유 2건은 pptxview14가 더한 실제 LibreOffice 시험 둘(`test_req_eng_041_render_backend.py`의 첫 줄 기준선, `test_req_font_001_layout_replacements.py`의 Carlito 조판)이 기존 `needs_real_libreoffice` 표시를 쓰기 때문이고, 말뭉치 사유 1건은 hwpxhead14가 더한 H1 aift 실제 문서 시험이 말뭉치를 쓰기 때문이다. 새 건너뛰기 표시는 없다. 나머지 사유별 수는 together13과 같다.
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together13에도 같은 경고가 있었다.

## 재측정(c2)

기준은 셋이다. H1 bench 결과 파일과 호환 계층 끔 출력은 together13과 같아야 한다(hwpxhead14는 엔진 제목만 바꾸고, 엔진 제목은 bench 결과 파일과 끔 출력에 담기지 않는다). 그 형식을 바꾼 노드가 있는 값(ODL, 오피스, parse-gold, 호환 계층 켬, hwpx 호환 출력)은 그 노드 끝 측정과 같아야 한다. 오피스는 판정 변경 몫과 엔진 변경 몫을 나눈다. 다르면 문서 단위로 원인을 찾는다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together14-a8b4eb0`(09:04~09:25, 21분 24초, 시작 부하 1.90). OCR 모델 변수와 `DOCENGINE_CHROMIUM`은 주지 않았다.

| 척도 | together13(899083e) | 이 노드 |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-11 글자 원점 일치 | 5,700,070/5,755,217 | **5,700,083**/5,755,217(+13, pptxview14 판정 변경) |
| TH-01·10·13·14·15·16·17·18·42·44·82 | together13 보고서의 값 | 같음(TH-18은 [1135, 5955] 통과) |

결과 파일 548개(그리기 시간과 엔진 표시를 뺌)와 잉크 값이 together13과 모두 같다(`data/bench/together14/h1-compare-t13.out`: `result_diff 0`). together13과 채점 값이 다른 문서는 맞물림 1절의 두 문서뿐이다. 이 비교는 세부 기록에 새로 생긴 키 `shading_images`(pptxview14, H1 정답에는 해당 항목이 없어 모두 0)를 빼고 했다(`compare_bench14.py`). pptxview14 끝 측정(`h1-final-bbbde64`)과는 채점 값과 결과 파일이 모두 같다(`h1-compare-pptx14.out`: `score_diff 0`, `result_diff 0`). hwpxhead14 기록 4.2절대로 H1 결과 파일에는 제목이 담기지 않으므로 hwpxhead14의 H1 제목 변화 3건은 이 값에 드러나지 않는다. big_file(16,384쪽)은 이 실행 안에서 그리기 79.7초였다(together13 79.9초, 결과 파일의 `render_seconds`).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> DOCX13_SAVE_PDF=<조판 PDF 폴더> PYTHONPATH=<사본>/src:<sitecustomize 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together14-a8b4eb0`(09:25~09:43, 17분 16초, 시작 부하 1.68). `govuk__UKGT_1.27.docx`(1,867쪽)는 시간 상한에 걸리지 않고 그려졌고(203.4초) 채점까지 끝났으므로 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

노드 값은 pptxview14 끝 측정(bbbde64, UKGT 기록을 단독 실행 기록으로 바꾼 `report-ukgt.json`)이다. pdftable14는 오피스 bench를 다시 돌리지 않았다. 엔진 변경 몫은 together13에서 pptxview14 끝까지 바뀐 값 가운데 판정이 아닌 몫이고, 판정 변경 몫은 맞물림 1절의 재채점으로 나눈 몫이다. 날짜 글 문서 몫은 아래 「날짜 글 문서」의 세 문서가 실행 날짜·시각에 따라 바뀐 몫이다.

| 척도 | 몫 | together13 | pptxview14 끝 | 합친 커밋 | 엔진 변경 몫 | 판정 변경 몫 | 날짜 글 문서 몫 |
|---|---|---|---|---|---|---|---|
| 문서 통과 | 전체 | 89/112 | 91/112 | **91/112** | 0 | +2(pptx 둘) | 0 |
| TH-05 | docx 무결 / 쪽 수 일치 | 26/37 / 31/37 | 같음 | 26/37 / 31/37 | 0 | 0 | 0 |
| TH-05 | doc 무결 / 쪽 수 일치 | 11/12 / 12/12 | 같음 | 11/12 / 12/12 | 0 | 0 | 0 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 41/45 / 10/12 | **41/45** / 10/12 | 0 | +2 / 0 | 0 |
| TH-07 | xlsx 인쇄 보기 무결 | 3/6 | 3/6 | 3/6 | 0 | 0 | 0 |
| TH-12 | docx 글자 원점 / 쪽 나눔 | 1,541,197/5,883,706 / 1,331/3,698 | 1,554,828 / 1,333 | **1,554,828** / **1,333** | +13,631 / +2(Annex, Calibri Light → Carlito) | 0 | 0 |
| TH-12 | pptx 글자 원점 / 쪽 나눔 | 119/1,391 / 46/61 | 567 / 46 | **575** / **50** | +446 / 0 | +4 / 0 | +6 / +4(numfmt) |
| TH-12 | ppt 글자 원점 / 쪽 나눔 | 563/2,274 / 39/42 | 1,700 / 40 | **1,700** / **40** | +1,137 / 0 | 0 / +1(tdf49856) | 0 |
| TH-10 | 글자 재현 | 5,407,756/5,486,854 | 5,407,956/5,486,857 | 5,407,964/5,486,857 | together13 → pptxview14 끝 +200/+3(Annex 글자 재현, 판정 변경으로 짝지은 기호 글자, numfmt 흔들림을 함께 셈. pptxview14 기록 5.3절) | 왼쪽 칸에 함께 셈 | pptxview14 끝 대비 +8 |
| TH-11 | 글자 원점 일치 | 1,547,239/6,159,627 | 1,562,455 | 1,562,463 | +15,214(docx 13,631, pptx 446, ppt 1,137) | +4 | +6 |
| TH-13 / TH-14 / TH-15 | | 96.95313 / 0.012999 / 49/49 | 96.95369 / 0.012999 / 49/49 | 96.95369 / 0.012999 / 49/49 | +0.00056(pptx 첫 줄 기준선) / 0 / 0 | 0 | 0 |
| TH-16 / TH-17 | 깨짐 판정 | 5/112 / 0.130(3/23) | 5/112 / 0.095(2/21) | 5/112 / 0.095(2/21) | 0 | TH-17 아래 설명 | 0 |
| TH-42 / TH-44 | | 5,402,154/5,421,286 / 627/929 | 5,402,167/5,421,301 / 633/928 | 5,402,161/5,421,267 / 633/928 | together13 → pptxview14 끝 +13/+15 / +6/−1(Annex, 판정 변경, numfmt 흔들림을 함께 셈. pptxview14 기록 5.3절) | 왼쪽 칸에 함께 셈 | pptxview14 끝 대비 −6/−34(numfmt 글자 번호 대응표) / 0 |

- TH-12 pptx 글자 원점 +456자(119 → 575)를 문서로 나누면 첫 줄 기준선과 Calibri Light 대체(엔진) 11문서 +446(tdf158512 +139, tdf125551 +84, tdf149551 +56, bnc910045 +37, tdf104786 +30, tdf115394 +29, tdf149314 +22, tdf113198 +19, tdf100926 +14, layout-clrmap-override +11, bnc584721_1_2 +5), 판정 변경 2문서 +4(tdf169088 +3, tdf106638 +1), numfmt +6이다. ppt +1,137은 tdf168736-2 +1,043, ppt-indentation-bullets +85, tdf136911 +6, tdf49856 +6, tdf166030 −2, hanging-indent −1이다. 모두 pptxview14 기록 5.3절의 문서와 값이다.
- docx 글자 원점 +13,631자와 쪽 나눔 +2는 모두 govuk Annex_Examples 한 문서이고, Calibri Light 제목을 Carlito로 그린 pptxview14 엔진 변경 몫이다(pptxview14 기록 5.3절).
- TH-17이 0.130에서 0.095로 내려간 것은 깨짐 신호를 낸 tdf169088이 판정 변경으로 무결이 되어 참 양성에서 거짓 양성이 되고, 실패 문서가 23에서 21로 줄었기 때문이다(pptxview14 기록 5.3절).
- pdftable14의 러시아어 견적서 docx(`f98d2bfcca5d091c.docx`)는 채점 값과 결과 파일이 pptxview14 끝 측정과 같다. pdftable14가 바꾼 것은 쪽 모델의 글자 조각 나눔(맞물림 2절)이고, 채점에 쓰는 글자 위치·글은 같다.

문서 단위 대조: together13과 채점 값이 다른 문서는 26건이다(`office-compare-t13.out`). 23건은 pptxview14 기록 5.3절의 문서다. 엔진 몫(글자 원점·쪽 나눔)이 있는 문서가 18건(Annex docx 1, pptx 11, ppt 6)이고, 판정 몫만 있는 문서가 5건(tdf105739, tdf169088, WordWithAttachments, n862510_4, tdf106638)이며, ppt tdf49856은 두 몫이 함께 있다(18건에 셈). 나머지 세 건은 아래 날짜 글 문서다. pptxview14 끝 측정과 채점 값이 다른 문서는 이 날짜 글 문서 세 건뿐이다(`office-compare-pptx14.out`: `score_diff 3`).

#### 날짜 글 문서

| 문서 | 바뀐 값(pptxview14 끝 → 합친 커밋) | 원인 |
|---|---|---|
| `56644.xlsx` | 글자 재현율 0.98316 → 0.98533(판정 무결 그대로) | 쪽 머리글의 인쇄 날짜 필드. 정답은 「2026-11-10」이고 출력은 LibreOffice 변환 날짜다. 앞선 다섯 측정(together13, pptxview14 셋, engproc14)은 모두 UTC 12월 9일에 돌아 「12/09/2026」이었고, 이번 측정은 12월 10일이라 「12/10/2026」이 되며 정답과 겹치는 글자가 늘었다. 조판 PDF 두 개의 쪽 글을 맞대면 7쪽 가운데 머리글이 있는 네 쪽의 이 날짜 한 줄만 다르다 |
| `customIndexedColors.xlsx` | 글 순서 재현 15 → 14/39 | 쪽 글의 인쇄 시각 한 곳(「12/09/2026 - - 13:48:17」 → 「12/10/2026 - - 00:37:05」). together11부터 실행마다 흔들린다고 적힌 문서다 |
| `numfmt.pptx` | 글자 원점 5 → 13/90, 쪽 나눔 1 → 5/9, 글 순서 43 → 52/76, 글자 번호 대응표 6 → 0/34 | 아홉 쪽마다 날짜·시각 필드 하나뿐인 문서다(pptxview14 기록 2절). 조판 PDF의 쪽 글은 아홉 쪽 모두 날짜·시각 한 줄만 다르다 |

세 문서의 조판 PDF를 같은 PDF 엔진(합친 커밋)으로 읽은 쪽 모델은 두 실행 사이에 이 세 문서에서만 다르다(맞물림 2절의 해시 비교에서 같은 이름의 PDF 87개를 맞댐). 코드 변경 몫이 아니라 실행 날짜 몫이다.

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together14/odl_run.py run --out data/bench/odl-together14-a8b4eb0`(변환 52.4초). `odl_run.py`는 together13이 쓴 측정 스크립트의 사본이고 저장소에 없다.

| 척도(`odl.json` 필드) | together13(= f606b80) | pdftable14(5111426) | 이 노드 |
|---|---|---|---|
| 종합(`overall`) | 0.909546 | 0.914053 | **0.914053** |
| 표 TEDS / TEDS-S(`teds`·`teds_s`) | 0.821198 / 0.830575 | 0.861877 / 0.868746 | **0.861877 / 0.868746** |
| 읽는 차례 NID / NID-S(`nid`·`nid_s`) | 0.946549 / 0.946827 | 0.947568 / 0.947245 | 0.947568 / 0.947245 |
| 제목 MHS / MHS-S(`mhs`·`mhs_s`) | 0.829622 / 0.891128 | 0.829728 / 0.891128 | 0.829728 / 0.891128 |
| 제목 F1(`heading.f1`, 정답 / 찾음 / 맞음) | 0.753117(193 / 208 / 151) | 같음 | 0.753117(193 / 208 / 151) |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 pdftable14 끝 코드(5111426) 측정과 바이트까지 같다(`diff -rq` 빈 출력, `odl-diff-pdftable14.out`). together13과 다른 예측은 4개이고 pdftable14 기록이 든 4건(130, 150, 170, 064)이다. 이 노드에서 내려간 ODL 값은 없다.

### md 본문 보존(REQ-PAR-033)

명령: `MD_SRC=<측정 사본> REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together14/md_fidelity.py data/bench/together14/md-bad-a8b4eb0.json data/bench/together14/chunk-paths-a8b4eb0.jsonl`(09:44~09:52, 8분 15초).

비교한 글자 3,877,643, 누락 40, 초과(중복) 448, 불일치 문서 23, 1,200자 초과·스키마 오류·상자 없는 청크 0으로 together13과 같다. 문서별 누락·초과 기록 파일은 together13과 바이트까지 같다. 청크(기본 설정)는 10,349 → **10,350**, 절 경로가 채워진 청크는 8,279 → **8,281**(80.0%)이다. 문서별 청크·절 경로 수 파일에서 다른 문서는 둘이고 모두 hwpxhead14가 엔진 제목을 더한 H1 문서다. rhwp `issue6946__44529-logistics-policy-rule-amendment`는 「부      칙」 제목(5f62670)으로 청크와 경로 청크가 11 → 12개가 되었고, hwpjs `chart`는 「유형 1.」~「유형 4.」(25b4b73)로 경로 청크가 0 → 1개가 되었다(hwpxhead14 기록 4.3절의 H1 3건 가운데 둘. 나머지 aift는 청크 수와 경로 청크 수가 같다).

### 파싱 품질 parse-gold(PQ-01~05)

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않는다. `uv run python tools/parse_gold build --root data`(28초)는 읽지 못한 문서 없이 정답을 썼고, 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았다(`git status`에 그 파일 변경 없음). `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다. 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 경로별로 together13과 모두 같다(`gold-together14.sha256`).

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together14-a8b4eb0`(09:52~10:03, 10분 23초, 시작 부하 1.00).

| 묶음 | 척도 | together13 | 이 노드 |
|---|---|---|---|
| hwpx 143 | PQ-01 제목 F1 / PQ-02 제목 F1(단계) | 0.877828 / 0.828054 | **0.937901 / 0.873662** |
| hwpx 143 | 정답 / 예측 / 맞음 / 단계 맞음 | 245 / 197 / 194 / 183 | 245 / 222 / 219 / 204 |
| hwpx 143 | PQ-03·04·05 | 0.997674·0.999886·1.0 | 같음 |
| docx 73·pptx 73·xlsx 24·이미지 영어 30·이미지 한국어 26 | 네 척도 | together13.md 값 | 같음 |

문서 단위 대조(`pq-compare.out`, `pq-diff-t13.out`, `pq-diff-pdftable14.out`):

- 채점 값: hwpx 143건은 hwpxhead14 끝 측정(`pq-b046210`)과, docx·pptx·xlsx·이미지는 pdftable14 끝 측정(`pq-5111426`)과 pptxview14 끝 측정(`pq-final2-bbbde64`)과 형식별 값과 문서 채점 값이 모두 같다. together13과 채점 값이 다른 문서는 hwpxhead14 기록 4.1절의 hwpx 8건이다.
- 예측 파일(처리 시간 제외): together13과 다른 파일은 11개다. hwpx 8개(hwpxhead14), 이미지 2개(`ko-public__kr_156369125_190692515-p1`, `ko-oss__rhwp__hwpspec-p21`. 표 블록에서 어느 칸도 시작하지 않는 행 경계가 빠짐, pdftable14 2075929, pdftable14 기록 「파싱 품질」), pptx 1개(`tdf115394.pptx`의 경고 `FONT_SUBSTITUTED`가 빠짐, pptxview14 bbbde64)다. 마지막 건은 「범위 밖 영향」에 적는다. pdftable14 끝 측정과 다른 파일 10개는 위 hwpx 8개와 `tdf115394.pptx`, 그리고 pdftable14 실행에서 LibreOffice 조판이 시간 상한에 걸려 경고가 붙었던 `govuk__UKGT_1.27.docx`다(pdftable14 기록이 부하 흔들림으로 적은 건, 이번 실행은 경고 없음).

### 호환 계층 끔·켬 H1 545건과 회사 표본 13건(`DOCPARSE_ENGINE_HEADINGS`)

명령: `PYTHONPATH=<사본>/src:<사본>/tests/acceptance:<사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together14/measure_t10.py h1 off,on data/bench/together14/h1-a8b4eb0.jsonl 3`과 같은 스크립트의 `c13`(작업자 2개). H1은 17분 20초, 13건은 2분 44초 걸렸다. 합계와 바뀐 문서는 `compare_t14.py`(together13 `compare_t13.py`에서 트리 목록만 바꿈, `h1-compare.out`, `c13-compare.out`), 뒤집힘은 `inversions.py` 사본(`inversions-*-a8b4eb0.txt`)으로 냈다. 기준은 together13의 899083e 출력과 hwpxhead14의 b046210 출력이다.

| 값(H1 545건) | together13(899083e) 끔 / 켬 | 합친 커밋(a8b4eb0) 끔 / 켬 |
|---|---|---|
| 오류 문서 | 0 / 0 | 0 / 0 |
| 제목 | 5,846 / 6,777 | 5,846 / **6,786** |
| 제목이 없는 문서 | 415 / 364 | 415 / **363** |
| 요소 / 절 경로가 있는 요소 | 51,050 / 35,128, 51,051 / 39,344 | 끔 같음, 켬 51,051 / **39,375** |
| markdown 청크(상한 1,200): 경로 청크 / 청크 | 7,981 / 9,891(80.69%), 8,787 / 10,150(86.57%) | 끔 같음, 켬 **8,793 / 10,155(86.59%)** |
| 사내 모듈 모양 청크(plain, 상한 1,177): 경로 청크 / 청크 | 7,946 / 9,909(80.19%), 8,741 / 10,135(86.25%) | 끔 같음, 켬 **8,747 / 10,140(86.26%)** |
| `read_table_grid`가 WARNING을 남긴 문서 | 0 / 0 | 0 / 0 |
| 표 격자 표 밖 글 가운데 빈칸 두 개가 이어진 요소 | 963 / 963 | 963 / 963 |
| 글자 보존 문서 | 540 / 540 | 540 / 540 |
| 켬에서 더한 엔진 제목 / 더한 제목 바로 다음이 같은 단계 제목 / 40자 넘게 더한 제목 | - / 931 / 145 / 16 | - / **940** / 145 / **19** |
| 단계 뒤집힘, 켬에서 빠진 끔 제목이 있는 문서 | 0, 0 | 0, 0(켬 출력이 hwpxhead14 b046210과 문서마다 같음) |

| 값(회사 표본 13건) | together13 끔 / 켬 | 합친 커밋 끔 / 켬 |
|---|---|---|
| 제목 / 요소 | 885 / 8,740, 960 / 8,741 | 같음 |
| markdown 경로 청크 / 청크 | 1,415 / 1,486, 1,424 / 1,488 | 같음 |
| 사내 모듈 모양 경로 청크 / 청크 | 1,419 / 1,493, 1,429 / 1,496 | 같음 |
| `read_table_grid` WARNING 문서, 글자 보존 문서, 뒤집힘 | 0 / 0, 13, - / 0 | 같음 |

- 끔 출력: H1 545건과 13건 모두 문서마다 요소 해시·요소 글·절 경로·표 격자·표 밖 글·청크 세 가지 해시·제목·청크 수가 together13과 같다(`h1-compare.out`, `c13-compare.out`의 `899083e→a8b4eb0` 끔 줄이 모두 0).
- 켬 출력: 13건은 together13과 같다. H1에서 together13과 다른 문서는 3건이고, hwpxhead14 기록 4.3절의 aift(623ed02, 4개), 물류정책기본법 시행규칙 개정안(5f62670, 1개), hwpjs chart(25b4b73, 4개)다. 합친 커밋의 켬 출력은 hwpxhead14 끝(b046210) 출력과 545건 모두 같다(`b046210→a8b4eb0` 켬 줄이 모두 0).
- 요소 전체·청크 셋·표 격자·`render_text`를 담은 덤프(bid13 `dump.py` 사본, `dump-{c13,h1,fmt}-a8b4eb0.jsonl.gz`)도 hwpxhead14 끝 덤프와 세 묶음 모두 문서마다 같다(`compare_bid.py` 사본, `compare-*-vs-b046210.out`에 「다름」 줄 0).

#### hwpx 175건과 오피스 88건의 호환 출력

together13의 `formats_dump.py` 사본(끔·켬 `build_document` 요소 전체, 청크 세 가지, `read_table_grid` 해시)으로 hwpx 175건(공개 말뭉치 46, parse-gold 입력 129)과 o-office의 docx·pptx·xlsx 88건을 합친 커밋에서 읽었다(`formats-a8b4eb0.jsonl`). 이 측정은 LibreOffice 명령 없이 돌아 오피스 쪽 모델을 만들지 않으므로 pptxview14의 사본·글꼴 대체와 pdftable14의 표 규칙이 닿지 않는다.

| 값 | together13 → 합친 커밋 |
|---|---|
| 요소·표 격자·청크가 다른 문서(hwpx / 오피스) | 8 / 0(끔·켬 모두) |
| 읽기 오류 | 암호 걸린 `password-12345.hwpx` 1건(같은 오류) |

바뀐 hwpx 8건은 hwpxhead14 기록 4.3절의 8건(parse-gold 입력 7건과 공개 말뭉치 chart)이다. hwpx는 docparse 0.4.0이 읽지 않는 형식이라 호환 계층이 끔에서도 엔진 제목을 쓴다. 요소 수는 같고 제목이 2,845개에서 2,870개로 25개 늘었다(덤프 비교). 덤프 비교에서도 합친 커밋은 hwpxhead14 끝과 263건 모두 같다.

### 양식 3종(구조 자료로 다시 만든 입력)

양식 원본 hwp는 회사에만 있으므로, together13과 같은 방법(6차 회사 자료의 양식 구조 자료로 정본을 다시 만듦)과 같은 스크립트 사본(`forms3.py`, `forms_display.py`, `forms_chunks.py`, `forms_check.py`, `rebuild_forms.py`, `rebuild_bid.py`·`elements_bid.py`)으로 합친 커밋 사본에서 돌렸다. 회사 글은 저장소에 옮기지 않는다.

여덟 가지 출력(`forms3-a8b4eb0.out`, `forms-display-a8b4eb0.out`, `forms-chunks-a8b4eb0.out`, `forms-check-a8b4eb0.out`, 세 양식의 `rebuild-a8b4eb0-*.out`, `bid-elements-a8b4eb0.out`)이 together13의 899083e 출력과 종료 코드 줄을 빼고 한 줄도 다르지 않다. 그래서 docparse 대비 같은 수는 together13.md 「양식 3종」 표의 합친 커밋 열과 같다.

| 값(docparse 대비 같은 수) | 합친 커밋 |
|---|---|
| 재구성 입찰 공고의 `render_text`가 8차 docparse 전문(119줄)과 차례대로 같은 줄 | 119 |
| 재구성 일반 / 특수 보고 양식의 `render_text`를 8차 docparse 전문과 정렬해 같은 줄(NORMAL / SPECIAL) | 10 / 13, 5 / 4 |
| 재구성 문서의 plain 청크(1,177)가 6차 docparse 청크와 글자 수·앞머리가 같은 청크: 입찰 공고 / 일반 / 특수 | 16/16 / 0/1 / 0/1 |
| 6차 docparse 요소로 만든 문서의 plain 청크 글자 수가 docparse 청크와 같은 청크: 입찰 공고 / 일반 / 특수 | 16/16 / 1/1 / 1/1 |
| 재구성 입찰 공고 요소 가운데 6차 docparse 요소와 모든 필드가 같은 요소(docparse 112개) | 65(호환 111개) |
| 7차 단언의 docparse 표시 줄 가운데 짝이 있는 줄과 줄 앞 공백까지 같은 줄: 일반 / 특수 / 입찰 공고 | 9/12 / 4/5 / 14/14 |

양식은 hwp 5.0이고 호환 계층 끔 출력이라, 이번 묶음의 변경이 닿지 않는다는 위 H1·13건 끔 출력 결과와 맞는다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_*`)은 (가) 전체 pytest 안에서 계약 JSON 변수를 주고 모두 통과했다. check_compat은 측정 사본에서 돌렸다(`data/bench/check-compat.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 together13 출력과 한 줄도 다르지 않다. 15개는 계약 시험의 허용 목록 안이다 |

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋에서 잰 값 | 근거 |
|---|---|---|---|
| engproc14 | 보호 없는·표준 입력 스크립트의 큰 입력이 1초 안에 `ENGINE_CRASH`, 정상 경로 출력(H1·parse-gold·오피스) 그대로, 전체 pytest 3,192(f55fc3a) | 같음. 269,824바이트 hwp에서 0.50초·0.27초. H1·parse-gold는 해당 노드 측정과 같고 오피스는 날짜 글 문서만 다름. 42416d0을 넣은 전체 pytest 3,239 통과. 보호 없는 스크립트의 `ENGINE_CRASH`는 daemon14를 합친 뒤 사라졌다(「daemon14 병합 확인」) | 「병합 뒤 고친 문장」, 맞물림 4절, 「시험」 |
| pilotdoc14 | 문서만, 경로 15·링크 3 | `docs/pilot.md` 2.5절의 멈춤 서술만 engproc14 뒤 동작으로 고침 | 「병합 뒤 고친 문장」 |
| pdftable14 | ODL 종합 0.914053, TEDS 0.861877, 예측 md 4건 바뀜, 오피스 쪽 모델 러시아어 docx 4쪽, parse-gold 채점 그대로 | 같음. 예측 md 200개가 5111426과 바이트까지 같고, pptxview14 조판 PDF에서도 바뀐 쪽은 같은 4쪽 | 「ODL」, 맞물림 2절, 「parse-gold」 |
| hwpxhead14 | hwpx PQ-01 0.877828 → 0.937901, H1 bench 그대로, 호환 끔 그대로·켬 H1 3건, hwpx 호환 8건 | 같음. parse-gold hwpx 143건, 호환 켬·덤프·hwpx 출력이 b046210과 문서마다 같음 | 「parse-gold」, 「호환 계층」 |
| pptxview14 | pptx 무결 39 → 41(판정 몫 2, 엔진 몫 0), TH-12 pptx 115 → 567, ppt 563 → 1,700, docx 1,554,828, H1 판정 변경 2건 | 같음. pptx 567과의 차이 +8은 numfmt 날짜 글. H1 채점 값이 bbbde64와 같음 | 「오피스」, 맞물림 1절, 「H1」 |
| 다섯 노드 | 전체 pytest 3,192(engproc14 f55fc3a), 3,196(pdftable14), 3,197(hwpxhead14), 3,214(pptxview14) | 3,239건(합집합) | 맞물림 5절 |

### 노드 검토 권고

다섯 노드의 검토(Gemini)에서 실패로 판정한 사실 오류는 지휘자가 노드 브랜치에서 이미 고쳤다(pilotdoc14 c231d61·39aafe8, hwpxhead14 되돌리기 세 커밋과 958f079, pptxview14 8996939). 검토 편지 원문은 이 pane에서 읽을 수 없었다(`letter_unavailable`). 그래서 미션 자료 폴더에 남은 검토 원문 파일(pilotdoc14 1라운드, hwpxhead14 1·2라운드)의 「고칠 곳」 표와 미션 기록의 검토 요약을 합친 커밋과 맞댔다.

- 사실에 닿는 항목(pilot.md의 형식별 예외·오류 문구 앞머리·옮기기 단계·되돌리기 추론 표시, hwpxhead14의 온새미로 판정과 경로만 바뀐 제목 2건, pptxview14의 구절 적중·쪽 번호·절 참조)은 모두 반영되어 있었다.
- engproc14 검토(통과)가 지적한 「파이프 명칭 오기 1곳」은 반영되지 않아 이 노드에서 고쳤다(「병합 뒤 고친 문장」).
- 반영하지 않은 것은 문체 권고(용어 병기, 어순)뿐이다.

## 공개 저장소 점검

`git diff f606b80`의 추가 줄 전체(다섯 노드의 변경, 이 문서와 README 포함)를 together13의 측정용 스크립트 사본으로 검사했다(저장소에 넣지 않음). 회사 자료는 회사 대조 자료 폴더 아홉 곳(2026-11-12부터 2026-12-09까지, 하위 폴더 포함)의 파일 33개다. 커밋 메시지는 공개 저장소에 묶음 커밋 하나로 올리므로 판정 대상에서 뺐다.

- `public_check.py`: 공백을 하나로 줄인 글에서 회사 자료와 32자 창이 같은 곳, 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 자료의 16진 커밋 값.
- `public_check12.py`: 회사 자료와 13자 창(한글 6자 이상)이 같은 한국어 구절, 회사 실패 단언의 문자열 값, 회사 시험 이름(`test_…`).
- `internal_names.py`: 회사 자료의 밑줄·점 식별자와 밑줄로 시작하는 비공개 이름 가운데 추가 줄에 있고 f606b80 트리에 없던 것.
- `form_quotes.py`: 바뀐 문서의 「…」 인용 가운데 6차 양식 글과 같은 것.

결과는 이 기록을 쓴 뒤 다시 센 값이다(`data/bench/together14/public-check-final.json`, `public12-final.json`, `internal-names-final.out`, `form-quotes-final.out`).

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 파일 추가 줄에서 34줄(이 표가 겹친 조각을 인용한 줄 하나 포함)이고, 회사 문장은 0곳이다. 겹친 조각은 우리 저장소 경로와 명령(`importlib.metadata.version("docparse")`, `src/docparse/extractors/select.py` 같은 경로, 계약 시험 파일 이름, 환경 동기화 명령, `check_compat.py`의 시그니처 검사 명령, docengine wheel 이름), f606b80에 이미 있던 공개 계약 값(`OUTPUT_VERSION`의 `{"text": "0.3.4", "view": "0.3.5"}`), pilot.md 스크립트의 흔한 파이썬 코드 조각(f606b80 저장소의 여러 파일에 이미 있음), rhwp 공개 표본 이름(「156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp」, f606b80의 `corpus/manifest/h1.csv`에 있음)이다. 회사 보고서가 우리 저장소의 경로·명령을 인용해 겹친다 |
| 12자 넘게 겹치는 한국어 구절 | 파일 추가 줄에서 31곳(이 표가 겹친 구절을 인용한 줄 둘 포함)이고, 회사 문장은 0곳이다. README 네 줄(제목 문단, 각주 들여쓰기 문장, 절 경로 청크 표 행과 문단)과 pilot.md의 문서 이름·절 이름(「회사에서 확인할 것」, 「호출·표 서식·제목」, 「쪽이 채워진 청크」, 「사용자 정의 영역 글자」, 「선 없는 표를 문단으로」, 「서식 보기와 표 구조를」, 「를 처음 만나면 그 표와」)은 f606b80 저장소에 이미 있던 우리 문장이다(회사 보고서가 우리 README·대응표를 인용한 것). 나머지는 공개 표본·출처 이름(rhwp 표본 이름, 「법제처 국가법령정보센터」)과 결과를 적는 일반 구절(「확인하지 못했다」, 「다시 돌리지 않았다」, 「이번 범위에서 뺐다」, 「결함 0, 검사불가 0」, 「비교하지 못한 항목 0」, 「절 경로가 채워진 청크」)이다 |
| 회사 실패 단언의 문자열 값 | 추가 줄에서 걸린 값은 필드 이름(`text`·`rows`·`cols`·`cells`·`tables`·`chunks`·`counts`·`before`·`after`·`title`·`broken`), 공개 계약 이름(`docparse_version`, `0.4.0`), view11이 맞춘 글 층 머리(`<svg class="text-layer"`), `html`, hwpxhead14 기록의 측정 파일 이름에 든 `issuer`, `README` 등의 `READ` 글자다 |
| 회사 시험 이름 | 0곳 |
| f606b80에 없다가 들어온 회사 자료 식별자 / 밑줄로 시작하는 비공개 이름 | 0 / 0(이 기록 초안이 출력 파일 이름으로 적은 회사 양식 파일 이름 둘을 찾아 지운 뒤의 값) |
| 6차 양식 글과 같은 「…」 인용 | 「참고자료」(hwpxhead14 기록, 공개 H1 문서의 장 이름), 「서비스」(pilotdoc14 기록과 pilot.md) 두 일반 단어다(이 표가 다시 인용한 줄 제외) |
| 사내 경로(`backend/`로 시작) | 이 표의 검사 이름 줄 말고 0줄 |
| 사내 저장소 커밋 값 | 0줄 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개다(`git diff --numstat f606b80`) |
| 커밋 명의와 도구 크레딧 | 이번 범위 커밋(노드 커밋, 병합 커밋, 이 기록의 커밋) 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- Calibri Light의 대체 기록: pptxview14는 대체표 `reference_pc`에 `near_width`(폭이 같지 않으나 가장 가까운 공개 글꼴)를 더하고 Calibri Light의 `metric_compatible`을 Carlito로 채웠다. 그래서 `substitution_kind`가 Calibri Light를 `METRIC_COMPATIBLE`로 분류해, 조판 경고 `FONT_SUBSTITUTED`(일반 대체 글꼴로 조판했다는 경고)를 내지 않고 글꼴 사용 기록에 「폭 동일 대체」로 적는다. parse-gold `tdf115394.pptx` 예측의 경고가 빠지고, 오피스 bench 결과의 `font_substitution`이 `general`에서 `metric_compatible`로 바뀐 것이 이것이다. 점수와 판정에는 닿지 않지만, Carlito는 Calibri Light와 너비 비율 중앙값이 1.011이고 2% 안에 드는 글자가 74%라(pptxview14 기록 4.4절) 「폭 동일」이라는 기록은 실제와 다르다. 이번 범위에서는 고치지 않았다(「남은 것」).
- pptxview14의 pptx 사본과 글꼴 대체는 LibreOffice를 거치는 모든 형식의 쪽 보기에 들어간다. 오피스 112건에서 바뀐 docx는 Calibri Light 제목이 있는 govuk Annex_Examples 한 건이다. LibreOffice를 준 환경의 docx 호환 출력은 이 문서의 쪽 번호 9개가 바뀐다(pptxview14 기록 6.5절). 사내 모듈은 hwp만 적재하므로 그 동작에는 닿지 않는다.
- pdftable14의 표 규칙은 오피스 쪽 모델의 러시아어 견적서 docx 4쪽에서 새 표를 찾아 글자 조각 하나를 둘로 나누고, 이미지 parse-gold 2건의 표 블록에서 빈 행 경계를 뺀다. 그리는 내용과 채점 값은 같다.
- hwpxhead14의 제목 규칙은 hwp5에도 들어가 H1 3건의 엔진 제목이 늘었다. docengine md와 `api.chunk`의 절 경로, 호환 계층 켬 출력이 이 제목을 따라간다. 호환 계층 끔 출력은 그대로다.
- engproc14로 엔진 자식이 시작하지 못할 때의 `ENGINE_CRASH` 문구가 「엔진 프로세스가 시작하지 못하고」로 시작하는 안내 문장으로 바뀌었다. 오류 코드와 예외 클래스는 그대로다.
- 판정 변경으로 오피스 무결이 둘 늘고 TH-17 재현율이 내려갔다. 판정 변경은 `JUDGMENT_CHANGES`에 날짜와 노드 이름으로 적혀 있다.
- 날짜·시각 글을 담는 오피스 문서 세 건(56644.xlsx, customIndexedColors.xlsx, numfmt.pptx)은 실행 날짜에 따라 값이 바뀐다. 56644.xlsx는 이번에 처음 실행 날짜(UTC 12월 10일)가 달라 값이 바뀌어 드러났다.

## 남은 것

- Calibri Light처럼 `near_width`인 글꼴의 대체 종류를 `metric_compatible`과 따로 기록할지, `FONT_SUBSTITUTED` 경고를 낼지는 정하지 않았다(위 「범위 밖 영향」 첫 항목). 대체표·`substitution_kind`를 바꾸는 일이라 이번 범위 밖이다.
- engproc14 기록 「확인하지 못한 것」(Windows·macOS 시작 경로, 준비 자료가 64KiB를 넘는 호출자, SIGPIPE를 기본 동작으로 둔 호출자)은 그대로다.
- hwpxhead14 기록 2.1절의 고치지 않은 제목 유형, pdftable14 기록 「남은 한계」의 표 유형, pptxview14 기록 8절의 고치지 않은 원인은 각 노드 기록에 있다.
- 회사 사내 모듈 시험은 이 저장소에서 돌릴 수 없다. 시범 운영 안내(`docs/pilot.md`)대로 회사 환경에서 따라 한 결과는 아직 없다.
- 성능(TH-51·53), big_file 단독 실행, 검토 화면 캡처, Python 3.13 전체 pytest, 오프라인 묶음 재생성은 이번 범위가 아니어서 다시 재지 않았다.
- 측정 스크립트(together13 측정 스크립트 사본, pdftable14의 `office_pages.py`·`pq_diff.py` 사본, pptxview14의 `office_cmp.py`·`h1_cmp.py`와 조판 PDF 저장 `sitecustomize.py` 사본, 이 노드가 새로 쓴 `compare_bench14.py`·`compare_t14.py`)는 저장소에 넣지 않았다.

## daemon14 병합 확인

together14 기록 커밋 229fe74 위에 지휘자가 `mission/daemon14`(a38a817)를 `git merge --no-ff`로 합쳐 0c84bb1을 만들었다. daemon14(`docs/mission/daemon14.md`)는 리눅스·macOS에서 엔진 프로세스를 `multiprocessing`의 spawn(새 파이썬 인터프리터를 띄워 호출자의 주 모듈을 다시 읽는 방식) 대신 `subprocess`로 띄워, daemon 작업자 안에서도 엔진을 부를 수 있게 하고 주 모듈은 엔진 입력이 주 모듈 전역을 가리킬 때만 다시 읽게 했다. 병합에서 `docs/pilot.md` 2.5절이 겹쳤고, 지휘자가 daemon14 쪽 서술로 풀었다. 이 절은 그 합친 커밋을 확인한 verify14 노드의 기록이다. 코드는 고치지 않았다. 출력은 저장소에 넣지 않는 `data/bench/verify14/`에 있다.

### 시험

0c84bb1 작업 폴더에서 위 「시험(c1)」과 같은 명령과 환경 변수로 대기열 스크립트(`data/bench/verify14/queue.sh`)를 돌렸다. 단계마다 가용 메모리 6GB 이상을 기다렸고, `DOCENGINE_CHROMIUM`은 주지 않았다. 모든 단계의 시작 기록(`<이름>.start`)에서 HEAD는 0c84bb1이다. 작업 폴더에는 이 기록 파일(`docs/mission/together14.md`)의 커밋하지 않은 변경만 있었다. 이 파일을 읽는 시험은 없다.

| 검사 | 결과 | 출력 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,263 통과, 실패 0, 건너뜀 0(33분 37초, 17:06 시작, 1분 부하 0.31) | `pytest-a-312.out` |
| (나) 전체 pytest(말뭉치 없음, LibreOffice·계약 JSON·KaTeX 변수 없음) | 2,578 통과, 실패 0, 건너뜀 685(말뭉치 670, LibreOffice 11, 계약 JSON 2, KaTeX 1, LibreOffice 이미지 1)(15분 31초) | `pytest-b.out` |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `viewer-acceptance.out` |
| (다) ruff·format·mypy | `ruff check src tests tools` 통과, `ruff format --check` 375개 파일 그대로, `mypy src` 154개 파일 문제 없음 | `lint.out` |

- (가)는 daemon14 기록의 dd48bee 값(3,263)과 같다. together14의 3,239건에 daemon14가 더한 시험 24건(`test_req_eng_006_daemon_caller.py` 21건, `test_worker_spawn_path.py` 3건)을 더한 수다. 경고 1건은 together14와 같은 starlette 시험 클라이언트 경고다.
- (나)는 daemon14가 912423b에서 잰 2,572 통과보다 6건 많다. 912423b 뒤에 더한 시험 6건(주 모듈 판별 시험)이 말뭉치 없이 돌기 때문이다. 통과와 건너뜀을 더한 3,263건은 (가)와 같고, 건너뜀 사유별 수는 daemon14 기록과 같다. 새 건너뛰기 표시는 없다.

### 문서 정합

`docs/pilot.md` 전체와 README 「읽는 형식」·「지금 수준」, 이 기록을 daemon14 동작과 맞대어 다음 네 가지를 보았다.

| 본 것 | 결과 |
|---|---|
| 예전 spawn 동작(주 모듈을 늘 다시 읽음, daemon 작업자 안에서 띄우지 못함) | `docs/pilot.md`와 README는 spawn을 Windows 경로로만 적는다. `docs/compat/README.md`의 대조 안내 한 줄도 daemon14가 바꾼 서술이다 |
| 보호 없는 스크립트가 실패한다는 문장 | `docs/pilot.md` 2.5절 표와 README 「읽는 형식」은 주 모듈에 정의한 함수·클래스를 넘길 때만 시작 실패를 적는다. 0c84bb1에서 together14와 같은 269,824바이트 공개 hwp로 `build_document`를 부르는 보호 없는 스크립트를 돌리니, 파일로 저장한 스크립트는 0.43초, 표준 입력 스크립트는 0.40초에 요소 26개를 내고 종료 코드 0으로 끝났다(`noguard/file.log`·`stdin.log`). 이 기록의 「병합 뒤 고친 문장」 첫 항목과 「노드 값 재확인」 engproc14 줄은 a8b4eb0의 동작(같은 스크립트가 `ENGINE_CRASH`로 끝남)을 적은 것이라, 그 사실을 두 곳에 밝히고 이 절로 이었다 |
| 처리 시간 참고값 | `docs/pilot.md` 5.2절의 컨테이너 값(0.73초·1.04초, 2.6초)은 pilotdoc14 측정으로 그대로 두었고, 엔진 프로세스를 띄우는 시간 약 0.22초와 바꾸기 전·후 짝 측정(0.607초와 0.611초, 2.109초와 2.095초)은 daemon14 기록 「시작 시간」의 값과 같다. 2.5절의 「시작만으로 주소 공간 약 150MiB」는 0c84bb1에서 아무 일도 하지 않는 엔진 프로세스의 VmSize 150MiB(VmPeak 214MiB, VmRSS 46MiB, 세 번 같음)와 맞는다(`vmprobe/start-vm.out`). 2.5절의 메모리 표와 여유 값(147~497MiB, 139MiB, 744MiB, 2MiB 이하·29MiB)은 daemon14 기록 「자식 메모리」 표에서 다시 계산한 값과 같다 |
| 절 참조와 경로 | `docs/pilot.md`의 절 참조(2.1~2.5, 3.2~3.4, 4.2, 5.1·5.2·5.4·5.5, 6절)는 모두 있는 절을 가리킨다. 「5절」 네 곳은 mapping.md의 「2차 대조 4·5절」을 가리킨다. 적은 저장소 경로와 README·`docs/compat/README.md`의 문서 링크도 모두 있다. 깊은 상대 경로 없음 |

README 「지금 수준」은 a8b4eb0에서 잰 값이라고 밝히고 있어 고치지 않았다. daemon14는 f8249e4에서 H1·parse-gold·오피스 출력이 a8b4eb0과 같음을 확인했고(실행 시각을 글로 담는 오피스 두 문서 제외), 그 뒤의 커밋은 주 모듈을 다시 읽을지 정하는 방법만 바꿨다. README의 16,384쪽 문서 주소 공간 3,664MiB는 together5가 뷰 패키지까지 만들어 잰 예전 값이다. daemon14 뒤로는 감시 스레드 몫(상주 약 72MiB)만큼 VmPeak가 커지지만, 그 몫은 상한에 더하므로 「hwp5 상한 안」이라는 서술은 그대로 맞다. 이 값은 이번에 다시 재지 않았다.

### 공개 저장소 점검

`git diff 229fe74`의 추가 줄(daemon14 변경, 병합 커밋, 이 기록)을 위 「공개 저장소 점검」과 같은 스크립트 넷의 사본(저장소 경로만 이 worktree로 바꿈)으로 이 절을 쓴 뒤 검사했다. 회사 자료는 같은 아홉 폴더의 파일 33개다. 커밋 메시지는 위와 같은 까닭으로 판정 대상에서 뺐다. 결과 파일은 `pubcheck/public-check-final.json`, `public12-final.json`, `internal-names-final.out`, `form-quotes-final.out`이다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 파일 추가 줄에서 6곳(이 표가 겹친 조각을 인용한 줄 하나 포함)이고, 회사 문장은 0곳이다. 나머지 가운데 네 곳은 우리 저장소 경로(`src/docengine/engines/__init__.py`, daemon14 시험 파일 이름)이고, 한 곳은 시험의 흔한 코드 조각(`document = docparse.build_document(path)`, 229fe74의 `tests/acceptance/test_req_cmp_004_unfold_tables.py`에 이미 있음)이다 |
| 12자 넘게 겹치는 한국어 구절 | 파일 추가 줄에서 5곳(이 표가 겹친 구절을 인용한 줄 하나 포함)이고, 회사 문장은 0곳이다. 모두 결과를 적는 일반 구절(「종료 코드 0으로 끝났다」, 「확인하지 못한 것」, 「다시 돌리지 않았다」, 「…는지는 확인하지 못했다」)이다 |
| 회사 실패 단언의 문자열 값 | 추가 줄에서 걸린 값은 필드 이름(`text`·`before`·`after`)과 `README` 등의 `READ` 글자다 |
| 회사 시험 이름 | 0곳 |
| 229fe74에 없다가 들어온 회사 자료 식별자 / 밑줄로 시작하는 비공개 이름 | 0 / 0 |
| 6차 양식 글과 같은 「…」 인용 | 추가 줄에서는 이 칸의 인용 말고 0곳이다. 검사한 다섯 문서 전체에서 걸린 「참고자료」「서비스」는 229fe74에 이미 있던 줄(위 「공개 저장소 점검」 표, `docs/pilot.md` 앞머리)이다 |
| 사내 경로(`backend/`로 시작) / 사내 저장소 커밋 값 / docparse 소스 경로·줄 번호 / 이 기계 절대 경로 | 이 표의 검사 이름 줄 말고 0줄 / 0줄 / 0줄 / 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 사내 모듈 이름 | `docs/compat/README.md`에서 바뀐 한 줄이 그 이름을 담는다. 229fe74의 같은 줄을 바꾼 것이고 그 파일은 229fe74에도 그 이름을 11번 쓴다. 새로 들어온 곳은 0이다 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 바이너리로 더한 파일은 0개다(`git diff --numstat 229fe74`) |
| 커밋 명의와 도구 크레딧 | daemon14 커밋, 병합 커밋, 이 기록의 커밋 모두 사용자 명의, 크레딧 줄 0 |

### 확인하지 못한 것

- daemon14 기록 「확인하지 못한 것」(macOS·Windows 실행, 컨테이너 메모리 상한에 먼저 닿을 때의 동작, 하한식의 일반성, 엔진 실행 중 `fork`한 프로세스의 생명선 상속)은 그대로다.
- 0c84bb1에서 bench(H1·오피스·parse-gold·ODL)를 다시 돌리지 않았다. daemon14 기록 「정상 경로 출력」의 f8249e4 측정과, 그 뒤 출력 코드가 바뀌지 않았다는 판단에 기댄다.
