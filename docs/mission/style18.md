# mission-13 style18 노드: 흐름 보기 스타일 분리(`flow.css`), CSS 라디오 시트 탭, `xlsx`·`ods` 쪽·시트 표 동봉

이 문서는 mission-13의 `style18` 노드(출발 커밋 `develop` `edefb74`, 브랜치 `mission/style18`)에서 수행한 흐름 보기 스타일시트(`flow.css`) 분리, `FLOW_VIEW_VERSION = 2` 추가, JavaScript 없는 CSS 라디오 시트 탭과 표 가독성 규칙 구현, `xlsx`·`ods` 패키지의 쪽·시트 표 동봉, 규격·요구사항(`REQ-SRV-042`) 갱신, 그리고 기준 커밋 `120df55`(0.0.4) 사본 서버와 나란히 띄운 실서버 바이트 비교 및 Playwright `<iframe sandbox="">` 브라우저 검증 결과를 정리합니다.

## 1. 배경과 범위

기존 흐름 보기(`src/docengine/view/flow.py`)는 `<style>` 요소와 `<col>`·`<tr>`·`<td>`의 인라인 `style` 속성을 `flow.html` 안에 직접 넣었습니다. 클라이언트가 `flow.html`을 `<iframe sandbox="" srcdoc>`으로 띄우면 인라인 스타일이 엄격한 콘텐츠 보안 정책(CSP)에 걸리고, 여러 시트가 있는 스프레드시트(`xlsx`·`ods`)는 시트가 세로로 이어져 나열되었습니다. 또한 LibreOffice 조판으로 쪽이 생성된 `xlsx`·`ods` 패키지에는 `flow.html`이 담기지 않았습니다.

- **맡은 범위**: 18차 계약 3절(C3-1~C3-3), 공통 원칙(C0-1~C0-4), 인수 조건 A8-1·A8-2.
  - `flow.html`에서 `<style>` 요소와 모든 인라인 `style` 속성을 없애고 `<head>`에 `<link rel="stylesheet" href="flow.css">`를 둡니다.
  - 외부 글꼴·외부 주소 없이 고정 기본 규칙과 문서 내 등장 순으로 결정적 class를 생성하는 `flow.css`를 패키지에서 `flow.html` 바로 뒤에 수록하고, `complete.json`의 `files`·`entries`와 `package_encoding=gzip`·AES-256-GCM 암호화 규칙을 적용합니다.
  - 시트 격자(`xlsx`·`ods`·`csv`)에서 숨김 시트를 제외하고 보이는 시트가 둘 이상이면 JavaScript 없는 CSS 라디오 탭(`<input type="radio">`·`<label>`)을, 시트가 하나면 탭 없는 표를 냅니다. 숫자 칸 오른쪽 정렬, 병합 칸, 머리 행 음영, 가로·세로 스크롤 컨테이너, 행·열 틀 고정을 제공합니다.
  - `xlsx`·`ods`는 LibreOffice로 쪽이 생겨도 `flow.html`·`flow.css`와 `"flow_images": []`를 함께 담습니다(단 복사 방지용 `raster=True` 패키지는 제외).
  - `src/docengine/model/types.py`에 `FLOW_VIEW_VERSION = 2`를 추가하고 `VIEW_OUTPUT_VERSION = 1`은 유지합니다.
  - `docs/spec/package.md`, `docs/spec/openapi.yaml`, `docs/spec/requirements.yaml`(`REQ-SRV-042`)과 요구사항 수 추적 3곳을 갱신합니다.
