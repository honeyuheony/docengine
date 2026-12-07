# mission-14 compatfix9 노드: agent-w parser_version·표 서식·참고 문서 사유

docparse 0.4.0 호환 계층(`src/docparse`)은 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층이다. 5차 회사 대조(2026-12-03, 공개 develop efa5ba2)에서 호환 계층에서만 실패하는 agent-w 시험은 37건이었다. 이 노드는 그 가운데 `parser_version` 값 2건, 표 서식 포착(표 칸 시험) 5건 가운데 둘, 참고 문서 읽기의 사유 1건을 맡았다. 회사 시험 코드는 받을 수 없어 오류 문구와 계약 JSON·3차 보고서로 docparse 동작을 추론했고, 규칙마다 근거 수준(측정함·추론함)을 `docs/compat/mapping.md`에 적었다.

출발 커밋은 51650cc이고, 코드 커밋은 다음 다섯 개다. 구조 변경 커밋은 없다. 뒤의 두 개는 1라운드 검토 지적을 고친 것이다.

| 커밋 | 내용 |
|---|---|
| 91f797c | `importlib.metadata.version("docparse")`와 rea 서식 `docparse_version`이 `0.4.0`을 내고, docengine 판은 `docparse.engine_version()`으로 얻는다 |
| dff43a0 | `.pdf`·`.pptx`·`.xlsx` 파일을 읽지 못하면 `FormatNotInstalledError`(agent-w는 부품 없음 사유로 옮긴다)를 낸다 |
| 5c5651a | 칸 줄의 공백 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷는다(docparse의 칸 줄 다듬기 규칙) |
| d2595a0 | 탭만 있는 칸 문단을 5c5651a 전처럼 빈 줄로 둔다 |
| d3e358d | 암호 pdf와 상한 초과 오류가 부품 없음 사유로 바뀌지 않음을 지키는 시험(시험만) |

efa5ba2는 이 저장소 사본에 없다. together8 기록에 따르면 efa5ba2는 a26366e를 공개한 것이고, ee367f3·a26366e·51650cc의 `src`는 같다(`git diff --stat ee367f3 51650cc -- src` 출력 없음). 그래서 출력 비교의 기준은 together8이 ee367f3에서 잰 해시(`h1-ee367f3-2.jsonl`, `c13-ee367f3-2.jsonl`)로 삼았다.

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 parser_version·표 서식·참고 문서 사유를 시험이 보인다 | parser_version, 칸 글 들여쓰기, 읽지 못하는 형식 사유는 시험으로 보였다. 열린 변 값은 근거가 없어 고치지 않고 확인 목록에 남겼다(지휘자 결정) | 아래 「시험」, mapping.md 「5차 대조 뒤 남은 항목」 2번 |
| c2 고친 동작마다 실패하는 시험, 바뀐 필드 밖 출력이 같음, 계약 시험·check_compat 결함 0 | 충족. 바뀐 필드는 rea 서식 판, 칸 글과 그 글에서 파생하는 값(선 없는 행을 편 문단 글, 그 문단이 제목일 때 뒤 요소의 `section_path`, 청크 글·경계·글자 수)이다 | 아래 「출력 비교」, 「check_compat」 |

## parser_version

5차 대조는 agent-w가 「docparse {판}」 문자열을 문서의 `parser_version`에 기록만 하고, 옛 문서는 「docparse 」 앞부분 일치로 고르며, 다시 처리할 문서는 판이 아니라 `OUTPUT_VERSION['text']`로 고른다고 알려 주었다. 「0.4.0」을 그대로 기대하는 곳은 시험 2건이었다. 이 근거로 운영자가 docparse와 같은 판을 내기로 정했다(2026-12-03).

