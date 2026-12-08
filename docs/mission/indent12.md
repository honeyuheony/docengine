# mission-3 indent12 노드: 개조식 줄 앞 공백

docparse 0.4.0 호환 계층(`src/docparse`)은 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층이다. 2026-12-08 회사 회신(공개 c7cdf55 기준)에서 호환 계층으로 바꿨을 때만 실패하는 agent-w 시험은 11건이었고, 그 가운데 8건(양식 읽기 7, 표시용 본문 1)은 줄 앞 공백 하나가 원인이었다. docparse는 하위 항목 줄과 「※」 줄 앞에 빈칸을 남기고 호환 계층은 남기지 않았다. agent-w의 기능 가운데 이 표시용 본문을 읽는 것이 있어 기능 차이다. 이 노드는 그 원인을 정하고 docparse처럼 맞췄다.

양식 원본 hwp는 회사에만 있다. 회사가 보낸 양식 구조 자료(2026-12-07, 문단마다 원문 글·스타일·문단 모양과 docparse 0.4.0 `build_document` 요소 전체)로 정본(docengine 엔진이 내는 문서 모델)을 다시 만들어 시험했다. 회사 자료의 문장과 JSON, 양식 문구는 이 저장소에 넣지 않았다. 측정 스크립트와 출력은 worktree의 `data/bench/indent12`(저장소 밖)에 있다.

출발 커밋은 907be60이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 8ff4727 | 동작 변경 | hwp5 본문 문단의 `list_level`을 원문 줄 앞 공백으로 중첩한다 |
| 12e106d | 동작 변경 | `render_text`와 plain 청크가 개조식 항목을 깊이마다 빈칸 둘 들여쓴다 |
| 이 문서를 넣은 커밋 | 문서 | 이 기록, `docs/compat/mapping.md`의 「개조식 들여쓰기」 절과 확인 목록, `docs/mission/together11.md`의 절 이름 참조 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 세 양식에서 줄 앞 공백이 다른 줄마다 원인 필드를 정하고 docparse처럼 내며, 재구성한 세 양식의 agent-w 방식 표시용 본문이 docparse와 같아지는 수와 근거 수준을 기록한다 | 충족. 일반·특수 보고 양식은 요소 글이나 요소 필드가 아니라 호환 `render_text`·plain 청크에 들여쓰기 규칙이 없던 것이 원인이었고, 입찰 공고는 여기에 더해 기호 줄의 `list_level` 필드가 달랐다. 재구성한 세 양식에서 docparse가 들여쓴 줄 6줄이 `render_text`·plain 청크 모두 같아졌다(고치기 전 0줄). 입찰 공고 기호 줄 21개의 `list_level`이 모두 docparse와 같다(고치기 전 0개) | 아래 「원인」, 「규칙과 근거 수준」, 「양식 대조」 |
| c2 회사 표본 13건과 H1 545건 끔 출력에서 바뀐 필드 밖 차이가 907be60과 0이고 hwpx 175건·오피스 88건 호환 출력이 그대로이며, 고친 동작마다 그것 없이는 실패하는 시험이 있고, 계약 시험·check_compat이 결함 0이다 | 충족(지휘자가 정한 해석). hwp5에서 바뀐 것은 요소·표 격자의 `list_level`, `render_text`·plain 청크의 줄 앞 공백과 그에 따른 plain 청크 경계뿐이고 그 밖은 0이다. hwpx·오피스는 요소·markdown 청크·표 격자가 그대로이고, `render_text`·plain 청크는 docx 13문서의 목록 문단 줄 앞 공백만 다르다. 변이 11개가 모두 단언 실패한다. 계약 시험과 check_compat은 결함 0이다 | 아래 「출력 비교」, 「시험」, 「check_compat과 전체 확인」 |

c2의 「오피스 그대로」는 지휘자 결정(letter-158)에 따라 「요소·markdown 청크·표 격자 그대로, `render_text`·plain 청크는 목록 문단 들여쓰기만 다름」으로 기록한다. `render_text(blocks)`는 요소 목록만 받아 형식을 알 수 없고, docparse 규칙도 형식을 가리지 않으며, agent-w는 hwp만 적재하기 때문이다.

## 원인

