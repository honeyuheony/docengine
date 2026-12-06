# mission-1 together10 노드: 열 번째 묶음을 합친 커밋의 시험·재측정

`mission/together10`은 b38a675(아홉 번째 묶음까지 합치고 공개 저장소 점검까지 마친 커밋)에서 갈라진 브랜치다. 여기에 열 번째 묶음의 노드 세 브랜치를 `git merge --no-ff`로 합쳤다. 세 노드는 모두 docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)만 바꿨고, docengine 엔진(`src/docengine`)은 바꾸지 않았다.

- chunk10(`docs/mission/chunk10.md`): 호환 청크(`chunk_document`)를 제목으로 나눈 절마다 끊고, 요청한 글 모양으로 80자가 안 되는 절만 이웃 절에 붙인다. 양식 머리말로 표시한 요소(`in_metadata`)는 청크에 넣지 않고, 청크의 쪽 범위와 절 경로는 그 청크에 든 요소에서 센다. markdown `#` 수를 정하는 제목 단계에서 머리말 제목을 뺀다.
- table10(`docs/mission/table10.md`): `read_table_grid`·`read_hwp_view`가 표 서식의 빈 `style` 경고를 남기지 않는다(기존 시험 2건은 승인을 받아 바꿈). `cell_look_for`는 서식의 칸 글이 넘겨받은 글과 다르면 `None`을 돌려준다. `read_table_grid`는 파일을 직접 읽지 않고 `HwpExtractor(visible_tables=False).extract_with_layout`을 거친다.
- head10(`docs/mission/text10.md`, `docs/mission/head10.md`): text10(hwp 5.0 문단·제목·표 캡션 문단의 공백 묶음을 접고 낱자를 띄운 말을 붙이며 가로줄 글자만 있는 장식 줄을 빼는 규칙)을 포함한다. 그 위에서 끔 출력(환경 변수 `DOCPARSE_ENGINE_HEADINGS`를 주지 않은 기본값)의 묶음 승격을 고쳤다. 유니코드 로마 숫자 장 줄은 개조식 표지로 보지 않고, 「1.」 줄이 쌓인 기호 항목을 닫으며, 「o」 뒤에 공백이 오면 기호 머리로 보고, 기호만 있는 줄은 항목으로 보지 않고, 제목이 하나도 없는 문서는 맨 바깥 단독 항목 묶음도 올린다.

글 충돌은 table10과 head10을 합칠 때 `docs/compat/mapping.md`에서 두 곳 났다. 코드 파일은 세 노드가 겹쳐 바꾼 곳이 없다(chunk10은 `chunk/merge.py`, table10은 `assemble.py`·`extractors/hwp/extract.py`·`layout.py`, head10은 `_headings.py`·`_okf.py`). 합친 커밋 뒤에는 공개 저장소 점검에서 찾은 회사 양식 자리 표시 문구를 서술과 지은 글로 바꾼 두 커밋과 이 기록을 더했다(아래 「공개 저장소 점검」).

