# pool16 — 변환 서버 작업자 풀·감독·준비 상태·정상 종료 기록

`mission-10` 노드 **pool16**의 설계, 구현, 시험, 기준선 도구(`tools/stress`) 재측정 결과를 정리한 기록이다. 이 노드는 `docs/mission/baseline16.md` 6절의 실패·위험 목록 가운데 **B-07·B-08·B-09·B-10**을 맡는다. 출발 커밋은 `1cc7838`(`develop`, `baseline16` 병합 커밋)이며, 작업 브랜치는 `mission/pool16`, 전체 `load`/`soak`/`hostile` 재측정 커밋은 **`91e99b1`**, 1차 검토 보완(`S1`·`O1`~`O3`·`m1`·`m2`·`m4`·`m5`·`m6`·`m8`) 반영 코드 커밋은 **`47b2c7a`**이다.

- **유지한 범위 밖 계약**: 파이썬 API(`docengine.api`, `docparse` 호환 계층)와 명령줄 변환(`docengine md`·`chunk`·`package` 등)은 기존과 같이 문서마다 새 자식 프로세스를 띄운다. 작업자 풀은 변환 서버(`docengine serve` / `docengine.server.create_app`)에만 적용했다. `docengine.engines.run`의 시그니처와 반환 계약, 형식 엔진(`src/docengine/engines/*/`), 정본 출력 바이트, 서버 기본값(`max_active=2`, `max_waiting=8`)은 바꾸지 않았다.

---

## 1. 설계

### 1.1 작업자 풀 구조와 프로세스 수 불변식(`src/docengine/server/pool.py`)

`WorkerPool`은 `ServerConfig.max_active`와 같은 수의 엔진 작업자 프로세스를 미리 띄워 두고, 서버 안의 모든 엔진 실행(`_PoolRunner.start_engine`)과 공유·보관 결과의 출력 생성(`_PoolRunner.start_call`, 기존 `CappedCall` 경로)을 이 풀의 작업자에서 처리한다.

- **프로세스 기동 방식**: `src/docengine/engines/worker.py`의 자식 시작 규칙을 그대로 따른다. POSIX(리눅스·macOS)에서는 `subprocess`로 새 파이썬 인터프리터를 띄워 호출자의 `sys.path`만 넘기고(`_POOL_BOOTSTRAP`), 호출자가 죽으면 자식이 스스로 끝나는 파이프 생명선(`_exit_when_caller_is_gone`)과 `OPENBLAS_NUM_THREADS=1`(`_limit_blas_threads`)을 적용한다. Windows에서는 `multiprocessing`의 `spawn`으로 띄운다.
- **프로세스 수 불변식**: 풀은 내부 락 아래에서 `len(_idle) + len(_busy) + _retiring + _spawning <= max_active`를 유지한다. 작업자를 교체·폐기할 때는 이전 프로세스를 `terminate_and_reap()`으로 거둔 뒤 `worker.is_alive()`가 거짓인 경우에만 `_retiring`을 줄인다(드물게 `join` 시간 안에 종료되지 않은 프로세스는 `_lingering_retiring`에 남겨 감독 스레드가 완전히 회수한 뒤에만 `_retiring`을 줄인다). 따라서 어느 순간에도 서버가 띄운 엔진·출력 작업자 프로세스 수는 `max_active`를 넘지 않는다(작업자가 오피스 조판용으로 부르는 `docker` LibreOffice 클라이언트는 따로 센다).
- **공유 출력 우선 배정**: `WorkerPool._acquire()`는 이미 변환을 마친 공유·보관 결과의 짧은 출력 생성(`pool.call()`)을 우선 대기자 큐(`_high_waiters`)로 배정하고, 새 변환 요청(`pool.run()`)은 일반 큐(`_normal_waiters`)로 배정한다. 또한 HTTP 진입 문지기 `Gate`는 `Semaphore`를 유지했다(엄격한 FIFO로 바꾼 `a11bc8f` 중간 실측에서는 8개 동시 작업자가 37건 표본 위에서 고정 간격으로 맞물려 `InFlight` 결과 공유가 0건이 되면서 `default_c8` p95가 `22.87초`·처리량이 `45.66건/분`으로 악화됐기 때문에 `91e99b1`에서 `Gate`를 `Semaphore`로 복원하고 `WorkerPool`의 공유 출력 우선 배정만 남겼다).

### 1.2 작업자 수명과 문서별 `RLIMIT_AS` 상한

작업자는 시작 직후 리눅스 glibc 할당자 조정(`configure_server_allocator`: `mallopt(M_ARENA_MAX, 2)`·`mallopt(M_MMAP_THRESHOLD, 128KiB)`)과 선택적 OCR(광학 문자 인식) 세션 사전 적재를 수행한 뒤, 리눅스에서 `/proc/self/status`의 가상 주소 공간 크기(`VmSize`, 프로세스가 예약한 전체 주소 공간)를 한 번 측정해 `startup_vm_bytes`로 고정한다. 이후 영속 루프(`_pool_worker_loop`)에서 작업(`engine` 또는 `call`)을 하나씩 받아 처리한다.

1. **작업 시작 전 상한 설정**: 리눅스에서는 `apply_job_address_space_limit(limit_bytes, startup_vm_bytes)`로 형식별 메모리 상한(`limits.memory_limit_bytes`)에 감시 스레드 몫과 `max(startup_vm_bytes - watcher_bytes - 128MiB, 0)`을 더한 값으로 `RLIMIT_AS`(프로세스 주소 공간 상한)의 소프트(soft) 한도를 건다. 하드(hard) 한도는 원래 값을 유지한다. 시작 뒤에 처음 import되는 엔진 모듈과 그 요청의 입력 바이트는 `startup_vm_bytes`에 포함되지 않으므로, 문서별 변환 여유는 문서별 프로세스보다 최대 `256MiB + 입력 크기`만큼 타이트하다(`README.md` 셋째 한계에 명시).
2. **고정 기준과 잔류 주소 공간 교체(설계 보완 A)**: 매 작업마다 현재 `VmSize`를 다시 재어 상한에 더해 주면, 이전 대형 작업이 남긴 힙 단편화만큼 뒤 작업의 `RLIMIT_AS`가 서서히 올라가는 허점이 생긴다. 이를 막기 위해 `startup_vm_bytes`는 작업자 시작과 모델 적재 직후 잰 값으로 고정하고, 작업이 끝난 뒤 `gc.collect()`와 `malloc_trim(0)`(glibc C 할당자가 쥐고 있던 빈 힙 페이지를 운영체제에 되돌리는 호출)을 거친 `VmSize`가 `startup_vm_bytes + 256MiB`를 넘으면 작업자를 교체한다.
3. **작업 종료 후 상한 복원**: `finally` 블록에서 `restore_address_space_limit()`으로 원래 소프트 한도를 복원한 뒤 오류 보고와 정리(`gc.collect()`, `malloc_trim(0)`, `idle(rss, vm)` 전송)를 수행한다. 이렇게 해야 `MemoryError` 직후 오류 메시지를 만들거나 정리하는 도중 2차 `MemoryError`가 나지 않는다.

### 1.3 교체 규칙과 새 설정값 근거

작업자는 아래 네 조건 가운데 하나라도 해당하면 다시 쓰지 않고 종료·회수한 뒤 새 작업자로 교체한다.

| 조건 | 기준 | 처리 방식 |
|---|---|---|
| (가) 처리 건수 도달 | `jobs_done >= max_jobs_per_worker`(기본 `100`) | 정상 종료(`shutdown`) 후 회수·교체 |
| (나) 강제 중단·상한 초과 | `LIMIT_EXCEEDED`, `ENGINE_CRASH`, 시간 초과, 클라이언트 끊김, `drain` 시간 초과 | 즉시 강제 종료(`kill`) 후 폐기·교체(절대 재사용 안 함) |
| (다) 비정상 종료 | 외부 `SIGKILL`·세그폴트·채널 끊김 | 즉시 회수 후 교체(유휴 중 사망은 감독 스레드가 1초 주기로 감지) |
| (라) 작업 사이 메모리 증가 | 작업 후 RSS(실제 물리 메모리 점유량) `> max_worker_rss_mib`(기본 `1024MiB`) 또는 `VmSize - startup_vm_bytes > 256MiB` | 정상 종료 후 회수·교체 |