7차 단언 출력에 남은 docparse 표시 줄 가운데 줄 앞 공백이 호환과 다른 줄은 네 가지 자리다. 회사 덤프 스크립트는 요소 글을 다듬지 않고 적었는데, docparse 요소 글에는 어느 줄에도 줄 앞 공백이 없다. 재구성한 호환 요소의 필드를 docparse 요소와 맞대면 다음과 같다(907be60 사본, `rebuild-907be60.out`).

| 양식과 자리 | docparse 표시 줄 앞 | 호환 표시 줄 앞 | 요소 글의 줄 앞 공백(docparse / 호환) | `list_marker`·`list_level`(docparse / 호환) | 다른 필드 |
|---|---|---|---|---|---|
| 일반 보고 양식, 「2.」 제목 아래 「o」 제목 아래의 「-」 줄 3개 | 두 칸 | 없음 | 없음 / 없음 | 「-」·1 / 「-」·1 | `reading_order`·`page`만 |
| 특수 보고 양식, 같은 자리의 끝 「-」 줄 | 두 칸 | 없음 | 없음 / 없음 | 「-」·1 / 「-」·1 | `reading_order`·`page`만 |
| 입찰 공고, 「마.」 번호 항목 아래 「※」 줄 | 두 칸 | 없음 | 없음 / 없음 | 「※」·2 / 「※」·1 | `list_level`, 번호 항목의 표지 |
| 입찰 공고, 그 「※」 줄 아래 「-」 줄 | 네 칸 | 없음 | 없음 / 없음 | 「-」·3 / 「-」·1 | `list_level` |

일반·특수 보고 양식은 필드가 모두 같은데도 표시가 달랐다. agent-w는 문서 유형 처리를 거친 요소 목록으로 `render_text`를 불러 표시용 본문을 만들고(1차 대조 리뷰), 회사가 docparse 소스를 읽어 준 3차 대조 부록 A 2.10은 `render_text`가 개조식 항목을 깊이마다 빈칸 둘, 이어지는 줄은 둘 더 들여쓰고 plain 청크도 같은 함수로 찍는다고 적었다. 호환 `render_text`와 plain 청크에는 이 규칙이 없었다. 입찰 공고는 여기에 더해 `list_level`이 달라, 규칙을 넣어도 단계가 맞아야 「두 칸」「네 칸」이 나온다.

일반 보고 양식에서는 같은 「o」 제목 아래에 들여쓰지 않은 「*」 줄이 하나 있다. 이 줄은 바로 뒤의 두 칸 들인 「-」 줄과 모든 요소 필드가 같고 표지만 다르다. 그래서 깊이 계산에는 표지 종류가 들어가야 하고, 근거는 이 줄 하나다.

## 규칙과 근거 수준

규칙의 서술은 `docs/compat/mapping.md` 「개조식 들여쓰기」에 있다. 근거 수준만 모으면 다음과 같다.

| 규칙 | 근거 수준 | 관측 |
|---|---|---|
| `render_text`는 개조식 항목을 깊이마다 빈칸 둘, 이어지는 줄은 한 단계 더 들여쓴다 | 회사가 docparse 소스를 읽음 | 부록 A 2.10 |
| 깊이 = `list_level` - 1 | 측정함 | 2단계 줄 두 칸 1줄, 3단계 줄 네 칸 1줄, 1단계 목록 줄 22줄 들여쓰지 않음 |
| 참고 줄이 아니면 맨 안쪽부터 이어진 개조식 제목 수 - 1을 더한다 | 추론 | 「o」 제목 아래 「-」 1단계 줄 4줄이 두 칸 |
| 참고 줄(「※」·* 계열)은 제목 깊이를 더하지 않는다 | 추론 | 「*」 줄 1줄 |
| plain 청크도 같은 들여쓰기, markdown 청크와 요소 글은 그대로 | plain은 회사가 소스를 읽음, markdown은 근거 없음 | 부록 A 2.10 |
| 형식을 가리지 않는다. 깊이 상한은 없다 | docparse 규칙과 같음, 상한은 근거 없음 | docx 9단계 줄 16칸 |
| hwp5 `list_level` 중첩(제목이 닫음, 더 깊이 들여쓴 줄만 자식, 번호 줄은 표지 없이 부모) | 측정함 | 입찰 공고 기호 줄 21개(2단계 18, 3단계 3) |
| 같은 표지 종류는 들여쓰기와 상관없이 형제 | 추론 | 묶음 승격 규칙과 같음. 입찰 공고 붙임 줄의 1단계와 맞지만 그 앞 글상자 줄의 원문 공백을 몰라 가르지 못함 |
| 줄 앞 공백 폭: 빈칸·U+00A0 1, 전각 빈칸 2, 탭 4 | 빈칸은 측정함, 나머지는 검증 안 됨 | 세 양식은 빈칸만 썼다 |

