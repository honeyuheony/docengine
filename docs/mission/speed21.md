# mission-17 speed21 노드: 문서당 고정 비용과 파싱 시간 단축

출력을 한 바이트도 바꾸지 않고 docengine의 처리 시간을 줄인 기록입니다. 출발점은 develop `3f3c820`(0.0.7에 hwp5 조판 비용 상한을 더한 커밋)이고, 기준 시간은 0.0.7(`06921cd`)을 같은 방법으로 잰 base21 측정입니다. 이 문서의 원자료는 저장소 밖 측정 폴더 `data/mission21/speed21/`(아래 「측정 폴더」)에 있습니다.

## 1. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1` 계약 C4-2: 빈 txt 왕복 고정 비용이 0.0.7의 절반 이하이고, parse-gold 369건 라이브러리 경로 파싱 합계가 30% 이상, 서버 경로 hwpx 문서당 중앙값이 20% 이상, o-office 문서당 중앙값이 실제 서버 이미지에서 20% 이상 줄었다(번갈아 측정) | 닿지 못함(o-office) | (가) 0.2110·0.2108초 → 0.0069·0.0070초(−96.7%). (나) 125.39·125.01초 → 47.77·47.61초(−61.9%). (다) hwpx 두 쌍 −31.5%·−47.2%. o-office는 실제 서버 이미지 네 쌍 −20.5%·−18.3%·−49.6%·−15.6%(쌍 변화의 중앙값 −19.4%)로 판정 기준(세 쌍 모두 또는 중앙값 20% 이상)에 못 미침. 시험 환경(docker run) 네 쌍은 −10.0~−15.1%. 6.3·6.5절 |
| `c2` 계약 C4-1·C4-3·C4-4: base21 기준 출력 전체와 바이트가 같고, 문서마다 메모리 상한을 건 격리가 유지된다 | 닿음 | 서버 경로 1,504건 중 1,500건 같음, 다른 4건은 변환 시각을 그리는 문서 두 개의 시각 숫자뿐(출발 커밋끼리도 다름). 라이브러리 경로 1,192건 같음. 문서마다 새 프로세스·새 `RLIMIT_AS`·앞 문서 상태 없음을 두 경로에서 시험. hwp5 조판은 건너뛰지 않음(`engines/hwp`·`engines/hwp_layout` 바꾸지 않음). 7절·8절 |

세 가지를 바꿨습니다. (1) 라이브러리 경로·명령줄의 엔진 자식을 문서마다 새 인터프리터로 띄우지 않고 import만 끝낸 템플릿에서 fork합니다. (2) 변환 서버 작업자와 주 프로세스가 시작 객체를 gc 순회에서 뺍니다. (3) 변환 서버 작업자가 LibreOffice 첫 시작 프로필을 메모리에 한 번 만들어 두고 문서마다 그 요청의 새 프로필로 풀어 씁니다. 출력은 바꾸지 않았습니다. 목표 가운데 o-office 중앙값 20%는 판정 기준인 실제 서버 이미지 측정에서 쌍 변화의 중앙값이 −19.4%로 조금 못 미쳤고, 시험 환경(LibreOffice를 docker run으로 띄움)에서는 −10~−15%였습니다. 남은 시간의 대부분이 문서마다 새로 띄우는 LibreOffice 프로세스이기 때문입니다(6.3절).

## 2. 기준과 측정 방법

### 2.1 0.0.7 기준(base21)

| 항목 | 0.0.7 값 | 목표(계약 C4-2) |
|---|---:|---|
| (가) 라이브러리 경로 자식 시작 비용(빈 txt `api.parse` 50회 중앙값) | 0.2153초 | 절반 이하(0.108초 이하) |
| (나) parse-gold 369건 라이브러리 경로 파싱 합계(OCR 끔, LibreOffice 끔) | 146.6초 | 30% 이상 단축 |
| (다) 서버 경로 o-office 112건 문서당 중앙값 | 1.33초 | 20% 이상 단축 |
| (다) 서버 경로 hwpx 189건 문서당 중앙값 | 0.038초 | 20% 이상 단축 |

### 2.2 번갈아 측정

같은 기계(12코어)를 다른 노드와 함께 쓰므로 base21 값과 바로 비교하지 않고, 출발 커밋 `3f3c820`과 새 커밋을 `git archive`로 푼 두 사본(`src-3f3c820`, `src-<커밋>`)을 `PYTHONPATH`로 바꿔 가며 같은 명령으로 번갈아 잽니다(A=출발 커밋, B=새 코드). 구간마다 시작·끝의 `uptime`을 남깁니다. 측정 중에 사본을 고치지 않으므로 측정 도중 코드가 섞이지 않습니다.

- (가)·(나): base21의 `corpus/measure_timing.py`의 `lib-startup`(50회)과 `lib-parse-gold`(369건)를 `DOCENGINE_OFFICE_RENDERER=none`, OCR 모델 없음 조건으로 그대로 씁니다. 이 스크립트는 1분 부하가 3.0 이하로 내려가기를 기다린 뒤 시작합니다.
- (다): 사본 서버를 포트 18223에 `--max-active 1`, base21과 같은 LibreOffice 실행 명령(`docker run --rm --network none ... docengine-lo:26.2.6 timeout -k 5 {timeout} soffice`), OCR 없음으로 띄우고, 문서를 하나씩 `outputs=package,chunks,markdown`으로 보내 벽시계 시간을 잽니다(`scripts/ab_server.sh`, `scripts/send_docs.py`). 서버를 띄운 직후 빈 txt 두 건으로 작업자를 데우고 그 시간은 넣지 않습니다.

## 3. 병목 목록(출발 커밋 실측)

