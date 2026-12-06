# mission-15 table10 노드: agent-w 표 기록·열린 변·경고 집계

docparse 0.4.0 호환 계층(`src/docparse`)은 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층이다. 5차 회사 대조(2026-12-03, 공개 develop efa5ba2)에서 호환 계층에서만 실패한 agent-w 시험 37건 가운데 표를 읽는 시험은 9건이고, 이 노드는 그 가운데 compatfix9가 고친 1건(칸 글 들여쓰기)을 뺀 8건을 맡았다. 표 기록(agent-w가 표 격자를 읽어 저장하는 표·칸·집계 값) 시험 4건, 표 서식 시험 가운데 문맥 수 1건과 열린 변 1건, 경고 집계 2건이다.

회사가 2026-12-04에 보낸 추가 자료(남은 실패의 `>`·`E` 줄(pytest 실패 출력에서 `>`는 실패가 난 소스 줄, `E`는 오류와 단언 비교 내용을 보여 주는 줄이다), 양식 3종을 docparse와 호환 계층에서 읽은 JSON)로 실패마다 다른 필드를 확정했다. 회사 시험 코드와 양식 원본 hwp는 이 기계에 없어, 규칙마다 근거 수준(측정함·추론함)을 `docs/compat/mapping.md`에 적었다.

출발 커밋은 b38a675이고 새 커밋은 다음과 같다. 1d5e7b2와 검토 반영 세 커밋(9fb924a·f370498·ee92484)은 구조 변경이다.

| 커밋 | 내용 |
|---|---|
| 25787e2 | `cell_look_for`가 서식의 칸 글과 `text`가 다르면 `None`을 돌려준다(열린 변 1건) |
| 6148fbf | `read_table_grid`가 `HwpExtractor(visible_tables=False).extract_with_layout(path)`를 거친다(경고 집계 2건) |
| 9993a66 | `read_table_grid`·`read_hwp_view`가 `CellLook.style` 빈 값 경고를 남기지 않는다(표 기록 4건의 파서 경고 수) |
| aba21f9 | 문맥 수 차이의 원인을 mapping.md 확인 목록에 적었다(코드 변경 없음) |
| 1d5e7b2 | 새 시험 이름을 회사 시험 이름과 겹치지 않게 바꿨다 |
| 9fb924a | 추출기 바꿔 끼우기 시험의 칸 글을 지은 글로 바꿨다(단언과 규칙은 그대로) |
| f370498 | 추출기를 바꿔 끼운다는 서술을 독스트링·시험 주석에서 추론으로 적고, 시험 주석의 「표 기록 시험」을 「경고 집계 시험」으로 고쳤다 |
| ee92484 | 바뀐 독스트링을 함수 한 줄·모듈 두 줄 상한에 맞췄다 |

## 실패마다 다른 필드

추가 자료의 실패 단언 파일에서 다음을 확인했다. pytest의 dict 차이 표시는 한쪽이 열쇠 차례대로 정렬되어 있어 줄 대부분이 차례 차이다. 차례는 dict 비교에 영향이 없으므로 값이 다른 줄만 셌다.

| 실패(건수) | 다른 필드 | 원인 | 처리 |
|---|---|---|---|
| 표 기록, 정보 상자 하나뿐인 특수 양식(2: 직접 읽기와 서식 보기 경유) | 집계 값 가운데 파서 경고 수만 호환 1, docparse 0이다. 표·칸 목록, 다른 집계 값 11개, 정보 상자 수는 같다 | 호환 `read_table_grid`가 표 서식이 하나라도 있으면 `CellLook.style` 빈 값 경고 1건을 agent-w가 세는 로거에 남겼다 | 9993a66 |
| 표 기록, 입찰 공고 양식(2: 같은 두 경로) | 단언이 잘려(553줄 생략) 모두 보이지 않는다. 보이는 부분에서는 집계 값과 표 목록이 다르고, docparse 쪽 파서 경고 수는 0이다. 첫 표의 앞뒤 문맥은 같다 | 위와 같은 경고 1건(이 양식도 표가 있음)과, 아래 문맥 수의 공백 묶음이 겹친 것으로 본다(추론함). 칸 글 공백은 compatfix9가 고쳤다 | 9993a66, 공백 묶음은 text10 |
| 문맥 수 15 대 14(1) | 다섯째 표의 뒤 문맥 글 길이 하나(호환 15, docparse 14) | 아래 「문맥 수」 | 고치지 않음(text10) |
| 열린 변 `''` 대 `None`(1) | 서식의 칸 글이 다른 칸의 열린 변 값 | `cell_look_for`가 `text`를 쓰지 않았다 | 25787e2 |
| 경고 집계(2) | 값이 아니라 `FileNotFoundError` | 호환 `read_table_grid`가 없는 파일 이름을 받아 파일을 직접 열었다(측정함). 시험이 추출기 메서드를 바꿔 끼우고 docparse는 그 메서드를 거친다고 보았다(추론함, 아래 「경고 집계 시험의 추출기」) | 6148fbf |