추론인 규칙은 회사의 다음 대조에서 확인한다(`docs/compat/mapping.md` 「개조식 들여쓰기에서 확인할 것(indent12)」). 지휘자가 다음 대조 요청에 `render_text` 깊이 계산 확인을 함께 묻기로 했다.

## 양식 대조

`data/bench/indent12/forms_display.py`는 재구성한 세 양식의 `render_text`와 plain 청크(1,177자) 줄을 7차 단언 출력에 남은 docparse 줄과 줄 앞 공백까지 맞댄다. 양식마다 첫 시험 하나의 docparse 글을 쓰고, 출력이 잘린 줄은 뺐다. 재구성은 본문 문단(level 0)만 넣으므로 글상자·표 칸 줄은 짝이 없다.

| 양식 | docparse 줄 | 짝 있음 | 줄 앞 공백까지 같음(907be60 → 12e106d) | 그 가운데 docparse가 들여쓴 줄 같음(907be60 → 12e106d) |
|---|---:|---:|---:|---:|
| 일반 보고 양식 | 17 | 12 | 9 → 12 | 0 → 3 |
| 특수 보고 양식 | 11 | 5 | 4 → 5 | 0 → 1 |
| 입찰 공고 | 28 | 14 | 12 → 14 | 0 → 2 |

`render_text`와 plain 청크는 두 사본 모두 같은 값이다. 회사 회신의 두 예(「o」 항목 아래 두 칸 들인 「-」 줄, 번호 항목 아래 두 칸 들인 「※」 줄)가 재현된다. 입찰 공고의 docparse 줄은 단언 출력이 잘려 앞쪽 28줄만 있다. 회사는 입찰 공고 청크에서 다른 줄 29개 가운데 28개가 줄 앞 공백만 다르다고 했고, 재구성한 기호 줄 21개의 단계가 모두 docparse와 같으므로 나머지 줄도 같아질 것으로 본다(추론). agent-w의 양식 읽기는 표시용 본문을 다시 다듬는 단계(문서 유형 처리)를 거치므로, 이 표는 `render_text` 출력 기준이다. agent-w 시험 자체는 이 기계에서 돌릴 수 없다.

재구성에서 `build_document` 요소를 docparse와 맞대면(`rebuild_forms.py`), 일반·특수 보고 양식은 전후 모두 `reading_order`·`page` 밖의 차이가 0이다. 입찰 공고는 기호 줄의 `list_level` 차이 21개가 0이 되었고, 남은 것은 번호 문단의 표지(docparse 「가.」·1, 호환 없음, 41개)와 붙임 줄 두 개의 제목 판정, 그에 따른 뒤 세 요소의 절 경로(head10 확인 목록 8번)다(`rebuild-12e106d-bid.out`). 번호 문단은 1단계라 들여쓰기에 닿지 않아 이 노드에서 바꾸지 않았다.

## 출력 비교

907be60과 12e106d의 `git archive` 사본을 `PYTHONPATH` 앞에 두고 `dump.py`로 문서마다 끔·켬 `build_document` 요소 전체, `render_text`, 청크 세 가지(markdown 1,200, plain 800, agent-w 모양 plain 1,177), 표 격자 요소와 표 서식을 덤프하고 `compare.py`로 맞댔다(`compare-{c13,h1,fmt}-12e106d.out`). hwpx·오피스는 요소 전체와 나머지의 해시다.

