# mission-15 chunk10 노드: 호환 청크의 양식 머리말 제외, 절 경계, 쪽 범위

docparse 0.4.0 호환 계층(`src/docparse`, 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층)의 `chunk_document`를 고쳤다. 5차 대조(2026-12-03)에서 agent-w 시험이 호환 계층에서만 실패한 원인 가운데 청크에 관한 세 가지를 다뤘다. 출발 커밋은 b38a675다. 코드·시험 커밋은 아래 여섯이며, 이 기록·대응표·README는 따로 커밋했다. 197c2ae와 adec787은 검토 의견을 반영한 커밋이다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 099e1d4 | 구조 변경 | 청크 변환을 요소마다 docengine 요소 목록을 내는 함수로 나눴다. `_canonical(요소 목록)`의 시그니처와 결과는 그대로다 |
| c6a3e59 | 동작 변경 | 절마다 청크를 끊고 80자 미만 절만 이웃 절에 붙이며, `in_metadata` 요소를 청크에서 뺀다. 청크 절 경로와 쪽은 그 청크에 든 요소에서 센다 |
| 58f70ef | 구조 변경 | 새 시험의 요소 글에서 회사 시험 양식 문구를 빼고 지은 글로 바꿨다. 단언 구조와 길이 조건은 그대로다 |
| 57dd859 | 구조 변경 | 새 시험의 상한 주석에서 agent-w 설정 이름을 빼고 서술로 적었다 |
| 197c2ae | 동작 변경 | markdown `#` 수를 정하는 제목 단계에서 `in_metadata` 제목을 뺐다 |
| adec787 | 구조 변경 | 청크 독스트링과 주석을 완결된 문장으로 고쳤다. 코드와 단언은 그대로다 |

측정 자료와 스크립트는 저장소에 넣지 않는 `data/bench/chunk10/`에 있다. 회사 자료(5차 추가 자료의 forms JSON, 3차 대조 보고서)는 저장소 밖에서 읽기만 했다.

## 세 원인과 근거

| 원인 | 근거 | 근거 수준 | 처리 |
|---|---|---|---|
| 양식 머리말이 청크에 남음(agent-w 시험 3건) | 회사 회신(docparse 0.3.2부터 `in_metadata` 요소를 청크에서 뺀다), forms JSON의 특수 양식을 양식 읽기로 읽은 청크에 머리말 줄이 없음. forms JSON의 `build_document` 요소는 docparse·호환 모두 `in_metadata`가 전부 거짓이므로, 표시는 agent-w가 `dataclasses.replace`로 한다 | 회신과 출력 | 맞춤 |
| 짧은 절이 앞 청크에 합쳐짐(agent-w 시험 2건) | 3차 대조 부록의 청크 하한 규칙(80자 미만 절은 다음 절 앞에, 다음 절이 없으면 앞 절 뒤에 붙이고, 붙일 때마다 처음부터 다시 본다), forms JSON의 입찰 공고 청크(docparse 16개는 절 「1.」~「10.」마다 끊기고, 본문 없는 제목 「3.」만 「4.」에 붙음) | 규칙은 소스를 읽은 보고, 출력으로 확인 | 맞춤. 상한을 넘는 절 안에서 자르는 곳은 모름 |
| 참고 문서 쪽 수 9(docparse 4, agent-w 시험 2건) | 호환 청크의 쪽 범위는 고치기 전에도 그 청크 요소 쪽의 최솟값·최댓값이었다. 「모든 청크가 `page_end = page_start + 1`」은 고치기 전 청크가 대개 쪽 경계 하나를 걸쳤기 때문이고, 요소 쪽이 1~9쪽으로 이어지므로 청크 쪽 끝의 최댓값이 9다(agent-w의 서식 보기 시험도 이 양식을 9쪽으로 본다). docparse의 4는 한 쪽에 다 들어가지 않을 수 있는 표를 처음 만나면 그 표와 뒤 요소 모두에 쪽을 두지 않는 동작(3차 대조 부록의 쪽 규칙) 때문이다 | 규칙은 소스를 읽은 보고, forms JSON 요소 쪽이 표 뒤부터 비어 있음 | 맞추지 않음(아래 「쪽 범위」) |

## 바꾼 동작