측정은 합친 커밋 0f77587을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 호환 계층의 노드별 원인은 트리 여섯 개를 같은 방법으로 풀어 나눴다(아래 「재측정」). 전체 pytest는 0f77587 작업 폴더에서 돌렸다. 측정 자료는 저장소에 넣지 않는 `data/bench/together10/`과 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/chunk10`(c163ff0) | 356330f | 없음 |
| 2 | `mission/table10`(3c8fd4a) | c8ea198 | `docs/compat/mapping.md` 이름 표의 `chunk_document`·`extractor_for` 두 줄 |
| 3 | `mission/head10`(e1112c5, text10의 3ed99ba 포함) | 0f77587 | `docs/compat/mapping.md` 「5차 대조 뒤 남은 항목」 1~4번 |

세 브랜치의 끝 커밋이 모두 HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. 두 충돌은 이렇게 풀었다.

- 이름 표: chunk10은 `chunk_document` 줄의 근거와 확인 목록(절 경계와 하한 80자, 합친 청크의 절 경로)을, table10은 `extractor_for` 줄(`extract_with_layout` 파일 격자)을 고쳤다. 같은 표에서 이웃한 두 줄이라 한 덩어리로 충돌했고, 각 줄은 그 줄을 고친 노드의 글로 살렸다.
- 남은 항목 1~4번: text10은 1번(칸 글 공백)의 본문 다듬기 문장을 「문단 글 다듬기」 절을 가리키게 고쳤고, table10은 2~4번을 고친 내용과 원인으로 바꿨다. 1번은 text10의 글, 2~4번은 table10의 글을 살렸다.

## 맞물림 정리

### 1. 문맥 수 15 대 14(table10이 원인을 찾고 text10에 넘긴 것)

table10은 agent-w의 문맥 시험 1건이 표 뒤 본문 문단의 공백 묶음(호환 15자, docparse 14자)에서 실패한다고 밝혔고, text10 규칙이 `read_table_grid`의 본문 문단에도 쓰이면 풀릴 것으로 보았다. 합친 코드에서 `read_table_grid`는 `extract_with_layout` → 파일 격자 → OKF 요소 변환을 거치고, 이 변환이 hwp 5.0이면 `build_document`와 같은 문단 다듬기를 쓴다. 두 가지로 확인했다.

| 확인 | 결과 | 근거 |
|---|---|---|
| H1 545건 `read_table_grid` 표 밖 요소 가운데 빈칸 두 개가 이어진 글 | 9,598개(출발) → 963개(합친 커밋). 줄어든 단계는 text10을 더한 트리뿐이다. 남은 것 가운데 가장 많은 두 문서(71개, 69개)는 모두 수식 글을 품은 문단이고, 수식 글 안의 빈칸은 text10이 다듬지 않기로 한 곳이다 | `h1-compare-trees.out`의 `grid_outside_double_space` |
| 회사 표본 13건 같은 값 | 1,364개 → 73개. text10 기록의 「수식·각주 줄을 남긴 다듬기」 73개와 같은 수다 | `c13-compare.out` |
| 회사 양식 JSON에서 호환 글 15자·docparse 글 14자이고 공백을 걷으면 같은 문단 | 입찰 공고 양식에 한 개 있고, 합친 커밋의 다듬기 규칙(`_tidy_paragraph_piece`와 앞뒤 빈칸 걷기)을 쓰면 14자가 된다 | `context15.py`, 글은 찍지 않음 |

그래서 이 차이는 합친 커밋에서 풀릴 것으로 본다. agent-w 시험을 이 기계에서 돌릴 수 없어 그 1건이 통과하는지는 확인하지 못했다. 이 결과를 `docs/compat/mapping.md` 「5차 대조 뒤 남은 항목」 3번에 적었다.

### 2. head10 제목 변화와 chunk10 절 경계 청크

H1 545건 끔에서 절 경로가 있는 청크의 비율이 노드를 하나씩 더할 때마다 어떻게 바뀌는지 셌다(markdown, 상한 1,200).

| 트리 | 경로 청크 / 청크 |
|---|---|
| 출발(b38a675) | 5,031 / 7,282(69.09%) |
| head10만(e1112c5, chunk10 없음) | 5,250 / 7,263(72.28%) |
| chunk10만(356330f) | 7,280 / 9,531(76.38%) |
| chunk10 + table10 + text10 | 7,269 / 9,512(76.42%) |
| 합친 커밋(0f77587) | 7,526 / 9,539(78.90%) |

head10은 chunk10 없이는 경로 청크를 223개 늘렸고(5,027 → 5,250, head10 기록), chunk10 위에서는 257개 늘렸다(7,269 → 7,526). 문서별로는 19문서에서 376개 늘고 14문서에서 119개 줄었다(`path_docs.py h1 t3 0f77587`). 크게 준 문서는 head10 기록과 같은 로마 숫자 장 줄 문서(kr_156489577 44개, mel-001 두 파일 14개씩, img-start-001 9개, kr_156489742 5개)와 tac-img-02(13개)다. 장 줄이 제목에서 빠져 그 아래 묶음도 함께 문단이 된 것이다.

거꾸로 chunk10의 절 경계를 head10 위에 얹은 효과(e1112c5 → 0f77587)는 90문서에서 경로 청크가 2,279개 늘고 3문서에서 1개씩 줄었다. chunk10만 얹었을 때 준 문서는 `table_scattered_header_rowbreak` 하나였고(chunk10 기록), 둘이 새로 생겼다.

- `issue3837__stored_vpos_rewind_form`: head10의 단독 항목 규칙이 제목 없던 문서에 1단계 제목 하나를 올렸다. head10만 있으면 제목 앞의 서식 번호 줄(12자)이 경로 없는 청크로 따로 나오고 나머지 세 청크가 경로를 갖는다(4청크·경로 3). chunk10 하한 규칙은 이 80자 미만 머리 절을 다음 절 앞에 붙이므로, 합친 커밋에서는 머리 줄·제목·첫 본문이 한 청크(1,189자)가 되고 그 청크의 경로가 첫 비제목 요소인 머리 줄의 빈 경로가 된다(3청크·경로 2). 출발 커밋에서는 이 문서에 경로 청크가 0개였다.
- `basic__issue2007_nested_cell_pagination_42065`: head10이 로마 숫자 장 줄 둘을 빼고 □ 묶음 셋을 올린 문서다. 같은 까닭으로 머리 쪽 청크 하나가 경로를 잃어, 합친 커밋의 경로 청크 수(20청크 가운데 19)가 출발 커밋(19청크 가운데 19)과 같다.

두 경우 모두 chunk10 기록이 `docs/compat/mapping.md` 「5차 대조 뒤 청크」 2번(하한으로 붙인 청크의 절 경로를 docparse가 어떻게 정하는지)으로 넘긴 것과 같은 꼴이다. head10이 제목 없는 문서에 제목을 올리면서 이 꼴이 생기는 문서가 늘 수 있으므로, 회사 확인 결과에 따라 두 노드의 규칙을 함께 다시 본다.

켬(`DOCPARSE_ENGINE_HEADINGS=1`)은 출발 81.01%, chunk10만 85.84%, 합친 커밋 8,523 / 9,906(86.04%)이다. head10이 켬에서 늘린 엔진 제목(786 → 939)은 단계 뒤집힘(더한 제목 바로 다음 요소가 더 얕은 docparse 제목) 0건을 지킨다(`inversions-h1-0f77587.txt`).

### 3. table10과 head10 묶음 판정

head10 기록은 table10이 표를 문단으로 푸는 규칙을 바꾸면 풀린 문단이 묶음 판정에 들어가 제목이 다시 바뀔 수 있다고 적었다(`docs/compat/mapping.md` 「제목 단계와 번호 머리에서 확인할 것」 8번). table10은 표 서식 조회·경고·추출기 경로만 바꿨고 표를 푸는 규칙은 건드리지 않았다. 측정으로도 확인했다.

- chunk10 트리(356330f)와 table10을 더한 트리(c8ea198)는 끔·켬, H1 545건·13건에서 문서·표 격자·요소 절 경로·청크 출력의 repr 해시가 모두 같다. 달라진 것은 `read_table_grid`가 추출 로거에 남긴 WARNING 수(H1 264문서·13건 13문서에서 1건씩 → 0건)뿐이다.
- 합친 커밋의 문서·표 격자 출력과 요소 절 경로는 head10 끝(e1112c5) 출력과 545건·13건 모두 같고, 제목 수(끔 5,750·켬 6,689, 13건 끔 884·켬 959)도 head10 기록과 같다.

그래서 이번 묶음에서 table10은 head10의 묶음 판정을 바꾸지 않는다. 입찰 공고 양식의 붙임 목록 줄 차이(위 8번)는 그대로 남는다고 같은 항목에 적었다.

### 4. 시험 수집 목록

커밋마다 시험 수집 목록(`pytest --collect-only`)을 뽑아 출발 커밋 목록(2,904건, together9와 같음)과 맞댔다(`data/bench/together10/collect/`). 합친 커밋이 더한 시험 87건은 chunk10 12건, table10 9건, head10 66건(text10 포함)의 합집합과 같다. 빠진 시험 4건도 노드에서 빠진 것의 합집합과 같다. table10의 2건(빈 `style` 경고 시험 둘)과 head10의 2건(묶음 승격 시험 둘)이며, 두 노드가 지휘자 승인을 받아 이름과 입력을 바꾼 것이다. 그래서 합친 커밋의 시험은 2,904 + 87 - 4 = 2,987건이다.

### 고친 것

합친 동작은 고친 것이 없다. 공개 저장소 점검 뒤 지휘자 승인(letter-50)을 받아 회사 양식 자리 표시 문구를 문서 두 곳에서 서술로 바꾸고, 시험 한 개의 입력을 지은 글로 바꿨다(a9fb71c, f30ab56). 그 시험의 규칙과 단언 구조는 그대로다.

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive <트리> src corpus docs/spec tools tests`를 `data/bench/src-<트리>`에 풀었다. 트리는 0f77587, b38a675, 356330f, c8ea198, e1112c5와, c8ea198에 text10 끝(3ed99ba)을 합친 트리 33d2e69(`git merge-tree --write-tree`로 만든 트리. 충돌은 `docs/compat/mapping.md`뿐이고 `src`·`tests`는 0f77587에서 head10 커밋만 뺀 것과 같다)다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록의 `DOCENGINE` 줄로 확인했다 |
| rea-hwp | 0.2.22(공개 저장소 커밋 b81523f, together9와 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다. /tmp는 메모리 위의 tmpfs이고 사용자별 할당량이 있어 시험이 겹치면 할당량 초과로 깨질 수 있다 |
| 차례 | 시험과 측정을 대기열 스크립트(`data/bench/queue.sh`)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하를 `data/bench/<이름>.start`·`.end`에 남겼다. 엔진 측정 시작 때 1분 부하는 1.1~2.1이었다 |

## 시험(c1)

시험 환경 변수는 together9와 같다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> TMPDIR=<worktree>/data/tmp`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,987 통과, 실패 0, 건너뜀 0(32분 35초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,317 통과, 실패 0, 건너뜀 670(말뭉치 659, LibreOffice 8, 계약 JSON 2, KaTeX 1)(15분 9초) | `REA_HWP_CORPUS=<없는 폴더> TMPDIR=<위와 같음> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 355개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 150개 파일 문제 없음 | `uv run mypy src` |

- 시험 수는 맞물림 4절대로 세 노드의 시험을 모두 담는다.
- (나)의 말뭉치 건너뜀은 together9의 647건에서 659건으로 12건 늘었다. 이번 묶음이 더한 시험 가운데 말뭉치 문서를 읽는 시험이다. LibreOffice 8건(명령 변수 7, 이미지 변수 1), 계약 JSON 2건, KaTeX 1건은 together9와 같다.
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together9에도 같은 경고가 있었다.
- 출력은 `data/bench/pytest-a-312.out`, `pytest-b.out`, `viewer-acceptance.out`, `lint.out`에 있다.
- 공개 저장소 점검으로 시험 입력을 바꾼 f30ab56은 그 시험 파일(`tests/acceptance/test_req_cmp_004_paragraph_text.py`)을 따로 돌려 38건이 모두 통과했고, 바꾼 파일에 ruff check·format 검사를 통과했다. 장식 줄 정규식을 「가로줄 글자가 아닌 기호 두 개 이상」까지 넓힌 변이 사본에서 바꾼 시험이 단언 실패하므로, 바꾼 입력도 그 규칙 조건을 지킨다(`data/bench/together10/mut-symbols`). 커밋 뒤 전체 pytest는 다시 돌리지 않았다.

## 재측정(c2)

이번 묶음은 엔진을 바꾸지 않았으므로(`git diff --stat b38a675 0f77587 -- src`가 `src/docparse` 여섯 파일만 보임) 엔진 쪽 값(H1·오피스·ODL·md 본문 보존·parse-gold)은 together9와 같아야 한다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together10-0f77587`(09:50~10:11, 21분 21초, 시작 부하 1.16). OCR 모델 변수는 주지 않았다(together9와 같음).

| 척도 | together9(0bbf869) | 이 노드 |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-01·10·11·13·14·15·18·42·44 | together9.md 표의 값 | 같음 |

문서 548건의 채점 값, 결과 파일 548개(그리기 시간과 엔진 표시를 뺌), 임계값 판정 전체(`thresholds`), 잉크 값이 together9와 모두 같다(`data/bench/together10/h1-compare.out`: `score_diff 0`, `result_diff 0`, `ink_same True`, 임계값은 `report.json`의 `thresholds`를 따로 맞댐). big_file(16,384쪽)은 이 실행 안에서 그리기 78.8초였다(together9 78.6초, 결과 파일의 `render_seconds`).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together10-0f77587`(10:11~10:28, 17분 15초, 시작 부하 2.12). `govuk__UKGT_1.27.docx`(1,867쪽)는 시간 상한에 걸리지 않고 그려졌으므로(203.3초) 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

| 척도 | 몫 | together9(0bbf869) | 이 노드 |
|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 85/112 |
| TH-05 | docx 무결 / 쪽 수 일치, doc 무결 / 쪽 수 일치 | 24/37 / 29/37, 11/12 / 12/12 | 같음 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 |
| TH-12 | docx 글자 원점 일치 / 쪽 나눔 일치 | 1,523,542/5,883,706 / 1,314/3,699 | 같음 |
| TH-12 | pptx 글자 원점 일치 | 119/1,391 | 124/1,391 |
| TH-12 | pptx 쪽 나눔 일치 | 48/61 | **46/61** |
| TH-10 | 글자 재현 | 5,399,278/5,486,854 | 5,399,285 |
| TH-11 | 글줄 재현 | 1,524,998/6,159,627 | 1,525,003 |
| TH-13 / TH-14 / TH-15 | | 96.9533 / 0.0138 / 49/49 | 같음 |
| TH-42 / TH-44 | | 5,399,712/5,419,955 / 618/929 | 같음 |

굵게 쓴 값은 together9보다 낮은 값이다. 척도 값은 `data/bench/together10/office-table.out`에 두 보고서를 나란히 뽑아 두었다.

문서 단위 대조(`data/bench/together10/office-vs-together9.out`): 채점 값이 다른 문서는 `numfmt.pptx`(`origin` 7 → 12/90, `order_recall` 44 → 50/76, 쪽 나눔 3 → 1/9)와 `customIndexedColors.xlsx`(`order_recall` 15 → 16/39) 둘이고, 결과 파일이 다른 문서는 이 둘과 `56644.xlsx`(쪽 글만 다르고 채점 값은 같음)다. 셋 모두 together9와 그 전 기록이 흔들리는 문서로 표시한 문서다. `numfmt.pptx`는 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라지고, together9의 교차 채점에서 같은 소스가 `origin` 5·6을 냈다. 이번 묶음은 엔진 코드를 바꾸지 않았으므로 코드 차이로 보지 않는다. TH-10·11·12 pptx의 차이는 이 두 문서에서 왔다.

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together10/odl_run.py run --out data/bench/odl-together10-0f77587`(10:28~10:29, 변환 52.5초). `odl_run.py`는 together9가 쓴 측정 스크립트의 사본이고 저장소에 없다.

| 척도 | together9 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 0.821198 / 0.830575 |
| NID | 0.946488 | 0.946488 |
| 제목 MHS | 0.810500 | 0.810500 |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together9와 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간(52.9초 → 52.5초) 말고 모두 같다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together10/md_fidelity.py data/bench/together10/md-bad-0f77587.json data/bench/together10/chunk-paths-0f77587.jsonl`(10:29~10:37, 8분 16초). together9의 `md_fidelity.py` 사본에서 측정 사본 경로 한 줄만 바꿨다.

비교한 글자 3,877,643, 누락 40, 초과(중복) 448, 불일치 문서 23, 청크(기본 설정) 10,349, 1,200자 초과·스키마 오류·상자 없는 청크 0, 절 경로가 채워진 청크 8,279(80.0%)로 together9와 같다. 문서별 누락·초과 기록 파일과 문서별 청크·절 경로 수 파일이 together9(`md-bad-0bbf869.json`, `chunk-paths-0bbf869.jsonl`)와 바이트까지 같다. 이 측정은 docengine 청크를 쓰므로 호환 계층 청크 변경(chunk10)이 닿지 않는다.

### 파싱 품질 parse-gold(PQ-01~05)

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않는다. 이 worktree의 `data/bench/parse-gold`를 실제 폴더로 만들고 `inputs`만 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다. `uv run python tools/parse_gold build --root data`(28초)는 문서 369건(docx 73, pptx 73, xlsx 24, hwpx 143, 이미지 56)을 썼고 읽지 못한 문서는 0건이다(`data/bench/gold-build.out`). 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았고(`git status`에 변경 없음), `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다(`data/bench/gold-verify.out`). 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 together9와 모두 같다(`data/bench/together10/gold-together10.sha256`).

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together10-0f77587`(10:38~10:48, 10분 28초, 시작 부하 1.07).

together9와의 문서 단위 대조(`data/bench/together10/pq-compare.out`, together9의 `pq_compare.py` 사본): docx·pptx·xlsx·hwpx·이미지 다섯 형식과 이미지 두 묶음(`image:odl`·`image:ko`) 모두 형식별 값이 같고, 문서 369건의 채점 값(처리 시간 제외)이 모두 같다. 값은 together9.md의 표(hwpx PQ-01 0.8778, PQ-02 0.8281 등)와 같다. pptx 엔진 실패 1건은 together9와 같은 매크로 포함 pptx(`keyframes.pptx`)의 형식 판별 거부다.

### 호환 계층 끔·켬 H1 545건과 회사 표본 13건(`DOCPARSE_ENGINE_HEADINGS`)

명령: 트리마다 `PYTHONPATH=<사본>/src:<사본>/tests/acceptance:<사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together10/measure_t10.py h1 off,on data/bench/together10/h1-<트리>.jsonl 3`과 같은 스크립트의 `c13`(작업자 2개). 트리 하나에 H1은 17분, 13건은 3분 걸렸다(10:48~12:47). `measure_t10.py`는 chunk10의 `measure10.py` 사본(together9 `measure8.py`에 agent-w 호출 모양 청크를 더한 것)에 두 값을 더했다. 하나는 `read_table_grid`가 docparse 로거에 남긴 WARNING이고, 다른 하나는 표 격자의 표 밖 글 가운데 빈칸 두 개가 이어진 요소 수다. 합계와 트리 쌍별로 바뀐 문서는 이 노드의 `compare_t10.py`(`c13-compare.out`, `h1-compare-trees.out`), 경로 청크가 바뀐 문서는 `path_docs.py`, 뒤집힘은 together9의 `inversions.py` 사본(`inversions-h1-0f77587.txt`, `inversions-c13-0f77587.txt`)으로 냈다. 출발 커밋 b38a675의 값(제목 5,775·6,561, 청크 7,282·7,358, 경로 청크 5,031·5,961, 13건 제목 889·959, 청크 1,041, 경로 청크 969)은 together9 기록과 같다.

| 값(H1 545건) | 출발(b38a675) 끔 / 켬 | 합친 커밋(0f77587) 끔 / 켬 |
|---|---|---|
| 오류 문서 | 0 / 0 | 0 / 0 |
| 제목 | 5,775 / 6,561 | 5,750 / 6,689 |
| 제목이 없는 문서 | 435 / 374 | 424 / 368 |
| 요소 / 절 경로가 있는 요소 | 49,573 / 32,003, 49,574 / 37,983 | 49,569 / 32,384, 49,570 / 37,599 |
| markdown 청크(상한 1,200): 경로 청크 / 청크 | 5,031 / 7,282(69.09%), 5,961 / 7,358(81.01%) | 7,526 / 9,539(78.90%), 8,523 / 9,906(86.04%) |
| agent-w 모양 청크(plain, 상한 1,177): 경로 청크 / 청크 | 5,129 / 7,434(68.99%), 6,091 / 7,513(81.07%) | 7,507 / 9,577(78.39%), 8,492 / 9,903(85.75%) |
| `read_table_grid`가 WARNING을 남긴 문서 | 264 / 264 | 0 / 0 |
| 표 격자 표 밖 글 가운데 빈칸 두 개가 이어진 요소 | 9,598 / 9,598 | 963 / 963 |
| 글자 보존 문서 | 543 / 543 | 540 / 540 |
| 켬에서 더한 엔진 제목 / 더한 문서 | - / 786 / 133 | - / 939 / 133 |
| 단계 뒤집힘 / 더한 제목 바로 다음이 같은 단계 제목 / 40자 넘게 더한 제목 | - / 0 / 64 / 18 | - / 0 / 144 / 17 |
| 켬에서 빠진 끔 제목이 있는 문서 | 0 | 0 |

| 값(회사 표본 13건) | 출발 끔 / 켬 | 합친 커밋 끔 / 켬 |
|---|---|---|
| 제목 | 889 / 959 | 884 / 959 |
| markdown 경로 청크 / 청크 | 969 / 1,041(93.08%), 986 / 1,050(93.90%) | 1,324 / 1,396(94.84%), 1,359 / 1,423(95.50%) |
| agent-w 모양 경로 청크 / 청크 | 993 / 1,068(92.98%), 1,010 / 1,077(93.78%) | 1,335 / 1,410(94.68%), 1,371 / 1,438(95.34%) |
| `read_table_grid` WARNING 문서 | 13 / 13 | 0 / 0 |
| 글자 보존 문서, 뒤집힘 | 13, - / 0 | 13, - / 0 |

글자 보존 문서가 543에서 540이 된 것은 text10의 장식 줄 빼기로 빠진 가로줄 문단 4개(3문서) 때문이다(text10 기록 「장식 줄로 빠진 문단」).

#### 바뀐 필드와 노드별 원인

트리를 하나씩 더하며 이웃 트리 사이에서 출력 repr 해시가 바뀐 문서를 셌다(H1 545건, 끔 / 켬).

| 단계 | 문서 출력 | 요소 절 경로 | 표 격자 | 청크(markdown / plain 800 / agent-w 모양) | 청크 수가 바뀐 문서 | 다른 필드 |
|---|---|---|---|---|---|---|
| chunk10 더함(b38a675 → 356330f) | 0 / 0 | 0 / 0 | 0 / 0 | 102·104·102 / 135·142·138 | 89 / 112 | 없음 |
| table10 더함(→ c8ea198) | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | `read_table_grid` WARNING 264문서에서 1건씩 → 0건 |
| text10 더함(→ 33d2e69) | 228 / 228 | 63 / 84 | 228 / 228 | 219·217·216 / 220·218·217 | 12 / 12 | 제목 글이 바뀐 문서 61 / 84(공백만), 장식 줄 요소 4개 빠짐 |
| head10 더함(→ 0f77587) | 37 / 37 | 37 / 35 | 24 / 24 | 37·36·36 / 37·36·36 | 27 / 20 | 제목 수·단계가 바뀐 문서 37 / 37 |
| 합계(b38a675 → 0f77587) | 232 / 232 | 79 / 96 | 230 / 230 | 234·232·231 / 237·237·234 | 101 / 120 | |

회사 표본 13건은 같은 차례로 chunk10이 청크 9문서(청크 수 9문서), table10이 WARNING 13문서, text10이 문서 출력 10문서(제목 글 6문서, 청크 수 1문서), head10이 문서 출력 2문서(d02·d04)를 바꿨다.

노드마다 자기 기록에서 잰 값과 맞댔다.

- 문서·표 격자·요소 절 경로: text10을 더한 트리의 출력은 text10 끝(3ed99ba)의 출력과, 합친 커밋의 출력은 head10 끝(a7e5eca)의 출력과 545건·13건, 끔·켬 모두 해시가 같다(head10 worktree의 `h1-3ed99ba.jsonl`·`h1-a7e5eca.jsonl`과 맞댐). 그래서 text10이 보인 「공백·장식 줄 밖 차이 0」과 head10이 센 제목 변화(늘어난 188개, 빠진 213개, d02 단계 일치 0 → 48)는 합친 커밋에서도 그대로다. chunk10과 table10은 이 세 출력을 바꾸지 않는다.
- 청크: head10 끝과 합친 커밋 사이의 청크 차이(끔 markdown 103문서, 청크 수 93문서)는 chunk10의 규칙에서만 온다. 이 차이가 청크 경계와 수만 옮기고 글은 그대로인지 보려고 문서마다 청크를 이은 글에서 공백을 걷고 비교했다(`chunk_join.py`, `join-compare.out`). 끔·켬, markdown·agent-w 모양 모두 545건에서 이은 글이 같고 오류는 0건이다. 그래서 head10 위에 얹은 chunk10은 청크 경계와 수, 청크마다의 경로·쪽만 바꾸고 글은 잃거나 더하지 않는다.
- WARNING: table10이 없앤 빈 `style` 경고는 H1 264문서·13건 13문서에서 한 건씩이었고, 합친 커밋에서 어느 문서도 `read_table_grid` WARNING을 남기지 않는다. 원본 기록을 찾지 못한 칸 경고는 출발 커밋에서도 0건이었다(table10 기록과 같음).

#### hwpx 175건과 오피스 88건의 호환 출력

head10의 `formats_dump.py` 사본에 청크(markdown 1,200, plain 800, agent-w 모양)와 `read_table_grid` 출력 해시를 더해, hwpx 175건(공개 말뭉치 46, parse-gold 입력 129)과 o-office의 docx·pptx·xlsx 88건을 끔·켬으로 읽었다(`formats-<트리>.jsonl`, `formats_compare.py`, `formats-compare.out`).

| 값 | 출발(b38a675) → chunk10(356330f) | chunk10 → 합친 커밋 |
|---|---|---|
| 요소 전체가 다른 문서 | 0 | 0 |
| 표 격자 출력이 다른 문서 | 0 | 0 |
| 청크가 다른 문서(오피스 / hwpx) | markdown 18 / 17, plain 19 / 17, agent-w 모양 18 / 17(끔·켬 같음) | 0 / 0 |
| 읽기 오류 | 암호 걸린 `password-12345.hwpx` 1건(세 트리 같음) | 같음 |

text10·head10 규칙은 hwp 5.0에만 쓰이고 table10은 출력을 바꾸지 않으므로, 이 형식들에서는 chunk10의 절 경계만 청크를 바꾼다. 끔 markdown 경로 청크는 오피스 7,467 / 8,287(90.10%) → 8,259 / 9,079(90.97%), hwpx 112 / 343(32.65%) → 188 / 419(44.87%)다. chunk10 기록은 hwp 5.0만 쟀으므로 이 값은 이 노드에서 처음 잰 것이다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_002_contract_signatures.py`·`test_req_cmp_001_compat_package.py` 등 `test_req_cmp_*`)은 (가) 전체 pytest 안에서 계약 JSON 변수를 주고 모두 통과했다. check_compat은 측정 사본에서 돌렸다(`data/bench/check-compat.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 together9 출력과 한 글자도 다르지 않다. 15개는 together4가 같은 표본에서 기록한 수이고 계약 시험의 허용 목록 안이다 |

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋에서 잰 값 | 근거 |
|---|---|---|---|
| chunk10 | H1 끔 markdown 청크 7,282 → 9,531, 경로 청크 7,280(76.38%), agent-w 모양 9,583 / 7,278, 13건 1,041 → 1,398 / 1,326, 켬 8,467 / 9,864 | chunk10 트리(356330f)에서 같은 값. 합친 커밋에서는 text10·head10이 더해져 위 표의 값이 된다 | `h1-compare-trees.out`, `c13-compare.out` |
| chunk10 | 청크 밖 출력(문서·표 격자·요소 절 경로) 545·13건 그대로 | 같음 | 위 「바뀐 필드」 |
| table10 | 출력 해시 그대로, `read_table_grid` WARNING 문서 264 → 0, 13 → 0 | 같음 | 위 「바뀐 필드」 |
| text10 | 13건·H1 공백·장식 줄 밖 차이 0, 빠진 장식 줄 H1 4개, 글자 보존 540 | 문서 출력이 text10 끝과 같음, 요소 4개 빠짐, 글자 보존 540 | 위 「바뀐 필드」 |
| head10 | 끔 제목 5,775 → 5,750, 켬 6,561 → 6,689, 13건 889 → 884, 경로 청크 69.15% → 72.28%·켬 81.17%, 뒤집힘 0, 제목 없는 문서 435 → 424 | 제목 수·제목 없는 문서·뒤집힘 같음. 경로 청크 비율은 chunk10과 합쳐 78.90%·86.04%(맞물림 2절) | `inversions-h1-0f77587.txt`, 맞물림 2절 |
| 세 노드 | 전체 pytest 2,911건(table10), 2,968건(head10) | 2,987건(합집합) | 맞물림 4절 |

## 공개 저장소 점검

`git diff b38a675..HEAD`의 추가 줄 전체(이 문서와 README 포함)와 `git log b38a675..HEAD`의 커밋 메시지를 측정용 스크립트 넷으로 검사했다(저장소에 넣지 않음). 회사 자료는 회사 대조 자료 폴더 다섯 곳(하위 폴더 포함)의 파일 15개다.

- `public_check.py`(together9 사본): 공백을 하나로 줄인 글에서 회사 자료와 32자 창이 같은 곳, 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 자료의 16진 커밋 값. html은 태그를 걷은 글도 본다.
- `public_check12.py`(이 노드): 회사 자료와 13자 창(한글 6자 이상)이 같은 한국어 구절, 회사 실패 단언의 문자열 값, 회사 시험 이름(`test_…`).
- `internal_names.py`(together9 사본): 회사 자료의 밑줄·점 식별자(8자 이상) 가운데 추가 줄과 커밋 메시지에 있고 b38a675 트리에 없던 것. 밑줄로 시작하는 비공개 이름(5자 이상)도 같은 방법으로 따로 셌다.

첫 검사(0f77587)에서 회사 양식의 자리 표시 줄 인용이 나왔다. 지휘자 결정(letter-50: 회사 양식의 자리 표시 문구는 짧아도 시험 글·문서에 두지 않는다)에 따라 고쳤다.

| 찾은 것 | 있던 곳 | 고친 커밋 |
|---|---|---|
| 일반 보고 양식의 「o」 머리 자리 표시 줄 두 꼴(물결표만 단 줄, 끝 표시가 붙은 줄) | `docs/mission/head10.md` 「o」 머리 절 | a9fb71c(같은 뜻을 서술로) |
| 가로줄 글자 하나 뒤에 물결표가 오는 짧은 기호 줄의 괄호 인용 | `docs/compat/mapping.md` 「문단 글 다듬기」 장식 줄 규칙 줄 | a9fb71c(괄호 인용만 뺌) |
| 같은 꼴의 시험 입력 두 개(가로줄 글자 하나 + 물결표, 빼기 + 띄운 물결표) | `tests/acceptance/test_req_cmp_004_paragraph_text.py`의 짧은 기호 줄 시험 | f30ab56(이름 가림 기호 꼴의 지은 글로, 규칙과 단언 구조 그대로) |

고친 뒤 HEAD에서 같은 꼴(기호 머리 + 물결표 줄, 띄운 물결표)을 `git grep`으로 다시 찾으니 문서·소스·시험·도구·목록·README에 0건이다. 물결표만 이은 자리 표시(`~~~~~`, 장식 줄로 보지 않는다는 시험의 매개변수 하나)는 기호와 물결표가 함께 있는 줄이 아니고 회사 자료에도 그 꼴이 없어 그대로 두었다.

고친 뒤 이 기록을 넣은 HEAD에서 다시 돌린 결과다(`data/bench/together10/public-check-head.json`, `public12-head.json`, `internal_names.py` 출력). 이 절의 표가 검사 이름과 명령을 적으므로 그 줄도 겹침으로 잡힌다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 겹친 줄 26줄, 회사 문장은 0곳이다. 겹친 조각은 이 저장소의 이름·명령·출력이다: 계약 JSON에 있는 시그니처(`chunk_document`, `extractor_for`의 인자, `extract_with_layout`의 반환 형, `Layout`의 필드), 계약에 있는 로거·모듈 이름 `docparse.extractors.hwp.extract`, 표준 라이브러리 호출 `importlib.metadata.version("docparse")`, 우리 명령(`uv sync --all-extras --python 3.12`, `tools/check_compat.py signatures --reference-json`)과 계약 시험 파일 이름, 호환 계층 청크 함수의 인자 목록. 나머지 세 줄은 공개 말뭉치 d02(rhwp 공개 표본 「2022년 국립국어원 업무계획」)의 제목 줄로, `docs/compat/mapping.md`와 `docs/mission/head10.md`가 인용한다. 인용한 다섯 줄이 그 문서를 읽은 글에 있음을 확인했다 |
| 12자 넘게 겹치는 한국어 구절 | 75곳, 회사 문장은 0곳이다. 공개 말뭉치 d02·d04 글(위와 같음, d04 「2024년 5월 월간 수출입 현황」은 문서 제목)과, 우리 문서·주석이 규칙과 결과를 서술한 일반 구절(「확인하지 못했다」, 「결함 0, 검사불가 0」, 「선 없는 행에서 푼 문단」, 「공백 묶음을 빈칸 하나로 접」, 「80자 미만 절은 다음 절 앞에」 등)이다. 회사 보고서가 같은 규칙을 같은 단어로 서술한 곳이 겹쳤고, 13자 넘게 이어진 곳은 규칙 서술(하한 규칙, 칸 줄 다듬기 규칙)과 d02 제목 줄이다 |
| 회사 실패 단언의 문자열 값 | 426곳이 걸렸고 값은 `text`·`tables`·`chunks`·`cells`·`before`·`after`·`title`·`READ`·`rows`·`html`, 공개 계약 이름(`docparse_version`, `parser_warnings`, `0.4.0`, `<div data-page="`), compatfix9가 적은 자기 시험 값(`1.0.0.dev0+docengine.0.0.1`)이다. 회사 양식 자리 표시 값은 고친 뒤 0곳이다 |
| 회사 시험 이름 | 0곳 |
| b38a675에 없다가 들어온 회사 자료 식별자 | `TableGrid.tables` 하나(계약 JSON의 공개 이름, table10 기록). 밑줄로 시작하는 회사 자료 비공개 이름은 0건이다 |
| 사내 경로(`backend/`로 시작) | 이 표의 검사 이름 한 줄 말고 0줄 |
| 사내 저장소 커밋 값 | 0줄. 회사 자료의 16진 값과 같은 값은 efa5ba2(8곳) 하나이고, 회사가 대조한 이 저장소의 공개 커밋이다 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개다 |
| 커밋 명의와 도구 크레딧 | 이번 범위 커밋(노드 커밋과 이 기록의 커밋 포함) 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- README 「지금 수준」의 호환 계층 문장을 합친 커밋의 값으로 고쳤다. 끔 경로 청크 7,280 / 9,531(76.38%)을 7,526 / 9,539(78.90%)로, 켬 제목 5,775 → 6,561을 5,750 → 6,689로, 켬 경로 청크 8,467 / 9,864(85.84%)를 8,523 / 9,906(86.04%)로 바꿨고, text10·head10·table10의 동작을 한 문장씩 더했다.
- chunk10의 절 경계는 hwpx·오피스 호환 청크에도 쓰인다. 오피스 88건 가운데 18건, hwpx 175건 가운데 17건의 청크가 바뀌고 청크 수가 는다(위 「hwpx 175건과 오피스 88건의 호환 출력」). 이 형식들의 docparse 청크와는 대조한 적이 없다.
- 맞물림 2절의 두 문서처럼, head10이 제목 없는 문서에 제목을 올리면 chunk10 하한 규칙으로 제목 앞의 짧은 머리 줄과 첫 본문이 한 청크가 되어 그 청크의 절 경로가 빈 값이 될 수 있다.
- 흔들리는 오피스 문서 `numfmt.pptx`와 `customIndexedColors.xlsx`는 이번에도 together9와 다른 값을 냈다. 엔진 코드는 바뀌지 않았다.

## 남은 것

- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. 이번 묶음이 겨냥한 실패(청크 7건, 표 기록·열린 변·경고 집계 7건, 문맥 수 1건, 양식 읽기·표시용 본문 11건, 제목 단계)가 회사 시험에서 풀렸는지는 확인하지 못했다. 확인할 항목은 `docs/compat/mapping.md` 「5차 대조 뒤 청크」, 「5차 대조 뒤 남은 항목」, 「문단 글 다듬기에서 확인할 것」, 「제목 단계와 번호 머리에서 확인할 것」에 있다.
- 성능(TH-51·53), big_file 단독 실행, 검토 화면 캡처, Python 3.13 전체 pytest는 이번 범위가 아니어서 다시 재지 않았다. 이번 묶음은 엔진·뷰어·검토 화면 코드를 바꾸지 않았다. 검토 화면의 청크 탭은 `docparse.chunk_document`를 부르므로 청크 경계가 chunk10 규칙으로 바뀐다(chunk10 기록).
- xlsx 격자 보기 표시 문자열(`docs/specs/night-d04/check_xlsx.py`)은 다시 재지 않았다.
- 측정 스크립트(together9의 `compare_bench.py`, `odl_run.py`, `md_fidelity.py`, `office_table.py`, `pq_compare.py`, `summary8.py`, `inversions.py`, `public_check.py`, `internal_names.py` 사본, chunk10의 `measure10.py`를 고친 `measure_t10.py`, head10의 `formats_dump.py`를 고친 사본, 이 노드가 새로 쓴 `compare_t10.py`·`path_docs.py`·`formats_compare.py`·`chunk_join.py`·`context_len.py`·`context15.py`·`public_check12.py`·`where12.py`)는 저장소에 넣지 않았다.
