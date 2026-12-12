# jobs16 — 변환 서버 비동기 작업 API·운영 지표·구조화 로그 기록

`mission-10` 노드 **jobs16**의 설계, 구현, 시험, 기준선 도구(`tools/stress`) 측정 비교 결과를 정리한 기록이다. 이 노드는 `docs/mission/baseline16.md` 6절의 실패·위험 목록 가운데 **B-11(동기 단일 경로의 대형 문서 점유로 인한 소형 문서 꼬리 지연)**과 **B-12(운영 진단용 지표·구조화 로그 부족)**를 맡는다. 출발 커밋은 `154e789`(`develop`, `baseline16`·`harden16`·`pool16` 병합 커밋), 작업 브랜치는 `mission/jobs16`, 본 측정 대상 커밋은 **`5c03068`**이다.

- **유지한 범위 밖 계약**: `/v1/convert`의 동작·응답·기본값(`max_active=2`, `max_waiting=8`, `timeout_seconds=300`), 형식 엔진(`src/docengine/engines/`), 공개 오류 코드 표(`src/docengine/errors.py`), 정본 출력 바이트, 기존 Prometheus 호환 지표 이름·라벨·집계 기준(`docengine_queue_length`, `docengine_requests_total{format}`, `docengine_failures_total`, `docengine_duration_seconds`)은 바꾸지 않았다.
- **디스크 미기록 원칙(REQ-SRV-020)**: 서버·작업 저장소 계층은 `/v1/jobs`의 업로드 본문·진행 중 작업 상태·완료 결과를 모두 서버 프로세스 메모리에만 두고 임시 파일이나 스풀 파일을 만들지 않는다(다만 LibreOffice 백엔드를 거치는 `docx`·`xlsx`·`pptx`·`odt`는 `/v1/convert`와 마찬가지로 기존 엔진 경로 `src/docengine/engines/render/backends.py`가 `TMPDIR`에 잠깐 파일을 두었다가 바로 지운다). 작업은 서버 인스턴스 메모리에 묶이므로 서버를 재시작하면 모든 작업이 사라지고, 모르는 `job_id` 조회는 `404`를 돌려준다.

---

## 1. 설계

### 1.1 모듈 구성

`src/docengine/server/__init__.py` 비대화를 막기 위해 역할을 세 모듈로 나눴다.

- `src/docengine/server/outputs.py`: `/v1/convert`와 `/v1/jobs`가 공유하는 순수 출력 형식 검증(`parse_outputs`, `parse_package_key`)과 패키지 tar·JSON·markdown 직렬화 도우미를 분리했다(구조 변경 커밋 `69dcba1`).
- `src/docengine/server/jobs.py`: 메모리 기반 비동기 작업 저장소(`JobStore`), 작업자 실행 스레드, 보관 시간 만료 정리, 총량·대기 상한, 취소·정상 종료(`SIGTERM`) 연계를 맡는다.
- `src/docengine/server/observability.py`: Prometheus 운영 지표 저장소(`MetricsRegistry`, `DURATION_BUCKETS`, `server_rss_bytes`)와 요청 ID 검증·생성(`resolve_request_id`), 표준 오류 구조화 로그(`StructuredLogger`, `RequestLoggingMiddleware`)를 맡는다.

### 1.2 작업 API와 상태 전이(`src/docengine/server/jobs.py`)

| 경로 | 메서드 | 동작과 응답 |
|---|---|---|
| `/v1/jobs` | `POST` | `/v1/convert`와 같은 입력(`file`, `outputs`, `password`, `key`)과 HMAC·크기 상한(`read_checked`)을 확인한 뒤 즉시 `202`와 `{"job_id", "status_url", "result_url"}`을 돌려준다. `job_id`는 `secrets.token_hex(16)`(128비트 난수, 32자리 16진 문자열)이다 |
| `/v1/jobs/{job_id}` | `GET` | 현재 상태(`queued`·`running`·`succeeded`·`failed`·`cancelled`·`expired`·`deleted`), `created_at`·`started_at`·`finished_at`·`expires_at`, 실패 시 `/v1/convert`와 같은 오류 본문(`{"error", "message"}`)을 돌려준다. 모르는 id(재시작 후 포함)는 `404`와 작업 상태 본문(`{"job_id", "status": "not_found", "message"}`)이다 |
| `/v1/jobs/{job_id}/result` | `GET` | `succeeded`면 `/v1/convert`와 같은 본문·`Content-Type`으로 `200`을 돌려준다. `queued`·`running`·`cancelled`면 `409`, `expired`·`deleted`면 `410`과 작업 상태 본문(`JobStateNotice`), `failed`면 변환 오류의 HTTP 상태와 기존 `ErrorCode` 기반 `{"error", "message"}`를 돌려준다 |
| `/v1/jobs/{job_id}` | `DELETE` | `queued`면 대기열에서 빼고 입력 바이트를 해제한 뒤 `cancelled`로 둔다. `running`이면 해당 작업자를 강제 종료(`handle.kill()`, `pool16` 규칙에 따라 작업자는 교체됨)하고 `cancelled`로 둔다. `succeeded`면 결과를 메모리에서 즉시 지우고 `deleted`로 바꾼다 |