## 표 기록의 파서 경고 수

agent-w는 표를 읽는 동안 로거 `docparse.extractors.hwp.extract`에 남은 경고 수를 표 기록의 파서 경고 수로 저장한다(1차 회사 리뷰). 호환 계층은 뜻을 모르거나 정본에 없어 빈 값으로 둔 칸을 알리려고 같은 로거에 「빈 값 칸」 WARNING을 남기는데, `read_table_grid`는 표 서식이 있으면 늘 `CellLook.style`(문단 모양) 경고를 1건 남겼다. 특수 양식의 표 기록이 이 한 건만 달랐으므로, 이 경고는 docparse 동작이 아니라 호환 계층이 넣은 것이라는 근거로 지휘자 승인을 받아 없앴다. agent-w는 `CellLook`에서 네 변만 읽으므로(3차 대조 부록 A 2.1) 빈 `style`이 agent-w 결과를 바꾸지는 않는다.

원본 칸·글자 모양 기록을 찾지 못한 칸·run이 있을 때 남기는 경고는 그대로 두었다. 지휘자 조건(근거가 없으면 그대로)을 따랐고, 회사 표본 13건과 H1 545건에서 이 경고가 나온 문서 수는 아래 「출력 비교」에 있다.

## 문맥 수

실패 단언은 agent-w 저장소 표본의 표 다섯 개마다 (앞 문맥 글 길이들, 뒤 문맥 글 길이들)을 비교한다. 다섯 개의 길이는 양식 추출 JSON에 있는 입찰 공고 양식의 문단 글 길이와 맞았고(첫 표의 앞 문맥 세 개와 뒤 문맥 하나가 글자 수까지 같다), 다섯째 표 뒤 문단은 호환 계층 글에서 첫 단어 뒤 빈칸이 둘이고 docparse 글에서 하나다. 그래서 「문맥」은 표 앞뒤 본문 문단이고 차이는 본문 공백 묶음이다. 앞뒤 빈칸만 다른 문단(둘째 표 앞 문단 등)은 길이가 같았으므로 agent-w가 문맥의 앞뒤 공백은 걷는 것으로 보인다(추론함).

본문 공백 묶음 규칙은 같은 묶음의 글 다듬기 노드(text10)가 맡으므로 이 노드는 고치지 않았고, text10에 이 문단이 `read_table_grid`의 본문 문단에서 온다는 것을 알렸다(mapping.md 「5차 대조 뒤 남은 항목」 3번).

## 열린 변

agent-w는 `cell_look_for(서식, 행, 열, 칸 글)`로 칸 서식을 찾고, 찾지 못하면 열린 변을 「모름」(`None`)으로, 네 변이 모두 있으면 `''`로 적는다(3차 대조 부록 A 2.1). 실패한 시험은 이름대로 서식의 칸 글이 칸 글과 다른 칸을 만들고 `None`을 기대한다. 호환 계층의 `cell_look_for`는 `text`를 쓰지 않아 서식을 돌려주었다. 25787e2는 서식의 `CellLook.text`가 `text`와 글자 그대로 같을 때만 서식을 돌려준다(추론함). 호환 계층의 `read_table_grid`는 칸 글을 그대로 `CellLook.text`에 넣으므로 자기 결과의 칸은 모두 찾는다(아래 「출력 비교」). docparse가 공백 등을 다듬어 비교하는지는 확인하지 못했다.

