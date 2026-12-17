# 정본 스키마 v1

정본은 형식 엔진이 문서 하나를 읽어 만드는 JSON 문서 하나다. md 출력, 청크, 쪽 보기, 뷰 패키지는 모두 정본만 입력으로 받는다. 이 문서는 `docs/spec/canonical.schema.json`(JSON Schema Draft 2020-12)의 각 필드가 무엇을 뜻하는지, 어느 요구사항에서 왔는지를 설명한다. 요구사항 ID는 요구사항 정의서 rev135의 번호이고, 「4.1절」 같은 절 번호도 그 정의서의 절을 가리킨다.

스키마 파일은 사람이 손으로 쓴 정본이다. 파이썬 자료형(`docengine.model`)은 스키마를 따라 만들었고, 단위 시험 `tests/unit/model/test_schema_matches_types.py`가 두 쪽의 필드 이름과 필수 키 목록이 같은지 확인한다. 코드에서 스키마를 다시 만들지 않는다.

## 공통 규칙

- 모든 객체는 `additionalProperties: false`다. 스키마에 없는 키가 있으면 검사에 실패한다.
- 길이 단위는 pt이고, 상자는 `[x0, y0, x1, y1]` 배열이며 원점은 쪽 왼쪽 위다(REQ-MOD-023).
- 쪽 번호와 모든 순번은 0부터 센다. 원본 주소 표기(`s0`, `p0`, `r0c0`)와 같은 기준이다.
- 색은 소문자 `#rrggbb` 또는 투명도를 붙인 `#rrggbbaa`로 쓴다. 같은 색을 한 가지 문자열로만 쓰게 해서 저장 결과가 흔들리지 않게 한다.
- 비율(`ratio`)은 0~1 사이 수다.
- 기본값이 있는 필드는 값이 기본값과 같으면 키를 쓰지 않는다. 예를 들어 `hidden`이 false이거나 `children`이 비었으면 키가 없다. 스키마에서 필수가 아닌 키가 바로 이런 필드이고, 읽을 때는 기본값으로 채운다.

## 저장 형식과 결정성

`docengine.model.to_json`은 키를 사전 순으로 정렬하고, 공백 없는 구분자(`,`와 `:`)를 쓰며, 한글을 `\u` 이스케이프 없이 UTF-8로 쓴다. 실수 필드에 정수를 넣어도 실수로 바꿔 쓰므로(`600` → `600.0`) 같은 정본은 언제나 같은 바이트가 된다. NaN과 무한대는 저장을 거부한다.

저장한 뒤 다시 읽으면 원래와 같은 정본이 된다(REQ-MOD-080). 읽을 때는 모르는 키, 빠진 필수 키, 형이 맞지 않는 값을 `CanonicalDecodeError`(`ValueError`의 하위 형)로 알린다.

`engine_log.timings`는 실행할 때마다 값이 달라진다. 기준 출력 해시(REQ-VER-004)를 계산할 때는 이 필드를 빼고 계산해야 한다.

## 최상위 구조 (4.1절, REQ-MOD-001)

| 키 | 필수 | 설명 | 요구사항 |
|---|---|---|---|
| `fonts` | 아니오 | 글꼴 사용 기록. 항목은 `original`(문서가 지정한 이름), `used`(조판에 쓴 글꼴), `substitution`(`original`·`metric_compatible`·`general`)이다. 조판 백엔드를 쓴 문서에만 있다 | REQ-FONT-004 |
| `figures` | 아니오 | 문서에 그린 래스터 그림 목록(스키마 1.1). 아래 「그림 목록」 절. 지금은 hwp5 정본에만 있다 | REQ-ENG-008 |
| `schema_version` | 예 | 스키마 판. `주.부` 꼴의 문자열이고 지금 판은 `"1.2"`이다. `"1.0"`·`"1.1"` 정본도 그대로 읽는다 | REQ-MOD-081, REQ-VER-001·003 |
| `result_version` | 예 | 출력별 결과 판 `document_model`, `page_model`. 1부터 시작하는 정수다 | REQ-MOD-081, REQ-VER-001·004 |
| `metadata` | 예 | 문서 메타데이터 | REQ-MOD-013 |
| `document` | 예 | 문서 모델 | REQ-MOD-005~016, 020~026, 061 |
| `pages` | 둘 중 하나 이상 | 쪽 모델 | REQ-MOD-040~043 |
| `grids` | 둘 중 하나 이상 | 시트 형식의 격자 모델 | REQ-MOD-044 |
| `warnings` | 예 | 경고 목록 | REQ-MOD-060 |
| `engine_log` | 예 | 엔진 기록 | REQ-MOD-062, REQ-VER-007 |
| `id_stability` | 예 | 요소 id 안정성 | REQ-MOD-022 |
| `breakage` | 예 | 쪽별 깨짐 신호(빈 배열 가능) | REQ-VIEW-030 |

