# mission-9 hwpviews15 노드: hwp_views 한 번 조립, rea 글 층의 그림 OCR 글, 표 칸 안 그림 OCR 처리

agent-w는 같은 hwp 문서에 `docparse.build_document`와 `docparse.read_hwp_view`(rea 서식과 표 격자)를 따로 부른다. 호출마다 문서를 다시 변환하고, 원본 기록에서 docparse 값(문단 기록 위치, 문단 스타일 이름, 각주 표지)을 다시 읽는 `hwp_source`도 호출마다 돈다. `hwp_source`는 엔진 요소 트리를 한 번 더 만드는 단계라 가볍지 않다. 또 rea 서식의 투명 글 층에는 그림 OCR 글이 들어가지 않아, 쪽 보기에서 그림 속 글을 찾을 수 없었다. 표 칸 안의 그림을 OCR로 읽으면 OCR 요소가 칸 안 1×1 상자 판정을 깨고, `picture_layout`으로 만든 OCR 표가 따로 표 요소로 나와 표 분류가 OCR 유무에 따라 달라졌다.

이 노드는 회사 요청 D3에 따라 세 가지를 더했다.

- `docparse.assemble.hwp_views`와 `HwpViews`: 이미 만든 정본 하나로 OKF 문서·rea 서식·표 격자를 `hwp_source` 한 번으로 조립한다. docparse 0.4.0에 없는 docengine 확장이다.
- `rea_layout(..., *, located=None)`: `hwp_views`가 그림 OCR 요소마다 주인 그림·글상자의 원본 위치를 더한 대응을 넘겨, 그림 OCR 글이 rea 글 층과 `text_lines`에 들어간다.
- 표 칸 안 그림 OCR(hwp_views에서만): 1×1 상자 판정에서 OCR 요소를 세지 않고, 칸 안에 있는 그림·글상자에서 읽은 글을 칸 글의 맨 뒤에 한 줄씩 둔다. `build_document`·`read_table_grid`·`read_hwp_view`는 모델이 있어도 출발 커밋과 같은 차례·판정을 낸다.

규칙과 필드 설명은 `docs/compat/mapping.md`의 「칸 안 그림 OCR」·「hwp_views」 절에 있다. 출발 커밋은 piclayout15를 끝낸 812653a이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 22ee499 | 구조 변경 | OKF 조립(`_assembled_document`)·표 격자(`_table_grid`)·rea 서식(지금 이름 `_located_layout`)이 이미 읽은 원본 위치 대응을 인자로 받게 나눴다. 기존 공개 함수는 지금처럼 직접 만들어 넘긴다 |
| 73c0d48 | 동작 변경 | 표 칸 안 그림 OCR(판정에서 빼기, 칸 글 끝 줄, OCR 표는 「 \| 」 줄), 시험 7건, mapping.md 「칸 안 그림 OCR」 |
| 40414d5 | 동작 변경 | `hwp_views`·`HwpViews`, `rea_layout`의 `located`, `ocr_block_prefix`, `include_ocr_tables`, 시험 17건, mapping.md 「hwp_views」, CHANGELOG 1.1 절 한 줄 |
| b9301f4 | 문서 | mapping.md 「hwp_views」 표의 첫 열 표기(대응표 시험이 계약 이름 줄로 셈, 아래 「전체 확인」) |
| 0671269 | 구조 변경 | rea 서식 내부 함수 이름을 `_located_layout`으로 바꿨다(아래 「공개 점검」) |
| fad435f | 문서 | 이 기록, README 호환 계층 설명 한 문장 |
| 37f4e63 | 동작 변경 | 칸 안 그림 OCR 규칙을 조립 인자 `cell_ocr`(기본 거짓)로 묶고 hwp_views만 켰다(지휘자 결정 letter-817, 1차 검토 지적과 같음). 칸 시험을 hwp_views 경로로 옮기고 기본 경로 시험을 더했다 |
| dfa8c7d | 시험 | 검토 권고: OCR 표가 먼저 오는 그림의 접두사, `engine_headings` 인자 덮어쓰기 시험, mapping.md에 접두사는 `document`에만 쓴다고 적음 |
| 이 기록을 고친 커밋 | 문서 | 위 두 커밋의 동작·시험·다시 측정한 값 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 hwp_views가 hwp_source 1회로 기존 세 호출과 같은 OKF·rea·격자를 내고 rea·격자 실패가 서로 독립이며, OCR 글 층과 칸 OCR 처리가 합의대로 동작하고 각 동작을 출발 커밋에서 실패하는 시험이 지킨다 | 충족. H1 표본 59건에서 `hwp_source`는 3회에서 1회가 됐고, 모델 없음에서는 `document`·`rea`·`grid`가 기존 호출과 모두 같다. 모델 있음에서는 hwp_views만 칸 OCR 규칙과 OCR 글 층을 켜므로 그 문서만 다르다(`document` 3건, `grid` 5건, rea 35건, 문서별로 아래에 적음). hwp_views 경로의 칸 시험은 812653a에서 단언 실패다. hwp_views 시험은 812653a에서 import 오류라 핵심 줄 변이 19가지로 대신 확인했다 | 「시험」, 「hwp_views와 기존 호출」 |
| c2 모델 없는 호환 출력과 check_compat이 출발 커밋과 같고, 전체 pytest 세 경로·ruff·mypy가 통과한다 | 충족. 37f4e63의 호환 출력(회사 표본과 같은 공개 문서 13건, H1 표본 59건)이 모델 없음·있음 모두 812653a와 같다. check_compat 세 출력·추출 JSON도 같다. (가) 3,359 통과·실패 0·건너뜀 0(0671269 코드), 37f4e63·dfa8c7d 뒤에는 지휘자 결정대로 바뀐 곳의 시험 파일과 ruff·format·mypy만 돌려 통과했다. (나)·(다)는 지휘자 결정으로 돌리지 않았다(release15) | 「불변 비교」, 「전체 확인」 |