| 항목 | 시간이 쓰이는 곳 | 줄인 방법 | 출력 위험 |
|---|---|---|---|
| (가) 자식 시작 0.215초 | 문서마다 새 인터프리터가 `docengine.engines`(모든 엔진 등록)를 다시 import한다. `python -X importtime -c "import docengine.engines.worker"` 누적 200.8ms(hwp 72ms, base 35ms, detect 32ms, pdf 21ms, csv 18ms, md 12ms). | D1 | 없음. 같은 코드가 같은 입력을 처리한다. |
| (나) parse-gold 146.6초 | 문서마다 자식 시작 약 0.2초 × 369건(합계의 절반 남짓). 자식 없이 프로세스 안에서 파싱만 재면 docx 23.0·pptx 3.2·xlsx 3.3·hwpx 20.3초(합 49.8초). image 56건은 OCR 없음 조건에서 자식이 `MISSING_COMPONENT`를 낼 때까지 0.355초씩 쓴다. | D1 | D1과 같다. |
| 서버 왕복(빈 txt, LibreOffice 끔) 0.021초 | 요청 하나에서 작업자가 작업 뒤 `gc.collect()`·`malloc_trim`을 마치고 idle을 보낼 때까지 응답 tar가 기다린다. 이 대기가 빈 txt 10.2ms 중 7.9ms(중앙값). `gc.collect()`가 작업자 시작 객체 약 6만 개를 매번 순회한다. | D2 | 없음. 메모리를 회수하는 시점만 같고 순회 대상만 줄어든다. |
| (다) hwpx 0.038초 | 같은 대기가 hwpx 요청 중앙값 33.7ms 중 14.5ms. hwpx 한 건 뒤 `gc.collect()` 12.4ms(시작 객체를 고정하면 0.2ms). 나머지는 hwp5와 함께 쓰는 조판(`engines/hwp_layout`)으로, 이 노드에서는 고치지 않았다. | D2 | 없음 |
| (다) o-office 1.33초 | 중앙값 주변 45건에서 작업자 시간의 94%가 LibreOffice 실행 대기다. LibreOffice 한 번 = docker run 약 0.30초 + soffice 0.51초(빈 프로필 첫 시작) + 변환. 컨테이너 안에서 soffice 한 번은 빈 프로필 509ms, 미리 만든 프로필 복사 383ms, 글꼴 캐시까지 복사 333ms였다. 설정 파일만 지금 내용으로 덮어써도 326ms여서 절약은 첫 시작 산출물(확장 등록 캐시 등)에서 나온다. doc·ppt는 LibreOffice를 두 번 부른다. | D3, D2 | LibreOffice 설정 내용은 같고 첫 시작 캐시만 미리 만든 것을 쓴다. 전 말뭉치 바이트 비교로 확인했다(7절). |
| 실제 서버 이미지 | `docengine-server:bundle20m-noperl-lo1`(soffice를 컨테이너 안에서 바로 실행)에서 빈 txt 왕복 0.474초, 짧은 txt 0.474초, `outputs=markdown`도 0.517초였다. 그 안에서 soffice 한 번은 빈 프로필 0.445초, 미리 만든 프로필 0.325초. | D3 | 위와 같다. |

## 4. 승인한 설계와 격리 근거

설계는 지휘자 승인(2026-12-17, 조건 여섯 가지)을 받았습니다.

### 4.1 D1: 라이브러리 경로 자식을 템플릿에서 fork(`src/docengine/engines/worker.py`)

- 리눅스(`os.pidfd_open`이 있는 경우)에서 `EngineRun`·`CappedCall`이 엔진 자식을 띄울 때, 같은 상태로 두 번째 자식을 요청하면 템플릿 프로세스를 하나 띄웁니다. 템플릿은 부모의 spawn 준비 자료(`sys.path`, 작업 폴더 등)를 받아 지금 자식 부트스트랩과 같은 `docengine.engines.worker`만 import하고, 시작 객체를 `gc.freeze()`한 뒤 fork 요청을 기다립니다. 템플릿이 준비되기 전의 실행과 템플릿을 쓸 수 없는 실행은 지금처럼 새 인터프리터 자식으로 띄웁니다.
- 부모는 지금과 같은 파이프 네 개(입력, 결과, 생명선, sentinel)를 만들고, 자식 쪽 끝과 부모의 현재 표준 입력·출력·오류를 유닉스 소켓(SCM_RIGHTS, 소켓으로 열린 파일을 넘기는 방법)으로 템플릿에 넘깁니다. 템플릿은 fork하고, 자식은 받은 표준 입출력을 0·1·2에 붙인 뒤 지금의 `_subprocess_child_main`을 그대로 돕니다(감시 스레드, 입력 수신, `_cap_address_space`로 `RLIMIT_AS`, 엔진 실행). 끝나면 atexit 처리기와 표준 출력을 마무리하고 `os._exit`합니다.
- 템플릿은 자식 pid와 pidfd(프로세스를 가리키는 파일)를 부모에게 돌려주고, 자식이 끝나면 `waitpid`로 거둬 `os.waitstatus_to_exitcode` 값을 그 자식의 sentinel 사본에 씁니다. 부모는 sentinel에서 종료 코드를 읽으므로 시험이 확인하는 종료 코드(70, 3, 9)가 그대로 전달됩니다. kill은 `signal.pidfd_send_signal`로 보내 거둔 뒤 같은 pid를 받은 다른 프로세스에 닿지 않습니다.
- 상태 키: 실행 파일, 인터프리터 플래그, spawn 준비 자료, `os.environ`, 모든 `RLIMIT_*`, umask, docengine 소스 파일의 (경로, 수정 시각, 크기)가 템플릿을 띄울 때와 같아야 그 템플릿을 씁니다. 다르면 새 템플릿을 띄웁니다(최근 4개까지 살려 둡니다). 그래서 시험이 `monkeypatch.setenv`나 `PYTHONPATH`의 sitecustomize로 환경을 바꾸면 지금처럼 새 환경의 프로세스가 문서를 맡습니다.
- 수명: 템플릿은 띄운 스레드가 끝나면 SIGKILL을 받고(`PR_SET_PDEATHSIG`, 템플릿을 띄운 스레드가 템플릿만큼 살도록 전용 스레드에서 띄움), 제어 통로가 끊기면 이미 fork한 자식을 다 거둔 뒤 끝납니다. 부모가 fork되면 자식 쪽은 물려받은 템플릿을 쓰지 않습니다. fork 요청에 답하지 않는 템플릿(멈춤 등)은 그 실행을 새 인터프리터로 넘기고, 다음 실행 전에 끝낸 뒤 새로 띄웁니다. 템플릿은 스레드가 하나일 때만 준비 신호를 보냅니다(sitecustomize 등이 스레드를 띄웠으면 fork하지 않음). `DOCENGINE_CHILD_TEMPLATE=0`이면 늘 새 인터프리터를 띄웁니다.

