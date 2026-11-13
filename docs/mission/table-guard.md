# mission-1 table-guard 노드: 표 크기를 속인 입력의 메모리 증폭 막기

`review-fixes` 노드의 조사(`docs/mission/review-fixes.md`의 「다른 형식의 표 크기 증폭」)에서, 파일에 적힌 표의 행·열 수나 시트 범위를 그대로 격자 크기로 쓰는 곳이 드러났다. 이 노드는 그 값을 믿지 않고 실제 칸 수와 비교하는 기준 하나를 두고, 정본을 만드는 엔진과 정본을 받아 격자를 만드는 뒤쪽 코드에 같은 기준을 건다. 브랜치는 `mission/table-guard`다.

## 출발점

`feat/001-m0-m1-foundation`(6c62584)에서 갈라진 뒤 세 브랜치를 차례로 `--no-ff`로 합쳤다. c2의 「고치기 전」은 세 번째 병합 커밋 `2606753`이다.

| 병합 | 커밋 | 충돌과 푼 방법 |
|---|---|---|
| `mission/review-fixes`(d225a2c) | 94a88a5 | 없음 |
| `mission/compat-contract`(670c062) | 83c13ef | 시험 2개. compat-contract가 계약에 맞춰 다시 쓴 시험 본문을 쓰고, review-fixes의 `corpus_root()`와 `corpus` 표시를 얹었다 |
| `mission/hwp-headings`(2eadec5) | 2606753 | `engines/hwpx/document.py`: 상한 감시기와 표·칸 정보(review-fixes)에 문단 겉모양 제목(hwp-headings)을 얹었다. markdown 시험: 두 쪽 시험을 모두 넣었다 |

## 기준

`src/docengine/model/grid.py`의 `GridBudget`이 문서 하나에서 만들 표 격자를 센다. 값의 근거는 `src/docengine/engines/limits.py`의 「표 격자 기준」 주석에 적었다. 기준을 model에 둔 이유는 model·view가 engines를 import하지 못하는 구성요소 규칙(정의서 3.1, `test_req_nfr_060`) 때문이다. 엔진은 `LimitGuard.grids`로 같은 `GridBudget`을 쓴다.

- 자리 수: 행 × 열. 칸 병합이 선언된 격자 밖으로 나가면 그 끝까지 넓혀 세고, 병합 넓이의 합이 더 크면 그 합을 쓴다(`grid_slots`). 병합 크기를 속인 입력과 겹친 병합도 같은 수로 잡는다.
- 표 하나: 자리 수 ≤ 16 × 실제 칸 수 + 65,536. 시트는 값 칸 수를 실제 칸 수로 쓴다.
- 문서 하나: 자리 수 합 ≤ 4,000,000. 표를 여러 개로 나누거나 시트를 여러 장 두어 표마다의 기준을 피하는 입력을 막는다.
- 자리마다 되풀이해 넣는 글자: 문서 하나에서 3,200만 자 이하. 시트 이름은 1,024자 이하. 「자리마다 복제되는 글자」 절에 근거가 있다.

### 근거: 정상 문서 분포

2606753에서 정상 문서 1,346건(H1 548건, ods 42건, xlsx 353건, docx·pptx·odt·odp 203건, ODL PDF 200건)을 읽어 표마다 자리 수와 칸 수를 뽑았다. 읽은 1,314건의 표 8,321개와 시트 828장이 대상이다. 나머지 32건은 고치기 전에도 읽지 못한 문서다(손상 23, 암호 6, 엔진 멈춤 1, 형식 아님 1, xlsx 기록 상한 1).

자리 ÷ 칸은 표의 자리 수(위 정의)를 정본 칸 요소 수로 나눈 값이다.

| 형식 | 문서 | 표 | 자리÷칸 최댓값 | 자리÷칸 99번째 백분위 | 표 하나 자리 최댓값 | 문서 자리 합 최댓값 |
|---|---|---|---|---|---|---|
| hwp(H1) | 545 | 6,556 | 11.1 | 3.7 | 52,770 | 52,770 |
| docx | 74 | 1,137 | 11.8 | 2.1 | 30,240 | 118,572 |
| xlsx | 325 | 491 | 4.0 | 1.4 | 353,052 | 379,130 |
| ods | 41 | 54 | 1.1 | 1.0 | 5,760 | 5,760 |
| pdf(ODL) | 200 | 46 | 1.6 | 1.6 | 126 | 127 |
| odt | 43 | 24 | 2.0 | 1.3 | 40 | 55 |
| odp | 32 | 4 | 1.1 | 1.1 | 63 | 100 |
| pptx | 54 | 9 | 1.1 | 1.1 | 63 | 63 |

시트 형식은 엔진이 값 칸 범위의 빈 자리마다 칸 요소를 채우므로 정본의 비율이 1에 가깝다. 그래서 엔진이 검사할 때는 값 칸 수를 실제 칸 수로 쓰고, 시트 828장에서 따로 측정했다. 정본 표 자리 ÷ 값 칸 최댓값은 125(49156.xlsx, 12,635자리에 값 칸 101개), 시트 보기(A1부터 그리는 격자) 자리 ÷ 값 칸 최댓값은 690(62629_toMerge.xlsx, 2,070자리에 값 칸 3개)이다. 둘 다 여유 65,536자리 안에 든다. 65,536자리를 넘는 시트에서 여유를 빼고 필요한 배수는 최대 6.39(65016.xlsx, 353,052자리에 값 칸 44,975개)다.

값을 고른 이유는 다음과 같다.

- 배수 16: 정상 문서에서 필요한 최대 배수 6.39의 2.5배다. hwp·docx 표의 최댓값 11.8도 넘는다.
- 여유 65,536: hwp5 표 레코드의 행·열 수가 UINT16이라 한 변이 이 값을 넘을 수 없다. 이 노드가 측정한 경로에서 이만큼의 자리는 최대 207MiB(성긴 ods 65,568자리) 안에서 처리됐다(아래 측정). 작은 표·시트는 칸 수와 상관없이 받는다.
- 문서 상한 400만: 정상 문서 최댓값 379,130의 10.5배다. xlsx(시트 범위 넓이 60만)와 csv(칸 60만)의 기존 기록 상한보다 크므로 그 형식에서 지금 받는 문서를 새로 막지 않는다.

## 격자를 만드는 곳과 조치

엔진은 정본을 만들 때 막고, 정본을 받아 격자를 만드는 뒤쪽 코드는 같은 기준을 다시 건다. 정본 JSON을 직접 올리는 길(`/v1/render`, `/v1/locate`, `from_json`)은 엔진을 거치지 않기 때문이다. 기준을 넘으면 모두 `ParseError(LIMIT_EXCEEDED)`이고, 서버는 이 오류를 다른 상한 오류와 같은 응답으로 바꾼다. docparse는 `DocumentParseError("LIMIT_EXCEEDED: …")`로 바꾼다.

