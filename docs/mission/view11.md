# mission-2 view11 노드: 쪽 HTML 글 층과 read_hwp_view의 파일 격자 추출기 경유

docparse 0.4.0 호환 계층(`src/docparse`)은 사내 모듈 agent-w가 쓰는 docparse 0.4.0을 코드 수정 없이 갈아 끼우려고 만든 계층이다. 6차 회사 대조(2026-12-07, 공개 develop 13f6dca)에서 호환 계층에서만 실패한 agent-w 시험은 17건이고, 이 노드는 그 가운데 서식 보기 경로 2건을 맡았다.

- 쪽 HTML 글 층: agent-w는 저장해 둔 rea 서식(`build_rea_layout`·`read_hwp_view`가 만든 형식 2 dict)을 `render_rea_page_html`로 쪽 HTML로 바꾸고, 9쪽 문서에서 `<svg class="text-layer"`가 9개 나오기를 기대한다. 호환 계층은 0개였다.
- 경고 집계: agent-w 시험은 파일 격자 추출기 메서드 `HwpExtractor.extract_with_layout`을 바꿔 끼워 경고 하나를 내게 하고, `read_hwp_view`로 만든 표 기록의 파서 경고 수가 1이기를 기대한다. 호환 계층은 0이었다. 10차 table10 노드는 `read_table_grid`만 이 메서드를 거치게 했다.

회사 시험 코드는 이 기계에 없어, 회사 대조 기록의 실패 단언(pytest 실패 출력에서 실패가 난 소스 줄과 단언 비교 내용)과 계약 JSON, 3차 보고서, rea-hwp 공개 저장소로 docparse 동작을 추론했다. 근거 수준은 아래 「근거」 표와 `docs/compat/mapping.md` 「rea 서식 형식 2」의 「글 층」 표에 나눠 적었다.

출발 커밋은 b4ee674이고 새 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 8391a35 | 동작 | `read_hwp_view`가 한 번 읽은 파일을 `document` 인자로 넘겨 `extract_with_layout`으로 표 격자를 만든다 |
| 878cd61 | 동작 | `build_rea_layout`·`read_hwp_view`가 `pages[].text_layer`에 docparse 모양 글 층을 넣고, `render_rea_page_html`은 그것을 쪽 SVG 뒤에 그대로 둔다. 예전 호환 서식은 `text_lines`로 글 층을 그린다 |
| 78405f5 | 구조 | 글 층 함수 이름과 대응표 서술에서 회사 자료의 비공개 이름을 뺐다(공개 점검) |
| 1146af8 | 문서 | 대응표 「글 층」 표의 첫 칸이 계약 이름 행으로 세어지던 것을 고쳤다 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1: 쪽 HTML에 docparse와 같은 글 층(`<svg class="text-layer"`)이 쪽마다 나오고 `read_hwp_view`가 파일 격자 추출기를 거쳐 경고를 센다는 것을 시험이 보이며, 근거 수준을 기록한다 | 만든 서식의 쪽 HTML마다 글 층 svg가 하나씩 나오고(6쪽 문서 시험, 13건 971/971쪽, H1 5,968/5,968쪽), `read_hwp_view`는 바꿔 끼운 추출기의 표 격자를 돌려주며 그 경고가 추출 로거에 한 건 남는다(시험). 근거 수준은 아래 「근거」와 mapping.md 「글 층」·「6차 대조 뒤 보기 경로」에 나눠 적었다. 회사 시험에서 통과하는지는 확인하지 못했다 | 아래 「근거」「시험」「보기 경로」 |
| c2: 회사 표본 13건과 H1 545건 끔 출력에서 바뀐 필드 밖 차이가 b4ee674와 0이고 hwpx 175건·오피스 88건 호환 출력이 그대로이며, 고친 동작마다 그것 없이는 실패하는 시험이 있고, 계약 시험·check_compat이 결함 0이다 | 끔 출력(엔진 제목 선택지 `DOCPARSE_ENGINE_HEADINGS`를 주지 않은 기본 출력) 차이 13건·545건 모두 0, 보기 경로에서 바뀐 필드는 `text_layer`와 쪽 HTML 글 층뿐, hwpx·오피스 263건 필드 차이 0. 새 시험은 모두 고치기 전 코드나 변이 사본에서 실패한다. check_compat names·signatures 결함 0, shapes는 허용 목록 안의 15(바뀐 두 항목은 줄어든 쪽), 전체 pytest 3,000 통과 | 아래 「시험」「전후 측정」「계약 시험과 check_compat」 |

