# mission-2 together11 노드: 열한 번째 묶음을 합친 커밋의 시험·재측정

`mission/together11`은 b4ee674(열 번째 묶음까지 합치고 공개 저장소 점검까지 마친 커밋, 공개 develop 13f6dca와 같은 소스)에서 갈라진 브랜치다. 여기에 열한 번째 묶음의 노드 네 브랜치를 `git merge --no-ff`로 합쳤다. 네 노드는 모두 docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)만 바꿨고, docengine 엔진(`src/docengine`)은 바꾸지 않았다. 네 노드는 모두 2026-12-07 6차 회사 대조에서 호환 계층에서만 실패한 agent-w 시험 17건의 원인을 나눠 맡았다.

- form11(`docs/mission/form11.md`): hwp 5.0 표 칸 글도 낱자를 띄운 말을 붙인다(기존 시험 셋은 승인을 받아 바꿈). 표 격자 경로(`read_table_grid`·`read_hwp_view`·`HwpExtractor.extract_with_layout`)는 장식 줄을 다듬은 문단으로 남긴다. hwp 5.0에서 묶음 승격으로 올린 개조식 제목은 줄 머리 표지 글자를 `list_marker`로 남기고, 엔진 목록 정보가 없는 「o 」 머리 문단은 표지 「o」·단계 1이다.
- view11(`docs/mission/view11.md`): `build_rea_layout`·`read_hwp_view`가 쪽마다 docparse 모양 글 층(`<svg class="text-layer"`)을 `text_layer`에 넣고 `render_rea_page_html`이 그것을 그대로 둔다. 예전 서식은 `text_lines`로 그린다. `read_hwp_view`는 한 번 읽은 파일을 `document`로 넘겨 `extract_with_layout`으로 표 격자를 만든다.
- head11(`docs/mission/head11.md`): 제목이 하나도 없는 문서에서 제목처럼 읽히는 「1.」 줄이 첫머리 요약 문장 기호 항목도 닫는다. 올라간 항목 아래 하나뿐인 「o」·「ㅇ」 줄도 묶음 조건을 채우면 제목이 된다.
- chunk11(`docs/mission/chunk11.md`): 상한을 넘는 절만 그 안의 제목처럼 읽히는 「1.」·「가.」 번호 한 줄마다 하위 절로 나누고, 하위 절은 하한 80자로만 서로 붙인다. 판정 함수 `title_like_list_line`을 `_headings.py`에 더했다.

글 충돌은 마지막 chunk11을 합칠 때 두 파일에서 났다. 코드 파일 `src/docparse/_headings.py`는 form11·head11·chunk11 셋이 모두 바꿨지만 서로 다른 함수와 줄을 바꿔 자동으로 합쳐졌다(아래 「맞물림 정리」 1절). `src/docparse/assemble.py`(form11·view11)와 `docs/compat/mapping.md`의 앞 세 노드 변경도 자동으로 합쳐졌다. 합친 커밋 뒤에는 노드 검토에서 남은 사실 오류를 고친 커밋 하나와 이 기록을 더했다.

측정은 합친 커밋 59eacdc와 병합 커밋 셋을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 했다. bench는 문서마다 새 프로세스로 소스를 다시 읽으므로, 측정하는 동안 작업 폴더가 바뀌어도 결과에 섞이지 않게 하려는 것이다. 호환 계층의 노드별 원인은 병합 커밋을 하나씩 더한 트리 다섯 개(출발 값은 together10 출력)로 나눴다. 전체 pytest는 d2d41cb 작업 폴더에서 돌렸다. 측정 자료는 저장소에 넣지 않는 `data/bench/together11/`과 `data/bench/<측정 이름>/`에 있다.

## 병합

| 순서 | 브랜치 | 병합 커밋 | 충돌 |
|---|---|---|---|
| 1 | `mission/form11`(3a38a8a) | f52cbcc | 없음 |
| 2 | `mission/view11`(f388baa) | 4c35eec | 없음(`assemble.py`·`mapping.md` 자동 병합) |
| 3 | `mission/head11`(dc39aa2) | 300451c | 없음(`_headings.py`·`mapping.md`·README 자동 병합) |
| 4 | `mission/chunk11`(b726f0f) | 59eacdc | README 「지금 수준」 호환 계층 문단, `docs/compat/mapping.md` 이름 표의 `chunk_document`·`extractor_for`·`read_hwp_view` 세 줄 |

네 브랜치는 모두 b4ee674에서 갈라졌고, 네 끝 커밋이 모두 HEAD의 조상이다. 두 충돌은 이렇게 풀었다.

- 이름 표: 세 줄은 같은 표에서 이웃해 한 덩어리로 충돌했다. b4ee674와 맞대어 보면 `chunk_document` 줄은 chunk11만(확인 목록을 「상한을 넘는 절의 하위 절 규칙(출력에서 추론)」으로), `extractor_for`·`read_hwp_view` 줄은 view11만 바꿨다(`document`를 넘기는 경로). 각 줄을 바꾼 노드의 글로 살렸다.
- README: head11은 호환 제목 규칙 문장 둘과 H1 경로 청크 값을, chunk11은 하위 절 문장 하나와 H1 경로 청크 값을 바꿨다. 두 노드의 문장을 모두 넣고(chunk11 문장은 chunk10 문장 뒤), 값은 이 노드에서 잰 합친 커밋의 값으로 다시 썼다(아래 「범위 밖 영향」).
- 자동 병합한 파일은 노드마다 더한 줄이 합친 파일에 모두 남았는지 줄 단위로 셌다. `mapping.md`(form11 11줄, view11 36줄, head11 5줄, chunk11 4줄), `_headings.py`(form11 20줄, head11 24줄, chunk11 12줄), `_okf.py`(form11 23줄), `assemble.py`(form11 1줄, view11 19줄) 모두 빠진 줄이 0이다. README 두 줄은 한 줄로 합쳤으므로 원문 그대로는 남지 않는다.

## 맞물림 정리

### 1. head11 제목 규칙과 chunk11 하위 절 판정(`_headings.py`)

`_headings.py`는 세 노드가 모두 바꿨지만 바꾼 함수가 겹치지 않는다. head11은 묶음을 닫는 `_closed_from`과 승격 조건 `_promoted`(새 함수 `_lone_child_like`·`_lone_title_like`)를, form11은 올린 제목을 만드는 `_with_headings`(새 함수 `_marker_text`)를 바꿨고, chunk11은 새 공개 함수 `title_like_list_line`을 더했다. `title_like_list_line`이 쓰는 `_list_marker`·`_title_like`는 b4ee674와 합친 커밋에서 한 글자도 다르지 않다. 그래서 같은 줄을 넣으면 하위 절 머리인지의 판정은 chunk11 끝과 합친 커밋에서 같다.

두 규칙이 만나는 곳은 출력이다. chunk11은 상한을 넘는 절 안의 문단(`ElementKind.PARAGRAPH`)만 하위 절 머리로 보므로, head11이 같은 「1.」 줄을 먼저 제목으로 올리면 그 줄은 하위 절이 아니라 절을 연다. H1 545건 끔에서 chunk11을 b4ee674 위에 얹을 때와 form11·view11·head11을 합친 트리(300451c) 위에 얹을 때를 맞댔다(`chunk11-interplay.out`).

