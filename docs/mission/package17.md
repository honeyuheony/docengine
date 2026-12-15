# mission-12 package17 노드: 패키지 청크 동봉, 항목별 gzip·WebP 축소·바이트 색인

이 문서는 mission-12의 `package17` 노드(출발 커밋 `develop` `79985d7`, 브랜치 `mission/package17`)에서 수행한 `opts17` 검토 지적 정리, tar 항목 인코딩 단일화, 패키지 `chunks.json`·`markdown.md` 동봉과 청크 옵션 3종, 항목별 gzip 압축과 바이트 위치 색인, WebP 그림 축소, `read_package`·`open_package` 검증, 계약 문서 갱신, 그리고 기준 커밋 `512f031` 대비 실제 uvicorn 서버 바이트·헤더 비교 결과를 기록합니다.

## 1. 범위와 배경

호출하는 서비스가 변환 서버(`POST /v1/convert`·`POST /v1/jobs`)를 HTTP로 직접 부를 때 (1) 한 번의 변환 요청으로 뷰 패키지 tar 안에 검색용 청크(`chunks.json`)와 markdown(`markdown.md`)을 함께 받고 청크 옵션을 지정할 수 있어야 하며, (2) 단일 tar 묶음 안에서 항목별 gzip 압축과 큰 그림의 WebP 축소로 전송·저장 크기를 줄이면서도 `complete.json`의 바이트 오프셋 색인(`entries`)과 쪽별 그림 목록(`page_images`)으로 원하는 쪽과 그림만 구간 조회(Range GET)로 꺼낼 수 있어야 합니다.

- **맡은 범위**: 17차 정본 계약 2절(C2-1~C2-7), 인수 조건 A1-1~A1-4·A2-1~A2-4, C0-2 바이트 동일 확인, `opts17` 검토에서 넘어온 사소한 지적 5건 정리.
- **범위 밖**: docengine 기본 뷰어(`viewer/`), 형식별 파싱 엔진 동작, 청크·markdown 규칙(`src/docengine/understand/`), 말뭉치 전체 규모 바이트 비교(`together17` 범위)는 변경하지 않았습니다. 다만 지휘자 승인을 받아 `src/docengine/api.py`, `src/docengine/model/versions.py`, `src/docengine/engines/image/models.py`를 최소 범위로 고쳤습니다(6절 참조).

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C2-1·C2-2 (`package`와 `chunks`·`markdown` 단일 tar 동봉, 청크 옵션 3종, A1-1~A1-4) | 통과 | `src/docengine/server/outputs.py`, `src/docengine/server/__init__.py`, `src/docengine/server/jobs.py`, `tests/acceptance/test_req_srv_038_package_bundle.py`(`512f031`에서 7건 실패 → 현재 7건 통과), `data/bench/package17/run-01/comparison.json`(`passed: 12`, `total: 12`, `all_ok: true`) |
| `c2`: 계약 C2-3~C2-6 (`package_encoding`·`image_format`·`image_max_side`·`image_quality`·`include_index`, A2-1~A2-3, 스트리밍·작업 API 동일 tar 바이트, `open_package` 검증) | 통과 | `src/docengine/package/__init__.py`, `src/docengine/api.py`, `src/docengine/server/outputs.py`, `tests/acceptance/test_req_srv_039_gzip_index.py`(`512f031`에서 20건 실패 → 현재 20건 통과), `tests/acceptance/test_req_srv_040_webp_images.py`(`512f031`에서 27건 실패 → 현재 27건 통과) |
| `c3`: 계약 C0-2·C2-7 (실제 uvicorn 서버 `512f031` 대비 6개 형식 12건 바이트·헤더 일치, 계약 문서 4종) | 통과 | `data/bench/package17/run-01/comparison.json`(`12/12` `ok: true`, `complete_bytes_exact: true`, `complete_header_exact: true`, `tar_len_delta: 0`), `docs/spec/openapi.yaml`, `docs/spec/package.md`, `docs/spec/requirements.yaml`, `docs/api/README.md`, 계약·추적 시험 71건 통과 |
| `check`: 공통 확인 명령 7개 시험 파일 및 정적 검사 | 통과 | `data/bench/package17/check.out`(`93 passed` in `41.07s`), `ruff check`·`ruff format --check`(423 파일)·`mypy src`(162 파일) 오류 0건 |

