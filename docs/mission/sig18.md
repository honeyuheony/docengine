# mission-13 sig18 노드: 문서별 화면 서명(`view_signature`), `/v1/health` 조판기 표시, `DOCENGINE_OFFICE_RENDERER=none`

이 문서는 mission-13의 `sig18` 노드(출발 커밋 `develop` `47e5102`, 브랜치 `mission/sig18`)에서 수행한 문서별 `view_signature` 접미사(`:fl<FLOW_VIEW_VERSION>`·`:lo<주판>.<부판>`), 실제 LibreOffice 조판 판의 스트리밍·보관·작업 API 전달, `/v1/health` 조판기 상태 필드(`office_renderer`·`libreoffice_version`·`flow_view_version`), `DOCENGINE_OFFICE_RENDERER=none` 조판기 끄기 스위치와 시작 시 검증, 규격·운영·API·요구사항(`REQ-SRV-043`) 문서 갱신, 그리고 기준 커밋 `120df55`(0.0.4) 대비 RED→GREEN 및 실제 변환 서버(포트 `18192`) 검증 결과를 정리합니다.

## 1. 배경과 범위

0.0.4(`120df55`)에서 `view_signature`는 모든 문서와 `/v1/health`에서 항상 `pm1:vo1`이었습니다. 흐름 보기(`flow.html`·`flow.css`)나 LibreOffice 조판 판이 바뀌어도 HWP5·PDF처럼 흐름 보기·LibreOffice와 무관한 문서와 구분할 수 없었고, `/v1/health`에서 서버에 LibreOffice 조판기가 켜져 있는지와 설치된 LibreOffice 판을 알 수 없었습니다. 또한 LibreOffice가 설치된 환경에서 조판기만 끄고 흐름 보기로 내려가게 하는 스위치가 없었습니다.

- **맡은 범위**: 18차 계약 4절(C4-1~C4-3)과 인수 조건 A7-1·A7-2.
  - `src/docengine/model/versions.py`의 `view_signature`에 선택 인자(`has_flow`, `libreoffice_version`)를 더해, 인자 없이 부르면 `pm<page>:vo<view>`를 돌려주고 흐름 보기가 있으면 `:fl<FLOW_VIEW_VERSION>`, 실제로 LibreOffice 조판으로 쪽을 만들었으면 `:lo<주판>.<부판>`을 차례로 붙입니다.
  - 패키지에 `flow.html`을 담는지 판정하는 공용 함수 `docengine.package.includes_flow_view`를 추출해 패키지 조립과 `head.json` 서명 계산이 같은 판정을 쓰도록 통일합니다.
  - 실제로 실행한 LibreOffice 판을 조판 결과에서 스트리밍(`head.json` 첫 쪽 방출 시점)·보관(`Retained`)·동시 공유(`InFlight`)·비동기 작업(`/v1/jobs`) 경로 모두로 전달합니다.
  - `/v1/health`에 기존 `view_signature`(`pm1:vo1`)를 유지하면서 `office_renderer`(`"libreoffice"` 또는 `"none"`), 서버 시작 시 1회 확인한 `libreoffice_version`(예 `"26.2.6.3"`, 없거나 꺼져 있으면 `null`), `flow_view_version`(정수 `2`)을 추가합니다.
  - 환경 변수 `DOCENGINE_OFFICE_RENDERER`를 서버 시작 시 검사해 값이 없거나 `libreoffice`이면 기본 동작, `none`이면 시작 판 확인·준비 확인(`/v1/ready`)·변환 전체에서 LibreOffice를 부르지 않고 오피스 문서를 `RENDER_DEGRADED` 흐름 보기(`doc`·`ppt`·`xls`는 `MISSING_COMPONENT`)로 끝내며, 그 밖의 잘못된 값은 서버 시작을 거부합니다.
  - `docs/spec/openapi.yaml`·`docs/spec/package.md`·`docs/ops/README.md`(`SCHEMA_VERSION = "1.2"` 바로잡기 및 `FLOW_VIEW_VERSION` 판 올리기 점검 규칙 포함)·`docs/api/README.md`와 `docs/spec/requirements.yaml`(`REQ-SRV-043`) 및 요구사항 수 추적 3곳을 갱신합니다.