| 값 | 13건 끔 | 13건 켬 | H1 545건 끔 | H1 545건 켬 |
|---|---:|---:|---:|---:|
| `list_level`이 바뀐 요소(모두 1에서 2~5로) | 427 | 423 | 2,851 | 2,757 |
| 표 격자에서 `list_level`이 바뀐 요소 | 427 | 423 | 2,827 | 2,745 |
| `render_text`가 바뀐 문서 / 바뀐 줄 | 8 / 1,576 | 8 / 1,586 | 113 / 5,588 | 102 / 5,769 |
| 그 가운데 줄 앞 공백 밖도 다른 문서 | 0 | 0 | 0 | 0 |
| plain 청크(800)가 바뀐 문서 / 청크 수가 다른 문서 | 8 / 2 | 8 / 2 | 113 / 11 | 102 / 12 |
| agent-w 모양 plain 청크(1,177)가 바뀐 문서 / 청크 수가 다른 문서 | 8 / 2 | 8 / 2 | 113 / 6 | 102 / 8 |
| plain 청크를 이은 글이 줄 앞 공백(빈칸·탭) 밖도 다른 문서 | 0 | 0 | 0 | 0 |
| markdown 청크가 바뀐 문서 | 0 | 0 | 0 | 0 |
| 요소·표 격자의 그 밖 필드, 표 서식이 다른 것 | 0 | 0 | 0 | 0 |

plain 청크에서 이은 글이 빈칸만 다르지 않은 문서(13건 1, H1 4)는 요소 글 앞머리의 탭이 907be60에서는 걷혔다가 12e106d에서 들여쓰기 뒤에 그대로 남은 문서이며, 앞뒤 공백을 걷은 줄은 차례까지 같다. 제목 승격과 청크 하위 절 판정은 `list_level`을 읽지 않는다(`src/docparse`에서 `list_level`을 읽는 곳은 `render.py`의 들여쓰기 깊이 계산과 `_headings.py`의 단계 중첩뿐이며, 제목과 markdown 청크 차이는 0이다).

hwpx 175건과 오피스 88건은 요소 전체·markdown 청크·표 격자의 해시가 끔·켬 모두 같다. 바뀐 것은 docx 13문서의 `render_text`와 plain 청크 두 가지(끔·켬 각 13문서)다. `fmt_render.py`로 그 13문서의 `render_text`를 두 사본에서 다시 뽑으면 바뀐 줄은 1,314줄이고 모두 줄 앞 공백만 다르다. 문서마다 목록 단계와 가장 깊은 들여쓰기는 다음과 같다. pptx 2문서는 목록 문단이 모두 1단계이고 여러 줄이 없어 그대로다.

| 문서(공개 오피스 표본) | 바뀐 줄 / 전체 줄 | 목록 단계 | 가장 깊은 들여쓰기 |
|---|---:|---|---:|
| govuk MSC Core Terms(.DOCX) | 615 / 1,209 | 1, 3, 4, 5, 6, 9 | 16칸 |
| govuk Mid-Tier Core Terms | 439 / 547 | 1, 2 | 3칸(원문 줄 앞 빈칸 하나 포함) |
| poi bug65649 | 76 / 3,007 | 1~7 | 12칸 |
| oasis sarif v2.1.0 | 50 / 7,519 | 1, 2 | 2칸 |
| govuk Annex Examples | 24 / 600 | 1, 2 | 2칸 |
| oasis odata v4.01 part1 | 22 / 2,281 | 1, 2 | 2칸 |
| govuk UKGT 1.27 | 19 / 45,803 | 1, 2, 5 | 8칸 |
| govuk Non Preferential Rules of Origin | 18 / 1,004 | 1, 4, 7 | 12칸 |
| oasis mqtt v5.0 | 16 / 2,881 | 1, 2, 3 | 6칸 |
| oasis taxii v2.1 | 14 / 1,082 | 1, 2 | 2칸 |
| oasis kmip spec v2.1 | 13 / 6,671 | 1, 2 | 2칸 |
| oasis stix v2.1 | 7 / 6,708 | 1, 2 | 2칸 |
| govuk Encouraging employers | 1 / 291 | 1 | 2칸 |

MSC Core Terms의 16칸 줄은 엔진이 9단계로 읽은 조항 본문의 이어지는 줄이다. docparse는 docx를 읽지 않아 깊은 단계를 어떻게 쓸지 근거가 없으므로 상한을 두지 않았다.

### H1 `list_level` 표본 판정