| 값(H1 545건 끔) | chunk11만(b4ee674 → 2c0e1c8) | 합친 트리 위(300451c → 59eacdc) |
|---|---|---|
| 청크가 바뀐 문서 | 58 | 51(모두 왼쪽 58건 안) |
| 청크 수가 바뀐 문서 | 54 | 47 |
| markdown 청크 | 9,539 → 9,830(+291) | 9,584 → 9,839(+255) |
| agent-w 모양 청크 | 9,577 → 9,853(+276) | 9,621 → 9,858(+237) |

markdown 청크 증가분의 차이 36개는 문서 열 건으로 모두 설명된다.

- 7건(+21): chunk11만 얹으면 청크가 바뀌고 합친 트리 위에서는 바뀌지 않는 문서다. 모두 제목이 하나도 없던 보도자료·지침 문서이고, head11의 e532e4c가 첫머리 요약 문장 줄 아래 「1.」 번호 줄을 제목으로 올린 문서다(제목 0개 → 2~10개). chunk11이 하위 절로 나누던 곳을 head11이 절로 나누므로, 합친 트리에서 청크 수는 chunk11만 얹었을 때와 같은 값에 이르고 늘어난 청크가 절 경로를 갖는다.
- 2건(+16): 두 규칙이 모두 바꾼 문서(`kr_156489570_196686770` +27 대 +13, `issue6929__148776468_search_ad_terms_press_release` +5 대 +3)다. head11이 올린 제목이 경계 일부를 먼저 낸다.
- 1건(−1): `issue6300__trade_report_forced_break_object`는 head11이 바꾸지 않았고 form11이 칸 글의 낱자 공백을 줄인 문서다. 줄어든 글 때문에 상한 안에 드는 범위가 달라져 chunk11이 단독일 때(+2)보다 하나 많은 청크(+3)를 낸다.

13건에서는 두 노드가 바꾼 문서가 겹치지 않는다(head11은 d02, chunk11은 d07·d08·d10·d11). chunk11 단계의 markdown 청크 증가는 단독일 때와 같은 +78(1,396 → 1,474 대 1,397 → 1,475), agent-w 모양은 +74로 같다. 출발 값보다 하나 많은 1,397은 form11이 d04에서 청크 하나를 더한 값이다.

chunk11 기록은 head11이 `_title_like`·`_list_marker`를 바꾸면 청크 경계가 함께 바뀐다고 적었다. 이번 묶음에서는 그 함수가 바뀌지 않았고, 영향은 위처럼 제목이 하위 절 머리를 앞서 가져가는 경로로만 나타났다.

### 2. form11 `list_marker`와 head11 승격·chunk11 머리 판정

form11은 묶음 승격으로 올린 제목에 줄 머리 표지 글자를 `list_marker`로 남기고, hwp 5.0 「o 」 머리 문단에 표지 「o」·단계 1을 준다. head11의 승격(`_list_levels`)은 요소 글에서 `_list_marker(text)`로 표지를 다시 읽고, chunk11의 하위 절 판정은 요소 종류와 글만 읽는다. 둘 다 요소의 `list_marker`·`list_level` 필드를 읽지 않으므로(`grep`으로 확인: `src/docparse`에서 이 필드를 읽는 곳은 없고 쓰는 곳은 `_okf.py`의 문단 생성과 `_headings.py`의 `_with_headings`뿐), form11의 필드 변경은 두 노드의 판정을 바꾸지 않는다.

필드 값에서는 맞물린다. head11만 있을 때는 올린 제목의 `list_marker`를 비웠고(head11 기록의 필드 비교에서 22문서 끔·켬 합 `list_marker` 차이 36개), 합친 커밋에서는 head11이 올린 제목도 form11 규칙대로 표지를 가진다. head11 단계(4c35eec → 300451c)에서 바뀐 21문서를 필드 단위로 덤프해 맞대면(form11의 `field_dump.py`·`field_compare.py` 사본, `fields-head11step.out`, 끔), `build_document`에서 문단 96개가 제목이 되고(1단계 49, 2단계 38, 3단계 9), 그 가운데 62개는 표지가 새로 생겼으며(「1.」~「7.」 49개, 「가.」~「라.」 13개), 34개는 원래 표지를 지키고 `list_level`만 비었다. 요소 글·쪽·기록 위치 같은 다른 필드의 차이는 0이다. `read_table_grid` 요소도 같은 꼴(제목 68개, 표지 생김 36개)이다.

특수 보고 양식에서는 두 노드가 함께 있어야 docparse와 같아진다. docparse는 「2.」 아래 하나뿐인 「o」 줄을 `list_marker` 「o」를 가진 2단계 제목으로 낸다. 6차 양식 구조 자료의 본문 문단으로 정본을 다시 만들어 맞대면(아래 「6차 양식 3종」), form11만 있으면 그 줄이 문단이라 3/5, head11까지 있으면 제목이 되고 form11의 표지가 붙어 5/5다.

### 3. form11 칸 낱자·장식 줄과 view11 보기 경로

view11의 글 층은 정본 요소 글과 글자 조각에서 줄 글을 자른다. form11의 낱자 붙이기는 OKF 칸 줄(`cell_lines`)과 표를 편 문단에서만 일어난다. 그래서 글 층은 원문에 그린 대로 낱자 사이 공백을 지니고, 표 격자와 `build_document`의 칸 글은 붙은 글을 가진다. 합친 커밋의 `read_hwp_view`·`render_rea_page_html`을 view11 끝(78405f5)과 같은 `measure_v11.py`로 쟀다(`view-compare.out`).

| 값 | 13건 | H1 545건 |
|---|---|---|
| view11 끝과 `text_layer`·글 층을 뺀 서식·글 층을 뺀 쪽 HTML·`text_lines`가 다른 문서 | 0 | 0 |
| view11 끝과 표 격자가 다른 문서 | 9 | 152 |
| 쪽 / 글 층 svg / `text_lines` / 글이 `text_lines`와 다른 `.ln` 줄 | 971 / 971 / 50,433 / 0 | 5,968 / 5,968 / 523,681 / 0 |
| `read_hwp_view` 표 격자가 같은 커밋 `read_table_grid`와 같은 문서 | 13/13 | 545/545 |
| `read_hwp_view` 중 WARNING이 남은 문서 | 0 | 0 |

표 격자가 view11 끝과 다른 문서 수는 출발 → 합친 커밋에서 `read_table_grid` 해시가 바뀐 문서 수(13건 9, H1 152)와 같다. view11이 `read_hwp_view`를 `_table_grid` 경로로 보냈으므로, form11의 칸 낱자 붙이기와 장식 줄 남기기가 `read_hwp_view` 표 격자에도 그대로 들어간다. docparse도 칸 글은 붙이고(6차 구조 자료의 `read_table_grid` 칸, form11이 측정함) 글 층은 그린 글자로 만든다고 보지만, docparse 글 층에서 띄운 낱자가 어떻게 나오는지는 자료가 없어 확인하지 못했다.