REQ-MOD-001은 정본을 문서 모델, 쪽 모델(또는 격자 모델), 메타데이터, 경고 목록, 엔진 기록으로 구성하라고 한다. `pages`와 `grids`는 둘 중 하나 이상이 있어야 하고(`anyOf`), 인쇄 영역이 있는 시트처럼 둘 다 가질 수도 있다.

판 번호 초기값은 요구사항에 정해져 있지 않아 스키마 판은 `1.0`, 결과 판은 각각 1로 정했다. 스키마 1.1은 선택 필드 `figures`를, 스키마 1.2는 `element`의 선택 필드 `image_ref`를 더했고 결과 판은 그대로다. 결과 판을 정수로 둔 이유는 결과 판에는 하위 호환 규칙이 없고 값이 바뀔 때 올리기만 하기 때문이다. 스키마 판은 부 판을 올릴 때 필드와 열거 값을 더하기만 할 수 있다(REQ-VER-003).

## 메타데이터 (REQ-MOD-013)

메타데이터는 아래 아홉 키를 가진다. 원본에 없는 값은 키를 빼므로 필수 키는 없다.

| 키 | 형 | 뜻 |
|---|---|---|
| `title` | 문자열 | 제목 |
| `author` | 문자열 | 작성자 |
| `created` | 문자열(ISO 8601) | 만든 날 |
| `modified` | 문자열(ISO 8601) | 고친 날 |
| `format` | 열거 | 형식 코드. 요구사항 정의서 2절의 18개(`hwp5`, `hwpx`, `pdf`, `docx`, `pptx`, `xlsx`, `image`, `doc`, `ppt`, `xls`, `hwp3`, `odt`, `odp`, `ods`, `html`, `md`, `txt`, `csv`) |
| `format_version` | 문자열 | 형식 판(예: hwp5의 `5.1.0.1`) |
| `page_count` | 0 이상 정수 | 쪽 수 |
| `protection` | 객체 | 암호·배포용 여부. `encrypted`(암호 문서)와 `distribution`(한글 배포용 문서)을 둘 다 참거짓으로 둔다 |
| `sha256` | 64자리 소문자 16진수 | 원본 파일의 SHA-256 |

정의서는 「암호·배포용 여부」를 한 항목으로 적었으므로 키 하나(`protection`) 안에 두 값을 담았다.

## 문서 모델 `document` (REQ-MOD-005)

| 키 | 설명 | 요구사항 |
|---|---|---|
| `body` | 본문 트리의 뿌리 요소 목록. 깊이 우선으로 순회한 순서가 읽는 차례다 | REQ-MOD-005·006 |
| `furniture` | 부수 트리. 뿌리 요소의 종류는 `header`, `footer`, `page_number`, `master_page`만 허용한다 | REQ-MOD-005 |
| `notes` | 각주·미주 본문 목록. 뿌리 요소의 종류는 `footnote`, `endnote`만 허용한다 | REQ-MOD-005 |
| `key_values` | 양식형 표에서 찾은 제목칸-값칸 쌍 목록 | REQ-MOD-015 |
| `text_loss_ratio` | 엔진이 원본에서 읽은 글 전체와 문서 모델의 글을 대조한 글 손실률(0~1) | REQ-MOD-061 |

읽는 차례는 트리 순서로만 정하므로 순서 필드를 따로 두지 않는다. `docengine.model.iter_reading_order`가 본문 트리를 깊이 우선으로 순회하고, `iter_all_elements`는 본문, 부수 트리, 각주·미주 목록을 차례로 순회한다.

`key_values`의 항목은 `key`(제목칸 요소 id), `value`(값칸 요소 id), `method`(찾은 방법), `confidence`(신뢰도)를 가진다. `method`가 `model`·`ocr`·`vlm`이면 `confidence`가 필수다.

## 요소 `element`

요소는 문서 모델의 단위다. 모든 요소가 가지는 필드는 다음과 같다.

| 키 | 필수 | 설명 | 요구사항 |
|---|---|---|---|
| `id` | 예 | 문서 안에서 유일한 요소 id. 원본 주소 문자열을 그대로 쓴다 | REQ-MOD-020·021 |
| `kind` | 예 | 요소 종류(아래 표) | REQ-MOD-004 |
| `source_address` | 예 | 원본 주소(4.3절 규칙) | REQ-MOD-021·023 |
| `method` | 예 | 생성 방법 `source_structure`, `rule`, `model`, `ocr`, `vlm` | REQ-MOD-026 |
| `confidence` | 조건부 | 0~1 신뢰도. `method`가 `model`·`ocr`·`vlm`이면 필수 | REQ-MOD-026 |
| `anchors` | 예 | 쪽마다 하나씩 둔 위치 근거 목록. 항목은 `page`(쪽 번호)와 `boxes`(그 쪽의 상자 목록)다. 여러 쪽에 걸친 요소는 쪽마다 항목을 둔다 | REQ-MOD-023·024 |
| `hidden` | 아니요 | 화면에 그리지 않는 숨은 요소면 true | REQ-MOD-023 |
| `children` | 아니요 | 자식 요소 목록 | REQ-MOD-006·007 |
| `grid_anchor` | 아니요 | 쪽 모델이 없는 격자 보기의 위치 근거: `sheet`(시트 이름), `cells`(`A1` 또는 `A1:C4`) | REQ-MOD-023 |
| `flow_anchor` | 아니요 | 쪽 모델이 없는 흐름 보기의 위치 근거: `block_id`와 글자 범위 `start`·`end` | REQ-MOD-023 |

