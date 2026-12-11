# mission-9 piclayout15 노드: 그림 속 글을 표·제목으로 나누는 선택지(picture_layout)와 머리말·꼬리말 그림을 건너뛰는 선택지(ocr_furniture_pictures)

hwp5 그림 OCR(`engines/hwp/picture_ocr.py`의 `PictureReader`)은 그림에서 읽은 줄을 문단으로만 묶었다. 그래서 그림 안의 표는 칸 구분 없는 문단 줄로, 그림 안의 제목은 본문과 같은 문단으로 나왔다. 머리말·꼬리말 로고도 쪽마다 OCR 대상이 되어, 쓰는 쪽이 로고 글을 걸러 내야 했다.

이 노드는 `EngineOptions`에 선택지 둘을 더했다. `picture_layout`(기본 거짓)을 켜면 그림 OCR 줄을 이미지 엔진과 같은 규칙(`engines/image/page_structure.py`의 `page_text_tables_and_headings`)으로 제목·문단·표로 나누고, `ocr_furniture_pictures`(기본 참)를 끄면 머리말·꼬리말 그림을 OCR하지 않고 그림 목록(`Canonical.figures`)에 `furniture_skipped`로 남긴다. 둘 다 기본값이면 출력은 figures15 끝 커밋과 같다. 정본 스키마(1.1)와 결과 판(`RESULT_VERSION`)은 그대로다.

출발 커밋은 figures15를 끝낸 296d07c이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 6cdad5d | 구조 변경 | `PictureReader._read`에서 그림 풀기를 `_decoded`로, `_picture_text`에서 문단 묶기와 id 바꾸기를 `_paragraphs`로 옮겼다 |
| dccdb83 | 동작 변경 | 두 선택지, 레이아웃 좌표·id 처리, `TreeBuilder.in_furniture`, 새 시험 둘, `canonical.md` 「그림 OCR 선택지」 절, `docs/api/README.md` 선택지 표, CHANGELOG 1.1 절 한 줄 |
| 2c76b9a, c0e1ea0 | 문서 | 이 기록, 인수 시험 모듈 독스트링 한 줄과 기록 제목(공개 점검에서 요청서 문구와 겹친 곳을 고침) |
| c60c5f1 | 동작 변경 | 같은 그림을 여러 요소가 쓸 때 레이아웃 결과를 재사용하고 그림을 한 번만 푼다(지휘자 지시 letter-793) |
| 3e49da8 | 동작 변경 | 레이아웃을 보이는 화소 영역에서만 하고 요소 상자를 보이는 상자로 자른다(검토 지적, letter-796) |
| 이 기록을 고친 커밋 | 문서 | 두 수정의 동작·시험·측정 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 picture_layout이 그림 OCR을 표·제목으로 구조화하고 모든 글자·상자가 쪽 좌표의 그림 안에 놓이며 ocr_furniture_pictures=False가 머리말 그림을 furniture_skipped로 남기고, 각 동작을 출발 커밋에서 실패하는 시험이 지킨다 | 충족. 다만 출발 커밋에서 새 시험이 실패하는 이유는 새 인자가 없다는 `TypeError`라, 핵심 줄 변이 18가지가 모두 새 시험에서 실패하는지로 단언이 옳은 값을 가르는지 확인했다. H1 레이아웃 스캔에서 표 277개·제목 837개가 나왔고 정본 불변 조건 위반은 0문서다. 검토가 찾은 보이는 상자 밖 상자(잘린 그림, 선 없는 표 여백)는 3e49da8에서 고쳐, 표가 나온 H1 56문서에서 508개(34문서)가 0개가 됐다. H1 `furniture` 참 그림 114개가 모두 `furniture_skipped`다 | 「시험」, 「H1 머리말 판정」, 「레이아웃 판정」 |
| c2 새 옵션 기본값의 출력이 figures15 끝과 같고, ONNX 세션 시간·변환 시간·레이아웃 판정 수가 기록되며, 전체 pytest 세 경로·ruff·mypy가 통과한다 | 충족하되 pytest는 지휘자 결정(letter-785)으로 (가) 한 경로만 돌렸다. 정본(모델 없음·있음 546건), 호환 출력(13·545·263건), check_compat이 296d07c와 같다. 세션 생성 0.26초, 변환 시간 5건과 big_file(재사용 뒤 켬 83.6초, 끔 81.2초), 눈 판정 표 27·제목 30을 적었다. 3e49da8에서 기본값 정본을 표본 30건(모델 없음·있음)으로 다시 비교해 같았다. (가) 3,326 통과·실패 0·건너뜀 0, ruff·format·mypy 통과 | 「불변 비교」, 「ONNX 세션 생성 시간」, 「변환 시간과 메모리」, 「레이아웃 판정」, 「전체 확인」 |

## 동작

### 선택지 전달

- `EngineOptions`(`engines/base.py`)에 `picture_layout: bool = False`, `ocr_furniture_pictures: bool = True`를 더했다. `HwpEngine.parse`가 두 값을 `engines/hwp/engine.py`의 `convert`에 넘긴다.
- 공개 API에서는 `api.parse(..., options=EngineOptions(...))`로 준다. 기존 `ocr_images`도 명령줄(`docengine parse`·`md`·`chunks`)과 서버(`/v1/convert`)에 노출하지 않고 `EngineOptions(password=…)`만 쓰므로, 새 선택지도 같은 방식을 따라 명령줄·서버에는 더하지 않았다.
- 엔진은 별도 프로세스(spawn)에서 돈다. `EngineOptions`는 dataclass 하나로 통째로 넘어가므로 필드 하나가 넘어가면 나머지도 넘어간다. 인수 시험 `test_furniture_option_passes_through_the_engine_process`가 `engines.run`으로 엔진 프로세스를 띄워 `ocr_furniture_pictures=False`가 결과에 나타나는지 본다.
- 다른 형식(PDF 그림 OCR 포함)은 두 선택지를 읽지 않는다.