## 동작

### hwp_views

```python
hwp_views(data, canonical, images, *, image_dir, document=True, rea=True, grid=True,
          ocr_block_prefix=None, include_ocr_tables=False, engine_headings=None) -> HwpViews
```

- `hwp_source(data)`를 한 번 부르고, OKF 문서 조립·rea 서식·표 격자가 그 결과를 나눠 쓴다. 기존 방식(`build_document` + `read_hwp_view`)은 `hwp_source`를 세 번 부르고 문서 변환도 두 번 한다.
- rea 서식과 표 격자는 따로 `try`로 감싼다. 한쪽이 실패하면 그 결과는 `None`이고 `rea_error`·`grid_error`에 예외 클래스 이름만 남으며, 다른 쪽과 OKF 문서는 그대로 나온다. 원본 기록 읽기와 OKF 문서 조립의 오류는 그대로 올라간다.
- `grid_warnings`는 표 격자를 만드는 동안 로거 `docparse.extractors.hwp.extract`(agent-w가 추출 경고 수를 세는 로거)에 남은 WARNING 수다. 그 동안만 세는 처리기를 붙였다 뗀다.
- `include_ocr_tables=False`(기본)면 그림 OCR 표(`method=ocr`)를 표 격자에서 따로 나오는 표 요소로 내지 않는다. OKF 문서에는 그대로 둔다. 칸 안 그림의 OCR 표는 칸 글 끝의 줄이 되므로(아래 「표 칸 안 그림 OCR」) 칸 글에 남는다.
- `ocr_block_prefix`는 `document`에만 쓰고 표 격자에는 쓰지 않는다. 그림 하나의 OCR 글 가운데 처음 내는 글 요소(제목·문단) 앞에만 붙인다. OCR 표가 먼저 오면 그 뒤 첫 글 요소에 붙는다. 칸 글 끝 OCR 줄에서는 그림마다 첫 줄에 한 번 붙인다. 본문에 따로 나오는 OCR 표의 칸 글에는 붙이지 않는다.
- 아래 「표 칸 안 그림 OCR」 규칙을 `document`와 `grid`에 켠다. 그래서 모델이 있고 표 칸 안 그림을 OCR로 읽은 문서는 `document`·`grid`의 그 칸 글이 `build_document`·`read_table_grid`와 다르다.
- `figure_paragraphs`는 그림 목록(`Canonical.figures`)의 `element`마다 그 요소의 원본 기록 위치(「구역:기록」)다. OKF 그림 요소의 `source_paragraph`와 같은 값이다.
- 경로를 받지 않으므로 `document.source`는 빈 글이다. 쓰는 쪽이 `dataclasses.replace`로 채운다.
- `read_hwp_view`는 표 격자를 파일 격자 추출기(`HwpExtractor.extract_with_layout`)를 거쳐 만들지만, `hwp_views`는 같은 내부 함수(`_table_grid`)를 직접 부른다. 추출기를 바꿔 끼운 호출자는 그 차이를 본다.
- `HwpViews`와 `hwp_views`는 `docparse.assemble`에만 있고 `docparse` 최상위 이름과 `__all__`에는 넣지 않았다. 계약 이름 30개가 아니므로 check_compat 세 검사의 대상이 아니다.

### rea 글 층의 그림 OCR 글

`rea_layout`은 원본 위치 대응(요소 id → 「구역:기록」)에 든 요소의 글자 조각만 글 층과 `text_lines`에 넣는다. `hwp_source`가 만드는 대응에는 그림 OCR 요소가 없으므로 지금까지 OCR 글은 빠졌다. `hwp_views`는 대응 사본에 그림 OCR 요소와 그 자손 id마다 그 OCR을 자식으로 붙인 요소의 원본 위치를 더해 `located`로 넘긴다.

- 주인은 OCR 자식을 붙인 바로 위 요소다. 그 요소가 그림(`picture`)이나 글상자(`text_box`)일 때만 위치를 더한다. 표 칸 배경 그림이나 도형 배경 그림의 OCR 글은 바깥 글상자 같은 다른 개체의 위치로 잇지 않고 지금처럼 넣지 않는다.
- `located=None`이면 지금처럼 `hwp_source(data)`로 대응을 만든다. `build_rea_layout`과 `read_hwp_view`는 `located`를 주지 않으므로 출력이 그대로다.