| 곳 | 격자를 만드는 방식 | 조치 |
|---|---|---|
| `engines/hwp/engine.py` `convert` | 표 레코드의 UINT16 행·열 수와 칸 머리의 병합 크기를 `TableInfo`·`CellInfo`에 그대로 넣는다. 엔진 안에서는 격자를 만들지 않는다 | 정본을 내기 전에 `check_table_grids`. 넘으면 LIMIT_EXCEEDED |
| `engines/pdf/engine.py` | 쪽마다 격자 자리를 4만으로 막지만, 쪽을 넘어 이은 표는 쪽 수만큼 행이 늘어난다(측정: 아래) | `merge_split_tables` 뒤에 `check_table_grids` |
| `engines/grid_model.py`(xlsx·ods 공통) | 값 칸을 감싸는 범위의 자리마다 칸 요소를 만들고, 병합마다 덮인 자리 집합을 만든다 | `check_sheet_grid`: 범위 넓이와 병합 넓이 합을 값 칸 수와 비교한다. xlsx는 `read_worksheet` 직후, ods는 `read_sheet`에서 범위가 정해진 직후(행 높이를 펼치기 전)에 부른다 |
| `engines/odf/sheet.py` | 기록 수에 값 칸만 세어, 빈 자리 칸 요소가 상한 밖에서 메모리를 채웠다 | 빈 자리도 값 칸과 같은 무게(3)로 기록 수에 센다. xlsx는 이미 범위 넓이를 센다 |
| `understand/markdown.py` `blocks_of` | `_plain_grid`(칸 있는 행 × 열 수), `_flattened_grid`(행 × 열 전체) | 입구에서 `check_table_grids`. `to_markdown`과 `chunk`가 모두 이 함수를 거친다 |
| `view/flow.py` `_sheet_table` | 시트·격자 보기가 A1부터 가장 먼 칸까지 빈 칸을 쓰고, 병합마다 덮인 칸 집합을 만든다 | 그릴 범위와 그 안의 병합 넓이를 칸 수와 비교한다. `grid_html`은 시트 합을 문서 상한에 센다 |
| `view/docling.py` `docling_document` | 격자는 만들지 않지만 `num_rows`·`num_cols`와 칸 끝 위치를 그대로 내보내, 받는 쪽이 그 크기로 격자를 만든다 | 입구에서 `check_table_grids` |
| `src/docparse/render.py` `render_text` | `num_rows × num_cols` 격자를 만든다. 요소 목록은 호출자가 직접 만들 수도 있다 | 같은 기준(`GridBudget`) |
| `src/docparse` `build_document`·`read_table_grid` | 격자를 만들지 않는다. 칸 목록과 행·열 수만 옮긴다 | `api.parse`를 거치므로 엔진 검사가 막는다. 그 결과로 격자를 만드는 `render_text`·`chunk_document`(markdown을 거침)가 다시 막는다 |
| `model/traverse.py` `table_grid_problems` | 모든 자리와 칸마다 병합 자리를 돈다. 제품 경로에서는 부르지 않고 시험에서만 쓴다 | 기준을 넘으면 문제 한 줄을 내고 자리를 돌지 않는다 |

격자를 만들지 않는다고 확인한 곳: `link.locate_cell`(칸 범위와 비교만 한다), `link`의 글자 범위(글리프 묶음의 글자 번호), `view/flow.py` `_table`과 `markdown._html_table`(칸 수에 비례한다), `docparse/_okf.py`(칸 목록만 만든다), `docparse/chunk/merge.py`(정본을 다시 만들어 markdown으로 넘긴다), 뷰어 TypeScript(서버가 만든 HTML을 그린다). docx·pptx·odt·odp·html·csv·md 엔진의 표는 이 노드에서 바꾸지 않았다. 이 엔진들은 빈 자리마다 채움 칸 요소를 만들므로 정본에서는 자리 수와 칸 수가 같고, 뒤쪽 검사의 표마다 기준에 걸리지 않는다. 두 번째 검토는 이 엔진들의 채움 칸으로 1~2KB 입력이 2GiB를 넘는 것을 측정했다(「이 노드가 막지 못한 길」 절).

형식마다 LIMIT_EXCEEDED로 끝내기로 한 이유는 다음과 같다. hwp5는 칸 위치와 병합 크기도 같은 파일에서 오므로, 행·열 수를 칸이 차지한 범위로 줄여도 그 범위 역시 믿을 근거가 없다. ods·xlsx는 범위가 값 칸 자체의 위치라 값 칸을 버리지 않고는 줄일 수 없다. pdf는 엔진이 만든 격자라 정상 문서에서는 닿지 않는다(ODL 200건 최댓값 127자리).

## 정상 문서 비교(c2)

고치기 전(2606753)과 고친 뒤(7dce0e1)에 같은 1,346건을 읽어, 문서마다 다음 출력의 sha256을 비교했다. 정본 JSON(처리 시간이 든 `engine_log`만 뺐다), `to_markdown()`, `to_markdown(table_style="flatten")`, `export_docling()`, 모든 시트의 `render_sheet()`이다. 두 실행 모두 주소 공간 3.5GB 상한을 건 프로세스 하나에서 차례로 읽었다.

| 묶음 | 문서 | 출력이 같은 문서 | 다른 문서 | 새로 LIMIT_EXCEEDED가 난 문서 |
|---|---|---|---|---|
| H1(hwp5) | 548 | 548 | 0 | 0 |
| ods | 42 | 42 | 0 | 0 |
| xlsx | 353 | 353 | 0 | 0 |
| docx·pptx·odt·odp | 203 | 203 | 0 | 0 |
| ODL PDF | 200 | 200 | 0 | 0 |

읽지 못한 32건은 두 실행에서 오류 코드와 메시지도 같다. 그 가운데 `sample_hwp__big_file.hwp`는 두 실행 모두 주소 공간 상한에서 rea-hwp가 `MemoryError`로 멈춘 `ENGINE_CRASH`다(이 노드와 상관없이 있던 일이다).

복제 비용 기준을 더한 뒤(3861b62) 같은 방법으로 다시 비교했다. html 엔진도 바꿨으므로 html 43건과 csv 54건을 더해 1,443건을 2606753과 비교했다.