### 머리말·꼬리말 판정 시점

조판 중 OCR 전에 판정한다. 근거는 다음과 같다.

- hwp 엔진은 rea-hwp가 쪽을 하나 끝낼 때마다 `convert_page`에서 그림의 원본 위치를 `TreeBuilder.element_of`로 요소 id로 바꾼다. `element_of`는 그 원본 위치를 담은 맨 위 문단을 끝까지 요소로 만든 뒤 돌아온다. 머리말·꼬리말 컨트롤 노드는 자식을 모두 만든 뒤 `TreeBuilder.furniture`에 붙으므로, 그림 OCR(`PictureReader.read_page`)이 도는 때에는 그 그림이 머리말 트리에 있는지 이미 알 수 있다.
- `TreeBuilder.in_furniture(element_id)`는 새로 붙은 머리말·꼬리말 노드의 자손 id만 집합에 더하며 소속을 답한다. 판정 기준은 그림 목록의 `furniture`와 같은 `document.furniture` 트리다.
- 공개 표본 `oss/rhwp/pic-in-head-01.hwp`(22쪽)에서 조판 중 판정과 최종 `Figure.furniture`가 그림 48회 모두 같았다(scratchpad 조사 스크립트). H1 전체 결과는 아래 「H1 머리말 판정」에 있다.
- 바탕쪽 그림은 지금 원본 위치를 정본 요소에 잇지 못해 쪽 모델에서 `element`가 `decoration`이다. 그래서 그림 목록과 OCR 대상에 들지 않고 이 선택지와도 상관이 없다.
- `furniture_skipped`는 래스터 여부 다음, 크기·덮임 판정보다 먼저 본다. 머리말의 작은 로고도 `small`이 아니라 `furniture_skipped`다. OCR 모델은 불러오지 않는다.

### picture_layout 좌표 처리

`page_text_tables_and_headings(number, picture, scale_x, scale_y, lines)`는 그림 화소 배열에서 잉크(글자 몸통 높이·획 두께)와 괘선을 측정하므로 줄 좌표가 그림 안 화소 좌표여야 한다. 그래서 세 단계로 처리한다.

1. OCR 줄을 그림 왼쪽 위만큼 옮긴 쪽 좌표 줄로 바꿔, 쪽 밖·잘려 안 보이는 곳·조판 글자나 먼저 고른 줄과 겹치는 줄을 거른다(`_lines_clear_of_the_page`, 기존과 같음).
2. 그림의 보이는 상자(`shown_box`, 잘라내기 영역과 그림 상자의 교집합)를 덮는 화소 영역을 구한다(`_shown_pixels`, 왼쪽·위는 내림, 오른쪽·아래는 올림). 풀어 낸 그림을 그 영역으로 잘라 내고, 살아남은 줄의 원본(그림 안 화소 좌표)을 그 영역 왼쪽 위 기준으로 옮겨 `page_text_tables_and_headings`에 넘긴다. 배율은 그림을 그린 상자(pt)를 화소 크기로 나눈 값이다. 잘라 내지 않으면 잘려 안 보이는 부분의 괘선으로 표·칸을 만들어 상자가 보이는 상자 밖이나 음수 좌표로 나간다. 잘리지 않은 그림은 영역이 그림 전체라 화소를 복사하지 않는다.
3. 돌려받은 글자 조각의 `x`·`baseline_y`와 모든 요소(표·칸·칸 문단·제목·문단)의 `Anchor.boxes`를 (그림 상자 왼쪽 위 + 잘라 낸 영역 왼쪽 위 × 배율)만큼 옮긴다. 소수 셋째 자리로 반올림한다(이미지 엔진의 `PageScale.box`와 같다).
4. 옮긴 요소 상자를 보이는 상자와의 교집합으로 자른다(`_inside`). 이미지 엔진의 선 없는 표 격자(`aligned_tables`)는 글줄 높이의 0.25배만큼 여백을 두므로, 그림 끝에 붙은 표의 상자가 보이는 상자 밖으로 나갈 수 있다. 이미지 엔진 자체의 동작은 바꾸지 않았다. 글자 조각은 1단계에서 보이는 상자 안의 줄만 남기므로 자르지 않는다.

`picture_layout=False`면 기존과 같이 쪽 좌표 줄을 `text_from_lines`로 문단만 묶는다(6cdad5d에서 `_paragraphs`로 옮긴 코드).

### OCR 자식 id