요소 id에 해시를 씌우지 않고 원본 주소를 그대로 쓰므로, 같은 내용의 hwp5와 hwpx는 같은 id를 갖고(REQ-ENG-013), 결과 판이 바뀌어도 원본 주소가 같으면 id가 같다(REQ-VER-008). `docengine.model.duplicate_ids`는 본문·부수 트리·각주 목록 전체에서 두 번 이상 나온 id를 돌려준다.

### 요소 종류 `kind` (REQ-MOD-004)

REQ-MOD-004는 요소 종류를 닫힌 집합으로 정한다. 정의서 문장에는 개수가 적혀 있지 않으며, 나열된 이름을 세면 29개다. 스키마 `$defs/kind`의 `enum`은 아래 값을 같은 순서로 담고, `x-labels`는 정의서의 이름을 같은 순서로 담는다.

| 값 | 정의서 이름 | 값 | 정의서 이름 |
|---|---|---|---|
| `section` | 구역 | `link` | 링크 |
| `heading` | 제목 | `slide` | 슬라이드 |
| `paragraph` | 문단 | `notes` | 노트 |
| `list` | 목록 | `sheet` | 시트 |
| `list_item` | 목록 항목 | `page_break` | 쪽 나눔 |
| `table` | 표 | `header` | 머리말 |
| `table_cell` | 표 칸 | `footer` | 꼬리말 |
| `picture` | 그림 | `page_number` | 쪽 번호 |
| `caption` | 캡션 | `master_page` | 바탕쪽 |
| `text_box` | 글상자 | `chart` | 차트 |
| `footnote` | 각주 | `shape` | 도형 |
| `endnote` | 미주 | `embedded_object` | 포함 개체 |
| `comment` | 메모 | `code_block` | 코드 블록 |
| `formula` | 수식 | `quote` | 인용 |
| `field` | 필드 | | |

### 글을 가진 요소

| 키 | 설명 | 요구사항 |
|---|---|---|
| `text` | 요소의 글 | REQ-MOD-061 |
| `runs` | 글자 구간 서식 목록. 구간은 `text`의 글자 범위 `[start, end)`이고 `bold`, `italic`, `underline`, `strike`, `color`, `font_name`, `size`(pt)를 모두 가진다. hwp5·hwpx에서 `font_name`은 한글 글꼴이고 `size`는 한글 글자가 그려지는 크기(기준 크기 × 한글 상대 크기)다. 위·아래 첨자는 `script`(`superscript`·`subscript`)로 쓰고, 보통 글자면 키를 뺀다 | REQ-MOD-011 |
| `glyph_map` | 글자 번호 대응표. 항목 `{start, end, run, offset}`은 요소 글 `[start, end)`가 글자 조각 `run`의 `offset`번째 글자부터 차례로 그려진다는 뜻이다 | REQ-MOD-025 |
| `note_refs` | 각주·미주 참조 자리. 항목 `{offset, note}`는 글의 `offset` 위치에서 `notes` 목록의 요소 `note`를 가리킨다 | REQ-MOD-005 |

연결 조회는 대응표만 보고 글자 범위의 상자를 돌려줄 수 있으므로, 화면에 그린 글을 다시 맞대어 볼 필요가 없다.

### 종류별 필드

| 키 | 대상 종류 | 설명 | 요구사항 |
|---|---|---|---|
| `heading` | `heading`(필수) | `level`은 1~9, `source`는 등급 출처: `outline_level`(원본 개요 수준), `paragraph_style`(문단 스타일), `bookmark`(책갈피), `printed_toc`(인쇄된 목차), `font_emphasis`(글자 크기·굵기), `number_marker`(번호 표지), `model`(학습 모델) | REQ-MOD-009 |
| `list_item` | `list_item`(필수) | `marker`(표지 문자열), `depth`(0부터 센 깊이), `marker_type`(`bullet` 글머리, `number` 번호, `annotation` 부연). 부연 표지(※, *) 항목은 앞 항목의 자식으로 둔다 | REQ-MOD-010 |
| `numbering` | 번호 체계가 있는 문단 | `marker`(제1조·①·1.·가. 같은 표지 문자열), `scheme`(표지 체계 이름), `depth`(계층 깊이). 원본이 목록이 아닌 보통 문단으로 쓴 경우에도 붙인다 | REQ-MOD-016 |
| `table` | `table`(필수) | `rows`, `cols`(1 이상), `layout_table`(배치용 표로 판정했으면 true) | REQ-MOD-008, REQ-PAR-005 |
| `cell` | `table_cell`(필수) | 아래 「표 칸」 | REQ-MOD-008·012·014 |
| `parent_cell` | 칸 안에 든 표 | 부모 칸의 요소 id | REQ-MOD-007 |
| `latex` | `formula` | 수식을 LaTeX로 바꾼 문자열 | REQ-ENG-017 |
| `href` | `link` | 링크 대상 | REQ-PAR-007(md의 `[글](주소)` 표기) |
| `image_ref` | `picture` | 그림 원본 바이트의 SHA-256(스키마 1.2, `images` 키와 같다). hwpx·docx·pptx·odt·odp 엔진이 채운다 | REQ-SRV-041 |