## 3. 구현 요약

### 3.1 `opts17` 검토 지적 정리

1. **`_model_path` 별칭 제거(`0219814`, `refactor:`)**: `src/docengine/engines/image/ocr.py`의 `_model_path = verify_model_file` 별칭을 삭제하고 `OnnxPageOcr.__init__` 호출 세 곳을 `verify_model_file`로 통일했습니다.
2. **서버 주 프로세스 `onnxruntime` 미적재 및 `ocroff` 사유 로그(`65bc0b3` `refactor:` + `1aa2a73` `fix:`)**: `verify_model_file`과 `ocr_model_tag`를 표준 라이브러리만 쓰는 `src/docengine/engines/image/models.py`로 옮겼습니다. `src/docengine/server/__init__.py`의 `_detect_server_ocr_tag`는 `importlib.util.find_spec`으로 `image` 설치 묶음(`numpy`·`onnxruntime`·`PIL`·`yaml`) 존재 여부만 확인한 뒤 `models.ocr_model_tag`로 세 모델 파일의 SHA-256을 검증하며, 누락·손상 등으로 `ocroff`가 되면 `docengine.server` 경고 로그를 한 줄 남깁니다. `tests/acceptance/test_req_ver_010_signatures.py`에 새 프로세스에서 `onnxruntime`과 `ocr` 모듈이 적재되지 않음과 `ocroff` 경고 로그를 검증하는 시험을 추가했습니다.
3. **판 상수 단일 원천 조회 및 `REQ-VER-010` 시험 보강(`52bbab2` `refactor:` + `b893816` `test:`)**: `src/docengine/model/versions.py`와 `src/docengine/package/__init__.py`가 호출 시점에 `docengine.model.types` 속성(`VIEW_OUTPUT_VERSION`·`SCHEMA_VERSION`·`RESULT_VERSION`)을 읽도록 정리하고 기존 공개 재노출은 유지했습니다. A6-2 시험이 `types.VIEW_OUTPUT_VERSION`을 올렸을 때 `head.json`의 `view_output`과 `view_signature`가 함께 바뀌고 `parse_signature`는 유지됨을 단언하며, `build_package` 시험이 `512f031`에서 `TypeError`가 아닌 `head.json` 서명 키 단언 실패(`AssertionError`)를 내도록 고쳤습니다.
4. **tar 헤더·`complete.json` 바이트 비교 반영**: 다섯째 지적은 4절의 `512f031` 비교 스크립트에서 raw 512바이트 USTAR 헤더와 `complete.json` 원문 바이트 전체를 직접 대조하도록 반영했습니다.

### 3.2 항목 인코딩 단일화 구조 변경(`e239edd`, `refactor:`)

스트리밍 변환(`src/docengine/server/__init__.py`의 `tar_chunks`)과 비동기 작업 API(`src/docengine/server/jobs.py`의 `_execute_job`)가 각자 tar 항목을 만들고 암호화하던 중복을 `src/docengine/server/outputs.py`의 `encode_tar_chunks` 한 곳으로 모았습니다. 동작 변경 없이 공통 확인 명령 93건 통과를 먼저 확인했습니다.

### 3.3 패키지 청크·markdown 동봉과 청크 옵션(C2-1·C2-2, `9cd9464`)