- 맨 위 요소는 기존 규칙대로 `{그림 요소 id}/ocr{쪽}.{블록}`이다. 블록은 `page_text_tables_and_headings`가 돌려준 읽는 차례다.
- 자손은 맨 위 id 뒤에 원래 맨 위 id 아래 경로를 붙인다. 이미지 엔진은 표를 `pg{쪽}.b{1000000+표 번호}`, 칸을 `…/r{행}c{열}`, 칸 문단을 `…/p{문단}`으로 지으므로, 예를 들어 `pg3.b1000000/r0c1/p0`은 `s0.p1.c0/ocr3.2/r0c1/p0`이 된다. 마지막 경로 조각만 붙이면 칸마다 `…/p0`이 겹쳐 id가 중복되므로 경로 전체를 붙였다.
- 글자 조각 id는 소유 요소의 새 id 뒤에 원래의 `.g{번호}`를 붙인다. `GlyphRun.element`, `GlyphMapEntry.run`, 칸 문단의 `parent_cell`, `CellInfo.row_headers`·`col_headers`(칸 id 목록)를 같은 대응으로 바꾼다. 이미지 엔진 표의 `CellInfo`는 머리글 칸 id가 비어 있어 지금 바뀌는 값은 없다.
- 맨 위 요소 아래가 아닌 자손 id나 소유 요소 id로 시작하지 않는 글자 조각 id가 오면 `ValueError`를 올린다. 이미지 엔진의 id 규칙이 바뀌면 조용히 겹치지 않고 바로 드러나게 했다.

### method와 FigureText

- 이미지 엔진은 그은 선으로 찾은 표·칸을 `method=rule`로 둔다. 그림 OCR 경로에서는 표·칸까지 모든 자손을 `method=ocr`로 바꾼다. 이어지는 D3 노드가 이 값으로 그림 OCR 표를 표 격자 출력에서 거른다.
- `FigureText.tables`·`headings`는 OCR 자식과 그 자손 가운데 표·제목 요소 수다. `chars`는 자손까지 포함한 OCR 글의 공백 아닌 글자 수 합이다(`picture_layout=False`에서는 자식이 문단뿐이라 값이 같다). `elements`는 맨 위 자식 id다.

### 화소 배열과 메모리

- OCR 줄과 화소 크기는 그림 바이트(ref)별로 한 번만 읽어 둔다(기존과 같음).
- 레이아웃 결과는 그림 안 좌표(잘라 낸 영역 왼쪽 위 기준) 그대로 (ref, 남은 줄 번호, 가로·세로 배율, 잘라 낸 화소 영역)을 키로 둔다. 같은 키면 결과가 같으므로, 그림 요소마다 쪽 좌표 이동·id 바꾸기·쪽 번호 바꾸기만 새로 한다. 남은 줄은 쪽마다 조판 글자와의 겹침이 달라 바뀔 수 있어 키에 넣었다. 결과의 `Anchor.page`는 처음 나눈 쪽 번호이므로 옮길 때 지금 쪽 번호로 바꾼다.
- 풀어 낸 그림은 그림 요소 하나를 처리하는 동안만 들고 있고(`_pixels`), OCR과 레이아웃이 함께 쓴다. 처리가 끝나면(예외가 나도) 놓는다. 쪽마다 큰 그림의 화소를 쌓아 두지 않기 위해서다. 측정은 아래 「변환 시간과 메모리」에 있다.

## 시험

저장소에는 hwp 파일을 처음부터 쓰는 생성기가 없고 rea-hwp에도 쓰기 기능이 없다(figures15 기록과 같은 사정). 그래서 figures15처럼 두 층으로 나눴다.

- 처음부터 만든 쪽과 그림: `tests/unit/engines/test_hwp_picture_layout.py`(dccdb83에서 11건, 두 수정으로 9건을 더해 20건)는 Pillow로 그 자리에서 그린 PNG와 모의 `PageOcr`로 `PictureReader`를 돌린다. 괘선 2×2 표 그림(400×200화소)을 쪽 (100pt, 200pt)에 200×100pt로 그리고 칸마다 OCR 줄 하나를 준다. 제목 그림은 굵고 큰 획 줄 하나와 가는 획 본문 여섯 줄을 그린다.
- 같은 성질의 공개 말뭉치 hwp: `tests/acceptance/test_req_eng_008_hwp_picture_layout.py`(5건)는 figures15와 같은 문서(`oss/rhwp/pic-in-head-01.hwp` 머리말 로고, `oss/rhwp/hwp-img-001.hwp` 본문 그림)를 엔진으로 읽는다.

