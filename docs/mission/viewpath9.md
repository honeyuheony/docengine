# mission-14 viewpath9 노드: agent-w 서식 보기 경로 실패 7건

회사 5차 대조(2026-12-03, 공개 develop efa5ba2와 docparse 0.4.0)에서 agent-w 시험 가운데 호환 계층에서만 실패하는 것이 37건 남았고, 그중 7건이 서식 보기 경로였다. 서식 보기는 agent-w가 저장해 둔 rea 서식(`build_rea_layout`이 만든 형식 2 dict)을 `render_rea_page_html`로 쪽 HTML로 바꿔 내는 경로다. 7건은 쪽 HTML에 `<div data-page="` 표지가 0개인 것 3건, 다른 형식 서식을 409로 거절하지 않은 것 1건, 다른 형식 rea 서식에서 옛 서식을 다시 만들라는 agent-w 쪽 처리로 이어지지 않은 것 3건이다.

agent-w 시험 코드는 받을 수 없으므로, 회사 대조 기록의 오류 문구·시험 이름·호출 위치와 계약 JSON으로 docparse 동작을 추론했다. 이 노드는 `src/docparse/render_rea.py`만 동작을 바꿨고 docengine 엔진과 `build_document`·`chunk_document`·`read_table_grid` 출력은 바꾸지 않았다. 출발 커밋은 51650cc이고, 동작 변경 커밋은 8edd432(쪽 표지)와 54425f5(다른 형식 서식 거절)다. 측정 자료는 저장소에 넣지 않는 `data/bench/viewpath9/`에 있다.

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1: 회사 5차 대조의 서식 보기 경로 실패 7건(쪽 HTML에 `<div data-page="` 표지가 빠진 경우 3건, 저장된 서식이 다른 형식일 때 거절하지 않던 경우 4건)마다 docparse 0.4.0 동작을 계약 JSON·3차 보고서·mapping.md로 근거를 대고 구현하며, 근거가 추론이면 회사 확인 목록에 적는다 | 쪽 div가 `<div data-page="N"`으로 시작한다. 저장된 서식의 `format`이 2가 아니면 `render_rea_page_html`이 `VersionMismatchError`를 낸다. 근거 수준은 아래 표에 나눠 적었고, 추론한 네 가지를 `docs/compat/mapping.md` 「5차 대조 뒤 서식 보기 경로」에 적었다. 회사 시험에서 7건이 통과하는지는 확인하지 못했다 | 아래 「근거」, `docs/compat/mapping.md` 「rea 서식 형식 2」·「5차 대조 뒤 서식 보기 경로」 |
| c2: 고친 동작마다 그것 없이는 실패하는 시험이 있고, 끔 기본 출력(build_document·chunk_document·read_table_grid)이 efa5ba2와 바이트로 같으며 계약 시험·check_compat이 결함 0이다 | 새 시험 5건 가운데 4건은 고치기 전 코드에서 단언 실패였고, 나머지 1건(옛 판 서식)은 판 비교를 일부러 넣으면 실패한다. 끔 출력 해시 네 가지가 회사 표본 13/13건, H1 545/545건 together8(ee367f3, efa5ba2와 같은 소스)과 같다. check_compat names 통과 31·결함 0, signatures 통과 30·결함 0·검사불가 0이다 | 아래 「시험」「끔 출력」「계약 시험과 check_compat」 |

## 근거