- **조회·삭제 접근 권한과 HMAC 범위**: HMAC 서명 검증은 본문을 보내는 `POST /v1/jobs`에만 적용하고, `GET /v1/jobs/{job_id}`·`GET /v1/jobs/{job_id}/result`·`DELETE /v1/jobs/{job_id}`는 서명하지 않는다. 추측할 수 없는 128비트 난수 `job_id` 자체가 보관 기간 동안 조회·삭제 권한 역할을 하며, `job_id`는 구조화 로그의 `path`·`job_id` 필드에 남으므로 로그를 읽을 수 있는 주체는 보관 시간(`job_retention_seconds`) 동안 변환 결과를 받거나 작업을 삭제할 수 있다. 따라서 표준 오류 로그 열람 권한을 서비스 호출자와 같은 수준으로 제한해야 한다.
- **상태 목록에 `deleted`를 둔 이유**: 지휘자 검토 의견에 따라, 보관 시간(`job_retention_seconds`) 만료로 자동 정리된 상태(`expired`)와 호출자가 `DELETE /v1/jobs/{job_id}`로 결과를 수동 삭제한 상태(`deleted`)를 운영자가 구별할 수 있도록 분리했다. 또한 `src/docengine/errors.py`의 공개 오류 코드 계약(정의서 12.4절)을 지키기 위해 `JOB_NOT_READY`·`NOT_FOUND` 같은 새 오류 코드를 만들지 않고, 작업 상태에 따른 `404`·`409`·`410` 응답은 별도 OpenAPI 스키마 `JobStateNotice` (`{"job_id", "status", "message"}`)로 표현했다.
- **상태 전이**:
  - `queued -> running`: 작업 실행 스레드가 `WorkerPool`에서 실제 작업자를 배정받는 시점(`on_acquired`)에 전이하고 `started_at`·`worker_pid`·`timeout_seconds` 타이머를 시작한다. 배정 직전 취소·종료가 끼어들면 건강한 작업자를 폐기하지 않고 `_return_unused_busy`로 유휴 풀에 되돌린다.
  - `running -> succeeded`: 변환과 출력 직렬화(`outputs_body` 또는 메모리 내 `tar` 조립)가 성공하면 입력 바이트를 해제하고 결과 바이트를 저장하며 `expires_at`을 기록한다.
  - `running -> failed`: 엔진 오류(`ParseError`), 처리 시간 상한 초과(`TIMEOUT`), 정상 종료 시간 초과(`BUSY`) 시 입력 바이트를 해제하고 기존 `ErrorCode`와 메시지를 저장한다.
  - `queued -> failed`: `detect`/준비 단계 오류 또는 `SIGTERM` 정상 종료 진입 시 `BUSY`("변환 서버가 종료 중이라 대기 작업을 중단했다")로 전이한다.
  - `queued|running -> cancelled`: `DELETE` 요청으로 취소한다.
  - `succeeded -> expired`: `job_retention_seconds`가 지나면 배경 정리 스레드 또는 요청 시점 만료 확인이 결과를 메모리에서 지우고 `expired`로 바꾼다.
  - `succeeded -> deleted`: `DELETE` 요청이 결과를 메모리에서 즉시 지우고 `deleted`로 바꾼다.

### 1.3 메모리 보관·총량 규칙

- **총량 계산(`docengine_job_store_bytes`)**: `queued`·`running` 작업이 들고 있는 업로드 본문 바이트와 만료·삭제 전 `succeeded` 작업이 들고 있는 결과 바이트의 합으로 계산한다. 작업이 끝나면(`succeeded`·`failed`·`cancelled`·`expired`·`deleted`) 입력 바이트뿐 아니라 민감 입력(`password`·`package_key`·`filename`)도 즉시 비우며, 비성공 종료·만료·삭제 시에는 결과 바이트 참조도 `None`으로 비우고 `trim_server_heap`을 호출한다.
- **제출·완료 양쪽 상한 검사**: 새 `POST /v1/jobs`가 들어오면 먼저 만료 결과를 정리한 뒤, 대기 작업 수(`queued`)가 `max_queued_jobs` 이상이거나 현재 보관 총량에 새 업로드 크기를 더한 값이 `job_store_max_bytes`를 넘으면(또는 이미 상한 이상이면) `503 BUSY`와 `Retry-After` 머리글로 거절한다. 또한 패키지 tar 조립 중과 완료 결과 저장 직전에도 만료 정리 후 `job_store_max_bytes`를 검사해 저장소 총량이 한순간도 상한을 넘지 않게 막는다. 계산을 마친 결과가 단건으로 상한을 넘으면 `failed`(`LIMIT_EXCEEDED`, HTTP `422`), 다른 작업과 합쳐 상한을 넘으면 `failed`(`BUSY`, HTTP `503`)로 전환하고 버퍼와 바이트를 즉시 해제한다.
- **메타데이터 상한**: 바이트가 해제된 종료 상태 메타데이터는 장기 운영 시 무한 누적을 막기 위해 최근 10,000건(`_MAX_TERMINAL_HISTORY`)까지만 유지한다.

### 1.4 작업자 풀 배정 우선순위와 기아 방지(`src/docengine/server/pool.py`)

- **3단계 우선순위**: `WorkerPool` 대기자 큐를 3단계로 나눴다.
  1. `PRIORITY_SHARED = 0`: `InFlight` 공유·보관 결과의 짧은 출력 생성(`pool.call`, `pool16` 규칙 유지)
  2. `PRIORITY_INTERACTIVE = 1`: 대화형 요청(`/v1/convert`, `/v1/render`, `/v1/ready` 표본 점검)
  3. `PRIORITY_JOB = 2`: 비동기 작업(`/v1/jobs`)
- **동시 작업 수 제한(`max_active_jobs`)**: 비동기 작업 실행 스레드 수를 `max_active_jobs`(기본: `max_active >= 2`이면 `max_active - 1`, `1`이면 `1`)로 묶는다. 예를 들어 `max_active=4`이면 대형 작업이 큐를 채워도 최대 3개 작업자만 쓰므로 최소 1개 작업자가 대화형 요청에 항상 남는다. 또한 작업은 대화형 `Gate` 대기열을 쓰지 않으므로 작업 적체가 `/v1/convert`의 `503 BUSY`를 일으키지 않는다.
- **기아 방지**: 대화형 요청이 끊임없이 들어와 모든 작업자를 점유하는 상황에서도 대기 작업이 영원히 배정되지 못하는 기아를 막기 위해, 대기 작업이 있을 때 대화형 요청에 연속으로 먼저 내주는 횟수를 `MAX_INTERACTIVE_STREAK_WITH_WAITING_JOB = 4`회로 제한하고 다음 1회는 대기열 맨 앞 작업에 배정한다(`tests/unit/server/test_jobs.py`와 `tests/acceptance/test_req_srv_034_jobs.py`에서 검증).

### 1.5 정상 종료(`SIGTERM` drain)와의 관계