### 표 칸 안 그림 OCR

조립 인자 `cell_ocr`(`okf_elements`, `_table_grid`, `furniture_tables`, 기본 거짓)와 판정 함수의 `skip_ocr`(기본 거짓)로 켠다. `hwp_views`만 켜고 `build_document`·`read_table_grid`·`read_hwp_view`는 끈다. 끄면 출발 커밋과 같이 OCR 글은 칸 글의 그림 자리에 들고, 1×1 상자 판정은 OCR 요소도 세며, 칸 안 OCR 표는 따로 표 요소로 나온다. 합의의 「모델이 있어도 새 선택지를 기본값으로 두면 출력이 기준과 같다」를 지키려는 것이다(지휘자 결정 letter-817). 켜면 다음과 같다.

- `_sole_text_box`(칸에 1×1 상자 표 하나만 있는지)와 `is_text_box_table`(글만 든 1×1 표인지)은 `method=ocr` 요소와 그 아래를 세지 않는다. 그래서 hwp_views에서는 OCR을 켜도 칸 글 모양과 표 분류가 모델이 없을 때와 같다.
- 칸 안 그림·글상자의 OCR 글은 칸 글에서 그 그림 자리가 아니라 칸 글 끝에 둔다. 그림마다 문서 차례로 모으고, 글 요소는 줄마다 한 줄, OCR 표는 행마다 칸 글을 「 | 」로 이은 한 줄이다. 빈 칸도 자리를 지키고, 칸이 모두 빈 행은 내지 않는다. 줄은 칸 문단 줄과 같이 다듬는다.
- 칸 안 그림의 OCR 표는 따로 표 요소로 내지 않는다.
- 그림 OCR 표 자신의 칸(본문에 따로 나오는 OCR 표)은 OCR 요소라 이 규칙을 타지 않고 지금처럼 칸 글이 된다.

## 시험

저장소에는 hwp 파일을 처음부터 쓰는 생성기가 없고 rea-hwp에도 쓰기 기능이 없다(figures15·piclayout15 기록과 같은 사정). 그래서 손으로 만든 정본과 같은 성질의 공개 말뭉치 hwp, 모의 `PageOcr`로 시험했다.

- `tests/acceptance/test_req_cmp_004_cell_ocr.py`(14건): 손으로 만든 정본(`test_req_cmp_004_unfold_tables.py`의 도우미)으로 hwp_views 경로 7건과 기본 경로 5건을, 공개 hwp `oss/rhwp/issue4514__sample1-repro.hwp`(표 칸 가운데 그림)와 모의 OCR로 두 경로를 1건씩 본다. hwp_views의 OKF 문서는 docparse 기본 출력(칸 선으로 표 나누기)이 hwp5에서만 켜지므로, 손으로 만든 정본을 hwp5로 표시하고 `hwp_source`만 원본 위치 대응을 돌려주게 바꿔 끼워 부른다.
- `tests/acceptance/test_req_cmp_005_hwp_views.py`(19건): 공개 hwp 셋(`oss/rhwp/143E433F503322BD33.hwp` 1쪽 보도자료, `oss/rhwp/hwp-img-001.hwp` 표 칸 안 그림, `oss/pyhwp/tests__hwp5_tests__fixtures__shapecontainer-2.hwp` 글상자 배경 그림)과 손으로 만든 정본. 모의 OCR은 그림 안에서 위아래로 떨어진 두 줄을 돌려줘 OCR 문단 둘(`…/ocr1.0`, `…/ocr1.1`)을 만든다.

