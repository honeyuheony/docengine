# docengine 공개 API

`docengine.api`는 공개 함수 17개를 둔다(REQ-API-001). 모든 함수는 타입 힌트를 가지고 패키지는 `py.typed`를 포함한다. 처리에 실패하면 오류 코드(`docengine.errors.ErrorCode`)를 가진 `ParseError`를 올린다. 아래 예제는 시험(`tests/acceptance/test_req_api_001_public_api.py`)이 실행한다. 예제의 `CORPUS`는 시험이 넣어 주는 rea-hwp 말뭉치 폴더다.

| 함수 | 하는 일 |
|---|---|
| `detect(data, filename)` | 파일 서명으로 형식 판별 |
| `parse(source, filename, password, options, images)` | 경로나 바이트를 정본으로. `images`를 주면 그림 바이트를 채운다 |
| `load(path)`, `to_json(canonical)` | 정본 JSON 읽기·쓰기 |
| `render_page(canonical, page, format, images)` | 쪽 SVG(`svg`) 또는 글 층을 얹은 쪽 HTML(`html`) |
| `build_package(canonical, images)`, `open_package(data, key)` | 뷰 패키지 만들기, 읽고 검증하기(키를 주면 복호화하고 `package_encoding=gzip` 해제·`entries` 색인·해시 검증) |
| `locate`, `hit_test`, `find_text`, `locate_cell` | 연결 조회 |
| `needs_reprocess(canonical)` | 스키마·결과 판이 지금 판보다 뒤처졌으면 True. 더 새 판의 정본은 False(`docengine.model.versions.needs_reprocess`와 같은 판정) |
| `to_markdown(canonical, **options)` | 공통 규격 markdown([docs/spec/markdown.md](../spec/markdown.md)). 선택지 `furniture`·`anchors`·`comments`·`table_style`·`forms`·`describe_picture` |
| `chunk(canonical, **options)` | 검색용 청크 목록([docs/spec/chunk.md](../spec/chunk.md)). 선택지 `ceiling`·`context_header`·`table_format`·`source_name` |
| `export_docling(canonical)` | DoclingDocument 모양 dict |
| `render_sheet(canonical, sheet)` | 시트 하나를 HTML 표로 |
| `render_thumbnail(canonical, page, width, rasterize)` | 쪽 썸네일 PNG. 래스터 함수 `rasterize(SVG, 폭)`를 주지 않으면 `MISSING_COMPONENT` |

## 정본 만들기와 저장

```python
from docengine import api

canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp")
assert canonical.metadata.format.value == "hwp5"
text = api.to_json(canonical)
assert api.needs_reprocess(canonical) is False
```

`options`는 `docengine.engines.EngineOptions`다. 그림 OCR을 다루는 선택지는 다음 셋이고, 명령줄은 기본값으로만 변환하며 변환 서버(`/v1/convert`·`/v1/jobs`)는 폼 필드로 받아 넘긴다.

| 선택지 | 기본값 | 뜻 |
|---|---|---|
| `ocr_images` | 참 | hwp5·PDF 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다. PDF는 그림 속 표(그은 선 표, 그림 넓이의 절반 이상을 차지하는 선 없는 표)도 찾아 그림 요소의 자식 표로 둔다 |
| `picture_layout` | 거짓 | hwp5 그림 OCR 줄을 제목·문단·표로 나눈다(`docs/spec/canonical.md` 「그림 OCR 선택지」) |
| `ocr_furniture_pictures` | 참 | 거짓이면 hwp5 머리말·꼬리말 그림을 OCR하지 않고 그림 목록에 `furniture_skipped`로 남긴다 |

## 쪽 보기와 연결 조회

```python
from docengine import api

canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp")
svg = api.render_page(canonical, 1, "svg")
assert svg.startswith("<svg")
spans = api.find_text(canonical, "연금")
element_id, start, end = spans[0]
boxes = api.locate(canonical, element_id, start, end)
assert boxes and boxes[0][0] >= 1
```

## 뷰 패키지

```python
import io

from docengine import api
from docengine.package import write_tar

images = {}
canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp", images=images)
buffer = io.BytesIO()
write_tar(api.build_package(canonical, images), buffer)
files = dict(api.open_package(buffer.getvalue()))
assert "head.json" in files and "complete.json" in files
```

## 명령줄

- `docengine fetch-ocr-models <폴더>`: 이미지와 hwp 그림 속 글을 읽는 OCR 모델 파일 세 개(PP-OCRv5 검출·한국어 인식 ONNX와 인식 문자 사전 `inference.yml`)를 `src/docengine/engines/image/models.py`에 고정한 URL(PaddlePaddle 공식 허깅페이스 저장소, revision은 커밋 해시)에서 받아 고정한 SHA-256과 대조한다. 폴더가 없으면 만들고, 해시가 이미 맞는 파일은 다시 받지 않는다. 받은 파일의 해시가 다르거나, 받는 중 연결이 끊기거나, 폴더를 만들거나 파일을 쓰지 못하면 받다 만 파일을 남기지 않고 종료 코드 1로 끝난다. 표준 오류에는 무엇이 일어났는지와 다시 할 일을 적고, 네트워크 문제(연결·프록시 확인)와 파일 문제(폴더 권한·남은 공간·자리를 막은 같은 이름 확인)를 나눠 안내한다. 엔진은 실행 중에 모델을 받지 않으므로, 이 폴더를 환경 변수 `DOCENGINE_OCR_MODEL_DIR`로 주어야 OCR이 켜진다. OCR을 돌리려면 `image` extras도 설치되어 있어야 하지만, 이 명령 자체는 표준 라이브러리만 쓰므로 extras 없이 설치한 휠에서도 돈다. 저장소의 `tools/fetch_ocr_models.py`는 같은 명령을 부른다.
- `docengine perf --out <폴더>`: 평가 묶음(`--corpus`, 기본 `h1`)에서 고른 표본으로 성능·서버 지표 TH-51~58을 측정해 `perf.json`을 쓴다. 표본 수(`--samples`), 반복 수(`--repeats`), TH-55 부하 시간(`--load-seconds`, 기본 1800초)과 동시 작업 수(`--concurrency`)를 옵션으로 받고, 문서 폴더는 `REA_HWP_CORPUS`로 준다. `--only TH-57,TH-55`처럼 고른 지표만 측정할 수 있고, 고르지 않은 지표와 실패한 단계의 지표는 unmeasured와 사유로 남는다. 실패한 단계가 있으면 그 단계의 서버 기록을 `--out` 폴더의 `server-logs/` 아래에 남기고 종료 코드 1로 끝난다.

