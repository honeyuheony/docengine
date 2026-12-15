# mission-12 opts17 노드: 서버 OCR 옵션 폼 필드와 파싱·뷰 두 서명

이 문서는 mission-12의 `opts17` 노드(출발 커밋 `512f031`, 브랜치 `mission/opts17`)에서 수행한 서버 OCR 요청 옵션 전달, 결과 공유 키 분리, 파싱·뷰 두 서명(`parse_signature`·`view_signature`) 도입, 판 올리기 점검 규칙과 계약 문서 갱신, 그리고 `512f031` 대비 실제 uvicorn 서버 패키지 바이트 비교 결과를 기록한다.

## 1. 범위와 배경

호출하는 서비스가 변환 서버를 HTTP로 직접 부를 때 (1) 문서 안 그림 OCR 여부, 머리말·꼬리말 그림 OCR 생략, 그림 OCR 줄 구조화 여부를 요청마다 지정하고, (2) 스키마·문서 모델·쪽 모델·뷰 출력 판과 OCR 모델·옵션 조합이 바뀔 때 파싱 산출물과 뷰 패키지 가운데 무엇을 다시 만들어야 하는지 한 쌍의 서명으로 판정할 수 있어야 한다.

- **맡은 범위**: 17차 정본 계약 1절(C1-1~C1-6)과 인수 조건 A3-1~A3-3, A6-1~A6-3.
- **범위 밖**: 계약 2절(패키지 청크·markdown 동봉, 항목별 gzip, WebP 축소, 바이트 위치 색인, `head.json`의 `package_encoding`)은 다음 노드 `package17`의 범위이므로 이 노드에서 변경하지 않았다. 엔진의 파싱 동작과 정본 출력도 바꾸지 않았다.

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C1-1·C1-2 (`ocr_images`·`ocr_furniture_pictures`·`picture_layout` 전달, 결과 공유 키, A3-1~A3-3) | 통과 | `src/docengine/server/outputs.py`, `src/docengine/server/__init__.py`, `src/docengine/server/jobs.py`, `tests/acceptance/test_req_srv_037_ocr_options.py` (`512f031`에서 14건 실패, 현재 14건 통과) |
| `c2`: 계약 C1-3·C1-4 (`/v1/health`·`head.json`의 `parse_signature`·`view_signature`, A6-1~A6-3, `512f031` 대비 6개 형식 12건 바이트 비교) | 통과 | `src/docengine/model/versions.py`, `src/docengine/engines/image/ocr.py`, `src/docengine/package/__init__.py`, `tests/acceptance/test_req_ver_010_signatures.py` (`512f031`에서 5건 실패, 현재 5건 통과), `data/bench/opts17/run-01/comparison.json` (`passed: 12`, `total: 12`, `all_ok: true`) |
| `c3`: 계약 C1-5·C1-6 (`docs/ops/README.md` 판 올리기 점검 규칙, `openapi.yaml`·`package.md`·`requirements.yaml`·`docs/api/README.md`, 기존 계약·문서 대조 시험) | 통과 | `docs/ops/README.md`, `docs/spec/openapi.yaml`, `docs/spec/package.md`, `docs/spec/requirements.yaml`, `docs/api/README.md`, `test_req_srv_020_server.py`·`test_req_srv_036_logging.py`·`test_req_api_001_public_api.py` 43건 통과, `test_trace_requirements.py`·`test_req_qa_001_tooling.py` 28건 통과 |
| `check`: 공통 확인 명령 7개 시험 파일 | 통과 | 아래 5절 확인 명령 결과(93건 통과) |

## 3. 구현 요약

### 3.1 폼 해석 통합(구조 변경)

`POST /v1/convert`와 `POST /v1/jobs`가 중복으로 갖고 있던 폼 검증·추출 코드를 `src/docengine/server/outputs.py`의 `ConvertForm`과 `parse_convert_form` 한 함수로 모았다. 동작 변경 없이 구조 변경만 먼저 커밋(`69f6ccf`)하고 공통 확인 명령 93건 통과를 확인했다.

### 3.2 OCR 옵션 폼 필드 전달과 결과 공유 키(C1-1·C1-2)