| 묶음 | 문서 | 출력이 같은 문서 | 다른 문서 | 새로 LIMIT_EXCEEDED가 난 문서(출력 경로 포함) |
|---|---|---|---|---|
| H1(hwp5) | 548 | 548 | 0 | 0 |
| ods | 42 | 42 | 0 | 0 |
| xlsx | 353 | 353 | 0 | 0 |
| docx·pptx·odt·odp | 203 | 203 | 0 | 0 |
| ODL PDF | 200 | 200 | 0 | 0 |
| html | 43 | 43 | 0 | 0 |
| csv | 54 | 54 | 0 | 0 |

## 시험(c3)

시험은 `tests/acceptance/test_req_eng_004_table_grids.py` 26건이다. 메모리를 많이 쓸 수 있는 입력(c1의 hwp·ods, ods 빈 자리 입력)은 주소 공간 3.5GB를 건 하위 프로세스에서 읽고 결과 코드와 최대 RSS를 단언한다.

「수정 없이는 실패」는 두 방법으로 확인했다. 먼저 고치기 전 소스(2606753을 `git archive`로 푼 사본)를 `PYTHONPATH`로 앞세워 처음 24건을 돌렸다. 20건이 실패했고(단언 실패 18건, 아직 없는 상수를 import하다 실패 2건), 4건은 정상 입력이 그대로 읽히는지 보는 시험이라 통과했다. 다음으로 고친 곳 하나만 되돌린 사본을 14군데마다 만들어 해당 시험을 돌렸고, 모두 실패했다.

| 되돌린 곳 | 실패한 시험 | 실패 출력 |
|---|---|---|
| hwp5 엔진 검사 | `test_hwp5_wide_table_with_few_cells_is_limit_exceeded_at_parse`, `test_hwp5_cell_span_past_the_table_is_limit_exceeded_at_parse` | `DID NOT RAISE ParseError` |
| pdf 엔진 검사 | `test_pdf_table_stitched_over_pages_is_limit_exceeded_at_parse` | `DID NOT RAISE ParseError` |
| xlsx 시트 검사 호출 | `test_xlsx_sheet_range_with_two_values_is_limit_exceeded_at_parse` | `DID NOT RAISE ParseError` |
| ods 시트 검사 호출 | `test_ods_sheet_range_with_two_values_is_limit_exceeded_at_parse` | `DID NOT RAISE ParseError` |
| ods 빈 자리 기록 수 | `test_ods_empty_slots_count_as_records_like_value_cells` | `assert 'OK' == 'LIMIT_EXCEEDED'` |
| markdown 입구 검사 | markdown 시험 4건 | `DID NOT RAISE ParseError` |
| 시트 보기 검사 | `test_sheet_view_of_uploaded_cells_far_apart_is_limit_exceeded` | `DID NOT RAISE ParseError` |
| docling 내보내기 검사 | `test_docling_export_of_wide_table_is_limit_exceeded` | `DID NOT RAISE ParseError` |
| docparse `render_text` 검사 | `test_docparse_render_text_of_wide_table_is_parse_error` | `DID NOT RAISE DocumentParseError` |
| `table_grid_problems` 검사 | `test_invariant_check_reports_the_limit_instead_of_every_empty_slot` | `assert 99999 == 1` |
| 문서 자리 합 상한 | `test_markdown_tables_each_allowed_but_over_the_document_total_are_limit_exceeded` | `DID NOT RAISE ParseError` |
| 표 하나 허용 경계(허용 값을 1 줄임) | `test_markdown_table_at_the_allowed_size_is_written_and_one_more_slot_is_not` | 허용 크기 표에서 `ParseError: … 자리 65552개가 … 허용하는 65551개를 넘었다` |
| 격자 밖으로 나간 칸 범위 | `test_docling_export_of_cell_placed_past_the_table_is_limit_exceeded` | `DID NOT RAISE ParseError` |
| 병합 넓이 합 | `test_markdown_overlapping_cell_spans_are_limit_exceeded` | `DID NOT RAISE ParseError` |

## 고치기 전 재측정

검토 기록의 재현 입력을 2606753에서 다시 측정했다(주소 공간 상한을 건 프로세스, 한 번에 하나). 2GiB를 넘을 경로는 주소 공간을 2.4GB로 낮춰 넘는지만 확인했다.

| 입력 | 경로 | 결과 | 호출자·엔진 최대 RSS(MiB) |
|---|---|---|---|
| hwp 64,000B, 11×5 표 → 4000×4000 | `api.parse` | OK | 54 · 81 |
| 같은 표 → 4000×4000 | flatten | OK, 4,804만 글자 | 417 · 81 |
| 같은 표 → 10000×10000 | flatten | OK, 3억 9만 글자(주소 공간 2.4GB) | 1,772 · 81 |
| 같은 표 → 10000×10000 | `read_table_grid` 뒤 `render_text` | OK, 1억 자리, 3억 글자(2.4GB) | 1,682 · 81 |
| ods 756B, 10000×100, 값 칸 2 | `api.parse` | 주소 공간 2.4GB에서 `MemoryError` | 2,283 · - |
| ods 778B, A1이 20000×1000 병합 | `api.parse` | 엔진이 `MemoryError`로 `ENGINE_CRASH` | 50 · 2,243 |
| 합성 PDF 100쪽, 쪽마다 칸 4개·자리 38,808 | `api.parse` | OK, 쪽을 넘어 이은 표 하나가 19,800×196 자리·칸 400개 | 54 · 72 |
| 같은 PDF | flatten / `render_text` | OK, 2,527만 / 1,168만 글자 | 134 / 106 |

PDF는 「쪽 수 × 4만 자리」 추론이 맞았다. 다만 이 기계에서 쪽당 0.47초가 걸려, 처리 시간 상한(240초) 안에 들어가는 500쪽 안팎에서는 flatten이 2GiB에 닿지 않는다고 추론한다(100쪽 134MiB에서 늘린 값, 측정하지 못함). 더 빠른 기계에서는 쪽이 더 들어가므로 같은 기준으로 막았다.

## 모양별 측정(c1)

7dce0e1(일부는 같은 동작의 bb637bf)에서 주소 공간 3.5GB를 건 프로세스로 한 번에 하나씩 측정했다. 경로는 `api.parse`(parse), `to_markdown()`(md), `to_markdown(table_style="flatten")`(flatten), `api.chunk`(chunk), `export_docling`(docling), 모든 시트의 `render_sheet`(sheet), 격자 보기 `render_page(…, "html")`(grid), docparse `read_table_grid` 뒤 `render_text`(render_text)다. 「LIMIT」은 LIMIT_EXCEEDED로 끝났다는 뜻이다. RSS는 그 입력의 경로 가운데 최댓값이다.