| 시험 | 확인하는 값 |
|---|---|
| `test_hwp_views_box_judgement_ignores_ocr_text_beside_a_box_table` | 1×1 상자 표와 빈 글상자를 담은 칸에서, 글상자에 OCR 문단을 붙이기 전후 `_sole_text_box(skip_ocr=True)`가 같은 상자 |
| `test_hwp_views_box_judgement_ignores_an_ocr_table_inside_a_box_table` | 1×1 상자 안 글상자에 OCR 표를 붙여도 `is_text_box_table(skip_ocr=True)` 참, 칸 판정도 같음 |
| `test_hwp_views_cell_holding_a_box_table_keeps_the_box_text_and_puts_ocr_text_last` | hwp_views 문서에서 그 칸의 글이 「상자 글\n그림 속 글」 |
| `test_hwp_views_puts_ocr_lines_of_a_picture_in_a_cell_after_the_cell_text` | 「앞 글」 문단 안 그림의 OCR 두 줄이 「뒤 글」 다음에 옴 |
| `test_hwp_views_grid_puts_ocr_lines_after_the_cell_text_too` | hwp_views 표 격자에서도 같음 |
| `test_hwp_views_turns_an_ocr_table_in_a_cell_into_bar_joined_rows_instead_of_a_table` | 칸 안 그림의 2×2 OCR 표가 「가 \| 나」「다 \| 라」 줄이 되고 표 요소가 따로 나오지 않음 |
| `test_hwp_views_ocr_table_row_keeps_the_place_of_an_empty_cell` | 빈 칸 자리 「 \| 나」, 모두 빈 행은 빠짐 |
| `test_default_box_judgement_still_counts_ocr_text_beside_a_box_table` | 기본 판정은 상자 밖 OCR 글을 세어 `None`(OCR이 없으면 상자) |
| `test_default_box_judgement_still_counts_an_ocr_table_inside_a_box_table` | 기본 판정은 상자 안 OCR 표를 세어 상자 표가 아님 |
| `test_default_document_keeps_ocr_lines_where_the_picture_is` | 기본 문서의 칸 글이 「앞 글\n그림 첫 줄\n그림 둘째 줄\n뒤 글」 |
| `test_default_grid_keeps_ocr_lines_where_the_picture_is` | 기본 표 격자의 칸 글이 「앞 글\n그림 글\n뒤 글」 |
| `test_default_document_keeps_an_ocr_table_in_a_cell_as_its_own_table` | 기본 문서에서 칸 안 OCR 표가 따로 표 요소 `(2, 2, …)`로 나옴 |
| `test_build_document_with_ocr_keeps_the_ocr_line_where_the_picture_is_in_a_cell` | 공개 hwp에 모의 OCR을 넣은 정본에서 `document_from_canonical`(build_document와 같은 조립)의 칸 글에 OCR 줄이 그림 뒤 문단 「※ 영구기록관리시스템 개발 산출물…」보다 앞에 있음 |
| `test_hwp_views_with_ocr_puts_the_ocr_line_at_the_end_of_that_cell` | 같은 정본으로 hwp_views 문서에서는 그 칸 글이 OCR 줄로 끝남 |
| `test_hwp_views_equals_build_document_read_hwp_view_and_read_table_grid`(공개 hwp 셋) | `document`(source만 채워), `rea`, `grid`가 기존 세 호출과 같음 |
| `test_hwp_views_reads_the_hwp_records_once` | `hwp_source` 호출 수가 `hwp_views` 1회, 기존 두 호출 3회 |
| `test_hwp_views_without_any_view_returns_none_for_each` | 세 인자를 끄면 모두 `None`, 경고 0 |
| `test_rea_failure_leaves_the_grid_and_the_document` | rea가 `RuntimeError`면 `rea=None`, `rea_error="RuntimeError"`, 격자는 `read_table_grid`와 같고 문서도 있음 |
| `test_grid_failure_leaves_rea` | 격자가 `KeyError`면 `grid=None`, `grid_error="KeyError"`, rea는 `read_hwp_view`와 같음 |
| `test_ocr_lines_of_a_text_box_background_picture_join_the_rea_text_layer` | 글상자 배경 그림 OCR 두 줄이 `text_lines`에 들고 `paragraph`가 `figure_paragraphs[글상자]`, 글 층의 `data-source-paragraph`도 같음 |
| `test_figure_paragraph_is_the_source_paragraph_of_the_picture_element` | `figure_paragraphs`가 그림 목록 전체를 덮고 OKF 그림 요소의 `source_paragraph`와 같으며, 칸 안 그림 OCR 줄의 `paragraph`가 그 그림 값 |
| `test_rea_layout_without_located_keeps_ocr_lines_out` | `located=None`의 출력이 `hwp_source` 대응을 직접 준 것과 같고 OCR 줄이 없음 |
| `test_prefix_goes_before_the_first_ocr_paragraph_of_a_text_box_only` | 글상자 OCR 문단 둘 가운데 첫째에만 접두사 |
| `test_prefix_goes_once_before_the_ocr_lines_at_the_end_of_a_cell` | 칸 글이 「…[그림 속 글] 첫글\n둘글」로 끝나고 접두사는 한 번 |
| `test_without_prefix_the_document_equals_build_document_on_the_same_canonical` | 모의 OCR 정본에서 `document`가 `document_from_canonical`과 같음 |
| `test_ocr_table_is_left_out_of_the_grid_by_default_and_kept_in_the_document` | 본문 그림의 OCR 표가 격자에는 없고 문서에는 있음 |
| `test_ocr_table_stays_in_the_grid_when_ocr_tables_are_included` | `include_ocr_tables=True`면 격자에도 있음 |
| `test_grid_warnings_count_the_warning_for_an_ocr_table_without_a_source_paragraph` | 원본 위치 없는 OCR 표를 격자에 넣으면 경고 1건, 빼면 0건 |
| `test_prefix_is_not_put_into_the_cells_of_an_ocr_table_in_the_body` | 본문 OCR 표의 칸 글에는 접두사가 없고 OCR 문단에만 한 번 |
| `test_prefix_skips_an_ocr_table_that_comes_before_the_first_ocr_paragraph` | OCR 표가 먼저 오면 그 뒤 첫 OCR 문단에 접두사, 표 칸에는 없음 |
| `test_engine_headings_argument_overrides_the_environment_variable` | 공개 보도자료(`public/kr_156369128_189359172.hwp`)에서 환경 변수가 1이어도 `engine_headings=False`면 엔진 제목이 없고, 변수가 없어도 `True`면 있음 |