## 경고 집계 시험의 추출기

경고 집계 시험 2건의 traceback(예외가 난 지점까지 거친 호출을 적은 오류 추적 기록)은 agent-w 표 읽기가 없는 hwp 이름으로 `read_table_grid`를 부르고, 호환 계층의 `read_table_grid`가 그 파일을 직접 읽다가 `FileNotFoundError`로 끝났음을 보여 준다. docparse에서는 이 시험이 통과하므로 docparse `read_table_grid`는 파일을 열기 전에 시험이 바꿔 끼운 지점을 거친다고 보았다(추론함). 그 지점을 다음 근거로 `HwpExtractor.extract_with_layout`으로 추론했다. 회사 자료에는 경고 집계 시험의 코드가 없어 이 시험이 무엇을 바꿔 끼우는지는 직접 확인하지 못했다.

- 3차 대조 부록 A 2.5(docparse 소스): `read_table_grid`·`read_hwp_view`는 `visible_tables=False`인 hwp 추출기로 표를 읽는다.
- 계약 형: `extract_with_layout(path, *, document=None) -> (list[Element], Layout)`이고 `Layout.tables`는 `TableGrid.tables`와 같은 `dict[str, TableLook]`이다. 요소와 표 서식을 함께 내는 추출기 메서드는 이것뿐이다.
- 1차 회사 리뷰: `extract_with_layout`을 바꿔 끼운다고 적은 곳은 경고 집계 시험이 든 표 시험 파일이 아니라 agent-w의 다른 hwp 시험 파일이다. 표 시험 파일에 대해서는 `docparse.layout.Layout`을 가져온다고만 적었다. `Layout`은 계약에서 이 메서드의 반환 형으로만 쓰이므로, 경고 집계 시험도 같은 메서드를 바꿔 끼운다고 추론했다.

6148fbf는 `read_table_grid(path)`가 `HwpExtractor(image_dir=None, strict=False, visible_tables=False).extract_with_layout(path)`를 불러 그 결과로 `TableGrid`를 만들게 했다. 그 메서드는 `visible_tables=False`이고 `document`를 주지 않을 때 지금까지의 파일 격자(요소와 `Layout(tables=표 서식)`)를 낸다. `visible_tables=True`이거나 `document`를 주면 지금처럼 미완성 호출이다. `read_hwp_view`는 rea 서식(`build_rea_layout`이 만드는 쪽 배치 dict로, 서식 보기 HTML을 그리는 입력)과 표 격자를 파일 한 번 읽어 만들려고 이 메서드를 거치지 않는다. docparse가 추출기를 `extractor_for`로 만드는지, 바꿔 끼운 메서드의 경고가 agent-w 집계에 몇 건으로 잡히는지는 확인하지 못했다(mapping.md 같은 절 4번).

## 시험

새 시험은 고치기 전 코드에서 실패를 확인한 뒤 고쳤다. 출력은 `data/bench/table10/red-*.out`, `mutation-extract-with-layout.out`이다.

| 시험 | 고치기 전 | 고친 뒤 |
|---|---|---|
| `test_req_cmp_004_table_looks.py::test_cell_look_for_finds_every_grid_cell_by_its_own_text`(d01·법령 서식) | 통과(지키는 시험, 칸 글로 서식을 모두 찾음) | 통과 |
| `test_req_cmp_004_table_looks.py::test_cell_look_for_gives_no_look_for_another_cell_text`(d01·법령 서식) | 두 건 모두 단언 실패(다른 글로도 서식을 찾은 칸이 남음) | 통과 |
| `test_req_cmp_005_view_calls.py::test_read_table_grid_returns_what_the_grid_extractor_gives` | 단언 실패(바꿔 끼운 추출기 대신 d01 실제 격자가 나옴) | 통과 |
| `test_req_cmp_005_view_calls.py::test_read_table_grid_leaves_the_file_to_the_extractor` | `FileNotFoundError`(agent-w 실패와 같은 모양, 단언 실패가 아니라 변이로 확인) | 통과. 결과의 `tables`를 비우게 깨면 단언 실패 |
| `test_req_cmp_005_view_calls.py::test_file_grid_extractor_gives_the_grid_elements_and_their_table_looks` | `CompatGapError`(변이로 확인) | 통과. `Layout`을 비우게 깨면 단언 실패 |