hwp 입력은 table-bug.hwp(64,000B, 표 17개)에서 표 레코드나 칸 머리만 고쳤다. 「여러 표」는 hwpctl_API_v2.4.hwp(262,144B, 표 267개), 「칸 몇백 개」는 table_scattered_header_rowbreak.hwp(204,800B, 238×13 표에 칸 528개)에서 만들었다.

| 모양 | 입력 | 크기(B) | 결과 | 호출자 RSS | 엔진 RSS | 메시지 |
|---|---|---|---|---|---|---|
| 행·열 모두 큼(c1 입력) | h_10000.hwp | 64,000 | 6경로 모두 LIMIT | 52 | 79 | 자리 1억 개가 칸 40개로 허용하는 66,176개를 넘었다 |
| 행만 큼(65,535×5) | h_rows.hwp | 64,000 | 6경로 모두 LIMIT | 52 | 100 | 자리 327,675개 |
| 열만 큼(11×65,535) | h_cols.hwp | 64,000 | 6경로 모두 LIMIT | 52 | 81 | 자리 720,885개 |
| 병합 크기만 큼(첫 칸 65,535×65,535) | h_span.hwp | 64,000 | 6경로 모두 LIMIT | 52 | 100 | 자리 4,294,836,279개 |
| 중첩 표 안에서 큼(4×1 → 10000×10000) | h_nested.hwp | 64,000 | 6경로 모두 LIMIT | 52 | 79 | 표 s0.p76.c0/r0c1/p0.c0 |
| 칸 528개, 범위만 큼(10000×13) | h_hundreds.hwp | 204,800 | 6경로 모두 LIMIT | 66 | 189 | 자리 130,000개가 허용 73,984개를 넘었다 |
| 칸 528개, 허용 바로 아래(5691×13) | h_hundreds_at.hwp | 204,800 | 6경로 모두 OK | 128 | 213 | |
| 한 표 허용 바로 아래(13235×5) | h_at.hwp | 64,000 | 6경로 모두 OK | 61 | 82 | |
| 한 표 허용 바로 위(13236×5) | h_above.hwp | 64,000 | 6경로 모두 LIMIT | 52 | 80 | 자리 66,180개가 허용 66,176개를 넘었다 |
| 17개 표를 모두 허용 최대로(합 90만) | h_all_at.hwp | 64,000 | 6경로 모두 OK(163초) | 92 | 107 | |
| 여러 표에 나눠 행으로 늘림(합 420만) | h_split_over.hwp | 262,144 | parse LIMIT(처리 시간 240초) | 52 | 200 | rea-hwp 조판이 늘어난 행을 도는 데 걸림. 나머지 경로는 같은 이유로 측정하지 않았다 |
| 여러 표에 나눠 열로 늘림(합 420만) | h_wide_split_over.hwp | 262,144 | 6경로 모두 LIMIT | 61 | 206 | 문서 상한 400만을 넘었다 |
| 여러 표에 나눠 열로 늘림(합 399만) | h_wide_split_under.hwp | 262,144 | 6경로 모두 OK | 214 | 215 | flatten 2,609만 글자 |
| 시트 범위만 큼(c1 입력, 10000×100) | o_corner_10000x100.ods | 756 | 5경로 모두 LIMIT | 51 | 51 | 자리 100만 개가 칸 2개로 허용하는 65,568개를 넘었다 |
| 행만 큼(1,048,576×2) | o_rows.ods | 748 | 5경로 모두 LIMIT | 51 | 51 | 자리 2,097,152개 |
| 열만 큼(3×16,384) | o_cols.ods | 759 | 5경로 모두 OK | 165 | 121 | 여유 안의 크기 |
| 병합만 큼(값은 A1 하나, 1000×1000 병합) | o_merge_only.ods | 734 | 5경로 모두 OK | 51 | 51 | 병합을 값 칸 범위로 자른다 |
| 병합 + 끝 칸(1000×1000) | o_merge_corner.ods | 773 | 5경로 모두 LIMIT | 51 | 51 | 자리 100만 개 |
| 병합 + 끝 칸(20000×1000, 검토 입력) | o_merge_all_20000x1000.ods | 778 | 5경로 모두 LIMIT | 51 | 51 | 자리 2천만 개 |
| 값 칸 301개, 범위만 큼(9999×100) | o_hundreds.ods | 767 | 5경로 모두 LIMIT | 51 | 51 | 자리 999,900개가 허용 70,352개를 넘었다 |
| 시트 30장, 장마다 허용 바로 아래 | o_sheets.ods | 912 | 5경로 모두 LIMIT | 51 | 349 | 기록 수 상한 140만(빈 자리를 센 결과) |
| 값 칸 하나를 16,384열 × 1,000행 반복 | o_repeat.ods | 743 | 5경로 모두 LIMIT | 51 | 185 | 기록 수 상한 140만 |
| 성긴 시트 허용 최대(16,392×4, 값 칸 2) | o_sparse_at.ods | 760 | 5경로 모두 OK | 207 | 132 | |
| 성긴 시트 허용 바로 위(16,393×4) | o_sparse_over.ods | 759 | 5경로 모두 LIMIT | 51 | 51 | 자리 65,572개가 허용 65,568개를 넘었다 |
| 밀집 시트 기준 바로 아래(10,000×46, 값 칸 30,001) | o_dense_under.ods | 765 | 5경로 모두 OK | 1,130 | 668 | 통과한 입력 가운데 가장 큰 RSS |
| xlsx 시트 범위만 큼(59000×10) | x_corner.xlsx | 1,377 | 5경로 모두 LIMIT | 51 | 51 | 자리 59만 개 |
| xlsx 값 칸 하나가 XFD1048576 | x_far_single.xlsx | 1,371 | sheet만 LIMIT, 나머지 OK | 51 | 51 | 시트 보기가 A1부터 171억 자리를 그리려 했다. 고치기 전에는 60초 안에 끝나지 않았다 |
| 쪽을 넘어 이은 표(100쪽) | p_100.pdf | 272,574 | 3경로 모두 LIMIT | 53 | 72 | 자리 3,880,800개가 칸 400개로 허용하는 71,936개를 넘었다 |
| 정본 JSON, 표 하나 10000×10000·칸 1 | j_wide.json | 850 | 4경로 모두 LIMIT | 51 | - | |
| 정본 JSON, 표 61개가 각각 허용 최대(합 3,998,672) | j_under.json | 33,630 | 4경로 모두 OK | 155 | - | md 3,599만 글자 |
| 정본 JSON, 같은 표 62개(합 4,064,224) | j_over.json | 34,177 | 4경로 모두 LIMIT | 51 | - | 문서 상한 |
| 정본 JSON, 시트 61장이 각각 보기 허용 최대 | j_grid_under.json | 6,831 | grid·sheet OK | 157 | - | 격자 보기 5,400만 글자 |
| 정본 JSON, 같은 시트 62장 | j_grid_over.json | 6,938 | grid LIMIT, sheet OK | 106 | - | `render_sheet`는 한 장씩 그리므로 장마다 기준만 본다 |