- 글이 있는 제목 요소마다 절을 새로 열고, 절마다 docengine `chunk`를 따로 부른다. 상한 안에 들어가도 이웃 절과 합치지 않는다.
- 요청한 `text_style`로 찍은 글이 80자보다 짧은 절은 다음 절 앞에 붙이고, 다음 절이 없으면 앞 절 뒤에 붙인다. 붙인 절끼리는 이음매에서 둘을 이어도 상한 안이면 한 청크로 잇는다.
- 상한을 넘는 절은 그 절 안에서만 docengine 규칙으로 나눈다(고치기 전과 같은 규칙).
- 청크 절 경로는 청크에 든 첫 비제목 요소의 `section_path`이고, 제목만 든 청크는 마지막 제목의 경로에 그 제목을 더한 값이다(forms JSON 세 양식에서 추론).
- `in_metadata`가 참인 요소는 어느 절에도 넣지 않는다.
- `page_start`·`page_end`·`reading_order_start`·`reading_order_end`는 그 청크에 든 요소에서 센다. 쪽을 모르는 요소가 섞이면 쪽은 `None`이다(고치기 전과 같은 규칙).
- docengine md는 문서 안 제목 단계의 순위로 `#` 수를 정한다. 절마다 따로 그리면 제목이 하나뿐이라 모두 `#` 하나가 되므로, 문서의 제목 단계를 글 없는 제목 요소로 절마다 함께 넘겨 `#` 수를 문서 전체로 그린 것과 같게 했다. 글 없는 제목은 docengine md가 그리지 않는다. `in_metadata` 제목은 청크에 들지 않으므로 이 단계에서도 뺀다(197c2ae). 빼지 않으면 1단계 머리말 제목과 2단계 본문 제목만 있는 문서에서 본문 제목이 `##`로 나오는데, 머리말을 뺀 문서 전체로 그리면 `#`이다. 회사 양식의 머리말 줄은 모두 문단이라 지금 회사 시험에는 닿지 않는다.

docengine 자체 청크(`docs/spec/chunk.md`, 상한 안에서 작은 인접 절을 합친다)와 docengine 정본·markdown은 바꾸지 않았다.

## 시험(c1)

새 시험은 `tests/acceptance/test_req_cmp_004_chunk_sections.py` 10건이다. OKF 요소를 직접 만든 시험 9건과 말뭉치 문서(`biz_plan.hwp`) 시험 1건이다.

| 시험 | 보는 동작 | b38a675 코드에서 |
|---|---|---|
| `test_each_section_of_a_notice_that_fits_the_ceiling_gets_its_own_chunk` | 상한 안의 절도 따로 끊긴다 | 실패(경로 `[()]`, 기대 세 청크) |
| `test_a_heading_without_body_joins_the_next_section_and_takes_its_path` | 본문 없는 제목은 다음 절에 붙고 그 절 경로를 받는다 | 실패 |
| `test_a_section_that_passes_the_ceiling_is_cut_inside_but_never_shares_a_chunk_with_the_next` | 상한을 넘는 절의 끝 조각이 다음 절과 합쳐지지 않는다 | 실패 |
| `test_metadata_elements_of_a_form_header_stay_out_of_the_chunks` | `in_metadata` 요소 글이 청크에 없다(markdown·plain) | 실패(머리말로 표시한 줄이 청크에 있음) |
| `test_chunk_pages_come_from_the_members_of_that_chunk` | 청크 쪽이 그 청크 요소에서 나온다 | 실패(`[(1, 3)]`, 기대 `[(1, 1), (2, 3)]`) |
| `test_sections_of_a_business_plan_each_start_a_chunk` | 실제 문서에서 앞뒤 절이 모두 100자를 넘는 절은 자기 제목에서 청크가 시작한다 | 실패(「비정기보고」 절이 앞 청크에 합쳐짐) |
| `test_markdown_heading_marks_keep_the_depth_of_the_whole_document` | 절마다 그려도 2단계 제목은 `##`이다 | 제목 단계 표지를 넣기 전 코드에서 실패(`# 제1조 목적`) |
| `test_markdown_heading_marks_do_not_count_a_heading_marked_as_form_header` | 머리말로 표시한 1단계 제목을 뺀 문서의 2단계 제목은 `#`이다 | 50a482e 코드에서 실패(`## 사업 요약`) |
| `test_a_document_shorter_than_the_floor_is_one_chunk_with_the_path_of_its_first_paragraph` | 80자보다 짧은 문서는 한 청크이고 경로는 빈 값이다 | 통과(docengine도 합쳤다). 하한을 0으로 바꾼 변이에서 실패 |
| `test_a_short_last_section_joins_the_section_before_it` | 짧은 끝 절은 앞 절 뒤에 붙는다 | 통과(같은 까닭). 하한을 0으로 바꾼 변이에서 실패 |

