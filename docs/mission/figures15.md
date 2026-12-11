# mission-9 figures15 노드: 정본 그림 목록(Canonical.figures)과 그림별 OCR 사유

hwp5 문서의 본문 사진은 그림 요소(`picture`)가 아니라 글상자(`text_box`)나 표의 배경 그림으로 나오기도 하고, 쪽 모델의 그림에는 벡터 도형(`image/svg+xml`)도 섞여 있다. 지금까지 그림 OCR(`engines/hwp/picture_ocr.py`의 `PictureReader`)은 작은 그림, 조판 글자로 덮인 그림, 모델이 없을 때의 그림, 풀지 못한 그림을 말없이 건너뛰었고, 정본에는 그림을 한곳에 모은 목록이 없었다. 그래서 그림을 쓰는 쪽은 쪽 모델을 다시 순회해 그림을 찾아야 했고, 어떤 그림을 왜 읽지 않았는지 알 수 없었다.

이 노드는 정본 스키마를 1.1로 올려 선택 필드 `figures`를 더하고, hwp5 엔진이 그림마다 그린 쪽·보이는 상자·덮은 조판 글자 수·같은 바이트를 쓰는 요소 수·OCR 결과나 건너뛴 사유를 채우게 했다. 다른 형식은 `figures`가 비어 있다. 필드 이름과 뜻은 `docs/spec/canonical.md` 「그림 목록」 절에 있다.

출발 커밋은 feat/001의 69c14d6이고 커밋은 다음과 같다.

| 커밋 | 종류 | 내용 |
|---|---|---|
| 57eb7b6 | 구조 변경 | 그림의 보이는 상자·래스터 media type·쪽 글자 위치·덮은 글자 수 계산을 `engines/hwp/figures.py`로 옮겼다. 그림 OCR과 그림 목록이 같은 계산을 쓴다 |
| 931dfa3 | 동작 변경 | `OcrOutcome`·`FigureText`·`Figure`, `Canonical.figures`·`DocumentPart.figures`, `SCHEMA_VERSION` 1.1, 스키마 정의 셋과 선택 속성, `canonical.md` 「그림 목록」 절, CHANGELOG 1.1 절, 승인받은 기존 시험 변경 |
| cdfe8d0 | 동작 변경 | hwp5 엔진이 `figures`를 채운다(`collect_figures`, `PictureReader.texts`). README 구성 요소 표 한 줄 |
| a5737d7 | 문서 | 그림 목록의 `element`가 표·도형 배경 그림도 가리킨다는 설명(H1 측정에서 확인) |
| 이 기록을 더한 커밋 | 문서 | 이 기록, CHANGELOG 1.1 절의 점수판 차이 |

## 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| c1 hwp 5.0 정본에 합의한 Figure·FigureText·OcrOutcome이 채워지고 스키마 1.1·1.0 읽기 호환이 되며, 합성 표본 시험(머리말 로고, 글상자 배경, SVG 제외, ref_count, outcome 일곱 가지)이 69c14d6에서 실패한다 | 충족. 다만 hwp 파일을 처음부터 만들지 못해, 손으로 만든 쪽 모델과 같은 성질의 공개 말뭉치 hwp로 시험했다(아래 「시험 자료」). 새 시험은 69c14d6에서 import 오류로, 자료형만 있는 931dfa3에서 단언 실패로 끝난다 | 「시험」 |
| c2 모델 없음과 기본 옵션에서 figures 밖 정본·호환 출력·check_compat이 69c14d6과 같고, 전체 pytest 세 경로·ruff·mypy가 통과한다 | 충족. H1 정본의 figures 밖 내용은 모델 없음·있음 모두 546건이 같고, 호환 출력(13·545·263건)·check_compat 세 검사·H1 bench 채점 값과 결과 파일이 같다. 정본 JSON은 H1 합계 0.85% 늘었다. (가) 3,310 통과, (나) 2,611 통과·699 건너뜀, (다) 뷰어 20 통과, ruff·format·mypy 통과 | 「불변 비교」, 「전체 확인」 |

## 동작

