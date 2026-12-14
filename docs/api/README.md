# docengine 공개 API

`docengine.api`는 공개 함수 17개를 둔다(REQ-API-001). 모든 함수는 타입 힌트를 가지고 패키지는 `py.typed`를 포함한다. 처리에 실패하면 오류 코드(`docengine.errors.ErrorCode`)를 가진 `ParseError`를 올린다. 아래 예제는 시험(`tests/acceptance/test_req_api_001_public_api.py`)이 실행한다. 예제의 `CORPUS`는 시험이 넣어 주는 rea-hwp 말뭉치 폴더다.

| 함수 | 하는 일 |
|---|---|
| `detect(data, filename)` | 파일 서명으로 형식 판별 |
| `parse(source, filename, password, options, images)` | 경로나 바이트를 정본으로. `images`를 주면 그림 바이트를 채운다 |
| `load(path)`, `to_json(canonical)` | 정본 JSON 읽기·쓰기 |
| `render_page(canonical, page, format, images)` | 쪽 SVG(`svg`) 또는 글 층을 얹은 쪽 HTML(`html`) |
| `build_package(canonical, images)`, `open_package(data, key)` | 뷰 패키지 만들기, 읽고 검증하기(키를 주면 풀기) |
| `locate`, `hit_test`, `find_text`, `locate_cell` | 연결 조회 |
| `needs_reprocess(canonical)` | 스키마·결과 판이 지금 판보다 뒤처졌으면 True. 더 새 판의 정본은 False(`docengine.model.versions.needs_reprocess`와 같은 판정) |
| `to_markdown`, `chunk`, `export_docling`, `render_sheet`, `render_thumbnail` | 아직 만들지 않아 `MISSING_COMPONENT`를 올린다(썸네일은 래스터 함수를 주면 만든다) |

## 정본 만들기와 저장

```python
from docengine import api

canonical = api.parse(CORPUS / "oss/rhwp/143E433F503322BD33.hwp")
assert canonical.metadata.format.value == "hwp5"
text = api.to_json(canonical)
assert api.needs_reprocess(canonical) is False
```

`options`는 `docengine.engines.EngineOptions`다. 그림 OCR을 다루는 선택지는 다음 셋이고, 명령줄과 서버는 기본값으로만 변환한다.

| 선택지 | 기본값 | 뜻 |
|---|---|---|
| `ocr_images` | 참 | hwp5·PDF 그림 속 글을 OCR로 읽어 그림 요소의 자식 글로 둔다 |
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