- **범위 밖(후속 노드)**: 문서별 `view_signature` 접미사(`:fl2`·`:lo…`)와 `/v1/health` 조판기 필드(`sig18`), 기본 뷰어의 `flow.css`·그림 실제 적용과 쪽·시트 전환 UI(`viewer18`). 다만 `develop`에서 기존 뷰어 시험이 깨지지 않도록 지휘자 사전 승인(`letter-1189`) 아래 `viewer/src/app/app.ts`의 `showFlow`에서 상대 경로 `<link rel="stylesheet" href="flow.css">`를 걷어 내는 1곳만 별도 `fix:` 커밋으로 수정했습니다.

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C3-1·A8-2(`flow.html` 인라인 스타일 0건, 결정적 `flow.css`가 `flow.html` 바로 뒤에 담겨 `files`·`entries` 포함, `120df55` 실패 → 현재 통과) | 통과 | `src/docengine/view/flow.py`, `src/docengine/package/__init__.py`, `tests/acceptance/test_req_srv_042_flow_style_tabs.py`. `120df55` 사본에서 13건 중 신규 11건 `AssertionError` 실패(`data/mission18/style18/red_on_120df55.txt`) → 현재 브랜치에서 13건 전부 통과(`data/mission18/style18/green_on_head.txt`) |
| `c2`: 계약 C3-2·A8-1(다중 시트 `xlsx`·`ods` CSS 라디오 탭, LibreOffice 시 쪽+`flow.html`·`flow.css` 동봉, JavaScript 끈 `sandbox` iframe 브라우저 확인) | 통과 | `tests/acceptance/test_req_srv_042_flow_style_tabs.py`(`test_req_srv_042_c3_2_a8_1_live_server_xlsx_ods_with_and_without_libreoffice`, `test_req_srv_042_a8_1_browser_sandbox_iframe_tabs_scroll_and_frozen_panes` 통과), `data/mission18/style18/byte_compare_result.json`(`49156.xlsx` 2쪽+`flow.html`·`flow.css`, `56644.xlsx` 7쪽+`flow.html`·`flow.css`) |
| `c3`: 계약 C3-3·C0-3(`FLOW_VIEW_VERSION = 2`, `hwp5`·`pdf` 패키지는 `120df55`와 C0-2 허용 차이 외 동일) | 통과 | `src/docengine/model/types.py`(`FLOW_VIEW_VERSION = 2`, `VIEW_OUTPUT_VERSION = 1`), `data/mission18/style18/byte_compare_result.json`(`all_ok: true`, `19/19`, `hwp5` 2건·`pdf` 2건·`image` 2건·`docx` 1건·`pptx` 1건 `byte_mismatches: []`, `header_mismatches: []`, `unexpected_extras: []`, `head_view_signature: "pm1:vo1"`) |
| `check`: 공통 확인 명령 7개 적합성 시험과 전체 시험·뷰어 시험·정적 검사 | 통과 | `data/mission18/style18/check.out`(`93 passed` in `41.55s`), `data/mission18/style18/full_pytest.txt`(`3777 passed, 2 skipped` in `2200.41s`), `npm --prefix viewer run test:acceptance`(`20 passed, 0 failed`), `ruff check`·`ruff format --check`(428파일)·`mypy src`(162파일) 오류 0건 |

## 3. 구현 요약

### 3.1 사전 구조 정리 (`96acf8b`)
- `src/docengine/view/flow.py`에서 `_sheet_element_map`, `_frozen_offsets`, `_visible_sheets`를 추출하고, `src/docengine/package/__init__.py`에서 `_include_flow_view`를 추출해 후속 기능 변경을 준비했습니다. 참고로 검토 라운드 1(O2)에서 지적된 대로 `96acf8b`의 `_frozen_offsets`에서 `accumulate(..., initial=0.0)`이 들어오며 고정 칸 인라인 스타일이 일시적으로 `top:0pt`→`top:0.0pt`로 바뀌었으나, 바로 다음 커밋(`fcccadc`)의 `_css_number`로 `top:0pt` 정규화가 복원됐고 이력 재작성 금지 규칙에 따라 커밋 이력은 그대로 두었습니다.