- `src/docengine/server/outputs.py`: `parse_outputs`가 `package`와 `chunks`·`markdown`의 조합(`package,chunks`, `package,markdown`, `package,chunks,markdown`)을 허용합니다. `package_tail_files`와 `package_tail_and_meta`는 끝 파일 차례 `search.json → canonical.json → chunks.json → markdown.md → complete.json`을 지키며 요청하지 않은 파일은 담지 않습니다.
- `chunks.json`은 패키지 JSON 직렬화(`_json`)로 `{"schema_version": CHUNK_SCHEMA_VERSION, "chunks": [...]}`를 쓰고, `markdown.md`는 `outputs=markdown` 응답 본문과 바이트가 같은 UTF-8 글입니다. 두 파일 모두 `complete.json`의 `files` 해시와 `key` 암호화 대상에 포함됩니다.
- `outputs`에 `chunks`가 있을 때만 `chunk_ceiling`(정수 `80`~`10000`, 기본 `1200`), `chunk_context_header`(불리언 `"true"`·`"false"`·`"1"`·`"0"`, 기본 `true`), `chunk_table_format`(`md`·`key_value`, 기본 `md`)을 읽고 검사하며, `chunks`가 없으면 무시합니다. `/v1/convert`와 `/v1/jobs`가 `parse_convert_form` 한 함수를 공유합니다.

### 3.4 항목별 gzip, 바이트 색인, `open_package` 검증(C2-3·C2-5·C2-6, `ca7fa92`)

- `src/docengine/package/__init__.py`: `is_gzip_entry`로 `package_encoding=gzip`일 때 `head.json`·`complete.json`·`error.json`·`images/*`를 뺀 항목을 압축 대상으로 판정합니다. `stream_head`와 `build_package`에 선택 키워드 인자 `package_encoding`을 더했고, 서버가 내보내는 `head.json`에는 늘 `"package_encoding": "<값>"`을 싣습니다(라이브러리 `build_package`는 넘길 때만 포함).
- `src/docengine/server/outputs.py`: `package_tar_chunks`가 `/v1/convert`(조건부 풀·보관·공유·대역 실행 경로 전부)와 `/v1/jobs`의 공통 패키지 조립을 맡습니다. 항목마다 고정 순서(원본 SHA-256 → 대상이면 `gzip.compress(raw, compresslevel=6, mtime=0)` → 키가 있으면 AES-256-GCM 암호화 → USTAR 항목)를 적용하고, 실제 쓴 바이트에서 누적 커서로 페이로드 시작 위치(`offset = cursor + 512`)·길이(`size`)·원본 길이(`raw_size`)·`encoding`·`encrypted`를 추적합니다. `include_index=true`일 때만 `complete.json`에 `entries`(`complete.json` 자신 제외)와 `page_images`(쪽 번호 문자열별 첫 참조 순 중복 제거된 `images/<ref>.<ext>` 목록, 그림 없는 쪽은 `[]`)를 더합니다. 오류 끝 항목 `error.json`은 압축하지 않습니다.
- `src/docengine/package/__init__.py`·`src/docengine/api.py`: `read_package(data, *, key=None)`와 이를 위임 호출하는 `api.open_package(data, key=None)`가 복호화 → `head.json`의 `package_encoding` 기준 gzip 해제 → `complete.json`의 `files` 해시 검증 → `entries`가 있으면 각 항목의 `offset`·`size`·`raw_size`·`encoding`·`encrypted`를 실제 tar 바이트와 대조 검증합니다.

### 3.5 WebP 축소와 그림 이름·`href`(C2-4, `e0232ed`)

- `src/docengine/package/__init__.py`의 `_EXTENSIONS`와 `src/docengine/server/__init__.py`의 `_MEDIA_TYPES`에 `image/webp` ↔ `webp`를 더했습니다.
- `src/docengine/server/outputs.py`: `image_format`(`original`·`webp`, 기본 `original`), `image_max_side`(`256`~`8192`, 기본 `2000`), `image_quality`(`1`~`100`, 기본 `85`)을 `parse_convert_form`에서 검증합니다. `image_format=webp`인데 Pillow나 WebP 인코더가 없으면 변환을 시작하기 전에 `501 MISSING_COMPONENT`로 답합니다.
- `transcode_image_to_webp`는 대상 형식(`image/png`·`image/jpeg`·`image/bmp`·`image/tiff`, 비대상 GIF·SVG·WebP 등은 원본 유지)에 대해 6단계 순서(Pillow 지연 열기 → 6,000만 화소 초과 시 원본 유지 → `ImageOps.exif_transpose` → 긴 변 `image_max_side` 초과 시 LANCZOS 비율 축소 → 알파 있으면 RGBA 없으면 RGB로 품질 `image_quality` WebP 인코딩 → 결과가 원본 이상 바이트이거나 실패 시 원본 유지)를 수행합니다. 변환은 `/v1/convert`의 스레드풀(`run_in_threadpool`)과 `/v1/jobs` 작업자 스레드에서만 돌며 이벤트 루프 스레드에서 실행하지 않습니다. 요청마다 별도 `prepared` 사전에 담아 공유 결과의 `images`를 변조하지 않고 `_result_key`에도 넣지 않습니다. 바꾼 그림은 `images/<원래 ref>.webp`로 담고 쪽 SVG `href`·`page_images`·`files` 해시를 WebP 기준으로 맞추며 정본 안 그림 `ref`는 유지합니다.