## 근거

| 고친 동작 | 근거 | 근거 수준 |
|---|---|---|
| `pages[].text_layer`를 `<svg class="text-layer" style=… viewBox="0 0 폭 높이">`로 만들고 줄마다 `<text style="white-space:pre" class="ln" data-source-paragraph=… data-end=… data-band=…>` 안에 `<tspan x=… y=… font-family=… font-size=…>`를 둔다 | 3차 보고서 2.2가 docparse `text_layer` 값을 이 모양으로 적었다. docparse 0.4.0이 쓴 rea-hwp 0.2.13(공개 저장소의 판 표시 커밋 ac6afc7)의 `render/html.py` `text_layer`가 `<svg class="text-layer" viewBox>` 안에 줄마다 `<text class="ln" data-end data-band>`와 `<tspan x y font-family font-size>`를 낸다. `style`과 `data-source-paragraph`는 docparse가 더한 것으로 보인다 | 모양은 확인함. 값을 정본 글자 조각에서 만드는 규칙(줄 단위, 공백 자리, 띠)은 추론함 |
| `render_rea_page_html`은 저장된 `text_layer`를 쪽 SVG 뒤에 그대로 둔다 | 3차 보고서 2.3은 docparse가 쪽마다 HTML을 만들 때 그림 `href`를 바꾸고 쪽 div에 `style`을 붙인다고만 적었다. 계약 표본의 쪽 HTML 태그에 `tspan`이 있는데 `text_lines`에는 글자별 자리가 없으므로, 쪽 HTML의 글 층은 build 때 저장한 `text_layer`에서 온다고 보았다 | 추론함 |
| 글 층이 docparse 모양이 아닌 예전 서식은 `text_lines`를 줄 폭에 맞춘 `<text … class="ln fit" … textLength=…>`로 그린다 | 지휘자 조건(letter-84): 예전 호환 판으로 저장된 서식이 회사 쪽에 남아 있을 수 있으니 그 서식도 글이 보여야 한다. 예전 호환 판은 `text_layer`에 빈 값이나 docengine 뷰어 조각(`<div class="tl">`, 투명하게 만드는 CSS 없이 넣으면 글이 보이게 겹친다)을 저장했다 | 호환 계층의 결정 |
| `data-end`·`data-band`를 채우고 빈 값 칸 경고를 남기지 않는다 | rea-hwp 0.2.13의 공식: `data-end`는 줄 끝 x, `data-band`는 위 끝(기준선 − 글자 크기 × 0.85)과 높이. rea-hwp는 조판 줄 몫과 글자 상자를 합치지만 정본에 조판 줄 몫이 없어 글자 상자만 쓴다 | 공식은 확인함, 줄 몫을 빼고 정한 값은 추론함 |
| `read_hwp_view`가 `HwpExtractor(image_dir=None, strict=False, visible_tables=False).extract_with_layout(path, document=…)`로 표 격자를 만든다. `document`에는 한 번 읽은 파일(`ReadFile`, 원본 바이트와 정본)을 넘긴다 | 실패 단언은 `read_hwp_view`로 만든 표 기록의 파서 경고 수를 보고, 경고를 내는 쪽은 시험이 바꿔 끼운 이 메서드다(table10이 같은 근거로 `read_table_grid`를 고쳤다). 계약의 `extract_with_layout(path, *, document=None)`에서 `document`는 이미 연 문서를 넘기는 자리로 보인다 | 추론함. docparse가 `document`에 무엇을 넘기는지 모른다 |