- **범위 밖**: `viewer/`와 기본 뷰어 시험(`viewer18` 노드 범위)은 건드리지 않았습니다.

## 2. 끝선과 결과

| 끝선 | 결과 | 근거 |
|---|---|---|
| `c1`: 계약 C4-1·A7-2(`head.json`의 `view_signature`가 흐름 보기 유무와 실제 LibreOffice 조판 여부에 따라 계약 5종 예시와 일치) | 통과 | `src/docengine/model/versions.py`, `src/docengine/package/__init__.py`, `src/docengine/engines/render/pages.py`, `src/docengine/server/{pool,outputs,__init__,jobs}.py`, `tests/acceptance/test_req_srv_043_office_renderer_signature.py`(`green_on_head.txt` 5 passed), `data/mission18/sig18/live_server_result.json`(포트 `18192` 실서버 10건 전부 통과·`/v1/jobs` 바이트 일치) |
| `c2`: 계약 C4-2·C4-3·A7-1(`/v1/health` 새 키 3종, `DOCENGINE_OFFICE_RENDERER=none` 시 LibreOffice 미호출 및 `RENDER_DEGRADED` 흐름 보기, 잘못된 값 시작 거부, `120df55` 실패 → 현재 통과) | 통과 | `src/docengine/engines/render/backends.py`, `src/docengine/server/{__init__,pool}.py`, `docs/spec/openapi.yaml`, `tests/unit/server/test_config.py`, `tests/acceptance/test_req_srv_043_office_renderer_signature.py`. `120df55` 사본에서 5건 실패(단, 다섯 예시 실서버 시험은 `view_signature` 비교 전 `/v1/health` 단언에서 먼저 실패, `data/mission18/sig18/red_on_120df55.txt`) → 현재 브랜치에서 5건 전부 통과(`data/mission18/sig18/green_on_head.txt`) |
| `check`: 공통 확인 명령 7개 적합성 시험과 전체 시험·정적 검사 | 통과 | `data/mission18/sig18/check.out`(`93 passed` in `41.73s`), `data/mission18/sig18/full_pytest.txt`(`3769 passed, 22 skipped` in `2248.42s`), `ruff check src tests tools`·`ruff format --check src tests tools`(429파일)·`mypy src`(162파일) 오류 0건 |

## 3. 구현 요약

### 3.1 흐름 보기 수록 판정 공용화 (`436a1b3`, 구조 변경)

- `src/docengine/package/__init__.py`: `_include_flow_view`의 판정 규칙을 `includes_flow_view(format_code, *, has_pages, has_grids=False, raster=False) -> bool`로 추출했습니다. 쪽이 없으면 참, `raster=True`이면 거짓, 그 밖에는 `format_code in {FormatCode.XLSX, FormatCode.ODS}`이고 `has_grids`가 참일 때만 참을 돌려줍니다. `_include_flow_view`와 서버의 `view_signature` 계산이 모두 이 한 함수를 씁니다.

### 3.2 `view_signature` 선택 인자와 실제 LibreOffice 판 전달 (`8464d31`)