하한을 0으로 바꾼 변이에서는 하한 시험 3건(본문 없는 제목, 짧은 문서, 짧은 끝 절)이 실패했고, 코드를 되돌린 뒤 당시 9건이 모두 통과했다.

기존 시험 한 곳의 기댓값 계산을 바꿨다(지휘자 승인, 2026-12-04). `tests/acceptance/test_req_cmp_004_output_shape.py`의 도우미 `d11_chunks`는 줄 경계에서 자르기 전 글을 「문서 전체를 docengine으로 한 번 나눈 기록 글」로 만들었는데, 이제 자르기 전 글은 절마다 나눈 기록을 묶은 글이다. 도우미가 구현의 `_uncut_chunks` 글을 쓰게 바꿨고, 시험 이름·단언·매개변수(상한 1,200, d11)는 그대로다. 구현을 기댓값으로 쓰는 순환을 막으려고 같은 커밋에 독립 단언 `test_texts_before_line_cutting_hold_the_letters_of_the_whole_document_records`(markdown·plain)를 더했다. 자르기 전 글을 모두 이은 글과, 시험 안에서 `in_metadata` 요소를 뺀 문서 전체 요소로 만든 docengine 기록 글을 모두 이은 글이 공백을 걷고 같아야 한다. `_uncut_chunks`가 하한으로 묶은 절 하나를 빠뜨리게 바꾼 변이에서 이 시험이 두 글 모양 모두 실패했다. 이 단언이 처음 돌았을 때 markdown에서 실패해 제목 `#` 수가 바뀌는 문제를 찾았고, 위 「바꾼 동작」의 제목 단계 표지로 고쳤다.

| 검사 | 결과 | 출력 |
|---|---|---|
| 청크를 부르는 호환 시험 8개 파일(c6a3e59 작업 폴더, 말뭉치·계약 JSON 있음) | 174 통과 | `uv run pytest`에 시험 파일 8개를 준 실행 |
| 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 2,915 통과, 실패 0, 건너뜀 0(36분 34초). together9의 2,904에 새 시험 11건(청크 절 9, 독립 단언 2)이 더해진 수다. 경고 1건은 together9와 같은 starlette 시험 클라이언트의 `httpx` 사용 예고다. 이 실행은 c6a3e59에서 시험을 모은 뒤 58f70ef(시험 글만 바꿈)를 커밋했으므로 c6a3e59의 시험 글로 돌았다 | `data/bench/chunk10/pytest-a-c6a3e59.out` |
| ruff·format·mypy | `ruff check src tests tools` 통과, `ruff format --check` 354개 파일 그대로, `mypy src` 150개 파일 문제 없음 | `data/bench/chunk10/lint.out` |
| 전체 pytest, 검토 반영 뒤(adec787, 같은 환경 변수) | 2,916 통과, 실패 0, 건너뜀 0(33분 40초). 위 2,915에 머리말 제목 시험 1건이 더해진 수다. 경고 1건은 위와 같다 | `data/bench/chunk10/pytest-b-adec787.out` |
| ruff·format·mypy, 검토 반영 뒤(adec787) | `ruff check src tests tools` 통과, `ruff format --check` 354개 파일 그대로, `mypy src` 150개 파일 문제 없음 | `data/bench/chunk10/lint-b.out` |
| 머리말 제목 단계 변이(adec787 사본에서 단계 표지를 머리말 제목까지 세게 되돌림) | 새 시험 1건만 실패(`'## 사업 요약' == '# 사업 요약'`), 8건 통과, 말뭉치 시험 1건 건너뜀(이 변이 실행에는 말뭉치 환경 변수를 주지 않음) | `data/bench/chunk10/mutation-level-markers.out` |

## forms JSON과 비교한 근거 수준