docengine 자체 쪽 보기와 검토 화면(`docengine.view`, `docengine review`)은 `render_rea_page_html`을 쓰지 않는다. 저장소에서 이 함수를 부르는 곳은 호환 계층 시험과 계약 추출 도구뿐이다. 그래서 docengine 뷰어의 글 층(`docengine.view.text_layer`, `<div class="tl">`)은 바뀌지 않고, `build_rea_layout`은 이제 그 함수를 쓰지 않는다.

## 지휘자 조건과 바꾼 기존 시험

처음에는 `render_rea_page_html`이 저장된 `text_layer`만 넣게 하고, 그 때문에 깨지는 기존 시험 두 곳을 바꾸려고 지휘자 승인을 구했다. 지휘자는 다음 조건을 걸었다.

- letter-84: `text_layer`가 빈 예전 호환 서식도 글이 보여야 하므로 `text_lines`로 그리는 대체 경로를 남긴다. 기존 시험 `test_older_compat_layout_still_renders_pages`는 입력과 단언을 그대로 둔 채 통과해야 하고, 그대로 넣는 경로와 대체 경로를 새 시험으로 각각 단언하며, 두 분기를 되돌린 변이에서 실패하는지 본다.
- letter-86: 두 경로가 모두 `data-end`·`data-band`를 채우면 `EMPTY_FIELD_CALLS`의 `render_rea_page_html` 항목(빈 값 경고 1건을 단언함)을 빼도 된다. 값 시험은 rea-hwp 0.2.13 공식으로 시험 안에서 계산한 기대값과 맞대고, 시험 변경은 이 기능의 fix 커밋에 넣는다.

그래서 대체 경로를 남겼고, 그 조건을 「빈 값」이 아니라 「`<svg class="text-layer"`로 시작하지 않음」으로 잡아 예전 뷰어 조각을 저장한 서식도 대체 경로로 보낸다. 기존 시험 `test_older_compat_layout_still_renders_pages`는 바꾸지 않았고 통과한다. 바꾼 기존 시험은 `EMPTY_FIELD_CALLS` 항목 하나뿐이고 878cd61에 들어 있다.

## 시험

새 시험은 고치기 전 코드(b4ee674의 `git archive` 사본 src를 `PYTHONPATH` 앞에 둠)에서 돌려 실패를 확인했다(`data/bench/view11/red-b4ee674.out`). 고치기 전 코드에 없는 함수를 부르는 단위 시험과, 고치기 전에도 통과하는 지키는 시험은 고친 코드 사본의 한 곳을 일부러 깬 변이에서 실패하는지 확인했다(`data/bench/view11/mutate.sh`, 출력은 `data/bench/view11/mut/<이름>.out`).