### 3.6 계약 문서와 요구사항 추적(C2-7, `5627a1d`·`773560c`)

- `docs/spec/openapi.yaml`, `docs/spec/package.md`(기본 뷰어가 `identity` 패키지만 연다는 제약 포함), `docs/spec/requirements.yaml`(`REQ-SRV-038`·`REQ-SRV-039`·`REQ-SRV-040`), `docs/api/README.md`를 갱신했습니다.
- 사전 승인된 요구사항 추적 기대값 3개 파일(`tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`)은 별도 커밋(`773560c`)으로 247건에서 250건(`POST_REV135_REQUIREMENTS` 11건)으로 올렸습니다.

## 4. `512f031` 대비 실제 uvicorn 서버 바이트·헤더 비교

### 4.1 비교 스크립트와 실행 명령

비교 스크립트는 worktree의 `data/bench/package17/compare_512f031.py`에 두었습니다(git 추적 제외 경로). 기준 커밋 `512f031` 사본을 `data/bench/package17/base-512f031`에 풀어 두고, 두 판의 실제 uvicorn 서버를 포트 `18171`에서 차례로 띄워 공개 말뭉치 6개 형식 12건에 새 필드 없이 `outputs=package`를 요청했습니다.

비교 항목은 (1) `head.json`·`complete.json`을 뺀 모든 항목의 **페이로드 바이트, 512바이트 USTAR 헤더, 512바이트 패딩 완전 일치**, (2) `head.json`에서 C0-2 예외 3개 키(`parse_signature`·`view_signature`·`package_encoding`)만 뺀 직렬화 바이트가 `512f031`의 `head.json`과 완전 일치하고 USTAR 헤더가 규격과 일치하며 서명이 `/v1/health`와 일치, (3) `complete.json` 원문 바이트에서 `head.json` SHA-256 64자리만 치환했을 때 **원문 바이트와 512바이트 USTAR 헤더가 모두 완전 일치**, (4) 1024바이트 끝 블록과 전체 tar 길이 차이 일치, (5) `api.open_package()` 무결성 통과입니다.

```bash
# 1) 기준 커밋 512f031 사본 추출(pyproject.toml 포함)
mkdir -p data/bench/package17/base-512f031 data/tmp
git archive 512f031 | tar -x -C data/bench/package17/base-512f031

# 2) 실제 uvicorn 서버 바이트·헤더 비교 실행(포트 18171)
TMPDIR="$PWD/data/tmp" \
DOCENGINE_OCR_MODEL_DIR="$PWD/data/models/ocr" \
DOCENGINE_SOFFICE_COMMAND='docker run --rm --network none --user {uid}:{gid} -e HOME={workdir} -v {workdir}:{workdir} docengine-lo:26.2.6 timeout -k 5 {timeout} soffice' \
uv run --python 3.12 python data/bench/package17/compare_512f031.py \
  --port 18171 \
  --base-src data/bench/package17/base-512f031/src \
  --out data/bench/package17/run-01
```

### 4.2 비교 결과(12/12 완전 일치)