## 변환 서버

`docengine serve`는 저장하지 않는 HTTP 변환 서버를 띄운다. HTTP 규격은 [docs/spec/openapi.yaml](../spec/openapi.yaml)에 있다.

```bash
docengine serve --host 127.0.0.1 --port 8000 \
  --max-active 2 --max-waiting 8 --timeout-seconds 300 --max-jobs-per-worker 100 \
  --job-retention-seconds 600 --job-store-max-bytes 1073741824 --max-queued-jobs 64 \
  --log-format json
```

| 옵션 | 환경 변수 | 기본값 | 뜻 |
|---|---|---|---|
| `--max-active` | `DOCENGINE_SERVER_MAX_ACTIVE` | `2` | 동시 변환 수이자 미리 띄우는 엔진 작업자 풀 크기 |
| `--max-waiting` | `DOCENGINE_SERVER_MAX_WAITING` | `8` | 대화형 요청 대기열 상한. 넘으면 `503 BUSY`와 `Retry-After`를 돌려준다 |
| `--timeout-seconds` | `DOCENGINE_SERVER_TIMEOUT_SECONDS` | `300` | 요청·작업 처리 시간 상한(초). 정상 종료 대기(`drain_seconds`)의 기본값이기도 하다 |
| `--max-jobs-per-worker` | `DOCENGINE_SERVER_MAX_JOBS_PER_WORKER` | `100` | 작업자 하나가 이 건수를 처리하면 교체한다 |
| `--job-retention-seconds` | `DOCENGINE_SERVER_JOB_RETENTION_SECONDS` | `600` | 완료된 비동기 작업 결과를 메모리에 보관하는 시간(초). 지나면 결과를 비우고 `expired`로 바꾼다 |
| `--job-store-max-bytes` | `DOCENGINE_SERVER_JOB_STORE_MAX_BYTES` | `1073741824` (1GiB) | 비동기 작업 업로드·결과 메모리 보관 총량 상한(바이트). 제출 시 넘으면 `503 BUSY`와 `Retry-After`로 거절하고, 완료 결과가 상한을 넘으면 저장하지 않고 `failed`(`LIMIT_EXCEEDED`·`BUSY`)로 전환해 메모리를 비운다 |
| `--max-queued-jobs` | `DOCENGINE_SERVER_MAX_QUEUED_JOBS` | `64` | 대기 가능한 비동기 작업 수 상한. 넘으면 새 제출을 `503 BUSY`와 `Retry-After`로 거절한다 |
| `--max-active-jobs` | `DOCENGINE_SERVER_MAX_ACTIVE_JOBS` | `max_active - 1` (`max_active=1`이면 `1`) | 동시에 실행하는 비동기 작업 수 상한 |
| `--log-format` | `DOCENGINE_LOG_FORMAT` | `json` | 표준 오류 구조화 로그 형식(`json` 또는 `text`) |
| (환경 변수 전용) | `DOCENGINE_SERVER_MAX_WORKER_RSS_MIB` | `1024` | 작업 종료 후 작업자 RSS가 이 값(MiB)을 넘으면 교체한다 |
| (환경 변수 전용) | `DOCENGINE_SERVER_READY_INTERVAL_SECONDS` | `60` | `/v1/ready` 배경 표본 점검 주기(초, `0`이면 시작 시 한 번만 점검) |
| (환경 변수 전용) | `DOCENGINE_SERVER_DRAIN_SECONDS` | `timeout_seconds` | `SIGTERM` 수신 뒤 진행 중인 요청과 실행 중 작업을 기다리는 상한(초) |
| (환경 변수 전용) | `DOCENGINE_OFFICE_RENDERER` | `libreoffice` | 오피스 조판기 모드(`libreoffice` 또는 `none`). `none`이면 시작·준비 확인·변환 전체에서 LibreOffice를 부르지 않고 오피스 문서를 `RENDER_DEGRADED` 흐름 보기로(`doc`·`ppt`·`xls`는 `MISSING_COMPONENT`), `txt`·`html`·`md`·`csv`는 경고 없는 흐름 보기로 끝낸다. 그 밖의 값은 서버가 시작을 거부한다 |
| (환경 변수 전용) | `DOCENGINE_HMAC_SECRET` | 미설정(서명 검사 안 함) | 본문을 보내는 요청(`POST /v1/convert`, `/v1/jobs`, `/v1/render`, `/v1/locate`)의 `X-Docengine-Signature`(요청 원본 바이트의 HMAC-SHA256 16진 소문자)를 검증하는 비밀 값. 서명이 없거나 맞지 않으면 `401 UNAUTHORIZED`로 거절한다. 미설정 또는 빈 문자열 `""`이면 서명 검사를 끄고, 값이 있으면 공백만 있는 값도 포함해 앞뒤 공백을 자르지 않고 UTF-8 바이트 그대로 쓴다. 명령줄 옵션은 두지 않으며, 비밀 값은 로그·`/v1/health`·`/metrics`에 나오지 않는다 |