### 4. 시험 수집 목록

커밋마다 같은 환경 변수로 시험 수집 목록(`pytest --collect-only`)을 뽑아 b4ee674 목록(2,987건, together10과 같음)과 맞댔다(`data/bench/together11/collect/`). 합친 커밋이 더한 시험 56건은 form11 14건, view11 14건, head11 12건, chunk11 16건의 합집합과 같고, 빠진 2건도 노드에서 빠진 것의 합집합과 같다. form11의 칸 시험 하나(기대값과 이름을 바꿈, letter-80·92)와 view11의 빈 값 경고 매개변수 하나(letter-86)이며, 두 노드가 지휘자 승인을 받아 바꾼 것이다. 그래서 합친 커밋의 시험은 2,987 + 56 − 2 = 3,041건이다.

### 5. 6차 양식 3종(구조 자료로 다시 만든 입력)

6차 회사 자료의 양식 구조 자료(구역 차례의 문단 원문·스타일·문단 모양과 docparse 0.4.0 요소 전체·표 격자)로 정본을 다시 만들어, 노드들이 쓴 스크립트 사본(form11의 `forms_check.py`·`rebuild_forms.py`, chunk11의 `forms_chunks.py`·`forms_compat_full.py`)을 트리 다섯 개에서 돌렸다(`forms-*.out`, `rebuild-*-*.out`, `chunks-*.out`). 회사 글은 저장소에 옮기지 않는다.

| 값(docparse 대비 같은 수) | b4ee674 | +form11 | +view11 | +head11 | +chunk11(합친 커밋) |
|---|---|---|---|---|---|
| 일반 보고 양식 본문 문단(`reading_order`·`page` 밖 모든 필드) | 7/13 | 13/13 | 13/13 | 13/13 | 13/13 |
| 특수 보고 양식 본문 문단(같은 기준) | 1/5 | 3/5 | 3/5 | 5/5 | 5/5 |
| 입찰 공고 본문 문단(같은 기준) | 7/84 | 17/84 | 17/84 | 17/84 | 17/84 |
| 특수 보고 양식 머리 표 격자 칸 / 편 문단 | 5/8 / 1/4 | 8/8 / 4/4 | | | 8/8 / 4/4 |
| 입찰 공고 첫 표 앞 문맥 길이(docparse `[166,102,17]`) | `[4,166,17]` | | | | `[166,102,17]` |
| 입찰 공고 청크(docparse 16개) 첫머리 30자가 같은 청크 | 12 | 12 | 12 | 12 | 16 |
| 입찰 공고 호환 요소 추정 문서의 청크 수 | 13 | | | | 14 |

빈칸은 그 트리에서 돌리지 않은 값이다. `reading_order`·`page`는 정본을 다시 만들 때 글상자 문단을 빼고 쪽 정보 없이 만들어 생기는 차이라 세지 않았다(form11 기록과 같은 기준). 입찰 공고에서 남은 67개는 「가.」 꼴 번호 문단의 표지(41개)와 기호 줄 단계(`list_level` 64개), 끝 줄 하나의 제목 판정과 그 뒤 절 경로(5개)이고, form11 기록 「남은 것」의 항목이다. 청크 수 16 대 14는 chunk11 기록대로 상자 표를 푸는 요소 차이다. 회사 JSON의 호환 요소(13f6dca 출력, 글이 이미 공백 하나로 접혀 있음)에 칸 규칙을 덧씌운 대조는 특수 보고 양식 6/11로 출발 커밋과 같다. form11 기록의 9/11은 재구성 결과에서 미루어 본 값이다.

### 고친 것

합친 동작은 고친 것이 없다. 지휘자 회신(letter-131)으로 노드 검토에서 남은 권고 가운데 사실과 다른 여섯 곳만 d2d41cb에서 고쳤다. 문체만의 권고(번역투·어미·띄어쓰기)는 손대지 않았다.

| 곳 | 고친 내용 | 근거 |
|---|---|---|
| `tests/acceptance/test_req_cmp_004_chunk_sections.py`의 하한 시험 주석 | 하한 80자에 이르려면 목록 줄 「셋」이 아니라 「넷」을 이어야 하고 남는 줄은 「둘」이 아니라 「하나」다 | 시험의 도움 함수로 센 줄 길이 19·25·25·24·22자(셋이면 71자, 넷이면 96자). 단언과 기대값은 그대로다 |
| `docs/mission/chunk11.md` 청크 전후 표 | 비어 있던 13건 「청크를 이은 글이 같은 문서」 칸에 끔·켬 13/13 | 같은 `chunk_join.py`로 b4ee674와 2c0e1c8 사본을 이 노드에서 잼(`join-c13-*.jsonl`) |
| `docs/mission/chunk11.md` 자료 절 | 상한 1,177에 단위 「자」, OKF 문서 첫 풀이 | |
| `docs/mission/view11.md` 공개 점검 표 | 32자 겹침 16줄 → f388baa까지 17줄(한 줄은 그 행 자체) | 공개 점검 스크립트를 b4ee674..f388baa에 다시 돌림(`public-check-view11-f388baa.json`) |
| `docs/mission/view11.md` 끝선 표 | 「끔 출력」 첫 풀이 | |
| `docs/compat/mapping.md` 글 층 표 두 곳 | `data-band`가 위 끝과 높이를 빈칸으로 나눈 두 값임을 밝힘 | view11 구현(`_band`) |

## 측정 환경

| 항목 | 값 |
|---|---|
| 기계 | 개발 기계(AMD Ryzen 5 8600G, CPU 12개, 메모리 27GB, 리눅스 7.0). 다른 작업과 같이 쓴다. 기준 장비가 아니다 |
| 환경 | `uv sync --all-extras --python 3.12 --locked`(Python 3.12.16). `viewer`는 `npm ci && npm run build` |
| 측정 소스 | `git archive <트리> src corpus docs/spec tools tests`를 `data/bench/src-<트리>`에 풀었다. 트리는 59eacdc와 병합 커밋 f52cbcc·4c35eec·300451c, 양식 대조용 b4ee674다. 모든 bench·측정 스크립트를 `PYTHONPATH=<그 사본>/src`로 돌렸다(호환 계층 측정은 사본의 `tests/acceptance`와 `tests`도 앞세움). 러너가 사본의 `docengine`을 불렀음을 ODL 실행 기록의 `DOCENGINE` 줄로 확인했다. 출발 커밋 값은 src가 같은 together10의 0f77587 출력을 썼다 |
| rea-hwp | 0.2.22(공개 저장소 커밋 b81523f, together10과 같다) |
| 자료 | 주 checkout의 `data` 하위 항목을 이 worktree의 `data/`에 기호 링크로 이었다. 결과는 이 worktree의 실제 폴더 `data/bench`에만 썼다 |
| LibreOffice | Docker 이미지 `docengine-lo:26.2.6` |
| chromium | `DOCENGINE_CHROMIUM=<playwright chromium headless shell 1248>`. 코드와 뷰어 시험의 기본 경로는 1243인데, 이 기계에서 2026-12-07 21:52에 저장소 밖 다른 playwright 설치가 1243을 지웠다. 1248은 이 저장소 venv의 playwright 1.64.1이 고정한 판이다 |
| 임시 폴더 | 모든 시험·측정에 `TMPDIR=<worktree>/data/tmp`를 주었다 |
| 차례 | 시험과 측정을 대기열 스크립트(`data/bench/queue.sh`, `queue2.sh`)로 하나씩 돌렸다. 단계마다 가용 메모리가 6GB 이상이 될 때까지 기다렸고, 각 단계의 시작·끝 시각과 부하를 `data/bench/<이름>.start`·`.end`에 남겼다. 엔진 측정 시작 때 1분 부하는 1.0~2.1이었다 |