격리 근거(계약 C4-3)

1. 새 상태: 문서 하나는 템플릿에서 막 fork한 새 프로세스 하나에서만 돌고, 그 프로세스는 문서가 끝나면 끝납니다. 템플릿은 문서 바이트·경로를 받지 않고(fork 요청에는 fd만 옵니다) 엔진 코드를 돌리지 않으므로, 모든 문서는 「모듈 import만 끝낸 같은 상태」에서 시작합니다. 자식이 쓴 메모리는 copy-on-write로 자식에만 남습니다. 새 인터프리터 자식과 다른 점은 import를 문서마다 다시 하지 않는 것과 해시 시드·고정한 시작 객체를 함께 쓰는 것뿐이고, `random`은 CPython이 fork 뒤 자식에서 다시 시드합니다.
2. 새 상한: `RLIMIT_AS`는 지금과 같은 `_cap_address_space`가 자식마다 겁니다. 템플릿이 미리 잡은 주소 공간은 지금 「다시 읽은 주 모듈·sitecustomize」를 더하는 규칙과 같게 시작 몫으로 더해지므로 변환이 쓸 수 있는 몫은 같습니다(기존 시험 `test_both_paths_leave_the_same_address_space_to_the_conversion`이 spawn 경로와 16MiB 안에서 같음을 확인).
3. 해시 시드: 템플릿의 자식들은 같은 해시 시드를 씁니다. base21의 재수집 35건이 서로 다른 시드의 프로세스에서 바이트까지 같았고, 7절의 전 말뭉치 비교로 다시 확인했습니다.

### 4.2 D2: 작업자·서버 주 프로세스의 `gc.freeze()`(`src/docengine/server/pool.py`, `src/docengine/server/__init__.py`)

풀 작업자는 시작과 OCR 모델 사전 적재 직후, 서버 주 프로세스는 앱 시작(lifespan) 직후 `gc.collect(); gc.freeze()`로 시작 객체를 gc 순회에서 뺍니다. 작업 뒤의 정리(`gc.collect`, `malloc_trim`, OCR 아레나 축소)는 그대로 두므로 메모리 회수 동작은 같고, 순회할 객체만 줄어듭니다.

### 4.3 D3: LibreOffice 프로필 템플릿(`src/docengine/engines/render/backends.py`, `src/docengine/server/pool.py`)

변환 서버의 작업자는 시작할 때 템플릿을 쓰겠다고 표시합니다(`keep_profile_templates`). 작업자가 같은 실행 명령 틀로 LibreOffice를 두 번째로 부를 때, 우리가 쓴 빈 txt 하나를 지금과 같은 실행 명령·같은 기본 설정으로 변환해 첫 시작 프로필(확장 등록 캐시 등과, `HOME`이 작업 폴더인 명령 틀의 fontconfig 캐시)을 만들고, 그 파일을 작업자 메모리로 읽은 뒤 만든 폴더는 지웁니다. 그 뒤 문서마다 그 요청의 새 임시 작업 폴더에 템플릿을 풀어 쓰고, `registrymodifications.xcu`와 글꼴은 지금과 똑같이 새로 씁니다. 템플릿을 만들지 못하면 그 작업자는 지금처럼 빈 프로필로 변환합니다. 라이브러리 경로와 첫 변환은 바뀌지 않습니다(문서마다 프로세스가 바뀌거나 한 번만 변환하면 템플릿 때문에 LibreOffice를 한 번 더 부르게 될 뿐이므로).

문서마다 새 임시 프로필을 쓴다는 요구(REQ-ENG-046)와 요청이 끝나면 임시 폴더가 빈다는 요구(REQ-SRV-020)는 그대로입니다. 템플릿에는 문서 내용이 들어가지 않고, 문서는 풀어 쓴 사본만 고칩니다.

처음 커밋(`5ab2473`)은 템플릿을 서버 pid로 이름 붙인 `TMPDIR` 폴더에 두고 작업자끼리 나눠 썼으나, 그 폴더가 서버가 사는 동안 임시 폴더에 남아 REQ-SRV-020 시험(`test_req_srv_020_conversion_leaves_no_file_in_temp_or_memory_fs`)과, 준비 점검이 LibreOffice를 docx 표본에만 부른다는 시험(`test_readiness_calls_libreoffice_only_for_docx_among_probe_samples`)에 걸렸습니다. 기존 단언은 바꾸지 않고 `29f2ef0`에서 위와 같이 작업자 메모리에 두고 두 번째 변환부터 만들도록 고쳤습니다. 작업자마다 템플릿을 한 번씩 만들므로 작업자 하나가 100건을 처리하는 동안 LibreOffice를 한 번 더 부릅니다.

### 4.4 승인 조건과 대응

| 조건 | 대응과 근거 |
|---|---|
| 1. 템플릿 수명(PR_SET_PDEATHSIG와 제어 통로 EOF), 부모 SIGKILL 뒤 템플릿이 사라짐 | 4.1절의 수명 규칙. 시험 `test_req_nfr_004_template_ends_when_its_caller_is_killed`가 호출자를 SIGKILL한 뒤 10초 안에 템플릿 pid가 사라짐을, `test_req_nfr_004_stopped_template_ends_when_its_caller_is_killed`가 템플릿을 SIGSTOP으로 멈춰 제어 통로 EOF를 읽지 못하게 해도 사라짐(PR_SET_PDEATHSIG)을 확인한다. |
| 2. daemon 풀 안에서 부르는 형태(`test_req_eng_006_daemon_caller.py`) 통과와 풀 작업자가 끝날 때 템플릿 정리 | 그 파일을 포함한 엔진 프로세스 시험 79건 통과(8절). 시험 `test_req_nfr_004_template_ends_with_the_daemon_pool_worker_that_started_it`가 spawn 풀 작업자가 끝난 뒤 템플릿 pid가 사라짐을 확인한다. |
| 3. 끄는 길 `DOCENGINE_CHILD_TEMPLATE=0`, 두 경로 시험, 운영 문서 | 격리 시험이 `template`·`new_interpreter` 두 경로로 돈다. `docs/ops/README.md` 2.2절 표와 3.1절, `docs/api/README.md`, `docs/pilot.md`에 적었다. |
| 4. 서버 모드 템플릿 메모리(PSS) | 9절. 변환 서버는 템플릿을 띄우지 않는다. 라이브러리 경로 템플릿은 PSS 34MiB. |
| 5. 템플릿에 문서 바이트·경로가 들어가지 않음(주석과 시험) | `_ForkTemplate` 주석, 시험 `test_req_nfr_004_template_holds_no_pipe_that_carries_the_document`가 자식이 문서를 처리하는 동안 템플릿이 쥔 파이프가 그 자식의 sentinel 하나뿐임을 확인한다. |
| 6. 점수판(bench)의 src 다시 읽기, 측정 사본이 섞이지 않음 | 점수판 러너(`docengine_runner`, `structure_runner`)는 문서마다 별도 프로세스로 `api.parse`를 한 번만 부르므로, 두 번째 요청부터 템플릿을 띄우는 규칙상 템플릿이 생기지 않고 지금처럼 문서마다 src를 새로 읽는다. 한 프로세스가 여러 문서를 부를 때도 상태 키에 docengine 소스 파일과 `sys.path`·`PYTHONPATH`가 들어 있어 파일이 바뀌거나 다른 사본을 가리키면 새 템플릿을 띄운다. 시험 `test_req_nfr_004_changed_docengine_source_file_changes_the_template_key`와 `test_req_nfr_004_engine_process_imports_docengine_from_the_callers_location`. |