- `src/docparse/_distribution.py`: `DOCPARSE_VERSION = "0.4.0"`(계약 JSON의 `docparse_version`)을 두고 `compat_version()`이 이 값을 낸다. 이 함수는 배포물 메타데이터의 `Version`과 `build_rea_layout`의 `docparse_version`에 쓰인다.
- docengine 판은 새 함수 `engine_version()`이 `importlib.metadata.version("docengine")`으로 낸다. `docparse.engine_version`으로 다시 내보내되, docparse 0.4.0에 없는 이름이라 `__all__`에는 넣지 않았다. check_compat names·signatures는 계약 이름만 보므로 결과가 바뀌지 않는다.
- 문서: mapping.md의 `importlib.metadata.version("docparse")` 줄과 「남은 일」, `docs/compat/README.md`의 확인 명령, `docs/spec/requirements.yaml`의 REQ-CMP-003 요약에서 1.x 판 결정을 새 결정으로 바꿨다. 요구사항 yaml에는 원래 1.x 판 문장이 없었다(정의서 13절 첫 문단은 저장소 밖에 있다). 지난 기록 문서(`together4.md`)의 옛 값은 그때의 기록이라 고치지 않았다.

## 참고 문서의 읽지 못하는 형식 사유

3차 대조 부록 A 2.5·2.8은 agent-w 환경에 설치된 docparse가 pdf·pptx·xlsx 선택 부품 없이 깔려 있어, 세 확장자를 파일을 열기 전에 `FormatNotInstalledError`(`unsupported_format`)로 멈춘다고 알려 주었다(측정함). 호환 계층은 확장자가 아는 형식이면 서명이 맞지 않아도 `DocumentParseError`(`parse_error`)를 냈다. 5차 대조의 실패 문구(깨진 문서 사유가 나왔으나 부품 없음 사유를 기대함)를 agent-w가 `DocumentParseError`를 깨진 문서 사유로, `FormatNotInstalledError`를 부품 없음 사유로 옮긴 결과로 읽었다(추론함).

고친 규칙은 `.pdf`·`.pptx`·`.xlsx` 파일을 docengine이 서명 불일치(`UNSUPPORTED_FORMAT`)나 손상(`CORRUPT`)으로 읽지 못할 때만 `FormatNotInstalledError`를 내는 것이다(`translate_parse_error`). 읽을 수 있는 파일은 지금처럼 docengine 엔진으로 읽어, agent-w 환경의 docparse보다 넓게 읽는다. 암호(`ENCRYPTED`), 시간·크기 상한, 엔진 비정상 종료는 지금처럼 각자의 예외로 둔다. 깨진 hwp는 지금처럼 `parse_error`이고(2차 대조의 agent-w 시험 5건), 모르는 확장자는 `UnknownFormatError`다.

고치기 전 이 노드에서 잰 값은 다음과 같다(시험 파일과 같은 입력). 임의 바이트의 `.pdf`·`.pptx`·`.xlsx`와 빈 `.pdf`는 `UNSUPPORTED_FORMAT`, ZIP 서명만 맞는 `.xlsx`와 PDF 머리만 맞는 `.pdf`는 `CORRUPT`였고 모두 `DocumentParseError`로 나왔다.

시험 입력이 없는 파일이라면 이 고침으로 풀리지 않는다(호환 계층은 `FileNotFoundError`를 낸다). 깨진 그림은 docparse가 오류 없이 IMAGE 요소 하나를 내는데 호환 계층은 `parse_error`를 낸다. 이 차이는 5차 실패 목록에 없어 고치지 않고 mapping.md `build_document` 줄에 적었다.

## 칸 줄 공백

3차 대조 부록 A 1.6은 docparse가 칸 문단 줄을 칸 줄 다듬기 규칙으로 다듬는다고 했다. 공백 글자(빈칸·U+00A0·U+3000) 묶음을 빈칸 하나로 접고 앞뒤 빈칸을 걷으며, 탭은 접지 않는다. 보고서는 공백 글자뿐인 문단을 예로 들었지만, 묶음을 접는 단계가 있다는 것은 글이 있는 줄에도 쓴다는 뜻으로 읽어 모든 칸 줄(칸 안 각주 줄 포함)에 쓴다(추론함). `src/docparse/_okf.py`의 `cell_lines`가 칸 문단 줄과 칸 안 각주 줄마다 `_clean_cell_line`을 거친다. 본문 문단과 칸 하나뿐인 선 없는 행에서 푼 문단에는 쓰지 않았다.