## 시험(c1)

시험 환경 변수는 together10과 같고 `DOCENGINE_CHROMIUM`을 더했다: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_TEST_LO_IMAGE=docengine-lo:26.2.6 DOCENGINE_TEST_LO_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' DOCPARSE_CONTRACT_JSON=<회사에서 받은 3차 추출 JSON, 저장소 밖> DOCENGINE_KATEX=<KaTeX 0.16.47의 katex.min.js> DOCENGINE_CHROMIUM=<chromium 1248> TMPDIR=<worktree>/data/tmp`.

| 검사 | 결과 | 명령 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX·chromium 있음) | 3,041 통과, 실패 0, 건너뜀 0(32분 39초) | `<위 변수> uv run --python 3.12 pytest -q -rs -p no:cacheprovider` |
| (나) 전체 pytest(말뭉치 없음) | 2,363 통과, 실패 0, 건너뜀 678(말뭉치 667, LibreOffice 8, 계약 JSON 2, KaTeX 1)(15분 7초) | `REA_HWP_CORPUS=<없는 폴더> DOCENGINE_CHROMIUM=<위와 같음> TMPDIR=<위와 같음> uv run --python 3.12 pytest -q -rs -p no:cacheprovider`(LibreOffice·계약 JSON·KaTeX 변수 없음) |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `REA_HWP_CORPUS=<말뭉치> DOCENGINE_CHROMIUM=<위와 같음> npm --prefix viewer run test:acceptance` |
| (다) ruff | `ruff check src tests tools` 통과, `ruff format --check src tests tools` 356개 파일 그대로 | `uv run ruff check src tests tools`, `uv run ruff format --check src tests tools` |
| (다) mypy | 150개 파일 문제 없음 | `uv run mypy src` |

- 위 결과는 d2d41cb 작업 폴더에서 돌렸다. d2d41cb는 합친 커밋 59eacdc와 `src`가 같고 `tests`는 주석 한 줄만 다르다(`git diff --stat 59eacdc d2d41cb -- src tests`).
- 59eacdc에서 처음 돌린 (가)는 3,004 통과, 실패 19, 건너뜀 18로 끝났고 (다) 뷰어 인수 시험은 20건 모두 실패했다. 실패 19건과 건너뜀 18건, 뷰어 실패 20건은 모두 chromium 실행 파일(1243)이 없다는 같은 사유였다(위 「측정 환경」). (나)도 그때 2,361 통과, 건너뜀 680(chromium 2건 포함)이었다. ruff·format·mypy는 그때도 통과했다. 출력은 `data/bench/pytest-a-312.out`, `pytest-b.out`, `viewer-acceptance.out`, `lint.out`이고, 다시 돌린 출력은 `pytest-a2-312.out`, `pytest-b2.out`, `viewer-acceptance2.out`, `lint2.out`이다.
- 시험 수는 맞물림 4절대로 네 노드의 시험을 모두 담는다. (나)의 말뭉치 건너뜀은 together10의 659건에서 667건으로 8건 늘었다. 이번 묶음이 더한 시험 가운데 말뭉치 문서를 읽는 시험이다. LibreOffice 8건, 계약 JSON 2건, KaTeX 1건은 together10과 같다.
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, together10에도 같은 경고가 있었다.
- 병합 직후 네 노드가 바꾼 시험 파일 여덟 개만 먼저 돌려 313건이 통과했다(`changed-tests-59eacdc.out`, chromium을 쓰지 않는 파일들).
## 재측정(c2)

이번 묶음은 엔진을 바꾸지 않았으므로(`git diff --stat b4ee674 59eacdc -- src`가 `src/docparse` 여섯 파일만 보임) 엔진 쪽 값(H1·오피스·ODL·md 본문 보존·parse-gold)은 together10과 같아야 한다.

### H1 548건(hwp5·hwpx)

명령: `REA_HWP_CORPUS=<말뭉치> DOCENGINE_CHROMIUM=<chromium 1248> uv run docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서 report.json> --out data/bench/h1-together11-59eacdc-r2`(22:45~23:07, 21분 24초, 시작 부하 1.51). OCR 모델 변수는 주지 않았다(together10과 같음).

| 척도 | together10(0f77587) | 이 노드 |
|---|---|---|
| 문서 통과 | 536/548 | 536/548(실패 12, 검사불가 0) |
| TH-01·10·11·13·14·15·42·44 | together10.md 표의 값 | 같음 |
| TH-18(뷰어 빌드 gzip 크기) | [1135, 5955] 통과 | 같음(아래) |

문서 548건의 채점 값, 결과 파일 548개(그리기 시간과 엔진 표시를 뺌), 잉크 값이 together10과 모두 같다(`data/bench/together11/h1-compare.out`: `score_diff 0`, `result_diff 0`, `ink_same True`). 임계값 판정(`report.json`의 `thresholds`)은 TH-18 하나만 달랐다. bench는 `viewer/dist`를 소스 패키지 기준 위치에서 찾는데, 측정 사본에는 뷰어 폴더를 풀지 않아 「빌드 산출물이 없다」로 측정하지 않았기 때문이다. 뷰어 소스는 b4ee674와 59eacdc 사이에 바뀌지 않았으므로(`git diff --stat b4ee674 59eacdc -- viewer`가 빈 출력), 사본의 `docengine.bench.report.measure_viewer_bundle`을 worktree의 `viewer/dist`(`npm ci && npm run build`로 만듦)에 따로 불렀다. 값은 [1135, 5955] 바이트로 together10과 같고 통과다(`th18-59eacdc.out`). big_file(16,384쪽)은 이 실행 안에서 그리기 79.2초였다(together10 78.8초, 결과 파일의 `render_seconds`).

### 오피스 정답 112건(TH-05·06·07·12)

명령: `REA_HWP_CORPUS=<이 worktree의 data 폴더> DOCENGINE_CHROMIUM=<chromium 1248> uv run docengine bench --corpus o-office --engine docengine --jobs 3 --out data/bench/office-together11-59eacdc`(23:07~23:24, 17분 12초, 시작 부하 2.14). `govuk__UKGT_1.27.docx`(1,867쪽)는 시간 상한에 걸리지 않고 그려졌으므로(203.0초) 단독 채점 없이 이 실행의 보고서를 그대로 썼다.