### 3.2 `FLOW_VIEW_VERSION = 2`, 인라인 스타일 class화, `flow.css` 항목 (`fcccadc`)
- `src/docengine/model/types.py`와 `src/docengine/model/__init__.py`에 `FLOW_VIEW_VERSION = 2`를 추가·내보냈으며 `VIEW_OUTPUT_VERSION = 1`은 유지했습니다.
- `src/docengine/view/flow.py`:
  - 기존 인라인 `_STYLE`과 `<style>` 출력을 제거하고 `_document`가 `<head>`에 `<link rel="stylesheet" href="flow.css">`만 두도록 변경했습니다.
  - 외부 글꼴·외부 주소(`url(`, `@import`, `http://`, `https://`) 없이 `_BASE_CSS`(본문 최대 폭 `820px` 가운데 정렬, 한글 글꼴 목록, 제목 여백, 표 머리 음영·칸 여백, `overflow-wrap:anywhere`, `figure`·`img` 가운데 정렬과 `max-width:100%`, 코드 블록·목록 규칙, 고정 칸 `position:sticky`)를 정의했습니다.
  - `_StyleSheet`가 열 너비(`de-w*`), 행 높이(`de-h*`), 행·열 고정 위치(`de-ft*`·`de-fl*`), 셀 서식(`de-c*`)을 문서 안에서 나온 차례대로 결정적 class 이름으로 매기고 중복 조합은 같은 class를 재사용합니다. 색 값(`#rgb`·`#rrggbb`·`#rrggbbaa`)과 유한 수치만 허용해 정본 JSON을 통한 CSS 주입을 차단합니다.
  - 패키지 경로(`_flow_view_with_refs`·`_grid_view`, `embed_css=False`)는 `flow.html`에 `<link rel="stylesheet" href="flow.css">`만 두고 `<style>`·인라인 `style` 속성을 0건으로 유지하며, 단독 HTML 렌더 API(`flow_html`·`grid_html`·`sheet_html` → `api.render_page(html)`·`api.render_sheet`·`/v1/render(format=html)`)는 해당 문서·시트에서 생성한 CSS를 `<style>`로 내장하고 `<link>`를 두지 않아 단독 응답의 서식·틀 고정·열 너비를 보존합니다(`4446729`).
- `src/docengine/package/__init__.py`와 `src/docengine/server/outputs.py`:
  - `FLOW_CSS_FILE = "flow.css"`를 추가해 `build_package`, `_tail_files_with_flow_refs`(`tail_files`·`stream_files`·`/v1/convert`·`/v1/jobs` 공용)에서 `flow.html` 바로 뒤에 `flow.css`를 수록합니다.
  - `is_gzip_entry("flow.css", "gzip")`가 참이므로 `package_encoding=gzip` 시 개별 gzip 압축되고, `key` 지정 시 AAD=`flow.css`로 암호화되며, `complete.json`의 `files`와 `entries`(`include_index=true`)에 자동 포함됩니다.

### 3.3 CSS 라디오 시트 탭과 표 가독성 (`afea07f`)
- `src/docengine/view/flow.py`에 `_GRID_CSS`를 추가했습니다.
  - 숨김 시트(`Kind.SHEET`의 `hidden=True`)를 제외한 보이는 시트가 둘 이상이면 `<div class="de-tabs">` 아래 `<input class="de-tab-input" type="radio" name="de-sheet-tab" id="de-tab-N">`과 `<label class="de-tab-label de-tl-N" for="de-tab-N">`을 생성하고 첫 시트(`id="de-tab-0"`)에 `checked`를 붙입니다. 탭 이름의 특수문자(`<`, `>`, `&`, `"`)는 모두 이스케이프합니다.
  - 동적 CSS 규칙(`#de-tab-N:checked~.de-tab-bar>.de-tl-N`, `#de-tab-N:checked~.de-tab-panels>.de-tp-N{display:flex}`)으로 JavaScript 없이 탭 전환이 동작합니다. 보이는 시트가 하나이면 탭 마크업을 내지 않습니다.
  - 숫자 칸(`int`·`float`, `bool` 제외)에 `de-num`(`text-align:right;font-variant-numeric:tabular-nums`), 머리 행(`frozen_rows > 0`이면 고정 행, 아니면 첫 행)에 `de-hdr`(낮은 명시도 `:where(...)` 배경 `#f3f5f8`로 개별 셀 배경색 class가 항상 우선함), 교차 고정 모서리 칸에 `de-corner`(`z-index:3`), 표 바깥에 가로·세로 스크롤 컨테이너(`.de-sheet-scroll`, `overflow:auto`)를 적용했습니다.

### 3.4 `xlsx`·`ods` 패키지의 쪽·시트 표 동봉 (`34367ad`)
- `src/docengine/package/__init__.py`의 `_include_flow_view(canonical, raster=raster)`가 `raster=False`이고 `canonical.metadata.format in {FormatCode.XLSX, FormatCode.ODS}`이며 `canonical.grids`가 있으면 `pages`가 있어도 `flow.html`·`flow.css`와 `"flow_images": []`를 함께 담도록 확장했습니다. `hwp5`·`pdf`·`image`·`docx`·`pptx`·`odt`·`odp`의 쪽 전용 패키지는 기존대로 `flow.html`·`flow.css`·`flow_images`를 넣지 않습니다.