5c5651a는 빈칸·U+00A0·U+3000만 걷어, 다듬기 전에는 빈 줄이던 탭만 있는 칸 문단이 `"\t"`로 남았다(1라운드 검토). 공개 H1 545건(끔)에서 `read_table_grid` 칸 280,458개 가운데 5개(issue1949_giant_cell_nested_tables_perf 1, hwpctl_API_v2.4 1, hwpctl_ParameterSetID_Item_v1.2 3)와 같은 칸의 `CellLook.text`가 그랬다. 3차 대조 1.6은 docparse가 탭을 남긴다고 적었지만 31건에서 확인한 내용이 아니고, 지휘자 승인 조건은 공백 밖 글자 차이 0이다. 그래서 d2595a0은 문단 글이 공백 글자(탭 포함)뿐이면 다듬기 전처럼 빈 줄로 두고, 글이 있는 문단만 줄마다 다듬는다. 탭이 든 줄 안의 탭은 그대로다. docparse가 탭만 있는 칸 줄을 남기는지는 mapping.md 「5차 대조 뒤 남은 항목」 1번에 확인할 것으로 적었다.

고친 뒤 H1 545건을 다시 쟀다(`data/bench/compatfix9/h1_cell_dump.py`로 dff43a0·5c5651a·d2595a0 `git archive` 사본을 덤프하고 `h1_cell_compare.py`로 항목마다 비교).

| 값(H1 545건, 끔) | 항목 | dff43a0 대 5c5651a | dff43a0 대 d2595a0 |
|---|---|---|---|
| `read_table_grid` 칸 바뀜 / 빈칸·U+00A0·U+3000 밖이 다름 | 280,458 | 47,132 / 5 | 47,128 / 0 |
| `CellLook.text` 바뀜 / 공백 밖이 다름 | 280,458 | 47,132 / 5 | 47,128 / 0 |
| 기본 출력 표 칸 바뀜 / 공백 밖이 다름 | 270,021 | 45,724 / 0 | 45,724 / 0 |
| 표 밖 요소 글 바뀜 / 공백 밖이 다름 | 45,385 | 210 / 0 | 210 / 0 |
| 요소 `section_path` 바뀜 / 공백 밖이 다름 | 49,573 | 33 / 0 | 33 / 0 |

d2595a0에서는 탭까지 뺀 비교와 줄 수 비교도 모든 항목에서 다른 것이 0이다. 5c5651a 대 d2595a0에서 바뀐 것은 그 5칸(과 같은 칸의 `CellLook.text`)뿐이다(`h1-cells-compare-*.out`). 회사 표본 13건의 칸 글·서식·표 밖 글은 5c5651a와 d2595a0이 같다(`c13-cells-5c5651a-d2595a0.out`). `section_path` 33개는 issue4514__sample1-repro에서 선 없는 행을 편 제목 「Ⅰ 개  요」가 「Ⅰ 개 요」가 되어 그 뒤 요소의 경로에서 빈칸만 바뀐 것이다.

이 기계에는 docparse 쪽 칸 글이 없어 「31건 칸 글 완전 일치 38,754가 나빠지지 않음」을 직접 잴 수 없었다. 대신 잴 수 있는 것을 쟀고(회사 표본 13건, dff43a0 사본과 5c5651a와 같은 사본, `data/bench/compatfix9/cell-compare.out`), 지휘자가 이 값으로 넣기로 정했다.

| 값(13건 합계) | 고치기 전 | 고친 뒤 |
|---|---|---|
| `read_table_grid` 칸 / 바뀐 칸 | 24,604 / - | 24,604 / 1,681(6.8%) |
| 표 서식 `CellLook.text` / 바뀐 것 | 24,604 / - | 24,604 / 1,681 |
| 기본 출력 표 칸 / 바뀐 칸 | 21,727 / - | 21,727 / 1,390 |
| 표 밖 요소 / 바뀐 것(선 없는 행을 편 문단) | 7,522 / - | 7,522 / 67 |
| 바뀐 것 가운데 공백 밖 글자나 줄 수가 다른 것 | - | 0 |
| 끝이 `\n` / 처음이 `\n` / 안에 빈 줄 / `\n`만 / 공백 글자만 있는 줄이 든 칸 | 98 / 46 / 112 / 20 / 0 | 98 / 46 / 112 / 20 / 0 |
| 앞뒤 빈칸이 있는 줄이 든 칸 / 빈칸 묶음이 든 칸 | 1,351 / 806 | 0 / 0 |