forms JSON에는 양식 3종의 요소가 글 앞 80자로만 들어 있다. 이 요소로 OKF 문서를 다시 만들어 새 `chunk_document`(plain, 상한 1,177)를 돌리고, 연속해 같은 절 경로를 하나로 줄인 경로 차례를 docparse 청크(참고 문서 읽기 청크, 없으면 양식 읽기 청크)와 맞댔다(`data/bench/chunk10/forms_compare.py`, `forms-compare.out`).

| 양식 | docparse 요소로 다시 만든 문서 | 호환 요소(공개 develop efa5ba2, 9차 반영 전)로 다시 만든 문서 |
|---|---|---|
| 입찰 공고 | 경로 차례 같음(빈 경로, 「1.」, 「2.」, 「4.」~「10.」의 10개). 청크 수 11(docparse 16) | 경로 차례 같음. 청크 수 10 |
| 일반 양식 | 같음(청크 1개, 빈 경로) | 같음 |
| 특수 양식 | 같음(청크 1개, 빈 경로) | 같음 |

- 절 경계와 하한 규칙은 세 양식에서 경로 차례가 docparse와 같다. 글이 앞 80자로 잘려 있어 절 안 청크 수는 비교하지 못했다.
- 양식 읽기를 거친 청크(agent-w가 머리말 줄에 `in_metadata`를 표시한 뒤의 청크)는 양식 원본과 agent-w가 없어 다시 만들 수 없었다. `in_metadata` 제외는 요소를 직접 만든 시험으로만 확인했다.
- 일반 양식의 양식 읽기 청크 경로(docparse는 첫 줄 글을 경로로 낸다)는 agent-w가 요소를 바꾼 결과이므로 이 비교에 넣지 않았다. 참고 문서 읽기 청크(요소를 바꾸지 않음)는 docparse도 빈 경로다.

## 쪽 범위

docparse가 한 쪽에 다 들어가지 않을 수 있는 표를 처음 만나면 그 표와 뒤 요소 모두에 쪽을 두지 않는 동작은 맞추지 않았다(지휘자 확인). 까닭은 셋이다.

- 이 동작은 요소의 `page`(청크 밖 출력)를 바꾼다. 이 노드의 끝선(노드를 마칠 때 맞춰야 하는 조건)은 청크 밖 출력이 b38a675와 같기를 요구한다.
- 3차 대조에서 docparse 청크는 30%만 쪽이 있다. 호환 계층이 따르면 같은 정보를 잃는다. docparse 쪽의 정보 손실로 보인다.
- `chunk_document`가 받는 OKF 요소에는 표가 쪽을 넘는지 알 수 있는 칸이 없어, 청크 단계만으로는 같은 판정을 할 수 없다.

그래서 쪽 수를 4로 기대하는 agent-w 시험 2건은 남는 실패로 본다. agent-w의 참고 문서 쪽 수가 청크 쪽 끝의 최댓값인지(추론), 그 시험이 docparse 출력을 녹화한 값일 뿐인지를 `docs/compat/mapping.md` 「5차 대조 뒤 청크」 5번에 적었다. 청크 쪽 범위는 이제 하한으로 묶은 청크마다 그 청크 요소에서 세므로, 아래 H1 측정에서 바뀐 104건의 쪽 폭 합(`page_end - page_start`)이 3,380에서 2,869로 줄었다(markdown).

## 재측정(c2)

명령: together9의 `measure8.py` 사본에 agent-w 호출 모양(plain, 상한 1,177)의 청크 수·경로 청크 수·해시·쪽 끝 최댓값을 더한 `data/bench/chunk10/measure10.py`를 끔(환경 변수 `DOCPARSE_ENGINE_HEADINGS`를 주지 않은 기본값)으로 b38a675와 c6a3e59의 `git archive` 사본에서 돌렸다(`PYTHONPATH=<사본>/src:<사본>/tests/acceptance:<사본>/tests`, 13건 작업자 2개, H1 작업자 3개). 비교는 `compare10.py`(`c13-compare.out`, `h1-compare.out`)다. 측정 중 1분 부하는 6~12였고, 같은 기계를 다른 작업자 셋과 같이 썼다.

### 청크 밖 출력

| 값 | 회사 표본 13건 | H1 545건 |
|---|---|---|
| 오류(어느 쪽이든) | 0 | 0 |
| `build_document` 출력 repr 해시가 같은 문서 | 13/13 | 545/545 |
| `read_table_grid` 출력 repr 해시가 같은 문서 | 13/13 | 545/545 |
| 요소 `section_path` 목록 해시가 같은 문서 | 13/13 | 545/545 |