| 고친 동작 | 근거 | 근거 수준 |
|---|---|---|
| 쪽 div의 첫 속성을 `data-page`로 둔다 | 5차 대조가 시험 오류 문구로 분류한 실패가 「`<div data-page="` 0개」다. 호환 계층의 쪽 div는 `<div class="page" data-page="1" …>`이어서 이 부분 문자열이 없었다. 3차 대조 부록 A 2.3은 docparse가 쪽 div에 `style`을 붙인다고 적었고, 계약 JSON 표본 출력의 `render_rea_page_html` 속성 목록에 `data-page`가 있다 | 부분 문자열은 회사 시험 결과로 확인함. 속성 차례 가운데 `data-page`가 처음이라는 것만 확인함 |
| `class="page"`를 지우지 않고 `data-page` 뒤에 둔다 | docparse 쪽 div에 `class`가 있는지 알 수 없다. 계약 속성 목록의 `class`는 글 층 SVG에도 쓰이므로 쪽 div의 근거가 되지 않는다 | 추론(그대로 둠) |
| 저장된 서식의 `format`이 `REA_LAYOUT_FORMAT`과 다르면 `VersionMismatchError`를 낸다 | 1차 대조 검토 표가 agent-w 서식 보기 코드에서 `render_rea_page_html` 호출 바로 다음 줄이 `except VersionMismatchError`라고 적었다. 1차 대조의 실패 시험 이름에 「다른 형식의 서식은 충돌로 거절한다」가 있다. 계약 JSON의 render_rea 이름 가운데 서식 형식 값을 아는 공개 이름은 `REA_LAYOUT_FORMAT`뿐이다(`module_all`에는 `ReaPage`·`render_rea_pages`도 있으나 호환 계층은 `build_rea_layout`·`render_rea_page_html`·`REA_LAYOUT_FORMAT`만 구현했다). 호환 계층이 이 오류를 내지 않아 agent-w가 409 응답이나 옛 서식을 다시 만들라는 처리로 바꿀 오류가 없었다 | 오류 이름과 호출 위치는 회사 기록으로 확인함. 이 함수가 `format`을 비교해서 낸다는 것은 추론함 |
| `docparse_version`은 비교하지 않는다 | 1차 대조의 실패 시험 이름에 「예전 docparse가 만든 서식도 그대로 낸다」가 있다. 호환 계층의 `docparse_version`은 `1.0.0.dev0+docengine.<판>`이라 판을 비교하면 이 시험이 깨진다 | 추론함 |
| 비교는 `!=`이고 `format` 키가 없으면 받아들인다. `found`는 서식의 `format` 값, `minimum`은 `"2"`다 | 계약 시그니처는 `VersionMismatchError(found, minimum: str)`뿐이다. `format` 키가 없는 서식은 기존 시험(`render_rea_page_html({"pages": []})`)이 받아들이는 동작이라 그대로 두었다 | 추론함, 회사 확인 목록 1·2번 |

3차 보고서에는 409 응답이나 옛 서식을 다시 만들라는 agent-w 쪽 처리, 옛 판 서식에 관한 docparse 쪽 설명이 없다. 5차 보고서도 실패 수만 적었다. 회사에 실패 단언 전문을 따로 요청 중이므로, 받으면 `docs/compat/mapping.md` 「5차 대조 뒤 서식 보기 경로」 1~4번을 닫는다.

## 시험

새 시험 파일 `tests/acceptance/test_req_cmp_005_rea_page_html.py`에 5건을 넣었다. 기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.

| 시험 | 확인하는 동작 | 고치기 전 |
|---|---|---|
| `test_each_page_html_opens_with_a_div_whose_first_attribute_is_its_page_number` | 두 쪽 서식의 쪽 HTML이 `<div data-page="1"`·`<div data-page="2"`로 시작하고 표지가 모두 2개다 | 단언 실패(`'<div class="page" ' != '<div data-page="1"'`) |
| `test_page_marks_of_a_built_layout_count_its_pages`(말뭉치) | d01로 만든 서식의 쪽 HTML에서 표지 번호가 1부터 쪽 수까지다 | 단언 실패(`[] == ['1']`) |
| `test_version_mismatch_for_other_layout_format[1]`·`[3]` | `format`이 1·3인 서식에 `VersionMismatchError`가 나고 `found`가 그 값이다 | 단언 실패(`DID NOT RAISE VersionMismatchError`) 2건 |
| `test_older_compat_layout_still_renders_pages` | `docparse_version`이 `0.3.0`인 형식 2 서식은 쪽 HTML로 낸다 | 통과. 판 문자열도 비교하도록 일부러 바꾸면 이 시험과 말뭉치 시험이 실패하고(2 failed), 되돌리면 통과한다 |