| 시험 | 확인하는 동작 | 실패 확인 |
|---|---|---|
| `test_req_cmp_005_rea_page_html.py::test_page_html_puts_the_stored_text_layer_right_after_the_page_svg` | 저장된 docparse 모양 글 층이 쪽 SVG 바로 뒤에 그대로 들어간다 | b4ee674에서 단언 실패. 대체 경로만 쓰게 깬 변이(`always-fallback`)에서 실패 |
| `test_req_cmp_005_rea_page_html.py::test_an_older_layout_without_a_docparse_text_layer_draws_its_text_lines_fitted[빈 값·뷰어 조각]` | 예전 서식은 `text_lines`를 `ln fit` 줄로 그리고, `data-end`·`data-band`가 시험 안에서 rea-hwp 공식으로 계산한 값과 같다 | 저장된 값만 쓰게 깬 변이(`never-fallback`)에서 두 매개변수와 기존 시험 `test_older_compat_layout_still_renders_pages`가 함께 실패하고, 빈 값만 대체하게 깬 변이(`empty-only-fallback`)에서 뷰어 조각 1건 실패 |
| `test_req_cmp_005_rea_page_html.py::test_every_page_of_a_built_layout_has_one_text_layer_svg`(말뭉치, 6쪽 문서) | 만든 서식의 쪽 HTML마다 글 층 svg가 하나씩, 모두 6개 | b4ee674에서 단언 실패(`[0, 0, 0, 0, 0, 0] == [1, 1, 1, 1, 1, 1]`) |
| `test_req_cmp_005_rea_page_html.py::test_text_layer_lines_copy_the_text_lines_and_sit_on_the_drawn_glyphs`(말뭉치, d01) | build 때 `text_layer`를 채우고, `.ln`마다 글이 `text_lines`의 글과 같고 `data-source-paragraph`가 같으며 tspan x가 줄 범위 안에 있다 | b4ee674에서 단언 실패(글 층이 `<div class="tl">`) |
| `test_req_cmp_005_rea_page_html.py::test_text_layer_band_spans_the_glyph_box_and_ends_at_the_line_end`(말뭉치, d01) | 첫 줄의 `data-end`가 줄 끝, `data-band`가 기준선 − 0.85 × 크기와 크기 | b4ee674에서 `IndexError`(줄이 없음). 띠 비율을 0.8로 깬 변이(`ascent`)에서 단언 실패 |
| `tests/unit/test_rea_text_layer_lines.py` 5건 | 그리지 않은 공백은 앞 단어에 잇고 다음 단어는 새 tspan, 글꼴이 바뀌면 새 tspan, 한 글리프로 그린 글자는 첫 자리만, 줄 머리 글자는 줄 시작 x, 회전 글자 줄은 `ln fit` | 각각 그 규칙을 지운 변이(`split-after-gap`, `split-font`, `joined`, `head-x`, `no-fit`)에서 단언 실패 |
| `test_req_cmp_005_view_calls.py::test_read_hwp_view_takes_its_table_grid_from_the_grid_extractor_and_its_warning_is_counted`(말뭉치) | 바꿔 끼운 추출기가 낸 표 격자를 돌려주고, 그 경고가 추출 로거에 한 건 남는다 | b4ee674에서 단언 실패(실제 d01 격자가 나옴) |
| `test_req_cmp_005_view_calls.py::test_read_hwp_view_reads_the_file_once_and_hands_it_to_the_grid_extractor`(말뭉치) | 파일을 한 번만 읽고(정본 만들기 1회), 표 격자는 `read_table_grid`와 같다 | 고치기 전에도 통과(지키는 시험). `document` 없이 부르게 깬 변이(`twice`)에서 단언 실패(두 번 읽음) |
| `test_req_cmp_005_view_calls.py::test_grid_extractor_refuses_a_document_made_outside_the_compat_layer` | 호환 계층 밖에서 만든 `document`는 미완성 호출(`CompatGapError`) | 고치기 전에도 통과. 모든 `document`를 받게 깬 변이(`any-doc`)에서 `AttributeError`로 실패 |

`test_text_layer_lines_copy…`는 처음에 첫 tspan x가 `text_lines`의 `x_pt`와 같다고 단언했다. d01의 글머리 기호 줄은 기호 글자가 요소 글에 없어 `x_pt`(줄의 첫 글자 조각 시작)가 첫 글자 x보다 앞에 있으므로, 이 기대가 틀렸다. 그래서 모든 tspan x가 줄 범위 [`x_pt`, `x_pt` + `width_pt`) 안에 있는지로 고쳤다.

## 전후 측정

측정은 커밋별 `git archive` 사본의 src를 `PYTHONPATH` 앞에 두고 돌렸고(측정 중 소스 변경이 섞이지 않게 함), 엔진 제목 선택지는 끔(`DOCPARSE_ENGINE_HEADINGS` 없음)이다. 고친 뒤 트리는 78405f5다(1146af8은 문서만 바꿨다). 스크립트와 출력은 저장소에 넣지 않는 `data/bench/view11/`에 있다(`run_measure.sh`, `measure_v11.py`, `compare_v11.py`, 비교 출력 `compare.out`).