### 청크 전후

| 값 | 회사 표본 13건 | H1 545건 |
|---|---|---|
| markdown(상한 1,200) 청크가 바뀐 문서 / 청크 수가 바뀐 문서 | 9 / 9 | 102 / 89 |
| markdown 청크 | 1,041 → 1,398 | 7,282 → 9,531 |
| markdown 절 경로가 있는 청크 | 969(93.08%) → 1,326(94.85%) | 5,031(69.09%) → 7,280(76.38%) |
| plain(상한 800) 청크가 바뀐 문서 | 9 | 104 |
| agent-w 모양(plain, 상한 1,177) 청크가 바뀐 문서 / 청크 수가 바뀐 문서 | 8 / 8 | 102 / 89 |
| agent-w 모양 청크 | 1,068 → 1,414 | 7,434 → 9,583 |
| agent-w 모양 절 경로가 있는 청크 | 993(92.98%) → 1,339(94.70%) | 5,129(68.99%) → 7,278(75.95%) |
| agent-w 모양 청크 쪽 끝 최댓값이 바뀐 문서 | 0 | 0 |
| markdown 절 경로 비율이 내려간 문서 | 1(d03) | 1(`table_scattered_header_rowbreak`) |
| agent-w 모양 절 경로 비율이 내려간 문서 | 0 | 1(`table_scattered_header_rowbreak`) |

- H1에서 늘어난 청크 2,249개는 모두 절 경로가 있는 청크다. 경로가 없는 청크 수(2,251)는 그대로다. 비율이 오른 것은 고치기 전 docengine이 경로 없는 머리 청크에 뒤 절을 합쳐 그 절의 청크 경로가 비던 것이 줄었기 때문이다.
- 비율이 내려간 경우는 셋이다. 회사 표본의 d03은 markdown에서만, H1의 `table_scattered_header_rowbreak`는 markdown과 agent-w 모양 모두에서 내려갔다. 셋 모두 첫 제목 앞의 80자 미만 머리 문단이 하한 규칙으로 다음 절에 붙어 생긴다. 경로 없는 청크 수는 세 경우 모두 그대로다. 아래 수치는 `data/bench/chunk10/h1-b38a675.jsonl`·`h1-c6a3e59.jsonl`의 `chunks`·`chunks_with_path`·`agentw_chunks`·`agentw_chunks_with_path`와, 두 커밋 사본으로 두 문서의 청크를 찍어 본 결과다.
  - markdown(상한 1,200): 다음 절의 첫 docengine 기록이 제목뿐이고(뒤 표가 커서 docengine이 제목을 따로 냈다), 그 뒤 표 조각은 이으면 상한을 넘어 붙지 못한다. 그래서 머리 문단과 제목만 한 청크가 되고, 경로는 첫 비제목 요소인 머리 문단의 빈 경로다. d03은 27자 머리 문단과 제목이 53자 청크가 되었다. `table_scattered_header_rowbreak`는 고치기 전에도 30자 머리 문단과 본문 없는 제목 「1. 공 통」이 41자 청크(빈 경로)였고, 이제 다음 제목 「가. 토공사 및 기초공사」까지 붙어 59자 청크가 되었다. 고치기 전에는 이 제목이 제목뿐인 16자 청크로 따로 나와 경로가 있었으므로 경로 있는 청크가 하나 줄었다(청크 104 → 103, 경로 청크 103 → 102).
  - agent-w 모양(plain, 상한 1,177): d03은 머리 문단(plain 25자)을 다음 절의 첫 기록(제목과 첫 표 조각, 1,165자)에 이으면 상한을 넘으므로 따로 남고, 청크가 고치기 전과 같다. `table_scattered_header_rowbreak`는 plain에서 제목 「가. 토공사 및 기초공사」와 첫 표 조각이 한 기록(1,139자)이고, 앞의 머리 묶음(머리 문단과 「1. 공 통」, 36자)을 이어도 1,176자로 상한 안이라 한 청크가 된다. 그래서 첫 표 조각이 든 청크의 경로가 `('1. 공 통', '가. 토공사 및 기초공사')`에서 빈 값으로 바뀌었다(청크 105 → 104, 경로 청크 104 → 103).
  - 하한 미만 조각을 피하려고 자르는 곳을 옮기는 docparse 규칙을 넣지 않았고, 하한으로 붙인 청크의 경로를 docparse가 어떻게 정하는지 모르므로 생기는 경우다. 표 내용 청크의 경로가 비는 것은 검색에서 그 표의 절을 잃는 손실이므로 `docs/compat/mapping.md` 「5차 대조 뒤 청크」 2번(하한으로 붙인 청크의 경로)에 회사에서 확인할 일로 적었다.