## 끔 출력

together8의 측정 스크립트(`measure8.py` 사본)를 `git archive 54425f5` 사본과 `PYTHONPATH`로 돌려, 문서마다 끔 출력의 `build_document`·`chunk_document`(기본·plain)·`read_table_grid` repr sha256 네 가지를 together8의 ee367f3 측정과 비교했다. ee367f3에서 51650cc까지 `src`·`tests`의 변경은 없다(`git diff --stat ee367f3 51650cc -- src tests`가 빈 출력). 회사가 대조한 공개 develop efa5ba2는 이 소스를 올린 커밋이다.

- 회사 표본 13건: 13건 모두 같다(`data/bench/viewpath9/c13-vs-ee367f3.txt`의 「다름 0건」).
- H1 545건: 545건 모두 같다(`data/bench/viewpath9/h1-vs-ee367f3.txt`의 「다름 0건」, 해시가 빠진 문서 0건). 측정은 작업자 3개로 했다.

## 계약 시험과 check_compat

- `tools/check_compat.py names`: 통과 31, 결함 0. `signatures --reference-json <계약 JSON>`: 통과 30, 결함 0, 검사불가 0(`data/bench/viewpath9/check-compat.out`).
- `shapes`: 공개 말뭉치 `public/law_17649223.hwp`로 뽑은 추출 JSON에서 차이 15개다. 바로 앞 커밋 51650cc 사본으로 같은 표본을 뽑은 결과와 출력이 한 글자도 다르지 않다(`diff` 빈 출력, `shapes.out`·`shapes-51650cc.out`). 회사가 적은 13개와의 차이는 회사가 쓴 법령 서식 표본과 이 표본이 달라서 생긴다. `render_rea_page_html`의 속성·태그 집합도 바뀌지 않았다.
- 계약 시험 묶음(`tests/acceptance/test_req_cmp_00*.py`, 계약 JSON 변수 포함): 446 통과, 실패 0, 건너뜀 0(12분 4초, `data/bench/viewpath9/pytest-cmp.out`). agent-w 호출 모양 시험(`test_req_cmp_005_agentw_call_shapes.py`)이 이 묶음에 들어 있다.
- 전체 pytest: 54425f5 작업 폴더에서 Python 3.12, 말뭉치·LibreOffice·계약 JSON·KaTeX 변수를 주고 `uv run --python 3.12 pytest -q -rs -p no:cacheprovider`로 2,888 통과, 실패 0, 건너뜀 0(33분 46초, `data/bench/viewpath9/pytest-full.out`). together8의 2,883건에 새 시험 5건이 더해진 수다. 뷰어는 `npm ci && npm run build`로 먼저 빌드했다.
- ruff check·ruff format --check·mypy: `ruff check src tests tools` 통과, `ruff format --check src tests tools` 353개 파일 그대로, `mypy src` 150개 파일 문제 없음(`data/bench/viewpath9/lint.out`).

## 범위 밖 영향

- 이번 변경은 `render_rea_page_html`에만 닿는다. docengine 자체 검토 화면은 이 함수를 쓰지 않는다. 검토 화면 시험의 `.page[data-page=…]` 선택자는 docengine 뷰어의 것이다.
- `format` 키가 2가 아닌 서식을 넘기던 호출은 이제 `VersionMismatchError`로 멈춘다. 저장소 안에서 그런 호출은 새 시험뿐이다.

## 확인하지 못한 것

- 고친 뒤 agent-w 시험에서 서식 보기 7건이 통과하는지. agent-w 시험은 회사에서만 돌 수 있다.
- `docs/compat/mapping.md` 「5차 대조 뒤 서식 보기 경로」 1~4번(비교 방식, 오류 인자 값, 쪽 div 속성 구성, 시험이 만드는 다른 형식 서식의 값).