| 척도 | 몫 | together10(0f77587) | 이 노드 |
|---|---|---|---|
| 문서 통과 | 전체 | 85/112 | 85/112 |
| TH-05 | docx 무결 / 쪽 수 일치, doc 무결 / 쪽 수 일치 | 24/37 / 29/37, 11/12 / 12/12 | 같음 |
| TH-06 | pptx 무결 / ppt 무결 | 39/45 / 10/12 | 같음 |
| TH-07 | xlsx 인쇄 보기 무결 | 1/6 | 1/6 |
| TH-12 | docx 글자 원점 일치 / 쪽 나눔 일치 | 1,523,542/5,883,706 / 1,314/3,699 | 같음 |
| TH-12 | pptx 글자 원점 일치 | 124/1,391 | 128/1,391 |
| TH-12 | pptx 쪽 나눔 일치 | 46/61 | 46/61 |
| TH-10 | 글자 재현 | 5,399,285/5,486,854 | **5,399,277** |
| TH-11 | 글줄 재현 | 1,525,003/6,159,627 | 1,525,007 |
| TH-13 / TH-14 / TH-15 | | 96.9533 / 0.0138 / 49/49 | 같음 |
| TH-42 / TH-44 | | 5,399,712/5,419,955 / 618/929 | 5,399,716/5,419,970 / 같음 |

굵게 쓴 값은 together10보다 낮은 값이다. 척도 값은 `data/bench/together11/office-table.out`에 두 보고서를 나란히 뽑아 두었다.

문서 단위 대조(`office-vs-together10.out`): 채점 값이 다른 문서는 `numfmt.pptx`(`origin` 12 → 16/90, `order_recall` 50 → 42/76, `glyph_map` 0 → 4/15)와 `customIndexedColors.xlsx`(세부 기록의 recall 값만)이고, 결과 파일이 다른 문서는 이 둘과 `56644.xlsx`(쪽 글만 다르고 채점 값은 같음)다. 셋 모두 together10과 그 전 기록이 흔들리는 문서로 표시한 문서다. `numfmt.pptx`는 현재 날짜·시각 필드가 있어 LibreOffice 변환마다 글이 달라진다. 이번 묶음은 엔진 코드를 바꾸지 않았으므로 코드 차이로 보지 않는다. TH-10·11·12 pptx·42의 차이는 이 두 문서에서 왔다.

### ODL 200건(PDF)

명령: `ODL_CODE=<측정 사본> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run python data/bench/together11/odl_run.py run --out data/bench/odl-together11-59eacdc-r2`(변환 54.8초). 대기열 안의 첫 실행은 측정 사본에 `data` 링크가 없어 정답 markdown을 찾지 못하고 멈췄다. 링크를 더해 따로 다시 돌렸고, 그때 호환 계층 13건 측정이 함께 돌았다. `odl_run.py`는 together10이 쓴 측정 스크립트의 사본이고 저장소에 없다.

| 척도 | together10 | 이 노드 |
|---|---|---|
| 종합 | 0.904385 | 0.904385 |
| 표 TEDS / TEDS-S | 0.821198 / 0.830575 | 0.821198 / 0.830575 |
| NID | 0.946488 | 0.946488 |
| 제목 MHS | 0.810500 | 0.810500 |

문서 200건, 읽지 못함 0. 예측 markdown 200개가 together10과 바이트까지 같고(`diff -rq`), `odl.json`의 값도 변환 시간(52.5초 → 54.8초) 말고 모두 같다.

### md 본문 보존(REQ-PAR-033)

명령: `REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together11/md_fidelity.py data/bench/together11/md-bad-59eacdc.json data/bench/together11/chunk-paths-59eacdc.jsonl`(23:25~23:33, 8분 18초). together10의 `md_fidelity.py` 사본에서 측정 사본 경로 한 줄만 바꿨다.

비교한 글자 3,877,643, 누락 40, 초과(중복) 448, 불일치 문서 23, 청크(기본 설정) 10,349, 1,200자 초과·스키마 오류·상자 없는 청크 0, 절 경로가 채워진 청크 8,279(80.0%)로 together10과 같다. 문서별 누락·초과 기록 파일과 문서별 청크·절 경로 수 파일이 together10(`md-bad-0f77587.json`, `chunk-paths-0f77587.jsonl`)과 바이트까지 같다. 이 측정은 docengine 청크를 쓰므로 호환 계층 청크 변경(chunk11)이 닿지 않는다.

### 파싱 품질 parse-gold(PQ-01~05)

정답 입력 자료(받은 공개 문서)는 저장소에 넣지 않는다. 이 worktree의 `data/bench/parse-gold`를 실제 폴더로 만들고 `inputs`만 together7 worktree의 정답 입력 폴더를 기호 링크로 이었다. `uv run python tools/parse_gold build --root data`(28초)는 읽지 못한 문서 없이 정답을 썼다(`data/bench/gold-build.out`). 다시 쓴 `corpus/manifest/parse-gold.csv`는 합친 커밋과 바이트로 같았고(`git status`에 변경 없음), `tools/fetch_corpus.py --verify --bundle parse-gold --root data`는 일치 369, 불일치 0, 없음 0이었다(`data/bench/gold-verify.out`). 정답 JSON과 이미지 PNG 425개 파일의 SHA-256이 경로별로 together10과 모두 같다(`gold-together11.sha256`).

명령: `REA_HWP_CORPUS=<이 worktree의 data> DOCENGINE_OCR_MODEL_DIR=<OCR 모델 폴더> uv run docengine bench --corpus parse-gold --engine docengine --jobs 3 --out data/bench/pq-together11-59eacdc`(23:34~23:44, 10분 28초, 시작 부하 1.04).

together10과의 문서 단위 대조(`pq-compare.out`, together10의 `pq_compare.py` 사본): docx·pptx·xlsx·hwpx·이미지 다섯 형식과 이미지 두 묶음(`image:odl`·`image:ko`) 모두 형식별 값이 같고, 문서 369건의 채점 값(처리 시간 제외)이 모두 같다. hwpx PQ-01은 0.8778, PQ-02는 0.8281이다.

### 호환 계층 끔·켬 H1 545건과 회사 표본 13건(`DOCPARSE_ENGINE_HEADINGS`)

명령: 트리마다 `PYTHONPATH=<사본>/src:<사본>/tests/acceptance:<사본>/tests REA_HWP_CORPUS=<말뭉치> uv run python data/bench/together11/measure_t10.py h1 off,on data/bench/together11/h1-<트리>.jsonl 3`과 같은 스크립트의 `c13`(작업자 2개). 트리 하나에 H1은 17분, 13건은 3분 걸렸다(23:44~01:03). `measure_t10.py`는 together10의 측정 스크립트 사본이다. 트리는 합친 커밋 59eacdc와 병합 커밋 셋(f52cbcc, 4c35eec, 300451c)이다. 출발 값은 src가 b4ee674와 같은 together10의 0f77587 출력을 썼고(`git diff 0f77587 b4ee674 -- src`가 빈 출력), chunk11 단독 값은 chunk11 노드가 같은 스크립트로 잰 2c0e1c8 출력을 썼다. 합계와 트리 쌍별로 바뀐 문서는 `compare_t11.py`(together10 `compare_t10.py`에서 트리 목록만 바꿈, `c13-compare.out`, `h1-compare-trees.out`), 뒤집힘은 together9의 `inversions.py` 사본(`inversions-h1-59eacdc.txt`, `inversions-c13-59eacdc.txt`)으로 냈다.