- **`max_jobs_per_worker = 100` 근거**: 2026-12-12 본 기계에서 OCR 사전 적재 포함 작업자 1기 기동 시간은 약 `0.30초`(모듈 import `0.219초` + ONNX 세션 생성 `0.080초`)다. `soak` 기준(`max_active=4`, 약 90문서/분)에서 작업자당 100건은 약 4.4분 수명에 해당하며, 교체 기동 비용을 작업당 `3ms` 미만으로 상각하면서 네이티브 확장(PDFium·ONNX Runtime·rea-hwp)의 장기 누적을 정기적으로 비운다.
- **`max_worker_rss_mib = 1024` 근거**: 2026-12-12 측정에서 작업자 시작 직후(OCR 사전 적재 포함) RSS는 `130.7MiB`(`VmSize 399.7MiB`)였고, 말뭉치 대형 HWP(`exam_kor.hwp`, 10.4MB)와 신문 이미지 PNG(8.33MB)를 처리한 뒤 `gc.collect()`·`malloc_trim(0)`을 거친 안정 RSS는 `621~639MiB`였다. 정상 대형 문서마다 RSS만으로 불필요하게 교체되는 일을 피하면서 TH-61 단일 문서 상한(`2048MiB`)의 절반에서 상한을 잡도록 `1024MiB`를 기본값으로 정했다.
- **`max_worker_vm_growth_mib = 256` 근거와 1차 검토 후 보완(O1)**: 고정 `startup_vm_bytes` 기준 `RLIMIT_AS` 아래에서 잔류 가상 주소 공간이 쌓여 뒤 작업이 불필요한 `MemoryError`를 맞거나 힙 단편화가 커지는 일을 막는 안전선이다.
  - 1차 구현(`91e99b1`·`542b337`)에서는 ONNX Runtime 기본 CPU 메모리 아레나가 첫 추론 뒤 `+582~+924MiB`를 유지하고 작업자 glibc 스레드 아레나가 분산되면서, OCR 사전 적재 시 이미지 변환마다(및 일부 대형 HWP·ODL PDF 뒤) `+256MiB` 문턱에 걸려 2시간 `soak`(10,833건)에서 누적 2,431건(약 22%)의 조기 교체가 발생했다.
  - 1차 검토 지적(`O1`)에 따라 (1) `_pool_worker_loop()` 시작 시 `configure_server_allocator()`를 적용하고, (2) `_preload_ocr_session()`에서 사전 적재한 `OnnxPageOcr`의 `InferenceSession.run`을 `RunOptions("memory.enable_memory_arena_shrinkage", "cpu:0")`로 감싸 추론 완료마다 ONNX CPU 아레나를 운영체제에 돌려주도록 고쳤다(형식 엔진 `src/docengine/engines/image/ocr.py`는 수정하지 않았으며, OCR 정본·markdown 출력 바이트는 동일하다).
  - 수정 후(`47b2c7a`) `DOCENGINE_OCR_MODEL_DIR`을 켠 상태로 **60건 연속 처리**(공개 HWP 15건 + 스트레스 표본 37건(`exam_kor.hwp` 10.4MB·8.1MB 신문 PNG·6.8MB docx·266KB jpg 포함) + ODL PDF 8건)를 재계측한 결과: 시작 `VmSize 333.1MiB`(기존 `475MiB`), **`VmSize` 초과 교체 0/60건**, 최대 증가 `+194.0MiB`(ODL PDF 8건은 최대 `+39.7MiB`), 작업자 최대 RSS `289.0MiB`(기존 `686MiB`), 이미지 3건 처리 시간 `9.30초`(기존 `9.04초`, 건당 +0.08초로 작업자 재기동 `0.30초` 절감보다 작음)로 정상 문서가 풀 작업자를 온전히 재사용함을 확인했다. 실서버 2분 `expanded_c4` 확인(`data/bench/pool16/verify-o1-round1/expanded_c4/summary.json`, 타 검증 작업과 동시 실행이라 지연 비교는 제외)에서도 111건 전부 성공(실패 0·503 0), `/v1/ready` 5회(60초 주기 갱신 포함) 모두 `200`·**`replacements: 0`**, 유휴 서버 RSS `61.0MiB`, 전체 RSS 최대 `1,959.9MiB`(기존 `2,638.0MiB` 대비 `-678MiB`)를 확인했다.
- **`ready_interval_seconds = 60.0`, `drain_seconds = timeout_seconds`(기본 `300.0`) 근거**: 과제 명세의 기본값을 따르며, `max_active=2`, `max_waiting=8` 기본값은 변경하지 않았다.

### 1.4 감독 상태 전이와 OCR 모델 사전 적재

- **감독(`_supervisor_loop`) 상태 전이와 시작 전 사망 재시도**:
  1. 시작 시 `ready = True`로 출발해 부족한 슬롯만큼 작업자를 띄운다.
  2. 작업자 기동(파이프·fd 생성, 부트스트랩, OCR 적재, `ready` 메시지 수신)에서 `os.pipe()` `EMFILE` 같은 예기치 않은 예외를 포함해 어떤 예외가 나더라도 열린 fd·연결을 모두 닫고 시작 실패로 집계한다(감독 스레드는 죽지 않는다, `S1`). 실패 시 `consecutive_start_failures`를 1 늘리고 지수 백오프(`0.2초`부터 2배씩 최대 `30초`)로 재시도한다.
  3. 연속 시작 실패가 `3회`(`MAX_CONSECUTIVE_START_FAILURES = 3`)에 닿으면 `pool_ready`가 `False`(「준비 안 됨」)로 전환되며, 백오프 재시도는 멈추지 않고 계속한다.
  4. 재시도 중 작업자 기동이 한 번이라도 성공하면 `consecutive_start_failures = 0`, `pool_ready = True`로 복구한다. 이때 `ReadinessMonitor`는 `pool_ready`가 `False -> True`로 바뀐 것을 감지해 즉시 표본 점검을 다시 돌린다.
  5. 유휴 작업자가 `_acquire` 직후 `job_started`를 보내기 전에 죽은 경우에는 아직 실행이 시작되지 않았으므로, `PooledEngineRun`·`PooledCall`이 보관한 요청 페이로드로 새 작업자에게 한 번 다시 배정해 불필요한 `ENGINE_CRASH`를 피한다(`job_started`를 받으면 즉시 페이로드 참조를 비운다, `m1`).
- **OCR 모델 사전 적재(`_preload_ocr_session`)**: `DOCENGINE_OCR_MODEL_DIR` 환경 변수가 설정되어 있고 `image` extras(`numpy`, `onnxruntime`, `PIL`)가 설치되어 있으면 작업자 시작 시 `OnnxPageOcr.from_environment()`를 한 번 실행해 ONNX 세션을 프로세스 안에 캐시하고, 추론 완료마다 유휴 CPU 아레나를 운영체제로 반환하는 `RunOptions`를 적용한다(`OnnxPageOcr.from_environment`를 같은 모델 폴더 요청에 한해 캐시 인스턴스를 돌려주도록 감싸며, 형식 엔진 파일 `src/docengine/engines/image/ocr.py`는 수정하지 않는다). 환경 변수가 없거나 모델 파일이 손상·누락된 경우에는 작업자 기동을 막지 않고 기존처럼 이미지 변환 요청 시 `MISSING_COMPONENT`를 낸다.

### 1.5 준비 상태 `GET /v1/ready`(`src/docengine/server/readiness.py`)

- **극소 표본 배경 점검과 포화 대기 분리(O2)**: 외부 저장소 파일이나 말뭉치를 쓰지 않고 코드 안에서 직접 만든 아주 작은 바이트 표본(`hwp5` 3.5KB CFB, `pdf`, `hwpx`, `docx`, `image` 32×32 PNG, `csv`, `txt`, `md`, `html`)을 서버 시작 시와 `ready_interval_seconds`(기본 `60초`)마다 배경 스레드에서 풀 작업자로 실제 변환해 결과를 저장한다. LibreOffice를 쓰는 형식(`docx`·`pptx`·`xlsx`·`odt`·`odp`·`ods`·`doc`·`ppt`·`xls`) 가운데서는 `docx` 하나만 확인한다. 배경 점검은 슬롯 대기 제한(`acquire_timeout=probe_timeout`)과 작업자 배정 후 실행 시간 제한(`exec_timer`)을 분리해, 풀이 정상 가동 중(`pool_ready=true`, `workers_alive > 0`)이지만 요청 포화로 슬롯 대기만 끝난(`BUSY`) 경우에는 직전 정상 결과를 유지해 `/v1/ready`가 거짓 503으로 뒤집히지 않게 한다. 반대로 작업자를 배정받은 뒤 실제 표본 변환 자체가 멈춘 경우에는 작업자를 강제 종료하고 `error="TIMEOUT"`을 기록해 `503`을 돌려준다.
- **응답 규칙**: `GET /v1/ready`는 요청마다 변환하지 않고 마지막 저장 결과만 돌려준다. 풀이 준비 안 됨(`pool_ready=false`)이거나, 필수 형식(`hwp5`, `pdf`) 점검이 아직 끝나지 않았거나 실패했거나, 서버가 정상 종료 중(`draining=true`)이면 HTTP `503`, 아니면 `200`을 돌려준다. 본문 JSON은 `docs/spec/openapi.yaml`의 `Ready` 스키마(`ready`, `draining`, `pool_ready`, `workers`, `workers_target`, `replacements`, `consecutive_start_failures`, `checked_at`, `formats`)를 따른다. `GET /v1/health`는 기존처럼 프로세스 생존과 설치된 형식·백엔드 정보만 답한다.

### 1.6 정상 종료(`SIGTERM` drain, `src/docengine/server/__init__.py`)

uvicorn 기본 종료 절차(`Server.shutdown`)는 `SIGTERM`을 받자마자 수신 소켓을 닫아 버리므로, 종료 대기 중 들어오는 새 `/v1/ready`나 `/v1/convert` 요청이 `503` 응답 대신 연결 거부 오류를 받게 된다. 이를 해결하기 위해 Starlette `lifespan`이 주 스레드에서 uvicorn의 `SIGTERM` 처리기(`Server.handle_exit`)를 감싸는 `_DrainState` 기반 drain 절차를 두었다.