## 5. 고친 것(커밋)

| 커밋 | 종류 | 내용 |
|---|---|---|
| `16e3505` | 구조 변경 | 엔진 자식의 spawn 준비 자료 만들기를 `_spawn_preparation`으로 분리 |
| `5ee65c5` | 동작 변경 | 라이브러리 경로 엔진 자식을 import만 끝낸 템플릿에서 fork(D1), 운영·API·시범 운영 문서 |
| `ec00b68` | 동작 변경 | 풀 작업자·서버 주 프로세스 `gc.freeze`(D2) |
| `5ab2473` | 동작 변경 | 변환 서버 작업자의 LibreOffice 첫 시작 프로필 템플릿(D3), 운영 문서 |
| `29f2ef0` | 동작 변경 | D3 템플릿을 임시 폴더 대신 작업자 메모리에 두고 두 번째 변환부터 만들기(REQ-SRV-020, 준비 점검 시험) |

형식별 파서(docx·pptx·xlsx·hwpx)는 고치지 않았습니다. (가)·(나)·hwpx는 위 변경으로 목표에 닿았고, o-office에서 작업자의 파이썬 몫은 요청 중앙값 920ms 가운데 28ms라 파서를 고쳐도 목표에 닿지 않습니다(6.3절). hwpx 파싱 시간의 대부분은 hwp5와 함께 쓰는 조판(`engines/hwp_layout`, 이 노드에서는 고치기 전에 물어야 하는 범위)입니다.

## 6. 전후 시간

A는 출발 커밋 `3f3c820` 사본입니다. B는 6.1·6.2절과 6.4절의 앞 다섯 행이 `5ab2473`, 6.3절과 6.4절 끝 행이 최종 코드 `29f2ef0` 사본입니다. 두 커밋의 라이브러리 경로 코드(`engines/worker.py`)는 같고 `29f2ef0`은 변환 서버의 LibreOffice 템플릿만 고쳤으므로 6.1·6.2절은 다시 재지 않았습니다. 한 행은 같은 시간대에 A와 B를 잇달아 잰 한 쌍이고, 변화는 그 쌍의 B/A − 1입니다. 원자료는 측정 폴더 `ab-*`의 `run-*.json`·`A*.json`·`B*.json`(필드 `records[].seconds`, `stats.median`, `all_369.sum`)과 `uptime.txt`입니다.

### 6.1 (가) 라이브러리 경로 자식 시작 비용(빈 txt `api.parse` 50회 중앙값, `ab-lib-startup`)

| 쌍 | A | B | 변화 | 1분 부하(A 시작 → B 끝) |
|---|---:|---:|---:|---|
| 1 | 0.2110초 | 0.0069초 | −96.7% | 1.08 → 1.07 |
| 2 | 0.2108초 | 0.0070초 | −96.7% | 1.07 → 1.13 |

0.0.7 기준 0.2153초의 절반(0.108초)보다 훨씬 작습니다. 첫 호출(템플릿이 아직 없을 때)은 지금처럼 새 인터프리터로 약 0.23초가 듭니다.

### 6.2 (나) parse-gold 369건 라이브러리 경로 파싱 합계(OCR 없음, LibreOffice 끔, `ab-lib-parse-gold`)

| 쌍 | A 합계 | B 합계 | 변화 | A 비이미지 313건 | B 비이미지 313건 | 1분 부하 |
|---|---:|---:|---:|---:|---:|---|
| 1 | 125.39초 | 47.77초 | −61.9% | 109.42초 | 44.13초 | 1.12 → 1.10 |
| 2 | 125.01초 | 47.61초 | −61.9% | 109.00초 | 43.97초 | 1.10 → 1.00 |

오류 수는 A·B 모두 `pptx:UNSUPPORTED_FORMAT` 1건, `image:MISSING_COMPONENT` 56건으로 같습니다. A가 base21의 146.6초보다 작은 것은 이번 측정 시간대의 부하가 낮았기 때문입니다(base21 구간 2.62 → 4.89).

### 6.3 (다) 서버 경로 문서당 중앙값(`--max-active 1`, LibreOffice는 시험 환경 docker run)

최종 코드 `29f2ef0`(B)과 출발 커밋(A)을 번갈아 잰 값입니다(`ab-oofice-112-final`, `ab-oofice-112-final2`, `ab-hwpx-189-final`). 「문서별 비율」은 같은 문서의 B/A − 1을 112건에서 모은 중앙값입니다.

| 묶음 | 쌍 | A | B | 변화 | 문서별 비율 | 1분 부하(A 시작 → B 끝) |
|---|---|---:|---:|---:|---:|---|
| o-office 112건 | 1 | 1.0412초 | 0.8839초 | −15.1% | −19.5% | 0.57 → 1.33 |
| o-office 112건 | 2 | 1.0617초 | 0.9561초 | −10.0% | −17.9% | 1.30 → 2.69 |
| o-office 112건 | 3 | 1.0662초 | 0.9471초 | −11.2% | −18.6% | 1.88 → 1.87 |
| o-office 112건 | 4 | 1.0489초 | 0.8916초 | −15.0% | −17.9% | 1.67 → 3.31 |
| hwpx 189건 | 1 | 0.0338초 | 0.0231초 | −31.5% | — | 2.15 → 2.16 |
| hwpx 189건 | 2 | 0.0429초 | 0.0226초 | −47.2% | — | 2.31 → 2.69 |