### 출발 커밋에서의 실패

- 73c0d48의 칸 OCR 시험 7건(지금 hwp_views 경로 7건의 앞선 모양)은 812653a의 `src`를 `git archive` 사본으로 `PYTHONPATH`에 앞세워 돌리면 7건 모두 단언 실패다(`data/bench/hwpviews15/red-cell-812653a.out`, 저장소 밖 worktree 폴더). 예를 들어 칸 글이 「앞 글\n그림 첫 줄\n그림 둘째 줄\n뒤 글」로 나오고, OCR 표가 따로 표 요소 `(2, 2, True, ('가', '나', '다', '라'))`로 나온다.
- 37f4e63의 기본 경로 시험 6건(손으로 만든 정본 5건, 공개 hwp 1건)은 fad435f 사본에서 6건 모두 실패하고(단언 실패 5건, 새 인자 `skip_ocr`가 없다는 `TypeError` 1건, `red-default-fad435f.out`), 812653a 사본에서는 hwp_views 시험만 뺀 사본으로 6건 모두 통과한다(`green-default-812653a.out`). 이 시험들이 출발 커밋 동작을 지킨다.
- hwp_views 시험 17건은 812653a에 `hwp_views`가 없어 수집 단계의 import 오류로 끝난다(`red-views-812653a.out`). 단언 실패가 아니므로, 40414d5 코드의 핵심 줄을 하나씩 깨는 변이 17가지를 따로 돌렸다(`mutate.py`, `mutate.out`, 바꾼 파일은 매번 되돌림). 모두 두 시험 파일에서 1건 이상 실패했다.

| 변이 | 실패한 시험 수 |
|---|---|
| rea가 `hwp_source`를 다시 부름(`located`를 넘기지 않음) | 3 |
| OCR 위치를 대응에 더하지 않음 | 2 |
| rea 예외를 잡지 않음 | 1 |
| 표 격자 예외를 잡지 않음 | 1 |
| `include_ocr_tables`를 무시 | 2 |
| 경고 수를 세지 않음 | 1 |
| `figure_paragraphs`를 모두 `None` | 2 |
| `rea_layout`이 `located`를 무시 | 3 |
| 본문 접두사를 OCR 글마다 붙임 | 1 |
| 칸 접두사를 줄마다 붙임 | 1 |
| 그림 OCR 표 칸도 칸 끝 규칙을 탐 | 1 |
| `_sole_text_box`가 OCR도 셈 | 3 |
| `is_text_box_table`이 OCR도 셈 | 1 |
| 칸 OCR을 그림 자리에 둠 | 2 |
| 칸 안 OCR 표를 표 요소로도 냄 | 1 |
| 1×1 상자 칸에서 상자 밖 OCR 주인을 모으지 않음 | 1 |
| OCR 표 빈 칸 자리를 뺌 | 1 |

- dfa8c7d의 시험 2건은 변이 2가지(`engine_headings` 인자를 무시하고 환경 변수만 읽음, 본문 OCR 표 칸 문단에도 칸 끝 규칙을 적용해 접두사가 붙음)로 확인했고 둘 다 1건 이상 실패했다(`mutate-review.out`). 위 표 17가지와 합쳐 19가지다.
- 처음 쓴 칸 시험에서 1×1 상자만 든 칸의 경로가 상자 밖 글상자의 OCR 주인을 모으지 않아 「상자 글\n그림 속 글」이 「상자 글」로 나왔다. 그 경로에서도 칸 전체의 OCR 주인을 문서 차례로 모으게 고친 뒤 73c0d48에 넣었다.
- 기존 시험의 단언·기대값·매개변수는 바꾸지 않았다.

## hwp_views와 기존 호출

37f4e63 사본으로 아래 H1 표본 59건마다 `build_document(path, image_dir)` + `read_hwp_view(path, image_dir)`와 `api.parse` + `hwp_views(…, include_ocr_tables=True)`를 한 프로세스에서 차례로 돌려 비교했다(`views_check.py`, 작업자 3). 그림 파일 경로만 두 폴더 이름을 맞춰 비교했다.

| 값 | 모델 없음(`views-nomodel-37f4e63.jsonl`) | 모델 있음(`views-model-37f4e63.jsonl`) |
|---|---|---|
| 문서 | 59건, 오류 0 | 59건, 오류 0 |
| `document`가 `build_document`와 같음 | 59 | 56. 다른 3건은 `issue4514__sample1-repro.hwp`, 간장 기증 연구 보고서, `public/kr_156369244_189361081.hwp` |
| `rea`가 `read_hwp_view`와 같음 | 59 | 24. 나머지 35건은 `text_lines`가 늘었다(합 4,254줄). 줄이 줄어든 문서와 줄 수가 같은데 다른 문서는 없다 |
| `grid`가 `read_hwp_view`·`read_table_grid`와 같음 | 59 | 54. 다른 5건은 위 3건과 `issue1949_giant_cell_nested_tables_perf.hwp`, `task1718__table_giant_cell_overfill.hwp` |
| `hwp_source` 호출(기존 → hwp_views) | 문서마다 3 → 1 | 문서마다 3 → 1 |
| `rea_error`·`grid_error` | 모두 `None` | 모두 `None` |
| 시간 합(기존 → hwp_views, 작업자 3) | 280.0초 → 141.8초, 문서별 비 중앙값 0.500 | 561.6초 → 280.6초, 문서별 비 중앙값 0.497 |