다섯 가지 칸 모양은 3차 대조가 docparse 31건에서 센 항목(131 / 77 / 162 / 22 / 0)과 같은 정의이고, 13건 값은 고치기 전후가 같다. 13건의 바뀐 칸 비율 6.8%는 31건의 「공백만 다름」 비율 8.9%(3,812/42,654)보다 작다. 다음 대조에서 31건 칸 글 완전 일치 수와 표 격자 입력 시험 4건이 나빠지지 않았는지 보도록 mapping.md 「5차 대조 뒤 남은 항목」 1번에 적었다. 결과가 나쁘면 5c5651a만 되돌린다.

그 뒤 form11 노드(2026-12-07)가 hwp5 칸 문단에도 문단 글과 같은 낱자 붙이기(「성    명 :」→「성명 :」 꼴)를 더했다. 회사 양식 구조 자료의 docparse `read_table_grid` 칸 글이 그렇게 붙어 있었기 때문이다(측정함). 이 절의 공백 접기와 앞뒤 걷기, 탭만 있는 문단을 빈 줄로 두는 규칙은 그대로이고, hwpx·오피스 칸 글은 붙이지 않는다. 바뀐 칸 수와 빈 날짜 칸 같은 과잉은 docs/mission/form11.md에 있다.

## 표 서식 열린 변 값과 나머지 표 시험

열린 변 값 `''` 대 `None`은 고치지 않았다. 계약 JSON에는 `cell_look_for`의 시그니처만 있고 `text` 인자의 쓰임이 없으며, 보고서에도 agent-w가 표 서식을 찾는 열쇠 규칙이 없어 어느 쪽을 고쳐야 `''`가 되는지 근거가 없다. 13건에서 `read_table_grid`의 표 1,190개·칸 24,604개는 모두 서식이 있었고, `build_document` 기본 출력의 표 879개 가운데 165개만 `tables` 열쇠에 바로 맞지 않았다. 165개는 모두 선 없는 행으로 나뉜 조각(「표 기록 번호:첫 행」 꼴)이다. 지휘자 결정으로 이 측정과 함께 mapping.md 「5차 대조 뒤 남은 항목」 2번에 남겼고, 회사에 실패 단언 전문을 따로 요청했다.

문맥 수 15 대 14와 추출기를 바꿔 끼우는 시험 2건도 근거가 없어 같은 절 3·4번에 남겼다.

## 시험

새 시험은 모두 고치기 전 사본(`git archive`로 푼 출발 커밋의 `src`를 `PYTHONPATH` 앞에 둠)에서 단언 실패를 확인한 뒤 고쳤다.

| 시험 | 고치기 전 | 고친 뒤 |
|---|---|---|
| `test_req_cmp_005_view_calls.py::test_rea_layout_carries_the_docparse_version_agent_w_records` | `'1.0.0.dev0+docengine.0.0.1' == '0.4.0'` 단언 실패 | 통과 |
| `test_req_cmp_005_agentw_call_shapes.py::test_02_docengine_version_is_readable_under_its_own_name` | 이름이 없어 `AttributeError`(준비 오류라 RED로 치지 않음). 고친 뒤 `engine_version`이 `0.4.0`을 내게 깨면 `'0.4.0' == '0.0.1'` 단언 실패 | 통과 |
| `test_req_cmp_002_parse_error_codes.py::test_unreadable_file_of_a_format_needing_parts_says_the_parts_are_missing`(4건) | 네 입력 모두 `DocumentParseError is FormatNotInstalledError` 단언 실패 | 통과 |
| `test_req_cmp_002_parse_error_codes.py::test_readable_pdf_is_still_read_without_the_parts_error` | 고치기 전에도 통과(지키는 시험). 모든 pdf를 거절하게 깨면 실패 | 통과 |
| `test_req_cmp_004_table_grid.py::test_cell_lines_fold_space_runs_and_drop_edge_spaces` | d27 신청 문구 칸의 앞 빈칸 셋에서 단언 실패 | 통과 |
| `test_req_cmp_004_table_grid.py::test_cell_paragraph_of_only_tabs_stays_an_empty_line`(1라운드 검토) | 046e1d3 작업 폴더(고치기 전)에서 `'\t\t' == ''` 단언 실패 | 통과 |
| `test_req_cmp_002_parse_error_codes.py::test_encrypted_pdf_stays_an_encrypted_error_not_a_parts_error`, `test_limit_error_of_a_format_needing_parts_stays_a_parse_error`(6건, 1라운드 검토) | 고치기 전에도 통과(지키는 시험). `translate_parse_error`에서 code 조건을 뺀 변이 사본에서 7건 모두 실패 | 통과 |