근거 파일: `data/bench/package17/run-01/comparison.json`(`port: 18171`, `total: 12`, `passed: 12`, `all_ok: true`).
서버 `/v1/health` 서명(`head_health`): `parse_signature = "s1.1:dm1:ocra4319856+92f0b778"`, `view_signature = "pm1:vo1"`.
참고로 `HwpxEngine`(`src/docengine/engines/hwpx/engine.py`)은 조판 엔진이 없어 모든 `hwpx` 문서가 `page_count = 0`(`flow.html`)을 냅니다. 그림과 표가 든 두 `hwpx` 표본(`shapepict-scaled.hwpx`, `sample-5017.hwpx`)으로 흐름 보기 경로를 비교했고, 나머지 5개 형식 10건은 모두 쪽 SVG(`page_count >= 1`) 경로를 거쳤습니다.

| 형식 | 공개 말뭉치 표본(`sample`) | 쪽 수(`page_count`) | 항목 수(`member_count`) | tar 크기 차(`tar_len_delta`) | 항목·헤더 차이(`diff_non_meta_*`) | `complete.json` 바이트·헤더 일치 | `head.json` 추가 키(`head_extra_keys`) | 판정(`ok`) |
|---|---|---:|---:|---:|---|---|---|---|
| hwp | `data/hwp-corpus/oss/rhwp/143E433F503322BD33.hwp` | 1 | 10 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| hwp | `data/hwp-corpus/oss/rhwp/156636617_240617 2024년 5월 월간 수출입 현황(확정치).hwp` | 19 | 52 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| hwpx | `data/hwp-corpus/_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/shapepict-scaled.hwpx` | 0 | 5 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| hwpx | `data/hwp-corpus/_clones/hwpjs/legacy/rust/crates/hwp-core/tests/fixtures/sample-5017.hwpx` | 0 | 5 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| pdf | `data/odl-bench/pdfs/01030000000001.pdf` | 1 | 6 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| pdf | `data/odl-bench/pdfs/01030000000002.pdf` | 1 | 6 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| docx | `data/docx-sample/lo-timing-20261101/govuk__02_Industrial_5G_Testbeds_and_Trials_-_Manufacturing_and_Logistics_-_Application_Form.docx` | 13 | 31 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| docx | `data/docx-sample/lo-timing-20261101/govuk__20260501_Final_Customs_Tariff_Quotas_Reference_Document__v4.5.docx` | 35 | 74 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| xlsx | `data/xlsx-judge/poi/test-data/spreadsheet/49156.xlsx` | 2 | 8 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| xlsx | `data/xlsx-judge/poi/test-data/spreadsheet/56644.xlsx` | 7 | 18 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| pptx | `data/pptx-sample/lo-core/ShapePlusImage.pptx` | 1 | 7 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |
| pptx | `data/pptx-sample/lo-core/bnc584721_1_2.pptx` | 1 | 6 | 0B | `[]` / `[]` | `true` / `true` | `package_encoding`, `parse_signature`, `view_signature` | 일치 |

12건 모두 `names_match: true`, `head_matches_without_c02: true`, `sigs_match_health: true`, `head_header_exact: true`, `head_sha_valid: true`, `complete_bytes_exact: true`, `complete_header_exact: true`, `trailer_exact: true`, `tar_len_delta_exact: true`였습니다.

## 5. 시험과 정적 검사 결과

- **새·보강 인수 시험 RED(`512f031` 사본) → GREEN(현재 브랜치)**:
  - `tests/acceptance/test_req_ver_010_signatures.py`: `512f031`에서 6건 모두 `AssertionError` 실패 → 현재 6건 통과(서버 주 프로세스 `onnxruntime` 미적재, `ocroff` 경고 로그, `types.VIEW_OUTPUT_VERSION` 연동, `build_package` 단언 RED 포함).
  - `tests/acceptance/test_req_srv_038_package_bundle.py`: `512f031`에서 7건 실패 → 현재 7건 통과(A1-1 hwp·pdf·docx, A1-2, A1-3, 청크 옵션 3종 검증·미요청 시 무시, 보관 결과 공유 분리).
  - `tests/acceptance/test_req_srv_039_gzip_index.py`: `512f031`에서 20건 실패 → 현재 20건 통과(C2-3, C2-5, C2-6, A2-1·A2-2, 스트리밍·작업 API·보관 경로 tar 바이트 완전 일치, `error.json` 비압축, `open_package` 위변조 거부).
  - `tests/acceptance/test_req_srv_040_webp_images.py`: `512f031`에서 27건 실패 → 현재 27건 통과(C2-4, A2-3 4,000×3,000 PNG 및 공개 hwp 2,525×1,026 PNG, A2-1 4옵션 동시 조합, 6,000만 화소 초과 디코딩 미수행, EXIF 회전 선반영, RGBA·RGB 보존, 크기 증가·손상·GIF·SVG·WebP 원본 유지, Pillow 미설치 `501`, 이벤트 루프 스레드 미실행).