모델 있음의 차이는 의도한 것이다. `document`·`grid`가 다른 문서는 hwp_views만 켜는 칸 OCR 규칙 때문에 표 칸 안 그림의 OCR 줄이 칸 글 끝으로 간 문서이고, 아래 「40414d5에서 기본 경로가 바뀌었던 문서」의 H1 표본 5건과 같다(`document`는 그 가운데 칸 글이 OKF 문서 표에 나오는 3건). rea는 기존 `read_hwp_view`에 없는 그림 OCR 글이 hwp_views에만 들어 35건이 다르다. 40414d5 사본으로 처음 비교했을 때는 칸 OCR 규칙이 기본 경로에도 걸려 있어 모델 있음에서도 `document`·`grid`가 59건 모두 같았다(`views-model.jsonl`). 늘어난 줄이 모두 그림 OCR 줄인지는 줄마다 대조하지 않았고, 줄 수가 늘기만 했다는 것까지 확인했다.

## 불변 비교

812653a와 40414d5, 그리고 37f4e63을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 같은 명령으로 나란히 돌렸다. 사본이 실제로 쓰였는지는 같은 `PYTHONPATH`로 `docengine`·`docparse`·`docengine.engines.worker`의 위치를 찍어 확인했다(`which-src-*.out`). 측정 스크립트와 출력은 worktree의 `data/bench/hwpviews15`(저장소 밖)에 있다. `DOCPARSE_ENGINE_HEADINGS`는 덤프 스크립트가 끔·켬 두 번 바꿔 돌린다.

표본(`pick.py`, `sample.jsonl`)은 두 묶음 60줄, 겹친 1건을 빼고 59건이다.

- 그림 OCR이 도는 문서 30건: piclayout15의 H1 레이아웃 스캔(실제 모델)에서 그림을 `read`로 읽은 문서 가운데, 표 칸 안 그림을 읽은 문서 114건에서 고르게 24건, 그림 OCR 표가 나온 문서에서 6건. big_file(16,384쪽)은 모델 있음 덤프에 시간이 너무 들어 뺐다.
- 고르게 고른 30건: H1 호환 목록 545건에서 같은 간격으로 30건.

| 비교 | 명령·출력 | 결과 |
|---|---|---|
| 호환 출력, 모델 없음: 회사 표본과 같은 공개 문서 13건, H1 표본 59건 | `dump15.py`(끔·켬 `build_document` 요소 전체, `render_text`, 청크 세 가지, `read_table_grid` 요소와 표 서식, `read_hwp_view` rea 서식 해시와 격자 해시), `compare15.py` → 40414d5 `compare-c13.out`·`compare-sample.out`, 37f4e63 `compare-c13-37f4e63.out`·`compare-sample-37f4e63.out` | 두 커밋 모두 13·59건이 문서마다 같다. 오류 줄 0 |
| 같은 덤프, 모델 있음(`DOCENGINE_OCR_MODEL_DIR`, 실제 PP-OCRv5 mobile, 새 선택지 기본값) | 37f4e63 `compare-model-c13-37f4e63.out`·`compare-model-sample-37f4e63.out` | 13·59건 모두 문서마다 같다. 오류 줄 0 |
| check_compat | `names`, `signatures --reference-json <계약 JSON>`, 공개 표본 `public/law_17649223.hwp`로 추출한 뒤 `shapes` → `check-compat-{812653a,40414d5,37f4e63}.out` | 세 출력이 한 줄도 다르지 않다(names 통과 31, signatures 통과 30·검사불가 0, shapes 표본 구조 차이 15·비교하지 못한 항목 0, 종료 코드 1은 세 커밋 같음). 추출 JSON도 바이트로 같다 |

정본은 바꾸지 않았으므로(엔진 코드 변경 없음) 정본 비교는 하지 않았다.

### 40414d5에서 기본 경로가 바뀌었던 문서

40414d5까지는 칸 OCR 규칙이 기본 경로에도 걸려, 같은 모델 있음 덤프에서 아래 문서의 기본 호환 출력이 812653a와 달랐다(`compare-model-c13.out`, `compare-model-sample.out`). 37f4e63에서 규칙을 hwp_views로 옮긴 뒤 이 문서들은 모두 812653a와 같다(위 표). 아래는 지금 hwp_views에서만 나는 차이를 보여 준다.