기존 시험 두 곳의 기대값은 지휘자 승인을 받고 바꿨다(9993a66). 둘 다 `read_table_grid`가 경고 1건(`CellLook.style`)을 낸다는 단언을 정확히 0건이라는 단언으로 바꿨고, 고치기 전 코드에서 `1 == 0` 단언 실패를 확인했다.

- `test_req_cmp_004_table_looks.py`: `test_the_empty_field_warning_names_only_the_paragraph_style` → `test_read_table_grid_leaves_no_warning_for_the_empty_paragraph_style`(법령 서식, 모든 칸의 `style`이 `None`인 것도 함께 본다).
- `test_req_cmp_005_view_calls.py`: `test_table_grid_and_table_shapes_leave_one_empty_field_warning_each` → `test_table_grid_leaves_no_warning_and_table_shapes_leaves_one`(d01, `read_table_shapes` 절반은 그대로).

## 출력 비교

측정은 b38a675와 9993a66의 `git archive` 사본을 `PYTHONPATH` 앞에 두고 돌렸다(엔진 제목 선택지 끔, `DOCPARSE_ENGINE_HEADINGS` 없음). 스크립트는 이 노드의 `data/bench/table10/measure_t10.py`(together8 `measure8.py`의 문서 목록을 쓰고, 문서·표 격자·청크·plain 청크 repr의 SHA-256, `read_table_grid`가 추출 로거에 남긴 WARNING, 격자 칸 가운데 `cell_look_for(서식, 행, 열, 칸 글)`가 서식을 돌려주는 칸 수를 적음)와 `compare_t10.py`다.

| 값 | 13건 b38a675 / 9993a66 | H1 545건 b38a675 / 9993a66 |
|---|---|---|
| 측정 오류 | 0 / 0 | 0 / 0 |
| 해시가 다른 문서: 문서 / 표 격자 / 청크 / plain 청크 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
| `read_table_grid`가 추출 로거에 WARNING을 남긴 문서 | 13 / 0 | 264 / 0 |
| 그 가운데 `CellLook.style` 빈 값 경고 / 원본 기록을 찾지 못한 칸 경고 | 13 / 0 → 0 / 0 | 264 / 0 → 0 / 0 |
| 격자 칸 / 자기 칸 글로 `cell_look_for`가 서식을 찾은 칸 | 24,604 / 24,604 → 24,604 / 24,604 | 280,458 / 280,458 → 280,458 / 280,458 |

바뀐 필드는 `read_table_grid`·`read_hwp_view`가 추출 로거에 남기는 경고 수 하나다. 문서·표 격자(`TableGrid`의 repr, 요소와 표 서식 전부)·청크는 두 표본 모두 바이트로 같다(`c13-compare.out`, `h1-compare.out`). `cell_look_for`는 자기 결과의 칸을 모두 찾으므로 서식을 잃은 칸은 0이다. 원본 기록을 찾지 못한 칸 경고는 두 표본에서 한 번도 나오지 않았다.

## check_compat

9993a66에서 돌렸다(`data/bench/table10/check-*.out`). `tools`는 b38a675와 같다.

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names`(9993a66 사본) | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>`(9993a66 사본) | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 law_17649223, 작업 폴더가 9993a66과 같을 때 뽑음) | 표본 구조 차이 15, 비교하지 못한 항목 0. compatfix9의 d3e358d 출력과 한 글자도 다르지 않다 |

## 전체 확인

시험 환경 변수는 together9와 같고, 뷰어는 `npm ci && npm run build`로 만들었으며, 프로젝트 `data`의 하위 항목을 worktree `data/`에 기호 링크로 연결했다. 전체 pytest와 `test_req_cmp_*`는 aba21f9 작업 폴더(이 기록 문서와 mapping.md 한 단어만 커밋 전 변경)에서 돌렸다.