이 표의 모양 가운데 기준을 통과하면서 2GiB를 넘은 입력은 없었다. 통과한 입력 가운데 가장 큰 값은 밀집 ods의 호출자 1,130MiB다. 이 노드가 시도하지 않은 모양에서는 검토가 2GiB를 넘는 입력을 찾았다(「이 노드가 막지 못한 길」).

## 자리마다 복제되는 글자(검토 1차 결과 반영)

50d69af 검토에서 기준을 통과한 뒤 2GiB를 넘는 입력 두 가지가 나왔다. 둘 다 입력의 글 하나가 자리 수만큼 복제되는데, 기준은 자리 수만 셌기 때문이다.

- flatten은 병합 칸 글을 덮인 자리마다 넣는다. A1을 255×255로 병합하고 글 4,000자를 넣은 843바이트 ods의 flatten이 2억 6천만 글자, 호출자 1,543MiB였다.
- 시트 범위의 자리마다 생기는 칸 요소의 id·source_address가 「시트 이름!칸 주소」다. 값 칸 둘, 256×256 범위, 시트 이름 3,000자인 799바이트 ods에서 엔진이 1,631MiB를 썼다.

flatten이 병합 칸 글을 덮인 자리마다 넣는 동작은 REQ-PAR-004(「table_style=flatten 옵션은 병합을 펼친 GFM 표를 낸다」)와 기존 출력 그대로다. 정상 문서의 flatten 출력이 달라지지 않아야 하므로 복사 방식은 바꾸지 않고 비용으로 막았다.

### 기준

`GridBudget.add_text`가 자리나 칸마다 되풀이해 넣는 글자를 문서마다 세고, 3,200만 자(`MAX_GRID_TEXT`)를 넘으면 LIMIT_EXCEEDED를 올린다. 엔진은 `LimitGuard.grids`로, 뒤쪽 코드는 호출마다 새 `GridBudget`으로 센다.

| 복제되는 글 | 곳 | 세는 값 |
|---|---|---|
| 병합 칸 글(flatten) | `understand/markdown.py` `_flattened_grid` | 칸마다 글 길이 × 덮인 자리 수. 격자를 채우기 전에 센다 |
| 칸 id의 시트 이름(xlsx·ods) | `engines/grid_model.py` `check_sheet_grid` | 범위 자리 수 × 시트 이름 길이 |
| 반복 표기 칸의 글·값·글꼴 이름(ods) | `engines/odf/sheet.py` `_read_row` | 반복한 칸 수 × (표시 글 + 문자열 값 + 글꼴 이름). 반복이 없으면 글꼴 이름만 |
| 공유 문자열(xlsx) | `engines/xlsx/worksheet.py` `_finish_cell` | 공유 문자열을 쓰는 칸마다 (표시 글 + 값). 글꼴 이름도 세도록 썼지만 xlsx 칸 서식(`CellFormat`)에는 글꼴 이름이 없어 늘 0이다. 칸마다 들어가는 숫자 서식 문자열(`number_format`)과 그 서식으로 만든 표시 글은 세지 않는다 |
| html 채움 칸 id의 표 주소 | `engines/html_engine.py` `_filler_cells` | 빈 자리 수 × 표 주소 길이. 표 주소는 조상 태그 이름의 사슬이라 1,000자 태그 30겹이면 3만 자다 |
| 시트 보기의 고정 칸 style | `view/flow.py` `_sheet_table` | 고정 칸 수 × class·style 글자 + top·left 값 글자 |

시트 이름은 칸 말고도 시트에 놓인 도형 요소 id 앞에 붙는다. 그래서 이름이 1,024자를 넘으면 LIMIT_EXCEEDED로 끝낸다(`check_sheet_name`, xlsx·ods). OOXML·ODF 규격에는 길이 상한이 없다. Excel의 31자 제한도 쓰지 않았는데, 정상 표본 xssf-enum.xltx.xlsx의 시트 이름이 34자라 그 문서를 막게 되기 때문이다. 정상 시트 828장의 최댓값은 ods 145자(LibreOffice 외부 연결 시트 이름 `'file:///…'#Sheet1`)라 1,024자는 그 7배다. 규격 위반이 아니라 엔진이 받는 크기를 넘은 것이므로 CORRUPT가 아니라 LIMIT_EXCEEDED로 둔다.

### 근거: 정상 문서 분포

50d69af에서 정상 문서 1,443건(앞의 1,346건에 html 43건, csv 54건을 더함)을 읽어 문서마다 위 글자 수를 측정했다. 읽은 1,411건의 최댓값은 다음과 같다.

| 값 | 최댓값 | 문서 |
|---|---|---|
| flatten 병합 칸 글 복사(덮인 자리 × 글, 원래 칸 포함) | 2,856,987자 | govuk__UKGT_1.27.docx |
| 시트 칸 id의 시트 이름(범위 자리 × 이름 길이) | 7,217,508자 | 65016.xlsx |
| 시트 칸 글(모든 값 칸의 표시 글 + 값 + 글꼴 이름, 반복·공유만 세는 실제 기준보다 넓게 셈) | 4,097,168자 | no_drawing_patriarch.xlsx |
| 엔진 쪽 합(시트 이름 + 시트 칸 글) | 약 770만 자 | 65016.xlsx |

3,200만 자는 엔진 쪽 최댓값의 4.1배, flatten 최댓값의 11배다. 문서 상한 400만 자리보다 여유가 적은 것은 상한 바로 아래 입력의 메모리 때문이다. 시트 이름 480자 × 65,536자리 ods(3,146만 자)가 호출자 614MiB를 썼으므로, 상한을 두 배로 올리면 1GiB를 넘을 수 있다.

### 모양별 측정

3861b62 직전 작업 트리(같은 코드)에서 주소 공간 3.5GB, 한 번에 하나씩 측정했다. 경로는 앞 절과 같고 json(`api.to_json`, 서버 canonical 출력과 같은 직렬화)을 더했다. 검토의 재현 입력(o_span_*, o_name_*, j_span_100x61)은 검토 scratchpad의 생성기로 만든 파일 그대로다.