| 시험 | 확인하는 값 |
|---|---|
| `test_ruled_table_inside_a_picture_at_100_200_is_one_table` | `FigureText`가 `read`·`tables` 1·`headings` 0·`lines` 4·`chars` 8, 표 2×2, 칸 글 넷 |
| `test_every_glyph_of_the_picture_table_starts_inside_the_shown_box` | 글자 조각 넷의 `x[0]`·`baseline_y`가 보이는 상자 (100, 200)~(300, 300) 안, `x`는 화소 x×0.5+100 |
| `test_every_box_of_the_picture_table_lies_on_the_page_inside_the_shown_box` | 표·칸·칸 문단 상자 9개가 모두 보이는 상자 안, 첫 칸이 (110, 210)~(200, 250)pt에서 1pt 이내 |
| `test_picture_table_and_its_descendants_are_named_under_the_ocr_block` | `…/ocr1.0`, `…/ocr1.0/r0c0`, `…/ocr1.0/r0c0/p0`, `source_address`, `parent_cell`, `glyph_map`의 글자 조각 이름, 글자 조각 `id`·`element` |
| `test_picture_table_elements_are_all_marked_ocr` | 표·칸·칸 문단 모두 `method=ocr` |
| `test_laid_out_picture_text_keeps_the_canonical_invariants` | `with_picture_text`로 붙인 정본의 `invariant_problems`(id 중복, 글자 조각 연결, 표 격자, 부모 칸)가 빔 |
| `test_large_bold_first_line_of_a_picture_becomes_a_heading` | `headings` 1, 첫 자식이 `heading` |
| `test_without_layout_the_picture_table_lines_stay_paragraphs` | 같은 그림을 레이아웃 없이 읽으면 `tables`·`headings` 0, 자식이 문단뿐 |
| `test_furniture_picture_is_skipped_before_ocr` | 머리말 판정이 참이면 OCR 모델을 부르지 않고 `furniture_skipped`, 자식 없음 |
| `test_body_picture_is_still_read_when_furniture_is_skipped` | 머리말이 아닌 그림은 그대로 `read` |
| `test_hwp_engine_hands_both_picture_options_to_the_converter` | `HwpEngine.parse`가 두 선택지를 `convert`에 넘김 |
| `test_header_logo_is_furniture_skipped_when_furniture_pictures_are_not_read` | 실제 머리말 로고 둘(큰 것·좁은 것)이 모두 `furniture_skipped`, OCR 요소 없음 |
| `test_header_logo_is_read_by_default` | 기본값에서는 큰 로고 `read`, 좁은 로고 `small`(대조군) |
| `test_body_picture_is_read_when_furniture_pictures_are_not_read` | 본문 그림은 머리말 끔에서도 `read` |
| `test_furniture_option_passes_through_the_engine_process` | `engines.run`(엔진 프로세스)으로 `ocr_furniture_pictures=False`가 결과에 나타남 |
| `test_laid_out_picture_text_of_a_real_picture_keeps_the_canonical_invariants` | 실제 그림을 레이아웃으로 읽은 정본의 `invariant_problems`가 비고 글자 조각이 보이는 상자 안 |

출발 커밋 296d07c의 `src`를 `git archive` 사본으로 `PYTHONPATH`에 앞세워 새 시험 16건을 돌리면 15건이 실패하고 1건(기본값 대조군)이 통과한다(`data/bench/piclayout15/red-296d07c.out`, 저장소 밖 worktree 폴더). 실패는 모두 새 인자가 없다는 `TypeError`라 단언 실패가 아니다. 그래서 dccdb83 코드의 핵심 줄을 하나씩 깨는 변이 18가지를 따로 돌렸고, 모두 새 시험에서 1건 이상 실패했다(`mutate.out`, 바꾼 파일은 매번 되돌림).

| 변이 | 실패한 시험 수 |
|---|---|
| 글자 조각 `x`를 쪽으로 옮기지 않음 | 2 |
| 요소 상자를 쪽으로 옮기지 않음 | 1 |
| 기준선을 옮기지 않음 | 2 |
| `method`를 `ocr`로 바꾸지 않음 | 1 |
| 쪽 좌표 줄을 레이아웃에 넘김(요청서가 경고한 실수) | 8 |
| 자손 id를 마지막 경로 조각만으로 | 2 |
| `glyph_map` 글자 조각 이름을 그대로 | 3 |
| `parent_cell`을 그대로 | 2 |
| `tables`를 늘 0 | 1 |
| `headings`를 늘 0 | 1 |
| `chars`에서 자손 글을 뺌 | 1 |
| `layout`을 무시 | 6 |
| 머리말 판정을 무시 | 3 |
| 엔진이 머리말 판정을 넘기지 않음 | 2 |
| `parse`가 `picture_layout`을 넘기지 않음 | 1 |
| `parse`가 `ocr_furniture_pictures`를 넘기지 않음 | 2 |
| `in_furniture`가 늘 거짓 | 2 |
| `in_furniture`가 새 머리말 노드를 세지 않음 | 2 |

처음 쓴 시험에서는 `chars` 변이가 살아남아, 표 그림 시험에 `chars` 8(칸 문단 넷, 두 글자씩)을 단언으로 더했다. 기존 시험의 단언·기대값은 바꾸지 않았다.

### 두 수정의 시험

| 시험 | 확인하는 값 | c0e1ea0(수정 전) |
|---|---|---|
| `test_element_sharing_a_picture_gets_the_same_layout_as_a_fresh_read` | 같은 그림을 다른 쪽·다른 위치에 그린 둘째 요소의 자식·글자 조각·`FigureText`가 새 읽기와 같고, 상자의 쪽 번호가 지금 쪽 | 통과(재사용 전후 결과가 같음을 지키는 시험) |
| `test_element_whose_page_hides_one_line_of_a_shared_picture_is_laid_out_again` | 둘째 쪽에서 조판 글자가 줄 하나를 가리면 남은 줄 3개로 다시 나눈 결과가 새 읽기와 같음 | 통과(같은 이유) |
| `test_layout_and_decoding_of_a_shared_picture_run_once_per_picture_and_scale` | 같은 그림 두 요소에서 레이아웃 1회·그림 풀기 1회, 그린 크기가 다른 셋째 요소에서 각각 2회 | 실패(`{'layout': 2, 'decode': 3} == {'layout': 1, 'decode': 1}`) |
| `test_ruled_lines_hidden_by_a_clip_make_no_boxes_outside_the_shown_part` | 2×2 괘선 표 그림의 오른쪽 반만 보일 때 모든 상자가 (200, 200)~(300, 300)pt 안 | 실패 |
| `test_picture_starting_off_the_page_and_clipped_makes_no_negative_boxes` | 그림 (-50, -20)~(150, 80)pt, 보이는 곳 (40, 0)~(150, 80)pt에서 모든 상자가 그 안 | 실패(수정 전 표 상자 (-39.5, -9.5, 140.5, 70.5)) |
| `test_padded_unruled_table_at_the_picture_edge_stays_inside_the_shown_box` | 그림 왼쪽 끝에 붙은 선 없는 3×4 표가 표 하나로 나오고 모든 상자가 보이는 상자 안 | 실패(수정 전 표 상자 (98.0, 202.0, 283.0, 289.0)) |
| `test_hidden_vertical_rules_do_not_turn_shown_text_into_a_table` | 안 보이는 세로선 둘과 보이는 세로선 하나뿐이면 보이는 글이 표가 되지 않음 | 실패(`(2, 1) == (2, 0)`) |
| `test_table_in_the_shown_part_of_a_clipped_picture_is_placed_where_it_is_shown` | 보이는 오른쪽 반의 2×2 표가 칸 글 넷과 첫 칸 (205, 210)~(250, 250)pt로 나옴 | 통과(수정 전에도 맞게 놓던 경우, 새 코드의 원점 이동을 지킴) |
| `test_same_picture_with_a_different_clip_is_laid_out_again` | 같은 그림·같은 남은 줄이라도 잘라내기가 다르면 다시 나눔(잘리지 않은 요소는 표 1, 잘린 요소는 표 0) | 실패(`(1, 1) == (1, 0)`) |