1. `SIGTERM`이 도착하면 신호 처리기는 잠금 없이 `drain.begin_drain()`만 켜고 이벤트 루프에 `drain_and_signal()`을 예약한다(신호 처리기 교착 방지). 즉시 `/v1/ready`는 `503`, 새 `POST /v1/convert`·`POST /v1/render`·`POST /v1/jobs`는 `503`(`BUSY`, `Retry-After`)이 된다.
2. `drain_and_signal()`이 `jobs.begin_drain()`을 호출해 대기 중(`queued`) 작업과 작업자 배정 대기 중(`_acquiring`) 작업을 모두 `failed`(`BUSY`, 서버 종료 메시지)로 전환하고 입력 바이트를 해제한다.
3. 이미 실행 중인(`running`) 작업 수는 `on_running_change`로 `_DrainState`에 반영돼, 진행 중 동기 요청과 실행 중 작업이 모두 `0`이 될 때까지 `effective_drain_seconds`(기본 `timeout_seconds`) 안에서 기다린다. 시간이 지나면 남은 요청과 실행 중 작업을 모두 중단(`stop_active`)하고 풀을 닫아 자손 프로세스를 `0`으로 남긴다. 다만 실행 중이던 작업이 `drain` 시간 안에서 정상 완료되더라도 진행 중 요청·작업 수가 `0`이 되자마자 서버가 종료하므로 그 결과는 받아 갈 수 없으며(작업은 인스턴스 메모리에 묶임), 호출자는 새 인스턴스에 다시 제출해야 한다.

---

## 2. 새 설정값과 근거

모든 새 설정값은 `docengine serve` 옵션과 환경 변수(`DOCENGINE_SERVER_*`, `DOCENGINE_LOG_FORMAT`)로 바꿀 수 있으며, 명령줄 옵션이 환경 변수보다 우선한다. 잘못된 값은 시작 시 종료 코드 `2`로 거절한다.

| `ServerConfig` 필드 | `docengine serve` 옵션 | 환경 변수 | 기본값 | 근거 |
|---|---|---|---|---|
| `job_retention_seconds` | `--job-retention-seconds` | `DOCENGINE_SERVER_JOB_RETENTION_SECONDS` | `600.0` | **검증 안 됨**: 비동기 작업 제출 뒤 호출자가 결과를 회수할 10분 여유(과제 기본값, 운영 패턴 측정 전) |
| `job_store_max_bytes` | `--job-store-max-bytes` | `DOCENGINE_SERVER_JOB_STORE_MAX_BYTES` | `1073741824` (1GiB) | **검증 안 됨**: 서버 본체(~150MiB)와 작업자 풀 위에 둔 1GiB 메모리 예산(과제 기본값, 컨테이너 메모리 예산은 `deploy16`에서 확정) |
| `max_queued_jobs` | `--max-queued-jobs` | `DOCENGINE_SERVER_MAX_QUEUED_JOBS` | `64` | **검증 안 됨**: 대형 문서 수십 건 대기를 수용하되 과도한 대기를 막는 상한(과제 기본값) |
| `max_active_jobs` | `--max-active-jobs` | `DOCENGINE_SERVER_MAX_ACTIVE_JOBS` | `None` (`max_active>=2`면 `max_active-1`, `1`이면 `1`) | **측정 검증**: `max_active=4`에서 `max_active_jobs=3`으로 실행한 B-11 10분 측정에서 대형 작업 183건 처리와 동시에 소형 `hwpx` p95 `1.47s`·`pdf` p95 `1.89s`를 달성함 |
| `log_format` | `--log-format` | `DOCENGINE_LOG_FORMAT` | `"json"` | 로그 수집기 파싱용 기본 `json`, 사람 확인용 `text` 지원 |

---

## 3. 운영 지표(`/metrics`)와 구조화 로그 형식

### 3.1 Prometheus 지표 표(`GET /metrics`)

기존 대시보드·경보 호환을 위해 `docengine_requests_total{format}`, `docengine_failures_total`, `docengine_duration_seconds`는 `154e789`의 `/v1/convert` 기준 이름·라벨·집계 뜻(`/v1/jobs` 미포함)을 그대로 유지했고, `docengine_queue_length`는 대화형·작업의 합(`docengine_active + docengine_waiting`)으로 둔다. 새 히스토그램 `docengine_request_duration_seconds`만 입장 전 거절(`503`·`413`·`401`), 입력 검증 실패(`400`·`415`), 실행 중 취소된 작업을 빼고 실제 수행된 변환(성공·실패)만 기록한다(baseline16 B-12 (3)).

| 지표 이름 | 형식 | 라벨 | 구분 | 뜻 |
|---|---|---|---|---|
| `docengine_queue_length` | gauge | 없음 | 호환 유지 | 전체 적체 수(`docengine_active + docengine_waiting`, 대화형 + 비동기 작업 합) |
| `docengine_requests_total` | counter | `format` | 호환 유지 | `/v1/convert` 형식별 성공 변환 수(`/v1/jobs` 제외) |
| `docengine_failures_total` | counter | 없음 | 호환 유지 | `/v1/convert` 실패 수(`/v1/jobs` 제외) |
| `docengine_duration_seconds` | summary | 없음 | 호환 유지 | `/v1/convert` 요청 처리 시간 합·건수(`drain` 진입 전 503 제외, `try` 진입 요청 전체, `/v1/jobs` 제외) |
| `docengine_http_requests_total` | counter | `endpoint`, `format`, `status` | 신규 | 엔드포인트·형식·HTTP 상태 코드별 요청 수 |
| `docengine_errors_total` | counter | `endpoint`, `code` | 신규 | 엔드포인트·오류 코드별 실패 수(`503` 거절도 `code="BUSY"`로 집계) |
| `docengine_request_duration_seconds` | histogram | `endpoint`, `format`, `le` | 신규 | 실제 변환 소요 시간 히스토그램(성공·실패 변환만, 503·413·401 입장 전 거절·400·415 입력 검증·취소 작업 제외) |
| `docengine_active` | gauge | 없음 | 신규 | 현재 실행 중인 변환 수(대화형 + 비동기 실행 작업) |
| `docengine_waiting` | gauge | 없음 | 신규 | 현재 대기 중인 변환 수(대화형 대기 + 비동기 대기 작업) |
| `docengine_jobs` | gauge | `state` | 신규 | 상태별(`queued`·`running`·`succeeded`·`failed`·`cancelled`·`expired`·`deleted`) 작업 수 |
| `docengine_job_store_bytes` | gauge | 없음 | 신규 | 작업 저장소가 현재 메모리에 들고 있는 업로드·결과 바이트 합 |
| `docengine_worker_recycles_total` | counter | `reason` | 신규 | 교체 사유별(`max_jobs`·`rss`·`vm_growth`·`limit_exceeded`·`killed`·`crash`·`idle_dead`) 작업자 교체 수 |
| `docengine_worker_start_failures_total` | counter | 없음 | 신규 | 작업자 시작 실패 누적 수 |
| `docengine_ready` | gauge | 없음 | 신규 | `/v1/ready` 준비 여부(`1` 준비됨, `0` 준비 안 됨·종료 중) |
| `docengine_server_rss_bytes` | gauge | 없음 | 신규 | 서버 본체 프로세스 RSS(바이트) |