- `src/docengine/server/outputs.py`: `parse_bool_field`를 추가해 선택 불리언 필드 `ocr_images`(기본 `True`), `ocr_furniture_pictures`(기본 `True`), `picture_layout`(기본 `False`)을 해석한다. 값은 `"true"`·`"false"`·`"1"`·`"0"`만 허용하며, 그 밖의 문자열(예: `"maybe"`, `""`, `"True"`)은 `BadField`를 올려 `400`(`{"error": "BAD_REQUEST", "message": ...}`)으로 응답한다.
- `src/docengine/server/__init__.py`·`src/docengine/server/jobs.py`: `/v1/convert`와 `/v1/jobs` 모두 세 옵션을 `EngineOptions`로 넘긴다. `src/docengine/server/readiness.py`의 준비 점검 변환은 기본값 그대로 두었다.
- `_result_key`(`src/docengine/server/__init__.py`): HMAC 입력 재료에 `(ocr_images, ocr_furniture_pictures, picture_layout)`를 더해, 같은 문서라도 옵션이 다른 동시·보관 요청이 결과를 나눠 쓰지 않게 했다.

### 3.3 파싱·뷰 서명 함수와 `health`·`head.json` 반영(C1-3·C1-4)

- `src/docengine/model/versions.py`: `parse_signature(*, ocr_tag, ocr_images=True, ocr_furniture_pictures=True, picture_layout=False)`와 `view_signature()`를 추가했다. 새 판 상수는 만들지 않았다.
  - `parse_signature`: `s{SCHEMA_VERSION}:dm{RESULT_VERSION.document_model}:ocr{표지}` 형식이며, `ocr_tag`가 `None`이거나 `ocr_images`가 거짓이면 표지가 `off`다. 표지가 `off`가 아닐 때만 `ocr_furniture_pictures`가 거짓이면 `:nofurn`, 이어서 `picture_layout`이 참이면 `:playout`을 붙인다. 기본값과 모델이 있을 때의 예시는 `s1.1:dm1:ocra4319856+92f0b778`이고, 모델이 없으면 `s1.1:dm1:ocroff`다.
  - `view_signature`: `pm{RESULT_VERSION.page_model}:vo{VIEW_OUTPUT_VERSION}` 형식이며, 기본값은 `pm1:vo1`이다.
- `src/docengine/engines/image/ocr.py`: 기존 모델 파일 존재·SHA-256 검증 코드를 `verify_model_file`로 공개하고, `OCR_MODELS` 세 파일을 모두 검증해 `f"{검출[:8]}+{인식[:8]}"` 표지를 돌려주는 `ocr_model_tag`를 추가했다.
- `src/docengine/server/__init__.py`·`src/docengine/server/jobs.py`: 앱 생성 시(`create_app`) `DOCENGINE_OCR_MODEL_DIR`, `image` 추가 묶음 import 가능 여부, 세 OCR 모델 파일 SHA-256을 한 번 검증해 서버 표지를 정한다. `GET /v1/health`와 서버가 내보내는 모든 패키지(`/v1/convert`·`/v1/jobs`)의 `head.json`에 두 서명을 싣는다.
- `src/docengine/package/__init__.py`: `stream_head`와 `build_package`에 선택 키워드 인자 `parse_signature`·`view_signature`를 더했다. 라이브러리 `build_package`를 인자 없이 부르면 기존과 똑같이 `head.json`에 두 키가 들어가지 않는다.

### 3.4 판 올리기 점검 규칙과 계약 문서(C1-5·C1-6)

- `docs/ops/README.md` 7.2절에 릴리스 전 판 올리기 점검 규칙 표를 추가했다. `document_model`(청크 규칙만 바뀌어도 올림), `page_model`, `VIEW_OUTPUT_VERSION`, `SCHEMA_VERSION` 네 가지 변경마다 바뀌는 서명과 호출하는 서비스의 재처리 대상을 한 줄씩 적었다.
- `docs/spec/openapi.yaml`, `docs/spec/package.md`, `docs/spec/requirements.yaml`(`REQ-SRV-037`, `REQ-VER-010`), `docs/api/README.md`에 세 폼 필드와 `parse_signature`·`view_signature`를 반영했다.
- 요구사항 수 기대값을 세는 세 파일(`tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`)은 별도 커밋(`bdef5e2`)으로 245건에서 247건(rev135 이후 추가 8건)으로 올렸다.

## 4. `512f031` 대비 실제 uvicorn 서버 바이트 비교

### 4.1 비교 스크립트와 실행 방법