- `src/docengine/model/versions.py`: `view_signature(*, has_flow: bool = False, libreoffice_version: str | None = None)`를 확장했습니다. 인자 없이 부르면 기존처럼 `pm<page_model>:vo<VIEW_OUTPUT_VERSION>`(`pm1:vo1`)을 돌려주며, `has_flow=True`이면 `:fl<FLOW_VIEW_VERSION>`, `libreoffice_version`에서 주·부 판(`<정수>.<정수>`)을 읽을 수 있으면 `:lo<주판>.<부판>`을 차례로 붙입니다(`unknown`이나 비숫자 문자열이면 `:lo` 접미사를 붙이지 않습니다).
- **스트리밍 `head.json` 시점 확인과 전달**:
  - `src/docengine/engines/render/pages.py`: `observe_layout_backend` 컨텍스트 훅(`ContextVar`)을 두고, `with_rendered_pages`가 `output.backend`와 실제 `version`(`output.version` 또는 PDF `Producer` 판)을 확정하고 `require_supported_libreoffice(version)`를 통과한 직후, 곧 첫 쪽을 `ctx.emit_page`로 내보내기 전에 `(output.backend, version, bool(canonical.grids))`를 알립니다. 또한 PDF 쪽 변환 도중 부분 실패(`except ParseError`)로 일부 쪽만 낸 경우에도 `ctx.guard.pages > 0`이면 `canonical.engine_log`에 `EngineInfo(EngineRole.LAYOUT_BACKEND, output.backend, version)`를 기록해 스트리밍 `head.json`과 정본이 어긋나지 않게 했습니다.
  - `src/docengine/server/pool.py`: `_run_pooled_engine_job`이 `observe_layout_backend` 안에서 `engine.parse`를 실행해 첫 쪽(`("page", page)`)을 보내기 전에 `("layout_backend", backend, version, has_grids)`를 파이프로 보냅니다. `PooledEngineRun`은 `first_page`를 받는 시점에 이미 `layout_backend`와 `has_grids`를 알고 있으므로, 쪽이 있는 오피스 문서·스프레드시트와 쪽이 없는 흐름 문서 모두 `head.json` 방출 시점에 `has_flow`와 실제 LibreOffice 판을 정확히 압니다.
  - `src/docengine/server/outputs.py`: 스트리밍용 `document_view_signature`와 보관·동시 공유 정본용 `canonical_view_signature`(정본의 `pages` 유무와 `engine_log.engines`의 `EngineRole.LAYOUT_BACKEND`·`name == "libreoffice"`를 읽음)를 한 곳에 모아 `/v1/convert`(스트리밍·보관·`InFlight`)와 `/v1/jobs`가 같은 서명과 바이트를 내도록 했습니다.
- **결과 공유 키(`_result_key`) 영향 확인**: `InFlight`와 `Retained`는 단일 `create_app` 인스턴스 안에 묶이며, 한 서버 인스턴스 안에서 `DOCENGINE_OFFICE_RENDERER`와 설치된 LibreOffice 상태는 기동 시 고정되어 요청마다 달라지지 않습니다. 따라서 같은 서버 안에서 같은 문서가 다른 조판기 상태로 공유되는 경우는 없으며 `_result_key`를 변경할 필요가 없습니다.

### 3.3 `/v1/health` 새 키와 `DOCENGINE_OFFICE_RENDERER=none` (`a110eaf`)

- `src/docengine/engines/render/backends.py`:
  - `ENV_OFFICE_RENDERER = "DOCENGINE_OFFICE_RENDERER"`, `VALID_OFFICE_RENDERERS = frozenset({"libreoffice", "none"})`, `office_renderer_mode(env)`(미지정·빈 문자열은 `"libreoffice"`, 그 밖의 값은 `ValueError`), `office_renderer_disabled(env)`를 추가했습니다.
  - `LibreOfficeBackend.version_command_line`과 `probe_version`을 추가해 `DOCENGINE_SOFFICE_COMMAND` 틀(`{workdir}`·`{timeout}`·`{uid}`·`{gid}`·`{memory_mib}` 치환, Windows에서도 `os.getuid`/`os.killpg` 부재에 안전)로 `--version`을 실행해 판 문자열(예 `"26.2.6.3"`)을 읽습니다.
  - `detect_office_renderer(mode)`는 `mode == "none"`이면 명령을 실행하지 않고 `("none", None)`을, 실행 파일이 없으면 `("none", None)`을, 실행 파일이 있으면 `("libreoffice", backend.probe_version())`을 돌려줍니다.
  - `DOCENGINE_OFFICE_RENDERER=none`이면 `LibreOfficeBackend.available()`은 거짓을 돌려주고 `backends_for`는 빈 목록을 반환하며, `LibreOfficeBackend.render`와 `convert_binary`는 즉시 `RenderFailed`를 올려 LibreOffice를 부르지 않습니다. 이에 따라 `docx`·`pptx`·`odt`·`odp`와 인쇄 영역이 있는 `xlsx`·`ods`는 `with_rendered_pages`에서 `RENDER_DEGRADED` 경고와 흐름 보기(`pm1:vo1:fl2`)로 끝나고, `doc`·`ppt`·`xls`는 `MISSING_COMPONENT`(HTTP 501)로 끝납니다.