- 같은 설정을 옵션과 환경 변수에 모두 주면 명령줄 옵션이 우선한다. 잘못된 값(0 이하, 음수 대기열, `max_active_jobs > max_active`, 알 수 없는 `log_format` 등)을 주면 시작 시 종료 코드 2로 끝난다.
- **미리 띄운 작업자 풀과 우선 배정**: 서버 안의 엔진 실행과 공유·보관 출력의 정본·markdown·청크·패키지 끝 파일 생성은 `max_active`개의 미리 띄운 작업자에서 돌아, 엔진·출력 프로세스 수가 `max_active`를 넘지 않는다(작업자가 띄우는 LibreOffice 컨테이너는 따로 센다). 다만 패키지 조립 단계의 쪽 SVG 직렬화·항목 gzip·AES 암호화(메모리는 항목 크기 정도)와 WebP 그림 축소(`image_format=webp`)는 작업자 풀이 아니라 주소 공간 상한(`RLIMIT_AS`)이 없는 서버 주 프로세스의 스레드에서 돈다. WebP 변환은 검토 측정 기준 5,998만 화소 RGBA PNG 한 장에서 최대 RSS가 267MB에서 831MB(약 830MB)까지 늘어나므로, 프로세스 전역 동시 실행 상한(`WEBP_MAX_CONCURRENT`, 기본 `2`)을 두어 상한을 넘는 요청은 기다리게 하되 시간 초과·연결 끊김·작업 취소 시 대기를 즉시 빠져나가게 하고 주 프로세스 추가 메모리를 한 장 최대 약 830MB × 상한으로 제한한다. 작업자 배정 우선순위는 `공유·보관 출력 생성 > 대화형 요청(/v1/convert·/v1/render) > 비동기 작업(/v1/jobs)` 순이며, 대화형 요청이 계속 들어와도 대기 작업이 영원히 밀리지 않도록 대화형 연속 4회 배정 뒤 1회는 대기 작업에 넘긴다. `DOCENGINE_OCR_MODEL_DIR`과 `image` extras가 있으면 작업자 시작 시 OCR 세션을 미리 적재한다. 작업자는 처리 건수 도달, `LIMIT_EXCEEDED`·시간 초과·취소·클라이언트 끊김에 따른 강제 중단, 비정상 종료, 작업 뒤 RSS(`1024MiB`)·주소 공간 증가(`256MiB`) 초과 때 버리고 새 작업자로 교체한다. 작업자 시작이 연속 3회 실패하면 풀은 준비 안 됨 상태가 되며, 지수 간격으로 재시도하다 한 번 성공하면 복구한다.
- **요청 OCR 옵션(`POST /v1/convert`, `POST /v1/jobs`, REQ-SRV-037)**: 두 경로는 같은 폼 해석 함수로 선택 불리언 필드 `ocr_images`(기본 `true`), `ocr_furniture_pictures`(기본 `true`, hwp5에서만 효과), `picture_layout`(기본 `false`, hwp5에서만 효과)을 받아 `EngineOptions`로 넘긴다. 불리언 값은 `"true"`·`"false"`·`"1"`·`"0"`만 허용하고 벗어나면 `400`(`BAD_REQUEST`)으로 답한다. 결과 공유·보관 키에도 세 옵션을 포함하므로 옵션이 다른 동시·반복 요청은 결과를 나눠 쓰지 않는다.
- **패키지 동봉 출력과 청크 옵션(REQ-SRV-038)**: `outputs`에 `package`와 `chunks`·`markdown`을 함께 줄 수 있다(`package,chunks`, `package,markdown`, `package,chunks,markdown`). 응답은 `application/x-tar`이며 `search.json → canonical.json → chunks.json → markdown.md → complete.json` 차례로 요청한 파일만 싣는다(`chunks.json`은 `{"schema_version": "1.0", "chunks": [...]}` JSON, `markdown.md`는 `outputs=markdown`과 바이트가 같은 UTF-8). `outputs`에 `chunks`가 있을 때만 선택 폼 필드 `chunk_ceiling`(정수 `80`~`10000`, 기본 `1200`), `chunk_context_header`(불리언, 기본 `true`), `chunk_table_format`(`md`·`key_value`, 기본 `md`)을 읽고 검증하며 없으면 무시한다.
- **항목별 gzip·바이트 색인·WebP 축소(REQ-SRV-039·040)**: 서버가 내보내는 `head.json`에는 늘 `package_encoding`(`identity`·`gzip`, 기본 `identity`)을 싣는다. `package_encoding`·`include_index`·`image_format`·`image_max_side`·`image_quality`와 Pillow 미설치 `501` 검사는 `outputs`에 `package`가 있을 때만 읽고 검사하며 없으면 무시한다(`chunk_*`와 같은 규칙). `chunk_ceiling`·`image_max_side`·`image_quality` 같은 정수 폼 값은 부호 없는 ASCII 10진수(`[0-9]+`, 앞자리 0 허용)만 받는다. `package_encoding=gzip`이면 `head.json`·`complete.json`·`error.json`·`images/*`를 뺀 항목을 원본 해시 계산 → `gzip.compress(raw, compresslevel=6, mtime=0)` → 선택 AES-256-GCM 암호화 → USTAR 순서로 쓴다. `include_index=true`(기본 `false`)이면 `complete.json`에 항목별 tar 페이로드 위치 표(`entries`: `offset`·`size`·`raw_size`·`encoding`·`encrypted`, `complete.json` 제외)와 쪽별 그림 목록(`page_images`)을 더한다. `image_format=webp`(기본 `original`, `image_max_side` `256`~`8192` 기본 `2000`, `image_quality` `1`~`100` 기본 `85`)이면 `png`·`jpeg`·`bmp`·`tiff` 그림을 6,000만 화소 보호·EXIF 회전·LANCZOS 축소·WebP 인코딩해 `images/<원래 ref>.webp`로 담고 SVG `href`와 해시를 맞춘다(원본 이상 크기·오류 시 원본 유지, Pillow 미설치 시 변환 전 `501 MISSING_COMPONENT`). WebP 변환은 이벤트 루프 밖의 서버 주 프로세스 스레드에서 프로세스 전역 동시 상한(`WEBP_MAX_CONCURRENT`, 기본 `2`, 상한 초과 요청은 대기하며 시간 초과·연결 끊김·작업 취소 시 즉시 중단, 한 장 최대 약 830MB 검토 측정 기준)으로 실행한다. 이 옵션들은 공유된 엔진 결과를 요청마다 조립하는 단계에서 적용하므로 결과 공유 키에 넣지 않으며, `/v1/convert`와 `/v1/jobs`는 같은 입력에서 같은 tar 바이트를 낸다. `api.open_package(data, key)`와 `package.read_package(data, key=key)`가 복호화·gzip 해제·해시·`entries` 오프셋 검증을 함께 수행한다.
- **비동기 작업 API(`/v1/jobs`, REQ-SRV-034)**: 큰 문서를 동기 HTTP 연결로 붙들지 않도록 제출·상태·결과·취소를 분리한다. 서버·작업 저장소 계층은 모든 업로드 본문·진행 중 상태·완료 결과를 서버 프로세스 메모리에만 두며 임시 파일·스풀 파일을 만들지 않는다(REQ-SRV-020; 다만 LibreOffice 백엔드를 거치는 `docx`·`xlsx`·`pptx`·`odt`는 `/v1/convert`와 마찬가지로 기존 엔진 경로가 `TMPDIR`에 잠깐 파일을 두었다가 바로 지운다). 작업은 인스턴스 메모리에 묶이므로 서버를 재시작하면 모든 작업이 사라지고 모르는 `job_id`는 `404`를 돌려준다. `job_store_max_bytes`는 제출 시 업로드 크기뿐 아니라 패키지 조립 중과 완료 결과 저장 직전에도 확인해 저장소 총량이 상한을 넘지 않게 막으며, 계산을 마친 결과가 단건으로 상한을 넘으면 `failed`(`LIMIT_EXCEEDED`), 다른 작업과 합쳐 상한을 넘으면 `failed`(`BUSY`)로 바꾸고 결과를 저장하지 않은 채 메모리를 즉시 비운다.
  - `POST /v1/jobs`: `/v1/convert`와 같은 입력(`file`, `outputs`, `password`, `key`, `ocr_images`, `ocr_furniture_pictures`, `picture_layout`, `chunk_ceiling`, `chunk_context_header`, `chunk_table_format`, `package_encoding`, `include_index`, `image_format`, `image_max_side`, `image_quality`)과 HMAC·크기 상한 규칙을 적용해 즉시 `202`와 `{"job_id", "status_url", "result_url"}`을 돌려준다. `job_id`는 추측할 수 없는 128비트 난수다.
  - **조회·삭제 접근 권한과 로그 주의**: HMAC 서명 검증은 본문을 보내는 `POST /v1/jobs`에만 적용하고 `GET /v1/jobs/{job_id}`, `GET /v1/jobs/{job_id}/result`, `DELETE /v1/jobs/{job_id}`는 서명하지 않는다. 추측할 수 없는 `job_id`가 곧 보관 기간 동안의 조회·삭제 권한이며, `job_id`는 구조화 로그의 `path`·`job_id` 필드에 남으므로 로그를 읽을 수 있는 주체는 보관 시간(`job_retention_seconds`) 동안 변환 결과를 받거나 작업을 삭제할 수 있다. 따라서 표준 오류 로그 열람 권한을 서비스 호출자와 같은 수준으로 제한해야 한다.
  - `GET /v1/jobs/{job_id}`: 상태(`queued`·`running`·`succeeded`·`failed`·`cancelled`·`expired`·`deleted`), `created_at`·`started_at`·`finished_at`·`expires_at`, 실패 시 `/v1/convert`와 같은 오류 본문(`{"error", "message"}`)을 돌려준다.
  - `GET /v1/jobs/{job_id}/result`: 성공한 작업은 `/v1/convert`와 같은 본문·`Content-Type`으로 `200`을 돌려준다. 아직 끝나지 않았거나(`queued`·`running`) 취소된(`cancelled`) 작업은 `409`와 작업 상태 본문(`{"job_id", "status", "message"}`), 만료(`expired`)·삭제(`deleted`)된 작업은 `410`, 실패(`failed`)한 작업은 변환 오류의 HTTP 상태와 `{"error", "message"}`, 모르는 id는 `404`를 돌려준다.
  - `DELETE /v1/jobs/{job_id}`: 대기 중이면 대기열에서 빼고 입력 바이트를 해제해 `cancelled`로 둔다. 실행 중이면 그 작업자를 강제 종료(풀 규칙에 따라 교체됨)하고 `cancelled`로 둔다. 성공 완료(`succeeded`) 상태면 결과를 메모리에서 즉시 지우고 `deleted`로 바꾼다.