`scheme`은 정의서가 체계의 목록을 닫아 두지 않았으므로 열거가 아닌 문자열로 둔다.

### 표와 표 칸 (REQ-MOD-008·012·014·024)

표 요소의 자식 가운데 `table_cell` 요소가 격자를 이룬다. 칸의 `cell` 객체는 다음 필드를 가진다.

| 키 | 필수 | 설명 |
|---|---|---|
| `row`, `col` | 예 | 칸이 시작하는 행·열(0부터) |
| `row_span`, `col_span` | 예 | 행 병합 수, 열 병합 수(1 이상) |
| `header` | 예 | 머리글 칸 여부 |
| `borders` | 예 | 네 변 `top`·`right`·`bottom`·`left`의 테두리. 변마다 `style`(종류, 선이 없으면 `none`), `width`(pt), `color`를 가진다 |
| `background` | 아니요 | 배경색. 없으면 키를 뺀다 |
| `row_headers` | 아니요 | 이 칸에 적용되는 행 머리글 칸 id. 여러 층이면 바깥에서 안 순서로 담는다 |
| `col_headers` | 아니요 | 이 칸에 적용되는 열 머리글 칸 id. 여러 층이면 위에서 아래 순서로 담는다 |

격자의 모든 자리는 칸 하나에만 덮여야 한다(REQ-MOD-008). JSON Schema로는 이 조건을 표현할 수 없으므로 `docengine.model.table_grid_problems`가 빈 자리, 겹친 자리, 격자 밖으로 나간 칸을 찾는다. 칸은 선이 없어도 `anchors`에 쪽별 상자를 가진다(REQ-MOD-024). 테두리 `style`의 값은 형식마다 종류가 달라 열거로 닫지 않았다.

## 원본 주소 (4.3절)

요소 id와 `source_address`는 원본 주소 규칙으로만 만들고, 시각·난수·처리 순서에 기대지 않는다(REQ-MOD-021). v1의 `docengine.model.address`는 아래 네 표기만 만든다. 다른 형식의 규칙은 그 형식 엔진을 만들 때 더한다.

| 형식 | 표기 | 예 | 함수 |
|---|---|---|---|
| hwp5, hwpx | `s구역.p문단`, 컨트롤 `.c번호`, 칸 `/r행c열`, 칸·글상자·각주 안 문단 `/p번호` | `s0.p12.c1/r2c3/p0` | `hwp_section`, `hwp_paragraph`, `hwp_control`, `hwp_cell`, `hwp_inner_paragraph` |
| pdf, image | `pg쪽.b읽는 차례 순번` | `pg4.b17` | `page_block` |
| csv | 시트 요소는 `시트`, 표 요소는 `시트!첫셀:끝셀`, 칸은 `시트!셀` | `Sheet1!B7` | `cell_ref`, `sheet_cell`, `sheet_range` |
| md, txt | 최상위 블록은 `L시작 줄-L끝 줄`(1부터), 중첩 블록은 줄 범위가 겹치므로 뒤에 자식 번호 경로, 칸 `/r행c열`, 링크 `/l번호` | `L3-L3/0/1`, `L3-L5/r0c1` | `line_block` |

칸 안의 문단에 다시 표가 있으면 주소가 이어진다. 예를 들어 `s0.p12.c1/r2c3/p0.c0/r0c1/p4`는 바깥 표 칸의 첫 문단에 든 표의 0행 1열 칸의 다섯 번째 문단이다. `is_hwp_address`는 문자열이 이 문법을 따르는지 확인한다.

## 요소 id 안정성 `id_stability` (REQ-MOD-022)

| 값 | 형식 | 뜻 |
|---|---|---|
| `source` | 아래 둘을 뺀 모든 형식 | 원본 주소가 같으면 엔진 판이 바뀌어도 id가 같다 |
| `layout` | pdf, image | 원본 주소가 없어 쪽 배치로 만든다. 엔진 판이 바뀌면 id가 달라질 수 있다 |
| `converted` | doc, ppt, xls, hwp3 | 조판 백엔드로 변환한 뒤 읽는다. 변환기 판이 바뀌면 id가 달라질 수 있다 |

`docengine.model.id_stability_for(format)`이 형식 코드에서 이 값을 정한다.

## 쪽 모델 `pages` (4.4절, REQ-MOD-040~043)

쪽 하나는 `page`(0부터 센 쪽 번호), `width`·`height`(pt), `items`(그릴 대상 목록)를 가진다. `items`는 그리는 순서다(REQ-MOD-040).