1. 첫 `SIGTERM`이 도착하면 즉시 `drain.draining = True`로 바꾼다. 수신 소켓은 열린 채로 유지되므로 `GET /v1/ready`는 곧바로 `503`(`draining: true`), 새 `POST /v1/convert`와 `POST /v1/render`는 `503`(`BUSY`, `Retry-After`)을 돌려준다.
2. 배경 준비 상태 점검 스레드를 멈추고(`readiness.stop()`), 이미 진입한 변환(`_PackageResponse`의 마지막 `more_body=False` 전송 완료 `on_sent` 포함)과 렌더링 요청이 모두 끝날 때까지 최대 `drain_seconds`(기본값 = `timeout_seconds`) 기다린다.
3. 진행 중 요청이 모두 끝나거나 `drain_seconds`가 지나면 남은 작업을 중단(`drain.stop_active`)한 뒤 원래 `SIGTERM` 처리기를 호출해 uvicorn 종료와 `lifespan` 정리(`pool.close()`)로 넘긴다(이전 처리기가 `SIG_IGN`이면 감싸지 않고, `SIG_DFL`이나 비호출 처리기인 경우에도 기본 종료 경로로 신호를 다시 올린다, `m5`). 두 번째 `SIGTERM`이 오면 대기를 중단하고 즉시 정리로 넘어간다. 종료 뒤 자손 프로세스는 `0`이다.

### 1.7 조건부 정본 전달·`InFlight` 경합 방지·glibc 할당자 조정(B-08, 설계 보완 B)

기본 설정(`retention_seconds=0`)에서 서버 본체 RSS가 742MiB(`expanded_c16` 1,362MiB)까지 고착되던 원인은 두 가지로 확인됐다(2절 B-08 참조). (1) 매 요청마다 큰 정본(`Canonical`)과 그림 딕셔너리를 서버 프로세스로 역직렬화하던 `deliver_canonical=True` 경로, (2) Starlette 스레드풀(14스레드)에 생성된 16개의 64MiB glibc 스레드 아레나와 동적 `M_MMAP_THRESHOLD` 상승으로 인해 해제된 `pymalloc` 256KiB 아레나와 요청 버퍼가 OS에 반환되지 않던 현상이다.

- **조건부 정본 전달과 원자적 `InFlight` 판정(설계 보완 B)**: `retention_seconds=0`인 요청은 풀 작업자에게 `conditional_canonical=True`로 전달한다. 판정은 요청 진입(`claim`) 시점이 아니라, 작업자가 파싱과 응답 출력(`finish`)을 마친 뒤 `("need_canonical", format_label)`을 보내는 시점에 서버의 `InFlight.needs_result_or_release(key, flight)`가 **하나의 락 안에서 원자적으로** `Future`별 대기자 수를 확인해 내린다.
  - 대기자가 0명이면 그 락 안에서 `key`를 `_running`에서 제거하고 `False`를 돌려준다. 작업자는 정본을 보내지 않고 `("done", None)`만 보내며, 이 직후 들어온 같은 입력 요청은 새 변환의 주인이 되어 경합이 생기지 않는다.
  - 대기자가 1명 이상이면 `True`를 돌려주고, 작업자는 전체 정본과 그림을 `("done_full", full, kept_images)`로 보내 대기 요청이 정상적으로 공유 결과를 받는다.
- **glibc 서버 할당자 조정과 프레임 해제 뒤 힙 회수**: `create_app()`에서 리눅스 glibc의 `mallopt(M_ARENA_MAX, 2)`와 `mallopt(M_MMAP_THRESHOLD, 128KiB)`를 고정한다(운영자가 `MALLOC_ARENA_MAX`·`MALLOC_MMAP_THRESHOLD_` 환경 변수를 직접 주었으면 그 값을 존중한다). 요청 종료 시 `_PackageResponse` 생성기와 `work.release()`·`PooledEngineRun.close()`의 참조를 즉시 비우고, 응답 프레임이 완전히 풀린 시점에 디바운스된 `gc.collect()`와 `malloc_trim(0)`을 실행한다.

---

## 2. B 번호별 결과

### B-07 (동시 공유 요청 시 `max_active` 우회 프로세스 폭증)

- **원인**: 기존 `_RequestWork.produce()`는 `InFlight` 공유나 보관 결과를 받은 대기 요청마다 `Gate` 밖에서 `CappedCall` 별도 프로세스를 동시 기동해 `max_active=4`에서도 파이썬 자손 12개(전체 자손 14개, 전체 RSS `4,735.4MiB`)까지 폭증했다.
- **조치**: 모든 엔진 실행과 공유·보관 출력 생성을 `WorkerPool` 슬롯 안에서만 처리하도록 통합했다.
- **결과**:
  - 적합성 시험 `test_req_srv_031_concurrent_shared_requests_never_exceed_max_active_workers`는 출발 커밋 `1cc7838`에서 실제 자식 프로세스 `5 > max_active(2)`로 실패하고, `91e99b1`에서는 `<= 2`로 통과한다.
  - 동일 재현 부하(`expanded_c16` 2분, `data/bench/pool16/repro-b07-91e99b1/expanded_c16/summary.json` 및 `procs.jsonl`)에서 `max_active=4`일 때 파이썬 자손 최대 **`4개`**(기준선 `12개`, 전체 자손 최대 `7개` = 파이썬 4 + docker LO 3 vs 기준선 `14개`), 전체 RSS 최대 **`2,378.5MiB`**(기준선 `4,735.4MiB` 대비 **-49.8%**), 서버 유휴 RSS **`128.1MiB`**(기준선 `1,362.1MiB` 대비 **-90.6%**)로 줄었다.
  - 10분 `load` 4단계와 2시간 `soak` 전 구간(7,239표본)에서도 파이썬 자손은 한 번도 `max_active`를 넘지 않았다(`default` 최대 2, `expanded`·`soak` 최대 4).

### B-08 (장시간 연속 처리 뒤 서버 본체 RSS 고착)

- **원인 계측(프로파일링)**:
  1. 37개 표본 × 2종 출력(`package`, `markdown`) = 74건 순차 변환(`TestClient`, `retention_seconds=0`)을 출발 커밋 `1cc7838`에서 `tracemalloc`과 `/proc/self/status`로 계측했다(`data/bench/pool16/b08_profile_before.txt`). 시작 RSS `59.3MiB` → 20건 후 `524.9MiB`(최고 HWM `725.1MiB`) → 37건 끝 `480.0MiB` → `gc.collect()` 후 `476.1MiB` → `malloc_trim(0)` 후 **`146.4MiB`**(-329.7MiB). `tracemalloc` live 할당은 `1.60MiB`(peak `251.17MiB`)로 파이썬 객체 누수는 없었다.
  2. 조건부 정본 전달과 `malloc_trim(0)`만 적용한 중간 커밋(`6725ea1`)에서는 단일 스레드 `TestClient` 끝 RSS가 `480.0MiB → 167.1MiB`(-65.2%, HWM `725.1 → 315.7MiB`, `data/bench/pool16/b08_profile_after.txt`)로 줄었으나, 다중 스레드 `expanded_c16` 부하에서는 여전히 유휴 RSS가 `424.8MiB`에 머물렀다. 살아 있는 서버의 `/proc/<pid>/maps`를 확인한 결과 Starlette 스레드풀(14스레드)에 64MiB glibc 스레드 아레나 16개가 생성되어 있었고, 큰 버퍼 해제 뒤 동적 `M_MMAP_THRESHOLD`가 올라가면서 해제된 `pymalloc` 256KiB 아레나가 분산 고착된 것이 원인이었다.
- **조치**: 조건부 정본 전달 + `configure_server_allocator()`(`mallopt(M_ARENA_MAX, 2)`·`mallopt(M_MMAP_THRESHOLD, 128KiB)`) + 프레임 해제 뒤 디바운스된 `gc.collect()`·`malloc_trim(0)`을 함께 적용했다(`cb493b0`·`91e99b1`).
- **결과(목표: 기준선 742.5MiB의 절반 `< 371.2MiB` 달성)**:
  - **2시간 `soak` 서버 본체 RSS**: 기준선 시작 `54.4MiB` → 최대 `878.4MiB` → 끝 `743.3MiB` → 30초 유휴 뒤 **`742.5MiB`**에서, `91e99b1`은 시작 `55.3MiB` → 최대 **`431.5MiB`**(-50.9%) → 30~120분 구간 중앙 **`182.1~190.3MiB`**(90분간 상승 없음) → 끝 `147.9MiB` → 30초 유휴 뒤 **`131.8MiB`**(**기준선 대비 -82.2%, 목표치 371.2MiB의 약 3분의 1 수준**)로 낮췄다(`data/bench/pool16/soak-91e99b1/summary.json`).
  - `load` 4단계 유휴 서버 RSS도 기준선 `448.7~981.7MiB`에서 **`92.1~146.1MiB`**로 78~86% 줄었다.

### B-09 (프로세스 기동 비용 + OCR 사전 적재 + 오피스 LO 건너뛰기 조사)

- **미리 띄운 풀과 OCR 사전 적재 효과**:
  - 작업자 시작 시 OCR 세션을 사전 적재하는 비용은 `0.30초`(모듈 import `0.219초` + ONNX 세션 생성 `0.080초`), 작업자 안정 RSS는 `130.7MiB`(`VmSize 399.7MiB`)다.
  - 이미지 표본 3건×3회 단독 비교에서 냉기동(매번 새 프로세스 + 모델 적재) p50 `2.240초` → 사전 적재 작업자 p50 `1.783초`로 **-0.457초(-20.4%)** 단축됐다.
  - 실제 서버 `default_c1` 2분 재현(`data/bench/pool16/repro-b09-91e99b1/default_c1/summary.json`)에서 기준선 `default_c1` 대비 소형 형식과 이미지 p50이 크게 줄었다: `hwpx` `0.265s → 0.029s`(-89.1%, 9.1배), `pdf` `0.338s → 0.123s`(-63.6%), `hwp` `1.138s → 0.141s`(-87.6%), `pptx` `1.194s → 0.942s`(-21.1%), `image` `2.342s → 1.966s`(-16.1%).
  - 2시간 `soak` 10,833건 기준에서도 `hwpx` p50 `0.288s → 0.037s`(-87.2%), `pdf` p50 `0.371s → 0.187s`(-49.6%), `image` p50 `2.412s → 2.114s`(-12.4%)로 전 형식이 빨라졌다.