- **준비 상태(`GET /v1/ready`)와 생존 확인(`GET /v1/health`)**: `/v1/health`는 프로세스 생존, 설치된 형식·백엔드 정보와 함께 서버 기동 시 검증한 OCR 모델 표지 기준의 `parse_signature`, 기본 `view_signature`(`pm<page>:vo<view>`), 오피스 조판기 가용 상태 `office_renderer`(`libreoffice`·`none`), 서버 시작 시 1회 확인한 `libreoffice_version`(없으면 `null`), 흐름 보기 판 `flow_view_version`(정수)을 돌려준다(REQ-VER-010·REQ-SRV-043). 서버가 내보내는 모든 패키지 `head.json`에는 요청 옵션 기준의 `parse_signature`와 문서별 `view_signature`(기본값 뒤에 `flow.html` 수록 시 `:fl<flow>`, 실제 LibreOffice 조판 쪽 생성 시 `:lo<주판>.<부판>` 접미사)를 싣는다. `/v1/ready`는 서버 시작 때와 주기(기본 60초)마다 배경에서 설치된 형식별 극소 표본(LibreOffice 형식은 `docx` 하나, `txt`·`md`·`html`·`csv`는 조판 없이 엔진만, `DOCENGINE_OFFICE_RENDERER=none`이면 LibreOffice를 부르지 않고 흐름 보기로 점검)을 풀 작업자로 실제 변환해 저장한 마지막 결과를 돌려준다(요청마다 변환하지 않는다). 풀이 준비 안 됨이거나 필수 형식(`hwp5`·`pdf`) 점검이 실패했거나 종료 중이면 `503`, 아니면 `200`이다.
- **정상 종료(`SIGTERM`)**: `SIGTERM`을 받으면 `/v1/ready`는 즉시 `503`이 되고 새 `/v1/convert`·`/v1/render`·`/v1/jobs` 요청은 `503`(`BUSY`, `Retry-After`)으로 거절한다. 대기 중(`queued`) 작업은 즉시 `failed`(`BUSY`, 서버 종료 안내)로 전환해 입력 메모리를 비우고, 이미 진행 중인 동기 요청과 실행 중(`running`) 작업은 `drain_seconds`(기본 `timeout_seconds`) 안에서 끝까지 보낸 뒤 풀 작업자를 모두 종료해 자손 프로세스를 0으로 남긴다. 다만 실행 중이던 작업이 `drain_seconds` 안에서 끝나더라도 진행 중인 요청·작업 수가 0이 되자마자 서버가 종료하므로 그 결과는 받아 갈 수 없으며(작업은 인스턴스 메모리에 묶임), 호출자는 새 서버 인스턴스에 다시 제출해야 한다.
- **운영 지표(`GET /metrics`, REQ-SRV-035)**: Prometheus 텍스트 형식으로 아래 지표를 내보낸다. 기존 대시보드·경보 호환을 위해 `docengine_requests_total{format}`·`docengine_failures_total`·`docengine_duration_seconds`는 `/v1/convert` 기준의 기존 이름·라벨·집계 뜻(`/v1/jobs` 미포함)을 그대로 유지하고, `docengine_queue_length`는 대화형·비동기 작업의 합(`docengine_active + docengine_waiting`)으로 둔다. 새 히스토그램 `docengine_request_duration_seconds`는 입장 전 거절(`503`·`413`·`401`), 입력 검증 실패(`400`·`415`), 실행 중 취소된 작업을 제외하고 실제 수행된 변환(성공·실패)만 집계한다.