- 모으는 곳: 쪽 변환이 모두 끝나고 OCR 자식을 붙인 문서 트리가 완성된 뒤 `collect_figures(pages, images, document, texts)`가 쪽 모델을 한 번 더 순회한다. 쪽마다 잘라내기 영역 안까지 펼친 `image` 가운데 `decoration`이 아니고 바이트의 media type이 래스터(png·jpeg·gif·bmp·tiff·webp)인 것만 모은다.
- 정체성: `element` 하나가 그림 하나다. 첫 쪽에서 처음 그린 곳의 보이는 상자와 그 안 조판 글자 수를 `shown_box`·`glyphs_over`로 두고, 그린 쪽 집합과 횟수를 `pages`·`draw_count`로 센다. `glyphs_over`는 그림 위 OCR 투명 글자(`invisible`)를 세지 않는다. 그림 OCR이 덮임을 판정할 때 쓰는 글자 수와 같은 값이다.
- `owner_kind`·`furniture`: 완성된 문서 트리에서 `element` 요소를 찾아 종류를 쓰고, 그 요소가 `document.furniture` 트리에 있으면 참이다. 찾지 못하면 `owner_kind`는 `null`이다.
- `ref_count`는 같은 `ref`를 쓰는 서로 다른 `element` 수다. 같은 요소를 여러 번 그린 것은 세지 않는다.
- 화소 크기는 Pillow로 그림 파일 머리만 읽는다. `image` extras(Pillow)가 없거나 머리를 읽지 못하면 `null`이다.
- OCR 사유: `PictureReader`가 그림 요소마다 결과를 `texts`에 남긴다. 판정 순서와 OCR 자식 생성은 바꾸지 않았다(래스터 여부 검사를 크기 검사 앞으로 옮겼지만 둘 다 건너뛰기만 하므로 결과는 같다). 건너뛴 사유(`small`·`covered`·`no_model`)는 그 요소를 처음 그린 쪽의 사유를 두고, 뒤 쪽에서 실제로 읽으면 읽은 결과(`read`·`empty`·`undecodable`)로 바꾼다. `ocr_images=False`면 모든 그림이 `disabled`다. `furniture_skipped`는 자료형에만 있고 이 노드의 엔진은 내지 않는다.
- `read`일 때 `chars`는 OCR 자식 글의 공백 아닌 글자 수 합, `lines`는 조판 글자·쪽 밖·잘린 곳 거르기를 거쳐 남긴 줄 수, `mean_confidence`는 남긴 줄 신뢰도 평균, `text_area_ratio`는 남긴 줄 상자 넓이 합을 보이는 상자 넓이로 나눈 값, `elements`는 붙인 OCR 자식 id다. 남긴 줄은 보이는 상자 안에 있고 서로 겹치지 않으므로 비율은 1을 넘지 않는다.
- 72×24pt 하한과 「조판 글자 4개 이상이면 덮임」은 PDF 그림 OCR에서 가져온 어림값이고 재현율을 측정하지 않았다. 바뀔 수 있다고 `canonical.md`에 적었다.
- 스키마·직렬화: `figures`는 기본값이 빈 목록인 선택 필드라 비면 JSON에 키가 없다. 1.0 정본은 `figures=()`로 읽는다. 나눠 저장할 때는 문서 모델 파일(`document_part`)에 싣는다. 결과 판(`RESULT_VERSION`)은 그대로 1이다.

## 시험 자료

저장소의 hwp 시험 자료는 공개 말뭉치 hwp를 olefile로 열어 레코드 몇 바이트를 고친 사본(`tests/acceptance/test_req_eng_004_table_grids.py`의 `patched_hwp`)뿐이고, hwp 파일을 처음부터 쓰는 생성기는 없다. rea-hwp 0.2.22에도 쓰기 기능이 없다. 그래서 두 층으로 나눴다.

- 처음부터 만든 쪽 모델: `tests/unit/engines/test_hwp_figures.py`는 `Page`·`Image`·`GlyphRun`·`Document`를 직접 만들어 `collect_figures`와 `PictureReader`에 넣는다. 그림 바이트는 Pillow로 그 자리에서 만든 PNG다. 머리말 로고가 세 쪽에 그려지는 경우, 글상자 배경 그림 둘(덮은 글자 10과 3), SVG와 decoration만 있는 쪽, 같은 바이트를 쓰는 두 요소, 잘라내기, 투명 글자, 모의 `PageOcr`로 만든 사유 일곱 가지를 여기서 본다.
- 같은 성질의 공개 말뭉치 hwp: `tests/acceptance/test_req_eng_008_hwp_figures.py`는 아래 문서를 엔진으로 읽는다. 문서는 H1 548건을 이 노드 코드로 읽은 스캔에서 골랐다.