c0e1ea0 사본으로 돌린 출력은 `red-reuse-c0e1ea0.out`, `red-clip-c0e1ea0.out`에 있다. 수정 코드의 핵심 줄을 깨는 변이도 돌렸다(`mutate-reuse.out` 6가지, `mutate-clip.out` 5가지). 재사용 쪽은 쪽 번호를 바꾸지 않음, 키에서 남은 줄 번호를 줄임, 키에서 배율을 뺌, 결과를 저장하지 않음, OCR 때 푼 그림을 쓰지 않음, 처리 뒤 그림을 놓지 않음이고, 잘라 내기 쪽은 화소를 잘라 내지 않음, 상자를 자르지 않음, 잘라 낸 원점만큼 옮기지 않음, 줄을 잘라 낸 원점 기준으로 옮기지 않음, 키에서 잘라 낸 영역을 뺌이다. 11가지 모두 단위 시험이 1건 이상 실패했다. 잘라 내기 변이는 처음 쓴 시험 세 건으로는 넷이 살아남아, 위 표의 아래 세 시험을 더했다.

## 불변 비교

296d07c와 dccdb83을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 같은 명령으로 나란히 돌렸다. 사본이 실제로 쓰였는지는 같은 `PYTHONPATH`로 `docengine`·`docparse`·`docengine.engines.worker`의 위치를 찍어 확인했다(`which-src-*.out`). 측정 스크립트와 출력은 worktree의 `data/bench/piclayout15`(저장소 밖)에 있다. 새 선택지는 주지 않았다(기본값).

| 비교 | 명령·출력 | 결과 |
|---|---|---|
| H1 정본 전체(모델 없음) | `scan_pic.py`(문서마다 hwp5 `convert` 정본 JSON에서 `engine_log.timings`만 뺀 SHA-256, `figures` 포함), `compare_pic.py` → `compare-nomodel.out` | 548건 중 변환한 546건 모두 같다. 2건은 두 커밋 모두 `ENCRYPTED` |
| 같은 비교, OCR 모델 있음 | `DOCENGINE_OCR_MODEL_DIR`를 준 같은 스크립트 → `compare-model.out` | 546건 모두 같다 |
| 호환 계층 출력: 회사 표본 13건, H1 545건, hwpx 175건 + 오피스 docx·pptx·xlsx 88건 | figures15의 `dump.py`(끔·켬 `build_document` 요소 전체, `render_text`, 청크 세 가지, `read_table_grid`)와 `compare_dump.py` → `compare-dump.out` | 13·545·263건 모두 문서마다 같다. fmt의 오류 줄 1건(암호 걸린 hwpx)은 두 커밋에서 같다 |
| check_compat | `names`, `signatures --reference-json <계약 JSON>`, 공개 표본 `public/law_17649223.hwp`로 추출한 뒤 `shapes` → `check-compat-{296d07c,dccdb83}.out` | 두 출력이 한 줄도 다르지 않다(names 통과 31, signatures 통과 30·검사불가 0, shapes 표본 구조 차이 15·비교하지 못한 항목 0). 추출 JSON도 바이트로 같다 |

H1 bench는 돌리지 않았다. bench 결과는 정본에서 만드는 채점용 요약이고, 위에서 정본 전체가 문서마다 같음을 확인했다.

위 비교는 dccdb83에서 했다. 두 수정 뒤에는 지휘자 결정대로 표본으로 다시 확인했다.

| 비교 | 출력 | 결과 |
|---|---|---|
| 3e49da8 기본값 정본, 그림을 많이 읽는 H1 30건(big_file 포함), 모델 없음 | `scan-default30-nomodel-3e49da8.jsonl`과 296d07c H1 스캔, `compare_subset.py` | 30건 모두 같다 |
| 같은 표본, 모델 있음 | `scan-default30-model-3e49da8.jsonl` | 30건 모두 같다 |
| 레이아웃 켬 정본의 재사용 전후(dccdb83 대 c60c5f1), 같은 30건 | `scan-layout30-c60c5f1.jsonl`, `compare-reuse30.out` | 30건 모두 같고 불변 조건 위반 0문서 |