- 같은 설정을 옵션과 환경 변수에 모두 주면 명령줄 옵션이 우선한다. 잘못된 값(0 이하, 음수 대기열, `max_active_jobs > max_active`, 알 수 없는 `log_format` 등)을 주면 시작 시 종료 코드 2로 끝난다.
- **미리 띄운 작업자 풀과 우선 배정**: 서버 안의 모든 엔진 실행과 공유·보관 출력 생성은 `max_active`개의 미리 띄운 작업자에서 돌아, 엔진·출력 프로세스 수가 `max_active`를 넘지 않는다(작업자가 띄우는 LibreOffice 컨테이너는 따로 센다). 작업자 배정 우선순위는 `공유·보관 출력 생성 > 대화형 요청(/v1/convert·/v1/render) > 비동기 작업(/v1/jobs)` 순이며, 대화형 요청이 계속 들어와도 대기 작업이 영원히 밀리지 않도록 대화형 연속 4회 배정 뒤 1회는 대기 작업에 넘긴다. `DOCENGINE_OCR_MODEL_DIR`과 `image` extras가 있으면 작업자 시작 시 OCR 세션을 미리 적재한다. 작업자는 처리 건수 도달, `LIMIT_EXCEEDED`·시간 초과·취소·클라이언트 끊김에 따른 강제 중단, 비정상 종료, 작업 뒤 RSS(`1024MiB`)·주소 공간 증가(`256MiB`) 초과 때 버리고 새 작업자로 교체한다. 작업자 시작이 연속 3회 실패하면 풀은 준비 안 됨 상태가 되며, 지수 간격으로 재시도하다 한 번 성공하면 복구한다.
- **비동기 작업 API(`/v1/jobs`, REQ-SRV-034)**: 큰 문서를 동기 HTTP 연결로 붙들지 않도록 제출·상태·결과·취소를 분리한다. 서버·작업 저장소 계층은 모든 업로드 본문·진행 중 상태·완료 결과를 서버 프로세스 메모리에만 두며 임시 파일·스풀 파일을 만들지 않는다(REQ-SRV-020; 다만 LibreOffice 백엔드를 거치는 `docx`·`xlsx`·`pptx`·`odt`는 `/v1/convert`와 마찬가지로 기존 엔진 경로가 `TMPDIR`에 잠깐 파일을 두었다가 바로 지운다). 작업은 인스턴스 메모리에 묶이므로 서버를 재시작하면 모든 작업이 사라지고 모르는 `job_id`는 `404`를 돌려준다. `job_store_max_bytes`는 제출 시 업로드 크기뿐 아니라 패키지 조립 중과 완료 결과 저장 직전에도 확인해 저장소 총량이 상한을 넘지 않게 막으며, 계산을 마친 결과가 단건으로 상한을 넘으면 `failed`(`LIMIT_EXCEEDED`), 다른 작업과 합쳐 상한을 넘으면 `failed`(`BUSY`)로 바꾸고 결과를 저장하지 않은 채 메모리를 즉시 비운다.
  - `POST /v1/jobs`: `/v1/convert`와 같은 입력(`file`, `outputs`, `password`, `key`)과 HMAC·크기 상한 규칙을 적용해 즉시 `202`와 `{"job_id", "status_url", "result_url"}`을 돌려준다. `job_id`는 추측할 수 없는 128비트 난수다.
  - **조회·삭제 접근 권한과 로그 주의**: HMAC 서명 검증은 본문을 보내는 `POST /v1/jobs`에만 적용하고 `GET /v1/jobs/{job_id}`, `GET /v1/jobs/{job_id}/result`, `DELETE /v1/jobs/{job_id}`는 서명하지 않는다. 추측할 수 없는 `job_id`가 곧 보관 기간 동안의 조회·삭제 권한이며, `job_id`는 구조화 로그의 `path`·`job_id` 필드에 남으므로 로그를 읽을 수 있는 주체는 보관 시간(`job_retention_seconds`) 동안 변환 결과를 받거나 작업을 삭제할 수 있다. 따라서 표준 오류 로그 열람 권한을 서비스 호출자와 같은 수준으로 제한해야 한다.
  - `GET /v1/jobs/{job_id}`: 상태(`queued`·`running`·`succeeded`·`failed`·`cancelled`·`expired`·`deleted`), `created_at`·`started_at`·`finished_at`·`expires_at`, 실패 시 `/v1/convert`와 같은 오류 본문(`{"error", "message"}`)을 돌려준다.
  - `GET /v1/jobs/{job_id}/result`: 성공한 작업은 `/v1/convert`와 같은 본문·`Content-Type`으로 `200`을 돌려준다. 아직 끝나지 않았거나(`queued`·`running`) 취소된(`cancelled`) 작업은 `409`와 작업 상태 본문(`{"job_id", "status", "message"}`), 만료(`expired`)·삭제(`deleted`)된 작업은 `410`, 실패(`failed`)한 작업은 변환 오류의 HTTP 상태와 `{"error", "message"}`, 모르는 id는 `404`를 돌려준다.
  - `DELETE /v1/jobs/{job_id}`: 대기 중이면 대기열에서 빼고 입력 바이트를 해제해 `cancelled`로 둔다. 실행 중이면 그 작업자를 강제 종료(풀 규칙에 따라 교체됨)하고 `cancelled`로 둔다. 성공 완료(`succeeded`) 상태면 결과를 메모리에서 즉시 지우고 `deleted`로 바꾼다.
- **준비 상태(`GET /v1/ready`)와 생존 확인(`GET /v1/health`)**: `/v1/health`는 프로세스 생존과 설치된 형식·백엔드 정보를 돌려준다. `/v1/ready`는 서버 시작 때와 주기(기본 60초)마다 배경에서 설치된 형식별 극소 표본(LibreOffice 형식은 `docx` 하나)을 풀 작업자로 실제 변환해 저장한 마지막 결과를 돌려준다(요청마다 변환하지 않는다). 풀이 준비 안 됨이거나 필수 형식(`hwp5`·`pdf`) 점검이 실패했거나 종료 중이면 `503`, 아니면 `200`이다.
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