| 성질 | 문서(말뭉치 안 경로) | 확인하는 값 |
|---|---|---|
| 머리말 로고가 모든 쪽에 그려짐 | `oss/rhwp/pic-in-head-01.hwp`(22쪽) | 그림 하나, `furniture` 참, `pages` 1~22, `draw_count` 22, png 260×50화소, `ref`가 쪽 모델 `image.ref`와 같음 |
| 글상자 배경 그림, 덮은 글자 3 이하 | `oss/pyhwp/tests__hwp5_tests__fixtures__shapecontainer-2.hwp` | `owner_kind` `text_box`, `glyphs_over` 2 |
| 글상자 배경 그림, 덮은 글자 4 이상 | `oss/rhwp/basic__BookReview.hwp` | 글상자 그림 셋 모두 `glyphs_over` 4 이상이고 `covered` |
| SVG만 있는 문서 | `oss/rhwp/basic__calendar_year.hwp` | 쪽 모델 그림 media type이 SVG뿐이고 `figures`가 빔 |
| 같은 바이트를 두 요소가 씀 | `oss/rhwp/pic-crop-01.hwp` | 요소 둘, `ref` 하나, `ref_count` 2·2 |
| 사유 | `pic-in-head-01.hwp`, `oss/rhwp/hwp-img-001.hwp`, `basic__BookReview.hwp` | `disabled`(OCR 끔), `no_model`(모델 없음 오류를 내는 불러오기), `small`(너비 72pt 미만 그림), `covered`, `read`(한 줄을 돌려주는 모의 OCR, 자식 id·글자 수·줄 수·신뢰도), `empty`(빈 줄 목록), `undecodable`(`PIL.Image.open`을 실패하게 바꿈) |

한 문서 안에 덮은 글자 3 이하와 4 이상의 글상자 배경 그림이 함께 있는 공개 문서도 둘 있었지만(75쪽, 384쪽) 시험 시간을 줄이려고 작은 문서 둘로 나눴다.

## 시험

| 파일 | 건수 | 69c14d6 | 931dfa3(자료형만) | cdfe8d0 |
|---|---|---|---|---|
| `tests/unit/model/test_figures_serialize.py` | 8 | 수집 오류(`ImportError: Figure`) | 8 통과 | 8 통과 |
| `tests/unit/engines/test_hwp_figures.py` | 21 | 수집 오류 | 수집 오류(`collect_figures` 없음) | 21 통과 |
| `tests/acceptance/test_req_eng_008_hwp_figures.py` | 14 | 수집 오류 | 13 단언 실패, 1 통과 | 14 통과 |
| `tests/acceptance/test_req_mod_081_versions.py` | 9 | 1 단언 실패(`'1.0' == '1.1'`) | 9 통과 | 9 통과 |
| `tests/unit/model/test_schema_matches_types.py` | 97 | 수집 오류(`model.Figure`) | 97 통과 | 97 통과 |
| `test_req_srv_020_server.py`의 health 시험 | 1 | 단언 실패(`'1.0' == '1.1'`) | 통과 | 통과 |

새 시험 파일은 cdfe8d0의 시험 폴더를 두고 커밋별 `git archive` 사본의 `src`를 `PYTHONPATH`로 앞세워 돌렸다(`data/bench/figures15/red.out`). 931dfa3에서 통과한 인수 시험 1건은 SVG만 있는 문서 시험이다. 엔진이 그림 목록을 채우지 않으면 목록이 늘 비어 이 시험은 통과한다. SVG 제외는 아래 변이 확인의 「SVG도 모음」이 잡는다.

69c14d6에서는 새 자료형이 없어 시험이 수집 단계에서 끝나므로, 단언이 옳은 값을 가르는지는 cdfe8d0 코드의 핵심 줄을 하나씩 깨서 확인했다. 아래 12가지 변이 모두 `test_hwp_figures.py`에서 1건 이상 실패했다(scratchpad의 변이 스크립트, 바꾼 파일은 매번 되돌림).

| 변이 | 실패한 시험 수 |
|---|---|
| 투명 OCR 글자도 덮은 글자로 셈 | 1 |
| `ref_count`를 그린 횟수로 셈 | 1 |
| `furniture`를 늘 거짓으로 | 1 |
| `draw_count`를 쪽 수로 | 1 |
| SVG도 모음 | 1 |
| 건너뛴 사유를 뒤 쪽 사유로 덮어씀 | 1 |
| `covered`를 `small`로 | 2 |
| `empty`를 `read`로 | 1 |
| `undecodable`을 `empty`로 | 1 |
| `no_model`을 `small`로 | 1 |
| `text_area_ratio`를 반으로 | 1 |
| OCR 끔을 `no_model`로 | 1 |