### 3.5 기본 뷰어 `showFlow` 404 방지(`490fdee`, 지휘자 승인 범위 밖 수정)
- `flow.html`에 `<link rel="stylesheet" href="flow.css">`가 들어가면서 기존 `viewer/src/app/app.ts`의 `showFlow`가 `srcdoc`에 HTML을 그대로 넣어 `/app/flow.css` 404 콘솔 오류가 나던 문제(기존 `viewer.test.mjs` 3건 실패)를 지휘자 승인(`letter-1189`)을 받아 `showFlow`에서 `<link rel="stylesheet" href="flow.css">`를 문자열 단계에서 제거하는 한 줄로 해결했습니다. 실제 `flow.css` 적용은 후속 `viewer18` 노드가 맡습니다.

### 3.6 시험·규격·요구사항 등록 (`92efcba`, `229b914`, `31aa878`)
- `tests/acceptance/test_req_srv_042_flow_style_tabs.py`에 13건의 적합성·실서버·Playwright 브라우저 시험을 추가했습니다.
- `docs/spec/package.md`와 `docs/spec/openapi.yaml`에 `flow.css` 차례·gzip·entries·시트 탭·`xlsx`·`ods` 동봉·`FLOW_VIEW_VERSION = 2` 규격을 반영했습니다.
- 별도 커밋(`31aa878`)으로 `docs/spec/requirements.yaml`에 `REQ-SRV-042`를 등록하고 요구사항 수 추적 3곳(`tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`)을 251→252건(rev135 이후 12→13건)으로 갱신했습니다.

## 4. `120df55` 대비 실서버(포트 18191) 바이트 비교 결과

비교 스크립트는 `data/mission18/style18/compare_120df55.py`, 결과 원자료는 `data/mission18/style18/byte_compare_result.json`에 저장했습니다. 기준 커밋 `120df55` 사본(`data/mission18/style18/base-120df55`)과 현재 브랜치(`mission/style18`)의 `docengine serve` 서버를 LibreOffice(`docengine-lo:26.2.6`)와 OCR 모델(`data/models/ocr`)을 같게 주고 나란히 띄워 10개 형식 19건을 `outputs=package`로 비교했습니다.

- 결과 요약(`byte_compare_result.json`): `all_ok: true`, `passed: 19 / total: 19`.
- `/v1/health`: `base_health.schema_version: "1.1"` → `head_health.schema_version: "1.2"`, `view_signature`는 둘 다 `"pm1:vo1"`.

| 형식 | 표본(`sample`) | 유형(`kind`) | 쪽(`pages`) | `flow.html`/`flow.css` | `flow.css` 크기(B) | `head_view_signature` | 허용 외 차이 | 판정(`ok`) |
|---|---|---|---:|---|---:|---|---|---|
| hwp5 | `latex.hwp` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| hwp5 | `143E433F503322BD33.hwp` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| pdf | `01030000000001.pdf` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| pdf | `01030000000005.pdf` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| image | `show_pdf_types_1.png` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| image | `show_pdf_types_2.jpg` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| docx | `poi__VariousPictures.docx` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| pptx | `ShapePlusImage.pptx` | `paged` | 1 | 없음/없음 | 0 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `49156.xlsx` (인쇄 영역 있음) | `dual` | 2 | 있음/있음 | 3,403 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `56644.xlsx` (인쇄 영역 있음) | `dual` | 7 | 있음/있음 | 3,630 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `FormatKM.xlsx` | `flow` | 0 | 있음/있음 | 3,474 | `pm1:vo1` | 0건 | 통과 |
| xlsx | `DataTableCities.xlsx` | `flow` | 0 | 있음/있음 | 3,596 | `pm1:vo1` | 0건 | 통과 |
| ods | `pivot-table-shared-cache-with-group.ods` | `flow` | 0 | 있음/있음 | 3,442 | `pm1:vo1` | 0건 | 통과 |
| ods | `named-ranges-hidden.ods` | `flow` | 0 | 있음/있음 | 3,047 | `pm1:vo1` | 0건 | 통과 |
| hwpx | `noori.hwpx` | `flow` | 0 | 있음/있음 | 1,424 | `pm1:vo1` | 0건 | 통과 |
| hwpx | `sample-5017.hwpx` | `flow` | 0 | 있음/있음 | 1,424 | `pm1:vo1` | 0건 | 통과 |
| md | `sample.md` | `flow` | 0 | 있음/있음 | 1,424 | `pm1:vo1` | 0건 | 통과 |
| txt | `sample.txt` | `flow` | 0 | 있음/있음 | 1,424 | `pm1:vo1` | 0건 | 통과 |
| csv | `sample.csv` | `flow` | 0 | 있음/있음 | 3,003 | `pm1:vo1` | 0건 | 통과 |