기존 시험의 기대값은 지휘자 승인을 받고 세 곳을 바꿨다.

- `test_req_cmp_005_agentw_call_shapes.py::test_02_installed_docparse_version_is_readable`: 기대 판을 `1.0.0.dev0+docengine.<판>`에서 `0.4.0`으로 바꿨다(운영자 결정이 곧 바뀐 기대다).
- `test_req_cmp_004_note_groups.py::test_every_d10_note_text_comes_out_exactly_once`: 칸 안 각주 50개의 기대 블록에 3차 대조 1.6절 규칙을 시험 안에서 따로 적용했다(구현 함수를 쓰지 않음). 224·50 개수와 나머지 단언은 그대로다. 구현이 U+00A0을 접지 않게 깨면 이 시험이 실패한다(`... ?.\xa0World J ...: 0 != 1`).
- `test_req_cmp_004_output_shape.py::test_markdown_chunks_keep_the_head_row_of_tables_whose_rows_pass_the_ceiling`: 표를 고르는 머리 행 조건을 「현  행」(빈칸 둘)에서 「현 행」으로 바꿨다. 표 10개와 머리 행 유지 단언은 그대로다.

## 출력 비교

측정은 커밋별 `git archive` 사본과 `PYTHONPATH`로 돌렸다. 스크립트는 `data/bench/compatfix9/measure_c2.py`(together8 `measure8.py`의 문서 목록을 쓰고, 문서·청크·plain 청크·표 격자 repr의 SHA-256과 글의 공백을 모두 걷은 구조의 SHA-256을 적음)와 `hash_compare.py`다. 결과는 `data/bench/compatfix9/c2-hash-compare.out`에 있다.

| 비교 | 13건(끔·켬) | H1 545건(끔) |
|---|---|---|
| dff43a0 대 together8 ee367f3: 문서·청크·plain·표 격자 해시 | 끔·켬 모두 13건 같음 | 545건 같음 |
| 5c5651a 대 dff43a0: 해시가 같은 문서(문서 / 표 격자 / 청크 / plain) | 1 / 1 / 6 / 6 | 350 / 343 / 491 / 491 |
| 같은 비교, 공백을 걷은 해시(문서 / 표 격자) | 13 / 13 | 545 / 545 |
| 같은 비교, 공백을 걷은 해시(청크 / plain) | 6 / 6 | 491 / 491 |