- **`markdown`·`chunks`만 요청할 때 LibreOffice 쪽 보기 건너뛰기 조사**:
  - `corpus/manifest/o-office.csv`에서 고른 오피스 30건(`docx` 12, `pptx` 12, `xlsx` 6)을 LibreOffice 켜짐 vs 꺼짐으로 변환해 바이트 일치를 대조했다(`data/bench/pool16/skip_lo_30docs.txt`).
  - 결과: **`markdown` 바이트 일치 0/30건(30건 모두 불일치)**, **`chunks` 바이트 일치 4/30건(26건 불일치)**.
  - 불일치 이유: (1) 30건 전부 markdown 머리말의 `metadata.page_count`가 LibreOffice 조판 쪽 수에서 `None`으로 바뀌었다. (2) 26건에서 청크의 `page_start`·`page_end`가 LibreOffice 조판이 채우는 `element.anchors`에 기대므로 사라지거나 달라졌다. (3) 6건(`docx` 4, `pptx` 2)에서는 LibreOffice 렌더링으로 추출되는 그림 참조(`images/<ref>`)가 빠져 markdown 본문도 달라졌다.
  - **결론**: 출력이 바이트까지 같은 경우에만 건너뛰는 규칙을 만족하지 못하므로, `markdown`·`chunks` 요청에서도 LibreOffice 쪽 보기를 **건너뛰지 않는다**.

### B-10 (`docengine serve` 설정 옵션·환경 변수 노출과 유효성 검증)

- `docengine serve`에 `--max-active`, `--max-waiting`, `--timeout-seconds`, `--max-jobs-per-worker` 옵션과 대응 환경 변수(`DOCENGINE_SERVER_MAX_ACTIVE`, `DOCENGINE_SERVER_MAX_WAITING`, `DOCENGINE_SERVER_TIMEOUT_SECONDS`, `DOCENGINE_SERVER_MAX_JOBS_PER_WORKER`)를 추가했다(`src/docengine/cli.py`, `src/docengine/server/__init__.py`).
- 명령줄 옵션이 환경 변수보다 우선하며, 기본값 `max_active=2`, `max_waiting=8`, `timeout_seconds=300.0`, `max_jobs_per_worker=100`은 바꾸지 않았다. 0 이하이거나 숫자가 아닌 잘못된 값(`max_waiting`은 음수)을 주면 시작 시 오류 메시지와 함께 종료 코드 `2`로 끝난다.

---

## 3. 시험 목록과 요구사항 추적

새 요구사항 3건(`REQ-SRV-031` 작업자 풀·감독·설정, `REQ-SRV-032` `/v1/ready`, `REQ-SRV-033` SIGTERM drain)을 `docs/spec/requirements.yaml`에 추가했다. 이에 따라 rev135 기준 요구사항 수 `239`를 `242`로 갱신하고 `tools/trace_requirements.py`의 `--source` 대조에서 rev135 이후 추가 3건(`POST_REV135_REQUIREMENTS`)만 허용하도록 별도 커밋(`b14c405`)으로 분리해 반영했다(그 밖의 누락·미등록 ID는 여전히 결함으로 잡는다).

| 파일 | 검증 항목 | 건수 |
|---|---|---:|
| `tests/unit/server/test_pool.py` | 풀 기동·재사용·`max_jobs` 교체·`LIMIT_EXCEEDED` 교체·시간 초과 교체·`SIGKILL` 복구·연속 3회 시작 실패와 복구·고정 기준 `RLIMIT_AS`·`VmSize` 증가 교체·OCR 사전 적재 세션 재사용·`os.pipe EMFILE` 감독 생존 복구(`S1`)·`job_started` 이전 사망 1회 재시도(`m1`) | 12 |
| `tests/unit/server/test_config.py` | `ServerConfig` 기본값·경계값·CLI/환경 변수 우선순위·잘못된 값 거부 | 24 |
| `tests/unit/server/test_readiness.py` | 극소 표본 유효성·LO `docx` 단독 점검·캐시 응답·필수 형식 실패 503·풀 복구 자동 재점검·포화 대기 시 200 유지(`O2`)·실행 멈춤 시 `503 TIMEOUT`(`O2`) | 6 |
| `tests/acceptance/test_req_srv_031_worker_pool.py` | B-07 동시 공유 자손 수 `<= max_active`·`max_jobs` 교체·`RLIMIT_AS` 폭탄 교체·반복 대형 작업 고정 상한과 `VmSize` 교체(140MiB 유지로 `base=None` 변이 검출)·보관 꺼짐 중 `InFlight` 합류 정본 전달/단독 생략 카운터 검증·외부 `SIGKILL` 뒤 `ENGINE_CRASH`와 복구·연속 3회 시작 실패 `/v1/ready` 503과 복구·OCR 사전 적재 일치 및 연속 2건 0교체 재사용(`O1`)·CLI/환경 변수 검증 | 9 |
| `tests/acceptance/test_req_srv_032_readiness.py` | `/v1/ready` OpenAPI `Ready` 스키마 검증·LO `docx` 단독 점검·캐시 응답·필수 형식 실패 503(`/v1/health` 200 유지) | 3 |
| `tests/acceptance/test_req_srv_033_graceful_shutdown.py` | 실제 `docengine serve` SIGTERM drain(진행 중 패키지 200 완료·`/v1/ready` 503·새 `/v1/convert` 및 `/v1/render` 503 `BUSY`+`Retry-After`·종료 뒤 자손 0)·`drain_seconds` 초과 강제 정리와 자손 0 | 2 |

- **고치기 전 커밋(`1cc7838`) 실패(RED) 확인**: `git archive 1cc7838 src` 사본을 `PYTHONPATH`에 두고 새 적합성 시험 3개 파일(14건)을 실행한 결과 **14건 모두 실패**했다. 이 가운데 **3건은 단언 실패**(B-07 시험 `자식 프로세스 최대 5 > max_active(2)`, `SIGTERM` drain 시험 2건 `/v1/ready` 미응답)였고, 나머지 **11건은 출발 커밋에 없던 새 모듈·설정 인자·CLI 검증 API에 따른 오류**(`TypeError` 8건, `ModuleNotFoundError` 2건, `AttributeError` 1건)였다. 현재 커밋에서는 **14건 모두 통과**한다.
- **변이(mutation) 검출 확인(`O3`)**: 런타임 `sitecustomize`로 핵심 불변식 5가지를 각각 깨뜨리고 적합성 시험을 돌려 **5/5 모두 단언 실패로 검출**됨을 확인했다.
  - `m1`(`_max_jobs` 무력화) → `test_req_srv_031_worker_replaces_after_max_jobs_per_worker` 실패
  - `m2`(`_vm_drifted` 항상 거짓) → `test_req_srv_031_repeated_large_jobs_do_not_raise_rlimit_and_vm_drift_recycles_worker` 실패
  - `m3a`(`InFlight.needs_result_or_release` 항상 놓음) → `test_req_srv_031_shared_request_attaching_mid_flight_without_retention_succeeds` 실패
  - `m3b`(`InFlight.needs_result_or_release` 항상 전달) → `test_req_srv_031_shared_request_attaching_mid_flight_without_retention_succeeds` 실패
  - `m4`(`apply_job_address_space_limit` `base_vm_bytes=None` 강제) → `test_req_srv_031_repeated_large_jobs_do_not_raise_rlimit_and_vm_drift_recycles_worker` 실패
- **기존 메모리 폭탄 시험 서버 경로 확인**: `tests/acceptance/test_req_eng_004_memory_limit.py -k "server or waiter"` 12건 모두 작업자 풀 경로에서 통과한다.

---

## 4. 기준선 도구(`tools/stress`) 재측정 비교(`91e99b1`)

모든 측정은 `git archive 91e99b1` 사본을 `PYTHONPATH`에 두고 포트 `18162`, `TMPDIR=data/tmp`, `DOCENGINE_SOFFICE_COMMAND`(Docker LO `docengine-lo:26.2.6`), `DOCENGINE_OCR_MODEL_DIR=data/models/ocr` 조건에서 `tools/stress/run.py`로 실행했다. 원자료 폴더는 `data/bench/pool16/{load-91e99b1,soak-91e99b1,hostile-91e99b1,repro-b07-91e99b1,repro-b09-91e99b1}`이다.

### 4.1 동시 부하 비교(`load`, 10분, `baseline16.md` 3.1절과 같은 열)

기준선 원자료: `docs/mission/baseline16.md` 3.1절(`76b8d0d`). `pool16` 원자료: `data/bench/pool16/load-91e99b1/{default_c4,default_c8,expanded_c4,expanded_c8}/summary.json`.