- `hwp5` 2건·`pdf` 2건·`image` 2건·`docx` 1건·`pptx` 1건은 모든 `pages/*.svg`·`text/*.json`·`images/*`·`search.json`의 바이트와 USTAR 헤더가 `120df55`와 1바이트도 다르지 않으며 `flow_images` 키가 생략됐습니다.
- 인쇄 영역이 있는 `xlsx` 2건(`49156.xlsx`, `56644.xlsx`)은 기존 `pages/*.svg`·`text/*.json`·`search.json`이 `120df55`와 바이트·헤더까지 같고, 그 뒤에 `flow.html`·`flow.css`와 `"flow_images": []`만 추가됐습니다.

## 5. Playwright `<iframe sandbox="">` 브라우저 검증과 시험 결과

- **실제 브라우저 검증(`test_req_srv_042_a8_1_browser_sandbox_iframe_tabs_scroll_and_frozen_panes`)**:
  - 보이는 시트 셋(`매출 현황`, `상세 & <내역> "1"`, `요약`)과 숨김 시트 하나(`숨김시트`), 병합 칸(`A1:C1`, `A1:B2`), 숫자 서식, 24열×45행, 1행·1열 틀 고정이 들어간 `xlsx`의 `flow.html`·`flow.css`를 같은 폴더에 두고 `<iframe sandbox="" src="/flow.html" width="760" height="420">`로 Playwright Chromium에서 열었습니다.
  - 초기 적재 콘솔 오류 0건, 외부 요청 0건, 숨김 시트 제외 및 3개 탭 라벨 이스케이프 렌더링을 확인했습니다.
  - 숫자 칸 계산 스타일 `textAlign == "right"`, 머리 행 계산 배경색 `rgb(243, 245, 248)`, 병합 `colSpan == 3`, `.de-sheet-scroll`의 가로(`scrollWidth > clientWidth`)·세로(`scrollHeight > clientHeight`) 스크롤, 세로 스크롤 시 1행 고정(`abs(frozenTop - scTop) <= 3`)·가로 스크롤 시 1열 고정(`abs(frozenLeft - scLeft) <= 3`), 그리고 JavaScript 없이 라벨 클릭만으로 1→2→3→1번 시트 전환을 모두 통과했습니다.
- **`120df55` RED → 현재 GREEN**:
  - `data/mission18/style18/red_on_120df55.txt`: `120df55` 사본에서 `test_req_srv_042_flow_style_tabs.py` 13건 중 신규 기능 11건 `AssertionError` 실패(C0-3 2건 통과).
  - `data/mission18/style18/green_on_head.txt`: 현재 브랜치에서 13건 전부 통과(`10.50s`).
- **공통 확인 명령(`check`)**: `data/mission18/style18/check.out` — `93 passed, 1 warning in 41.55s`.
- **전체 시험(노드 끝 1회)**: `data/mission18/style18/full_pytest.txt` — `3777 passed, 2 skipped, 1 warning in 2200.41s`.
- **뷰어 인수 시험**: `npm --prefix viewer run test:acceptance` — `20 passed, 0 failed in 7.30s`.
- **정적 검사**: `ruff check src tests tools` 통과, `ruff format --check src tests tools` 428개 파일 통과, `mypy src` 162개 파일 오류 0건.

## 6. 검토 라운드 1 지적 반영(S1, O1~O3, m1~m4)

검토 라운드 1의 지적에 따라 아래 네 개의 `fix:` 커밋(`4446729`, `73e4d3f`, `c33b53a`, `6710147`)과 문서 갱신을 반영했습니다.