처음 쓴 단위 시험 20건에서는 `ref_count`·`draw_count`·사유 덮어쓰기 변이 셋이 살아남았다. 같은 쪽에 두 번 그린 요소 시험을 더하고, 여러 쪽에 그린 로고의 `ref_count`를 단언하고, 사유 시험의 쪽 순서를 바꿔 21건으로 고쳤다. `split`에서 `figures`를 빼는 변이는 `test_split_and_merge_keep_figures`가 잡았다.

인수 시험을 처음 돌렸을 때 `hwp-img-001.hwp`의 그림 넷이 모두 OCR 대상이라고 본 기대가 틀렸다. 넷 가운데 셋은 보이는 너비가 65.2~68.1pt로 72pt 하한보다 좁아 `small`이 맞다. 그림마다 기대 사유를 적는 시험으로 고쳤다.

### 기존 시험의 변경

지휘자 승인(letter-753·755)을 받고 바꿨다.

- `tests/acceptance/test_req_mod_081_versions.py`: `SCHEMA_VERSION == "1.0"` → `"1.1"`, 함수 이름 `test_schema_version_initial_value_is_1_0` → `test_schema_version_is_1_1`. 1.0 표본을 읽어 `schema_version`이 `"1.0"`인지 보는 둘째 단언은 그대로다. 합의한 판 올림에 따른 기대값 갱신이다.
- `tests/acceptance/test_req_srv_020_server.py`: health 응답의 `schema_version` `"1.0"` → `"1.1"`. 같은 이유다.
- `tests/unit/model/test_schema_matches_types.py`: `DEF_TYPES`에 `figure`·`figure_text`를 더했다. 새 정의도 필드·필수 키 대조를 받는다. 기존 항목은 그대로다.
- `tests/acceptance/test_req_eng_008_hwp_picture_text.py`: 57eb7b6에서 `images_with_shown_box`를 새 모듈에서 가져오도록 import 줄만 바꿨다. 단언은 그대로다.

## 불변 비교

69c14d6과 cdfe8d0을 `git archive`로 푼 사본을 `PYTHONPATH`로 앞세워 같은 명령으로 나란히 돌렸다. 사본이 실제로 쓰였는지는 같은 `PYTHONPATH`로 `docengine`·`docparse`·`docengine.engines.worker`의 위치와 `SCHEMA_VERSION`을 찍어 확인했다(`which-src.out`). 측정 스크립트와 출력은 worktree의 `data/bench/figures15`(저장소 밖)에 있다. OCR 모델 변수와 `DOCPARSE_ENGINE_HEADINGS`는 따로 적은 곳 말고는 주지 않았다.

| 비교 | 명령·출력 | 결과 |
|---|---|---|
| H1 정본의 figures 밖 내용(모델 없음, `ocr_images` 기본값) | `scan_figures.py`(문서마다 hwp5 `convert` 정본 JSON에서 `figures`·`schema_version`·`engine_log.timings`를 뺀 SHA-256), `compare_scan.py` → `compare-scan-nomodel.out` | 548건 중 변환한 546건 모두 같다. 남은 2건은 두 커밋 모두 `ENCRYPTED`(암호 걸린 표본) |
| 같은 비교, OCR 모델 있음(`DOCENGINE_OCR_MODEL_DIR`, `ocr_images` 기본값) | 같은 스크립트 → `compare-scan-model.out` | 546건 모두 같다 |
| 호환 계층 출력: 회사 표본 13건, H1 545건, hwpx 175건 + 오피스 docx·pptx·xlsx 88건 | together14의 `dump.py` 사본(끔·켬 `build_document` 요소 전체, `render_text`, 청크 세 가지, `read_table_grid`), `compare_dump.py`(문서마다 줄 전체 비교) → `compare-dump.out` | 13·545·263건 모두 문서마다 같다. fmt의 오류 줄 1건(암호 걸린 hwpx)은 두 커밋에서 같다 |
| check_compat | together14 대기열과 같은 명령: `names`, `signatures --reference-json <계약 JSON>`, 공개 표본 `public/law_17649223.hwp`로 추출한 뒤 `shapes` → `check-compat-{69c14d6,cdfe8d0}.out` | 두 출력이 한 줄도 다르지 않다(names 통과 31, signatures 통과 30·검사불가 0, shapes 표본 구조 차이 15·비교하지 못한 항목 0). 추출 JSON도 바이트로 같다 |
| H1 548 bench | `docengine bench --corpus h1 --engine docengine --jobs 1 --baseline <rea-hwp 0.2.13 H1 보고서>`, together14의 `compare_bench.py` → `compare-bench.out` | 채점 값 차이 0, 결과 파일 차이 0, 잉크 값 같음. 통과 536·실패 12 그대로 |