### H1 머리말 판정

dccdb83에 `ocr_furniture_pictures=False`만 주고(모델 없음) H1을 돌렸다(`scan-nofurniture-dccdb83.jsonl`, `nofurniture-check.out`).

- 그림 18,832개 가운데 `furniture`가 참인 114개(44문서)가 모두 `furniture_skipped`이고, `furniture_skipped`인 그림은 모두 `furniture`가 참이다. 조판 중 판정과 최종 정본 판정이 어긋난 그림은 0개다.
- 머리말 밖 그림 18,718개의 사유는 기본값 실행과 모두 같다.

## ONNX 세션 생성 시간

이 기계의 모델 폴더(PP-OCRv5 mobile 검출·인식 ONNX 두 개)로, 새 파이썬 프로세스마다 `onnxruntime` import와 `OnnxPageOcr.from_environment()`(검출·인식 세션 둘 생성) 시간을 측정했다(`measure_time.py session`, `time.jsonl`의 `kind: session` 두 줄).

| 회 | import(초) | 세션 둘 생성(초) |
|---|---|---|
| 1 | 0.055 | 0.263 |
| 2 | 0.081 | 0.260 |

엔진 프로세스는 문서마다 새로 뜨고 그림 OCR이 처음 필요할 때 세션을 만든다. 그래서 그림을 읽는 hwp 문서 하나마다 약 0.26초가 더해지고, 아래 변환 시간에 이 값이 들어 있다. 두 번만 측정했고 다른 작업자가 기계를 같이 쓰고 있었다.

## 변환 시간과 메모리

그림을 많이 읽는 공개 hwp 5건을 실제 모델로, 새 프로세스마다 `convert` 한 번씩 레이아웃 끔·켬을 번갈아 두 번 돌렸다(`measure_time.py all`, `time.jsonl`, `time-summary.out`). 시간은 세션 생성을 포함한 `convert` 전체이고, 최대 RSS는 그 프로세스의 `ru_maxrss`다.

| 문서 | 쪽 | 그림 | 읽은 그림 | 표·제목(켬) | 끔(초) | 켬(초) | 켬/끔 | 최대 RSS 끔→켬(MB) |
|---|---|---|---|---|---|---|---|---|
| `public/kr_156489570_196686770.hwp` | 87 | 63 | 57 | 13·124 | 26.13, 26.10 | 27.79, 27.62 | 1.061 | 1,017 → 1,083 |
| 간장 기증 연구 보고서(`oss/rhwp/정책연구용역사업 중간진도보고서(…).hwp`) | 215 | 79 | 78 | 27·49 | 47.52, 47.56 | 48.45, 48.71 | 1.022 | 679 → 682 |
| `oss/rhwp/issue7333__aaaaaa.hwp` | 50 | 87 | 38 | 31·61 | 20.29, 20.27 | 21.34, 21.53 | 1.057 | 718 → 721 |
| `oss/rhwp/3-11월_실전_통합_2022.hwp` | 21 | 39 | 38 | 1·6 | 12.48, 12.56 | 13.05, 13.00 | 1.040 | 734 → 740 |
| `oss/rhwp/exam_kor.hwp` | 20 | 30 | 21 | 6·10 | 11.61, 11.60 | 12.85, 12.92 | 1.110 | 787 → 802 |

- 같은 설정 두 번의 차이는 0.2초 이하이고 끔·켬 차이는 0.6~1.3초라, 레이아웃은 이 5건에서 변환 시간을 2~11%(읽은 그림 하나에 0.013~0.061초) 늘린다고 본다.
- `kr_156489570`에는 4000×5334화소 그림이 있다. 그 문서에서 최대 RSS가 66MB 늘었다. RGB 화소 배열(약 64MB)을 레이아웃 때 한 번 더 들고 있는 크기와 비슷하다.

### 같은 그림을 여러 요소가 쓰는 문서

dccdb83의 H1 레이아웃 스캔에서 `oss/hwplib/sample_hwp__big_file.hwp`(16,384쪽, 같은 4032×3024 사진을 쓰는 그림 요소 16,384개)는 레이아웃 끔 129.8초, 켬 4,135.9초였다(`layout-h1.out`, 작업자 3개). hwp 처리 시간 상한(240초)을 넘으므로 이런 문서는 레이아웃을 켜면 `LIMIT_EXCEEDED`로 실패한다. 그 사진 한 장을 나눠 측정하면 다시 풀기 0.052초, OCR 0.519초, 레이아웃 0.207초였다(`profile_picture.py`, `profile-picture.out`). OCR 줄은 그림 바이트별로 한 번만 읽었지만 레이아웃은 그림 요소마다 다시 풀고 다시 나눴다. (0.052+0.207)×16,384 ≈ 4,240초로 차이 4,006초를 설명한다.

c60c5f1부터 레이아웃 결과를 재사용한다(「화소 배열과 메모리」). 같은 6건을 새 프로세스마다 다시 측정했다(c60c5f1은 끔·켬 번갈아 두 번 `time-c60c5f1.jsonl`, 최종 3e49da8은 한 번 `time-3e49da8.jsonl`).