- 5차 대조의 절 경로 청크 비율(호환 끔 88%, docparse 94%)은 회사 31건 값이라 여기 숫자와 바로 비교하지 않는다. 회사 표본 13건의 agent-w 모양 비율은 94.70%다.
- 바뀐 104건(H1)에서 청크 글을 공백을 걷어 이은 글은 markdown·plain(상한 1,177) 모두 104/104건 전후가 같다(`chunk_text_dump.py`, `h1-text-*.jsonl`). 쪽이 있는 청크 비율도 그대로다(markdown 5,438/5,440 → 7,687/7,689).
- 켬(`DOCPARSE_ENGINE_HEADINGS=1`) H1 545건(c6a3e59, 오류 0): markdown 절 경로가 있는 청크 8,467 / 9,864(85.84%), agent-w 모양 8,461 / 9,883(85.61%)이다(`h1-on-c6a3e59.jsonl`). 켬의 전 값은 together9가 같은 스크립트로 0bbf869(b38a675와 `src`의 동작이 같다)에서 잰 5,961 / 7,358(81.01%)이다. README 「지금 수준」의 끔·켬 수치를 이 값으로 바꿨다.

### 계약 시험과 check_compat

계약 시험(`test_req_cmp_*`)은 전체 pytest 안에서 계약 JSON 변수를 주고 돌렸다. check_compat은 c6a3e59 사본에서 돌렸고(`data/bench/chunk10/check-compat.out`), 검토 반영 뒤 adec787 작업 폴더에서 다시 돌려 세 검사 결과가 같았다(`check-compat-b.out`, shapes 차이 목록이 c6a3e59 출력과 한 글자도 다르지 않다).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 차이 목록이 together9 출력과 한 글자도 다르지 않고 계약 시험의 허용 목록 안이다 |

## 공개 저장소 점검

together9의 점검 스크립트 사본 둘을 b38a675..HEAD에 돌렸다(`data/bench/chunk10/public_check.py`, `internal_names.py`, 저장소에 넣지 않음). 회사 자료는 대조 자료 폴더 다섯 곳의 파일 15개다.

| 검사 | 결과 |
|---|---|
| 추가 줄·커밋 메시지와 회사 자료의 32자 겹침 | 6곳. README의 `importlib.metadata.version("docparse")`(고친 줄에 원래 있던 식), 계약 시그니처 `(document, *, ceiling=1200, text_style=`, 우리 명령 `tools/check_compat.py signatures --reference-json`, `merge.py`의 함수 시그니처 조각 3곳이다. 회사 문장은 0곳이다. 처음 돌렸을 때 3차 보고서의 쪽 규칙 문장과 겹친 3곳은 우리 말로 바꿨다 |
| 회사 자료의 밑줄·점 식별자 | 0개. 처음에는 새 시험 주석의 agent-w 설정 이름 2개가 나왔고 57dd859에서 뺐다 |
| 사내 저장소 경로·이 기계 경로·깊은 상대 경로·docparse 소스 위치 | 모두 0 |
| 회사 자료의 16진 값 | `efa5ba2` 하나이고, 회사가 대조한 이 저장소의 공개 develop 커밋이다 |

32자 겹침 검사는 짧은 문구를 잡지 못한다. c6a3e59의 새 시험에는 회사 시험 양식의 짧은 문구(머리말 줄, 절 제목 몇 개)가 요소 글로 들어갔고, 58f70ef에서 지은 글로 바꿨다. 이력을 고쳐 쓰지 않았으므로 c6a3e59에는 그 문구가 남아 있다. 공개 저장소에 올릴 때 이 커밋을 그대로 둘지는 합치는 쪽에서 정한다.

### 검토 반영 뒤 점검(adec787)