bench 결과 파일은 정본 JSON이 아니라 채점용 요약이라 `figures`가 담기지 않는다. 정본 JSON의 변화는 위 첫 두 줄에서 따로 비교했다.

### 정본 JSON 크기와 변환 시간(H1 전체)

| 값 | 69c14d6 | cdfe8d0 | 근거 |
|---|---|---|---|
| 정본 JSON 합계(모델 없음, 546건) | 795,012,983바이트 | 801,773,998바이트(+6,761,015, +0.85%) | `compare-scan-nomodel.out` |
| 그중 big_file(16,384쪽, 그림 16,384개) | | +5,891,185바이트(+4.83%) | 같은 파일, 문서별 증가 상위 |
| 문서별 증가율 | | 중앙값 0%(그림 없는 문서), 최대 48.79%(`oss/hwplib/sample_hwp__basic__그림.hwp`, 그림 4개, +1,389바이트) | 같은 파일 |
| 정본 JSON 합계(모델 있음) | 919,787,860바이트 | 929,421,358바이트(+9,633,498, +1.05%) | `compare-scan-model.out` |
| 변환 시간 합계(모델 없음, 작업자 3) | 512.3초 | 465.6초, 문서별 비 중앙값 0.947 | `compare-scan-nomodel.out` |
| 변환 시간 합계(모델 있음, 작업자 3) | 1,474.7초 | 1,484.4초(+0.65%), 문서별 비 중앙값 1.010 | `compare-scan-model.out` |

`figures`를 뺀 cdfe8d0 정본 합계(795,012,964)가 69c14d6보다 19바이트 작은 것은 `engine_log.timings`의 밀리초 숫자 길이 차이다. 해시 비교는 이 필드를 뺐다. 변환 시간은 두 사본을 같은 시각에 나란히 돌려 기계 부하를 나눠 가졌지만 다른 작업자도 기계를 쓰고 있었다. 모델 없음에서 9% 빨라지고 모델 있음에서 0.65% 느려진 차이는 부하 흔들림보다 작다고 말할 근거가 없어 결론을 내지 않는다. 그림 목록을 모으는 일은 쪽 모델을 한 번 더 순회하고 그림 바이트마다 파일 머리를 한 번 읽는 것이다.

## H1 그림 통계

H1 548건 가운데 변환한 hwp5 546건에서 그림이 있는 문서는 194건, 그림은 18,832개다. big_file 한 문서가 16,384개라 그것을 뺀 545건도 따로 적는다(`stats-nomodel-cdfe8d0.out`, `stats-model-cdfe8d0.out`).

| 값 | 546건 | big_file 뺀 545건 |
|---|---|---|
| 그림 수 | 18,832 | 2,448 |
| `owner_kind` | `picture` 18,558, `table` 222, `text_box` 48, `shape` 4 | `picture` 2,174, `table` 222, `text_box` 48, `shape` 4 |
| `text_box` 비율 | 0.25% | 1.96% |
| `furniture` 참 | 114 | 114 |
| 두 쪽 이상에 그린 그림 | 104 | 104 |
| `ref_count` 2 이상 | 16,957 | 573 |
| media type | jpeg 17,122, png 1,447, gif 263 | |
| 화소 크기를 모르는 그림 | 0 | 0 |
| 사유(모델 없음) | `no_model` 17,915, `small` 772, `covered` 145 | `no_model` 1,531, `small` 772, `covered` 145 |
| 사유(모델 있음) | `read` 17,787, `small` 761, `covered` 145, `empty` 139 | `read` 1,403, `small` 761, `covered` 145, `empty` 139 |
| 읽은 글(모델 있음) | 1,088,770자, 234,181줄 | 122,114자, 21,189줄 |