| 모양 | 입력 | 결과 | 호출자 RSS | 엔진 RSS |
|---|---|---|---|---|
| 병합 칸 글 4,000자 × 255×255(검토 결함 A) | o_span_4000.ods 843B | flatten만 LIMIT, 나머지 5경로 OK | 60 | 58 |
| 병합 칸 글 6,000자(검토) | o_span_6000.ods 853B | flatten만 LIMIT | 60 | 58 |
| 병합 칸 글 480자(상한 바로 아래) | o_span_480.ods | 6경로 OK | 232 | 58 |
| 표 61개 × 256×256 병합 × 글 100자(검토 정본 JSON) | j_span_100x61.json 52KB | flatten만 LIMIT | 116 | - |
| 같은 표 61개 × 글 9자(3,598만 자) | j_span_over.json | flatten만 LIMIT | 134 | - |
| 같은 표 61개 × 글 7자(2,798만 자, 문서 자리 상한 근처) | j_span_under.json | 7경로 OK | 281 | - |
| hwp 3×5 표 7개의 200자 칸을 254×252로 병합 | h_merged_text_over.hwp 33,792B | flatten만 LIMIT | 130 | 83 |
| 같은 표 2개(2,620만 자) | h_merged_text_under.hwp | 7경로 OK, flatten 2,620만 글자 | 205 | 83 |
| hwp 1×1 표의 16,994자 칸을 256×256으로 병합 | h_long_span_over.hwp | 7경로 OK | 67 | 100 |
| 시트 이름 1,000자 × 65,536자리(검토 결함 B) | o_name_1000.ods | 6경로 LIMIT | 51 | 51 |
| 시트 이름 3,000자·4,500자(검토) | o_name_3000.ods, o_name_4500.ods | 6경로 LIMIT(시트 이름 상한) | 51 | 51 |
| 시트 이름 100자(검토) | o_name_100.ods | 6경로 OK | 399 | 181 |
| 시트 이름 480자 × 65,536자리(상한 바로 아래) | o_name_480.ods | 6경로 OK | 614 | 370 |
| xlsx 시트 이름 1,000자 × 65,536자리 | x_name_over.xlsx | 6경로 LIMIT | 51 | 51 |
| xlsx 시트 이름 1,000자 × 31,684자리 | x_name_under.xlsx | 6경로 OK | 433 | 331 |
| xlsx 시트 이름 1,025자 | x_name_cap.xlsx | 6경로 LIMIT(시트 이름 상한) | 51 | 51 |
| ods 1,000자 칸을 200×200 반복 | o_repeat_over.ods 764B | 6경로 LIMIT | 51 | 51 |
| ods 1,000자 칸을 150×100 반복 | o_repeat_under.ods | 6경로 OK | 206 | 73 |
| xlsx 공유 문자열 1,000자를 칸 4만 개가 씀 | x_shared_over.xlsx | 6경로 LIMIT | 52 | 55 |
| 같은 문자열을 칸 1.5만 개가 씀 | x_shared_under.xlsx | 6경로 OK | 206 | 74 |
| html 1,000자 태그 30겹 안 40×40 표(채움 칸 1,560) | w_fill_over.html 60KB | 4경로 LIMIT | 51 | 51 |
| 같은 태그 안 33×33 표(채움 칸 1,056) | w_fill_under.html | 4경로 OK | 171 | 112 |
| 정본 JSON 시트, 1000×1000 보기를 모두 고정 | j_frozen_over.json | sheet·grid LIMIT, 나머지 OK | 79 | - |
| 같은 시트 600×600 | j_frozen_under.json | 7경로 OK, 보기 2,520만 글자 | 133 | - |

h_long_span_over는 칸 글이 200자(`LONG_CELL_LETTERS`)를 넘어 배치용 표로 판정되고, markdown이 배치용 표를 격자 대신 본문으로 쓰므로 복사가 일어나지 않는다. hwp 표의 병합 칸 글은 그래서 칸 하나당 200자 안팎까지만 복제된다. 이 표의 모양 가운데 통과하면서 2GiB를 넘은 입력은 없었다. 통과한 입력 가운데 가장 큰 값은 o_name_480.ods의 호출자 614MiB다. 두 번째 검토는 시트 이름이 이모지 480자이면 같은 자리 수에서 json이 1,193MiB라고 측정했다.

### 같은 꼴을 찾은 결과

자리나 요소마다 입력에서 온 문자열을 되풀이해 넣는 곳을 엔진·뒤쪽 코드에서 찾았다.

| 곳 | 판단 |
|---|---|
| 위 표의 여섯 곳 | 비용에 넣었다 |
| 시트 이름이 붙는 시트 요소·표 범위 id·시트의 도형 요소 id(ods) | 이름 길이만 1,024자로 묶었다. 도형 안 표의 채움 칸마다 이름이 복제되는 양은 세지 않아, 두 번째 검토에서 2GiB를 넘었다(「이 노드가 막지 못한 길」) |
| hwp5·pdf·md·txt 요소 id, docx·pptx·odt·odp 채움 칸 id | id에는 구조 번호(`s0.p3.c0/r1c2`, `b12/tbl0/r3c4`)만 들어간다. 다만 채움 칸 요소 자체의 수가 기록 상한으로 묶이지 않아 두 번째 검토에서 2GiB를 넘었다(「이 노드가 막지 못한 길」) |
| 캡션, 표 머리 | 표마다 한 번 내보낸다 |
| docling 내보내기, docparse `render_text` | 칸마다 한 번이다. `render_text`는 병합 칸 글을 시작 칸에만 둔다 |
| html 요소 id의 조상 태그 이름 사슬 | 채움 칸 말고도 모든 요소 id가 조상 태그 이름을 잇는다. 이 노드에서 세지 않았고, 두 번째 검토에서 2GiB를 넘었다(「이 노드가 막지 못한 길」) |
| 청크의 표 머리글 반복, key_value 형식의 칸마다 머리글 | 청크 나누기는 이 노드 범위 밖이라 세지 않았고, 두 번째 검토에서 2GiB를 넘었다(「이 노드가 막지 못한 길」) |

### 시험

새 시험 11건을 더했다(모두 37건). 50d69af 소스로 돌리면 9건이 `DID NOT RAISE ParseError`로 실패하고, 정상 동작을 보는 2건(auto markdown이 병합 칸 글을 한 번만 씀, 고정 머리 행 하나인 시트 보기)은 통과한다. 고친 곳 여덟 군데를 하나씩 되돌린 사본에서 해당 시험이 모두 실패했다.