| 판 / 설정 | 동시 수 | 성공 | 실패(비503) | 503 | 처리량(문서/분) | 고유 처리량(문서/분) | p50(s) | p95(s) | p99(s) | TTFB p50(s) | 서버 RSS 시작/최대/끝(유휴30초, MiB) | 전체 RSS 최대(MiB) | 자손 최대(파이썬)/좀비/LO 증분 | 30초 뒤 자손(유휴풀)/좀비/soffice/LO 증분 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline16 `default(2x8)` | 4 | 437 | 0 | 0 | 42.94 | 42.84 | 3.263 | 16.562 | 23.189 | 3.108 | 54.7 / 511.1 / 448.7 | 1,836.6 | 4 / 1 / 2 | 0 / 0 / 0 / 0 |
| **pool16 `default(2x8)`** | **4** | **529** | **0** | **0** | **52.50** (+22.3%) | **45.75** (+6.8%) | **2.353** | **15.178** (-8.4%) | 23.717 | **2.184** | **57.6 / 296.0 / 145.6 (92.1)** | **1,488.8** | **4(2) / 1 / 2** | **2(유휴풀) / 0 / 0 / 0** |
| baseline16 `default(2x8)` | 8 | 686 | 0 | 0 | 68.15 | 43.51 | 4.143 | 20.983 | 35.152 | 3.744 | 55.0 / 932.5 / 890.0 | 2,101.8 | 5 / 1 / 2 | 0 / 0 / 0 / 0 |
| **pool16 `default(2x8)`** | **8** | **714** | **0** | **0** | **70.81** (+3.9%) | **45.02** (+3.5%) | **3.895** | **19.149** (-8.7%) | **33.398** | **3.471** | **55.0 / 437.1 / 299.4 (125.5)** | **1,647.5** | **4(2) / 1 / 2** | **2(유휴풀) / 0 / 0 / 0** |
| baseline16 `expanded(4x32)` | 4 | 775 | 0 | 0 | 75.69 | 73.54 | 1.372 | 14.604 | 19.758 | 1.323 | 54.4 / 652.5 / 585.0 | 2,908.8 | 7 / 1 / 3 | 0 / 0 / 0 / 0 |
| **pool16 `expanded(4x32)`** | **4** | **885** | **0** | **0** | **86.83** (+14.7%) | 72.21 | **0.993** | **13.498** (-7.6%) | **18.811** | **0.957** | **55.1 / 337.8 / 267.6 (127.7)** | **2,638.0** | **7(4) / 1 / 3** | **4(유휴풀) / 0 / 0 / 0** |
| baseline16 `expanded(4x32)` | 8 | 1,392 | 0 | 0 | 136.60 | 87.14 | 1.514 | 15.316 | 20.974 | 1.444 | 54.8 / 1,074.6 / 981.7 | 3,308.1 | 8 / 2 / 3 | 0 / 0 / 0 / 0 |
| **pool16 `expanded(4x32)`** | **8** | **1,551** | **0** | **0** | **152.03** (+11.3%) | 82.73 | **1.124** | **14.732** (-3.8%) | **19.966** | **1.061** | **55.2 / 403.5 / 356.9 (146.1)** | **2,376.4** | **7(4) / 1 / 3** | **4(유휴풀) / 0 / 0 / 0** |

- **관찰**: 4개 조합(`default`·`expanded` × 동시 `4`·`8`) 모두에서 실패 `0`, 503 `0`이며 **처리량(+3.9%~+22.3%)·p50 지연(-6.0%~-27.9%)·p95 지연(-3.8%~-8.7%)·전체 RSS 최대(-9.3%~-28.2%)·서버 유휴 RSS(-78.2%~-85.9%)**가 전부 기준선보다 좋다. `expanded_c4`·`expanded_c8`의 고유 처리량 추정치(`unique_throughput_docs_per_min`)가 기준선보다 소폭 낮게 찍힌 까닭은 소형 문서 처리 속도가 5~9배 빨라지면서 4·8개 작업자가 37건 고정 파일명 표본의 대형 문서 구간에 더 자주 겹쳐 `InFlight` 공유 건수가 늘었기 때문이다(`expanded_c4` 공유 163/885 vs 기준선 22/775). 4개 단계 모두 요청 종료 30초 뒤 서버 생존 상태에서는 유휴 풀 작업자(`max_active`개)만 남았고 초과 자손·좀비·`soffice`·Docker LO 증분은 `0`이었으며, 서버 종료(`SIGTERM`) 뒤 잔류 프로세스와 LO 컨테이너도 `0`이었다.

### 4.2 2시간 연속 처리 비교(`soak`, 동시 4, `4×32`, `baseline16.md` 4절과 같은 열)

원자료: `data/bench/pool16/soak-91e99b1/{summary.json,requests.jsonl,procs.jsonl,metrics.jsonl}`.

- **총괄 비교**:

| 항목 | baseline16 (`76b8d0d`) | **pool16 (`91e99b1`)** | 변화 |
|---|---:|---:|---:|
| 총 경과 시간 | 7,211.0s | 7,209.5s | -1.5s |
| 성공 / 실패 / 503 | 10,061 / 0 / 0 | **10,833 / 0 / 0** | **+772건** (`package 5,417`, `markdown 5,416`) |
| 평균 처리량(고유 처리량) | 83.71 문서/분 (-) | **90.16 문서/분** (고유 62.67) | **+7.7%** |
| 지연 p50 / p95 / p99 | 1.208s / 13.619s / 18.281s | **0.959s / 13.314s** / 18.908s | p50 **-20.6%**, p95 **-2.2%** |
| TTFB p50 / p95 | 1.162s / 12.582s | **0.915s / 12.382s** | p50 **-21.2%**, p95 **-1.6%** |
| 서버 RSS 시작 / 최대 / 끝 / 30초 유휴 | 54.4 / 878.4 / 743.3 / 742.5 MiB | **55.3 / 431.5 / 147.9 / 131.8 MiB** | 유휴 **-82.2%** (목표 `<371.2MiB` 대폭 달성) |
| 전체 RSS 최대(30초 유휴) | 3,014.4 MiB | **2,615.0 MiB** (660.2 MiB) | **-13.2%** |
| 자손 최대(파이썬) / 좀비 / LO 증분 최대 | 7 / 2 / 3 | **7(4) / 1 / 3** | 파이썬 자손 `<= max_active(4)` |
| 종료 30초 뒤(서버 생존) 유휴풀 / 초과자손 / 좀비 / soffice / LO 증분 | 0 / 0 / 0 / 0 / 0 | **4 / 0 / 0 / 0 / 0** | 서버 `SIGTERM` 종료 뒤 자손 `0`, LO `0` |

- `/metrics` 마지막 표본(`soak-91e99b1/metrics.jsonl` 724번째 줄)도 `docengine_requests_total` 합계 `10,833`, `docengine_failures_total` `0`, `docengine_duration_seconds_count` `10,833`으로 일치한다.

#### 10분 구간별 RSS·자손·처리량 추이(`soak-91e99b1/summary.json`의 `buckets`)

| 구간 | 성공 | 실패 | 503 | 처리량(건/분) | p50(s) | p95(s) | 서버 RSS 중앙/최대(MiB) | 전체 RSS 최대(MiB) | 자손 평균/최대 | LO 증분 최대 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0~10m | 877 | 0 | 0 | 87.7 | 0.997 | 13.787 | 129.0 / 345.1 | 2,615.0 | 4.59 / 7 | 3 |
| 10~20m | 904 | 0 | 0 | 90.4 | 0.953 | 13.240 | 168.6 / 366.5 | 2,021.5 | 4.41 / 7 | 3 |
| 20~30m | 897 | 0 | 0 | 89.7 | 0.973 | 13.453 | 175.4 / 431.5 | 1,997.7 | 4.42 / 6 | 2 |
| 30~40m | 889 | 0 | 0 | 88.9 | 0.970 | 13.542 | 182.1 / 332.3 | 1,992.4 | 4.45 / 6 | 2 |
| 40~50m | 889 | 0 | 0 | 88.9 | 0.978 | 13.399 | 184.6 / 363.5 | 2,018.9 | 4.43 / 6 | 2 |
| 50~60m | 910 | 0 | 0 | 91.0 | 0.976 | 13.294 | 187.8 / 430.7 | 2,026.4 | 4.43 / 7 | 3 |
| 60~70m | 889 | 0 | 0 | 88.9 | 0.962 | 13.292 | 187.5 / 375.2 | 1,995.8 | 4.44 / 6 | 2 |
| 70~80m | 902 | 0 | 0 | 90.2 | 0.959 | 13.388 | 186.2 / 371.9 | 2,009.5 | 4.41 / 7 | 3 |
| 80~90m | 896 | 0 | 0 | 89.6 | 0.948 | 13.199 | 186.8 / 328.9 | 2,003.7 | 4.41 / 7 | 2 |
| 90~100m | 936 | 0 | 0 | 93.6 | 0.941 | 12.994 | 190.3 / 372.3 | 2,141.1 | 4.44 / 6 | 2 |
| 100~110m | 914 | 0 | 0 | 91.4 | 0.942 | 13.165 | 186.3 / 398.6 | 2,165.3 | 4.45 / 6 | 2 |
| 110~120m | 926 | 0 | 0 | 92.6 | 0.940 | 13.303 | 186.4 / 383.4 | 2,091.8 | 4.42 / 6 | 2 |
| 120m~(마무리 9.5초) | 4 | 0 | 0 | - | 11.908 | 12.032 | 179.3 / 179.3 | 1,301.0 | 4.00 / 4 | 0 |

#### 형식별 지연 비교(`soak` 2시간, `summary.json`의 `requests.by_format`)