### 끔 출력(회사 표본 13건, H1 545건)

together10의 `measure_t10.py`(문서마다 `build_document`·`chunk_document`(markdown·plain·agent-w 모양)·`read_table_grid` repr의 SHA-256, 제목·요소·청크 수, `read_table_grid`가 남긴 WARNING)로 78405f5를 측정하고, together10이 같은 스크립트로 측정한 0f77587 출력과 맞댔다. 0f77587과 b4ee674 사이에 src 변경은 없다(`git diff --stat 0f77587 b4ee674 -- src`가 빈 출력).

| 표본 | 오류 문서 | 끔 필드가 다른 문서 |
|---|---|---|
| 회사 표본 13건 | 0 | 0 |
| H1 545건 | 0 | 0 |

### 보기 경로(rea 서식·쪽 HTML·표 격자)

`measure_v11.py`는 문서마다 `read_hwp_view(path, 그림 폴더)`와 `render_rea_page_html(서식, image_url=…)`을 부르고, 글 층을 뺀 rea 서식(`text_layer` 밖 키 전부), 글 층 svg를 뺀 쪽 HTML, 표 격자 repr의 해시와 `docparse` 로거 WARNING을 적는다. 두 트리를 같은 작업자 수(13건 2개, H1 3개)로 잇달아 측정했다.

| 값 | 13건 b4ee674 → 78405f5 | H1 545건 b4ee674 → 78405f5 |
|---|---|---|
| 오류 문서 | 0 → 0 | 0 → 0 |
| 글 층을 뺀 rea 서식·글 층을 뺀 쪽 HTML·표 격자·WARNING이 다른 문서 | 0 | 0 |
| `text_layer`가 다른 문서 | 13 | 545 |
| 쪽 / 쪽 HTML의 `<svg class="text-layer"` | 971 / 0 → 971 / 971 | 5,968 / 0 → 5,968 / 5,968 |
| `text_lines` / 글 층 `.ln` 줄 / 글이 `text_lines`와 다른 줄 | 50,433 / 0 / - → 50,433 / 50,433 / 0 | 523,681 / 0 / - → 523,681 / 523,681 / 0 |
| `tspan` / 회전 글자 줄(`ln fit`) | 0 / 0 → 194,011 / 0 | 0 / 0 → 1,341,735 / 226 |
| `read_hwp_view` 중 WARNING이 남은 문서 | 0 → 0 | 0 → 0 |

바뀐 필드는 `pages[].text_layer`와 쪽 HTML의 글 층뿐이다. 경고 수는 시험이 추출기를 바꿔 끼울 때만 달라지고, 실제 추출기로 읽을 때는 두 트리 모두 WARNING이 없다.

### 시간

같은 측정에서 문서마다 `read_hwp_view`와 쪽 HTML 시간을 더한 값은 다음과 같다. 문서별 비율(고친 뒤 / 고치기 전)의 10~90% 범위가 넓어, 이 측정만으로는 차이를 결론 내지 못한다.

| 표본 | 합(초) | 문서별 비율 중앙값(10~90%) |
|---|---|---|
| 13건 | 94.9 → 87.9 | 0.996(0.795~1.206) |
| H1 545건 | 947.9 → 988.6 | 1.03(0.808~1.279) |