- `src/docengine/server/__init__.py`·`src/docengine/server/pool.py`:
  - `ServerConfig.office_renderer`를 추가해 `__post_init__`과 `ServerConfig.from_cli_and_env`에서 검증하고(`docengine serve`는 잘못된 값에서 종료 코드 2로 거부), `create_app`도 `config.office_renderer is None`일 때 환경 변수를 검증합니다.
  - `create_app` 시작 시 `detect_office_renderer`를 1회만 호출해 결과를 보관하고 `/v1/health`에 `office_renderer`·`libreoffice_version`·`flow_view_version`을 싣습니다(기존 `view_signature` `"pm1:vo1"` 유지).
  - `WorkerPool`은 작업자 프로세스를 띄울 때 `office_renderer` 설정을 자식 환경 변수(POSIX `subprocess.Popen(..., env=...)`, Windows `_spawn_pool_worker_main`)로 넘겨 `/v1/convert`, `/v1/jobs`, `/v1/ready`(`ReadinessMonitor`의 `probe.docx`) 모두에서 `DOCENGINE_OFFICE_RENDERER=none`이 일관되게 지켜지게 했습니다.

### 3.4 규격·운영·API·요구사항 문서 (`a110eaf`, `6e96b4a`, `f783199`)

- `docs/spec/openapi.yaml`: `Health` 스키마에 `office_renderer`·`libreoffice_version`·`flow_view_version` 필수 필드를 추가하고, `view_signature` 설명에 HWP5·PDF·이미지 일치 및 흐름 보기·LibreOffice 접미사 규칙을 명시했습니다.
- `docs/spec/package.md`: `head.json` 설명과 「문서별 화면 서명」 절(다섯 예시 표)을 추가했습니다.
- `docs/ops/README.md`: 7.2절의 `SCHEMA_VERSION = "1.1"`을 `"1.2"`로 바로잡고, `FLOW_VIEW_VERSION = 2`, 문서별 `view_signature` 접미사 규칙, `/v1/health` 조판기 필드, `DOCENGINE_OFFICE_RENDERER=none` 동작, 그리고 흐름 보기만 바뀔 때 `FLOW_VIEW_VERSION`만 올리는 5행 판 올리기 점검 표를 정리했습니다.
- `docs/api/README.md`: 변환 서버 환경 변수 표에 `DOCENGINE_OFFICE_RENDERER`를 추가하고 `/v1/health`·`/v1/ready`·`head.json` 서명 설명을 갱신했습니다.
- `docs/spec/requirements.yaml`과 요구사항 수 추적 3곳(`tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`): `REQ-SRV-043`을 등록하고 요구사항 수를 252건에서 253건(rev135 이후 13건→14건)으로 별도 커밋(`f783199`)했습니다.

## 4. 실제 서버(포트 `18192`) 공개 말뭉치 검증

검증 스크립트 `data/mission18/sig18/verify_live_18192.py`로 실제 `docengine serve --host 127.0.0.1 --port 18192 --max-active 2` 서버를 (1) LibreOffice `docengine-lo:26.2.6` 컨테이너 + OCR 모델 켜짐, (2) 같은 `DOCENGINE_SOFFICE_COMMAND` + `DOCENGINE_OFFICE_RENDERER=none` + OCR 모델 켜짐 두 구성으로 차례로 띄워 공개 말뭉치 표본 10건을 `/v1/convert`와 `/v1/jobs` 양쪽으로 확인했습니다(`data/mission18/sig18/live_server_result.json`, `all_ok: true`).

- **LibreOffice 켜진 서버 `/v1/health`**: `schema_version: "1.2"`, `parse_signature: "s1.2:dm1:ocra4319856+92f0b778"`, `view_signature: "pm1:vo1"`, `office_renderer: "libreoffice"`, `libreoffice_version: "26.2.6.3"`, `flow_view_version: 2`, `formats`에 `doc`·`ppt`·`xls` 포함.
- **`DOCENGINE_OFFICE_RENDERER=none` 서버 `/v1/health`**: `schema_version: "1.2"`, `parse_signature: "s1.2:dm1:ocra4319856+92f0b778"`, `view_signature: "pm1:vo1"`, `office_renderer: "none"`, `libreoffice_version: null`, `flow_view_version: 2`, `formats`에서 `doc`·`ppt`·`xls` 제외.