그릴 대상은 `type`으로 구분하는 여섯 종류이고(REQ-MOD-041), 모두 `element`에 만든 요소의 id를 담는다. 요소에 속하지 않는 대상은 `element`에 `decoration`을 쓴다(REQ-MOD-043).

| `type` | 필드 | 설명 |
|---|---|---|
| `glyph_run` | `id`, `text`, `x`, `baseline_y`, `font_name`, `font_class`, `size`, `bold`, `italic`, `color`, `width_ratio`, `letter_spacing` | 글자 조각. `x`는 글자마다 하나인 가로 위치(pt)이고, `font_class`는 `serif`·`sans-serif`·`monospace`, `width_ratio`는 장평(%), `letter_spacing`은 자간(pt)이다. 이 필드는 모두 필수다(REQ-MOD-042). 선택 필드 `rotation`은 글자마다 원점을 축으로 돌린 각도(도, 반시계)이고 0이면 키를 뺀다. 선택 필드 `advances`는 글자마다 조판이 정한 전진폭(pt)이다. 0은 모름이고, 모두 모르면 키를 빼며, 있으면 `text`와 길이가 같다. 선택 필드 `source_text`는 원본에 저장된 글자가 그릴 글자(`text`)와 다를 때의 원본 글자다(한글 수식·기호 글꼴의 사용자 정의 영역 글자를 유니코드로 바꿔 그릴 때 등). 이 필드가 있는 조각은 글리프 하나이고 `x`는 모두 같다. `id`는 글자 번호 대응표가 가리키는 이름이다 |
| `line` | `start`, `end`, `width`, `color`, `dash` | 선. `start`·`end`는 `[x, y]`이고, `dash`는 점선 패턴이며 실선이면 키를 뺀다 |
| `fill` | `box`, `paint`, `hatch` | 면. `paint`와 `hatch` 가운데 하나 이상이 있어야 한다. `paint.style`이 `solid`면 `color`가 필수이고, `linear`·`radial` 그레이디언트면 색 정지점 `stops`가 둘 이상 있어야 한다. `linear`는 방향 `angle`(도)을 가질 수 있다. 선택 필드 `hatch`는 면에 긋는 무늬 선이다. `kind`는 무늬 종류(`horizontal` 가로줄, `vertical` 세로줄, `backslash` 「\」 빗금, `slash` 「/」 빗금, `cross` 십자, `diagonal_cross` X자), `color`는 선 색, `spacing`은 무늬 칸 한 변(pt), `origin`은 무늬 칸 격자 원점 `[x, y]`(pt)이다. 칸 하나에 `kind` 방향 선을 하나씩 긋고 면 상자 밖으로 나간 부분은 자른다. 둘 다 있으면 `paint`로 칠한 위에 무늬를 긋는다 |
| `image` | `box`, `ref`, `media_type` | 그림. `ref`는 그림 바이트의 SHA-256이고, 바이트 자체는 정본 밖(뷰 패키지의 `images/`)에 둔다 |
| `path` | `d`, `stroke`, `fill` | 벡터 경로. `d`는 SVG 경로 문법(pt 단위)이고, 윤곽선 `stroke`와 채움색 `fill`은 없으면 키를 뺀다 |
| `clip` | `d`, `items` | 잘라내기 영역. `d` 안쪽만 보이게 자른 채로 안쪽 `items`를 그린다. 잘라내기 영역은 겹쳐 둘 수 있다 |

`docengine.model.iter_draw_items`는 잘라내기 영역 안의 대상까지 그리는 순서대로 순회한다. `invariant_problems`는 스키마로 표현할 수 없는 조건을 확인한다. 그릴 대상이 없는 요소를 가리키는 경우, 글자 조각 id가 겹치는 경우, 대응표가 없는 글자 조각이나 다른 요소의 글자 조각을 가리키는 경우, 각주 참조가 각주 목록에 없는 경우, 부모 칸 id가 없는 경우가 여기에 해당한다.

## 격자 모델 `grids` (REQ-MOD-044)

시트 형식(xlsx, xls, ods, csv)은 시트마다 격자 모델을 가진다. 시트는 `name`, `cells`(셀 목록), `merges`(`A1:B2` 꼴의 병합 범위), `col_widths`(`{col, width}`), `row_heights`(`{row, height}`), `frozen_rows`·`frozen_cols`(고정 행·열 수)를 가진다. 셀은 `ref`(셀 주소), `value`(문자열·수·참거짓·null 가운데 하나인 셀 값), `display`(표시 문자열), `format`(서식: `number_format`, `bold`, `italic`, `color`, `background`, `font_name`, `size`)을 가진다. 인쇄 영역이 있는 시트는 `pages`도 함께 가진다. 이 부분은 시트 엔진(M3)을 만들 때 실제 문서로 다시 확인해야 한다.