그래서 파싱을 뺀 서식 만들기(`rea_layout`, 같은 정본)와 쪽 HTML 시간만 13건에서 두 트리를 번갈아 두 번, 번마다 세 번 반복해 최소값을 측정했다(`layout_time.py`, `layout-time.out`). 서식 만들기는 합 8.87초에서 10.68초(+20%)로 늘었고, 가장 큰 차이는 d12의 2.83초 → 3.32초다. 쪽 HTML은 글 층을 저장된 문자열로 넣으므로 0.098초에서 0.017초로 줄었다. d12 프로파일에서 서식 만들기 시간의 대부분은 원래 있던 hwp 원본 기록 읽기(7.3초 중 5.5초, 프로파일 상태)이고, 글 층 만들기는 0.8초다. 늘어난 시간은 파싱을 포함한 `read_hwp_view` 한 번(13건 합 약 90초)의 2% 정도다. `read_hwp_view`는 지금처럼 파일을 한 번만 읽는다(시험 `test_read_hwp_view_reads_the_file_once_and_hands_it_to_the_grid_extractor`).

### hwpx 175건과 오피스 88건

together10의 `formats_dump.py`(끔·켬 `build_document` 요소 전체, 청크 세 가지, `read_table_grid` 해시)로 78405f5를 측정하고 together10의 0f77587 출력과 맞댔다. 263건 모두 필드가 같고, 암호 걸린 hwpx 1건이 두 트리에서 같은 `EncryptedDocumentError`로 끝난다. 이 노드의 변경은 hwp 5.0만 받는 `build_rea_layout`·`read_hwp_view`와 저장된 서식을 받는 `render_rea_page_html`에만 닿는다.

## 계약 시험과 check_compat

| 검사 | 결과 | 출력 |
|---|---|---|
| `tools/check_compat.py names`(78405f5와 동작이 같은 878cd61 사본) | 통과 31, 결함 0 | `check-names-signatures.out` |
| `tools/check_compat.py signatures --reference-json <계약 JSON>` | 통과 30, 결함 0, 검사불가 0 | 같은 파일 |
| `tools/check_compat.py shapes`(표본 `public/law_17649223.hwp`, b4ee674·878cd61 사본에서 각각 뽑음) | 두 트리 모두 표본 구조 차이 15, 비교하지 못한 항목 0. 바뀐 것은 두 줄이다. `render_rea_page_html.tags`에 기준의 `tspan`이 생겨 남은 차이는 호환 쪽의 `style`(쪽 SVG의 `@font-face`) 하나이고, `render_rea_page_html.attributes`에 기준의 `data-band`·`data-end`가 생겨 남은 차이는 호환 쪽의 `transform`(장평) 하나다. 이 도구는 항목 안의 차이 수가 아니라 다른 항목 수를 세므로 15는 그대로다 | `shapes-b4ee674.out`, `shapes-878cd61.out` |
| 계약 시험 묶음 `tests/acceptance/test_req_cmp_00*.py`(878cd61과 같은 작업 폴더) | 통과 552, 실패 1. 실패는 대응표 시험(`test_mapping_has_one_row_per_contract_name`)이 새 「글 층」 표의 `tspan`·`viewBox` 행을 계약 이름 행으로 센 것이고 1146af8에서 고쳤다(그 시험 단독 통과). 전체 pytest에 다시 들어 있다 | `pytest-cmp-wip.out` |
| `ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src` | 통과, 356개 파일 그대로, 150개 파일 문제 없음 | `lint.out` |
| 전체 pytest(1146af8 작업 폴더, 커밋 전 변경은 이 기록과 mapping.md 표본 비교 두 행뿐. Python 3.12, 말뭉치·LibreOffice·계약 JSON·KaTeX 변수, 뷰어는 `npm ci && npm run build`로 먼저 빌드) | 통과 3,000, 실패 0, 건너뜀 0(2,446초, 0:40:46). 경고 1건은 시험 의존성의 사용 중단 안내다 | `pytest-full.out` |

## 공개 저장소 점검

together10의 세 점검 스크립트를 이 worktree와 6차 회사 자료(2026-12-07)까지 보게 고친 사본(`data/bench/view11/public_check.py`, `public_check12.py`, `internal_names.py`)으로, b4ee674 이후 추가 줄(이 기록 포함)과 커밋 메시지를 점검했다.