| 서버 구성 | 표본(`filename`) | 쪽(`has_pages`) | `flow.html`/`flow.css` | 경고(`warnings`) | `head.json` `view_signature` | `/v1/jobs` 바이트 일치 | 판정 |
|---|---|---|---|---|---|---|---|
| LO 켜짐 | `143E433F503322BD33.hwp` | 있음 | 없음/없음 | `[]` | `pm1:vo1` (`/v1/health` 일치) | 일치 | 통과 |
| LO 켜짐 | `01030000000001.pdf` | 있음 | 없음/없음 | `["RENDER_DEGRADED"]` | `pm1:vo1` (`/v1/health` 일치) | 일치 | 통과 |
| LO 켜짐 | `govuk__02_Industrial_5G.docx` | 있음 | 없음/없음 | `["FONT_SUBSTITUTED"]` | `pm1:vo1:lo26.2` | 일치 | 통과 |
| LO 켜짐 | `49156.xlsx` (인쇄 영역 있음) | 있음 | 있음/있음 | `[]` | `pm1:vo1:fl2:lo26.2` | 일치 | 통과 |
| LO 켜짐 | `FormatKM.xlsx` (인쇄 영역 없음) | 없음 | 있음/있음 | `[]` | `pm1:vo1:fl2` | 일치 | 통과 |
| LO 켜짐 | `sample-5017.hwpx` | 없음 | 있음/있음 | `["RENDER_DEGRADED"]` | `pm1:vo1:fl2` | 일치 | 통과 |
| LO 켜짐 | `sample.md` | 없음 | 있음/있음 | `[]` | `pm1:vo1:fl2` | 일치 | 통과 |
| `none` | `143E433F503322BD33.hwp` | 있음 | 없음/없음 | `[]` | `pm1:vo1` (`/v1/health` 일치) | 일치 | 통과 |
| `none` | `govuk__02_Industrial_5G.docx` | 없음 | 있음/있음 | `["RENDER_DEGRADED"]` | `pm1:vo1:fl2` | 일치 | 통과 |
| `none` | `49156.xlsx` (인쇄 영역 있음) | 없음 | 있음/있음 | `["RENDER_DEGRADED"]` | `pm1:vo1:fl2` | 일치 | 통과 |

## 5. 시험 결과와 바뀐 기존 기대값

- **기준 커밋 `120df55` RED → 현재 브랜치 GREEN**:
  - `data/mission18/sig18/red_on_120df55.txt`: `PYTHONPATH`로 `120df55` 사본에 대해 `tests/acceptance/test_req_srv_043_office_renderer_signature.py` 5건을 돌렸을 때 5건이 실패했습니다(`5 failed in 2.79s`, `AssertionError` 및 `DID NOT RAISE ValueError`). 다만 다섯 예시 실서버 시험(`test_req_srv_043_c4_1_a7_2_live_servers_match_all_five_contract_examples_across_paths`)은 `head.json`의 문서별 `view_signature` 단언에 도달하기 전에 `/v1/health`의 `office_renderer` 단언에서 먼저 실패했습니다(문서별 서명 경로 자체의 변별력은 `47e5102` 사본 실행 및 검토자 변이 검증 `data/mission18/sig18-review/mutation2.txt`, 그리고 `fix18`의 부분 실패 분기 변이 검증으로 확인했습니다).
  - `data/mission18/sig18/green_on_head.txt`: 현재 브랜치에서 실제 `docengine-lo:26.2.6` 컨테이너를 지정해 5건 전부 통과(`5 passed in 9.51s`). 이 시험은 가짜 카운터 `soffice`로 `DOCENGINE_OFFICE_RENDERER=none`일 때 시작·`/v1/ready`(`probe.docx`)·`docx`·`xlsx`·`doc` 전 경로에서 LibreOffice 호출 횟수가 `0`임과, 켜짐 상태에서 `--version` 호출이 시작 시 정확히 `1`회임과, 보관(`retention_seconds=60`)·`InFlight` 동시 공유·`/v1/jobs`의 tar 바이트 일치를 함께 검증합니다.