dff43a0(parser_version과 참고 문서 사유)은 hwp 출력을 바꾸지 않는다. 이 표의 「공백을 걷은 해시」는 탭을 포함한 모든 공백 글자(`\s`)를 걷어 잰 값이라, 탭만 있는 칸 줄의 차이를 가리지 못했다. 항목마다 잰 위 「칸 줄 공백」 표에 따르면 5c5651a는 H1 칸 5개에서 탭을 남겼고, d2595a0부터 문서와 표 격자에서 바뀌는 것은 빈칸·U+00A0·U+3000뿐이다. 청크는 칸 글이 짧아져 상한 안에 들어가는 글이 달라지므로, 공백을 걷어도 다른 문서가 있다. 그런 문서(13건 7건, H1 54건)를 `chunk_diff.py`로 나눠 보면 청크를 모두 이은 글은 공백을 빼면 모두 같다. H1 54건 가운데 46건은 청크 수가 같고 청크마다 공백을 뺀 글·절 경로·쪽이 같다. 공백을 걷은 해시가 다른 까닭은 글 길이를 따르는 글자 수(`char_count`)로 보이지만 필드별로 비교하지는 않았다. 나머지 8건은 청크 경계가 옮겨졌고, 그 가운데 2건은 markdown 청크 수가 바뀌었다(54건 합계 3,406 → 3,404, 절 경로 청크 2,949 → 2,948). 13건에서는 d07·d10·d11의 경계가 옮겨졌고 d11 청크가 293에서 292로 줄었다. 지휘자와 정한 대로 이 변화는 칸 글에서 파생하는 바뀐 필드로 본다.

## check_compat

5c5651a와 같은 사본으로 돌렸다(`data/bench/compatfix9/check-*-clean.out`).

| 검사 | 결과 |
|---|---|
| `tools/check_compat.py names` | 통과 31, 결함 0 |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 |
| `tools/check_compat.py shapes`(표본 law_17649223) | 표본 구조 차이 15, 비교하지 못한 항목 0. dff43a0 사본과 출력이 같다. 15개는 together4가 같은 표본에서 기록한 수이고 계약 시험의 허용 목록 안이다 |

## 전체 확인

첫 네 줄 아래는 5c5651a 작업 폴더에서 돌렸다(문서 두 파일만 커밋 전 변경). 시험 환경 변수는 together8과 같고, 뷰어는 `npm ci && npm run build`로 만들었으며, 프로젝트 `data`의 하위 항목을 worktree `data/`에 기호 링크로 연결했다.

| 확인 | 결과 | 출력 |
|---|---|---|
| 전체 pytest(1라운드 검토 반영 뒤 d3e358d, 문서 두 파일만 커밋 전 변경) | 통과 2,899, 실패 0, 건너뜀 0(32분 18초) | `data/bench/compatfix9/pytest-full-d3e358d.out` |
| `test_req_cmp_*`(d3e358d) | 통과 457, 실패 0 | `data/bench/compatfix9/pytest-cmp-d3e358d.out` |
| check_compat(d3e358d 사본): names / signatures / shapes | 통과 31·결함 0 / 통과 30·결함 0·검사불가 0 / 표본 구조 차이 15·비교 못 함 0(5c5651a 사본과 출력 같음) | `data/bench/compatfix9/check-*-d3e358d.out` |
| ruff check·format, mypy src(d3e358d) | 통과, 352개 파일 그대로, 150개 파일 문제 없음 | `data/bench/compatfix9/ruff-*-d3e358d.out`, `mypy-d3e358d.out` |
| 전체 pytest(Python 3.12) | 통과 2,891, 실패 0, 건너뜀 0(33분 2초) | `data/bench/compatfix9/pytest-full-5c5651a.out` |
| `test_req_cmp_*`(칸 공백 규칙을 넣은 뒤, 기존 시험 두 곳을 고치기 전) | 447 통과, 2 실패. 두 실패는 위 「시험」의 기대값 변경으로 풀렸다 | 이 노드의 실행 출력 |
| `ruff check src tests tools`, `ruff format --check src tests tools` | 통과, 352개 파일 그대로 | `data/bench/compatfix9/ruff-check.out`, `ruff-format.out` |
| `mypy src` | 150개 파일 문제 없음 | `data/bench/compatfix9/mypy.out` |

## 남은 것

- mapping.md 「5차 대조 뒤 남은 항목」 1~6번: 칸 줄 공백 규칙의 회사 확인, 열린 변 값, 문맥 수, 추출기 바꿔 끼우기 2건, 참고 문서 시험 입력과 사유 대응, rea 서식 판 표기.
- 이 노드는 agent-w 시험을 돌리지 못했으므로 실패 6건(parser_version 2, 칸 글 들여쓰기 1, 참고 문서 사유 1과 그 밖의 표 서식 2)이 실제로 풀렸는지는 확인하지 못했다.