| 확인 | 결과 | 출력 |
|---|---|---|
| 전체 pytest(Python 3.12) | 통과 2,911, 실패 0, 건너뜀 0(2,372.81초, 0:39:32). 경고 1건은 시험 의존성(starlette 시험 클라이언트)의 사용 중단 안내다 | `data/bench/table10/pytest-full.out` |
| `test_req_cmp_*` | 통과 469, 실패 0 | `data/bench/table10/pytest-cmp.out` |
| `ruff check src tests tools`, `ruff format --check src tests tools` | 통과, 353개 파일 그대로 | `data/bench/table10/ruff-check.out`, `ruff-format.out` |
| `mypy src` | 150개 파일 문제 없음 | `data/bench/table10/mypy.out` |

측정 스크립트(`measure_t10.py`, `compare_t10.py`)와 측정 출력은 저장소에 넣지 않았다.

### 검토 반영 뒤 다시 확인

검토 반영 커밋은 코드 동작을 바꾸지 않았다(시험 칸 글, 주석, 독스트링). 출력은 `data/bench/table10/review/`에 있다.

| 확인 | 결과 | 출력 |
|---|---|---|
| 전체 pytest(ee92484 작업 폴더, 커밋 전 변경은 이 문서와 mapping.md뿐) | 통과 2,911, 실패 0, 건너뜀 0(2,037.18초, 0:33:57) | `pytest-full.out` |
| 바꾼 시험을 b38a675 사본으로 돌림 | 004·005 두 파일 32건 가운데 새 시험과 기대값을 바꾼 시험 7건 실패(`1 == 0` 둘, 다른 칸 글에도 서식을 찾음 둘, 다른 격자 하나, `FileNotFoundError`, `CompatGapError`), 칸 글을 바꾸기 전과 같은 모양 | `red-b38a675.out` |
| `ruff check`·`ruff format --check`(src tests tools), `mypy src` | 통과, 353개 파일 그대로, 150개 파일 문제 없음 | `ruff-check.out`, `ruff-format.out`, `mypy.out` |
| check_compat(f370498 사본) | names 통과 31·결함 0, signatures 통과 30·결함 0·검사불가 0, shapes 차이 15(9993a66 출력과 같음) | `check-*.out` |
| 공개 점검 | 회사 추가 자료와 12자 이상 겹치는 한국어 구절(한글 6자 이상인 12자 창)이 이 노드가 바꾼 파일에 0건이다. 실패 단언 값(공개 계약에 있는 ASCII 이름 제외)은 바꾼 파일에서 「docparse 0.4.0」·`parser_warnings`·「제목」·`<div data-page="`만 걸렸고 모두 출발 커밋에 이미 있던 공개 이름이나 일반 단어다. 회사 실패 단언에 있던 시험 칸 글 값은 트리 전체에서 0건이다 | `public-*.out`, 스크립트 `public_check.py` |

## 남은 것

- mapping.md 「5차 대조 뒤 남은 항목」 2번(`cell_look_for`가 글을 다듬어 비교하는지, 기본 출력 표 조각의 서식 열쇠), 3번(문맥의 공백 묶음, text10), 4번(docparse `read_table_grid`가 추출기를 만드는 방법, 바꿔 끼운 메서드의 경고 집계).
- 입찰 공고 양식의 표 기록 차이는 단언이 잘려 경고 수와 문맥 밖의 필드가 더 다른지 확인하지 못했다. 다음 대조에서 단언 전문이나 양쪽 표 기록 JSON을 받아 본다.
- 이 노드는 agent-w 시험을 돌리지 못했으므로 맡은 8건 가운데 몇 건이 실제로 풀렸는지는 확인하지 못했다. 이 노드의 변경만으로 풀릴 것으로 보는 것은 특수 양식 표 기록 2건, 열린 변 1건, 경고 집계 2건의 5건이다. 입찰 공고 양식 표 기록 2건과 문맥 수 1건은 text10의 공백 묶음 규칙도 있어야 풀릴 것으로 본다(추론함).