csv 정본은 시트가 하나이고 이름은 파일 이름과 상관없이 `Sheet1`이다. 셀의 `value`와 `display`는 원문 문자열 그대로이고(`007`, `1.50`, `=1+1`도 형 변환하지 않는다) 빈 칸은 `cells`에서 뺀다. 행 번호는 레코드 순서이며 중간의 빈 줄도 한 행을 차지한다. 문서 모델은 `sheet` 아래 `table`, 그 아래 `table_cell`이고, 행 길이가 달라도 격자를 채우도록 빈 칸은 글이 빈 `table_cell`로 둔다. 칸 수(행×열) 상한은 60만이고 넘으면 `LIMIT_EXCEEDED`이다.

`col_widths`의 `col`과 `row_heights`의 `row`는 원본 XML의 번호처럼 1부터 센다. 셀 주소의 행·열 번호(`CellInfo.row`·`col`)가 표 안에서 0부터 세는 것과 다르다.

xlsx 정본의 시트는 숨은 시트를 포함한 worksheet를 파일 순서대로 담고 chartsheet는 담지 않는다. 숨은 시트의 `sheet` 요소는 `hidden`이 true이다. 셀 `value`는 숫자가 수, 글이 문자열, 참거짓이 참거짓, 오류 값이 원문 문자열(`#N/A` 등)이다. 수식 칸은 파일에 저장된 값을 쓰고 다시 계산하지 않으며, 날짜의 `value`는 일련번호 수이다. `display`는 ECMA-376 숫자 서식 규칙으로 만들고 앞뒤 공백을 지우지 않는다. 값이 없는 칸은 `cells`에서 뺀다. 문서 모델은 `sheet` 아래 `table`, 그 아래 `table_cell`이고, 표는 값이 있는 칸을 모두 덮는 가장 작은 직사각형이다. 값이 없는 시트에는 표를 두지 않는다. 병합은 `merges`에 원문 그대로 두고, 문서 모델에서는 표 범위로 자른 `row_span`·`col_span`으로 나타낸다.

## 경고 목록 `warnings` (4.5절, REQ-MOD-060)

경고 항목은 `code`(필수), `message`(필수, 설명), `source_address`(원본 주소, 없으면 키를 뺀다), `page`(관련 쪽)를 가진다. `code` 열거는 요구사항 정의서 12.5절의 경고 코드 12개이고 `docengine.errors.WarningCode`와 같다.

| 코드 | 뜻 |
|---|---|
| `EXTENSION_MISMATCH` | 확장자와 판별 형식이 다르다 |
| `UNSUPPORTED_CONTROL` | 읽지 못한 개체·컨트롤이 있다 |
| `TEXT_LOSS` | 글 손실률이 0보다 크다 |
| `PUA_UNMAPPED` | 표준 유니코드로 바꾸지 못한 PUA 글자가 있다 |
| `FONT_UNMAPPED` | 대체표에 없는 글꼴 이름이 있다 |
| `FONT_SUBSTITUTED` | 조판에 일반 대체 글꼴을 써서 줄 나눔이 원본과 다를 수 있다 |
| `OCR_USED` | OCR로 글을 만든 쪽이 있다 |
| `VLM_UNAVAILABLE` | VLM 연결이 없거나 응답이 없어 CPU 경로로 처리했다 |
| `CONVERTED` | 외부 프로그램으로 형식을 변환했다 |
| `RENDER_FALLBACK` | 대조 엔진이나 다음 조판 백엔드의 결과로 쪽 보기를 만들었다 |
| `RENDER_DEGRADED` | 모든 경로가 깨짐 판정이거나 실패했다 |
| `LINK_UNRESOLVED` | 쪽 모델과 잇지 못한 요소가 있다 |

## 엔진 기록 `engine_log` (REQ-MOD-062, REQ-VER-007)

| 키 | 필수 | 설명 |
|---|---|---|
| `engines` | 예 | 사용한 프로그램 목록(하나 이상). 항목은 `role`, `name`, `version`이다. `role`은 `main`(주 엔진), `fallback`(대조 엔진), `layout_backend`(조판 백엔드), `ocr`, `converter`(형식 변환기) 가운데 하나다 |
| `fallback_used` | 예 | 대조 엔진을 썼는지 |
| `fallback_reason` | 조건부 | 대조 엔진을 쓴 사유. `fallback_used`가 true면 필수다 |
| `timings` | 예 | 단계별 처리 시간 `{stage, ms}` 목록 |

REQ-VER-007은 엔진·조판 백엔드 판과 결과 판을 엔진 기록에 함께 남기라고 한다. v1은 엔진과 조판 백엔드 판을 `engines`에 두고, 결과 판은 같은 정본 최상위의 `result_version` 하나에만 둔다. 같은 값을 두 곳에 두면 서로 어긋날 수 있기 때문이다.

## 깨짐 신호 `breakage` (REQ-VIEW-030)