hwpx는 목표(20%)를 넘었고, o-office는 네 쌍 모두 목표에 못 미쳤습니다(−10.0~−15.1%). 3번 쌍의 B 구간에는 LibreOffice 실험(컨테이너 안 soffice 12회, 약 10초)이 겹쳤습니다.

템플릿을 공유 폴더에 두던 `5ab2473`(4.3절)을 같은 방법으로 잰 세 쌍은 A 1.6107·1.2432·1.1520초 → B 0.9105·0.8863·0.9185초(−43.5%, −28.7%, −20.3%, 문서별 비율 −21%)였습니다(`ab-oofice-112-r1`, `ab-oofice-112-r2`). 두 커밋의 B는 0.88~0.96초로 비슷하고, 차이는 주로 A가 부하에 따라 1.04~1.61초로 흔들린 데서 옵니다. 빈 프로필로 시작하는 LibreOffice가 부하에 더 민감하다고 보지만 확인하지 못한 추정입니다.

새 코드에서 남은 시간을 나누면(o-office 중앙값 주변 45건, 작업자 안 시각 기록 `trace-oofice`) 요청 중앙값 920ms 가운데 LibreOffice 프로세스 실행이 786ms, 작업자의 파이썬 몫이 28ms, 작업 앞뒤가 4ms였습니다. 남은 LibreOffice 시간은 docker run(약 0.30초)과 soffice 자체이며, 출력이 같은 범위에서 더 줄일 설정을 찾지 못했습니다. 컨테이너 안에서 레이아웃 글꼴을 템플릿에 넣고 글꼴 캐시를 살리는 방법, `SAL_USE_VCLPLUGIN=svp`, Java 끄기, 템플릿 파일의 수정 시각 보존은 모두 빈 txt 변환 시간(약 330ms)을 바꾸지 못했습니다(`lo-exp3`).

### 6.4 보조 측정

| 항목 | A | B | 변화 | 근거 |
|---|---:|---:|---:|---|
| 서버 왕복 고정 비용(빈 txt 100회, LibreOffice 끔, `outputs=package,chunks,markdown`) | 0.0134 / 0.0135초 | 0.0029 / 0.0029초 | −78% | `ab-roundtrip-nolo` |
| 서버 왕복(빈 txt 30회, LibreOffice 켬, 시험 환경 docker run) | 0.8225 / 0.8419초 | 0.6295 / 0.6429초 | −23.5% | `ab-roundtrip-lo` |
| 실제 서버 이미지 `bundle20m-noperl-lo1`에 사본 src를 올린 빈 txt 왕복(30회) | 0.4699 / 0.4697초 | 0.3362 / 0.3366초 | −28.4% | `realimg-ab` |
| 같은 이미지의 짧은 txt(`hello world`) 왕복(30회) | 0.4699 / 0.4694초 | 0.3380 / 0.3366초 | −28.2% | `realimg-ab` |
| 같은 이미지의 o-office 중앙값 주변 45건 중앙값 | 0.7364 / 0.7398초 | 0.6051 / 0.6038초 | −18% | `realimg-ab` |
| 같은 이미지의 o-office 112건 중앙값(최종 코드 `29f2ef0`, 한 쌍, 부하 2.96 → 2.62) | 0.7342초 | 0.5838초 | −20.5%(문서별 비율 −23.7%) | `realimg-oofice112` |

실제 이미지는 soffice를 컨테이너 안에서 바로 실행하고 `HOME`이 문서마다 바뀌지 않아 글꼴 캐시를 복사하는 몫이 없으므로, o-office 절약은 시험 환경(docker run마다 새 `HOME`)보다 작습니다. 실제 이미지 측정은 이미지에 설치된 0.0.6 패키지 대신 `PYTHONPATH`로 올린 두 사본을 import했습니다(컨테이너 안 `docengine.__file__`가 올린 경로임을 확인). 남은 시간의 대부분은 문서마다 새로 띄우는 LibreOffice 자체(시험 환경은 docker run 약 0.30초 포함)입니다.

### 6.5 o-office 실제 서버 이미지(판정 기준)

지휘자가 2026-12-18에 계약 C4-2의 o-office 판정을 실제 서버 이미지(soffice를 이미지 안에서 직접 실행)에서 번갈아 3쌍 이상 잰 값으로 정했습니다. 시험 환경은 문서마다 docker run 약 0.30초가 더해져 제품 비용이 아니기 때문입니다.

- 이미지와 구성: `docengine-server:bundle20m-noperl-lo1`(이미지 id `sha256:67c0e9d76315`, 2026-12-17 생성, LibreOffice 26.2.6.3 포함) 하나를 A·B 모두 쓰고, 출발 커밋과 최종 코드의 `src`만 `PYTHONPATH`로 올렸습니다(`scripts/ab_realimg_oofice.sh`, `docengine serve --max-active 1`, 이미지의 시작 스크립트가 정한 `timeout -k 5 {timeout} soffice`). 그래서 기반 이미지·설치 묶음·LibreOffice·글꼴·OCR 모델이 A·B에서 같습니다. 이미지에 설치된 파이썬 패키지 24개(`realimg-oofice112-r2/image-packages.txt`)는 0.0.6 묶음이고, 0.0.6(`95ad725`)과 `3f3c820`·`29f2ef0`의 `pyproject.toml`·`uv.lock`은 판 문자열 말고는 같으므로 두 커밋으로 이미지를 따로 만든 경우와 의존성이 같습니다. `/v1/health`의 `engine_version`은 설치된 패키지 메타데이터라 0.0.6으로 나오며, 컨테이너 안 `docengine.__file__`가 올린 `src`를 가리킴을 확인했습니다.