| 되돌린 곳 | 실패한 시험 |
|---|---|
| flatten 병합 글 복사 세기 | `test_flatten_merged_text_copied_over_its_slots_is_limit_exceeded` |
| 시트 칸 id의 시트 이름 세기 | `test_ods_long_sheet_name_over_a_wide_range_is_limit_exceeded_at_parse`, `test_xlsx_long_sheet_name_over_a_wide_range_is_limit_exceeded_at_parse` |
| ods 반복 칸 글 세기 | `test_ods_long_text_repeated_over_many_cells_is_limit_exceeded_at_parse` |
| xlsx 공유 문자열 세기 | `test_xlsx_shared_string_used_by_many_cells_is_limit_exceeded_at_parse` |
| html 채움 칸 표 주소 세기 | `test_html_filler_cells_under_deep_long_tags_are_limit_exceeded` |
| 시트 보기 고정 칸 style 세기 | `test_sheet_view_with_every_row_and_column_frozen_is_limit_exceeded` |
| xlsx 시트 이름 상한 | `test_xlsx_sheet_name_at_the_limit_is_read_and_one_more_letter_is_not` |
| ods 시트 이름 상한 | `test_ods_sheet_name_longer_than_the_limit_is_limit_exceeded` |

## 이 노드가 막은 길과 막지 못한 길

### 막은 길

| 길 | 막는 곳 | 근거 측정 |
|---|---|---|
| hwp5 표 레코드의 행·열 수와 칸 병합 크기 | hwp 엔진(`check_table_grids`) | 「모양별 측정(c1)」 |
| ods·xlsx 시트 범위와 병합 범위 | `grid_model.check_sheet_grid`, ods 빈 자리 기록 수 | 「모양별 측정(c1)」 |
| pdf 쪽을 넘어 이은 표 | pdf 엔진(`check_table_grids`) | p_100.pdf |
| 정본 JSON으로 들어온 표·시트(`/v1/render`, `from_json`) | markdown·chunk, 시트·격자 보기, docling, docparse `render_text` | j_* 입력 |
| flatten의 병합 칸 글 복사 | `_flattened_grid`(`add_text`) | o_span_*, j_span_*, h_merged_text_* |
| 시트 칸 id의 시트 이름, 시트 이름 길이 | `check_sheet_grid`(`add_text`), `check_sheet_name` | o_name_*, x_name_* |
| ods 반복 표기 칸 글, xlsx 공유 문자열 | ods `_read_row`, xlsx `_finish_cell`(`add_text`) | o_repeat_*, x_shared_* |
| html 채움 칸 id의 표 주소(조상 태그 사슬) | html `_filler_cells`(`add_text`) | w_fill_* |
| 시트 보기의 고정 칸 style | `view/flow.py` `_sheet_table`(`add_text`) | j_frozen_* |

이 길들의 정상 문서 출력은 2606753과 같다(1,443건, 「정상 문서 비교(c2)」).

### 막지 못한 길

두 번째 검토(8aff3ad, 2026-11-13, 검토 기록 `guard-review-2.md`의 2절)가 기준을 통과한 뒤 2GiB를 넘는 입력을 찾았다. 값은 그 기록에서 옮겼다. 검토는 주소 공간 3.5GB 또는 2.05GiB(넘는지만 보는 측정) 상한을 건 프로세스에서 한 번에 하나씩 측정했다. 「VmHWM」은 서버 프로세스의 최대 RSS다.

| 모양 | 입력 크기 | 경로와 결과 | 최대 RSS |
|---|---|---|---|
| docx 표, 칸 없는 행 1,200개에 행마다 `gridAfter=1000` | 1,162B | parse에서 2.05GiB 상한 `MemoryError`. 서버 package는 500 | 서버 VmHWM 2,099MB |
| 같은 docx 모양, 30만·60만 자리 | 약 1KB | 30만은 json OK, 60만은 parse OK | 1,157MiB(30만 json), 1,198MiB(60만 parse) |
| odt 표, 600행 × covered 칸 1,000열 반복 | 713B | parse OK 뒤 json `MemoryError`. 서버 canonical은 500 | parse 1,198MiB, 서버 VmHWM 2,012MB |
| pptx 표, `gridCol` 1,000개와 빈 행 900개 | 1,674B | parse OK 뒤 json `MemoryError` | 호출자 1,792MiB(parse) |
| ods 시트 도형(`draw:frame`) 안 표 500×680(covered 칸), 시트 이름 1,000자 | 835B | parse OK 뒤 json `MemoryError`. 서버 canonical은 500 | 호출자 1,347MiB, 엔진 1,028MiB, 서버 VmHWM 1,961MB |
| 같은 모양, 이모지 시트 이름 | 861B | 엔진 `MemoryError`(ENGINE_CRASH) | 2.05GiB 상한 |
| xlsx 숫자 칸 10만 개가 3,000자 숫자 서식 하나를 씀 | 763KB | parse OK, auto OK(3억 자), json `MemoryError` | parse 920MiB, auto 1,458MiB. 3만 칸은 json 769MiB |
| md 표, 이모지 머리글 1,180자, 데이터 행 20만 | 1.2MB | parse OK 뒤 기본 chunk `MemoryError`. 서버 outputs=chunks는 500 | parse 511MiB, 서버 VmHWM 2,052MB. ASCII 머리글은 chunk 1,319MiB |
| md 표, 머리글 10만 자, 데이터 행 2만 | 220KB | key_value chunk `MemoryError` | 행 2천(112KB)은 1,150MiB |
| html 채움 칸 49.9만 개(첫 행 `colspan=1000`, 빈 행 499) | 4.5KB | ASCII만 있으면 json OK, 이모지 문단 하나를 더하면 json `MemoryError` | json 1,501MiB(ASCII) |
| html 1,000자 태그 30겹 안의 문단 8,000개(풀린 크기 상한 바로 아래) | 0.3MB | ASCII만 있으면 json OK, 이모지 하나를 더하면 json `MemoryError` | json 1,673MiB(ASCII) |
| md 한 열 표 100만 행(자리 100만으로 문서 상한 400만 아래) | 6MB | 엔진 `MemoryError`(ENGINE_CRASH) | 2.05GiB 상한 |

docx·odt·pptx와 ods 도형 표는 2606753에서도 같은 값이었다(검토 측정: docx 60만 parse 1,198MiB, odt 1,198MiB, ods 도형 표 호출자 1,347MiB). 이 노드가 만든 결함이 아니라 이 노드의 기준이 닿지 않는 길이다. 검토가 재지 못한 것도 하나 있다. 쪽 html(`view/html.py`)은 글자마다 span을 쓰고 그 style에 글꼴 이름을 넣으므로 「쪽의 글자 수 × 글꼴 이름 길이」로 커질 수 있다. hwp 글꼴 이름 레코드를 고쳐야 재현할 수 있어 측정하지 못했다.