| 값(H1 545건) | 출발(b4ee674) 끔 / 켬 | 합친 커밋(59eacdc) 끔 / 켬 |
|---|---|---|
| 오류 문서 | 0 / 0 | 0 / 0 |
| 제목 | 5,750 / 6,689 | 5,846 / 6,777 |
| 제목이 없는 문서 | 424 / 368 | 415 / 364 |
| 요소 / 절 경로가 있는 요소 | 49,569 / 32,384, 49,570 / 37,599 | 49,569 / 34,055, 49,570 / 38,062 |
| markdown 청크(상한 1,200): 경로 청크 / 청크 | 7,526 / 9,539(78.90%), 8,523 / 9,906(86.04%) | 7,923 / 9,839(80.53%), 8,740 / 10,106(86.48%) |
| agent-w 모양 청크(plain, 상한 1,177): 경로 청크 / 청크 | 7,507 / 9,577(78.39%), 8,492 / 9,903(85.75%) | 7,894 / 9,858(80.08%), 8,696 / 10,088(86.20%) |
| `read_table_grid`가 WARNING을 남긴 문서 | 0 / 0 | 0 / 0 |
| 표 격자 표 밖 글 가운데 빈칸 두 개가 이어진 요소 | 963 / 963 | 963 / 963 |
| 글자 보존 문서 | 540 / 540 | 540 / 540 |
| 켬에서 더한 엔진 제목 | - / 939 | - / 931 |
| 단계 뒤집힘 / 더한 제목 바로 다음이 같은 단계 제목 / 40자 넘게 더한 제목 | - / 0 / 144 / 17 | - / 0 / 145 / 16 |
| 켬에서 빠진 끔 제목이 있는 문서 | 0 | 0 |

| 값(회사 표본 13건) | 출발 끔 / 켬 | 합친 커밋 끔 / 켬 |
|---|---|---|
| 제목 | 884 / 959 | 885 / 960 |
| markdown 경로 청크 / 청크 | 1,324 / 1,396(94.84%), 1,359 / 1,423(95.50%) | 1,403 / 1,475(95.12%), 1,419 / 1,483(95.68%) |
| agent-w 모양 경로 청크 / 청크 | 1,335 / 1,410(94.68%), 1,371 / 1,438(95.34%) | 1,409 / 1,484(94.95%), 1,425 / 1,492(95.51%) |
| `read_table_grid` WARNING 문서 | 0 / 0 | 0 / 0 |
| 글자 보존 문서, 뒤집힘 | 13, - / 0 | 13, - / 0 |

켬에서 더한 엔진 제목이 939에서 931로 준 것은 head11 기록과 같은 까닭이다. 끔에서 새로 올라간 묶음 제목이 이미 엔진 제목이던 줄이라, 켬에서 엔진 제목이 아니라 묶음 제목으로 센다.

#### 바뀐 필드와 노드별 원인

트리를 하나씩 더하며 이웃 트리 사이에서 출력 repr 해시가 바뀐 문서를 셌다(H1 545건, 끔 / 켬).

| 단계 | 문서 출력 | 요소 절 경로 | 표 격자 | 청크(markdown·plain 800·agent-w 모양) | 청크 수가 바뀐 문서 | 다른 필드 |
|---|---|---|---|---|---|---|
| form11 더함(b4ee674 → f52cbcc) | 149 / 153 | 0 / 0 | 149 / 152 | 115·115·115 / 115·115·115 | 1 / 1 | 요소 글이 바뀐 문서 20 / 20(공백만, form11 기록), 표 격자 표 밖 글 3 / 3(장식 줄 4개) |
| view11 더함(→ 4c35eec) | 0 / 0 | 0 / 0 | 0 / 0 | 0·0·0 / 0·0·0 | 0 / 0 | 없음(보기 경로는 맞물림 3절) |
| head11 더함(→ 300451c) | 18 / 18 | 18 / 18 | 17 / 17 | 18·18·18 / 18·18·18 | 11 / 10 | 제목 수·단계가 바뀐 문서 18 / 18 |
| chunk11 더함(→ 59eacdc) | 0 / 0 | 0 / 0 | 0 / 0 | 51·51·51 / 35·37·35 | 47 / 29 | 없음 |
| 합계(b4ee674 → 59eacdc) | 155 / 158 | 18 / 18 | 152 / 154 | 134·134·134 / 130·130·130 | 55 / 39 | |

회사 표본 13건은 같은 차례로 form11이 문서 출력 8문서(d02·d04·d06·d07·d08·d10·d11·d12, 표 격자 9문서, 청크 7문서, 청크 수는 d04 하나), view11이 0문서, head11이 d02 하나(제목 884 → 885), chunk11이 청크 4문서(d07·d08·d10·d11)를 바꿨다.

노드마다 자기 기록에서 잰 값과 맞댔다.

- form11: 병합 트리 f52cbcc는 form11 끝(3a38a8a)과 같은 트리다. 이 단계의 값(13건 청크가 바뀐 문서 7, H1 115, 청크 수 +1, 표 격자 장식 줄 3문서)은 form11 기록의 필드 비교와 같다.
- view11: 끔 출력 0문서로 view11 기록과 같다. 보기 경로는 맞물림 3절에서 view11 끝 출력과 맞댔다.
- head11: form11·view11 위에서도 제목 5,750 → 5,846(켬 6,689 → 6,777), 제목 없는 문서 424 → 415(켬 368 → 364), 13건 884 → 885(d02), 바뀐 문서 18문서로 head11 기록과 같다. 경로 청크는 head11 기록의 7,743 / 9,583보다 하나씩 많은 7,744 / 9,584인데, form11이 d04(H1에도 든 공개 표본)에서 markdown 청크 하나를 더했기 때문이다(form11 단계 9,539 → 9,540). 바뀐 필드는 `kind`·`level`·`list_marker`·`list_level`·`section_path`뿐이다(맞물림 2절).
- chunk11: 13건 증가분은 단독과 같고 H1은 맞물림 1절대로 36개 적다. 청크를 이은 글(`chunk_join.py`, 공백 제외)은 합친 커밋과 chunk11 끝, 합친 커밋과 출발 커밋 사이에서 markdown 21건·agent-w 모양 1건이 다르고(`join-compare.out`), 모두 chunk11 밖 원인이다. markdown 21건 가운데 18건은 head11이 제목을 올려 markdown 글에 `#` 표지가 생긴 문서이고, 3건과 agent-w 모양 1건은 form11 기록이 밝힌 큰 표 머리 행이 되풀이되는 자리가 옮겨진 문서다. 그래서 chunk11은 합친 커밋에서도 청크 경계와 수, 청크마다의 경로·쪽만 바꾸고 글은 잃거나 더하지 않는다.

#### hwpx 175건과 오피스 88건의 호환 출력