회사 자료 가운데 5차 추가 자료 폴더 전체(파일 6개)를 기준으로, adec787의 `git archive` 사본에 든 글 파일 603개 전체를 다시 봤다(`data/bench/chunk10/public_check12.py`, 저장소에 넣지 않음). 회사 자료는 `\uXXXX` 이스케이프를 풀고 공백을 하나로 접은 뒤 견줬다.

| 검사 | 결과 |
|---|---|
| 회사 자료와 12자 이상 겹치는 한국어 구절(12자 창 가운데 한글 6자 이상) | 6개 파일에서 나왔고, 이 노드가 더한 줄에는 없다. `test_req_cmp_004_output_shape.py`의 모듈 독스트링(「0.4.0과 호환 계층에서」, b38a675 전부터 있던 우리 서술)과 회사 추출 스크립트 주석이 겹친 것, 공개 법령 이름(「…지원에 관한 법률 시행령」)과 공개 hwp 표본의 절 제목 둘이 회사 제목 대조표에 같은 공개 문서가 들어 있어 겹친 것이다. 회사 문장은 0곳이다 |
| 회사 실패 단언(`>`·`E` 줄)의 4자 이상 문자열 값 157개 | HEAD 파일에 나온 값은 모두 필드 이름(`text`·`rows`·`html` 등), 판 번호(`0.4.0`), 우리 호환 계층 출력 조각(`<div data-page="`), 우리 판 문자열(`1.0.0.dev0+docengine.0.0.1`)처럼 우리 코드에 원래 있는 값이다. 회사 양식 문구 값과 이 노드의 시험 값이 겹친 곳은 없다 |
| 회사 시험 이름 34개 | 0개 |
| 위 32자 겹침·사내 경로·식별자 검사를 b38a675..adec787에 다시 돌린 결과 | 32자 겹침 7곳은 위 6곳과 같은 우리 식·명령·시그니처 조각이고(이 기록이 그 6곳을 인용한 줄이 하나 더 잡혔다), 새로 들어온 회사 식별자 0개, 이 기계 경로·깊은 상대 경로·docparse 소스 위치 0이다. 사내 경로 검사에는 위 「공개 저장소 점검」 표의 검사 이름 줄 하나만 걸려 그 줄의 표기를 바꿨고, 바꾼 뒤 다시 돌려 0건을 확인했다(걸린 상태 `public-check-b.out`, 고친 뒤 `public-check-c.json`, `internal-names-b.out`) |

## agent-w 시험에 대한 기대(확인하지 못함)

agent-w와 양식 원본이 이 기계에 없어 회사 시험은 돌리지 못했다. 고친 동작으로 풀릴 것으로 보는 시험과 남는 시험은 다음과 같다(추론).

| 묶음 | 건수 | 기대 |
|---|---|---|
| 양식 머리말 줄이 청크에 남음 | 3 | 풀림(agent-w가 `in_metadata`를 표시해 `chunk_document`에 넘긴다는 회신이 맞다면) |
| 「1.」 절 경로가 청크 경로에 없음 | 2 | 풀림 |
| 참고 문서 쪽 수 9 대 4 | 2 | 남음(위 「쪽 범위」) |
| 양식 3종을 녹화 값과 통째로 비교하는 시험 | 9 | 남음. 청크 경계는 가까워지지만 표시용 본문과 요소 글이 다르다(글 다듬기 노드 몫) |

## 범위 밖 영향

- docengine 엔진·정본·markdown·docengine 자체 청크는 바꾸지 않았다.
- 검토 화면(`docengine review`)의 청크 탭은 `docparse.chunk_document`를 부르므로 청크 경계가 이 규칙으로 바뀐다.
- 호환 청크 수가 H1에서 31% 늘었다. agent-w가 청크마다 임베딩을 만든다면 그만큼 호출이 는다.

## 확인하지 못한 것

- 상한을 넘는 절 안에서 docparse가 자르는 곳(forms JSON의 입찰 공고 「10.」 절 1,062·118·261·83·479자), 끝 조각이 하한 미만일 때 다시 나누는 규칙, `unplaced` 요소를 따로 한 절로 두는 규칙. 넣지 않았고 `docs/compat/mapping.md` 「5차 대조 뒤 청크」에 적었다.
- 하한으로 붙인 청크의 절 경로 규칙과 plain일 때 하한·상한을 plain 글로 세는지(추론).
- agent-w 시험 실행(위 표).