- **히스토그램 버킷 근거(`0.1`~`600`초, 13구간 + `+Inf`)**: `0.1`, `0.25`, `0.5`, `1`, `2.5`, `5`, `10`, `20`, `30`, `60`, `120`, `300`, `600`초로 정했다. `pool16.md` 4절과 `README.md` 측정 기준에서 소형 `hwpx`(p50 `0.037s`)·`pdf`(`0.187s`)·`hwp`(`0.443s`), 오피스/OCR(`1.0~6.0s`), 대형 문서 p95~p99(`13~30s`), 16,384쪽 초대형 문서(`78~131s`), 기본 처리 상한(`300s`), 여유 상한(`600s`) 구간을 고르게 덮도록 배치했다.

### 3.2 구조화 로그 형식(`stderr`, `DOCENGINE_LOG_FORMAT=json|text`)

- `X-Request-Id` 검증 규칙: 요청 머리글이 `^[A-Za-z0-9_-]{1,128}$`에 맞으면 그대로 쓰고, 없거나 어긋나면 128비트 난수(`secrets.token_hex(16)`)를 새로 만들어 응답 머리글 `X-Request-Id`로 돌려준다.
- 출력 시점: 모든 HTTP 요청 종료 시 1줄, 비동기 작업은 제출(`POST /v1/jobs`)과 완료(`JOB /v1/jobs/{job_id}`) 시점에 같은 `request_id`·`job_id`로 각각 1줄을 표준 오류에 쓴다.
- `uvicorn` 접근 로그 중복 방지: 앱 `lifespan`이 시작할 때 `logging.getLogger("uvicorn.access").disabled = True`로 끄고 종료 시 복원한다. 따라서 `docengine serve`와 직접 `uvicorn` 실행 모두에서 기본 접근 로그가 겹치지 않는다.
- `text` 형식 줄바꿈·제어문자 이스케이프와 `job_id` 정제: `DOCENGINE_LOG_FORMAT=text`에서는 `\n`·`\r`·`\t`·공백·제어문자를 이스케이프해 `%0A` 등이 담긴 경로로 가짜 로그 줄을 주입하지 못하게 막는다. 또한 작업 조회·삭제 경로의 `job_id` 로그 필드는 실제로 존재하는 작업이거나 32자리 16진 형식(`^[0-9a-f]{32}$`)일 때만 채워 임의 사용자 입력이 `job_id`를 오염시키지 않게 한다.
- **금지 필드**: 원본 내용·파일 이름·암호·HMAC 서명은 로그에 기록하지 않는다.

| 필드 | 자료형 | 설명 |
|---|---|---|
| `ts` | string | UTC ISO-8601 시각 |
| `request_id` | string | 검증·생성된 요청 ID(`X-Request-Id`와 동일) |
| `method` | string | HTTP 메서드(`POST`·`GET`·`DELETE` 등) 또는 비동기 작업 완료 시 `"JOB"` |
| `path` | string | 요청 경로(작업 id를 그대로 포함, 쿼리 문자열 제외) |
| `status` | integer | HTTP 상태 코드(작업 완료 로그는 성공 `200`, 실패는 오류 HTTP 상태, 취소 `409`) |
| `error_code` | string \| null | 오류 코드(없으면 `null`) |
| `format` | string \| null | 판별된 문서 형식(없으면 `null`) |
| `bytes_in` | integer | 수신한 요청·문서 바이트 수 |
| `duration_ms` | number | 총 처리 시간(밀리초, 소수 첫째 자리 반올림) |
| `ttfb_ms` | number \| null | 첫 응답 바이트 송신까지 시간(밀리초, 비동기 완료 로그는 `null`) |
| `worker_pid` | integer \| null | 변환을 수행한 작업자 프로세스 PID(없으면 `null`) |
| `shared` | boolean | `InFlight` 공유 또는 보관 캐시 재사용 여부 |
| `job_id` | string \| null | 관련 작업 ID(작업 경로·완료 로그 외에는 `null`) |

---

## 4. 시험 목록과 고치기 전 실패(RED)·변이 검출

새 요구사항 3건(`REQ-SRV-034`, `REQ-SRV-035`, `REQ-SRV-036`)을 `docs/spec/requirements.yaml`에 추가하고(총 242건 → 245건), 요구사항 추적 기대값 세 곳(`tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`)을 별도 커밋(`60113b0`)으로 갱신했다.