검토가 짚은 원인은 셋이다.

- 채움 칸은 XML 노드 없이 기록 4로 만들어진다. 형식별 기록 상한은 짧은 id의 문단으로 측정한 값이라, 채움 칸 요소가 정본·JSON에서 차지하는 크기를 반영하지 않는다(`engines/docx/blocks.py`, `engines/odf/blocks.py`, `engines/pptx/shapes.py`).
- 뒤쪽 검사(`model/grid.py`의 `check_table_grids`)는 채움 칸도 실제 칸으로 센다. 그래서 채움 칸을 만드는 엔진의 표는 자리 수와 칸 수가 같아 표마다의 기준에 걸리지 않는다.
- 정본 JSON은 `ensure_ascii=False`로 쓰므로, 문자열에 이모지가 하나라도 있으면 파이썬 문자열 전체가 문자당 4바이트가 된다. ASCII 입력으로 측정한 기록 상한은 그만큼 여유가 1/4로 줄어든다. html 두 입력과 이모지 시트 이름 ods가 그 예다.

이 노드는 「형식과 경로마다 복제되는 양을 세는」 방식으로 두 번 검토에서 뚫렸고, 앞 노드(hwpx)까지 합치면 다섯 번 센 곳 밖에서 뚫렸다. 그래서 지휘자 결정에 따라 이 노드에서는 더 막지 않고, 아래 장치를 별도 작업으로 넘긴다. 지금까지 넣은 기준은 처음 보고된 길을 막고 정상 문서 출력을 바꾸지 않으므로 그대로 둔다.

## 남은 일: 메모리를 통째로 묶는 장치

형식·경로마다 세는 상한 대신 프로세스 메모리를 묶어야 하는 곳은 다음 셋이다. 이 절은 무엇이 묶이지 않았는지만 적고 해법은 정하지 않는다.

- 엔진 작업 프로세스: 엔진은 문서마다 따로 띄운 작업 프로세스(`engines/worker.py`)에서 돌고 처리 시간 상한(240초)은 받지만 메모리 상한은 없다. 앞 노드의 D12 판단(`docs/mission/review-fixes.md`)은 운영체제 메모리 상한을 미뤘다. 이유는 둘이다. hwp는 rea-hwp가 파일을 다 푼 뒤에 기록 수를 센다. `setrlimit(RLIMIT_AS)`는 가상 주소 공간을 세므로 onnxruntime·numpy처럼 주소 공간을 미리 크게 잡는 라이브러리가 상한 아래에서도 실패할 수 있고(추론, 측정하지 않음), macOS는 `RLIMIT_AS`를 지키지 않으며 Windows에는 없다. D12는 그 전까지 배포 쪽 컨테이너 메모리 상한(cgroup)을 권했다. 위 표에서 parse나 엔진 단계에서 2GiB를 넘은 입력은 docx 채움 칸, ods 도형 표(이모지 이름), md 한 열 표 100만 행이다.
- 호출자 쪽 뒤 처리: markdown(`to_markdown`), 청크(`chunk`), 정본 JSON 직렬화(`to_json`), 시트·격자 보기는 엔진이 넘긴 정본을 받아 호출자 프로세스에서 돈다. 이 단계에는 메모리 상한도 시간 상한도 없다. 위 표의 odt·pptx·ods 도형 표·xlsx 숫자 서식·html은 parse가 끝난 뒤 json이나 chunk에서 2GiB를 넘었다.
- 서버 프로세스: 서버의 출력 생성(`_outputs_response`의 canonical·markdown·chunks)과 `/v1/render`는 서버 프로세스 안의 스레드나 async 처리기에서 시간 상한 없이 돈다. 두 번째 검토에서 위 결함 가운데 넷이 서버 프로세스를 2GiB 안팎까지 채웠다. md 청크 입력은 12초 동안 서버를 2GiB까지 채웠고, 400만 자리 정본 JSON의 `/v1/render`는 약 11초 동안 이벤트 루프를 멈춰 `/v1/health`가 9.5초 늦었다.

## 남은 한계

- hwp5 검사는 rea-hwp가 조판을 마친 뒤에 돈다. 행 수를 크게 적은 표는 조판이 행마다 돌아 시간이 걸린다(65,535행 표 하나에 58초, 엔진 100MiB). 처리 시간 상한 240초가 끝을 막지만, 표 레코드만 읽어 조판 전에 막으려면 rea-hwp 레코드를 직접 세는 코드가 필요해 이 노드에서는 하지 않았다.
- 시트 보기(`render_sheet`)는 A1부터 그리므로, 값이 A1에서 멀리 떨어진 성긴 시트는 정본은 읽히는데 보기만 LIMIT_EXCEEDED가 된다(x_far_single.xlsx). 정상 표본 828장에는 이런 시트가 없었다(보기 자리 ÷ 값 칸 최댓값 690, 여유 65,536 안).
- 문서 상한은 `api.render_sheet`처럼 한 번에 한 시트를 그리는 호출에는 시트 하나에만 걸린다. 호출마다 메모리가 그 시트 크기로 묶이므로 그대로 두었다.
- `/v1/render`는 async 처리기 안에서 `grid_html`을 바로 부르고 시간 상한이 없다. 검토에서 400만 자리 정본 JSON을 그리는 약 11초 동안 이벤트 루프가 멈춰 `/v1/health`가 9.5초 늦었다. 그리는 양은 격자 기준에 묶이지만 요청을 되풀이하면 서버를 붙잡을 수 있다. 서버 파일이라 이 노드에서 고치지 않았고 후속 과제로 남긴다.
- 세 브랜치를 합친 2606753에서 `tests/acceptance/test_req_cmp_004_okf_elements.py`의 두 시험이 실패한다(`test_auto_numbered_paragraph_keeps_its_text_and_carries_the_marker`, `test_replaced_element_text_reaches_the_chunks`). hwp-headings의 겉모양 제목 판정이 D01 문서의 첫 문단과 번호 문단을 제목으로 올려, compat-contract 시험이 기대한 목록 번호와 청크 첫 글이 달라졌다. 제목 판정과 compat 시험은 이 노드의 범위 밖이라 고치지 않았다. 그래서 노드 검사 명령(`check`)은 이 두 건으로 실패한다. 두 번째 검토에 따르면 회사 docparse 출력(`data/company-2026-11-12/a-outputs.md`의 d01 항목)은 그 번호 문단을 제목(level 1)으로 내고 번호 글자를 되살리지 않으므로, 첫 시험의 기대는 옛 docengine 동작이다. 둘째 시험은 판단 자료가 없다.