- **S1(단독 render API 서식 복원 및 미사용 `flow_css` 제거, `4446729`)**:
  - 단독 HTML 반환 경로(`flow_html`·`grid_html`·`sheet_html` → `api.render_page(html)`·`api.render_sheet`·`POST /v1/render(format=html)`)가 해당 문서·시트에서 생성한 CSS를 `<style>`로 내장하도록 복원하고(`</` 이스케이프 포함), 미사용이던 공개 `flow_css(canonical)` 함수를 삭제했습니다.
  - `test_req_view_006_flow_views.py`와 `test_req_eng_040_odf.py`는 `flow_css` 우회를 없애고 `render_page`·`render_sheet` 반환 HTML 자체에서 `link` 0건·`style` 요소 1건·`style` 속성 0건·열 너비·틀 고정 규칙을 직접 단언하도록 되돌렸습니다.
  - `test_req_srv_042_standalone_render_api_embeds_matching_sheet_css_and_blocks_style_breakout`으로 다중 시트 `render_sheet(c, "two")`의 `.de-w0{width:55ch}` 일치 및 `/v1/render`의 `color="</style><script>alert(1)</script>"` 주입 시 `script` 0건을 검증했습니다.
  - **패키지 모드 `2899ceb` 대비 `6710147` SHA-256 0바이트 차이 검증(`data/mission18/style18/sha256_compare_r2.json`, `all_identical: true`)**:

| 형식 | 표본 | `flow.html` SHA-256 (`2899ceb` = `6710147`) | `flow.css` SHA-256 (`2899ceb` = `6710147`) | 일치 |
|---|---|---|---|---|
| `md` | `sample.md` | `1687f8625c8f47003625bb6a05456682bcbc290e80ebb94b09305807b915eab8` | `4297fc1f3d7f59427c292b9c7caa03a9354bbf5764a33ffd51be0b0cc8fc71c0` | 일치 |
| `txt` | `sample.txt` | `a6177b235ebb64a09a96ca03f18249bcdb9407cbe2a2abdf8361cc85a614f9df` | `4297fc1f3d7f59427c292b9c7caa03a9354bbf5764a33ffd51be0b0cc8fc71c0` | 일치 |
| `csv` | `sample.csv` | `b012104d6c6e486172f1e979266c4dc46017f2ef2936705b12d9b6bb99b88e5b` | `01c2f7cf6875836c4f40dd624dec46bedf7600c8b59f739be05ae752ea90de4c` | 일치 |
| `html` | `sample.html` | `fdd7d2adce4764c55ddd9a1c7078cf45635541e7ed9229c7aa8df0481f1142b4` | `4297fc1f3d7f59427c292b9c7caa03a9354bbf5764a33ffd51be0b0cc8fc71c0` | 일치 |
| `xlsx` | `multi.xlsx` | `87aa8f3da097c161e33e5d2fbe9f6ecef5d8cacca79b38ad70404f1991b2b553` | `af4eb46574d6ceaf360d18c07f0edd56295d86afd535d44a1e006065ecf75e9b` | 일치 |
| `ods` | `multi.ods` | `c3f2a869b992d5355941cd814309dd7831e73cbf7d671348df01cdf496f10436` | `b87f89d5e64ab1d0dd5291004cab2d709f5571355ef476d8fc316bf038edfde1` | 일치 |

- **O1(탭 이름 이스케이프 시험 보강 및 변이 검출, `73e4d3f`)**:
  - `xlsx`·`ods` 시험 시트 이름에 ASCII 닫는 태그·이벤트 주입 문자열(`</label><img src=x onerror=alert(1)> & "1"`, `</label><b>x</b> & "2"`)을 사용하고, `<label>` 내부 문자열과 파싱 태그(`img`·`b`·`script` 0건)·이벤트 속성 0건을 직접 단언했습니다.
  - `flow.py`의 `escape(sheet.name)`을 제거한 변이 실행(`data/mission18/style18/o1_mutation.txt`)에서 `AssertionError: flow.html에 이벤트 속성이 있다 (['onerror'] == [])`로 실패를 확인하고 복원 후 통과했습니다.
- **O3·m3(조용한 `return` 제거 및 `srcdoc` 브라우저 시험 추가, `c33b53a`)**:
  - `test_req_srv_042_c3_2_a8_1_live_server_xlsx_ods_with_and_without_libreoffice`에서 `DOCENGINE_TEST_LO_COMMAND`가 없을 때 조용히 `return`하던 분기를 없애고, 변수가 있으면 실제 LibreOffice로, 없으면 `MINIMAL_PDF`를 내는 가짜 `soffice` 스크립트로 쪽+`flow.html`·`flow.css` 동봉과 `/v1/jobs` 일치를 항상 검증합니다(참고: `DOCENGINE_TEST_LO_COMMAND`가 없는 환경에서는 실제 LibreOffice 조판은 실행하지 않으며 가짜 대역으로 동봉 경로를 검증합니다).
  - 브라우저 시험을 `src`와 `srcdoc` 두 매개변수로 확장해 `<iframe sandbox="" srcdoc="...">`에서도 탭 전환·스크롤·틀 고정·콘솔 오류 0건을 확인했습니다.