- **공통 확인 명령(`check`)**: `data/bench/package17/check.out` — 7개 시험 파일 `93 passed in 41.07s`.
- **계약·문서·추적 시험**: `test_req_srv_020_server.py`·`test_req_srv_036_logging.py`·`test_req_api_001_public_api.py` 43건 통과, `test_trace_requirements.py`·`test_req_qa_001_tooling.py` 28건 통과(건너뜀 0건), `test_req_mod_002_canonical_input.py` 24건 통과.
- **정적 검사**: `ruff check src tests tools` 통과, `ruff format --check src tests tools` 423개 파일 통과, `mypy src` 162개 파일 오류 0건.
- **전체 pytest(`tests`)**: `data/bench/package17/pytest-full.out`(35분 16초)에서 `3627 passed, 22 skipped, 4 failed, 16 errors`.
  - 실패 4건(`tests/bench/test_perf.py::test_perf_command_writes_all_eight_thresholds`의 TH-51 뷰어 `unmeasured`, `tests/unit/test_review_server.py` 3건)과 오류 16건(`tests/unit/test_review_browser.py` 16건)은 모두 worktree에 gitignore 대상인 `viewer/dist` 빌드가 없어 발생한 것으로, 이번 변경과 무관합니다.

## 6. 범위 밖 영향과 바뀐 기존 기대값

- **지휘자 승인을 받아 수정한 범위 밖 파일 3곳**:
  - `src/docengine/api.py`: `open_package(data, key=None)`가 `key`가 있을 때도 `package.read_package(data, key=key)`로 위임해 복호화·gzip 해제·해시·`entries` 색인 검증을 수행하도록 변경했습니다(`ca7fa92`).
  - `src/docengine/model/versions.py`: `parse_signature`·`view_signature`가 `docengine.model.types` 속성에서 판 상수를 읽도록 구조 변경했습니다(`52bbab2`).
  - `src/docengine/engines/image/models.py`: `verify_model_file`·`ocr_model_tag`를 표준 라이브러리만 쓰는 `models.py`로 옮겨 서버 주 프로세스가 `onnxruntime`을 적재하지 않고 검증하도록 정리했습니다(`65bc0b3`).
- **바뀐 기존 시험 기대값(지휘자 승인 항목)**:
  - `tests/acceptance/test_req_srv_020_server.py`: `test_req_srv_022_package_with_understanding_output_is_missing_component`를 `test_req_srv_022_package_with_understanding_output_bundles_markdown`으로 고쳐 `outputs="package,markdown"`이 `200 application/x-tar`와 `markdown.md`를 반환함을 단언하도록 바꿨습니다(`9cd9464`).
  - `tests/acceptance/test_req_srv_020_server.py` 358행(`test_req_api_043_openapi_document_matches_routes_and_health_shape`): OpenAPI `Error` 스키마 대조용 오류 응답 호출을 `outputs="package,markdown"`에서 `outputs="unknown"`(`415 UNSUPPORTED_FORMAT`)으로 바꿨습니다(`9cd9464`).
  - `tests/acceptance/test_req_mod_002_canonical_input.py`: `RAW_INPUTS`에 새 공개 패키지 인자 5건(`stream_head.package_encoding`, `build_package.package_encoding`, `is_gzip_entry.name`, `is_gzip_entry.package_encoding`, `read_package.key`)을 등록했습니다(`ca7fa92`).
  - `tests/acceptance/test_req_ver_010_signatures.py`: `opts17` 검토 지적 2·3·4건에 맞춰 `image` extras 부재 모의 대상을 `onnxruntime`으로 바꾸고 A6-2와 `build_package` RED 단언을 보강했습니다(`1aa2a73`·`b893816`).