| 형식 | baseline16 p50 / p95(s) | **pool16 요청(성공)** | **pool16 p50 / p95 / p99(s)** | **pool16 TTFB p50(s)** | p50 변화 |
|---|---:|---:|---:|---:|---:|
| docx | 1.544 / 18.293 | 1,465 | **1.372** / 18.970 / 21.419 | 1.361 | -11.1% |
| hwp | 0.520 / 13.184 | 2,924 | **0.443 / 12.961** / 13.464 | 0.300 | -14.8% |
| hwpx | 0.288 / 0.376 | 1,467 | **0.037 / 0.248** / 0.570 | 0.037 | **-87.2%** |
| image | 2.412 / 5.924 | 878 | **2.114 / 5.715** / 6.061 | 2.064 | **-12.4%** |
| pdf | 0.371 / 1.379 | 2,341 | **0.187 / 1.090** / 1.368 | 0.148 | **-49.6%** |
| pptx | 1.264 / 1.450 | 879 | **1.022 / 1.361** / 1.644 | 1.014 | -19.1% |
| xlsx | 2.447 / 15.991 | 879 | **2.200** / 16.940 / 19.536 | 1.754 | -10.1% |

### 4.3 깨진·악성 입력 묶음 비교(`hostile`)

원자료: `data/bench/pool16/hostile-91e99b1/summary.json`.

- 총 54건 전송 및 직후 카나리 54건 전송 결과: **서버 생존 54/54**, **카나리 회복 54/54**, **XXE 노출 0/54**.
- 미리 띄운 작업자 풀 덕분에 소형 카나리 응답 시간이 크게 줄었다(`hwp` `0.31s → 0.02~0.07s`, `hwpx` `0.25s → 0.02s`, `pdf` `0.28s → 0.04~0.05s`, 깨진 PDF·XML 즉시 거부 `0.24s → 0.02s`).
- 30초 유휴 뒤 서버 RSS는 `66.4MiB`, 좀비 `0`, Docker LO 컨테이너 증분 `0`이었다(당시 스냅샷 시각이 4번째 60초 주기 `/v1/ready` 점검의 `probe.docx` `docker` 클라이언트 종료 직전과 겹쳐 `descendant_names: {python: 2, docker: 1}`가 순간 기록됐으며, 직후 서버 종료 시 잔류 프로세스와 LO 컨테이너는 모두 `0`이었다). 형식 엔진 자체 취약점(B-01~B-06)은 `harden16` 범위이므로 이 브랜치에서는 기준선과 같은 판정을 낸다.

---

## 5. 확인하지 못한 것과 한계

- **macOS·Windows 실행 미검증**: 이 작업은 리눅스 x86_64 환경에서 수행했으므로 macOS와 Windows에서의 작업자 풀(`spawn` 경로), `SIGTERM` 전달, `RLIMIT_AS` 미적용 환경 동작은 직접 실행해 확인하지 못했다. 다만 `pool.py`와 `worker.py`는 `sys.platform` 분기와 Windows용 `spawn` 경로(`_spawn_pool_worker_main`)를 유지하고, 리눅스 전용 `RLIMIT_AS`·`mallopt`·`malloc_trim`·`/proc` 읽기는 비리눅스에서 안전하게 건너뛰도록 작성했다.
- **`tools/stress` 30초 안정화 시점의 유휴 작업자 상주와 주기 점검**: `tools/stress`의 `after_settle` 스냅샷은 서버가 살아 있는 상태에서 요청 종료 30초 뒤 한 시점을 잰다. 미리 띄운 작업자 풀 특성상 서버 생존 중에는 유휴 작업자 `max_active`개가 상주하고(초과 자손·좀비 0), 우연히 `ready_interval_seconds=60` 주기 점검의 `probe.docx` 실행(약 1.1초)과 스냅샷 시각이 겹치면 순간적으로 `docker` LO 1건이 찍힐 수 있다(`hostile-91e99b1`). `load` 4단계와 `soak`의 `after_settle`은 모두 `soffice=0`, `docker_lo_delta=0`이었고, 서버 종료(`SIGTERM`) 뒤에는 모든 작업자와 자손 프로세스 및 LO 컨테이너가 `0`이다.
- **형식 엔진 자체 취약점(B-01~B-06)**: `harden16` 노드 범위이므로 이 노드에서는 수정하지 않았다.

---

## 6. 합친 뒤 고친 작업자 할당자 설정

`develop`에 합쳐진 뒤 합쳐 확인(`together16`) 단계에서 큰 문서 처리 지연 결함(`d1`)이 보고됐다. 기준 커밋 `76b8d0d`와 `develop` 끝(`220bec7`)의 5분×3 A/B 비교에서 처리량은 같았지만 `expanded` p95가 `c4` `14.20 → 16.03초`, `c8` `19.24 → 20.84초`로 범위가 겹치지 않게 늘었고, 2시간 `soak` p95도 `13.62 → 15.74초`로 커졌다. 단일 문서(동시 1) 비교에서도 OCR(광학 문자 인식)이 도는 큰 HWP(`exam_kor.hwp` `+16%`, `3-09월_교육_통합_2024-구분선아래20.hwp` `+18%`)가 느려진 반면 서버 없는 명령줄(`docengine md`)은 두 커밋이 같았다. 출발 커밋은 `develop` 빨리 감기 끝인 `220bec7`이며, 수정 코드·시험 커밋은 **`5cfdac3`**이다.

### 6.1 원인과 분리 구조

1차 검토 보완(`47b2c7a`)에서 작업자의 가상 주소 공간(`VmSize`) 증가 교체를 줄이려고 `_pool_worker_loop()`에 서버 본체용 `configure_server_allocator()`를 그대로 호출하고, `_preload_ocr_session()`에서 모든 `InferenceSession.run` 호출마다 `RunOptions("memory.enable_memory_arena_shrinkage", "cpu:0")`을 걸었던 것이 겹쳐 지연을 키웠다.

1. **`mallopt(M_MMAP_THRESHOLD, 128KiB)` 고정**: `configure_server_allocator()`는 서버 본체(`uvicorn`)의 RSS 고착(B-08)을 막기 위해 `M_ARENA_MAX=2`와 `M_MMAP_THRESHOLD=128KiB`를 함께 고정한다. 작업자 프로세스에서도 `128KiB`가 고정되면서 glibc 동적 `mmap` 문턱 조정이 꺼졌고, OCR·HWP·DOCX 변환 중 `128KiB` 이상 임시 버퍼가 매번 `mmap`·페이지 폴트·`munmap`을 반복해 큰 문서 지연의 주된 몫을 만들었다.
2. **매 추론 ONNX CPU 아레나 축소**: `M_MMAP_THRESHOLD`를 풀어도 그림이 여러 장 든 HWP(`3-09월_교육_통합_2024-구분선아래20.hwp`)에서는 그림마다 `_detector.run()`이 끝날 때 ONNX CPU 메모리 아레나를 운영체제에 반납했다가 다음 그림에서 다시 할당·초기화해 `+5.5~6.9%` 지연이 남았다. 반대로 아레나 축소를 아예 끄면 지연은 기준선보다 빨라지지만, OCR 작업이 끝난 뒤 `VmSize`가 `+256MiB` 넘게 남아 OCR 요청마다 `vm_growth` 교체가 일어났다.

이에 서버 본체(`src/docengine/server/__init__.py`의 `create_app()`이 호출하는 `configure_server_allocator()`, 정의: `src/docengine/engines/worker.py`, `M_ARENA_MAX=2`·`M_MMAP_THRESHOLD=128KiB`)는 그대로 유지해 B-08 RSS 해소를 지키고, 작업자 프로세스(`src/docengine/server/pool.py`)의 설정만 아래와 같이 분리했다.

- **`configure_worker_allocator()`**: 작업자에서는 `WORKER_ARENA_MAX = 2`만 `mallopt(M_ARENA_MAX, 2)`로 적용해 glibc 스레드 아레나(스레드당 `64MiB`) 증식에 따른 `VmSize` 조기 교체를 막고, `WORKER_MMAP_THRESHOLD_BYTES = None`으로 두어 `M_MMAP_THRESHOLD`는 `mallopt`를 호출하지 않고 glibc 동적 문턱(최대 `32MiB`)에 맡긴다. `MALLOC_ARENA_MAX`·`MALLOC_MMAP_THRESHOLD_` 환경 변수가 있으면 해당 `mallopt` 호출을 건너뛰어 운영자 값을 존중한다.
- **작업 종료 뒤 1회 OCR 아레나 축소(`_shrink_preloaded_ocr_arenas()`)**: `_preload_ocr_session()`은 각 `InferenceSession.run`을 실행 여부만 표시하는 `_tracking_run`으로 감싸 문서 안의 여러 그림 추론 동안에는 ONNX CPU 아레나를 그대로 재사용하게 한다. 작업이 끝나 결과를 보낸 뒤 `_pool_worker_loop()`가 `gc.collect()`·`release_unused_heap()` 직전에 이번 작업에서 실제로 실행된 세션만 최소 입력(`_detector` `1×3×32×32`, `_recognizer` `1×3×48×32`)으로 `memory.enable_memory_arena_shrinkage="cpu:0"`을 1회 실행한다(실측 약 `23.6ms`: 검출기 `18.1ms`로 `+255.9MiB → -0.1MiB`, 인식기 `5.5ms`로 `+123.9MiB → -0.1MiB`, 비OCR 작업은 `0ms`). 형식 엔진(`src/docengine/engines/`)은 수정하지 않았다.