| 문서 | c60c5f1 끔(초) | c60c5f1 켬(초) | 3e49da8 끔·켬(초) | 최대 RSS 끔→켬(MB, 3e49da8) |
|---|---|---|---|---|
| big_file | 89.72, 80.43 | 84.44, 83.33 | 81.18 · 83.58 | 3,816 → 3,811 |
| `kr_156489570_196686770.hwp` | 27.41, 26.11 | 28.29, 27.48 | 26.35 · 27.61 | 1,006 → 1,082 |
| 간장 기증 연구 보고서 | 47.85, 47.87 | 49.44, 48.65 | 47.99 · 49.70 | 676 → 686 |
| `issue7333__aaaaaa.hwp` | 20.51, 20.45 | 21.32, 21.28 | 21.17 · 21.77 | 717 → 723 |
| `3-11월_실전_통합_2022.hwp` | 12.67, 12.63 | 12.91, 12.98 | 12.84 · 13.19 | 735 → 737 |
| `exam_kor.hwp` | 11.69, 11.75 | 12.63, 12.62 | 11.93 · 12.87 | 786 → 791 |

- big_file은 레이아웃을 켜도 끈 것과 같은 수준(80~90초)이 됐고 최대 RSS도 그대로다. 같은 설정 두 번의 차이(89.7·80.4초)가 끔·켬 차이보다 커서 big_file의 끔·켬 차이는 결론 내지 않는다.
- 나머지 5건은 켬이 2~8% 느리고 표·제목 수는 dccdb83과 같다.
- 세션 생성은 c60c5f1 0.290·0.296초, 3e49da8 0.264초였다.

## 레이아웃 판정

### H1 전체 집계

dccdb83에 `picture_layout=True`와 실제 모델을 주고 H1을 돌렸다(`scan-layout-dccdb83.jsonl`, `layout-h1.out`).

| 값 | 결과 |
|---|---|
| 변환 상태 | 546건 성공, 2건 `ENCRYPTED`(기본값과 같음), 예외 0 |
| 정본 불변 조건 위반(`invariant_problems`) | 0문서 |
| 그림 사유 | `read` 17,787, `small` 761, `covered` 145, `empty` 139. 레이아웃 끔(모델 있음)과 그림마다 같고, 남긴 줄 수도 그림마다 같다 |
| 그림 OCR 표 | 277개(그림 201개, 56문서), 칸 7,322개 |
| 그림 OCR 제목 | 837개(그림 419개) |
| 그림 OCR 문단 | 158,039개 |

### 보이는 상자 밖 상자

검토가 찾은 두 경우(잘린 그림의 안 보이는 괘선, 선 없는 표 격자의 여백)를 H1 전체로 세려고, dccdb83 H1 레이아웃 스캔에서 표가 나온 56문서를 실제 모델로 다시 읽어, 그림 OCR 요소의 상자와 글자 조각이 OCR한 쪽에서 그 그림의 보이는 상자 밖에 있는 수를 셌다(`scan_inside.py`, `inside-compare.out`).

| 커밋 | 상자 | 보이는 상자 밖 상자 | 그런 문서 | 글자 조각 | 밖 글자 조각 |
|---|---|---|---|---|---|
| c60c5f1(수정 전, 레이아웃은 dccdb83과 같음) | 26,672 | 508 | 34 | 21,688 | 0 |
| 3e49da8 | 26,651 | 0 | 0 | 21,688 | 0 |

`oss/rhwp/2025 행정업무운영 편람(최종).hwp`는 상자 2,563개 가운데 130개에서 0개가 됐다. 상자 수가 21개 줄어든 것은 잘린 그림에서 안 보이는 부분의 표·칸이 더는 나오지 않기 때문이다. 위 「H1 전체 집계」의 표·제목 수는 dccdb83에서 측정한 값이고 3e49da8에서 H1 전체를 다시 세지는 않았다.

### 눈으로 본 판정

공개 hwp 9건(그림이 많은 공공 보고서 둘, 간장 기증 연구 보고서, 프로그램 설명서, 규제 분석, 무역 보고서, 회사 소개서, 국어 시험지, 행정 편람)을 레이아웃으로 읽어, 표나 제목이 나온 그림 244개 가운데 6개 문서의 그림 18개를 원본 그림 위에 칸 상자와 제목 상자를 그려 보고 판정했다(`judge.py`, `judge/`, `judge-tally.tsv`). 판정 기준은 다음과 같다.

- 표 맞음: 그림 속 실제 표이고 행·열이 대체로 맞다. 부분: 실제 표이지만 행이나 열 일부만 잡았거나 한 표를 여럿으로 쪼갰다. 틀림: 차트·순서도·프로그램 화면처럼 표가 아닌 것을 표로 봤다.
- 제목 맞음: 그림 속 제목이나 절 제목이다. 날짜·기관명·표 칸 글·강조한 본문·설정 이름은 틀림이다.

| 값 | 결과 |
|---|---|
| 표 | 검출 27개 중 맞음 4, 부분 8, 틀림 15 |
| 제목 | 검출 30개 중 맞음 11 |