| 지표 | 형식 | 라벨 | 뜻 |
|---|---|---|---|
| `docengine_queue_length` | gauge | 없음 | 호환용 전체 적체 수(`docengine_active + docengine_waiting`, 대화형 + 비동기 작업 합) |
| `docengine_active` | gauge | 없음 | 현재 실행 중인 변환 수(대화형 + 비동기 작업) |
| `docengine_waiting` | gauge | 없음 | 현재 대기 중인 변환 수(대화형 대기 + 비동기 대기 작업) |
| `docengine_requests_total` | counter | `format` | 호환용 `/v1/convert` 형식별 성공 변환 수(`/v1/jobs` 제외) |
| `docengine_failures_total` | counter | 없음 | 호환용 `/v1/convert` 실패 수(`/v1/jobs` 제외) |
| `docengine_duration_seconds` | summary | 없음 | 호환용 `/v1/convert` 요청 처리 시간 합·건수(`drain` 진입 전 503 제외, `/v1/jobs` 제외) |
| `docengine_http_requests_total` | counter | `endpoint`, `format`, `status` | 엔드포인트·형식·HTTP 상태 코드별 요청 수 |
| `docengine_errors_total` | counter | `endpoint`, `code` | 엔드포인트·오류 코드별 실패 수(`503` 거절도 `code="BUSY"`로 집계) |
| `docengine_request_duration_seconds` | histogram | `endpoint`, `format` | 실제 변환 소요 시간 히스토그램(버킷 `0.1`, `0.25`, `0.5`, `1`, `2.5`, `5`, `10`, `20`, `30`, `60`, `120`, `300`, `600`, `+Inf`초; 성공·실패 변환만 기록하고 503·413·401 입장 전 거절·400·415 입력 검증·취소 작업 제외) |
| `docengine_jobs` | gauge | `state` | 상태별(`queued`·`running`·`succeeded`·`failed`·`cancelled`·`expired`·`deleted`) 작업 수 |
| `docengine_job_store_bytes` | gauge | 없음 | 비동기 작업 저장소가 현재 메모리에 들고 있는 업로드·결과 총 바이트 수 |
| `docengine_worker_recycles_total` | counter | `reason` | 교체 사유별(`max_jobs`·`rss`·`vm_growth`·`limit_exceeded`·`killed`·`crash`·`idle_dead`) 작업자 교체 수 |
| `docengine_worker_start_failures_total` | counter | 없음 | 작업자 시작 실패 누적 수 |
| `docengine_ready` | gauge | 없음 | `/v1/ready` 준비 여부(`1` 준비됨, `0` 준비 안 됨·종료 중) |
| `docengine_server_rss_bytes` | gauge | 없음 | 서버 본체 프로세스 RSS(바이트) |

- **구조화 로그와 `X-Request-Id`(REQ-SRV-036)**: 모든 HTTP 요청은 `X-Request-Id` 머리글을 검사해 영문·숫자·`-`·`_` 1~128자면 그대로 쓰고, 없거나 규칙에 맞지 않으면 128비트 난수로 새로 만들어 응답 머리글 `X-Request-Id`로 돌려준다. 요청 종료 시(비동기 작업은 제출 `POST /v1/jobs`와 완료 `JOB /v1/jobs/{job_id}`에 각각 같은 `request_id`·`job_id`로) 표준 오류에 한 줄씩 `ts`, `request_id`, `method`, `path`(작업 id 포함), `status`, `error_code`, `format`, `bytes_in`, `duration_ms`, `ttfb_ms`, `worker_pid`, `shared`, `job_id` 13개 필드를 기록한다. **원본 내용·파일 이름·암호·HMAC 서명은 로그에 쓰지 않는다.** 형식은 `DOCENGINE_LOG_FORMAT=json|text`(기본 `json`)로 바꾼다. 앱 `lifespan`이 시작할 때 `uvicorn.access` 로거를 꺼 uvicorn 기본 접근 로그와 겹치지 않게 한다(직접 `uvicorn`을 띄워도 중복 출력이 나지 않는다).

## 엔진 프로세스와 메모리 상한