together10의 `formats_dump.py` 사본(끔·켬 `build_document` 요소 전체, 청크 세 가지, `read_table_grid` 해시)으로 hwpx 175건(공개 말뭉치 46, parse-gold 입력 129)과 o-office의 docx·pptx·xlsx 88건을 합친 커밋에서 읽었다(`formats-59eacdc.jsonl`, `formats-compare.out`).

| 값 | 출발(0f77587 출력) → 합친 커밋 | chunk11 끝(2c0e1c8 출력) → 합친 커밋 |
|---|---|---|
| 요소·표 격자 출력이 다른 문서 | 0 | 0 |
| 청크가 다른 문서(hwpx / 오피스) | 9 / 2(끔·켬) | 0 / 0 |
| 읽기 오류 | 암호 걸린 `password-12345.hwpx` 1건(같은 오류) | 같음 |

합친 커밋의 hwpx·오피스 출력은 chunk11 끝과 바이트로 같다. form11·head11 규칙은 hwp 5.0에만 쓰이고 view11은 hwp 5.0 보기 경로만 바꾸므로, 이 형식들에서는 chunk11 하위 절 규칙만 청크를 바꾼다(chunk11 기록과 같은 hwpx 9건, docx 2건). 끔 markdown 경로 청크는 오피스 8,259 / 9,079(90.97%) → 8,263 / 9,085(90.95%), hwpx 188 / 419(44.87%) → 190 / 434(43.78%)이고, agent-w 모양은 오피스 9,213 → 9,219, hwpx 415 → 432로 chunk11 기록과 같다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_*`)은 (가) 전체 pytest 안에서 계약 JSON 변수를 주고 모두 통과했다. check_compat은 측정 사본에서 돌렸다(`data/bench/check-compat.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 view11 끝 사본의 출력(`shapes-878cd61.out`)과 한 줄도 다르지 않다. together10 출력과는 view11이 기록한 두 줄(`render_rea_page_html.tags`에 `tspan`이 생김, `render_rea_page_html.attributes`에 `data-band`·`data-end`가 생김)만 다르고, 15개는 계약 시험의 허용 목록 안이다 |

## 노드 값 재확인

| 노드 | 노드가 보고한 값 | 합친 커밋에서 잰 값 | 근거 |
|---|---|---|---|
| form11 | 머리 표 격자 칸 5/8 → 8/8, 편 문단 1/4 → 4/4, 재구성 본문 일반 7/13 → 13/13·특수 1/5 → 3/5, 첫 표 앞 문맥 `[166,102,17]` | 같음. 특수 보고 양식은 head11과 합쳐 5/5 | 맞물림 5절 |
| form11 | 청크가 바뀐 문서 13건 7·H1 115, 표 격자 장식 줄 H1 4개(3문서), hwpx·오피스 출력 그대로 | 같음 | 위 「바뀐 필드」 |
| view11 | 끔 출력 차이 0, 쪽 HTML 글 층 13건 971/971쪽·H1 5,968/5,968쪽, `text_lines`와 다른 줄 0, `read_hwp_view` WARNING 0 | 같음. 표 격자는 form11·head11 변경을 받는다 | 맞물림 3절 |
| head11 | 끔 제목 5,750 → 5,846, 켬 6,689 → 6,777, 13건 884 → 885, 제목 없는 문서 424 → 415, 뒤집힘 0, 더한 엔진 제목 931 | 같음. 경로 청크는 chunk11과 합쳐 80.53%·86.48% | 위 「바뀐 필드」, 맞물림 1절 |
| chunk11 | 13건 markdown 청크 1,396 → 1,474, H1 9,539 → 9,830, 입찰 공고 첫머리 16/16, hwpx 9건·docx 2건 청크 | 13건은 같은 증가(+78), H1은 +255(head11과 겹친 36개), 입찰 공고 16/16, hwpx·오피스 출력은 chunk11 끝과 바이트로 같음 | 맞물림 1·5절 |
| 네 노드 | 전체 pytest 3,000건(form11, view11), 2,999건(head11), 3,003건(chunk11) | 3,041건(합집합) | 맞물림 4절 |

## 공개 저장소 점검

`git diff b4ee674..HEAD`의 추가 줄 전체(이 문서와 README 포함)를 측정용 스크립트로 검사했다(저장소에 넣지 않음). 회사 자료는 회사 대조 자료 폴더 여섯 곳(2026-11-12부터 2026-12-07 회신까지, 하위 폴더 포함)의 파일 23개다. 커밋 메시지는 공개 저장소에 묶음 커밋 하나로 올리므로 판정 대상에서 뺐다.

- `public_check.py`(view11 사본에서 저장소 경로와 회사 자료 폴더 목록만 바꿈): 공백을 하나로 줄인 글에서 회사 자료와 32자 창이 같은 곳, 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 자료의 16진 커밋 값.
- `public_check12.py`(같은 사본): 회사 자료와 13자 창(한글 6자 이상)이 같은 한국어 구절, 회사 실패 단언의 문자열 값, 회사 시험 이름(`test_…`).
- `internal_names.py`(같은 사본에 밑줄로 시작하는 5자 이상 이름 검사를 더함): 회사 자료의 밑줄·점 식별자와 밑줄로 시작하는 비공개 이름 가운데 추가 줄에 있고 b4ee674 트리에 없던 것.
- `form_quotes.py`(chunk11 사본): 바뀐 문서·코드 23개 파일 전체의 「…」 인용 가운데 6차 양식 글과 같은 것. 인용 밖 짧은 이름을 보려고, 추가 줄의 한글 네 자 이상 단어 가운데 6차 양식 글에 있고 b4ee674 트리에 없던 것도 셌다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 31자 넘게 겹치는 문자열 | 파일 추가 줄에서 31줄(이 표가 겹친 조각을 인용한 줄 하나 포함), 회사 문장은 0곳이다. 겹친 조각은 이 저장소의 이름·출력·명령이다. 계약 이름과 시그니처(`docparse.render_rea.build_rea_layout`, `docparse.render_rea.render_rea_page_html`, `chunk_document`의 인자 조각, `extract_with_layout(path, *, document=None)`, `extractor_for`의 인자 목록), view11이 맞춘 글 층 출력 모양(`<text style="white-space:pre" class="ln" data-source-paragraph=`)과 그것을 내는 코드·시험, 계약에 있는 로거 이름, 표준 라이브러리 호출 `importlib.metadata.version("docparse")`, 우리 명령(`uv sync --all-extras --python 3.12`, `tools/check_compat.py signatures --reference-json`), 우리 코드 줄 두 개(`assemble.py`의 파일 읽기, `merge.py`의 함수 시그니처 조각)다. 나머지 세 줄은 공개 말뭉치 d02(rhwp 공개 표본 「2022년 국립국어원 업무계획」)의 「ㅇ」 줄로 `docs/compat/mapping.md`와 `docs/mission/head11.md`가 인용한다. 그 글이 d02를 읽은 제목에 있음을 확인했다 |
| 12자 넘게 겹치는 한국어 구절 | 34곳(이 표가 겹친 구절을 인용한 두 곳 포함), 회사 문장은 0곳이다. 공개 말뭉치 글(d02의 위 「ㅇ」 줄, d07 `kps-ai`의 「- 본 페이지 이하 여백 -」)과, 우리 문서가 규칙과 결과를 서술한 일반 구절(「확인하지 못했다」, 「결함 0, 검사불가 0」, 「비교하지 못한 항목 0」, 「선 없는 행에서 푼 문단」, 「공백 묶음을 빈칸 하나로 접」, 「절 경로가 채워진 청크」, 「호환 계층에서만 실패한」 등)이다. 대응표의 「이름을 HTML 해제해」·「그림 폴더의 파일 이름」 두 조각은 b4ee674에 이미 있던 문장이 view11이 같은 줄을 고치면서 다시 잡힌 것이다 |
| 회사 실패 단언의 문자열 값 | 파일 추가 줄에서 걸린 값은 필드 이름(`text`·`title`·`chunks`·`tables`·`cells`·`rows`·`before`·`after`·`html`·`READ`), 공개 계약 이름(`docparse_version`, `0.4.0`, `<div data-page="`), view11이 맞춘 글 층 머리 `<svg class="text-layer"`다. 회사 양식 이름 하나는 form11 동작 커밋 메시지(5ebee36)에만 있고 파일에는 없다(form11 기록에 적힌 커밋 메시지 인용) |
| 회사 시험 이름 | 0곳 |
| b4ee674에 없다가 들어온 회사 자료 식별자 / 밑줄로 시작하는 비공개 이름 | 0 / 0 |
| 6차 양식 글과 같은 「…」 인용, 양식 글에만 있는 새 단어 | 0 / 0 |
| 사내 경로(`backend/`로 시작) | 이 표의 검사 이름 한 줄 말고 0줄 |
| 사내 저장소 커밋 값 | 0줄 |
| docparse 소스 경로·줄 번호 | 0줄 |
| 이 기계 절대 경로 | 0줄 |
| 깊은 상대 경로 | 깊은 상대 경로 없음 |
| 받은 공개 자료 파일 | 저장소에 들어가지 않았다. 이번 범위에서 바이너리로 더한 파일은 0개다 |
| 커밋 명의와 도구 크레딧 | 이번 범위 커밋(노드 커밋과 이 기록의 커밋 포함) 모두 사용자 명의, 크레딧 줄 0 |