| 쌍 | A(`3f3c820`) | B(`29f2ef0`) | 변화 | 문서별 비율 | 1분 부하(A 시작 → A 끝 / B 시작 → B 끝) | 근거 |
|---|---:|---:|---:|---:|---|---|
| 1 | 0.7342초 | 0.5838초 | −20.5% | −23.7% | 2.96 → 2.87 / 2.80 → 2.62 | `realimg-oofice112` |
| 2 | 0.9524초 | 0.7782초 | −18.3% | −15.2% | 2.39 → 6.40 / 6.40 → 7.50 | `realimg-oofice112-r2` A1·B1 |
| 3 | 1.1738초 | 0.5913초 | −49.6% | −42.7% | 7.62 → 15.25 / 14.51 → 2.06 | `realimg-oofice112-r2` A2·B2 |
| 4 | 0.7030초 | 0.5933초 | −15.6% | −22.4% | 2.05 → 2.20 / 2.27 → 2.15 | `realimg-oofice112-r2` A3·B3 |

- 쌍 변화의 중앙값은 −19.4%이고, 네 쌍 가운데 20% 이상은 둘입니다. 판정 기준(세 쌍 모두 또는 중앙값 20% 이상)에 못 미칩니다.
- 3번 쌍은 A 구간에 다른 작업으로 부하가 15까지 올랐다가 B 구간에 2로 내려가 비교로 믿기 어렵습니다. 2번 쌍도 부하가 2.4에서 7.5로 올랐습니다. 부하가 고르던 1·4번 쌍은 −20.5%와 −15.6%입니다.
- 2~4번 쌍을 재는 동안 검증자도 같은 이미지로 컨테이너(`speed21-verify-realimg-A1`, 포트 18228)를 띄워 측정하고 있었습니다.

## 7. 바이트 비교(계약 C4-1)

### 7.1 서버 경로 전 말뭉치(1,504건)

base21과 같은 조건(OCR 없음 6묶음은 `--max-active 4`, ODL은 OCR 모델 있음, `outputs=package,chunks,markdown`, LibreOffice는 시험 환경 docker run)으로 출발 커밋 사본 서버(`out-3f3c820`), `5ab2473` 사본 서버(`out-5ab2473`), 최종 코드 `29f2ef0` 사본 서버(`out-29f2ef0`)에서 7묶음 1,504건(H1 548, hwpx-corpus 46, o-office 112, p-pdf 200, ODL 200, parse-gold 369, txt·html·md·csv 표본 29)을 받았습니다(`scripts/fetch_corpus.sh`, base21의 `corpus/fetch_packages.py`). 받을 때 기록한 tar SHA-256(`results.jsonl`의 `tar_sha256`)과 상태 코드·오류 코드를 문서마다 짝지어 셌습니다(`scripts/compare_records.py`).

| 비교 | 같음 | 다름 | 다른 문서 |
|---|---:|---:|---|
| 최종 코드 `29f2ef0` 대 출발 커밋 | 1,500 | 4 | `numfmt.pptx`, `customIndexedColors.xlsx`(o-office와 parse-gold에 같은 파일) |
| 최종 코드 `29f2ef0` 대 base21(0.0.7) | 1,500 | 4 | 같은 4건 |
| `5ab2473` 대 출발 커밋, 대 base21 | 1,500 | 4 | 같은 4건 |
| 출발 커밋 대 base21 | 1,500 | 4 | 같은 4건 |

- 다른 4건은 LibreOffice가 변환하는 순간의 시각을 쪽에 그리는 문서입니다. 두 tar의 항목 이름과 크기가 모두 같고, `canonical.json`과 쪽 SVG에서 다른 바이트는 모두 숫자(`13:50:51`처럼 그린 시각)이며, `complete.json`은 그 항목들의 해시만 다릅니다(`time-field-diff.jsonl`, `time-field-diff-29f2ef0.jsonl`, `scripts/time_field_diff.py`). 출발 커밋끼리도 실행 시각이 다르면 같은 차이가 나므로 코드 차이로 생긴 것이 아닙니다. 0.0.2 기록(`docs/status.md`)도 같은 이유로 실행 날짜를 글로 담는 오피스 문서 둘을 비교에서 뺐습니다.
- 상태 코드 분포는 네 출력(base21, 출발 커밋, `5ab2473`, `29f2ef0`) 모두 같습니다(200 1,443건, 422 `ENCRYPTED` 3건, 415 1건, 501 57건).
- 새 코드 출력(`out-5ab2473`, `out-29f2ef0`)의 디스크 tar 1,443개는 모두 기록한 해시와 같았습니다(`scripts/verify_tars.py`). 출발 커밋 출력에서는 tar 한 개(`parse-gold:docx/govuk__Annex_Examples_-_Resolving_validation_errors_v1_2025-26.docx`)의 디스크 파일이 15.5MiB 지점부터 끝까지 다른 내용으로 바뀌어 있었습니다. 받을 때 기록한 해시는 base21과 같으므로 서버 출력은 같았고, 쓰기 뒤에 파일이 바뀐 원인은 확인하지 못했습니다. 그래서 비교는 받을 때 기록한 해시로 했습니다.

### 7.2 라이브러리 경로(템플릿 fork)

같은 두 사본으로 `api.parse`를 문서 하나씩 불러(LibreOffice 끔, OCR 없음) parse-gold 369, hwpx-corpus 46, p-pdf 200, txt·html·md·csv 표본 29, H1 548, 합계 1,192건의 정본 JSON과 그림 바이트의 SHA-256을 남겼습니다(`scripts/lib_canonical.py`, `lib-canonical/`). 정본의 엔진 기록 처리 시간(`"ms"`)은 실행마다 다르므로 저장소 시험의 `without_timings`처럼 0으로 바꿔 비교했습니다. 1,192건 모두 같았고(다름 0건), 오류 코드 분포(`MISSING_COMPONENT` 56, `ENCRYPTED` 3, `UNSUPPORTED_FORMAT` 1)도 같았습니다. 새 코드 쪽은 한 프로세스에서 1,192건을 잇달아 처리했으므로 템플릿이 준비된 뒤의 문서는 템플릿에서 fork한 자식이 맡습니다(첫 두 건은 새 인터프리터). 같은 조건의 6.1절 측정에서 자식 시작이 0.007초로 나온 것이 그 경로를 탔다는 근거입니다.

## 8. 시험