변환 메모리는 프로세스마다 운영체제 상한으로 묶는다. 파이썬 API와 명령줄의 엔진은 문서마다 따로 띄운 프로세스에서 돌고, 그 프로세스가 시작할 때 주소 공간 상한(`RLIMIT_AS`)을 건다. 변환 서버는 `max_active`개의 미리 띄운 엔진 작업자 풀을 두어 엔진 실행과 공유·보관 출력의 정본·markdown·청크·패키지 끝 파일 생성을 그 풀 안에서 처리하고, 작업마다 같은 규칙으로 형식별 주소 공간 소프트 상한을 건 뒤 끝나면 복원한다(상한 초과·시간 초과·강제 중단·비정상 종료·처리 건수·RSS(프로세스가 실제로 차지한 물리 메모리) 초과 뒤에는 그 작업자를 버리고 새로 띄운다). 다만 패키지 조립의 쪽 SVG 직렬화·항목 gzip·AES 암호화(메모리는 항목 크기 정도)와 `image_format=webp` 그림 축소는 서버 주 프로세스 스레드에서 주소 공간 상한 없이 돌며, WebP 축소는 한 장 최대 약 830MB(5,998만 화소 RGBA PNG 검토 측정) × 프로세스 전역 동시 상한(기본 `2`)으로 추가 메모리를 제한한다. 명령줄은 문서별 자식 프로세스 안에서, 변환 서버는 작업자 풀의 프로세스 안에서 정본 JSON·markdown·청크·뷰 패키지 끝 파일까지 만든다. 상한을 넘으면 그 프로세스만 끝나고 호출자는 `LIMIT_EXCEEDED`(서버는 422, 첫 쪽을 보낸 뒤면 패키지 끝 `error.json`)를 받는다. 기본 상한은 2,048MiB이고, 정상 문서가 그보다 많이 쓰는 hwp5와 hwpx(둘 다 내장 한글 조판으로 쪽을 만든다)는 6,144MiB, docx는 3,584MiB, 이미지는 3,072MiB다. hwpx는 조판하기 전에 문서 크기를 본다. 글자 환산 크기(글자 수 + 문단 수 × 20, 20pt보다 큰 글자는 넓이에 비례해 더 센다)가 300만을 넘으면 조판하지 않고 흐름 보기와 `RENDER_DEGRADED` 경고(크기와 기준 값을 적는다)로 끝낸다. hwp5 레코드로 옮긴 크기(레코드 100만 개, 100MB), 표의 행 병합 비용, 한 문단의 컨트롤 수가 상한을 넘는 문서도 같은 방식으로 끝낸다. 그 크기의 문서는 조판에 서버 시간 상한(300초)의 절반 가까이 걸리기 때문이며, 기준과 측정값은 `src/docengine/engines/limits.py`의 `HWPX_LAYOUT_MAX_CHARS` 주석과 [docs/mission/hwpxpage20.md](../mission/hwpxpage20.md)에 있다. hwp5는 흐름 보기가 없으므로 같은 상한을 조판 전에 보고, 넘으면 첫 쪽을 보내기 전에 `LIMIT_EXCEEDED`(서버 422)로 끝낸다. 표의 행 병합 비용(10억)과 한 문단의 컨트롤 수의 제곱 합(1,600만)은 hwpx와 같은 값이다. 20pt보다 큰 글자는 넓이 초과분((크기 ÷ 20pt)² - 1)의 합이 300만을 넘을 때만 막는다. 글자 환산 크기 전체에는 걸지 않는데, 정상 hwp5 문서(글자 환산 472만)도 조판해 쪽을 내기 때문이다. DocInfo·구역 스트림의 압축비가 300배(hwpx ZIP 부품과 같은 값)를 넘어도 막는다. 압축비는 1MiB 이상으로 풀리는 스트림마다와, DocInfo·구역 스트림 전체 합(1MiB 이상)에 각각 건다. 머리말·바탕쪽처럼 쪽마다 되풀이해 그린 큰 글자는 조판 전에 셀 수 없으므로, 조판하면서 쪽마다 실제로 그린 글자의 넓이 초과분을 같은 상한(300만)으로 누적하고, 넘으면 그 쪽을 내보내기 전에 `LIMIT_EXCEEDED`로 멈춘다. 앞 쪽을 이미 보낸 뒤라면 서버는 쪽 수 상한·처리 시간 상한과 같이 200 응답 패키지 끝 `error.json`에 이 오류를 담는다. 오류 문구는 넘은 비용과 상한 값을 적는다(예: 「hwp5 문서를 조판하지 않는다: 표의 행 병합 비용(4,294,770,690)이 상한(1,000,000,000)을 넘는다」). 측정값은 [docs/mission/hwpcap21.md](../mission/hwpcap21.md)에 있다. 환경 변수 `DOCENGINE_MEMORY_LIMIT_MIB`(MiB 단위 양의 정수)를 주면 모든 형식에 그 값을 쓴다. 엔진이 직접 띄운 LibreOffice(`soffice`)는 그 프로세스의 상한을 물려받는다. docker 컨테이너는 `RLIMIT_AS`를 물려받지 않으므로, LibreOffice 명령 틀(`DOCENGINE_SOFFICE_COMMAND`)에 `--memory {memory_mib}m --memory-swap {memory_mib}m`을 적어 그리는 파일 형식의 상한을 컨테이너 메모리 상한으로 넘긴다. 점수판의 기본 틀은 이렇게 적혀 있다. 컨테이너가 상한을 넘으면 docker가 soffice를 끝내고, 문서 모델은 그대로 둔 채 쪽 보기만 `RENDER_DEGRADED`로 남는다. 엔진과 출력 생성 프로세스는 numpy를 처음 import할 때 OpenBLAS가 코어 수만큼 버퍼를 잡다 상한에 걸리지 않게 `OPENBLAS_NUM_THREADS=1`로 시작한다. 운영자가 `OPENBLAS_NUM_THREADS`·`GOTO_NUM_THREADS`·`OMP_NUM_THREADS` 가운데 하나를 정했으면 그 값을 쓴다. 작게 만든 입력 하나로 2GiB 넘게 쓰던 9가지(docx·odt·pptx·ods·xlsx·md 두 가지·html·hwpx)는 명령줄과 서버에서 모두 이 상한 안에서 `LIMIT_EXCEEDED`로 끝난다. 측정한 값과 상한을 정한 근거는 [docs/mission/guard5.md](../mission/guard5.md)에 있다.

이 상한에는 여섯 가지 한계가 있다.