비교 스크립트는 worktree의 `data/bench/opts17/compare_512f031.py`에 두었다(저장소 git 추적 제외 경로). 기준 커밋 `512f031`의 소스 사본을 `git archive 512f031`로 `data/bench/opts17/base-512f031`에 풀어 두고, 두 버전의 실제 uvicorn 서버를 포트 `18170`에서 차례로 띄워 공개 말뭉치 6개 형식 12건을 새 필드 없이 `outputs=package`로 요청한다. 각 응답 tar를 풀어 (1) `head.json`·`complete.json`을 제외한 모든 항목의 바이트 완전 일치, (2) `head.json`에서 `parse_signature`·`view_signature` 두 키만 빼고 직렬화한 바이트가 `512f031`의 `head.json`과 일치, (3) 두 서명이 `/v1/health`와 일치, (4) `complete.json`에서 `files["head.json"]` 해시만 새 `head.json`의 SHA-256으로 바뀌고 나머지 모든 필드가 일치하는지 검증한다.

```bash
# 1) 기준 커밋 512f031 사본 추출(pyproject.toml 포함)
mkdir -p data/bench/opts17/base-512f031 data/tmp
git archive 512f031 | tar -x -C data/bench/opts17/base-512f031

# 2) 실제 uvicorn 서버 바이트 비교 실행(오피스 쪽 보기용 LibreOffice 명령·OCR 모델 폴더 포함)
TMPDIR="$PWD/data/tmp" \
DOCENGINE_OCR_MODEL_DIR="$PWD/data/models/ocr" \
DOCENGINE_SOFFICE_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' \
uv run --python 3.12 python data/bench/opts17/compare_512f031.py \
  --port 18170 \
  --out data/bench/opts17/run-01
```

### 4.2 비교 결과(12/12 일치)

근거 파일: `data/bench/opts17/run-01/comparison.json`(`all_ok: true`, `passed: 12`, `total: 12`, `port: 18170`).
서버 `/v1/health` 서명(`head_health`): `parse_signature = "s1.1:dm1:ocra4319856+92f0b778"`, `view_signature = "pm1:vo1"`.

| 형식 | 공개 말뭉치 표본(`sample`) | 쪽 수(`page_count`) | 항목 수(`member_count`) | 흐름 보기(`has_flow_html`) | `head.json`·`complete.json` 외 차이(`diff_non_meta`) | `head.json` 추가 키(`head_extra_keys`) | 판정(`ok`) |
|---|---|---:|---:|---|---|---|---|
| hwp | `data/hwp-corpus/oss/rhwp/143E433F503322BD33.hwp` | 1 | 10 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| hwp | `data/hwp-corpus/oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp` | 19 | 52 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| hwpx | `data/hwp-corpus/_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/aligns.hwpx` | 0 | 5 | `true` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| hwpx | `data/hwp-corpus/_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/borderfill.hwpx` | 0 | 5 | `true` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| pdf | `data/odl-bench/pdfs/01030000000001.pdf` | 1 | 6 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| pdf | `data/odl-bench/pdfs/01030000000002.pdf` | 1 | 6 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| docx | `data/docx-sample/lo-timing-20261101/govuk__02_Industrial_5G_Testbeds_and_Trials_-_Manufacturing_and_Logistics_-_Application_Form.docx` | 13 | 31 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| docx | `data/docx-sample/lo-timing-20261101/govuk__20260501_Final_Customs_Tariff_Quotas_Reference_Document__v4.5.docx` | 35 | 74 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| xlsx | `data/xlsx-judge/poi/test-data/spreadsheet/49156.xlsx` | 2 | 8 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| xlsx | `data/xlsx-judge/poi/test-data/spreadsheet/56644.xlsx` | 7 | 18 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| pptx | `data/pptx-sample/lo-core/ShapePlusImage.pptx` | 1 | 7 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |
| pptx | `data/pptx-sample/lo-core/bnc584721_1_2.pptx` | 1 | 6 | `false` | `[]` (0건) | `parse_signature`, `view_signature` | 일치 |

12건 모두 `head_matches_without_sigs: true`, `sigs_match_health: true`, `head_sha_valid: true`, `complete_matches_without_head_sha: true`였다.

## 5. 시험과 정적 검사 결과