쪽마다 정답 자료 없이 계산한 깨짐 신호를 하나씩 둔다. 항목은 `page`, `text_loss_ratio`(문서 모델의 그 쪽 글 대비 그린 글자로 잰 글 손실률), `overlap_ratio`(서로 다른 줄에 속한 글자 상자의 교차 면적 비율), `overflow_count`(쪽 경계를 1pt 넘는 대상 수), `missing_image_count`(그림 누락 수), `failed`(그리기 실패), `timed_out`(시간 초과)이며 모두 필수다. 신호를 아직 계산하지 않은 정본이나 쪽 모델이 없는 정본은 빈 배열을 쓴다.

## 그림 목록 `figures` (스키마 1.1)

`figures`는 쪽 모델에 그린 래스터 그림을 하나씩 적은 목록이다. 그림을 다시 그리지 않고도 어떤 그림이 어디에 몇 번 그려졌는지, 그림 속 글을 OCR로 읽었는지와 읽지 않았다면 왜 그랬는지를 알 수 있게 한다. 지금은 hwp5 엔진만 채우고, 다른 형식의 정본에는 키가 없다(빈 목록).

모으는 기준은 다음과 같다.

- 쪽마다 `items`를 잘라내기 영역(`clip`) 안까지 펼쳐 나온 `image` 가운데 `element`가 `decoration`이 아니고, 그림 바이트의 media type이 `image/png`·`image/jpeg`·`image/gif`·`image/bmp`·`image/tiff`·`image/webp`인 것을 모은다. 벡터 그림(`image/svg+xml`)은 넣지 않는다.
- 그림 하나는 `element` 하나다. 머리말 로고처럼 같은 요소가 여러 쪽에 그려져도 항목은 하나이고, 그린 쪽과 횟수는 `pages`·`draw_count`에 모은다.
- 차례는 (첫 쪽 번호, 보이는 상자 위쪽, 왼쪽) 오름차순이다.
- OCR을 끈 변환(`EngineOptions.ocr_images=False`)에서도 목록과 보이는 상자·덮은 글자 수를 채우고, `text.outcome`은 `disabled`다.

| 키 | 설명 |
|---|---|
| `element` | 그림을 그린 요소 id. 그림 요소이거나, 그림으로 배경을 채운 글상자·표·도형 요소다 |
| `owner_kind` | `element` 요소의 종류(`picture`, `text_box` 등). 문서 트리에서 찾지 못하면 `null` |
| `ref` | 그림을 푼 바이트의 SHA-256. 쪽 모델 `image.ref`와 같은 값이다 |
| `media_type`, `byte_size` | 그림 바이트의 media type과 바이트 수 |
| `pixel_width`, `pixel_height` | 그림 파일 머리에 적힌 화소 크기. `image` extras(Pillow)가 없거나 머리를 읽지 못하면 `null` |
| `pages` | 그린 쪽 번호(오름차순, 중복 없음) |
| `shown_box` | 첫 쪽에서 처음 그린 곳의 보이는 상자(pt). 잘라내기 영역 안의 그림은 잘린 상자다 |
| `draw_count` | 문서 전체에서 이 요소를 그린 횟수 |
| `ref_count` | 같은 `ref`를 쓰는 서로 다른 `element` 수 |
| `furniture` | 요소가 `document.furniture`(머리말·꼬리말·바탕쪽) 트리에 있는지 |
| `glyphs_over` | `shown_box` 안에 원점(가로 위치, 기준선)이 든 조판 글자 수. 그림 위 OCR 투명 글자는 세지 않는다 |
| `text` | 그림 속 글 OCR 결과(`figure_text`) |

`figure_text`는 `outcome`(필수)과 OCR이 읽은 그림의 값을 가진다. `chars`는 OCR 자식 글의 공백 아닌 글자 수 합, `lines`는 남긴 OCR 줄 수, `mean_confidence`는 남긴 줄 신뢰도 평균, `text_area_ratio`는 남긴 줄 상자 넓이의 합을 보이는 그림 넓이로 나눈 값(0~1), `elements`는 그림 요소에 붙인 OCR 자식 요소 id다. `tables`·`headings`는 OCR 자식과 그 자손 가운데 표·제목 요소 수이고, 아래 `picture_layout`을 켠 변환에서만 0이 아닐 수 있다.

| `outcome` | 뜻 |
|---|---|
| `read` | OCR이 글을 남겼다 |
| `empty` | OCR을 돌렸지만 남긴 줄이 없다(읽은 줄이 없거나, 쪽 밖·잘린 곳·조판 글자와 겹치는 줄만 있었다) |
| `small` | 보이는 상자가 72×24pt보다 작다 |
| `covered` | 보이는 상자 안 조판 글자가 4개 이상이다(`glyphs_over` > 3) |
| `furniture_skipped` | `ocr_furniture_pictures=False`로 변환했고 `furniture`가 참인 그림이라 OCR을 건너뛰었다. 이 사유는 크기·덮임 판정보다 먼저 본다 |
| `no_model` | OCR 모델 폴더나 `image` extras가 없다 |
| `undecodable` | 그림 바이트를 풀지 못했다 |
| `disabled` | `ocr_images=False`로 변환했다 |