| 파일 | 검증 항목 | 건수 |
|---|---|---:|
| `tests/acceptance/test_req_srv_034_jobs.py` | 제출·상태·결과·패키지 암호화·128비트 난수 ID·재시작 후 404·완료 후 민감 입력 제거, HMAC·크기·필드 검증, 실행 중 409·실패 오류 본문·총량 0 복구, 보관 만료 `expired`와 메모리 해제, 총량·대기 상한 초과 503(`BUSY`·`Retry-After`)·`DELETE` 해제·결과 크기 상한 초과 `failed`(`LIMIT_EXCEEDED`), 대기·실행 중 취소 뒤 작업자 교체·총량 0 복구, `timeout_seconds` 초과 `TIMEOUT`·총량 0 복구, 대화형 우선 배정(`max_active_jobs` 및 동일 풀 대기열 선점), 연속 대화형 부하 속 작업 기아 방지, 실제 `docengine serve` SIGTERM 시 대기 작업 `failed(BUSY)`·실행 작업 drain 200 완료 로그·자손 0, 작업 중 `TMPDIR`·작업 폴더 무파일·무스풀(REQ-SRV-020) | 12 |
| `tests/acceptance/test_req_srv_035_metrics.py` | 401·413·503 입장 전 거절의 `docengine_errors_total` 집계 및 히스토그램 미포함, 호환 지표 유지, 히스토그램 버킷 단조성, `docengine_active`·`waiting`·`queue_length`·`jobs{state}`·`job_store_bytes`·`ready`·`server_rss_bytes`, 작업자 교체 사유(`max_jobs`·`idle_dead`)와 시작 실패(`docengine_worker_start_failures_total`), `154e789` 호환 `docengine_duration_seconds`·`requests_total`·`failures_total` 정밀 개수 대조 및 실행 중 취소 작업 히스토그램 제외 | 4 |
| `tests/acceptance/test_req_srv_036_logging.py` | `X-Request-Id` 유효 왕복·누락 생성·부정확 헤더 교체, 13개 JSON 필드와 금지 필드(파일 이름·문서 본문·암호·HMAC 서명) 미노출, 작업 제출·완료 2줄 로그 및 동일 `request_id`, `DOCENGINE_LOG_FORMAT=text`·줄바꿈 이스케이프·미등록 `job_id` 미오염·실제 `uvicorn` 중복 접근 로그 없음, OpenAPI 경로·메서드·`JobCreated`/`JobStatus`/`JobStateNotice`/`Error` 스키마·`/metrics` 전 지표·13개 로그 필드·`docs/api/README.md` 일치 계약 시험 | 5 |
| `tests/unit/server/test_jobs.py` | `WorkerPool` 3단계 우선순위(`shared > interactive > job`)와 연속 4회 뒤 기아 방지 | 2 |
| `tests/unit/server/test_observability.py` | `MetricsRegistry` 히스토그램 버킷·라벨·전체 사유/상태 출력, `resolve_request_id` 경계값 검증 | 2 |
| `tests/unit/server/test_config.py` | 새 작업·로그 설정 기본값·CLI/환경 변수 우선순위·잘못된 값 거부(종료 코드 2) 확장 | 41 |

### 고치기 전 실패(RED) 출력 요약

원자료: `data/bench/jobs16/red_step{1,2,3,4}.txt`.

- **1단계(`test_req_srv_034_jobs.py`, 구현 전 `69dcba1`)**: `10 failed in 3.22s` — `POST /v1/jobs`에서 `AssertionError: assert 404 == 202`(7건), 새 설정 인자 `TypeError`(2건), `Not Found` JSON 파싱 오류(1건).
- **2단계(`test_req_srv_035_metrics.py`, 구현 전 `80f1da7`)**: `3 failed in 4.19s` — `KeyError: 'docengine_errors_total{code="UNAUTHORIZED",endpoint="/v1/convert"}'`, `KeyError: 'docengine_ready'`, `KeyError: 'docengine_worker_recycles_total{reason="max_jobs"}'`.
- **3단계(`test_req_srv_036_logging.py`, 구현 전 `a419740`)**: `4 failed in 1.48s` — `KeyError: 'x-request-id'`(3건), `AssertionError: assert ''`(표준 오류 구조화 로그 미출력, 1건).
- **4단계(계약 시험, 문서 갱신 전 `2a732a3`)**: `1 failed in 0.83s` — `AssertionError: openapi.yaml에 지표 docengine_job_store_bytes이 없다`.
- **변이(mutation) 검출 및 라운드 1 검토 보강 확인**:
  - `WorkerPool._job_due_locked = lambda self: False`(기아 방지 무력화) → `test_pool_prevents_job_starvation_after_interactive_streak_limit`가 `AssertionError: assert 7 <= 4`로 실패.
  - `REQUEST_ID_PATTERN = re.compile(r".*")`(헤더 검증 무력화) → `test_resolve_request_id_accepts_valid_and_replaces_invalid`가 `AssertionError: assert '' != ''`로 실패.
  - **S1 `legacy_metrics.py` 대조(`154e789` vs 수정 후)**: 같은 `/v1/convert` 6건(`[200, 400, 415, 413, 401, 415]`)에서 두 판 모두 `docengine_queue_length 0`, `docengine_requests_total{format="txt"} 1`, `docengine_failures_total 3`, `docengine_duration_seconds_count 6`으로 4줄이 완전히 일치했다.
  - **S1 신규 `035` 시험 RED(`9e24469`)**: `test_req_srv_035_legacy_duration_matches_154e789_and_cancelled_job_excluded_from_histogram`을 `9e24469` 코드에서 돌리면 `AssertionError: assert 2.0 == 7.0`(`1 failed in 0.63s`)으로 실패한다.
  - **O3 검토자 실행 중 덮어쓰기 4종(`data/check-review/mut/sitecustomize.py`, 원자료 `data/bench/jobs16/r1_mut_results.txt`)**:
    - `REVIEW_MUT=job_as_interactive`: `test_req_srv_034_interactive_convert_preempts_waiting_job_on_same_worker_pool` → `AssertionError: 대화형 요청이 대기 작업 j1보다 먼저 배정되지 않았다` (`1 failed in 4.20s`).
    - `REVIEW_MUT=leak_failed`: `test_req_srv_034_result_is_409_while_running_and_returns_error_when_failed` → `AssertionError: assert 21 == 0` (`app.state.jobs.store_bytes`, `1 failed in 1.59s`).
    - `REVIEW_MUT=leak_cancelled`: `test_req_srv_034_delete_cancels_queued_and_running_job_and_recycles_worker` → `AssertionError: assert 585018 == 0` (`app.state.jobs.store_bytes`, `1 failed in 1.34s`).
    - `REVIEW_MUT=drain_ignores_jobs`: `test_req_srv_034_sigterm_fails_queued_jobs_and_drains_running_jobs` → `AssertionError: assert 503 == 200` (`job_events[j1["job_id"]]["status"]`, `1 failed in 1.46s`).