### 6.2 후보 비교 측정

모든 측정은 커밋·후보별 격리 사본(`git archive` 또는 상수만 바꾼 사본)을 `PYTHONPATH`에 앞세워 포트 `18162`, `TMPDIR=data/tmp`, `DOCENGINE_OCR_MODEL_DIR=data/models/ocr`, Docker LibreOffice(`docengine-lo:26.2.6`) 조건에서 수행했고 매 실행 1분 부하(`/proc/loadavg`)를 함께 기록했다. 원자료 폴더는 `data/bench/pool16/d1-bench/`다.

#### 1) 단일 문서 지연 비교(동시 1, 큰 문서 4종 × `markdown`·`package` × 3회)

원자료: `data/bench/pool16/d1-bench/single-doc-r1/{single-doc.jsonl,single-doc-meta.jsonl}`(`total_seconds` 3회 중앙값, `76b8d0d` 대비 백분율, `recycles_by_reason`, `proc_snapshot.workers`). 16회 실행 전체의 1분 부하 평균은 `1.43~1.74`(최대 `1.66~2.05`)로 균일했다.

| 후보(작업자 설정) | `exam_kor.hwp` md / pkg | `3-09월...20.hwp` md / pkg | `govuk__Annex...docx` md / pkg | `StructuredRefs...xlsx` md / pkg | 1분 부하 평균/최대 | 교체(24건, 이유별) | 유휴 작업자 VmSize/RSS(MiB) |
|---|---:|---:|---:|---:|---:|---|---|
| `76b8d0d` (기준선) | 12.040 / 12.486s | 11.641 / 11.965s | 12.306 / 12.597s | 10.005 / 13.027s | 1.48 / 1.88 | - | - |
| `220bec7` (`arena=2, 128K, 추론별 축소`) | +15.5% / +15.2% | +18.0% / +18.6% | +4.2% / +4.3% | -2.5% / -0.2% | 1.52 / 1.72 | `vm_growth=2` | 531/281, 467/218 |
| `nomallopt-shrink-on` (glibc 기본, 추론별) | +2.7% / +2.8% | +7.2% / +8.5% | -1.9% / -2.9% | -2.7% / -0.8% | 1.63 / 1.95 | `vm_growth=27` | 757/137, 69/41 |
| `nomallopt-shrink-off` (glibc 기본, 축소 끔) | -3.0% / -3.2% | -3.3% / -2.6% | -3.4% / -2.8% | -4.1% / -1.6% | 1.56 / 1.83 | `vm_growth=26` | 757/137, 69/41 |
| `arena2-dyn-shrink-on` (`arena=2, 동적, 추론별`) | -0.2% / +1.2% | +5.5% / +6.5% | -4.4% / -3.6% | -4.0% / -1.7% | 1.61 / 1.88 | `vm_growth=2` | 547/263, 544/246 |
| `arena2-dyn-shrink-off` (`arena=2, 동적, 축소 끔`) | -3.3% / -3.9% | -3.5% / -2.7% | -4.0% / -3.6% | -4.0% / -2.6% | 1.43 / 1.66 | `vm_growth=12` | 483/199, 455/200 |
| `mmap1m-shrink-on` (`arena=2, 1MiB, 추론별`) | +13.0% / +12.6% | +16.6% / +16.9% | +3.3% / +3.9% | -3.8% / -0.8% | 1.54 / 1.84 | `vm_growth=2` | 531/281, 474/222 |
| `mmap4m-shrink-on` (`arena=2, 4MiB, 추론별`) | +11.6% / +7.0% | +14.8% / +16.8% | +3.5% / +2.8% | -3.9% / -1.4% | 1.74 / 2.05 | `vm_growth=2` | 510/251, 537/286 |
| `mmap32m-shrink-on` (`arena=2, 32MiB, 추론별`) | +4.5% / +4.3% | +5.6% / +8.5% | -3.9% / -3.3% | -2.7% / -1.5% | 1.45 / 1.69 | `vm_growth=2` | 575/291, 564/241 |
| `mmap1m-shrink-off` (`arena=2, 1MiB, 축소 끔`) | +4.6% / +4.2% | +3.7% / +4.5% | +3.8% / +3.8% | -3.5% / -2.7% | 1.52 / 1.92 | `vm_growth=12` | 448/197, 462/208 |
| `mmap4m-shrink-off` (`arena=2, 4MiB, 축소 끔`) | +3.2% / +2.8% | +2.9% / +3.6% | +2.9% / +2.4% | -3.0% / -3.4% | 1.43 / 1.70 | `vm_growth=12` | 457/205, 459/202 |
| `mmap32m-shrink-off` (`arena=2, 32MiB, 축소 끔`) | -2.0% / -1.5% | -2.9% / -1.9% | -0.1% / +1.7% | -3.8% / -2.7% | 1.51 / 1.90 | `vm_growth=12` | 452/180, 484/218 |
| `arena2-dyn-shrink-det` (`arena=2, 동적, 검출기 추론별`) | +1.1% / +0.9% | +6.0% / +6.9% | -4.0% / -3.6% | -3.6% / -1.7% | 1.54 / 1.73 | `vm_growth=3` | 550/247, 500/232 |
| `mmap4m-shrink-postjob` (`arena=2, 4MiB, 작업 뒤 1회`) | +3.0% / +2.6% | +1.7% / +2.4% | +2.8% / +3.0% | -3.4% / -1.1% | 1.61 / 1.91 | **`0`** | 514/257, 512/256 |
| `mmap32m-shrink-postjob` (`arena=2, 32MiB, 작업 뒤 1회`) | -2.2% / -4.5% | -3.6% / -2.0% | -3.9% / -3.6% | -3.5% / -1.8% | 1.55 / 1.78 | **`0`** | 564/254, 565/256 |
| **`arena2-dyn-shrink-postjob` (선택: `arena=2, 동적, 작업 뒤 1회`)** | **11.509 (-4.4%) / 11.977s (-4.1%)** | **11.261 (-3.3%) / 11.655s (-2.6%)** | **11.883 (-3.4%) / 12.133s (-3.7%)** | **9.592 (-4.1%) / 12.827s (-1.5%)** | **1.46 / 1.79** | **`0`** | **566/256, 548/250** |

- **관찰**: (가) 작업자 `mallopt`를 완전히 끄면(`nomallopt-*`) 스레드 아레나 증식으로 `VmSize`가 `757MiB`까지 올라 24건 중 `26~27회` 조기 교체가 발생한다. (나) 매 추론 아레나 축소(`*-shrink-on`, 검출기 단독 `shrink-det`)는 `3-09월` HWP가 모두 `+5.5~18.6%`로 5% 기준을 넘는다. (다) 아레나 축소를 끄면(`*-shrink-off`) 5% 안에 들지만 12건의 OCR 작업마다 `vm_growth` 교체(`12회`)가 일어난다. (라) 작업 종료 뒤 1회만 축소하는 `postjob` 3종은 모두 교체 **`0회`**와 5% 이내 지연을 함께 만족한다.

#### 2) `soak 20분` 비교(동시 4, `max_active=4`, `max_waiting=32`)

지휘자 범위 조정에 따라 단일 문서 5% 안 통과 후보 가운데 보수적인 셋(`mmap4m`·`mmap32m`·`arena2-dyn` × `postjob`)과 `76b8d0d`·`220bec7`을 `tools/stress/run.py soak --minutes 20 --concurrency 4 --max-active 4 --max-waiting 32`로 측정했다. 원자료: `data/bench/pool16/d1-bench/soak20-r2/<후보>/{summary.json,metrics.jsonl,loadavg.txt}`.

| 후보 | 성공/실패/503 | 처리량(고유, 문서/분) | p50 / p95 / p99(s) | `hwp` p95 / `docx` p95(s) | 서버 RSS 시작/최대/끝/유휴30초(MiB) | 전체 RSS 최대(MiB) | 1분 부하 평균/최대 | 작업자 교체(이유별) | 30초 뒤 자손/좀비/soffice/LO |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| `76b8d0d` (기준선) | 1,595 / 0 / 0 | 79.60 (71.86) | 1.335 / 14.030 / 18.773 | 13.840 / 19.629 | 54.4 / 785.8 / 624.2 / 624.2 | 3,053.2 | 4.66 / 5.79 | - | 0 / 0 / 0 / 0 |
| `220bec7` (develop 끝) | 1,677 / 0 / 0 | 83.16 (72.35) | 1.006 / 15.394 (+9.7%) / 19.925 | 15.539 / 19.640 | 55.6 / 348.5 / 134.2 / 126.6 | 1,954.7 | 4.48 / 5.54 | 합 36 (`max_jobs=2, vm_growth=34`) | 4 / 0 / 0 / 0 |
| `mmap4m-shrink-postjob` | 1,789 / 0 / 0 | 88.60 (62.15) | 0.943 / 13.939 (-0.6%) / 18.453 | 13.543 / 18.388 | 55.5 / 442.8 / 173.7 / 141.0 | 2,665.0 | 3.59 / 4.67 | 합 23 (`max_jobs=15, vm_growth=8`) | 4 / 0 / 0 / 0 |
| `mmap32m-shrink-postjob` | 1,841 / 0 / 0 | 91.83 (65.50) | 0.916 / 13.397 (-4.5%) / 18.590 | 13.002 / 18.581 | 55.3 / 373.5 / 309.6 / 146.2 | 2,866.1 | 3.50 / 5.91 | 합 34 (`max_jobs=6, vm_growth=28`) | 5 / 0 / 1 / 1 (주기 점검 겹침, 종료 뒤 LO 0) |
| **`arena2-dyn-shrink-postjob` (선택)** | **1,819 / 0 / 0** | **89.82 (65.77)** | **0.935 / 13.484 (-3.9%) / 18.525** | **12.911 / 18.766** | **55.4 / 436.9 / 142.9 / 130.8** | **3,177.5** | **3.86 / 7.53** | **합 32 (`max_jobs=11, vm_growth=21`)** | **4 / 0 / 0 / 0** |