1. 리눅스에서만 지켜진다. macOS는 `RLIMIT_AS`를 지키지 않고 Windows에는 없으므로 그 운영체제에서는 컨테이너 메모리 상한을 따로 걸어야 한다.
2. 파이썬 API는 엔진만 묶는다. `api.parse`가 돌려준 정본으로 `api.to_json`·`api.chunk`를 부르면 그 일은 호출자 프로세스에서 상한 없이 돈다.
3. 엔진 프로세스가 변환 전에 미리 잡은 주소 공간(호출자가 죽었는지 지켜보는 스레드의 몫, 다시 읽은 주 모듈·sitecustomize·사전 적재 OCR 모델이 잡은 몫 가운데 평소 시작 크기 128MiB를 넘는 몫)은 상한에 더해 주므로, 그 공간을 변환이 실제로 쓰면 그만큼 상한을 넘는다. 다만 서버 작업자 풀은 시작·모델 적재 직후 측정한 주소 공간을 기준값으로 고정해 앞 작업이 남긴 힙만큼 상한이 올라가지 않게 하며, 작업 뒤 잔류 주소 공간이 기준보다 256MiB 넘게 커지면 작업자를 교체한다(시작 뒤 지연 import한 모듈과 요청 입력 바이트는 기준값에 더하지 않으므로 작업 여유가 문서별 프로세스보다 최대 256MiB+입력 크기만큼 작을 수 있고, 작업 사이 상한을 복원해야 하므로 하드 상한은 유지한 채 소프트 상한만 건다).
4. 서버는 기본 설정(`retention_seconds=0`)에서 같은 입력을 공유하는 대기 요청이 없으면 정본 객체를 서버 프로세스로 받지 않지만, 결과 보관(`retention_seconds > 0`)을 켜거나 동시 요청이 같은 입력을 공유할 때는 변환에 성공한 정본을 서버 프로세스로 받으므로 그만큼 서버 프로세스 메모리를 쓴다. 또한 패키지 조립의 쪽 SVG 직렬화·항목 gzip·AES 암호화(메모리는 항목 크기 정도)와 `image_format=webp` 변환은 `RLIMIT_AS`가 없는 서버 주 프로세스 스레드에서 돌며, WebP 변환은 한 장 최대 약 830MB(검토 측정) × 동시 상한(`WEBP_MAX_CONCURRENT`, 기본 `2`)만큼 추가 메모리를 쓸 수 있다.
5. docker 명령 틀에 `{memory_mib}`를 넘기지 않으면 컨테이너 안 soffice는 묶이지 않는다. 컨테이너 상한은 주소 공간이 아니라 cgroup 메모리를 센다. cgroup은 리눅스 커널이 프로세스 묶음의 자원을 제한하는 기능이고, 여기서 세는 메모리는 RSS와 페이지 캐시다. 이 상한은 엔진 프로세스와 따로 걸리므로 LibreOffice를 쓰는 변환 하나는 상한의 두 배까지 쓸 수 있다.
6. 상한을 수백 MiB로 낮추면 docker 클라이언트, glibc, OpenBLAS 같은 네이티브 코드가 할당에 실패해 `LIMIT_EXCEEDED`가 아니라 `ENGINE_CRASH`나 `RENDER_DEGRADED`로 끝날 수 있다. 예를 들어 기본보다 훨씬 낮은 상한(측정: 180·200MiB의 hwp 한 문서)에서는 OpenBLAS가 버퍼를 잡지 못하고 exit(1)해 `ENGINE_CRASH`로 끝난다. 기본 상한에서는 나지 않는다.

상한은 프로세스 하나에 걸리므로 동시 요청 수만큼 곱해진다.

엔진 프로세스는 리눅스·macOS에서 `subprocess`로 새 파이썬 인터프리터를 띄우고, 호출자의 `sys.path`·`sys.argv`·작업 폴더만 넘겨받는다. 리눅스에서는 같은 환경(환경 변수, `sys.path`, 작업 폴더, 자원 상한, docengine 소스 파일)에서 엔진 프로세스를 두 번째로 띄울 때부터, 이 인터프리터를 문서마다 띄우지 않고 `docengine.engines`만 import한 템플릿 프로세스를 하나 띄워 두고 문서마다 거기서 엔진 프로세스를 fork한다. 템플릿은 문서를 받지 않고, 엔진 프로세스는 문서 하나를 끝내면 끝나므로 문서마다 새 프로세스와 새 주소 공간 상한이 걸리는 것은 같다. 환경이 바뀌면 새 템플릿을 띄우고, 템플릿을 띄운 프로세스가 죽으면 템플릿도 끝난다. `DOCENGINE_CHILD_TEMPLATE=0`이면 늘 새 인터프리터를 띄운다. 격리 근거와 측정값은 [docs/mission/speed21.md](../mission/speed21.md)에 있다. 그래서 `multiprocessing`의 daemon 프로세스(`Pool` 작업자, `daemon=True`로 띄운 프로세스) 안에서도 파이썬 API(`api.parse`, `docparse.build_document` 등)를 부를 수 있고, 호출한 스크립트(주 모듈)를 다시 읽지 않으므로 `if __name__ == "__main__":` 보호가 없는 스크립트나 표준 입력으로 넘긴 스크립트(`python - <<EOF`)에서도 돈다. 다만 엔진에 넘기는 함수·클래스나 그 객체(`CappedCall`의 작업 함수, 직접 만든 엔진 등)를 주 모듈에 정의하면 엔진 프로세스가 입력을 풀다 그것을 찾을 때 주 모듈을 다시 읽는다. 이 경우와 Windows(`multiprocessing`의 spawn으로 띄우므로 늘 주 모듈을 다시 읽고, daemon 프로세스 안에서는 띄우지 못한다)에서는 엔진 호출을 보호 아래에 두고 파일로 저장한 스크립트로 실행해야 한다. 보호가 없으면 호출자는 「엔진 프로세스가 시작하지 못하고 종료 코드 1로 끝났다」로 시작하는 `ENGINE_CRASH`를 받는다. 자식이 시작하지 못하거나 입력을 받는 도중 죽어도 호출자는 기다리지 않고 이 오류를 받으며, 자식이 입력을 받아 가지 않고 멈춰 있으면 처리 시간 상한에서 `LIMIT_EXCEEDED`로 끝난다. 리눅스·macOS에서는 호출한 프로세스가 죽으면 엔진 프로세스도 스스로 끝난다. 명령줄(`docengine`)과 변환 서버는 어느 운영체제에서든 이 조건을 지킨다.

## 검토 화면

파일마다 쪽 보기가 원본과 같은지와 LLM이 받을 파싱 출력이 맞는지를 나란히 보는 로컬 화면이다. 저장소를 내려받은 작업 폴더(checkout)에서 `viewer`를 먼저 빌드한다(`npm ci && npm run build`).

```bash
uv run docengine review 문서폴더 --port 8010
```

화면은 `http://127.0.0.1:8010/`에서 열리고 이 기계 밖에서는 열리지 않는다. 왼쪽 목록은 하위 폴더까지 읽을 수 있는 확장자의 파일을 보여 주고, 고른 파일의 형식·쪽 수·변환 시간·오류 코드를 채운다. 가운데는 기본 뷰어 화면이 그린 쪽 보기다. 쪽 모델이 없는 문서(LibreOffice가 없을 때의 오피스 형식과 txt·html·md·csv, 조판하지 못한 hwpx 등)는 흐름 보기로 나온다. 오른쪽 탭은 markdown(`to_markdown`), 청크(`docparse.chunk_document`의 절 경로·글자 수·쪽), OKF 요소(docparse 0.4.0 호환 계층이 내는 문서 요소 형식, `docparse.build_document`와 같은 조립), 접어서 여는 정본 JSON이다. 청크·OKF 탭은 화면을 띄울 때 준 `DOCPARSE_ENGINE_HEADINGS` 값을 따르므로, 엔진 제목을 더한 출력을 보려면 `DOCPARSE_ENGINE_HEADINGS=1 docengine review <폴더>`로 띄운다. 청크·OKF 탭은 기본으로 쪽 보기에서 지금 보는 쪽의 항목만 보여 준다. 변환은 다른 명령처럼 메모리 상한을 건 엔진 프로세스에서 파일마다 한 번 하고, 결과는 서버 메모리에 둔다. 같은 파일을 다시 고르면 보관한 결과를 쓰고, 파일의 크기·수정 시각·상태 변경 시각(권한만 고쳐도 바뀐다)이 바뀌면 다시 변환한다. 변환에 실패한 파일은 오류 코드와 함께 목록에 남는다. 읽기 권한이 없는 파일처럼 엔진 밖에서 실패한 경우는 `ENGINE_CRASH`로 표시한다. 오피스 형식의 쪽 보기를 보려면 `DOCENGINE_SOFFICE_COMMAND`로 LibreOffice 명령을 준다.