---

## 5. 측정 비교표(`tools/stress`, 커밋 `5c03068`, 포트 `18163`)

모든 측정은 `git archive 5c03068` 사본을 `PYTHONPATH`에 두고 `TMPDIR=data/tmp`, `DOCENGINE_SOFFICE_COMMAND`(Docker LO `docengine-lo:26.2.6`), `DOCENGINE_OCR_MODEL_DIR=data/models/ocr`, 시드 `16`, 안정화 대기 `30초` 조건으로 실행했다(시작 시 가용 메모리 `20,807 MiB`, 원자료: `data/bench/jobs16/{jobs-5c03068,hostile-5c03068,load-5c03068}`).

### 5.1 B-11 재현 비교: 큰 문서(`/v1/jobs`, c=4) + 작은 `hwpx`·`pdf`(`/v1/convert`, c=4), 10분

원자료: `data/bench/jobs16/jobs-5c03068/summary.json`, 비교 기준: `docs/mission/baseline16.md` 3.2절·6절 B-11(`expanded_c16`, `max_active=4`).

| 형식 | 기준선 `expanded_c16` p50 / p95 / p99 / max(s) | **jobs16 B-11 (`max_active=4`, `max_active_jobs=3`) 요청(성공) / p50 / p95 / p99 / max(s)** | 변화(p95 / p99 / max) |
|---|---|---|---|
| `hwpx` (작은 문서 `/v1/convert`) | 0.952 / 5.248 / 9.346 / **29.14** | 1,406 (실패 0, 503 0) / **0.213 / 1.468 / 1.888 / 2.862** | **-72.0% / -79.8% / -90.2%** |
| `pdf` (작은 문서 `/v1/convert`) | 1.452 / 5.272 / 19.547 / **32.09** | 2,454 (실패 0, 503 0) / **0.543 / 1.888 / 2.424 / 3.519** | **-64.2% / -87.6% / -89.0%** |
| 큰 문서(상위 5% 8종, `/v1/jobs` c=4) | (동기 `/v1/convert`에 혼재) | **183건 제출·183건 성공(실패 0, 503 0)**, `18.13 문서/분`, 제출 p50 `0.022s`·p95 `0.079s`, 완료 p50 `14.93s`·p95 `28.00s`·max `33.39s` | 연속 대화형 3,860건 중 기아 0건 |

- **비교 조건 차이(명시)**: 기준선 `expanded_c16`은 37건 전체 표본(대형·소형 혼재)을 동기 `/v1/convert` 단일 경로에 동시 16으로 보낸 값이고, 이번 `jobs` 시나리오는 같은 `max_active=4, max_waiting=32` 조건에서 크기 상위 5% 대형 문서 8건은 `/v1/jobs`(동시 4, `max_active_jobs=3`)로 분리하고 작은 `hwpx`·`pdf` 11건은 `/v1/convert`(동시 4)로 보낸 값이다(작업 완료 뒤 결과를 `DELETE`로 회수). 또한 `jobs-5c03068` 측정은 `unique_filenames=False`로 돌아 작은 문서 요청 3,860건 가운데 1,227건(`31.8%`)이 `InFlight` 결과 공유로 처리됐고, 출발 커밋 `154e789`에서 같은 `c4+c4` 조합을 모두 `/v1/convert`로 보낸 대조 측정은 수행하지 않아 동시 수 차이(`16 → 8`)와 작업 API 분리 효과를 따로 갈라내지는 못했다.
- **자원·지표·로그 검증(`jobs-5c03068`)**:
  - 서버 RSS 시작 `55.49MiB` → 최대 `166.47MiB` → 30초 안정화 후 **`86.41MiB`**, 전체 RSS 최대 `2,173.6MiB`(기준선 `4,735.4MiB` 대비 `-54.1%`).
  - 안정화 시점 잔류: 유휴 풀 작업자 `4`, 좀비 `0`, `soffice` `0`, Docker LO 증분 `0`, `docengine_job_store_bytes=0`, `docengine_active=0`, `docengine_waiting=0`, `docengine_ready=1`, `docengine_worker_start_failures_total=0`, `docengine_worker_recycles_total` `max_jobs=35`·`vm_growth=7`·`crash=0`·`killed=0`·`limit_exceeded=0`.
  - `server.log` 전수 검증: 유효한 13개 필드 JSON 로그 **14,347줄**, 비JSON 0줄, `uvicorn.access` 중복 0줄.

### 5.2 `load` 회귀 비교(`expanded(4x32)`, c=4·8, 5분)

원자료: `data/bench/jobs16/load-5c03068/{expanded_c4,expanded_c8}/summary.json`, 비교 기준: `docs/mission/pool16.md` 4.1절(`91e99b1`, 10분).

| 판 / 동시 수 | 시간 | 성공 / 실패 / 503 | 표면 처리량(문서/분) | **고유 처리량(문서/분)** | `InFlight` 공유 비율 | p50 / p95 / p99(s) | 서버 RSS 유휴30초(MiB) | 전체 RSS 최대(MiB) | 30초 뒤 자손/좀비/LO |
|---|---:|---|---:|---:|---:|---|---:|---:|---|
| pool16(`91e99b1`) c=4 | 10m | 885 / 0 / 0 | 86.83 | 72.21 | 18.4% (163/885) | 0.993 / 13.498 / 18.811 | 127.7 | 2,638.0 | 4 / 0 / 0 |
| **jobs16(`5c03068`) c=4** | 5m | **421 / 0 / 0** | 81.41 (-6.2%) | **73.10 (+1.2%)** | 10.2% (43/421) | 1.006 / 15.610 / 19.586 | **97.6 (-23.6%)** | **1,866.9 (-29.2%)** | **4 / 0 / 0** |
| pool16(`91e99b1`) c=8 | 10m | 1,551 / 0 / 0 | 152.03 | 82.73 | 45.6% (707/1,551) | 1.124 / 14.732 / 19.966 | 146.1 | 2,376.4 | 4 / 0 / 0 |
| **jobs16(`5c03068`) c=8** | 5m | **661 / 0 / 0** | 126.93 (-16.5%) | **95.63 (+15.6%)** | 24.7% (163/661) | 1.661 / 16.839 / 21.673 | 153.8 (+5.3%) | **2,316.8 (-2.5%)** | **4 / 0 / 0** |