지휘자 조건대로 H1 끔 출력에서 `list_level`이 바뀐 요소 2,851개 가운데 30개를 씨앗 12로 뽑아(`judge_samples.py`, `judge-h1.out`), 그 줄과 같은 절 앞쪽 줄의 원문 글(줄 앞 공백 포함)을 보고 판정했다. 판정 기준은 「원문에서 앞의 덜 들여쓴 항목(번호 줄 포함) 아래에 더 들여쓴 줄인가」이다.

| 판정 | 수 | 예 |
|---|---:|---|
| 원문 들여쓰기와 맞음 | 30 | □ 아래 ○·◦·ㅇ(2단계), 그 아래 -·*(3단계), 「(가)」 번호 줄 아래 ○, 문항 번호 줄 아래 답 「-」 줄 |
| 맞지 않음 | 0 | |

30개 가운데 두 개는 근거가 약하다. 하나는 탭으로 들여쓴 「*)」 줄로 탭 폭 4를 가정했고, 다른 하나는 「①」 단계 줄 뒤에 두 칸 들인 「※」 줄이다. docparse가 같은 단계를 내는지는 원본이 없어 확인하지 못했다.

## 시험

새 시험은 `tests/acceptance/test_req_cmp_004_list_indent.py`의 11건이고, 시험 글은 모두 지은 글이다.

| 시험 | 지키는 동작 | 907be60 사본 |
|---|---|---|
| `test_hwp5_list_lines_nest_by_their_leading_spaces_under_numbered_lines` | 번호 줄 아래 원문 들여쓰기로 2·3단계 | 단언 실패 |
| `test_list_lines_outside_hwp5_keep_the_engine_level` | hwp5 밖은 중첩하지 않음 | 통과(지키는 시험) |
| `test_a_heading_closes_the_open_list_lines` | 제목이 쌓인 줄을 닫음 | 통과(지키는 시험) |
| `test_a_line_indented_no_deeper_than_the_open_line_is_not_its_child` | 덜 들여쓴 줄은 자식이 아님 | 통과(지키는 시험) |
| `test_a_list_line_of_an_open_marker_kind_is_its_sibling_even_when_indented_deeper` | 같은 표지 종류는 형제 | 단언 실패 |
| `test_render_text_indents_list_lines_below_raised_list_headings_but_not_reference_lines` | 개조식 제목 깊이, 참고 줄 예외 | 단언 실패 |
| `test_render_text_indents_by_list_level_and_continuation_lines_one_step_more` | 단계 깊이와 이어지는 줄 | 단언 실패 |
| `test_list_lines_under_a_style_heading_get_no_heading_depth` | 표지 없는 제목은 깊이를 더하지 않음 | 통과(지키는 시험) |
| `test_plain_chunks_indent_list_lines_like_render_text` | plain 청크 = `render_text` 줄 | 통과(지키는 시험) |
| `test_markdown_chunks_do_not_depend_on_list_fields` | markdown 청크는 목록 필드와 무관 | 통과(지키는 시험) |
| `test_plain_chunks_of_a_report_indent_the_list_line_below_a_raised_heading` | 보고서 꼴 plain 청크의 두 칸 | 단언 실패 |

지키는 시험은 HEAD 사본에서 한 줄씩 되돌린 변이로 확인했다(`data/bench/indent12/mut2/`, 바꾼 줄은 `<변이>/<변이>.diff`, 출력 `mutants.out`). 11개 모두 단언 실패한다.

| 변이 | 실패한 시험 |
|---|---|
| 중첩을 형식과 상관없이 | hwp5 밖 시험 1건 |
| 제목에서 닫지 않음 | 제목 시험 1건 |
| 들여쓰기 폭으로 닫지 않음 | 덜 들여쓴 줄 시험 1건 |
| 같은 표지 형제 규칙 없음 | 형제 시험 1건 |
| 표지 없는 제목도 개조식 제목으로 셈 | 스타일 제목 시험 1건 |
| 참고 줄 예외 없음 | 참고 줄 시험 1건 |
| 제목 깊이를 더하지 않음 | 참고 줄 시험, 보고서 plain 청크 시험 2건 |
| 이어지는 줄을 같은 깊이로 | 이어지는 줄 시험 1건 |
| `render_text` 들여쓰기 없음 | `render_text` 시험 2건, plain = `render_text` 시험 1건 |
| plain 청크 들여쓰기 없음 | plain 청크 시험 2건 |
| markdown 청크에도 들여쓰기 표지 | markdown 시험 1건 |