- 맞은 표 넷은 모두 괘선이 분명한 표 그림이다(연구 보고서의 연도별 이식 표, 국가별 표, 장기별 표, 차트 아래 자료 표).
- 틀린 표 15개는 차트(축 값·가로축 항목 칸), 순서도 상자, 프로그램 화면의 도구 막대·패널, 인증서 그림 위 글이다. 이미지 엔진 규칙은 쪽 한 장 전체를 스캔한 이미지를 전제로 맞춘 값이라, 차트와 화면 그림이 많은 hwp 그림에서는 표 오검출이 많다.
- 부분 표 여덟은 안내 그림(인포그래픽) 속 표를 쪼개거나 가운데 열만 잡은 것이다.
- 제목 오검출은 날짜·기관명·강조한 본문 줄이 대부분이고, 큰 장식 글씨 제목은 OCR이 읽지 못해 놓쳤다.
- 표본은 표·제목이 나온 그림만 골랐으므로 정밀도(검출한 것 가운데 맞은 비율)만 측정한 값이고 재현율은 측정하지 않았다. 표 정밀도는 맞음만 세면 0.15, 부분을 더하면 0.44이고 제목은 0.37이다. 이미지 정답 세트(한국어 쪽 이미지 26쪽)에서 측정한 제목 F1 0.515·표 0.439와 같은 척도가 아니어서 바로 비교할 수 없지만, hwp 그림에서는 그보다 낮다고 본다. 쓰는 쪽은 `FigureText.tables`·`headings`와 `method=ocr`로 그림 OCR 구조를 따로 다룰 수 있다.

## 전체 확인

| 검사 | 결과 | 명령·출력 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,326 통과, 실패 0, 건너뜀 0(41분 42초) | together14와 같은 변수와 `DOCENGINE_CHROMIUM`, `uv run --python 3.12 pytest -q -rs -p no:cacheprovider` → `pytest-a.out` |
| (나) 전체 pytest(말뭉치 없음) | 돌리지 않았다(지휘자 결정 letter-785, 묶음을 합칠 때 돈다) | |
| (다) 뷰어 인수 시험 | 돌리지 않았다(같은 결정). 뷰어는 (가) 전에 `npm ci && npm run build`만 했다 | `viewer-build.out` |
| ruff·format·mypy | ruff 통과, format 381개 파일 그대로, mypy 155개 파일 문제 없음 | `ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src` → `lint.out` |

- (가)는 dccdb83 작업 폴더에서 시작했다. 도는 동안 저장소 밖 `data/` 아래 측정 출력과 이 기록, 인수 시험 모듈 독스트링 한 줄을 고쳤다. 코드와 시험 단언은 dccdb83과 같다. 고친 인수 시험 파일은 따로 다시 돌려 5건 통과했다.
- 두 수정(c60c5f1, 3e49da8) 뒤에는 지휘자 결정대로 전체 pytest를 다시 돌리지 않고, 바뀐 곳의 시험 파일 다섯(`test_hwp_picture_layout.py`, `test_hwp_figures.py`, 인수 시험 `test_req_eng_008_hwp_picture_layout.py`·`_hwp_figures.py`·`_hwp_picture_text.py`)과 ruff·format·mypy만 돌렸다. 74건 통과, 검사 셋 통과다.
- 통과 수는 figures15 (가)의 3,310보다 16건 많다. 늘어난 16건은 이 노드의 새 시험(단위 11, 인수 5)이다.
- 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)은 출발 커밋 측정에도 있었다.

## 범위 밖 영향

- 기본값에서는 정본·호환 출력·check_compat이 296d07c와 같다(「불변 비교」). 스키마·결과 판·서버·명령줄은 바뀌지 않았다.
- `picture_layout=True` 정본은 markdown·청크·쪽 HTML·연결 조회에서 오류 없이 처리된다. 공개 문서 `oss/rhwp/issue6300__trade_report_forced_break_object.hwp`(39쪽)를 실제 모델로 읽어 OCR 요소 161개(표 3, 제목 9)를 만든 뒤 `api.to_markdown`(표 줄 15), `api.chunk`(117개), 모든 쪽 `api.render_page(…, "html")`, 첫 OCR 표 칸의 `api.locate`를 돌렸다(`downstream.py`, `downstream.out`). 그림 OCR 제목이 청크의 절 경로를 바꿀 수 있다는 점은 확인하지 않았다.
- docparse 호환 계층(`docparse.build_document`)은 엔진 선택지를 받지 않으므로 지금은 늘 기본값이다. 그림 OCR 표를 `method=ocr`로 거르는 일은 이어지는 D3 노드 범위다.
- PDF 그림 OCR과 다른 형식 엔진은 두 선택지를 읽지 않는다.

## 확인하지 못한 것

- hwp 파일을 처음부터 만드는 시험 자료는 만들지 못했다. 손으로 만든 쪽 모델·그림과 공개 말뭉치 hwp로 같은 성질을 확인했다.
- 출발 커밋에서 단언 실패로 끝나는 RED는 얻지 못했다(새 인자 `TypeError`). 변이 18가지로 대신했다.
- 3e49da8에서 H1 레이아웃 전체 집계(표·제목 수)를 다시 세지 않았다. 표가 나온 56문서의 상자 위치와, 그림 많은 30건의 재사용 전후 정본만 다시 확인했다.
- 레이아웃의 재현율(그림 속 표·제목 가운데 찾은 비율)은 측정하지 않았다. 눈 판정은 표·제목이 나온 그림 18개의 정밀도만 본 값이고 한 사람(이 작업자)이 판정했다.
- ONNX 세션 시간과 변환 시간은 이 기계에서 다른 작업자와 같이 쓰는 동안 두 번씩만 측정했다. 회사 환경 값은 회사가 0.0.2 휠로 측정한다.
- (나)·(다) 검사와 macOS·Windows 실행은 하지 않았다. 새 코드는 Pillow·numpy와 표준 라이브러리만 쓰고 운영체제별 분기가 없다.
- 서버와 명령줄에서 새 선택지를 줄 수 없다. 기존 `ocr_images`와 같은 방식이며, 필요하면 따로 정해야 한다.