- **공통 확인 명령(`check`)**: `data/mission18/sig18/check.out` — `93 passed, 1 warning in 41.73s`.
- **전체 시험(노드 끝 1회)**: `data/mission18/sig18/full_pytest.txt` — `3769 passed, 22 skipped, 1 warning in 2248.42s`.
- **정적 검사**: `ruff check src tests tools` 통과, `ruff format --check src tests tools` 429개 파일 통과, `mypy src` 162개 파일 오류 0건.
- **바뀐 기존 기대값 목록**:
  1. `tests/acceptance/test_req_ver_010_signatures.py`: C0-2 허용 차이(쪽 모델이 없는 `a.txt`의 `head.json` `view_signature`에 `:fl2` 접미사 추가)에 맞춰 `a.txt` 기대값을 `pm1:vo1:fl2`(판 올림 시 `pm1:vo{bumped}:fl2`)로 갱신하고, 같은 시험 안에서 `hwp5` 표본의 `head.json` 두 서명이 `/v1/health` 두 서명과 같음을 추가로 확인했습니다.
  2. `tools/trace_requirements.py`, `tests/unit/test_trace_requirements.py`, `tests/acceptance/test_req_qa_001_tooling.py`: `REQ-SRV-043` 등록에 따라 요구사항 수를 `252 → 253`, rev135 이후 추가 수를 `13 → 14`로 갱신했습니다(브리프 사전 승인, 별도 커밋 `f783199`).

## 6. 범위 밖 영향과 확인하지 못한 것

- **범위 밖 영향**:
  - `viewer/`와 기본 뷰어 시험은 건드리지 않았습니다. `head.json`의 기존 키는 모두 유지되며 `view_signature` 문자열 형식만 흐름 보기·LibreOffice 문서에 접미사가 붙습니다.
  - 라이브러리 `build_package`는 `view_signature`를 선택 인자로 넘기지 않으면 기존과 같이 키를 생략합니다.
  - 기존 `/v1/health`의 `layout_backend` 키는 계약 C4-2 범위 밖이므로 기존 값(`"unavailable"`)과 스키마를 유지했습니다.
  - **계약 C0-2 허용 차이(지휘자 승인) — 부분 실패 정본 `engine_log`의 `layout_backend` 항목**: `src/docengine/engines/render/pages.py` 588~592행에서 LibreOffice가 만든 PDF를 쪽 모델로 옮기는 도중 부분 실패(`except ParseError`)가 발생했더라도 이미 1쪽 이상 내보낸(`ctx.guard.pages > 0`) 오피스 문서의 정본 `engine_log.engines`에 `EngineInfo(EngineRole.LAYOUT_BACKEND, output.backend, version)`를 기록합니다. 이는 0.0.4(`120df55`)와 비교해 부분 실패 문서의 `canonical.json`에 항목이 추가되는 변화이지만, 보관(`Retained`)·공유(`InFlight`) 경로가 스트리밍 `head.json`과 같은 `:lo<주판>.<부판>` 서명을 내는 데 필요해 지휘자가 계약 C0-2 허용 차이(`contract18.md` C0-2)로 승인했습니다. 0쪽으로 내려간 전체 실패 문서는 `ctx.guard.pages == 0`이므로 이 항목을 넣지 않으며 `:lo` 없는 `pm1:vo1:fl2`로 일치합니다.
- **확인하지 못한 것**:
  - Windows·macOS 호스트에서의 실제 `soffice` `--version` 호출과 `WorkerPool` Windows `spawn` 경로는 리눅스 환경이라 실행하지 못했습니다(코드 수준에서 `hasattr(os, "getuid")`, `os.name == "posix"` 분기와 `_spawn_pool_worker_main` 환경 변수 전달은 반영했습니다).
  - `viewer18` 통합 및 말뭉치 전체 규모 바이트 비교는 후속 노드 범위이므로 실행하지 않았습니다.

## 7. fix18 후속 정리