| 표본 | 바뀐 문서 | 바뀐 곳 |
|---|---|---|
| 회사 표본과 같은 공개 문서 13건 | 3건: `2025 행정업무운영 편람(최종).hwp`, `k-water-rfp-2024.hwp`, 간장 기증 연구 보고서 | 편람은 칸 글만 바뀐 표 1개와 문단 22개(격자는 칸 글만 바뀐 표 6개), k-water는 칸 글만 바뀐 표 1개, 간장 보고서는 문단 1개(격자는 표 1개) |
| H1 표본 59건 | 5건: `issue1949_giant_cell_nested_tables_perf.hwp`, `issue4514__sample1-repro.hwp`, `task1718__table_giant_cell_overfill.hwp`, 간장 기증 연구 보고서, `public/kr_156369244_189361081.hwp` | 둘(issue1949, task1718)은 표 격자의 칸 글만, 나머지 셋은 칸 글만 바뀐 표 1개나 문단 1개와 격자 1개 |

- 모든 문서에서 요소 수와 종류·차례는 같고, 바뀐 것은 글뿐이다. 칸 안 그림 OCR 줄이 칸 글 가운데 그림 자리에서 칸 글 끝으로 옮겨 갔다.
- 문단이 바뀐 경우(편람 22개, 간장 보고서 1개)는 hwp5 1×1 상자를 문단으로 펴는 규칙(mapping.md 「본문 상자 펴기」) 때문이다. 상자 글을 개조식 표지 줄마다 문단으로 나누므로, 상자 가운데 있던 그림(프로그램 화면, 차트)의 OCR 줄이 상자 글 끝으로 가면서 앞 조각 문단에서 빠지고 마지막 조각 문단에 붙었다. 예를 들어 편람의 「– 정부전자문서유통지원센터 누리집 [업무관리 → 기관담당자변경]에서 변경 신청」 문단 뒤에 붙던 화면 OCR 글이 그 상자의 마지막 문단 뒤로 갔다.
- 칸 안 그림을 OCR로 읽는 24건 가운데 바뀌지 않은 문서가 많은 것은, 그림이 칸 글의 마지막 내용이면 그림 자리와 칸 글 끝이 같기 때문이다.
- 이 차이는 합의의 「모델이 있어도 새 선택지를 기본값으로 두면 호환 출력이 기준과 같다」와 맞지 않아, 진행 편지(letter-810)와 보고(letter-813)로 알렸고 1차 검토도 같은 점을 지적했다. 지휘자 결정(letter-817)으로 37f4e63에서 규칙을 hwp_views에만 켰다.
- hwp5 1×1 상자를 문단으로 펴는 문서(편람·간장 보고서)에서는 hwp_views 문서에서도 상자 가운데 그림의 OCR 줄이 마지막 조각 문단에 붙는다. 이 동작은 hwp_views를 쓰는 쪽이 정할 일로 남긴다.

## 시간

공개 hwp 5건을 모델 없이 40414d5 사본으로(시간에 닿는 hwp_views 경로는 37f4e63과 같다. 37f4e63에서 바뀐 것은 칸 글 규칙의 켬·끔뿐이다), 작업자 1개가 문서마다 기존 방식(`build_document` + `read_hwp_view`)과 `api.parse` + `hwp_views`를 번갈아 세 번 돌렸다(`views_check.py`, `time-docs.jsonl`, `time-nomodel.jsonl`). 시간은 파일 읽기와 문서 변환을 포함한 벽시계 시간이다. 다른 작업자도 기계를 쓰고 있었다.

| 문서 | 쪽 | 기존(초, 세 번) | hwp_views(초, 세 번) | 중앙값 비 |
|---|---|---|---|---|
| `oss/rhwp/143E433F503322BD33.hwp` | 1 | 0.782, 0.787, 0.791 | 0.392, 0.392, 0.393 | 0.498 |
| `public/law_17649223.hwp` | 2 | 0.642, 0.642, 0.650 | 0.320, 0.320, 0.323 | 0.498 |
| 국립국어원 업무계획(`_clones/rhwp/samples/2022년 국립국어원 업무계획.hwp`) | 35 | 3.905, 3.976, 4.050 | 1.958, 1.988, 2.015 | 0.500 |
| `public/kr_156489570_196686770.hwp` | 87 | 13.040, 13.627, 14.050 | 6.720, 7.005, 7.252 | 0.514 |
| 간장 기증 연구 보고서 | 215 | 24.038, 24.470, 24.789 | 12.287, 12.330, 12.465 | 0.504 |

- 다섯 문서 모두 `hwp_views`가 기존 방식의 0.50~0.51배다. 같은 방식 세 번의 흔들림(최대 8%)보다 차이가 훨씬 크다.
- 줄어든 시간은 문서 변환 한 번(기존은 `build_document`와 `read_hwp_view`가 저마다 변환한다)과 `hwp_source` 두 번이다. 쪽 수는 piclayout15 H1 스캔의 `pages` 값이다.
- 모델이 있으면 그림 OCR이 변환마다 돌아 기존 방식은 OCR을 두 번 한다. 위 표본 59건의 모델 있음 합계도 561.6초에서 280.6초로 0.50배였다(37f4e63, 작업자 3, 한 번씩).