- **사전 승인된 요구사항 수 기대값 변경(별도 커밋 `773560c`)**:
  - `tools/trace_requirements.py`: `EXPECTED_REQUIREMENT_COUNT` 247 → 250, `POST_REV135_REQUIREMENTS`에 `REQ-SRV-038`~`040` 추가.
  - `tests/unit/test_trace_requirements.py`: 요구사항 수 247 → 250, 정의서 대조 추가 항목 8개 → 11개.
  - `tests/acceptance/test_req_qa_001_tooling.py`: 요구사항 수 247 → 250.
- **바뀐 오류 동작(`79985d7` 대비, `fix17` 후속 정리)**:
  - 정상 패키지에서 `read_package`·`open_package`의 결과는 `79985d7`과 같고, 아래 비정상 입력 다섯 가지는 모두 `ParseError(ErrorCode.PACKAGE_CORRUPT)`로 통일했습니다(`tests/acceptance/test_req_srv_039_gzip_index.py::test_req_srv_039_read_package_and_open_package_reject_corrupt_inputs_as_package_corrupt`에서 검증, `79985d7` 사본에서 해당 경우들이 각각 예전 예외·통과로 재현됨을 확인):
    1. `complete.json`이 JSON이 아닌 경우: `json.JSONDecodeError` → `PACKAGE_CORRUPT`
    2. `complete.json`에 `files` 키가 없는 경우: `KeyError` → `PACKAGE_CORRUPT`
    3. tar 안에 같은 이름의 항목이 겹치는 경우: 통과 → `PACKAGE_CORRUPT`
    4. `head.json`이 JSON이 아닌 경우: 통과 → `PACKAGE_CORRUPT`
    5. `open_package(data, key=...)`에 tar가 아닌 입력을 넘긴 경우: `tarfile.ReadError` → `PACKAGE_CORRUPT` (`key` 없는 `read_package`·`open_package`도 동일하게 `PACKAGE_CORRUPT`)
  - 같은 `fix17` 후속 정리에서 `package17` 검토 지적 나머지 세 건도 반영했습니다: (1) `transcode_image_to_webp`에 프로세스 전역 `WEBP_MAX_CONCURRENT = 2`(`threading.BoundedSemaphore`)를 두고 `docs/api/README.md`에 주 프로세스 WebP 변환 실행 위치·한 장 최대 약 830MB(검토 측정)·동시 상한을 명시, (2) `_INT_PATTERN`을 부호 없는 ASCII 10진수(`[0-9]+`, 앞자리 0은 `/v1/render`의 `page`와 같이 허용)로 좁혀 유니코드 숫자와 `+300` 거절, (3) `package_encoding`·`include_index`·`image_*`와 Pillow `501` 검사를 `outputs`에 `package`가 있을 때만 수행하도록 통일(`docs/spec/openapi.yaml`·`docs/api/README.md` 반영).

## 7. 확인하지 못한 것

- 평가 말뭉치 전체 규모에 대한 `512f031` 대비 바이트 비교는 `together17` 노드의 범위이므로 이 노드에서는 실행하지 못했습니다(6개 형식 각 2건, 총 12건만 비교).
- worktree에서 `viewer`를 빌드(`npm ci && npm run build`)하지 않아 `viewer/dist`가 필요한 시험 20건(`test_perf.py` TH-51 1건, `test_review_server.py` 3건, `test_review_browser.py` 16건)은 실행하지 못했습니다.
- `HwpxEngine`에는 조판 엔진이 없어 쪽이 있는 `hwpx` 문서의 쪽 SVG 경로 비교는 수행할 수 없었습니다(쪽 SVG 비교는 hwp·pdf·docx·xlsx·pptx 10건으로 확인).