- 글상자 배경 그림 48개의 사유는 모델 없음에서 `covered` 21, `no_model` 14, `small` 13이고, 모델 있음에서 `covered` 21, `read` 10, `empty` 4, `small` 13이다. 48개 가운데 27개는 덮은 글자가 3 이하다.
- 머리말·꼬리말·바탕쪽 그림 114개는 모델 있음에서 `read` 77, `small` 37이다.
- 그림 목록(문서·`element`)은 모델 유무와 상관없이 같다. 사유는 모델 없음의 `no_model`이 `read` 17,779·`empty` 136으로 바뀌고, 모델 없음에서 `small`이던 11개가 모델 있음에서 `read` 8·`empty` 3이 된다. 처음 그린 쪽에서는 72×24pt보다 작고 뒤 쪽에서 크게 그려진 그림이다. 모델이 없으면 뒤 쪽에서 읽지 못하므로 처음 그린 쪽의 사유가 남는다.
- `table` 소유 그림은 표 칸 배경 그림이다. 처음에 `canonical.md`에 그림·글상자만 적었던 설명을 a5737d7에서 고쳤다.

## 전체 확인

| 검사 | 결과 | 명령·출력 |
|---|---|---|
| (가) 전체 pytest, Python 3.12(말뭉치·LibreOffice·계약 JSON·KaTeX 있음) | 3,310 통과, 실패 0, 건너뜀 0(34분 5초) | together14와 같은 변수, `uv run --python 3.12 pytest -q -rs -p no:cacheprovider` → `pytest-a.out` |
| (나) 전체 pytest(말뭉치 없음) | 2,611 통과, 실패 0, 건너뜀 699(말뭉치 684, LibreOffice 12, 계약 JSON 2, KaTeX 1)(15분 46초) | `REA_HWP_CORPUS=<없는 폴더>`, LibreOffice·계약 JSON·KaTeX 변수 없음 → `pytest-b.out` |
| (다) 뷰어 인수 시험 | 20 통과, 실패 0, 건너뜀 0 | `npm --prefix viewer run test:acceptance` → `viewer-acceptance.out` |
| (다) ruff·format·mypy | ruff 통과, format 379개 파일 그대로, mypy 155개 파일 문제 없음 | `ruff check src tests tools`, `ruff format --check src tests tools`, `mypy src` → `lint.out` |

- 세 검사 모두 a5737d7 작업 폴더에서 돌렸다. (가) 시작 때 `git status`에 변경이 없었고, 도는 동안 이 기록과 CHANGELOG 점수판 줄을 새로 썼다. 코드와 시험 파일은 a5737d7과 같다.
- (나)의 건너뜀은 daemon14 (나)의 685건보다 14건 많다. 늘어난 14건은 새 인수 시험 `test_req_eng_008_hwp_figures.py` 전체이고, 기존 `corpus` 표시로 말뭉치가 없을 때 건너뛴다. 새 건너뛰기 표시는 없다.
- 두 pytest 실행 모두 경고 1건(starlette 시험 클라이언트의 `httpx` 사용 예고)이 있고, 출발 커밋 측정에도 같은 경고가 있었다.

## 범위 밖 영향

- `SCHEMA_VERSION`이 1.1이 되어, 저장해 둔 1.0 정본이나 패키지에 `docengine.api.needs_reprocess`가 참을 돌려준다(스키마 부 판이 뒤처지면 다시 만들기 권고, REQ-VER-009). 서버 `/v1/health`와 패키지 머리의 `schema_version`도 1.1이다. 1.0 정본은 그대로 읽는다.
- `figures`는 다른 형식의 정본과 docparse 호환 계층 출력에 나타나지 않는다. 호환 출력이 그대로인 것은 위 「불변 비교」에서 확인했다.
- 회사 요청의 `picture_layout`·`ocr_furniture_pictures`(머리말 그림 OCR 건너뛰기, `furniture_skipped`)는 다음 노드 범위다. `FigureText.tables`·`headings`는 지금 늘 0이다.

## 확인하지 못한 것

- hwp 파일을 처음부터 만드는 시험 자료는 만들지 못했다. 위 「시험 자료」처럼 손으로 만든 쪽 모델과 공개 말뭉치 hwp로 같은 성질을 확인했다.
- Pillow가 없는 환경(`image` extras 없음)에서 화소 크기가 `null`이 되는 경로는 돌려 보지 않았다. 이 기계의 세 pytest 경로는 모두 extras를 설치한 환경이다.
- macOS와 Windows에서는 돌리지 않았다. 새 코드는 Pillow와 표준 라이브러리만 쓰고 운영체제별 분기가 없다.
- 실제 OCR 모델로 변환 시간 차이를 따로 떼어 재지 않았다. 위 표의 모델 있음 합계 시간뿐이다.