기존 시험의 단언·기대값은 바꾸지 않았다.

## check_compat과 전체 확인

| 확인 | 결과 | 출력 |
|---|---|---|
| `tools/check_compat.py names`(12e106d 사본) | 통과 31, 결함 0 | `data/bench/indent12/check-compat-12e106d.out` |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 | 같은 파일 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`) | 표본 구조 차이 15, 비교하지 못한 항목 0(종료 코드 1). 출력이 together11이 기준으로 삼은 view11 출력(`shapes-878cd61.out`)과 한 줄도 다르지 않다 | `shapes-12e106d.out` |
| `ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src` | 통과, 357개 파일 그대로, 150개 파일 문제 없음 | 작업 기록 |
| 호환 시험 묶음(`-k cmp`, 12e106d와 같은 작업 트리, 계약 JSON·말뭉치 변수 포함) | 통과 605, 실패 0 | 작업 기록 |
| 전체 pytest(c6a4cf8, 작업 트리 변경 없음, 뷰어 `npm ci && npm run build` 뒤, 계약 JSON·말뭉치·LibreOffice·chromium 변수 포함) | 통과 3,053, 실패 0, 건너뜀 0(33분 5초) | `data/bench/indent12/pytest-full-c6a4cf8.out` |

## 공개 저장소 점검

907be60 뒤 추가 줄과 커밋 메시지를 회사 자료(2026-11-12부터 2026-12-08 회신까지)와 맞댔다. 검사는 셋이다. 공백을 하나로 줄인 글의 32자 창 겹침과 금지 경로(`public_check.py`), 한글 6자 이상인 13자 창의 한국어 구절 겹침과 회사 실패 단언의 문자열 값·시험 이름(`public_check12.py`, 6차·7차 단언), 회사 자료의 밑줄·점 식별자(`internal_names.py`)다.

| 검사 | 결과 |
|---|---|
| 32자 창 겹침 | 3곳. check_compat 명령 줄, 시험의 타입 표기 조각, `chunk_document` 호출 조각이다. 회사 문장은 0곳이다 |
| 사내 경로, 이 기계 절대 경로, docparse 소스 경로, 회사 16진 커밋 값 | 0, 깊은 상대 경로 없음 |
| 한국어 13자 창 겹침 | 「확인하지 못했다」「비교하지 못한 항목 0」 같은 일반 구절과 이 저장소가 먼저 쓴 표 서술, 「사용자 정의 영역 글자」다 |
| 회사 실패 단언의 문자열 값 | 필드 이름(`text`·`chunks`), `docparse 0.4.0`, 사전 표기 조각뿐이다 |
| 회사 시험 이름, 회사 자료의 밑줄·점 식별자 | 0. 첫 판에서 agent-w 내부 변수 이름 하나가 걸려 일반 서술로 바꿨다 |

양식 줄은 표지 글자와 자리(「o」 제목 아래 「-」 줄 등)로만 가리켰고, 시험 글은 지은 글이다.

## 범위 밖 영향

- `list_level`은 docengine 자체 출력(정본·md·청크)에 쓰지 않는 호환 계층 필드라 docengine 출력은 그대로다.
- 엔진 제목 선택지를 켠 출력(`DOCPARSE_ENGINE_HEADINGS=1`)도 같은 규칙을 거친다. 엔진 제목이 더 많아 쌓인 줄을 더 자주 닫으므로 바뀐 요소가 끈 출력보다 적다(H1 2,757 대 2,851).
- hwpx·오피스의 `render_text`와 plain 청크는 목록 문단만 들여쓴다(docx 13문서). agent-w는 hwp만 적재하므로 agent-w 동작에는 닿지 않는다.

## 남은 것

- `render_text` 깊이 계산의 추론 두 가지(개조식 제목 깊이, 참고 줄 예외)와 중첩 규칙의 추론은 회사의 다음 대조에서 확인한다(mapping.md 확인 목록 1~5번).
- agent-w 양식 읽기 7건과 표시용 본문 1건을 다시 돌린 결과(이 기계에서 돌릴 수 없음).
- 입찰 공고 번호 문단의 표지(docparse 「가.」·1)는 내지 않았다.