| 점검 | 결과 |
|---|---|
| 회사 자료와 32자 창이 같은 곳 | f388baa까지 17줄이다. 그 가운데 한 줄은 겹친 조각을 인용한 이 행 자체이고, 나머지 16줄은 모두 docparse 출력 모양(`<text style="white-space:pre" class="ln" data-source-paragraph=`), 계약 이름·시그니처(`docparse.render_rea.render_rea_page_html`, `extract_with_layout(path, *, document=None)`, `image_dir, strict, visible_tables`), 로거 이름, 이 저장소의 도구 명령(`tools/check_compat.py signatures --reference-json`)이다. 회사 문장은 0곳이다 |
| 사내 경로, 이 기계 절대 경로, 깊은 상대 경로, docparse 소스 경로·줄 번호, 회사 커밋 값 | 모두 0 |
| 회사 자료와 12자 넘게 겹치는 한국어 구절 | 6곳. b4ee674에 이미 있던 대응표 문장 한 곳(고친 줄에 함께 들어 있음)과 「호환 계층에서만 실패한」·「확인하지 못했다」·「비교하지 못한 항목 0」 같은 일반 서술이다 |
| 회사 실패 단언의 문자열 값 | 추가 줄에서 걸린 값은 `text`·`html`·`tables`·`after` 같은 일반 단어, 판 표기 `0.4.0`, 그리고 docparse 글 층 머리 `<svg class="text-layer"`(이 노드가 맞춘 출력 모양)다 |
| 회사 시험 이름 | 0 |
| 회사 자료의 밑줄·점 식별자 가운데 새로 들어온 것 | 0. 처음 점검에서 글 층 함수 이름 하나(docparse 비공개 함수와 같은 이름)와 대응표의 rea-hwp 함수 이름 하나가 걸려 78405f5에서 뺐다 |

## 범위 밖 영향

- 예전 호환 판으로 만든 서식(`text_layer`가 빈 값이거나 `<div class="tl">`)은 이제 docparse 모양 글 층(`ln fit` 줄)으로 그려진다. 이전 판의 쪽 HTML에 있던 `<svg class="text-lines">`와 그 줄 모양(`<text x y font-size data-source-paragraph>`)은 더 나오지 않는다.
- `render_rea_page_html`은 빈 값 칸 WARNING(`data-band`·`data-end`)을 남기지 않는다. agent-w가 쪽 HTML을 만드는 동안 추출 로거의 경고를 센다면 그 수가 하나 준다.
- `HwpExtractor.extract_with_layout`은 이제 `document`로 호환 계층의 `ReadFile`을 받는다. 밖에서 만든 `document`는 전과 같이 미완성 호출이다.
- docengine 엔진, `build_document`·`chunk_document`·`read_table_grid` 출력, docengine 뷰어와 검토 화면은 바뀌지 않았다(위 「전후 측정」).

## 확인하지 못한 것

- 고친 뒤 agent-w 시험에서 두 건이 통과하는지. agent-w 시험은 회사에서만 돌 수 있다.
- `docs/compat/mapping.md` 「6차 대조 뒤 보기 경로」 1~4번: docparse 글 층 svg의 `style`·`viewBox` 단위·장평 `transform`, 띠와 공백 자리 차이가 agent-w 화면에 주는 영향, docparse가 저장된 `text_layer`를 그대로 넣는지, docparse `read_hwp_view`가 `document`에 무엇을 넘기는지. 특히 agent-w 시험이 바꿔 끼운 메서드가 `document` 키워드를 받지 않으면 호환 계층의 호출은 `TypeError`로 끝난다.
- 장평이 1이 아닌 글자에서 rea-hwp가 넣는 `transform`을 호환 글 층은 넣지 않는다. 브라우저 글꼴 폭이 조판 폭과 달라 고르기 띠가 글자와 어긋나는 정도는 측정하지 않았다.