- **m1(시트 탭 마크업 `GridBudget` 반영, `6710147`)**:
  - `_grid_view`에서 시트가 둘 이상일 때 생성 전 `budget.add_text(sum(len(sheet.name) + 240 for sheet in visible), "시트 탭")`을 반영하고 상한 초과 시험을 추가했습니다(기존 상한 수치 미변경, `test_req_eng_004_table_grids.py` 전체 통과).
- **m2·m4(문서 보강)**:
  - `docs/spec/package.md`에 `raster=True` 패키지는 `xlsx`·`ods`에 쪽이 있어도 `flow.html`·`flow.css`를 담지 않는 예외를 명시했습니다.
  - m4(`frozen_rows == 0`인 시트의 첫 행을 `de-hdr`로 칠하는 규칙)는 패키지 바이트 불변을 유지하고 단순 규칙을 지키기 위해 현재 동작을 유지하며, 머리 행 없는 순수 데이터 시트에서도 첫 행에 음영·굵기(`600`)가 적용되는 알려진 특이점으로 남깁니다.
- **라운드 2 갱신 시험 결과**:
  - `120df55` RED(`data/mission18/style18/red_on_120df55_r2.txt`): `test_req_srv_042_flow_style_tabs.py` 16건 중 신규 14건 실패, 2건(C0-3) 통과.
  - 현재 브랜치 GREEN(`data/mission18/style18/green_on_head_r2.txt`): 16건 전부 통과(`12.98s`).

## 7. 바뀐 기존 기대값과 범위 밖 영향·확인하지 못한 것

- **바뀐 기존 기대값 목록(모두 C0-2 흐름 보기 마크업·항목 허용 차이 및 브리프 사전 승인)**:
  1. `tests/acceptance/test_req_view_006_flow_views.py`: `style` 속성 금지·`monospace`·열 너비·틀 고정 class(`.de-w0`·`.de-ft0`·`.de-ft1`)와 내장 `<style>` 규칙 확인(`link` 0건 원래 단언 유지).
  2. `tests/acceptance/test_req_eng_040_odf.py`: `<col style="width:13.714ch">` → `<col class="de-w0">` 및 `sheet_html` 반환 HTML 안 `.de-w0{width:13.714ch}` 확인.
  3. `tests/acceptance/test_req_eng_004_table_grids.py`: `html.count('class="frozen"') == 2` → 다중 class 토큰 정규식 `r'class="[^"]*\bfrozen\b[^"]*"'`로 2건 확인.
  4. `tests/acceptance/test_req_srv_023_streaming.py`: 쪽 없는 패키지 항목 차례에 `"flow.html"` 바로 뒤 `"flow.css"` 추가.
  5. `tests/acceptance/test_req_srv_041_flow_images.py`: 제거된 `_STYLE` import와 `<style>{_STYLE}</style>` 단언을 `<link rel="stylesheet" href="flow.css">`와 `flow.css` 존재 확인으로 갱신.
  6. `tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`: `REQ-SRV-042` 추가로 요구사항 수 `251 → 252`, rev135 이후 추가 수 `12 → 13`(브리프 사전 승인, 별도 커밋 `31aa878`).
- **범위 밖 승인 변경**: `viewer/src/app/app.ts`(`490fdee`, 지휘자 `letter-1189` 승인) — `showFlow`에서 `srcdoc` 주입 전 `<link rel="stylesheet" href="flow.css">` 제거.
- **확인하지 못한 것**:
  - `sig18` 범위의 문서별 `view_signature` 접미사(`:fl2`, `:lo…`)와 `/v1/health` 조판기 필드는 이 노드에서 다루지 않았으므로 확인하지 못했습니다.
  - `viewer18` 범위의 기본 뷰어 `flow.css` 실제 스타일 적용·시트 탭 표시·쪽/흐름 전환 UI는 이 노드에서 다루지 않았으므로 확인하지 못했습니다.
  - 전체 말뭉치 규모 바이트 비교는 후속 통합 노드 범위이므로 10개 형식 19건 표본만 실서버 비교했습니다.