### 8.1 새 시험(모두 통과, 출력은 8.2절)

| 시험 | 확인하는 것 | 출발 커밋에서 |
|---|---|---|
| `tests/acceptance/test_req_nfr_004_isolated_children.py` 18건 | 연속 두 문서가 서로 다른 프로세스에서 돌고, 앞 문서가 바꾼 모듈 전역이 뒤 문서에 보이지 않으며, 문서마다 `RLIMIT_AS`가 새로 걸리고(600MiB를 잡았다 놓은 다음 문서의 여유가 앞 문서와 16MiB 안에서 같음), 상한을 넘는 문서만 `LIMIT_EXCEEDED`로 끝나고 다음 문서는 정상으로 끝난다(이상 템플릿·새 인터프리터 두 경로). 자식의 부모가 호출자가 아닌 같은 템플릿이다. 끄면 부모가 호출자다. 템플릿이 쥔 파이프는 처리 중인 자식의 sentinel 하나뿐이다. 호출자를 SIGKILL하거나(템플릿을 SIGSTOP으로 멈춘 경우 포함) spawn 풀 작업자가 끝나면 템플릿 pid가 10초 안에 사라진다. 답하지 않는 템플릿은 새 템플릿으로 바뀐다. 엔진 자식이 호출자와 같은 위치의 docengine을 import한다. docengine 소스 파일이 바뀌면 상태 키가 바뀐다. | 새 이름(`CHILD_TEMPLATE_ENV` 등)을 import하므로 그대로는 돌지 않는다. 대신 새 코드에서 세 곳을 일부러 깨 실패를 확인했다: 템플릿을 쓰지 않게 하면 템플릿 시험이 「템플릿이 자식을 fork하지 않았다」로, `_cap_address_space`를 건너뛰면 상한 시험 4건이, 템플릿이 결과 파이프를 닫지 않게 하면 파이프 시험이, `PR_SET_PDEATHSIG`를 지우면 멈춘 템플릿 시험이, 답하지 않는 템플릿을 바꾸지 않게 하면 교체 시험이 실패했다(되돌린 뒤 통과). |
| `test_req_srv_031_worker_pool.py::test_req_srv_031_worker_leaves_its_startup_objects_out_of_garbage_collection` | 풀 작업자가 시작 객체를 고정했다(`gc.get_freeze_count()` > 10,000) | 375로 실패 |
| `test_req_eng_041_render_backend.py::test_req_eng_046_pool_worker_restores_first_start_profile_from_its_template_into_new_profiles` | 가짜 soffice 기록으로, 풀 작업자가 첫 변환은 빈 프로필로 하고 두 번째 변환 앞에서 템플릿을 한 번 만들며, 그 뒤 문서마다 서로 다른 새 프로필에 첫 시작 산출물을 풀어 쓰고, 설정 파일이 템플릿 없는 변환과 같고, 끝난 뒤 프로필이 남지 않는다 | 실행이 3회(템플릿 없음)라 실패 |

### 8.2 실행한 시험과 공통 확인

| 명령(시험 환경 변수는 공통 규칙의 목록) | 대상 커밋 | 결과 |
|---|---|---|
| `uv run --python 3.12 pytest -q -p no:cacheprovider tests/acceptance/test_req_nfr_004_isolated_children.py` | `5ee65c5` 작업 트리 | 16 passed |
| 엔진 프로세스 시험(`test_req_eng_006_daemon_caller.py`, `test_req_eng_006_process_crash.py`, `test_worker_spawn_path.py`, `test_req_eng_004_memory_limit.py`, `test_req_nfr_004_independent_documents.py`, `test_req_eng_007_page_stream.py`) | D1 작업 트리 | 79 passed(923초) |
| 렌더 백엔드·글꼴 대체·풀·서버·준비 점검 시험(`test_req_srv_020_server.py`, `test_readiness.py`, `test_req_eng_041_render_backend.py`, `test_req_font_001_layout_replacements.py`, `test_pool.py`, `test_req_srv_031_worker_pool.py`) | `29f2ef0` 작업 트리 | 140 passed |
| 전체 `uv run --python 3.12 pytest -q -p no:cacheprovider tests` | `5ab2473` | 4682 passed, 28 skipped, 2 failed(D3의 임시 폴더 템플릿, 4.3절). `29f2ef0`에서 고침 |
| 전체 `uv run --python 3.12 pytest -q -p no:cacheprovider tests` | `29f2ef0`(이 문서와 API 문서 연결만 더한 트리) | 4684 passed, 28 skipped, 실패 0건(3,109초), `pytest-full-29f2ef0.log` |
| `ruff check`, `ruff format --check src tests tools`, `mypy src` | `29f2ef0` | All checks passed, 532 files already formatted, Success: no issues found in 223 source files |

### 8.3 검토 1차 지적과 수정

검토(agy, 1차 통과, serious 0)가 남긴 ordinary 3건과 minor 4건을 모두 고쳤습니다.

| 등급 | 지적 | 수정 |
|---|---|---|
| ordinary | 템플릿이 멈춰(SIGSTOP 등) fork 요청이 시간 초과로 실패하면 그 템플릿을 끝내지도 바꾸지도 않아, 그 상태에서는 템플릿을 다시 쓰지 못한다 | 응답 실패를 `request_failed`로 표시하고, 다음 실행 전에 그 템플릿을 끝낸 뒤(`kill`) 새로 띄운다 |
| ordinary | `close()`가 잠금 없이 제어 통로를 닫아 진행 중인 fork 요청과 겹치면, 템플릿이 pid를 보내다 `BrokenPipeError`로 끝나 다른 자식의 종료 코드를 잃을 수 있다 | `close()`가 fork 요청과 같은 잠금 안에서 닫고, 템플릿은 답장을 보내지 못해도 끝나지 않고 이미 fork한 자식을 계속 거둬 종료 코드를 전한다 |
| ordinary | `PR_SET_PDEATHSIG`를 지운 변이에서도 시험 16건이 모두 통과했다(호출자가 죽으면 제어 통로 EOF로도 템플릿이 끝나므로) | 템플릿을 SIGSTOP으로 멈춘 뒤 호출자를 SIGKILL해도 템플릿이 사라지는지 보는 시험을 더했다 |
| minor | 외부 sitecustomize가 스레드를 띄운 환경에서 템플릿이 fork해도 되는지 확인하지 않는다 | 템플릿이 준비 신호를 보내기 전에 `/proc/self/status`의 Threads가 1인지 보고, 아니면 준비 신호 없이 끝나 새 인터프리터 경로를 쓰게 한다 |
| minor | `_start_template_child`가 `_TemplateUnavailable` 밖의 예외에서 부모 쪽 파이프를 닫지 않는다 | 모든 예외에서 닫고, `_TemplateUnavailable`만 새 인터프리터 경로로 넘긴다 |
| minor | 한 프로세스가 앱을 여러 번 만들면 lifespan마다 `gc.freeze()`가 쌓인다 | 프로세스에서 처음 시작하는 앱에서만 고정한다 |
| minor | LibreOffice 프로필 템플릿 크기를 약 2.2MiB로 적었으나 파일 합계는 더 작다 | 9절과 운영 문서에 파일 합계 측정값으로 고쳤다 |