72×24pt 하한과 「조판 글자 4개 이상」 기준은 작은 아이콘과 이미 글이 조판된 그림을 건너뛰려고 정한 어림값이다. 재현율을 측정하지 않았으므로 바뀔 수 있다. 같은 요소는 OCR을 한 번만 돌린다. 처음 그린 쪽에서 건너뛴 그림을 뒤 쪽에서 읽으면 `outcome`은 읽은 결과이고, 끝까지 읽지 않으면 처음 그린 쪽의 사유다. `shown_box`와 `glyphs_over`는 언제나 처음 그린 쪽의 값이다.

### 그림 OCR 선택지

`EngineOptions`(`docengine.engines`)의 두 선택지가 hwp5 그림 OCR을 바꾼다. 둘 다 기본값이면 출력은 선택지가 없던 때와 같다.

- `ocr_furniture_pictures`(기본 참): 거짓이면 머리말·꼬리말 트리에 있는 그림을 OCR하지 않는다. 쪽마다 그림의 요소 id를 정할 때 그 그림을 담은 문단까지 문서 트리를 이미 만들므로, OCR 전에 `furniture`와 같은 기준으로 판정한다. 바탕쪽 그림은 원본 위치를 잇지 못해 `element`가 `decoration`이고 그림 목록과 OCR 대상에 들지 않는다.
- `picture_layout`(기본 거짓): 참이면 그림 OCR 줄을 이미지 엔진과 같은 규칙으로 제목·문단·표로 나눈다. 거짓이면 줄을 문단으로만 묶는다. 조판 글자·쪽 밖·잘린 곳과 겹치는 줄은 쪽 좌표에서 먼저 거르고, 남은 줄의 잉크와 괘선은 그림 화소에서 잰 뒤, 글자 조각과 모든 요소 상자를 쪽 좌표로 옮긴다.

그림 OCR 자식 요소의 id는 `{그림 요소 id}/ocr{쪽}.{블록}`이고, `picture_layout`이 만든 표의 칸과 칸 문단은 그 아래 `/r{행}c{열}`·`/p{문단}`을 붙인다(예: `s0.p1.c0/ocr3.2/r0c1/p0`). 글자 조각 id는 소유 요소 id 뒤에 `.g{번호}`를 붙인다. 그림 OCR이 만든 요소는 표와 칸을 포함해 모두 `method`가 `ocr`이다.

PDF는 이 두 선택지와 무관하게, `ocr_images`가 켜져 있으면 글자층이 있는 쪽의 그림에서 그은 선 표와 그림 넓이의 절반 이상을 차지하는 선 없는 표를 찾아 그림 요소의 자식 표로 둔다. 표 밖 글은 그림 요소의 자식 문단이고 자식은 위에서 아래 차례다. 그림 요소의 id는 `pg쪽.b{그림 번호×10000−1}`, 자식 문단은 `pg쪽.b{그림 번호×10000}`부터, 표는 `pg쪽.b{1000000+순번}`이며 칸과 칸 문단은 그 아래 `/r{행}c{열}`·`/p{문단}`을 붙인다(예: `pg3.b1000000/r0c1/p0`). 표와 칸의 `method`는 스캔 쪽의 표와 같이 `rule`이고 칸 문단은 `ocr`이다. 그림이 100개 이상이거나 그림 OCR 줄이 모두 500개를 넘는 쪽은 표를 찾지 않고, 줄을 그림 요소의 자식 문단으로만 둔다.

## 나눠 저장하기 (4.6절, REQ-MOD-082)

문서 모델과 쪽 모델은 파일 두 개로 나눠 저장하고 따로 읽을 수 있다.

| 파일 | 스키마 | 담는 키 |
|---|---|---|
| 문서 모델 파일 | `$defs/document_part` | `schema_version`, `result_version`, `metadata`, `document`, `warnings`, `engine_log`, `id_stability`, `fonts`·`figures`(있을 때) |
| 쪽 모델 파일 | `$defs/page_part` | `schema_version`, `result_version`, `pages`·`grids`(하나 이상), `breakage` |

두 파일 모두 판 정보를 가지므로 한쪽만 있어도 판을 알 수 있다. `docengine.model.merge`는 두 파일의 `schema_version`과 `result_version`이 같을 때만 합치고, 다르면 `ValueError`를 낸다. 나눠 저장한 두 파일을 합친 결과는 원래 정본과 같다. 깨짐 신호는 쪽 단위 값이라 쪽 모델 파일에 둔다. 관련 함수는 `split`, `merge`, `split_json`, `merge_json`, `save_split`, `load_split`이다.

## v1에 넣지 않은 것

- DoclingDocument JSON 내보내기(REQ-MOD-083)는 정본 스키마가 아니라 변환 함수의 요구사항이므로 이 스키마에 필드를 두지 않는다. 내보내기 함수는 따로 만든다.
- 워드·시트·슬라이드·html 형식의 원본 주소 함수는 그 형식 엔진과 함께 만든다. 스키마의 `source_address`는 형식을 가리지 않는 문자열이므로 그때 스키마를 바꿀 필요는 없다.