- **새 인수 시험 RED(`512f031` 사본) → GREEN(현재 브랜치)**:
  - `tests/acceptance/test_req_srv_037_ocr_options.py` (A3-1·A3-2·A3-3, `/v1/convert`·`/v1/jobs` 옵션 전달과 결과 공유 키): `512f031`에서 14건 실패, 현재 14건 통과.
  - `tests/acceptance/test_req_ver_010_signatures.py` (C1-3·C1-4, A6-1~A6-3, `build_package` 하위 호환): `512f031`에서 5건 실패, 현재 5건 통과.
- **공통 확인 명령(`check`)**: 7개 시험 파일 93건 통과.
- **계약·문서 대조 및 추적 시험**: `test_req_srv_020_server.py`, `test_req_srv_036_logging.py`, `test_req_api_001_public_api.py` 43건 통과; `test_trace_requirements.py`, `test_req_qa_001_tooling.py` 28건 통과.
- **정적 검사**: `ruff check src tests tools` 통과, `ruff format --check src tests tools` 420개 파일 통과, `mypy src` 162개 파일 오류 0건.
- **전체 pytest(`tests`)**: `uv run --python 3.12 pytest -q -p no:cacheprovider tests`(`data/bench/opts17/pytest-full.out`, 34분 40초)에서 `3571 passed, 22 skipped, 5 failed, 16 errors`.
  - 실패 1건(`tests/acceptance/test_req_mod_002_canonical_input.py::test_req_mod_002_public_function_inputs_are_canonical_types[package/__init__.py]`)은 `stream_head`·`build_package`에 `head.json` 서명용 선택 문자열 인자 4개(`parse_signature`, `view_signature`)를 추가한 데 따른 `RAW_INPUTS` 미등록이었다. `RAW_INPUTS`에 4항목을 등록한 뒤(커밋 `ef6a6c9`) `tests/acceptance/test_req_mod_002_canonical_input.py` 24건 전부 통과를 확인했다.
  - 나머지 4 failed(`tests/bench/test_perf.py::test_perf_command_writes_all_eight_thresholds`의 TH-51 뷰어 `unmeasured`, `tests/unit/test_review_server.py` 3건)와 16 errors(`tests/unit/test_review_browser.py` 16건)는 worktree에 gitignore 대상인 `viewer/dist` 빌드가 없어 발생한 것으로, 이번 변경과 무관하다.

## 6. 범위 밖 영향과 바뀐 기존 기대값

- **기존 시험의 `head.json` 관련 기대값 변경(1개 파일, 커밋 `ef6a6c9`)**:
  - `tests/acceptance/test_req_mod_002_canonical_input.py`: `head.json` 새 서명 키를 전달하기 위해 `stream_head`·`build_package`에 추가한 선택 키워드 인자 `parse_signature`·`view_signature` 4항목을 `RAW_INPUTS` 허용 목록에 등록했다.
  - 그 밖의 기존 시험에서는 `head.json` 키 집합 변경으로 수정이 필요한 기대값이 없었다.
- **요구사항 수 기대값 변경(사전 승인 3개 파일, 별도 커밋 `bdef5e2`)**:
  - `tools/trace_requirements.py`: `EXPECTED_REQUIREMENT_COUNT` 245 → 247, `POST_REV135_REQUIREMENTS`에 `REQ-SRV-037`·`REQ-VER-010` 추가.
  - `tests/unit/test_trace_requirements.py`: 요구사항 수 245 → 247, 중복·정의서 대조 기대값(6개 → 8개) 갱신.
  - `tests/acceptance/test_req_qa_001_tooling.py`: 요구사항 수 245 → 247.
- **라이브러리 호출자 영향**: `build_package`의 `parse_signature`·`view_signature`는 선택 키워드 인자이며 생략 시 기존과 바이트가 같다. `readiness.py`의 준비 점검 변환은 변경하지 않았다.

## 7. 확인하지 못한 것

- 평가 말뭉치 전체 규모에 대한 `512f031` 대비 바이트 비교는 `together17` 노드의 범위이므로 이 노드에서는 6개 형식 각 2건(총 12건)만 비교했다.
- worktree에서 `viewer`를 빌드(`npm ci && npm run build`)하지 않아 `viewer/dist`가 필요한 시험 20건(`test_perf.py` TH-51 1건, `test_review_server.py` 3건, `test_review_browser.py` 16건)의 통과는 이 worktree에서 확인하지 못했다.
- `package_encoding` 및 계약 2절 항목은 `package17` 노드의 범위이므로 확인 대상에 포함하지 않았다.