#### 3) `expanded c4 --unique-filenames`(5분) 최종 커밋 대조(`5cfdac3` vs `76b8d0d`)

`soak` 기본 실행은 고정 파일명에서 `InFlight` 공유가 겹치므로, `together16`이 `d1`을 발견한 `--unique-filenames` 조건에서 `mmap4m`과 `arena2-dyn`을 추가로 대조했다. `ab-exp-c4-r2`(`data/bench/pool16/d1-bench/ab-exp-c4-r2/`)에서 `mmap4m-shrink-postjob`은 `p95=15.219s`(부하 `5.30/6.51`, `411건`, `max_jobs=4`)로 기준선(`14.2~14.3s`)보다 약 1초 높았고, `arena2-dyn-shrink-postjob`은 `p95=14.253s`(부하 `5.09/5.88`, `424건`, `max_jobs=3, vm_growth=1`)로 기준선 수준을 회복했다(당시 `ab-exp-c4-r2`의 `76b8d0d` 실행은 외부 시험과 겹쳐 부하 `7.18/10.73`이라 제외).

확정한 코드를 커밋한 **`5cfdac3`** 사본(`git archive 5cfdac3`)과 `76b8d0d` 사본을 조용한 조건에서 다시 짝지어 측정한 결과(`data/bench/pool16/d1-bench/ab-exp-c4-5cfdac3/{76b8d0d,5cfdac3}/expanded_c4/summary.json`, `metrics.jsonl`, `loadavg.txt`)는 아래와 같다.

| 커밋 | 성공 / 실패 / 503 | 고유 처리량(문서/분) | p50(s) | p95(s) | p99(s) | 서버 유휴 RSS(MiB) | 전체 RSS 최대(MiB) | 1분 부하 평균/최대 | 작업자 교체(이유별) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `76b8d0d` (기준선) | 386 / 0 / 0 | 74.31 | 1.381 | 14.321 | 20.369 | 448.5 | 2,514.2 | 4.67 / 6.52 | - |
| **`5cfdac3` (수정 커밋)** | **424 / 0 / 0** | **80.38 (+8.2%)** | **1.068 (-22.7%)** | **14.261 (-0.4%)** | **20.352 (-0.1%)** | **63.6 (-85.8%)** | **3,099.2** | **5.42 / 6.43** | **합 4 (`max_jobs=4`, `vm_growth=0`)** |

### 6.3 선택한 값과 운영 문서 반영

- **선택값**: 작업자는 `WORKER_ARENA_MAX = 2`, `WORKER_MMAP_THRESHOLD_BYTES = None`(glibc 동적 문턱), `WORKER_OCR_ARENA_SHRINKAGE = True`(작업 종료 뒤 1회 축소)를 채택했다(`src/docengine/server/pool.py`).
- **합격선 대조**: (1) 큰 문서 4종 단일 문서 지연이 `76b8d0d` 대비 `-1.5% ~ -4.4%`로 전 항목이 5% 기준 안이자 기준선보다 빠르고, `expanded c4 --unique-filenames` p95도 `14.261s`(기준선 `14.321s` 대비 `-0.4%`)·`soak 20분` p95 `13.484s`(기준선 `14.030s` 대비 `-3.9%`)다. (2) `soak 20분` 뒤 서버 본체 유휴 RSS는 `130.8MiB`로 기존 `pool16` 기록(`131.8MiB`)과 같고 기준선(`742.5MiB`의 절반 `371.2MiB`)을 크게 밑돈다. (3) 작업자 `vm_growth` 교체는 단일 문서 24건 `0회`, `expanded c4` 424건 `0회`, `soak 20분` 1,819건 `21회`(요청의 `1.15%`, `220bec7`의 `34회` 대비 `-38%`)로 잦지 않다.
- **운영 문서 갱신(`docs/ops/README.md` 2.2절)**: `MALLOC_ARENA_MAX`와 `MALLOC_MMAP_THRESHOLD_` 환경 변수의 기본 분리 동작(서버 본체 `128KiB`·아레나 `2` vs 작업자 동적 문턱·아레나 `2`)과 덮어쓰기 시 주의점(값의 크기와 상관없이 `MALLOC_MMAP_THRESHOLD_`를 설정하면 서버 본체는 `128KiB` 고정을 건너뛰고 자식 작업자도 동적 문턱 대신 지정한 고정 문턱을 쓰게 됨)을 추가했다.

### 6.4 추가 시험·검토 보완과 확인하지 못한 것

- **단위 시험(`tests/unit/server/test_pool.py`)**:
  - `configure_worker_allocator`: 기본값(`WORKER_ARENA_MAX=2`, `WORKER_MMAP_THRESHOLD_BYTES=None`), 환경 변수 덮어쓰기, `mallopt` `0` 반환 시 미적용 및 경고 로그, `libc.so.6` 적재 실패 경고 로그를 검증한다(`m1`, 상수 `_M_ARENA_MAX`·`_M_MMAP_THRESHOLD`는 `worker.py`에서 직접 가져와 중복 제거).
  - 서버 본체·작업자 실제 glibc 분리(`test_create_app_applies_server_allocator_separately_from_workers`, `test_worker_process_uses_worker_allocator_not_server_128k_mmap_threshold`, `O2`): 새 프로세스에서 `create_app()`을 띄워 서버 본체(`512KiB×4` `hblks_delta==4`, 6스레드 아레나 `<220MiB`)와 작업자(`512KiB×4`·`2MiB×2` `hblks_delta==0`, `36MiB` `1`, 6스레드 아레나 `<220MiB`)의 분리 및 `MALLOC_MMAP_THRESHOLD_`·`MALLOC_ARENA_MAX` 덮어쓰기를 실측한다.
  - 작업 중 `run_options` 불변 및 작업 뒤 1회 OCR 아레나 축소(`S1`·`m2`): 모델 파일 유무와 관계없이 실행되는 단위 시험과 실제 `WorkerPool(1)`·PP-OCRv5 `onnxruntime.InferenceSession.run` 기록 시험으로, 평소 추론에는 호출자의 `run_options`(`None` 또는 사용자 지정 객체)가 그대로 넘어가고 작업 종료 뒤 1회만 `memory.enable_memory_arena_shrinkage="cpu:0"`이 넘어가며 대형 추론 2회 연속에도 교체가 `0회`임을 단언한다.
  - OCR 아레나 축소 예외 처리(`O1`): `_shrink_used_sessions`의 예외 포착을 `except Exception`으로 넓혀 `Exception`을 직접 상속하는 `onnxruntime` 예외(`InvalidArgument` 등)가 작업자 루프 밖으로 새지 않고 경고 한 줄을 남기며 `crash=0`·`replacements=0`으로 작업자를 유지함을 프로세스 내부와 실제 `WorkerPool(1)`에서 모두 검증한다.
- **변이 검출·재현 및 RED 확인**:
  - `mB3`(평소 추론 `_tracking_run`에 `shrink_options` 전달): 새 시험 3건 실패(`assert [RunOptions, ...] == [None, custom_opts, None]`, `WorkerPool` `run_log` 불일치 등).
  - `mA`(작업자 루프에서 `configure_server_allocator()` 호출): 2건 실패(`assert 4 == 0`).
  - `mS`(`create_app()`에서 `configure_server_allocator()` 제거): 1건 실패(새 프로세스 서버 본체 `assert 0 == 4`).
  - `O1`/`mE` 재현(축소 최소 입력 `(1, 4, height, 32)`로 실제 `onnxruntime` `InvalidArgument` 유발): 수정 전 `5cfdac3`에서는 `same_pid=False`, `replacements=2`, `crash=2`로 작업자가 죽었으나, 보완 뒤에는 `same_pid=True`, `replacements=0`, `crash=0`과 함께 `작업자 OCR 아레나 축소 실패` 경고를 남기고 정상 유지했다.
  - 수정 전 커밋 `220bec7` 사본에서 새 할당자·서버 분리·작업 뒤 OCR 축소 시험 3건이 모두 단언 실패했고, `5cfdac3` 사본에서 `O1` 축소 예외 시험이 실패함을 확인했다.
- **통과 확인**: `tests/unit/server/`·`test_req_srv_031_worker_pool.py` 77건(`test_req_srv_031~036` 전체 서버 적합성 포함 103건), 공통 확인(`test_req_srv_020_server.py`·`test_req_srv_023_streaming.py`·`test_req_srv_025_result_keys.py`·`test_req_eng_004_memory_limit.py`) 84건, `ruff check`·`ruff format --check`·`mypy src` 통과.
- **확인하지 못한 것**: 리눅스 glibc 외 환경(musl·macOS·Windows)의 할당자 동작은 실행하지 못했다. 2시간 전체 `soak`과 `expanded c8` 5분×3 A/B는 20분 `soak`과 5분 `expanded c4` 대조로 갈음했으며, 전체 말뭉치·장시간 재확인은 `together16` 범위다.