- **5% 초과 차이 원인 분석**:
  1. **순수 변환 능력(고유 처리량)은 악화되지 않고 오히려 개선됐다**: `expanded_c4`는 `72.21 → 73.10 문서/분`(**+1.2%**), `expanded_c8`은 `82.73 → 95.63 문서/분`(**+15.6%**)으로 늘었고, 전체 최대 RSS도 `2,638.0 → 1,866.9 MiB`(**-29.2%**)로 줄었다.
  2. **표면 처리량(-6.2%·-16.5%)과 p50·p95(+14~15%) 차이 원인**: `pool16`의 `load` 측정 커밋(`91e99b1`)과 이번 `5c03068` 사이에는 (가) `pool16` 후속 커밋 `47b2c7a`(ONNX CPU 아레나 축소, `VmSize` 조기 교체 제거, 이미지 건당 `+0.08초`)와 (나) `harden16`(`aef87a8`, ZIP 경계·중복·압축비·XML 깊이·PDF 순환 사전 검사)이 합쳐졌으며, 측정 길이도 10분에서 5분으로 절반이다. `VmSize` 조기 교체가 사라지고 처리 위상이 달라지면서 37건 고정 파일명 표본에서 발생하는 `InFlight` 결과 공유 비율이 c=4에서 `18.4% → 10.2%`, c=8에서 `45.6% → 24.7%`로 크게 줄었다(`baseline16.md` 3.1절이 지적한 표면 처리량 변동 요인). 실제로 작업자가 추가 시간을 쓰지 않고 0초에 끝나는 공유 응답이 절반 가까이 줄고 고유 변환 비중이 높아지면서 표면 처리량은 내려가고 p95(대형 `hwp`·`docx` 꼬리)는 상대적으로 올라갔으나, 실제 서버의 고유 문서 변환 처리량과 메모리 효율은 `pool16`보다 나아졌다.
  3. **`server.log` 오버헤드 확인**: `load_c4`(457줄)·`load_c8`(697줄) 모두 유효한 JSON 한 줄 로그였고, 요청당 미들웨어·지표 기록 오버헤드는 1ms 미만(`GET /v1/health` 0.4~1.0ms)이다.

### 5.3 깨진·악성 입력 묶음(`hostile`, 54건)

원자료: `data/bench/jobs16/hostile-5c03068/summary.json`, `summary.md`.

- **총 54건 전송 및 직후 카나리 54건**: **서버 생존 54/54**, **카나리 회복 54/54**, **XXE 노출 0/54**.
- `harden16`의 B-01~B-06 차단(`zipbomb_*` 0.001초 `422 CORRUPT`, `zipbomb_many_members_docx` 0.61s `422 LIMIT_EXCEEDED`, `trunc10/50_docx` 0.001초 `422 CORRUPT`, `xml_deep_nested_hwpx` 0.001초 `422 LIMIT_EXCEEDED`, `pdf_many_pages` 0.014초 `422 LIMIT_EXCEEDED`, `pdf_cyclic_refs` 0.020초 `422 CORRUPT`)이 모두 그대로 유지됐다.
- 30초 안정화 뒤 잔류: 서버 RSS `60.0MiB`(`62,894,080 B`), 유휴 풀 작업자 `2`, 좀비 `0`, `soffice` `0`, Docker LO 증분 `0`.

---

## 6. 확인하지 못한 것과 한계

- **macOS·Windows 실행 미검증**: 이번 구현과 측정은 리눅스 x86_64 환경에서 수행했다. `observability.py`의 `server_rss_bytes()`는 비리눅스에서 `psutil` → `resource.getrusage` → `0` 순으로 폴백하고 `SIGTERM` 등록은 `hasattr(signal, "SIGTERM")`로 가드했지만, macOS와 Windows 실기에서는 직접 실행해 검증하지 못했다.
- **기본 보관 시간(600초)·1GiB 총량 실운영 검증**: 자동 시험은 짧은 보관 시간(`0.35초`)과 작은 총량 상한(`512B`)으로 경계 동작을 확인했고, 10분 B-11 측정은 결과를 회수 직후 `DELETE`로 비웠다. 600초 보관·1GiB 상한을 실트래픽에 맞춰 튜닝하는 일은 운영 환경(컨테이너 메모리 예산, `deploy16`)과 함께 다시 확인해야 한다.
- **인스턴스 간 작업 공유 미지원**: `/v1/jobs`는 디스크 미기록(REQ-SRV-020)과 무상태 서버 제약을 지키기 위해 인스턴스 프로세스 메모리에만 작업을 둔다. 여러 대의 서버를 부하 분산기 뒤에 둘 때 특정 인스턴스에 제출한 작업을 다른 인스턴스에서 조회하면 `404`가 나므로, 다중 인스턴스 배포 시에는 작업 경로에 스티키 세션(같은 `job_id`를 제출한 인스턴스로 보내는 라우팅) 또는 별도 배포 구성(`deploy16`) 안내가 필요하다.
- **말뭉치 전체 재측정**: 공통 규칙에 따라 말뭉치 전체 품질·성능 재측정은 `together16`이 맡으며 이 노드에서는 수행하지 않았다.

---

## 7. 합친 뒤 고친 시험