## 9. 메모리

- 라이브러리 경로(`scripts/template_memory.py`, `/proc/<pid>/smaps_rollup`, 2026-12-17): 템플릿 RSS 47MiB·PSS 34MiB, 호출자 RSS 48MiB·PSS 35MiB, fork한 엔진 자식(빈 작업) RSS 36MiB·PSS 17.5MiB(템플릿과 나눈 페이지 26MiB). 새 인터프리터 자식은 같은 import를 각자 하므로 자식 하나의 사적 메모리는 템플릿 경로가 더 작다.
- 변환 서버(`--max-active 2`, o-office 13건과 hwpx 46건을 보낸 뒤 프로세스 트리): 서버 주 프로세스 PSS 44MiB, 작업자 둘 PSS 86MiB·66MiB이고 템플릿 프로세스는 없다. 작업자는 엔진을 자기 안에서 돌리므로 템플릿을 쓰지 않고, `docs/ops/README.md` 3.1절의 인스턴스 메모리 산정식은 바뀌지 않는다. LibreOffice 프로필 템플릿은 작업자 메모리에 실행 명령 틀마다 파일 64개 752,226바이트(프로필 342,218바이트 + fontconfig 캐시 410,008바이트, 시험 환경 docker run 명령 틀에서 측정)를 더 쓰고, 문서마다 그 요청의 임시 작업 폴더에 풀어 쓴 프로필은 `/tmp`가 tmpfs이면 그 요청 동안 cgroup 메모리로 잡힌다.

## 10. 범위 밖 영향과 바뀐 기존 기대값

- 바꾼 기존 시험 단언: 없습니다. 기존 시험 파일 두 개(`test_req_srv_031_worker_pool.py`, `test_req_eng_041_render_backend.py`)에는 시험을 하나씩 덧붙이기만 했습니다.
- 건너뛰기 표시: 새로 넣지 않았습니다. 새 격리 시험은 템플릿과 `/proc`을 직접 보므로 리눅스에서 돕니다(모듈 설명에 적음).
- 범위 밖 경로: `engines/render/backends.py`는 설계 승인 때 허용 경로에 넣었습니다. `engines/pdf`·`engines/image`·`engines/hwp`·`engines/hwp_layout`은 고치지 않았습니다.
- 명령줄 한 번 실행(`docengine parse` 등)은 자식을 한 번만 띄우므로 템플릿을 띄우지 않습니다. 점수판 러너도 같습니다(4.4절 조건 6).
- 변환 서버의 `/v1/health` 값과 서명(`parse_signature`, `view_signature`)은 바뀌지 않습니다. 출력이 같기 때문입니다.

## 11. 남는 위험과 확인하지 못한 것

- o-office 중앙값은 시험 환경에서 최종 코드 네 쌍 모두 20%에 못 미쳤습니다(−10.0~−15.1%). 출발 커밋 값이 부하에 따라 1.04~1.61초로 흔들려, 부하가 높던 시간대의 `5ab2473` 측정은 −20.3~−43.5%였습니다. 시험 환경의 LibreOffice는 docker run마다 약 0.30초가 들고 이것은 코드로 줄일 수 없습니다.
- 실제 서버 이미지의 o-office 112건은 네 쌍에서 쌍 변화의 중앙값 −19.4%였고, 부하가 고르던 두 쌍은 −20.5%·−15.6%였습니다(6.5절). 같은 기계를 다른 노드와 검증자가 함께 써서 부하가 2~15로 흔들렸습니다. 부하가 고른 시간대에 쌍을 더 재면 값이 달라질 수 있습니다.
- 템플릿의 자식들은 해시 시드를 함께 씁니다. 전 말뭉치(서버 경로)와 라이브러리 경로 비교에서 차이가 없었지만, 앞으로 집합 순회 순서에 기대는 출력을 만들면 새 인터프리터 경로와 같은 시드 다양성이 없다는 점을 알아야 합니다.
- 템플릿 상태 키는 docengine 소스 파일만 봅니다. 엔진이 import하는 다른 패키지(pypdfium2 등)를 실행 중에 바꾸면 이미 띄운 템플릿은 옛 모듈을 씁니다. 그런 경우에는 `DOCENGINE_CHILD_TEMPLATE=0`으로 끄거나 프로세스를 다시 띄웁니다.
- 템플릿을 띄우는 첫 두 호출은 지금처럼 새 인터프리터를 쓰고, 템플릿 시작(약 0.2초 CPU)은 그 뒤에서 함께 돕니다.
- macOS·Windows는 지금 경로 그대로이며, 새 격리 시험은 리눅스에서만 돈다는 것을 전제로 썼습니다. macOS·Windows에서 시험을 돌려 보지 못했습니다.
- 출발 커밋 출력 tar 한 개가 디스크에서 바뀐 원인(7.1절)을 확인하지 못했습니다.

## 측정 폴더

`data/mission21/speed21/`(저장소 밖): `design.md`(설계 승인 요청), `prof-inproc-*`(프로세스 안 파싱 cProfile), `pyspy-*`(서버 py-spy), `trace-*`(서버 요청 시각 기록), `lo-exp*`(LibreOffice 프로필 실험), `realimg/`(실제 서버 이미지 측정), `ab-*`(번갈아 측정), `out-*`(바이트 비교용 말뭉치 출력), `memory/`, `scripts/`.