`sig18` 검토에서 제기된 ordinary 1건과 minor 지적을 `mission/fix18` 브랜치(`c146d00`)에서 보강하고 검증했습니다.

1. **LibreOffice 부분 실패(`pages.py:588-592`) 및 전체 실패 자동 시험 추가**:
   - `tests/acceptance/test_req_srv_043_office_renderer_signature.py::test_req_srv_043_c4_1_libreoffice_partial_and_total_render_failure_signatures`를 추가했습니다.
   - **부분 실패(1쪽 성공·2쪽 실패)**: 가짜 `soffice`가 1쪽을 정상 방출한 뒤 2쪽 적재에서 PDFium `ParseError`를 내는 2쪽 PDF를 돌려주도록 해 `src/docengine/engines/render/pages.py` 588~592행(`ctx.guard.pages > 0`)을 실행합니다. `partial.docx`(`pm1:vo1:lo26.2`)와 `partial.xlsx`(`pm1:vo1:fl2:lo26.2`) 모두 스트리밍(`shared: false`)·보관(`shared: true`)·`/v1/jobs` tar 바이트와 `view_signature`가 일치하고 정본 `engine_log.engines`에 `{"role": "layout_backend", "name": "libreoffice", "version": "26.2.6.3"}`와 `RENDER_DEGRADED` 경고가 들어 있음을 단언합니다.
   - **분기 제거 변이 확인**: `PYTHONPATH` 사본에서 `pages.py` 588~592행을 지우고 같은 시험을 실행했을 때 스트리밍(`pm1:vo1:lo26.2`)과 보관(`pm1:vo1`)의 서명이 갈라져 단언 실패함을 확인했습니다(`data/mission18/fix18/mutation_partial_fail.txt`).
   - **전체 조판 실패(0쪽)**: LibreOffice가 설치돼 `/v1/health`가 `office_renderer="libreoffice"`·`libreoffice_version="26.2.6.3"`을 돌려주지만 `soffice --convert-to`가 실패(종료 코드 1)하는 경우, `fail.docx`·`fail.xlsx`가 스트리밍·보관 양쪽에서 `:lo` 없이 `pm1:vo1:fl2`, `RENDER_DEGRADED`, `flow.html`·`flow.css`, `layout_backend` 미수록으로 일치함을 단언합니다.
2. **`InFlight` 실제 공유 단언 보강**:
   - `test_req_srv_043_c4_1_a7_2_live_servers_match_all_five_contract_examples_across_paths`의 `InFlight` 구간에서 지연 가짜 `soffice`(`convert_delay=0.6`)와 `threading.Barrier(2)`, 서버 구조화 JSON 로그 기록을 사용해 동시 요청 2건의 `POST /v1/convert` 로그 `shared` 값이 `[False, True]`이고 `soffice --convert-to` 호출이 정확히 `1`회임을 단언하도록 보강했습니다.
3. **문서 보강**:
   - `docs/spec/package.md`와 `docs/ops/README.md`에 LibreOffice가 있는데 조판이 실패한 문서(`:lo` 없이 `pm1:vo1:fl2`), 부분 실패 문서(`:lo<주판>.<부판>` 유지), `doc`·`ppt`·`xls` 서명(`:lo<판>` / 인쇄 영역 없는 `xls` `:fl2`), 판을 읽지 못한 경우(`unknown` 등, `:lo` 접미사 없음 및 재처리 대상 누락 주의)를 추가했습니다.
   - 본 문서 2절·5절의 `120df55` 실패 설명을 다섯 예시 실서버 시험이 `/v1/health` 단언에서 먼저 실패한 사실대로 바로잡고, 6절 범위 밖 영향에 부분 실패 `engine_log` `layout_backend` 항목의 계약 C0-2 지휘자 승인 사실을 기록했습니다.
4. **시험 결과**:
   - `tests/acceptance/test_req_srv_04*.py`: `99 passed` (`data/mission18/fix18/test_req_srv_04x.out`).
   - 공통 `check` 7개 파일: `93 passed` (`data/mission18/fix18/check.out`).
   - `ruff check`·`ruff format --check`(431파일)·`mypy src`(162파일) 오류 0건.