`develop`(`220bec7`)에 합친 뒤 `together16` 전체 시험·고부하 구간에서 `tests/acceptance/test_req_srv_034_jobs.py`의 `test_req_srv_034_interactive_convert_preempts_waiting_job_on_same_worker_pool`이 드물게 실패하는 결함(`d1`)과 같은 꼴의 시간·입력 크기 의존 시험 6건을 함께 고쳤다(커밋 `5ace434`·`155a0bc`, 서버 코드 `src/` 변경 없음).

- **원인**: 선점 시험은 CSV 2만 줄 작업(`j0`, 이 기계 실측 약 `633ms`)이 작업자 2를 붙든 동안 다음 작업(`j1`)과 대화형 요청이 `WorkerPool` 대기열에 들어간다고 가정했다. 부하가 높을 때 `j1`이 `pool.run`에 닿기 전에 `j0`이 먼저 끝나 작업자를 돌려주면 `_waiters` 대기 조건이 20초 안에 채워지지 않았다. 완료 시각 차이(`< 0.2초`) 단언과 시작 시 한 번 도는 `ReadinessMonitor` 배경 표본 점검도 부하 아래 경합 요인이었다.
- **수정한 방법**:
  - **인프로세스 시험 6건**: 시험 파일 안에만 `_PoolController`를 두고 `app.state.pool.run`의 `on_acquired` 콜백을 감싸 작업자를 배정받은 순간 파일 이름을 기록한다. 지정한 파일 이름의 작업자는 시험이 `threading.Event`를 열거나 취소·시간 초과로 `kill`이 불릴 때까지 `optional_result` 진입을 보류하며, 20초 보류 상한을 넘기면 `controller.hold_timeouts()`에 기록하고 `ParseError(ErrorCode.ENGINE_CRASH, ...)`를 올려 서버의 `TIMEOUT` 시험과 섞이지 않게 분리하고 각 시험 끝에서 `hold_timeouts() == []`를 단언한다. `ReadinessMonitor.start`는 꺼 시작 표본 점검의 대기열 개입을 막았다. 선점 시험은 `blocker.txt`를 붙든 채 `j0.txt`만 놓아 작업자 1개만 비우고 배정 순서가 `["blocker.txt", "j0.txt", "urgent.txt", "slow_job.txt"]`인지 단언한다.
  - **서브프로세스 `SIGTERM` 시험 1건**: 외부 실행 중 덮어쓰기(`PYTHONPATH`의 `sitecustomize.py`)를 가리지 않도록 서브프로세스를 `python -c` 시험 전용 부트스트랩으로 띄워 `WorkerPool.run`에서 `run.txt`를 해제 파일이 생기거나 `kill`·`stop_event`가 올 때까지 보류하고 보류 진입 시 표시 파일을 만든 뒤 `docengine.cli.main`을 실행한다. 시험은 표시 파일과 `running` 확인 → `j2` 제출·`queued` 확인 → `SIGTERM` → `/v1/ready` `503`(20초 상한)·`j3` `503`·`j2` `failed(BUSY)`(20초 상한) 확인 → 해제 파일 생성 → `proc.wait`와 로그(`j1` `200`, `j2` `503`) 확인 순으로 진행한다.
- **함께 고친 같은 파일의 시간·입력 크기 의존 시험 6건**:
  1. `test_req_srv_034_result_is_409_while_running_and_returns_error_when_failed` — CSV 2.5만 줄 대신 `slow.txt`를 보류해 실행 중 `409`를 결정적으로 확인했다.
  2. `test_req_srv_034_store_byte_limit_and_queue_limit_reject_with_503_and_retry_after` — 대기 상한 구간에서 CSV 3.5만 줄 대신 `s1.txt`를 보류해 `503 BUSY`를 확인했다.
  3. `test_req_srv_034_delete_cancels_queued_and_running_job_and_recycles_worker` — CSV 4.5만 줄 대신 `run.txt`를 보류하고 `DELETE`로 실제 작업자 종료·교체를 확인했다.
  4. `test_req_srv_034_timeout_fails_job_with_timeout_and_recycles_worker` — CSV 6만 줄 대신 `slow.txt`를 보류해 `timeout_seconds=0.4` 초과와 작업자 교체를 확인했다.
  5. `test_req_srv_034_interactive_convert_gets_worker_while_jobs_fill_max_active_jobs` — CSV 4.5만 줄과 `elapsed < 1.5` 단언을 없애고 `slow0.txt`의 `running` 상태와 배정 기록(`"slow0.txt" in controller.grant_order()`)을 기다린 뒤 대화형 `small.txt` 완료와 배정 순서(`["slow0.txt", "small.txt"]`)를 확인했다.
  6. `test_req_srv_034_sigterm_fails_queued_jobs_and_drains_running_jobs` — CSV 3.5만 줄과 짧은 5초 대기 대신 `python -c` 부트스트랩 보류(표시·해제 파일)와 20초 대기로 `SIGTERM` drain을 확인했다.
- **검증(원자료 `data/bench/jobs16/d1-r2/{standalone20,loaded30_7tests,loaded20,mutations,final_check}.txt`)**:
  - 수정한 7건 부하 30회 반복: 파이썬 바쁜 반복 10개 아래 1분 부하 `8.14`(시작) → `15.32`(10회) → `15.79`(20회) → `19.13`(끝)에서 **`30/30` 통과(실패 `0`)**했다.
  - 선점 시험 40회 반복: 단독 **`20/20`(실패 `0`)**, 이어진 부하(1분 부하 `19.13` → `19.86` → `18.78`) 아래 **`20/20`(실패 `0`)**으로 총 **`40/40`** 통과했다.
  - 덮어쓰기 8종 검출: 우선순위 변이 3종(`swap_priority`·`job_as_interactive`·`job_first`)은 모두 배정 순서 단언(`At index 2 diff: 'slow_job.txt' != 'urgent.txt'`)으로 실패했고, `ignore_max_active_jobs`(`assert 'running' == 'queued'`), `drain_ignores_jobs`(`assert 503 == 200`), `leak_failed`(`assert 21 == 0`), `leak_cancelled`(`assert 22 == 0`), `skip_recycle_after_cancel`(`DELETE`·`timeout` 시험 모두 `replacements` 대기 실패)까지 8종 모두 검출됐다.