- 결과 보관 상한: 서버는 최근에 고른 결과부터 16건, 합계 512MiB(보관한 파이썬 객체 크기의 합, 프로세스 메모리는 이보다 크다)까지 두고, 넘으면 가장 오래 고르지 않은 결과부터 버린다. 방금 변환한 결과 하나는 크기 상한을 넘어도 남긴다. 상한은 `DOCENGINE_REVIEW_MAX_RESULTS`(1 이상의 정수)와 `DOCENGINE_REVIEW_MAX_MIB`(0보다 큰 수)로 바꾸며, 값이 잘못되면 명령이 종료 코드 2로 끝난다. 버린 파일은 목록에서 처음 상태로 돌아가고, 다시 고르면 다시 변환한다.
- 기호 링크: 폴더 안의 링크 파일은 링크를 푼 실제 위치가 그 폴더 안일 때만 목록에 오른다. 폴더 밖을 가리키는 링크 파일은 목록에서 빠지고, 폴더를 가리키는 링크는 따라 들어가지 않는다. 폴더 밖 문서를 함께 보려면 링크 대신 복사한다.
- 접속 제한: 서버는 요청의 Host가 `127.0.0.1` 또는 `localhost`이고 포트가 `--port` 값일 때만 응답하고, 그 밖의 Host에는 400(`BAD_HOST`)을 돌려준다. 외부 도메인 이름을 127.0.0.1로 풀리게 해서 다른 웹 페이지가 이 화면의 문서를 읽는 방식(DNS 재바인딩)을 막는다. 변환 요청(POST)에 다른 출처의 Origin이 붙어 있으면 403(`BAD_ORIGIN`)으로 거절한다. 오류 응답을 포함한 모든 응답에 엄격한 CSP(브라우저가 불러올 수 있는 출처를 정하는 응답 헤더, Content-Security-Policy)와 `X-Content-Type-Options: nosniff`를 붙인다.

## 시험 실행 조건

```bash
uv run pytest -q
uv run ruff check src
```

시험 가운데 상당수는 평가용 문서 말뭉치와 그 정답 PDF를 읽는다. 말뭉치 위치는 환경 변수 `REA_HWP_CORPUS`로 주며, 주지 않았거나 그 폴더가 없으면 말뭉치를 읽는 시험은 사유를 밝히고 건너뛴다. 실제 LibreOffice로 도는 시험은 `DOCENGINE_TEST_LO_COMMAND`와 `DOCENGINE_TEST_LO_IMAGE`가 있을 때만 돈다. 뷰어 시험은 `npm`과 `viewer/node_modules`(`viewer`에서 `npm ci && npm run build`)가 없으면, 점수판의 브라우저 시험은 playwright chromium이 없으면 건너뛴다. 건너뛰는 조건은 `tests/external_inputs.py`에 모여 있다. 점수판의 비교 대상 「rea-hwp 단독」을 끝까지 도는 시험 3건(`tests/bench/test_bench_run.py`의 두 건과 `tests/acceptance/test_req_qa_001_tooling.py`의 `bench` 명령 시험)은 rea-hwp를 설치한 외부 가상환경의 python을 `REA_HWP_PYTHON`으로 줘야 돈다. docengine은 hwp 읽기·조판 코드를 안에 두고 rea-hwp를 설치하지 않으므로, 이 변수가 없으면 세 시험은 건너뛰지 않고 변수를 달라는 단언으로 실패한다. 외부 가상환경은 rea-hwp 저장소 checkout에서 `uv sync`로 만든다. 브라우저 시험·뷰어 인수 시험·점수판이 띄우는 chromium은 `docengine.bench.chromium`이 고른다. `DOCENGINE_CHROMIUM`에 실행 파일 경로를 주면 그것을 쓰고, 주지 않으면 playwright 브라우저 폴더(`PLAYWRIGHT_BROWSERS_PATH`, 없으면 리눅스 `~/.cache/ms-playwright`, macOS `~/Library/Caches/ms-playwright`, Windows `%LOCALAPPDATA%\ms-playwright`)의 `chromium_headless_shell-<판>` 가운데 실행할 수 있는 파일이 있는 가장 높은 판을 쓴다. 둘 다 없으면 `browser` 표시가 있는 파이썬 브라우저 시험은 건너뛰고, 점수판은 잉크 채점(TH-14) 문서와 뷰어 측정(TH-51)을 검사불가로 남긴다. 머리 없는 판(headless shell, 화면 없이 도는 chromium)은 `uv run playwright install chromium`으로 받는다. 뷰어 인수 시험은 브라우저를 띄우기 직전에 `uv run python -m docengine.bench.chromium`이 찍는 경로를 받아 같은 규칙을 쓰고, `DOCENGINE_CHROMIUM`이 있으면 uv를 부르지 않는다. `REA_HWP_CORPUS` 경로를 잘못 적어도 말뭉치 시험 400여 건이 실패 없이 건너뛰므로, 말뭉치로 검사할 때는 `pytest -rs`로 건너뜀 수와 사유를 확인한다. 뷰어 인수 시험(`viewer`에서 `npm run test:acceptance`)은 건너뛰지 않는다. 시험 패키지를 말뭉치 문서로 만들므로 `REA_HWP_CORPUS`가 없으면 `tests/make_fixture.py`가 그 변수를 달라는 메시지를 내고 멈추며, 시험 20건이 모두 실패한다. 이 시험은 `REA_HWP_CORPUS=<말뭉치 폴더> npm run test:acceptance`로 돌린다.