## 범위 밖 영향

- README 「지금 수준」의 측정 커밋·날짜와 기록 링크를 이 기록으로 바꾸고, 호환 계층 문장을 합친 커밋의 값으로 고쳤다. 끔 경로 청크 7,743 / 9,583(80.80%, head11 값)과 chunk11 값 7,702 / 9,830(78.35%)이 충돌했던 자리를 7,923 / 9,839(80.53%)로, 켬 경로 청크를 8,740 / 10,106(86.48%)으로 바꿨고, form11과 view11의 동작을 한 문장씩 더했다. 표의 엔진 값은 바뀌지 않았다.
- head11만 있을 때와 달리 합친 커밋에서는 head11이 올린 제목도 줄 머리 표지를 `list_marker`로 가진다(맞물림 2절). docparse가 올린 개조식 제목에 표지를 남긴다는 form11의 측정과 같은 방향이다.
- `read_hwp_view`의 표 격자는 form11의 칸 낱자 붙이기·장식 줄 남기기와 head11 제목을 받아, view11 끝보다 H1 152문서·13건 9문서에서 달라진다. 합친 커밋에서 `read_table_grid`와 545건·13건 모두 같다(맞물림 3절).
- head11이 제목 없는 문서에 올린 「1.」 줄 제목이 chunk11 하위 절 머리를 앞서 가져가, H1 7건에서 chunk11이 내던 청크 경계가 하위 절이 아니라 절 경계로 나온다. 청크 수는 같고 늘어난 청크가 절 경로를 갖는다(맞물림 1절).
- chunk11 하위 절 규칙은 hwpx·오피스 호환 청크에도 쓰여 hwpx 9건·docx 2건의 청크가 바뀐다(chunk11 기록과 같음). 이 형식들의 docparse 청크와는 대조한 적이 없다.
- 이 기계에서 playwright chromium 1243이 지워져, `DOCENGINE_CHROMIUM` 없이 돌리는 전체 pytest·뷰어 인수 시험·H1 bench(TH-14 잉크)는 다른 worktree에서도 실패하거나 건너뛴다. 코드의 기본 경로는 이 노드에서 바꾸지 않았다.
- 흔들리는 오피스 문서 `numfmt.pptx`와 `customIndexedColors.xlsx`는 이번에도 together10과 다른 값을 냈다. 엔진 코드는 바뀌지 않았다.

## 남은 것

- 회사 31건과 agent-w 시험은 이 저장소에서 돌릴 수 없다. 이번 묶음이 겨냥한 6차 대조 실패 17건(양식 글, 청크, 보기 경로, 제목 과다)이 회사 시험에서 풀렸는지는 확인하지 못했다. 확인할 항목은 `docs/compat/mapping.md`의 「개조식 들여쓰기」(이 기록 때의 절 이름은 「하위 목록 들여쓰기」), 「6차 대조 뒤 보기 경로」, 「5차 대조 뒤 청크」 3번, 「제목 단계와 번호 머리에서 확인할 것」 9·10번에 있다.
- 6차 양식 재구성에서 입찰 공고 본문 문단은 17/84만 docparse와 같다. 「가.」 꼴 번호 문단의 표지와 기호 줄 단계는 form11 기록 「남은 것」에 있고, 입찰 공고 청크 수 16 대 14는 상자 표를 푸는 요소 차이로 chunk11 기록에 있다.
- docparse 글 층에서 낱자를 띄운 칸 글이 어떻게 나오는지(맞물림 3절)는 자료가 없어 확인하지 못했다.
- 성능(TH-51·53), big_file 단독 실행, 검토 화면 캡처, Python 3.13 전체 pytest는 이번 범위가 아니어서 다시 재지 않았다. 이번 묶음은 엔진·뷰어·검토 화면 코드를 바꾸지 않았다. 검토 화면의 청크 탭은 `docparse.chunk_document`를 부르므로 청크 경계가 chunk11 규칙으로 바뀐다(chunk11 기록).
- xlsx 격자 보기 표시 문자열(`docs/specs/night-d04/check_xlsx.py`)은 다시 재지 않았다.
- 측정 스크립트(together10의 `measure_t10.py`·`compare_bench.py`·`odl_run.py`·`md_fidelity.py`·`office_table.py`·`pq_compare.py`·`summary8.py`·`inversions.py`·`path_docs.py`·`chunk_join.py`·`formats_dump.py` 사본, view11의 `measure_v11.py`와 공개 점검 스크립트 셋의 사본, form11의 `forms_check.py`·`rebuild_forms.py`·`field_dump.py`·`field_compare.py` 사본, chunk11의 `forms_chunks.py`·`forms_compat_full.py` 사본, 이 노드가 새로 쓴 `compare_t11.py`·`compare_view11.py`)는 저장소에 넣지 않았다.