## 공개 점검

812653a 이후 추가한 줄과 커밋 메시지를 회사 자료(34개 파일)와 맞댔다(piclayout15의 `public_check.py`·`internal_names.py` 사본, `public-check.out`·`internal-names.out`).

- 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, 회사 자료의 16진 값은 0건이다.
- 32자 이상 겹친 18건은 회사 요청에 적힌 공개 시그니처의 인자 줄(`ocr_block_prefix: str | None = None,` 등), 이미 있던 로거 이름과 호출 모양(`docparse.read_table_grid(path)`), 이 저장소의 함수 이름이다. 회사 자료의 식별자 가운데 새로 들어온 10개도 요청 시그니처의 공개 이름(`hwp_views`, `rea_error`, `figure_paragraphs` 등)과 그림 목록 필드(`Figure.element`)다.
- 처음 지은 rea 서식 내부 함수 이름이 회사 자료의 비공개 이름과 겹쳐 0671269에서 `_located_layout`으로 바꿨다. 그 이름은 22ee499 커밋 메시지에 남아 있다. 이력을 고쳐 쓰지 않는다는 지시에 따라 그대로 두었다.

## 전체 확인

| 검사 | 결과 | 명령·출력 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,359 통과, 실패 0, 건너뜀 0(33분 17초) | together14와 같은 변수와 `DOCENGINE_CHROMIUM`, `uv run --python 3.12 pytest -q -rs -p no:cacheprovider` → `pytest-a2.out` |
| (나) 전체 pytest(말뭉치 없음) | 돌리지 않았다(지휘자 결정, release15에서 돈다) | |
| (다) 뷰어 인수 시험 | 돌리지 않았다(같은 결정). (가) 전에 `npm ci && npm run build`만 했다 | `viewer-build.out` |
| ruff·format·mypy | ruff 통과, format 383개 파일 그대로, mypy 155개 파일 문제 없음 | `ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src` → `lint.out` |

- (가)를 처음 40414d5에서 돌렸을 때 3,358 통과·1 실패였다(`pytest-a.out`). 실패는 `test_req_cmp_001_compat_package.py`의 대응표 시험으로, mapping.md 「hwp_views」 표의 첫 열 「| \`document\` |」 꼴 다섯 줄을 계약 이름 줄로 셌다. 시험은 그대로 두고 b9301f4에서 표기를 고쳤다. 그 뒤 0671269 코드에서 (가)를 다시 돌린 결과가 위 줄이다. 그때 작업 폴더에는 이 기록과 README 한 문장만 커밋 전이었다(`pytest-a2.status`).
- 통과 수는 piclayout15 (가)의 3,326보다 33건 많다. piclayout15가 (가) 뒤에 더한 단위 시험 9건과 이 노드의 그때 새 시험 24건이다.
- 37f4e63·dfa8c7d 뒤에는 지휘자 결정대로 전체 pytest를 다시 돌리지 않았다. 바뀐 곳의 시험 파일 7개(`test_req_cmp_004_cell_ocr.py`, `_005_hwp_views.py`, `_004_unfold_tables.py`, `_004_okf_elements.py`, `_004_table_grid.py`, `_005_view_calls.py`, `_001_compat_package.py`)가 37f4e63에서 140 통과(`fix-tests.out`), dfa8c7d에서 새 시험이 든 3파일이 51 통과했고 ruff·format·mypy도 통과했다. 이 노드의 새 시험은 지금 33건(칸 14, hwp_views 19)이다.
- 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)은 출발 커밋 측정에도 있었다.

## 범위 밖 영향

- `build_document`·`read_table_grid`·`read_hwp_view`·`build_rea_layout`의 출력은 모델 없음·있음 모두 출발 커밋과 같다(위 「불변 비교」). 칸 안 그림 OCR 규칙과 rea OCR 글 층, 접두사, OCR 표 빼기는 `hwp_views`에서만 켜진다.
- 엔진·정본·스키마·결과 판·서버·명령줄은 바뀌지 않았다.

## 확인하지 못한 것

- hwp 파일을 처음부터 만드는 시험 자료는 만들지 못했다. 손으로 만든 정본과 공개 말뭉치 hwp, 모의 `PageOcr`로 같은 성질을 확인했다.
- hwp_views 시험의 출발 커밋 RED는 import 오류다. 변이 19가지로 대신했다.
- 37f4e63·dfa8c7d 뒤의 전체 pytest는 돌리지 않았다(지휘자 결정, 바뀐 곳의 시험 파일만).
- 회사 표본으로 하는 실제 대조와 agent-w 시험은 회사가 0.0.2 휠로 한다.
- (나)·(다) 검사와 macOS·Windows 실행은 하지 않았다. 새 코드는 표준 라이브러리(`logging`)와 기존 모듈만 쓰고 운영체제별 분기가 없다.
- `picture_layout=True`로 만든 정본에서 hwp_views와 칸 OCR 표 줄을 H1 문서로 세지 않았다. OCR 표 처리는 손으로 만든 정본으로만 확인했다.
